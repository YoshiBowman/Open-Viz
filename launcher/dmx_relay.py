#!/usr/bin/env python3
"""Receives the console's DMX for Openviz and hands it to Unreal on this computer, as Art-Net.

Everything the visualizer is sent goes through here, so that Openviz can show what is arriving,
record it, and put right what Unreal's own receivers get wrong.

sACN: it is sent to multicast groups, and a receiver has to join each group on the network
interface the data arrives at. Unreal's sACN receiver joins on whichever interface the operating
system treats as its default; on a computer with one network for lighting and one for everything
else that is usually the wrong one, and Unreal hears nothing. (Seen on macOS with Unreal 5.8. A
helper holding the groups on the right interface does not help: macOS only delivers a group's
traffic to the socket that joined it.) So the groups are joined here, on the interface chosen
under DMX. Where two sources send the same universe, the higher sACN priority has the say, and
sources of equal priority are merged slot by slot, the higher level winning ("HTP"). A source
that also sends a priority for every slot (START code 0xDD, as ETC's consoles do) has it counted
slot by slot instead: each slot follows the sources with the highest priority for it, and a slot
a source gives priority 0 is not driven by it. Levels that name a synchronisation address are
held until the synchronisation packet for it comes (E1.31-2016), so that a pixel map spread over
many universes changes in one frame; its group is joined when a data packet first names it, and
while none has come for 2.5 seconds levels are passed on at once.

Art-Net: it arrives as broadcast or addressed to this computer's network address. It is received
here on every address and passed to Unreal, which listens on this computer's own address
(127.0.0.1) only: packets sent to that address go straight to Unreal and are not seen here. A
sender that sends ArtSync has its ArtDmx held until its next ArtSync (Art-Net 4), for four
seconds after its last.

Either way Unreal receives Art-Net through its own DMX plugin, with the universe numbers as sent.

PosiStageNet (with --psn): where a tracking system says tracked things are. Its multicast group
is joined here on the same interface, for the same reason as sACN's, and every packet is passed
on as it came to Unreal on 127.0.0.1 (port 56566 unless --psn-to says otherwise), where the
visualizer reads it (vizcore/psn.h). The monitor file lists the trackers heard.

  dmx_relay.py --protocol sacn --interface 192.168.1.45 --universes 116 --while-pid 4242
  dmx_relay.py --protocol sacn --interface 192.168.1.45 --psn 236.10.10.10:56565

--monitor FILE   twice a second, write what is arriving to FILE as JSON (see Relay.snapshot)
--control FILE   read orders from FILE, a JSON object, whenever it changes:
                   "while_pid": stop when that process is gone (and the --parent-pid one is too)
                   "watch":     a universe whose levels are wanted in the monitor file
                   "trace":     up to eight of its slots (from 1) whose levels are wanted over the last 30 seconds,
                                as every packet passed on set them
                   "record":    a file to record into (see dmx_record.py); null or absent stops it
                   "hold_back": the id of a process that is playing cues or a recording to the visualizer:
                                while it lives nothing is passed on, or the two would take turns. What
                                arrives is still shown and recorded, and passed on again at once afterwards
                   "capture":   a file to write what is arriving at this moment into, once, as a recording
                   "tell":      {"port", "slots", "learn"}: tell a port of this computer when these slots change (Relay.set_tell)
                   "own":       {"source", "address", "port"}: what Openviz itself sends to the rig (dmx_out.py) comes from this
                                sACN source, or from this address and port: it is no console, and is passed by
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import select
import signal
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import oslayer  # noqa: E402

import dmx_record  # noqa: E402
import psn  # noqa: E402
from dmx_packets import ARTNET_PORT, SACN_PORT, artdmx, is_artsync, parse_artdmx, parse_arttimecode, read_sacn, whole  # noqa: E402

SOURCE_TIMEOUT = 2.5    # E1.31's network data loss timeout: a source silent this long is gone
ARTSYNC_TIMEOUT = 4.0   # Art-Net 4: four seconds without ArtSync and a node goes back to showing ArtDmx at once
HELD_AT_MOST = 0.1      # levels held for a synchronisation that does not come are passed on after this long
HISTORY_SECONDS = 120   # how far back the monitor's packet rates go, one a second
TRACE_SECONDS = 30.0    # how far back a trace of slots goes
TRACE_SLOTS = 8
PSN_TO_PORT = psn.VISUALIZER_PORT    # where the visualizer listens, on 127.0.0.1, for the PosiStageNet passed on


class Relay:
    def __init__(self, interface, universes, listen_port=None, to=("127.0.0.1", ARTNET_PORT), protocol="sacn", psn_from=None,
                 psn_to=("127.0.0.1", PSN_TO_PORT)):
        """`psn_from`: (group, port) to hear PosiStageNet on, the group "" for packets sent to this
        computer's own address only; None not to."""
        self.protocol = protocol
        self.interface = interface
        self.to = to
        self.sockets = []
        self.sources = {}      # sACN: universe -> {source id: {"priority", "heard", "levels", "slots", "slots_heard", "sync"}}
        self.plans = {}        # sACN: universe -> (what the sources' priorities were, which sources drive which slots): see _plan
        self.synced = {}       # ("sacn", address) or ("artnet", sender): when its last synchronisation came
        self.held = {}         # the same keys -> {universe: (levels, since)}: waiting for that synchronisation
        self.groups = {}       # sACN: socket -> the multicast groups it has joined
        self.sequence = {}     # universe -> last Art-Net sequence number, 1-255
        self.passed = 0
        self.other = 0         # datagrams that were not levels: polls, sync, discovery
        self.seen = {}         # universe -> what the monitor shows of it (see _note)
        self.trace = None      # (universe, slots from 1, deque of (time, levels at those slots)) while slots are traced
        self.history_at = None # when the last packet rate went into each universe's history
        self.recording = None  # a dmx_record.Writer while recording
        self.record_started = 0.0
        self.record_error = ""
        self.holding = False   # someone else is playing to the visualizer: nothing is passed on
        self.captured = None   # the last file asked for with "capture"
        self.told = None       # the order "tell" as it stands: who wants to know when which slots change (see set_tell)
        self.own = None        # (sACN source id, (address, port)): Openviz's own DMX on its way to the rig, heard back
        self.psn_socket = None
        self.psn_from = psn_from
        self.psn_to = psn_to
        self.psn_passed = 0
        self.psn_other = 0
        self.psn_seen = {}      # tracker id -> what the monitor shows of it (see handle_psn)
        self.psn_systems = {}   # address -> (system name, last heard)
        self.out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.out.bind(("127.0.0.1", 0))    # known, so that what is sent from it can be told apart if it comes back
        if listen_port is None:    # 0 is a port too: any free one, as the tests ask for
            listen_port = SACN_PORT if protocol == "sacn" else ARTNET_PORT
        self.listen_port = listen_port
        try:
            if protocol == "sacn":
                for universe in range(1, universes + 1):
                    self._join(universe)
            else:
                sock = self._listener(listen_port)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            if psn_from:
                group, port = psn_from
                self.psn_socket = self._listener(port)
                self.sockets.remove(self.psn_socket)    # read on its own: see run()
                if group:
                    self.psn_socket.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(interface))
        except OSError:
            self.close()
            raise

    def _join(self, universe):
        """Joins the sACN multicast group of a universe (or of a synchronisation address) on the interface."""
        if any(universe in joined for joined in self.groups.values()):
            return
        sock = next((sock for sock, joined in self.groups.items() if len(joined) < 20), None)    # some systems allow only 20 groups to a socket
        if sock is None:
            sock = self._listener(self.listen_port)
            self.groups[sock] = set()
        group = f"239.255.{universe >> 8}.{universe & 255}"
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(group) + socket.inet_aton(self.interface))
        self.groups[sock].add(universe)

    def _listener(self, port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sockets.append(sock)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
        except OSError:
            pass
        # The wildcard address: multicast and broadcast are not delivered to a socket bound to one interface's.
        sock.bind(("", port))
        sock.setblocking(False)
        return sock

    def close(self):
        self.record(None)
        for sock in self.sockets + [self.out] + ([self.psn_socket] if self.psn_socket else []):
            sock.close()
        self.sockets = []
        self.groups = {}
        self.psn_socket = None

    # ------------------------------------------------------------------------------- passing on

    def handle(self, data, now, sender=("", 0)):
        """Passes one datagram on if it carries levels (for sACN: from a source that currently has a
        say), or passes on what was held for a synchronisation it brings. True if anything was passed."""
        if self.protocol == "sacn":
            said = read_sacn(data)
            if not said:
                self.other += 1
                return False
            if said["kind"] == "sync":
                self.other += 1
                self.synced[("sacn", said["sync"])] = now
                return self._release(("sacn", said["sync"]))
            if self.own and said["source"] == self.own[0]:
                return False
            universe = said["universe"]
            if universe > 0x7FFF:
                return False    # no Art-Net Port-Address that high
            heard = self.sources.setdefault(universe, {})
            source = said["source"]
            if said["terminated"]:
                heard.pop(source, None)    # the source says it is stopping
                return False
            entry = heard.setdefault(source, {"priority": said["priority"], "heard": None, "levels": b"", "slots": None, "slots_heard": 0.0, "sync": 0})
            if said["kind"] == "priorities":
                entry.update(slots=said["slots"], slots_heard=now)
                self.other += 1
                if entry["heard"] is None:
                    return False    # its levels have not come yet
            else:
                entry.update(priority=said["priority"], heard=now, levels=said["slots"], sync=said["sync"])
                self._note(universe, now, sender[0], said["name"], said["priority"], None, per_address=entry["slots"] is not None)
            for other in [key for key, value in heard.items() if value["heard"] is not None and now - value["heard"] > SOURCE_TIMEOUT
                          or value["heard"] is None and now - value["slots_heard"] > SOURCE_TIMEOUT]:
                del heard[other]
            for value in heard.values():
                if value["slots"] is not None and now - value["slots_heard"] > SOURCE_TIMEOUT:
                    value["slots"] = None    # it stopped saying priorities slot by slot: its universe priority counts again
            levels = self._merge(universe, heard, source)
            if levels is None:
                return False
            if entry["sync"]:
                self._join(entry["sync"])    # to hear the synchronisation packets for it
                key = ("sacn", entry["sync"])
                if now - self.synced.get(key, -1e9) <= SOURCE_TIMEOUT:
                    self.held.setdefault(key, {})[universe] = (levels, now)
                    return False
            return self._send(universe, levels, now)
        if sender[0] == "127.0.0.1" and sender[1] == self.out.getsockname()[1]:
            return False    # our own, come back: never pass it round again
        if self.own and sender == self.own[1]:
            return False
        if is_artsync(data):
            self.other += 1
            self.synced[("artnet", sender[0])] = now
            return self._release(("artnet", sender[0]))
        parsed = parse_artdmx(data)
        if not parsed:
            self.other += 1
            told, timecode = self.told, parse_arttimecode(data)
            if timecode and told and told["timecode"]:
                try:
                    self.out.sendto(json.dumps({"timecode": timecode}).encode(), told["to"])
                except OSError:
                    pass
            return False
        universe, levels = parsed
        self._note(universe, now, sender[0], "", None, None)
        key = ("artnet", sender[0])
        if now - self.synced.get(key, -1e9) <= ARTSYNC_TIMEOUT:
            self.held.setdefault(key, {})[universe] = (levels, now)
            return False
        return self._send(universe, levels, now)

    def _merge(self, universe, heard, source):
        """The levels the visualizer is to have of a universe now that `source` has sent, or None
        if what `source` sends has no say in any slot."""
        fresh = {key: value for key, value in heard.items() if value["heard"] is not None}
        if not any(value["slots"] is not None for value in fresh.values()):
            # A priority for the whole universe: the highest has the say, and its sources are merged highest level first.
            top = max(value["priority"] for value in fresh.values())
            if fresh[source]["priority"] < top:
                return None
            levels = fresh[source]["levels"]
            for key, value in fresh.items():
                if key != source and value["priority"] == top:
                    other = value["levels"]
                    if len(other) > len(levels):
                        levels = levels + bytes(len(other) - len(levels))
                    levels = bytes(map(max, levels, other + bytes(len(levels) - len(other))))
            return levels
        runs = self._plan(universe, fresh)
        if not any(source in drivers for _, _, drivers in runs):
            return None
        size = max(len(value["levels"]) for value in fresh.values())
        out = bytearray(size)
        for start, end, drivers in runs:
            if start >= size:
                break
            if not drivers:
                continue    # nobody drives these slots: they stay at zero
            end = min(end, size)
            parts = [fresh[key]["levels"][start:end].ljust(end - start, b"\0") for key in drivers]
            out[start:end] = parts[0] if len(parts) == 1 else bytes(map(max, *parts))
        return bytes(out)

    def _plan(self, universe, fresh):
        """Which sources drive which slots of a universe where some source sends a priority per slot:
        runs of (first slot, slot after the last, the sources at the top priority there). Worked out
        again only when a source comes or goes or what it says of priorities changes: levels come
        forty times a second, priorities seldom change."""
        said = tuple(sorted((key, value["priority"], value["slots"]) for key, value in fresh.items()))
        known = self.plans.get(universe)
        if known and known[0] == said:
            return known[1]

        def priority(value, slot):
            if value["slots"] is None:
                return max(value["priority"], 1)    # a universe priority of 0 still drives, below everything that does
            return value["slots"][slot] if slot < len(value["slots"]) else 0    # slots it says nothing of it does not drive

        runs = []
        for slot in range(512):
            ranks = [(priority(value, slot), key) for key, value in fresh.items()]
            top = max(rank for rank, _ in ranks)
            drivers = tuple(sorted(key for rank, key in ranks if rank == top)) if top > 0 else ()
            if runs and runs[-1][2] == drivers:
                runs[-1][1] = slot + 1
            else:
                runs.append([slot, slot + 1, drivers])
        runs = [tuple(run) for run in runs]
        self.plans[universe] = (said, runs)
        return runs

    def _release(self, key):
        """Passes on what was held for a synchronisation that has come."""
        held = self.held.pop(key, {})
        for universe, (levels, since) in sorted(held.items()):
            self._send(universe, levels, since)
        return bool(held)

    def tick(self, now):
        """Passes on what has waited too long for a synchronisation that does not come."""
        for key in list(self.held):
            late = {universe: entry for universe, entry in self.held[key].items() if now - entry[1] > HELD_AT_MOST}
            for universe in late:
                del self.held[key][universe]
            if not self.held[key]:
                del self.held[key]
            for universe, (levels, since) in sorted(late.items()):
                self._send(universe, levels, since)

    def _send(self, universe, levels, now):
        sequence = self.sequence.get(universe, 0) % 255 + 1
        self.sequence[universe] = sequence
        try:
            if not self.holding:
                self.out.sendto(artdmx(universe, sequence, whole(levels)), self.to)    # whole: Unreal reads nothing less
        except OSError:
            return False
        self.passed += 1
        self._note(universe, now, None, None, None, bytes(levels))
        trace = self.trace
        if trace and trace[0] == universe:
            points = trace[2]
            sample = tuple(levels[slot - 1] if slot <= len(levels) else 0 for slot in trace[1])
            if not points or points[-1][0] != now or points[-1][1] != sample:
                points.append((now, sample))
            while points and now - points[0][0] > TRACE_SECONDS:
                points.popleft()
        if self.told:
            self._tell(universe, levels)
        if self.recording:
            try:
                self.recording.write(now - self.record_started, universe, bytes(levels))
            except OSError as error:
                self.record_error = str(error)
                self.recording = None
        return True

    def handle_psn(self, data, now, sender=("", 0)):
        """Passes one PosiStageNet datagram on to the visualizer as it came, and notes its trackers."""
        if sender[0] == "127.0.0.1" and sender[1] == self.out.getsockname()[1]:
            return False    # our own, come back
        packet = psn.parse(data)
        if not packet:
            self.psn_other += 1
            return False
        try:
            self.out.sendto(data, self.psn_to)
        except OSError:
            return False
        self.psn_passed += 1
        if packet["kind"] == "info":
            self.psn_systems[sender[0]] = (packet["system"], now)
        for number, tracker in packet["trackers"].items():
            row = self.psn_seen.setdefault(number, {"name": "", "position": None, "heard": None, "packets": 0, "since": now, "rate": 0.0, "source": sender[0]})
            if packet["kind"] == "info":
                row["name"] = tracker.get("name", "")
            elif "position" in tracker:
                row.update(position=tracker["position"], heard=now, source=sender[0])
                row["packets"] += 1
        return True

    def _psn_snapshot(self, now):
        trackers = []
        for number in sorted(self.psn_seen):
            row = self.psn_seen[number]
            elapsed = now - row["since"]
            if elapsed >= 0.4:
                row["rate"] = row["packets"] / elapsed
                row["packets"] = 0
                row["since"] = now
            if row["heard"] is None or now - row["heard"] > SOURCE_TIMEOUT:
                continue
            trackers.append({"id": number, "name": row["name"], "position": [round(value, 3) for value in row["position"]],
                             "rate": round(row["rate"], 1), "source": row["source"]})
        systems = [{"address": address, "name": name} for address, (name, heard) in sorted(self.psn_systems.items()) if now - heard <= 5.0]
        group, port = self.psn_from
        return {"group": group, "port": port, "trackers": trackers, "systems": systems, "passed": self.psn_passed, "other": self.psn_other}

    def _note(self, universe, now, address, name, priority, passed_levels, per_address=False):
        """Keeps what the monitor shows of a universe: who sends it, how often, and what was last passed on."""
        row = self.seen.get(universe)
        if row is None:
            row = self.seen[universe] = {"packets": 0, "since": now, "rate": 0.0, "levels": b"", "changed": now, "sources": {},
                                         "history": collections.deque(maxlen=HISTORY_SECONDS)}
        if address is not None:
            row["packets"] += 1
            row["sources"][address] = {"name": name or "", "priority": priority, "heard": now, "per_address": per_address}
        if passed_levels is not None and passed_levels != row["levels"]:
            row["levels"] = passed_levels
            row["changed"] = now

    # ----------------------------------------------------------------------- monitor and orders

    def set_trace(self, universe, slots):
        """Starts keeping the levels of some slots of a universe as every packet sets them, or with
        no slots stops. The same universe and slots again keep what was kept."""
        slots = tuple(sorted({slot for slot in slots or () if isinstance(slot, int) and not isinstance(slot, bool) and 1 <= slot <= 512}))[:TRACE_SLOTS]
        if not universe or not slots:
            self.trace = None
        elif not self.trace or self.trace[:2] != (universe, slots):
            self.trace = (universe, slots, collections.deque())

    def set_tell(self, order):
        """Whoever listens on a port of this computer is told when some slots change: {"port", "slots":
        [[universe, slot from 1], ...]}, as datagrams {"dmx": [[universe, slot, level], ...]}, first
        with each as it stands. With "learn" true also of any slot that moves far, {"learned":
        [universe, slot, level]}: for finding out which fader somebody has their hand on. With
        "timecode" true also of Art-Net timecode as it comes: {"timecode": [hours, minutes, seconds, frames, rate]}."""
        if not isinstance(order, dict) or not isinstance(order.get("port"), int) or not 0 < order["port"] < 65536:
            self.told = None
            return
        slots = {}
        for entry in order.get("slots", []) if isinstance(order.get("slots"), list) else []:
            if isinstance(entry, list) and len(entry) == 2 and all(isinstance(part, int) for part in entry) and 1 <= entry[1] <= 512:
                slots.setdefault(entry[0], {})[entry[1]] = None
        learning = {universe: row["levels"] for universe, row in self.seen.items()} if order.get("learn") is True else None
        self.told = {"to": ("127.0.0.1", order["port"]), "slots": slots, "learn": learning, "timecode": order.get("timecode") is True}
        for universe in slots:
            row = self.seen.get(universe)
            if row and row["levels"]:
                self._tell(universe, row["levels"])

    def set_own(self, order):
        """What to pass by as Openviz's own ("own" among the orders)."""
        try:
            self.own = (bytes.fromhex(order["source"]), (order["address"], order["port"]))
        except (TypeError, KeyError, ValueError):
            self.own = None

    def _tell(self, universe, levels):
        told = self.told
        news = []
        for slot, before in told["slots"].get(universe, {}).items():
            level = levels[slot - 1] if slot <= len(levels) else 0
            if level != before:
                told["slots"][universe][slot] = level
                news.append([universe, slot, level])
        message = {"dmx": news} if news else {}
        if told["learn"] is not None:
            base = told["learn"].setdefault(universe, levels)    # a universe first heard now: as it stands
            if base != levels:
                most, slot = max(((abs(level - (base[at] if at < len(base) else 0)), at + 1) for at, level in enumerate(levels)), default=(0, 0))
                if most >= 40:
                    message["learned"] = [universe, slot, levels[slot - 1]]
        if message:
            try:
                self.out.sendto(json.dumps(message).encode(), told["to"])
            except OSError:
                pass

    def snapshot(self, now, watch=None):
        """What is arriving, as plain data for the monitor file.

        universes: for each one heard in the last few seconds, its number, packets a second, the
        number of slots above zero in what was passed on, seconds since that last changed, and
        who sends it (address, sACN source name and priority), and its packet rate second by
        second over the last two minutes ("history", oldest first; seconds it was not heard are 0).
        With `watch`, that universe's levels as passed on are included; with a trace set, its slots'
        levels over the last 30 seconds ("trace": {"universe", "slots", "points": [[seconds before
        now, level, ...]]}).
        """
        rows = []
        tick = self.history_at is None or now - self.history_at >= 1.0
        if tick:
            self.history_at = now
        for universe in sorted(self.seen):
            row = self.seen[universe]
            elapsed = now - row["since"]
            if elapsed >= 0.4:
                row["rate"] = row["packets"] / elapsed
                row["packets"] = 0
                row["since"] = now
            if tick:
                row["history"].append(round(row["rate"], 1) if row["sources"] else 0.0)
            row["sources"] = {address: source for address, source in row["sources"].items() if now - source["heard"] <= SOURCE_TIMEOUT}
            if not row["sources"]:
                continue    # nobody is sending it any more
            rows.append({"universe": universe, "rate": round(row["rate"], 1), "slots_in_use": sum(1 for level in row["levels"] if level),
                         "still_for": round(now - row["changed"], 1),
                         "sources": [{"address": address, "name": source["name"], "priority": source["priority"], "per_address": source.get("per_address", False)}
                                     for address, source in sorted(row["sources"].items())],
                         "synchronised": self._synchronised(universe, now), "history": list(row["history"])})
        state = {"protocol": self.protocol, "interface": self.interface, "universes": rows, "passed": self.passed, "other": self.other,
                 "recording": None}
        if self.recording:
            state["recording"] = {"file": os.path.basename(self.recording.path), "seconds": round(now - self.record_started, 1),
                                  "universes": len(self.recording.universes), "frames": self.recording.frames}
        if self.record_error:
            state["record_error"] = self.record_error
        if self.holding:
            state["held_back"] = True
        if watch and watch in self.seen:
            state["watch"] = {"universe": watch, "levels": list(self.seen[watch]["levels"])}
        if self.trace:
            universe, slots, points = self.trace
            while points and now - points[0][0] > TRACE_SECONDS:
                points.popleft()
            state["trace"] = {"universe": universe, "slots": list(slots), "points": [[round(at - now, 3), *sample] for at, sample in points]}
        if self.psn_from:
            state["psn"] = self._psn_snapshot(now)
        return state

    def _synchronised(self, universe, now):
        """Whether a universe's levels wait for a synchronisation that is coming."""
        if self.protocol == "sacn":
            return any(value["sync"] and now - self.synced.get(("sacn", value["sync"]), -1e9) <= SOURCE_TIMEOUT
                       for value in self.sources.get(universe, {}).values() if value["heard"] is not None and now - value["heard"] <= SOURCE_TIMEOUT)
        return any(now - self.synced.get(("artnet", address), -1e9) <= ARTSYNC_TIMEOUT for address in self.seen.get(universe, {}).get("sources", {}))

    def hold(self, on, now):
        """Stops passing on what arrives, or starts again: with everything as it stands, so that the
        console's look is back at once and not when each universe is next sent."""
        if self.holding and not on:
            self.holding = False
            for universe, row in list(self.seen.items()):
                if row["sources"] and row["levels"]:
                    self._send(universe, row["levels"], now)
        self.holding = bool(on)

    def capture(self, path, now):
        """What is arriving at this moment, every universe that is being sent, as a recording of one look."""
        if not path or path == self.captured:
            return
        self.captured = path
        try:
            writer = dmx_record.Writer(path)
            for universe, row in sorted(self.seen.items()):
                if row["levels"] and any(now - source["heard"] <= SOURCE_TIMEOUT for source in row["sources"].values()):
                    writer.write(0.0, universe, row["levels"])
            writer.close()
        except OSError as error:
            self.record_error = str(error)

    def record(self, path, now=None):
        """Starts recording what is passed on into `path`, or with None finishes the recording in hand."""
        if self.recording and (path is None or path != self.recording.path):
            try:
                self.recording.close()
            except OSError as error:
                self.record_error = str(error)
            self.recording = None
        if path and not self.recording:
            try:
                self.recording = dmx_record.Writer(path)
                self.record_started = time.monotonic() if now is None else now
                self.record_error = ""
            except OSError as error:
                self.record_error = str(error)

    def run(self, keep_going, poll=0.25, monitor=None, control=None):
        orders = {}
        orders_stamp = None
        tell = None
        next_report = 0.0
        while keep_going(orders):
            ready = select.select(self.sockets + ([self.psn_socket] if self.psn_socket else []), [], [], poll)[0]
            now = time.monotonic()
            seen = set()    # a datagram for a group reaches every socket here; pass it on once
            for sock in ready:
                while True:
                    try:
                        data, sender = sock.recvfrom(2048)
                    except BlockingIOError:
                        break
                    if sock is self.psn_socket:
                        self.handle_psn(data, now, sender)
                        continue
                    if len(self.sockets) > 1:
                        key = (data[22:38], data[111:115] if len(data) >= 126 else data[40:47], data[125:126])    # source, sequence and universe, or a sync's; the START code
                        if key in seen:
                            continue
                        seen.add(key)
                    self.handle(data, now, sender)
            self.tick(now)
            if control:
                try:
                    stamp = os.stat(control).st_mtime_ns
                    if stamp != orders_stamp:
                        with open(control, encoding="utf-8") as handle:
                            read = json.load(handle)
                        orders = read if isinstance(read, dict) else {}
                        orders_stamp = stamp
                        wanted = orders.get("record")
                        self.record(wanted if isinstance(wanted, str) and wanted else None, now)
                        watch, trace = orders.get("watch"), orders.get("trace")
                        self.set_trace(watch if isinstance(watch, int) else None, trace if isinstance(trace, list) else None)
                        if orders.get("tell") != tell:
                            tell = orders.get("tell")
                            self.set_tell(tell)
                        self.set_own(orders.get("own"))
                        self.capture(orders.get("capture") if isinstance(orders.get("capture"), str) else None, now)
                except (OSError, ValueError):
                    pass    # no orders, or half-written ones: carry on as before
                player = orders.get("hold_back")
                self.hold(isinstance(player, int) and not isinstance(player, bool) and alive(player), now)
            if monitor and now >= next_report:
                next_report = now + 0.5
                watch = orders.get("watch")
                try:
                    with open(monitor + ".part", "w", encoding="utf-8") as handle:
                        json.dump(dict(self.snapshot(now, watch if isinstance(watch, int) else None), written=time.time()), handle)
                    os.replace(monitor + ".part", monitor)
                except OSError:
                    pass


def alive(pid):
    return oslayer.process_alive(pid)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--protocol", choices=("sacn", "artnet"), default="sacn", help="what the console sends (default sacn)")
    p.add_argument("--interface", required=True, help="this computer's address on the lighting network")
    p.add_argument("--universes", type=int, default=64, help="sACN: listen for universes 1 to this (default 64)")
    p.add_argument("--while-pid", type=int, help="stop when the process with this id is gone")
    p.add_argument("--parent-pid", type=int, help="keep going while this process lives, whatever --while-pid says")
    p.add_argument("--monitor", help="write what is arriving to this file, twice a second")
    p.add_argument("--control", help="read orders from this file")
    p.add_argument("--psn", metavar="GROUP:PORT", help="also hear PosiStageNet there (the group empty for this computer's own address only)")
    p.add_argument("--psn-to", type=int, default=PSN_TO_PORT, help=f"pass PosiStageNet on to this port on 127.0.0.1 (default {PSN_TO_PORT})")
    p.add_argument("--listen-port", type=int, help=argparse.SUPPRESS)    # for the tests
    p.add_argument("--to-port", type=int, default=ARTNET_PORT, help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    psn_from = None
    if args.psn:
        group, _, port = args.psn.rpartition(":")
        try:
            psn_from = (group, int(port))
        except ValueError:
            print(f"error: --psn wants GROUP:PORT, not {args.psn}", file=sys.stderr)
            return 1
    try:
        relay = Relay(args.interface, max(1, min(args.universes, 2000)), args.listen_port, ("127.0.0.1", args.to_port), args.protocol,
                      psn_from, ("127.0.0.1", args.psn_to))
    except OSError as error:
        what = ("sACN" if args.protocol == "sacn" else "Art-Net") + (" and PosiStageNet" if psn_from else "")
        print(f"error: cannot listen for {what} on {args.interface}: {error}", file=sys.stderr)
        return 1
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(True))

    def keep_going(orders):
        if stop:
            return False
        served = orders.get("while_pid") if isinstance(orders.get("while_pid"), int) else args.while_pid
        if args.parent_pid is None and served is None:
            return True    # nobody to outlive: until told to stop
        return (args.parent_pid is not None and alive(args.parent_pid)) or (served is not None and alive(served))

    print("READY", flush=True)
    try:
        relay.run(keep_going, monitor=args.monitor, control=args.control)
    except KeyboardInterrupt:
        pass
    finally:
        relay.close()
        if args.monitor:
            try:
                os.remove(args.monitor)    # nothing is being watched any more
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
