"""A show's stage, for Openviz's Stage editor: what stands and hangs where, as one list whatever
file each thing is kept in, and moving, removing and duplicating things of every kind together.

The files stay those they were: fixtures and the MVR's own scenery in <show>.edits.xml (written by
the core), set pieces, screens, projectors and focus points in the show's JSON files. A show that
is open in Unreal follows them within half a second.

Everything is in the MVR's terms: millimetres, x toward stage left, y upstage, z up. A placing is
twelve numbers, the thing's own three axes and its origin. The kinds are "fixture", "object" (the
MVR's own scenery), "piece", "screen" (the MVR's too), "projector" and "focus".
"""

import math
import os
import re
import secrets
import subprocess
import zipfile

from problem import Problem

KINDS = ("fixture", "object", "piece", "screen", "projector", "focus")
MOST = 5000


def numbers_of(parts):
    values = [float(part) for part in parts]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("not a number")
    return values


def turned(vector, degrees):
    """A direction turned about the vertical, anticlockwise seen from above."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [c * vector[0] - s * vector[1], s * vector[0] + c * vector[1], vector[2]]


def spun(vector, axis, degrees):
    """A direction turned about `axis` (one long), right-handed: about the vertical, anticlockwise seen from above."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    along = sum(a * v for a, v in zip(axis, vector)) * (1.0 - c)
    cross = (axis[1] * vector[2] - axis[2] * vector[1], axis[2] * vector[0] - axis[0] * vector[2], axis[0] * vector[1] - axis[1] * vector[0])
    return [c * v + s * x + along * a for v, x, a in zip(vector, cross, axis)]


def moved(point, move):
    """A place after a move: turned about the line along `axis` through `about`, then shifted by `by`."""
    away = spun([part - middle for part, middle in zip(point, move["about"])], move["axis"], move["turn"])
    return [round(middle + part + by, 3) for middle, part, by in zip(move["about"], away, move["by"])]


def axes_of(rx, ry, rz):
    """The three directions of something rotated by three angles: about the stage's X, then its Y, then the vertical.
    The same three the core has (turn_angles and set_turn_angles in vizcore/types.h)."""
    (sx, cx), (sy, cy), (sz, cz) = ((math.sin(math.radians(angle)), math.cos(math.radians(angle))) for angle in (rx, ry, rz))
    return [[cz * cy, sz * cy, -sy], [cz * sy * sx - sz * cx, sz * sy * sx + cz * cx, cy * sx], [cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx]]


def angles_of(axes):
    """The other way: three angles from -180 to 180 that give these directions, the smaller of the two there are."""
    u, v, w = axes
    ry = math.asin(max(-1.0, min(1.0, -u[2])))
    if abs(u[2]) > 0.9999999:    # straight up or down: X and Z are then about one line, and it is all said by Z
        rx, rz = 0.0, math.atan2(-v[0], v[1])
    else:
        rx, rz = math.atan2(v[2], w[2]), math.atan2(u[1], u[0])
    first = [math.degrees(rx), math.degrees(ry), math.degrees(rz)]
    other = [within(first[0] + 180.0), within(180.0 - first[1]), within(first[2] + 180.0)]
    best = min((first, other), key=lambda angles: round(sum(abs(angle) for angle in angles), 6))
    return [within(angle) + 0.0 for angle in best]


def upright(x, y, z, turn):
    """The placing of something that stands upright at a place, turned about the vertical."""
    u, v = turned([1.0, 0.0, 0.0], turn), turned([0.0, 1.0, 0.0], turn)
    return [round(number, 6) for number in u + v] + [0.0, 0.0, 1.0, x, y, z]


def within(degrees):
    """The same direction as an angle from above -180 to 180."""
    angle = round((degrees + 180.0) % 360.0 - 180.0, 3)
    return 180.0 if angle == -180.0 else angle


def tip(row, axes):
    """Gives a set piece these directions: `turn`, and `rx` and `ry` where it does not stand upright."""
    rx, ry, row["turn"] = angles_of(axes)
    for key, angle in (("rx", rx), ("ry", ry)):
        row.pop(key, None)
        if angle:
            row[key] = angle


class Stage:
    """The part of the launcher behind the Stage tab."""

    def _stage_core(self, name, arguments, lines=None):
        """Has the core read (or, with `lines`, change) a show's stage. Returns its answer's lines, split at the tabs."""
        path = self._show_path(name)
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so the stage cannot be read. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, arguments[0], path, *arguments[1:]], input="".join(line + "\n" for line in lines or []), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The stage could not be read: {error}") from None
        rows = [line.split("\t") for line in done.stdout.splitlines()]
        failed = next((row[1] for row in rows if row[0] == "error" and len(row) > 1), None)
        if failed or done.returncode != 0:
            raise Problem(f"The show could not be {'read' if lines is None else 'changed'}: {failed or 'the core gave no reason'}.")
        return rows

    def stage(self, name):
        """Everything on a show's stage: {"items": [...], "gone": [...], "unplaced": [...], ...}."""
        path = self._show_path(name)
        items, gone, unplaced, types = [], [], [], {}
        hidden = self._hidden(path)
        out_of_sight = {uuid.casefold() for uuid in hidden["fixtures"]}
        screens = {row["id"].casefold(): row for row in self.screens(name, want_walls=False)["screens"]}
        kept_faces = {row["id"]: row["face"] for row in self._screen_settings(path) if row["added"] and row.get("face")}
        pieces = {row["id"]: row for row in self.pieces(name)["pieces"]}
        item = None
        for row in self._stage_core(name, ["--stage", self.fixtures_dir]):
            try:
                if row[0] == "type" and len(row) == 12:
                    values = numbers_of(row[3:12])
                    types[row[1]] = {"shape": row[2], "from": values[0:3], "way": values[3:6], "angle": values[6], "weight": values[7], "power": values[8]}
                elif row[0] == "fixture" and len(row) == 26:
                    entry = {"kind": "fixture", "id": row[1], "name": row[2], "number": row[3], "type": row[4], "mode": row[5], "layer": row[6], "class": row[7],
                             "added": row[8] == "1", "moved": row[10] == "1", "universe": int(row[11]), "address": int(row[12]), "at": numbers_of(row[14:26])}
                    if entry["layer"] in hidden["layers"] or entry["class"] in hidden["classes"] or entry["id"].casefold() in out_of_sight:
                        entry["hidden"] = True
                    kind = types.get(row[13])
                    if kind:
                        entry.update(parts=[{"shape": kind["shape"]}], weight=kind["weight"], power=kind["power"], beam={key: kind[key] for key in ("from", "way", "angle")} if any(kind["way"]) else None)
                    if row[9] == "1":
                        items.append(entry)
                    else:
                        unplaced.append({key: entry[key] for key in ("id", "name", "number", "type", "layer")})
                elif row[0] == "object" and len(row) == 20:
                    item = {"kind": "object", "what": row[1], "id": row[2], "name": row[3], "layer": row[4], "class": row[5], "added": False, "fixed": row[6] != "1",
                            "moved": row[7] == "1", "at": numbers_of(row[8:20]), "parts": []}
                    if item["layer"] in hidden["layers"] or item["class"] in hidden["classes"]:
                        item["hidden"] = True
                    if item["what"] == "VideoScreen" and item["id"].casefold() in screens:
                        item.update(kind="screen", screen=screens[item["id"].casefold()])
                    items.append(item)
                elif row[0] == "part" and len(row) == 14 and item is not None:
                    item["parts"].append({"shape": row[1], "at": numbers_of(row[2:14])})
                elif row[0] == "piece" and len(row) == 15 and row[1] in pieces:
                    piece = pieces[row[1]]
                    items.append({"kind": "piece", "what": piece["kind"], "id": row[1], "name": piece["name"], "added": True, "at": numbers_of(row[3:15]),
                                  "parts": [{"shape": row[2]}], "piece": piece})
                elif row[0] == "gone" and len(row) == 4:
                    gone.append({"kind": "object", "what": row[1], "id": row[2], "name": row[3]})
            except ValueError:
                continue
        for row in screens.values():
            if not row["added"]:
                continue
            face = kept_faces.get(row["id"])
            if face:
                right, up, out, middle = face[0:3], face[3:6], face[6:9], face[9:12]
                at = [*right, *(-part for part in out), *up, *(m - u * row["height"] / 2.0 for m, u in zip(middle, up))]
            else:
                at = upright(row["x"], row["y"], row["z"], row["turn"])
            items.append({"kind": "screen", "what": "Added", "id": row["id"], "name": row["name"], "added": True, "at": [round(float(number), 6) for number in at],
                          "screen": row})
        for row in self._projector_list(path):
            items.append({"kind": "projector", "id": row["id"], "name": row["name"], "added": True, "at": upright(row["x"], row["y"], row["z"], row["turn"]), "projector": row})
        for point in self._focus_list(path):
            items.append({"kind": "focus", "id": point["id"], "name": point["name"], "added": True, "at": upright(point["x"], point["y"], point["z"], 0)})
        removed = [{"kind": "fixture", "id": row["uuid"], "name": row["name"], "number": row["id"]} for row in self._removed_fixtures(name)]
        return {"name": name, "items": items, "gone": removed + gone, "unplaced": unplaced, "views": self.stored_views(name), "view_places": self._present_views(self._show_path(name)), "history": self.history(name), "watching": self._watching() == name,
                "kinds": [{"kind": kind, "label": usual["label"], "group": usual.get("group", "")} for kind, usual in self.PIECES.items()],
                "poses": [{"pose": pose, "label": label} for pose, label in self.POSES.items()], "models": [entry["name"] for entry in self.models()],
                "edited": self._edited(path), "scenes": [{"id": scene["id"], "name": scene["name"]} for scene in self._cue_file(path)["scenes"]]}

    def _removed_fixtures(self, name):
        return [row for row in self.show_detail(name, console=False)["fixtures"] if "removed" in row["notes"]] if self._has_removed(name) else []

    def _has_removed(self, name):
        """Whether any fixture was taken out of a show: listing them takes reading the whole patch."""
        try:
            with open(self._show_path(name)[:-4] + ".edits.xml", encoding="utf-8") as handle:
                return "<Removed " in handle.read()
        except OSError:
            return False

    def stage_shapes(self, name, keys):
        """The shapes the stage's things are drawn with, by the keys `stage` gave: each {"low", "size",
        "wide" (16 or 32 bits a point number), "points", "colours", "triangles"}, the last three in base64."""
        if not isinstance(keys, list) or len(keys) > MOST or any(not isinstance(key, str) or not key or len(key) > 2000 or "\n" in key for key in keys):
            raise Problem("Specify the shapes to draw.")
        shapes = {}
        for row in self._stage_core(name, ["--stage-shapes", self.fixtures_dir], keys) if keys else []:
            if row[0] == "shape" and len(row) == 12:
                values = numbers_of(row[2:8])
                shapes[row[1]] = {"low": values[0:3], "size": values[3:6], "wide": int(row[8]), "points": row[9], "colours": row[10], "triangles": row[11]}
        return {"shapes": shapes}

    @staticmethod
    def _stage_items(items):
        """The things a request names, as (kind, id), each once."""
        if not isinstance(items, list) or not items or len(items) > MOST:
            raise Problem("Nothing is selected.")
        named = []
        for item in items:
            if not isinstance(item, dict) or item.get("kind") not in KINDS or not isinstance(item.get("id"), str) or not re.fullmatch(r"[^\t\r\n,]{1,100}", item["id"]):
                raise Problem("That is not something on this stage.")
            if (item["kind"], item["id"]) not in named:
                named.append((item["kind"], item["id"]))
        return named

    def stage_move(self, name, moves):
        """Moves things of every kind. `moves` is a list of {"items": [{"kind", "id"}], "by": [dx, dy, dz],
        "turn": degrees, "about": [x, y] or [x, y, z], "axis": [x, y, z]}: everything in one is turned about the line
        along `axis` (the vertical unless given) through `about`, then shifted. A screen that stands in for fixtures takes
        them along, and they it."""
        path = self._show_path(name)
        if not isinstance(moves, list) or not moves or len(moves) > MOST:
            raise Problem("Specify what to move and where.")
        checked = []
        for move in moves:
            if not isinstance(move, dict):
                raise Problem("Specify what to move and where.")
            by, turn, about, axis = move.get("by", [0, 0, 0]), move.get("turn", 0), move.get("about", [0, 0]), move.get("axis", [0, 0, 1])
            values = [*by, turn, *about, *axis] if all(isinstance(part, list) for part in (by, about, axis)) and len(by) == len(axis) == 3 and len(about) in (2, 3) else [None]
            if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > 1_000_000 for value in values):
                raise Problem("Things on stage move within a kilometre.")
            long = math.sqrt(sum(part * part for part in axis))
            if long < 1e-6:
                raise Problem("A rotation needs an axis.")
            checked.append({"items": self._stage_items(move.get("items")), "by": [float(value) for value in by], "turn": float(turn) % 360.0,
                            "about": [float(value) for value in (*about, 0.0)][:3], "axis": [part / long for part in axis]})
        with self._lock:
            screens = self._screen_settings(path)
            pieces, projectors, points = self._piece_list(path), self._projector_list(path), self._focus_list(path)
            mine = {row["id"]: row for row in screens if row["added"]}
            lines, wrote = [], set()
            for move in checked:
                named = set(move["items"])
                fixtures = {ident.casefold(): ident for kind, ident in named if kind == "fixture"}
                for row in mine.values():
                    if not row["replaces"]:
                        continue
                    if ("screen", row["id"]) in named:
                        for uuid in row["replaces"]:
                            fixtures.setdefault(uuid.casefold(), uuid)
                    elif all(uuid.casefold() in fixtures for uuid in row["replaces"]):
                        named.add(("screen", row["id"]))
                def line(kind, ident):
                    return "\t".join([kind, ident, *(f"{value:.6f}" for value in (*move["by"], move["turn"], *move["about"])), *(f"{value:.9f}" for value in move["axis"])])
                lines += [line("fixture", ident) for ident in fixtures.values()]
                for kind, ident in sorted(named - {("fixture", ident) for ident in fixtures.values()}):
                    if kind == "object" or (kind == "screen" and ident not in mine):
                        lines.append(line("object", ident))
                    elif kind == "screen":
                        self._move_screen(mine[ident], move)
                        wrote.add("screens")
                    elif kind in ("piece", "projector", "focus"):
                        rows = {"piece": pieces, "projector": projectors, "focus": points}[kind]
                        row = next((row for row in rows if row["id"] == ident), None)
                        if row is None:
                            raise Problem("Something that was to move is no longer on this stage.")
                        row["x"], row["y"], row["z"] = moved([row["x"], row["y"], row["z"]], move)
                        if kind == "piece" and row.get("walk"):    # the path goes with whoever walks it
                            row["walk"]["points"] = [[round(part, 1) for part in moved([*point, 0.0], move)[:2]] for point in row["walk"]["points"]]
                        if kind == "piece" and move["turn"]:
                            tip(row, [spun(axis, move["axis"], move["turn"]) for axis in axes_of(row.get("rx", 0.0), row.get("ry", 0.0), row["turn"])])
                        elif kind == "projector" and move["turn"]:
                            self._turn_projector(row, move)
                        wrote.add(kind)
            # The core's part first: it can refuse, and then nothing has moved.
            if lines:
                self._stage_core(name, ["--shift", self.fixtures_dir], lines)
            if "screens" in wrote:
                self._write_screens(path, screens)
            if "piece" in wrote:
                self._write_pieces(path, pieces)
            if "projector" in wrote:
                self._write_projectors(path, projectors)
            if "focus" in wrote:
                self._write_focus(path, points)
        return self.stage(name)

    @staticmethod
    def _turn_projector(row, move):
        """A projector's turn, tilt and roll after a move: where it throws, and which way is up in its picture."""
        # As paperwork.projector_box has them: right, where it throws, up; its right side goes down as it rolls.
        right, throw, up = axes_of(row["tilt"], 0.0, row["turn"])
        right, up = [spun(way, throw, row["roll"]) for way in (right, up)]
        right, throw, up = [spun(way, move["axis"], move["turn"]) for way in (right, throw, up)]
        tilt = math.degrees(math.asin(max(-1.0, min(1.0, throw[2]))))
        turn = row["turn"] + (move["turn"] * move["axis"][2] if abs(throw[2]) > 0.999999 else 0.0)
        if abs(throw[2]) <= 0.999999:    # straight up or down, which way it is turned is kept, and the rest is roll
            turn = math.degrees(math.atan2(-throw[0], throw[1]))
        level, _, above = axes_of(tilt, 0.0, turn)
        roll = math.degrees(math.atan2(-sum(a * b for a, b in zip(right, above)), sum(a * b for a, b in zip(right, level))))
        row.update(turn=within(turn), tilt=round(tilt, 3) + 0.0, roll=within(roll))

    @staticmethod
    def _move_screen(row, move):
        """Moves an added screen: where it stands, and its face where it lies otherwise than upright."""
        face = row.get("face")
        if move["turn"] and not face and abs(move["axis"][2]) < 0.9999999:    # upright until now
            u, out = turned([1.0, 0.0, 0.0], row["turn"]), turned([0.0, -1.0, 0.0], row["turn"])
            face = [*u, 0.0, 0.0, 1.0, *out, row["x"], row["y"], row["z"] + row["height"] / 2.0]
        row["x"], row["y"], row["z"] = moved([row["x"], row["y"], row["z"]], move)
        if face:
            right, up, out = [spun(face[start:start + 3], move["axis"], move["turn"]) for start in (0, 3, 6)]
            row["face"] = [round(number, 7) for way in (right, up, out) for number in way] + moved(face[9:12], move)
            row["turn"] = angles_of([right, [-part for part in out], up])[2]
            if up[2] > 0.9999999 and not row.get("replaces"):    # standing upright again
                row["face"] = None
        elif move["turn"]:
            row["turn"] = within(row["turn"] + move["turn"])

    def stage_view(self, name, number, eye, way):
        """Stores a view under a number, as the number keys in the visualizer do: where the camera is, in
        metres on the stage, and the way it looks. A visualizer that has the show open takes it up."""
        path = self._show_path(name)
        if isinstance(number, bool) or number not in range(1, 10):
            raise Problem("A view is stored under a number from 1 to 9.")
        for three in (eye, way):
            if (not isinstance(three, list) or len(three) != 3 or any(isinstance(part, bool) or not isinstance(part, (int, float)) or not math.isfinite(part) or abs(part) > 10000 for part in three)):
                raise Problem("That is not a place to look from.")
        long = math.sqrt(sum(part * part for part in way))
        if long < 1e-6:
            raise Problem("That is not a way to look.")
        # As the visualizer writes them: centimetres with Y the other way, pitch and yaw in degrees.
        pitch, yaw = math.degrees(math.asin(max(-1.0, min(1.0, way[2] / long)))), math.degrees(math.atan2(-way[1], way[0]))
        line = f"{number} {eye[0] * 100:.2f} {-eye[1] * 100:.2f} {eye[2] * 100:.2f} {pitch:.3f} {yaw:.3f} 0.000"
        views = path[:-4] + ".views.txt"
        with self._lock:
            try:
                with open(views, encoding="utf-8", errors="replace") as handle:
                    kept = [entry for entry in handle.read().splitlines() if entry.split() and entry.split()[0] != str(number)]
            except OSError:
                kept = []
            with open(views + ".part", "w", encoding="utf-8") as handle:
                handle.write("\n".join(sorted(kept + [line])) + "\n")
            os.replace(views + ".part", views)
        return {"views": self.stored_views(name), "view_places": self._present_views(path)}

    def stage_remove(self, name, items, restore=False):
        """Takes things off a stage; with `restore`, puts back what came with the MVR and was removed.
        What was added in Openviz goes for good (Undo brings it back)."""
        path = self._show_path(name)
        named = self._stage_items(items)
        fixtures = [ident for kind, ident in named if kind == "fixture"]
        with self._lock:
            screens = self._screen_settings(path)
            mine = {row["id"] for row in screens if row["added"]}
            objects = [ident for kind, ident in named if kind == "object" or (kind == "screen" and ident not in mine)]
            if objects:
                self._stage_core(name, ["--set-object", ",".join(objects), f"removed={0 if restore else 1}"], [])
            if fixtures:
                self.remove_fixtures(name, fixtures, restore)
            if not restore:
                out = set(named)
                for kind, rows, write in (("piece", self._piece_list(path), self._write_pieces), ("projector", self._projector_list(path), self._write_projectors),
                                          ("focus", self._focus_list(path), self._write_focus), ("screen", screens, self._write_screens)):
                    kept = [row for row in rows if (kind, row["id"]) not in out or (kind == "screen" and not row["added"])]
                    if len(kept) != len(rows):
                        write(path, kept)
        return self.stage(name)

    def stage_copy(self, name, items, by=None, mirror=False):
        """Another of each thing, `by` ([dx, dy, dz]) from the first; with `mirror`, on the other side of
        the stage's centre line (x = 0), looking the mirrored way. Fixtures come unpatched; one whose
        type only the MVR has brings that type into the fixture library. Returns the stage with
        "copied": what was made. The MVR's own scenery cannot be copied."""
        path = self._show_path(name)
        named = self._stage_items(items)
        by = by if by is not None else [0, 0, 0] if mirror else [500, 0, 0]
        if not isinstance(by, list) or len(by) != 3 or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > 1_000_000 for value in by):
            raise Problem("A copy stands within a kilometre of the first.")
        move = {"by": [float(value) for value in by], "turn": 0.0, "about": [0.0, 0.0, 0.0], "axis": [0.0, 0.0, 1.0]}
        copied, imported = [], []
        with self._lock:
            screens = self._screen_settings(path)
            mine = {row["id"]: row for row in screens if row["added"]}
            if any(kind == "object" or (kind == "screen" and ident not in mine) for kind, ident in named):
                raise Problem("Scenery from the MVR cannot be duplicated. Add a set piece of the same size instead.")
            if any(kind == "screen" and mine[ident]["replaces"] for kind, ident in named):
                raise Problem("A screen that stands in for fixtures cannot be duplicated. Duplicate the fixtures instead.")
            fixtures = [ident for kind, ident in named if kind == "fixture"]
            if fixtures:
                files = self._types_for_copies(name, fixtures, imported)
                lines = ["\t".join([ident, files[ident.casefold()], *(f"{value:.3f}" for value in move["by"]), *(["mirror"] if mirror else [])]) for ident in fixtures]
                copied += [{"kind": "fixture", "id": row[1]} for row in self._stage_core(name, ["--copy", self.fixtures_dir], lines) if row[0] == "added" and len(row) == 2]
            for kind, ident in named:
                if kind == "piece":
                    row = next((row for row in self._piece_list(path) if row["id"] == ident), None)
                    if row:
                        twin = {key: value for key, value in row.items() if key not in ("id", "name", "tracker", "follow_height")}
                        if mirror:    # a corner's arms run along its own X and Y: mirrored, along Y and the other way
                            axes = [[-part[0], part[1], part[2]] for part in axes_of(row.get("rx", 0.0), row.get("ry", 0.0), row["turn"])]
                            axes[0] = [-part for part in axes[0]]
                            if row["kind"] == "corner":
                                axes = [axes[1], [-part for part in axes[0]], axes[2]]
                            tip(twin, axes)
                            twin["x"] = -row["x"]
                        twin["x"], twin["y"], twin["z"] = moved([twin["x"], twin["y"], twin["z"]], move)
                        if twin.get("walk"):
                            points = [[-x if mirror else x, y] for x, y in twin["walk"]["points"]]
                            twin["walk"] = dict(twin["walk"], points=[[round(part, 1) for part in moved([*point, 0.0], move)[:2]] for point in points])
                        copied.append({"kind": "piece", "id": self.add_piece(name, row["kind"], twin)["added"]})
                elif kind == "screen":
                    twin = dict(mine[ident], id="added-" + secrets.token_hex(8), name=self._next_name(mine[ident]["name"], [row["name"] for row in screens if row["added"]]))
                    if mirror:
                        twin.update(x=-twin["x"], turn=within(-twin["turn"]))
                        if twin.get("face"):
                            f = twin["face"]
                            twin["face"] = [f[0], -f[1], -f[2], -f[3], f[4], f[5], -f[6], f[7], f[8], -f[9], f[10], f[11]]
                    self._move_screen(twin, move)
                    if sum(1 for row in screens if row["added"]) >= 64:
                        raise Problem("A show can have up to 64 added screens.")
                    screens.append(twin)
                    self._write_screens(path, screens)
                    copied.append({"kind": "screen", "id": twin["id"]})
                elif kind == "projector":
                    rows = self._projector_list(path)
                    row = next((row for row in rows if row["id"] == ident), None)
                    if row:
                        twin = {key: value for key, value in row.items() if key != "id"}
                        if mirror:
                            twin.update(x=-row["x"], turn=within(-row["turn"]), roll=within(-row["roll"]), shift_x=-row["shift_x"])
                        twin["x"], twin["y"], twin["z"] = moved([twin["x"], twin["y"], twin["z"]], move)
                        twin["name"] = self._next_name(row["name"], [other["name"] for other in rows])
                        copied.append({"kind": "projector", "id": self.add_projector(name, twin)["added"]})
        return dict(self.stage(name), copied=copied, imported=imported)

    @staticmethod
    def _next_name(name, taken):
        """"Screen 3" after "Screen 2", or whichever number of that name is free."""
        stem = re.sub(r"\s*\d+$", "", name) or name
        return next(f"{stem} {number}" for number in range(2, 100000) if f"{stem} {number}" not in taken)[:80]

    def _types_for_copies(self, name, uuids, imported):
        """For fixtures to be copied: the file of the fixture library each one's type is read from, by
        its id in lower case. A type only the MVR has is put into the library first."""
        files, wanted = {}, {uuid.casefold() for uuid in uuids}
        with zipfile.ZipFile(self._show_path(name)) as archive:
            entries = {entry.casefold(): entry for entry in archive.namelist()}
            types = {}
            for row in self._stage_core(name, ["--stage", self.fixtures_dir]):
                if row[0] == "type" and len(row) == 12:
                    types[row[1]] = row[2]
                elif row[0] == "fixture" and len(row) == 26 and row[1].casefold() in wanted:
                    shape = types.get(row[13], "").split("|")
                    if len(shape) < 2:
                        raise Problem(f"{row[2]} has no fixture type that could be read, so it cannot be duplicated.")
                    file = shape[1]
                    if shape[0] == "rig":
                        entry = entries.get(file.casefold())
                        file = os.path.basename(file)
                        target = os.path.join(self.fixtures_dir, file)
                        if entry and not os.path.exists(target):
                            os.makedirs(self.fixtures_dir, exist_ok=True)
                            with open(target + ".part", "wb") as handle:
                                handle.write(archive.read(entry))
                            os.replace(target + ".part", target)
                            imported.append(file)
                    files[row[1].casefold()] = file
        if any(uuid.casefold() not in files for uuid in uuids):
            raise Problem("A fixture that was to be duplicated is no longer in the show.")
        return files

    OBJECT_FIELDS = ("x", "y", "z", "rx", "ry", "rz", "scalex", "scaley", "scalez", "reset")

    def stage_object(self, name, ids, changes):
        """Changes the MVR's own scenery: its place (`x`, `y`, `z`), its rotation (`rx`, `ry`, `rz`), how
        many times its models' size it is along its own axes (`scalex`, ...), or `reset`: "place"."""
        named = self._stage_items([{"kind": "object", "id": ident} for ident in ids] if isinstance(ids, list) else None)
        if not isinstance(changes, dict) or not changes or set(changes) - set(self.OBJECT_FIELDS):
            raise Problem("Scenery has a position, a rotation and a size.")
        arguments = []
        for key, value in changes.items():
            if key == "reset":
                if value != "place":
                    raise Problem("Scenery can be reset to where the MVR has it.")
                arguments.append("reset=place")
                continue
            low, high = (-360, 360) if key.startswith("r") else (1e-6, 1e6) if key.startswith("scale") else (-1_000_000, 1_000_000)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise Problem("That is not a position, rotation or size scenery can have.")
            arguments.append(f"{key}={value:.9g}")
        with self._lock:
            self._stage_core(name, ["--set-object", ",".join(ident for _, ident in named), *arguments], [])
        return self.stage(name)
