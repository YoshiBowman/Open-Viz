"""A show's own control panel and its rules: buttons, switches and faders that do things in Openviz, and
things that happen by themselves when something else does.

Both are kept beside the show in `<show>.control.json`:

    {"controls": [{"id": "control-1", "kind": "button" | "switch" | "fader", "label", "colour",
                   "action", "value", "level"}],
     "rules": [{"id": "rule-1", "name", "on": true, "when": {"kind", ...}, "only": [{"kind", ...}],
                "then": [{"action", "value", "level", "after"}]}]}

An action (ACTIONS) is one thing Openviz can do: show a view, start a cue, set the haze, hide a group,
send OSC. Some are pressed, some are on or off, some take a level from 0 to 1; `value` says which view, cue
or group. A button does its action (one that is on or off it turns over, one with a level it sets to
its `level`); a switch and a fader follow the hand.

A rule waits for one thing (WHENS):

    dmx       a slot of the console's DMX rises to a level ("above") or falls below it ("below")
    fader     a slot's level, followed: its actions take a level and are given the slot's, 0 to 1
    osc       a message to an address of the show's own comes in (one that is 0, a button let go, does not count)
    midi      a note or a button of a MIDI controller is pressed or let go, or a program is chosen
    midi_fader  a MIDI controller's fader or knob, followed as a DMX fader is
    cue       a cue of the show starts
    opened    the show has been opened in the visualizer
    tracker   a PosiStageNet tracker enters an area of the stage, or leaves it

and then does up to eight actions, each at once or some seconds after. It may do so `only` while up to four other things
are so, all of them, as it goes off (ONLY): a slot's level is at least so much ("from") or less ("below"), a cue is in or
not ("in", "out"; no cue named: any). A level nobody has sent yet is neither. Rules only work for the show that is
being watched, or whose cues are running.

`Logic` is told what happens and the time, and answers with what is to be done: it has no clock, no
network and does nothing itself, so it can be tested. The launcher does what it says (launcher.py,
_perform) and keeps a rule from running away with itself (MOST_A_SECOND).
"""
from __future__ import annotations

import heapq
import re

# What Openviz can be told to do: key -> (label, how it is given, what its value names, what it is listed under).
ACTIONS = {
    "view": ("Show View", "press", "view", "Camera"),
    "projection": ("Orthographic Camera", "switch", "", "Camera"),
    "follow": ("Follow Performer", "switch", "follow", "Camera"),
    "picture": ("Take Picture", "press", "size", "Camera"),
    "panorama": ("Take 360° Picture", "press", "", "Camera"),
    "record": ("Record Video", "switch", "", "Camera"),
    "cue_go": ("Next Cue (Go)", "press", "", "Cues"),
    "cue_back": ("Previous Cue", "press", "", "Cues"),
    "cue": ("Start Cue", "press", "cue", "Cues"),
    "cue_release": ("Release Cues", "press", "", "Cues"),
    "blackout": ("Blackout", "switch", "", "Cues"),
    "master": ("Master", "level", "", "Cues"),
    "timeline_play": ("Play Timeline", "press", "", "Cues"),
    "timeline_pause": ("Pause Timeline", "press", "", "Cues"),
    "timeline_stop": ("Stop Timeline", "press", "", "Cues"),
    "exposure": ("Exposure", "level", "", "Picture"),
    "haze": ("Haze", "level", "", "Picture"),
    "drift": ("Haze Texture", "level", "", "Picture"),
    "work_light": ("Work Light", "level", "", "Picture"),
    "meter": ("Lux Levels", "switch", "", "Picture"),
    "group": ("Group Visible", "switch", "group", "Stage"),
    "layer": ("Layer Visible", "switch", "layer", "Stage"),
    "screen": ("Screen Content", "press", "screen", "Stage"),
    "osc": ("Send OSC", "level", "osc", "Other"),
}
KINDS = {"button": ("press", "switch", "level"), "switch": ("switch", "level"), "fader": ("level",)}    # which actions each kind of control can have
COLOURS = ("", "red", "amber", "green", "blue", "violet")
WHENS = ("dmx", "fader", "midi", "midi_fader", "osc", "cue", "opened", "tracker")
ONLY = ("dmx", "cue")    # what a rule can be held to
MOST_ONLY = 4
FADERS = ("fader", "midi_fader")    # those that give their actions a level
MIDI = {"midi": ("note", "cc", "program"), "midi_fader": ("cc", "bend")}    # the messages each can wait for
VIEWS = tuple("0123456789") + ("top", "front", "side")
SIZES = ("", "3840x2160", "7680x4320")
MOST_CONTROLS, MOST_RULES, MOST_DEEDS = 64, 100, 8
MOST_A_SECOND = 40    # more than this and a rule is setting off itself
LONGEST_WAIT = 3600.0


class ControlError(ValueError):
    """Something wrong with a control or a rule, in the page's words."""


def _number(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not low <= value <= high:
        raise ControlError(what)
    return value


def _text(value, most, what, empty=True):
    if not isinstance(value, str) or len(value) > most or any(ord(ch) < 32 for ch in value) or not (empty or value.strip()):
        raise ControlError(what)
    return value.strip()


def _osc_target(value):
    if not isinstance(value, dict):
        raise ControlError("Send OSC needs an address and port to send to, and an OSC address.")
    to = _text(value.get("to", ""), 100, "Enter where the OSC goes, such as 192.168.1.20:9000.")
    if to and not re.fullmatch(r"[A-Za-z0-9.\-]+:\d{1,5}", to):
        raise ControlError("Enter where the OSC goes, such as 192.168.1.20:9000.")
    address = _text(value.get("address", ""), 200, "An OSC address begins with a slash, such as /stage/light.")
    if address and (not address.startswith("/") or " " in address):
        raise ControlError("An OSC address begins with a slash, such as /stage/light.")
    return {"to": to, "address": address}


def _screen_target(value):
    if not isinstance(value, dict):
        raise ControlError("Choose a screen and what it shows.")
    section = value.get("section")
    if section is not None:
        section = int(_number(section, 0, 255, "That screen has no such section."))
    return {"screen": _text(value.get("screen", ""), 200, "Choose a screen."), "section": section,
            "source": _text(value.get("source", "off"), 20, "Choose what the screen shows."), "value": _text(value.get("value", ""), 1000, "That is not a valid file or stream name.")}


def check_action(row):
    """An action with its value and level, as they are kept. What a value names (a cue, a group) may
    be gone or not chosen yet: that is said when it is done, not here."""
    action = row.get("action")
    if action not in ACTIONS:
        raise ControlError("Choose what it does.")
    _, _, names, _ = ACTIONS[action]
    value = row.get("value", "")
    if names == "osc":
        value = _osc_target(value or {})
    elif names == "screen":
        value = _screen_target(value or {})
    elif names == "view":
        if value == "":
            value = "0"
        if value not in VIEWS:
            raise ControlError("Views are 1 to 9, the start view, top, front or side.")
    elif names == "follow":
        value = _text(value, 200, "Choose whom the camera follows.")
        if value and not re.fullmatch(r"[A-Za-z0-9-]{1,80}(:[a-z]{2,6}){0,3}", value):
            raise ControlError("Choose whom the camera follows, and how close.")
    elif names == "size":
        if value not in SIZES:
            raise ControlError("Pictures are as on screen, 4K or 8K.")
    elif names:
        value = _text(value, 200, "Choose which one.")
    else:
        value = ""
    return {"action": action, "value": value, "level": round(float(_number(row.get("level", 1.0), 0, 1, "A level is between 0% and 100%.")), 4)}


def check_control(row):
    kind = row.get("kind")
    if kind not in KINDS:
        raise ControlError("A control is a button, a switch or a fader.")
    out = {"kind": kind, "label": _text(row.get("label", ""), 40, "A label can be up to 40 characters."), **check_action(row)}
    if ACTIONS[out["action"]][1] not in KINDS[kind]:
        raise ControlError(f"A {kind} cannot do that: {ACTIONS[out['action']][0]} needs a {'button' if ACTIONS[out['action']][1] == 'press' else 'button or a switch'}.")
    if row.get("colour", "") not in COLOURS:
        raise ControlError("That colour is not one of the panel's.")
    out["colour"] = row.get("colour", "")
    return out


def check_when(when):
    if not isinstance(when, dict) or when.get("kind") not in WHENS:
        raise ControlError("Choose what the rule waits for.")
    kind = when["kind"]
    out = {"kind": kind}
    if kind in ("dmx", "fader"):
        out["universe"] = int(_number(when.get("universe", 1), 1, 32767, "A universe is a number from 1 to 32767."))
        out["slot"] = int(_number(when.get("slot", 1), 1, 512, "An address is a number from 1 to 512."))
    if kind == "dmx":
        out["level"] = int(_number(when.get("level", 128), 1, 255, "A DMX level to wait for is between 1 and 255."))
        out["edge"] = when.get("edge", "above")
        if out["edge"] not in ("above", "below"):
            raise ControlError("A level is reached from below or from above.")
    elif kind in MIDI:
        out["message"] = when.get("message", MIDI[kind][0])
        if out["message"] not in MIDI[kind]:
            raise ControlError("Choose which MIDI message the rule waits for.")
        out["channel"] = int(_number(when.get("channel", 0), 0, 16, "A MIDI channel is a number from 1 to 16."))    # 0: any
        out["number"] = int(_number(when.get("number", 0), 0, 127, "A MIDI note or controller is a number from 0 to 127."))
        if kind == "midi":
            out["edge"] = when.get("edge", "pressed")
            if out["edge"] not in ("pressed", "released"):
                raise ControlError("A button is pressed or released.")
    elif kind == "osc":
        out["address"] = _osc_target({"address": when.get("address", "")})["address"]
    elif kind == "cue":
        out["cue"] = _text(when.get("cue", ""), 200, "Choose a cue.")
    elif kind == "tracker":
        out["tracker"] = int(_number(when.get("tracker", 1), 1, 65535, "A tracker is a number from 1 to 65535."))
        for key, usual in (("x0", -1.0), ("y0", -1.0), ("x1", 1.0), ("y1", 1.0)):
            out[key] = round(float(_number(when.get(key, usual), -500, 500, "An area is given in metres, within 500 of the middle of the stage.")), 3)
        out["edge"] = when.get("edge", "enters")
        if out["edge"] not in ("enters", "leaves"):
            raise ControlError("A tracker enters an area or leaves it.")
    return out


def check_only(row):
    """One thing that has to be so for a rule to go off."""
    if not isinstance(row, dict) or row.get("kind") not in ONLY:
        raise ControlError("A rule can depend on a DMX level or on a cue.")
    if row["kind"] == "cue":
        if row.get("is", "in") not in ("in", "out"):
            raise ControlError("A cue is in or not.")
        return {"kind": "cue", "cue": _text(row.get("cue", ""), 200, "Choose a cue."), "is": row.get("is", "in")}
    if row.get("is", "from") not in ("from", "below"):
        raise ControlError("A level is at least so much, or below it.")
    return {"kind": "dmx", "universe": int(_number(row.get("universe", 1), 1, 32767, "A universe is a number from 1 to 32767.")),
            "slot": int(_number(row.get("slot", 1), 1, 512, "An address is a number from 1 to 512.")),
            "level": int(_number(row.get("level", 128), 1, 255, "A DMX level to compare with is between 1 and 255.")), "is": row.get("is", "from")}


def check_rule(row):
    when = check_when(row.get("when"))
    then = row.get("then", [])
    if not isinstance(then, list) or len(then) > MOST_DEEDS or any(not isinstance(deed, dict) for deed in then):
        raise ControlError(f"A rule does up to {MOST_DEEDS} things.")
    only = row.get("only", [])
    if not isinstance(only, list) or len(only) > MOST_ONLY:
        raise ControlError(f"A rule can have up to {MOST_ONLY} conditions.")
    only = [check_only(entry) for entry in only]
    deeds = []
    for deed in then:
        checked = check_action(deed)
        if when["kind"] in FADERS and ACTIONS[checked["action"]][1] != "level":
            raise ControlError(f"{ACTIONS[checked['action']][0]} does not take a level, so it cannot follow a fader. Wait for a level instead.")
        checked["after"] = 0.0 if when["kind"] in FADERS else round(float(_number(deed.get("after", 0), 0, LONGEST_WAIT, "A wait is between 0 seconds and an hour.")), 2)
        deeds.append(checked)
    if not isinstance(row.get("on", True), bool):
        raise ControlError("A rule is on or off.")
    return {"name": _text(row.get("name", ""), 80, "A rule's name can be up to 80 characters."), "on": row.get("on", True), "when": when, "only": only, "then": deeds}


def read(kept):
    """What is kept of a show's controls and rules, the entries that are as they should be."""
    out = {"controls": [], "rules": []}
    if not isinstance(kept, dict):
        return out
    for key, check, most in (("controls", check_control, MOST_CONTROLS), ("rules", check_rule, MOST_RULES)):
        seen = set()
        for row in kept.get(key, []) if isinstance(kept.get(key), list) else []:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or row["id"] in seen or len(out[key]) >= most:
                continue
            try:
                out[key].append(dict(check(row), id=row["id"]))
                seen.add(row["id"])
            except ControlError:
                continue
    return out


def new_id(rows, stem):
    """The next id: stem-1, stem-2 and so on."""
    return f"{stem}-{1 + max([int(row['id'][len(stem) + 1:]) for row in rows if re.fullmatch(stem + r'-[0-9]{1,9}', row['id'])], default=0)}"


def scaled(action, level):
    """What a level from 0 to 1 is for an action that has a scale of its own, as Openviz's settings have it."""
    level = max(0.0, min(1.0, float(level)))
    if action == "exposure":
        return round(-12.0 + 12.0 * level, 2)
    if action == "haze":
        return round(0.2 * level, 4)
    return round(level, 3)


def level_of(action, setting):
    """The other way: where a fader stands for what is set."""
    level = (setting + 12.0) / 12.0 if action == "exposure" else setting / 0.2 if action == "haze" else setting
    return round(max(0.0, min(1.0, float(level))), 4)


class Logic:
    """The rules at work. Told what happens (`dmx`, `midi`, `osc`, `cue`, `opened`, `tracker`) with the time it did, it
    gives the deeds that are due at once; `due` gives those whose wait is over. A deed is
    {"action", "value", "level", "rule"}; for a rule that follows a fader its level is the fader's."""

    def __init__(self, rules=()):
        self.levels = {}      # (universe, slot): its last level
        self.stands = {}      # the same, for conditions: with everything that came in at once already in it
        self.cue_in = None    # the cue that is in, or None
        self.held = {}        # (channel, controller) of a MIDI controller used as a button: whether it is down
        self.inside = {}      # rule id: whether its tracker is in its area
        self.waiting = []     # (when, order, deed)
        self._order = 0
        self.rules = []
        self.set_rules(rules)

    def set_rules(self, rules):
        """The rules as they are now. What is known of levels and trackers stays; waits of rules that are gone or off do not."""
        self.rules = [rule for rule in rules if rule["on"]]
        there = {rule["id"] for rule in self.rules}
        self.inside = {key: value for key, value in self.inside.items() if key in there}
        self.waiting = [entry for entry in self.waiting if entry[2]["rule"] in there]
        heapq.heapify(self.waiting)

    def slots(self):
        """The DMX slots the rules look at: [(universe, slot)]."""
        return sorted({(row["universe"], row["slot"]) for rule in self.rules for row in [rule["when"], *rule.get("only", [])] if row["kind"] in ("dmx", "fader")})

    def stand(self, levels):
        """What came in together, [(universe, slot, level)], before any of it sets a rule off: a console's cue moves a
        key and the level it depends on in one packet."""
        self.stands.update(((universe, slot), level) for universe, slot, level in levels)

    def _so(self, rule):
        """Whether everything a rule depends on is so."""
        for row in rule.get("only", []):
            if row["kind"] == "cue":
                holds = (self.cue_in is not None if not row["cue"] else self.cue_in == row["cue"]) == (row["is"] == "in")
            else:
                level = self.stands.get((row["universe"], row["slot"]))
                holds = level is not None and (level >= row["level"]) == (row["is"] == "from")
            if not holds:
                return False
        return True

    def _do(self, rule, now, level=None):
        out = []
        if not self._so(rule):
            return out
        for deed in rule["then"]:
            made = {"action": deed["action"], "value": deed["value"], "level": deed["level"] if level is None else level, "rule": rule["id"]}
            if deed["after"] > 0:
                self._order += 1
                heapq.heappush(self.waiting, (now + deed["after"], self._order, made))
            else:
                out.append(made)
        return out

    def dmx(self, universe, slot, level, now):
        """A slot has a new level. The first one heard of a slot is where it stands, not a move: a rule that
        waits for a level is not set off by a console that was there already. A fader is taken up as it stands."""
        before = self.levels.get((universe, slot))
        self.levels[(universe, slot)] = self.stands[(universe, slot)] = level
        out = []
        for rule in self.rules:
            when = rule["when"]
            if when.get("universe") != universe or when.get("slot") != slot:
                continue
            if when["kind"] == "fader" and level != before:
                out += self._do(rule, now, round(level / 255.0, 4))
            elif when["kind"] == "dmx" and before is not None:
                if (when["edge"] == "above" and before < when["level"] <= level) or (when["edge"] == "below" and level < when["level"] <= before):
                    out += self._do(rule, now)
        return out

    def midi(self, event, now):
        """An event of midi.Parser. A controller counts as pressed from the middle of its range up."""
        message, channel, number, value = event[0], event[1], event[2] if event[0] != "bend" else 0, event[-1]
        down = message == "program" or value >= (1 if message == "note" else 64)
        before = self.held.get((channel, number), False) if message == "cc" else not down
        if message == "cc":
            self.held[(channel, number)] = down
        out = []
        for rule in self.rules:
            when = rule["when"]
            if when["kind"] not in MIDI or when["message"] != message or when["channel"] not in (0, channel) or when["number"] != number and message != "bend":
                continue
            if when["kind"] == "midi_fader":
                out += self._do(rule, now, round(value / (16383 if message == "bend" else 127), 4))
            elif down != before and down == (when["edge"] == "pressed"):
                out += self._do(rule, now)
        return out

    def osc(self, address, arguments, now):
        """An OSC message. None if no rule waits for that address."""
        mine = [rule for rule in self.rules if rule["when"]["kind"] == "osc" and rule["when"]["address"] and rule["when"]["address"].lower() == address.strip().lower().rstrip("/")]
        if not mine:
            return None
        if len(arguments) == 1 and not isinstance(arguments[0], str) and not arguments[0]:
            return []    # a button let go
        return [deed for rule in mine for deed in self._do(rule, now)]

    def cue(self, ident, now):
        return [deed for rule in self.rules if rule["when"]["kind"] == "cue" and rule["when"]["cue"] == ident for deed in self._do(rule, now)]

    def opened(self, now):
        return [deed for rule in self.rules if rule["when"]["kind"] == "opened" for deed in self._do(rule, now)]

    def tracker(self, number, x, y, now):
        """Where a tracker is, in metres across the stage and upstage. The first place heard is where it stands."""
        out = []
        for rule in self.rules:
            when = rule["when"]
            if when["kind"] != "tracker" or when["tracker"] != number:
                continue
            within = min(when["x0"], when["x1"]) <= x <= max(when["x0"], when["x1"]) and min(when["y0"], when["y1"]) <= y <= max(when["y0"], when["y1"])
            before = self.inside.get(rule["id"])
            self.inside[rule["id"]] = within
            if before is not None and within != before and within == (when["edge"] == "enters"):
                out += self._do(rule, now)
        return out

    def due(self, now):
        out = []
        while self.waiting and self.waiting[0][0] <= now:
            out.append(heapq.heappop(self.waiting)[2])
        return out
