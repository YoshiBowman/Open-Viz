#!/usr/bin/env python3
"""A show's scenes and cues, played to the visualizer without a console.

A scene is a look: the levels of every universe at one moment, captured from the console, taken out
of a recording, or made from the fixtures' own files (every dimmer full, or dark). A cue brings a
scene in over a time; cues run in the order of their numbers, on Go or by themselves a set time
after the one before. They are kept beside the show in "<show>.cues.json":

  {"scenes": [{"id": "scene-1", "name", "from", "levels": "<the checksum of its levels>"}],
   "cues": [{"id": "cue-1", "number": 1.0, "name", "scene": "scene-1", "fade": 3.0, "follow": null}],
   "loop": false,
   "schedule": [{"id": "event-1", "time": "19:30", "days": [0, ... 6], "action": "start", "cue": "", "on": true}],
   "timeline": {...}}    (timeline.py: the cues along a song)

The levels themselves are in "<show>.levels.json", {checksum: {"3": "<base64 of the zlib-packed
levels>"}}: whole rigs of them, and never changed once written, so that undoing a change to the
list (which keeps the small file as it was, many times over) finds the levels it speaks of.

What fades and what jumps is the core's to say (vizcore_inspect --channels): intensity, position
and colour mixing run from one level to the next, the bytes of a 16-bit channel as one number;
wheels, shutters and control channels jump as the fade begins, or a cue would show everything
between two gobos.

Engine is the whole of it, without a clock or a network of its own: it is told the time and answers
with the universes that changed. Player runs one in real time and sends Art-Net to the visualizer;
export() runs one as fast as it will go into a recording (dmx_record.py), which can then be rendered
to video.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import socket
import sys
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import dmx_record  # noqa: E402
import sun  # noqa: E402
from dmx_packets import ARTNET_PORT, artdmx, whole  # noqa: E402

RATE = 40.0              # looks a second while something fades: what a console sends
KEEP_ALIVE = 1.0         # what holds still is said again this often
RELEASE = 2.0            # seconds a release takes unless told otherwise
LONGEST_FADE = 3600.0
MOST_SCENES, MOST_CUES, MOST_EVENTS = 500, 1000, 50
MOST_UNUSED = 60         # levels no scene speaks of any more that are kept for undo (which goes back 50 steps)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


class CueError(ValueError):
    """Something about a scene, a cue or the schedule that is not right, in the page's words."""


# ----------------------------------------------------------------------------------- what is kept

def pack_levels(levels):
    """{universe: bytes} as the cues file keeps it."""
    return {str(universe): base64.b64encode(zlib.compress(bytes(levels[universe])[:512], 9)).decode("ascii") for universe in sorted(levels)}


def unpack_levels(packed):
    """The other way. Universes that are not as they should be are left out."""
    out = {}
    for key, text in packed.items() if isinstance(packed, dict) else ():
        try:
            universe = int(key)
            unpacker = zlib.decompressobj()
            data = unpacker.decompress(base64.b64decode(text, validate=True), 513)
        except (ValueError, TypeError, zlib.error):
            continue
        if 0 < universe <= 0x7FFF and 0 < len(data) <= 512:
            out[universe] = data
    return out


def read_store(path):
    """The levels kept for a show, {checksum: levels as pack_levels writes them}."""
    try:
        with open(path, encoding="utf-8") as handle:
            kept = json.load(handle)
    except (OSError, ValueError):
        return {}
    return {key: packed for key, packed in kept.items() if isinstance(packed, dict)} if isinstance(kept, dict) else {}


def keep_levels(path, levels, used=()):
    """Adds a scene's levels to a show's store and returns their checksum. Of what is not in `used`
    (the checksums the show's scenes speak of) only the newest are kept."""
    packed = pack_levels(levels)
    key = hashlib.sha1(json.dumps(packed, sort_keys=True).encode("ascii")).hexdigest()[:20]
    store = read_store(path)
    store.pop(key, None)
    unused = [old for old in store if old not in used]
    for old in unused[:max(len(unused) - MOST_UNUSED, 0)]:
        del store[old]
    store[key] = packed    # the newest last
    with open(path + ".part", "w", encoding="utf-8") as handle:
        json.dump(store, handle)
    os.replace(path + ".part", path)
    return key


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise CueError(what)
    return float(value)


def _name(value, what, may_be_empty=False):
    if not isinstance(value, str) or len(value) > 80 or any(ord(ch) < 32 for ch in value) or not (value.strip() or may_be_empty):
        raise CueError(f"{what} can be up to 80 characters.")
    return value.strip()


def check_cue(entry, scenes):
    """A cue's fields, checked and tidied. `scenes` are the ids there are."""
    if entry.get("scene") not in scenes:
        raise CueError("Choose one of the show's scenes for the cue.")
    follow = entry.get("follow")
    return {"number": round(_number(entry.get("number"), 0.001, 99999, "A cue's number is from 0.001 to 99999."), 3),
            "name": _name(entry.get("name", ""), "Cue names", may_be_empty=True),
            "scene": entry["scene"],
            "fade": round(_number(entry.get("fade", 3.0), 0, LONGEST_FADE, "A fade takes from 0 seconds to an hour."), 2),
            "follow": None if follow is None else round(_number(follow, 0, 86400, "A cue follows after 0 seconds to a day, or on Go."), 2)}


def check_event(entry, cues):
    """One entry of the schedule, checked and tidied. `cues` are the ids there are."""
    clock = entry.get("time")
    if not isinstance(clock, str) or not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", clock.strip()):
        raise CueError("Enter a time of day such as 19:30.")
    hour, minute = clock.strip().split(":")
    days = entry.get("days", list(range(7)))
    if not isinstance(days, list) or any(isinstance(day, bool) or not isinstance(day, int) or not 0 <= day <= 6 for day in days) or not days:
        raise CueError("Choose at least one day.")
    if entry.get("action", "start") not in ("start", "play", "release"):
        raise CueError("The schedule can start the cues, play the timeline, or release them.")
    if entry.get("cue", "") not in ("", *cues):
        raise CueError("That cue is not in the show.")
    if not isinstance(entry.get("on", True), bool):
        raise CueError("A scheduled time is on or off.")
    if entry.get("sun", "") not in ("", "sunrise", "sunset"):
        raise CueError("A scheduled time is a time of day, sunrise or sunset.")
    dates = [entry.get(key, "") for key in ("from", "to")]
    for date in dates:
        try:
            if date != "":
                time.strptime(date, "%Y-%m-%d")
        except (TypeError, ValueError):
            raise CueError("Enter a date, or leave it empty for every day.") from None
    if all(dates) and dates[0] > dates[1]:
        raise CueError("The first day of a scheduled time is after its last.")
    return {"time": f"{int(hour):02d}:{minute}", "sun": entry.get("sun", ""), "offset": int(_number(entry.get("offset", 0), -720, 720, "Up to twelve hours before or after the sun.")), "from": dates[0], "to": dates[1], "days": sorted(set(days)), "action": entry.get("action", "start"), "cue": entry.get("cue", ""), "on": entry.get("on", True)}


def read_file(kept):
    """What a cues file holds, as it is used: entries that are not as they should be left out, and
    the cues in the order of their numbers."""
    kept = kept if isinstance(kept, dict) else {}

    def entries(key, pattern, most):
        listed = kept.get(key)
        seen = set()
        for entry in listed[:most] if isinstance(listed, list) else ():
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and re.fullmatch(pattern, entry["id"]) and entry["id"] not in seen:
                seen.add(entry["id"])
                yield entry

    out = {"scenes": [], "cues": [], "loop": kept.get("loop") is True, "schedule": []}
    for entry in entries("scenes", r"scene-\d{1,6}", MOST_SCENES):
        try:
            row = {"id": entry["id"], "name": _name(entry.get("name"), "Scene names"), "from": _name(entry.get("from", ""), "", True)}
        except CueError:
            continue
        if isinstance(entry.get("levels"), str) and re.fullmatch(r"[0-9a-f]{20}", entry["levels"]):
            out["scenes"].append(dict(row, levels=entry["levels"]))
    scenes = {row["id"] for row in out["scenes"]}
    for entry in entries("cues", r"cue-\d{1,6}", MOST_CUES):
        try:
            out["cues"].append(dict(check_cue(entry, scenes), id=entry["id"]))
        except CueError:
            continue
    out["cues"].sort(key=lambda row: row["number"])
    cues = {row["id"] for row in out["cues"]}
    for entry in entries("schedule", r"event-\d{1,6}", MOST_EVENTS):
        try:
            out["schedule"].append(dict(check_event(entry, cues), id=entry["id"]))
        except CueError:
            continue
    out["schedule"].sort(key=lambda row: row["time"])
    return out


def next_id(rows, kind):
    return f"{kind}-{max((int(row['id'].split('-')[1]) for row in rows), default=0) + 1}"


# ------------------------------------------------------------------------------- the rig's channels

class Rig:
    """What the core says of a rig's slots (vizcore_inspect --channels): what each holds when
    nothing is programmed, the same with every dimmer full, and which run in a fade."""

    def __init__(self, text=""):
        self.home = {}      # universe -> 512 levels
        self.full = {}
        self.fading = []    # one entry a channel: ((universe, slot from 0), ...), most significant byte first
        for line in text.splitlines():
            parts = line.split("\t")
            try:
                if parts[0] == "frame" and len(parts) == 6:
                    start = self._start(parts)
                    for levels, into in ((bytes.fromhex(parts[4]), self.home), (bytes.fromhex(parts[5]), self.full)):
                        for offset, level in enumerate(levels):
                            universe, slot = self._at(start, offset)
                            into.setdefault(universe, bytearray(512))[slot] = level
                elif parts[0] == "fades" and len(parts) == 5:
                    start = self._start(parts)
                    for channel in parts[4].split(","):
                        self.fading.append(tuple(self._at(start, int(offset) - 1) for offset in channel.split("+")))
            except ValueError:
                continue

    @staticmethod
    def _start(parts):
        universe, address = int(parts[2]), int(parts[3])
        if universe <= 0 or not 1 <= address <= 512:
            raise ValueError
        return (universe - 1) * 512 + address - 1

    @staticmethod
    def _at(start, offset):
        return (start + offset) // 512 + 1, (start + offset) % 512


# ------------------------------------------------------------------------------------- the engine

class Engine:
    """Runs a show's cues. It is told the time by whoever runs it, in seconds of any clock that
    does not go back, and answers with what changed; nothing happens between two calls of step()."""

    def __init__(self, rig, cues, scenes, loop=False):
        self.rig = rig
        self.now = {universe: bytearray(levels) for universe, levels in rig.home.items()}    # begins as the rig at rest, so that heads do not swing in from an end stop
        self.at = None           # the cue that is running or came in last, by id
        self.at_number = 0.0     # and its number, which says where the list goes on should it be taken out
        self.began = 0.0         # when it began
        self.fade = None         # {"began", "length", "moves": [(places, from, to)]}
        self.releasing = False
        self.done = False        # released, and dark
        self.changed = set(self.now)
        self.set_cues(cues, scenes, loop)

    def set_cues(self, cues, scenes, loop=False):
        """The list as it now is; one that is being changed while it runs goes on from where it stands."""
        self.cues = sorted(cues, key=lambda cue: cue["number"])
        self.scenes = scenes     # id -> {universe: levels}
        self.loop = loop

    def cue(self, ident):
        return next((cue for cue in self.cues if cue["id"] == ident), None)

    def _place(self):
        """Where in the list it stands: None before the first Go; -1 where all that is left comes after."""
        if self.at is None:
            return None
        found = next((index for index, cue in enumerate(self.cues) if cue["id"] == self.at), None)
        return found if found is not None else sum(1 for cue in self.cues if cue["number"] <= self.at_number) - 1

    def next_cue(self):
        """What Go brings in, or None at the end of a list that does not loop."""
        if not self.cues:
            return None
        place = self._place()
        if place is None:
            return self.cues[0]
        if place + 1 < len(self.cues):
            return self.cues[place + 1]
        return self.cues[0] if self.loop else None

    def go(self, now):
        cue = self.next_cue()
        return self.start(cue["id"], now) if cue else None

    def back(self, now):
        """The cue before the present one, brought in over its own fade."""
        place = self._place()
        if not self.cues or place is None:
            return None
        if place <= 0 and not self.loop:
            return self.start(self.cues[0]["id"], now)    # nothing before it: the first again
        return self.start(self.cues[place - 1]["id"], now)

    def start(self, ident, now):
        cue = self.cue(ident)
        if cue is None:
            return None
        self.at, self.at_number, self.began, self.releasing, self.done = ident, cue["number"], now, False, False
        self._fade_to(self.scenes.get(cue["scene"], {}), cue["fade"], now)
        return cue

    def release(self, now, seconds=RELEASE):
        """Lets go: every dimmer fades out and the rig comes to rest; then it is done."""
        self.at, self.releasing = None, True
        self._fade_to(self.rig.home, seconds, now)

    def _fade_to(self, target, length, now):
        # A universe the scene says nothing of stays as it is. What jumps, jumps now; what fades is
        # noted with where it comes from and where it goes, and only that is worked out from here on.
        self._run(now)    # as far as the fade it interrupts had come
        target = {universe: whole(bytes(levels)) for universe, levels in target.items()}
        moves, fading = [], set()
        for places in self.rig.fading:
            if any(universe not in target for universe, _ in places):
                continue
            start = end = 0
            for universe, slot in places:
                current = self.now.get(universe)
                start = start << 8 | (current[slot] if current else 0)
                end = end << 8 | target[universe][slot]
            if start != end:
                moves.append((places, start, end))
                fading.update(places)
        for universe, levels in target.items():
            current = self.now.setdefault(universe, bytearray(512))
            for slot in range(512):
                if current[slot] != levels[slot] and (universe, slot) not in fading:
                    current[slot] = levels[slot]
                    self.changed.add(universe)
        self.fade = {"began": now, "length": max(0.0, length), "moves": moves}

    def _run(self, now):
        fade = self.fade
        if not fade:
            return
        share = 1.0 if fade["length"] <= 0 else min(max((now - fade["began"]) / fade["length"], 0.0), 1.0)
        for places, start, end in fade["moves"]:
            value = round(start + (end - start) * share)
            for universe, slot in reversed(places):
                current = self.now[universe]
                if current[slot] != value & 0xFF:
                    current[slot] = value & 0xFF
                    self.changed.add(universe)
                value >>= 8
        if share >= 1.0:
            self.fade = None

    def step(self, now):
        """The universes that changed since the last call, as {universe: 512 levels}. Brings in what
        follows by itself first; a chain of cues that follow at once is run through once, not for ever."""
        endless = self.loop and not any(cue["follow"] is None or cue["follow"] > 0 for cue in self.cues)
        for _ in range(0 if endless else len(self.cues) + 1):
            cue = self.cue(self.at)
            if self.releasing or cue is None or cue["follow"] is None or now - self.began < cue["follow"]:
                break
            due = self.began + cue["follow"]
            if not self.go(due):    # from when it was due, so that a list that runs by itself keeps time
                break
        self._run(now)
        if self.releasing and not self.fade:
            self.releasing, self.done = False, True
        changed, self.changed = self.changed, set()
        return {universe: bytes(self.now[universe]) for universe in changed}

    def state(self, now):
        """For the page: which cue is in, how far its fade has come (0 to 1), and what Go brings."""
        cue = self.cue(self.at)
        following = self.next_cue()
        faded = 1.0
        if self.fade and self.fade["length"] > 0:
            faded = min(max((now - self.fade["began"]) / self.fade["length"], 0.0), 1.0)
        state = {"cue": self.at, "next": following["id"] if following else None, "releasing": self.releasing, "faded": round(faded, 3)}
        if cue and cue["follow"] is not None and following:
            state["follows_in"] = round(max(cue["follow"] - (now - self.began), 0.0), 1)
        return state


class Player(threading.Thread):
    """An engine in real time, sending what changes to `to` as Art-Net."""

    def __init__(self, engine, to=("127.0.0.1", ARTNET_PORT), ended=None, tell=None):
        super().__init__(daemon=True)
        self.engine = engine
        self.to = to
        self.ended = ended        # called when it is over, from this thread
        self.tell = tell          # called with each view a timeline comes to, from this thread
        self.sent = 0
        self._lock = threading.Lock()
        self._halt = threading.Event()

    def ask(self, what, *arguments):
        """go, back, start (a cue's id), release or set_cues, as Engine has them, or what a Timeline
        has (play, pause, seek, set_timeline). What came of it."""
        with self._lock:
            now = (time.monotonic(),) if what not in ("set_cues", "set_timeline") else ()
            order = {"start": lambda ident: self.engine.start(ident, *now), "release": lambda seconds=RELEASE: self.engine.release(*now, seconds),
                     "play": lambda at=None, wait=0.0: self.engine.play(at, now[0] + wait)}    # the tape starts `wait` seconds from now
            return order[what](*arguments) if what in order else getattr(self.engine, what)(*arguments, *now)

    def state(self):
        with self._lock:
            return self.engine.state(time.monotonic())

    def stop(self):
        """At once, leaving the last look where it is."""
        self._halt.set()
        if threading.current_thread() is not self:
            self.join(timeout=5)

    def run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sequence, said = {}, {}
        try:
            while not self._halt.is_set():
                began = time.monotonic()
                with self._lock:
                    changed = self.engine.step(began)
                    done = self.engine.done
                    views = self.engine.take_views() if self.tell and hasattr(self.engine, "take_views") else ()
                    for universe, levels in self.engine.now.items():
                        if universe not in changed and began - said.get(universe, -1e9) >= KEEP_ALIVE:
                            changed[universe] = bytes(levels)
                for universe, levels in changed.items():
                    sequence[universe] = sequence.get(universe, 0) % 255 + 1
                    try:
                        sock.sendto(artdmx(universe, sequence[universe], levels), self.to)
                    except OSError:
                        continue
                    said[universe] = began
                    self.sent += 1
                for view in views:
                    self.tell(view)
                if done:
                    break
                self._halt.wait(max(1.0 / RATE - (time.monotonic() - began), 0.001))
        finally:
            sock.close()
            if self.ended:
                self.ended()


def export(rig, cues, scenes, path, hold=5.0, rate=RATE):
    """The list from its first cue to its last as a recording: each cue lasts until the next
    follows it, or where the next waits for a Go, `hold` seconds once it is in. Returns what
    dmx_record.summary says of it."""
    if not cues:
        raise CueError("Add a cue first.")
    timed = [dict(cue, follow=cue["follow"] if cue["follow"] is not None else cue["fade"] + hold) for cue in sorted(cues, key=lambda cue: cue["number"])]
    length = sum(cue["follow"] for cue in timed)
    if length > dmx_record.LONGEST:
        raise CueError("The cues last longer than four hours together.")
    engine = Engine(rig, timed, scenes)
    writer = dmx_record.Writer(path)
    try:
        engine.go(0.0)
        for frame in range(int(math.ceil(length * rate)) + 1):
            now = min(frame / rate, length)
            for universe, levels in sorted(engine.step(now).items()):
                writer.write(now, universe, levels)
        for universe, levels in sorted(engine.now.items()):
            writer.write(length, universe, bytes(levels), force=True)
    finally:
        writer.close()
    return dmx_record.summary(path)


def moment_of(entry, noon, place=None):
    """When an entry of the schedule falls on a day (a time.localtime about its noon), in seconds since
    1970; None if not on that day, or if it goes by the sun and nobody has said where (`place`: latitude, longitude)."""
    date = time.strftime("%Y-%m-%d", noon)
    if noon.tm_wday not in entry["days"] or (entry["from"] and date < entry["from"]) or (entry["to"] and date > entry["to"]):
        return None
    if entry["sun"]:
        found = sun.times(noon, *place) if place else None
        return found[entry["sun"] == "sunset"] + entry["offset"] * 60 if found else None
    hour, minute = (int(part) for part in entry["time"].split(":"))
    return time.mktime((noon.tm_year, noon.tm_mon, noon.tm_mday, hour, minute, 0, 0, 0, -1))


def due(schedule, before, now, place=None):
    """The entries of a schedule whose time came between two moments (time.localtime), `before`
    not counted. Days count from Monday as 0. A gap of more than a day counts as its last day."""
    first, last = time.mktime(before), time.mktime(now)
    out = []
    if last <= first:
        return out
    for entry in schedule:
        if not entry["on"]:
            continue
        for days_ago in (1, 0, -1):    # tomorrow's too: an hour before sunrise can be today
            # Noon first, then the day's own date: an hour skipped or lived twice in spring and autumn does not move the day.
            noon = time.localtime(time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 12, 0, 0, 0, 0, -1)) - days_ago * 86400)
            moment = moment_of(entry, noon, place)
            if moment is not None and first < moment <= last:
                out.append((moment, entry))
    return [entry for _, entry in sorted(out, key=lambda pair: pair[0])]
