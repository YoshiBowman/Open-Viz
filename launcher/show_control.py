#!/usr/bin/env python3
"""A show's scenes and cues, played to the visualizer without a console.

A scene is a look: the levels of every universe at one moment, captured from the console, taken out
of a recording, or made from the fixtures' own files (every dimmer full, or dark). A cue brings a
scene in over a time; cues run in the order of their numbers, on Go or by themselves a set time
after the one before. They are kept beside the show in "<show>.cues.json":

  {"scenes": [{"id": "scene-1", "name", "from", "levels": "<the checksum of its levels>"}],
   "cues": [{"id": "cue-1", "number": 1.0, "name", "scene": "scene-1", "fade": 3.0, "follow": null,
             "effect": {"scene": "scene-2", "seconds": 4.0, "shape": "smooth", "spread": 1.0, "order": "left"},
             "effects": [{"kind": "circle", "size": 12.0, "seconds": 4.0, "spread": 1.0, "order": "left", "mirrored": false,
                          "colour": "#0000ff", "who": ""}]}],
   "loop": false,
   "schedule": [{"id": "event-1", "time": "19:30", "days": [0, ... 6], "action": "start", "cue": "", "on": true}],
   "timeline": {...}}    (timeline.py: the cues along a song)

The levels themselves are in "<show>.levels.json", {checksum: {"3": "<base64 of the zlib-packed
levels>"}}: whole rigs of them, and never changed once written, so that undoing a change to the
list (which keeps the small file as it was, many times over) finds the levels it speaks of.

What fades and what jumps is the core's to say (vizcore_inspect --channels): intensity, position
and colour mixing run from one level to the next, the bytes of a 16-bit channel as one number;
wheels, shutters and control channels jump as the fade begins, or a cue would show everything
between two gobos. A cue may give intensity and position times of their own ("intensity_fade",
"position_fade": seconds, or null for the cue's fade); colour and beam take the cue's.

A cue may have an effect: for as long as it is in, the rig swings between its scene and another one, each
fixture a little later than the one before (SHAPES, ORDERS, and `spread`: how much of a wave lies across the rig).
And it may have up to six ready-made ones (MOVES: a circle, a rainbow, a chase...), each for the whole rig, one group
("who": "group:<id>") or one fixture type ("type:<spec>"). What such an effect takes of each fixture's channels is the core's
to say (vizcore_inspect --effects): one round of it, moment by moment, from the look the cue's scene has. The launcher
asks for that and hands it over with the cue ("rounds", read_rounds); each pixel of a bar has its own place in the wave.
Two looks that differ in what the heads point at make them sweep, two colours make a colour run, a look and the dark a
chase: whatever differs between the two is what moves.

Engine is the whole of it, without a clock or a network of its own: it is told the time and answers
with the universes that changed. Player runs one in real time and sends Art-Net to the visualizer,
and the same levels to the real rig where that has been switched on (dmx_out.py);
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
SHAPES = ("smooth", "step", "chase", "ramp")    # how it goes from one look to the other and back: see wave()
ORDERS = ("left", "right", "out", "back", "number", "other", "random")    # who comes first: from the audience's left, its right, the middle, the front, by patch, every other one half a round later, or anyhow
# The ready-made effects: what each is called, what it is listed under, what its size is in ("deg" to each side, or "%"), and how it usually is.
MOVES = {
    "circle": {"label": "Circle", "group": "Movement", "unit": "deg", "size": 12.0, "seconds": 4.0, "spread": 1.0, "order": "left"},
    "eight": {"label": "Figure Eight", "group": "Movement", "unit": "deg", "size": 15.0, "seconds": 6.0, "spread": 1.0, "order": "left"},
    "across": {"label": "Side to Side", "group": "Movement", "unit": "deg", "size": 20.0, "seconds": 5.0, "spread": 0.5, "order": "left"},
    "updown": {"label": "Up and Down", "group": "Movement", "unit": "deg", "size": 15.0, "seconds": 4.0, "spread": 1.0, "order": "left"},
    "ballyhoo": {"label": "Ballyhoo", "group": "Movement", "unit": "deg", "size": 30.0, "seconds": 9.0, "spread": 1.0, "order": "random"},
    "rainbow": {"label": "Rainbow", "group": "Colour", "unit": "%", "size": 1.0, "seconds": 8.0, "spread": 1.0, "order": "left"},
    "color": {"label": "To Another Colour", "group": "Colour", "unit": "%", "size": 1.0, "seconds": 4.0, "spread": 1.0, "order": "left"},
    "pulse": {"label": "Pulse", "group": "Intensity", "unit": "%", "size": 0.8, "seconds": 3.0, "spread": 1.0, "order": "left"},
    "chase": {"label": "Chase", "group": "Intensity", "unit": "%", "size": 1.0, "seconds": 2.0, "spread": 1.0, "order": "left"},
    "sparkle": {"label": "Sparkle", "group": "Intensity", "unit": "%", "size": 1.0, "seconds": 5.0, "spread": 1.0, "order": "random"},
    "zoom": {"label": "Zoom In and Out", "group": "Beam", "unit": "%", "size": 0.5, "seconds": 4.0, "spread": 1.0, "order": "left"},
}
MOST_MOVES = 6           # ready-made effects of one cue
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


def check_effect(effect, scenes):
    """A cue's effect, checked and tidied; None for none."""
    if effect is None:
        return None
    if not isinstance(effect, dict) or effect.get("scene") not in scenes:
        raise CueError("Choose the scene the effect moves to.")
    if effect.get("shape", "smooth") not in SHAPES or effect.get("order", "left") not in ORDERS:
        raise CueError("Choose how the effect moves, and in which order.")
    return {"scene": effect["scene"], "seconds": round(_number(effect.get("seconds", 4.0), 0.1, 3600, "An effect takes from 0.1 seconds to an hour for each round."), 2),
            "shape": effect.get("shape", "smooth"), "spread": round(_number(effect.get("spread", 1.0), 0, 8, "The wave across the rig is between 0 (all together) and 8 waves."), 3), "order": effect.get("order", "left")}


def check_move(entry):
    """One of a cue's ready-made effects, checked and tidied."""
    kind = entry.get("kind") if isinstance(entry, dict) else None
    if kind not in MOVES:
        raise CueError("Choose one of the ready-made effects.")
    usual = MOVES[kind]
    if entry.get("order", usual["order"]) not in ORDERS:
        raise CueError("Choose in which order the fixtures follow.")
    most, said = (90, "The size is up to 90 degrees to each side.") if usual["unit"] == "deg" else (1, "The size is up to 100%.")
    colour, who = entry.get("colour", "#0000ff"), entry.get("who", "")
    if not isinstance(colour, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
        raise CueError("Choose a colour.")
    if not isinstance(who, str) or len(who) > 400 or not (who == "" or re.match(r"(group|type):.", who)):
        raise CueError("Choose which fixtures the effect is for.")
    if not isinstance(entry.get("mirrored", False), bool):
        raise CueError("An effect is mirrored or not.")
    return {"kind": kind, "size": round(_number(entry.get("size", usual["size"]), 0.001, most, said), 4),
            "seconds": round(_number(entry.get("seconds", usual["seconds"]), 0.2, 3600, "An effect takes from 0.2 seconds to an hour for each round."), 2),
            "spread": round(_number(entry.get("spread", usual["spread"]), 0, 8, "The wave across the rig is between 0 (all together) and 8 waves."), 3),
            "order": entry.get("order", usual["order"]), "mirrored": entry.get("mirrored", False), "colour": colour.lower(), "who": who}


def check_moves(moves):
    if moves is None:
        return []
    if not isinstance(moves, list) or len(moves) > MOST_MOVES:
        raise CueError(f"A cue can have up to {MOST_MOVES} ready-made effects.")
    return [check_move(entry) for entry in moves]


def linear(colour):
    """"#ff8000" as light: red, green and blue from 0 to 1."""
    parts = [int(colour[at:at + 2], 16) / 255 for at in (1, 3, 5)]
    return [part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts]


def read_rounds(text):
    """What vizcore_inspect --effects says, {effect's name: [(places, runs, levels, (fixture, part, x, y)), ...]}: a
    channel each, its places as Rig has them, its levels at moments that divide a round evenly."""
    out, known = {}, {}
    for line in text.splitlines():
        parts = line.split("\t")
        try:
            if parts[0] != "track" or len(parts) != 11:
                continue
            start = (int(parts[3]) - 1) * 512 + int(parts[4]) - 1
            places = tuple(((start + int(offset) - 1) // 512 + 1, (start + int(offset) - 1) % 512) for offset in parts[5].split("+"))
            wide = 2 * len(places)
            if parts[10] not in known:    # fixtures that stand alike move alike: one list for all of them
                known[parts[10]] = tuple(int(parts[10][at:at + wide], 16) for at in range(0, len(parts[10]) - wide + 1, wide))
            where = (float(parts[8]), float(parts[9])) if parts[8] and parts[9] else (None, None)
        except ValueError:
            continue
        if len(known[parts[10]]) >= 2:
            out.setdefault(parts[1], []).append((places, parts[6] == "r", known[parts[10]], (parts[2], int(parts[7]), *where)))
    return out


def lateness(rows, order):
    """How much later each of some things on the stage comes, 0 to 1, in an order. rows: (a name of its own, x, y),
    the place None where it has none."""
    if order == "random":
        return [int(hashlib.sha1(str(row[0]).encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF for row in rows]
    if order == "other":
        return [index % 2 * 0.5 for index in range(len(rows))]
    axis = 2 if order == "back" else 1
    placed = [row[axis] for row in rows if row[axis] is not None]
    if order == "number" or not placed:
        return [index / max(len(rows), 1) for index in range(len(rows))]    # the last just before the first comes round again
    low, reach, out = min(placed), max(placed) - min(placed), []
    for row in rows:
        share = 0.0 if row[axis] is None or reach < 1.0 else (row[axis] - low) / reach    # the rig file's X runs to stage left, the audience's right
        out.append(1.0 - share if order == "right" else abs(share * 2 - 1) if order == "out" else share)
    return out


def wave(shape, turn):
    """How far toward the other look at a place in a round (whole numbers begin one): 0 to 1."""
    turn %= 1.0
    if shape == "step":
        return 1.0 if turn >= 0.5 else 0.0
    if shape == "chase":
        return 1.0 if turn < 0.25 else 0.0
    if shape == "ramp":
        return turn
    return 0.5 - 0.5 * math.cos(2 * math.pi * turn)


OWN_FADES = {"i": "intensity_fade", "p": "position_fade"}    # what the core calls a channel's kind, and the cue's time for it


def fade_length(cue):
    """How long until a cue is in: the longest of its times."""
    return max(cue["fade"], *(cue.get(key) or 0.0 for key in OWN_FADES.values()))


def check_cue(entry, scenes):
    """A cue's fields, checked and tidied. `scenes` are the ids there are."""
    if entry.get("scene") not in scenes:
        raise CueError("Choose one of the show's scenes for the cue.")
    follow = entry.get("follow")
    return {"number": round(_number(entry.get("number"), 0.001, 99999, "A cue's number is from 0.001 to 99999."), 3),
            "name": _name(entry.get("name", ""), "Cue names", may_be_empty=True),
            "scene": entry["scene"],
            "fade": round(_number(entry.get("fade", 3.0), 0, LONGEST_FADE, "A fade takes from 0 seconds to an hour."), 2),
            **{key: None if entry.get(key) is None else round(_number(entry[key], 0, LONGEST_FADE, "A fade takes from 0 seconds to an hour."), 2) for key in OWN_FADES.values()},
            "follow": None if follow is None else round(_number(follow, 0, 86400, "A cue follows after 0 seconds to a day, or on Go."), 2),
            "effect": check_effect(entry.get("effect"), scenes),
            "effects": check_moves(entry.get("effects"))}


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
            try:
                cue = check_cue(entry, scenes)
            except CueError:
                cue = check_cue(dict(entry, effect=None, effects=None), scenes)    # an effect whose other scene is gone: the cue without it
            out["cues"].append(dict(cue, id=entry["id"]))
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
        self.fixtures = []  # (uuid, x, y) in the order of the patch; the place None where it has none
        self.owner = {}     # (universe, slot from 0): which of them it belongs to
        self.fading = []    # one entry a channel: ((universe, slot from 0), ...), most significant byte first
        self.kind = {}      # such an entry: "i" intensity, "p" position; the rest is not in it
        self.under = set()  # those of the first kind that have another dimmer over them: a cell's, under the head's
        listed = []
        for line in text.splitlines():
            parts = line.split("\t")
            try:
                if parts[0] == "frame" and len(parts) == 6:
                    start = self._start(parts)
                    if not self.fixtures or self.fixtures[-1][0] != parts[1]:
                        self.fixtures.append((parts[1], None, None))
                    for offset in range(len(parts[4]) // 2):
                        self.owner[self._at(start, offset)] = len(self.fixtures) - 1
                    for levels, into in ((bytes.fromhex(parts[4]), self.home), (bytes.fromhex(parts[5]), self.full)):
                        for offset, level in enumerate(levels):
                            universe, slot = self._at(start, offset)
                            into.setdefault(universe, bytearray(512))[slot] = level
                elif parts[0] == "place" and len(parts) == 4 and self.fixtures and self.fixtures[-1][0] == parts[1]:
                    self.fixtures[-1] = (parts[1], float(parts[2]), float(parts[3]))
                elif parts[0] == "fades" and len(parts) == 5:
                    start = self._start(parts)
                    listed = [tuple(self._at(start, int(offset) - 1) for offset in channel.split("+")) for channel in parts[4].split(",")]
                    self.fading.extend(listed)
                elif parts[0] == "kinds" and len(parts) == 5 and len(parts[4]) == len(listed):    # of the line before
                    self.kind.update((places, "i" if kind == "d" else kind) for places, kind in zip(listed, parts[4]) if kind == "d" or kind in OWN_FADES)
                    self.under.update(places for places, kind in zip(listed, parts[4]) if kind == "d")
            except ValueError:
                continue
        self._dimmers = None

    @staticmethod
    def _value(look, places):
        """A channel's level in a look, its bytes as one number."""
        value = 0
        for universe, slot in places:
            value = value << 8 | (look[universe][slot] if universe in look else 0)
        return value

    def dimmers(self):
        """{universe: [(places, their level at rest)]}: the channels the master works on. A fixture's dimmers;
        one without any is dimmed by what lights it, its colours."""
        if self._dimmers is None:
            has = {self.owner.get(places[0]) for places, kind in self.kind.items() if kind == "i"}
            self._dimmers = {}
            for places in self.fading:
                if places in self.under or self.kind.get(places) != "i" and (self.owner.get(places[0]) in has or self._value(self.home, places) == self._value(self.full, places)):
                    continue
                for universe in {universe for universe, _ in places}:
                    self._dimmers.setdefault(universe, []).append((places, self._value(self.home, places)))
        return self._dimmers

    def dimmed(self, look, universe, share):
        """A universe of a look with every fixture's intensity at a share of what the look has: 0 is dark."""
        out = bytearray(look[universe])
        if share >= 1:
            return bytes(out)
        for places, rest in self.dimmers().get(universe, ()):
            value = round(rest + (self._value(look, places) - rest) * share)
            for at, slot in reversed(places):
                if at == universe:
                    out[slot] = value & 0xFF
                value >>= 8
        return bytes(out)

    def turns(self, which, order):
        """How much later each of some fixtures (numbers of `fixtures`) comes, 0 to 1, in an order."""
        which = sorted(which)
        return dict(zip(which, lateness([self.fixtures[index] for index in which], order)))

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
        self.effect = None       # what swings while the cue is in: see _swing
        self.releasing = False
        self.done = False        # released, and dark
        self.changed = set(self.now)
        self.set_cues(cues, scenes, loop)

    def begin_with(self, levels):
        """Before the first cue: what is on stage already ({universe: levels}), for it to come in from there."""
        for universe, data in levels.items():
            self.now[universe] = bytearray(whole(bytes(data))[:512])
        self.changed = set(self.now)

    def set_cues(self, cues, scenes, loop=False):
        """The list as it now is; one that is being changed while it runs goes on from where it stands."""
        self.cues = sorted(cues, key=lambda cue: cue["number"])
        self.scenes = scenes     # id -> {universe: levels}
        self.loop = loop
        cue = self.cue(self.at) if not self.releasing else None
        if cue and (self._effects_of(cue) or self.effect) and (self.effect or {}).get("said") != self._effects_of(cue):
            self._set_effect(cue, settled=True)    # changed while it runs: seen at once

    @staticmethod
    def _effects_of(cue):
        """What a cue has of effects, to tell whether it has changed; None for none."""
        said = (cue.get("effect"), cue.get("effects") or [], cue.get("rounds_of"))
        return said if said[0] or said[1] else None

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
        self._run(now)
        self._swing(now)     # as far as it had come, by the cue that goes: from there the new look fades in
        self.at, self.at_number, self.began, self.releasing, self.done = ident, cue["number"], now, False, False
        self.effect = None
        before = {universe: bytes(levels) for universe, levels in self.now.items()} if self._effects_of(cue) else None
        self._fade_to(self.scenes.get(cue["scene"], {}), cue["fade"], now, cue)
        if before is not None:
            self._set_effect(cue, before)
        return cue

    def _set_effect(self, cue, before=None, settled=False):
        """Lays out a cue's effect: every channel that is not the same in its two looks, with when its fixture's turn
        comes. `before`: the levels the cue's own fade comes from."""
        self.effect, effect = None, cue.get("effect")
        ours, other = self.scenes.get(cue["scene"], {}), self.scenes.get((effect or {}).get("scene"), {})
        if settled:
            self._fade_to(ours, 0.0, self.began)    # what an effect that is gone, or another now, had moved
        if not self._effects_of(cue):
            return
        rounds, taken = self._lay_rounds(cue, before, settled)
        ours, other = ({universe: whole(bytes(levels)) for universe, levels in look.items()} for look in (ours, other))
        smooth = []
        for places in self.rig.fading if effect else ():
            mine = places[0] in taken
            taken.update(places)
            if mine or any(universe not in ours or universe not in other for universe, _ in places):
                continue
            here = there = start = 0
            for universe, slot in places:
                here, there = here << 8 | ours[universe][slot], there << 8 | other[universe][slot]
                start = start << 8 | (before[universe][slot] if before and universe in before else ours[universe][slot])
            if here != there:
                smooth.append((places, start, here, there))
        jumps = [((universe, slot), ours[universe][slot], other[universe][slot]) for universe in ours if universe in other for slot in range(512)
                 if ours[universe][slot] != other[universe][slot] and (universe, slot) not in taken] if effect else []
        turns = {} if not effect else self.rig.turns({self.rig.owner[places[0]] for places, *_ in smooth if places[0] in self.rig.owner} | {self.rig.owner[place] for place, *_ in jumps if place in self.rig.owner}, effect["order"])
        late = lambda place: turns.get(self.rig.owner.get(place), 0.0) * effect["spread"]
        self.effect = {"said": self._effects_of(cue), "rounds": rounds,
                       "smooth": [(places, start, here, there, late(places[0]), 0.0 if settled else self._own(places, cue["fade"], cue)) for places, start, here, there in smooth],
                       "jumps": [(place, here, there, late(place)) for place, here, there in jumps]}
        if self.fade:    # what the effect moves, it also fades in
            moving = {places for places, *_ in smooth} | {places for *_, rows in rounds for places, *_ in rows}
            self.fade["moves"] = [move for move in self.fade["moves"] if move[0] not in moving]

    def _lay_rounds(self, cue, before, settled):
        """A cue's ready-made effects, laid out: [(how late, seconds a round takes, how long it fades in, [[places, runs,
        levels, the level it comes from, the level last given], ...])], and the places they have taken. Of two that move
        one channel the later has it."""
        taken, groups = set(), {}
        for move, tracks in reversed(list(zip(cue.get("effects") or (), cue.get("rounds") or ()))):
            parts = list(dict.fromkeys(where for *_, where in tracks))
            late = dict(zip(parts, lateness([((fixture, part), x, y) for fixture, part, x, y in parts], move["order"])))
            for places, runs, levels, where in tracks:
                if places[0] in taken or any(universe not in self.now for universe, _ in places):
                    continue
                taken.update(places)
                start = 0
                for universe, slot in places:
                    start = start << 8 | (before if before and universe in before else self.now)[universe][slot]
                length = 0.0 if settled else self._own(places, cue["fade"], cue)
                groups.setdefault((round(late[where] * move["spread"], 5), move["seconds"], length), []).append([places, runs, levels, start, None])
        return [(*key, rows) for key, rows in groups.items()], taken

    def _swing(self, now):
        """Puts what the effect moves where it is at a moment."""
        effect = self.effect
        if not effect:
            return
        since = max(now - self.began, 0.0)
        for late, seconds, length, rows in effect["rounds"]:
            turn, share = (since / seconds - late) % 1.0, 1.0 if since >= length else since / length
            for row in rows:
                places, runs, levels, start, last = row
                at = turn * len(levels)
                index = min(int(at), len(levels) - 1)
                value = levels[index]
                if runs:
                    value += (levels[index + 1 - len(levels)] - value) * (at - index)
                    if share < 1.0:
                        value = start + (value - start) * share
                    value = int(value + 0.5)
                if value == last:
                    continue
                row[4] = value
                for universe, slot in reversed(places):
                    self.now[universe][slot] = value & 0xFF
                    self.changed.add(universe)
                    value >>= 8
        if not effect["said"][0]:
            return
        shape, rounds, far = effect["said"][0]["shape"], since / effect["said"][0]["seconds"], {}
        for places, start, here, there, late, length in effect["smooth"]:
            share = 1.0 if since >= length else since / length
            if late not in far:
                far[late] = wave(shape, rounds - late)
            top = (1 << 8 * len(places)) - 1
            value = min(max(round(start + (here - start) * share + (there - here) * far[late] * share), 0), top)
            for universe, slot in reversed(places):
                current = self.now[universe]
                if current[slot] != value & 0xFF:
                    current[slot] = value & 0xFF
                    self.changed.add(universe)
                value >>= 8
        for (universe, slot), here, there, late in effect["jumps"]:
            if late not in far:
                far[late] = wave(shape, rounds - late)
            level = there if far[late] >= 0.5 - 1e-9 else here
            if self.now[universe][slot] != level:
                self.now[universe][slot] = level
                self.changed.add(universe)

    def release(self, now, seconds=RELEASE):
        """Lets go: every dimmer fades out and the rig comes to rest; then it is done."""
        self._run(now)
        self._swing(now)
        self.at, self.releasing, self.effect = None, True, None
        self._fade_to(self.rig.home, seconds, now)

    def _own(self, places, length, cue):
        """How long a channel takes: as long as the cue says for its kind, or else as the rest."""
        own = (cue or {}).get(OWN_FADES.get(self.rig.kind.get(places)))
        return length if own is None else own

    def _fade_to(self, target, length, now, cue=None):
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
                moves.append((places, start, end, self._own(places, length, cue)))
                fading.update(places)
        for universe, levels in target.items():
            current = self.now.setdefault(universe, bytearray(512))
            for slot in range(512):
                if current[slot] != levels[slot] and (universe, slot) not in fading:
                    current[slot] = levels[slot]
                    self.changed.add(universe)
        self.fade = {"began": now, "length": max(0.0, fade_length(cue) if cue else length), "moves": moves}

    def _run(self, now):
        fade = self.fade
        if not fade:
            return
        since = max(now - fade["began"], 0.0)
        for places, start, end, length in fade["moves"]:
            value = end if since >= length else round(start + (end - start) * since / length)
            for universe, slot in reversed(places):
                current = self.now[universe]
                if current[slot] != value & 0xFF:
                    current[slot] = value & 0xFF
                    self.changed.add(universe)
                value >>= 8
        if since >= fade["length"]:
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
        self._swing(now)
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


class Grade:
    """The master and the blackout over all cues, for as long as Openviz runs."""

    def __init__(self):
        self.master, self.blackout = 1.0, False

    @property
    def share(self):
        return 0.0 if self.blackout else self.master


class Player(threading.Thread):
    """An engine in real time, sending what changes to `to` as Art-Net, and through `output` (dmx_out.Output) to the rig."""

    def __init__(self, engine, to=("127.0.0.1", ARTNET_PORT), ended=None, tell=None, clock=None, output=None, grade=None):
        super().__init__(daemon=True)
        self.engine = engine
        self.to = to
        self.ended = ended        # called when it is over, from this thread
        self.tell = tell          # called with each view a timeline comes to, from this thread
        self.clock = clock        # called with Timeline.clock() whenever that changes, and with None when it is over
        self.sent = 0
        self.output = output
        self.grade = grade or Grade()
        self.handing_over = False    # another player goes on where this one stops: its streams to the rig are not ended
        self._output_lock = threading.Lock()
        self._lock = threading.Lock()
        self._halt = threading.Event()

    def set_output(self, output):
        """The way out to the rig from now on, or None. The one before is let go of when this returns."""
        with self._output_lock:
            self.output = output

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

    def stop(self, handing_over=False):
        """At once, leaving the last look where it is."""
        self.handing_over = handing_over
        self._halt.set()
        if threading.current_thread() is not self:
            self.join(timeout=5)

    def run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sequence, said, clocked = {}, {}, None
        share, output = self.grade.share, None    # as last sent
        try:
            while not self._halt.is_set():
                began = time.monotonic()
                regraded, share = self.grade.share != share, self.grade.share
                with self._lock:
                    changed = self.engine.step(began)
                    now = self.engine.now
                    look = lambda universe: self.engine.rig.dimmed(now, universe, share) if share < 1 else bytes(now[universe])
                    if regraded or share < 1:
                        changed = {universe: look(universe) for universe in (now if regraded else changed)}
                    done = self.engine.done
                    views = self.engine.take_views() if self.tell and hasattr(self.engine, "take_views") else ()
                    runs = self.engine.clock() if self.clock and hasattr(self.engine, "clock") else None
                    news = dict(changed)
                    for universe in now:
                        if universe not in changed and began - said.get(universe, -1e9) >= KEEP_ALIVE:
                            changed[universe] = look(universe)
                    everything = {universe: look(universe) for universe in now} if self.output is not output else news
                with self._output_lock:
                    if self.output is not output:
                        output, news = self.output, everything    # switched on just now: the rig is given the whole look
                    if output:
                        output.send(news, began)
                if runs != clocked:
                    clocked = runs
                    self.clock(runs)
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
            with self._output_lock:
                if self.output and not self.handing_over:
                    self.output.finish()
            if self.clock:
                self.clock(None)
            if self.ended:
                self.ended()


def export(rig, cues, scenes, path, hold=5.0, rate=RATE):
    """The list from its first cue to its last as a recording: each cue lasts until the next
    follows it, or where the next waits for a Go, `hold` seconds once it is in. Returns what
    dmx_record.summary says of it."""
    if not cues:
        raise CueError("Add a cue first.")
    timed = [dict(cue, follow=cue["follow"] if cue["follow"] is not None else fade_length(cue) + hold) for cue in sorted(cues, key=lambda cue: cue["number"])]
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
