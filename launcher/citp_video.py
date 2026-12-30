#!/usr/bin/env python3
"""Pictures from media servers over CITP (its MSEX layer), for a show's screens and projectors.

A media server announces itself on the CITP network like a console does (citp.py hears it). Openviz
connects to it, says which versions of the protocol it knows (CInf), hears who the server is
(SInf) and asks for its video sources: its outputs, its layers (GVSr, VSrc). A source that a show
uses is asked for as a stream (RqSt) for a few seconds at a time, again and again for as long as it
is wanted; the server then multicasts its frames to everybody (StFr), and Openviz takes them from
the group it already listens on, puts frames that come in pieces together, and hands each on.

What this is for: a server that has no NDI. The protocol was made for previews on a console: a
frame in one packet is at most 64 KB, so older servers (MSEX 1.0 and 1.1) are asked for small ones;
one that sends frames in pieces (MSEX 1.2, "fJPG") is asked for its own size, at most 1920 by 1080.

The visualizer gets the frames on this computer, as datagrams on 127.0.0.1 (`packets`), and shows
them on whatever screen or projector is set to that stream. A stream's name is the server's and, in
brackets, the source's: "Hippo (Output 1)".

Checked against a stand-in server only (`--serve` here), not against a real media server.

  python3 launcher/citp_video.py                          # who sends pictures on this network, and what
  python3 launcher/citp_video.py --frame "Hippo (Output 1)" out.jpg      # save one frame
  python3 launcher/citp_video.py --serve --picture a.jpg --picture b.jpg # stand in for a media server
"""
from __future__ import annotations

import argparse

import socket
import struct
import sys
import threading
import time
import uuid as uuids

import citp

VISUALIZER_PORT = 56567        # where the visualizer hears the pictures, on 127.0.0.1
ASK_FOR = 6                    # seconds a stream is asked for at a time
ASK_EVERY = 2.0                # and how often it is asked for again
LIST_EVERY = 10.0              # how often a server is asked what sources it has: they come and go
RETRY_AFTER = 5.0              # before a server that would not be connected to is tried again
NOTHING_FOR = 5.0              # without a frame for so long, another form of frame is tried
FPS = 30
LARGEST_FRAME = 16 << 20
SIZES = {"fJPG": (1920, 1080), "fPNG": (1280, 720), "JPEG": (640, 480), "PNG ": (320, 240), "RGB8": (160, 120)}    # the most to ask for in each form

# One datagram to the visualizer: "OVPX", the frame's number, how many pieces it is in and which
# this is, the whole frame's length, where this piece goes in it, width, height, its form
# ("JPEG", "PNG " or "RGB8": three bytes a pixel, rows from the top), how long the stream's name
# is; then the name and the piece. unreal/.../LvPictureStreams.cpp reads it: keep the two alike.
PACKET = struct.Struct("<4sIHHIIHH4sH")
PIECE = 8000


def packets(name, number, form, width, height, data):
    """A frame as the datagrams the visualizer takes."""
    title = name.encode("utf-8")[:512]
    count = max((len(data) + PIECE - 1) // PIECE, 1)
    return [PACKET.pack(b"OVPX", number & 0xFFFFFFFF, count, index, len(data), index * PIECE, width, height, form.encode("latin-1"), len(title))
            + title + data[index * PIECE:(index + 1) * PIECE] for index in range(count)]


def fitted(width, height, largest):
    """The largest size of a source's shape within `largest`, no larger than it is, in even numbers."""
    if width <= 0 or height <= 0:
        width, height = 1920, 1080    # it does not say: the usual shape
    share = min(1.0, largest[0] / width, largest[1] / height)
    return max(int(width * share) // 2 * 2, 2), max(int(height * share) // 2 * 2, 2)


class Streams:
    """The media servers of a CITP network and the streams wanted of them.

    `servers` is a function giving the peers heard (citp.Peer.state()["peers"]); those that are
    media servers and take connections are connected to. `wanted` is a function giving the names of
    the streams a show uses now; `deliver(name, form, width, height, data)` is given every whole
    frame of those. `take` is to be given each media server message that was multicast."""

    def __init__(self, servers, wanted=None, deliver=None, name="Openviz", on_change=None):
        self.servers = servers
        self.wanted = wanted or (lambda: ())
        self.deliver = deliver
        self.name = name
        self.on_change = on_change
        self._lock = threading.Lock()
        self._links = {}        # (address, server's name): what is known of it, see _new_link
        self._tried = {}        # (address, server's name): when connecting to it last failed, and why
        self._borrowed = {}     # stream name: until when it is wanted for a look (grab)
        self._parts = {}        # (link's key, source): the frame being put together
        self._latest = {}       # stream name: the last whole frame
        self._stop = threading.Event()
        self._threads = []
        self._arrived = threading.Condition()

    def start(self):
        self._run(self._keep)
        return self

    def _run(self, target):
        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        self._threads = [one for one in self._threads if one.is_alive()] + [thread]

    def stop(self):
        self._stop.set()
        with self._lock:
            links, self._links = list(self._links.values()), {}
        for link in links:
            citp.Peer._close(link["sock"])
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout=2.0)
        self._threads = []

    # ------------------------------------------------------------------------- the servers

    def _keep(self):
        """Connects to servers as they appear, asks what they have, and keeps the wanted streams coming."""
        while not self._stop.is_set():
            now = time.monotonic()
            there = {(peer["address"], peer["name"]): peer for peer in self.servers() if peer["kind"] == "media server" and peer["port"]}
            for key, peer in there.items():
                with self._lock:
                    known = key in self._links or now - self._tried.get(key, (-1e9, ""))[0] < RETRY_AFTER
                if not known:
                    self._connect(key, peer["port"])
            with self._lock:
                links = list(self._links.values())
                self._tried = {key: value for key, value in self._tried.items() if key in there}
                self._borrowed = {name: until for name, until in self._borrowed.items() if until > now}
            wanted = self._wanted()
            for link in links:
                self._ask(link, wanted, now)
            self._stop.wait(0.25)

    def _wanted(self):
        try:
            wanted = set(self.wanted())
        except Exception:    # a show that cannot be read just now wants nothing just now
            wanted = set()
        with self._lock:
            return wanted | set(self._borrowed)

    def _connect(self, key, port):
        try:
            sock = socket.create_connection((key[0], port), timeout=2.0)
        except OSError as error:
            with self._lock:
                self._tried[key] = (time.monotonic(), f"it does not take connections ({error.strerror or error})")
            return
        sock.settimeout(0.5)
        link = {"key": key, "sock": sock, "uuid": "", "product": "", "version": (1, 0), "formats": [], "sources": {}, "heard": False, "refused": "",
                "since": time.monotonic(), "listed": -1e9, "asked": {}}
        with self._lock:
            if self._stop.is_set():
                citp.Peer._close(sock)
                return
            self._links[key] = link
            self._tried.pop(key, None)
        try:
            sock.sendall(citp.peer_name(self.name))
            sock.sendall(citp.client_info())    # at once: the specification has a server wait for it from 1.2 on
        except OSError:
            pass
        self._run(lambda: self._serve(link))
        self._changed()

    def _ask(self, link, wanted, now):
        """Asks a server for its sources now and then, and for the wanted ones among them."""
        ask = []
        with self._lock:
            # An old server says who it is unasked; one that says nothing at all is asked anyway after a second.
            if (link["heard"] or now - link["since"] > 1.0) and now - link["listed"] > LIST_EVERY:
                link["listed"] = now
                ask.append(citp.get_sources(link["version"]))
            names = self._names(link)
            for source, row in link["sources"].items():
                if names[source] not in wanted:
                    link["asked"].pop(source, None)
                    continue
                asked = link["asked"].setdefault(source, {"last": -1e9, "since": now, "form": 0, "frame": -1e9})
                forms = self._forms(link)
                if now - max(asked["frame"], asked["since"]) > NOTHING_FOR:    # it may not know this form: the next one
                    asked["form"], asked["since"], asked["last"] = (asked["form"] + 1) % len(forms), now, -1e9
                if now - asked["last"] < ASK_EVERY:
                    continue
                asked["last"] = now
                form = forms[asked["form"] % len(forms)]
                width, height = fitted(row["width"], row["height"], SIZES[form])
                ask.append(citp.request_stream(source, form, width, height, FPS, ASK_FOR, link["version"]))
        for message in ask:
            try:
                link["sock"].sendall(message)
            except OSError:
                return    # its reader notices that it is gone

    @staticmethod
    def _forms(link):
        """The forms of frame to ask a server for, the best first. Up to MSEX 1.1 a server does not
        say which it knows: JPEG, then plain pixels."""
        said = [form for form in citp.FORMATS if form in link["formats"]]
        return said or ["JPEG", "RGB8"]

    @staticmethod
    def _names(link):
        """{source id: the stream's name}. Two sources of one name are told apart by their ids."""
        plain = {source: row["name"].strip() or f"Source {source}" for source, row in link["sources"].items()}
        server = link["key"][1].strip() or link["product"].strip() or link["key"][0]
        return {source: f"{server} ({name if list(plain.values()).count(name) == 1 else f'{name} #{source}'})" for source, name in plain.items()}

    def _serve(self, link):
        buffer, sock = b"", link["sock"]
        while not self._stop.is_set():
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not data:
                break
            messages, buffer, good = citp.take(buffer + data)
            for message in messages:
                said = citp.parse(message)
                if said and not said.get("bad") and said["layer"] == "MSEX":
                    self._hear(link, said)
            if not good:
                break
        citp.Peer._close(sock)
        with self._lock:
            if self._links.get(link["key"]) is link:
                del self._links[link["key"]]
                self._tried[link["key"]] = (time.monotonic(), "it closed the connection")
        self._changed()

    def _hear(self, link, said):
        if said["kind"] == "StFr":    # by the connection rather than multicast: taken just the same
            self.take(said, link["key"][0], link)
            return
        with self._lock:
            if said["kind"] == "SInf":
                known = [version for version in said["versions"] if version in citp.MSEX_VERSIONS]
                link.update(uuid=said["uuid"], product=said["name"], formats=said["formats"], version=max(known, default=(1, 0)), heard=True, listed=-1e9)
            elif said["kind"] == "VSrc":
                link["sources"] = {row["id"]: row for row in said["sources"]}
            elif said["kind"] == "Nack":
                link["refused"] = said["body"][:4].decode("latin-1", "replace")
            else:
                return
        self._changed()

    def _changed(self):
        if self.on_change:
            try:
                self.on_change()
            except Exception:    # whoever listens must not stop the protocol
                pass

    # -------------------------------------------------------------------------- the frames

    def take(self, said, address, link=None):
        """Takes a frame, or a piece of one, of any server's stream: those nobody here wants are let go."""
        if said.get("kind") != "StFr":
            return
        now = time.monotonic()
        with self._lock:
            if link is None:    # by the server's id, which frames carry from 1.2 on; else by where it came from
                links = [one for one in self._links.values() if said["uuid"] and one["uuid"] == said["uuid"]] \
                    or [one for one in self._links.values() if one["key"][0] == address and said["source"] in one["asked"] and not (said["uuid"] and one["uuid"])]
                link = links[0] if links else None
            asked = link["asked"].get(said["source"]) if link else None
            if asked is None:
                return
            key = (link["key"], said["source"])
            if said["number"] is None:
                data = said["data"]
            else:
                parts = self._parts.get(key)
                if not parts or parts["number"] != said["number"] or parts["pieces"] != said["pieces"]:
                    if not 1 <= said["pieces"] <= 32768:
                        return
                    parts = self._parts[key] = {"number": said["number"], "pieces": said["pieces"], "got": {}, "size": 0}
                if said["piece"] >= parts["pieces"] or said["piece"] in parts["got"]:
                    return
                parts["got"][said["piece"]] = said["data"]
                parts["size"] += len(said["data"])
                if parts["size"] > LARGEST_FRAME:
                    del self._parts[key]
                    return
                if len(parts["got"]) < parts["pieces"]:
                    return
                data = b"".join(parts["got"][index] for index in range(parts["pieces"]))
                del self._parts[key]
            asked["frame"] = now
            name = self._names(link)[said["source"]] if said["source"] in link["sources"] else None
            form = {"fJPG": "JPEG", "fPNG": "PNG "}.get(said["format"], said["format"])
            if name is None or not self._whole(form, said["width"], said["height"], data):
                return
            if form == "RGB8":
                data = data[:said["width"] * said["height"] * 3]
                if link["version"] == (1, 0):    # which had blue first, by accident  [unverified: from memory of the specification's history]
                    data = bytes(byte for at in range(0, len(data), 3) for byte in (data[at + 2], data[at + 1], data[at]))
            before = self._latest.get(name)
            times = [when for when in (before["times"] if before else []) if now - when < 2.0] + [now]
            number = (before["number"] if before else 0) + 1
            self._latest[name] = {"form": form, "width": said["width"], "height": said["height"], "data": data, "at": now, "times": times, "number": number}
        with self._arrived:
            self._arrived.notify_all()
        if self.deliver:
            self.deliver(name, number, form, said["width"], said["height"], data)

    @staticmethod
    def _whole(form, width, height, data):
        """Whether a frame is what it says it is, as far as that can be told without decoding it."""
        if form == "JPEG":
            return data[:2] == b"\xff\xd8"
        if form == "PNG ":
            return data[:8] == b"\x89PNG\r\n\x1a\n"
        return form == "RGB8" and 0 < width * height * 3 <= len(data)

    def grab(self, name, seconds=4.0):
        """One frame of a stream, asked for if nobody else has: {"form", "width", "height", "data"},
        or None if none came in time."""
        end = time.monotonic() + seconds
        asked = time.monotonic()
        with self._lock:
            self._borrowed[name] = end + 1.0
        with self._arrived:
            while True:
                with self._lock:
                    frame = self._latest.get(name)
                    if frame and frame["at"] > asked - 1.0:
                        return {key: frame[key] for key in ("form", "width", "height", "data")}
                left = end - time.monotonic()
                if left <= 0 or self._stop.is_set():
                    return None
                self._arrived.wait(min(left, 0.25))

    # -------------------------------------------------------------------------- reporting

    def state(self):
        """{"servers": [{"name", "address", "product", "version", "connected", "trouble"}], "streams":
        [{"name", "server", "width", "height", "wanted", "fps", "form", "picture": [width, height]}]}."""
        now = time.monotonic()
        with self._lock:
            servers = [{"name": link["key"][1], "address": link["key"][0], "product": link["product"], "version": ".".join(map(str, link["version"])) if link["heard"] else "",
                        "connected": True, "trouble": ""} for link in self._links.values()]
            servers += [{"name": key[1], "address": key[0], "product": "", "version": "", "connected": False, "trouble": why}
                        for key, (_, why) in self._tried.items() if key not in self._links]
            streams = []
            for link in self._links.values():
                names = self._names(link)
                for source, row in link["sources"].items():
                    frame = self._latest.get(names[source])
                    live = bool(frame) and now - frame["at"] < 2.0
                    streams.append({"name": names[source], "server": link["key"][1], "width": row["width"], "height": row["height"], "wanted": source in link["asked"],
                                    "fps": round(len([when for when in frame["times"] if now - when < 2.0]) / 2.0) if live else 0,
                                    "form": frame["form"].strip() if live else "", "picture": [frame["width"], frame["height"]] if live else None})
        return {"servers": sorted(servers, key=lambda row: (row["name"].casefold(), row["address"])), "streams": sorted(streams, key=lambda row: row["name"].casefold())}


# ------------------------------------------------------------------------------------- by hand

class Server:
    """Stands in for a media server, for trying and for tests: takes connections, says who it is and
    what it has, and sends the frames of the streams it is asked for through `send` (a datagram's
    bytes), or by the connection that asked where there is no `send`. `pictures` is a function
    (source id, the frame's count) giving (form, width, height, data)."""

    def __init__(self, sources, pictures, name="Stand-in", version=(1, 2), formats=("fJPG", "JPEG"), send=None, host="127.0.0.1", piece=1300):
        self.sources, self.pictures, self.name, self.version, self.formats, self.send, self.piece = sources, pictures, name, version, formats, send, piece
        self.uuid = str(uuids.uuid4()) if version >= (1, 2) else ""
        self.asked = []           # every stream request, as read
        self._live = {}           # source: until when, in which form, how often, and who asked
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._links = []
        self._listen = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listen.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listen.bind((host, 0))
        self._listen.listen(8)
        self._listen.settimeout(0.2)
        self.port = self._listen.getsockname()[1]
        self._threads = [threading.Thread(target=target, daemon=True) for target in (self._accept, self._play)]
        for thread in self._threads:
            thread.start()

    def close(self):
        self._stop.set()
        for sock in [self._listen, *self._links]:
            citp.Peer._close(sock)
        for thread in self._threads:
            thread.join(timeout=2.0)

    def _accept(self):
        while not self._stop.is_set():
            try:
                sock, _ = self._listen.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            sock.settimeout(0.2)
            self._links.append(sock)
            if self.version < (1, 2):
                self._say(sock, citp.peer_name(self.name), citp.server_info(self.name, version=self.version))    # unasked, as old servers do
            thread = threading.Thread(target=self._serve, args=(sock,), daemon=True)
            self._threads.append(thread)
            thread.start()

    @staticmethod
    def _say(sock, *messages):
        try:
            for message in messages:
                sock.sendall(message)
        except OSError:
            pass

    def _serve(self, sock):
        buffer = b""
        while not self._stop.is_set():
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            messages, buffer, _ = citp.take(buffer + data)
            for said in map(citp.parse, messages):
                if said["kind"] == "CInf" and self.version >= (1, 2):
                    self._say(sock, citp.peer_name(self.name), citp.server_info(self.name, self.uuid, self.version, formats=self.formats))
                elif said["kind"] == "GVSr":
                    self._say(sock, citp.video_sources(self.sources, self.version))
                elif said["kind"] == "RqSt":
                    self.asked.append(said)
                    if said["format"] in self.formats:
                        with self._lock:
                            self._live[said["source"]] = {"until": time.monotonic() + said["seconds"], "form": said["format"], "fps": max(said["fps"], 1), "sock": sock}

    def _play(self):
        count = 0
        while not self._stop.wait(1 / 30):
            count += 1
            with self._lock:
                live = {source: row for source, row in self._live.items() if row["until"] > time.monotonic()}
            for source, row in live.items():
                _, width, height, data = self.pictures(source, count)
                for packet in citp.stream_frames(source, row["form"], width, height, data, count, self.uuid, self.version, self.piece):
                    if self.send:
                        self.send(packet)
                    else:
                        self._say(row["sock"], packet)


def _serve_by_hand(args, addresses):
    """--serve: a media server with two outputs that show the given JPEG pictures in turn."""
    import pdf
    pictures = []
    for path in args.picture:
        with open(path, "rb") as handle:
            data = handle.read()
        pictures.append((*pdf.jpeg_size(data)[:2], data))
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    out.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)

    def send(packet):
        for address in addresses or [""]:
            if address:
                out.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(address))
            try:
                out.sendto(packet, (citp.GROUP, citp.PORT))
            except OSError:
                continue

    def picture(source, count):
        width, height, data = pictures[(count // max(int(30 * args.hold), 1) + source - 1) % len(pictures)]
        return "JPEG", width, height, data
    size = pictures[0]
    server = Server([{"id": number, "name": f"Output {number}", "output": number - 1, "width": size[0], "height": size[1]} for number in (1, 2)], picture,
                    name=args.name, send=send, host=addresses[0] if len(addresses) == 1 else "")
    print(f"{args.name} takes connections on port {server.port} and sends to {citp.GROUP} on {', '.join(addresses) or 'the default network'}", flush=True)
    end = time.monotonic() + args.seconds
    while time.monotonic() < end:
        send(citp.peer_location(server.port, "MediaServer", args.name, "Running"))
        time.sleep(1.0)
    server.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--address", action="append", default=[], help="the network to use, by this computer's address on it (default: every one)")
    p.add_argument("--seconds", type=float, default=8.0)
    p.add_argument("--frame", nargs=2, metavar=("STREAM", "FILE"), help="save one frame of a stream")
    p.add_argument("--serve", action="store_true", help="stand in for a media server")
    p.add_argument("--name", default="Stand-in server")
    p.add_argument("--picture", action="append", default=[], metavar="JPEG", help="with --serve: a picture its outputs show, in turn")
    p.add_argument("--hold", type=float, default=1.0, help="with --serve: seconds each picture stays")
    args = p.parse_args(argv)
    addresses = args.address
    if not addresses:
        import oslayer
        addresses = [address for address in oslayer.local_addresses() if not address.startswith("127.")]
    if args.serve:
        if not args.picture:
            p.error("--serve needs at least one --picture")
        _serve_by_hand(args, addresses)
        return 0
    streams = None
    peer = citp.Peer("Openviz (looking)", addresses=addresses, on_media=lambda said, address: streams and streams.take(said, address)).start()
    streams = Streams(lambda: peer.state()["peers"], name="Openviz (looking)").start()
    try:
        if args.frame:
            frame = streams.grab(args.frame[0], args.seconds)
            if not frame:
                print(f"no frame of {args.frame[0]} came within {args.seconds:g} s")
                return 1
            with open(args.frame[1], "wb") as handle:
                handle.write(frame["data"])
            print(f"{args.frame[1]}: {frame['form'].strip()}, {frame['width']} x {frame['height']}, {len(frame['data'])} bytes")
            return 0
        time.sleep(args.seconds)
        state = streams.state()
        for row in state["servers"]:
            print(f"{row['name']:30} {row['address']:16} {row['product']} {('MSEX ' + row['version']) if row['version'] else ''}{row['trouble']}")
        for row in state["streams"]:
            print(f"  {row['name']:40} {row['width']} x {row['height']}")
        print(f"{len(state['servers'])} media servers, {len(state['streams'])} streams")
        return 0
    finally:
        streams.stop()
        peer.stop()


if __name__ == "__main__":
    sys.exit(main())
