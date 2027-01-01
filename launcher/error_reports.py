"""What Unreal says went wrong, kept on this computer (owner, 2026-12-31: "keep them off and keep them in a logs area").

Left to itself Unreal sends Epic a report of every error it notices, without asking, and its log goes with it: the
names of shows and folders, and numbers that stand for this computer and the Epic account. Openviz starts it with that
switched off (oslayer.NO_REPORTS) and keeps the report here instead: a folder for each time the visualizer or the
editor ran and something went wrong, library/logs/reports/<when> <show>/, with the log, about.json (what went wrong,
in short) and, after a crash, what macOS and Unreal wrote about it. The newest KEPT are kept.
Standard library only; nothing here knows of the network.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time

KEPT = 30
MODULES = ("LvShow", "LvFixtures", "LvBenchmark", "VizCore", "LvShowEditor")


def errors_in(path):
    """What an Unreal log says went wrong, as a list of {"kind", "message", "where", "count"}: "error" for what Unreal
    noticed and went on from (an ensure), "crash" for what ended it. `where` is the calls in Openviz's own code."""
    found, now, stack = [], None, False
    try:
        handle = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return []
    with handle:
        for line in handle:
            text = re.sub(r"^\[[^\]]*\]\[[^\]]*\]", "", line.rstrip()).strip()
            said = re.sub(r"^\w+: (?:(?:Error|Fatal|Warning): ?)?", "", text).strip()
            banner = re.match(r"=== (Handled ensure|Critical error)", said)
            if banner:
                now = {"kind": "error" if banner.group(1) == "Handled ensure" else "crash", "said": [], "where": []}
                found.append(now)
                stack = False
            elif now is not None and "[Callstack]" in said:
                stack = True
                frame = re.sub(r"^0x[0-9a-fA-F]+\s+", "", said.split("[Callstack]", 1)[1].strip())
                if any(module in frame for module in MODULES) and len(now["where"]) < 4:
                    now["where"].append(re.sub(r"\s*\[UnknownFile\]\)?$", "", frame))
            elif now is not None and said and said != "Stack:" and not stack:
                if len(now["said"]) < 6:
                    now["said"].append(said)
            elif now is not None and stack and said:
                now = None    # the rest of the log goes on
    out = []
    for one in found:
        # "Ensure condition failed: false [File:...]" says little where the next line says what it was about.
        lines = one["said"]
        told = lines[1] if len(lines) > 1 and lines[0].startswith("Ensure condition failed") else lines[0] if lines else "Unreal did not say what went wrong."
        message = re.sub(r"\s+", " ", told)[:400]
        same = next((entry for entry in out if entry["message"] == message and entry["kind"] == one["kind"]), None)
        if same:
            same["count"] += 1
        else:
            out.append({"kind": one["kind"], "message": message, "where": one["where"], "count": 1})
    return out


def keep(folder, about, log, files=()):
    """Keeps a report: `about` ("show", "errors" and whatever else is known), the log, and (path, name) of other files.
    Returns its id, the folder's name."""
    when = about.get("when") or time.time()
    show = re.sub(r"[^\w .()&+-]", "_", os.path.splitext(about.get("show") or "")[0]).strip(" .")[:80]
    ident = (time.strftime("%Y-%m-%d %H.%M.%S", time.localtime(when)) + (f" {show}" if show else "")).strip()
    given, n = ident, 2
    while os.path.exists(os.path.join(folder, ident)):    # two runs of one show within a second
        ident, n = f"{given} {n}", n + 1
    place = os.path.join(folder, ident)
    os.makedirs(place)
    if os.path.isfile(log):
        shutil.copyfile(log, os.path.join(place, "visualizer.log"))
    add(folder, ident, files)
    with open(os.path.join(place, "about.json.part"), "w", encoding="utf-8") as handle:
        json.dump(dict(about, when=int(when)), handle, indent=1, ensure_ascii=False)
    os.replace(os.path.join(place, "about.json.part"), os.path.join(place, "about.json"))
    for old in listed(folder)[KEPT:]:
        remove(folder, old["id"])
    return ident


def add(folder, ident, files):
    """Puts more files into a report: macOS takes some seconds to write its own."""
    for path, name in files:
        target = os.path.join(folder, ident, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        try:
            shutil.copyfile(path, target)
        except OSError:
            pass    # a file that has gone meanwhile leaves the others


def place_of(folder, ident):
    """The folder of a report, or None: only what is one of the reports here."""
    if not isinstance(ident, str) or not ident or os.path.basename(ident) != ident or ident.startswith("."):
        return None
    place = os.path.join(folder, ident)
    return place if os.path.isfile(os.path.join(place, "about.json")) else None


def listed(folder):
    """Every report, the newest first."""
    rows = []
    for ident in os.listdir(folder) if os.path.isdir(folder) else []:
        place = place_of(folder, ident)
        if not place:
            continue
        try:
            with open(os.path.join(place, "about.json"), encoding="utf-8") as handle:
                about = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(about, dict) and isinstance(about.get("errors"), list):
            rows.append({"id": ident, "when": about.get("when", 0), "show": about.get("show", ""), "editor": bool(about.get("editor")), "engine": about.get("engine", ""),
                         "errors": about["errors"], "log_at": about.get("log_at", 0)})
    return sorted(rows, key=lambda row: (-row["when"], row["id"]))


def remove(folder, ident):
    """Deletes a report for good. True if there was one."""
    place = place_of(folder, ident)
    if place:
        shutil.rmtree(place, ignore_errors=True)
    return bool(place)
