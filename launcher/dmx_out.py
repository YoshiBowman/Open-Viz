#!/usr/bin/env python3
"""Sends the DMX of Openviz's own cues to the real rig, as sACN or Art-Net.

What it sends is what the visualizer is shown while a show's cues or its timeline run (show_control.Player
hands both the same levels), on the universes and the network chosen under DMX Output, and nothing
else: no cues running, nothing on the wire. It is off whenever Openviz starts, because what it moves
hangs over people; only the page switches it on.

sACN (E1.31): multicast on the chosen network, or to the addresses of single receivers. A universe that
changes is sent at once, twice more, and then about once a second, which is less than the 2.5 seconds
after which receivers take a source for gone. When the cues are over, or the output is switched off,
each stream is ended as the standard has it, so that a console's DMX counts again at once and not when
the receivers have waited for it.

Art-Net: broadcast on the chosen network, or to single nodes. Art-Net has no way to end a stream and no
priorities: two senders of one universe are merged by the node, or take turns.

Universes keep their numbers: Openviz's universe 3 is sACN universe 3, or Art-Net Port-Address 3, as
it is when it comes in.
"""
from __future__ import annotations

import errno
import ipaddress
import os
import re
import socket
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from dmx_packets import ARTNET_PORT, SACN_PORT, artdmx, sacn, whole  # noqa: E402

KEEP_ALIVE = 0.85     # what holds still is said again this often: E1.31 wants 0.8 to 1 second, Art-Net at most 4
REPEATS = 2           # and a change this many times more before it goes over to that
HOPS = 16             # how many routers multicast may pass
MOST_RECEIVERS = 32


class OutputError(ValueError):
    """Something about the output that is not right, in the page's words."""


def read_universes(text):
    """The universes a line such as "1-4, 7" names, as a sorted list; none for an empty line, which means all."""
    found = set()
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        said = re.fullmatch(r"(\d{1,5})(?:\s*[-–]\s*(\d{1,5}))?", part)
        first = int(said.group(1)) if said else 0
        last = int(said.group(2) or first) if said else 0
        if not said or not 1 <= first <= last <= 0x7FFF:
            raise OutputError("Enter universes such as 1-4, 7, or leave the field empty for all of the show's.")
        found.update(range(first, last + 1))
    return sorted(found)


def read_receivers(text):
    """The addresses a line such as "10.0.0.5, 10.0.0.6" names; none for an empty line."""
    out = []
    for part in re.split(r"[,\s]+", str(text).strip()):
        if not part:
            continue
        try:
            address = ipaddress.IPv4Address(part)
        except ValueError:
            raise OutputError("Enter the addresses of the receivers, such as 10.0.0.5, 10.0.0.6, or leave the field empty.") from None
        if address.is_loopback or address.is_unspecified or address.is_multicast:
            raise OutputError(f"{part} is not the address of a receiver on the network.")
        if str(address) not in out:
            out.append(str(address))
    if len(out) > MOST_RECEIVERS:
        raise OutputError(f"Up to {MOST_RECEIVERS} receivers can be named; more of them are reached by multicast or broadcast.")
    return out


class Output:
    """One way out to the rig, for as long as it is switched on. Used by one player at a time."""

    def __init__(self, protocol, interface, universes=(), receivers=(), priority=100, cid=None, name="Openviz", broadcast="255.255.255.255", port=None):
        """`universes`, `receivers`: none for all of the show's, and for multicast or broadcast. `port`: the tests' own."""
        self.protocol, self.interface, self.priority, self.name = protocol, interface, priority, name
        self.universes = frozenset(universes)
        self.receivers = tuple(receivers)
        self.broadcast = broadcast
        self.port = port if port is not None else SACN_PORT if protocol == "sacn" else ARTNET_PORT
        self.cid = (cid or uuid.uuid4()).bytes
        self.sequence = {}
        self.said = {}          # universe -> (when it was last sent, how often it still is to be said again at once)
        self.levels = {}        # universe -> what was sent last
        self.sent = 0
        self.trouble = ""       # why the last packet could not be sent, if it could not
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind((interface, 0))
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            if protocol == "sacn":
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(interface))
                self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, HOPS)
            self.sock.setblocking(False)
        except OSError as error:
            self.sock.close()
            if error.errno == errno.EADDRNOTAVAIL:
                raise OutputError(f"This computer no longer has the address {interface}. Check the network cable, or choose another Network Interface.") from None
            raise OutputError(f"DMX cannot be sent from {interface}: {error.strerror or error}.") from None

    @property
    def own_port(self):
        """The port it sends from: how the receiving side knows Openviz's own Art-Net."""
        return self.sock.getsockname()[1]

    def takes(self, universe):
        return not self.universes or universe in self.universes

    def send(self, changed, now):
        """The levels of universes that changed ({universe: levels}); what was sent before is kept alive by the same call."""
        for universe, levels in changed.items():
            if self.takes(universe):
                self.levels[universe] = whole(bytes(levels))[:512]
                self.said[universe] = (now, REPEATS)
                self._out(universe)
        for universe, (at, again) in list(self.said.items()):
            if universe not in changed and (again or now - at >= KEEP_ALIVE):
                self.said[universe] = (now, max(again - 1, 0))
                self._out(universe)

    def finish(self):
        """Ends the streams: a console's DMX counts again."""
        if self.protocol == "sacn":
            for _ in range(3):    # said three times, as the standard has it: a lost one would leave the rig waiting
                for universe in list(self.levels):
                    self._out(universe, ended=True)
        self.levels, self.said = {}, {}

    def close(self):
        self.finish()
        self.sock.close()

    def sending(self):
        return sorted(self.levels)

    def _out(self, universe, ended=False):
        if self.protocol == "sacn":
            self.sequence[universe] = (self.sequence.get(universe, -1) + 1) & 0xFF
            packet = sacn(universe, self.sequence[universe], self.levels[universe], self.cid, self.name, self.priority, ended)
            to = self.receivers or (f"239.255.{universe >> 8}.{universe & 255}",)
        else:
            self.sequence[universe] = self.sequence.get(universe, 0) % 255 + 1
            packet = artdmx(universe, self.sequence[universe], self.levels[universe])
            to = self.receivers or (self.broadcast,)
        for address in to:
            try:
                self.sock.sendto(packet, (address, self.port))
                self.sent += 1
                self.trouble = ""
            except BlockingIOError:
                pass    # the network is behind: the next one says it again
            except OSError as error:
                self.trouble = f"DMX could not be sent to {address} from {self.interface}: {error.strerror or error}."
