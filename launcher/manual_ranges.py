"""What each stretch of a DMX channel's values does, as a fixture's manual lists it: "0-9 Open, 10-19 Red".

The Fixture Builder spreads a wheel's colours and gobos evenly over their channel unless told otherwise.
A console sends the values the real fixture expects, so for the right colour to come up the manual's own
ranges are needed. A description (fixture_builder.check) keeps them under "ranges":

    {"color_wheel": [{"from": 0, "does": "slot", "slot": 1}, {"from": 10, "does": "slot", "slot": 2},
                     {"from": 128, "does": "spin"}], "shutter": [{"from": 0, "does": "closed"}, ...]}

Each range runs up to the value before the next one's, the last to 255; slot 1 of a wheel is open. DOES
says what a range of each kind of channel can do; `usual` is the spread of a channel nobody has set;
`read` makes ranges of a table copied out of a manual. Standard library only.
"""

from __future__ import annotations

import re

_STROBES = [("closed", "Closed"), ("open", "Open"), ("strobe", "Strobe, Slow to Fast"), ("strobe_down", "Strobe, Fast to Slow"),
            ("pulse", "Pulse, Slow to Fast"), ("pulse_down", "Pulse, Fast to Slow"),
            ("random", "Random Strobe, Slow to Fast"), ("random_down", "Random Strobe, Fast to Slow")]
_SPINS = [("spin", "Wheel Spins, Slow to Fast"), ("spin_down", "Wheel Spins, Fast to Slow"),
          ("spin_back", "Wheel Spins Backward, Slow to Fast"), ("spin_back_down", "Wheel Spins Backward, Fast to Slow")]
_TURNS = [("index", "Position, 0 to 360°"), ("turn", "Rotates, Slow to Fast"), ("turn_down", "Rotates, Fast to Slow"),
          ("turn_back", "Rotates Backward, Slow to Fast"), ("turn_back_down", "Rotates Backward, Fast to Slow"),
          ("both", "Rotates Backward to Forward, Stopped Midway"), ("stop", "Stopped")]
_NOTHING = [("nothing", "No Function")]

# Channel key -> what a range of it can do. Those in SLOTTED also name a slot of the wheel.
DOES = {
    "shutter": _STROBES + _NOTHING,
    "strobe": _STROBES + _NOTHING,
    "color_wheel": [("slot", "Colour"), ("half", "Split: Colour and the Next")] + _SPINS + _NOTHING,
    "gobo": [("slot", "Gobo"), ("shake", "Gobo, Shaking"), ("turn", "Gobo, Rotating"), ("turn_back", "Gobo, Rotating Backward")] + _SPINS + _NOTHING,
    "gobo_rotation": _TURNS + _NOTHING,
    "prism": [("out", "Out"), ("in", "In"), ("turn", "In, Rotates, Slow to Fast"), ("turn_down", "In, Rotates, Fast to Slow"),
              ("turn_back", "In, Rotates Backward, Slow to Fast"), ("turn_back_down", "In, Rotates Backward, Fast to Slow")] + _NOTHING,
    "prism_rotation": _TURNS + _NOTHING,
}
SLOTTED = ("slot", "half", "shake", "turn", "turn_back")    # of a colour or gobo wheel
MOST = 128                                                  # ranges on one channel


def has_slot(key, does):
    return key in ("color_wheel", "gobo") and does in SLOTTED


def usual(key, colors, gobos):
    """The ranges a channel is given when its manual's have not been filled in: `colors` and `gobos` how many each wheel has after its open slot."""
    if key in ("color_wheel", "gobo"):
        count = 1 + (colors if key == "color_wheel" else gobos)
        return [{"from": round(k * 256 / count), "does": "slot", "slot": k + 1} for k in range(count)]
    return [dict(entry) for entry in {
        "shutter": [{"from": 0, "does": "closed"}, {"from": 32, "does": "open"}, {"from": 64, "does": "strobe"}, {"from": 224, "does": "open"}],
        "strobe": [{"from": 0, "does": "open"}, {"from": 10, "does": "strobe"}],
        "prism": [{"from": 0, "does": "out"}, {"from": 128, "does": "in"}],
    }.get(key, [{"from": 0, "does": "index"}, {"from": 128, "does": "both"}])]


# ------------------------------------------------------------------------------ a manual's table

# "0-9", "000 – 009", "10 to 19", "0…9"; not degrees, percent, hertz or a 16-bit pair.
_SPAN = re.compile(r"(?<![\d.,/])(\d{1,3})\s*(?:-|–|—|−|~|÷|\.{2,3}|…|\bto\b|<\s*>|↔)\s*(\d{1,3})(?![\d.,]*\d)(?!\s*(?:%|°|º|deg|hz|k\b|mm))", re.I)
_LONE = re.compile(r"^[ \t]*(\d{1,3})(?=[ \t:=|]+[^\W\d])", re.M)

# Words of colours manuals use, with a colour for each: a start, to be corrected by eye.
COLOR_WORDS = [
    ("light blue", "#30b0ff"), ("dark blue", "#1018c0"), ("sky blue", "#40b8ff"), ("congo blue", "#3010b0"), ("congo", "#3010b0"), ("deep blue", "#1018c0"),
    ("light green", "#70f080"), ("dark green", "#008838"), ("deep green", "#008838"), ("deep red", "#c00010"), ("dark red", "#c00010"), ("light yellow", "#fff080"),
    ("light pink", "#ffb0d0"), ("hot pink", "#ff3090"), ("light rose", "#ffb8c8"), ("ctb", "#b8d0ff"), ("cto", "#ffb46b"), ("minus green", "#ffd0e8"),
    ("ultraviolet", "#4000a0"), ("uv", "#4000a0"), ("red", "#e8182b"), ("orange", "#ff7a12"), ("amber", "#ffa010"), ("yellow", "#ffd60a"), ("lime", "#a8f020"),
    ("green", "#21c25e"), ("aquamarine", "#20e0b0"), ("aqua", "#00e0c0"), ("turquoise", "#10d8c0"), ("teal", "#00a090"), ("cyan", "#16c7e8"), ("blue", "#1f3fff"),
    ("indigo", "#4020c8"), ("violet", "#7a30ff"), ("purple", "#8020e8"), ("lavender", "#9b7bff"), ("magenta", "#e01ce0"), ("fuchsia", "#f020b0"),
    ("pink", "#ff6fae"), ("rose", "#ff80a0"), ("salmon", "#ff9078"), ("peach", "#ffb890"), ("gold", "#ffc030"), ("straw", "#ffe890"),
]


def color_of(name):
    """A colour for a filter's name, white if it says none."""
    lower = name.lower()
    for word, hex_ in COLOR_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lower):
            return hex_
    return "#ffffff"


def spans(text):
    """[(from, to, what it says)] of a table copied out of a manual: a range of values and the words that go
    with it, which stand after it, or before it where the table has its values last."""
    found = [(m.start(), m.end(), int(m.group(1)), int(m.group(2))) for m in _SPAN.finditer(text)]
    taken = [(start, end) for start, end, _low, _high in found]
    for m in _LONE.finditer(text):
        if not any(start < m.end() and m.start() < end for start, end in taken):
            found.append((m.start(), m.end(), int(m.group(1)), None))    # one value: it holds until the next
    found.sort()
    kept, last = [], -1
    for start, end, low, high in found:
        # Values only go up in such a table: a figure that does not belongs to the words ("Gobo 1-3").
        if low <= (low if high is None else high) <= 255 and low > last:
            kept.append((start, end, low, high))
            last = low if high is None else high
    if not kept:
        return []
    kept = [(start, end, low, high if high is not None else kept[k + 1][2] - 1 if k + 1 < len(kept) else 255) for k, (start, end, low, high) in enumerate(kept)]

    def words(part):
        part = re.sub(r"\b\d{1,3}\s*%?\s*[-–—]\s*\d{1,3}\s*%", " ", part)    # a column of the same in percent
        return re.sub(r"\s+", " ", part).strip(" \t:;=|,.-–—•*")

    after = [words(text[end:kept[k + 1][0] if k + 1 < len(kept) else len(text)]) for k, (_start, end, _low, _high) in enumerate(kept)]
    before = [words(text[kept[k - 1][1] if k else 0:start]) for k, (start, _end, _low, _high) in enumerate(kept)]
    said = before if before[0] and not after[-1] else after
    return [(low, high, what) for (_start, _end, low, high), what in zip(kept, said)]


def _way(lower):
    """"", "_down", "_back" or "_back_down": which way something turns and whether it slows as the value rises."""
    back = re.search(r"\bccw\b|counter|anti|backward|reverse|\bleft\b", lower)
    slow, fast = lower.find("slow"), lower.find("fast")
    down = (0 <= fast < slow) or bool(re.search(r"decreas", lower))
    return ("_back" if back else "") + ("_down" if down else "")


def _idle(lower):
    return bool(re.search(r"\bno (?:function|effect)|\bnot used|\bunused|\breserved|\bidle\b|\bno op", lower))


def _strobe(lower):
    down = "_down" if _way(lower).endswith("_down") else ""
    if re.search(r"\bno strobe|strobe off|without strobe", lower):
        return "open"
    for word, does in (("random", "random"), ("puls", "pulse"), ("strob", "strobe"), ("flash", "strobe")):
        if word in lower:
            return does + down
    if re.search(r"\bopen|\blamp on|\bon\b|full", lower):
        return "open"
    return "closed" if re.search(r"clos|black ?out|\bshut\b|\boff\b|no light|\bdark", lower) else ""


def _turning(lower):
    if re.search(r"\bstop|no rotation|\bstill\b", lower):
        return "stop"
    if re.search(r"index|position|angle|\bfix|static", lower) and not re.search(r"speed|\bfast|\bslow", lower):
        return "index"
    if re.search(r"rotat|spin|\bc?cw\b|clockwise|forward|backward|reverse|\bfast|\bslow", lower):
        return "turn" + _way(lower)
    return ""


def _prism(lower):
    if re.search(r"\bout\b|\boff\b|\bopen\b|no prism|\bnone\b|without|exclud", lower):
        return "out"
    if re.search(r"rotat|spin|\bc?cw\b|clockwise", lower) and not re.search(r"index|position", lower):
        return "turn" + _way(lower)
    return "in" if re.search(r"\bin\b|\bon\b|insert|facet|prism|effect|index", lower) else ""


_SPINNING = r"rotat|spin|rainbow|scroll|\bcycl|continuous|flow|\bc?cw\b|clockwise"
_OPEN = r"\bopen\b|\bwhite\b|no colou?r|\bno gobo|\bempty\b|\bhole\b"


def read(key, text, colors=(), gobos=0, most_gobos=14):
    """(ranges, colours, gobos, not understood) of a manual's table for one channel. A table that names
    colours or gobos is the wheel, in the wheel's order: it takes the place of `colors` ([{"name", "hex"}],
    of which a colour of the same name keeps its hex) and `gobos` (their number). What could not be
    understood is a list of [from, words]: a range given no function, or a colour whose name says none."""
    before, colors, gobos_before, gobos = [dict(entry) for entry in colors], [], gobos, 0
    listed = spans(text)
    ranges, unread, splits = [], [], []

    def put(low, does, slot=0):
        ranges.append({"from": low, "does": does, **({"slot": slot} if has_slot(key, does) else {})})

    names = {}    # a gobo that is only named, by its name
    shaken = turned = 0
    for low, high, what in listed:
        # A stretch the table leaves out does nothing.
        if ranges and low > ended + 1:
            put(ended + 1, "nothing")
        elif not ranges and low > 0:
            put(0, "nothing")
        ended = high
        lower = what.lower()
        does, slot = "", 0
        if not lower or _idle(lower):
            put(low, "nothing")
            if not lower:
                unread.append([low, what])
            continue
        if key in ("shutter", "strobe"):
            does = _strobe(lower)
        elif key in ("gobo_rotation", "prism_rotation"):
            does = _turning(lower)
        elif key == "prism":
            does = _prism(lower)
        elif key == "color_wheel":
            if re.search(r"\bstop|no (?:rotation|scroll|spin)", lower):
                does, slot = "slot", 1
            elif re.search(_SPINNING, lower):
                does = "spin" + _way(lower)
            elif len(re.split(r"\s*(?:\+|/|&|→|->)\s*|\s+(?:and|to)\s+", what)) == 2:
                splits.append((len(ranges), low, what))    # once every colour is known
                does, slot = "slot", 1
            elif re.search(_OPEN, lower) and color_of(what) == "#ffffff":
                does, slot = "slot", 1
            else:
                does, slot = "slot", _color_slot(colors, what)
                if color_of(what) == "#ffffff" and _known_slot(before, what) is None:
                    unread.append([low, what])
        elif key == "gobo":
            number = re.search(r"(?:gobo|pattern|g)\s*(?:no\.?|#)?\s*(\d{1,2})\b|^(\d{1,2})\b", lower)
            whole = re.search(r"wheel|rainbow|scroll|\bcycl|continuous|all gobos", lower)
            shaking = re.search(r"shak|jitter|bounc|wobbl", lower)
            spinning = re.search(_SPINNING, lower)
            if re.search(r"\bstop|no (?:rotation|scroll|spin)", lower) and not number:
                does, slot = "slot", 1
            elif spinning and (whole or not number) and not shaking:
                does = "spin" + _way(lower)
            elif re.search(_OPEN, lower) and not number:
                does, slot = "slot", 1
            else:
                does = "shake" if shaking else "turn" + _way(lower).replace("_down", "") if spinning else "slot"
                if number:
                    slot = int(number.group(1) or number.group(2)) + 1
                elif does == "shake":    # "Shake, slow to fast" after the gobos themselves: in their order
                    shaken += 1
                    slot = shaken + 1
                elif does != "slot":
                    turned += 1
                    slot = turned + 1
                else:
                    slot = names.setdefault(lower, len(names) + 2)
                if not 1 <= slot <= most_gobos + 1:
                    does = ""
                else:
                    gobos = max(gobos, slot - 1)
        if not does:
            unread.append([low, what])
        put(low, does or "nothing", slot)
    if listed and ended < 255:
        put(ended + 1, "nothing")

    # Split colours: two that lie side by side on the wheel are the wheel standing between them.
    for index, low, what in splits:
        first, second = (part.strip() for part in re.split(r"\s*(?:\+|/|&|→|->)\s*|\s+(?:and|to)\s+", what))
        a, b = _known_slot(colors, first), _known_slot(colors, second)
        count = len(colors) + 1
        if a and b and (b - a) % count == 1:
            ranges[index] = {"from": low, "does": "half", "slot": a}
        elif a and b and (a - b) % count == 1:
            ranges[index] = {"from": low, "does": "half", "slot": b}
        else:
            ranges[index] = {"from": low, "does": "slot", "slot": _color_slot(colors, what)}
    for entry in colors:
        known = _known_slot(before, entry["name"])
        if known and known > 1:
            entry["hex"] = before[known - 2]["hex"]
    return ranges[:MOST], colors or before, gobos or gobos_before, unread


def _plain(name):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\b(?:colou?r|filter|full|slot|position)\b", " ", name.lower())).strip()


def _known_slot(colors, name):
    """The slot of a colour by its name, 1 for the open one; None if the wheel has none of that name."""
    if re.search(_OPEN, name.lower()) and color_of(name) == "#ffffff":
        return 1
    wanted = _plain(name)
    return next((k + 2 for k, entry in enumerate(colors) if _plain(entry["name"]) == wanted), None)


def _color_slot(colors, what):
    """The slot of a colour, put on the wheel if it is not there yet."""
    slot = _known_slot(colors, what)
    if slot is None:
        colors.append({"name": what[:40], "hex": color_of(what)})
        slot = len(colors) + 1
    return slot
