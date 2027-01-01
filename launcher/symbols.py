"""The symbols a light plot draws fixtures with, and which one suits a fixture type.

A symbol is a few shapes in a square of one by one about its middle: x to the right, y up. What a
fixture hangs from is at the top, and its light leaves at the foot, so that a symbol on a plan can be
turned to where the light goes. Each shape is a tuple:

    ("poly", [(x, y), ...], fill)      closed; fill one of FILLS below
    ("line", [(x, y), ...])            open
    ("circle", x, y, radius, fill)

A fill is "fill" (the colour or shade the type has on this plot), "paper" (white), "ink" (black), "tint"
(a little darker than the type's own) or None. The page draws the same shapes (web/app.js, symbolArt),
and the launcher hands them to it, so they are described here alone.

Standard library only.
"""

import math
import re

FILLS = ("fill", "paper", "ink", "tint", None)


def _box(x0, y0, x1, y1, fill="fill", round_=0.0):
    if not round_:
        return ("poly", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill)
    points = []
    for cx, cy, start in ((x1 - round_, y0 + round_, -90), (x1 - round_, y1 - round_, 0), (x0 + round_, y1 - round_, 90), (x0 + round_, y0 + round_, 180)):
        points += [(cx + round_ * math.cos(math.radians(start + step)), cy + round_ * math.sin(math.radians(start + step))) for step in (0, 30, 60, 90)]
    return ("poly", points, fill)


def _yoke(foot=-0.12):
    """The base and the two arms of a moving light, down to `foot`."""
    return [_box(-0.30, 0.30, 0.30, 0.49, "fill", 0.05), _box(-0.42, foot, -0.33, 0.30, "fill"), _box(0.33, foot, 0.42, 0.30, "fill"), ("line", [(-0.42, 0.30), (0.42, 0.30)])]


def _spots(places, radius, fill):
    return [("circle", x, y, radius, fill) for x, y in places]


_RING = [(0.0, -0.13)] + [(0.155 * math.cos(math.radians(60 * k + 30)), -0.13 + 0.155 * math.sin(math.radians(60 * k + 30))) for k in range(6)]
_BOLT = [(0.05, 0.22), (-0.13, -0.03), (-0.02, -0.03), (-0.06, -0.24), (0.13, 0.04), (0.02, 0.04)]

# Key, what it is called, the group it is listed under, its shapes.
SYMBOLS = [
    ("moving_profile", "Moving Profile", "Moving Lights",
     [*_yoke(), _box(-0.21, -0.18, 0.21, 0.20, "fill", 0.05), ("poly", [(-0.21, -0.16), (0.21, -0.16), (0.15, -0.44), (-0.15, -0.44)], "fill"), ("poly", [(-0.17, -0.44), (0.17, -0.44), (0.17, -0.49), (-0.17, -0.49)], "ink"),
      ("line", [(-0.21, 0.02), (0.21, 0.02)])]),
    ("moving_wash", "Moving Wash", "Moving Lights",
     [*_yoke(), ("circle", 0.0, -0.13, 0.31, "fill"), *_spots(_RING, 0.058, "ink")]),
    ("moving_beam", "Moving Beam", "Moving Lights",
     [*_yoke(), _box(-0.15, -0.16, 0.15, 0.20, "fill", 0.04), ("poly", [(-0.15, -0.16), (0.15, -0.16), (0.0, -0.49)], "ink")]),
    ("moving_strobe", "Moving Strobe", "Moving Lights",
     [("poly", [(-0.5, 0.36), (0.5, 0.36), (0.5, 0.46), (-0.5, 0.46)], "fill"), _box(-0.5, -0.10, -0.43, 0.36, "fill"), _box(0.43, -0.10, 0.5, 0.36, "fill"), _box(-0.40, -0.40, 0.40, 0.28, "fill", 0.04),
      ("poly", [(x * 1.25, y * 1.2 - 0.06) for x, y in _BOLT], "ink")]),
    ("moving_bar", "Moving LED Bar", "Moving Lights",
     [_box(-0.5, 0.10, 0.5, 0.22, "fill"), _box(-0.46, -0.20, 0.46, 0.06, "fill", 0.03), *_spots([(-0.37 + 0.148 * k, -0.07) for k in range(6)], 0.052, "ink")]),
    ("scanner", "Scanner", "Moving Lights",
     [_box(-0.20, -0.14, 0.20, 0.49, "fill", 0.04), ("poly", [(-0.17, -0.20), (0.17, -0.38), (0.21, -0.32), (-0.13, -0.14)], "ink"), ("line", [(-0.20, 0.0), (0.20, 0.0)])]),
    ("profile", "Profile (Ellipsoidal)", "Conventionals",
     [("poly", [(-0.12, 0.49), (0.12, 0.49), (0.12, 0.38), (0.25, 0.24), (0.25, -0.02), (0.15, -0.10), (0.15, -0.44), (0.19, -0.44), (0.19, -0.49), (-0.19, -0.49), (-0.19, -0.44), (-0.15, -0.44), (-0.15, -0.10), (-0.25, -0.02), (-0.25, 0.24),
                (-0.12, 0.38)], "fill"), ("line", [(-0.25, -0.02), (0.25, -0.02)])]),
    ("fresnel", "Fresnel", "Conventionals",
     [("poly", [(-0.24, 0.40), (0.24, 0.40), (0.31, 0.30), (0.31, -0.26), (0.37, -0.34), (0.37, -0.42), (-0.37, -0.42), (-0.37, -0.34), (-0.31, -0.26), (-0.31, 0.30)], "fill"), ("line", [(-0.31, -0.26), (0.31, -0.26)]),
      ("line", [(-0.20, -0.26), (-0.20, -0.14), (-0.10, -0.14), (-0.10, -0.06), (0.10, -0.06), (0.10, -0.14), (0.20, -0.14), (0.20, -0.26)])]),
    ("pc", "PC / Plano-Convex", "Conventionals",
     [("poly", [(-0.24, 0.40), (0.24, 0.40), (0.31, 0.30), (0.31, -0.26), (0.37, -0.34), (0.37, -0.42), (-0.37, -0.42), (-0.37, -0.34), (-0.31, -0.26), (-0.31, 0.30)], "fill"), ("line", [(-0.31, -0.26), (0.31, -0.26)]),
      ("line", [(0.31 * math.cos(math.radians(180 - 15 * k)), -0.26 + 0.2 * math.sin(math.radians(15 * k))) for k in range(13)])]),
    ("par", "PAR", "Conventionals",
     [("poly", [(-0.13, 0.49), (0.13, 0.49), (0.18, 0.28), (0.27, 0.14), (0.27, -0.46), (-0.27, -0.46), (-0.27, 0.14), (-0.18, 0.28)], "fill"), ("line", [(-0.27, 0.14), (0.27, 0.14)]), ("line", [(-0.27, -0.38), (0.27, -0.38)])]),
    ("led_par", "LED PAR", "Conventionals",
     [("circle", 0.0, 0.0, 0.42, "fill"), *_spots([(x * 1.45, (y + 0.13) * 1.45) for x, y in _RING], 0.075, "ink")]),
    ("flood", "Flood / Cyc", "Conventionals",
     [("poly", [(-0.26, 0.32), (0.26, 0.32), (0.48, -0.32), (-0.48, -0.32)], "fill"), ("line", [(-0.34, -0.10), (0.34, -0.10)])]),
    ("followspot", "Followspot", "Conventionals",
     [_box(-0.16, -0.40, 0.16, 0.49, "fill", 0.03), _box(-0.21, -0.49, 0.21, -0.40, "fill"), ("line", [(-0.40, -0.10), (0.40, 0.18)]), ("line", [(-0.40, 0.18), (0.40, -0.10)]), ("circle", 0.0, 0.04, 0.07, "ink")]),
    ("strobe", "Strobe", "LED and Effects",
     [_box(-0.48, -0.34, 0.48, 0.34, "fill", 0.04), ("poly", [(x * 1.35, y * 1.2) for x, y in _BOLT], "ink")]),
    ("blinder", "Blinder", "LED and Effects",
     [_box(-0.42, -0.42, 0.42, 0.42, "fill", 0.04), *[("circle", x, y, 0.165, "paper") for x in (-0.205, 0.205) for y in (-0.205, 0.205)], *_spots([(x, y) for x in (-0.205, 0.205) for y in (-0.205, 0.205)], 0.05, "ink")]),
    ("bar", "LED Bar / Batten", "LED and Effects",
     [_box(-0.5, -0.12, 0.5, 0.12, "fill"), *[("line", [(-0.5 + 0.125 * k, -0.12), (-0.5 + 0.125 * k, 0.12)]) for k in range(1, 8)]]),
    ("panel", "LED Panel", "LED and Effects",
     [_box(-0.5, -0.5, 0.5, 0.5, "fill"), *[("line", [(-0.5 + 0.25 * k, -0.5), (-0.5 + 0.25 * k, 0.5)]) for k in range(1, 4)], *[("line", [(-0.5, -0.5 + 0.25 * k), (0.5, -0.5 + 0.25 * k)]) for k in range(1, 4)]]),
    ("laser", "Laser", "LED and Effects",
     [_box(-0.30, 0.02, 0.30, 0.42, "fill", 0.03), *[("line", [(0.0, 0.02), (0.44 * math.sin(math.radians(a)), 0.02 - 0.5 * math.cos(math.radians(a)))]) for a in (-52, -26, 0, 26, 52)]]),
    ("effect", "Effect", "LED and Effects",
     [("poly", [((0.48 if k % 2 == 0 else 0.22) * math.sin(math.radians(22.5 * k)), (0.48 if k % 2 == 0 else 0.22) * math.cos(math.radians(22.5 * k))) for k in range(16)], "fill"), ("circle", 0.0, 0.0, 0.09, "ink")]),
    ("hazer", "Hazer / Fogger", "LED and Effects",
     [_box(-0.36, -0.40, 0.36, 0.06, "fill", 0.03), *[("circle", x, y, r, "paper") for x, y, r in ((-0.22, 0.20, 0.12), (0.02, 0.29, 0.16), (0.25, 0.20, 0.11))]]),
    ("practical", "Practical / Lamp", "LED and Effects",
     [("circle", 0.0, 0.0, 0.40, "fill"), ("line", [(-0.283, -0.283), (0.283, 0.283)]), ("line", [(-0.283, 0.283), (0.283, -0.283)])]),
    ("dimmer", "Dimmer / Box", "LED and Effects",
     [_box(-0.38, -0.30, 0.38, 0.30, "fill"), ("line", [(-0.38, -0.30), (0.38, 0.30)])]),
    ("circle", "Circle", "Plain Shapes", [("circle", 0.0, 0.0, 0.42, "fill")]),
    ("square", "Square", "Plain Shapes", [_box(-0.38, -0.38, 0.38, 0.38, "fill")]),
    ("triangle", "Triangle", "Plain Shapes", [("poly", [(-0.44, 0.34), (0.44, 0.34), (0.0, -0.44)], "fill")]),
    ("diamond", "Diamond", "Plain Shapes", [("poly", [(0.0, 0.48), (-0.40, 0.0), (0.0, -0.48), (0.40, 0.0)], "fill")]),
    ("hexagon", "Hexagon", "Plain Shapes", [("poly", [(0.44 * math.cos(math.radians(60 * k)), 0.44 * math.sin(math.radians(60 * k))) for k in range(6)], "fill")]),
]
SHAPES = {key: shapes for key, _, _, shapes in SYMBOLS}
LABELS = {key: label for key, label, _, _ in SYMBOLS}
OUTLINE = "outline"    # not a drawing of its own: the fixture's true outline as its models have it

# Those that are as long as their fixture and as deep as it, rather than square: drawn to its own measures.
STRETCHED = ("bar", "moving_bar", "strobe", "panel", "moving_strobe")
# Those whose foot is where their light goes: turned on a plan to where the fixture is aimed.
AIMED = ("profile", "fresnel", "pc", "par", "flood", "followspot", "laser", "scanner")
# How dark each type is that shares a symbol with others, in the order of their names.
SHADES = (1.0, 0.72, 0.45, 0.86, 0.58)

_WORDS = [
    (r"\b(haze|hazer|fog|fogger|smoke|atme|unique|tour hazer|cracker)\b", "hazer"), (r"\blaser\b", "laser"), (r"follow ?spot", "followspot"), (r"\bscan(ner)?\b", "scanner"),
    (r"blinder|mole ?fay|\bmole\b|\bdwe\b", "blinder"), (r"strobe|strike|atomic|\bjdc|flash", "strobe"), (r"\bcyc|flood", "flood"), (r"fresnel", "fresnel"), (r"\bpc\b", "pc"),
    (r"source ?4 ?par|\bs4 ?par|\bpar\b|\bpar ?\d|par ?can", "par"), (r"profile|ellipsoidal|leko|source ?(four|4)|\bers\b", "profile"), (r"\bbar\b|batten|\bstrip\b|sunstrip|tube", "bar"), (r"\bwall\b|\btile\b|panel", "panel"),
    (r"\bdimmer\b|non ?dim|relay|\bpsu\b", "dimmer"),
]


def suited(name, pan=False, tilt=False, beams=(), size=(0.0, 0.0, 0.0)):
    """The symbol for a fixture type: told by whether it pans and tilts, by its beams at rest
    (dicts with "kind", "beam", "field": paperwork.read_plot), by its measures in millimetres and by the words of its name."""
    said = re.sub(r"[@_]", " ", name).casefold()
    word = next((symbol for pattern, symbol in _WORDS if re.search(pattern, said)), None)
    long, short = max(size[0], size[1], 1.0), max(min(size[0], size[1]), 1.0)
    barlike = long / short >= 3.0 and long > 450.0
    if pan and tilt:
        if word in ("strobe", "laser", "scanner"):
            return "moving_strobe" if word == "strobe" else word
        fields = [max(beam["field"], beam["beam"]) for beam in beams]
        kinds = {beam["kind"] for beam in beams}
        if re.search(r"\bbeam\b|sharpy", said) or (fields and len(fields) == 1 and fields[0] <= 7.0):
            return "moving_beam"
        if re.search(r"wash|aura|spiider|fresnel", said) or len(beams) >= 6 or (kinds and kinds <= {"Wash", "Fresnel", "PC"} and "profile" not in said and "spot" not in said):
            return "moving_wash"
        return "moving_profile"
    if tilt:
        return "moving_strobe" if word == "strobe" else "moving_bar" if barlike or word == "bar" or len(beams) >= 6 else "moving_wash"
    if word == "par" and len(beams) >= 1 and re.search(r"led|rgb|quad|hex|tri", said):
        return "led_par"
    if word:
        return word
    if barlike:
        return "bar"
    kinds = {beam["kind"] for beam in beams}
    if not beams:
        return "square"
    if kinds == {"Rectangle"} or len(beams) >= 16:
        return "panel"
    if "Fresnel" in kinds or "PC" in kinds:
        return "fresnel" if "Fresnel" in kinds else "pc"
    return "profile" if kinds == {"Spot"} else "led_par" if re.search(r"led|rgb|cw ?ww|cct", said) else "par"


def shades(chosen):
    """What fills each type's symbol unless its colour was chosen: {name: shade}, types that share a
    symbol told apart by how dark they are. `chosen` is {name: symbol}."""
    count, out = {}, {}
    for name in sorted(chosen, key=str.casefold):
        nth = count.get(chosen[name], 0)
        count[chosen[name]] = nth + 1
        out[name] = SHADES[nth % len(SHADES)]
    return out


def colour_of(text, otherwise=1.0):
    """"#rrggbb" as three shares; `otherwise` for anything else."""
    if isinstance(text, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return tuple(int(text[at:at + 2], 16) / 255.0 for at in (1, 3, 5))
    return otherwise


def _darker(fill):
    return max(fill - 0.18, 0.0) if isinstance(fill, (int, float)) else tuple(part * 0.8 for part in fill)


def _bright(fill):
    return fill if isinstance(fill, (int, float)) else 0.30 * fill[0] + 0.59 * fill[1] + 0.11 * fill[2]


def reach(symbol, wide, deep, angle):
    """The box a symbol fills when it is `wide` by `deep` and turned by `angle` degrees: (left, bottom, right, top) about its middle."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    xs, ys = [], []
    for shape in SHAPES[symbol]:
        points = [(shape[1] + dx * shape[3], shape[2] + dy * shape[3]) for dx in (-1, 1) for dy in (-1, 1)] if shape[0] == "circle" else shape[1]
        for x, y in points:
            xs.append(c * x * wide - s * y * deep)
            ys.append(s * x * wide + c * y * deep)
    return min(xs), min(ys), max(xs), max(ys)


def draw(page, symbol, x, y, wide, deep, angle=0.0, fill=1.0, letters="", line=0.55, stroke=0.0):
    """Draws a symbol about x, y, `wide` by `deep` points, turned anticlockwise by `angle` degrees.
    `letters`, a few at most, are set upright on it."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))

    def place(px, py):
        px, py = px * wide, py * deep
        return x + c * px - s * py, y + s * px + c * py
    ink = stroke if _bright(fill) > 0.35 else 1.0    # on a dark fixture the details are white
    fills = {"fill": fill, "paper": 1.0, "ink": ink, "tint": _darker(fill)}
    for shape in SHAPES[symbol]:
        if shape[0] == "poly":
            page.polygon([place(*point) for point in shape[1]], stroke=stroke, fill=fills.get(shape[2]), width=line)
        elif shape[0] == "line":
            page.polygon([place(*point) for point in shape[1]], stroke=stroke if ink == stroke else ink, width=line * 0.8, closed=False)
        else:
            cx, cy = place(shape[1], shape[2])
            small = shape[4] == "ink"
            page.circle(cx, cy, shape[3] * min(wide, deep), stroke=None if small else stroke, fill=fills.get(shape[4]), width=line)
    if letters:
        size = min(max(min(wide, deep) * 0.42, 4.0), 11.0)
        page.text(x, y - size * 0.36 - (0.06 * deep if symbol.startswith("moving") else 0.0) * c, letters, size=size, font="bold", align="center", halo=size * 0.16)
