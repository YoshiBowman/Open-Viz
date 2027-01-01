"""What a computer needs before Openviz can show a rig, looked at one thing at a time, and what can
be done about each (owner, 2026-10-22: "make sure the dependencies are laid out and either
downloaded automatically or it has a list in system that checks off once everything is done").

`items(system, kind, repo, engine, facts)` gives the list in the order things have to be done.
Each item is a dict:
  key        a short name
  name       what it is, in Title Case
  why        what Openviz needs it for, a plain sentence
  ok         whether it is there
  optional   whether Openviz works without it
  detail     what was found, or what to do next
  action     None, or {"label", "kind"}: "install" starts an installer here, "open" opens a page or
             an app, "admin" asks for an administrator's password in the system's own window,
             "build" builds; `act` does it
  after      the keys that have to be done before its action makes sense
`act(system, kind, key, repo, engine)` starts what an item's action does, without waiting for it.

A step is done when the thing works, not when it is there (owner, 2027-01-01, after a laptop whose Metal
compiler was only Xcode's stand-in for one: "make sure all the checks are foolproof"): compilers
compile something, programs run, folders hold what they must, and what cannot be told is not ticked.

Nothing here accepts a licence or terms for anyone: Xcode's own window asks for that, and on
Windows winget asks in a console window of its own. Every question to the computer goes through
a `System` (tests give a stand-in), so no test looks at or changes the real one.
Standard library only.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys

from oslayer import ENGINE_VERSIONS, ENGINES, without_pythons_sdk

XCODE_STORE = "macappstore://apps.apple.com/app/id497799835"
EPIC_DOWNLOAD = "https://store.epicgames.com/download"
VISUAL_STUDIO_DOWNLOAD = "https://visualstudio.microsoft.com/downloads/"
GIT_LFS = "https://git-lfs.com"
RELEASES = "https://github.com/YoshiBowman/Open-Viz/releases"


class System:
    """The computer, as the checks see it: what programs say, and which files are there."""

    def run(self, command, timeout=30):
        """(exit code, what it printed); (None, why) if it did not answer in time."""
        try:
            done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout,
                                  stdin=subprocess.DEVNULL, env=without_pythons_sdk(os.environ))
        except subprocess.TimeoutExpired as error:
            return None, str(error)
        except OSError as error:
            return 127, str(error)    # not there, or no program: that is an answer
        return done.returncode, (done.stdout + done.stderr).strip()

    def exists(self, path):
        return os.path.exists(path)

    def glob(self, pattern):
        return sorted(glob.glob(pattern))

    def which(self, name):
        return shutil.which(name)

    def read(self, path):
        """A text file's contents, or "" if it cannot be read."""
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                return handle.read()
        except OSError:
            return ""

    def head(self, path, count=64):
        """The first bytes of a file, or None if it cannot be read."""
        try:
            with open(path, "rb") as handle:
                return handle.read(count)
        except OSError:
            return None

    def start(self, command):
        """Starts something and does not wait for it."""
        return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=sys.platform != "win32")


def kind_of(platform=None):
    platform = platform or sys.platform
    return "mac" if platform == "darwin" else "windows" if platform == "win32" else "other"


def _item(key, name, why, ok, detail="", action=None, after=(), optional=False, unsure=False):
    """`unsure`: it could not be asked (a program that did not answer in time). It is not ticked, and nothing is refused for it."""
    return {"key": key, "name": name, "why": why, "ok": bool(ok), "optional": optional, "detail": detail, "unsure": bool(unsure and not ok),
            "action": None if ok or not action else {"label": action[0], "kind": action[1]}, "after": list(after)}


def _proved(system, what, seen, command):
    """Has something do its job for real: (exit code, what it said). That takes a second where asking takes a hundredth, so
    what has worked is not tried again for as long as `seen`, what the quick questions say about it, stays the same."""
    kept = system.__dict__.setdefault("proved", {})
    if kept.get(what) == seen:
        return 0, ""
    code, said = system.run(command)
    if code == 0:
        kept[what] = seen
    else:
        kept.pop(what, None)
    return code, said


def forget(system):
    """Everything is tried anew the next time ("Check Again")."""
    system.__dict__.pop("proved", None)


def _said(code, said):
    """What a program that did not work said, as the end of a sentence."""
    lines = [line.strip() for line in (said or "").splitlines() if line.strip()]
    lines = [line for line in lines if "error" in line.lower()] or lines    # compilers begin with where they were
    if code is None and "timed out" in (said or ""):
        return "it did not answer."
    return (lines[0][:240].rstrip(".") + ".") if lines else "it ended without a word."


# ----------------------------------------------------------------------------------------- Mac

# Something for a compiler to do, from nothing: no file is written, and it only works with a toolchain and an SDK in place.
CXX_TRIAL = ["xcrun", "clang++", "-std=c++17", "-x", "c++", "-include", "vector", "-fsyntax-only", "/dev/null"]
METAL_TRIAL = ["xcrun", "-sdk", "macosx", "metal", "-x", "metal", "-include", "metal_stdlib", "-c", "/dev/null", "-o", "/dev/null"]


def xcodes(system, selected=""):
    """The Xcodes of this Mac, the one to be used first: the one that is selected, wherever it is, then Xcode.app, then the highest version."""
    found = [path for path in system.glob("/Applications/Xcode*.app") if system.exists(os.path.join(path, "Contents", "Developer"))]
    found.sort(key=lambda path: (path == "/Applications/Xcode.app", _numbers(os.path.basename(path))), reverse=True)
    chosen = selected.split(".app/Contents/Developer")[0] + ".app" if ".app/Contents/Developer" in selected else ""
    if chosen and system.exists(os.path.join(chosen, "Contents", "Developer")):
        found = [chosen] + [path for path in found if path != chosen]
    return found


def _unopened(said):
    """Whether a tool of Xcode's refuses because nobody has agreed to the licence or opened Xcode yet."""
    words = (said or "").lower()
    return any(word in words for word in ("license", "licence", "first launch", "runfirstlaunch"))


def chosen_xcode(system, engine, selected=None):
    """The Xcode that builds use or should: {"app", "version", "fits", "why", "unsure"}, or None if there is none. Each is
    asked for its version, which one that is still being copied, or is too new for this macOS, cannot say."""
    if selected is None:
        code, selected = system.run(["xcode-select", "-p"])
        selected = selected if code == 0 else ""
    accepted = xcode_range(system, engine)
    judged = []
    for app in xcodes(system, selected):
        code, said = system.run([os.path.join(app, "Contents", "Developer", "usr", "bin", "xcodebuild"), "-version"])
        version = next((line.strip() for line in said.splitlines() if re.match(r"Xcode \d", line.strip())), "") if code == 0 else ""
        runs = bool(version) or _unopened(said)    # not opened yet: a step of its own, further down
        fits = runs and (not version or not accepted or accepted[0] <= _numbers(version) <= accepted[1])
        judged.append({"app": app, "version": version, "fits": fits, "why": "" if runs else _said(code, said), "unsure": code is None})
        if fits:
            return judged[-1]
    return judged[0] if judged else None


def _macos(system, app):
    """What to say of an app that needs a newer macOS than this Mac has, or ""."""
    code, needs = system.run(["plutil", "-extract", "LSMinimumSystemVersion", "raw", os.path.join(app, "Contents", "Info.plist")])
    there, has = system.run(["sw_vers", "-productVersion"])
    if code == 0 and there == 0 and re.match(r"\d+(\.\d+)*$", needs) and re.match(r"\d+(\.\d+)*$", has) and _numbers(has) < _numbers(needs):
        return f"needs macOS {_written(_numbers(needs))} or newer, and this Mac has {has}"
    return ""


def _mac(system, repo, engine, facts):
    out = []
    code, selected = system.run(["xcode-select", "-p"])
    selected = selected if code == 0 else ""
    there = bool(selected) and system.exists(selected)    # the choice outlives the tools it was for
    said = ""
    if there:
        code, said = system.run(["xcrun", "clang", "--version"])
        if code == 0:
            code, said = _proved(system, "c++", (selected, said), CXX_TRIAL)
    tools = there and (code == 0 or _unopened(said))
    out.append(_item("tools", "Apple Command Line Tools", "Openviz runs on the Python they bring and builds its core with their compiler.", tools,
                     selected if tools else f"The ones in {selected} do not work: {_said(code, said)} Install them again, or look in Software Update." if there
                     else f"The ones selected, in {selected}, are gone. Apple's installer puts them in again." if selected
                     else "Apple's installer asks before it downloads them (a few minutes).", ("Install", "install"), unsure=there and code is None))

    xcode = chosen_xcode(system, engine, selected)
    accepted = xcode_range(system, engine)
    if not xcode:
        detail = "From the App Store, with your Apple ID; it is large, so give it a while."
    elif xcode["why"]:
        detail = (f"The one in {xcode['app']} does not work: {xcode['why']} If it is still being copied or updated, this step is done once it has finished; "
                  "otherwise install it again.")
    elif not xcode["fits"]:
        detail = (f"This is {xcode['version']}, and Unreal Engine {engine_version(system, engine) or ENGINES} accepts Xcode {_written(accepted[0])} to {_written(accepted[1])}: "
                  "older versions are on developer.apple.com/download/all.")
    else:
        detail = f"{xcode['version'] or 'Xcode'} in {xcode['app']}"
    out.append(_item("xcode", "Xcode", "Unreal Engine builds the visualizer and its shaders with it.", xcode and xcode["fits"], detail, ("Get Xcode", "open"),
                     unsure=xcode and xcode["unsure"]))

    in_xcode = there and bool(xcode) and selected.startswith(os.path.join(xcode["app"], "Contents", "Developer"))
    out.append(_item("selected", "Xcode Selected", "Builds use whichever developer tools are selected, and the Command Line Tools alone cannot build Unreal projects.",
                     in_xcode, selected if in_xcode else f"Selected now: {selected or 'none'}. Selecting Xcode asks for an administrator's password.",
                     ("Select Xcode", "admin"), after=["xcode"]))

    ready, unsure = False, False
    detail = "Open Xcode, agree to its licence and let it install its components, then close it."
    if in_xcode:
        licence, _ = system.run(["xcodebuild", "-license", "check"])
        launched, _ = system.run(["xcodebuild", "-checkFirstLaunchStatus"])
        ready, unsure = licence == 0 and launched == 0, licence is None or launched is None
        needs = "" if ready else _macos(system, xcode["app"])
        if needs:
            detail = f"This Xcode {needs}, so it does not open. Update macOS, or install an older Xcode from developer.apple.com/download/all."
    out.append(_item("first_launch", "Xcode Set Up", "Xcode has to be opened once: it asks you to agree to its licence and installs what builds need.",
                     ready, "Done." if ready else detail, ("Open Xcode", "open"), after=["selected"], unsure=unsure))

    metal, unsure = False, False
    detail = "A download of a few hundred megabytes, which Xcode fetches from Apple."
    if in_xcode:
        # Run, not only looked for: Xcode 26 and later bring a stand-in of that name, which is found and only says that the toolchain is missing.
        code, said = system.run(["xcrun", "-sdk", "macosx", "metal", "--version"])
        if code == 0:
            code, said = _proved(system, "metal", (selected, said), METAL_TRIAL)
        metal, unsure = code == 0, code is None
        if not metal and "missing metal toolchain" not in said.lower() and not _unopened(said):
            detail = f"It does not work: {_said(code, said)} Downloading it again usually puts it right."
    out.append(_item("metal", "Metal Toolchain", "The visualizer's shaders are compiled with it; newer versions of Xcode download it separately.",
                     metal, "Installed." if metal else detail, ("Download", "install"), after=["first_launch"], unsure=unsure))
    return out


def _numbers(text):
    parts = [int(part) for part in re.findall(r"\d+", text or "")][:3]
    return tuple(parts + [0] * (3 - len(parts)))


def _written(numbers):
    return ".".join(str(part) for part in (numbers[:2] if numbers[2] == 0 else numbers))


def engine_version(system, engine):
    """"5.9" for the folder of an Unreal Engine 5.9, as it says in Engine/Build/Build.version, or "" if it does not say."""
    try:
        said = json.loads(system.read(os.path.join(engine, "Engine", "Build", "Build.version")))
        return f"{int(said['MajorVersion'])}.{int(said['MinorVersion'])}"
    except (ValueError, KeyError, TypeError):
        return ""


def xcode_range(system, engine):
    """The Xcode versions the engine accepts, as it says in Engine/Config/Apple/Apple_SDK.json: (lowest, highest), or None."""
    text = system.read(os.path.join(engine or "", "Engine", "Config", "Apple", "Apple_SDK.json")) if engine else ""
    try:
        said = json.loads(text) if text else {}
    except ValueError:
        return None
    if not isinstance(said, dict) or not said.get("MinVersion") or not said.get("MaxVersion"):
        return None
    return _numbers(said["MinVersion"]), _numbers(said["MaxVersion"])


# ------------------------------------------------------------------------------------- Windows

def _windows(system, repo, engine, facts):
    out = []
    out.append(_item("python", "Python 3.9 or Newer", "Openviz itself runs on it.", sys.version_info >= (3, 9), f"Python {sys.version.split()[0]}"))
    studio = facts.get("visual_studio", "")
    winget = system.which("winget")
    lacks = studio_lacks(system, studio, engine) if studio else ""
    out.append(_item("visual_studio", "Visual Studio 2022 with C++", "Unreal Engine builds the visualizer with it, and it builds Openviz's core.",
                     studio and not lacks, (f"{studio} {lacks} In the Visual Studio Installer, choose Modify." if lacks else studio) or "With the workloads Game Development with C++ and Desktop Development with C++. "
                     + ("Installing opens a window where Microsoft's installer asks you to agree to its terms." if winget else "From Microsoft's site."),
                     ("Open Visual Studio Installer", "open") if lacks and system.exists(_studio_installer()) else ("Install", "install") if winget else ("Get Visual Studio", "open")))
    return out


def _studio_installer():
    return os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Microsoft Visual Studio", "Installer", "setup.exe")


def studio_lacks(system, studio, engine):
    """What a Visual Studio is without that Unreal's build needs, as a sentence's end, or "": a C++ compiler and a Windows
    SDK of versions the engine accepts, as it says in Engine/Config/Windows/Windows_SDK.json (any, if it does not say)."""
    try:
        wants = json.loads(system.read(os.path.join(engine or "", "Engine", "Config", "Windows", "Windows_SDK.json")) or "{}")
        wants = wants if isinstance(wants, dict) else {}
    except ValueError:
        wants = {}
    within = lambda version, span: _numbers(span.split("-")[0]) <= version <= _numbers(span.split("-")[-1])
    compilers = [re.search(r"MSVC[\\/]([\d.]+)[\\/]", path) for path in system.glob(os.path.join(studio, "VC", "Tools", "MSVC", "*", "bin", "Hostx64", "x64", "cl.exe"))]
    compilers = [_numbers(found.group(1)) for found in compilers if found]
    if not compilers:
        return "has no C++ compiler: it needs the workload Game Development with C++."
    least, banned = wants.get("MinimumVisualCppVersion", ""), [span for span in wants.get("BannedVisualCppVersions") or [] if isinstance(span, str)]
    if not any(version >= _numbers(least) and not any(within(version, span) for span in banned) for version in compilers):
        return f"has a C++ compiler ({', '.join('.'.join(map(str, version)) for version in sorted(compilers))}) that Unreal Engine does not accept: it needs its updates."
    code, said = system.run(["reg", "query", r"HKLM\SOFTWARE\Microsoft\Windows Kits\Installed Roots", "/v", "KitsRoot10", "/reg:32"])
    root = re.search(r"REG_SZ\s+(\S.*)", said) if code == 0 else None
    kits = root.group(1).strip() if root else os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Windows Kits", "10")
    headers = [re.search(r"Include[\\/]([\d.]+)[\\/]", path) for path in system.glob(os.path.join(kits, "Include", "*", "um", "Windows.h"))]
    headers = [_numbers(found.group(1)) for found in headers if found]
    span = f"{wants['MinVersion']}-{wants['MaxVersion']}" if wants.get("MinVersion") and wants.get("MaxVersion") else ""
    if not any(not span or within(version, span) for version in headers):
        return f"has no Windows SDK that Unreal Engine accepts{' (' + str(wants['MinVersion']) + ' or newer)' if span else ''}."
    return ""


# -------------------------------------------------------------------------------- both of them

# What an engine cannot do without, for Openviz: one that is being copied, or came over only in part, has its editor and not all of these.
ENGINE_PARTS = {"mac": ("Build/BatchFiles/Mac/Build.sh", "Binaries/Mac/UnrealEditor.modules", "Binaries/Mac/ShaderCompileWorker"),
                "windows": ("Build/BatchFiles/Build.bat", "Binaries/Win64/UnrealEditor.modules", "Binaries/Win64/ShaderCompileWorker.exe")}
ENGINE_PARTS_BOTH = ("Build/Build.version", "Binaries/DotNET/UnrealBuildTool/UnrealBuildTool.dll", "Plugins/VirtualProduction/DMX/DMXProtocol/DMXProtocol.uplugin",
                     "Plugins/VirtualProduction/DMX/DMXEngine/DMXEngine.uplugin", "Plugins/Media/NDIMedia/NDIMedia.uplugin")

# The material files the visualizer's code asks for (a test holds this list against the code).
MATERIALS = ("MPC_LvWeather", "M_LvBeam", "M_LvBeamFloor", "M_LvBeamGate", "M_LvBeamShadow", "M_LvEmissive", "M_LvFloor", "M_LvGate", "M_LvLaserLight", "M_LvLaserSheet",
             "M_LvMirrorBall", "M_LvMirrorRay", "M_LvProjector", "M_LvScreen", "M_LvSurface", "T_LvHazeTiles", "VT_LvHaze")
LFS_POINTER = b"version https://git-lfs"


def engine_lacks(system, kind, engine):
    """The parts of an engine that are not there, of those Openviz needs."""
    return [part for part in (*ENGINE_PARTS_BOTH, *ENGINE_PARTS.get(kind, ())) if not system.exists(os.path.join(engine, "Engine", *part.split("/")))]


def materials_lack(system, repo):
    """The material files that are not there, or are only Git LFS's notes of where they are. An empty list if all are well."""
    folder = os.path.join(repo, "unreal", "Plugins", "LightingVisualizer", "Content", "Materials")
    lacking = []
    for name in MATERIALS:
        begins = system.head(os.path.join(folder, name + ".uasset"))
        if not begins or begins.startswith(LFS_POINTER):
            lacking.append(name)
    return lacking


def _common(system, kind, repo, engine, facts, before):
    out = []
    editor = os.path.join(engine or "", "Engine", "Binaries", *(("Mac", "UnrealEditor.app", "Contents", "MacOS", "UnrealEditor") if kind == "mac"
                                                                 else ("Win64", "UnrealEditor.exe")))
    there = bool(engine) and system.exists(editor)
    version = engine_version(system, engine) if there else ""
    arriving = [name for name in facts.get("arriving", ()) if name in ENGINE_VERSIONS and version in ("", name)]
    lacks = engine_lacks(system, kind, engine) if there and version in ("", *ENGINE_VERSIONS) else []
    too_old = _macos(system, os.path.join(engine, "Engine", "Binaries", "Mac", "UnrealEditor.app")) if there and kind == "mac" else ""
    has_engine = there and version in ENGINE_VERSIONS and not arriving and not lacks and not too_old
    epic = facts.get("epic_launcher", "")
    others = sorted({*facts.get("engines", ()), version} - {"", *ENGINE_VERSIONS}, key=_numbers)
    # The launcher suggests the newest version there is, which need not be one that Openviz has been tried with: said which, and how.
    detail = (f"Unreal Engine {others[-1]} is installed, but Openviz works with {ENGINES}; several can be installed at once. " if others else "")
    detail += "The Epic Games Launcher is installed. " if epic else "It comes through the Epic Games Launcher; if you have that already, open it yourself. "
    detail += (f"Under Unreal Engine in it, install version {ENGINES}: if the launcher suggests a newer one, choose it from the version menu. "
               "It needs an Epic Games account.")
    if arriving:
        detail = f"The Epic Games Launcher is installing Unreal Engine {arriving[-1]}: this step is done once it has finished."
    elif too_old:
        detail = f"Unreal Engine {version or ENGINES} {too_old}: update macOS in System Settings."
    elif lacks or (there and not version):
        detail = (f"The one in {engine} is not whole: {lacks[0] if lacks else 'Build/Build.version'} is missing or cannot be read{f', and {len(lacks) - 1} more' if len(lacks) > 1 else ''}. "
                  "If it is being installed or copied, this step is done once that has finished; otherwise have the Epic Games Launcher verify or install it again.")
    out.append(_item("engine", f"Unreal Engine {version if has_engine else ENGINES}", "The visualizer runs in it.", has_engine, engine if has_engine else detail,
                     ("Open Epic Games Launcher", "open") if epic else ("Get Epic Games Launcher", "open")))
    core = facts.get("core", "")
    out.append(_item("core", "Openviz Core", "Openviz reads shows and fixtures through it.", core,
                     core or facts.get("core_error") or facts.get("core_why") or "Built here in a few seconds.", ("Build", "build"), after=["tools"] if kind == "mac" else ["visual_studio"]))
    built, stale = facts.get("built", False), facts.get("stale", [False, ""])
    current = built and not stale[0]
    tools_first = ["first_launch", "metal"] if kind == "mac" else ["visual_studio"]
    detail = "Built and up to date." if current else (stale[1] if built and stale[1].endswith(".") else f"Its code has changed since it was built ({stale[1]})." if built
                                                     else "Not built yet: ten minutes to half an hour, once everything above is done.")
    if not current and facts.get("build_error"):
        detail = facts["build_error"]
    out.append(_item("visualizer", "Visualizer", "Built once on this computer from Openviz's own sources.", current, detail,
                     ("Build Now", "build"), after=tools_first + ["engine"]))
    if facts.get("git"):
        code, said = system.run(["git", "lfs", "version"])
        out.append(_item("git_lfs", "Git LFS", "A copy of Openviz fetched with Git needs it for Unreal's material files.", code == 0,
                         said.splitlines()[0] if code == 0 and said else "", ("Get Git LFS", "open")))
    lacking = materials_lack(system, repo)
    if lacking:    # only shown when something is wrong: the downloads have them all
        out.append(_item("materials", "Openviz's Material Files", "Beams, screens and the floor are drawn with them.", False,
                         f"{len(lacking)} of {len(MATERIALS)} are missing or were not fetched by Git LFS." if facts.get("git")
                         else f"{len(lacking)} of {len(MATERIALS)} are missing. GitHub's \u201cSource code\u201d archives come without them: download Openviz's own .dmg, .exe or .zip from {RELEASES}.",
                         ("Fetch", "install") if facts.get("git") else ("Open Downloads", "open"), after=["git_lfs"] if facts.get("git") else []))
    if kind == "windows":
        ffmpeg = system.which("ffmpeg")
        if ffmpeg and system.run([ffmpeg, "-version"])[0] not in (0, None):
            ffmpeg = ""    # there, and it does not run
        out.append(_item("ffmpeg", "FFmpeg", "Videos are saved as MP4 files with it; without it they stay QuickTime movies.", ffmpeg,
                         ffmpeg or "", ("Install", "install") if system.which("winget") else None, optional=True))
    return before + out


def items(system, kind, repo, engine, facts):
    """Everything to check, in the order it has to be done. `facts` comes from the launcher:
    core (the inspector's path, or "" if it is not there, does not run or is out of date), core_why
    (which of those), core_error (why its last build failed), built, stale ([bool, why]), git (a Git checkout),
    epic_launcher (its path, or ""), engines (the versions of Unreal Engine that are installed),
    arriving (those the launcher is still installing), visual_studio (its folder, or "")."""
    if kind == "mac":
        before = _mac(system, repo, engine, facts)
    elif kind == "windows":
        before = _windows(system, repo, engine, facts)
    else:
        before = []
    return _common(system, kind, repo, engine, facts, before)


def summary(listed):
    """How far along: done, of how many that count, and the names still to do."""
    needed = [item for item in listed if not item["optional"]]
    left = [item["name"] for item in needed if not item["ok"]]
    return {"done": len(needed) - len(left), "total": len(needed), "left": left}


def command_for(kind, key, engine, facts, system):
    """What an item's action runs, or None for the ones the launcher does itself (builds)."""
    if kind == "mac":
        xcode = (chosen_xcode(system, engine) or {}).get("app", "") if key in ("selected", "first_launch") else ""
        if key == "tools":
            return ["xcode-select", "--install"]
        if key == "xcode":
            return ["open", XCODE_STORE]
        if key == "selected" and xcode:
            developer = os.path.join(xcode, "Contents", "Developer").replace("'", "")
            # The system's own window asks for an administrator's password; Openviz never sees it.
            return ["osascript", "-e", f"do shell script \"/usr/bin/xcode-select -s '{developer}'\" with administrator privileges"]
        if key == "first_launch" and xcode:
            return ["open", "-a", xcode]
        if key == "metal":
            return ["xcodebuild", "-downloadComponent", "MetalToolchain"]
        if key == "engine":
            epic = facts.get("epic_launcher", "")
            return ["open", EPIC_LINK] if epic == EPIC_LINK else ["open", "-a", epic] if epic else ["open", EPIC_DOWNLOAD]
        if key == "git_lfs":
            return ["open", GIT_LFS]
        if key == "materials":
            return ["git", "-C", facts["repo"], "lfs", "pull"] if facts.get("git") else ["open", RELEASES]
    if kind == "windows":
        # Installs run in a console window of their own, where winget asks you to agree to the terms.
        console = ["cmd", "/c", "start", "Openviz setup", "cmd", "/k"]
        if key == "materials":
            return console + ["git", "-C", facts["repo"], "lfs", "pull"] if facts.get("git") else ["cmd", "/c", "start", "", RELEASES]
        if key == "visual_studio":
            if facts.get("visual_studio") and system.exists(_studio_installer()):
                return ["cmd", "/c", "start", "", _studio_installer()]    # it is there, and lacks something: its own installer adds it
            if not system.which("winget"):
                return ["cmd", "/c", "start", "", VISUAL_STUDIO_DOWNLOAD]
            return console + ["winget", "install", "--id", "Microsoft.VisualStudio.2022.Community", "--override",
                              "--add Microsoft.VisualStudio.Workload.NativeGame --add Microsoft.VisualStudio.Workload.NativeDesktop --includeRecommended --passive"]
        if key == "engine":
            if facts.get("epic_launcher"):
                return ["cmd", "/c", "start", "", facts["epic_launcher"]]
            return console + ["winget", "install", "--id", "EpicGames.EpicGamesLauncher"] if system.which("winget") else ["cmd", "/c", "start", "", EPIC_DOWNLOAD]
        if key == "ffmpeg":
            return console + ["winget", "install", "--id", "Gyan.FFmpeg"]
        if key == "git_lfs":
            return ["cmd", "/c", "start", "", GIT_LFS]
    return None


# Which app opens Epic's own links, where the launchers are by their identifiers, and one that is running: asked of macOS
# itself, so that it does not matter what the app is called or which folder it is in.
EPIC_WHERE = """ObjC.import("AppKit");
var space = $.NSWorkspace.sharedWorkspace, found = [];
function add(url) {    // an app, and not one of the helpers it runs, which go by its name too
  var path = url.isNil() ? "" : String(ObjC.unwrap(url.path));
  if (/^((?!\\.app\\/).)*\\.app$/.test(path)) found.push(path);
}
add(space.URLForApplicationToOpenURL($.NSURL.URLWithString("com.epicgames.launcher://")));
add(space.URLForApplicationWithBundleIdentifier("com.epicgames.eglv2"));
add(space.URLForApplicationWithBundleIdentifier("com.epicgames.EpicGamesLauncher"));
ObjC.unwrap(space.runningApplications).forEach(function (app) {
  var id = String(ObjC.unwrap(app.bundleIdentifier)), name = String(ObjC.unwrap(app.localizedName));
  if (/^com\\.epicgames\\.(eglv2|EpicGamesLauncher)$/i.test(id) || /^Epic Games/i.test(name)) add(app.bundleURL);
});
found.join("\\n");"""
EPIC_SEARCH = ("kMDItemCFBundleIdentifier == 'com.epicgames.eglv2'c || kMDItemCFBundleIdentifier == 'com.epicgames.EpicGamesLauncher'c"
               " || (kMDItemContentType == 'com.apple.application-bundle' && kMDItemFSName == 'Epic Games*'c)")
# What is given for a launcher that is known to be on this Mac, but not where: opening one of its links opens it.
EPIC_LINK = "com.epicgames.launcher://"


def epic_launcher(kind, system):
    """Where the Epic Games Launcher is, EPIC_LINK if there are only signs of it, or "". There are two
    (oslayer.find_engine): the rebuilt one of October 2026 takes the old one's place, and on Windows it is installed for
    one person, not under Program Files. On a Mac it puts the old one in the Trash: an old one in there is not a launcher
    to open, and says that the new one is there (the owner's second Mac, 2026-12-31)."""
    if kind == "mac":
        home = os.path.expanduser("~")
        for folder in ("/Applications", os.path.join(home, "Applications")):
            for path in [os.path.join(folder, "Epic Games Launcher.app"), *system.glob(os.path.join(folder, "Epic Games*.app"))]:
                if system.exists(path):
                    return path
        signs = system.exists(os.path.join(home, "Library", "Application Support", "com.epicgames.eglv2"))
        for question in (["osascript", "-l", "JavaScript", "-e", EPIC_WHERE], ["mdfind", EPIC_SEARCH]):
            code, said = system.run(question)
            for path in said.splitlines() if code == 0 else ():
                # The old launcher also keeps a copy of itself for its updates.
                if not (path.startswith("/") and path.endswith(".app")) or ".app/" in path or "/SelfUpdateStaging/" in path:
                    continue
                if "/.Trash/" in path or "/.Trashes/" in path:
                    signs = True
                elif system.exists(path):
                    return path
        return EPIC_LINK if signs else ""
    if kind == "windows":
        local = os.environ.get("LOCALAPPDATA", os.path.join(os.path.expanduser("~"), "AppData", "Local"))
        places = [os.path.join(local, "Epic Games", "Launcher", "EpicGamesLauncher.exe")]
        for root in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files")):
            places.append(os.path.join(root, "Epic Games", "Launcher", "Portal", "Binaries", "Win64", "EpicGamesLauncher.exe"))
        for path in places:
            if system.exists(path):
                return path
        # Elsewhere: whatever opens Epic's own links, as each launcher says in the registry.
        code, said = system.run(["reg", "query", r"HKCR\com.epicgames.launcher\shell\open\command", "/ve"])
        found = re.search(r'"([^"]+\.exe)"', said, re.IGNORECASE) if code == 0 else None
        if found and system.exists(found.group(1)):
            return found.group(1)
    return ""
