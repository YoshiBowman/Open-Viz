"""A show as something to hand to a client: one page for any web browser with the rig in 3D, lit in
its looks, and a video of the same by the visualizer.

The page is one file that needs nothing else, no network and no Openviz: the rig's shapes, its looks
as the core works them out of the scenes' DMX (vizcore_inspect --looks), its stored views, pictures
taken in the visualizer, and what is written about it. It is drawn by the code of the Stage editor
(web/stage3d.js) and web/presentation.js, and is a drawing of the show, not the visualizer: beams
are plain cones, without gobos or shadows. The video is rendered by Unreal.

What was chosen for a show's presentation is kept beside it in <show>.present.json:
  {"title", "notes", "looks": [scene ids, or "full"], "pictures": [file names], "seconds", "rate",
   "camera": "rest" at each view for most of a look, or "fly" through them all in one move}
"""

import base64
import json
import math
import os
import re
import subprocess
import tempfile
import time

import oslayer
import show_control
from problem import Problem

DEFAULTS = {"title": "", "notes": "", "looks": None, "pictures": [], "seconds": 6.0, "rate": 30, "camera": "rest"}    # looks None: every scene there is
PICTURE_MOST = 1920      # pixels across, as they go into the page
PICTURE_BYTES = 6_000_000
HERE = os.path.dirname(os.path.abspath(__file__))


def view_of(numbers):
    """A view the visualizer stored (centimetres, Y mirrored; pitch and yaw in degrees) as where the eye is and which way it looks, in metres on the stage."""
    x, y, z, pitch, yaw = numbers[:5]
    p, a = math.radians(pitch), math.radians(yaw)
    return {"eye": [round(x / 100, 3), round(-y / 100, 3), round(z / 100, 3)],
            "way": [round(math.cos(p) * math.cos(a), 5), round(-math.cos(p) * math.sin(a), 5), round(math.sin(p), 5)]}


class Presentation:
    """The part of the launcher behind the Paperwork tab's Client Presentation."""

    @staticmethod
    def _present_path(mvr_path):
        return mvr_path[:-4] + ".present.json"

    def _present_file(self, mvr_path):
        """What was chosen for a show's presentation, what cannot be used left out."""
        try:
            with open(self._present_path(mvr_path), encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            kept = {}
        out = dict(DEFAULTS, pictures=[])
        for key, value in kept.items() if isinstance(kept, dict) else ():
            try:
                out.update(self._checked_present({key: value}))
            except Problem:
                continue
        return out

    @staticmethod
    def _checked_present(changes):
        out = {}
        for key, value in changes.items():
            if key in ("title", "notes"):
                if not isinstance(value, str) or len(value) > (200 if key == "title" else 6000) or any(ord(c) < 32 and c not in "\n\t" for c in value):
                    raise Problem("That text cannot be used in a presentation.")
                out[key] = value.strip()
            elif key == "looks":
                if value is not None and (not isinstance(value, list) or len(value) > 100 or any(not isinstance(one, str) or not re.fullmatch(r"full|scene-\d{1,6}", one) for one in value)):
                    raise Problem("The looks are scenes of this show, or the full rig.")
                out[key] = value
            elif key == "pictures":
                if not isinstance(value, list) or len(value) > 60 or any(not isinstance(one, str) or not one or os.path.basename(one) != one for one in value):
                    raise Problem("The pictures are ones taken of this show.")
                out[key] = value
            elif key == "seconds":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 2 <= value <= 120:
                    raise Problem("Each look is shown for 2 to 120 seconds.")
                out[key] = float(value)
            elif key == "camera":
                if value not in ("rest", "fly"):
                    raise Problem("The camera rests at each view, or flies through them.")
                out[key] = value
            elif key == "rate":
                if isinstance(value, bool) or value not in (24, 25, 30, 50, 60):
                    raise Problem("The frame rate must be 24, 25, 30, 50 or 60 fps.")
                out[key] = value
            else:
                raise Problem("Unknown presentation setting.")
        return out

    def _show_pictures(self, name):
        """The pictures taken of a show in the visualizer, newest first."""
        stem = name[:-4]
        try:
            files = [entry for entry in os.listdir(self.pictures_dir) if entry.lower().endswith((".png", ".jpg", ".jpeg")) and entry.startswith(stem + " ")
                     and re.match(r"(?:360 )?\d{4}-\d{2}-\d{2} \d{6}", entry[len(stem) + 1:])]
        except OSError:
            return []
        return sorted(files, key=lambda entry: os.path.getmtime(os.path.join(self.pictures_dir, entry)), reverse=True)

    def _present_views(self, path):
        """A show's stored views, by number: where each looks from."""
        out = []
        try:
            with open(path[:-4] + ".views.txt", encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    parts = line.split()
                    if len(parts) >= 6 and parts[0].isdigit() and 1 <= int(parts[0]) <= 9:
                        try:
                            numbers = [float(part) for part in parts[1:7]]
                        except ValueError:
                            continue
                        if all(math.isfinite(number) for number in numbers):
                            out.append(dict(view_of(numbers), name=f"View {parts[0]}", number=int(parts[0])))
        except OSError:
            pass
        return sorted({view["number"]: view for view in out}.values(), key=lambda view: view["number"])

    def presentation(self, name):
        """What a show's presentation is made of, and what there is to choose from."""
        path = self._show_path(name)
        scenes = [{"id": scene["id"], "name": scene["name"], "trouble": scene["trouble"]} for scene in self.cues(name)["scenes"]]
        kept = self._present_file(path)
        there = {scene["id"] for scene in scenes if not scene["trouble"]} | {"full"}
        pictures = self._show_pictures(name)
        looks = [one for one in kept["looks"] if one in there] if kept["looks"] is not None else [scene["id"] for scene in scenes if not scene["trouble"]]
        return dict(kept, name=name, looks=looks or ["full"], pictures=[one for one in kept["pictures"] if one in pictures], scenes=scenes, taken=pictures,
                    views=[view["number"] for view in self._present_views(path)])

    def set_presentation(self, name, changes):
        path = self._show_path(name)
        if not isinstance(changes, dict) or not changes:
            raise Problem("Nothing to change was specified.")
        checked = self._checked_present(changes)
        with self._lock:
            kept = {key: value for key, value in dict(self._present_file(path), **checked).items() if value != DEFAULTS[key]}
            target = self._present_path(path)
            if kept:
                with open(target + ".part", "w", encoding="utf-8") as handle:
                    json.dump(kept, handle, indent=1)
                os.replace(target + ".part", target)
            elif os.path.exists(target):
                os.remove(target)
        return self.presentation(name)

    # ------------------------------------------------------------------------- the page

    def _present_levels(self, name, looks):
        """[(name, {universe: levels})] for the looks chosen."""
        path = self._show_path(name)
        kept, store = self._cue_file(path), show_control.read_store(self._levels_path(path))
        scenes = {scene["id"]: scene for scene in kept["scenes"]}
        out = []
        for one in looks:
            if one == "full":
                try:
                    out.append(("Full Rig", self._look(path, {"kind": "full"})[0]))
                except Problem:
                    continue    # nothing of it has an address: shown plainly instead
            elif one in scenes:
                levels = show_control.unpack_levels(store.get(scenes[one]["levels"], {}))
                if levels:
                    out.append((scenes[one]["name"], levels))
        return out

    def _looks(self, name, looks):
        """The core's answer to what the rig does in each look: (shapes, {uuid: shape keys}, [look])."""
        path = self._show_path(name)
        lines = []
        for _, levels in looks:
            lines.append("look")
            lines += [f"{universe} {bytes(data).hex()}" for universe, data in sorted(levels.items())]
        done = subprocess.run([self.inspector, "--looks", path, self.fixtures_dir], input="".join(line + "\n" for line in lines or [""]), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=300)
        shapes, kinds, fixtures, out = {}, {}, {}, []
        for row in (line.split("\t") for line in done.stdout.splitlines()):
            if row[0] == "error":
                raise Problem(f"The show could not be read: {row[1]}.")
            if row[0] == "shape" and len(row) == 12:
                shapes[row[1]] = {"low": [float(n) for n in row[2:5]], "size": [float(n) for n in row[5:8]], "wide": int(row[8]), "points": row[9], "colours": row[10], "triangles": row[11]}
            elif row[0] == "moving":
                kinds[row[1]] = row[2:]
            elif row[0] == "fixture" and len(row) == 3:
                fixtures[row[1]] = kinds[row[2]]
            elif row[0] == "look":
                out.append({"poses": {}, "glow": {}, "lamps": []})
            elif out and row[0] == "pose" and len(row) == 15:
                out[-1]["poses"].setdefault(row[1], []).append([float(n) for n in row[3:15]])
            elif out and row[0] == "glow" and len(row) == 5:
                out[-1]["glow"][row[1]] = [float(n) for n in row[2:5]]
            elif out and row[0] == "light" and len(row) == 19:
                n = [float(part) for part in row[2:19]]
                out[-1]["lamps"].append({"of": row[1], "at": n[0:3], "way": n[3:6], "radius": n[6], "beam": n[7], "field": n[8], "candela": n[9], "colour": n[10:13], "far": n[13]})
        if done.returncode != 0:
            raise Problem("The show's looks could not be worked out.")
        return shapes, fixtures, out

    def stage_light(self, name, which):
        """The rig lit, for the Stage editor: "full", one of the show's scenes, or "live", what the console
        sends now. {"shapes", "fixtures": {uuid: shape keys}, "poses", "glow", "lamps"}."""
        path = self._show_path(name)
        if isinstance(which, dict):
            looks = [("", which)]
        elif which in ("live", "full", "dark"):
            looks = [("", self._look(path, {"kind": which})[0])]
        elif isinstance(which, str) and re.fullmatch(r"scene-\d{1,6}", which):
            looks = self._present_levels(name, [which])
        else:
            looks = []
        if not looks:
            raise Problem("That scene is no longer in this show, or its levels are missing.")
        shapes, fixtures, worked = self._looks(name, looks)
        return dict(worked[0], shapes=shapes, fixtures=fixtures)

    WISHES = {"dimmer": (0, 1), "zoom": (0, 180), "pan": (-1000, 1000), "tilt": (-1000, 1000), "gobo": (1, 64), "goboturn": (-360, 360), "prism": (0, 8), "frost": (0, 1), "iris": (0, 1)}

    def stage_program(self, name, levels=None, asked=None, start=None, bare=False):
        """Builds a look without a console, step by step: `levels` ({universe: hexadecimal}) is the look so
        far, or `start` one to begin with ("dark", "full", "live" or a scene); `asked` a list of {"ids",
        "clear"} or {"ids", "wish": {"dimmer", "color" [r, g, b], "zoom", "aim" [x, y, z] in millimetres,
        "pan", "tilt", "gobo", "frost", "iris"}}. Returns {"levels", "cannot": {what: how many fixtures}, "light"}
        (stage_light's answer; `bare`: without the shapes, for a page that has them)."""
        path = self._show_path(name)
        if start is not None:
            now = self._look(path, {"kind": start})[0] if start in ("dark", "full", "live") else next(iter(self._present_levels(name, [start] if isinstance(start, str) else [])), (None, None))[1]
            if not now:
                raise Problem("That scene is no longer in this show, or its levels are missing.")
        else:
            now = self.levels_from(levels)
        lines, cannot = [f"{universe} {bytes(data).hex()}" for universe, data in sorted(now.items())], {}
        for one in asked if isinstance(asked, list) else []:
            ids, wish = one.get("ids") if isinstance(one, dict) else None, one.get("wish", {}) if isinstance(one, dict) else None
            if not isinstance(ids, list) or not ids or len(ids) > 5000 or any(not isinstance(ident, str) or not re.fullmatch(r"[0-9A-Fa-f-]{1,64}", ident) for ident in ids) or not isinstance(wish, dict):
                raise Problem("Select the fixtures to light.")
            words = []
            for key, value in wish.items():
                triple = key in ("color", "aim")
                numbers = value if triple and isinstance(value, list) and len(value) == 3 else [value] if key in self.WISHES else [None]
                low, high = self.WISHES.get(key, (0, 1) if key == "color" else (-1_000_000, 1_000_000))
                if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not low <= n <= high for n in numbers):
                    raise Problem("That is not something a fixture can be asked for.")
                words.append(f"{key}={','.join(f'{n:.6g}' for n in numbers)}")
            lines += ["\t".join(["clear" if one.get("clear") else "set", ident, *words]) for ident in ids]
        out = {}
        for row in self._stage_core(name, ["--program", self.fixtures_dir], lines):
            if row[0] == "levels" and len(row) == 3:
                out[int(row[1])] = bytes.fromhex(row[2])
            elif row[0] == "cannot" and len(row) == 3:
                for what in row[2].split(","):
                    cannot[what] = cannot.get(what, 0) + 1
        light = self.stage_light(name, out)
        return {"levels": {str(universe): data.hex() for universe, data in out.items()}, "cannot": cannot, "light": dict(light, shapes={}) if bare else light}

    @staticmethod
    def levels_from(levels):
        """{universe: bytes} from {universe: hexadecimal}, as a page sends a look; a Problem if it is none."""
        out = {}
        if not isinstance(levels, dict) or len(levels) > 2000:
            raise Problem("That is not a look.")
        for key, text in levels.items():
            if not re.fullmatch(r"\d{1,5}", str(key)) or not 1 <= int(key) <= 32767 or not isinstance(text, str) or len(text) > 1024 or not re.fullmatch(r"(?:[0-9a-fA-F]{2})*", text):
                raise Problem("That is not a look.")
            out[int(key)] = bytes.fromhex(text)
        return out

    def _present_picture(self, path, folder):
        """A picture as it goes into the page: a JPEG no larger than need be, or the file itself where it is small. None if neither."""
        source = path
        if os.path.getsize(path) > 700_000 or not path.lower().endswith((".jpg", ".jpeg")):
            small = os.path.join(folder, "small.jpg")
            command = oslayer.picture_converter(path, small, PICTURE_MOST)
            if command:
                try:
                    if subprocess.run(command, capture_output=True, timeout=120).returncode == 0 and os.path.isfile(small):
                        source = small
                except (OSError, subprocess.TimeoutExpired):
                    pass
        if os.path.getsize(source) > PICTURE_BYTES:
            return None
        with open(source, "rb") as handle:
            data = handle.read()
        return f"data:image/{'jpeg' if source.lower().endswith(('.jpg', '.jpeg')) else 'png'};base64,{base64.b64encode(data).decode('ascii')}"

    def export_presentation(self, name):
        """Writes a show's presentation as one page for a web browser, among the exports."""
        path = self._show_path(name)
        chosen = self.presentation(name)
        stage = self.stage(name)
        looks = self._present_levels(name, chosen["looks"])
        shapes, cut, worked = self._looks(name, looks)
        items, wanted, rows = [], set(), {}

        def metres(at):
            return [round(number, 5) for number in at[0:9]] + [round(number / 1000, 4) for number in at[9:12]]

        for item in stage["items"]:
            if item.get("hidden") or item["kind"] in ("focus", "projector"):
                continue
            entry = {"kind": item["kind"], "name": item["name"], "at": metres(item["at"])}
            if item["kind"] == "fixture":
                keys = cut.get(item["id"])
                entry.update(id=item["id"], number=item["number"], type=item["type"].rsplit(".", 1)[0].replace("@", " ") if "@" not in item["type"] else " ".join(item["type"].rsplit(".gdtf", 1)[0].split("@")[:2]),
                             parts=[{"shape": key} for key in keys] if keys else [])
                rows[entry["type"]] = rows.get(entry["type"], 0) + 1
            elif item["kind"] == "screen" and item["added"]:
                screen = item["screen"]
                entry.update(size=[screen["width"] / 1000, screen["height"] / 1000], source=screen["source"], curve=screen["curve"])
                if screen["source"] == "picture" and screen["value"] and os.path.isfile(screen["value"]) and screen["value"].lower().endswith((".png", ".jpg", ".jpeg")):
                    entry["picture"] = screen["value"]
                    entry["part"] = screen["part"]
            else:
                entry["parts"] = [{"shape": part["shape"], **({"at": metres(part["at"])} if "at" in part else {})} for part in item.get("parts", [])]
                wanted.update(part["shape"] for part in entry["parts"])
            items.append(entry)
        shapes.update(self.stage_shapes(name, sorted(wanted))["shapes"] if wanted else {})
        # The shapes by number, so that the file does not say a long name for every section of truss.
        numbers = {key: index for index, key in enumerate(shapes)}
        for entry in items:
            for part in entry.get("parts", []):
                part["shape"] = numbers.get(part["shape"], -1)
        pictures, inside = [], {}
        with tempfile.TemporaryDirectory() as folder:
            for file in chosen["pictures"]:
                data = self._present_picture(os.path.join(self.pictures_dir, file), folder)
                if data:
                    pictures.append({"name": re.sub(r"\s*\d{6}$", "", file.rsplit(".", 1)[0][len(name) - 4:]).strip(), "round": file[len(name) - 3:].startswith("360 "), "data": data})
            for entry in items:
                if "picture" in entry:
                    source = entry.pop("picture")
                    if source not in inside:
                        inside[source] = self._present_picture(source, folder)
                    if inside[source]:
                        entry["picture"] = inside[source]
        there = {entry["id"] for entry in items if entry["kind"] == "fixture"}
        for look in worked:    # what is hidden lights nothing either
            look["lamps"] = [lamp for lamp in look["lamps"] if lamp["of"] in there]
            look["poses"], look["glow"] = ({uuid: value for uuid, value in look[key].items() if uuid in there} for key in ("poses", "glow"))
        page = {"title": chosen["title"] or name[:-4], "notes": chosen["notes"], "made": time.strftime("%Y-%m-%d"), "items": items, "shapes": list(shapes.values()),
                "looks": [dict(look, name=title) for (title, _), look in zip(looks, worked)], "views": self._present_views(path), "pictures": pictures,
                "types": sorted(rows.items(), key=lambda row: (-row[1], row[0])), "seconds": chosen["seconds"]}

        def text(file):
            with open(os.path.join(HERE, "web", file), encoding="utf-8") as handle:
                return handle.read()
        html = text("presentation.html")
        # Nothing in the data can end its own script element: "<" is written as JSON's escape for it.
        data = json.dumps(page, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        for mark, content in (("/*STYLE*/", text("presentation.css")), ("/*DRAWING*/", text("stage3d.js")), ("/*PAGE*/", text("presentation.js")), ("{\"data\":0}", data)):
            head, tail = html.split(mark, 1)
            html = head + content + tail
        os.makedirs(self.exports_dir, exist_ok=True)
        out = os.path.join(self.exports_dir, f"{name[:-4]} presentation {time.strftime('%Y-%m-%d %H%M%S')}.html")
        with open(out + ".part", "w", encoding="utf-8") as handle:
            handle.write(html)
        os.replace(out + ".part", out)
        return {"file": os.path.basename(out), "size": os.path.getsize(out), "looks": len(page["looks"]), "views": len(page["views"]), "pictures": len(pictures)}

    # ------------------------------------------------------------------------ the video

    def present_plan(self, name):
        """A presentation's video before it is made: its looks one after another, each in over a second
        and a half, and the camera going from stored view to stored view, holding each for most of a look, or
        flying through them all from the first moment to the last."""
        chosen = self.presentation(name)
        looks = self._present_levels(name, chosen["looks"])
        if not looks:
            raise Problem("There is nothing to show yet: no fixture of this show has a type and an address.")
        seconds, views = chosen["seconds"], chosen["views"]
        count = max(len(looks), len(views) if len(looks) > 1 or len(views) < 2 else len(views))
        turns = [(looks[n % len(looks)], views[n % len(views)] if views else 0) for n in range(count)]
        keys = [f"{turns[0][1]}"]
        glide = min(3.0, seconds * 0.4)
        stops = [view for n, (_, view) in enumerate(turns) if n == 0 or view != turns[n - 1][1]]
        if chosen["camera"] == "fly" and len(stops) > 1:
            keys += [f"{view}@{seconds * count * n / (len(stops) - 1):g}" for n, view in enumerate(stops) if n]
        for n in range(1, count if chosen["camera"] != "fly" else 1):
            if turns[n][1] != turns[n - 1][1]:
                keys += [f"{turns[n - 1][1]}@{seconds * n - glide / 2:g}", f"{turns[n][1]}@{seconds * n + glide / 2:g}"]
        return {"looks": [look for look, _ in turns], "path": " ".join(keys) if len(keys) > 1 or turns[0][1] else "", "view": turns[0][1], "seconds": seconds, "length": seconds * count, "rate": chosen["rate"]}

    def render_presentation(self, name):
        """Renders a presentation's video: its looks as a recording, played frame by frame by the visualizer."""
        plan = self.present_plan(name)
        rig = self._rig_slots(self._show_path(name))
        scenes = {f"look-{n}": levels for n, (_, levels) in enumerate(plan["looks"])}
        cues = [{"id": f"cue-{n + 1}", "number": float(n + 1), "name": title, "scene": f"look-{n}", "fade": 0.0 if n == 0 else min(1.5, plan["seconds"] / 3), "follow": plan["seconds"]}
                for n, (title, _) in enumerate(plan["looks"])]
        made = self._as_recording(f"{name[:-4]} presentation", lambda target: show_control.export(rig, cues, scenes, target, 0.0))
        return self.render(name, made["name"], plan["rate"], plan["view"], plan["path"])
