#!/usr/bin/env python3
"""A show's timeline: its cues and stored views at set times, along a song.

It is kept with the cues (show_control.py), in "<show>.cues.json":

  "timeline": {"sound": "<a sound file's whole path>", "sound_start": 0.0, "length": 0.0,
               "marks": [{"id": "mark-1", "at": 12.5, "cue": "cue-3"}, {"id": "mark-2", "at": 40.0, "view": 2}]}

`sound_start` is where in the sound the timeline's zero is (less than nothing: the sound comes in
later), `length` how long the timeline is, 0 for as long as what is on it. A mark brings in a cue
over the cue's own fade, or has the visualizer glide to a view stored under a number, or does one of the
control panel's actions ({"at", "action", "value", "level"}; ACTIONS here: the haze, a group, OSC to a media
server) as the playhead passes it: a jump over it leaves it out, and so does a rendered video. On a timeline
the cues' own follow times do not count: the marks say when.

Timeline is a cue engine (show_control.Engine) with a tape's controls: it plays from any place,
stands, and shows at any moment what the marks before it come to. show_control.Player runs it in
real time, as it runs an Engine. The sound is a WAV of 16-bit samples (oslayer.sound_converter makes
one of anything); this file cuts it to start anywhere and measures it for drawing.
"""
from __future__ import annotations

import array
import math
import os
import re
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import control  # noqa: E402
import dmx_record  # noqa: E402
import show_control  # noqa: E402
import timecode  # noqa: E402
from show_control import CueError  # noqa: E402

LONGEST = dmx_record.LONGEST     # four hours, as a recording's
MOST_MARKS = 2000
# What of the control panel's actions a mark can do: cues, views and screens have marks of their own.
ACTIONS = ("exposure", "haze", "drift", "work_light", "group", "layer", "osc", "projection", "follow", "meter", "picture", "panorama", "record")
AFTER_LAST = 10.0                # seconds a timeline without a sound goes on after its last mark's fade
LOOK_BACK = 6                    # marks before a place that are run through to know the look there; older ones are laid down whole
LATE = 1.0                       # a mark set while playing, up to this far behind the playhead, still happens
THROUGH = 0.05                   # seconds between arriving at a view and leaving it for the next that are no rest there
GLIDE = 0.5                      # seconds the visualizer's camera takes from view to view, unless a mark says otherwise ("glide")
LONGEST_GLIDE = 600.0


def empty():
    return {"sound": "", "sound_start": 0.0, "length": 0.0, "follow": False, "follow_from": "00:00:00:00", "marks": []}


def check_mark(entry, cues):
    """A mark's fields, checked and tidied. `cues` are the ids there are."""
    at = round(show_control._number(entry.get("at"), 0, LONGEST, "A mark's time is from 0 seconds to four hours."), 3)
    if sum(entry.get(kind) is not None for kind in ("cue", "view", "screen", "action")) != 1:
        raise CueError("A mark brings in a cue or a view, changes what a screen shows, or does an action.")
    if entry.get("action") is not None:
        if entry["action"] not in ACTIONS or entry.get("glide") is not None:
            raise CueError("A timeline cannot do that.")
        try:
            return {"at": at, **control.check_action(entry)}
        except control.ControlError as error:
            raise CueError(str(error)) from None
    if entry.get("screen") is not None:
        # What a screen, or a section of one, shows from here on. That it is there, and the file, is the launcher's to say.
        section = entry.get("section")
        if not isinstance(entry["screen"], str) or not 0 < len(entry["screen"]) <= 200 or not (section is None or (isinstance(section, int) and not isinstance(section, bool) and 0 <= section <= 255)):
            raise CueError("Choose a screen for the mark.")
        source, value = entry.get("source", "off"), entry.get("value", "")
        if not isinstance(source, str) or not re.fullmatch(r"[a-z]{2,12}", source) or not isinstance(value, str) or len(value) > 1000 or entry.get("glide") is not None:
            raise CueError("Choose what the screen shows.")
        return {"at": at, "screen": entry["screen"], "section": section, "source": source, "value": value}
    if entry.get("cue") is not None:
        if entry["cue"] not in cues:
            raise CueError("That cue is not in the show.")
        if entry.get("glide") is not None:
            raise CueError("Only a view has a time to get there; a cue has its fade.")
        return {"at": at, "cue": entry["cue"]}
    view = entry["view"]
    if isinstance(view, bool) or not isinstance(view, int) or not 0 <= view <= 9:
        raise CueError("Views are numbered 0 (start) to 9.")
    glide = GLIDE if entry.get("glide") is None else round(show_control._number(entry["glide"], 0.1, LONGEST_GLIDE, "The camera gets there in 0.1 seconds to ten minutes."), 2)
    return {"at": at, "view": view, **({"glide": glide} if glide != GLIDE else {})}


def read(kept, cues):
    """What a cues file says of the timeline, as it is used: marks that are not as they should be left out, the rest in order."""
    out = empty()
    if not isinstance(kept, dict):
        return out
    if isinstance(kept.get("sound"), str):
        out["sound"] = kept["sound"]
    out["follow"] = kept.get("follow") is True
    if timecode.parse(kept.get("follow_from")):
        out["follow_from"] = kept["follow_from"]
    for key, low in (("sound_start", -LONGEST), ("length", 0.0)):
        try:
            out[key] = show_control._number(kept.get(key), low, LONGEST, "")
        except CueError:
            pass
    seen = set()
    marks = kept.get("marks")
    for entry in marks[:MOST_MARKS] if isinstance(marks, list) else ():
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not re.fullmatch(r"mark-\d{1,6}", entry["id"]) or entry["id"] in seen:
            continue
        try:
            out["marks"].append(dict(check_mark(entry, cues), id=entry["id"]))
            seen.add(entry["id"])
        except CueError:
            continue
    out["marks"].sort(key=lambda mark: mark["at"])
    return out


def length_of(timeline, cues, sound=0.0):
    """How long a timeline is: as it says, else to the end of its sound (`sound` seconds long), and
    at any rate until the last mark is in and has been seen for a while."""
    fades = {cue["id"]: show_control.fade_length(cue) for cue in cues}
    last = max((mark["at"] + fades.get(mark.get("cue"), mark.get("glide", GLIDE)) for mark in timeline["marks"]), default=0.0)
    if timeline["length"] > 0:
        return timeline["length"]
    heard = sound - timeline["sound_start"] if sound > 0 else 0.0
    return min(max(heard, last if heard > 0 else last + AFTER_LAST if timeline["marks"] else 0.0), LONGEST)


class Timeline:
    """Marks along a tape, playing into a cue engine. Told the time as an Engine is; a place on the
    tape is in seconds from its start. What the engine is told is the time on the tape, so that a
    fade stands while the tape stands."""

    def __init__(self, rig, cues, scenes, marks, length):
        self.rig = rig
        self.engine = None
        self.played = -1.0        # the place up to which marks have happened
        self.happened = set()     # the ids of those that did, since the last jump
        self.at = 0.0             # the place, at the moment `since`, or where it stands
        self.since = None         # the time it has been playing since, or None
        self.releasing = False
        self.views = []           # views that came up and nobody has been told of yet
        self.deeds = []        # actions of marks that have come up
        self.set_timeline(cues, scenes, marks, length)
        self._lay_down(0.0)

    # As Player uses an Engine.

    @property
    def now(self):
        return self.engine.now

    @property
    def done(self):
        return self.engine.done

    def set_timeline(self, cues, scenes, marks, length):
        """The marks as they now are, also while it plays."""
        self.cues = [dict(cue, follow=None) for cue in cues]
        self.scenes = scenes
        self.marks = sorted(marks, key=lambda mark: mark["at"])
        self.length = length
        self.shows = tuple((mark["at"], mark["screen"], mark["section"], mark["source"], mark["value"]) for mark in self.marks if "screen" in mark)
        if self.engine:
            self.engine.set_cues(self.cues, scenes)
        # One moved to a later place comes up again; one put just behind the playhead is meant for
        # now; one put further back has been.
        self.happened = {mark["id"] for mark in self.marks if mark["at"] <= self.played - LATE or (mark["id"] in self.happened and mark["at"] <= self.played)}

    def _lay_down(self, place):
        """The look at a place, whatever came before: a new engine that has been through the marks up to there."""
        changed = set(self.engine.now) if self.engine else set()
        self.engine = show_control.Engine(self.rig, self.cues, self.scenes)
        before = [mark for mark in self.marks if mark["at"] <= place]
        cued = [mark for mark in before if "cue" in mark]
        scene_of = {cue["id"]: cue["scene"] for cue in self.cues}
        for mark in cued[:-LOOK_BACK]:
            for universe, levels in self.scenes.get(scene_of.get(mark["cue"]), {}).items():
                self.engine.now[universe] = bytearray(show_control.whole(bytes(levels)))
        for mark in cued[-LOOK_BACK:]:
            self.engine.start(mark["cue"], mark["at"])
        self.engine.changed |= changed | set(self.engine.now)
        for universe in changed - set(self.engine.now):
            self.engine.now[universe] = bytearray(512)
        self.happened = {mark["id"] for mark in before}
        self.played, self.at = place, place
        views = [mark["view"] for mark in before if "view" in mark]    # at once: the playhead has jumped
        self.views = views[-1:]    # the camera goes to where it should be by now

    def place(self, now):
        if self.since is None:
            return self.at
        place = self.at + max(now - self.since, 0.0)
        return place if self.releasing else min(place, self.length)

    def play(self, at, now):
        """Plays from a place, or with None from where it stands (from the start, if it stands at the end)."""
        if at is None and self.since is not None and not self.releasing:
            return
        here = min(self.at, self.length)
        place = here if at is None else min(max(at, 0.0), self.length)
        if place >= self.length:
            place = 0.0
        if at is not None or place != here or self.releasing or self.engine.at is None:
            self._lay_down(place)
        self.at, self.since, self.releasing = place, now, False

    def pause(self, now):
        self.at, self.since = self.place(now), None

    def seek(self, at, now):
        """To a place: goes on playing from there if it plays, else shows what it looks like there."""
        playing = self.since is not None and not self.releasing
        self.releasing = False
        self._lay_down(min(max(at, 0.0), self.length))
        self.since = now if playing else None

    def clock(self):
        """How the tape runs, for whatever is to run with it (films on screens): whether it plays, a place, and the
        time by the player's clock at which it is there; how long it is; and what its marks have screens show, each
        (at, screen, section, source, value). Another answer only when it was moved, started, stopped or changed."""
        playing = self.since is not None and not self.releasing
        return playing, min(self.at, self.length), self.since if playing else None, self.length, self.shows

    def nudge(self, at, now):
        """A little forward or back while it plays, to keep to a timecode: nothing is laid down anew."""
        if self.since is not None and not self.releasing:
            self.at, self.since = min(max(at, 0.0), self.length), now

    def release(self, now, seconds=show_control.RELEASE):
        place = self.place(now)
        self.releasing = True
        self.engine._run(place)
        self.engine.release(place, seconds)
        self.at, self.since = place, now

    def step(self, now):
        """The universes that changed, as Engine.step. Has the marks happen that have come up."""
        place = self.place(now)
        if not self.releasing and self.since is not None:
            for mark in self.marks:
                if mark["at"] > place:
                    break
                if mark["id"] in self.happened:
                    continue
                self.happened.add(mark["id"])
                if "view" in mark:
                    self.views.append(self._go_to(mark))
                elif "action" in mark:
                    self.deeds.append({key: mark[key] for key in ("action", "value", "level")})
                elif "cue" in mark:    # screens are changed by the visualizer itself, which has their marks and the clock
                    self.engine.start(mark["cue"], max(mark["at"], self.played))    # from its own time, so that it keeps to the music
            self.played = place
            if place >= self.length:
                self.pause(now)    # the end: the last look stays until it is released
        return self.engine.step(place)

    def _go_to(self, mark):
        """A view as Launcher.visualizer takes it: "3", "3:12" over twelve seconds, or, where the next view comes
        up before the camera has rested at this one, "3:12>5:8": on from there to view 5 in eight, flying through."""
        after = next((other for other in self.marks if "view" in other and other["at"] > mark["at"]), None)
        glide = mark.get("glide", GLIDE)
        if after is not None and after["at"] <= mark["at"] + glide + THROUGH and after["view"] != mark["view"]:
            return f"{mark['view']}:{after['at'] - mark['at']:.4g}>{after['view']}:{after.get('glide', GLIDE):.4g}"
        return f"{mark['view']}:{glide:g}" if "glide" in mark else mark["view"]

    def take_views(self):
        """What the marks that came up ask of others: views, and actions as {"action", "value", "level"}."""
        views, self.views, self.deeds = self.views + self.deeds, [], []
        return views

    def state(self, now):
        place = self.place(now)
        coming = next((mark for mark in self.marks if "cue" in mark and mark["at"] > place), None)
        state = self.engine.state(place)
        state.pop("follows_in", None)
        return dict(state, next=coming["cue"] if coming and not self.releasing else None,
                    timeline={"playing": self.since is not None and not self.releasing, "at": round(min(place, self.length), 3), "length": round(self.length, 3)})


def export(rig, cues, scenes, marks, length, path, rate=show_control.RATE):
    """The timeline from start to end as a recording. Returns what dmx_record.summary says of it."""
    if not any("cue" in mark for mark in marks):
        raise CueError("Add a cue to the timeline first.")
    if not 0 < length <= LONGEST:
        raise CueError("A timeline is at most four hours long.")
    tape = Timeline(rig, cues, scenes, marks, length)
    writer = dmx_record.Writer(path)
    try:
        tape.play(0.0, 0.0)
        for frame in range(int(math.ceil(length * rate)) + 1):
            now = min(frame / rate, length)
            for universe, levels in sorted(tape.step(now).items()):
                writer.write(now, universe, levels)
        for universe, levels in sorted(tape.now.items()):
            writer.write(length, universe, bytes(levels), force=True)
    finally:
        writer.close()
    return dmx_record.summary(path)


def camera_keys(marks):
    """The views on a timeline as a render's camera path (Launcher.camera_path's text): the camera
    holds each until the next comes up, then goes there in the time the mark gives it. A view it does
    not rest at, because the next comes up as it arrives, it flies through."""
    keys, at_view = [(0, 0.0)], 0
    views = [mark for mark in marks if "view" in mark]
    for index, mark in enumerate(views):
        if mark["at"] <= 0:
            keys, at_view = [(mark["view"], 0.0)], mark["view"]
            continue
        there = mark["at"] + mark.get("glide", GLIDE)
        if index + 1 < len(views) and views[index + 1]["at"] <= there + THROUGH:
            there = views[index + 1]["at"]
        keys += [(at_view, mark["at"]), (mark["view"], there)]
        at_view = mark["view"]
    return " ".join([str(keys[0][0])] + [f"{view}@{at:.3f}" for view, at in keys[1:]])


def follows(marks):
    """Whom a render's camera follows from when on, [(seconds, whom or "off")], as it is live: from a mark that has it
    follow somebody until one that ends that, or the next view."""
    out, on = [], False
    for mark in sorted(marks, key=lambda mark: mark["at"]):
        if mark.get("action") == "follow":
            on = mark["level"] >= 0.5 and bool(mark["value"])
            out.append((mark["at"], mark["value"] if on else "off"))
        elif "view" in mark and on:
            on = False
            out.append((mark["at"], "off"))
    return out


# ------------------------------------------------------------------------------------- the sound

def _open(path):
    try:
        sound = wave.open(path, "rb")
    except (OSError, EOFError, wave.Error) as error:
        raise CueError(f"The sound cannot be read: {error or 'it is not a WAV file'}.") from None
    if sound.getsampwidth() != 2 or sound.getframerate() <= 0:
        sound.close()
        raise CueError("The sound cannot be read: only 16-bit WAV files are.")
    return sound


def sound_length(path):
    with _open(path) as sound:
        return sound.getnframes() / sound.getframerate()


def peaks(path, count=2000):
    """How loud a sound is along its length: `count` numbers from 0 to 100, each the highest sample of its stretch."""
    out = []
    with _open(path) as sound:
        frames, channels = sound.getnframes(), sound.getnchannels()
        done = 0
        for index in range(count):
            until = frames * (index + 1) // count
            samples = array.array("h", sound.readframes(until - done))
            if sys.byteorder == "big":
                samples.byteswap()
            samples = samples[:len(samples) // channels * channels]
            out.append(round(max(max(samples), -min(samples)) / 327.68) if samples else 0)
            done = until
    return out


def cut(path, start, target, longest=LONGEST):
    """Writes the sound from `start` seconds in (less than nothing: silence first) as a WAV of its own, `longest` seconds of it at most."""
    with _open(path) as sound, wave.open(target, "wb") as out:
        rate, frame = sound.getframerate(), sound.getnchannels() * 2
        out.setnchannels(sound.getnchannels())
        out.setsampwidth(2)
        out.setframerate(rate)
        left = max(int(longest * rate), 0)
        if start < 0:
            quiet = min(int(-start * rate), left)
            left -= quiet
            out.writeframes(bytes(quiet * frame))
        else:
            sound.setpos(min(int(start * rate), sound.getnframes()))
        while left > 0:
            block = sound.readframes(min(1 << 18, left))
            if not block:
                break
            left -= len(block) // frame
            out.writeframes(block)
