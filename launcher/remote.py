"""The control panel of the show that is open, on phones and tablets of the same network.

A small web server of its own, apart from the one Openviz's window talks to: it shows the panel's
buttons and faders and takes presses of them, and there is nothing else it can do. It is off until it
is turned on (Connections, "Remote Panel"), and whoever opens it has to enter the six-digit passcode shown
there, once for each device; a new passcode sends every device back to that question. Five wrong passcodes in a
minute from one address, or thirty from all, and it does not listen to more for a minute.

    GET  /            the page (web/remote.html, remote.js, remote.css)
    POST /enter       {"code": "123456"}: right, and the device gets a cookie
    GET  /panel       {"show", "controls": [{"id", "kind", "label", "colour", "state"}]}
    POST /press       {"id", "level"}: the same answer, after it was done

It is plain HTTP, as nothing on a local network can have a certificate a phone trusts: the passcode keeps
the curious out, and it is not for networks strangers are on. Presses need the header `X-Openviz`, which a
page from elsewhere cannot send without being allowed to.
"""
from __future__ import annotations

import collections
import hmac
import http.cookies
import http.server
import json
import os
import secrets
import sys
import threading
import time
import traceback

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
STATIC = {"/": ("remote.html", "text/html; charset=utf-8"), "/remote.js": ("remote.js", "text/javascript; charset=utf-8"),
          "/remote.css": ("remote.css", "text/css; charset=utf-8"), "/icon.png": ("icon.png", "image/png")}
TRIES, ALL_TRIES, WITHIN = 5, 30, 60.0
MOST_DEVICES = 50
MOST_CONNECTIONS = 150    # open at once: phones keep one or two each
COOKIE = "openviz"


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Openviz"
    sys_version = ""
    timeout = 60    # a phone that has gone to sleep does not hold its thread for ever

    def log_message(self, *args):
        pass

    def _send(self, status, body, content_type="application/json", cookie=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        self.send_response(status)
        if not self._read:
            self.close_connection = True    # a body that was not read would be taken for the next request
            self.send_header("Connection", "close")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        if cookie:
            self.send_header("Set-Cookie", f"{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000")
        self.end_headers()
        self.wfile.write(body)

    def _device(self):
        cookies = http.cookies.SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except http.cookies.CookieError:
            return None
        return self.server.panel.known(cookies[COOKIE].value) if COOKIE in cookies else None

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= 10000:
            return None
        self._read = True
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, RecursionError):
            return None
        return body if isinstance(body, dict) else None

    def do_GET(self):
        self._read = not self.headers.get("Content-Length")
        path = self.path.split("?")[0]
        if path in STATIC:
            name, content_type = STATIC[path]
            with open(os.path.join(WEB, name), "rb") as handle:
                return self._send(200, handle.read(), content_type)
        if path == "/panel":
            return self._answer(lambda: self.server.panel.launcher.remote_panel())
        return self._send(404, {"error": "There is nothing here."})

    def do_POST(self):
        self._read = False
        path = self.path.split("?")[0]
        if self.headers.get("X-Openviz") != "1":
            return self._send(403, {"error": "Only the panel's own page can do that."})
        body = self._body()
        if body is None:
            return self._send(400, {"error": "That request cannot be read."})
        if path == "/enter":
            token, why = self.server.panel.enter(self.client_address[0], body.get("code"), self.headers.get("User-Agent", ""))
            return self._send(200, {"in": True}, cookie=token) if token else self._send(429 if "minute" in why else 403, {"error": why, "code": "passcode"})
        if path == "/press":
            return self._answer(lambda: self.server.panel.launcher.remote_press(body.get("id"), body.get("level")))
        return self._send(404, {"error": "There is nothing here."})

    def _answer(self, work):
        device = self._device()
        if not device:
            return self._send(401, {"error": "Enter the passcode shown in Openviz under Connections.", "code": "passcode"})
        device["seen"] = time.time()
        try:
            return self._send(200, work())
        except Exception as error:
            if hasattr(error, "status"):    # a Problem: said as it is
                return self._send(error.status, {"error": str(error), "code": getattr(error, "code", "problem")})
            print(f"the remote panel hit a bug:\n{traceback.format_exc()}", file=sys.stderr, flush=True)
            return self._send(500, {"error": "Openviz hit a bug."})


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, *args):
        self._open = threading.BoundedSemaphore(MOST_CONNECTIONS)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self._open.acquire(blocking=False):    # somebody opens them by the hundred: Openviz does not run out of threads for it
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._open.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._open.release()

    def handle_error(self, request, client_address):
        pass    # a phone that went away in the middle of an answer is no news


class RemotePanel:
    """The server while it is on. `launcher` gives and takes: remote_panel(), remote_press(id, level).
    `host` is every network of this computer; the tests keep to 127.0.0.1."""

    def __init__(self, launcher, port, code, host=""):
        self.launcher, self.port, self.code, self.host = launcher, port, code, host
        self.trouble = ""
        self.running = False
        self._server = None
        self._lock = threading.Lock()
        self._devices = {}                                     # token: {"address", "what", "since", "seen"}
        self._wrong = collections.defaultdict(collections.deque)    # address: when it entered a wrong passcode

    def start(self):
        try:
            self._server = _Server((self.host, self.port), _Handler)
        except OSError as error:
            self.trouble = f"The remote panel cannot use port {self.port} ({error.strerror or error}). Choose another port."
            return self
        self._server.panel = self
        self.port = self._server.server_address[1]
        self.running = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        server, self._server, self.running = self._server, None, False
        if server:
            server.shutdown()
            server.server_close()
        with self._lock:
            self._devices.clear()

    def known(self, token):
        with self._lock:
            return next((device for key, device in self._devices.items() if hmac.compare_digest(key.encode("ascii"), token.encode("utf-8", "replace"))), None)

    def enter(self, address, code, what=""):
        """A device enters a passcode: (its token, "") if it is right, else (None, why not)."""
        now = time.monotonic()
        with self._lock:
            for tries in self._wrong.values():
                while tries and now - tries[0] > WITHIN:
                    tries.popleft()
            if len(self._wrong[address]) >= TRIES or sum(map(len, self._wrong.values())) >= ALL_TRIES:
                return None, "Too many wrong passcodes. Wait a minute and try again."
            if not isinstance(code, str) or not hmac.compare_digest(code.strip().encode("utf-8", "replace"), self.code.encode("utf-8")):
                self._wrong[address].append(now)
                return None, "That is not the passcode. It is shown in Openviz under Connections."
            if len(self._devices) >= MOST_DEVICES:
                del self._devices[min(self._devices, key=lambda key: self._devices[key]["seen"])]
            token = secrets.token_urlsafe(32)
            kind = next((name for word, name in (("iPad", "iPad"), ("iPhone", "iPhone"), ("Android", "Android device"), ("Macintosh", "Mac"), ("Windows", "Windows computer")) if word in what), "Device")
            self._devices[token] = {"address": address, "what": kind, "since": time.time(), "seen": time.time()}
            return token, ""

    def devices(self):
        """The devices that have shown the panel in the last half minute."""
        with self._lock:
            return [{"address": device["address"], "what": device["what"]} for device in self._devices.values() if time.time() - device["seen"] < 30]
