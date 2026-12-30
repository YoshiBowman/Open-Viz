#!/usr/bin/env python3
"""CITP for Openviz: who is on the network, a console's patch, and what is selected on it.

CITP (Capture's open protocol between lighting consoles, media servers and visualizers) has a
base layer and second layers on it. Every message starts with the same 20 bytes, little-endian:

    "CITP"  version 1, 0  request index (2)  message size (4)  parts (2)  part (2)  content type (4)

and the content type names the layer: PINF (who a peer is), FPTC (fixture patch), FSEL (fixture
selection), SDMX (DMX levels), MSEX (media servers). The layer's own header follows: a four-letter
message name, for FPTC also a hint (4), for MSEX the layer's version (1, 1) before the name.

What Openviz does with it, as a visualizer:

  PINF/PLoc  multicast about once a second to 239.224.0.180 port 4809 (224.0.0.180 until 2014: both
             are sent to and heard): this peer's TCP port, kind ("LightingConsole", "MediaServer",
             "Visualizer"), name and state. Openviz says it is a visualizer and lists who it hears.
  PINF/PNam  the first message on a TCP connection: the peer's name.
  FPTC/Ptch  a console tells a fixture's patch: its number (1 to 65535, the console's fixture
             number), universe and channel (both from 0), channel count, make and name.
             UPtc takes fixtures out (none named: all), SPtc asks the other side for its patch.
  FSEL/Sele  the fixtures selected on the console (with "complete" every other is deselected),
             DeSe deselects (none named: all).
  MSEX       a media server's live pictures (citp_video.py does the talking): CInf and SInf say who
             each side is and which versions it knows, GVSr asks for its video sources and VSrc
             lists them, RqSt asks for one as a stream for some seconds, and StFr carries a frame,
             multicast to everybody.

A console connects to the visualizer's TCP port, which it reads from the PLoc. Layouts are as the
CITP specification gives them (checked 2026-11-11 against the documentation of the Rust crate
`citp`, which follows the specification's structs; nothing of it is in the tree); the MSEX ones
as Wireshark's CITP dissector reads them (2026-12-29).

Strings are single bytes, ended by a zero; in MSEX a name is two bytes a character (UCS-2). Not tried with a real console: grandMA3 does not send
its patch or its selection by CITP (grandMA2, Hog, ChamSys and Avolites consoles do).

  python3 launcher/citp.py                       # listen: who announces CITP on this network
  python3 launcher/citp.py --console 127.0.0.1:PORT --fixtures 8
                                                 # stand in for a console: connect to a visualizer,
                                                 # send a patch, then select one fixture after another
"""
from __future__ import annotations

import argparse
import socket
import struct
import sys
import threading
import time

COOKIE = b"CITP"
GROUP = "239.224.0.180"
OLD_GROUP = "224.0.0.180"      # until 2014; still sent to and heard, as the specification asks
PORT = 4809
HEAD = struct.Struct("<4sBBHIHH4s")    # cookie, version 1.0, request index, size, parts, part, content type
LONGEST = 1 << 20              # no message Openviz takes is longer; a size beyond this is not CITP
IN_SEQUENCE, ENDS_SEQUENCE = 1, 2      # FPTC's content hint
FORGOTTEN_AFTER = 6.0          # seconds without a PLoc before a peer is taken off the list


def text(value):
    """A string as CITP carries it: single bytes, ended by a zero."""
    return str(value).encode("latin-1", "replace").replace(b"\0", b" ") + b"\0"


def _string(data, at):
    """The zero-ended string at `at`, and where what follows it starts. One that is not ended
    runs to the end of the data."""
    end = data.find(b"\0", at)
    if end < 0:
        return data[at:].decode("latin-1"), len(data)
    return data[at:end].decode("latin-1"), end + 1


def wide(value):
    """A string as MSEX carries names: two bytes a character, ended by a zero of two."""
    return "".join(ch if 0 < ord(ch) < 0x10000 else "?" for ch in str(value)).encode("utf-16-le", "replace") + b"\0\0"


def _wide(data, at):
    """The zero-ended two-byte string at `at`, and where what follows it starts."""
    end = at
    while end + 1 < len(data) and data[end:end + 2] != b"\0\0":
        end += 2
    return data[at:end].decode("utf-16-le", "replace"), min(end + 2, len(data))


def build(layer, kind, body=b"", request=0, hint=0, version=(1, 2)):
    """A whole message: `layer` and `kind` are the four letters of the layer and of the message."""
    layer, kind = layer.encode() if isinstance(layer, str) else layer, kind.encode() if isinstance(kind, str) else kind
    if layer == b"MSEX":
        inner = struct.pack("<BB4s", version[0], version[1], kind)
    elif layer == b"FPTC":
        inner = struct.pack("<4sI", kind, hint)
    else:
        inner = kind
    return HEAD.pack(COOKIE, 1, 0, request & 0xFFFF, HEAD.size + len(inner) + len(body), 1, 0, layer) + inner + body


def peer_name(name):
    return build("PINF", "PNam", text(name))


def peer_location(port, kind, name, state=""):
    return build("PINF", "PLoc", struct.pack("<H", port) + text(kind) + text(name) + text(state))


def patch(fixture, universe, address, channels, make, name, hint=0):
    """One fixture's patch. `universe` and `address` are as people count them, from 1."""
    return build("FPTC", "Ptch", struct.pack("<HBBHH", fixture, (universe - 1) & 0xFF, 0, address - 1, channels) + text(make) + text(name), hint=hint)


def _numbers(fixtures):
    fixtures = list(fixtures)
    return struct.pack(f"<H{len(fixtures)}H", len(fixtures), *fixtures)


def unpatch(fixtures=()):
    return build("FPTC", "UPtc", _numbers(fixtures))


def send_patch(fixtures=()):
    return build("FPTC", "SPtc", _numbers(fixtures))


def select(fixtures, complete=True):
    return build("FSEL", "Sele", struct.pack("<BB", 1 if complete else 0, 0) + _numbers(fixtures))


def deselect(fixtures=()):
    return build("FSEL", "DeSe", _numbers(fixtures))


# ---------------------------------------------------------------- MSEX: a media server's pictures

FORMATS = ("fJPG", "JPEG", "fPNG", "PNG ", "RGB8")    # how a frame may come, the best first
FRAGMENT = struct.Struct("<IHHI")      # before a piece of a frame (fJPG, fPNG): frame, pieces, piece, where in the frame it goes
MSEX_VERSIONS = ((1, 2), (1, 1), (1, 0))


def client_info(versions=MSEX_VERSIONS):
    """Who asks, and which versions of MSEX it knows: the first message to a media server. A version
    is a 16-bit number, the major in its upper byte."""
    return build("MSEX", "CInf", struct.pack(f"<B{len(versions)}H", len(versions), *(major << 8 | minor for major, minor in versions)))


def server_info(name, uuid="", version=(1, 2), product=(1, 0, 0), formats=("JPEG", "RGB8"), layers=()):
    """Who a media server is. Up to 1.1 it says its name, its version and its layers' DMX addresses;
    from 1.2 also an id, the versions it knows and the forms its frames can take."""
    layers = struct.pack("<B", len(layers)) + b"".join(text(layer) for layer in layers)
    if version < (1, 2):
        return build("MSEX", "SInf", wide(name) + struct.pack("<BB", *product[:2]) + layers, version=version)
    told = [row for row in MSEX_VERSIONS if row <= version]
    body = text(uuid) + wide(name) + struct.pack("<BBB", *product) + struct.pack(f"<B{len(told)}H", len(told), *(major << 8 | minor for major, minor in told))
    body += struct.pack("<H", 0) + b"\0" + struct.pack("<B", len(formats)) + b"".join(form.encode("latin-1") for form in formats) + layers
    return build("MSEX", "SInf", body, version=version)


def get_sources(version=(1, 2)):
    return build("MSEX", "GVSr", version=version)


def video_sources(rows, version=(1, 2)):
    """A media server's video sources: rows of {"id", "name", "output", "layer", "flags", "width",
    "height"}; an output or layer of 255 is none."""
    body = struct.pack("<H", len(rows))
    for row in rows:
        body += struct.pack("<H", row["id"]) + wide(row["name"]) + struct.pack("<BBHHH", row.get("output", 255), row.get("layer", 255), row.get("flags", 0), row["width"], row["height"])
    return build("MSEX", "VSrc", body, version=version)


def request_stream(source, form, width, height, fps, seconds, version=(1, 2)):
    """Asks for a source as a stream for `seconds`; asked again before they are over, it goes on."""
    return build("MSEX", "RqSt", struct.pack("<H4sHHBB", source, form.encode("latin-1"), width, height, fps, seconds), version=version)


def stream_frames(source, form, width, height, data, number=0, uuid="", version=(1, 2), piece=1300):
    """The packets that carry one frame: one, or for fJPG and fPNG as many as it takes."""
    head = (text(uuid)[:-1].ljust(36, b"\0")[:36] if version >= (1, 2) else b"") + struct.pack("<H4sHH", source, form.encode("latin-1"), width, height)
    if form not in ("fJPG", "fPNG"):
        return [build("MSEX", "StFr", head + struct.pack("<H", len(data)) + data, version=version)]
    pieces = [data[at:at + piece] for at in range(0, len(data), piece)] or [b""]
    return [build("MSEX", "StFr", head + struct.pack("<H", FRAGMENT.size + len(part)) + FRAGMENT.pack(number & 0xFFFFFFFF, len(pieces), index, index * piece) + part, version=version)
            for index, part in enumerate(pieces)]


def _read_versions(body, at):
    """A counted list of MSEX versions, and where what follows starts. The specification makes each a
    16-bit number; some read and write its two bytes the other way round. There is no version whose
    major is not 1, so which byte is which can be told."""
    count = body[at]
    if len(body) < at + 1 + 2 * count:
        raise struct.error("short")
    pairs = [(body[at + 2 + 2 * index], body[at + 1 + 2 * index]) for index in range(count)]
    return [pair if pair[0] == 1 else (pair[1], pair[0]) for pair in pairs], at + 1 + 2 * count


def _read_media(kind, body, version):
    """What a media server message says, for the kinds known here; None for others."""
    out = {}
    if kind == "CInf":
        out["versions"] = _read_versions(body, 0)[0] if body else []
    elif kind == "SInf":
        at = 0
        out["uuid"] = ""
        if version >= (1, 2):
            if len(body) > 36 and body[36] != 0 and body.find(b"\0", 0, 37) < 0:
                out["uuid"], at = body[:36].decode("latin-1"), 36    # an id of its full length, not ended
            else:
                out["uuid"], at = _string(body, 0)
        out["name"], at = _wide(body, at)
        out["product"] = struct.unpack_from("<BB", body, at)
        at += 2
        out["versions"], out["formats"] = [version], []
        if version >= (1, 2):
            at += 1                                                  # the product's third number
            out["versions"], at = _read_versions(body, at)
            at += 2                                                  # the kinds of library it has
            at += 1 + 4 * body[at] if at < len(body) else 0          # the forms of its thumbnails
            count = body[at] if at < len(body) else 0
            out["formats"] = [body[at + 1 + 4 * index:at + 5 + 4 * index].decode("latin-1") for index in range(count)]
    elif kind == "GVSr":
        pass
    elif kind == "VSrc":
        count, at = struct.unpack_from("<H", body)[0], 2
        out["sources"] = []
        for _ in range(count):
            source = struct.unpack_from("<H", body, at)[0]
            name, at = _wide(body, at + 2)
            output, layer, flags, width, height = struct.unpack_from("<BBHHH", body, at)
            at += 8
            out["sources"].append({"id": source, "name": name, "output": output, "layer": layer, "flags": flags, "width": width, "height": height})
    elif kind == "RqSt":
        source, form, width, height, fps, seconds = struct.unpack_from("<H4sHHBB", body)
        out.update(source=source, format=form.decode("latin-1"), width=width, height=height, fps=fps, seconds=seconds)
    elif kind == "StFr":
        at = 36 if version >= (1, 2) else 0
        out["uuid"] = body[:at].split(b"\0")[0].decode("latin-1")
        source, form, width, height, size = struct.unpack_from("<H4sHHH", body, at)
        at += 12
        if len(body) < at + size:
            raise struct.error("short")
        data = bytes(body[at:at + size])
        out.update(source=source, format=form.decode("latin-1"), width=width, height=height, number=None, pieces=1, piece=0, offset=0)
        if out["format"] in ("fJPG", "fPNG"):
            out["number"], out["pieces"], out["piece"], out["offset"] = FRAGMENT.unpack_from(data)
            data = data[FRAGMENT.size:]
        out["data"] = data
    else:
        return None
    return out


def _read_numbers(body, at):
    if len(body) < at + 2:
        return None
    count = struct.unpack_from("<H", body, at)[0]
    if len(body) < at + 2 + 2 * count:
        return None
    return list(struct.unpack_from(f"<{count}H", body, at + 2))


def parse(data):
    """A message as {"layer", "kind", "request", "size"} and what it says, or None if `data` is
    not a whole CITP message. A message of a kind not known here keeps its "body"; one that is
    cut short of what its kind needs comes back with "bad": True and no fields."""
    if len(data) < HEAD.size + 4:
        return None
    cookie, major, _, request, size, _, _, layer = HEAD.unpack_from(data)
    if cookie != COOKIE or major != 1 or size < HEAD.size + 4 or size > len(data):
        return None
    data = data[:size]
    out = {"layer": layer.decode("latin-1"), "request": request, "size": size}
    at = HEAD.size
    if layer == b"MSEX":
        if size < at + 6:
            return None
        out["version"] = (data[at], data[at + 1])
        at += 2
    out["kind"] = data[at:at + 4].decode("latin-1")
    at += 4
    if layer == b"FPTC":
        if size < at + 4:
            return None
        out["hint"] = struct.unpack_from("<I", data, at)[0]
        at += 4
    body = data[at:]
    which = (out["layer"], out["kind"])
    try:
        if which == ("PINF", "PNam"):
            out["name"] = _string(body, 0)[0]
        elif which == ("PINF", "PLoc"):
            out["port"] = struct.unpack_from("<H", body)[0]
            out["type"], after = _string(body, 2)
            out["name"], after = _string(body, after)
            out["state"] = _string(body, after)[0]
        elif which == ("FPTC", "Ptch"):
            fixture, universe, _, channel, channels = struct.unpack_from("<HBBHH", body)
            make, after = _string(body, 8)
            out.update(fixture=fixture, universe=universe + 1, address=channel + 1, channels=channels, make=make, name=_string(body, after)[0])
        elif which in (("FPTC", "UPtc"), ("FPTC", "SPtc"), ("FSEL", "DeSe")):
            out["fixtures"] = _read_numbers(body, 0)
            if out["fixtures"] is None:
                raise struct.error("short")
        elif which == ("FSEL", "Sele"):
            out["complete"] = bool(struct.unpack_from("<B", body)[0])
            out["fixtures"] = _read_numbers(body, 2)
            if out["fixtures"] is None:
                raise struct.error("short")
        else:
            said = _read_media(out["kind"], body, out["version"]) if layer == b"MSEX" else None
            out.update(said if said is not None else {"body": bytes(body)})
    except (struct.error, IndexError):
        return {"layer": out["layer"], "kind": out["kind"], "request": request, "size": size, "bad": True}
    return out


def take(buffer):
    """The whole messages at the start of a TCP stream's `buffer`: (messages as bytes, what is left,
    whether the stream is still CITP). A stream that is not is to be closed."""
    messages = []
    while len(buffer) >= HEAD.size:
        cookie, major, _, _, size, _, _, _ = HEAD.unpack_from(buffer)
        if cookie != COOKIE or major != 1 or size < HEAD.size + 4 or size > LONGEST:
            return messages, b"", False
        if len(buffer) < size:
            break
        messages.append(bytes(buffer[:size]))
        buffer = buffer[size:]
    return messages, buffer, True


def kind_of(type_text):
    """What a peer says it is, in one of three words: "console", "media server", "visualizer" (or
    its own word). The specification's spelling is American; the British one is heard too."""
    low = type_text.strip().casefold()
    if low == "lightingconsole":
        return "console"
    if low == "mediaserver":
        return "media server"
    if low.startswith("visuali"):
        return "visualizer"
    return type_text.strip() or "unknown"


class Peer:
    """Openviz on a CITP network. It says it is a visualizer, hears who else is there, and lets
    consoles connect: what they tell of their patch and their selection is kept for whoever asks
    (`state`), and they can be told a patch and a selection in turn.

    `patch` is asked for Openviz's own patch when a console asks for it (SPtc): a function giving
    rows of (fixture number, universe, address, channel count, make, name), counted from 1.
    `announce` False keeps it off the network: nothing is multicast and nothing heard but what
    `hear` is handed, and its TCP port listens on this computer alone. Tests use that."""

    def __init__(self, name="Openviz", addresses=None, announce=True, patch=None, on_change=None, groups=(GROUP, OLD_GROUP), port=PORT, on_media=None):
        self.name = name
        self.addresses = list(addresses or [])
        self.announce = announce
        self.patch = patch
        self.on_change = on_change
        self.on_media = on_media  # given each media server message that is multicast (a frame of a stream), and its sender's address
        self.groups, self.port = tuple(groups), port
        self.trouble = ""
        self.tcp_port = 0
        self._lock = threading.Lock()
        self._peers = {}          # (address, name): what its last PLoc said, and when
        self._links = []          # connected peers: {"sock", "address", "name"}
        self._console_patch = {}  # fixture number: {"universe", "address", "channels", "make", "name"}
        self._selection = []      # fixture numbers selected on the console, in the order told
        self._changed = 0         # counts up whenever the patch or the selection changes
        self._stop = threading.Event()
        self._threads = []
        self._server = None
        self._udp = None

    # ------------------------------------------------------------------ starting and stopping

    def start(self):
        self._stop.clear()
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("" if self.announce else "127.0.0.1", 0))
        self._server.listen(8)
        self._server.settimeout(0.5)
        self.tcp_port = self._server.getsockname()[1]
        self._run(self._accept)
        if self.announce:
            try:
                self._udp = self._multicast()
            except OSError as error:
                self.trouble = f"CITP's port {self.port} cannot be listened on ({error.strerror or error}): other peers are not found, and do not find Openviz."
            else:
                self._run(self._listen)
                self._run(self._tell)
        return self

    def _run(self, target):
        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        self._threads.append(thread)

    def _multicast(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)    # a console on this computer listens on the same port
        sock.bind(("", self.port))
        joined = 0
        for group in self.groups:
            for address in self.addresses or [""]:
                try:
                    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(address or "0.0.0.0"))
                    joined += 1
                except OSError:
                    continue    # that network does not take multicast, or the group is joined there already
        if not joined:
            sock.close()
            raise OSError(0, "no network takes its multicast group")
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        for room in (4 << 20, 1 << 20):    # a media server's frames come in bursts of many packets
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, room)
                break
            except OSError:
                continue
        sock.settimeout(0.5)
        return sock

    def stop(self):
        self._stop.set()
        with self._lock:
            links, self._links = self._links, []
        for link in links:
            self._close(link["sock"])
        for sock in (self._server, self._udp):
            if sock:
                self._close(sock)
        for thread in self._threads:
            thread.join(timeout=2.0)
        self._threads = []
        self._server = self._udp = None

    @staticmethod
    def _close(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    # ------------------------------------------------------------------------ who is there

    def _tell(self):
        """Says where Openviz is, once a second, on every network of this computer."""
        while not self._stop.is_set():
            packet = peer_location(self.tcp_port, "Visualizer", self.name, "Running")
            for address in self.addresses or [""]:
                try:
                    if address:
                        self._udp.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
                    for group in self.groups:
                        self._udp.sendto(packet, (group, self.port))
                except OSError:
                    continue    # a network that went away: the next round tries again
            self._stop.wait(1.0)

    def _listen(self):
        while not self._stop.is_set():
            try:
                data, sender = self._udp.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            self.hear(data, sender[0])

    def hear(self, data, address):
        """Takes a datagram from the multicast group: a PLoc puts its sender on the list, and a frame
        of a media server's stream is handed on."""
        said = parse(data)
        if said and said["layer"] == "MSEX":
            if self.on_media and not said.get("bad"):
                self.on_media(said, address)
            return
        if not said or said.get("bad") or (said["layer"], said["kind"]) != ("PINF", "PLoc"):
            return
        if said["port"] == self.tcp_port and said["name"] == self.name and (address in self.addresses or address.startswith("127.")):
            return    # Openviz itself
        with self._lock:
            new = (address, said["name"]) not in self._peers
            self._peers[(address, said["name"])] = {"address": address, "name": said["name"], "kind": kind_of(said["type"]), "type": said["type"],
                                                     "state": said["state"], "port": said["port"], "heard": time.time()}
        if new:
            self._say_changed()

    # ----------------------------------------------------------------- consoles that connect

    def _accept(self):
        while not self._stop.is_set():
            try:
                sock, sender = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            sock.settimeout(0.5)
            link = {"sock": sock, "address": sender[0], "name": "", "since": time.time()}
            with self._lock:
                self._links.append(link)
            try:
                sock.sendall(peer_name(self.name))    # the first message on a connection, from both sides
                sock.sendall(send_patch())            # and what it has patched, please: a console need not say unasked
            except OSError:
                pass
            self._run(lambda link=link: self._serve(link))
            self._say_changed()

    def _serve(self, link):
        buffer = b""
        sock = link["sock"]
        while not self._stop.is_set():
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            messages, buffer, good = take(buffer + data)
            for message in messages:
                self._take(parse(message), link)
            if not good:
                break
        self._close(sock)
        with self._lock:
            if link in self._links:
                self._links.remove(link)
            if not self._links:    # nobody is left to say what is selected
                self._selection = []
        self._say_changed()

    def _take(self, said, link):
        """Does what a message from a connected peer asks."""
        if not said or said.get("bad"):
            return
        which = (said["layer"], said["kind"])
        changed = False
        with self._lock:
            if which == ("PINF", "PNam"):
                link["name"] = said["name"]
                changed = True
            elif which == ("FPTC", "Ptch"):
                if said["fixture"]:
                    row = {"universe": said["universe"], "address": said["address"], "channels": said["channels"], "make": said["make"], "name": said["name"]}
                    changed = self._console_patch.get(said["fixture"]) != row
                    self._console_patch[said["fixture"]] = row
            elif which == ("FPTC", "UPtc"):
                before = len(self._console_patch)
                if said["fixtures"]:
                    for fixture in said["fixtures"]:
                        self._console_patch.pop(fixture, None)
                else:
                    self._console_patch.clear()
                changed = len(self._console_patch) != before
            elif which == ("FSEL", "Sele"):
                before = list(self._selection)
                if said["complete"]:
                    self._selection = []
                self._selection += [fixture for fixture in said["fixtures"] if fixture not in self._selection]
                changed = self._selection != before
            elif which == ("FSEL", "DeSe"):
                before = list(self._selection)
                self._selection = [fixture for fixture in self._selection if said["fixtures"] and fixture not in said["fixtures"]]
                changed = self._selection != before
        if which == ("FPTC", "SPtc") and self.patch:
            self.tell_patch(self.patch(), only=said["fixtures"], links=[link])
        if changed:
            self._say_changed()

    def _say_changed(self):
        with self._lock:
            self._changed += 1
        if self.on_change:
            try:
                self.on_change()
            except Exception:    # whoever listens must not stop the protocol
                pass

    # ------------------------------------------------------------------- telling a console

    def _send(self, packets, links=None):
        """Sends to every connected peer (or to `links`). Returns how many took it."""
        with self._lock:
            links = list(self._links if links is None else links)
        took = 0
        for link in links:
            try:
                for packet in packets:
                    link["sock"].sendall(packet)
                took += 1
            except OSError:
                continue    # its reader notices that it is gone
        return took

    def tell_patch(self, rows, only=None, links=None):
        """Sends Openviz's patch: rows of (fixture number, universe, address, channel count, make,
        name). `only` names the fixture numbers asked for, if not all. Rows CITP cannot say (no
        number from 1 to 65535, no address, a universe beyond 256) are left out."""
        rows = [row for row in rows if 1 <= row[0] <= 65535 and 1 <= row[1] <= 256 and 1 <= row[2] <= 512 and (not only or row[0] in only)]
        packets = [patch(*row, hint=ENDS_SEQUENCE if index == len(rows) - 1 else IN_SEQUENCE) for index, row in enumerate(rows)]
        return self._send(packets, links) if packets else 0

    def ask_patch(self):
        """Asks every connected console for its whole patch."""
        return self._send([send_patch()])

    def tell_selection(self, fixtures):
        """Says what is selected in Openviz: these and no others."""
        fixtures = [fixture for fixture in fixtures if 1 <= fixture <= 65535]
        return self._send([select(fixtures, complete=True) if fixtures else deselect()])

    # ---------------------------------------------------------------------------- reporting

    def state(self):
        now = time.time()
        with self._lock:
            for key in [key for key, peer in self._peers.items() if now - peer["heard"] > FORGOTTEN_AFTER]:
                del self._peers[key]
            peers = sorted(({key: value for key, value in peer.items() if key != "heard"} for peer in self._peers.values()),
                           key=lambda peer: (peer["kind"], peer["name"].casefold(), peer["address"]))
            return {"running": bool(self._server), "port": self.tcp_port, "trouble": self.trouble, "peers": peers,
                    "connected": [{"address": link["address"], "name": link["name"]} for link in self._links],
                    "patch": {fixture: dict(row) for fixture, row in sorted(self._console_patch.items())},
                    "selection": list(self._selection), "changed": self._changed}


# ------------------------------------------------------------------------------- by hand

def _stand_in_console(target, fixtures, seconds):
    """Connects to a visualizer as a console would: its name, a patch of `fixtures` spots of 20
    channels from fixture 101 at 1.1, then one fixture after another selected."""
    host, _, port = target.rpartition(":")
    with socket.create_connection((host or "127.0.0.1", int(port)), timeout=5.0) as sock:
        sock.sendall(peer_name("Stand-in console"))
        for index in range(fixtures):
            sock.sendall(patch(101 + index, 1 + (index * 20) // 500, 1 + (index * 20) % 500, 20, "Stand-in", f"Spot {index + 1}",
                               hint=ENDS_SEQUENCE if index == fixtures - 1 else IN_SEQUENCE))
        print(f"sent a patch of {fixtures} fixtures to {host}:{port}")
        sock.settimeout(1.0)
        until, index, buffer = time.time() + seconds, 0, b""
        while time.time() < until:
            sock.sendall(select([101 + index % max(fixtures, 1)], complete=True))
            index += 1
            try:
                messages, buffer, _ = take(buffer + sock.recv(65536))
            except socket.timeout:
                continue
            for message in messages:
                said = parse(message)
                print("heard", {key: value for key, value in (said or {}).items() if key not in ("size", "request", "body")})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--console", metavar="HOST:PORT", help="stand in for a console: connect to the visualizer there")
    p.add_argument("--fixtures", type=int, default=8)
    p.add_argument("--seconds", type=float, default=20.0)
    args = p.parse_args(argv)
    if args.console:
        _stand_in_console(args.console, args.fixtures, args.seconds)
        return 0
    try:
        import oslayer
        addresses = [address for address in oslayer.local_addresses() if not address.startswith("127.")]
    except ImportError:
        addresses = []
    peer = Peer("Openviz (listening)", addresses=addresses).start()
    print(f"listening for CITP on {', '.join(addresses) or 'every network'} for {args.seconds:g} s" + (f"; {peer.trouble}" if peer.trouble else ""))
    try:
        time.sleep(args.seconds)
    finally:
        found = peer.state()["peers"]
        peer.stop()
    for row in found:
        print(f"{row['kind']:14} {row['name']:30} {row['state']:12} {row['address']}:{row['port']}")
    print(f"{len(found)} peer{'s' if len(found) != 1 else ''} found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
