"""A show on paper, as PDF: a light plot drawn to scale, and the lists a crew works from.

`plot_pdf` draws three sheets: the rig from above, from the house and from stage left. Every
fixture is drawn at its true size where it hangs, with its ID and its patch beside it; the
scenery is drawn as the boxes its pieces fill. `paperwork_pdf` writes a summary (what there is
of each type, what each layer weighs and draws, how full each universe is), the fixture schedule
with every fixture's place, and the patch in address order.

Both work from what the core says about a show: the patch rows of `vizcore_inspect --patch` as
the launcher reads them, and the output of `vizcore_inspect --plot` (`read_plot`). Lengths arrive
in millimetres in MVR's coordinates: X toward stage left (the audience's right), Y upstage, Z up.

Standard library only.
"""

import math
import re
import time

import pdf
import rigging
from pdf import MM

# Sheets a plot can be drawn on: label, width and height in millimetres lying on its side, and
# the size its lists are printed on.
PAPERS = {
    "a4": ("A4", 297.0, 210.0, "a4"),
    "a3": ("A3", 420.0, 297.0, "a4"),
    "a2": ("A2", 594.0, 420.0, "a4"),
    "a1": ("A1", 841.0, 594.0, "a4"),
    "a0": ("A0", 1189.0, 841.0, "a4"),
    "letter": ("Letter", 279.4, 215.9, "letter"),
    "tabloid": ("Tabloid, 11 x 17 in", 431.8, 279.4, "letter"),
    "arch_c": ("Arch C, 18 x 24 in", 609.6, 457.2, "letter"),
    "arch_d": ("Arch D, 24 x 36 in", 914.4, 609.6, "letter"),
    "arch_e": ("Arch E, 36 x 48 in", 1219.2, 914.4, "letter"),
}
UNITS = ("metric", "imperial")

METRIC_SCALES = [10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000, 5000]
# How many times smaller than life, and how a drawing in feet and inches says so.
IMPERIAL_SCALES = [(12, '1" = 1\'-0"'), (16, '3/4" = 1\'-0"'), (24, '1/2" = 1\'-0"'), (32, '3/8" = 1\'-0"'), (48, '1/4" = 1\'-0"'),
                   (64, '3/16" = 1\'-0"'), (96, '1/8" = 1\'-0"'), (128, '3/32" = 1\'-0"'), (192, '1/16" = 1\'-0"'),
                   (384, '1/32" = 1\'-0"'), (768, '1/64" = 1\'-0"'), (1536, '1/128" = 1\'-0"')]
FOOT = 304.8

# The sheets: which way is across the sheet, which way is up it, and which way points at
# whoever is looking; then what to write at the four edges of the drawing (left, right, bottom, top).
# The last is the plan again, with the light on the floor instead of the labels.
VIEWS = [
    ("plan", "Plan view", "from above", (1, 0, 0), (0, 1, 0), (0, 0, 1), ("STAGE RIGHT", "STAGE LEFT", "AUDIENCE", "UPSTAGE")),
    ("front", "Front view", "from the house", (1, 0, 0), (0, 0, 1), (0, -1, 0), ("STAGE RIGHT", "STAGE LEFT", "", "")),
    ("side", "Side view", "from stage left", (0, 1, 0), (0, 0, 1), (1, 0, 0), ("AUDIENCE", "UPSTAGE", "", "")),
    ("lux", "Light levels", "on the floor, everything at full", (1, 0, 0), (0, 1, 0), (0, 0, 1), ("STAGE RIGHT", "STAGE LEFT", "AUDIENCE", "UPSTAGE")),
]
LUX_CELL = 250.0    # millimetres of floor per reading

# What tells one fixture type from another inside its outline. After these eight, the same
# again on a grey outline.
MARKS = ["plain", "circle", "cross", "dot", "plus", "ring", "bar", "double"]

REMARKS = {"unpatched": "no address", "past_end": "runs past the end of its universe", "overlap": "shares addresses",
           "nomode": "mode not found: first mode used", "moved": "moved", "added": "added in Openviz",
           "repatched": "re-patched", "remoded": "mode changed"}


# ------------------------------------------------------------------------------------- reading

# What can be changed about a show's plot and paperwork, kept beside the show by the launcher
# ("<show>.paper.json"), and what each is when nothing was said. Text fields go into the title
# block and the lists' heads; empty ones are left out.
PAPER_TEXT = ("title", "event", "venue", "designer", "drawn_by", "company", "contact", "revision", "revision_note", "date", "notes")
PAPER_SHEETS = ("plan", "front", "side", "lux")
PAPER_LISTS = ("summary", "schedule", "positions", "patch", "wheels")
PAPER_LABELS = ("id_patch", "id", "patch", "purpose", "none")    # what is written beside each fixture on the plan
PAPER_FOCUS = ("marks", "lines", "none")    # focus points on the plot: marked, marked with a line from each fixture focused there, or left off
FIXTURE_FIELDS = ("purpose", "colour", "note")
FOCUS_DEGREES = 3.0    # a fixture that does not move counts as focused on a point its beam at rest passes this near
LOGO_HEIGHT = 14.0 * 72.0 / 25.4    # how tall a logo stands at the head of a plot's title block (14 mm)
LOGO_LIST_HEIGHT = 24.0             # and at the head of a page of lists, in points


def spacing_stops(length_mm, places, near=50.0):
    """Where a chain of dimensions along a truss has its ticks: its two ends and what hangs on it, whatever hangs
    within `near` of the last as one, and what hangs past an end left out."""
    stops = [0.0]
    for place in sorted(places):
        if place - stops[-1] >= near and length_mm - place >= near:
            stops.append(place)
    return stops + [length_mm]


def paper_edits(edits=None):
    """`edits` as the plot and paperwork use them: every field there, as given or as it is by default."""
    edits = edits if isinstance(edits, dict) else {}
    out = {key: str(edits.get(key) or "") for key in PAPER_TEXT}
    sheets, lists = edits.get("sheets") or {}, edits.get("lists") or {}
    out["dimensions"] = (edits or {}).get("dimensions", True) is not False    # each truss's length and height, on the plot
    out["spacing"] = edits.get("spacing") is True    # and on the plan how far apart what hangs on it is
    out["sheets"] = {key: sheets.get(key, True) is not False for key in PAPER_SHEETS}
    out["lists"] = {key: lists.get(key, True) is not False for key in PAPER_LISTS}
    out["labels"] = edits.get("labels") if edits.get("labels") in PAPER_LABELS else "id_patch"
    out["focus"] = edits.get("focus") if edits.get("focus") in PAPER_FOCUS else "marks"
    types = edits.get("types") if isinstance(edits.get("types"), dict) else {}
    out["types"] = {name: {"name": str((entry or {}).get("name") or ""), "hidden": bool((entry or {}).get("hidden"))}
                    for name, entry in types.items() if isinstance(entry, dict)}
    fixtures = edits.get("fixtures") if isinstance(edits.get("fixtures"), dict) else {}
    out["fixtures"] = {uuid: {key: str((entry or {}).get(key) or "") for key in FIXTURE_FIELDS} for uuid, entry in fixtures.items() if isinstance(entry, dict)}
    out["logo"] = str(edits.get("logo") or "")    # a picture file's whole path: the show's or the company's logo
    return out


LOGO_ENDINGS = (".png", ".jpg", ".jpeg")


def logo_in(document, logo):
    """A logo held in `document`: (the name pages draw it by, width, height), or None. `logo` is
    {"jpeg": bytes} or {"width", "height", "rgb"}, as the launcher reads the file."""
    if not isinstance(logo, dict):
        return None
    if logo.get("jpeg"):
        return document.jpeg(logo["jpeg"])
    try:
        return document.image(logo["width"], logo["height"], logo["rgb"]), logo["width"], logo["height"]
    except (KeyError, TypeError, ValueError):
        return None


def draw_logo(page, held, x, y, width, height):
    """`held` (logo_in) fitted into the box whose lower left is x, y, keeping its shape, at the box's
    left and middle height. Returns how wide it was drawn."""
    name, across, down = held
    grow = min(width / across, height / down)
    page.image(x, y + (height - down * grow) / 2.0, across * grow, down * grow, name)
    return across * grow


def dress_rows(rows, edits):
    """The patch rows as the paper shows them: types left out gone, types renamed renamed."""
    out = []
    for row in rows:
        entry = edits["types"].get(type_name(row), {})
        if entry.get("hidden"):
            continue
        out.append(dict(row, type=entry["name"]) if entry.get("name") else row)
    return out


def title_of(show, edits):
    return edits["title"] or (show[:-4] if show.lower().endswith(".mvr") else show)


def read_plot(text):
    """What `vizcore_inspect --plot` printed, as
    {"types": {number: (low, high)}, "places": {uuid: (type number, placing)}, "objects": [...],
    "beams": {uuid: [{"origin", "direction", "lumens", "beam", "field", "intensity", "kind"}, ...]},
    "outlines": {number: [(x, y, z), ...]}}: the points that outline a type from above, the front and the side.
    A beam is as it stands at rest with the dimmer full: where the light leaves (millimetres)
    and which way (a unit vector), its flux and its angles.
    A placing is twelve numbers: the three axes and the origin of an MVR matrix. An object is
    {"kind", "uuid", "name", "layer", "class", "boxes": [(placing, low, high)]}. "unplaced" counts the
    fixtures the rig file gives no place, which have no place and no beams here. Lines that are not
    as expected are passed over."""
    types, places, objects, by_uuid, beams, outlines = {}, {}, [], {}, {}, {}
    unplaced = 0
    for line in text.splitlines():
        parts = line.split("\t")
        try:
            if parts[0] == "points" and len(parts) >= 11 and (len(parts) - 2) % 3 == 0:
                numbers = [float(part) for part in parts[2:]]
                if all(math.isfinite(number) for number in numbers):
                    outlines[int(parts[1])] = [tuple(numbers[k:k + 3]) for k in range(0, len(numbers), 3)]
                continue
            if parts[0] == "unplaced" and len(parts) == 2:
                unplaced = max(0, int(parts[1]))
                continue
            if parts[0] == "beam" and len(parts) == 14:
                numbers = [float(part) for part in parts[3:13]]
                if all(math.isfinite(number) for number in numbers) and parts[13] != "None":    # a beam that only glows lights nothing
                    beams.setdefault(parts[1], []).append({"origin": tuple(numbers[0:3]), "direction": tuple(numbers[3:6]), "lumens": numbers[6],
                                                           "beam": numbers[7], "field": numbers[8], "intensity": numbers[9], "kind": parts[13]})
                continue
            if parts[0] == "object" and len(parts) == 6:
                made = {"kind": parts[1], "uuid": parts[2], "name": parts[3], "layer": parts[4], "class": parts[5], "boxes": []}
                objects.append(made)
                by_uuid[parts[2]] = made
                continue
            first = {"type": 2, "place": 3, "box": 2}.get(parts[0])
            if first is None or len(parts) != {"type": 8, "place": 15, "box": 20}[parts[0]]:
                continue
            numbers = tuple(float(part) for part in parts[first:])
            if not all(math.isfinite(number) for number in numbers):
                continue
            if parts[0] == "type":
                types[int(parts[1])] = (numbers[:3], numbers[3:])
            elif parts[0] == "place":
                places[parts[1]] = (int(parts[2]), numbers)
            elif parts[1] in by_uuid:
                by_uuid[parts[1]]["boxes"].append((numbers[:12], numbers[12:15], numbers[15:]))
        except ValueError:
            continue
    return {"types": types, "places": places, "objects": objects, "beams": beams, "unplaced": unplaced, "outlines": outlines}


def standing_screen(name, width, height, x, y, z, turn, curve=0.0):
    """A screen added in Openviz, as an object of a plot: upright, `width` by `height`, the middle
    of its lower edge at x, y, z, turned by `turn` degrees anticlockwise seen from above (at 0 it
    faces the house). Drawn 80 mm thick, behind its face. One that is curved (by `curve` degrees in
    all, its ends coming forward above 0) is drawn as straight lengths of ten degrees or less."""
    if abs(curve) >= 0.5:
        parts = max(2, math.ceil(abs(curve) / 10.0))
        bend, boxes = math.radians(curve), []
        radius = width / bend
        c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        for index in range(parts):
            angle = ((index + 0.5) / parts - 0.5) * bend
            across, forward = radius * math.sin(angle), radius * (1.0 - math.cos(angle))
            cc, ss = math.cos(math.radians(turn) - angle), math.sin(math.radians(turn) - angle)    # each length turns toward the middle
            placing = (cc, ss, 0.0, -ss, cc, 0.0, 0.0, 0.0, 1.0, x + c * across + s * forward, y + s * across - c * forward, float(z))
            half = abs(radius) * math.tan(abs(bend) / parts / 2.0)
            boxes.append((placing, (-half, 0.0, 0.0), (half, 80.0, float(height))))
        return {"kind": "VideoScreen", "uuid": "", "name": name, "layer": "", "class": "", "boxes": boxes}
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    placing = (c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0, float(x), float(y), float(z))    # its own Y runs back from the face
    return {"kind": "VideoScreen", "uuid": "", "name": name, "layer": "", "class": "",
            "boxes": [(placing, (-width / 2.0, 0.0, 0.0), (width / 2.0, 80.0, float(height)))]}


def projector_box(name, x, y, z, turn, tilt, roll=0.0):
    """A projector added in Openviz, as an object of a plot: a box 0.5 m wide, 0.6 m deep and 0.25 m
    high behind its lens at x, y, z, throwing upstage at 0, turned anticlockwise seen from above and
    tilted up and rolled clockwise as seen from behind it, as Openviz has it."""
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    cp, sp = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
    # Its own X the picture's right, Y where it throws, Z its up.
    right, throw, up = (c, s, 0.0), (-s * cp, c * cp, sp), (s * sp, -c * sp, cp)
    cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))    # its right side goes down
    right, up = tuple(r * cr - u * sr for r, u in zip(right, up)), tuple(u * cr + r * sr for r, u in zip(right, up))
    placing = (*right, *throw, *up, float(x), float(y), float(z))
    return {"kind": "Projector", "uuid": "", "name": name, "layer": "", "class": "",
            "boxes": [(placing, (-250.0, -600.0, -125.0), (250.0, 0.0, 125.0))]}


def on_stage(row):
    return "notype" not in row["notes"] and "removed" not in row["notes"]


def natural(text):
    """Sorts "2" before "10" and "A2" before "A10"."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.casefold()) for part in re.split(r"(\d+)", str(text)) if part]


def type_name(row):
    return row["type"].replace("@", " ").strip() or "(no type)"


def patch_of(row):
    return f"{row['universe']}.{row['address']:03d}" if row["universe"] > 0 else ""


def focus_points(plot):
    """The show's focus points as the paper uses them: [{"uuid", "name", "place": (x, y, z)}], millimetres."""
    out = []
    for point in plot.get("focus_points") or []:
        try:
            at = tuple(float(value) for value in point["place"])
        except (KeyError, TypeError, ValueError):
            continue
        if len(at) == 3 and all(math.isfinite(value) for value in at):
            out.append({"uuid": str(point.get("uuid") or ""), "name": str(point.get("name") or "").strip() or "Focus point", "place": at})
    return out


def focus_of(rows, plot, points=None):
    """Which focus point each fixture is focused on: {fixture uuid: focus point}, the points being
    `points` (what focus_points made of the plot) so that they can be told by identity.

    The one the rig file aims it at, where it names one. Otherwise, for a fixture that neither pans
    nor tilts, the point its beams at rest point nearest to, if that is within FOCUS_DEGREES: so a
    par aimed at a point in Openviz, or turned toward it by hand in the editor, is listed with it
    for as long as it stays so, and nothing has to be kept in step."""
    points = focus_points(plot) if points is None else points
    named = {point["uuid"].upper(): point for point in points if point["uuid"]}
    out = {}
    for row in rows:
        told = named.get(str(row.get("focus") or "").upper())
        if told:
            out[row["uuid"]] = told
            continue
        beams = plot.get("beams", {}).get(row["uuid"])
        if not beams or row.get("has_pan") or row.get("has_tilt"):
            continue
        origin = tuple(sum(beam["origin"][axis] for beam in beams) / len(beams) for axis in range(3))
        along = tuple(sum(beam["direction"][axis] for beam in beams) for axis in range(3))
        size = math.sqrt(dot(along, along))
        if size < 1e-9:
            continue
        best = None
        for point in points:
            to = tuple(point["place"][axis] - origin[axis] for axis in range(3))
            far = math.sqrt(dot(to, to))
            if far < 1.0:
                continue
            off = math.degrees(math.acos(max(-1.0, min(1.0, dot(to, along) / (far * size)))))
            if off <= FOCUS_DEGREES and (best is None or off < best[0]):
                best = (off, point)
        if best:
            out[row["uuid"]] = best[1]
    return out


# ------------------------------------------------------------------------------------ geometry

def place(placing, point):
    """Where a point of something stands on stage, given how that thing is placed."""
    ux, uy, uz, vx, vy, vz, wx, wy, wz, ox, oy, oz = placing
    x, y, z = point
    return (x * ux + y * vx + z * wx + ox, x * uy + y * vy + z * wy + oy, x * uz + y * vz + z * wz + oz)


def corners(placing, low, high):
    return [place(placing, (x, y, z)) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]


def hull(points):
    """The outline that a rubber band round `points` would take, anticlockwise."""
    points = sorted(set((round(x, 4), round(y, 4)) for x, y in points))
    if len(points) < 3:
        return points

    def turn(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for point in points:
        while len(lower) >= 2 and turn(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    for point in reversed(points):
        while len(upper) >= 2 and turn(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def bounds(points):
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


# ------------------------------------------------------------------------------------ measures

def length(mm, units):
    """A length as a drawing in those units writes it: 12.34 (metres), or 40'-6"."""
    if units == "imperial":
        inches = int(round(abs(mm) / 25.4))
        sign = "-" if mm < 0 and inches else ""
        return f"{sign}{inches // 12}'-{inches % 12}\""
    value = f"{mm / 1000.0:.2f}"
    return "0.00" if value == "-0.00" else value


def weight(kg, units):
    if not kg:
        return ""
    return f"{kg * 2.2046226:,.1f} lb" if units == "imperial" else f"{kg:,.1f} kg"


def power(watts):
    if not watts:
        return ""
    return f"{watts / 1000.0:,.2f} kW" if watts >= 10000 else f"{watts:,.0f} W"


def choose_scale(needed, units):
    """The standard scale at which something `needed` times smaller than life still fits: (how many times smaller, how it is written)."""
    if units == "imperial":
        return next((entry for entry in IMPERIAL_SCALES if entry[0] >= needed), IMPERIAL_SCALES[-1])
    scale = next((entry for entry in METRIC_SCALES if entry >= needed), METRIC_SCALES[-1])
    return scale, f"1:{scale}"


def grid_step(scale, units):
    """How far apart the grid lines are, in millimetres on stage, so that they are at least 7 mm apart on paper."""
    steps = [FOOT * feet for feet in (1, 2, 5, 10, 20, 50, 100, 200, 500)] if units == "imperial" else \
        [500.0, 1000.0, 2000.0, 5000.0, 10000.0, 20000.0, 50000.0, 100000.0]
    return next((step for step in steps if step / scale >= 7.0), steps[-1])


def grid_label(mm, units):
    if units == "imperial":
        return f"{int(round(mm / FOOT))}'"
    metres = mm / 1000.0
    return f"{metres:g}"


# ------------------------------------------------------------------------------- light levels

def candela(beam):
    """A beam's intensity in candela: its flux spread evenly over its field cone."""
    half = math.radians(min(max(beam["field"], 0.5), 179.0) / 2.0)
    return beam["lumens"] * beam["intensity"] / (2.0 * math.pi * (1.0 - math.cos(half)))


def lux_at(point, beams):
    """Illuminance at a point on the floor (millimetres), in lux, from these beams: full inside the
    beam angle, fading to nothing at the field angle, by the inverse square of the distance and the
    cosine of the angle the light meets the floor at. Everything at rest and at full."""
    total = 0.0
    for beam in beams:
        ox, oy, oz = beam["origin"]
        vx, vy, vz = point[0] - ox, point[1] - oy, point[2] - oz
        distance = math.sqrt(vx * vx + vy * vy + vz * vz)
        if distance < 100.0:
            continue
        dx, dy, dz = beam["direction"]
        along = (vx * dx + vy * dy + vz * dz) / distance    # cosine of the angle off the beam's axis
        if along <= 0.0:
            continue
        off = math.degrees(math.acos(min(along, 1.0)))
        half_field = max(beam["field"], 0.5) / 2.0
        if off >= half_field:
            continue
        half_beam = min(max(beam["beam"], 0.0), beam["field"]) / 2.0
        share = 1.0 if off <= half_beam else 1.0 - (off - half_beam) / max(half_field - half_beam, 1e-6)
        share = share * share * (3.0 - 2.0 * share)
        incidence = -vz / distance    # the floor faces up; light from above meets it squarely
        if incidence <= 0.0:
            continue
        metres = distance / 1000.0
        total += beam["candela"] * share * incidence / (metres * metres)
    return total


def lux_grid(beams, box, cell, floor=0.0):
    """Lux across the floor over `box` (left, bottom, right, top; millimetres), one value per `cell`
    square: {"columns", "rows", "cell", "left", "bottom", "values" (rows of columns), "peak"}."""
    left, bottom, right, top = box
    columns = max(int(math.ceil((right - left) / cell)), 1)
    rows = max(int(math.ceil((top - bottom) / cell)), 1)
    # Each beam reaches a known circle of floor: cells outside it are not asked.
    reaching = []
    for beam in beams:
        ox, oy, oz = beam["origin"]
        height = oz - floor
        if height <= 0.0 or beam["lumens"] <= 0.0 or beam["intensity"] <= 0.0:
            continue
        dx, dy, dz = beam["direction"]
        half = math.radians(min(max(beam["field"], 0.5), 170.0) / 2.0)
        tilt = math.acos(max(min(-dz, 1.0), -1.0))    # how far the beam leans from straight down
        if tilt + half >= math.radians(89.0):
            reach = height * 60.0    # nearly level: it goes a long way
        else:
            reach = height * math.tan(tilt + half) + cell
        centre = (ox + dx * height, oy + dy * height) if dz < 0.0 else (ox, oy)
        reaching.append((dict(beam, candela=candela(beam)), centre, reach + cell))
    values = []
    peak = 0.0
    for row in range(rows):
        y = bottom + (row + 0.5) * cell
        line = []
        for column in range(columns):
            x = left + (column + 0.5) * cell
            near = [beam for beam, centre, reach in reaching if abs(centre[0] - x) <= reach and abs(centre[1] - y) <= reach]
            value = lux_at((x, y, floor), near) if near else 0.0
            peak = max(peak, value)
            line.append(value)
        values.append(line)
    return {"columns": columns, "rows": rows, "cell": cell, "left": left, "bottom": bottom, "values": values, "peak": peak}


# How light levels are coloured on the sheet: nothing to dark red, through yellow, to white.
LUX_RAMP = [(0.0, (1.0, 1.0, 1.0)), (0.02, (0.35, 0.15, 0.45)), (0.15, (0.55, 0.1, 0.1)), (0.4, (0.95, 0.5, 0.05)), (0.75, (1.0, 0.92, 0.3)), (1.0, (1.0, 1.0, 0.85))]


def lux_colour(share):
    """The colour for a share (0 to 1) of the sheet's top value."""
    share = min(max(share, 0.0), 1.0)
    for (a, colour_a), (b, colour_b) in zip(LUX_RAMP, LUX_RAMP[1:]):
        if share <= b:
            f = (share - a) / (b - a) if b > a else 1.0
            return tuple(colour_a[k] + (colour_b[k] - colour_a[k]) * f for k in range(3))
    return LUX_RAMP[-1][1]


def round_lux(value):
    """A tidy top value for the scale: 1, 2, 5 times a power of ten, at or above `value`."""
    if value <= 0.0:
        return 100.0
    power = 10.0 ** math.floor(math.log10(value))
    for step in (1.0, 2.0, 5.0, 10.0):
        if step * power >= value * 0.999:
            return step * power
    return 10.0 * power


# ------------------------------------------------------------------------------------ the plot

class Taken:
    """The places on a sheet that already hold something, to keep labels off each other."""

    CELL = 24.0

    def __init__(self):
        self.cells = {}

    def _cells(self, box):
        x0, y0, x1, y1 = box
        for column in range(int(x0 // self.CELL), int(x1 // self.CELL) + 1):
            for row in range(int(y0 // self.CELL), int(y1 // self.CELL) + 1):
                yield column, row

    def add(self, box, owner=None):
        for cell in self._cells(box):
            self.cells.setdefault(cell, []).append((box, owner))

    def hits(self, box, owner=None):
        """How many things `box` would lie on, not counting `owner`'s own."""
        x0, y0, x1, y1 = box
        found = set()
        for cell in self._cells(box):
            for other, whose in self.cells.get(cell, ()):
                if (whose is None or whose != owner) and other[0] < x1 and other[2] > x0 and other[1] < y1 and other[3] > y0:
                    found.add((other, whose))
        return len(found)


def rig_for_plot(fixtures, plot):
    """The fixtures that will be on stage and have a place, each with the corners of the box it fills."""
    drawn = []
    for row in fixtures:
        placed = plot["places"].get(row["uuid"])
        if not on_stage(row) or not placed:
            continue
        low, high = plot["types"].get(placed[0], ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
        outline = plot.get("outlines", {}).get(placed[0])
        if any(high[axis] - low[axis] < 1.0 for axis in range(3)):
            low, high = (-150.0, -150.0, -300.0), (150.0, 150.0, 0.0)    # its file gives no sizes: a box as big as a small fixture
            outline = None
        # Its own outline where the file's models give one, so that it is drawn as it looks; else its box.
        points = [place(placed[1], point) for point in outline] if outline else corners(placed[1], low, high)
        drawn.append({"row": row, "placing": placed[1], "low": low, "high": high, "corners": points, "origin": placed[1][9:12]})
    return drawn


def kind_of(item):
    """How a set piece is drawn: "truss", "screen" or "scenery". Consoles write trusses as plain
    scene objects, so the names are asked too."""
    words = " ".join((item["name"], item["class"], item["layer"])).casefold()
    if item["kind"] in ("VideoScreen", "Projector"):
        return "screen"
    return "truss" if item["kind"] in ("Truss", "Support") or "truss" in words or "traverse" in words else "scenery"


def scenery_for_plot(plot):
    """Every box of every set piece, as {"corners", "kind"}."""
    return [{"corners": corners(placing, low, high), "kind": kind_of(item)}
            for item in plot["objects"] for placing, low, high in item["boxes"]]


def extents(view, rig, pieces):
    """What the sheet has to show, in millimetres on stage: (left, bottom, right, top).

    Everything, unless the scenery reaches far beyond the rig (a whole venue round a small stage):
    then the rig with some room round it, and the scenery runs off the edge."""
    across, up = view[3], view[4]

    def reach(things):
        flat = [(dot(point, across), dot(point, up)) for thing in things for point in thing["corners"]]
        return bounds(flat) if flat else None

    of_rig, of_scenery = reach(rig), reach(pieces)
    if of_rig:
        span = max(of_rig[2] - of_rig[0], of_rig[3] - of_rig[1])
        room = max(5000.0, span * 0.5)
        box = [of_rig[0] - 1000.0, of_rig[1] - 1000.0, of_rig[2] + 1000.0, of_rig[3] + 1000.0]
        if of_scenery:
            box = [max(min(box[0], of_scenery[0] - 500.0), of_rig[0] - room), max(min(box[1], of_scenery[1] - 500.0), of_rig[1] - room),
                   min(max(box[2], of_scenery[2] + 500.0), of_rig[2] + room), min(max(box[3], of_scenery[3] + 500.0), of_rig[3] + room)]
    elif of_scenery:
        box = [of_scenery[0] - 500.0, of_scenery[1] - 500.0, of_scenery[2] + 500.0, of_scenery[3] + 500.0]
    else:
        box = [-5000.0, -4000.0, 5000.0, 4000.0]
    # The zero lines belong on the sheet where they are near: the centre line, and the floor of an elevation.
    if box[0] > 0.0 > box[0] - 3000.0 or box[2] < 0.0 < box[2] + 3000.0:
        box[0], box[2] = min(box[0], -500.0), max(box[2], 500.0)
    if view[0] != "plan":
        box[1] = min(box[1], -400.0) if box[1] < 6000.0 else box[1]
    return tuple(box)


def draw_mark(page, mark, x, y, radius, angle, line):
    """The sign inside a fixture's outline that says which type it is."""
    def spoke(turned, reach):
        c, s = math.cos(math.radians(angle + turned)) * reach, math.sin(math.radians(angle + turned)) * reach
        page.line(x - c, y - s, x + c, y + s, width=line)

    if mark == "circle":
        page.circle(x, y, radius * 0.72, width=line)
    elif mark == "dot":
        page.circle(x, y, radius * 0.42, stroke=None, fill=0.0)
    elif mark == "cross":
        spoke(45, radius * 0.95)
        spoke(135, radius * 0.95)
    elif mark == "plus":
        spoke(0, radius * 0.8)
        spoke(90, radius * 0.8)
    elif mark == "ring":
        page.circle(x, y, radius * 0.72, width=line)
        page.circle(x, y, radius * 0.24, stroke=None, fill=0.0)
    elif mark == "bar":
        spoke(90, radius * 0.9)
    elif mark == "double":
        page.circle(x, y, radius * 0.8, width=line)
        page.circle(x, y, radius * 0.4, width=line)


FOCUS_MARK = 1.5 * MM    # the radius of a focus point's target on a sheet


def draw_focus(page, x, y, radius):
    """A focus point: a small target, white inside so that it reads over whatever lies under it."""
    page.circle(x, y, radius, stroke=0.0, fill=1.0, width=0.5)
    page.line(x - radius * 1.5, y, x + radius * 1.5, y, width=0.4)
    page.line(x, y - radius * 1.5, x, y + radius * 1.5, width=0.4)
    page.circle(x, y, radius * 0.3, stroke=None, fill=0.0)


def style_of(index):
    """The mark and the shade of the outline for the nth fixture type."""
    return MARKS[index % len(MARKS)], (1.0 if (index // len(MARKS)) % 2 == 0 else 0.8)


def plot_pdf(show, fixtures, plot, paper="a3", units="metric", when=None, edits=None, logo=None):
    """The light plot of a show: bytes of a PDF with a plan view, a front view and a side view,
    and the light on the floor. `fixtures` are the show's patch rows, `plot` what `read_plot` made
    of the core's answer, `edits` what was changed about the paper (paper_edits), `logo` the
    picture of the show's logo (logo_in)."""
    label, sheet_width, sheet_height, _ = PAPERS[paper]
    when = time.localtime() if when is None else when
    edits = paper_edits(edits)
    views = [view for view in VIEWS if edits["sheets"][view[0]]]
    if not views:
        raise ValueError("no sheet is chosen")
    rig = rig_for_plot(dress_rows(fixtures, edits), plot)
    pieces = scenery_for_plot(plot)
    hanging = rigging.positions(plot) if edits["dimensions"] or edits["spacing"] else []
    # Where lights are focused: on every sheet unless left off, and what is focused there.
    targets = focus_points(plot) if edits["focus"] != "none" else []
    focused = focus_of([item["row"] for item in rig], plot, targets) if targets else {}

    # One mark per fixture type, in the order of their names.
    names = sorted({type_name(item["row"]) for item in rig}, key=str.casefold)
    styles = {name: style_of(index) for index, name in enumerate(names)}

    width, height = sheet_width * MM, sheet_height * MM
    edge = 8.0 * MM
    column = min(max(sheet_width * 0.19, 56.0), 92.0) * MM          # the key and the title block, down the right side
    inset = 7.0 * MM                                                # room for the grid's numbers round the drawing
    area = (edge + inset, edge + inset, width - edge - column - inset, height - edge - inset)    # left, bottom, right, top
    area_width, area_height = (area[2] - area[0]) / MM, (area[3] - area[1]) / MM
    text_size = min(max(sheet_width / 420.0 * 5.6, 4.6), 9.0)

    reach = {view[0]: extents(view, rig + [{"corners": [point["place"]]} for point in targets], pieces) for view in VIEWS if view[0] != "lux"}
    reach["lux"] = reach["plan"]
    lit = [beam for item in rig for beam in plot.get("beams", {}).get(item["row"]["uuid"], [])]
    levels = lux_grid(lit, reach["plan"], LUX_CELL) if lit else None
    top_lux = round_lux(levels["peak"]) if levels else 0.0
    needed = max(max((box[2] - box[0]) / area_width, (box[3] - box[1]) / area_height) for box in reach.values())
    scale, scale_text = choose_scale(needed, units)
    step = grid_step(scale, units)

    document = pdf.Document(f"{title_of(show, edits)} - light plot", created=when)
    held = logo_in(document, logo)
    for sheet, view in enumerate(views, 1):
        key, title, seen, across, up, toward, edges = view
        page = document.page(width, height)
        box = reach[key]
        middle = ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
        centre = ((area[0] + area[2]) / 2.0, (area[1] + area[3]) / 2.0)
        if key != "plan":
            # An elevation stands on the foot of the sheet, with a little ground under it, rather than floating in the middle.
            middle = (middle[0], box[1] - 600.0 + area_height * scale / 2.0)

        def paper_point(point, _across=across, _up=up, _middle=middle, _centre=centre):
            return (_centre[0] + (dot(point, _across) - _middle[0]) / scale * MM, _centre[1] + (dot(point, _up) - _middle[1]) / scale * MM)

        def paper_flat(a, b, _middle=middle, _centre=centre):
            return (_centre[0] + (a - _middle[0]) / scale * MM, _centre[1] + (b - _middle[1]) / scale * MM)

        # What the drawing area shows of the stage, edge to edge.
        shown = (middle[0] - (area[2] - area[0]) / MM * scale / 2.0, middle[1] - (area[3] - area[1]) / MM * scale / 2.0,
                 middle[0] + (area[2] - area[0]) / MM * scale / 2.0, middle[1] + (area[3] - area[1]) / MM * scale / 2.0)

        page.rect(edge, edge, width - 2 * edge, height - 2 * edge, line=0.9)
        page.line(width - edge - column, edge, width - edge - column, height - edge, width=0.9)

        # ---- the grid, with its numbers outside the drawing ----
        page.clip(area[0], area[1], area[2] - area[0], area[3] - area[1])
        first = math.ceil(shown[0] / step)
        for count in range(first, int(math.floor(shown[2] / step)) + 1):
            x = paper_flat(count * step, 0.0)[0]
            page.line(x, area[1], x, area[3], stroke=0.86, width=0.25)
        first = math.ceil(shown[1] / step)
        for count in range(first, int(math.floor(shown[3] / step)) + 1):
            y = paper_flat(0.0, count * step)[1]
            page.line(area[0], y, area[2], y, stroke=0.86, width=0.25)
        page.unclip()
        small = text_size * 0.82
        for count in range(math.ceil(shown[0] / step), int(math.floor(shown[2] / step)) + 1):
            x = paper_flat(count * step, 0.0)[0]
            page.text(x, area[1] - small - 1.5, grid_label(count * step, units), size=small, align="center", shade=0.4)
        for count in range(math.ceil(shown[1] / step), int(math.floor(shown[3] / step)) + 1):
            y = paper_flat(0.0, count * step)[1]
            page.text(area[0] - 2.0, y - small * 0.35, grid_label(count * step, units), size=small, align="right", shade=0.4)
        page.rect(area[0], area[1], area[2] - area[0], area[3] - area[1], stroke=0.55, line=0.35)

        page.clip(area[0], area[1], area[2] - area[0], area[3] - area[1])

        # ---- the light on the floor, under everything else ----
        if key == "lux" and levels and top_lux > 0.0:
            for ri in range(levels["rows"]):
                for ci in range(levels["columns"]):
                    value = levels["values"][ri][ci]
                    if value < top_lux * 0.004:
                        continue
                    x0, y0 = paper_flat(levels["left"] + ci * LUX_CELL, levels["bottom"] + ri * LUX_CELL)
                    x1, y1 = paper_flat(levels["left"] + (ci + 1) * LUX_CELL, levels["bottom"] + (ri + 1) * LUX_CELL)
                    page.rect(x0, y0, x1 - x0, y1 - y0, stroke=None, fill=lux_colour(value / top_lux))

        # ---- scenery: what is nearer to whoever looks is drawn later, and so on top ----
        whole = (shown[2] - shown[0]) * (shown[3] - shown[1])
        outlines = []
        for piece in pieces:
            flat = hull([paper_point(point) for point in piece["corners"]])
            if len(flat) < 3:
                continue
            x0, y0, x1, y1 = bounds(flat)
            if x1 < area[0] or x0 > area[2] or y1 < area[1] or y0 > area[3]:
                continue
            covers = (x1 - x0) * (y1 - y0) / (MM * MM) * scale * scale / whole
            outlines.append((covers > 0.5, max(dot(point, toward) for point in piece["corners"]), piece["kind"], flat))
        for too_big, _, kind, flat in sorted(outlines, key=lambda entry: (not entry[0], entry[1])):
            if too_big or key == "lux":    # something round the whole stage, or the light sheet: only edges, so that nothing is hidden
                page.polygon(flat, stroke=0.6, width=0.35, dash=(3, 2) if too_big else None)
            elif kind == "truss":
                page.polygon(flat, stroke=0.3, fill=0.88, width=0.5)
            elif kind == "screen":
                page.polygon(flat, stroke=0.15, fill=0.75, width=0.6)
            else:
                page.polygon(flat, stroke=0.55, fill=0.955, width=0.35)

        # ---- the zero lines ----
        zero = paper_flat(0.0, 0.0)
        if key in ("plan", "lux"):
            page.line(area[0], zero[1], area[2], zero[1], stroke=0.35, width=0.4, dash=(4, 2))
        else:
            page.line(area[0], zero[1], area[2], zero[1], stroke=0.0, width=0.9)    # the floor
        if key != "side":
            page.line(zero[0], area[1], zero[0], area[3], stroke=0.35, width=0.4, dash=(9, 2, 1.5, 2))
            page.text(zero[0] + 2.0, area[3] - text_size - 2.0, "CL", size=text_size, font="bold", shade=0.35)

        # ---- a line from each fixture to where it is focused, under the fixtures ----
        if edits["focus"] == "lines" and key != "lux":
            for item in rig:
                target = focused.get(item["row"]["uuid"])
                if target:
                    start, end = paper_point(item["origin"]), paper_point(target["place"])
                    page.line(start[0], start[1], end[0], end[1], stroke=0.45, width=0.3, dash=(1.6, 1.4))

        # ---- fixtures ----
        taken = Taken()
        if key in ("front", "side"):
            taken.add((area[0], zero[1] - 1.2, area[2], zero[1] + 1.2))    # the floor line: nothing is written across it
        symbols = []
        smallest = 2.7 * MM
        for item in sorted(rig, key=lambda entry: max(dot(point, toward) for point in entry["corners"])):
            flat = hull([paper_point(point) for point in item["corners"]])
            if len(flat) < 3:
                continue
            x0, y0, x1, y1 = bounds(flat)
            mid = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            larger = max(x1 - x0, y1 - y0)
            if larger < smallest:    # too small to read at this scale: drawn bigger than life, about its middle
                grow = smallest / max(larger, 0.01)
                flat = [(mid[0] + (x - mid[0]) * grow, mid[1] + (y - mid[1]) * grow) for x, y in flat]
                x0, y0, x1, y1 = bounds(flat)
            mark, shade = styles[type_name(item["row"])]
            page.polygon(flat, stroke=0.0, fill=shade, width=0.6)
            # The mark turns with the fixture: along whichever of its own axes lies flattest on the sheet.
            placing = item["placing"]
            along = max((placing[0:3], placing[3:6]), key=lambda axis: math.hypot(dot(axis, across), dot(axis, up)))
            angle = math.degrees(math.atan2(dot(along, up), dot(along, across))) if key == "plan" else 0.0
            draw_mark(page, mark, (x0 + x1) / 2.0, (y0 + y1) / 2.0, min(x1 - x0, y1 - y0) * 0.4, angle, 0.45)
            symbols.append((item, (x0, y0, x1, y1)))
            taken.add((x0, y0, x1, y1), owner=item["row"]["uuid"])

        # ---- each truss's length along it, and how high it hangs ----
        runs = [one for one in hanging if one["line"] and one["length"] >= 1500.0] if edits["dimensions"] and key != "lux" else []
        for one in runs if key == "plan" else []:
            a, b = (paper_point(end) for end in one["line"])
            long = math.dist(a, b)
            if long < 12.0:
                continue
            unit = ((b[0] - a[0]) / long, (b[1] - a[1]) / long)
            side = (unit[1], -unit[0])    # downstage of one that runs across, stage left of one that runs upstage
            off = 4.2 * MM + max(abs(dot(box["high"], (0, 1, 0)) - dot(box["low"], (0, 1, 0))) for box in one["boxes"]) / 2.0 / scale * MM
            unit_text = "" if units == "imperial" else " m"
            words = f"{length(one['length'], units)}{unit_text}   at {length(one['foot'], units)}{unit_text}"
            size = text_size * 0.9
            wide = pdf.text_width(words, size)
            ends = [(end[0] + side[0] * off, end[1] + side[1] * off) for end in (a, b)]
            for (x, y), end in zip(ends, (a, b)):
                page.line(end[0] + side[0] * 1.5 * MM, end[1] + side[1] * 1.5 * MM, x + side[0] * 1.0 * MM, y + side[1] * 1.0 * MM, stroke=0.3, width=0.25)
                page.line(x - (unit[0] + side[0]) * 0.8 * MM, y - (unit[1] + side[1]) * 0.8 * MM, x + (unit[0] + side[0]) * 0.8 * MM, y + (unit[1] + side[1]) * 0.8 * MM, stroke=0.0, width=0.6)
            mid = ((ends[0][0] + ends[1][0]) / 2.0, (ends[0][1] + ends[1][1]) / 2.0)
            level = abs(unit[1]) < 0.3    # written on the line where it lies nearly level and has room, else beside it
            gap = (wide / 2.0 + 2.0) if level and long > wide + 12.0 else 0.0
            for near, sign in ((ends[0], 1.0), (ends[1], -1.0)):
                page.line(near[0], near[1], mid[0] - sign * unit[0] * gap, mid[1] - sign * unit[1] * gap, stroke=0.3, width=0.3)
            at = (mid[0] - wide / 2.0, mid[1] - size * 0.35) if gap else (mid[0] + 3.0, mid[1] - size * 0.35) if not level else (mid[0] - wide / 2.0, mid[1] - size * 1.3)
            page.rect(at[0] - 1.5, at[1] - size * 0.25, wide + 3.0, size * 1.1, stroke=None, fill=1.0)    # nothing runs through what it says
            page.text(at[0], at[1], words, size=size)
            taken.add((at[0] - 1.0, at[1] - 1.0, at[0] + wide + 1.0, at[1] + size))

        # ---- on the plan, how far apart what hangs on each is: a chain along its other side ----
        here = {item["row"]["uuid"]: item["placing"] for item in rig}
        for one in [one for one in hanging if one["line"] and one["length"] >= 1500.0] if edits["spacing"] and key == "plan" else []:
            a, b = (paper_point(end) for end in one["line"])
            long = math.dist(a, b)
            stops = spacing_stops(one["length"], [rigging.along(one, here[uuid]) for uuid in one["fixtures"] if uuid in here])
            if long < 12.0 or len(stops) < 3:
                continue
            unit = ((b[0] - a[0]) / long, (b[1] - a[1]) / long)
            side = (-unit[1], unit[0])
            off = 4.2 * MM + text_size * 0.8 + max(abs(dot(box["high"], (0, 1, 0)) - dot(box["low"], (0, 1, 0))) for box in one["boxes"]) / 2.0 / scale * MM
            spot = lambda stop: (a[0] + unit[0] * long * stop / one["length"] + side[0] * off, a[1] + unit[1] * long * stop / one["length"] + side[1] * off)
            size, level, raised = text_size * 0.8, abs(unit[1]) < 0.3, False
            page.line(*spot(stops[0]), *spot(stops[-1]), stroke=0.3, width=0.25)
            if level or abs(unit[0]) < 0.05:    # labels keep off it (one that lies askew would fence off half the sheet)
                (x0, y0), (x1, y1) = spot(stops[0]), spot(stops[-1])
                taken.add((min(x0, x1) - 0.6, min(y0, y1) - 0.6, max(x0, x1) + 0.6, max(y0, y1) + 0.6))
            for stop in stops:
                x, y = spot(stop)
                page.line(x - (unit[0] + side[0]) * 0.6 * MM, y - (unit[1] + side[1]) * 0.6 * MM, x + (unit[0] + side[0]) * 0.6 * MM, y + (unit[1] + side[1]) * 0.6 * MM, stroke=0.0, width=0.45)
            for start, end in zip(stops, stops[1:]):
                words = length(end - start, units)
                wide, room = pdf.text_width(words, size), long * (end - start) / one["length"]
                raised = level and wide + 2.0 > room and not raised    # one too long for its place goes a line further out, every other one
                if (wide > room * 1.9 if level else size > room):
                    continue    # no room to say it: the ticks still show it
                x, y = ((p + q) / 2.0 for p, q in zip(spot(start), spot(end)))
                at = (x - wide / 2.0, y + 1.6 + (size if raised else 0.0)) if level else (x + (2.0 if side[0] > 0 else -2.0 - wide), y - size * 0.35)
                page.text(at[0], at[1], words, size=size)
                taken.add((at[0] - 0.5, at[1] - 1.0, at[0] + wide + 0.5, at[1] + size))

        # ---- focus points: a target each, over everything ----
        marks = []
        reach_of_mark = FOCUS_MARK * 1.5
        for target in targets:
            x, y = paper_point(target["place"])
            if x < area[0] or x > area[2] or y < area[1] or y > area[3]:
                continue
            draw_focus(page, x, y, FOCUS_MARK)
            taken.add((x - reach_of_mark, y - reach_of_mark, x + reach_of_mark, y + reach_of_mark))
            marks.append((target, x, y))
        page.unclip()

        # ---- an elevation says how high things hang ----
        if key in ("front", "side"):
            heights = {}
            for item in rig:
                level = round(item["origin"][2] / 10.0) * 10.0
                heights[level] = heights.get(level, 0) + 1
            last = None
            for level in sorted(heights):
                y = paper_flat(0.0, level)[1]
                if y < area[1] or y > area[3] or (last is not None and y - last < text_size * 1.15):
                    continue
                last = y
                unit = "" if units == "imperial" else " m"
                words = f"{length(level, units)}{unit}  ({heights[level]})"
                page.line(area[2] - 5.0 * MM, y, area[2], y, stroke=0.0, width=0.5)
                page.text(area[2] - 5.6 * MM, y + 1.2, words, size=text_size, align="right")
                taken.add((area[2] - 6.0 * MM - pdf.text_width(words, text_size), y - 1.0, area[2], y + text_size + 1.5))

        # ---- and at the other edge: how far upstage each truss is on the plan, how high its underside on an elevation ----
        if runs:
            levels_at = {}
            for one in runs:
                a, b = one["line"]
                if key == "plan" and abs(a[1] - b[1]) > 100.0:
                    continue    # it runs upstage: no one place
                value = round(((a[1] + b[1]) / 2.0 if key == "plan" else one["foot"]) / 10.0) * 10.0
                levels_at.setdefault(value, []).append(one["name"])
            last = None
            for value in sorted(levels_at):
                y = paper_flat(0.0, value)[1]
                if y < area[1] + text_size * 2.0 or y > area[3] - text_size * 2.5 or (last is not None and y - last < text_size * 1.15):
                    continue
                last = y
                called = list(dict.fromkeys(levels_at[value]))
                words = f"{length(value, units)}{'' if units == 'imperial' else ' m'}  {', '.join(called[:2])}{'…' if len(called) > 2 else ''}"
                words = pdf.fit(words, 48.0 * MM, text_size * 0.95)
                page.line(area[0], y, area[0] + 5.0 * MM, y, stroke=0.0, width=0.5)
                page.text(area[0] + 5.6 * MM, y + 1.2, words, size=text_size * 0.95)
                taken.add((area[0], y - 1.0, area[0] + 6.0 * MM + pdf.text_width(words, text_size * 0.95), y + text_size + 1.5))

        # ---- each focus point's name beside it, where nothing else is ----
        for target, x, y in marks:
            size = text_size * 0.9
            wide, tall = pdf.text_width(target["name"], size, "italic") + 1.0, size * 1.1
            away = reach_of_mark + 1.0
            spots = [(x + away, y - tall / 2.0), (x - away - wide, y - tall / 2.0), (x - wide / 2.0, y + away), (x - wide / 2.0, y - away - tall),
                     (x + away, y + away), (x - away - wide, y + away), (x + away, y - away - tall), (x - away - wide, y - away - tall)]
            best = None
            for spot in spots:
                if spot[0] < area[0] + 1.0 or spot[1] < area[1] + 1.0 or spot[0] + wide > area[2] - 1.0 or spot[1] + tall > area[3] - 1.0:
                    continue
                hits = taken.hits((spot[0], spot[1], spot[0] + wide, spot[1] + tall))
                if best is None or hits < best[0]:
                    best = (hits, spot)
                if hits == 0:
                    break
            if best is None:
                continue
            taken.add((best[1][0], best[1][1], best[1][0] + wide, best[1][1] + tall))
            page.text(best[1][0] + 0.5, best[1][1] + size * 0.25, target["name"], size=size, font="italic")

        if key != "lux" and edits["labels"] != "none":
            _labels(page, key, symbols, taken, area, text_size, edits)

        # ---- which way round the drawing is ----
        faint = text_size * 0.95
        page.text(area[0] + 3.0, area[1] + 3.0, edges[0], size=faint, shade=0.5)
        page.text(area[2] - 3.0, area[1] + 3.0, edges[1], size=faint, align="right", shade=0.5)
        # Beside the centre line where that runs through the middle of the sheet, not on it.
        aside = (area[0] + area[2]) / 2.0
        if key != "side" and abs(zero[0] - aside) < 40.0:
            aside = zero[0] - 45.0
        page.text(aside, area[1] + 3.0, edges[2], size=faint, align="center", shade=0.5)
        page.text(aside, area[3] - faint - 2.0, edges[3], size=faint, align="center", shade=0.5)

        _key_and_title(page, show, rig, names, styles, plot, (width - edge - column, edge, width - edge, height - edge),
                       f"{title}, {seen}", scale_text, label, step, units, when, sheet, len(views), smallest / MM * scale,
                       lux=(top_lux, levels["peak"] if levels else 0.0, len(lit)) if key == "lux" else None, edits=edits,
                       focus=(len(marks), sum(1 for item in rig if item["row"]["uuid"] in focused)), logo=held)
    return document.data()


def id_ranges(ids):
    """IDs written short: runs of three or more numbers in a row as "401-413", the rest one by one."""
    ids = sorted({str(value).strip() for value in ids if str(value).strip()}, key=natural)
    out, run = [], []

    def close():
        if len(run) >= 3:
            out.append(f"{run[0]}-{run[-1]}")
        else:
            out.extend(run)
        run.clear()

    for value in ids:
        if value.isdigit() and run and int(value) == int(run[-1]) + 1:
            run.append(value)
            continue
        close()
        if value.isdigit():
            run.append(value)
        else:
            out.append(value)
    close()
    return out


def _labels(page, key, symbols, taken, area, text_size, edits=None):
    """Writes beside each fixture what it is: its ID, and on the plan its patch under it (or what
    `edits["labels"]` asks for: the ID alone, the patch alone, or its purpose).

    Fixtures drawn on the same spot (a column of them seen from above, a row seen from its end)
    share one label. A label goes where nothing else is, as near as that can be had; one that had
    to go further off is tied to its fixture by a thin line."""
    patch_size = text_size * 0.8
    gap = 1.2
    edits = paper_edits(edits)
    mode = edits["labels"]

    def ident(row):
        """The bold part: the ID, or the purpose where that is asked for and given."""
        if mode == "patch":
            return ""
        if mode == "purpose":
            return edits["fixtures"].get(row["uuid"], {}).get("purpose", "") or str(row["id"]).strip()
        return str(row["id"]).strip()

    def patch_text(row):
        return patch_of(row) if mode in ("id_patch", "patch") else ""

    # Which symbols lie on each other: middles nearer than a millimetre, or a quarter of the symbol.
    groups, cells = [], {}
    for item, box in symbols:
        mid = ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
        near = max(1.0 * MM, 0.25 * min(box[2] - box[0], box[3] - box[1]))
        home = None
        for column in (-1, 0, 1):
            for row in (-1, 0, 1):
                for group in cells.get((int(mid[0] // 12.0) + column, int(mid[1] // 12.0) + row), ()):
                    if math.hypot(group["mid"][0] - mid[0], group["mid"][1] - mid[1]) <= near:
                        home = group
        if home is None:
            home = {"mid": mid, "box": list(box), "members": []}
            groups.append(home)
            cells.setdefault((int(mid[0] // 12.0), int(mid[1] // 12.0)), []).append(home)
        home["members"].append(item)
        home["box"] = [min(home["box"][0], box[0]), min(home["box"][1], box[1]), max(home["box"][2], box[2]), max(home["box"][3], box[3])]

    # Each label as lines of (text, font, size) runs. Fixtures alone first: they have the room beside them.
    for group in sorted(groups, key=lambda entry: len(entry["members"])):
        members = sorted(group["members"], key=lambda item: (-item["origin"][2], natural(item["row"]["id"])))    # the highest first
        lines = []
        if len(members) == 1:
            row = members[0]["row"]
            if ident(row):
                lines.append([(ident(row), "bold", text_size)])
            if key == "plan" and patch_text(row):
                lines.append([(patch_text(row), "regular", patch_size)])
        elif key == "plan" and len(members) <= 8:
            for item in members:
                row = item["row"]
                runs = [(ident(row), "bold", text_size)] if ident(row) else []
                if patch_text(row):
                    runs.append((("  " if runs else "") + patch_text(row), "regular", patch_size))
                if runs:
                    lines.append(runs)
        elif mode in ("id_patch", "id"):
            line = ""
            for part in id_ranges(item["row"]["id"] for item in members):
                longer = f"{line}, {part}" if line else part
                if line and len(longer) > 16:
                    lines.append([(line + ",", "bold", text_size)])
                    line = part
                else:
                    line = longer
            if line:
                lines.append([(line, "bold", text_size)])
        if not lines:
            continue

        widths = [sum(pdf.text_width(text, size, font) for text, font, size in runs) for runs in lines]
        wide = max(widths) + 1.0
        tall = sum(max(size for _, _, size in runs) for runs in lines) * 1.04
        x0, y0, x1, y1 = group["box"]
        mid = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
        owner = members[0]["row"]["uuid"]    # a label never lies on its own fixtures: it is sought outside their box

        best, fewest, far = None, None, 0
        for ring in range(9 if key == "plan" else 4):
            dy = gap + ring * (tall * 0.9 + gap)
            dx = gap + ring * (wide * 0.6 + gap)
            above, below = (mid[0] - wide / 2.0, y1 + dy), (mid[0] - wide / 2.0, y0 - dy - tall)
            right, left = (x1 + dx, mid[1] - tall / 2.0), (x0 - dx - wide, mid[1] - tall / 2.0)
            spots = [above, below, right, left] if key == "plan" else [below, above, right, left]
            spots += [(x1 + dx, y1 + dy), (x0 - dx - wide, y1 + dy), (x1 + dx, y0 - dy - tall), (x0 - dx - wide, y0 - dy - tall)]
            if ring:    # and slid along the fixture's edges
                spots += [(mid[0] - wide / 2.0 + dx, y1 + gap), (mid[0] - wide / 2.0 - dx, y1 + gap),
                          (mid[0] - wide / 2.0 + dx, y0 - gap - tall), (mid[0] - wide / 2.0 - dx, y0 - gap - tall)]
            for x, y in spots:
                if x < area[0] + 1.0 or y < area[1] + 1.0 or x + wide > area[2] - 1.0 or y + tall > area[3] - 1.0:
                    continue
                hits = taken.hits((x, y, x + wide, y + tall), owner=owner)
                if fewest is None or hits < fewest:
                    best, fewest, far = (x, y), hits, ring
                if hits == 0:
                    break
            if fewest == 0:
                break
        if best is None or (fewest and key != "plan"):
            continue    # an elevation with fixtures behind each other: rather no label than one on top of another
        taken.add((best[0], best[1], best[0] + wide, best[1] + tall))
        if far:
            # From the label's nearest point to the fixture's nearest point.
            start = (min(max(mid[0], best[0]), best[0] + wide), min(max(mid[1], best[1]), best[1] + tall))
            end = (min(max(start[0], x0), x1), min(max(start[1], y0), y1))
            page.line(start[0], start[1], end[0], end[1], stroke=0.35, width=0.25)
        y = best[1] + tall
        for runs, width in zip(lines, widths):
            size = max(size for _, _, size in runs)
            y -= size * 1.04
            x = best[0] + (wide - width) / 2.0
            for text, font, run_size in runs:
                page.text(x, y + size * 0.2, text, size=run_size, font=font)
                x += pdf.text_width(text, run_size, font)


def title_facts(edits):
    """The title block's lines that were filled in, in the order a title block has them."""
    facts = [("Event", edits["event"]), ("Venue", edits["venue"]), ("Designer", edits["designer"]), ("Drawn by", edits["drawn_by"])]
    if edits["revision"] or edits["revision_note"]:
        facts.append(("Revision", " - ".join(part for part in (edits["revision"], edits["revision_note"]) if part)))
    return [(what, value) for what, value in facts if value]


def _key_and_title(page, show, rig, names, styles, plot, box, view, scale_text, paper_label, step, units, when, sheet, sheets, floor_mm, lux=None, edits=None,
                   focus=(0, 0), logo=None):
    """The right-hand column of a plot sheet: what each mark stands for, and what the sheet is.
    On the light sheet, `lux` is (the top of the scale, the highest reading, the number of beams) and the key is the scale.
    `focus` is (the focus points marked on the sheet, the fixtures focused on one); `logo` what logo_in held, at the title block's head."""
    edits = paper_edits(edits)
    left, bottom, right, top = box
    pad = 3.0 * MM
    inner = right - left - 2 * pad
    if lux is not None:
        _lux_key(page, box, lux, units)

    # ---- title block, at the foot: as tall as what it holds ----
    facts = title_facts(edits) + [
        ("Scale", f"{scale_text} on {paper_label}"),
        ("Grid", f"{int(round(step / FOOT))} ft" if units == "imperial" else f"{step / 1000.0:g} m"),
        ("Fixtures", f"{len(rig)}, and {plot['unplaced']} without a place, not drawn" if plot.get("unplaced") else str(len(rig))),
        ("Date", edits["date"] or time.strftime("%Y-%m-%d %H:%M", when)),
        ("Sheet", f"{sheet} of {sheets}")]
    above = LOGO_HEIGHT + 3.0 * MM if logo else 0.0
    block = (20.0 + 4.1 * len(facts)) * MM + above
    page.line(left, bottom + block, right, bottom + block, width=0.9)
    if logo:
        draw_logo(page, logo, left + pad, bottom + block - 2.5 * MM - LOGO_HEIGHT, inner, LOGO_HEIGHT)
    y = bottom + block - 6.0 * MM - above
    page.text(left + pad, y, pdf.fit(title_of(show, edits), inner, 12, "bold"), size=12, font="bold")
    y -= 5.2 * MM
    page.text(left + pad, y, pdf.fit(f"Light plot: {view}", inner, 8, "bold"), size=8, font="bold")
    y -= 1.5 * MM
    for what, value in facts:
        y -= 4.1 * MM
        page.text(left + pad, y, what, size=6.5, shade=0.4)
        page.text(left + pad + 15.0 * MM, y, pdf.fit(value, inner - 15.0 * MM, 7.5), size=7.5)
    page.text(right - pad, bottom + 2.2 * MM, "Openviz", size=6, align="right", shade=0.45)
    foot = " - ".join(part for part in (edits["company"], edits["contact"]) if part) or show
    page.text(left + pad, bottom + 2.2 * MM, pdf.fit(foot, inner - 12.0 * MM, 6), size=6, shade=0.45)

    if lux is not None:
        return
    # ---- the key, from the top ----
    y = top - 6.0 * MM
    page.text(left + pad, y, "Key", size=9, font="bold")
    y -= 2.5 * MM
    counts = {}
    shape = {}
    for item in rig:
        name = type_name(item["row"])
        counts[name] = counts.get(name, 0) + 1
        shape.setdefault(name, (item["high"][0] - item["low"][0], item["high"][1] - item["low"][1]))
    row_height = 8.2 * MM
    sample = 6.4 * MM
    notes_room = 30.0 * MM
    for index, name in enumerate(names):
        if y - row_height < bottom + block + notes_room:
            page.text(left + pad, y - 4.0 * MM, f"and {len(names) - index} more types", size=7, font="italic", shade=0.3)
            y -= 6.0 * MM
            break
        y -= row_height
        mark, shade = styles[name]
        long, wide = shape[name]
        grow = sample / max(long, wide, 1.0)
        half = (max(long * grow, sample * 0.3) / 2.0, max(wide * grow, sample * 0.3) / 2.0)
        mid = (left + pad + sample / 2.0, y + sample / 2.0 - 0.6 * MM)
        page.rect(mid[0] - half[0], mid[1] - half[1], 2 * half[0], 2 * half[1], fill=shade, line=0.6)
        draw_mark(page, mark, mid[0], mid[1], min(half) * 0.8, 0.0, 0.45)
        words = left + pad + sample + 2.5 * MM
        page.text(words, y + 3.4 * MM, pdf.fit(name, right - pad - words, 7.2, "bold"), size=7.2, font="bold")
        page.text(words, y + 0.4 * MM, f"{counts[name]} on stage", size=6.4, shade=0.3)

    # ---- what the lines mean ----
    y -= 4.5 * MM
    kinds = {"truss": False, "screen": False, "scenery": False}
    for item in plot["objects"]:
        if item["boxes"]:
            kinds[kind_of(item)] = True
    projectors = any(item["kind"] == "Projector" and item["boxes"] for item in plot["objects"])
    screens = any(item["kind"] != "Projector" and item["boxes"] and kind_of(item) == "screen" for item in plot["objects"])
    shown = "Screen or projector" if projectors and screens else "Projector" if projectors else "Screen"
    swatches = [("Truss", 0.3, 0.88, kinds["truss"]), (shown, 0.15, 0.75, kinds["screen"]), ("Scenery (the box each piece fills)", 0.55, 0.955, kinds["scenery"])]
    for text, stroke, fill, there in swatches:
        if there and y - 4.6 * MM > bottom + block + 12.0 * MM:
            y -= 4.6 * MM
            page.rect(left + pad, y, sample, 2.6 * MM, stroke=stroke, fill=fill, line=0.4)
            page.text(left + pad + sample + 2.5 * MM, y + 0.5 * MM, pdf.fit(text, inner - sample - 2.5 * MM, 6.6), size=6.6)
    if focus[0] and y - 5.6 * MM > bottom + block + 12.0 * MM:
        y -= 5.6 * MM
        draw_focus(page, left + pad + sample / 2.0, y + 1.3 * MM, FOCUS_MARK * 0.8)
        words = "Focus point" + (f", with a line from each fixture focused on it ({focus[1]})" if edits["focus"] == "lines" and focus[1] else "")
        page.text(left + pad + sample + 2.5 * MM, y + 0.5 * MM, pdf.fit(words, inner - sample - 2.5 * MM, 6.6), size=6.6)
    beside = {"id_patch": "Beside each fixture: its ID and, on the plan, universe.address.", "id": "Beside each fixture: its ID.",
              "patch": "Beside each fixture, on the plan: universe.address.", "purpose": "Beside each fixture: its purpose, or its ID where it has none.",
              "none": ""}[edits["labels"]]
    notes = [line for line in edits["notes"].splitlines() if line.strip()]
    notes += [f"{beside} Fixtures on one spot share a label, the highest first." if beside else "",
              f"Fixtures are drawn at their true size, or as {length(floor_mm, units)}{'' if units == 'imperial' else ' m'} across where smaller.",
              "Heights at the right of an elevation: where fixtures hang, and how many."]
    if edits["dimensions"] and any(kind_of(item) == "truss" for item in plot["objects"]):
        notes.append("Truss: its length and the height of its underside; at the left edge how far upstage it is, or how high on an elevation.")
    if edits["spacing"] and any(kind_of(item) == "truss" for item in plot["objects"]):
        notes.append("Along each truss on the plan: from its end to the middle of each fixture on it, and between them.")
    y -= 2.0 * MM
    for index, note in enumerate(note for note in notes if note):
        mine = index < len([line for line in edits["notes"].splitlines() if line.strip()])    # what was written for this show: darker
        for line in wrap(note, inner, 6.4 if mine else 6.0):
            if y - 2.8 * MM < bottom + block + 1.5 * MM:
                break
            y -= 3.0 * MM if mine else 2.8 * MM
            page.text(left + pad, y, line, size=6.4 if mine else 6.0, shade=0.0 if mine else 0.35)
        y -= 0.8 * MM


def _lux_key(page, box, lux, units):
    """The scale of the light sheet: a bar of the colours with lux values beside it, and what the readings assume."""
    left, _, right, top = box
    pad = 3.0 * MM
    inner = right - left - 2 * pad
    top_lux, peak, beams = lux
    y = top - 6.0 * MM
    page.text(left + pad, y, "Light on the floor", size=9, font="bold")
    y -= 5.0 * MM
    page.text(left + pad, y, "lux, everything at full", size=6.8, shade=0.35)
    bar_height = 60.0 * MM
    bar_width = 7.0 * MM
    y -= bar_height + 3.0 * MM
    steps = 40
    for index in range(steps):
        share = index / steps
        page.rect(left + pad, y + bar_height * share, bar_width, bar_height / steps + 0.3, stroke=None, fill=lux_colour(share + 0.5 / steps))
    page.rect(left + pad, y, bar_width, bar_height, stroke=0.3, line=0.4)
    for share in (0.0, 0.25, 0.5, 0.75, 1.0):
        value = top_lux * share
        page.line(left + pad + bar_width, y + bar_height * share, left + pad + bar_width + 1.5 * MM, y + bar_height * share, width=0.4)
        page.text(left + pad + bar_width + 2.2 * MM, y + bar_height * share - 2.2, f"{value:,.0f}" if value >= 10 or value == 0 else f"{value:.1f}", size=7)
    foot = "fc" if units == "imperial" else ""
    if units == "imperial":
        page.text(left + pad + bar_width + 2.2 * MM, y + bar_height + 4.0 * MM, f"({top_lux / 10.764:,.0f} {foot} at the top)", size=6.4, shade=0.35)
    y -= 6.0 * MM
    notes = [f"Highest reading {peak:,.0f} lux, from {beams} beam{'s' if beams != 1 else ''}.",
             "Every fixture at full, pan and tilt as they rest, zoom and colour at their defaults, open white, no gobos, nothing in the way.",
             "Each beam's flux is spread over its field angle, full to the beam angle and fading to nothing at the field angle.",
             f"Readings every {LUX_CELL / 1000.0:g} m on the floor at height 0; readings above a quarter of a percent of the top are drawn.",
             "A beam that only glows (an LED wall) is left out."]
    for note in notes:
        for line in wrap(note, inner, 6.0):
            y -= 2.8 * MM
            page.text(left + pad, y, line, size=6.0, shade=0.35)
        y -= 0.8 * MM


def wrap(text, width, size, font="regular"):
    """`text` broken into lines no wider than `width`."""
    lines, line = [], ""
    for word in str(text).split():
        longer = f"{line} {word}".strip()
        if line and pdf.text_width(longer, size, font) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return lines + [line] if line else lines


# ----------------------------------------------------------------------------------- the lists

class Lists:
    """Pages of lists, each with the show's name at its head and its number at its foot."""

    def __init__(self, document, paper, show, when, edits=None, logo=None):
        _, long, short, _ = PAPERS[paper]
        self.edits = paper_edits(edits)
        self.document = document
        self.logo = logo_in(document, logo)
        self.width, self.height = short * MM, long * MM    # standing upright
        self.left, self.right = 14.0 * MM, self.width - 14.0 * MM
        self.top, self.bottom = self.height - 13.0 * MM, 15.0 * MM
        self.show = title_of(show, self.edits)
        self.when = when
        self.pages = []
        self.page = None
        self.title = ""
        self.y = 0.0
        self.columns = None

    def start(self, title):
        """A new page under a new title."""
        self.title = title
        self.columns = None
        self._page()

    def _page(self):
        self.page = self.document.page(self.width, self.height)
        self.pages.append(self.page)
        span = self.right - self.left
        name_at = self.left
        if self.logo:    # at the left of the head, above its line, the show's name after it
            name_at += draw_logo(self.page, self.logo, self.left, self.top - 13.0, span * 0.25, LOGO_LIST_HEIGHT) + 8.0
        self.page.text(name_at, self.top - 10.0, pdf.fit(self.show, span * 0.6 - (name_at - self.left), 12, "bold"), size=12, font="bold")
        self.page.text(self.right, self.top - 10.0, pdf.fit(self.title, span * 0.38, 10), size=10, align="right")
        self.page.line(self.left, self.top - 15.0, self.right, self.top - 15.0, width=0.8)
        self.y = self.top - 24.0
        if self.columns:
            self._head()

    def room(self, needed):
        if self.y - needed < self.bottom:
            self._page()

    def heading(self, text):
        self.columns = None
        self.room(60.0)
        self.y -= 8.0
        self.page.text(self.left, self.y - 9.0, text, size=9.5, font="bold")
        self.y -= 14.0

    def lines(self, texts, size=8.0):
        self.columns = None
        for text in texts:
            for line in wrap(text, self.right - self.left, size):
                self.room(size * 1.4)
                self.page.text(self.left, self.y - size, line, size=size)
                self.y -= size * 1.4

    def _head(self):
        x = self.left
        for heading, width, align in self.columns:
            self._cell(x, width, heading, align, 7.0, "bold", 0.25)
            x += width
        self.y -= 12.0
        self.page.line(self.left, self.y + 1.0, self.right, self.y + 1.0, width=0.5)
        self.striped = False

    def _cell(self, x, width, text, align, size, font, shade=0.0):
        text = pdf.fit(text, width - 5.0, size, font)
        at = x + 2.5 if align == "left" else x + width - 2.5 if align == "right" else x + width / 2.0
        self.page.text(at, self.y - 8.0, text, size=size, font=font, align=align, shade=shade)

    def table(self, columns, rows):
        """A table. `columns` are (heading, share of the width, "left" | "right" | "center");
        `rows` are (kind, cells): "row", "total" (ruled off and bold), or "group" (a heading
        across the table, its one cell the text)."""
        span = self.right - self.left
        shares = sum(share for _, share, _ in columns)
        self.columns = [(heading, span * share / shares, align) for heading, share, align in columns]
        self.room(40.0)
        self._head()
        group = None

        def band(text):
            self.y -= 3.0
            self.page.rect(self.left, self.y - 11.5, span, 12.5, stroke=None, fill=0.87)
            self.page.text(self.left + 2.5, self.y - 8.2, pdf.fit(text, span - 5.0, 8.0, "bold"), size=8.0, font="bold")
            self.y -= 12.5
            self.striped = False

        for index, (kind, cells) in enumerate(rows):
            if kind == "group":
                following = sum(1 for later, _ in rows[index + 1:index + 3] if later != "group")
                self.room(15.5 + 11.5 * following)    # never a heading alone at the foot of a page
                group = str(cells[0])
                band(group)
                continue
            before = self.page
            self.room(11.5)
            if self.page is not before and group:    # the group runs on over the page: say which it is
                band(group.split("   -   ")[0] + "   -   continued")
            if kind == "total":
                self.page.line(self.left, self.y - 0.2, self.right, self.y - 0.2, width=0.5)
            elif self.striped:
                self.page.rect(self.left, self.y - 10.6, span, 11.5, stroke=None, fill=0.95)
            self.striped = not self.striped
            x = self.left
            for (_, width, align), cell in zip(self.columns, cells):
                self._cell(x, width, cell, align, 7.5, "bold" if kind == "total" else "regular")
                x += width
            self.y -= 11.5
        self.columns = None
        self.y -= 4.0

    def finish(self):
        stamp = self.edits["date"] or time.strftime("%Y-%m-%d %H:%M", self.when)
        if self.edits["revision"]:
            stamp = f"{stamp}   Revision {self.edits['revision']}"
        for number, page in enumerate(self.pages, 1):
            page.line(self.left, self.bottom - 6.0, self.right, self.bottom - 6.0, width=0.4, stroke=0.5)
            page.text(self.left, self.bottom - 15.0, stamp, size=7, shade=0.4)
            page.text(self.width / 2.0, self.bottom - 15.0, pdf.fit(" - ".join(part for part in (self.edits["company"], self.edits["contact"]) if part) or "Openviz",
                                                                    (self.right - self.left) * 0.4, 7), size=7, align="center", shade=0.4)
            page.text(self.right, self.bottom - 15.0, f"Page {number} of {len(self.pages)}", size=7, align="right", shade=0.4)


def read_wheels(text, picture=None):
    """What `vizcore_inspect --wheel-list` printed, as [{"type", "count", "wheels": [{"name", "kind",
    "slots": [{"number", "name", "rgb" (0-255 each, or None), "picture" (width, height, RGB bytes, or None)}]}]}].
    `picture` reads a picture file the core wrote (a PPM) into (width, height, RGB bytes), or None."""
    types, by_type, wheels = [], {}, {}
    for line in text.splitlines():
        parts = line.split("\t")
        try:
            if parts[0] == "wtype" and len(parts) == 3:
                entry = {"type": parts[1], "count": int(parts[2]), "wheels": []}
                types.append(entry)
                by_type[parts[1]] = entry
            elif parts[0] == "wheel" and len(parts) == 4 and parts[1] in by_type:
                wheel = {"name": parts[2], "kind": parts[3], "slots": []}
                by_type[parts[1]]["wheels"].append(wheel)
                wheels[(parts[1], parts[2])] = wheel
            elif parts[0] == "wslot" and len(parts) == 9 and (parts[1], parts[2]) in wheels:
                rgb = None if "-" in parts[5:8] else tuple(max(0, min(255, int(part))) for part in parts[5:8])
                shown = picture(parts[8]) if picture and parts[8] != "-" else None
                wheels[(parts[1], parts[2])]["slots"].append({"number": int(parts[3]), "name": parts[4], "rgb": rgb, "picture": shown})
        except ValueError:
            continue
    return types


def read_ppm(data):
    """A binary PPM ("P6", 255 levels) as (width, height, RGB bytes), or None."""
    parts, at = [], 0
    while len(parts) < 4 and at < len(data):
        while at < len(data) and data[at:at + 1].isspace():
            at += 1
        if data[at:at + 1] == b"#":
            while at < len(data) and data[at:at + 1] != b"\n":
                at += 1
            continue
        start = at
        while at < len(data) and not data[at:at + 1].isspace():
            at += 1
        parts.append(data[start:at])
    try:
        if parts[0] != b"P6" or int(parts[3]) != 255:
            return None
        width, height = int(parts[1]), int(parts[2])
    except (IndexError, ValueError):
        return None
    pixels = data[at + 1:at + 1 + width * height * 3]
    return (width, height, pixels) if width > 0 and height > 0 and len(pixels) == width * height * 3 else None


def paperwork_pdf(show, detail, plot, paper="a3", units="metric", when=None, edits=None, wheels=None, logo=None):
    """The lists that go with a plot: bytes of a PDF. `detail` is the launcher's account of the
    show's patch ({"fixtures", "universes", "conflicts", "totals"}), `plot` what `read_plot` made
    of the core's answer (for where each fixture is), `edits` what was changed about the paper,
    `wheels` what `read_wheels` made of the fixture types' wheels (the colours and gobos list),
    `logo` the picture of the show's logo, at every page's head."""
    when = time.localtime() if when is None else when
    edits = paper_edits(edits)
    if not any(edits["lists"].values()):
        raise ValueError("no list is chosen")
    paper = PAPERS[paper][3]
    document = pdf.Document(f"{title_of(show, edits)} - paperwork", created=when)
    lists = Lists(document, paper, show, when, edits, logo)
    rows = dress_rows([row for row in detail["fixtures"] if on_stage(row)], edits)
    left_out = [row for row in detail["fixtures"] if not on_stage(row)]
    # What is on paper, so that a type left out of it is left out of the totals too.
    totals = {"fixtures": len(rows), "weight": round(sum(row["weight"] for row in rows), 3), "power": round(sum(row["power"] for row in rows), 1),
              "no_weight": sum(1 for row in rows if not row["weight"]), "sources_only": sum(1 for row in rows if row["power"] and not row.get("power_rated", True))}

    def remarks(row):
        return "; ".join(REMARKS[word] for word in [*row["problems"], *row["notes"]] if word in REMARKS)

    def watts(row):
        return f"{row['power']:,.0f}" if row["power"] else ""

    def mass(value):
        return "" if not value else f"{value * 2.2046226:,.1f}" if units == "imperial" else f"{value:,.1f}"

    mass_unit = "lb" if units == "imperial" else "kg"

    def extra(row, key):
        return edits["fixtures"].get(row["uuid"], {}).get(key, "")

    # ---- summary ----
    points = focus_points(plot)
    focused = focus_of(rows, plot, points)
    if edits["lists"]["summary"]:
        summary(lists, show, rows, left_out, totals, detail, units, edits, mass, mass_unit, points, focused)
    if edits["lists"]["schedule"]:
        schedule(lists, rows, plot, units, mass, mass_unit, watts, remarks, extra, focused)
    if edits["lists"]["positions"]:
        hanging_positions(lists, rows, plot, units, mass, mass_unit)
    if edits["lists"]["patch"]:
        patch_list(lists, rows, detail, remarks)
    if edits["lists"]["wheels"] and wheels:
        colours_and_gobos(lists, wheels, edits)
    lists.finish()
    return document.data()


def summary(lists, show, rows, left_out, totals, detail, units, edits, mass, mass_unit, points=(), focused=None):
    """The first page of the lists: what the rig is, by type, by layer, by universe, and where it is focused."""
    lists.start("Summary")
    facts = [f"{what}: {value}" for what, value in title_facts(edits)]
    facts += [f"Rig file: {show}", f"Fixtures on stage: {len(rows)}"]
    if totals["weight"]:
        facts.append(f"Weight of the fixtures: {weight(totals['weight'], units)}"
                     + (f" ({weight(totals['weight'], 'metric')})" if units == "imperial" else "")
                     + (f". {totals['no_weight']} of them state no weight and are not counted." if totals["no_weight"] else "."))
    if totals["power"]:
        facts.append(f"Power, everything at full: {power(totals['power'])}"
                     + (f". For {totals['sources_only']} fixtures this is what the light sources take; they draw more than that."
                        if totals["sources_only"] else "."))
    changed = {word: sum(1 for row in rows if word in row["notes"]) for word in ("moved", "repatched", "remoded", "added")}
    removed = sum(1 for row in left_out if "removed" in row["notes"])
    words = [f"{count} {text}" for count, text in ((changed["moved"], "moved"), (changed["repatched"], "re-patched"),
                                                  (changed["remoded"], "given another mode"), (changed["added"], "added"), (removed, "removed")) if count]
    if words:
        facts.append("Changed in Openviz since the rig file was made: " + ", ".join(words) + ".")
    missing = sum(1 for row in left_out if "notype" in row["notes"] and "removed" not in row["notes"])
    if missing:
        facts.append(f"{missing} fixtures are left out because the rig file does not carry their fixture type.")
    if detail["conflicts"]:
        facts.append(f"{len(detail['conflicts'])} pairs of fixtures share addresses: see the patch.")
    lists.lines(facts)

    lists.heading("Fixtures by type")
    kinds = {}
    for row in rows:
        entry = kinds.setdefault((type_name(row), row["mode"]), {"count": 0, "slots": row["slots"], "each": row["weight"], "weight": 0.0,
                                                               "draw": row["power"], "power": 0.0})
        entry["count"] += 1
        entry["weight"] += row["weight"]
        entry["power"] += row["power"]
    table = [("row", [name, mode, entry["count"], entry["slots"] or "", mass(entry["each"]), mass(entry["weight"]),
                      f"{entry['draw']:,.0f}" if entry["draw"] else "", f"{entry['power']:,.0f}" if entry["power"] else ""])
             for (name, mode), entry in sorted(kinds.items(), key=lambda item: (item[0][0].casefold(), natural(item[0][1])))]
    table.append(("total", ["Total", "", len(rows), "", "", mass(totals["weight"]), "", f"{totals['power']:,.0f}" if totals["power"] else ""]))
    lists.table([("Type", 30, "left"), ("Mode", 17, "left"), ("Count", 7, "right"), ("Slots", 7, "right"), (f"Each ({mass_unit})", 10, "right"),
                 (f"Weight ({mass_unit})", 11, "right"), ("Each (W)", 9, "right"), ("Power (W)", 11, "right")], table)

    lists.heading("By layer")
    layers = {}
    for row in rows:
        entry = layers.setdefault(row["layer"] or "(no layer)", [0, 0.0, 0.0])
        entry[0] += 1
        entry[1] += row["weight"]
        entry[2] += row["power"]
    table = [("row", [name, count, mass(heavy), f"{draw:,.0f}" if draw else ""]) for name, (count, heavy, draw) in sorted(layers.items(), key=lambda item: natural(item[0]))]
    table.append(("total", ["Total", len(rows), mass(totals["weight"]), f"{totals['power']:,.0f}" if totals["power"] else ""]))
    lists.table([("Layer", 46, "left"), ("Fixtures", 12, "right"), (f"Weight ({mass_unit})", 16, "right"), ("Power (W)", 16, "right")], table)

    lists.heading("Universes")
    table = [("row", [entry["universe"], entry["fixtures"], entry["used"], 512 - entry["used"], "fixtures share addresses" if entry["conflict"] else ""])
             for entry in detail["universes"]]
    unpatched = sum(1 for row in rows if row["universe"] <= 0)
    if table:
        table.append(("total", [f"{len(detail['universes'])} universes", sum(entry["fixtures"] for entry in detail["universes"]),
                                f"{sum(entry['used'] for entry in detail['universes']):,}", "", f"{unpatched} fixtures have no address" if unpatched else ""]))
        lists.table([("Universe", 12, "right"), ("Fixtures", 12, "right"), ("Slots used", 13, "right"), ("Slots free", 13, "right"), ("", 40, "left")], table)
    else:
        lists.lines(["No fixture has an address."])
    if points:
        # Where the rig is focused: each point, where it is, and the fixtures focused on it.
        lists.heading("Focus points")
        unit = "" if units == "imperial" else " (m)"
        table = []
        for point in sorted(points, key=lambda entry: natural(entry["name"])):
            members = [row for row in rows if (focused or {}).get(row["uuid"]) is point]
            ids = ", ".join(id_ranges(row["id"] for row in members))
            table.append(("row", [point["name"], *[length(value, units) for value in point["place"]], len(members) or "", ids]))
        lists.table([("Focus point", 26, "left"), (f"X{unit}", 9, "right"), (f"Y{unit}", 9, "right"), (f"Z{unit}", 9, "right"), ("Fixtures", 9, "right"), ("IDs", 38, "left")], table)
    notes = [line for line in edits["notes"].splitlines() if line.strip()]
    if notes:
        lists.heading("Notes")
        lists.lines(notes)


def schedule(lists, rows, plot, units, mass, mass_unit, watts, remarks, extra, focused=None):
    """Every fixture on stage, layer by layer: what it is, where, its patch, where it is focused, and what was written about it."""
    lists.start("Fixture schedule")
    unit = "" if units == "imperial" else " (m)"
    focused = focused or {}
    # Focus, purpose, colour and note only where this show has something in them.
    written = (["focus"] if any(row["uuid"] in focused for row in rows) else []) + [key for key in FIXTURE_FIELDS if any(extra(row, key) for row in rows)]
    table = []
    for layer in sorted({row["layer"] for row in rows}, key=natural):
        members = sorted((row for row in rows if row["layer"] == layer), key=lambda row: (natural(row["id"]), row["name"].casefold()))
        heavy, draw = sum(row["weight"] for row in members), sum(row["power"] for row in members)
        about = [f"{len(members)} fixture{'s' if len(members) != 1 else ''}"] + [text for text in (weight(heavy, units), power(draw)) if text]
        table.append(("group", [f"{layer or '(no layer)'}   -   " + ", ".join(about)]))
        for row in members:
            placed = plot["places"].get(row["uuid"])
            at = [length(value, units) for value in placed[1][9:12]] if placed else ["", "", ""]
            table.append(("row", [row["id"], row["name"], type_name(row), row["mode"], patch_of(row), *at, mass(row["weight"]), watts(row),
                                  *[focused[row["uuid"]]["name"] if key == "focus" and row["uuid"] in focused else "" if key == "focus" else extra(row, key)
                                    for key in written], remarks(row)]))
    shares = {"focus": 12, "purpose": 14, "colour": 9, "note": 14}
    squeeze = sum(shares[key] for key in written) / 3.0    # what the written columns take, taken from name, type and mode
    # The patch column holds a three-digit universe whole ("101.001": an LED wall's, cut short until 2026-11-11).
    columns = [("ID", 6, "left"), ("Name", 21 - squeeze, "left"), ("Type", 30.5 - squeeze, "left"), ("Mode", 13 - squeeze * 0.5, "left"), ("Patch", 9.5, "right"),
               (f"X{unit}", 8, "right"), (f"Y{unit}", 8, "right"), (f"Z{unit}", 8, "right"), (mass_unit, 7, "right"), ("W", 7, "right")]
    columns += [({"focus": "Focus", "purpose": "Purpose", "colour": "Colour", "note": "Note"}[key], shares[key], "left") for key in written]
    columns.append(("Remarks", 13 - squeeze * 0.5, "left"))
    lists.table(columns, table)
    lists.lines(["X is toward stage left, Y upstage, Z up, from the rig file's own zero point to where each fixture hangs."], size=6.5)


def hanging_positions(lists, rows, plot, units, mass, mass_unit):
    """What hangs on each truss and pipe, along it, with the weight and the power on it. Left out where the rig has none."""
    here = {row["uuid"]: row for row in rows}
    found = [(one, [here[uuid] for uuid in one["fixtures"] if uuid in here]) for one in rigging.positions(plot)]
    found = [(one, members) for one, members in found if members or one["length"] > 1000.0]
    if not found:
        return
    lists.start("Hanging positions")
    unit = "" if units == "imperial" else " (m)"
    times = {}
    names = []
    for one, _ in found:    # two that are called alike are told apart by a number
        times[one["name"]] = times.get(one["name"], 0) + 1
        names.append(one["name"] if sum(1 for other, _ in found if other["name"] == one["name"]) == 1 else f"{one['name']} ({times[one['name']]})")

    def spread(heavy, long):
        if not heavy or long < 500.0:
            return ""
        return f"{heavy * 2.2046226 / (long / 304.8):,.1f}" if units == "imperial" else f"{heavy / (long / 1000.0):,.1f}"
    table, hung = [], 0
    for name, (one, members) in zip(names, found):
        heavy, draw = sum(row["weight"] for row in members), sum(row["power"] for row in members)
        hung += len(members)
        table.append(("row", [name, length(one["length"], units), length(one["foot"], units), len(members) or "", mass(heavy), spread(heavy, one["length"]), f"{draw:,.0f}" if draw else ""]))
    heavy, draw = sum(row["weight"] for _, members in found for row in members), sum(row["power"] for _, members in found for row in members)
    table.append(("total", ["Total", "", "", hung, mass(heavy), "", f"{draw:,.0f}" if draw else ""]))
    lists.table([("Position", 30, "left"), (f"Length{unit}", 11, "right"), (f"Underside{unit}", 11, "right"), ("Fixtures", 9, "right"), (f"Weight ({mass_unit})", 13, "right"),
                 (f"{mass_unit} per {'ft' if units == 'imperial' else 'm'}", 11, "right"), ("Power (W)", 13, "right")], table)
    unsaid = sum(1 for _, members in found for row in members if not row["weight"])
    said = "The weight is the fixtures' own, as their files state it: without clamps, cable, or the truss itself. It is no structural calculation."
    lists.lines([said + (f" {unsaid} of the fixtures state no weight and are not counted." if unsaid else "")]
                + ([f"{len(rows) - hung} fixtures stand on the floor or hang on nothing the rig file draws."] if len(rows) > hung else []), size=6.5)

    table = []
    for name, (one, members) in zip(names, found):
        if not members:
            continue
        heavy, draw = sum(row["weight"] for row in members), sum(row["power"] for row in members)
        about = [f"{len(members)} fixture{'s' if len(members) != 1 else ''}"] + [text for text in (weight(heavy, units), power(draw)) if text]
        table.append(("group", [f"{name}   -   " + ", ".join(about)]))
        for row in members:
            at = rigging.along(one, plot["places"][row["uuid"]][1])
            table.append(("row", [length(at, units) if one["line"] or one["upright"] else "", length(at - one["length"] / 2.0, units) if one["line"] else "" if one["upright"] else length(at, units), row["id"], row["name"], type_name(row), patch_of(row), mass(row["weight"])]))
    if table:
        lists.heading("Along each position")
        lists.table([(f"From end{unit}", 11, "right"), (f"From middle{unit}", 11, "right"), ("ID", 8, "left"), ("Name", 24, "left"), ("Type", 32, "left"), ("Patch", 11, "right"), (mass_unit, 9, "right")], table)
        lists.lines(["From end: along it from its stage right end (its downstage end where it runs upstage) to where the fixture hangs; up from its foot on one that is upright. From middle: toward stage left is positive."], size=6.5)


def patch_list(lists, rows, detail, remarks):
    """The patch, universe by universe, and what has no address."""
    lists.start("Patch")
    table = []
    for entry in detail["universes"]:
        members = sorted((row for row in rows if row["universe"] == entry["universe"]), key=lambda row: (row["address"], natural(row["id"])))
        table.append(("group", [f"Universe {entry['universe']}   -   {entry['fixtures']} fixture{'s' if entry['fixtures'] != 1 else ''}, "
                                f"{entry['used']} of 512 slots" + (", fixtures share addresses" if entry["conflict"] else "")]))
        for row in members:
            table.append(("row", [row["address"], row["address"] + max(row["slots"], 1) - 1, row["slots"] or "", row["id"], row["name"], type_name(row),
                                  row["mode"], row["layer"], remarks(row)]))
    loose = sorted((row for row in rows if row["universe"] <= 0), key=lambda row: (natural(row["id"]), row["name"].casefold()))
    if loose:
        table.append(("group", [f"No address   -   {len(loose)} fixture{'s' if len(loose) != 1 else ''}"]))
        table += [("row", ["", "", row["slots"] or "", row["id"], row["name"], type_name(row), row["mode"], row["layer"], remarks(row)]) for row in loose]
    if table:
        lists.table([("From", 6, "right"), ("To", 6, "right"), ("Slots", 6, "right"), ("ID", 7, "left"), ("Name", 23, "left"), ("Type", 33, "left"),
                     ("Mode", 14, "left"), ("Layer", 14, "left"), ("Remarks", 16, "left")], table)
    else:
        lists.lines(["There are no fixtures on stage."])


def colours_and_gobos(lists, wheels, edits):
    """What is on the wheels of each fixture type on stage: colours as swatches, gobos and other
    pictures as the light passes them (black stops it), each with its slot's number and name."""
    shown = []
    for entry in wheels:
        name = type_name({"type": entry["type"]})
        dressed = edits["types"].get(name, {})
        if dressed.get("hidden") or not any(wheel["kind"] in ("colour", "gobo") for wheel in entry["wheels"]):
            continue
        shown.append((dressed.get("name") or name, entry))
    if not shown:
        return
    lists.start("Colours and gobos")
    cell, picture_side = 66.0, 40.0
    across = max(1, int((lists.right - lists.left) // cell))
    for label, entry in sorted(shown, key=lambda item: item[0].casefold()):
        lists.heading(f"{label}   -   {entry['count']} on stage")
        for wheel in entry["wheels"]:
            if wheel["kind"] not in ("colour", "gobo"):
                continue
            slots = [slot for slot in wheel["slots"] if slot["picture"] or slot["rgb"] or wheel["kind"] == "colour"]
            if not slots:
                continue
            lists.room(14.0 + picture_side + 26.0)
            lists.page.text(lists.left, lists.y - 8.0, wheel["name"], size=7.5, font="bold", shade=0.25)
            lists.y -= 14.0
            for start in range(0, len(slots), across):
                lists.room(picture_side + 26.0)
                top = lists.y
                for index, slot in enumerate(slots[start:start + across]):
                    x = lists.left + index * cell
                    middle = x + cell / 2.0
                    if slot["picture"]:
                        width, height, rgb = slot["picture"]
                        scale = picture_side / max(width, height)
                        name = lists.document.image(width, height, rgb)
                        lists.page.rect(middle - picture_side / 2.0, top - picture_side, picture_side, picture_side, stroke=None, fill=0.0)
                        lists.page.image(middle - width * scale / 2.0, top - picture_side + (picture_side - height * scale) / 2.0, width * scale, height * scale, name)
                    elif slot["rgb"]:
                        r, g, b = (part / 255.0 for part in slot["rgb"])
                        lists.page.circle(middle, top - picture_side / 2.0, picture_side * 0.42, stroke=0.6, fill=(r, g, b), width=0.4)
                    else:
                        lists.page.circle(middle, top - picture_side / 2.0, picture_side * 0.42, stroke=0.6, width=0.4, dash=(2, 2))
                    lists.page.text(middle, top - picture_side - 9.0, str(slot["number"]), size=7.0, font="bold", align="center")
                    lists.page.text(middle, top - picture_side - 17.5, pdf.fit(slot["name"], cell - 6.0, 6.2), size=6.2, align="center", shade=0.3)
                lists.y = top - picture_side - 26.0
            lists.y -= 4.0
