"""What hangs where: a rig's truss and pipes as the positions a crew knows them by, and the fixtures on each.

From the plot's data alone (paperwork.read_plot): the boxes the scenery fills and where each fixture
is. A length of truss that was drawn as several sections in a line, at one height, is one position.
A fixture hangs on the position whose box it is in, or just under. Millimetres, the rig file's axes.
"""

import math
import re

RIGGING = re.compile(r"truss|pipe|tower|traverse|ladder|\bbar\b", re.I)
BESIDE = 350.0      # how far beside the truss a fixture may hang from it,
BELOW = 700.0       # below its underside,
ABOVE = 400.0       # and above its top


def is_rigging(item):
    return item["kind"] in ("Truss", "Support") or (item["kind"] == "SceneObject" and bool(RIGGING.search(f"{item['name']} {item['class']}")))


def name_of(item):
    return item["name"] if item["name"] and item["name"] != "Geometry" else item["class"] or item["name"] or "Truss"


def _through(placing, point):
    return [placing[9 + k] + sum(placing[a * 3 + k] * point[a] for a in range(3)) for k in range(3)]


def _boxes(item):
    """An object's boxes with what is needed of each: its corners' bounds, and its middle line along its length if it is a straight length, level or
    raked; one that stands nearly upright is a drop or a boom."""
    out = []
    for placing, low, high in item["boxes"]:
        corners = [_through(placing, [(low, high)[(n >> k) & 1][k] for k in range(3)]) for n in range(8)]
        bounds = ([min(corner[k] for corner in corners) for k in range(3)], [max(corner[k] for corner in corners) for k in range(3)])
        scale = [math.sqrt(sum(placing[a * 3 + k] ** 2 for k in range(3))) or 1.0 for a in range(3)]
        sizes = [(high[a] - low[a]) * scale[a] for a in range(3)]
        axis = 0 if sizes[0] >= sizes[1] else 1
        across = sizes[1 - axis]
        middle = [(low[a] + high[a]) / 2.0 for a in range(3)]
        start, end = list(middle), list(middle)
        start[axis], end[axis] = low[axis], high[axis]
        a, b = _through(placing, start), _through(placing, end)
        long = math.dist(a, b)
        straight = long > 300.0 and across < max(0.35 * long, 1.0) and across < 1300.0 and sizes[2] < long and abs(a[2] - b[2]) < 0.94 * long
        out.append({"placing": placing, "low": low, "high": high, "scale": scale, "bounds": bounds, "line": (a, b) if straight else None,
                    "raked": straight and abs(a[2] - b[2]) > 0.01 * long})
    return out


def _joined(one, other):
    """Two lengths as one, if the second carries on from the first in its line; else None."""
    a, b = one["line"]
    long = math.dist(a, b)
    unit = [(b[k] - a[k]) / long for k in range(3)]
    spans = [0.0, long]
    for point in other["line"]:
        away = [point[k] - a[k] for k in range(3)]
        along = sum(away[k] * unit[k] for k in range(3))
        if math.dist(away, [along * part for part in unit]) > 60.0:
            return None
        spans.append(along)
    level = not any(box["raked"] for box in one["boxes"] + other["boxes"])    # up a slope, the next one starts higher
    if level and abs(one["foot"] - other["foot"]) > 50.0 or min(spans[2:]) > long + 80.0 or max(spans[2:]) < -80.0:
        return None
    return tuple([a[k] + unit[k] * reach for k in range(3)] for reach in (min(spans), max(spans)))


def positions(plot):
    """The rig's positions, downstage first: [{"name", "line" (its two ends, from the audience's left, or None for
    a ring or a corner), "length", "foot" (its underside), "boxes", "fixtures": [uuid, ...] in order along it}]."""
    found = []
    for item in plot["objects"]:
        if not is_rigging(item) or not item["boxes"]:
            continue
        boxes = _boxes(item)
        now = {"name": name_of(item), "boxes": boxes, "foot": min(box["bounds"][0][2] for box in boxes),
               "line": boxes[0]["line"] if len(boxes) == 1 or all(box["line"] for box in boxes[:1]) else None}
        if now["line"]:
            for other in [one for one in found if one["line"]]:
                line = _joined(now, other)
                if line:
                    now = {"name": other["name"], "boxes": other["boxes"] + now["boxes"], "foot": min(now["foot"], other["foot"]), "line": line}
                    found.remove(other)
        found.append(now)
    for one in found:
        if one["line"]:
            a, b = one["line"]
            way = b[0] - a[0]
            if way < -0.01 * math.dist(a, b) or (abs(way) <= 0.01 * math.dist(a, b) and b[1] < a[1]):
                one["line"] = (b, a)
            one["length"] = math.dist(a, b)
        else:
            one["length"] = max(max(box["bounds"][1][k] for box in one["boxes"]) - min(box["bounds"][0][k] for box in one["boxes"]) for k in range(3))    # a ring's width, a drop pipe's height
        tall = max(box["bounds"][1][2] for box in one["boxes"]) - one["foot"]
        one["upright"] = not one["line"] and tall > 0.7 * one["length"]    # a drop, a boom, a tower: fixtures are at heights on it
        one["fixtures"] = []
    for uuid, (_, placing) in plot["places"].items():
        best = None
        for one in found:
            for box in one["boxes"]:
                p, away = box["placing"], [placing[9 + k] - box["placing"][9 + k] for k in range(3)]
                # Where it is in the box's own directions, in millimetres beyond its sides.
                off = 0.0
                for a in range(2):
                    there = sum(away[k] * p[a * 3 + k] for k in range(3)) / box["scale"][a]
                    off = max(off, box["low"][a] * box["scale"][a] - there, there - box["high"][a] * box["scale"][a])
                height = placing[11]
                if box["raked"]:    # under the truss where it is, not under its lower end
                    there = sum(away[k] * p[6 + k] for k in range(3)) / box["scale"][2]
                    if there < box["low"][2] * box["scale"][2] - BELOW or there > box["high"][2] * box["scale"][2] + ABOVE:
                        continue
                if off > BESIDE or height < box["bounds"][0][2] - BELOW or height > box["bounds"][1][2] + ABOVE:
                    continue
                far = off + max(0.0, box["bounds"][0][2] - height, height - box["bounds"][1][2])
                if best is None or far < best[0]:
                    best = (far, one)
        if best:
            best[1]["fixtures"].append(uuid)
    for one in found:
        one["fixtures"].sort(key=lambda uuid: (along(one, plot["places"][uuid][1]), plot["places"][uuid][1][11]))
    found.sort(key=lambda one: (round(sum(box["bounds"][0][1] + box["bounds"][1][1] for box in one["boxes"]) / 2.0 / len(one["boxes"]), -2), one["foot"], one["name"].casefold()))
    return found


def run_metres(position):
    """How many metres of truss or pipe a position is, for its weight; None for a ring or a corner, whose length its box does not say."""
    return position["length"] / 1000.0 if position["line"] or position["upright"] else None


def is_pipe(position):
    """Whether it is a pipe and no truss: called so, or thinner than 12 cm both ways across."""
    if re.search(r"\bpipe", position["name"], re.IGNORECASE):
        return True
    for box in position["boxes"]:
        sizes = sorted((box["high"][a] - box["low"][a]) * box["scale"][a] for a in range(3))
        if sizes[1] >= 120.0:
            return False
    return True


def along(position, placing):
    """How far along a position a fixture hangs, from its first end; from its foot on one that stands or
    hangs upright, and from the stage's centre line for a ring or a corner."""
    if position["upright"]:
        return placing[11] - position["foot"]
    if not position["line"]:
        return placing[9]
    a, b = position["line"]
    long = math.dist(a, b) or 1.0
    return sum((placing[9 + k] - a[k]) * (b[k] - a[k]) / long for k in range(3))
