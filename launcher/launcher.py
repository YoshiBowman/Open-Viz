#!/usr/bin/env python3
"""Openviz's launcher: one window to collect shows and fixtures, set things up and open the visualizer.

  launcher/launcher.py            start it and open its page in the browser
  launcher/launcher.py --no-open  only print the address (the Mac app does this and shows the page itself)

It is a small web server that listens on this computer only. The page it serves is the interface;
this file does the work behind it:

  - keeps dropped MVR files in library/shows/ and GDTF files in library/fixtures/
  - searches and downloads from GDTF Share (tools/gdtf_share), with your own login
  - remembers settings in library/settings.json
  - starts Unreal on a show, or on a row of one fixture type, and reports what it loaded

Every request must carry the token the launcher made at startup, so no other page or program on
this computer can drive it. The GDTF Share password goes straight to gdtf-share.com. It is kept
only if "Stay logged in" is ticked, and then in the macOS Keychain, never in a file here.
"""
from __future__ import annotations

import argparse
import base64
import collections
import contextlib
import csv
import hmac
import http.server
import ipaddress
import json
import math
import os
import re
import hashlib
import secrets
import select
import shutil
import signal
import socket
import subprocess
import uuid
import sys
import tempfile
import threading
import traceback
import time
import urllib.parse
import webbrowser
import zipfile
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tools", "gdtf_share"))
sys.path.insert(0, os.path.join(REPO, "tools", "dmx_sender"))

import gdtf_share  # noqa: E402
import verify_capture  # noqa: E402    (its Art-Net and sACN decoders read what arrives for the DMX check)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dmx_out  # noqa: E402
import dmx_record  # noqa: E402
import fixture_builder  # noqa: E402
import manual_ranges  # noqa: E402
import midi  # noqa: E402
import mvr_xchange  # noqa: E402
import osc  # noqa: E402
import citp  # noqa: E402
import control  # noqa: E402
import remote  # noqa: E402
import citp_video  # noqa: E402
import psn  # noqa: E402
import show_control  # noqa: E402
import sun  # noqa: E402
import timecode  # noqa: E402
import timeline  # noqa: E402
import ndi_find  # noqa: E402
import built_from  # noqa: E402
import core_build  # noqa: E402
import error_reports  # noqa: E402
import setup_check  # noqa: E402
import show_laser  # noqa: E402
import updater  # noqa: E402
import package  # noqa: E402
import oslayer  # noqa: E402
import paperwork  # noqa: E402
from problem import Problem  # noqa: E402
import rigging  # noqa: E402
import stage  # noqa: E402
import symbols  # noqa: E402
import presentation  # noqa: E402
import pdf  # noqa: E402

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
RELAY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dmx_relay.py")
PROJECT = os.path.join(REPO, "unreal", "LightingViz.uproject")
DEFAULT_LIBRARY = os.path.join(REPO, "library")
PARITY_TRACKER = os.path.join(REPO, "docs", "parity-tracker.md")
DEFAULT_ENGINE = oslayer.default_engine()
MAX_UPLOAD = 4 << 30

# Where grandMA3 onPC writes MVR exports (2.5: gma3_library/mvr; 2.0 to 2.3: lib_mvr in its own
# folder, which also holds the demo rig it ships with).
HOME = os.path.expanduser("~")
EXPORT_FOLDERS = [("grandMA3", os.path.join(HOME, "MALightingTechnology", "gma3_library", "mvr"))]
try:
    for _name in sorted(os.listdir(os.path.join(HOME, "MALightingTechnology")), reverse=True):
        if _name.startswith("gma3_") and _name != "gma3_library":
            EXPORT_FOLDERS.append(("grandMA3", os.path.join(HOME, "MALightingTechnology", _name, "shared", "resource", "lib_mvr")))
except OSError:
    pass

DEFAULTS = {
    "engine": DEFAULT_ENGINE,
    "protocol": "artnet",          # artnet or sacn
    "dmx_address": "127.0.0.1",    # the network address Unreal listens on
    "output_protocol": "sacn",     # how the show's own cues go to the real rig, once DMX Output is switched on (dmx_out.py)
    "output_address": "",          # this computer's address on the network they go out on; empty until chosen
    "output_to": "",               # single receivers, "10.0.0.5, 10.0.0.6"; empty for multicast (sACN) or broadcast (Art-Net)
    "output_priority": 100,        # sACN's: the highest has the say, equal ones are merged
    "output_universes": "",        # "1-4, 7"; empty for every universe of the show
    "output_uuid": "",             # this computer's id as an sACN source, made once and kept
    "window": "windowed",          # windowed or fullscreen
    "resolution": "1600x900",
    "megalights": True,
    "shadows": True,
    "exposure": -8.0,              # stops; photometric fixtures need about -8
    "haze": 0.06,                  # fog density
    "haze_drift": 0.4,             # how unevenly the haze hangs in the beams: 0 even, 1 thinning to nothing in places
    "house_lights": 0.0,           # 0 to 1: an even light on everything, off by default
    "beams": "cone",               # cone: each beam drawn as its own shaft; fog: beams only light the haze
    "beam_detail": 100,            # percent of the picture's resolution that beams in haze are drawn at: 100, 75 or 50
    "floor_beams": True,           # beams in haze show in a gloss or wet floor
    "beam_shadows": True,          # what stands in a beam cuts the part of it behind
    "adapt_beams": True,           # draw beams in haze at less detail by itself while the picture runs below 30 frames a second
    "rig_haze": True,              # fog and haze machines in the rig, driven by DMX, add to the haze
    "floor": 0.8,                  # how rough the stage floor is: 0 a mirror, 1 matte
    "wet": 0.0,                    # water on the stage: 0 dry, a third damp, two thirds puddles, 1 under water
    "rain": False,                 # raindrops draw rings in it
    "floor_shade": 0.14,           # its colour, 0 black to 1 white
    "bloom": 0.675,                # how far bright parts glow into what is around them (the engine's bloom; 0.675 its own)
    "motion_blur": True,           # what moves fast is blurred along its path
    "idle_look": True,             # light fixtures at their defaults until DMX arrives
    "preview_count": 6,
    "mouse_look": "hold",          # hold: the view turns while the right button is held; always: game style
    "look_speed": 1.0,             # 0.2 to 3
    "move_speed": 6.0,             # metres a second
    "invert_y": False,
    "share_user": "",              # set when "Stay logged in" is on; the password is in the Keychain
    "plot_paper": "auto",          # the sheet a plot is drawn on (paperwork.PAPERS); auto: by this computer's region
    "plot_units": "auto",          # metric, imperial, or auto likewise
    "units": "auto",               # what the window shows lengths in: metric, imperial (feet and inches), or as this computer's region has it
    "xchange": False,              # take part in MVR-xchange: rigs to and from the console over the network
    "xchange_group": "",           # the group to be in; stations of one group see each other's files
    "xchange_name": "",            # what other stations call this one; empty: "Openviz on <this computer>"
    "xchange_uuid": "",            # this station's id, made once and kept
    "osc": False,                  # listen for OSC from a console or a control surface (views, pictures, exposure, haze)
    "osc_port": 8000,
    "osc_feedback": "",            # host:port to tell what Openviz is set to, so a surface's faders follow; empty: nothing is sent
    "latitude": None,              # where the shows are, degrees north and east: for a schedule that goes by the sun
    "longitude": None,
    "midi": False,                 # hear MIDI controllers and MIDI timecode
    "midi_input": "",              # which input; empty: all there are
    "citp": False,                 # be a visualizer on the CITP network: consoles find Openviz and tell their patch and selection
    "citp_name": "",               # what other peers call this one; empty: "Openviz on <this computer>"
    "psn": False,                  # hear PosiStageNet: set pieces follow the trackers they are given
    "psn_group": "236.10.10.10",   # the multicast group it comes to; empty: sent to this computer's own address
    "psn_port": 56565,
    "remote": False,               # serve the open show's control panel to phones and tablets on this network
    "remote_port": 8480,
    "remote_code": "",             # the passcode they enter: six digits, made when it is first turned on
    "update_check": True,          # look on GitHub for a newer Openviz when the System page or the window opens
}

# What to tell someone who drops a file this cannot read. The applications' own formats are
# closed; MVR is the open format all of them export.
NOT_READABLE = {
    ".show": ("grandMA3 show file",
              "grandMA3 keeps shows in its own closed format. Export the rig as MVR instead: in grandMA3 open "
              "Menu, then Patch, press Export at the bottom, leave the file type on MVR and press Export. "
              "The .mvr file is written to the gma3_library/mvr folder; drop it here."),
    ".vwx": ("Vectorworks document",
             "Vectorworks documents are a closed format. Export the rig as MVR instead: in Vectorworks Spotlight "
             "choose File, Export, Export MVR, and drop the .mvr file here."),
    ".c2p": ("Capture project",
             "Capture projects are a closed format. Export the rig as MVR instead: in Capture choose File, "
             "Export, then MVR, and drop the .mvr file here."),
}


def editor_binary(engine):
    return oslayer.editor_binary(engine)


class PdfBytes(bytes):
    """An answer that is a PDF to look at, not JSON."""


class PictureBytes(bytes):
    """An answer that is a picture, not JSON: `content_type` says which kind."""
    content_type = "image/png"


MODEL_ENDINGS = (".glb", ".gltf", ".fbx", ".obj", ".3ds", ".dxf")
MODEL_KINDS = "GLB, glTF, FBX, OBJ, 3DS or DXF"
# Drawings and models in forms nobody outside their makers can read, and what to save them as instead.
CLOSED_MODELS = {".dwg": "AutoCAD's own drawing format. Save it as DXF (File, Save As, AutoCAD DXF) and add that",
                 ".skp": "SketchUp's own format. Export it from SketchUp as glTF, OBJ, FBX or DXF (File, Export, 3D Model) and add that",
                 ".blend": "Blender's own format. Export it from Blender as glTF (File, Export, glTF 2.0) and add that",
                 ".c4d": "Cinema 4D's own format. Export it as FBX or glTF and add that",
                 ".max": "3ds Max's own format. Export it as FBX or glTF and add that",
                 ".rvt": "Revit's own format. Export it as FBX or DXF and add that"}


def model_companions(path):
    """The files a model names beside itself: an OBJ's MTL file and the pictures that names, a text
    glTF's buffers and pictures. Only plain names in the model's own folder are taken."""
    folder = os.path.dirname(path)
    found = []

    def beside(name):
        name = urllib.parse.unquote(name.strip().replace("\\", "/"))
        candidate = os.path.join(folder, os.path.basename(name))
        return candidate if name and os.path.isfile(candidate) else None
    if path.lower().endswith(".gltf"):
        try:
            with open(path, encoding="utf-8") as handle:
                described = json.load(handle)
        except (OSError, ValueError):
            return []
        for part in ("buffers", "images"):
            entries = described.get(part) if isinstance(described, dict) else None
            for entry in entries if isinstance(entries, list) else []:
                uri = entry.get("uri") if isinstance(entry, dict) else None
                if isinstance(uri, str) and uri and not uri.startswith("data:"):
                    there = beside(uri)
                    if there and there not in found:
                        found.append(there)
        return found
    if not path.lower().endswith(".obj"):
        return []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            libraries = [line.split(None, 1)[1] for line in handle if line.startswith("mtllib ") and len(line.split(None, 1)) == 2]
    except OSError:
        return []
    for library in libraries[:1]:
        mtl = beside(library)
        if not mtl:
            continue
        found.append(mtl)
        with open(mtl, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                words = line.split()
                if words and words[0].startswith("map_") and len(words) >= 2:
                    picture = beside(words[-1])
                    if picture and picture not in found:
                        found.append(picture)
    return found


def safe_name(name, extension):
    """A plain file name with the given extension: no folders, nothing hidden, nothing odd."""
    stem = os.path.basename(str(name).replace("\\", "/"))
    if stem.lower().endswith(extension):
        stem = stem[:-len(extension)]
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", stem).strip(" .")
    stem = stem.encode("utf-8")[:180].decode("utf-8", "ignore") or "untitled"
    return stem + extension


def local_addresses():
    """This computer's IPv4 addresses, for the "listen on" choice. Loopback first."""
    return oslayer.local_addresses()


class Keychain:
    """One password in the macOS Keychain: the GDTF Share login, when "Stay logged in" is on.

    It goes through the system's own `security` tool. The password is handed over on that tool's
    input, not on its command line, where other programs could see it; and as hex, so that no
    character in it can be mistaken for part of the command.
    """
    TOOL = "/usr/bin/security"

    def __init__(self, service="Openviz.GDTF-Share", account="gdtf-share"):
        self.service = service
        self.account = account

    @classmethod
    def available(cls):
        return sys.platform == "darwin" and os.path.exists(cls.TOOL)

    def save(self, password):
        secret = password.encode("utf-8").hex()
        line = f'add-generic-password -U -a {self.account} -s {self.service} -l "Openviz: GDTF Share login" -w {secret}\n'
        try:
            done = subprocess.run([self.TOOL, "-i"], input=line, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return done.returncode == 0 and self.load() == password

    def load(self):
        try:
            done = subprocess.run([self.TOOL, "find-generic-password", "-a", self.account, "-s", self.service, "-w"],
                                  capture_output=True, text=True, timeout=20)
            if done.returncode != 0:
                return None
            return bytes.fromhex(done.stdout.strip()).decode("utf-8")
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return None

    def forget(self):
        try:
            subprocess.run([self.TOOL, "delete-generic-password", "-a", self.account, "-s", self.service],
                           capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            pass


def openviz_version():
    """What Openviz calls its version: the release an installer wrote down (openviz-version.txt), else 0.1 beta."""
    try:
        with open(os.path.join(REPO, "openviz-version.txt"), encoding="utf-8") as handle:
            return handle.read().strip().replace("-", " ") or "0.1 beta"
    except OSError:
        return "0.1 beta"


def system_keychain():
    """Where this system keeps passwords for "Stay logged in": the macOS Keychain, or Windows'
    Credential Manager. None elsewhere: then nothing is remembered."""
    if Keychain.available():
        return Keychain()
    if oslayer.WindowsCredentials.available():
        return oslayer.WindowsCredentials()
    return None


class Launcher(stage.Stage, presentation.Presentation):
    """Everything the page can ask for. No HTTP in here, so the tests call it directly too."""

    def __init__(self, library=DEFAULT_LIBRARY, share_url=gdtf_share.DEFAULT_URL, inspector=gdtf_share.INSPECTOR,
                 project=PROJECT, export_folders=None, keychain="system", relay=False, xchange=False, osc_allowed=False, build_when_stale=False,
                 citp_allowed=False, scheduled=False, sound_allowed=False, rules_allowed=False, remote_allowed=False, midi_allowed=False, output_allowed=False):
        # relay: receive the console's DMX here and pass it to Unreal (dmx_relay.py), which is what
        # makes the live monitor and recording during a show possible. Off unless asked for, so
        # that nothing takes the DMX ports just because a Launcher object exists; main() asks.
        self.relay_enabled = bool(relay)
        self._relay = None         # {"process", "config", "started"} while the relay runs
        self._relay_error = ""
        self._control = {}         # the orders last written for the relay
        self._relay_take = None    # the recording the relay is making, if any
        self._relay_take_started = 0.0
        self.library = os.path.abspath(library)
        self.shows_dir = os.path.join(self.library, "shows")
        self.fixtures_dir = os.path.join(self.library, "fixtures")
        self.logs_dir = os.path.join(self.library, "logs")
        self.reports_dir = os.path.join(self.logs_dir, "reports")    # what Unreal said went wrong (error_reports.py)
        self.exports_dir = os.path.join(self.library, "exports")
        self.pictures_dir = os.path.join(self.library, "pictures")
        self.recordings_dir = os.path.join(self.library, "recordings")
        self.videos_dir = os.path.join(self.library, "videos")
        self.gobos_dir = os.path.join(self.library, "gobos")      # glasses of shows' own for gobo wheels: PNG as GDTF's gobos are
        self.models_dir = os.path.join(self.library, "models")    # model files for set pieces: GLB, 3DS, OBJ
        self.removed_dir = os.path.join(self.library, "removed")  # shows taken off the list, until restored or deleted
        self._videos = {}    # a movie the visualizer saved -> {"state", "file", "error"}: made into H.264 here
        self._panoramas = {}    # the six views of a 360-degree picture -> {"state", "file", "error"}: stitched here
        self._monitor_path = os.path.join(self.logs_dir, "dmx-monitor.json")    # written by the relay
        self._control_path = os.path.join(self.logs_dir, "dmx-control.json")    # read by it
        self._picture_path = os.path.join(self.logs_dir, "picture.json")        # the picture settings, read by a visualizer that is open
        self._commands_path = os.path.join(self.logs_dir, "visualizer-commands.json")    # a view or a picture asked of a visualizer that is open
        self._command_serial = int(time.time() * 1000) % 1_000_000_000
        self._commands_said = collections.deque(maxlen=12)    # the last things asked of a visualizer: two within a moment are both done
        self._film_clock_path = os.path.join(self.logs_dir, "films.json")       # how a timeline that plays runs: films on screens keep to it
        self._selection_path = os.path.join(self.logs_dir, "selection.json")    # the fixtures a visualizer that is open marks: selected in the patch or on the console
        self._selection_lock = threading.Lock()
        self._marked = {}              # show name -> the uuids selected in the page's Patch tab
        self._selection_written = None
        self._paper_kept = None        # (show, when its files last changed, its patch, its plot's data): for the paper
        self._drawings = {}            # what the core drew of a show's scenery: {(show, when its files last changed, what was asked): the drawing}, the last dozen
        self._drawings_lock = threading.Lock()
        self._numbers_of = None        # (show, when its files last changed, {fixture number: uuid}): for a console's selection
        self._region = None        # (measures in inches, paper is Letter) for this computer's region; asked when first needed
        self._xchange_allowed = xchange    # whether this process goes on the network for MVR-xchange at all (tests do not)
        self._station = None       # the mvr_xchange.Station while exchange is on
        self._build = None                  # the visualizer being built: see build_visualizer
        self.build_when_stale = build_when_stale    # whether a visualizer whose code changed is built before it starts (only main() asks)
        self._osc_allowed = osc_allowed    # whether this process listens for OSC at all (tests do not, unless they start it themselves)
        self._osc = None                   # the osc.Listener while it is on
        self._osc_trouble = ""
        self._osc_heard = []               # the last messages, newest last, with what came of each
        self._osc_out = None               # the osc.Feedback while feedback is sent
        self._osc_out_trouble = ""
        self._citp_allowed = citp_allowed  # whether this process goes on the network for CITP at all (tests do not)
        self._citp = None                  # the citp.Peer while it is on
        self._citp_streams = None          # and the pictures of the media servers it hears (citp_video.Streams)
        self._citp_uses = None             # (show, stamp of its files, the CITP streams it shows)
        self._pictures_out = None          # the socket those pictures go to the visualizer by
        self.pictures_port = citp_video.VISUALIZER_PORT    # where the visualizer hears them, on 127.0.0.1
        self.received_dir = os.path.join(self.library, "received")
        self._recorder = None      # a dmx_record.Recorder while recording
        self._player = None        # a dmx_record.Player while playing back, with the name of what it plays
        self._playing = ""
        self._cue_run = None       # {"show", "player", "timeline"} while a show's cues run, or its timeline plays (show_control.Player)
        self._rules_allowed = rules_allowed  # whether shows' rules work by themselves (only main() asks: tests take the steps one by one)
        self._remote_allowed = remote_allowed  # whether the panel for phones and tablets is served on the network at all
        self._remote = None                # the remote.RemotePanel while it is on
        self._logic = control.Logic()
        self._logic_of = None              # (show, stamp of its control file): whose rules are at work
        self._logic_told = None            # what the relay was last asked to tell
        self._logic_seen = {}              # what the rules were last told of cues and of the visualizer
        self._logic_ear = None             # the socket the relay tells slots' changes to
        self._logic_levels = {}            # (action, value) -> level: faders' latest, done a few times a second
        self._logic_done = collections.deque(maxlen=200)    # when rules last did something (against one that sets itself off)
        self._logic_log = collections.deque(maxlen=50)      # what they did, for the page
        self._logic_stop = threading.Event()
        self._learned = None
        self._midi_allowed = midi_allowed    # whether this computer's MIDI is opened (only main() asks: tests hear none)
        self._midi = None                    # midi.Listener, while Receive MIDI is on
        self._midi_queue = collections.deque(maxlen=1000)    # what came in, for the rules' next step
        self._midi_heard = collections.deque(maxlen=12)      # the last of it in words, for the page
        self._quarters = {}                  # input: the MIDI timecode it is in the middle of
        self._timecode = timecode.Clock()
        self._timecode_asked = -1e9          # when a page last wanted to know it
        self._follow = None                  # what is kept of the timeline that follows it (_followed)
        self._follow_held = False            # somebody stopped the timeline: not again before the timecode has stopped
        self._output_allowed = output_allowed    # whether DMX can go out to a real rig at all (only main() asks: tests have a way out of their own)
        self._output = None                  # the dmx_out.Output while DMX Output is on: never by itself, and off whenever Openviz starts
        self._output_trouble = ""            # why it went off, if it did
        self._rounds = collections.OrderedDict()    # what the core made of ready-made effects, by look, effect and rig (_cues_in_play)
        self._grade = show_control.Grade()   # the master and the blackout over all cues
        self._sound_allowed = sound_allowed  # whether a timeline's sound is heard (only main() asks: tests are silent)
        self._sound_lock = threading.Lock()  # one conversion of a sound at a time
        self._cue_lock = threading.RLock()   # one Go at a time; never the other lock's business: ending a player waits for it
        self._scheduled = scheduled          # whether shows' schedules are watched at all (only main() asks)
        self._schedule_said = None           # what came of the last scheduled time, for the page
        self._schedule_stop = threading.Event()
        self._takes = {}           # path -> (mtime, size, summary)
        for folder in (self.shows_dir, self.fixtures_dir, self.logs_dir):
            os.makedirs(folder, exist_ok=True)
        self.share_url = share_url
        self.inspector = inspector
        self.project = project
        self.export_folders = EXPORT_FOLDERS if export_folders is None else export_folders
        # Where a remembered password lives; None where there is no keychain to keep it in.
        self.keychain = system_keychain() if keychain == "system" else keychain
        self._lock = threading.RLock()
        self._share = None           # a logged-in gdtf_share.Share, or None
        self._summaries = {}         # path -> (mtime, size, summary)
        self._list_cache = None      # GDTF Share's list as last read from disk
        self.relay_options = []      # extra arguments for the sACN relay; the tests point it at their own ports
        self.psn_to_port = psn.VISUALIZER_PORT    # where the visualizer hears the PosiStageNet the relay passes on
        self.code_files = [os.path.abspath(__file__), RELAY, gdtf_share.__file__, paperwork.__file__, paperwork.pdf.__file__, ndi_find.__file__, oslayer.__file__, mvr_xchange.__file__, mvr_xchange.mdns.__file__]
        self._code_stamp = self._code_changed_at()    # to notice being out of date: see state()
        self._run = None             # the Unreal process started last, and what it was started on
        self._setup_system = setup_check.System()    # what the setup list asks the computer; the tests give a stand-in
        self._setup_jobs = {}        # a step of the setup list whose action is running -> its process or thread
        self._setup_cache = None     # (when, the list as last looked at)
        self._core_error = ""        # why the core's last build here failed
        self._setup_failed = set()   # the setup steps whose download ended without having worked
        # Updates (updater.py): the app an update replaces and its process, as Openviz.app says when it starts this.
        self.app_path = os.environ.get("OPENVIZ_APP", "")
        self.app_pid = 0
        self._fetch_releases = lambda: updater.fetch_json(updater.RELEASES)    # the tests give a stand-in
        self._grab_frame = ndi_find.grab_with_library    # one frame of an NDI stream: the tests give a stand-in
        self._update = {"checked": 0.0, "offer": None, "state": "idle", "message": ""}

    # ------------------------------------------------------------------------------- settings

    @property
    def _settings_path(self):
        return os.path.join(self.library, "settings.json")

    def settings(self):
        values = dict(DEFAULTS)
        try:
            with open(self._settings_path, encoding="utf-8") as handle:
                saved = json.load(handle)
        except (OSError, ValueError):
            saved = {}
        if isinstance(saved, dict):
            for key, value in saved.items():
                try:
                    values.update(self._checked({key: value}))
                except Problem:
                    pass    # a value this version no longer accepts falls back to its default
        # The folder is written down with the other settings, usually before there is an Unreal: where it has turned out
        # to be somewhere else, has moved, or is of another version, the right one is looked for.
        if not self._setup_system.exists(editor_binary(values["engine"])) or self._other_engine(values["engine"]):
            values["engine"] = oslayer.find_engine(self._setup_system.exists, self._setup_system.read) or values["engine"]
        return values

    # ---- more than one Unreal Engine (owner, 2026-12-31: "when you load your show choose your version", "like a
    # default engine"): the one in the settings opens every show that has none of its own.

    def engines(self):
        """{version: folder} of the Unreal Engines there are to choose from, the folder in the settings among them."""
        found = oslayer.working_engines(self._setup_system.exists, self._setup_system.read)
        mine = self.settings()["engine"]
        version = setup_check.engine_version(self._setup_system, mine)
        if version in oslayer.ENGINE_VERSIONS and self._setup_system.exists(editor_binary(mine)):
            found[version] = mine
        return {version: found[version] for version in oslayer.ENGINE_VERSIONS if version in found}

    def _engine_choices(self):
        """Which version each show opens with, where that is not the default: library/engines.json. It is this computer's
        business and not the show's, so it is not beside the show and does not travel in its package."""
        try:
            with open(os.path.join(self.library, "engines.json"), encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            return {}
        return {name: version for name, version in kept.items() if isinstance(version, str)} if isinstance(kept, dict) else {}

    def _keep_engine_choices(self, choices):
        path = os.path.join(self.library, "engines.json")
        with open(path + ".part", "w", encoding="utf-8") as handle:
            json.dump(choices, handle, indent=1, ensure_ascii=False)
        os.replace(path + ".part", path)

    def set_show_engine(self, name, version):
        """The Unreal Engine a show opens with from now on; "" for the default one."""
        self._show_path(name)
        if version and version not in self.engines():
            raise Problem(f"Unreal Engine {version} is not on this computer, or Openviz does not work with it.")
        with self._lock:
            choices = self._engine_choices()
            choices.pop(name, None)
            if version:
                choices[name] = version
            self._keep_engine_choices(choices)
        return {"name": name, "engine": version or ""}

    def engine_for(self, kind, name):
        """The folder of the engine a show opens with: its own choice while that engine is there, else the default."""
        version = self._engine_choices().get(name, "") if kind == "show" else ""
        return (self.engines().get(version) if version else None) or self.settings()["engine"]

    def set_default_engine(self, version):
        folder = self.engines().get(version)
        if not folder:
            raise Problem(f"Unreal Engine {version} is not on this computer, or Openviz does not work with it.")
        self.update_settings({"engine": folder})
        return self.engine_rows()

    def engine_rows(self):
        """What the page needs to know of each: {"version", "folder", "default", "ready", "why"}; ready is whether a show
        opens with it at once, or the visualizer has to be built for it first."""
        mine, rows = self.settings()["engine"], []
        for version, folder in self.engines().items():
            stale, why = self.visualizer_stale(folder)
            rows.append({"version": version, "folder": folder, "default": folder == mine, "ready": not stale, "why": why})
        return rows

    def _other_engine(self, folder):
        """The version of an Unreal Engine that is not one Openviz works with, or ""."""
        version = setup_check.engine_version(self._setup_system, folder)
        return "" if version in oslayer.ENGINE_VERSIONS else version

    @staticmethod
    def _checked(changes):
        if not isinstance(changes, dict):
            raise Problem("Settings must be given as names and values.")
        out = {}
        for key, value in changes.items():
            if key not in DEFAULTS:
                raise Problem(f"There is no setting named {key}.")
            if key in ("megalights", "shadows", "beam_shadows", "floor_beams", "adapt_beams", "rig_haze", "idle_look", "invert_y", "motion_blur", "update_check"):
                if not isinstance(value, bool):
                    raise Problem(f"{key} must be on or off.")
            elif key == "protocol":
                if value not in ("artnet", "sacn"):
                    raise Problem("The protocol must be Art-Net (artnet) or sACN (sacn).")
            elif key == "window":
                if value not in ("windowed", "fullscreen"):
                    raise Problem("The window mode must be windowed or fullscreen.")
            elif key == "resolution":
                found = re.fullmatch(r"(\d{3,5})x(\d{3,5})", str(value))
                if not found or not (640 <= int(found.group(1)) <= 16384 and 360 <= int(found.group(2)) <= 16384):
                    raise Problem("Enter the resolution as width x height, for example 1920x1080.")
            elif key == "dmx_address":
                try:
                    value = str(ipaddress.IPv4Address(str(value).strip()))
                except ValueError:
                    raise Problem("Enter a network address such as 192.168.1.20.") from None
            elif key == "exposure":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not -16 <= value <= 8:
                    raise Problem("Exposure must be between -16 and +8 EV.")
                value = float(value)
            elif key == "haze_drift":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise Problem("Haze texture must be between 0 and 1.")
                value = float(value)
            elif key == "haze":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 0.5:
                    raise Problem("Haze must be between 0 and 0.5.")
                value = float(value)
            elif key == "wet":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise Problem("Water on the stage must be between 0 and 1.")
                value = float(value)
            elif key == "rain":
                if not isinstance(value, bool):
                    raise Problem("Rain must be on or off.")
            elif key in ("floor", "floor_shade"):
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise Problem("Floor finish and colour must be between 0 and 1.")
                value = float(value)
            elif key == "bloom":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 4:
                    raise Problem("Glow must be between 0 and 4.")
                value = float(value)
            elif key == "house_lights":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                    raise Problem("Work light must be between 0 and 1.")
                value = float(value)
            elif key == "beams":
                if value not in ("cone", "fog"):
                    raise Problem("Beam rendering must be cone (volumetric) or fog.")
            elif key == "beam_detail":
                if isinstance(value, bool) or value not in (100, 75, 50):
                    raise Problem("Beam resolution must be 100, 75 or 50 percent.")
                value = int(value)
            elif key == "mouse_look":
                if value not in ("hold", "always"):
                    raise Problem("Mouse look must be hold or always.")
            elif key == "look_speed":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.2 <= value <= 3:
                    raise Problem("Look sensitivity must be between 0.2 and 3.")
                value = float(value)
            elif key == "move_speed":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.5 <= value <= 50:
                    raise Problem("Movement speed must be between 0.5 and 50 m/s.")
                value = float(value)
            elif key in ("latitude", "longitude"):
                most = 90 if key == "latitude" else 180
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not -most <= value <= most):
                    raise Problem("Enter latitude from -90 to 90 and longitude from -180 to 180, in degrees; south and west are negative.")
            elif key == "midi_input":
                if not isinstance(value, str) or len(value) > 500:
                    raise Problem("Choose a MIDI input.")
            elif key in ("xchange", "osc", "psn", "citp", "remote", "midi"):
                if not isinstance(value, bool):
                    raise Problem(f"{ {'xchange': 'MVR-xchange', 'osc': 'OSC', 'psn': 'PosiStageNet', 'citp': 'CITP', 'remote': 'The remote panel', 'midi': 'MIDI'}[key]} must be on or off.")
            elif key == "osc_feedback":
                value = value.strip() if isinstance(value, str) else value
                host, _, port = value.rpartition(":") if isinstance(value, str) else ("", "", "")
                if value != "" and not (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", host or "") and port.isdigit() and 1 <= int(port) <= 65535):
                    raise Problem("Enter where to send feedback as an address and a port, such as 192.168.1.20:9000, or leave it empty.")
            elif key == "remote_port":
                if isinstance(value, bool) or not isinstance(value, int) or not 1024 <= value <= 65535:
                    raise Problem("A port is a number from 1024 to 65535.")
            elif key == "remote_code":
                if not isinstance(value, str) or not re.fullmatch(r"\d{6}", value):
                    raise Problem("The passcode is six digits.")
            elif key == "citp_name":
                if not isinstance(value, str) or len(value.strip()) > 60 or any(ord(ch) < 32 or ord(ch) > 255 for ch in value):
                    raise Problem("The CITP name is up to 60 plain characters.")
                value = value.strip()
            elif key in ("osc_port", "psn_port"):
                if isinstance(value, bool) or not isinstance(value, int) or not 1024 <= value <= 65535:
                    raise Problem(f"The {'OSC' if key == 'osc_port' else 'PosiStageNet'} port must be a number from 1024 to 65535.")
            elif key == "psn_group":
                # A multicast group (224.0.0.0 to 239.255.255.255), or empty for what is sent to this computer's own address.
                parts = value.split(".") if isinstance(value, str) else []
                if value != "" and not (len(parts) == 4 and all(part.isdigit() and int(part) <= 255 for part in parts) and 224 <= int(parts[0]) <= 239):
                    raise Problem("The PosiStageNet group must be a multicast address such as 236.10.10.10, or empty.")
            elif key == "xchange_group":
                # It becomes one piece of a name on the network: no dots, nothing that is not plain.
                if not isinstance(value, str) or len(value) > 60 or re.search(r"[^A-Za-z0-9 _-]", value) or value != value.strip():
                    raise Problem("Group names may contain letters, digits, spaces, hyphens and underscores.")
            elif key == "xchange_name":
                if not isinstance(value, str) or len(value) > 80 or any(ord(ch) < 32 for ch in value):
                    raise Problem("That is not a valid station name.")
                value = value.strip()
            elif key == "output_protocol":
                if value not in ("artnet", "sacn"):
                    raise Problem("DMX goes out as Art-Net (artnet) or sACN (sacn).")
            elif key == "output_address":
                try:
                    address = ipaddress.IPv4Address(value.strip()) if isinstance(value, str) and value.strip() else None
                except ValueError:
                    raise Problem("Enter a network address such as 192.168.1.20.") from None
                if address is not None and address.is_loopback:
                    raise Problem("127.0.0.1 is this computer itself: choose its address on the lighting network.")
                value = str(address) if address is not None else ""
            elif key == "output_to":
                try:
                    value = ", ".join(dmx_out.read_receivers(value if isinstance(value, str) else "?"))
                except dmx_out.OutputError as error:
                    raise Problem(str(error)) from None
            elif key == "output_priority":
                if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 200:
                    raise Problem("An sACN priority is a number from 1 to 200.")
            elif key == "output_universes":
                try:
                    dmx_out.read_universes(value if isinstance(value, str) and len(value) <= 500 else "?")
                except dmx_out.OutputError as error:
                    raise Problem(str(error)) from None
                value = value.strip()
            elif key in ("xchange_uuid", "output_uuid"):
                if not isinstance(value, str) or (value and not re.fullmatch(r"[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}", value)):
                    raise Problem("That is not a valid station ID.")
            elif key == "plot_paper":
                if value != "auto" and value not in paperwork.PAPERS:
                    raise Problem("That is not a supported paper size.")
            elif key == "units":
                if value not in ("auto", "metric", "imperial"):
                    raise Problem("Lengths are in metres, in feet and inches, or as this computer's region has it.")
            elif key == "plot_units":
                if value != "auto" and value not in paperwork.UNITS:
                    raise Problem("Units must be metric or imperial.")
            elif key == "share_user":
                if not isinstance(value, str) or len(value) > 200 or any(ord(ch) < 32 for ch in value):
                    raise Problem("That is not a valid user name.")
            elif key == "preview_count":
                if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 64:
                    raise Problem("The preview fixture count must be between 1 and 64.")
            elif key == "engine":
                if not isinstance(value, str) or not value.strip() or "\x00" in value:
                    raise Problem("The engine setting must be the folder Unreal Engine is installed in.")
                value = value.strip()
            out[key] = value
        return out

    # The settings a visualizer that is open takes up as they change (LvShow, -LvPicture): how the
    # picture looks and how the camera flies. The window and its resolution wait for the next start.
    PICTURE = ("exposure", "haze", "haze_drift", "house_lights", "beams", "beam_detail", "beam_shadows", "floor_beams", "adapt_beams", "shadows", "megalights", "rig_haze",
               "floor", "floor_shade", "wet", "rain", "bloom", "motion_blur", "mouse_look", "look_speed", "move_speed", "invert_y")

    def _write_picture(self, values):
        try:
            with open(self._picture_path + ".part", "w", encoding="utf-8") as handle:
                json.dump({key: values[key] for key in self.PICTURE}, handle)
            os.replace(self._picture_path + ".part", self._picture_path)
        except OSError:
            pass    # the settings themselves are kept; an open visualizer just does not hear of it

    def update_settings(self, changes):
        with self._lock:
            values = self.settings()
            values.update(self._checked(changes))
            with open(self._settings_path + ".part", "w", encoding="utf-8") as handle:
                json.dump(values, handle, indent=2)
            os.replace(self._settings_path + ".part", self._settings_path)
            if any(key in self.PICTURE for key in changes):
                self._write_picture(values)
        if self.relay_enabled and any(key in changes for key in ("protocol", "dmx_address", "psn", "psn_group", "psn_port")):
            self.ensure_relay()    # listen where it now says
        if self._output and any(key.startswith("output_") for key in changes):
            self._open_output()    # send where it now says
        return values

    # ---------------------------------------------------------------------------------- state

    def _code_changed_at(self):
        try:
            return max(os.path.getmtime(path) for path in self.code_files)
        except OSError:
            return 0.0

    def _visualizer_built(self):
        """Whether there is a build of the visualizer at all, in use or kept for another engine (_bring_build)."""
        plugin = os.path.join("Plugins", "LightingVisualizer", "Binaries")
        places = [os.path.dirname(self.project), *(entry.path for entry in (os.scandir(self._builds_dir()) if os.path.isdir(self._builds_dir()) else ()))]
        return any("LvShow" in name for place in places for _, _, names in os.walk(os.path.join(place, plugin)) for name in names)

    def state(self):
        settings = self.settings()
        engine_found = os.path.exists(editor_binary(settings["engine"]))
        built = self._visualizer_built()
        return {
            "settings": settings,
            "addresses": local_addresses(),
            "engine_found": engine_found,
            "engines": self.engine_rows(),
            "project_built": built,
            "project_stale": self.visualizer_stale() if built else [False, ""],
            "build": self.build_state(),
            "core_built": os.path.exists(self.inspector),
            "setup": {key: value for key, value in self.setup_state().items() if key != "items"},
            "build_command": oslayer.build_command(settings["engine"], self.project),
            "share": self.share_state(),
            "run": self.run_state(),
            "relay": self.relay_state(),
            "output": self.output_state(),
            "units": self.window_units(),
            "plot": dict(zip(("paper", "units"), self.plot_choices()),
                         papers=[{"key": key, "label": entry[0]} for key, entry in paperwork.PAPERS.items()]),
            "library": self.library,
            "version": openviz_version(),
            "system": sys.platform,
            "file_manager": oslayer.file_manager(),
            # This process is still running the program as it was when Openviz was opened. If the
            # files have changed since, what the window does and what the docs say no longer match.
            "stale": self._code_changed_at() != self._code_stamp,
        }

    # ------------------------------------------------------------------------ files and shows

    def _summary(self, path):
        """What the core says about a .mvr or .gdtf, cached until the file changes."""
        try:
            stat = os.stat(path)
        except OSError:
            return {"error": "the file is gone"}
        swapped = 0
        if path.lower().endswith(".mvr"):
            # A show's stand-ins and its edits are part of what is said about it: which types are
            # still placeholders, and how many fixtures have no place.
            for beside in (self._types_path(path), self._edits_path(path)):
                try:
                    swapped += os.stat(beside).st_mtime
                except OSError:
                    pass
        cached = self._summaries.get(path)
        if cached and cached[:2] == (stat.st_mtime, (stat.st_size, swapped)):
            return cached[2]
        summary = {"types": [], "missing": [], "modes": [], "layer_list": [], "class_list": [], "bare": [], "standins": {}}
        if not os.path.exists(self.inspector):
            summary["unchecked"] = True
        else:
            try:
                done = subprocess.run([self.inspector, "--summary", path], capture_output=True, text=True,
                                      errors="replace", timeout=120)
                for line in done.stdout.splitlines():
                    parts = line.split("\t")
                    if parts[0] in ("type", "missing") and len(parts) == 3:
                        # A rig may name one fixture type with and without ".gdtf"; it is one type.
                        rows = summary["types" if parts[0] == "type" else "missing"]
                        name = parts[2][:-5] if parts[2].lower().endswith(".gdtf") else parts[2]
                        same = next((row for row in rows if row["name"] == name), None)
                        if same:
                            same["count"] += int(parts[1])
                        else:
                            rows.append({"count": int(parts[1]), "name": name})
                    elif parts[0] in ("layer", "class") and len(parts) == 4:
                        summary[f"{parts[0]}_list"].append({"name": parts[3], "fixtures": int(parts[1]), "pieces": int(parts[2])})
                    elif parts[0] == "mode" and len(parts) == 3:
                        summary["modes"].append({"name": parts[2], "footprint": int(parts[1])})
                    elif parts[0] == "bare" and len(parts) == 5:
                        # A type the file says next to nothing about: a console's placeholder.
                        summary["bare"].append({"spec": parts[4], "name": bare_type(parts[4]), "count": int(parts[1]), "silent": int(parts[2]), "channels": int(parts[3])})
                    elif parts[0] == "rig" and len(parts) == 4:
                        # The show as it was edited, with what was added and without what was taken out.
                        summary["rig"] = {"fixtures": int(parts[1]), "types": int(parts[2]), "universes": int(parts[3])}
                    elif parts[0] == "standin" and len(parts) == 3:
                        summary["standins"][parts[1]] = parts[2]
                    elif parts[0] in ("fixtures", "universes", "warnings", "unpatched", "unplaced", "without_type", "objects", "objects_with_shape",
                                      "layers", "classes") and len(parts) == 2:
                        summary[parts[0]] = int(parts[1])
                    elif len(parts) == 2:
                        summary[parts[0]] = parts[1].strip()
                if done.returncode != 0 and "error" not in summary:
                    summary["error"] = "the core could not read it"
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                summary["error"] = f"the check did not run ({error})"
        self._summaries[path] = (stat.st_mtime, (stat.st_size, swapped), summary)
        return summary

    def _placeholders(self, summary):
        """What still only dims: a show's placeholder types that nothing stands in for, or whose
        stand-in has gone from the library. Looked at afresh each time: the library changes."""
        have = {spec.casefold() for spec, file in summary.get("standins", {}).items() if os.path.isfile(os.path.join(self.fixtures_dir, file))}
        return [row for row in summary.get("bare", []) if row["spec"].casefold() not in have]

    @staticmethod
    def _types_path(mvr_path):
        return mvr_path[:-4] + ".types.xml"    # the fixture files that stand in for types of the show; written and read by the core

    def shows(self):
        rows, choices = [], self._engine_choices()
        # By name as the page shows it, without ".mvr": "Arena" before "Arena copy".
        for name in sorted(os.listdir(self.shows_dir), key=lambda entry: os.path.splitext(entry)[0].casefold()):
            path = os.path.join(self.shows_dir, name)
            if name.lower().endswith(".mvr") and os.path.isfile(path):
                summary = self._summary(path)
                rows.append(dict(summary, name=name, size=os.path.getsize(path), modified=int(os.path.getmtime(path)),
                                 edited=self._edited(path), hidden=self._hidden(path), groups=self._group_rows(path), placeholders=self._placeholders(summary),
                                 pieces=len(self._piece_list(path)), engine=choices.get(name, ""), **self.history(name)))
        return rows

    # ---------------------------------------------------------------------------- undo and redo

    # What a show is beside its rig file: what was changed in Openviz and in the Unreal Editor.
    # A change made from this page keeps these as they were before it and after it, so that it can
    # be undone, and redone, in order. Kept in library/history/, so that Openviz can be quit between.
    SIDE_FILES = (".edits.xml", ".types.xml", ".pieces.json", ".screens.json", ".hidden.json", ".paper.json", ".groups.json", ".focus.json", ".projectors.json", ".cues.json", ".control.json", ".present.json")    # not .levels.json: large, and never changed, only added to (show_control.py)
    UNDO_DEPTH = 50

    def _side_files(self, mvr_path):
        found = {}
        for ending in self.SIDE_FILES:
            try:
                with open(mvr_path[:-4] + ending, encoding="utf-8") as handle:
                    found[ending] = handle.read()
            except (OSError, UnicodeDecodeError):
                found[ending] = None
        return found

    def _history_path(self, name):
        return os.path.join(self.library, "history", name[:-4] + ".json")

    def _history(self, name):
        try:
            with open(self._history_path(name), encoding="utf-8") as handle:
                kept = json.load(handle)
            return {"undo": list(kept.get("undo", [])), "redo": list(kept.get("redo", []))}
        except (OSError, ValueError, AttributeError):
            return {"undo": [], "redo": []}

    def _keep_history(self, name, history):
        target = self._history_path(name)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump({"undo": history["undo"][-self.UNDO_DEPTH:], "redo": history["redo"][-self.UNDO_DEPTH:]}, handle)
        os.replace(target + ".part", target)

    def history(self, name):
        """What Undo and Redo would do to a show now: {"undo": what, "redo": what}, None where there is nothing."""
        kept = self._history(name)
        return {"undo": kept["undo"][-1]["what"] if kept["undo"] else None, "redo": kept["redo"][-1]["what"] if kept["redo"] else None}

    @contextlib.contextmanager
    def changing(self, name, what):
        """Around a change to a show made from this page: what its files were before, kept for Undo."""
        try:
            path = self._show_path(name)
        except Problem:
            yield    # not a show: the change says so itself
            return
        before = self._side_files(path)
        yield
        after = self._side_files(path)
        changed = [ending for ending in self.SIDE_FILES if before[ending] != after[ending]]
        if not changed:
            return
        with self._lock:
            kept = self._history(name)
            kept["undo"].append({"what": what, "at": int(time.time()), "before": {ending: before[ending] for ending in changed},
                                 "after": {ending: after[ending] for ending in changed}})
            kept["redo"] = []    # a new change: what was undone before it cannot be redone over it
            self._keep_history(name, kept)

    def _put_side_files(self, path, contents):
        for ending, text in contents.items():
            target = path[:-4] + ending
            if text is None:
                if os.path.exists(target):
                    os.remove(target)
            else:
                with open(target + ".part", "w", encoding="utf-8") as handle:
                    handle.write(text)
                os.replace(target + ".part", target)

    def undo(self, name):
        """Takes back the last change made to a show from this page. A show that is open follows."""
        return self._step_back_or_on(name, "undo")

    def redo(self, name):
        """Makes again the last change undone."""
        return self._step_back_or_on(name, "redo")

    def _step_back_or_on(self, name, which):
        path = self._show_path(name)
        with self._lock:
            kept = self._history(name)
            if not kept[which]:
                raise Problem("There is nothing to undo." if which == "undo" else "There is nothing to redo.")
            entry = kept[which][-1]
            now, then = (entry["after"], entry["before"]) if which == "undo" else (entry["before"], entry["after"])
            # Only over the files as that change left them: what was done since, in the Unreal Editor say, is not thrown away.
            current = self._side_files(path)
            if any(current[ending] != text for ending, text in now.items()):
                raise Problem(f"The show was changed since ({'in the Unreal Editor, or ' if self._run else ''}by hand), so "
                              f"{'undoing' if which == 'undo' else 'redoing'} \"{entry['what']}\" would discard those changes. Revert them manually instead.", code="changed_since")
            self._put_side_files(path, then)
            kept[which].pop()
            kept["redo" if which == "undo" else "undo"].append(entry)
            self._keep_history(name, kept)
        return dict(self.history(name), done=entry["what"], name=name)

    @staticmethod
    def _hidden_path(mvr_path):
        return mvr_path[:-4] + ".hidden.json"    # the layers and classes of a show that are not to be shown

    def _hidden(self, mvr_path):
        """What of a show is chosen not to be shown: {"layers": [...], "classes": [...], "fixtures": [...]};
        the fixtures are the ids of those in hidden groups, written there from the groups (_write_groups)."""
        try:
            with open(self._hidden_path(mvr_path), encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            kept = {}
        if not isinstance(kept, dict):
            kept = {}
        return {key: [name for name in kept.get(key, []) if isinstance(name, str)] if isinstance(kept.get(key), list) else []
                for key in ("layers", "classes", "fixtures")}

    def _write_hidden(self, mvr_path, hidden):
        target = self._hidden_path(mvr_path)
        if not any(hidden.get(key) for key in ("layers", "classes", "fixtures")):
            if os.path.exists(target):
                os.replace(target, target + ".was")    # everything shown again: set the old choice aside
            return
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump({key: hidden.get(key, []) for key in ("layers", "classes", "fixtures") if hidden.get(key) or key != "fixtures"}, handle, indent=1)
        os.replace(target + ".part", target)

    # Groups of fixtures of one's own: kept beside the show as "<show>.groups.json", {"groups": [{"id",
    # "name", "uuids", "hidden"}]}. A group can be selected in the patch, and hidden: the fixtures of
    # hidden groups are written into the hidden file (above), which the visualizer reads.
    @staticmethod
    def _groups_path(mvr_path):
        return mvr_path[:-4] + ".groups.json"

    def _group_list(self, mvr_path):
        try:
            with open(self._groups_path(mvr_path), encoding="utf-8") as handle:
                listed = json.load(handle).get("groups", [])
        except (OSError, ValueError, AttributeError):
            return []
        rows = []
        for entry in listed if isinstance(listed, list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not isinstance(entry.get("name"), str) or \
                    not isinstance(entry.get("uuids"), list) or any(row["id"] == entry["id"] for row in rows):
                continue
            rows.append({"id": entry["id"], "name": entry["name"], "uuids": [uuid for uuid in entry["uuids"] if isinstance(uuid, str)],
                         "hidden": entry.get("hidden") is True})
        return rows

    def _group_rows(self, mvr_path):
        return [dict(row, count=len(row["uuids"])) for row in self._group_list(mvr_path)]

    def _write_groups(self, mvr_path, rows):
        target = self._groups_path(mvr_path)
        if rows:
            with open(target + ".part", "w", encoding="utf-8") as handle:
                json.dump({"groups": rows}, handle, indent=1)
            os.replace(target + ".part", target)
        elif os.path.exists(target):
            os.remove(target)
        # What the visualizer hides: the fixtures of every hidden group.
        hidden = self._hidden(mvr_path)
        hidden["fixtures"] = sorted({uuid for row in rows if row["hidden"] for uuid in row["uuids"]})
        self._write_hidden(mvr_path, hidden)

    def _known_uuids(self, name, uuids):
        if not isinstance(uuids, list) or not uuids or any(not isinstance(uuid, str) for uuid in uuids) or len(uuids) > 10000:
            raise Problem("Select the fixtures for the group first.")
        known = {row["uuid"].upper(): row["uuid"] for row in self.show_detail(name)["fixtures"] if row.get("uuid")}
        missing = [uuid for uuid in uuids if uuid.upper() not in known]
        if missing:
            raise Problem(f"{len(missing)} fixture{'' if len(missing) == 1 else 's'} of that selection {'is' if len(missing) == 1 else 'are'} not in the show.")
        return list(dict.fromkeys(known[uuid.upper()] for uuid in uuids))

    @staticmethod
    def _group_name(text, rows, but=None):
        if not isinstance(text, str) or not text.strip() or len(text.strip()) > 60 or any(ord(ch) < 32 for ch in text):
            raise Problem("A group needs a name of up to 60 characters.")
        text = text.strip()
        if any(row["name"].casefold() == text.casefold() and row["id"] != but for row in rows):
            raise Problem(f"There is a group named {text} already.")
        return text

    def groups(self, name):
        return {"name": name, "groups": self._group_rows(self._show_path(name))}

    def add_group(self, name, group_name, uuids):
        """Keeps the fixtures given as a group of the show, under a name."""
        path = self._show_path(name)
        chosen = self._known_uuids(name, uuids)
        with self._lock:
            rows = self._group_list(path)
            taken = {row["id"] for row in rows}
            number = next(n for n in range(1, len(rows) + 2) if f"group-{n}" not in taken)
            rows.append({"id": f"group-{number}", "name": self._group_name(group_name, rows), "uuids": chosen, "hidden": False})
            self._write_groups(path, rows)
        return dict(self.groups(name), added=f"group-{number}")

    def set_group(self, name, group_id, changes):
        """Renames a group, hides or shows it, replaces its fixtures or adds to them."""
        path = self._show_path(name)
        if not isinstance(changes, dict) or not changes or any(key not in ("name", "hidden", "uuids", "add") for key in changes):
            raise Problem("A group has a name, its fixtures and whether it is hidden.")
        with self._lock:
            rows = self._group_list(path)
            row = next((row for row in rows if row["id"] == group_id), None)
            if row is None:
                raise Problem("That group is no longer in the show.")
            if "name" in changes:
                row["name"] = self._group_name(changes["name"], rows, but=group_id)
            if "hidden" in changes:
                if not isinstance(changes["hidden"], bool):
                    raise Problem("Hidden must be on or off.")
                row["hidden"] = changes["hidden"]
            if "uuids" in changes:
                row["uuids"] = self._known_uuids(name, changes["uuids"])
            if "add" in changes:
                row["uuids"] = list(dict.fromkeys(row["uuids"] + self._known_uuids(name, changes["add"])))
            self._write_groups(path, rows)
        return self.groups(name)

    def remove_group(self, name, group_id):
        """Takes a group away; its fixtures stay in the show, and are shown again if it was hidden."""
        path = self._show_path(name)
        with self._lock:
            rows = self._group_list(path)
            if not any(row["id"] == group_id for row in rows):
                raise Problem("That group is no longer in the show.")
            self._write_groups(path, [row for row in rows if row["id"] != group_id])
        return self.groups(name)

    # Focus points of one's own: places on stage that lights are aimed at, kept beside the show as
    # "<show>.focus.json", {"points": [{"id", "name", "x", "y", "z"}]} (millimetres, in the rig file's
    # coordinates: x toward stage left, y upstage, z up). They are listed after the rig file's own,
    # which cannot be changed here; the plot marks both, and the paperwork says what is focused where.
    @staticmethod
    def _focus_path(mvr_path):
        return mvr_path[:-4] + ".focus.json"

    def _focus_list(self, mvr_path):
        try:
            with open(self._focus_path(mvr_path), encoding="utf-8") as handle:
                listed = json.load(handle).get("points", [])
        except (OSError, ValueError, AttributeError):
            return []
        rows = []
        for entry in listed if isinstance(listed, list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not isinstance(entry.get("name"), str) or \
                    any(row["id"] == entry["id"] for row in rows):
                continue
            try:
                at = [float(entry.get(axis, 0)) for axis in "xyz"]
            except (TypeError, ValueError):
                continue
            if all(math.isfinite(value) for value in at):
                rows.append({"id": entry["id"], "name": entry["name"], "x": at[0], "y": at[1], "z": at[2]})
        return rows

    def _write_focus(self, mvr_path, rows):
        target = self._focus_path(mvr_path)
        if rows:
            with open(target + ".part", "w", encoding="utf-8") as handle:
                json.dump({"points": rows}, handle, indent=1)
            os.replace(target + ".part", target)
        elif os.path.exists(target):
            os.remove(target)

    def _own_focus_points(self, mvr_path):
        """A show's own focus points as the patch lists them, beside the rig file's."""
        return [{"uuid": row["id"], "name": row["name"], "place": [row["x"], row["y"], row["z"]], "own": True} for row in self._focus_list(mvr_path)]

    @staticmethod
    def _focus_name(text, rows, but=None):
        if not isinstance(text, str) or not text.strip() or len(text.strip()) > 60 or any(ord(ch) < 32 for ch in text):
            raise Problem("A focus point needs a name of up to 60 characters.")
        text = text.strip()
        if any(row["name"].casefold() == text.casefold() and row["id"] != but for row in rows):
            raise Problem(f"There is a focus point named {text} already.")
        return text

    @staticmethod
    def _focus_place(value, axis):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or abs(value) > 1000000:
            raise Problem(f"A focus point's {axis.upper()} must be a number of millimetres, within a kilometre of the rig's origin.")
        return round(float(value), 1)

    def focus_points(self, name):
        """Every focus point of a show: the rig file's own first, then those added here ("own")."""
        return {"name": name, "points": self.show_detail(name)["focus_points"]}

    def add_focus_point(self, name, label, place):
        """A focus point of the show's own: a name and where it is ([x, y, z], millimetres)."""
        path = self._show_path(name)
        if not isinstance(place, list) or len(place) != 3:
            raise Problem("A focus point needs X, Y and Z.")
        with self._lock:
            rows = self._focus_list(path)
            if len(rows) >= 500:
                raise Problem("A show holds up to 500 focus points of its own.")
            taken = {row["id"] for row in rows}
            number = next(n for n in range(1, len(rows) + 2) if f"focus-{n}" not in taken)
            rows.append({"id": f"focus-{number}", "name": self._focus_name(label, rows),
                         **{axis: self._focus_place(place[index], axis) for index, axis in enumerate("xyz")}})
            self._write_focus(path, rows)
        return dict(self.focus_points(name), added=f"focus-{number}")

    def set_focus_point(self, name, point_id, changes):
        """Renames or moves one of the show's own focus points."""
        path = self._show_path(name)
        if not isinstance(changes, dict) or not changes or any(key not in ("name", "x", "y", "z") for key in changes):
            raise Problem("A focus point has a name and X, Y and Z.")
        with self._lock:
            rows = self._focus_list(path)
            row = next((row for row in rows if row["id"] == point_id), None)
            if row is None:
                raise Problem("That focus point is not one added in Openviz, or is no longer in the show.")
            if "name" in changes:
                row["name"] = self._focus_name(changes["name"], rows, but=point_id)
            for axis in "xyz":
                if axis in changes:
                    row[axis] = self._focus_place(changes[axis], axis)
            self._write_focus(path, rows)
        return self.focus_points(name)

    def remove_focus_point(self, name, point_id):
        """Takes one of the show's own focus points away. Fixtures aimed at it stay as they are aimed."""
        path = self._show_path(name)
        with self._lock:
            rows = self._focus_list(path)
            if not any(row["id"] == point_id for row in rows):
                raise Problem("That focus point is not one added in Openviz, or is no longer in the show.")
            self._write_focus(path, [row for row in rows if row["id"] != point_id])
        return self.focus_points(name)

    def set_hidden(self, name, layers, classes):
        """Chooses which layers and classes of a show are left out the next time it is opened."""
        path = self._show_path(name)
        summary = self._summary(path)
        known = {"layers": {row["name"] for row in summary.get("layer_list", [])}, "classes": {row["name"] for row in summary.get("class_list", [])}}
        wanted = {}
        for key, names in (("layers", layers), ("classes", classes)):
            if not isinstance(names, list) or any(not isinstance(entry, str) for entry in names):
                raise Problem("Layers and classes must be given as lists of names.")
            unknown = [entry for entry in names if entry not in known[key]]
            if unknown:
                raise Problem(f"{name} has no {'layer' if key == 'layers' else 'class'} named {unknown[0]}.")
            wanted[key] = sorted(set(names), key=str.casefold)
        wanted["fixtures"] = self._hidden(path)["fixtures"]    # those of hidden groups stay hidden
        self._write_hidden(path, wanted)
        return {"hidden": self._hidden(path)}

    # ------------------------------------------------------------------- exchange with the console

    def _make_station(self, name, station_uuid, group):
        return mvr_xchange.Station(name, station_uuid, group, self.received_dir, addresses=local_addresses())

    def xchange_apply(self):
        """Starts, stops or restarts this computer's MVR-xchange station to match the settings."""
        with self._lock:
            settings = self.settings()
            wanted = self._xchange_allowed and settings["xchange"] and bool(settings["xchange_group"])
            station = self._station
            name = settings["xchange_name"] or f"Openviz on {socket.gethostname().split('.')[0]}"
            if station and (not wanted or station.group != settings["xchange_group"] or station.name != name):
                station.stop()
                self._station = station = None
            if wanted and not station:
                station_uuid = settings["xchange_uuid"]
                if not station_uuid:
                    station_uuid = str(uuid.uuid4())
                    self.update_settings({"xchange_uuid": station_uuid})
                # What was fetched before is in the shows by now, and no station can ask for it any more.
                shutil.rmtree(self.received_dir, ignore_errors=True)
                station = self._make_station(name, station_uuid, settings["xchange_group"])
                try:
                    station.start()
                except OSError as error:
                    raise Problem(f"MVR-xchange could not be started: {error}") from None
                self._station = station
        return self.xchange_state()

    def xchange_state(self):
        settings = self.settings()
        station = self._station
        state = {"on": settings["xchange"], "group": settings["xchange_group"], "name": settings["xchange_name"],
                 "default_name": f"Openviz on {socket.gethostname().split('.')[0]}", "running": bool(station), "stations": [], "groups": {}, "offers": [], "trouble": ""}
        if station:
            state.update({key: value for key, value in station.state().items() if key in ("stations", "groups", "offers", "trouble")})
        elif settings["xchange"] and not settings["xchange_group"]:
            state["trouble"] = "Name the group to be in."
        return state

    def xchange_set(self, on=None, group=None, name=None):
        changes = {key: value for key, value in (("xchange", on), ("xchange_group", group), ("xchange_name", name)) if value is not None}
        if changes:
            self.update_settings(changes)
        return self.xchange_apply()

    def xchange_groups(self):
        """A fresh look at the MVR-xchange groups on the network: {"groups": {name: other stations},
        "mine": the group this computer is in, or ""}. This computer's own station is not counted,
        so being alone in a group reads as nobody being there, which is the case."""
        station = self._station
        groups = {}
        if not self._xchange_allowed:
            return {"groups": groups, "mine": ""}
        for entry in mvr_xchange.find_stations(1.5, local_addresses(), [self.settings()["xchange_group"]]):
            if station and mvr_xchange.same(entry["uuid"], station.uuid):
                continue
            spelled = station.group if station and mvr_xchange.in_group(entry["group"], station.group) else \
                next((name for name in groups if name.casefold() == entry["group"].casefold()), entry["group"])
            groups[spelled] = groups.get(spelled, 0) + 1
        return {"groups": groups, "mine": station.group if station else ""}

    def xchange_fetch(self, file_uuid):
        """Fetches a rig another station offered, and takes it in as a dropped file would be."""
        station = self._station
        if not station:
            raise Problem("MVR-xchange is not on. Join a group under Connections first.")
        try:
            path = station.fetch(file_uuid)
        except mvr_xchange.Refused as error:
            raise Problem(str(error)) from None
        return self.add_file(os.path.basename(path), path)

    def xchange_send(self, name, comment=""):
        """Offers a show to the group, with the changes made here written into it."""
        station = self._station
        if not station:
            raise Problem("MVR-xchange is not on. Join a group under Connections first.")
        if not isinstance(comment, str) or len(comment) > 500:
            raise Problem("That comment is too long.")
        answer = self.export_show(name)
        offer = station.commit(os.path.join(self.exports_dir, answer["file"]), comment.strip(), file_name=name)
        return {"file": answer["file"], "told": offer["told"], "stations": len(station.state()["stations"])}

    # ----------------------------------------------------------------------------- set pieces

    # The kinds of set piece there are and what each is when nothing more is said: width, depth,
    # height in millimetres, its grey, where a new one is set down, and what its measures are
    # called. The shapes are made by the core (vizcore/pieces.h, default_piece): keep the two alike.
    PIECES = {
        "deck": {"label": "Deck", "size": (2440.0, 2440.0, 600.0), "grey": 0.03, "at": (0.0, 0.0, 0.0)},
        "drape": {"label": "Drape", "size": (12000.0, 40.0, 7000.0), "grey": 0.012, "at": (0.0, 6000.0, 0.0), "fullness": 0.5},
        "truss": {"label": "Truss", "size": (12000.0, 290.0, 290.0), "grey": 0.45, "at": (0.0, 0.0, 6000.0)},
        "box": {"label": "Box", "size": (1000.0, 1000.0, 1000.0), "grey": 0.08, "at": (0.0, 0.0, 0.0)},
        "person": {"label": "Person", "size": (500.0, 300.0, 1750.0), "grey": 0.25, "at": (0.0, 0.0, 0.0)},
        "circle": {"label": "Truss circle", "size": (8000.0, 290.0, 290.0), "grey": 0.45, "at": (0.0, 0.0, 6000.0)},
        "corner": {"label": "Truss corner", "size": (2000.0, 290.0, 290.0), "grey": 0.45, "at": (0.0, 0.0, 6000.0)},
        "triangle": {"label": "Triangle truss", "size": (8000.0, 290.0, 290.0), "grey": 0.45, "at": (0.0, 0.0, 6000.0)},
        "pipe": {"label": "Pipe", "size": (10000.0, 48.0, 48.0), "grey": 0.04, "at": (0.0, 0.0, 6000.0)},
        "boom": {"label": "Boom", "size": (450.0, 48.0, 3000.0), "grey": 0.04, "at": (0.0, 0.0, 0.0)},
        "crowd": {"label": "Crowd", "size": (12000.0, 8000.0, 1750.0), "grey": 0.12, "at": (0.0, -9000.0, 0.0)},
        "stairs": {"label": "Stairs", "size": (1200.0, 1200.0, 600.0), "grey": 0.03, "at": (0.0, -2000.0, 0.0)},
        "rail": {"label": "Guard rail", "size": (2440.0, 48.0, 1070.0), "grey": 0.03, "at": (0.0, 1190.0, 600.0)},    # on the edge of a new deck
        "mirror": {"label": "Mirror", "size": (1000.0, 20.0, 2000.0), "grey": 0.9, "at": (0.0, 2000.0, 0.0)},
        "ball": {"label": "Mirror ball", "size": (500.0, 500.0, 500.0), "grey": 0.9, "at": (0.0, 0.0, 5000.0), "spin": 1.5},
        # What a band, a speaker and a crew bring on: the core has their shapes (core/src/gear.cpp; keep the sizes and colours alike).
        "drums": {"label": "Drum kit", "size": (2000.0, 1800.0, 1450.0), "colour": (0.30, 0.02, 0.02), "at": (0.0, 2000.0, 0.0), "group": "Band"},
        "keys": {"label": "Keyboard", "size": (1300.0, 550.0, 980.0), "colour": (0.02, 0.02, 0.022), "at": (-2500.0, 1000.0, 0.0), "group": "Band"},
        "piano": {"label": "Grand piano", "size": (2650.0, 1500.0, 1750.0), "colour": (0.008, 0.008, 0.009), "at": (-3000.0, 1000.0, 0.0), "group": "Band"},
        "amp": {"label": "Guitar combo", "size": (660.0, 280.0, 560.0), "colour": (0.015, 0.015, 0.015), "at": (1500.0, 1500.0, 0.0), "group": "Band"},
        "stack": {"label": "Amplifier stack", "size": (760.0, 360.0, 1060.0), "colour": (0.015, 0.015, 0.015), "at": (2500.0, 1500.0, 0.0), "group": "Band"},
        "mic": {"label": "Microphone stand", "size": (270.0, 300.0, 1600.0), "colour": (0.02, 0.02, 0.02), "at": (0.0, -1500.0, 0.0), "group": "Band"},
        "musicstand": {"label": "Music stand", "size": (500.0, 450.0, 1200.0), "colour": (0.015, 0.015, 0.015), "at": (0.0, -1000.0, 0.0), "group": "Band"},
        "wedge": {"label": "Monitor wedge", "size": (620.0, 480.0, 380.0), "colour": (0.015, 0.015, 0.015), "at": (0.0, -2600.0, 0.0), "group": "Sound and Crew"},
        "linearray": {"label": "Line array", "size": (1120.0, 750.0, 2600.0), "colour": (0.015, 0.015, 0.015), "at": (-8000.0, -2000.0, 5000.0), "group": "Sound and Crew"},
        "sub": {"label": "Subwoofers", "size": (1200.0, 850.0, 1100.0), "colour": (0.015, 0.015, 0.015), "at": (-6000.0, -4000.0, 0.0), "group": "Sound and Crew"},
        "mixdesk": {"label": "Mixing desk", "size": (1700.0, 950.0, 1200.0), "colour": (0.02, 0.02, 0.022), "at": (0.0, -16000.0, 0.0), "group": "Sound and Crew"},
        "tv": {"label": "TV on a stand", "size": (1240.0, 600.0, 1850.0), "colour": (0.012, 0.012, 0.012), "at": (3000.0, 0.0, 0.0), "group": "Sound and Crew"},
        "case": {"label": "Flight case", "size": (1200.0, 600.0, 850.0), "colour": (0.012, 0.012, 0.014), "at": (5000.0, 3000.0, 0.0), "group": "Sound and Crew"},
        "barrier": {"label": "Crowd barrier", "size": (6000.0, 1150.0, 1200.0), "colour": (0.42, 0.43, 0.45), "at": (0.0, -6000.0, 0.0), "group": "Sound and Crew"},
        "lectern": {"label": "Lectern", "size": (650.0, 500.0, 1180.0), "colour": (0.09, 0.045, 0.02), "at": (0.0, -1500.0, 0.0), "group": "Furniture"},
        "table": {"label": "Table", "size": (1830.0, 760.0, 740.0), "colour": (0.02, 0.02, 0.022), "at": (0.0, 0.0, 0.0), "group": "Furniture"},
        "chair": {"label": "Chair", "size": (480.0, 540.0, 880.0), "colour": (0.05, 0.05, 0.055), "at": (0.0, 0.0, 0.0), "group": "Furniture"},
        "stool": {"label": "Bar stool", "size": (400.0, 400.0, 760.0), "colour": (0.09, 0.045, 0.02), "at": (0.0, -1000.0, 0.0), "group": "Furniture"},
        "cross": {"label": "Cross", "size": (1500.0, 120.0, 2600.0), "colour": (0.14, 0.07, 0.03), "at": (0.0, 4000.0, 0.0), "group": "Furniture"},
        "model": {"label": "Model", "size": (1000.0, 1000.0, 1000.0), "grey": 0.5, "at": (0.0, 0.0, 0.0)},
    }
    # What somebody on stage does (core/src/gear.cpp, dressed_person), and what a new one wears: no two that follow one another alike.
    POSES = {"stand": "Standing", "speak": "Speaking", "sing": "Singing", "guitar": "Playing Guitar", "keys": "At a Keyboard", "piano": "At a Piano", "drums": "At the Drums", "sit": "Sitting", "praise": "Arms Raised"}
    CLOTHES = (((0.03, 0.05, 0.12), 2), ((0.16, 0.16, 0.17), 4), ((0.20, 0.03, 0.03), 1), ((0.03, 0.08, 0.05), 5), ((0.012, 0.012, 0.014), 3), ((0.22, 0.17, 0.10), 6))
    WALKERS = ("person", "box", "deck", "model")    # what can be given a path to move along
    FINISHES = ("", "matte", "satin", "gloss", "metal")
    MODEL_UNITS = ("", "mm", "cm", "m", "in", "ft")

    @staticmethod
    def _pieces_path(mvr_path):
        return mvr_path[:-4] + ".pieces.json"    # the set pieces added to a show; read by LvShow, which takes changes up while it runs

    @classmethod
    def _checked_piece(cls, entry):
        """A set piece as it should be, or a Problem saying what is wrong with it. What is missing is as its kind usually is."""
        kind = entry.get("kind")
        if kind not in cls.PIECES:
            raise Problem("There is no set piece of that kind.")
        usual = cls.PIECES[kind]

        def number(key, otherwise, low, high, wrong):
            value = entry.get(key, otherwise)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not low <= value <= high:
                raise Problem(wrong)
            return round(float(value), 3)

        name = entry.get("name", "")
        if not isinstance(name, str) or len(name) > 100 or any(ord(character) < 32 for character in name):
            raise Problem("That name cannot be used.")
        colour = entry.get("colour", usual.get("colour") or [usual["grey"]] * 3)
        if not isinstance(colour, (list, tuple)) or len(colour) != 3 or any(isinstance(part, bool) or not isinstance(part, (int, float)) or not 0 <= part <= 1 for part in colour):
            raise Problem("A colour must be three numbers from 0 to 1 (red, green, blue).")
        out = {"kind": kind, "name": name.strip(), "colour": [round(float(part), 4) for part in colour]}
        for key, otherwise in zip(("width", "depth", "height"), usual["size"]):
            out[key] = number(key, otherwise, 1, 100000, "A set piece measures between a millimetre and 100 metres each way.")
        for key, otherwise in zip(("x", "y", "z"), usual["at"]):
            out[key] = number(key, otherwise, -500000, 500000, "A set piece stands within 500 metres of the middle of the stage.")
        out["turn"] = number("turn", 0.0, -360, 360, "A set piece is turned by between -360 and 360 degrees.")
        for key in ("rx", "ry"):    # one that does not stand upright: about X, then Y, before it is turned
            angle = number(key, 0.0, -360, 360, "A set piece is rotated by between -360 and 360 degrees.")
            if angle:
                out[key] = angle
        if kind == "drape":
            out["fullness"] = number("fullness", usual["fullness"], 0, 1, "A drape's fullness is between 0% (flat) and 100% (twice as much cloth as width).")
        if kind == "deck":
            if not isinstance(entry.get("legs", False), bool):
                raise Problem("A deck stands on legs or is closed to the floor.")
            if entry.get("legs"):
                out["legs"] = True
        if entry.get("finish", "") not in cls.FINISHES or (entry.get("finish") and kind == "model"):
            raise Problem("A finish is matte, satin, gloss or metal; a model brings its own.")
        if entry.get("finish"):
            out["finish"] = entry["finish"]
        if kind == "person":
            skin, pose, lower = entry.get("skin", 0), entry.get("pose") or "", entry.get("lower")
            if isinstance(skin, bool) or not isinstance(skin, int) or not 0 <= skin <= 6:
                raise Problem("A person is a plain figure, or wears clothes and has one of six skin tones.")
            if pose and pose not in cls.POSES:
                raise Problem(f"A person can be {', '.join(cls.POSES.values()).lower()}.")
            if skin:
                out.update(skin=skin, pose=pose or "stand")
                if lower is not None:
                    if not isinstance(lower, (list, tuple)) or len(lower) != 3 or any(isinstance(part, bool) or not isinstance(part, (int, float)) or not 0 <= part <= 1 for part in lower):
                        raise Problem("A colour must be three numbers from 0 to 1 (red, green, blue).")
                    out["lower"] = [round(float(part), 4) for part in lower]
        if kind == "mirror":
            out["tilt"] = number("tilt", 0.0, -90, 90, "A mirror is tilted by between -90 degrees (facing down) and 90 (facing up).")
        if kind == "ball":
            out["spin"] = number("spin", usual["spin"], -60, 60, "A mirror ball turns at most 60 times a minute, either way.")
        tracker = entry.get("tracker")
        if tracker not in (None, 0, ""):
            # Where a tracking system's tracker of that number is (PosiStageNet), the piece goes, while a show is watched.
            if isinstance(tracker, bool) or not isinstance(tracker, int) or not 1 <= tracker <= 65535:
                raise Problem("A tracker is a number from 1 to 65535.")
            follow_height = entry.get("follow_height", False)
            if not isinstance(follow_height, bool):
                raise Problem("Following the tracker's height is on or off.")
            out.update(tracker=tracker, follow_height=follow_height)
        walk = entry.get("walk")
        if walk:
            # A path it walks while a show is watched, from its own place through these points: a performer without a tracking system.
            if kind not in cls.WALKERS:
                raise Problem("Only people, boxes, decks and models can move along a path.")
            points = walk.get("points") if isinstance(walk, dict) else None
            if not isinstance(points, list) or not 1 <= len(points) <= 50 or any(not isinstance(point, list) or len(point) != 2 or any(isinstance(part, bool) or not isinstance(part, (int, float)) or not abs(part) <= 500000 for part in point) for point in points):
                raise Problem("A path has 1 to 50 points on the stage.")
            speed, rest, round_trip = walk.get("speed", 1200), walk.get("rest", 1), walk.get("round", False)
            if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not 50 <= speed <= 10000:
                raise Problem("Walking speed is between 0.05 and 10 metres a second.")
            if isinstance(rest, bool) or not isinstance(rest, (int, float)) or not 0 <= rest <= 3600:
                raise Problem("The rest at each point is between 0 seconds and an hour.")
            if not isinstance(round_trip, bool):
                raise Problem("A path goes there and back, or round.")
            out["walk"] = {"points": [[round(float(part), 1) for part in point] for point in points], "speed": round(float(speed), 1), "rest": round(float(rest), 2), "round": round_trip}
        picture = entry.get("picture", "")
        if picture:
            # A picture on its side toward the house: a printed backdrop, a sign.
            if kind not in ("drape", "box", "deck") or not isinstance(picture, str) or not os.path.isabs(picture) or \
                    not picture.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                raise Problem("Only drapes, boxes and decks can carry a picture (PNG, JPEG or BMP, given with its full path).")
            out["picture"] = picture
        if kind == "model":
            # A model file of the models folder, as big as it is: what its numbers are and which way is up.
            file, units, up = entry.get("file"), entry.get("units", ""), entry.get("up", "")
            if not isinstance(file, str) or os.path.basename(file) != file or not file.lower().endswith(MODEL_ENDINGS):
                raise Problem(f"Choose a 3D model file ({MODEL_KINDS}) from your models.")
            if units not in cls.MODEL_UNITS:
                raise Problem("Model units must be millimetres, centimetres, metres, inches, feet, or as in the file.")
            if up not in ("", "y", "z"):
                raise Problem("The up axis must be Y, Z, or as in the file.")
            out.update(file=file, units=units, up=up)
        return out

    def _piece_list(self, mvr_path):
        """A show's set pieces: the entries of its pieces file that are as they should be."""
        try:
            with open(self._pieces_path(mvr_path), encoding="utf-8") as handle:
                listed = json.load(handle).get("pieces", [])
        except (OSError, ValueError, AttributeError):
            return []
        rows = []
        for entry in listed if isinstance(listed, list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"] or any(row["id"] == entry["id"] for row in rows):
                continue
            try:
                rows.append(dict(self._checked_piece(entry), id=entry["id"]))
            except Problem:
                continue
        return rows

    def _write_pieces(self, mvr_path, rows):
        target = self._pieces_path(mvr_path)
        if not rows:
            if os.path.exists(target):
                os.remove(target)
            return
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump({"pieces": rows}, handle, indent=1)
        os.replace(target + ".part", target)

    def pieces(self, name):
        """The set pieces added to a show, the kinds there are to add, and the model files there are."""
        path = self._show_path(name)
        rows = self._piece_list(path)
        for row in rows:
            if row["kind"] == "model" and not os.path.isfile(os.path.join(self.models_dir, row["file"])):
                row["trouble"] = "its model file is no longer among the models"
        return {"name": name, "pieces": rows, "models": [entry["name"] for entry in self.models()],
                "kinds": [{"kind": kind, "label": usual["label"], "size": list(usual["size"]), "group": usual.get("group", "")} for kind, usual in self.PIECES.items()],
                "poses": [{"pose": pose, "label": label} for pose, label in self.POSES.items()]}

    # -------------------------------------------------------------------------- model files

    def models(self):
        """The model files there are for set pieces, by name."""
        try:
            names = sorted((entry for entry in os.listdir(self.models_dir) if entry.lower().endswith(MODEL_ENDINGS)), key=str.casefold)
        except OSError:
            names = []
        return [{"name": entry, "size": os.path.getsize(os.path.join(self.models_dir, entry))} for entry in names]

    def _add_model(self, name, source_path, extra=()):
        """Takes in a model file (and, for an OBJ chosen from its folder, its MTL file and pictures)."""
        if os.path.getsize(source_path) > 1 << 30:
            raise Problem("Model files larger than 1 GB are not supported.")
        with open(source_path, "rb") as handle:
            head = handle.read(4)
        lower = str(name).lower()
        if lower.endswith(".glb") and head != b"glTF":
            raise Problem(f"{os.path.basename(str(name))} is not a binary glTF file.")
        if lower.endswith(".3ds") and head[:2] != b"MM":
            raise Problem(f"{os.path.basename(str(name))} is not a 3DS file.")
        extension = next(ending for ending in MODEL_ENDINGS if lower.endswith(ending))
        # Read by the core before it is kept, where it sits with the files it names: a model that cannot
        # be read, or that holds nothing beams could land on, is refused here with the reason.
        if extension in (".gltf", ".fbx", ".dxf") and os.path.exists(self.inspector):
            said = self._model_facts(source_path, extension)
            if said["error"]:
                beside = " A text glTF keeps its data in files beside it, which a dropped file does not bring: add it with 3D Model File… in a show's Set Pieces, or use GLB." \
                    if extension == ".gltf" and not extra and "buffer" in said["error"] + " ".join(said["warnings"]) else ""
                raise Problem(f"{os.path.basename(str(name))} cannot be used: {said['error']}.{beside}")
        else:
            said = {"warnings": []}
        os.makedirs(self.models_dir, exist_ok=True)
        warnings = [f"{os.path.basename(str(name))}: {text[0].upper()}{text[1:]}." for text in said["warnings"] if text]
        with self._lock:
            target = os.path.join(self.models_dir, safe_name(name, extension))
            if os.path.exists(target):
                if _same_file(target, source_path):
                    return {"kind": "model", "name": os.path.basename(target), "already_here": True, "warnings": warnings}
                stem, number = os.path.basename(target)[:-len(extension)], 2
                while os.path.exists(os.path.join(self.models_dir, f"{stem} ({number}){extension}")):
                    number += 1
                target = os.path.join(self.models_dir, f"{stem} ({number}){extension}")
            shutil.copyfile(source_path, target + ".part")
            os.replace(target + ".part", target)
            for path in extra:    # what the model names beside itself: kept by their own names, a different one already here is kept
                there = os.path.join(self.models_dir, os.path.basename(path))
                if os.path.exists(there) and not _same_file(there, path):
                    warnings.append(f"A different {os.path.basename(path)} is among the models already: that one was kept.")
                elif not os.path.exists(there):
                    shutil.copyfile(path, there)
        if extension == ".obj" and not extra:
            warnings.append("An OBJ file's colours and pictures are in its MTL file and pictures beside it, which a dropped file does not bring: "
                            "add it with 3D Model File… in a show's Set Pieces to have them, or use GLB, which carries them inside.")
        return {"kind": "model", "name": os.path.basename(target), "renamed": os.path.basename(target) != safe_name(name, extension), "warnings": warnings}

    def import_model(self):
        """Has the user choose a model file in the system's file window and takes it in, with an
        OBJ's MTL file and the pictures that names, from the folder it is in."""
        command = oslayer.choose_file_command("model")
        if command is None:
            raise Problem("Drop the model file on this window instead.", code="no_chooser")
        try:
            done = self._run_chooser(command)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The file browser could not be opened: {error}") from None
        if done.returncode != 0:
            if "-128" in done.stderr or done.returncode == 3:
                return {"name": ""}
            raise Problem(f"The file browser could not be opened: {done.stderr.strip() or 'no reason given'}")
        path = done.stdout.strip()
        if not path.lower().endswith(MODEL_ENDINGS) or not os.path.isfile(path):
            closed = next((why for ending, why in CLOSED_MODELS.items() if path.lower().endswith(ending)), None)
            raise Problem(f"That file is in {closed}." if closed else f"That is not a model file Openviz reads ({MODEL_KINDS}).")
        return self._add_model(os.path.basename(path), path, model_companions(path))

    def _model_facts(self, path, extension):
        """What the core makes of a model file where it lies: {"error", "warnings", "size"} (metres)."""
        # The core tells a model's kind by its ending: a file dropped on the window arrives under another name.
        asked = path
        if not path.lower().endswith(extension):
            asked = path + extension
            try:
                os.link(path, asked)
            except OSError:
                shutil.copyfile(path, asked)
        try:
            done = subprocess.run([self.inspector, "--model", asked], capture_output=True, text=True, errors="replace", timeout=300)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"error": f"it could not be read ({error})", "warnings": [], "size": None}
        finally:
            if asked != path:
                with contextlib.suppress(OSError):
                    os.remove(asked)
        facts = {"error": "", "warnings": [], "size": None}
        for line in done.stdout.splitlines():
            parts = line.split("\t")
            if parts[0] == "error" and len(parts) >= 2 and not facts["error"]:
                facts["error"] = parts[1].rstrip(".")
            elif parts[0] == "warning" and len(parts) >= 2:
                facts["warnings"].append(parts[1].rstrip("."))
            elif parts[0] == "model" and len(parts) == 6:
                with contextlib.suppress(ValueError):
                    facts["size"] = [float(part) for part in parts[3:6]]
        if done.returncode != 0 and not facts["error"]:
            facts["error"] = "it could not be read"
        return facts

    def performers(self, name):
        """Whom a camera can follow in a show: its people first, then whatever else moves."""
        path = os.path.join(self.shows_dir, name)
        rows = self._piece_list(path) if name.lower().endswith(".mvr") else []
        return [{"id": row["id"], "name": row["name"]} for row in rows if row["kind"] == "person"] + \
               [{"id": row["id"], "name": row["name"]} for row in rows if row["kind"] != "person" and (row.get("walk") or row.get("tracker"))]

    def add_piece(self, name, kind, changes=None):
        """Adds a set piece to a show: a deck, a drape, a length of truss, a box or a person, as that
        kind usually is unless `changes` says otherwise. A show that is open shows it at once."""
        path = self._show_path(name)
        if not isinstance(changes, (dict, type(None))):
            raise Problem("Specify the set piece's properties.")
        with self._lock:
            rows = self._piece_list(path)
            if len(rows) >= 500:
                raise Problem("A show can have up to 500 set pieces.")
            changes = dict(changes or {})
            if kind == "person" and "skin" not in changes:
                # Dressed, and otherwise than whoever came before.
                colour, tone = self.CLOTHES[sum(1 for row in rows if row["kind"] == "person") % len(self.CLOTHES)]
                changes.setdefault("skin", tone)
                changes.setdefault("colour", list(colour))
            piece = self._checked_piece(dict(changes, kind=kind))
            if kind == "model" and not os.path.isfile(os.path.join(self.models_dir, piece["file"])):
                raise Problem(f"{piece['file']} is not in your 3D models. Drop the file on this window or browse for it first.")
            if kind == "model" and not piece["name"]:
                piece["name"] = os.path.splitext(piece["file"])[0]
            if not piece["name"]:
                count = 1 + sum(1 for row in rows if row["kind"] == kind)
                while any(row["name"] == f"{self.PIECES[kind]['label']} {count}" for row in rows):
                    count += 1
                piece["name"] = f"{self.PIECES[kind]['label']} {count}"
            number = 1 + max([int(row["id"][6:]) for row in rows if re.fullmatch(r"piece-\d{1,9}", row["id"])], default=0)
            piece["id"] = f"piece-{number}"
            rows.append(piece)
            self._write_pieces(path, rows)
        return dict(self.pieces(name), added=piece["id"])

    def set_piece(self, name, piece_id, changes):
        """Changes a set piece of a show: its name, its measures, where it stands, how it is turned, its colour."""
        path = self._show_path(name)
        if not isinstance(changes, dict) or not changes or any(key not in ("name", "width", "depth", "height", "x", "y", "z", "turn", "rx", "ry", "colour", "file", "units", "up", "picture", "tracker", "follow_height", "tilt", "spin", "fullness", "legs", "finish", "walk", "skin", "pose", "lower") for key in changes):
            raise Problem("Set pieces have a name, size, position, rotation, colour and a tracker to follow; models also have a file, units and an up axis.")
        with self._lock:
            rows = self._piece_list(path)
            row = next((row for row in rows if row["id"] == piece_id), None)
            if row is None:
                raise Problem("This set piece is no longer in the show.")
            row.update(self._checked_piece(dict(row, **changes)))
            if "file" in changes and not os.path.isfile(os.path.join(self.models_dir, row["file"])):
                raise Problem(f"{row['file']} is not in your 3D models.")
            if changes.get("picture") and not os.path.isfile(changes["picture"]):
                raise Problem("That picture file could not be found.")
            for key in ("picture", "legs", "finish", "walk", "rx", "ry"):
                if key in changes and not changes[key]:
                    row.pop(key, None)
            if row["kind"] == "person" and "skin" in changes and not changes["skin"]:    # a plain figure wears nothing and does nothing
                for key in ("skin", "pose", "lower"):
                    row.pop(key, None)
            if "tracker" in changes and not changes["tracker"]:
                row.pop("tracker", None)
                row.pop("follow_height", None)
            if not row["name"]:
                raise Problem("A set piece needs a name.")
            self._write_pieces(path, rows)
        return self.pieces(name)

    def remove_piece(self, name, piece_id, copy=False):
        """Takes a set piece out of a show for good; or, with `copy`, sets another like it beside it."""
        path = self._show_path(name)
        with self._lock:
            rows = self._piece_list(path)
            row = next((row for row in rows if row["id"] == piece_id), None)
            if row is None:
                raise Problem("This set piece is no longer in the show.")
            if not copy:
                rows.remove(row)
                self._write_pieces(path, rows)
                return self.pieces(name)
        # Beside it: one width further along its own length, whichever way it is turned.
        along = stage.axes_of(row.get("rx", 0.0), row.get("ry", 0.0), row["turn"])[0]
        twin = {key: value for key, value in row.items() if key not in ("id", "name")}
        twin.update({key: round(row[key] + row["width"] * way, 3) for key, way in zip(("x", "y", "z"), along)})
        if twin.get("walk"):
            twin["walk"] = dict(twin["walk"], points=[[x + twin["x"] - row["x"], y + twin["y"] - row["y"]] for x, y in twin["walk"]["points"]])
        return self.add_piece(name, row["kind"], twin)

    # ------------------------------------------------------------------- stand-in fixture types

    def _types(self, path):
        """A show's fixture types as its rig file has them, from the core: which the file says little
        about, the modes in use, and what stands in for each."""
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so fixture types cannot be read. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, "--types", path, self.fixtures_dir], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The show's fixture types could not be read: {error}") from None
        types = {}
        for line in done.stdout.splitlines():
            parts = line.split("\t")
            try:
                if parts[0] == "type" and len(parts) == 6:
                    types[parts[1]] = {"spec": parts[1], "name": bare_type(parts[1]), "fixtures": int(parts[2]), "bare": parts[3] == "1",
                                       "standin": parts[4], "standin_state": parts[5], "modes": []}
                elif parts[0] == "mode" and len(parts) == 10 and parts[1] in types:
                    # "dimmer": whether the stand-in has its dimmer where the rig file's placeholder has it (None: nothing to go by).
                    types[parts[1]]["modes"].append({"name": parts[2], "fixtures": int(parts[3]), "slots": int(parts[4]), "channels": int(parts[5]),
                                                     "silent": int(parts[6]), "standin": parts[7], "standin_slots": int(parts[8]),
                                                     "dimmer": {"1": True, "0": False}.get(parts[9])})
                elif parts[0] == "removed" and len(parts) == 3 and parts[1] in types:
                    types[parts[1]]["removed"] = int(parts[2])    # fixtures of the type taken out of the show
                elif parts[0] == "moves" and len(parts) == 8 and parts[1] in types:
                    # Which way the type's pan and tilt are read in this show, and whether it has such channels at all.
                    types[parts[1]].update(invert_pan=parts[2] == "1", invert_tilt=parts[3] == "1", pan_offset=float(parts[4]), tilt_offset=float(parts[5]),
                                           has_pan=parts[6] == "1", has_tilt=parts[7] == "1")
                elif parts[0] == "library" and len(parts) == 2 and parts[1] in types:
                    types[parts[1]]["added_only"] = True    # only fixtures added in Openviz have it: its file is the library's own
                elif parts[0] == "glasses" and len(parts) == 3 and parts[1] in types:
                    types[parts[1]]["glasses"] = int(parts[2])    # pictures in its gobo wheels
                elif parts[0] == "gobo" and len(parts) == 5 and parts[1] in types:
                    types[parts[1]].setdefault("gobos", []).append({"wheel": parts[2], "slot": int(parts[3]), "file": parts[4]})    # glasses of the show's own
                elif parts[0] == "curve" and len(parts) == 3 and parts[1] in types:
                    types[parts[1]]["dimmer_curve"] = parts[2]    # how its dimmer level becomes light in this show
                elif parts[0] == "beams" and len(parts) == 12 and parts[1] in types:
                    # What the show says of its beams (0: as its file has it), and what the file says: the whole fixture's lumens
                    # as drawn and as the file adds up, the zoom's angle at its lowest and highest value (0, 0: no angles).
                    types[parts[1]].update(zip(("lumens", "zoom_from", "zoom_to", "frost", "file_lumens", "stated_lumens", "file_zoom_from", "file_zoom_to"), map(float, parts[2:10])),
                                           has_zoom=parts[10] == "1", has_frost=parts[11] == "1")
                elif parts[0] == "pixels" and len(parts) == 4 and parts[1] in types:
                    # Its rows of pixels in the modes in use, and the kinds whose rows can trade places.
                    types[parts[1]].update(pixel_rows=pixel_rows(parts[2]), pixel_swaps=pixel_names(parts[3]))
                elif parts[0] == "pixelorder" and len(parts) == 4 and parts[1] in types:
                    # How the type's fixtures order their pixels in this show, as their own menus would be set.
                    types[parts[1]].update(pixel_invert=pixel_names(parts[2]), pixel_swap=pixel_names(parts[3]))
                elif parts[0] == "error" and len(parts) == 2:
                    raise Problem(f"The show's fixture types could not be read: {parts[1]}")
            except ValueError:
                continue
        for entry in types.values():
            for key, empty in (("invert_pan", False), ("invert_tilt", False), ("pan_offset", 0.0), ("tilt_offset", 0.0), ("has_pan", False), ("has_tilt", False), ("removed", 0), ("glasses", 0), ("gobos", []), ("added_only", False),
                               ("lumens", 0.0), ("zoom_from", 0.0), ("zoom_to", 0.0), ("frost", 0.0), ("file_lumens", 0.0), ("stated_lumens", 0.0), ("file_zoom_from", 0.0), ("file_zoom_to", 0.0),
                               ("has_zoom", False), ("has_frost", False)):
                entry.setdefault(key, empty)
            for key in ("pixel_rows", "pixel_swaps", "pixel_invert", "pixel_swap"):
                entry.setdefault(key, [])
        return list(types.values())

    @staticmethod
    def _fit(needed, lengths):
        """Whether a fixture file with modes of these lengths could stand in where modes of the `needed` lengths are in use."""
        return bool(needed) and all(slots in lengths for slots in needed)

    def show_types(self, name):
        """A show's fixture types, the placeholders first, each with the files of the fixture library that could stand in for it."""
        path = self._show_path(name)
        types = self._types(path)
        library = [row for row in self.fixtures() if not row.get("error")]
        for entry in types:
            needed = sorted({mode["slots"] for mode in entry["modes"] if mode["slots"]})
            entry["needs"] = needed
            found = []
            for row in library:
                score = likeness(entry["name"], f"{row.get('manufacturer', '')}@{row.get('name', '')}")
                fits = self._fit(needed, {mode["footprint"] for mode in row["modes"]})
                if score >= 0.5 or row["file"] == entry["standin"]:
                    found.append({"file": row["file"], "manufacturer": row.get("manufacturer", ""), "name": row.get("name", ""), "fits": fits, "score": round(score, 3),
                                  "modes": row["modes"]})
            found.sort(key=lambda row: (not row["fits"], -row["score"], row["file"].casefold()))
            entry["library"] = found[:6]
        types.sort(key=lambda entry: (entry["fixtures"] == 0, not (entry["bare"] and entry["standin_state"] != "ok"), not entry["bare"], -entry["fixtures"], entry["name"].casefold()))
        return {"name": name, "types": types, "files": [{"file": row["file"], "manufacturer": row.get("manufacturer", ""), "name": row.get("name", "")} for row in library],
                "logged_in": self._list()[0] is not None}

    def _type_of(self, path, spec):
        if not isinstance(spec, str) or not spec:
            raise Problem("No fixture type was specified.")
        entry = next((entry for entry in self._types(path) if entry["spec"] == spec), None)
        if entry is None:
            raise Problem("This show has no such fixture type.")
        return entry

    def share_for_type(self, name, spec):
        """What GDTF Share has that could stand in for a type of a show: by its name, those first
        whose modes are as long as the ones in use. From the fixture list fetched at the last log-in."""
        path = self._show_path(name)
        entry = self._type_of(path, spec)
        entries, _, fixtures = self._list()
        if entries is None:
            raise Problem("Sign in to GDTF Share once, under Fixture Library, to download its fixture list.", code="login_required", status=401)
        needed = sorted({mode["slots"] for mode in entry["modes"] if mode["slots"]})
        rows = []
        for revisions in fixtures:
            best = revisions[0]
            score = likeness(entry["name"], f"{best['manufacturer']}@{best['fixture']}")
            if score < 0.5:
                continue
            lengths = {mode["dmxfootprint"] for mode in best["modes"] if mode["dmxfootprint"]}
            rows.append({"rid": best["rid"], "manufacturer": best["manufacturer"], "fixture": best["fixture"], "revision": best["revision"],
                         "by_manufacturer": gdtf_share.by_manufacturer(best), "rating": best["rating"], "size": best["filesize"],
                         "modes": [{"name": mode["name"], "footprint": mode["dmxfootprint"]} for mode in best["modes"]],
                         "fits": self._fit(needed, lengths), "score": round(score, 3), "file": gdtf_share.file_name(best),
                         "have": os.path.exists(os.path.join(self.fixtures_dir, gdtf_share.file_name(best)))})
        rows.sort(key=lambda row: (not row["fits"], -row["score"], not row["by_manufacturer"], row["manufacturer"].casefold(), row["fixture"].casefold()))
        return {"rows": rows[:12], "total": len(rows), "needs": needed}

    def set_stand_in(self, name, spec, file):
        """Has a file of the fixture library stand in for a fixture type of a show. The core matches
        the modes by their length and refuses a file that has no mode as long as one in use."""
        path = self._show_path(name)
        if not isinstance(spec, str) or not spec or not isinstance(file, str) or os.path.basename(file) != file or not file.lower().endswith(".gdtf"):
            raise Problem("Specify a fixture type and a file from the fixture library.")
        if not os.path.isfile(os.path.join(self.fixtures_dir, file)):
            raise Problem(f"{file} is not in the fixture library.")
        with self._lock:
            self._inspector_writes(["--stand-in", path, spec, self.fixtures_dir, file], "The fixture file could not be put in the type's place")
        return self.show_types(name)

    def set_type_moves(self, name, spec, invert_pan=False, invert_tilt=False, pan_offset=0.0, tilt_offset=0.0):
        """Says how a fixture type's pan and tilt are read in a show: mirrored where the fixture file
        and the console run an axis opposite ways, and turned by a number of degrees where they
        start it from different angles. For every fixture of the type; kept beside the show with
        its stand-ins, and taken up at once by a show that is open."""
        path = self._show_path(name)
        self._type_of(path, spec)
        if not isinstance(invert_pan, bool) or not isinstance(invert_tilt, bool):
            raise Problem("Inversion must be on or off.")
        for value in (pan_offset, tilt_offset):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not -360 <= value <= 360:
                raise Problem("Offsets must be between -360 and 360 degrees.")
        with self._lock:
            self._inspector_writes(["--correct", path, spec, "1" if invert_pan else "0", "1" if invert_tilt else "0", f"{pan_offset:.4f}", f"{tilt_offset:.4f}"],
                                   "How the type's pan and tilt are read could not be saved")
        return self.show_types(name)

    DIMMER_CURVES = ("linear", "square", "inverse-square", "s-curve")

    def set_type_curve(self, name, spec, curve):
        """Says how a fixture type's dimmer level becomes light in a show: as the file has it
        (linear), or bent as a dimmer rack or a console's profile would (square law, inverse square,
        an S-curve). For every fixture of the type; taken up at once by a show that is open."""
        path = self._show_path(name)
        self._type_of(path, spec)
        if curve not in self.DIMMER_CURVES:
            raise Problem("A dimmer curve is linear, square, inverse-square or s-curve.")
        with self._lock:
            self._inspector_writes(["--dimmer-curve", path, spec, curve], "The dimmer curve could not be saved")
        return self.show_types(name)

    BEAM_SETUP = {"lumens": (10e6, "Light output must be between 0 and 10,000,000 lumens."), "zoom_from": (170, "Zoom angles must be between 0.5 and 170 degrees."),
                  "zoom_to": (170, "Zoom angles must be between 0.5 and 170 degrees."), "frost": (120, "A frost's angle must be between 1 and 120 degrees.")}

    def set_type_beams(self, name, spec, changes):
        """Says what a show takes a fixture type's beams for where its file says nothing or says it wrong:
        `lumens`, the whole fixture's with everything full; `zoom_from` and `zoom_to`, the beam angle at
        the zoom channel's lowest and highest value; `frost`, how wide full frost spreads a beam, in
        degrees. 0 is as the file has it. For every fixture of the type, taken up at once by a show that
        is open."""
        path = self._show_path(name)
        self._type_of(path, spec)
        if not isinstance(changes, dict) or not changes or any(key not in self.BEAM_SETUP for key in changes):
            raise Problem("Specify a light output, a zoom range or a frost angle.")
        for key, value in changes.items():
            most, wrong = self.BEAM_SETUP[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not (value == 0 or 0.5 <= value <= most):
                raise Problem(wrong)
        if ("zoom_from" in changes) != ("zoom_to" in changes) or ("zoom_from" in changes and (changes["zoom_from"] == 0) != (changes["zoom_to"] == 0)):
            raise Problem("A zoom range has an angle at each end.")
        keys = {"lumens": "lumens", "zoom_from": "zoomfrom", "zoom_to": "zoomto", "frost": "frost"}
        with self._lock:
            self._inspector_writes(["--beam-setup", path, spec, *(f"{keys[key]}={value:.6g}" for key, value in changes.items())], "The type's beams could not be saved")
        return self.show_types(name)

    def set_type_pixels(self, name, spec, invert=(), swap=()):
        """Says how a fixture type's pixels are ordered in a show, as the fixtures' own menus would
        be set alike: `invert` the rows that run end to end the other way ("Plate 1"), `swap` the
        kinds whose rows trade places ("Plate"). A fixture may have its own in the Patch tab. Taken
        up at once by a show that is open."""
        path = self._show_path(name)
        entry = self._type_of(path, spec)
        invert, swap = checked_pixel_names(invert), checked_pixel_names(swap)
        rows = {row["name"].casefold() for row in entry["pixel_rows"]}
        kinds = {kind.casefold() for kind in entry["pixel_swaps"]}
        if any(row.casefold() not in rows for row in invert) or any(kind.casefold() not in kinds for kind in swap):
            raise Problem("This fixture type has no such row of pixels.")
        with self._lock:
            self._inspector_writes(["--pixel-order", path, spec, ",".join(invert), ",".join(swap)], "The pixel order could not be saved")
        return self.show_types(name)

    # A show's own glasses in a type's gobo wheels: a client's logo where the maker has a pattern.

    def type_gobos(self, name, spec):
        """A type's gobo wheels as its fixtures have them in a show: [{"name", "slots": [{"slot", "name", "picture" (a PNG
        in base64), "own"}]}], the slots that hold a picture. And the glasses there are to choose from."""
        path = self._show_path(name)
        entry = self._type_of(path, spec)
        own = {(gobo["wheel"], gobo["slot"]): gobo["file"] for gobo in entry.get("gobos", [])}
        wheels = []
        for kind in self._wheel_data(name, spec):
            for wheel in kind["wheels"]:
                slots = [{"slot": slot["number"], "name": slot["name"], "own": own.get((wheel["name"], slot["number"]), ""), "picture": self._png_text(*slot["picture"])}
                         for slot in wheel["slots"] if slot["picture"]]
                if wheel["kind"] == "gobo" and slots:
                    wheels.append({"name": wheel["name"], "slots": slots})
        return {"type": spec, "name": entry["name"], "wheels": wheels, "gobos": self.gobos()}

    @staticmethod
    def _png_text(width, height, rgb):
        rgba = bytearray(b"\xff" * (width * height * 4))
        rgba[0::4], rgba[1::4], rgba[2::4] = rgb[0::3], rgb[1::3], rgb[2::3]
        return base64.b64encode(ndi_find.png_rgba(width, height, bytes(rgba))).decode("ascii")

    def gobos(self):
        """The glasses made so far, newest first."""
        try:
            names = [entry for entry in os.listdir(self.gobos_dir) if entry.lower().endswith(".png") and not entry.startswith(".")]
        except OSError:
            return []
        return sorted(names, key=lambda entry: -os.path.getmtime(os.path.join(self.gobos_dir, entry)))

    GOBO_ENDINGS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".webp")

    def make_gobo(self, source, dark_passes=False):
        """Makes a picture somebody has into a glass (core: gobo_from_picture) and keeps it. Its file name."""
        if not isinstance(source, str) or not os.path.isabs(source) or not source.lower().endswith(self.GOBO_ENDINGS) or not os.path.isfile(source):
            raise Problem("Choose a picture (PNG, JPEG, TIFF, GIF, BMP, HEIC or WebP).")
        if not isinstance(dark_passes, bool):
            raise Problem("Either the picture's bright or its dark parts let the light through.")
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built. See System.", code="no_core")
        os.makedirs(self.gobos_dir, exist_ok=True)
        with tempfile.TemporaryDirectory() as folder:
            png, made = source, os.path.join(folder, "gobo.png")
            if not source.lower().endswith(".png"):
                png = os.path.join(folder, "picture.png")
                command = oslayer.png_converter(source, png)
                if command is None:
                    raise Problem("On this computer, save the picture as PNG first.")
                try:
                    subprocess.run(command, capture_output=True, timeout=60)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                if not os.path.isfile(png):
                    raise Problem(f"{os.path.basename(source)} could not be read as a picture.")
            self._inspector_writes(["--make-gobo", png, made, "1" if dark_passes else "0"], f"{os.path.basename(source)} could not be made into a gobo")
            with open(made, "rb") as handle:
                data = handle.read()
        stem = safe_name(os.path.splitext(os.path.basename(source))[0] + (" (dark parts)" if dark_passes else ""), ".png")[:-4]
        number, file = 1, f"{stem}.png"
        while os.path.exists(os.path.join(self.gobos_dir, file)):
            with open(os.path.join(self.gobos_dir, file), "rb") as handle:
                if handle.read() == data:
                    return file    # made before
            number += 1
            file = f"{stem} ({number}).png"
        with open(os.path.join(self.gobos_dir, file + ".part"), "wb") as handle:
            handle.write(data)
        os.replace(os.path.join(self.gobos_dir, file + ".part"), os.path.join(self.gobos_dir, file))
        return file

    def set_type_gobo(self, name, spec, wheel, slot, file="", source="", dark_passes=False):
        """Puts a glass of the show's own in a slot of a type's gobo wheel: one made before (`file`), one made now of a
        picture (`source`), or neither: the fixture's own gobo again. A show that is open shows it at once."""
        path = self._show_path(name)
        entry = self.type_gobos(name, spec)
        if not any(row["name"] == wheel and any(place["slot"] == slot for place in row["slots"]) for row in entry["wheels"]):
            raise Problem("This fixture type has no such gobo.")
        if source:
            file = self.make_gobo(source, dark_passes)
        elif file and file not in entry["gobos"]:
            raise Problem("That gobo is no longer in the library.")
        with self._lock:
            self._inspector_writes(["--gobo", path, spec, wheel, str(slot), *([file] if file else [])], "The gobo could not be saved")
        return dict(self.type_gobos(name, spec), file=file)

    def clear_stand_in(self, name, spec):
        """Takes a type's stand-in away again: its fixtures are read from the rig file's own type once more."""
        path = self._show_path(name)
        if not isinstance(spec, str) or not spec:
            raise Problem("No fixture type was specified.")
        with self._lock:
            self._inspector_writes(["--no-stand-in", path, spec], "The stand-in could not be taken away")
        return self.show_types(name)

    def _inspector_writes(self, arguments, failed):
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, *arguments], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"{failed}: {error}") from None
        facts = dict(line.split("\t", 1) for line in done.stdout.splitlines() if "\t" in line)
        if done.returncode != 0 or "error" in facts:
            raise Problem(f"{failed}: {facts.get('error', 'the core gave no reason')}")

    def builder(self, name="", spec="", file=""):
        """What the Fixture Builder starts from: a fixture type it made before (`file`, in the fixture
        library), a show's placeholder type (`name`, `spec`: the modes in use, their channel counts and
        the dimmer), or a beam moving head. With the kinds of channel it offers."""
        start = None
        if file:
            path = self._library_file(file)
            with open(path, "rb") as stream:
                start = fixture_builder.read_spec(stream.read())
            if start is None:
                raise Problem(f"{bare_type(file)} was not made with the Fixture Builder, so it cannot be edited there.")
        elif name:
            path = self._show_path(name)
            entry = self._type_of(path, spec)
            start = fixture_builder.placeholder_spec(self._packed_type(path, spec), entry["name"],
                                                     [{"name": mode["name"], "slots": mode["slots"]} for mode in entry["modes"] if mode["fixtures"]])
        return {"catalogue": fixture_builder.catalogue(), "spec": start or fixture_builder.default_spec("moving"), "file": file if start else ""}

    @staticmethod
    def builder_template(key, spec=None, keep_modes=False):
        """A Fixture Builder description with a template's typical figures laid over it."""
        if spec is not None and not isinstance(spec, dict):
            raise Problem("The description must be a set of names and values.")
        try:
            return {"spec": fixture_builder.from_template(key, spec, keep_modes is True)}
        except fixture_builder.BuildError as error:
            raise Problem(str(error)) from None

    @staticmethod
    def builder_ranges(key, text="", colors=None, gobos=0):
        """The ranges of values of one kind of channel, for the Fixture Builder: read out of a table copied
        from a manual (`text`), or, without one, as such channels usually are. With the wheel's colours and
        number of gobos, as the table has them where it names any."""
        if key not in fixture_builder.RANGED:
            raise Problem("That kind of channel has no ranges to set.")
        if not isinstance(text, str) or len(text) > 20000:
            raise Problem("Paste the lines of one channel of the manual's DMX table.")
        colors = [{"name": str(entry.get("name", ""))[:40], "hex": str(entry.get("hex", "#ffffff"))} for entry in (colors if isinstance(colors, list) else [])[:30] if isinstance(entry, dict)]
        most = len(fixture_builder.GOBO_PATTERNS)
        gobos = min(gobos, most) if isinstance(gobos, int) and not isinstance(gobos, bool) and gobos > 0 else 0
        if not text.strip():
            return {"ranges": manual_ranges.usual(key, len(colors), gobos), "colors": colors, "gobos": gobos, "unread": []}
        ranges, colors, gobos, unread = manual_ranges.read(key, text, colors, gobos, most)
        if not ranges:
            raise Problem("No ranges of values were found in that text. Each line needs its values and what they do, such as \"10-19 Red\".")
        return {"ranges": ranges, "colors": colors[:30], "gobos": gobos, "unread": unread}

    def _library_file(self, file):
        if not isinstance(file, str) or os.path.basename(file) != file or not file.lower().endswith(".gdtf"):
            raise Problem("Specify a file from the fixture library.")
        path = os.path.join(self.fixtures_dir, file)
        if not os.path.isfile(path):
            raise Problem(f"{file} is not in the fixture library.")
        return path

    @staticmethod
    def _packed_type(path, spec):
        """The GDTF file of a fixture type as the show's MVR packs it, or b"" where it does not."""
        try:
            with zipfile.ZipFile(path) as archive:
                names = {entry.casefold(): entry for entry in archive.namelist()}
                found = names.get(spec.casefold()) or names.get(f"{bare_type(spec)}.gdtf".casefold())
                return archive.read(found) if found else b""
        except (zipfile.BadZipFile, OSError, KeyError):
            return b""

    def build_fixture(self, description, name="", spec=""):
        """Writes the fixture type a Fixture Builder description makes into the fixture library, and,
        given a show and one of its types, has it replace that type. A file of that name made by the
        builder from the same description is written over; any other is left alone."""
        try:
            checked = fixture_builder.check(description)
        except fixture_builder.BuildError as error:
            raise Problem(str(error)) from None
        file = fixture_builder.file_name(checked)
        target = os.path.join(self.fixtures_dir, file)
        with self._lock:
            if os.path.exists(target):
                with open(target, "rb") as stream:
                    theirs = fixture_builder.read_spec(stream.read())
                if not theirs or theirs.get("id") != checked["id"]:
                    raise Problem(f"Your fixture library already has a fixture type called {checked['manufacturer']} {checked['name']}. Give this one another name.")
            with open(target + ".part", "wb") as stream:
                stream.write(fixture_builder.build_gdtf(checked))
            os.replace(target + ".part", target)
        answer = {"file": file, "spec": checked}
        if name:
            answer["types"] = self.set_stand_in(name, spec, file)
        return answer

    def add_show_laser(self, watts, scan):
        """Writes a show laser of that power and scan angle into the fixture library (show_laser.py): a
        fixture type to patch and hang like any other, driven by sixteen channels."""
        try:
            data = show_laser.build(watts, scan)
        except fixture_builder.BuildError as error:
            raise Problem(str(error)) from None
        file = show_laser.file_name(float(watts), float(scan))
        target = os.path.join(self.fixtures_dir, file)
        with self._lock:
            os.makedirs(self.fixtures_dir, exist_ok=True)
            with open(target + ".part", "wb") as stream:
                stream.write(data)
            os.replace(target + ".part", target)
        return {"file": file, "mode": show_laser.MODE, "channels": show_laser.CHANNELS}

    def share_stand_in(self, name, spec, rid):
        """Fetches a fixture from GDTF Share into the library and has it stand in for a type of a show."""
        self._show_path(name)
        fetched = self.share_download(rid)
        return dict(self.set_stand_in(name, spec, fetched["file"]), fetched=fetched["file"])

    def stand_in_all(self, name):
        """For every placeholder of a show that has none yet, takes the likeliest file of the library that fits. Returns what was done."""
        done, left = [], []
        for entry in self.show_types(name)["types"]:
            if not entry["bare"] or entry["standin_state"] == "ok":
                continue
            best = next((row for row in entry["library"] if row["fits"] and row["score"] >= 0.75), None)
            if best is None:
                left.append(entry["name"])
                continue
            try:
                self.set_stand_in(name, entry["spec"], best["file"])
                done.append({"type": entry["name"], "file": best["file"]})
            except Problem:
                left.append(entry["name"])
        return dict(self.show_types(name), done=done, left=left)

    # ------------------------------------------------------------------------------- screens

    @staticmethod
    def _screens_path(mvr_path):
        return mvr_path[:-4] + ".screens.json"    # what a show's screens show, and the screens added here; LvShow reads it

    def _screen_settings(self, mvr_path):
        """What was chosen for a show's screens: the entries of its screens file that are as they should be."""
        try:
            with open(self._screens_path(mvr_path), encoding="utf-8") as handle:
                listed = json.load(handle).get("screens", [])
        except (OSError, ValueError, AttributeError):
            return []
        rows = []
        for entry in listed if isinstance(listed, list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"]:
                continue
            added = entry.get("added") is True
            try:
                more = self._checked_more(entry, added)
                row = self._checked_screen(dict(SCREEN_DEFAULTS, **{key: entry[key] for key in SCREEN_DEFAULTS if key in entry}),
                                           added=added, files_must_exist=False, wall=bool(more["replaces"]))
            except Problem:
                continue
            rows.append(dict(row, id=entry["id"], added=added, **more))
        return rows

    @staticmethod
    def _checked_part(part):
        """The part of its picture a screen shows: [left, top, right, bottom] as shares of the whole."""
        if (not isinstance(part, (list, tuple)) or len(part) != 4 or any(isinstance(edge, bool) or not isinstance(edge, (int, float)) or not 0 <= edge <= 1 for edge in part)
                or part[2] - part[0] < 0.001 or part[3] - part[1] < 0.001):
            raise Problem("A crop is given as left, top, right and bottom edges, each from 0 to 1.")
        return [round(float(edge), 6) for edge in part]

    @staticmethod
    def _checked_map(numbers):
        """A part of a picture that need not be upright in it (an LED processor's map may lay panels
        out turned): where the screen's top left corner is in the picture, and how far the picture
        moves across its width and down its height, as shares of the whole: [ox, oy, ux, uy, vx, vy].
        None for none."""
        if numbers is None:
            return None
        if (not isinstance(numbers, list) or len(numbers) != 6
                or any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or abs(n) > 10 for n in numbers)
                or abs(numbers[2] * numbers[5] - numbers[3] * numbers[4]) < 1e-9):
            raise Problem("A map is the picture's corner and its steps across and down: six numbers.")
        return [round(float(n), 7) for n in numbers]

    @staticmethod
    def _checked_curve(curve):
        """How many degrees an LED wall bends round in all along its width: above 0 its ends come forward, round the audience."""
        if isinstance(curve, bool) or not isinstance(curve, (int, float)) or not -350 <= curve <= 350:
            raise Problem("A wall is curved by -350 to 350 degrees in all; 0 is flat.")
        return round(float(curve), 3)

    @staticmethod
    def _checked_panel(panel):
        """The size of the panels an LED wall is built from, [width, height] in millimetres; None for a screen in one piece."""
        if panel is None:
            return None
        if not isinstance(panel, (list, tuple)) or len(panel) != 2 or any(isinstance(side, bool) or not isinstance(side, (int, float)) or not 50 <= side <= 5000 for side in panel):
            raise Problem("An LED panel is between 50 millimetres and 5 metres each way.")
        return [round(float(side), 2) for side in panel]

    @classmethod
    def _checked_more(cls, entry, added, files_must_exist=False):
        """What a screen has beyond its picture and its place: the part of the picture it shows, the
        sections it is split into, and, for a screen that lies where fixtures hang, its face and
        the fixtures it stands in for. Raises Problem at the first thing that is not right."""
        more = {"part": cls._checked_part(entry.get("part", [0, 0, 1, 1])), "columns": 0, "rows": 0, "sections": [], "replaces": [], "face": None,
                "map": cls._checked_map(entry.get("map")), "panel": cls._checked_panel(entry.get("panel")), "curve": cls._checked_curve(entry.get("curve", 0))}
        replaces, face = entry.get("replaces"), entry.get("face")
        if replaces is not None:
            if (not added or not isinstance(replaces, list) or not 1 <= len(replaces) <= 4096 or any(not isinstance(one, str) or not 0 < len(one) <= 64 for one in replaces)
                    or face is None):
                raise Problem("That screen does not replace any fixtures.")
            more["replaces"] = list(replaces)
        if face is not None:
            # Where it lies, not necessarily upright: its picture's right, up and out, and its middle in
            # millimetres. A screen over fixtures has one; a screen added here may have one too (2026-10-20:
            # LED panels round a raked truss), in place of standing upright at x, y, z, turned.
            if (not added or not isinstance(face, list) or len(face) != 12
                    or any(isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number) for number in face)):
                raise Problem("A screen's face is its right, up and out directions and its middle: twelve numbers.")
            right, up, out = face[0:3], face[3:6], face[6:9]
            unit = lambda v: abs(math.sqrt(sum(c * c for c in v)) - 1.0) < 0.01
            square = lambda a, b: abs(sum(x * y for x, y in zip(a, b))) < 0.01
            if not (unit(right) and unit(up) and unit(out) and square(right, up) and square(right, out) and square(up, out)):
                raise Problem("A screen's right, up and out must be at right angles to each other, each of length 1.")
            more["face"] = [float(number) for number in face]
        columns, rows, sections = entry.get("columns", 0), entry.get("rows", 0), entry.get("sections", [])
        if columns or rows or sections:
            if (isinstance(columns, bool) or isinstance(rows, bool) or not isinstance(columns, int) or not isinstance(rows, int) or not 1 <= columns <= MAX_SPLIT
                    or not 1 <= rows <= MAX_SPLIT or columns * rows < 2 or not isinstance(sections, list) or len(sections) != columns * rows):
                raise Problem(f"A screen can be split into at most {MAX_SPLIT} x {MAX_SPLIT} sections.")
            for section in sections:
                if not isinstance(section, dict):
                    raise Problem("That screen section does not exist.")
                content = cls._checked_screen(dict({"source": "pattern", "value": "", "nits": 1000.0}, **{key: section[key] for key in ("source", "value", "nits") if key in section}),
                                              added=False, files_must_exist=files_must_exist, wall=bool(more["replaces"]))
                more["sections"].append(dict(content, part=cls._checked_part(section.get("part", [0, 0, 1, 1])),
                                             **({"map": cls._checked_map(section["map"])} if section.get("map") is not None else {})))
            more["columns"], more["rows"] = columns, rows
            for key, count in (("widths", columns), ("heights", rows)):
                sizes = cls._checked_sizes(entry.get(key), count)
                if sizes:
                    more[key] = sizes
        return more

    @staticmethod
    def _checked_sizes(sizes, count):
        """How wide a split screen's columns (or how high its rows) are, in proportion: as many numbers as there are, or [] for all alike."""
        if sizes in (None, []):
            return []
        if not isinstance(sizes, list) or len(sizes) != count or any(isinstance(size, bool) or not isinstance(size, (int, float)) or not 0 < size <= 1e6 for size in sizes) or max(sizes) > 1000 * min(sizes):
            raise Problem(f"Give {count} size{'s' if count != 1 else ''}, one for each, such as {', '.join(['128', '1152', '128'][:max(count, 1)])}: pixels, panels or any other measure, in proportion.")
        return [round(float(size), 4) for size in sizes] if len(set(sizes)) > 1 else []

    @staticmethod
    def _edges(count, sizes):
        """Where the sections begin and end along a screen, as shares: grid_edges in vizcore/screens.h."""
        sizes = sizes if sizes and len(sizes) == count else [1.0] * count
        whole, edges = sum(sizes), [0.0]
        for size in sizes:
            edges.append(edges[-1] + size / whole)
        return edges[:-1] + [1.0]

    def _write_screens(self, mvr_path, rows):
        kept = []
        for row in rows:
            keys = ("id", "source", "value", "nits") + (("name", "width", "height", "x", "y", "z", "turn") if row["added"] else ())
            entry = dict({key: row[key] for key in keys}, **({"added": True} if row["added"] else {}))
            # Only what is not as it is by itself: an older Openviz reads the rest as it always did.
            if row.get("part", [0, 0, 1, 1]) != [0, 0, 1, 1]:
                entry["part"] = row["part"]
            if row.get("columns"):
                entry.update(columns=row["columns"], rows=row["rows"], sections=row["sections"], **{key: row[key] for key in ("widths", "heights") if row.get(key)})
            if row.get("replaces"):
                entry["replaces"] = row["replaces"]
            if row.get("face"):
                entry["face"] = row["face"]
            if row.get("map"):
                entry["map"] = row["map"]
            if row.get("curve"):
                entry["curve"] = row["curve"]
            if row.get("panel"):
                entry["panel"] = row["panel"]    # for the Stage editor and for people: the visualizer has no use for it
            kept.append(entry)
        target = self._screens_path(mvr_path)
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump({"screens": kept}, handle, indent=1)
        os.replace(target + ".part", target)

    @staticmethod
    def _checked_screen(row, added, files_must_exist=True, wall=False):
        """A screen's settings, checked and tidied. Raises Problem at the first thing that is not right.
        `wall` says the screen lies where fixtures hang, and may leave its place to them."""
        def number(key, low, high, what):
            value = row[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
                raise Problem(what)
            return float(value)

        out = {}
        if row["source"] not in SCREEN_SOURCES and not (wall and row["source"] == "fixtures"):
            raise Problem("A screen's source must be a test pattern, picture, video file, NDI stream, media server stream, DMX pixels or off."
                          if row["source"] != "fixtures" else "Only a screen made in the place of fixtures can leave its place to them.")
        out["source"] = row["source"]
        value = row["value"]
        if not isinstance(value, str) or len(value) > 1000 or any(ord(ch) < 32 for ch in value):
            raise Problem("That is not a valid file path or stream name.")
        value = value.strip()
        if out["source"] in ("picture", "film") and value:
            endings = PICTURE_ENDINGS if out["source"] == "picture" else FILM_ENDINGS
            what = "picture" if out["source"] == "picture" else "film"
            if not os.path.isabs(value):
                raise Problem(f"Enter the full path of the {what}.")
            if not value.lower().endswith(endings):
                raise Problem(f"{os.path.basename(value)} is not a supported {what} format. Supported: {', '.join(e[1:].upper() for e in endings)}.")
            if files_must_exist and not os.path.isfile(value):
                raise Problem(f"File not found: {value}")
        if out["source"] == "pixels":
            value = pixel_map(value)["text"]
        if out["source"] == "view":
            value = camera_view(value)
        out["value"] = value if out["source"] in ("picture", "film", "ndi", "citp", "view", "pixels") else ""
        out["nits"] = number("nits", 0, 10000, "Brightness is between 0 and 10,000 nits.")
        if added:
            name = row["name"]
            if not isinstance(name, str) or not name.strip() or len(name) > 80 or any(ord(ch) < 32 for ch in name):
                raise Problem("Screen names can be up to 80 characters.")
            out["name"] = name.strip()
            out["width"] = number("width", 100, 100000, "A screen is between 0.1 and 100 metres wide.")
            out["height"] = number("height", 100, 100000, "A screen is between 0.1 and 100 metres high.")
            for key in ("x", "y", "z"):
                out[key] = number(key, -500000, 500000, "A screen stands within 500 metres of the middle of the stage.")
            out["turn"] = number("turn", -360, 360, "A screen is turned by between -360 and 360 degrees.")
        return out

    def _rig_screens(self, path):
        """The video screens a show's rig file has, from the core."""
        if not os.path.exists(self.inspector):
            return []
        try:
            done = subprocess.run([self.inspector, "--screens", path], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            return []
        rows = []
        for line in done.stdout.splitlines():
            parts = line.split("\t")
            if parts[0] != "screen" or len(parts) != 21:
                continue
            try:
                numbers = [float(part) for part in parts[5:19]]
            except ValueError:
                continue
            rows.append({"id": parts[1], "name": parts[2], "layer": parts[3], "class": parts[4], "width": numbers[0], "height": numbers[1],
                         "x": numbers[11], "y": numbers[12], "z": numbers[13] - numbers[1] / 2.0,    # the foot of an upright screen
                         "named_type": parts[19], "named": parts[20]})
        return rows

    def screens(self, name, want_walls=True):
        """A show's screens: those its rig file has and those added here, each with what it shows;
        and the walls of LED panels among its fixtures that no screen stands in for yet."""
        path = self._show_path(name)
        chosen = self._screen_settings(path)
        rows = []
        for screen in self._rig_screens(path):
            mine = next((row for row in chosen if not row["added"] and row["id"].casefold() == screen["id"].casefold()), None)
            if mine is None:    # as LvShow does without a choice: the stream the file names, else the test pattern
                stream = screen["named_type"] == "NDI" and screen["named"]
                mine = {"source": "ndi" if stream else "pattern", "value": screen["named"] if stream else "", "nits": 1000.0}
            rows.append(dict(screen, added=False, source=mine["source"], value=mine["value"], nits=mine["nits"], turn=None))
        for row in chosen:
            if row["added"]:
                rows.append(dict(row, layer="", named_type="", named=""))

        def judged(content):
            """A screen's or a section's picture, with what there is to say about it."""
            content["pixels"] = None
            if content["source"] == "pixels":
                try:
                    content["pixels"] = pixel_map(content["value"])
                except Problem:
                    pass
            content["trouble"] = "the file is not there" if content["source"] in ("picture", "film") and content["value"] and not os.path.isfile(content["value"]) else \
                "nothing chosen yet" if content["source"] in ("picture", "film", "ndi", "citp") and not content["value"] else ""

            if content["source"] == "view" and int(content["value"].split("@")[0]) not in views:
                content["trouble"] = f"view {content['value'].split('@')[0]} is not stored yet"

        views = self.stored_views(name)
        walls = self._rig_walls(path) if any(row.get("replaces") for row in rows) or want_walls else []
        taken = set()
        for row in rows:
            row["class"] = row.get("class", "")
            for key, empty in (("part", [0, 0, 1, 1]), ("columns", 0), ("rows", 0), ("sections", []), ("widths", []), ("heights", []), ("replaces", []), ("face", None), ("map", None), ("panel", None), ("curve", 0)):
                row.setdefault(key, empty)
            judged(row)
            row["sections"] = [dict(section) for section in row["sections"]]
            for index, section in enumerate(row["sections"]):
                section.setdefault("map", None)
                judged(section)
                section["own"] = self._own_part(row, index)    # the part of the screen's picture that falls on it
            # A screen in the place of fixtures: how many of them are still in the rig.
            there = {uuid.casefold() for wall in walls for uuid in wall["uuids"]}
            row["stands_for"] = sum(1 for uuid in row["replaces"] if uuid.casefold() in there) if row["replaces"] else 0
            taken.update(uuid.casefold() for uuid in row["replaces"])
            del row["face"]    # the page has no use for it
        free = [dict({key: wall[key] for key in ("type", "count", "width", "height", "first", "last")}, uuids=wall["uuids"])
                for wall in walls if not any(uuid.casefold() in taken for uuid in wall["uuids"])]
        return {"name": name, "screens": rows, "pictures": [e[1:] for e in PICTURE_ENDINGS], "films": [e[1:] for e in FILM_ENDINGS], "walls": free,
                "max_split": MAX_SPLIT, "views": views, "performers": self.performers(name)}

    @classmethod
    def _own_part(cls, row, index):
        """The part of a split screen's picture that falls on its section `index`: so that the
        sections together show the picture whole."""
        left, top, right, bottom = row["part"]
        column, line = index % row["columns"], index // row["columns"]
        across, down = cls._edges(row["columns"], row.get("widths")), cls._edges(row["rows"], row.get("heights"))
        wide, high = right - left, bottom - top
        return [round(left + wide * across[column], 6), round(top + high * down[line], 6), round(left + wide * across[column + 1], 6), round(top + high * down[line + 1], 6)]

    def _rig_walls(self, path):
        """The walls of LED panels among a show's fixtures, from the core: fixtures of one type hung
        edge to edge in one plane, which a screen can stand in for."""
        if not os.path.exists(self.inspector):
            return []
        try:
            done = subprocess.run([self.inspector, "--walls", path, self.fixtures_dir], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            return []
        walls = {}
        for line in done.stdout.splitlines():
            parts = line.split("\t")
            try:
                if parts[0] == "wall" and len(parts) == 18:
                    numbers = [float(part) for part in parts[4:]]
                    if all(math.isfinite(number) for number in numbers):
                        walls[parts[1]] = {"type": parts[2], "count": int(parts[3]), "width": numbers[0], "height": numbers[1], "face": numbers[2:], "uuids": [], "names": []}
                elif parts[0] == "panel" and len(parts) == 5 and parts[1] in walls:
                    walls[parts[1]]["uuids"].append(parts[2])
                    walls[parts[1]]["names"].append(parts[4] or parts[3])
            except ValueError:
                continue
        return [dict(wall, first=wall["names"][0], last=wall["names"][-1]) for wall in walls.values() if wall["uuids"]]

    def set_screen(self, name, ident, changes):
        """Changes what one screen of a show shows; for a screen added here, also its name, size and place."""
        path = self._show_path(name)
        if not isinstance(ident, str) or not isinstance(changes, dict):
            raise Problem("Specify a screen and the changes to make.")
        with self._lock:
            now = self._one_screen(name, ident)
            content = {"source", "value", "nits", "part", "map"}
            # A screen in the place of fixtures is as large as they are and lies where they hang.
            allowed = content | ({"name"} if now["replaces"] else set(SCREEN_DEFAULTS) | {"panel", "rotation", "curve"} if now["added"] else set())
            if set(changes) - allowed:
                raise Problem("Screens from the MVR can only be moved in the program that made the MVR." if not now["added"] and set(changes) <= set(SCREEN_DEFAULTS)
                              else "This screen is as large as the fixtures it stands in for, and lies where they hang." if now["replaces"] and set(changes) <= set(SCREEN_DEFAULTS)
                              else "Unknown screen property.")
            wanted = dict({key: now[key] for key in (set(SCREEN_DEFAULTS) if now["added"] else {"source", "value", "nits"})}, **{key: value for key, value in changes.items() if key not in ("part", "map", "panel", "rotation", "curve")})
            if "rotation" in changes:
                angles = changes["rotation"]
                if not isinstance(angles, list) or len(angles) != 3 or any(isinstance(n, bool) or not isinstance(n, (int, float)) or not -360 <= n <= 360 for n in angles):
                    raise Problem("A screen's rotation is three angles from -360 to 360 degrees.")
                wanted["turn"] = angles[2]
            if "source" in changes and "value" not in changes and changes["source"] != now["source"]:
                wanted["value"] = ""    # a film's file is no picture, and neither is a stream's name
            checked = self._checked_screen(wanted, added=now["added"], wall=bool(now["replaces"]))
            changed = dict(now, **checked)
            if "part" in changes:
                changed["part"] = self._checked_part(changes["part"])
                changed["map"] = None    # an upright part in its place
            if "map" in changes:
                changed["map"] = self._checked_map(changes["map"])
            if "curve" in changes:
                changed["curve"] = self._checked_curve(changes["curve"])
            if "panel" in changes:
                changed["panel"] = self._checked_panel(changes["panel"])
            if "rotation" in changes:
                changed["face"] = self._leaning_face(changed, changes["rotation"])
            elif changed.get("face"):
                self._face_follows(changed, now)
            self._put_screen(path, changed)
        return self.screens(name)

    @staticmethod
    def _leaning_face(screen, angles):
        """The face of a screen rotated about X, then Y, then Z where its lower edge's middle stands, as fixtures
        are rotated; None when it stands upright, which needs no face."""
        if abs(angles[0]) < 1e-6 and abs(angles[1]) < 1e-6:
            return None
        (cx, sx), (cy, sy) = ((math.cos(math.radians(angle)), math.sin(math.radians(angle))) for angle in angles[:2])
        # Upright and facing the house its picture's right is X, its up Z and its out -Y.
        axes = [stage.turned(axis, angles[2]) for axis in ([cy, 0.0, -sy], [sy * cx, -sx, cy * cx], [-sy * sx, -cx, -cy * sx])]
        middle = [screen[key] + axes[1][k] * screen["height"] / 2.0 for k, key in enumerate(("x", "y", "z"))]
        return [round(number, 7) for axis in axes for number in axis] + [round(number, 3) for number in middle]

    @staticmethod
    def _face_follows(changed, was):
        """A screen that lies otherwise than upright was moved, turned or sized by its numbers: its face goes with them.
        (Until 2026-12-29 the numbers changed and the screen stayed where it was.)"""
        if all(changed[key] == was[key] for key in ("x", "y", "z", "turn", "width", "height")):
            return
        axes = [stage.turned(changed["face"][start:start + 3], changed["turn"] - was["turn"]) for start in (0, 3, 6)]
        middle = [changed[key] + axes[1][k] * changed["height"] / 2.0 for k, key in enumerate(("x", "y", "z"))]
        changed["face"] = [round(number, 7) for axis in axes for number in axis] + [round(number, 3) for number in middle]

    PICTURE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp"}

    def screen_preview(self, name, ident, section=None):
        """What a screen, or one section of a split screen, shows, as a picture to draw its part on
        (the Screens tab's Custom Crop): a frame of its NDI stream at the stream's own size, received
        by NDI's library from the engine, or of its media server's stream, or its still picture. Films
        have none yet."""
        now = self._one_screen(name, ident)
        target = now
        if section is not None:
            if not isinstance(section, int) or isinstance(section, bool) or not 0 <= section < len(now["sections"]):
                raise Problem("This screen has no such section.")
            target = now["sections"][section]
        source, value = target["source"], target["value"]
        if source == "ndi":
            if not value:
                raise Problem("Choose the NDI stream first.")
            library = ndi_find.library_path(self.settings().get("engine"))
            if not library:
                raise Problem("NDI's library comes with Unreal Engine, which was not found: see Setup, under System.", code="no_ndi", status=404)
            grabbed, why = self._grab_frame(library, value)
            if not grabbed:
                raise Problem(f"No picture came from {value}: {why}.", code="no_frame", status=404)
            picture = PictureBytes(grabbed[0])
            picture.content_type = "image/png"
            return picture
        if source == "citp":
            if not value:
                raise Problem("Choose the media server's stream first.")
            streams = self._citp_streams
            if not streams:
                raise Problem("Openviz has not joined CITP: turn it on under Connections.", code="no_citp", status=404)
            frame = streams.grab(value)
            if not frame:
                raise Problem(f"No picture came from {value}. Is the media server on, and on this network?", code="no_frame", status=404)
            if frame["form"] == "RGB8":
                plain = frame["data"]
                picture = PictureBytes(ndi_find.png_rgba(frame["width"], frame["height"], b"".join(plain[at:at + 3] + b"\xff" for at in range(0, len(plain), 3))))
            else:
                picture = PictureBytes(frame["data"])
            picture.content_type = "image/jpeg" if frame["form"] == "JPEG" else "image/png"
            return picture
        if source == "picture":
            kind = self.PICTURE_TYPES.get(os.path.splitext(value)[1].lower())
            if not kind or not os.path.isfile(value):
                raise Problem("The screen's picture is not there.", code="no_picture", status=404)
            if os.path.getsize(value) > 64 << 20:
                raise Problem("The picture is too large to show here.")
            with open(value, "rb") as handle:
                picture = PictureBytes(handle.read())
            picture.content_type = kind
            return picture
        raise Problem("Only a still picture or a live stream can be shown here.", code="no_preview")

    def _one_screen(self, name, ident):
        """A screen of a show as it is now, with everything kept about it. Raises Problem if there is none."""
        path = self._show_path(name)
        now = next((row for row in self.screens(name, want_walls=False)["screens"] if row["id"] == ident), None)
        if now is None:
            raise Problem("This show has no such screen.")
        kept = next((row for row in self._screen_settings(path) if row["id"] == ident and row["added"] == now["added"]), None)
        now["face"] = kept["face"] if kept else None
        now["map"] = kept["map"] if kept else None
        now["panel"] = kept["panel"] if kept else None
        now["curve"] = kept["curve"] if kept else 0
        if now["face"] and not now["replaces"]:    # listed where it lies: the middle of its lower edge
            for k, key in enumerate(("x", "y", "z")):
                now[key] = round(now["face"][9 + k] - now["face"][3 + k] * now["height"] / 2.0, 3)
        now["sections"] = [dict({key: section[key] for key in ("source", "value", "nits", "part")}, **({"map": section["map"]} if section.get("map") else {}))
                           for section in now["sections"]]
        return now

    def _put_screen(self, path, changed):
        """Writes one screen's settings back where they were; a screen of the rig file chosen for the first time goes last."""
        rows = self._screen_settings(path)
        place = next((index for index, row in enumerate(rows) if row["id"] == changed["id"] and row["added"] == changed["added"]), None)
        if place is None:
            rows.append(changed)
        else:
            rows[place] = changed    # where it was: screens keep their order
        self._write_screens(path, rows)

    def split_screen(self, name, ident, columns, rows, widths=None, heights=None):
        """Splits a screen into a grid of sections, each of which can then show something of its
        own; 1 by 1 makes it one piece again. Every section starts with the screen's picture and
        its own part of it, so that splitting changes nothing until a section is changed. `widths` and
        `heights` are the sizes of the columns and rows in proportion, such as [128, 1152, 128]; none for
        all alike. A section that shows its own part of the picture keeps doing so when they change."""
        path = self._show_path(name)
        for count in (columns, rows):
            if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_SPLIT:
                raise Problem(f"A screen can be split into at most {MAX_SPLIT} x {MAX_SPLIT} sections.")
        with self._lock:
            now = self._one_screen(name, ident)
            widths, heights = self._checked_sizes(widths, columns), self._checked_sizes(heights, rows)
            if (columns, rows) == (now["columns"], now["rows"]):
                own = [section["part"] == self._own_part(now, index) for index, section in enumerate(now["sections"])]
                now.update(widths=widths, heights=heights)
                for index, section in enumerate(now["sections"]):
                    if own[index]:
                        section["part"] = self._own_part(now, index)
                self._put_screen(path, now)
            elif (columns, rows) != (now["columns"] or 1, now["rows"] or 1):
                now.update(columns=0, rows=0, sections=[], widths=[], heights=[])
                if columns * rows > 1:
                    now.update(columns=columns, rows=rows, widths=widths, heights=heights)
                    now["sections"] = [{"source": now["source"], "value": now["value"], "nits": now["nits"], "part": self._own_part(now, index)}
                                       for index in range(columns * rows)]
                self._put_screen(path, now)
        return self.screens(name)

    def set_section(self, name, ident, index, changes):
        """Changes what one section of a split screen shows. `part` is "own" (the part of the
        screen's picture that falls on it), "whole", or its four edges; `map` a part at a rotation
        in the picture, as a screen's, or None. A part given clears the map."""
        path = self._show_path(name)
        if not isinstance(ident, str) or not isinstance(changes, dict) or isinstance(index, bool) or not isinstance(index, int):
            raise Problem("Specify a screen section and the changes to make.")
        if set(changes) - {"source", "value", "nits", "part", "map"}:
            raise Problem("Unknown screen section property.")
        with self._lock:
            now = self._one_screen(name, ident)
            if not 0 <= index < len(now["sections"]):
                raise Problem("This screen has no such section.")
            section = now["sections"][index]
            wanted = dict({key: section[key] for key in ("source", "value", "nits")}, **{key: value for key, value in changes.items() if key not in ("part", "map")})
            if "source" in changes and "value" not in changes and changes["source"] != section["source"]:
                wanted["value"] = ""
            checked = self._checked_screen(wanted, added=False, wall=bool(now["replaces"]))
            part = changes.get("part", section["part"])
            part = self._own_part(now, index) if part == "own" else [0, 0, 1, 1] if part == "whole" else self._checked_part(part)
            mapped = None if "part" in changes else self._checked_map(changes["map"]) if "map" in changes else section.get("map")
            now["sections"][index] = dict(checked, part=part, **({"map": mapped} if mapped else {}))
            self._put_screen(path, now)
        return self.screens(name)

    def add_wall_screen(self, name, uuids):
        """Puts a screen in the place of a wall of LED panels: as large as they are, lying where
        they hang. It starts out leaving the place to them, so nothing changes until it is given
        a picture; wherever it shows one, the fixtures behind are left out of the visualizer."""
        path = self._show_path(name)
        if not isinstance(uuids, list) or not uuids or any(not isinstance(one, str) for one in uuids):
            raise Problem("Specify the fixtures the screen replaces.")
        with self._lock:
            asked = {one.casefold() for one in uuids}
            wall = next((wall for wall in self._rig_walls(path) if {one.casefold() for one in wall["uuids"]} == asked), None)
            if wall is None:
                raise Problem("Those fixtures no longer form a single wall. Refresh the list and try again.")
            rows = self._screen_settings(path)
            if any(one.casefold() in asked for row in rows for one in row.get("replaces", [])):
                raise Problem("A screen already replaces those fixtures.")
            if sum(1 for row in rows if row["added"]) >= 64:
                raise Problem("A show can have up to 64 added screens.")
            title = wall["first"] if wall["count"] == 1 else f"{wall['first']} to {wall['last']}"
            face = wall["face"]
            checked = self._checked_screen(dict(SCREEN_DEFAULTS, name=title[:80], width=wall["width"], height=wall["height"], source="fixtures",
                                                # for the page, which lists a screen's place: the middle of its lower edge
                                                x=round(face[9], 1), y=round(face[10], 1), z=round(face[11] - wall["height"] / 2.0 * face[5], 1)),
                                           added=True, wall=True)
            ident = "added-" + secrets.token_hex(8)
            rows.append(dict(checked, id=ident, added=True, part=[0, 0, 1, 1], columns=0, rows=0, sections=[], replaces=list(wall["uuids"]), face=face))
            self._write_screens(path, rows)
        return dict(self.screens(name), added=ident)

    def add_screen(self, name, fields=None):
        """Adds a screen to a show: upright, facing the house unless turned, showing the test pattern."""
        path = self._show_path(name)
        if fields is not None and not isinstance(fields, dict):
            raise Problem("Screens have a name, size and position.")
        fields = dict(fields or {})
        face = fields.pop("face", None)    # lying as it is given, rather than upright
        where = {key: fields.pop(key) for key in ("map", "part", "panel", "curve") if key in fields}    # which part of its picture
        if set(fields) - set(SCREEN_DEFAULTS):
            raise Problem("Unknown screen property.")
        with self._lock:
            rows = self._screen_settings(path)
            taken = {row["name"] for row in rows if row["added"]}
            wanted = dict(SCREEN_DEFAULTS, **(fields or {}))
            if "name" not in (fields or {}):
                wanted["name"] = next(f"Screen {number}" for number in range(1, 10000) if f"Screen {number}" not in taken)
            checked = self._checked_screen(wanted, added=True)
            more = self._checked_more(dict(where, **({"face": face} if face is not None else {})), added=True)
            if sum(1 for row in rows if row["added"]) >= 64:
                raise Problem("A show can have up to 64 added screens.")
            ident = "added-" + secrets.token_hex(8)
            rows.append(dict(checked, id=ident, added=True, **more))
            self._write_screens(path, rows)
        return dict(self.screens(name), added=ident)

    def rename_stream(self, name, old, new):
        """Points every screen and section of a show that shows the NDI stream `old` at `new`
        instead: for a stream that turns out to be called otherwise on the network."""
        path = self._show_path(name)
        for value in (old, new):
            if not isinstance(value, str) or not value.strip() or len(value) > 1000 or any(ord(ch) < 32 for ch in value):
                raise Problem("That is not a valid stream name.")
        with self._lock:
            rows = self._screen_settings(path)
            changed = 0
            for row in rows:
                for target in [row] + row.get("sections", []):
                    if target["source"] == "ndi" and target["value"] == old:
                        target["value"] = new.strip()
                        changed += 1
            if not changed:
                raise Problem(f"No screen shows {old}.")
            self._write_screens(path, rows)
        return dict(self.screens(name), renamed=changed)

    def remove_screen(self, name, ident):
        """Takes a screen that was added here out of a show again."""
        path = self._show_path(name)
        with self._lock:
            rows = self._screen_settings(path)
            kept = [row for row in rows if not (row["added"] and row["id"] == ident)]
            if len(kept) == len(rows):
                raise Problem("Only screens added in Openviz can be removed. Set a screen from the MVR to Off instead.")
            self._write_screens(path, kept)
        return self.screens(name)

    # --------------------------------------------------------------- projectors

    @staticmethod
    def _projectors_path(mvr_path):
        return mvr_path[:-4] + ".projectors.json"    # a show's projectors: where each stands and what it throws; LvShow reads it

    @classmethod
    def _checked_projector(cls, row, files_must_exist=True):
        """A projector's settings, checked and tidied. Raises Problem at the first thing that is not right."""
        def number(key, low, high, what):
            value = row.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise Problem(what)
            return float(value)

        out = {}
        name = row.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or any(ord(ch) < 32 for ch in name):
            raise Problem("Projector names can be up to 80 characters.")
        out["name"] = name.strip()
        for key in ("x", "y", "z"):
            out[key] = number(key, -500000, 500000, "A projector stands within 500 metres of the middle of the stage.")
        out["turn"] = number("turn", -360, 360, "A projector is turned by between -360 and 360 degrees.")
        out["tilt"] = number("tilt", -90, 90, "A projector is tilted by between -90 (straight down) and 90 degrees (straight up).")
        out["roll"] = number("roll", -180, 180, "A projector is rolled by between -180 and 180 degrees.")
        out["throw"] = number("throw", 0.2, 10, "A throw ratio is between 0.2 and 10 (distance over picture width).")
        out["aspect"] = number("aspect", 0.25, 4, "A picture's width over its height is between 0.25 and 4.")
        out["shift_x"] = number("shift_x", -1, 1, "Lens shift is between -100% and 100% of the picture.")
        out["shift_y"] = number("shift_y", -1, 1, "Lens shift is between -100% and 100% of the picture.")
        out["lumens"] = number("lumens", 0, 100000, "A projector gives between 0 and 100,000 lumens.")
        source, value = row.get("source"), row.get("value", "")
        if source not in PROJECTOR_SOURCES:
            raise Problem("A projector's source must be a test pattern, picture, video file, NDI stream, media server stream, camera view or off.")
        if not isinstance(value, str) or len(value) > 1000 or any(ord(ch) < 32 for ch in value):
            raise Problem("That is not a valid file path or stream name.")
        value = value.strip()
        if source in ("picture", "film") and value:
            endings = PICTURE_ENDINGS if source == "picture" else FILM_ENDINGS
            what = "picture" if source == "picture" else "film"
            if not os.path.isabs(value):
                raise Problem(f"Enter the full path of the {what}.")
            if not value.lower().endswith(endings):
                raise Problem(f"{os.path.basename(value)} is not a supported {what} format. Supported: {', '.join(e[1:].upper() for e in endings)}.")
            if files_must_exist and not os.path.isfile(value):
                raise Problem(f"File not found: {value}")
        out["source"] = source
        if source == "view":
            value = camera_view(value)
        out["value"] = value if source in ("picture", "film", "ndi", "citp", "view") else ""
        out["part"] = cls._checked_part(row.get("part", [0, 0, 1, 1]))
        out["map"] = cls._checked_map(row.get("map"))
        blend = row.get("blend", [0, 0, 0, 0])
        if (not isinstance(blend, (list, tuple)) or len(blend) != 4
                or any(isinstance(edge, bool) or not isinstance(edge, (int, float)) or not 0 <= edge <= 0.5 for edge in blend)):
            raise Problem("Soft edges are left, right, top and bottom, each from 0% to 50% of the picture.")
        out["blend"] = [round(float(edge), 4) for edge in blend]
        return out

    def _projector_list(self, mvr_path):
        """A show's projectors as its file has them: the entries that are as they should be."""
        try:
            with open(self._projectors_path(mvr_path), encoding="utf-8") as handle:
                listed = json.load(handle).get("projectors", [])
        except (OSError, ValueError, AttributeError):
            return []
        rows = []
        for entry in listed if isinstance(listed, list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not re.fullmatch(r"projector-\d{1,6}", entry["id"]):
                continue
            try:
                rows.append(dict(self._checked_projector(dict(PROJECTOR_DEFAULTS, **entry), files_must_exist=False), id=entry["id"]))
            except Problem:
                continue
        return rows

    def _write_projectors(self, mvr_path, rows):
        target = self._projectors_path(mvr_path)
        if not rows:
            if os.path.exists(target):
                os.remove(target)
            return
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump({"projectors": rows}, handle, indent=1)
        os.replace(target + ".part", target)

    def projectors(self, name):
        """A show's projectors, each with what it throws and whether that is there; and the screens
        a projector can be fitted to (aimed at its middle, its picture as wide as it)."""
        path = self._show_path(name)
        rows = []
        for row in self._projector_list(path):
            trouble = ("the file is not there" if row["source"] in ("picture", "film") and row["value"] and not os.path.isfile(row["value"]) else
                       "nothing chosen yet" if row["source"] in ("picture", "film", "ndi", "citp") and not row["value"] else "")
            rows.append(dict(row, trouble=trouble))
        screens = [{"id": screen["id"], "name": screen["name"], "width": screen["width"], "height": screen["height"],
                    "middle": [screen["x"], screen["y"], screen["z"] + screen["height"] / 2.0]}
                   for screen in self.screens(name, want_walls=False)["screens"]]
        views = self.stored_views(name)
        for row in rows:
            if row["source"] == "view" and int(row["value"].split("@")[0]) not in views:
                row["trouble"] = f"view {row['value'].split('@')[0]} is not stored yet"
        return {"name": name, "projectors": rows, "screens": screens, "views": views, "performers": self.performers(name), "sources": list(PROJECTOR_SOURCES)}

    @staticmethod
    def _aimed(row, target):
        """Turn and tilt that point a projector's lens at `target` ([x, y, z] millimetres)."""
        dx, dy, dz = (float(target[index]) - row[key] for index, key in enumerate(("x", "y", "z")))
        across = math.hypot(dx, dy)
        if across + abs(dz) < 1.0:
            raise Problem("The projector stands there itself: aim it at something else.")
        turn = math.degrees(math.atan2(-dx, dy)) if across >= 1e-6 else row["turn"]
        return round(turn, 3), round(math.degrees(math.atan2(dz, across)), 3)

    def add_projector(self, name, fields=None):
        """Adds a projector to a show: ten metres into the house, three metres up, throwing the test pattern upstage."""
        path = self._show_path(name)
        if fields is not None and not isinstance(fields, dict):
            raise Problem("Projectors have a name, a place and a lens.")
        fields = dict(fields or {})
        if set(fields) - set(PROJECTOR_DEFAULTS) - {"part", "map", "blend"}:
            raise Problem("Unknown projector property.")
        with self._lock:
            rows = self._projector_list(path)
            if len(rows) >= 32:
                raise Problem("A show can have up to 32 projectors.")
            taken = {row["name"] for row in rows}
            wanted = dict(PROJECTOR_DEFAULTS, **fields)
            if "name" not in fields:
                wanted["name"] = next(f"Projector {number}" for number in range(1, 1000) if f"Projector {number}" not in taken)
            numbers = [int(row["id"].split("-")[1]) for row in rows]
            ident = f"projector-{max(numbers, default=0) + 1}"
            rows.append(dict(self._checked_projector(wanted), id=ident))
            self._write_projectors(path, rows)
        return dict(self.projectors(name), added=ident)

    def set_projector(self, name, ident, changes):
        """Changes a projector: any of its settings, or "aim" ([x, y, z]: turned and tilted to point
        there), or "fit" (a screen's id: aimed at its middle, its picture as wide as the screen there)."""
        path = self._show_path(name)
        if not isinstance(ident, str) or not isinstance(changes, dict) or not changes:
            raise Problem("Specify a projector and the changes to make.")
        if set(changes) - set(PROJECTOR_DEFAULTS) - {"part", "map", "blend", "aim", "fit"}:
            raise Problem("Unknown projector property.")
        with self._lock:
            rows = self._projector_list(path)
            now = next((row for row in rows if row["id"] == ident), None)
            if now is None:
                raise Problem("That projector is no longer in the show.")
            wanted = dict(now, **{key: value for key, value in changes.items() if key not in ("aim", "fit")})
            if "source" in changes and "value" not in changes and changes["source"] != now["source"]:
                wanted["value"] = ""    # a film's file is no picture, and neither is a stream's name
            if "part" in changes:
                wanted["map"] = None    # an upright part in its place
            if "fit" in changes:
                screen = next((one for one in self.projectors(name)["screens"] if one["id"] == changes["fit"]), None)
                if screen is None:
                    raise Problem("That screen is not in the show.")
                wanted["turn"], wanted["tilt"] = self._aimed(wanted, screen["middle"])
                distance = math.dist([wanted["x"], wanted["y"], wanted["z"]], screen["middle"])
                # A projector on its side throws its picture's width up the screen.
                along = screen["height"] if abs(abs(wanted["roll"]) - 90.0) < 45.0 else screen["width"]
                wanted["throw"] = round(min(max(distance / max(along, 1.0), 0.2), 10.0), 4)
                wanted["shift_x"] = wanted["shift_y"] = 0.0
            elif "aim" in changes:
                target = changes["aim"]
                if (not isinstance(target, list) or len(target) != 3
                        or any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or abs(n) > 500000 for n in target)):
                    raise Problem("Aim at a place given as x, y and z.")
                wanted["turn"], wanted["tilt"] = self._aimed(wanted, target)
            checked = dict(self._checked_projector(wanted), id=ident)
            rows = [checked if row["id"] == ident else row for row in rows]
            self._write_projectors(path, rows)
        return self.projectors(name)

    def remove_projector(self, name, ident):
        """Takes a projector out of a show."""
        path = self._show_path(name)
        with self._lock:
            rows = self._projector_list(path)
            kept = [row for row in rows if row["id"] != ident]
            if len(kept) == len(rows):
                raise Problem("That projector is no longer in the show.")
            self._write_projectors(path, kept)
        return self.projectors(name)

    def ndi_sources(self):
        """The NDI streams on this computer's networks right now, by name: as NDI's own library
        finds them where Unreal brings one (as the visualizer's receiver will), and as multicast
        DNS finds them."""
        library = ndi_find.library_path(self.settings().get("engine"))
        found = set(ndi_find.find_with_library(library, 3.0) or []) if library else set()
        found.update(ndi_find.find(1.5, local_addresses()))
        return {"sources": sorted(found, key=str.casefold)}

    def choose_file(self, kind):
        """Has the user pick a picture or a film in the system's own file window. Returns its path, or none if they thought better of it."""
        if kind not in ("picture", "film", "sound", "show", "logo", "gobo"):
            raise Problem("Choose a picture, a video file or a sound file.")
        command = oslayer.choose_file_command(kind)
        if command is None:
            raise Problem("Type or paste the file's full path into the field.", code="no_chooser")
        try:
            done = self._run_chooser(command)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The file browser could not be opened: {error}") from None
        if done.returncode != 0:
            if "-128" in done.stderr or done.returncode == 3:    # thought better of it (as macOS and as Windows say so)
                return {"path": ""}
            raise Problem(f"The file browser could not be opened: {done.stderr.strip() or 'no reason given'}")
        return {"path": done.stdout.strip()}

    @staticmethod
    def _run_chooser(command):
        return subprocess.run(command, capture_output=True, text=True, timeout=900)

    @staticmethod
    def _edits_path(mvr_path):
        return mvr_path[:-4] + ".edits.xml"    # where Unreal keeps the changes made to a show (vizcore/show_edits.h)

    def _edited(self, mvr_path):
        """How many things of a show's rig file were changed, added or taken out: fixtures, and its own scenery."""
        try:
            with open(self._edits_path(mvr_path), encoding="utf-8", errors="replace") as handle:
                return len(re.findall(r"<(?:Fixture|Added|Removed|Object)\s", handle.read()))    # changed, added, taken out
        except OSError:
            return 0

    def discard_edits(self, name):
        """Puts a show back to how its MVR describes it. The edits are set aside, not destroyed."""
        if not isinstance(name, str) or os.path.basename(name) != name or not name.lower().endswith(".mvr"):
            raise Problem("That show is not in the library.")
        with self._lock:
            edits = self._edits_path(os.path.join(self.shows_dir, name))
            if not os.path.isfile(edits):
                return {"discarded": False}
            kept = f"{edits[:-4]}.discarded-{time.strftime('%Y%m%d-%H%M%S')}.xml"
            os.replace(edits, kept)
        return {"discarded": True, "kept_as": os.path.basename(kept)}

    def export_show(self, name):
        """Writes a show out as MVR with the changes made in the Unreal Editor in it, and the set
        pieces added here, for taking back to the console or the drawing program. The show in the
        library is not touched."""
        path = self._show_path(name)
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so the show cannot be exported. See System.", code="no_core")
        os.makedirs(self.exports_dir, exist_ok=True)
        out = os.path.join(self.exports_dir, f"{name[:-4]} {time.strftime('%Y-%m-%d %H%M%S')}.mvr")
        try:
            done = subprocess.run([self.inspector, "--export", path, out, self.fixtures_dir], capture_output=True, text=True, errors="replace", timeout=300)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The show could not be exported: {error}") from None
        facts = dict(line.split("\t", 1) for line in done.stdout.splitlines() if "\t" in line)
        if done.returncode != 0 or "exported" not in facts or not os.path.isfile(out):
            raise Problem(f"The show could not be exported: {facts.get('error', 'the core gave no reason')}")
        return {"file": os.path.basename(out), "folder": self.exports_dir, "changed": int(facts["exported"]), "pieces": int(facts.get("pieces", 0))}

    def package_show(self, name):
        """Packs a show into one file among the exports, with everything it needs on another
        computer: its rig file and what is kept beside it, the fixture types of the library it uses,
        and the pictures and films its screens show (package.py). The show is not touched."""
        path = self._show_path(name)
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so the show cannot be packaged. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, "--uses", path], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The show could not be packaged: {error}") from None
        lines = [line.split("\t", 1) for line in done.stdout.splitlines() if "\t" in line]
        failed = next((text for kind, text in lines if kind == "error"), None)
        if failed or done.returncode != 0:
            raise Problem(f"The show could not be packaged: {failed or 'the core gave no reason'}.")
        needed = [text for kind, text in lines if kind == "library"]
        present = [os.path.join(self.fixtures_dir, file) for file in needed if os.path.isfile(os.path.join(self.fixtures_dir, file))]
        missing = [file for file in needed if not os.path.isfile(os.path.join(self.fixtures_dir, file))]
        media = [row["picture"] for row in self._piece_list(path) if row.get("picture") and os.path.isfile(row["picture"])]
        logo = self._paper_edits(path)["logo"]
        if logo and os.path.isfile(logo):
            media.append(logo)
        sound = self._cue_file(path)["timeline"]["sound"]
        if sound and os.path.isfile(sound):
            media.append(sound)
        media += [row["value"] for row in self._projector_list(path) if row["source"] in ("picture", "film") and row["value"] and os.path.isfile(row["value"])]
        for row in self._screen_settings(path):
            for content in row.get("sections") or [row]:
                if content.get("source") in ("picture", "film") and content.get("value") and os.path.isfile(content["value"]):
                    media.append(content["value"])
        models = []
        for row in self._piece_list(path):
            model = os.path.join(self.models_dir, row.get("file", "")) if row["kind"] == "model" else ""
            if model and os.path.isfile(model):
                models += [model, *model_companions(model)]
        glasses = [os.path.join(self.gobos_dir, gobo["file"]) for entry in self._types(path) for gobo in entry.get("gobos", [])]
        os.makedirs(self.exports_dir, exist_ok=True)
        out = os.path.join(self.exports_dir, f"{name[:-4]} {time.strftime('%Y-%m-%d %H%M%S')}{package.EXTENSION}")
        try:
            made = package.write(out, path, present, media, model_files=models, gobo_files=[glass for glass in glasses if os.path.isfile(glass)])
        except OSError as error:
            if os.path.exists(out + ".part"):
                os.remove(out + ".part")
            raise Problem(f"The show could not be packaged: {error}") from None
        return {"file": os.path.basename(out), "folder": self.exports_dir, "fixtures": len(made["fixtures"]), "media": len(made["media"]),
                "models": len(made["models"]), "missing": missing, "size": os.path.getsize(out)}

    def _unpack(self, name, source_path):
        """Takes in a show package: the show beside the others (under a new name if one has its
        name), the fixture types it uses into the library where they are not there already, its
        pictures and films under library/media/, and its screens pointed at them."""
        try:
            manifest = package.read(source_path)
        except package.PackageError as error:
            raise Problem(f"{os.path.basename(str(name))} cannot be opened: {error}.") from None
        show = manifest["show"]
        warnings = []
        with self._lock:
            target = os.path.join(self.shows_dir, safe_name(show, ".mvr"))
            renamed = os.path.exists(target)
            if renamed:
                stem = os.path.basename(target)[:-4]
                number = 2
                while any(os.path.exists(os.path.join(self.shows_dir, f"{stem} ({number}){ending}")) for ending in (".mvr", *package.SIDE_ENDINGS)):
                    number += 1
                target = os.path.join(self.shows_dir, f"{stem} ({number}).mvr")
            # The fixture types first, so that the show finds them the first time it is read.
            types_added = 0
            for file in manifest["fixtures"]:
                there = os.path.join(self.fixtures_dir, file)
                if os.path.exists(there):
                    with open(there, "rb") as handle:
                        if handle.read() != package.entry_bytes(source_path, f"fixtures/{file}"):
                            warnings.append(f"Your fixture library has a different {file[:-5]}: yours was kept, and the show uses it.")
                    continue
                package.extract(source_path, f"fixtures/{file}", there)
                types_added += 1
            for file in manifest.get("models", []):
                there = os.path.join(self.models_dir, file)
                os.makedirs(self.models_dir, exist_ok=True)
                if os.path.exists(there):
                    with open(there, "rb") as handle:
                        if handle.read() != package.entry_bytes(source_path, f"models/{file}"):
                            warnings.append(f"Your models have a different {file}: yours was kept, and the show uses it.")
                    continue
                package.extract(source_path, f"models/{file}", there)
            for file in manifest.get("gobos", []):
                there = os.path.join(self.gobos_dir, file)
                os.makedirs(self.gobos_dir, exist_ok=True)
                if os.path.exists(there):
                    with open(there, "rb") as handle:
                        if handle.read() != package.entry_bytes(source_path, f"gobos/{file}"):
                            warnings.append(f"Your custom gobos have a different {file[:-4]}: yours was kept, and the show uses it.")
                    continue
                package.extract(source_path, f"gobos/{file}", there)
            moved = {}
            if manifest["media"]:
                folder = os.path.join(self.library, "media", os.path.basename(target)[:-4])
                os.makedirs(folder, exist_ok=True)
                for stored, original in manifest["media"].items():
                    package.extract(source_path, f"media/{stored}", os.path.join(folder, stored))
                    moved[original] = os.path.join(folder, stored)
            for ending in manifest["side_files"]:
                package.extract(source_path, f"show/{show[:-4]}{ending}", target[:-4] + ending)
            if moved and os.path.exists(self._screens_path(target)):
                self._repoint_screens(target, moved)
            if moved and os.path.exists(self._pieces_path(target)):
                self._repoint_pieces(target, moved)
            if moved and os.path.exists(self._paper_path(target)):
                self._repoint_logo(target, moved)
            if moved and os.path.exists(self._projectors_path(target)):
                self._repoint_projectors(target, moved)
            if moved and os.path.exists(self._cues_path(target)):
                kept = self._cue_file(target)
                kept["timeline"]["sound"] = moved.get(kept["timeline"]["sound"], kept["timeline"]["sound"])
                self._write_cues(target, kept)
            package.extract(source_path, f"show/{show}", target)    # last: the show appears once all it needs is there
        return {"kind": "package", "name": os.path.basename(target), "renamed": renamed, "types_added": types_added,
                "media": len(moved), "warnings": warnings, "made": manifest.get("made", "")}

    def _repoint_pieces(self, mvr_path, moved):
        """Set pieces that wear a picture from where it was on the computer a package was made on
        are given its new place here."""
        target = self._pieces_path(mvr_path)
        try:
            with open(target, encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            return
        for entry in kept.get("pieces", []) if isinstance(kept, dict) else []:
            if isinstance(entry, dict) and entry.get("picture") in moved:
                entry["picture"] = moved[entry["picture"]]
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump(kept, handle, indent=1)
        os.replace(target + ".part", target)

    def _repoint_projectors(self, mvr_path, moved):
        """Projectors that throw a picture or film from where it was on the computer a package was made on are given its new place here."""
        target = self._projectors_path(mvr_path)
        try:
            with open(target, encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            return
        for entry in kept.get("projectors", []) if isinstance(kept, dict) else []:
            if isinstance(entry, dict) and entry.get("value") in moved:
                entry["value"] = moved[entry["value"]]
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump(kept, handle, indent=1)
        os.replace(target + ".part", target)

    def _repoint_logo(self, mvr_path, moved):
        """A paper's logo from where it was on the computer a package was made on is given its new place here."""
        target = self._paper_path(mvr_path)
        try:
            with open(target, encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            return
        if not isinstance(kept, dict) or kept.get("logo") not in moved:
            return
        kept["logo"] = moved[kept["logo"]]
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump(kept, handle, indent=1)
        os.replace(target + ".part", target)

    def _repoint_screens(self, mvr_path, moved):
        """Screens that show a picture or film from where it was on the computer a package was made
        on are given its new place here."""
        target = self._screens_path(mvr_path)
        try:
            with open(target, encoding="utf-8") as handle:
                kept = json.load(handle)
        except (OSError, ValueError):
            return
        for entry in kept.get("screens", []) if isinstance(kept, dict) else []:
            for content in [entry, *(entry.get("sections") or [])] if isinstance(entry, dict) else []:
                if isinstance(content, dict) and content.get("value") in moved:
                    content["value"] = moved[content["value"]]
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump(kept, handle, indent=1)
        os.replace(target + ".part", target)

    def _show_path(self, name):
        if not isinstance(name, str) or os.path.basename(name) != name or not name.lower().endswith(".mvr"):
            raise Problem("That show is not in the library.")
        path = os.path.join(self.shows_dir, name)
        if not os.path.isfile(path):
            raise Problem(f"{name} is no longer in the library.")
        return path

    def show_detail(self, name, console=True):
        """A show's patch as the visualizer will have it: every fixture, what it occupies, and what
        collides. Saved edits are laid over the MVR by the core, as Unreal does."""
        path = self._show_path(name)
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so the patch cannot be read. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, "--patch", path, self.fixtures_dir], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The patch could not be read: {error}") from None
        fixtures = []
        by_uuid = {}
        focus_points = []    # the rig file's own, which fixtures can be aimed at
        for line in done.stdout.splitlines():
            parts = line.split("\t")
            if parts[0] == "error" and len(parts) == 2:
                raise Problem(f"{name} cannot be read: {parts[1]}")
            try:
                if parts[0] == "focuspoint" and len(parts) == 6:
                    focus_points.append({"uuid": parts[1], "name": parts[2] or "Focus point", "place": [round(float(part), 3) for part in parts[3:6]], "own": False})
                elif parts[0] == "focus" and len(parts) == 3 and parts[1] in by_uuid:
                    by_uuid[parts[1]]["focus"] = parts[2]    # the focus point the rig file aims it at
                elif parts[0] == "fixture" and len(parts) == 14:
                    row = {"uuid": parts[1], "id": parts[2], "name": parts[3], "layer": parts[4], "type": parts[5],
                           "mode": parts[6], "universe": int(parts[7]), "address": int(parts[8]), "slots": int(parts[9]),
                           "notes": [note for note in parts[10].split(",") if note], "problems": [],
                           "weight": float(parts[11]), "power": float(parts[12]), "power_rated": parts[13] == "rated",
                           "place": None, "invert_pan": False, "invert_tilt": False, "has_pan": False, "has_tilt": False, "modes": []}
                    fixtures.append(row)
                    if row["uuid"]:
                        by_uuid[row["uuid"]] = row
                elif parts[0] == "place" and len(parts) == 12 and parts[1] in by_uuid:
                    # Millimetres and degrees in the rig file's coordinates: x toward stage left, y upstage, z up.
                    by_uuid[parts[1]].update(place=[round(float(part), 4) for part in parts[2:8]], invert_pan=parts[8] == "1", invert_tilt=parts[9] == "1",
                                             has_pan=parts[10] == "1", has_tilt=parts[11] == "1")
                elif parts[0] == "modes" and len(parts) >= 4 and parts[1] in by_uuid:
                    by_uuid[parts[1]]["modes"] = [{"name": parts[k], "slots": int(parts[k + 1])} for k in range(2, len(parts) - 1, 2)]
                elif parts[0] == "barndoors" and len(parts) == 3 and parts[1] in by_uuid:
                    # Its barn doors: the four leaves, top first (0 open to 1 across the beam), and the turn in degrees.
                    numbers = [float(part) for part in parts[2].split()]
                    if len(numbers) == 5:
                        by_uuid[parts[1]]["barn_doors"] = {"top": numbers[0], "right": numbers[1], "bottom": numbers[2], "left": numbers[3], "turn": numbers[4]}
                elif parts[0] == "pixels" and len(parts) == 7 and parts[1] in by_uuid:
                    # Its rows of pixels, and how they are ordered: its own setting (own) or its type's in the show.
                    by_uuid[parts[1]]["pixels"] = {"rows": pixel_rows(parts[2]), "swaps": pixel_names(parts[3]), "invert": pixel_names(parts[4]),
                                                   "swap": pixel_names(parts[5]), "own": parts[6] == "1"}
            except ValueError:
                continue
        return dict(check_patch(fixtures), name=name, edited=self._edited(path), totals=rig_totals(fixtures), focus_points=focus_points + self._own_focus_points(path),
                    groups=self._group_rows(path), console=self._citp_compare(fixtures) if console else None,
                    open=bool(self._run and self._run["process"].poll() is None and self._run["name"] == name),
                    watching=self._watching() == name)    # open in the visualizer, where what is selected is marked

    def _change_show(self, name, arguments, what):
        """Has the core change a show's edits file (adding or removing fixtures). Returns its answer lines."""
        path = self._show_path(name)
        if not os.path.exists(self.inspector):
            raise Problem(f"The core library is not built, so {what}. See System.", code="no_core")
        with self._lock:
            # Also while Unreal has the show open: it looks at the show's files twice a second and takes up what changed in them.
            try:
                done = subprocess.run([self.inspector, arguments[0], path, *arguments[1:]], capture_output=True, text=True, errors="replace", timeout=120)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise Problem(f"The show could not be changed: {error}") from None
        lines = [line.split("\t", 1) for line in done.stdout.splitlines() if "\t" in line]
        failed = next((text for kind, text in lines if kind == "error"), None)
        if failed or done.returncode != 0:
            raise Problem(f"The show could not be changed: {failed or 'the core gave no reason'}.")
        return lines

    def add_fixtures(self, name, fixture, mode="", count=1, universe=0, address=1, first_id=0):
        """Adds fixtures of a type from the fixture library to a show. They are kept in the show's
        edits, set down in front of the stage, and placed in the Unreal Editor like any other."""
        if not isinstance(fixture, str) or os.path.basename(fixture) != fixture or not fixture.lower().endswith(".gdtf") or \
                not os.path.isfile(os.path.join(self.fixtures_dir, fixture)):
            raise Problem("That fixture type is not in your fixture library.")
        numbers = {"count": count, "universe": universe, "address": address, "first id": first_id}
        for label, value in numbers.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise Problem(f"The {label} must be a whole number.")
        if not 1 <= count <= 512:
            raise Problem("Between 1 and 512 fixtures can be added at a time.")
        if universe > 32767 or not 1 <= address <= 512:
            raise Problem("The universe must be 1 to 32767 (0 leaves them unpatched) and the address 1 to 512.")
        lines = self._change_show(name, ["--add", self.fixtures_dir, fixture, str(mode or ""), str(count), str(universe), str(address), str(first_id)],
                                  "fixtures cannot be added")
        return {"added": [text for kind, text in lines if kind == "added"]}

    # What can be set on fixtures of a show, as the core's --set takes it, and what each is.
    _SETTABLE = {"x": "number", "y": "number", "z": "number", "dx": "number", "dy": "number", "dz": "number",
                 "stepx": "number", "stepy": "number", "stepz": "number", "rx": "angle", "ry": "angle", "rz": "angle", "spin": "angle",
                 "aimx": "number", "aimy": "number", "aimz": "number",
                 "universe": "universe", "address": "address", "mode": "text", "name": "text", "number": "whole", "id": "id",
                 "invertpan": "flag", "inverttilt": "flag", "type": "type", "reset": "reset",
                 "pixelinvert": "rows", "pixelnormal": "rows", "pixelswap": "rows", "pixelunswap": "rows",
                 "barntop": "leaf", "barnright": "leaf", "barnbottom": "leaf", "barnleft": "leaf", "barnturn": "angle"}

    def set_fixtures(self, name, uuids, changes):
        """Changes fixtures of a show: where they stand and how they are turned (millimetres and
        degrees, the rig file's coordinates) or the point they are aimed at (`aimx/y/z`), their patch, mode, name, number, whether their own
        pan and tilt are mirrored, and their fixture type (`type`, a file of the fixture library). Several fixtures are taken in the order given: a patch runs on
        from one to the next, `stepx/y/z` sets them out in a row, `number` and `id` count up.
        Everything goes into the show's edits through the core; the rig file is not touched, and a
        show that is open in Unreal takes the change up within half a second."""
        if not isinstance(uuids, list) or not uuids or len(uuids) > 2000 or any(not isinstance(uuid, str) or not re.fullmatch(r"[0-9A-Fa-f-]{1,64}", uuid) for uuid in uuids):
            raise Problem("No fixtures were specified.")
        if not isinstance(changes, dict) or not changes:
            raise Problem("Nothing to change was specified.")
        arguments = []
        for key, value in changes.items():
            kind = self._SETTABLE.get(key)
            if kind is None:
                raise Problem(f"Unknown fixture property: {key}.")
            if kind in ("number", "angle"):
                limit = 360 if kind == "angle" else 5_000_000
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not -limit <= value <= limit:
                    raise Problem("Angles must be between -360 and 360 degrees." if kind == "angle" else "Places are within five kilometres of the middle of the stage.")
                written = f"{value:.6f}".rstrip("0").rstrip(".")
            elif kind in ("universe", "address", "whole"):
                low, high = {"universe": (0, 32767), "address": (1, 512), "whole": (0, 1_000_000)}[kind]
                if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                    raise Problem({"universe": "A universe is a whole number from 1 to 32767; 0 unpatches.", "address": "An address is a whole number from 1 to 512.",
                                   "whole": "The first number is a whole number."}[kind])
                written = str(value)
            elif kind == "id":
                if value in ("", None):
                    written = ""
                elif isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100_000_000:
                    raise Problem("A fixture ID must be a whole number, or empty.")
                else:
                    written = str(value)
            elif kind == "flag":
                if not isinstance(value, bool):
                    raise Problem(f"{key} must be on or off.")
                written = "1" if value else "0"
            elif kind == "leaf":
                # How far a leaf of the barn doors comes in: 0 at the beam's rim, 0.5 at its centre, 1 at the far rim.
                if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not 0 <= value <= 1:
                    raise Problem("A barn door leaf comes in from 0 (open) to 1 (across the whole beam).")
                written = f"{value:.4f}".rstrip("0").rstrip(".")
            elif kind == "reset":
                if value not in ("place", "patch", "mode", "name", "invert", "type", "pixels", "barndoors", "all"):
                    raise Problem("Reset applies to position, patch, mode, name, inversion, type, pixel order, barn doors, or all.")
                written = value
            elif kind == "rows":
                # Rows of pixels to invert or put right (pixelinvert, pixelnormal), kinds of row to swap or not (pixelswap, pixelunswap).
                written = ",".join(checked_pixel_names(value))
                if not written:
                    continue
            elif kind == "type":
                # A file of the fixture library as these fixtures' own type; nothing: the rig file's type again.
                if not isinstance(value, str) or (value and (os.path.basename(value) != value or not value.lower().endswith(".gdtf"))):
                    raise Problem("Choose a fixture type from your fixture library.")
                if value and not os.path.isfile(os.path.join(self.fixtures_dir, value)):
                    raise Problem(f"{value} is not in the fixture library.")
                written = value
            else:
                if not isinstance(value, str) or len(value) > 200 or any(ord(character) < 32 for character in value) or (key == "mode" and not value):
                    raise Problem("That name cannot be used.")
                written = value.strip() if key == "name" else value
            arguments.append(f"{key}={written}")
        if ("universe" in changes) != ("address" in changes) and changes.get("universe") != 0:
            raise Problem("A patch needs both a universe and an address.")
        if any(key in changes for key in ("aimx", "aimy", "aimz")) and not all(key in changes for key in ("aimx", "aimy", "aimz")):
            raise Problem("Aiming needs a point: X, Y and Z.")
        lines = self._change_show(name, ["--set", self.fixtures_dir, ",".join(uuids), *arguments], "fixtures cannot be changed")
        answer = {"set": [text for kind, text in lines if kind == "set"]}
        if "aimx" in changes:
            # Which were turned toward the point, and why the others were not: those that pan or tilt are aimed by the console.
            answer["aimed"] = [text for kind, text in lines if kind == "aimed"]
            answer["not_aimed"] = [{"uuid": text.split("\t")[0], "why": text.split("\t")[-1]} for kind, text in lines if kind == "notaimed"]
        return answer

    def remove_fixture(self, name, uuid, restore=False):
        """Takes a fixture out of a show, or puts one of the rig file's back in. The MVR is not touched."""
        return self.remove_fixtures(name, [uuid], restore)

    def remove_fixtures(self, name, uuids, restore=False):
        """The same for several fixtures at once, in one change to the show's edits."""
        if not isinstance(uuids, list) or not uuids or len(uuids) > 5000 or any(not isinstance(uuid, str) or not re.fullmatch(r"[0-9A-Fa-f-]{1,64}", uuid) for uuid in uuids):
            raise Problem("That fixture is not in this show.")
        lines = self._change_show(name, ["--restore" if restore else "--remove", ",".join(uuids)], "fixtures cannot be removed")
        done = sum(1 for kind, _ in lines if kind in ("removed", "restored"))
        return {"done": done > 0, "count": done}

    def remove_type(self, name, spec, restore=False):
        """Takes every fixture of one type out of a show, or puts them all back: for what the
        visualizer can do without, such as dimmer channels and media server layers. They stay in the
        rig file and in an export's patch only as the edits say: taken out, they are not exported."""
        if not isinstance(spec, str) or not spec:
            raise Problem("No fixture type was specified.")
        lines = self._change_show(name, ["--restore-type" if restore else "--remove-type", spec], "the fixtures cannot be taken out")
        done = sum(1 for kind, _ in lines if kind in ("removed", "restored"))
        return dict(self.show_types(name), count=done)

    def export_patch(self, name):
        """Saves a show's patch as a spreadsheet (CSV), with each fixture's weight and power and the totals."""
        detail = self.show_detail(name)
        os.makedirs(self.exports_dir, exist_ok=True)
        out = os.path.join(self.exports_dir, f"{name[:-4]} patch {time.strftime('%Y-%m-%d %H%M%S')}.csv")
        remarks = {"unpatched": "no address", "past_end": "runs past the end of its universe", "overlap": "shares addresses",
                   "notype": "no fixture type: left out", "nomode": "mode not found: first mode used", "moved": "moved",
                   "added": "added in Openviz", "removed": "removed: not on stage",
                   "repatched": "re-patched", "remoded": "mode changed"}
        with open(out + ".part", "w", newline="", encoding="utf-8-sig") as handle:    # with the mark Excel wants for UTF-8
            sheet = csv.writer(handle)
            sheet.writerow(["ID", "Name", "Type", "Mode", "Universe", "Address", "Slots", "Layer", "Weight (kg)", "Power (W)", "Power is", "Remarks"])
            for row in detail["fixtures"]:
                out_of_rig = "notype" in row["notes"] or "removed" in row["notes"]
                sheet.writerow([row["id"], row["name"], row["type"].replace("@", " "), row["mode"],
                                "" if out_of_rig or row["universe"] <= 0 else row["universe"],
                                "" if out_of_rig or row["universe"] <= 0 else row["address"], row["slots"] or "", row["layer"],
                                f"{row['weight']:g}" if row["weight"] else "", f"{row['power']:g}" if row["power"] else "",
                                "" if not row["power"] else "rated" if row["power_rated"] else "light sources only",
                                "; ".join(remarks[key] for key in [*row["problems"], *row["notes"]] if key in remarks)])
            totals = detail["totals"]
            sheet.writerow([])
            sheet.writerow(["", f"Total of {totals['fixtures']} fixtures", "", "", "", "", "", "", f"{totals['weight']:g}", f"{totals['power']:g}"])
            if totals["no_weight"]:
                sheet.writerow(["", f"{totals['no_weight']} of them state no weight"])
            if totals["sources_only"]:
                sheet.writerow(["", f"For {totals['sources_only']} of them the power is that of the light sources only"])
        os.replace(out + ".part", out)
        return {"file": os.path.basename(out), "folder": self.exports_dir}

    def plot_choices(self):
        """The paper and the measures a plot is made with: as set, or as this computer's region has them."""
        settings = self.settings()
        paper, units = settings["plot_paper"], settings["plot_units"]
        if "auto" in (paper, units):
            inches, letter = self._region_measures()
            paper = ("tabloid" if letter else "a3") if paper == "auto" else paper
            units = ("imperial" if inches else "metric") if units == "auto" else units
        return paper, units

    def window_units(self):
        """What the window shows lengths in: "metric" or "imperial", as set or as the region has it."""
        units = self.settings()["units"]
        return units if units != "auto" else "imperial" if self._region_measures()[0] else "metric"

    def _region_measures(self):
        """(whether this computer's region measures in feet and inches, whether its paper is Letter and not A4). Asked once."""
        if self._region is None:
            region, inches = oslayer.region()
            self._region = (region in INCH_REGIONS if inches is None else inches, region in LETTER_REGIONS)
        return self._region

    def _plot_data(self, name):
        """Where everything in a show is and how big, from the core."""
        path = self._show_path(name)
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so the rig cannot be measured. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, "--plot", path, self.fixtures_dir], capture_output=True, text=True, errors="replace", timeout=300)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The rig could not be measured: {error}") from None
        failed = next((line.split("\t", 1)[1] for line in done.stdout.splitlines() if line.startswith("error\t")), None)
        if failed or done.returncode != 0:
            raise Problem(f"{name} cannot be read: {failed or 'the core gave no reason'}")
        return paperwork.read_plot(done.stdout)

    def _draw_scenery(self, name, asked):
        """A show's scenery as lines, the hidden ones left out, as the core draws it for `asked`
        (paperwork.drawing_request). {} from a core that cannot: the plot then has boxes."""
        with tempfile.TemporaryDirectory() as folder:
            try:
                done = subprocess.run([self.inspector, "--plot-lines", self._show_path(name), self.fixtures_dir, folder], input=asked, capture_output=True, text=True,
                                      errors="replace", timeout=300)
            except (OSError, subprocess.TimeoutExpired):
                return {}
            if done.returncode != 0:
                return {}
            return paperwork.read_drawing(done.stdout, lambda file: self._made_picture(folder, file, grey=True))

    @staticmethod
    def _made_picture(folder, file, grey=False):
        """A picture the core wrote into the folder given it, and nothing from anywhere else."""
        if os.path.dirname(os.path.abspath(file)) != os.path.abspath(folder):
            return None
        try:
            with open(file, "rb") as handle:
                return paperwork.read_ppm(handle.read(), grey)
        except OSError:
            return None

    def _wheel_data(self, name, spec=None):
        """The wheels of a show's fixture types (or of one alone), with their gobos' pictures, for the colours and gobos list.
        A core that cannot say leaves the list out rather than the paperwork."""
        path = self._show_path(name)
        with tempfile.TemporaryDirectory() as folder:
            try:
                done = subprocess.run([self.inspector, "--wheel-list", path, self.fixtures_dir, folder, *([spec] if spec else [])], capture_output=True, text=True,
                                      errors="replace", timeout=300)
            except (OSError, subprocess.TimeoutExpired):
                return []
            if done.returncode != 0:
                return []
            return paperwork.read_wheels(done.stdout, lambda file: self._made_picture(folder, file))

    def _logo_picture(self, path):
        """A logo file as the paper takes it: a JPEG as it is ({"jpeg": bytes}), a PNG as the core
        reads it ({"width", "height", "rgb"}, over white, at most LOGO_PIXELS across), or None where
        there is none or it cannot be read: the paper is then made without it."""
        if not path or not os.path.isfile(path) or not path.lower().endswith(paperwork.LOGO_ENDINGS):
            return None
        if path.lower().endswith((".jpg", ".jpeg")):
            try:
                with open(path, "rb") as handle:
                    data = handle.read(LOGO_BYTES + 1)
            except OSError:
                return None
            return {"jpeg": data} if len(data) <= LOGO_BYTES and pdf.jpeg_size(data) else None
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "logo.ppm")
            try:
                done = subprocess.run([self.inspector, "--picture", path, out, str(LOGO_PIXELS)], capture_output=True, text=True,
                                      errors="replace", timeout=60)
                if done.returncode != 0:
                    return None
                with open(out, "rb") as handle:
                    read = paperwork.read_ppm(handle.read())
            except (OSError, subprocess.TimeoutExpired):
                return None
        return {"width": read[0], "height": read[1], "rgb": read[2]} if read else None

    def _paper_choice(self, what, paper, units):
        if what not in ("plot", "paperwork"):
            raise Problem("Choose the light plot or the paperwork.")
        chosen = self.plot_choices()
        paper = chosen[0] if paper in (None, "", "auto") else paper
        units = chosen[1] if units in (None, "", "auto") else units
        if paper not in paperwork.PAPERS or units not in paperwork.UNITS:
            raise Problem("Unsupported paper size or units.")
        return paper, units

    def _show_stamp(self, name):
        """When a show's files, and the fixture library, were last written: what was worked out from them holds until this changes."""
        path = self._show_path(name)
        stamps = []
        for file in (path, *(path[:-4] + ending for ending in self.SIDE_FILES if ending != ".paper.json"), self.fixtures_dir, self.models_dir):
            try:
                stamps.append(os.stat(file).st_mtime_ns)
            except OSError:
                stamps.append(0)
        return tuple(stamps)

    def _paper_parts(self, name):
        """What the paper is made from: the patch, and where everything is with the screens and projectors
        added here. Kept while the show's files are as they were, as the sheet editor asks again at every click."""
        stamp = self._show_stamp(name)
        kept = self._paper_kept
        if kept and kept[:2] == (name, stamp):
            return kept[2], kept[3]
        detail = self.show_detail(name)
        plot = self._plot_data(name)
        for screen in self._screen_settings(self._show_path(name)):
            if screen["added"]:    # the rig file's own screens are among its scenery already
                plot["objects"].append(paperwork.standing_screen(screen["name"], screen["width"], screen["height"], screen["x"], screen["y"], screen["z"], screen["turn"],
                                                                 screen.get("curve") or 0.0, screen.get("face")))
        for projector in self._projector_list(self._show_path(name)):
            plot["objects"].append(paperwork.projector_box(projector["name"], projector["x"], projector["y"], projector["z"], projector["turn"], projector["tilt"], projector["roll"]))
        plot["focus_points"] = detail["focus_points"]    # the rig file's and the show's own
        self._paper_kept = (name, stamp, detail, plot)
        return detail, plot

    def _scenery_drawn(self, name):
        """_draw_scenery, with its last answers kept: a sheet is drawn again for every fixture taken off it, its scenery is not."""
        stamp = self._show_stamp(name)

        def draw(asked):
            key = (name, stamp, asked)
            with self._drawings_lock:
                if key in self._drawings:
                    self._drawings[key] = self._drawings.pop(key)    # the newest last
                    return self._drawings[key]
            made = self._draw_scenery(name, asked)
            with self._drawings_lock:
                self._drawings[key] = made
                while len(self._drawings) > 12:
                    self._drawings.pop(next(iter(self._drawings)))
            return made
        return draw

    def _scales(self):
        """The scales a sheet can be drawn at, as [number, what the title block says], for the units paper has."""
        if self.plot_choices()[1] == "imperial":
            return [[ratio, text] for ratio, text in paperwork.IMPERIAL_SCALES]
        return [[ratio, f"1:{ratio}"] for ratio in paperwork.METRIC_SCALES]

    def paper_sheet(self, name, ident, paper=None, units=None, ghosts=False):
        """A sheet of a show's plot for the page's sheet editor: as SVG, with every fixture on it to be
        picked, and what there is to choose from (types, layers, truss, groups, pieces of scenery)."""
        paper, units = self._paper_choice("plot", paper, units)
        detail, plot = self._paper_parts(name)
        edits = self._paper_edits(self._show_path(name))
        try:
            made = paperwork.sheet_markup(name, detail["fixtures"], plot, ident, paper, units, edits=edits, logo=self._logo_picture(edits["logo"]), draw=self._scenery_drawn(name), ghosts=ghosts)
        except ValueError as error:
            raise Problem(f"This sheet cannot be drawn: {error}.") from None
        there = {row["uuid"]: row for row in paperwork.dress_rows(detail["fixtures"], edits) if row["uuid"] in plot["places"] and paperwork.on_stage(row)}
        return {"id": ident, "svg": made["svg"], "views": made["views"],
                "pictures": {key: {"type": kind, "data": base64.b64encode(data).decode("ascii")} for key, (kind, data) in made["pictures"].items()},
                "fixtures": {uuid: {"id": row["id"], "name": row["name"], "type": row["own_type"], "called": paperwork.type_name(row), "layer": row["layer"]} for uuid, row in there.items()},
                "layers": sorted({row["layer"] for row in there.values()} | {item["layer"] for item in plot["objects"]}, key=str.casefold),
                "positions": [{"name": one["name"], "fixtures": [uuid for uuid in one["fixtures"] if uuid in there]} for one in rigging.positions(plot) if any(uuid in there for uuid in one["fixtures"])],
                "groups": [{"name": group["name"], "fixtures": [uuid for uuid in group["uuids"] if uuid in there]} for group in self._group_rows(self._show_path(name))],
                "objects": [{"key": paperwork.object_key(index, item), "name": item["name"] or item["class"] or item["kind"], "kind": paperwork.kind_of(item)} for index, item in enumerate(plot["objects"]) if item["boxes"]]}

    def paper_types(self, name):
        """How each fixture type of a show is drawn on its plot: the symbol, its fill and letters, and which symbol would suit it."""
        detail, plot = self._paper_parts(name)
        edits = self._paper_edits(self._show_path(name))
        rows = [row for row in paperwork.dress_rows(detail["fixtures"], dict(edits, types={key: dict(entry, hidden=False) for key, entry in edits["types"].items()})) if paperwork.on_stage(row)]
        styles = paperwork.symbols_for(rows, plot, edits)
        plain = paperwork.symbols_for(rows, plot, paperwork.paper_edits())
        called = {row["own_type"]: paperwork.type_name(row) for row in rows}
        shade = lambda fill: "#" + "".join(f"{round(part * 255):02x}" for part in ((fill,) * 3 if isinstance(fill, (int, float)) else fill))
        return {"name": name, "types": [{"type": own, "called": called[own], "count": sum(1 for row in rows if row["own_type"] == own), "symbol": style["symbol"], "suited": plain[own]["symbol"], "fill": shade(style["fill"]),
                                         "letters": style["letters"], "own": dict(paperwork.paper_edits({"types": {own: {}}})["types"][own], **edits["types"].get(own, {}))} for own, style in sorted(styles.items(), key=lambda entry: called[entry[0]].casefold())],
                "symbols": [{"key": key, "label": label, "group": group, "shapes": shapes} for key, label, group, shapes in symbols.SYMBOLS]}

    def _paper_pdf(self, name, what, paper, units):
        """A show's light plot or its lists as PDF bytes, with what was changed about its paper."""
        detail, plot = self._paper_parts(name)
        edits = self._paper_edits(self._show_path(name))
        logo = self._logo_picture(edits["logo"])
        try:
            if what == "plot":
                return paperwork.plot_pdf(name, detail["fixtures"], plot, paper, units, edits=edits, logo=logo, draw=self._scenery_drawn(name))
            wheels = self._wheel_data(name) if edits["lists"].get("wheels") else None
            return paperwork.paperwork_pdf(name, detail, plot, paper, units, edits=edits, wheels=wheels, logo=logo)
        except ValueError as error:
            raise Problem(f"Nothing to draw: {error}. Add a sheet under Plot Sheets, or choose a list under Lists, on the Paperwork tab.") from None

    def preview_paper(self, name, what, paper=None, units=None):
        """The same as export_paper, as bytes to look at, saved nowhere."""
        paper, units = self._paper_choice(what, paper, units)
        return PdfBytes(self._paper_pdf(name, what, paper, units))

    # --------------------------------------------------------------- what goes on paper

    @staticmethod
    def _paper_path(mvr_path):
        return mvr_path[:-4] + ".paper.json"    # what was changed about a show's plot and paperwork

    def _paper_edits(self, mvr_path):
        try:
            with open(self._paper_path(mvr_path), encoding="utf-8") as handle:
                return paperwork.paper_edits(json.load(handle))
        except (OSError, ValueError):
            return paperwork.paper_edits()

    def paper_settings(self, name):
        """What was changed about a show's plot and paperwork (title block, sheets, notes, labels,
        names in the key, what is written about each fixture), and the choices there are."""
        path = self._show_path(name)
        edits = self._paper_edits(path)
        return {"name": name, "edits": edits, "logo_found": bool(edits["logo"]) and os.path.isfile(edits["logo"]),
                "sheets": list(paperwork.PAPER_SHEETS), "lists": list(paperwork.PAPER_LISTS), "summary_parts": list(paperwork.PAPER_SUMMARY), "columns": list(paperwork.PAPER_COLUMNS), "groupings": list(paperwork.PAPER_GROUPS),
                "labels": list(paperwork.PAPER_LABELS), "focus": list(paperwork.PAPER_FOCUS), "scenery": list(paperwork.PAPER_SCENERY), "symbol_sizes": list(paperwork.SYMBOL_SIZES), "scales": self._scales(), "fields": list(paperwork.FIXTURE_FIELDS),
                "text": list(paperwork.PAPER_TEXT)}

    def set_paper(self, name, changes):
        """Changes what goes on a show's paper. Text fields, "sheets" and "lists" ({key: on}),
        "labels", "types" ({type name: {"name", "hidden"}}) and "fixtures" ({uuid: {"purpose",
        "colour", "note"}}) are laid over what was there; an empty name or field takes it back."""
        path = self._show_path(name)
        if not isinstance(changes, dict) or not changes:
            raise Problem("Nothing to change was specified.")

        def text(value, longest, what):
            if not isinstance(value, str) or len(value) > longest or any(ord(c) < 32 and c not in "\n\t" for c in value):
                raise Problem(f"That value cannot be used as {what}.")
            return value.strip() if "\n" not in value else value.rstrip()

        with self._lock:
            edits = self._paper_edits(path)
            for key, value in changes.items():
                if key in paperwork.PAPER_TEXT:
                    edits[key] = text(value, 4000 if key == "notes" else 200, "text on paper")
                elif key in ("sheets", "lists"):
                    known = paperwork.PAPER_SHEETS if key == "sheets" else paperwork.PAPER_LISTS
                    if not isinstance(value, dict) or any(part not in known or not isinstance(on, bool) for part, on in value.items()):
                        raise Problem("Sheets and lists must be on or off.")
                    untouched = edits["pages"] == paperwork.usual_pages(edits["sheets"])
                    edits[key].update(value)
                    if untouched:    # the sheets a show has without a word about them
                        edits["pages"] = paperwork.usual_pages(edits["sheets"])
                elif key in ("list_order", "list_follow", "summary_hide", "schedule_hide"):
                    known = {"summary_hide": paperwork.PAPER_SUMMARY, "schedule_hide": paperwork.PAPER_COLUMNS}.get(key, paperwork.PAPER_LISTS)
                    if not isinstance(value, list) or any(part not in known for part in value) or len(set(value)) != len(value):
                        raise Problem("That is not among the lists, the parts of the summary or the columns of the schedule.")
                    edits[key] = list(value)
                elif key == "schedule_by":
                    if value not in paperwork.PAPER_GROUPS:
                        raise Problem("The schedule is divided by layer, hanging position, fixture type or purpose, or not at all.")
                    edits[key] = value
                elif key == "labels":
                    if value not in paperwork.PAPER_LABELS:
                        raise Problem("Labels must be ID and address, ID, address, purpose or none.")
                    edits["labels"] = value
                elif key in paperwork.PAPER_WEIGHTS:
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 500:
                        raise Problem("A weight is a number, from 0 (not counted) to 500 kg.")
                    edits[key] = round(float(value), 4)
                elif key in ("dimensions", "spacing"):
                    if not isinstance(value, bool):
                        raise Problem("Truss dimensions and fixture spacing are on the plot or not.")
                    edits[key] = value
                elif key == "focus":
                    if value not in paperwork.PAPER_FOCUS:
                        raise Problem("Focus points on the plot are marked, marked with lines, or left off.")
                    edits["focus"] = value
                elif key == "pages":
                    try:
                        edits["pages"] = paperwork.checked_pages(value)
                    except ValueError as error:
                        raise Problem(str(error)) from None
                elif key == "symbol_size":
                    if isinstance(value, bool) or value not in paperwork.SYMBOL_SIZES:
                        raise Problem("Symbols are drawn at true size, or 1.25, 1.5 or 2 times as large.")
                    edits["symbol_size"] = float(value)
                elif key == "scenery":
                    if value not in paperwork.PAPER_SCENERY:
                        raise Problem("Scenery on the plot is drawn as lines or as boxes.")
                    edits["scenery"] = value
                elif key == "logo":
                    value = text(value, 1000, "a logo's file") if isinstance(value, str) else value
                    if value and (not isinstance(value, str) or not os.path.isabs(value) or not value.lower().endswith(paperwork.LOGO_ENDINGS)):
                        raise Problem("A logo is a PNG or JPEG picture, given by its whole path.")
                    if value and not os.path.isfile(value):
                        raise Problem(f"There is no picture at {value}.")
                    if value and self._logo_picture(value) is None:
                        raise Problem("That picture cannot be read: save it as a PNG or a JPEG (not a CMYK one) and choose it again.")
                    edits["logo"] = value
                elif key == "types":
                    if not isinstance(value, dict) or len(value) > 500:
                        raise Problem("No fixture types were specified.")
                    for type_name, entry in value.items():
                        if not isinstance(type_name, str) or not isinstance(entry, dict) or any(part not in ("name", "hidden", "symbol", "letters", "fill") for part in entry):
                            raise Problem("Fixture types on paper have a name, a symbol with its letters and colour, and a hide setting.")
                        now = edits["types"].setdefault(type_name, {"name": "", "hidden": False, "symbol": "", "letters": "", "fill": ""})
                        if "symbol" in entry:
                            if entry["symbol"] not in ("", symbols.OUTLINE, *symbols.SHAPES):
                                raise Problem("There is no symbol of that name.")
                            now["symbol"] = entry["symbol"]
                        if "letters" in entry:
                            now["letters"] = text(entry["letters"], 4, "a symbol's letters")
                        if "fill" in entry:
                            if entry["fill"] and symbols.colour_of(entry["fill"], None) is None:
                                raise Problem("A symbol's colour is given as #rrggbb.")
                            now["fill"] = entry["fill"]
                        if "name" in entry:
                            now["name"] = text(entry["name"], 100, "a name")
                        if "hidden" in entry:
                            if not isinstance(entry["hidden"], bool):
                                raise Problem("Hide must be on or off.")
                            now["hidden"] = entry["hidden"]
                elif key == "fixtures":
                    if not isinstance(value, dict) or len(value) > 5000:
                        raise Problem("No fixtures were specified.")
                    for uuid, entry in value.items():
                        if not isinstance(uuid, str) or not re.fullmatch(r"[0-9A-Fa-f-]{1,64}", uuid) or not isinstance(entry, dict) or \
                                any(part not in paperwork.FIXTURE_FIELDS for part in entry):
                            raise Problem("Fixture notes are a purpose, a colour, a note and a circuit.")
                        now = edits["fixtures"].setdefault(uuid, {field: "" for field in paperwork.FIXTURE_FIELDS})
                        for field, words in entry.items():
                            now[field] = text(words, 200, "a fixture's " + field)
                else:
                    raise Problem(f"Unknown paperwork setting: {key}.")
            # Only what differs from how paper is by default is kept.
            usual = paperwork.paper_edits()
            kept = {key: edits[key] for key in paperwork.PAPER_TEXT if edits[key]}
            for key in ("sheets", "lists"):
                if edits[key] != usual[key]:
                    kept[key] = edits[key]
            edits = dict(edits, list_order=paperwork.paper_edits({"list_order": edits["list_order"]})["list_order"])
            for key in ("labels", "list_order", "list_follow", "summary_hide", "schedule_hide", "schedule_by"):
                if edits[key] != usual[key]:
                    kept[key] = edits[key]
            if not edits["dimensions"]:
                kept["dimensions"] = False
            if edits["spacing"]:
                kept["spacing"] = True
            kept.update({key: edits[key] for key in paperwork.PAPER_WEIGHTS if edits[key]})
            if edits["focus"] != usual["focus"]:
                kept["focus"] = edits["focus"]
            if edits["scenery"] != usual["scenery"]:
                kept["scenery"] = edits["scenery"]
            if edits["logo"]:
                kept["logo"] = edits["logo"]
            if edits["pages"] != paperwork.usual_pages(edits["sheets"]):
                kept["pages"] = [dict(sheet, panes=[{part: setting for part, setting in pane.items() if part == "view" or setting != paperwork.PAPER_VIEW[part]} for pane in sheet["panes"]]) for sheet in edits["pages"]]
            if edits["symbol_size"] != 1.0:
                kept["symbol_size"] = edits["symbol_size"]
            types = {type_name: {part: setting for part, setting in entry.items() if setting or part in ("name", "hidden")} for type_name, entry in edits["types"].items() if any(entry.values())}
            fixtures = {uuid: entry for uuid, entry in edits["fixtures"].items() if any(entry.values())}
            if types:
                kept["types"] = types
            if fixtures:
                kept["fixtures"] = fixtures
            target = self._paper_path(path)
            if kept:
                with open(target + ".part", "w", encoding="utf-8") as handle:
                    json.dump(kept, handle, indent=1)
                os.replace(target + ".part", target)
            elif os.path.exists(target):
                os.remove(target)
        return self.paper_settings(name)

    def export_paper(self, name, what, paper=None, units=None):
        """Saves a show's light plot ("plot") or its lists ("paperwork") as a PDF among the exports."""
        paper, units = self._paper_choice(what, paper, units)
        data = self._paper_pdf(name, what, paper, units)
        os.makedirs(self.exports_dir, exist_ok=True)
        out = os.path.join(self.exports_dir, f"{name[:-4]} {what} {time.strftime('%Y-%m-%d %H%M%S')}.pdf")
        with open(out + ".part", "wb") as handle:
            handle.write(data)
        os.replace(out + ".part", out)
        return {"file": os.path.basename(out), "folder": self.exports_dir, "paper": paper, "units": units}

    def open_export(self, file):
        """Opens something that was saved among the exports, in whatever this computer reads it with."""
        if not isinstance(file, str) or os.path.basename(file) != file or file.startswith("."):
            raise Problem("That file is not in the exports folder.")
        path = os.path.join(self.exports_dir, file)
        if not os.path.isfile(path):
            raise Problem(f"{file} is no longer in the exports folder.")
        try:
            oslayer.open_path(path)    # a file this program wrote itself
        except OSError as error:
            raise Problem(f"{file} could not be opened: {error}") from None
        return {"file": file}

    def found_exports(self):
        """MVR files sitting in the folders other applications export to, not yet in the library."""
        have = {(row["name"].casefold(), row["size"]) for row in self.shows()}
        rows = []
        for application, folder in self.export_folders:
            try:
                names = sorted(os.listdir(folder), key=str.casefold)
            except OSError:
                continue
            for name in names:
                path = os.path.join(folder, name)
                if name.lower().endswith(".mvr") and os.path.isfile(path) and (name.casefold(), os.path.getsize(path)) not in have:
                    rows.append({"application": application, "name": name, "path": path, "size": os.path.getsize(path),
                                 "modified": int(os.path.getmtime(path))})
        return rows

    def import_export(self, path):
        """Copies in one of the files found_exports listed. Nothing else on disk can be named."""
        if not any(row["path"] == path for row in self.found_exports()):
            raise Problem("That file is not among the exports found on this computer.")
        return self.add_file(os.path.basename(path), path)

    @staticmethod
    def _newer_revision(entry, by_name):
        """The newest revision of the same fixture by the same kind of uploader (the manufacturer, or
        the community) uploaded after this one, or None. `by_name`: the list's revisions by
        (manufacturer, fixture), casefolded."""
        same = by_name.get((entry["manufacturer"].casefold(), entry["fixture"].casefold()), [])
        later = [other for other in same if gdtf_share.by_manufacturer(other) == gdtf_share.by_manufacturer(entry) and other["creationDate"] > entry["creationDate"]]
        return max(later, key=lambda other: (other["creationDate"], other["rid"])) if later else None

    def fixtures(self):
        listed = {}
        entries, _, grouped = self._list()
        for entry in entries or []:
            listed[gdtf_share.file_name(entry)] = entry
        by_name = {(revisions[0]["manufacturer"].casefold(), revisions[0]["fixture"].casefold()): revisions for revisions in grouped if revisions}
        rows = []
        for name in sorted(os.listdir(self.fixtures_dir), key=str.casefold):
            path = os.path.join(self.fixtures_dir, name)
            if not (name.lower().endswith(".gdtf") and os.path.isfile(path)):
                continue
            row = dict(self._summary(path), file=name, size=os.path.getsize(path))
            entry = listed.get(name)
            if entry:
                row.update(rid=entry["rid"], revision=entry["revision"], by_manufacturer=gdtf_share.by_manufacturer(entry))
                # The same comparison the command-line downloader prints.
                theirs = {mode["name"]: mode["dmxfootprint"] for mode in entry["modes"] if mode["dmxfootprint"]}
                ours = {" ".join(mode["name"].split()): mode["footprint"] for mode in row["modes"]}
                if theirs and not row.get("error") and not row.get("unchecked"):
                    row["footprints_differ"] = sorted(name for name, slots in theirs.items() if ours.get(name) != slots)
                    row["footprints_checked"] = len(theirs)
                newer = self._newer_revision(entry, by_name)
                if newer:    # GDTF Share has had a newer upload of it since
                    row["update"] = {"rid": newer["rid"], "revision": newer["revision"], "file": gdtf_share.file_name(newer)}
            try:    # made with the Fixture Builder, so it can be edited there
                with zipfile.ZipFile(path) as archive:
                    row["built"] = fixture_builder.DESCRIPTION_FILE in archive.namelist()
            except (zipfile.BadZipFile, OSError):
                row["built"] = False
            rows.append(row)
        return rows

    def add_file(self, name, source_path):
        """Takes in a dropped file, already saved at `source_path`. Returns what became of it."""
        lower = str(name).lower()
        if lower.endswith(package.EXTENSION):
            return self._unpack(name, source_path)
        if lower.endswith(MODEL_ENDINGS):
            return self._add_model(name, source_path)
        closed = next((why for ending, why in CLOSED_MODELS.items() if lower.endswith(ending)), None)
        if closed:
            raise Problem(f"{os.path.basename(str(name))} is in {closed}.", code="export_needed")
        extension = next((known for known in (".mvr", ".gdtf", *NOT_READABLE) if lower.endswith(known)), "")
        if lower.endswith(".show.gz"):
            extension = ".show"
        if extension in NOT_READABLE:
            what, how = NOT_READABLE[extension]
            raise Problem(f"{os.path.basename(str(name))} is a {what}. {how}", code="export_needed")
        if extension not in (".mvr", ".gdtf"):
            raise Problem(f"{os.path.basename(str(name))} is not a supported file. Drop an MVR file (.mvr) with a rig, "
                          f"a GDTF file (.gdtf) with one fixture type, a show packed by Openviz (.openviz) or a 3D model ({MODEL_KINDS}). "
                          "grandMA3, Vectorworks and Capture can all export MVR.", code="unknown_type")
        wanted = "GeneralSceneDescription.xml" if extension == ".mvr" else "description.xml"
        try:
            with zipfile.ZipFile(source_path) as archive:
                names = archive.namelist()
        except (zipfile.BadZipFile, OSError):
            raise Problem(f"{os.path.basename(str(name))} is damaged or is not really "
                          f"{'an MVR' if extension == '.mvr' else 'a GDTF'} file: it does not open as an archive.") from None
        if wanted not in names:
            raise Problem(f"{os.path.basename(str(name))} has no {wanted} inside, so it is not "
                          f"{'an MVR' if extension == '.mvr' else 'a GDTF'} file.")

        folder = self.shows_dir if extension == ".mvr" else self.fixtures_dir
        with self._lock:
            target = os.path.join(folder, safe_name(name, extension))
            replaced = False
            if os.path.exists(target):
                if _same_file(target, source_path):
                    return {"kind": extension[1:], "name": os.path.basename(target), "already_here": True}
                # A different file under a name already in use: keep both.
                stem = os.path.basename(target)[:-len(extension)]
                number = 2
                while os.path.exists(os.path.join(folder, f"{stem} ({number}){extension}")):
                    number += 1
                target = os.path.join(folder, f"{stem} ({number}){extension}")
                replaced = True
            shutil.copyfile(source_path, target + ".part")
            os.replace(target + ".part", target)
        answer = {"kind": extension[1:], "name": os.path.basename(target), "renamed": replaced}
        if replaced and extension == ".mvr":
            answer["instead_of"] = safe_name(name, extension)    # the show whose name it would have had
        return answer

    def update_show(self, name, newer):
        """Puts a newer MVR of a show in the old one's place: `newer` is a show in the library (as a
        dropped file with a name already in use becomes), `name` the show it is a newer version of.

        What was done to the show in Openviz stays with it: the changes made in the Unreal Editor,
        the stored views, the hidden layers. They are found by each fixture's id in the file, which
        consoles and drawing programs keep from one export to the next. The old MVR is set aside.
        """
        path = self._show_path(name)
        newer_path = self._show_path(newer)
        if path == newer_path:
            raise Problem("That is the same show.")
        with self._lock:
            if self._run and self._run["process"].poll() is None and self._run["name"] in (name, newer):
                raise Problem("Close Unreal first: it has this show open.", code="running")
            before = self._fixture_ids(path)
            after = self._fixture_ids(newer_path)
            kept = f"{path[:-4]}.replaced-{time.strftime('%Y%m%d-%H%M%S')}.mvr.was"
            os.replace(path, kept)
            os.replace(newer_path, path)
            for extra in (".edits.xml", ".views.txt", ".hidden.json", ".screens.json", ".types.xml", ".pieces.json", ".paper.json", ".groups.json", ".focus.json", ".projectors.json", ".cues.json", ".levels.json", ".control.json", ".present.json"):    # anything done to the newer copy on its own
                stray = newer_path[:-4] + extra
                if os.path.exists(stray):
                    os.replace(stray, stray + ".was")
        edited = set()
        try:
            with open(self._edits_path(path), encoding="utf-8", errors="replace") as handle:
                edited = {found.upper() for found in re.findall(r'<Fixture\s[^>]*UUID="([^"]+)"', handle.read())}
        except OSError:
            pass
        return {"name": name, "kept_as": os.path.basename(kept),
                "fixtures": len(after), "added": len(after - before), "gone": len(before - after),
                "changes_kept": len(edited & after), "changes_lost": len(edited - after)}

    # --------------------------------------------------------------------- the list of shows

    # A show is its MVR and what is kept beside it under the same name (package.SIDE_ENDINGS), and
    # the earlier MVRs set aside when a newer one took its place. Named exactly, never by a prefix:
    # "rig.old.mvr" is a show of its own, not a file of "rig.mvr".
    def _show_files(self, folder, stem, set_aside=True):
        endings = (".mvr", *package.SIDE_ENDINGS)
        earlier = re.compile(re.escape(stem) + r"\.replaced-\d{8}-\d{6}\.mvr\.was")
        return sorted(entry for entry in os.listdir(folder)
                      if any(entry == stem + ending for ending in endings) or (set_aside and earlier.fullmatch(entry)))

    def _move_show(self, folder, stem, target_folder, target_stem, copy=False):
        for entry in self._show_files(folder, stem, set_aside=not copy):
            source, target = os.path.join(folder, entry), os.path.join(target_folder, target_stem + entry[len(stem):])
            if copy:
                shutil.copyfile(source, target)
            else:
                os.replace(source, target)

    def _refuse_if_open(self, name):
        run = self._cue_run
        if run and run["show"] == name and run["player"].is_alive():
            raise Problem("Release the show's cues first: they are running.", code="running")
        if self._run and self._run["process"].poll() is None and self._run["name"] == name:
            raise Problem("Close Unreal first: it has this show open.", code="running")

    def _free_stem(self, folder, wanted):
        """`wanted`, or the first of "wanted 2", "wanted 3"... that no show's file in `folder` uses."""
        taken = lambda stem: any(os.path.exists(os.path.join(folder, stem + ending)) for ending in (".mvr", *package.SIDE_ENDINGS))
        stem, number = wanted, 2
        while taken(stem):
            stem = f"{wanted} {number}"
            number += 1
        return stem

    def rename_show(self, name, new_name):
        """Gives a show another name: its MVR, everything kept beside it, and its undo history."""
        path = self._show_path(name)
        if not isinstance(new_name, str) or not new_name.strip():
            raise Problem("Give the show a name.")
        target_name = safe_name(new_name.strip(), ".mvr")
        if target_name == name:
            return {"name": name}
        target = os.path.join(self.shows_dir, target_name)
        with self._lock:
            self._refuse_if_open(name)
            # Only the same letters in other capitals may share a name, on a disk that does not tell them apart.
            if any(os.path.exists(os.path.join(self.shows_dir, target_name[:-4] + ending)) for ending in (".mvr", *package.SIDE_ENDINGS)) \
                    and not (os.path.exists(target) and os.path.samefile(path, target)):
                raise Problem(f"There is already a show named {target_name[:-4]}.")
            self._move_show(self.shows_dir, name[:-4], self.shows_dir, target_name[:-4])
            if os.path.exists(self._history_path(name)):
                os.replace(self._history_path(name), self._history_path(target_name))
            choices = self._engine_choices()
            if name in choices:
                choices[target_name] = choices.pop(name)
                self._keep_engine_choices(choices)
        return {"name": target_name}

    def new_show(self, name=""):
        """An empty show: a rig file of its own with nothing in it, to be built on the Stage tab from the
        fixture library and handed to a console as an MVR export."""
        called = name.strip() if isinstance(name, str) else ""
        if len(called) > 100 or any(ord(ch) < 32 or ch in '/\\:*?"<>|' for ch in called) or called.startswith("."):
            raise Problem('A show\'s name can be up to 100 characters, without / \\ : * ? " < > |.')
        scene = ('<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
                 f'<GeneralSceneDescription verMajor="1" verMinor="6" provider="Openviz" providerVersion="{openviz_version()}">\n  <Scene>\n    <Layers>\n'
                 f'      <Layer name="Rig" uuid="{str(uuid.uuid4()).upper()}">\n        <ChildList/>\n      </Layer>\n    </Layers>\n  </Scene>\n</GeneralSceneDescription>\n')
        with self._lock:
            stem = self._free_stem(self.shows_dir, called or "New Show")
            target = os.path.join(self.shows_dir, stem + ".mvr")
            os.makedirs(self.shows_dir, exist_ok=True)
            with zipfile.ZipFile(target + ".part", "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("GeneralSceneDescription.xml", scene)
            os.replace(target + ".part", target)
        return {"name": stem + ".mvr"}

    def duplicate_show(self, name):
        """A copy of a show under a name of its own ("<show> copy"), with what was done to it: edits,
        fixture types, set pieces, screens, views and paperwork. Undo starts afresh for the copy."""
        path = self._show_path(name)
        with self._lock:
            stem = self._free_stem(self.shows_dir, f"{name[:-4]} copy")
            self._move_show(self.shows_dir, name[:-4], self.shows_dir, stem, copy=True)
        return {"name": stem + ".mvr", "copied_from": os.path.basename(path)}

    def remove_show(self, name):
        """Takes a show off the list: its files and its undo history go to the library's "removed"
        folder, from where the Shows page can restore it, or delete it for good."""
        self._show_path(name)
        with self._lock:
            self._refuse_if_open(name)
            os.makedirs(self.removed_dir, exist_ok=True)
            wanted = f"{name[:-4]} {time.strftime('%Y-%m-%d %H%M%S')}"
            folder, number = os.path.join(self.removed_dir, wanted), 2
            while os.path.exists(folder):
                folder, number = os.path.join(self.removed_dir, f"{wanted} {number}"), number + 1
            os.makedirs(folder)
            with open(os.path.join(folder, "removed.json"), "w", encoding="utf-8") as handle:
                json.dump({"name": name, "removed": int(time.time())}, handle)
            self._move_show(self.shows_dir, name[:-4], folder, name[:-4])
            if os.path.exists(self._history_path(name)):
                os.replace(self._history_path(name), os.path.join(folder, "history.json"))
        return {"removed": name, "id": os.path.basename(folder)}

    def _removed_folder(self, ident):
        if not isinstance(ident, str) or ident != os.path.basename(ident) or ident in ("", ".", "..") or not os.path.isdir(os.path.join(self.removed_dir, ident)):
            raise Problem("There is no such removed show.")
        folder = os.path.join(self.removed_dir, ident)
        try:
            with open(os.path.join(folder, "removed.json"), encoding="utf-8") as handle:
                said = json.load(handle)
            name, when = said["name"], int(said.get("removed", 0))
        except (OSError, ValueError, KeyError, TypeError):
            raise Problem("That removed show cannot be read.") from None
        if not isinstance(name, str) or name != safe_name(name, ".mvr") or not os.path.exists(os.path.join(folder, name)):
            raise Problem("That removed show has lost its MVR file.")
        return folder, name, when

    def removed_shows(self):
        """The shows taken off the list, newest first."""
        rows = []
        if os.path.isdir(self.removed_dir):
            for ident in os.listdir(self.removed_dir):
                try:
                    folder, name, when = self._removed_folder(ident)
                except Problem:
                    continue
                rows.append({"id": ident, "name": name, "removed": when, "size": os.path.getsize(os.path.join(folder, name))})
        return sorted(rows, key=lambda row: -row["removed"])

    def restore_show(self, ident):
        """Puts a removed show back on the list: under its own name, or "<name> 2" if one has it now."""
        with self._lock:
            folder, name, _ = self._removed_folder(ident)
            stem = self._free_stem(self.shows_dir, name[:-4])
            self._move_show(folder, name[:-4], self.shows_dir, stem)
            history = os.path.join(folder, "history.json")
            if os.path.exists(history):
                os.makedirs(os.path.dirname(self._history_path(stem + ".mvr")), exist_ok=True)
                os.replace(history, self._history_path(stem + ".mvr"))
            shutil.rmtree(folder, ignore_errors=True)
        return {"name": stem + ".mvr", "renamed": stem != name[:-4]}

    def delete_removed_show(self, ident):
        """Deletes a removed show for good."""
        with self._lock:
            folder, name, _ = self._removed_folder(ident)
            shutil.rmtree(folder)
        return {"deleted": name}

    def replace_show_file(self, name):
        """Has the user pick a newer MVR of a show in the system's file window and puts it in the
        show's place, keeping what was done to it (`update_show`)."""
        path = self._show_path(name)
        self._refuse_if_open(name)
        chosen = self.choose_file("show")["path"]
        if not chosen:
            return {"chosen": False}
        if os.path.abspath(chosen) == os.path.abspath(path):
            raise Problem("That is this show's own file. Choose the newer export.")
        newer = self._free_stem(self.shows_dir, f"{name[:-4]} newer") + ".mvr"
        self.add_file(newer, chosen)    # checked to be an MVR on the way in
        try:
            done = self.update_show(name, newer)
        except Problem:
            if os.path.exists(os.path.join(self.shows_dir, newer)):
                os.remove(os.path.join(self.shows_dir, newer))
            raise
        return dict(done, chosen=True)

    def reveal_show(self, name):
        """Shows a show's MVR in Finder or File Explorer."""
        path = self._show_path(name)
        try:
            subprocess.Popen(oslayer.reveal_file_command(path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            raise Problem(f"The folder could not be opened: {error}") from None
        return {"file": path}

    def _fixture_ids(self, path):
        """The ids (UUIDs, upper case) of the fixtures in an MVR, as the core lists them."""
        if not os.path.exists(self.inspector):
            raise Problem("The core library is not built, so the files cannot be compared. See System.", code="no_core")
        try:
            done = subprocess.run([self.inspector, "--patch", path], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"{os.path.basename(path)} could not be read: {error}") from None
        if done.returncode != 0:
            raise Problem(f"{os.path.basename(path)} could not be read.")
        return {parts[1].upper() for parts in (line.split("\t") for line in done.stdout.splitlines()) if parts[0] == "fixture" and len(parts) > 1 and parts[1]}

    # ----------------------------------------------------------------------------- GDTF Share

    def _list(self):
        """GDTF Share's list as (entries, time fetched, fixtures). Read once, until the file changes:
        parsing 13,000 revisions on every keystroke of a search would be felt."""
        path = gdtf_share.list_path(self.fixtures_dir)
        try:
            stamp = (os.path.getmtime(path), os.path.getsize(path))
        except OSError:
            return None, 0, []
        with self._lock:
            if self._list_cache is None or self._list_cache[0] != stamp:
                entries, fetched = gdtf_share.load_list(self.fixtures_dir)
                self._list_cache = (stamp, entries, fetched, gdtf_share.group(entries) if entries else [])
            return self._list_cache[1:]

    def share_state(self):
        entries, fetched, _ = self._list()
        user = self.settings()["share_user"] if self.keychain else ""
        return {"logged_in": self._share is not None, "revisions": len(entries) if entries else 0,
                "list_fetched": fetched, "has_list": entries is not None,
                "can_remember": self.keychain is not None, "remembered": bool(user), "user": user}

    def _forget_login(self):
        if self.keychain:
            self.keychain.forget()
        if self.settings()["share_user"]:
            self.update_settings({"share_user": ""})

    def share_login(self, user, password, remember=False):
        if not isinstance(user, str) or not isinstance(password, str) or not user.strip() or not password:
            raise Problem("Enter your GDTF Share user name and password.", code="login_required", status=401)
        user = user.strip()
        try:
            share = gdtf_share.Share(self.share_url)
            share.login(user, password)
            with self._lock:
                self._share = share
            if self._list()[0] is None:
                self.share_refresh()
        except gdtf_share.ShareError as error:
            if error.status == 401:
                raise Problem(str(error), code="login_failed", status=401) from None
            raise Problem(str(error)) from None
        # Only a login that worked is remembered, and only when asked for.
        state_extra = {}
        if remember and self.keychain and self.keychain.save(password):
            self.update_settings({"share_user": user})
        else:
            self._forget_login()
            if remember:
                state_extra["remember_failed"] = True
        return dict(self.share_state(), **state_extra)

    def share_logout(self):
        with self._lock:
            self._share = None
        self._forget_login()
        return self.share_state()

    def _session(self):
        share = self._share
        if share is not None:
            return share
        # "Stay logged in": log in again with the password kept in the Keychain.
        user = self.settings()["share_user"] if self.keychain else ""
        password = self.keychain.load() if user else None
        if not password:
            if user:
                self._forget_login()    # the user name without its password is no use
            raise Problem("Sign in to GDTF Share first.", code="login_required", status=401)
        try:
            share = gdtf_share.Share(self.share_url)
            share.login(user, password)
        except gdtf_share.ShareError as error:
            if error.status == 401:
                self._forget_login()
                raise Problem("GDTF Share no longer accepts the saved sign-in. Sign in again.", code="login_required", status=401) from None
            raise Problem(str(error)) from None
        with self._lock:
            self._share = share
        return share

    def _share_call(self, call):
        for attempt in (1, 2):
            try:
                return call(self._session())
            except gdtf_share.ShareError as error:
                if error.status != 401:
                    raise Problem(str(error)) from None
                with self._lock:
                    self._share = None    # the session ran out: sessions end after two hours unused
                if attempt == 2 or not (self.keychain and self.settings()["share_user"]):
                    raise Problem("Your GDTF Share session has ended. Sign in again.", code="login_required", status=401) from None

    def share_refresh(self):
        entries, timestamp = self._share_call(lambda share: share.fetch_list())
        gdtf_share.save_list(self.fixtures_dir, entries, timestamp, self.share_url)
        return self.share_state()

    def share_search(self, query="", limit=60):
        entries, _, fixtures = self._list()
        if entries is None:
            raise Problem("Sign in to GDTF Share once to download its fixture list.", code="login_required", status=401)
        terms = str(query).split()
        try:
            limit = max(1, min(int(limit), 500))
        except (TypeError, ValueError):
            limit = 60
        found = [revisions for revisions in fixtures if gdtf_share.matches(revisions[0], terms)]
        # The manufacturers' own uploads first, then by name.
        found.sort(key=lambda revisions: (not gdtf_share.by_manufacturer(revisions[0]),
                                          revisions[0]["manufacturer"].casefold(), revisions[0]["fixture"].casefold()))
        rows = []
        for revisions in found[:limit]:
            best = revisions[0]
            rows.append({"rid": best["rid"], "manufacturer": best["manufacturer"], "fixture": best["fixture"],
                         "revision": best["revision"], "by_manufacturer": gdtf_share.by_manufacturer(best),
                         "rating": best["rating"], "created": best["creationDate"], "size": best["filesize"],
                         "modes": [{"name": mode["name"], "footprint": mode["dmxfootprint"]} for mode in best["modes"]],
                         "more": len(revisions) - 1,
                         "have": os.path.exists(os.path.join(self.fixtures_dir, gdtf_share.file_name(best)))})
        return {"rows": rows, "total": len(found)}

    def share_download(self, rid):
        entries = self._list()[0]
        if entries is None:    # no list yet: nothing can be looked up in it, and fetching it wants the login too
            raise Problem("Sign in to GDTF Share first.", code="login_required", status=401)
        entry = next((entry for entry in entries if entry["rid"] == rid), None)
        if entry is None:
            raise Problem(f"Revision {rid} is not in the fixture list.")
        path = os.path.join(self.fixtures_dir, gdtf_share.file_name(entry))
        if not gdtf_share.already_have(path, entry):
            self._share_call(lambda share: share.download(rid, path))
        return next((row for row in self.fixtures() if row["file"] == os.path.basename(path)), {"file": os.path.basename(path)})

    def fixture_thumbnail(self, file):
        """The picture a fixture type's file carries of the fixture (GDTF's thumbnail: PNG, else SVG)."""
        path = self._library_file(file)
        try:
            with zipfile.ZipFile(path) as archive:
                root = ET.fromstring(archive.read("description.xml"))
                fixture = root.find("FixtureType")
                stem = (fixture.get("Thumbnail") if fixture is not None else "") or "thumbnail"
                names = {name.casefold(): name for name in archive.namelist()}
                for ending, kind in ((".png", "image/png"), (".svg", "image/svg+xml")):
                    found = names.get((stem + ending).casefold())
                    if found:
                        data = archive.read(found)
                        if len(data) <= 4 << 20:
                            picture = PictureBytes(data)
                            picture.content_type = kind
                            return picture
        except (zipfile.BadZipFile, KeyError, OSError, ET.ParseError):
            pass
        raise Problem("This fixture type has no picture.", code="no_picture", status=404)

    def update_fixture(self, file):
        """Fetches the newer revision GDTF Share has of a fixture type of the library, and has it
        replace the older one wherever a show uses that in a placeholder's place. The older file is
        kept, and a show whose modes the newer one does not fit keeps it."""
        self._library_file(file)
        row = next((row for row in self.fixtures() if row["file"] == file), None)
        if not row or not row.get("update"):
            raise Problem(f"GDTF Share's fixture list has no newer revision of {bare_type(file)}. Refresh the list after signing in to look again.")
        new = self.share_download(row["update"]["rid"])["file"]
        replaced, kept = [], []
        for show in self.show_names():
            try:
                types = self._types(self._show_path(show))
            except Problem:
                continue
            for entry in types:
                if entry["standin"] != file:
                    continue
                try:
                    with self.changing(show, "Update Fixture Type"):
                        self.set_stand_in(show, entry["spec"], new)
                    replaced.append({"show": show, "type": entry["name"]})
                except Problem as error:
                    kept.append({"show": show, "type": entry["name"], "why": str(error)})
        return {"file": new, "replaced": replaced, "kept": kept}

    # ---------------------------------------------------------------------------------- Unreal

    def command(self, kind, name, mode="", editor=False, extra=(), render=None):
        """The Unreal command line for a show ("show") or a row of one fixture type ("fixture").
        With `render` ({"recording", "out", "rate", "view"}), the show renders a DMX recording to video."""
        settings = self.settings()
        engine = self.engine_for(kind, name)
        binary = editor_binary(engine)
        if not os.path.exists(binary):
            raise Problem(f"Unreal Engine was not found in {engine}. Set its folder under System.", code="no_engine")
        folder, extension = (self.shows_dir, ".mvr") if kind == "show" else (self.fixtures_dir, ".gdtf")
        if kind not in ("show", "fixture") or not isinstance(name, str) or os.path.basename(name) != name or not name.lower().endswith(extension):
            raise Problem("That is not a show or fixture type in the library.")
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            raise Problem(f"{name} is no longer in the library.")

        if not (self._cue_run and self._cue_run["timeline"] and self._cue_run["player"].is_alive()):
            self._films_keep_to(None)    # nothing left over from another time
        log = os.path.join(self.logs_dir, "visualizer.log")
        command = [binary, self.project]
        if not editor:
            command.append("-game")
        if kind == "show":
            command.append(f"-LvShow={path}")
        else:
            command += [f"-LvShowGdtf={path}", f"-LvShowCount={settings['preview_count']}"]
            if mode:
                command.append(f"-LvShowGdtfMode={mode}")
        if settings["protocol"] == "sacn" or (self.relay_enabled and self.relay_possible(settings)):
            # Openviz receives the console's DMX itself (dmx_relay.py) and passes it to Unreal on
            # this computer as Art-Net: sACN because Unreal cannot be told which network to listen
            # on, and both so that Openviz can show and record what arrives.
            via = "sACN" if settings["protocol"] == "sacn" else "Art-Net"
            command += ["-LvProtocol=artnet", "-LvDmxAddress=127.0.0.1", f"-LvDmxVia={via}@{settings['dmx_address']}"]
        else:
            command += ["-LvProtocol=artnet", f"-LvDmxAddress={settings['dmx_address']}"]
        if settings["psn"] and self.relay_enabled and self.relay_possible(settings):
            command.append(f"-LvPsnPort={self.psn_to_port}")    # what Openviz's receiver passes on of the trackers
        command.append(f"-LvPicturesPort={self.pictures_port}")    # where Openviz passes on media servers' pictures (CITP), if a screen shows one
        command += [f"-LvExposure={settings['exposure']:g}", f"-LvHaze={settings['haze']:g}",
                    f"-LvAmbient={settings['house_lights']:g}", f"-LvBeams={settings['beams']}", f"-LvBeamRes={settings['beam_detail']}", f"-LvBeamShadows={int(settings['beam_shadows'])}", f"-LvAdaptBeams={int(settings['adapt_beams'])}", f"-LvHazeDrift={settings['haze_drift']:g}", f"-LvHazers={int(settings['rig_haze'])}",
                    f"-LvFloor={settings['floor']:g}", f"-LvFloorShade={settings['floor_shade']:g}", f"-LvWet={settings['wet']:g}", f"-LvRain={int(settings['rain'])}", f"-LvFloorBeams={int(settings['floor_beams'])}", f"-LvBloom={settings['bloom']:g}", f"-LvMotionBlur={int(settings['motion_blur'])}",
                    f"-LvMouseLook={settings['mouse_look']}", f"-LvLookSpeed={settings['look_speed']:g}",
                    f"-LvMoveSpeed={settings['move_speed'] * 100:g}", f"-LvInvertY={int(settings['invert_y'])}",
                    f"-LvShadows={int(settings['shadows'])}", f"-LvMegaLights={int(settings['megalights'])}",
                    f"-LvIdleLook={0 if render else int(settings['idle_look'])}", f"-LvPictures={self.pictures_dir}", f"-LvVideos={self.videos_dir}",
                    f"-LvFixtureLibrary={self.fixtures_dir}", f"-LvPicture={self._picture_path}", f"-LvCommands={self._commands_path}",
                    f"-LvSelection={self._selection_path}", f"-LvFilmClock={self._film_clock_path}"]
        if render:
            # What the recording does not drive is dark, as on the night: no fixture shows its idle look.
            command += [f"-LvRender={render['recording']}", f"-LvRenderOut={render['out']}", f"-LvRenderRate={render['rate']}", f"-LvRenderView={render['view']}"]
            if render.get("path"):
                command.append(f"-LvRenderPath={render['path']}")
            if render.get("shows"):
                command.append(f"-LvRenderShows={render['shows']}")
            if render.get("follow"):
                command.append(f"-LvRenderFollow={render['follow']}")
        self._write_picture(settings)    # as the command line has them: what is changed from now on is what counts
        if not editor:
            width, _, height = settings["resolution"].partition("x")
            if settings["window"] == "fullscreen":
                # On macOS only exclusive fullscreen lets the frame rate go above the display's.
                command.append(f"-ExecCmds=r.SetRes {width}x{height}f")
            else:
                command += ["-windowed", f"-ResX={width}", f"-ResY={height}"]
        command += [f"-abslog={log}", "-nosplash", *oslayer.NO_REPORTS]
        command += list(extra)
        return command, log

    def _refuse_without(self, keys, what):
        """Says what this Mac lacks before something that is sure to fail without it, in Openviz's words instead of Unreal's or
        a compiler's. Only what was found not to work is held against it, not what could not be asked."""
        if setup_check.kind_of() != "mac":
            return    # on Windows these checks have not been tried on a PC yet: they inform, and refuse nothing
        item = next((entry for entry in self.setup_state(fresh=True)["items"] if entry["key"] in keys and not entry["ok"] and not entry["unsure"]), None)
        if item:
            working = " It is being downloaded: try again once that has finished." if item["working"] else f" {item['detail']} Setup, under System, takes you through it."
            raise Problem(f"{what}: {item['name']} is still to do.{working}", code="setup")

    def launch(self, kind, name, mode="", editor=False, extra=(), render=None):
        self._refuse_without(("metal",), "Unreal cannot start on this Mac yet")    # said now, not after a build of half an hour
        if self.build_when_stale and not (self._build and self._build.get("running")):
            stale, changed = self.visualizer_stale(self.engine_for(kind, name))
            if stale:
                # Its code has changed since it was built: built first, then started, from a thread of its own.
                self.command(kind, name, mode, editor, extra, render)    # what is wrong with the request is said now, not after the build
                self.build_visualizer(then={"kind": kind, "name": name, "mode": mode, "editor": editor, "extra": list(extra), "render": render},
                                      reason=changed, engine=self.engine_for(kind, name))
                return self.run_state()
        with self._lock:
            if self._run and self._run["process"].poll() is None:
                raise Problem("The visualizer is already running. Stop it first, or close its window.", code="running")
            command, log = self.command(kind, name, mode, editor, extra, render)
            engine = self.engine_for(kind, name)
            self._bring_build(engine)
            self._keep_last_errors(log)    # before its log goes
            if os.path.exists(log):
                os.remove(log)
            try:
                process = oslayer.start(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            except OSError as error:
                raise Problem(f"Unreal could not be started: {error}") from None
            self._run = {"process": process, "kind": kind, "name": name, "editor": bool(editor), "log": log,
                         "engine": setup_check.engine_version(self._setup_system, engine),
                         "started": time.time(), "render": render}
        threading.Thread(target=self._watch_errors, args=(self._run,), daemon=True).start()
        self._selection_written = None
        self._write_selection()    # what is selected now, for the visualizer to mark from its first frame
        if not editor:
            # The movies it saves are made into H.264 as they come, whether this page is looked at or not.
            threading.Thread(target=self._watch_videos, args=(self._run,), daemon=True).start()
        if self.relay_enabled:
            self.ensure_relay()
            # Should Openviz be quit while the visualizer runs, the relay stays for as long as it does.
            self._order(while_pid=process.pid)
        return self.run_state()

    # ------------------------------------------------------------------------------ DMX relay

    @staticmethod
    def relay_possible(settings):
        """Whether the console's DMX can go through Openviz. It cannot when Art-Net is sent to this
        computer's own address (127.0.0.1): Unreal has to listen there itself, on the one port
        Art-Net has, and two cannot share it."""
        return not (settings["protocol"] == "artnet" and settings["dmx_address"] == "127.0.0.1")

    def _relay_config(self):
        settings = self.settings()
        if not self.relay_possible(settings):
            return None
        # sACN has to be asked for universe by universe: every one a show in the library uses,
        # by its fixtures or by a screen lit pixel by pixel, and no fewer than 64 so that a
        # console patched lower is heard too.
        universes = 0
        if settings["protocol"] == "sacn":
            rows = self.shows()
            universes = min(2000, max([64] + [row.get("universes", 0) + 1 for row in rows] + [self._pixel_universes(row["name"]) + 1 for row in rows]
                                      + [when["universe"] + 1 for row in rows for when in (rule["when"] for rule in self._control_file(os.path.join(self.shows_dir, row["name"]))["rules"]) if "universe" in when]))
        return settings["protocol"], settings["dmx_address"], universes, (settings["psn_group"], settings["psn_port"]) if settings["psn"] else None

    def _pixel_universes(self, name):
        """The highest universe a show's screens take pixels from; 0 if none does."""
        last = 0
        for row in self._screen_settings(os.path.join(self.shows_dir, name)):
            for content in row["sections"] or [row]:    # split, a screen's sections show in its place
                if content["source"] == "pixels":
                    try:
                        found = pixel_map(content["value"])
                    except Problem:
                        continue
                    last = max(last, found["universe"] + found["universes"] - 1)
        return last

    def ensure_relay(self):
        """Starts the relay, or starts it again if what it should listen to has changed. True if it runs."""
        if not self.relay_enabled:
            return False
        with self._lock:
            wanted = self._relay_config()
            relay = self._relay
            if relay and relay["process"].poll() is None and relay["config"] == wanted:
                return True
            self._stop_relay()
            if wanted is None:
                self._relay_error = ""
                return False
            os.makedirs(self.logs_dir, exist_ok=True)
            for stale in (self._monitor_path, self._control_path):
                if os.path.exists(stale):
                    os.remove(stale)
            self._control = {}
            self._relay_take = None
            protocol, address, universes, tracking = wanted
            command = [sys.executable, RELAY, "--protocol", protocol, "--interface", address, "--universes", str(max(universes, 1)),
                       "--parent-pid", str(os.getpid()), "--monitor", self._monitor_path, "--control", self._control_path, *self.relay_options]
            if tracking:
                command += ["--psn", f"{tracking[0]}:{tracking[1]}", "--psn-to", str(self.psn_to_port)]
            run = self._run
            if run and run["process"].poll() is None:
                command += ["--while-pid", str(run["process"].pid)]
            try:
                with open(os.path.join(self.logs_dir, "dmx-relay.log"), "w") as log:
                    process = oslayer.start(command, stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL, text=True)
            except OSError as error:
                self._relay_error = f"The part of Openviz that receives DMX could not be started: {error}"
                return False
            # It says READY once it is listening; if it cannot listen it says why and ends.
            ready = process.stdout.readline().strip() == "READY"
            if not ready:
                process.wait(timeout=5)
                process.stdout.close()
                try:
                    with open(os.path.join(self.logs_dir, "dmx-relay.log"), encoding="utf-8", errors="replace") as log:
                        said = log.read().strip().splitlines()
                except OSError:
                    said = []
                reason = said[-1][7:] if said and said[-1].startswith("error: ") else "it ended without saying why"
                self._relay_error = f"Openviz cannot receive DMX: {reason}. Another program may be holding the port, or the address under Listen on is not one of this computer's."
                return False
            self._relay = {"process": process, "config": wanted, "started": time.time()}
            self._relay_error = ""
            self._settle_hold()    # a relay started anew has no orders yet
            return True

    def _stop_relay(self):
        relay, self._relay = self._relay, None
        if relay:
            if relay["process"].poll() is None:
                relay["process"].terminate()
                try:
                    relay["process"].wait(timeout=5)
                except subprocess.TimeoutExpired:
                    relay["process"].kill()
            relay["process"].stdout.close()

    def _order(self, **changes):
        """Tells the relay something through its control file (see dmx_relay.py)."""
        with self._lock:
            before = dict(self._control)
            for key, value in changes.items():
                if value is None:
                    self._control.pop(key, None)
                else:
                    self._control[key] = value
            if self._control == before and os.path.exists(self._control_path):
                return
            os.makedirs(self.logs_dir, exist_ok=True)
            with open(self._control_path + ".part", "w", encoding="utf-8") as handle:
                json.dump(self._control, handle)
            os.replace(self._control_path + ".part", self._control_path)

    def _relay_running(self):
        relay = self._relay
        return bool(relay and relay["process"].poll() is None)

    def relay_state(self):
        """Whether the console's DMX goes through Openviz, and if not, why not."""
        settings = self.settings()
        state = {"enabled": self.relay_enabled, "possible": self.relay_possible(settings), "running": self._relay_running(),
                 "protocol": settings["protocol"], "address": settings["dmx_address"]}
        if self._relay_error:
            state["error"] = self._relay_error
        return state

    def _monitor(self):
        """What the relay last reported, or None if it is not running or has gone quiet."""
        if not self._relay_running():
            return None
        try:
            with open(self._monitor_path, encoding="utf-8") as handle:
                seen = json.load(handle)
        except (OSError, ValueError):
            return None
        return seen if isinstance(seen, dict) and time.time() - seen.get("written", 0) < 5 else None

    def dmx_monitor(self, universe=None, slots=None):
        """What is arriving right now, for the live view; with `universe`, that one's levels too, and
        with `slots` (from 1, at most eight) a trace of those slots' levels over the last 30 seconds."""
        if isinstance(universe, int) and not isinstance(universe, bool) and 0 < universe <= 32767:
            traced = sorted({slot for slot in slots or [] if isinstance(slot, int) and not isinstance(slot, bool) and 1 <= slot <= 512})[:8]
            self._order(watch=universe, trace=traced or None)
        elif universe is None and ("watch" in self._control or "trace" in self._control):
            self._order(watch=None, trace=None)
        return {"relay": self.relay_state(), "monitor": self._monitor(), "record": self.record_state()}

    def close(self, force=False):
        """For when Openviz ends. The relay is left running if the visualizer still is, so that
        its DMX does not stop; it ends by itself when the visualizer does."""
        self._schedule_stop.set()
        self.play_stop()
        self._stop_cues()
        self.output_switch(False)
        station, self._station = self._station, None
        if station:
            station.stop()
        self._logic_stop.set()
        listener, self._midi = self._midi, None
        if listener:
            listener.stop()
        ear, self._logic_ear = self._logic_ear, None
        if ear:
            ear.close()
        panel, self._remote = self._remote, None
        if panel:
            panel.stop()
        listener, self._osc = self._osc, None
        if listener:
            listener.stop()
        feedback, self._osc_out = self._osc_out, None
        if feedback:
            feedback.stop()
        self._citp_stop()
        recorder = self._recorder
        if recorder:
            recorder.stop()
        run = self._run
        if force or not (run and run["process"].poll() is None):
            self._stop_relay()

    def _read_log(self, run):
        """What a run's log has said so far, as the page and the followers of videos and pictures
        need it. The log is read on from where the last reading ended, never again from its start:
        it grows for as long as a show is watched, and it is asked about several times a second."""
        with self._lock:
            log = run.setdefault("_log", {"at": 0, "tail": b"", "lines": collections.deque(maxlen=400), "videos": [], "panoramas": [],
                                           "filming": False, "progress": None, "metering": False, "orthographic": False, "following": "", "lock": threading.Lock()})
        with log["lock"]:
            try:
                with open(run["log"], "rb") as handle:
                    if os.fstat(handle.fileno()).st_size < log["at"]:    # written anew: from its start again
                        log.update(at=0, tail=b"")
                    handle.seek(log["at"])
                    data = log["tail"] + handle.read()
                    log["at"] = handle.tell()
            except OSError:
                return log
            parts = data.split(b"\n")
            log["tail"] = parts.pop()
            for raw in parts:
                line = raw.decode("utf-8", errors="replace")
                if "LvShow: " not in line:
                    continue
                found = re.search(r"LvShow: video: saved (.+\.mov): \d+ frames", line)
                if found:
                    log["videos"].append(found.group(1))
                found = re.search(r"LvShow: panorama: views saved: (.+) \((\d+) wide\)", line)
                if found:
                    log["panoramas"].append((found.group(1), int(found.group(2))))
                found = re.search(r"LogLvShow: (\w+): LvShow: (.*)", line)
                if not found:
                    continue
                text = found.group(2).strip()
                if text.startswith("screenshot requested"):
                    continue
                note = text.startswith("note:") or found.group(1) != "Display"
                text = text[5:].strip() if text.startswith("note:") else text
                log["lines"].append({"text": text, "note": note})
                # Light levels shown over the stage run from "light levels on" to "light levels off", the
                # camera from "camera: orthographic" to "camera: perspective", a live recording from
                # "video: recording" to "video: saved" or "not saved"; a render says how far it has got.
                if text.startswith("light levels on"):
                    log["metering"] = True
                elif text.startswith("light levels off"):
                    log["metering"] = False
                elif text.startswith("camera: orthographic"):
                    log["orthographic"] = True
                elif text.startswith("camera: perspective"):
                    log["orthographic"] = False
                elif text.startswith("camera: follows "):
                    found = re.search(r"\(([^()]+)\)$", text)
                    log["following"] = found.group(1) if found else ""
                if text.startswith("video: recording to "):
                    log["filming"] = True
                elif text.startswith("video: saved ") or text.startswith("video: not "):
                    log["filming"] = False
                found = re.match(r"render: frame (\d+) of (\d+)", text)
                if found:
                    log["progress"] = [int(found.group(1)), int(found.group(2))]
            return log

    def run_state(self):
        run = self._run
        building = self.build_state()
        output = self._output_brief()
        if not run or (building and building["running"]):
            return {"running": False, "output": output, **({"building": building} if building else {})}
        code = run["process"].poll()
        self._follow_videos(run)
        self._follow_panoramas(run)
        log = self._read_log(run)
        lines = list(log["lines"])
        filming, progress, metering, orthographic = log["filming"], log["progress"], log["metering"], log["orthographic"]
        render = run.get("render")
        crash = None
        if code not in (None, 0) and not run.get("stopped"):
            if "_crash" not in run:
                run["_crash"] = self._crash(run)    # read once: the log of a run that has ended says no more
            crash = run["_crash"]
        # A build made since this run began is said too: one that failed had nothing to say so once a show had been open.
        since = {"building": building} if building and building["started"] >= int(run["started"]) else {}
        return {**since, "crash": crash, "output": output, "engine": run.get("engine", ""), "running": code is None, "exit_code": code, "kind": run["kind"], "name": run["name"],
                "editor": run["editor"], "started": int(run["started"]), "lines": lines[-60:],
                "stopped": bool(run.get("stopped")), "views": self.stored_views(run["name"]) if run["kind"] == "show" else [],
                "filming": filming and code is None, "metering": metering and code is None, "orthographic": orthographic and code is None, "following": log["following"] if code is None else "",
                "performers": self.performers(run["name"]) if code is None and run["kind"] == "show" and not run["editor"] and not render else [],
                "rendering": os.path.basename(render["recording"]) if render else "",
                "cues": self._bar_cues(run["name"]) if code is None and run["kind"] == "show" and not run["editor"] and not render else None,
                "progress": progress, "videos": [dict(entry, made=path) for path, entry in self._videos.items() if entry.get("run") == run["started"]],
                "panoramas": [dict(entry) for entry in self._panoramas.values() if entry.get("run") == run["started"]]}

    # ------------------------------------------------------------------------- building Unreal

    SOURCE_ENDINGS = (".cpp", ".h", ".c", ".hpp", ".cs", ".inl")

    # What a build of the project consists of, in its folder. The plugin's Binaries say which engine it is for, so they
    # are moved last: a move that was broken off is seen for what it is, and finished the next time.
    BUILD_PARTS = ("Binaries", "Intermediate", os.path.join("Plugins", "LightingVisualizer", "Intermediate"), os.path.join("Plugins", "LightingVisualizer", "Binaries"))
    BUILDS_KEPT = 2    # besides the one in use; each is more than a gigabyte

    def _builds_dir(self):
        return os.path.join(os.path.dirname(self.project), "Saved", "Builds")    # left alone by every installer and by Git

    def _build_folder(self, engine):
        """Where the visualizer as built for an engine is: the project's own folder, or where it is kept while another
        one is in use; "" if it has not been built for it."""
        project_dir = os.path.dirname(self.project)
        wanted = oslayer.engine_build_id(os.path.join(engine, "Engine"))
        here = oslayer.engine_build_id(os.path.join(project_dir, "Plugins", "LightingVisualizer"))
        if not wanted or not here or wanted == here:
            kept = os.path.join(self._builds_dir(), wanted) if wanted and not here else ""
            return kept if kept and os.path.isdir(kept) else project_dir
        kept = os.path.join(self._builds_dir(), wanted)
        return kept if oslayer.engine_build_id(os.path.join(kept, "Plugins", "LightingVisualizer")) == wanted else ""

    def _visualizer_sources(self):
        """Everything the visualizer is compiled from: {name: path}."""
        project_dir = os.path.dirname(self.project)
        return {**built_from.files("unreal", project_dir, ("Source", os.path.join("Plugins", "LightingVisualizer", "Source")), self.SOURCE_ENDINGS),
                **built_from.files("core", os.path.join(REPO, "core"), ("src", "include", "third_party"), self.SOURCE_ENDINGS)}

    def _visualizer_modules(self, place):
        """What a build of the visualizer made, in `place`: the folder its modules are in, and {file name: path} of them (an empty file is none)."""
        folder = os.path.join(place, "Plugins", "LightingVisualizer", "Binaries")
        out = {}
        for where, _, entries in os.walk(folder):
            for entry in entries:
                if re.fullmatch(r"(?:lib)?UnrealEditor-(\w+?)(?:-\w+-\w+)?\.(?:dylib|dll|so)", entry) and os.path.getsize(os.path.join(where, entry)):
                    out[entry] = os.path.join(where, entry)
        return folder, out

    def _bring_build(self, engine):
        """Unreal loads only what was built for its own version, and a build takes minutes. So the builds for the engines
        there are are kept side by side and changed over, which takes no time: the one in the project's folder is put
        away under its engine's BuildId, and the one for this engine, if there is one, put in its place."""
        project_dir = os.path.dirname(self.project)
        wanted = oslayer.engine_build_id(os.path.join(engine, "Engine"))
        here = oslayer.engine_build_id(os.path.join(project_dir, "Plugins", "LightingVisualizer"))
        coming = os.path.join(self._builds_dir(), wanted) if wanted else ""
        if not wanted or wanted == here or (not here and not os.path.isdir(coming)):
            return
        if oslayer.project_open(self.project):
            raise Problem("Unreal has Openviz's project open in another version: close it and try again.", code="project_open")

        def move(source, target):
            for part in self.BUILD_PARTS:
                if os.path.isdir(os.path.join(source, part)):
                    shutil.rmtree(os.path.join(target, part), ignore_errors=True)
                    os.makedirs(os.path.dirname(os.path.join(target, part)), exist_ok=True)
                    os.rename(os.path.join(source, part), os.path.join(target, part))
        try:
            if here:
                move(project_dir, os.path.join(self._builds_dir(), here))
                os.utime(os.path.join(self._builds_dir(), here))
            if os.path.isdir(coming):
                move(coming, project_dir)
                shutil.rmtree(coming, ignore_errors=True)
            kept = sorted((os.path.join(self._builds_dir(), entry) for entry in os.listdir(self._builds_dir())), key=os.path.getmtime, reverse=True)
            for old in kept[self.BUILDS_KEPT:]:
                shutil.rmtree(old, ignore_errors=True)
        except OSError as error:
            raise Problem(f"The visualizer's build could not be changed over to this Unreal Engine: {error}") from None

    def visualizer_stale(self, engine=None):
        """Whether the visualizer's code is another than its build for an engine was made from (the default one unless given),
        (stale, the file that changed last, or why). By what the files hold, where the build was Openviz's own (built_from.py);
        else by their dates, module by module, as Unreal's build decides: each module's sources against its own
        built file (a module that did not change keeps its old file, so comparing everything with one
        module's file said "stale" for ever after a build: found 2026-10-27), and the core's sources
        against VizCore, which compiles them in."""
        project_dir = os.path.dirname(self.project)
        plugin = os.path.join(project_dir, "Plugins", "LightingVisualizer")
        engine = engine or self.settings()["engine"]
        place = self._build_folder(engine)
        if not place:
            version = setup_check.engine_version(self._setup_system, engine)
            return True, f"It has not been built for Unreal Engine {version} yet." if version else "It was built with another version of Unreal Engine."
        folder, made = self._visualizer_modules(place)
        built = {}    # module -> when its built file was written (the oldest, where there are several)
        for entry, path in made.items():
            module, when = re.fullmatch(r"(?:lib)?UnrealEditor-(\w+?)(?:-\w+-\w+)?\.\w+", entry).group(1), os.path.getmtime(path)
            built[module] = min(built.get(module, when), when)
        if "LvShow" not in built:
            return True, "it has not been built"
        sources = self._visualizer_sources()
        names = built_from.changed(folder, sources, made)
        if names is not None:
            return (True, max(names, key=lambda name: os.path.getmtime(sources[name]) if name in sources else 0.0)) if names else (False, "")

        def newest(paths):
            best, best_at = None, 0.0
            for root in paths:
                for folder, _, entries in os.walk(root):
                    for entry in entries:
                        if entry.endswith(self.SOURCE_ENDINGS):
                            path = os.path.join(folder, entry)
                            when = os.path.getmtime(path)
                            if when > best_at:
                                best, best_at = path, when
            return best, best_at

        changed = []    # (when, file) of every module whose sources are newer than its build
        source_root = os.path.join(plugin, "Source")
        for module in sorted(os.listdir(source_root)) if os.path.isdir(source_root) else []:
            if not os.path.isdir(os.path.join(source_root, module)):
                continue
            path, when = newest([os.path.join(source_root, module)])
            if path and (module not in built or when > built[module] + 1.0):
                changed.append((when, path))
        path, when = newest([os.path.join(REPO, "core", "src"), os.path.join(REPO, "core", "include")])
        if path and when > built.get("VizCore", built["LvShow"]) + 1.0:
            changed.append((when, path))
        if not changed:
            return False, ""
        path = max(changed)[1]
        return True, os.path.relpath(path, REPO) if path.startswith(REPO) else os.path.basename(path)

    def build_visualizer(self, then=None, reason="", engine=None):
        """Builds the Unreal project in the background (the engine's own Build script), into
        library/logs/build.log, and when it succeeds starts what `then` says (launch's arguments).
        Refused while any Unreal has the project open."""
        with self._lock:
            if self._build and self._build.get("running"):
                return self.build_state()
        self._refuse_without(("tools", "xcode", "selected", "first_launch"), "The visualizer cannot be built on this Mac yet")
        with self._lock:
            if self._build and self._build.get("running"):
                return self.build_state()
            if self._run and self._run["process"].poll() is None:
                raise Problem("Close the visualizer first: its files are in use while it runs.", code="running")
            if oslayer.project_open(self.project):
                raise Problem("Unreal has Openviz's project open (a visualizer or the editor started earlier): close it and try again. "
                              "The visualizer's code has changed since it was built, so it is rebuilt before it starts.", code="project_open")
            engine = engine or self.settings()["engine"]
            other = self._other_engine(engine)
            if other:    # a build takes up to half an hour: said before, not after
                raise Problem(f"{engine} is Unreal Engine {other}, and Openviz works with {oslayer.ENGINES}. Setup, under System, says how to install one; several can be installed at once.", code="no_engine")
            if engine in oslayer.engines_arriving(self._setup_system.read).values():
                raise Problem("The Epic Games Launcher is still installing Unreal Engine: try again once it has finished.", code="no_engine")
            command = oslayer.build_arguments(engine, self.project)
            if not os.path.exists(command[0]):
                raise Problem(f"The engine's build script is not at {command[0]}. Set the engine's folder under System.", code="no_engine")
            self._bring_build(engine)    # what there is for this engine is built on, and the other one's kept
            sources = self._visualizer_sources()
            made_from = built_from.marks(sources)    # as they are when the build begins
            built_from.freshen(*(lambda folder, made: (folder, sources, made))(*self._visualizer_modules(os.path.dirname(self.project))))
            os.makedirs(self.logs_dir, exist_ok=True)
            log = os.path.join(self.logs_dir, "build.log")
            self._build = {"running": True, "ok": None, "error": "", "started": int(time.time()), "reason": reason, "log": log,
                           "engine": setup_check.engine_version(self._setup_system, engine),
                           "then": (then or {}).get("name", "")}
            build = self._build
        threading.Thread(target=self._run_build, args=(build, command, then, made_from), daemon=True).start()
        return self.build_state()

    def _run_build(self, build, command, then, made_from):
        try:
            with open(build["log"], "w") as out:
                code = oslayer.start(command, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL).wait(timeout=3600)
        except (OSError, subprocess.TimeoutExpired) as error:
            code, build["error"] = -1, f"The build could not be run: {error}"
        try:
            with open(build["log"], encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            text = ""
        ok = code == 0 and "Result: Succeeded" in text
        if not ok and not build["error"]:
            first = next((line.strip() for line in text.splitlines() if re.search(r"\berror\b", line, re.IGNORECASE)), "")
            build["error"] = f"The build failed{': ' + first[:300] if first else ''}. The whole of it is in library/logs/build.log."
        if ok:
            folder, made = self._visualizer_modules(os.path.dirname(self.project))
            if made:
                built_from.write(folder, made_from, made)
        build.update(running=False, ok=ok, finished=int(time.time()))
        if ok and then:
            try:
                self.launch(then["kind"], then["name"], then.get("mode", ""), then.get("editor", False), tuple(then.get("extra", ())), then.get("render"))
            except Problem as problem:
                build["error"] = f"Built, but it could not be started: {problem}"

    # ---------------------------------------------------------------------------------- setup

    def setup_state(self, fresh=False, again=False):
        """The System page's setup list (setup_check.py): what this computer has of what Openviz
        needs, in the order it is to be done, each with what can be done about it from here, and
        which of those are under way. Looked at again at most every few seconds; `again` also has
        the compilers try themselves anew, which takes a second or two."""
        if again:
            setup_check.forget(self._setup_system)
        self._setup_finished()
        with self._lock:
            cached = self._setup_cache
        if fresh or not cached or time.time() - cached[0] > 4.0:
            kind = setup_check.kind_of()
            listed = setup_check.items(self._setup_system, kind, REPO, self.settings()["engine"], self._setup_facts(kind))
            with self._lock:
                self._setup_cache = cached = (time.time(), listed)
        working = set(self._setup_jobs)
        if self._build and self._build.get("running"):
            working.add("visualizer")
        items = [dict(item, working=item["key"] in working) for item in cached[1]]
        for item in items:
            if item["key"] in self._setup_failed and not item["ok"] and not item["working"]:
                item["detail"] = self.SETUP_FAILED[item["key"]]
        return {"kind": setup_check.kind_of(), "items": items, **setup_check.summary(items)}

    def _setup_facts(self, kind):
        built = self._visualizer_built()
        why = core_build.trouble(self.inspector, REPO, self._setup_system.run)
        core = "" if why else self.inspector
        last = self._build or {}
        build_error = last.get("error", "") if not last.get("running") and last.get("ok") is False else ""
        return {"core": core, "core_why": why, "core_error": "" if core else self._core_error, "repo": REPO, "built": built, "build_error": build_error,
                "stale": list(self.visualizer_stale()) if built else [False, ""],
                "git": os.path.isdir(os.path.join(REPO, ".git")), "epic_launcher": setup_check.epic_launcher(kind, self._setup_system),
                "engines": sorted(oslayer.installed_engines(self._setup_system.read)), "arriving": sorted(oslayer.engines_arriving(self._setup_system.read)),
                "visual_studio": oslayer.visual_studio() if kind == "windows" else ""}

    def _setup_finished(self):
        """Lets go of steps whose installers, downloads or builds have ended, so that they are looked at again."""
        with self._lock:
            for key, job in list(self._setup_jobs.items()):
                alive = job.is_alive() if isinstance(job, threading.Thread) else job.poll() is None
                if not alive:
                    del self._setup_jobs[key]
                    self._setup_cache = None
                    if key in self.SETUP_FAILED and job.poll():
                        self._setup_failed.add(key)

    SETUP_FAILED = {
        "metal": "The download from Apple did not finish. Check the network connection and try again. If it fails again, open Terminal and enter: xcodebuild -downloadComponent MetalToolchain. It says there what is wrong.",
        "materials": "They could not be fetched. Check the network connection and try again, or enter in Terminal, in Openviz's folder: git lfs pull. It says there what is wrong."}

    SETUP_REFUSED = {
        "tools": "Apple's installer did not open, most often because macOS takes the tools to be there already. Look in System Settings, General, Software Update; if Xcode is on this Mac, open it once and agree to its licence.",
        "xcode": "The App Store did not open. Open it from the Applications folder and search for Xcode, or download Xcode from developer.apple.com/download.",
        "first_launch": "Xcode did not open. Open it from the Applications folder and agree to its licence.",
        "engine": "The Epic Games Launcher did not open. Open it yourself and install Unreal Engine " + oslayer.ENGINES + " in it; if it is not on this Mac, it is on store.epicgames.com/download.",
        "git_lfs": "That page did not open: git-lfs.com."}

    def setup_act(self, key):
        """Does what a step of the setup list offers: starts an installer, opens a page or an app,
        asks for an administrator's password in the system's own window, or builds."""
        state = self.setup_state(fresh=True)
        item = next((entry for entry in state["items"] if entry["key"] == key), None)
        if item is None:
            raise Problem("There is no such step in the setup.")
        if item["ok"] or item["working"] or not item["action"]:
            return state
        kind = state["kind"]
        if key == "core":
            job = threading.Thread(target=self._build_core, daemon=True)
            job.start()
        elif key == "visualizer":
            try:
                self.build_visualizer(reason="asked")
            except Problem as refused:
                self._build = {"running": False, "ok": False, "error": str(refused), "started": int(time.time()), "reason": "", "log": "", "then": ""}
                raise
            job = None
        else:
            command = setup_check.command_for(kind, key, self.settings()["engine"], self._setup_facts(kind), self._setup_system)
            if not command:
                raise Problem("This step cannot be started from Openviz.")
            try:
                job = self._setup_system.start(command)
            except OSError as error:
                raise Problem(f"It could not be started: {error}") from None
            # What only opens something is over at once, and may have opened nothing: that is said, rather than leaving
            # whoever clicked waiting for a window (a second Mac, 2026-12-31).
            trouble = self.SETUP_REFUSED.get(key) if kind == "mac" else None
            for _ in range(20 if trouble else 0):
                if job.poll() is not None:
                    break
                time.sleep(0.05)
            if trouble and job.poll():
                raise Problem(trouble)
        with self._lock:
            if job is not None:
                self._setup_jobs[key] = job
            self._setup_failed.discard(key)
            self._setup_cache = None
        return self.setup_state()

    def _build_core(self):
        """Builds the core's inspector (core_build.py: CMake, or on a Mac without it Apple's compiler), into library/logs/core-build.log."""
        try:
            with open(os.path.join(self.logs_dir, "core-build.log"), "wb") as log:
                core_build.build(REPO, log=log)
            self._core_error = ""
        except (core_build.BuildFailed, OSError) as error:
            self._core_error = f"The core did not build: {error} The whole of it is in library/logs/core-build.log."

    # -------------------------------------------------------------------------------- updates

    def update_state(self, fresh=False):
        """Whether GitHub has a newer Openviz (updater.py), looked at no more than every half hour
        unless asked, and never unless "Check for updates" is on or the page asks; and how far an
        update being installed has come."""
        current = openviz_version().replace(" ", "-")
        with self._lock:
            update = self._update
            due = fresh or (self.settings()["update_check"] and time.time() - update["checked"] > 1800)
        if due and update["state"] != "installing":
            try:
                found = updater.offer(current, self._fetch_releases())
                message = update["message"] if update["state"] in ("installed", "failed") else ""
            except (OSError, ValueError) as error:
                found, message = update["offer"], f"GitHub could not be reached ({error})."
            with self._lock:
                update.update(checked=time.time(), offer=found, message=message)
        offer = update["offer"] or {"current": current, "latest": "", "available": False, "page": "", "notes": ""}
        why_not = updater.why_not_here(self.app_path, REPO) if oslayer.MAC else "On Windows an update is installed with the release's own installer for now."
        return {"current": current, "latest": offer["latest"], "available": offer["available"], "page": offer["page"], "notes": offer["notes"][:4000],
                "can_install": offer["available"] and not why_not, "why_not": why_not, "state": update["state"], "message": update["message"],
                "checked": int(update["checked"]), "check": self.settings()["update_check"]}

    def update_install(self):
        """Downloads, checks and installs the newer release in the background (updater.install_mac)."""
        state = self.update_state()
        if not state["available"]:
            raise Problem("There is no newer Openviz to install.")
        if state["why_not"]:
            raise Problem(state["why_not"])
        with self._lock:
            if self._update["state"] == "installing":
                return self.update_state()
            if self._run and self._run["process"].poll() is None or oslayer.project_open(self.project):
                raise Problem("Close the visualizer first: an update replaces what it runs from.", code="running")
            self._update.update(state="installing", message="Downloading and checking the update…")
            release = self._update["offer"]["release"]
        threading.Thread(target=self._install_update, args=(release,), daemon=True).start()
        return self.update_state()

    def _install_update(self, release):
        work = updater.work_folder()
        try:
            updater.install_mac(release, self.app_path, work, updater.run_program, updater.download_file)
            state, message = "installed", f"Openviz {release['version'].replace('-', ' ')} is installed. Restart Openviz to finish."
        except updater.UpdateRefused as refused:
            state, message = "failed", str(refused)
        except OSError as error:
            state, message = "failed", f"The update could not be installed: {error}"
        finally:
            shutil.rmtree(work, ignore_errors=True)
        with self._lock:
            self._update.update(state=state, message=message)

    def update_restart(self):
        """Opens the updated app once this one has quit, and quits it."""
        if self._update["state"] != "installed" or not self.app_path or not self.app_pid:
            raise Problem("There is no installed update waiting for a restart.")
        updater.reopen_after(self.app_pid, self.app_path)
        threading.Timer(0.3, lambda: os.kill(self.app_pid, signal.SIGTERM)).start()
        return {"restarting": True}

    def build_state(self):
        """The build in progress or last made: whether it runs, how it ended, and its last step."""
        build = self._build
        if not build:
            return None
        step = ""
        try:
            with open(build["log"], encoding="utf-8", errors="replace") as handle:
                steps = [line.strip() for line in handle if re.match(r"\s*\[\d+/\d+\]", line)]
            step = steps[-1] if steps else ""
        except OSError:
            pass
        return {key: build.get(key) for key in ("running", "ok", "error", "started", "finished", "reason", "then", "engine")} | {"step": step}

    # ----------------------------------------------------------------------------------- crashes

    # Unreal's words for a crash in its log, and the lines of the call stack that follow them.
    CRASH_WORDS = ("Critical error", "Fatal error", "Assertion failed", "Unhandled Exception", "appError called", "Ensure condition failed")

    def _crash(self, run):
        """What the log of a visualizer that ended badly says went wrong: the first line saying so,
        and the call stack's first lines in Openviz's own code, if any. None if it says nothing."""
        message = ""
        stack = []
        try:
            with open(run["log"], encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    text = re.sub(r"^\[[^\]]*\]\[[^\]]*\]", "", line.rstrip()).strip()
                    if "[Callstack]" in text:
                        frame = text.split("[Callstack]", 1)[1].strip()
                        frame = re.sub(r"^0x[0-9a-fA-F]+\s+", "", frame)
                        if any(module in frame for module in ("LvShow", "LvFixtures", "LvBenchmark", "VizCore", "LvShowEditor")):
                            stack.append(frame)
                    elif any(word in text for word in self.CRASH_WORDS) or (message.startswith("===") and ": Error: " in text):
                        said = re.sub(r"^\w+: (Error|Fatal|Warning): ", "", text)
                        # "=== Critical error: ===" is only the banner: the line after it says what happened.
                        if not message or (message.startswith("===") and said and not said.startswith("===")):
                            message = said
        except OSError:
            return None
        if not message and not stack:
            return None
        return {"message": message[:400], "where": stack[:4]}

    SYSTEM_REPORT_WAIT = 10.0    # seconds macOS is given to write its own report of a crash

    def _watch_errors(self, run):
        """Waits for a run to end and keeps what went wrong in it, if anything did."""
        run["process"].wait()
        try:
            ident = self._keep_errors(run)
            until = time.time() + (self.SYSTEM_REPORT_WAIT if ident and run["process"].poll() and not run.get("stopped") else 0)
            while time.time() < until:
                time.sleep(0.5)
                files = [(path, name) for path, name in self._crash_files(run["started"] - 5)]
                if files:
                    error_reports.add(self.reports_dir, ident, files)
                    break
        except OSError:
            pass    # the library has gone, or its disk is full: nothing can be kept

    def _keep_errors(self, run):
        """Keeps the report of a run that has ended, once. Returns its id, or "" where nothing went wrong."""
        with self._lock:
            if "kept" in run:
                return run["kept"]
            run["kept"] = ""
            code = run["process"].poll()
            errors = error_reports.errors_in(run["log"])
            if code not in (None, 0) and not run.get("stopped") and not any(entry["kind"] == "crash" for entry in errors):
                crash = self._crash(run) or {"message": "", "where": []}
                errors.append({"kind": "crash", "message": crash["message"] or f"Unreal closed unexpectedly (exit code {code}).", "where": crash["where"], "count": 1})
            if errors:
                about = {"when": run["started"], "show": run["name"], "kind": run["kind"], "editor": run["editor"], "exit_code": code, "errors": errors}
                run["kept"] = error_reports.keep(self.reports_dir, self._about_report(about, run["log"]), run["log"])
            return run["kept"]

    def _about_report(self, about, log):
        return dict(about, openviz=openviz_version(), engine=self._run.get("engine", "") if self._run else "", system=sys.platform,
                    log_at=os.path.getmtime(log) if os.path.exists(log) else 0)

    def _keep_last_errors(self, log):
        """Keeps what went wrong in the run whose log is about to be written over, if that has not been done: a run that
        has only just ended, or one that went on after Openviz was quit."""
        try:
            if self._run:
                if self._run["process"].poll() is not None:
                    self._keep_errors(self._run)
            elif os.path.exists(log):
                errors, at = error_reports.errors_in(log), os.path.getmtime(log)
                if errors and not any(row["log_at"] == at for row in error_reports.listed(self.reports_dir)):
                    with open(log, encoding="utf-8", errors="replace") as handle:
                        opened = re.search(r"LvShow: opened (.+?): \d+ fixtures", handle.read())
                    error_reports.keep(self.reports_dir, self._about_report({"when": at, "show": opened.group(1) if opened else "", "editor": False, "errors": errors}, log), log)
        except OSError:
            pass

    def error_reports(self):
        """What the System page lists under Error Reports."""
        return {"reports": error_reports.listed(self.reports_dir)}

    def reveal_report(self, ident):
        place = error_reports.place_of(self.reports_dir, ident)
        if not place:
            raise Problem("That report is no longer there.")
        command = oslayer.reveal_file_command(os.path.join(place, "about.json"))
        try:
            subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            raise Problem(f"The folder could not be opened: {error}") from None
        return {"folder": place}

    def delete_reports(self, idents):
        """Deletes reports for good: those named, or every one for "all"."""
        if idents == "all":
            idents = [row["id"] for row in error_reports.listed(self.reports_dir)]
        if not isinstance(idents, list):
            raise Problem("Say which reports to delete.")
        for ident in idents:
            error_reports.remove(self.reports_dir, ident)
        return self.error_reports()

    def _crash_files(self, started):
        """What Unreal and macOS wrote of a crash since `started`, as (path, name to keep it under)."""
        found = []
        crashes = os.path.join(os.path.dirname(self.project), "Saved", "Crashes")
        for folder in (os.path.join(crashes, entry) for entry in (os.listdir(crashes) if os.path.isdir(crashes) else [])):
            if os.path.isdir(folder) and os.path.getmtime(folder) >= started:
                for entry in os.listdir(folder):
                    path = os.path.join(folder, entry)
                    if os.path.isfile(path) and os.path.getsize(path) < 200 << 20:
                        found.append((path, f"Crashes/{os.path.basename(folder)}/{entry}"))
        reports = os.path.expanduser("~/Library/Logs/DiagnosticReports")
        for entry in (os.listdir(reports) if os.path.isdir(reports) else []):
            path = os.path.join(reports, entry)
            if entry.startswith("UnrealEditor") and os.path.isfile(path) and os.path.getmtime(path) >= started:
                found.append((path, f"macOS/{entry}"))
        return found

    def crash_report(self):
        """Saves what there is to know about the visualizer's last run, for sending to whoever looks
        into it: its log, and the crash files Unreal and macOS wrote during it. Nothing else of the
        library goes in. Returns the file's name among the exports."""
        run = self._run
        if not run:
            raise Problem("The visualizer has not run since Openviz was opened.")
        started = run["started"] - 5
        found = []
        if os.path.isfile(run["log"]):
            found.append((run["log"], "visualizer.log"))
        found += self._crash_files(started)
        if not found:
            raise Problem("No crash report can be made: the visualizer left no log.")
        os.makedirs(self.exports_dir, exist_ok=True)
        out = os.path.join(self.exports_dir, f"Openviz report {time.strftime('%Y-%m-%d %H%M%S')}.zip")
        crash = self._crash(run)
        about = {"show": run["name"], "kind": run["kind"], "editor": run["editor"], "started": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(run["started"])),
                 "exit_code": run["process"].poll(), "crash": crash, "system": sys.platform, "files": [name for _, name in found]}
        with zipfile.ZipFile(out + ".part", "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("about.json", json.dumps(about, indent=1))
            for path, name in found:
                archive.write(path, name)
        os.replace(out + ".part", out)
        return {"file": os.path.basename(out), "folder": self.exports_dir, "files": len(found)}

    # ----------------------------------------------------------------------------------- videos

    RENDER_RATES = (24, 25, 30, 50, 60)

    @staticmethod
    def camera_path(text, start_view=0):
        """A render's camera path as written in Openviz, "1 1@4 3@8" (view 1, held until four seconds,
        then easing to view 3 by eight), as [(view, seconds), ...]. A view without a time comes first,
        at 0; times only go forward. Empty text: the camera stays at `start_view`."""
        keys = []
        for token in re.split(r"[\s,]+", str(text or "").strip()):
            if not token:
                continue
            found = re.fullmatch(r"(\d)(?:@(\d+(?:[.,]\d+)?)s?)?", token)
            if not found or (found.group(2) is None and keys):
                raise Problem(f"Camera moves are views with times, such as \"1 3@8 5@15\". \"{token}\" is not valid.")
            seconds = float(found.group(2).replace(",", ".")) if found.group(2) else 0.0
            if keys and seconds < keys[-1][1]:
                raise Problem("Times in camera moves must increase.")
            if seconds > 4 * 3600:
                raise Problem("Recordings can be at most four hours long.")
            keys.append((int(found.group(1)), seconds))
        if not keys or keys[0][1] > 0:
            keys.insert(0, (start_view, 0.0))
        return keys

    SOUND_ENDINGS = (".wav", ".mp3", ".m4a", ".aac", ".aif", ".aiff", ".flac", ".caf")

    def render(self, name, recording, rate=30, view=0, path="", sound="", sound_start=0.0, shows=(), follow=""):
        """Renders a DMX recording to video on a show: the visualizer opens it, plays the recording
        frame by frame at a steady clock, however long each frame takes to draw, writes every frame
        into a movie, and closes at the end. The movie is the window's size (Picture, Resolution).
        The camera stays at `view`, or follows `path` (camera_path) from one stored view to the next.
        With `sound` (a sound file's full path), the video carries it, from `sound_start` seconds
        into it at the recording's start: the song the recording was made to. `shows` is what screens
        show from when on, as a timeline has it (_screen_marks). `follow`: a performer the camera follows
        (FOLLOWS), or a list of [seconds, whom or "off"]."""
        self._show_path(name)
        if not isinstance(recording, str) or os.path.basename(recording) != recording or not recording.endswith(".dmxrec"):
            raise Problem("That recording does not exist.")
        take = os.path.join(self.recordings_dir, recording)
        if not os.path.isfile(take):
            raise Problem(f"{recording} is no longer among the recordings.")
        if isinstance(rate, bool) or rate not in self.RENDER_RATES:
            raise Problem("The frame rate must be 24, 25, 30, 50 or 60 fps.")
        if isinstance(view, bool) or not isinstance(view, int) or not 0 <= view <= 9:
            raise Problem("Views are numbered 0 (start) to 9.")
        keys = self.camera_path(path, view)
        stored = set(self.stored_views(name))
        missing = sorted({key for key, _ in keys if key and key not in stored})
        if missing:
            raise Problem(f"{name[:-4]} has no view {' or '.join(str(key) for key in missing)} stored. Store views while watching (hold a number key), then render.")
        if sound:
            if not isinstance(sound, str) or not os.path.isabs(sound) or not sound.lower().endswith(self.SOUND_ENDINGS):
                raise Problem("Choose a sound file (WAV, MP3, AAC, AIFF or FLAC).")
            if not os.path.isfile(sound):
                raise Problem(f"{os.path.basename(sound)} is no longer there.")
            if isinstance(sound_start, bool) or not isinstance(sound_start, (int, float)) or sound_start != sound_start or not -3600 <= sound_start <= 3600:
                raise Problem("Where the sound starts is a number of seconds, within an hour.")
        os.makedirs(self.videos_dir, exist_ok=True)
        stamp = time.strftime('%Y-%m-%d %H%M%S')
        out = os.path.join(self.videos_dir, f"{name[:-4]} - {recording[:-7]} {stamp}.mov")
        settings = {"recording": take, "out": out, "rate": rate, "view": keys[0][0], "path": ",".join(f"{key}@{seconds:g}" for key, seconds in keys)}
        follows = [[0.0, follow]] if isinstance(follow, str) and follow else list(follow or [])
        if any(whom != "off" and not (isinstance(whom, str) and FOLLOWS.fullmatch(whom)) for _, whom in follows):
            raise Problem("Choose whom the camera follows, and how close.")
        if follows:
            settings["follow"] = ",".join(f"{whom}@{at:.3f}" for at, whom in follows)
        if shows:
            settings["shows"] = os.path.join(self.logs_dir, "render-shows.json")
            with open(settings["shows"], "w", encoding="utf-8") as handle:
                json.dump({"shows": list(shows)}, handle)
        if sound:
            settings.update(sound=self._sound_for_video(sound, os.path.join(self.videos_dir, f".sound {stamp}.wav")), sound_start=float(sound_start))
        return self.launch("show", name, render=settings)

    @staticmethod
    def _sound_for_video(source, target):
        """The sound as a WAV of 16-bit samples, which is what goes into a movie: made by the system's
        converter, or the file itself where it is a WAV and there is none."""
        command = oslayer.sound_converter(source, target)
        if command is None:
            if source.lower().endswith(".wav"):
                return source
            raise Problem("Only WAV files can be used here: Openviz converts other sound files with FFmpeg, which is not installed (winget install ffmpeg).")
        try:
            done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=600)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The sound could not be read: {error}") from None
        if done.returncode != 0 or not os.path.isfile(target):
            raise Problem(f"The sound could not be read: {(done.stderr or done.stdout).strip()[-300:] or 'the converter gave no reason'}")
        return target

    def show_names(self):
        """The shows in the library, by name, for choosing one to render on."""
        try:
            return sorted((entry for entry in os.listdir(self.shows_dir) if entry.lower().endswith(".mvr")), key=str.casefold)
        except OSError:
            return []

    def _watch_videos(self, run):
        while run["process"].poll() is None:
            time.sleep(1.0)
            self._follow_videos(run)
            self._follow_panoramas(run)
        self._follow_videos(run)
        self._follow_panoramas(run)
        render = run.get("render")
        if render and os.path.exists(render["out"] + ".part"):
            os.remove(render["out"] + ".part")    # a render that ended before its movie was whole leaves no half a movie

    def _follow_videos(self, run):
        """Finds the movies the visualizer has said it saved, and has each made into H.264 once."""
        for path in list(self._read_log(run)["videos"]):
            with self._lock:
                if path in self._videos:
                    continue
                self._videos[path] = {"state": "converting", "file": os.path.basename(path), "error": "", "run": run["started"]}
            threading.Thread(target=self._convert_video, args=(path, run.get("render")), daemon=True).start()

    def _follow_panoramas(self, run):
        """Finds the six views the visualizer has said it took for a 360-degree picture, and has each set stitched once."""
        for prefix, width in list(self._read_log(run)["panoramas"]):
            with self._lock:
                if prefix in self._panoramas:
                    continue
                self._panoramas[prefix] = {"state": "stitching", "file": "", "error": "", "run": run["started"]}
            threading.Thread(target=self._stitch_panorama, args=(prefix, width), daemon=True).start()

    def _stitch_panorama(self, prefix, width):
        """The six views made into one 360-degree picture by the core; where the system can, a JPEG
        that says what it is, so that photo sites and players show it as one to look round in."""
        entry = self._panoramas[prefix]
        base = prefix.rstrip()
        base = base[:-len(" view")] if base.endswith(" view") else base
        png = base + ".png"
        try:
            done = subprocess.run([self.inspector, "--panorama", prefix, png, str(width)], capture_output=True, text=True, errors="replace", timeout=600)
            stitched = done.returncode == 0 and os.path.isfile(png)
        except (OSError, subprocess.TimeoutExpired):
            stitched = False
        if not stitched:
            entry.update(state="done", error="The six views could not be made into one picture; they are kept in the pictures folder.")
            return
        for face in range(6):
            with contextlib.suppress(OSError):
                os.remove(f"{prefix}{face}.png")
        made = png
        command = oslayer.jpeg_converter(png, base + ".jpg")
        if command:
            try:
                converted = subprocess.run(command, capture_output=True, timeout=600).returncode == 0 and os.path.isfile(base + ".jpg")
            except (OSError, subprocess.TimeoutExpired):
                converted = False
            if converted:
                with open(base + ".jpg", "rb") as handle:
                    marked = panorama_jpeg(handle.read(), width, width // 2)
                with open(base + ".jpg", "wb") as handle:
                    handle.write(marked)
                os.remove(png)
                made = base + ".jpg"
        entry.update(state="done", file=os.path.basename(made))

    def _convert_video(self, path, render=None):
        entry = self._videos[path]
        target = path[:-4] + ".mp4"
        if render and render.get("sound") and render.get("out") == path and os.path.isfile(path):
            # The render's sound, put in beside the pictures by the core, before the movie is made smaller.
            entry["state"] = "adding sound"
            loud = path[:-4] + " sound.mov"
            try:
                done = subprocess.run([self.inspector, "--movie-sound", path, render["sound"], f"{render.get('sound_start', 0.0):g}", loud],
                                      capture_output=True, text=True, errors="replace", timeout=6 * 3600)
                added = done.returncode == 0 and os.path.isfile(loud)
            except (OSError, subprocess.TimeoutExpired):
                added = False
            if added:
                os.replace(loud, path)
            else:
                entry["error"] = "The sound could not be added, so the video is silent."
                if os.path.exists(loud):
                    os.remove(loud)
            if os.path.basename(render["sound"]).startswith(".sound "):
                os.remove(render["sound"])    # the converted copy made for this render
            entry["state"] = "converting"
        command = oslayer.video_converter(path, target) if os.path.isfile(path) else None
        if not command:    # kept as it was made
            entry.update(state="done", error="" if oslayer.MAC or not os.path.isfile(path) else
                         "Openviz makes MP4s with FFmpeg here, and FFmpeg is not installed (winget install ffmpeg), so the movie is kept "
                         "as it was made: JPEG pictures in a QuickTime file, which VLC plays.")
            return
        try:
            done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=6 * 3600)
            made = done.returncode == 0 and os.path.isfile(target) and os.path.getsize(target) > 0
        except (OSError, subprocess.TimeoutExpired):
            made = False
        if made:
            os.remove(path)
            entry.update(state="done", file=os.path.basename(target))
        else:
            if os.path.exists(target):
                os.remove(target)
            entry.update(state="done", error=(entry.get("error", "") + " " if entry.get("error") else "") +
                         "It could not be made smaller, so it is kept as it was made (JPEG pictures, which take more room).")

    def videos(self):
        """The videos made, newest first, and those being made into H.264 now."""
        rows = []
        try:
            names = os.listdir(self.videos_dir)
        except OSError:
            names = []
        busy = {os.path.basename(path) for path, entry in self._videos.items() if entry["state"] in ("converting", "adding sound")}
        for entry in names:
            path = os.path.join(self.videos_dir, entry)
            if not entry.lower().endswith((".mp4", ".mov")) or not os.path.isfile(path):
                continue
            stat_result = os.stat(path)
            rows.append({"name": entry, "size": stat_result.st_size, "made": int(stat_result.st_mtime), "converting": entry in busy})
        rows.sort(key=lambda row: -row["made"])
        return rows

    # What can be asked of a visualizer that is open: a view (a stored one, the start, or one of
    # the flat ones), storing the present view, a picture at the window's size or larger.
    PICTURE_SIZES = ("1920x1080", "2560x1440", "3840x2160", "7680x4320")

    def visualizer(self, command, value=""):
        """Asks the visualizer that is open for a view or a picture (LvShow's -LvCommands file)."""
        value = "" if value is None else value
        if command == "view":
            ok = value in ("top", "front", "side") or (isinstance(value, str) and bool(re.fullmatch(r"\d(:\d{1,3}(\.\d{1,4})?(>\d:\d{1,3}(\.\d{1,4})?)?)?", value)))    # "3:12": over twelve seconds; "3:12>5:8": and on to 5
        elif command == "store":
            ok = isinstance(value, str) and len(value) == 1 and value in "123456789"
        elif command == "picture":
            ok = value == "" or value in self.PICTURE_SIZES
        elif command == "record":
            ok = value in ("start", "stop")
        elif command == "panorama":
            ok = value in ("4096", "8192")
        elif command == "meter":
            ok = value in ("on", "off", "toggle")
        elif command == "projection":
            ok = value in ("orthographic", "perspective", "toggle")
        elif command == "follow":
            ok = value == "off" or (isinstance(value, str) and bool(FOLLOWS.fullmatch(value)))
        else:
            ok = False
        if not ok:
            raise Problem("The visualizer does not support that command.")
        with self._lock:
            run = self._run
            if not run or run["process"].poll() is not None or run["kind"] != "show" or run["editor"]:
                raise Problem("Open a show with Watch Live first.", code="not_running")
            self._command_serial += 1
            said = {"serial": self._command_serial, "command": command, "value": value}
            self._commands_said.append(said)
            with open(self._commands_path + ".part", "w", encoding="utf-8") as handle:
                json.dump(dict(said, all=list(self._commands_said)), handle)
            os.replace(self._commands_path + ".part", self._commands_path)
        return {"asked": command, "value": value}

    # ------------------------------------------------------------------------------------- OSC

    # Openviz's addresses, and what each takes. Numbers may come as integers or floats; a control
    # surface's buttons often send 1.0 when pressed and 0.0 when let go, and the letting go is ignored.
    # Whatever stands in front of "/openviz/" is ignored, so a prefix the sender adds does no harm.
    OSC_ADDRESSES = [
        ("/openviz/view", "1 to 9: a stored view; 0: the start; or the word top, front or side"),
        ("/openviz/view/top", "a button: the plan from above"), ("/openviz/view/front", "a button: the front elevation"),
        ("/openviz/view/side", "a button: the side elevation"),
        ("/openviz/store", "1 to 9: store the present view there"),
        ("/openviz/picture", "a button: a picture as on screen; 4 or 8: at 4K or 8K"),
        ("/openviz/panorama", "a button: a 360-degree picture from where the camera stands, 8192 wide; 4: 4096 wide"),
        ("/openviz/record", "a toggle: 1 starts recording a video, 0 stops it"),
        ("/openviz/meter", "a toggle: 1 shows the light levels on stage in lux, 0 hides them"),
        ("/openviz/ortho", "a toggle: 1 makes the camera orthographic, 0 perspective"),
        ("/openviz/follow", "1, 2, 3...: the camera follows the show's first, second, third performer; 0: nobody. A second word may be head, waist, full or wide"),
        ("/openviz/cue/go", "a button: the next cue of the show being watched, or whose cues are running"),
        ("/openviz/cue/back", "a button: the cue before"), ("/openviz/cue/release", "a button: let the cues go, and the console's DMX through again"),
        ("/openviz/cue", "a cue's number: that cue"),
        ("/openviz/master", "0 to 1 as a fader: the master over the cues"), ("/openviz/blackout", "a toggle: 1 has the cues dark, 0 lights them again"),
        ("/openviz/timeline/play", "a button: the timeline of the show being watched plays on from where it stands"),
        ("/openviz/timeline/pause", "a button: it stands"), ("/openviz/timeline/stop", "a button: it ends, and the console's DMX comes through again"),
        ("/openviz/exposure", "stops, -16 to 8"),
        ("/openviz/haze", "0 to 1 as a fader, or 2 to 250 as the percentage the Visualizer page shows"),
        ("/openviz/drift", "0 (even) to 1 (heavy)"),
        ("/openviz/houselights", "0 to 1 as a fader, or 2 to 100 percent"),
        ("/openviz/beams", "the word shafts or glow; or 1 for shafts, 0 for glow"),
        ("/openviz/beamdetail", "50, 75 or 100 percent (the nearest of them is taken)"),
    ]

    # What feedback sends, for the page.
    OSC_FEEDBACK = [
        {"address": "/openviz/exposure, /openviz/haze, /openviz/drift, /openviz/houselights", "says": "the picture settings, as the same addresses take them (haze and house lights 0 to 1)"},
        {"address": "/openviz/beams, /openviz/beamdetail", "says": "1 for shafts, 0 for glow; 50, 75 or 100"},
        {"address": "/openviz/watching, /openviz/show", "says": "1 while a show is watched, and its name"},
        {"address": "/openviz/master, /openviz/blackout", "says": "the master over the cues, 0 to 1, and 1 while they are blacked out"},
        {"address": "/openviz/record, /openviz/meter, /openviz/ortho", "says": "1 while a video is recorded, the light levels are shown, the camera is orthographic"},
    ]

    def osc_apply(self, allow=None):
        """Starts or stops listening for OSC, and sending feedback, to match the settings. Only a
        launcher allowed on the network does either (`allow` says so for this call: the tests' way
        to send feedback to a socket of their own)."""
        allowed = self._osc_allowed if allow is None else allow
        with self._lock:
            settings = self.settings()
            wanted = allowed and settings["osc"]
            listener = self._osc
            if listener and (not wanted or listener.port != settings["osc_port"]):
                listener.stop()
                self._osc = listener = None
            self._osc_trouble = ""
            if wanted and not listener:
                listener = osc.Listener(settings["osc_port"], self.osc_handle)
                try:
                    listener.start()
                    self._osc = listener
                except OSError as error:
                    self._osc_trouble = f"Port {settings['osc_port']} cannot be listened on ({error.strerror or error}): something else has it. Choose another."
            # Feedback: what Openviz is set to, sent where the settings say, whether or not OSC is received.
            target = settings["osc_feedback"] if allowed else ""
            feedback = self._osc_out
            if feedback and feedback.written != target:
                feedback.stop()
                self._osc_out = feedback = None
            self._osc_out_trouble = ""
            if target and not feedback:
                host, _, port = target.rpartition(":")
                try:
                    address = socket.gethostbyname(host)
                except OSError:
                    self._osc_out_trouble = f"{host} cannot be found on the network, so feedback is not sent."
                else:
                    feedback = osc.Feedback((address, int(port)), self.osc_feedback_values)
                    feedback.written = target
                    feedback.start()
                    self._osc_out = feedback
        return self.osc_state()

    def osc_feedback_values(self):
        """What feedback tells a surface: Openviz's picture settings as the same addresses take them
        (faders 0 to 1 where those are), and what the visualizer is doing."""
        settings = self.settings()
        name = self._watching()
        run = self.run_state() if name else {}
        watching = bool(name)
        return {"/openviz/exposure": float(settings["exposure"]), "/openviz/haze": round(min(1.0, settings["haze"] / 0.2), 4),
                "/openviz/drift": float(settings["haze_drift"]), "/openviz/houselights": float(settings["house_lights"]),
                "/openviz/beams": 1 if settings["beams"] == "cone" else 0, "/openviz/beamdetail": int(settings["beam_detail"]),
                "/openviz/watching": 1 if watching else 0, "/openviz/show": name[:-4] if watching else "",
                "/openviz/master": float(self._grade.master), "/openviz/blackout": 1 if self._grade.blackout else 0,
                "/openviz/record": 1 if watching and run.get("filming") else 0, "/openviz/meter": 1 if watching and run.get("metering") else 0,
                "/openviz/ortho": 1 if watching and run.get("orthographic") else 0}

    # ----------------------------------------------------------- what is selected, marked
    #
    # A visualizer that is open draws a box round the fixtures selected in the page's Patch tab and
    # those selected on a console connected over CITP. It reads them from a file (-LvSelection),
    # written here whenever either changes.

    def _watching(self):
        """The show a visualizer that is open is showing, or None."""
        run = self._run
        return run["name"] if run and run["process"].poll() is None and run.get("kind") == "show" and not run.get("editor") and not run.get("render") else None

    def _fixture_numbers(self, name):
        """{fixture number: uuid} of a show, as a console's selection names its fixtures."""
        path = self._show_path(name)
        stamp = tuple(os.path.getmtime(file) if os.path.exists(file) else 0 for file in (path, path[:-4] + ".edits.xml", path[:-4] + ".types.xml"))
        kept = self._numbers_of
        if kept and kept[0] == name and kept[1] == stamp:
            return kept[2]
        numbers = {}
        for row in self.show_detail(name, console=False)["fixtures"]:
            number = self._citp_number(row)
            if number and row["uuid"] and "removed" not in row["notes"] and "notype" not in row["notes"]:
                numbers.setdefault(number, row["uuid"])
        self._numbers_of = (name, stamp, numbers)
        return numbers

    def _write_selection(self):
        """Writes what a visualizer that is open is to mark. Nothing is written while none is open."""
        name = self._watching()
        if not name:
            return
        with self._selection_lock:
            chosen = list(self._marked.get(name, []))
            peer = self._citp
            numbers = peer.state()["selection"] if peer else []
            if numbers:
                try:
                    known = self._fixture_numbers(name)
                except Problem:
                    known = {}
                chosen += [known[number] for number in numbers if number in known]
            chosen = list(dict.fromkeys(chosen))
            if chosen == self._selection_written:
                return
            os.makedirs(self.logs_dir, exist_ok=True)
            with open(self._selection_path + ".part", "w", encoding="utf-8") as handle:
                json.dump({"fixtures": chosen}, handle)
            os.replace(self._selection_path + ".part", self._selection_path)
            self._selection_written = chosen

    def mark_fixtures(self, name, uuids):
        """Takes what is selected in the page's Patch tab of a show; a visualizer showing that show marks it."""
        self._show_path(name)
        if not isinstance(uuids, list) or len(uuids) > 10000 or any(not isinstance(uuid, str) or not re.fullmatch(r"[0-9A-Fa-f-]{1,64}", uuid) for uuid in uuids):
            raise Problem("The selection is a list of fixtures.")
        self._marked = {name: list(dict.fromkeys(uuids))}    # one show's at a time: the one whose patch is looked at
        self._write_selection()
        return {"name": name, "marked": len(self._marked[name]), "watching": self._watching() == name}

    # --------------------------------------------------------------------------- CITP
    #
    # Openviz as a visualizer on the CITP network (citp.py): consoles and media servers that
    # announce themselves are listed, and a console that connects tells its patch and what is
    # selected on it. The patch is compared with a show's by fixture number (the show's fixture
    # ID), and can be taken over; the selection is offered in the Patch tab's Select menu.

    def _citp_name(self):
        return self.settings()["citp_name"] or f"Openviz on {socket.gethostname().split('.')[0]}"

    def citp_apply(self, announce=True):
        """Starts or stops CITP to match the settings. `announce` False keeps it on this computer
        (the tests' way in: only a process that was allowed goes on the network)."""
        with self._lock:
            settings = self.settings()
            wanted = settings["citp"] and (self._citp_allowed or not announce)
            peer = self._citp
            if peer and (not wanted or peer.name != self._citp_name()):
                self._citp_stop()
                peer = None
            if wanted and not peer:
                # The media servers it hears are connected to, and the streams the open show uses asked for.
                peer = citp.Peer(self._citp_name(), addresses=[address for address in local_addresses() if not address.startswith("127.")],
                                 announce=announce and self._citp_allowed, patch=self._citp_rows, on_change=self._write_selection, on_media=self._citp_media)
                self._citp_streams = citp_video.Streams(lambda peer=peer: peer.state()["peers"], self._citp_wanted, self._pass_picture, name=self._citp_name())
                self._citp = peer.start()
                self._citp_streams.start()
        return self.citp_state()

    def _citp_stop(self):
        streams, self._citp_streams = self._citp_streams, None
        peer, self._citp = self._citp, None
        for one in (streams, peer):
            if one:
                one.stop()
        out, self._pictures_out = self._pictures_out, None
        if out:
            out.close()

    def _citp_media(self, said, address):
        streams = self._citp_streams
        if streams:
            streams.take(said, address)

    def _citp_wanted(self):
        """The media server streams that the show Unreal has open puts on its screens and projectors."""
        run = self._run
        name = run.get("name") if run and run["process"].poll() is None and run.get("kind") == "show" else None
        if not name:
            return set()
        path = self._show_path(name)
        stamp = tuple(os.path.getmtime(file) if os.path.exists(file) else 0 for file in (path[:-4] + ".screens.json", self._projectors_path(path)))
        kept = self._citp_uses
        if not kept or kept[:2] != (name, stamp):
            shown = [content for row in self._screen_settings(path) for content in (row.get("sections") or [row])] + self._projector_list(path)
            kept = self._citp_uses = (name, stamp, {row["value"] for row in shown if row["source"] == "citp" and row["value"]})
        return kept[2]

    def _pass_picture(self, name, number, form, width, height, data):
        """Hands a frame of a media server's stream to the visualizer, on this computer."""
        if name not in self._citp_wanted():
            return    # one asked for by the crop window alone
        if not self._pictures_out:
            self._pictures_out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        out = self._pictures_out
        for packet in citp_video.packets(name, number, form, width, height, data):
            try:
                out.sendto(packet, ("127.0.0.1", self.pictures_port))
            except OSError:
                return    # nobody listens yet, or the buffer is full: the next frame is on its way

    def citp_state(self):
        settings = self.settings()
        peer = self._citp
        state = {"on": settings["citp"], "name": settings["citp_name"], "default_name": f"Openviz on {socket.gethostname().split('.')[0]}",
                 "running": False, "port": 0, "trouble": "", "peers": [], "connected": [], "fixtures": 0, "selection": [], "servers": [], "streams": []}
        streams = self._citp_streams
        if streams:
            state.update(streams.state())
        if peer:
            told = peer.state()
            state.update({key: told[key] for key in ("running", "port", "trouble", "peers", "connected", "selection")}, fixtures=len(told["patch"]))
        return state

    @staticmethod
    def _citp_number(row):
        """The number CITP knows a fixture of a show by: its fixture ID, where that is a whole number from 1 to 65535."""
        text = str(row.get("id", "")).strip()
        return int(text) if text.isdigit() and 1 <= int(text) <= 65535 else 0

    def _citp_rows(self):
        """Openviz's own patch, for a console that asks: that of the show being watched or edited."""
        run = self._run
        if not run or run["process"].poll() is not None or not run.get("name"):
            return []
        try:
            fixtures = self.show_detail(run["name"], console=False)["fixtures"]
        except Problem:
            return []
        rows = []
        for row in fixtures:
            number = self._citp_number(row)
            if number and "removed" not in row["notes"] and "notype" not in row["notes"]:
                make, _, rest = row["type"].partition("@")
                rows.append((number, row["universe"], row["address"], max(row["slots"], 1), make if rest else "", (rest.split("@")[0] if rest else make) or row["name"]))
        return rows

    def _citp_compare(self, fixtures):
        """A show's fixtures against what a connected console says it has patched, or None when no
        console has told a patch: {"consoles", "fixtures", "differ": [{"uuid", "id", "name", "show",
        "console"}], "only_console": [{"id", "name", "console"}], "only_show": how many of the
        show's numbered fixtures the console did not name, "selected": the uuids of what is
        selected on the console}."""
        peer = self._citp
        told = peer.state() if peer else None
        if not told or not (told["patch"] or told["connected"]):
            return None
        by_number = {}
        for row in fixtures:
            number = self._citp_number(row)
            if number and "removed" not in row["notes"] and "notype" not in row["notes"]:
                by_number.setdefault(number, row)    # two fixtures of one ID: the first listed is the one meant
        where = lambda universe, address: f"{universe}.{address:03d}" if universe > 0 else "no address"
        differ, only_console = [], []
        for number, theirs in told["patch"].items():
            mine = by_number.get(number)
            if mine is None:
                only_console.append({"id": number, "name": theirs["name"], "console": where(theirs["universe"], theirs["address"])})
            elif (mine["universe"], mine["address"]) != (theirs["universe"], theirs["address"]):
                differ.append({"uuid": mine["uuid"], "id": number, "name": mine["name"], "show": where(mine["universe"], mine["address"]),
                               "console": where(theirs["universe"], theirs["address"]), "universe": theirs["universe"], "address": theirs["address"]})
        return {"consoles": [link["name"] or link["address"] for link in told["connected"]], "fixtures": len(told["patch"]), "differ": differ,
                "only_console": only_console, "only_show": sum(1 for number in by_number if number not in told["patch"]) if told["patch"] else 0,
                "selected": [by_number[number]["uuid"] for number in told["selection"] if number in by_number]}

    def citp_take_patch(self, name):
        """Gives every fixture of a show whose address differs from the console's the console's."""
        compared = self.show_detail(name).get("console")
        if not compared or not compared["fixtures"]:
            raise Problem("No console has told Openviz its patch over CITP.")
        if not compared["differ"]:
            raise Problem("The show's addresses are the console's already.")
        for entry in compared["differ"]:
            self.set_fixtures(name, [entry["uuid"]], {"universe": entry["universe"], "address": entry["address"]})
        return {"name": name, "changed": len(compared["differ"])}

    def citp_select(self, name, uuids):
        """Tells the connected consoles which fixtures are selected in Openviz: these and no others."""
        peer = self._citp
        if not peer or not peer.state()["connected"]:
            raise Problem("No console is connected over CITP.")
        if not isinstance(uuids, list) or any(not isinstance(uuid, str) for uuid in uuids) or len(uuids) > 10000:
            raise Problem("Select the fixtures first.")
        wanted = {uuid.upper() for uuid in uuids}
        numbers = [self._citp_number(row) for row in self.show_detail(name, console=False)["fixtures"] if row["uuid"].upper() in wanted]
        numbers = [number for number in numbers if number]
        if uuids and not numbers:
            raise Problem("None of those fixtures has a fixture ID a console could know it by (a whole number from 1 to 65535).")
        return {"name": name, "selected": len(numbers), "consoles": peer.tell_selection(numbers)}

    def psn_state(self):
        """PosiStageNet: whether it is heard, where, and the trackers and systems heard just now."""
        settings = self.settings()
        monitor = self._monitor() if settings["psn"] else None
        relay = self.relay_state()
        state = {"on": settings["psn"], "group": settings["psn_group"], "port": settings["psn_port"], "relay": relay,
                 "running": bool(settings["psn"] and relay["running"]), "trackers": [], "systems": []}
        if monitor and isinstance(monitor.get("psn"), dict):
            state["trackers"] = monitor["psn"].get("trackers", [])
            state["systems"] = monitor["psn"].get("systems", [])
        return state

    def osc_state(self):
        settings = self.settings()
        listener = self._osc
        feedback = self._osc_out
        return {"on": settings["osc"], "port": settings["osc_port"], "running": bool(listener and listener.running), "trouble": self._osc_trouble,
                "feedback": settings["osc_feedback"], "feedback_running": bool(feedback and feedback.running), "feedback_sent": feedback.sent if feedback else 0,
                "feedback_trouble": self._osc_out_trouble or (feedback.trouble if feedback else ""), "feedback_addresses": self.OSC_FEEDBACK,
                "addresses": [{"address": address, "takes": takes} for address, takes, *_ in self.OSC_ADDRESSES], "heard": list(self._osc_heard[-12:]),
                "local": [address for address in local_addresses() if not address.startswith("127.")]}

    def osc_handle(self, address, arguments, sender=("", 0)):
        """Does what an OSC message asks. Returns what came of it, as a line for the page."""
        def first_number():
            for value in arguments:
                if isinstance(value, bool):
                    return 1.0 if value else 0.0
                if isinstance(value, (int, float)):
                    return float(value)
                if isinstance(value, str):
                    try:
                        return float(value)
                    except ValueError:
                        continue
            return None

        def first_word():
            for value in arguments:
                if isinstance(value, str):
                    return value.strip().lower()
            return None

        path = address.strip().lower().rstrip("/")
        if "/openviz/" in path:
            path = path[path.index("/openviz/"):]    # grandMA3 puts its line's Prefix in front, "/gma3" say
        number = first_number()
        word = first_word()
        try:
            if not path.startswith("/openviz/"):
                result = "a rule of the show" if self._rules_hear(address, arguments) else "not for Openviz: its addresses begin /openviz/"
            elif number == 0.0 and arguments and len(arguments) == 1 and not isinstance(arguments[0], str) and path in (
                    "/openviz/view/top", "/openviz/view/front", "/openviz/view/side", "/openviz/picture", "/openviz/panorama",
                    "/openviz/cue/go", "/openviz/cue/back", "/openviz/cue/release", "/openviz/timeline/play", "/openviz/timeline/pause", "/openviz/timeline/stop"):
                result = "a button let go: nothing to do"
            elif path in ("/openviz/view/top", "/openviz/view/front", "/openviz/view/side"):
                self.visualizer("view", path.rsplit("/", 1)[1])
                result = f"view {path.rsplit('/', 1)[1]}"
            elif path == "/openviz/view":
                if word in ("top", "front", "side"):
                    value = word
                elif word in ("start", "home"):
                    value = "0"
                elif number is not None and number == int(number) and 0 <= number <= 9:
                    value = str(int(number))
                else:
                    raise Problem("Views are 0 to 9, top, front or side.")
                self.visualizer("view", value)
                result = f"view {value}"
            elif path == "/openviz/store":
                if number is None or number != int(number) or not 1 <= number <= 9:
                    raise Problem("Views can be stored under 1 to 9.")
                self.visualizer("store", str(int(number)))
                result = f"view stored as {int(number)}"
            elif path == "/openviz/record":
                if word in ("start", "stop"):
                    value = word
                elif number is not None:
                    value = "start" if number >= 0.5 else "stop"
                else:
                    raise Problem("Send 1 to start recording and 0 to stop.")
                self.visualizer("record", value)
                result = "recording a video" if value == "start" else "video stopped"
            elif path == "/openviz/picture":
                size = {4.0: "3840x2160", 8.0: "7680x4320"}.get(number, "") if number not in (None, 1.0) else ""
                if word and word in self.PICTURE_SIZES:
                    size = word
                self.visualizer("picture", size)
                result = f"picture {size or 'as on screen'}"
            elif path == "/openviz/meter":
                if word in ("on", "off", "toggle"):
                    value = word
                elif number is not None:
                    value = "on" if number >= 0.5 else "off"
                else:
                    raise Problem("Send 1 to show the light levels and 0 to hide them.")
                self.visualizer("meter", value)
                result = f"light levels {value}"
            elif path == "/openviz/ortho":
                if word in ("orthographic", "perspective", "toggle"):
                    value = word
                elif number is not None:
                    value = "orthographic" if number >= 0.5 else "perspective"
                else:
                    raise Problem("Send 1 for an orthographic camera and 0 for perspective.")
                self.visualizer("projection", value)
                result = f"camera {value}"
            elif path == "/openviz/follow":
                there = self.performers(self._watching() or "")
                if number is None or number != int(number) or not 0 <= number <= len(there):
                    raise Problem("The show has no such performer." if number else "A number is expected.")
                shot = next((value for value in arguments if isinstance(value, str) and value in ("head", "waist", "full", "wide")), "waist")
                self.visualizer("follow", f"{there[int(number) - 1]['id']}:{shot}:smooth:stay" if number else "off")
                result = f"camera follows {there[int(number) - 1]['name']}" if number else "camera follows nobody"
            elif path in ("/openviz/cue/go", "/openviz/cue/back", "/openviz/cue/release"):
                self.run_cues(self._cue_show(), path.rsplit("/", 1)[1])
                result = f"cues: {path.rsplit('/', 1)[1]}"
            elif path in ("/openviz/timeline/play", "/openviz/timeline/pause", "/openviz/timeline/stop"):
                self.run_timeline(self._cue_show(), path.rsplit("/", 1)[1])
                result = f"timeline: {path.rsplit('/', 1)[1]}"
            elif path == "/openviz/cue":
                show = self._cue_show()
                cue = next((cue for cue in self._cue_file(self._show_path(show))["cues"] if number is not None and abs(cue["number"] - number) < 0.0005), None)
                if cue is None:
                    raise Problem("The show has no cue of that number.")
                self.run_cues(show, "start", cue["id"])
                result = f"cue {cue['number']:g}"
            elif path in ("/openviz/master", "/openviz/blackout"):
                if number is None:
                    raise Problem("A number is expected.")
                dark = path == "/openviz/blackout"
                self.grade({"blackout": number >= 0.5} if dark else {"master": round(max(0.0, min(1.0, number)), 4)})
                result = f"blackout {'on' if self._grade.blackout else 'off'}" if dark else f"master {self._grade.master * 100:.0f}%"
            elif path == "/openviz/panorama":
                width = "4096" if number == 4.0 or word == "4096" else "8192"
                self.visualizer("panorama", width)
                result = f"360-degree picture {width} wide"
            elif path in ("/openviz/exposure", "/openviz/haze", "/openviz/drift", "/openviz/houselights", "/openviz/beamdetail"):
                if number is None:
                    raise Problem("A number is expected.")
                key = {"/openviz/exposure": "exposure", "/openviz/haze": "haze", "/openviz/drift": "haze_drift", "/openviz/houselights": "house_lights",
                       "/openviz/beamdetail": "beam_detail"}[path]
                # Faders send 0 to 1; the Visualizer page shows haze and work light as percentages.
                # Haze's 100 percent there is a density of 0.2, and the most it takes is 0.5.
                if key == "haze":
                    number = number * 0.2 if number <= 1.0 else number / 100.0 * 0.2
                    number = max(0.0, min(0.5, number))
                if key == "house_lights":
                    number = max(0.0, min(1.0, number if number <= 1.0 else number / 100.0))
                if key == "haze_drift":
                    number = max(0.0, min(1.0, number))
                if key == "beam_detail":
                    number = min((100, 75, 50), key=lambda step: abs(step - number))
                self.update_settings({key: int(number) if key == "beam_detail" else round(number, 4)})
                now = self.settings()[key]
                result = {"haze": f"haze {now * 500:.0f}%", "house_lights": f"house lights {now * 100:.0f}%", "haze_drift": f"drifts {now:g}",
                          "beam_detail": f"beam detail {now}%", "exposure": f"exposure {now:g} stops"}[key]
            elif path == "/openviz/beams":
                value = {"shafts": "cone", "cone": "cone", "glow": "fog", "fog": "fog"}.get(word or "")
                if value is None and number is not None:
                    value = "cone" if number >= 0.5 else "fog"
                if value is None:
                    raise Problem("Beams must be volumetric or fog.")
                self.update_settings({"beams": value})
                result = f"beams as {'shafts' if value == 'cone' else 'glow'}"
            elif self._rules_hear(address, arguments):
                result = "a rule of the show"
            else:
                result = "an address Openviz does not have"
        except Problem as problem:
            result = f"not done: {problem}"
        shown = ", ".join(str(round(value, 3)) if isinstance(value, float) else str(value) for value in arguments if not isinstance(value, bytes))
        self._osc_heard.append({"address": address, "arguments": shown, "from": sender[0] if sender else "", "at": time.strftime("%H:%M:%S"), "result": result})
        del self._osc_heard[:-50]
        return result

    # ------------------------------------------------------------------- control panel and rules
    #
    # A show's own buttons and faders, and what happens by itself (control.py says how both are kept
    # and works out what a rule does). What each action does is here, in `_perform`, for the panel, for
    # the rules and for the page phones and tablets see (remote.py) alike.

    @staticmethod
    def _panel_path(mvr_path):
        return mvr_path[:-4] + ".control.json"

    def _control_file(self, mvr_path):
        try:
            with open(self._panel_path(mvr_path), encoding="utf-8") as handle:
                return control.read(json.load(handle))
        except (OSError, ValueError):
            return control.read(None)

    def _write_control(self, mvr_path, kept):
        target = self._panel_path(mvr_path)
        if not kept["controls"] and not kept["rules"]:
            if os.path.exists(target):
                os.remove(target)
            return
        with open(target + ".part", "w", encoding="utf-8") as handle:
            json.dump(kept, handle, indent=1)
        os.replace(target + ".part", target)

    def _screen_choices(self, name, whole=False):
        """A show's screens and their sections, for choosing one. A split screen shows nothing itself: it is only named with `whole`."""
        out = []
        for screen in self.screens(name, want_walls=False)["screens"]:
            if whole or not screen["sections"]:
                out.append({"id": screen["id"], "section": None, "name": screen["name"]})
            out += [{"id": screen["id"], "section": index, "name": f"{screen['name']}, section {index + 1}"} for index in range(len(screen["sections"]))]
        return out

    def control(self, name):
        """A show's control panel and rules, with what each can be set to do and what they last did."""
        path = self._show_path(name)
        kept = self._control_file(path)
        cues = self._cue_file(path)
        screens = self._screen_choices(name, whole=True)
        summary = self._summary(path)
        scenes = {scene["id"]: scene["name"] for scene in cues["scenes"]}
        relay = self.relay_state()
        return dict(kept, name=name, actions=[{"key": key, "label": label, "kind": kind, "names": names, "group": group} for key, (label, kind, names, group) in control.ACTIONS.items()],
                    choices={"cue": [{"value": cue["id"], "label": f"{cue['number']:g} {cue['name'] or scenes.get(cue['scene'], '')}".strip()} for cue in cues["cues"]],
                             "group": [{"value": row["id"], "label": row["name"]} for row in self._group_list(path)], "follow": self.performers(name),
                             "layer": [{"value": row["name"], "label": row["name"]} for row in summary.get("layer_list", [])],
                             "screen": screens, "view": self.stored_views(name)},
                    colours=list(control.COLOURS), hears_dmx=relay["running"], hears_osc=self.settings()["osc"], hears_trackers=self.settings()["psn"], hears_midi=self.settings()["midi"], watching=self._watching() == name,
                    state=self.control_state(name), log=list(self._logic_log)[-12:][::-1])

    def _change_control(self, name, change):
        path = self._show_path(name)
        with self._lock:
            kept = self._control_file(path)
            try:
                made = change(kept)
            except control.ControlError as error:
                raise Problem(str(error)) from None
            self._write_control(path, kept)
        if self.relay_enabled and self.settings()["protocol"] == "sacn":
            self.ensure_relay()    # a rule may look at a universe nothing else asked for
        return dict(self.control(name), **({"made": made} if made else {}))

    def add_control(self, name, fields):
        def change(kept):
            if len(kept["controls"]) >= control.MOST_CONTROLS:
                raise control.ControlError(f"A panel can have up to {control.MOST_CONTROLS} controls.")
            row = control.check_control(fields if isinstance(fields, dict) else {})
            row["id"] = control.new_id(kept["controls"], "control")
            kept["controls"].append(row)
            return row["id"]
        return self._change_control(name, change)

    def add_rule(self, name, fields):
        def change(kept):
            if len(kept["rules"]) >= control.MOST_RULES:
                raise control.ControlError(f"A show can have up to {control.MOST_RULES} rules.")
            row = control.check_rule(fields if isinstance(fields, dict) else {})
            row["id"] = control.new_id(kept["rules"], "rule")
            kept["rules"].append(row)
            return row["id"]
        return self._change_control(name, change)

    def set_control(self, name, kind, ident, changes):
        """Changes a control ("controls") or a rule ("rules"): `changes` over what it has."""
        if not isinstance(changes, dict):
            raise Problem("Specify the changes to make.")

        def change(kept):
            row = self._entry(kept[kind], ident, "control" if kind == "controls" else "rule")
            wanted = dict(row, **changes)
            if kind == "controls" and "action" in changes and changes["action"] != row["action"] and "value" not in changes:
                wanted["value"] = ""    # a cue is no group
            row.update((control.check_control if kind == "controls" else control.check_rule)(wanted))
        return self._change_control(name, change)

    def remove_control(self, name, kind, ident):
        def change(kept):
            kept[kind].remove(self._entry(kept[kind], ident, "control" if kind == "controls" else "rule"))
        return self._change_control(name, change)

    def move_control(self, name, ident, by):
        """Moves a control on the panel by so many places, earlier or later."""
        def change(kept):
            row = self._entry(kept["controls"], ident, "control")
            at = kept["controls"].index(row)
            to = max(0, min(len(kept["controls"]) - 1, at + (by if isinstance(by, int) and not isinstance(by, bool) else 0)))
            kept["controls"].insert(to, kept["controls"].pop(at))
        return self._change_control(name, change)

    def _switched(self, name, action, value):
        """Whether something that is on or off is on now."""
        if action in ("record", "meter", "projection", "follow"):
            run = self.run_state() if self._watching() == name else {}
            if action == "follow":
                return bool(value) and run.get("following") == value
            return bool(run.get({"record": "filming", "meter": "metering", "projection": "orthographic"}[action]))
        if action == "blackout":
            return self._grade.blackout
        path = self._show_path(name)
        if action == "group":
            return not next((row["hidden"] for row in self._group_list(path) if row["id"] == value), False)
        if action == "layer":
            return value not in self._hidden(path)["layers"]
        return False

    def control_state(self, name):
        """How each control of a panel stands: {id: true, false, or a level}."""
        settings = self.settings()
        run = self.cue_state()
        out = {}
        for row in self._control_file(self._show_path(name))["controls"]:
            action, kind = row["action"], control.ACTIONS[row["action"]][1]
            if action in ("exposure", "haze", "drift", "work_light"):
                level = control.level_of(action, settings[{"exposure": "exposure", "haze": "haze", "drift": "haze_drift", "work_light": "house_lights"}[action]])
                out[row["id"]] = level if row["kind"] == "fader" else abs(level - row["level"]) < 0.005
            elif kind == "switch":
                out[row["id"]] = self._switched(name, action, row["value"])
            elif action == "cue":
                out[row["id"]] = run.get("show") == name and run.get("cue") == row["value"]
            elif action == "timeline_play":
                out[row["id"]] = bool(run.get("show") == name and (run.get("timeline") or {}).get("playing"))
            elif action == "master":
                out[row["id"]] = self._grade.master if row["kind"] == "fader" else abs(self._grade.master - row["level"]) < 0.005
            elif action == "osc":
                out[row["id"]] = self._logic_seen.get(("osc", row["id"]), 0.0 if row["kind"] == "fader" else False)
        return {"watching": self._watching() == name, "controls": out}

    def press(self, name, ident, level=None):
        """What happens when a hand is on a control: a button pressed, a switch turned (`level` true or
        false, or none to turn it over), a fader moved (0 to 1)."""
        row = self._entry(self._control_file(self._show_path(name))["controls"], ident, "control")
        kind = control.ACTIONS[row["action"]][1]
        if level is not None and not isinstance(level, bool) and (not isinstance(level, (int, float)) or level != level):
            raise Problem("A level is a number from 0 to 1.")
        if row["kind"] == "fader":
            level = max(0.0, min(1.0, float(level if level is not None else 0.0)))
        elif kind == "switch" or (row["kind"] == "switch" and row["action"] == "osc"):
            if not isinstance(level, bool):
                level = not (self._logic_seen.get(("osc", ident), False) if row["action"] == "osc" else self._switched(name, row["action"], row["value"]))
        else:
            level = row["level"]
        self._perform(name, row["action"], row["value"], level)
        if row["action"] == "osc" and row["kind"] != "button":
            self._logic_seen[("osc", ident)] = level
        return self.control_state(name)

    def _perform(self, name, action, value, level):
        """Does one action for a show. Raises Problem where it cannot be done."""
        if action == "view":
            self.visualizer("view", value)
        elif action == "projection":
            self.visualizer("projection", "orthographic" if level else "perspective")
        elif action == "follow":
            if level and not value:
                raise Problem("Choose whom the camera follows first.")
            self.visualizer("follow", value if level else "off")
        elif action == "picture":
            self.visualizer("picture", value)
        elif action == "panorama":
            self.visualizer("panorama", "8192")
        elif action == "record":
            self.visualizer("record", "start" if level else "stop")
        elif action == "meter":
            self.visualizer("meter", "on" if level else "off")
        elif action in ("cue_go", "cue_back", "cue_release"):
            self.run_cues(name, action[4:])
        elif action in ("blackout", "master"):
            self.grade({action: bool(level) if action == "blackout" else round(float(level), 4)})
        elif action == "cue":
            if not value:
                raise Problem("Choose a cue for it first.")
            self.run_cues(name, "start", value)
        elif action in ("timeline_play", "timeline_pause", "timeline_stop"):
            self.run_timeline(name, action[9:])
        elif action in ("exposure", "haze", "drift", "work_light"):
            self.update_settings({{"exposure": "exposure", "haze": "haze", "drift": "haze_drift", "work_light": "house_lights"}[action]: control.scaled(action, float(level))})
        elif action == "group":
            if not value:
                raise Problem("Choose a group for it first.")
            self.set_group(name, value, {"hidden": not level})
        elif action == "layer":
            hidden = self._hidden(self._show_path(name))
            self.set_hidden(name, sorted(set(hidden["layers"]) - {value} | (set() if level else {value})), hidden["classes"])
        elif action == "screen":
            if not value["screen"]:
                raise Problem("Choose a screen for it first.")
            content = {"source": value["source"], "value": value["value"]}
            if value["section"] is None:
                self.set_screen(name, value["screen"], content)
            else:
                self.set_section(name, value["screen"], value["section"], content)
        elif action == "osc":
            if not value["to"] or not value["address"]:
                raise Problem("Enter where its OSC goes, and to which address.")
            host, _, port = value["to"].rpartition(":")
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
                    out.sendto(osc.message(value["address"], float(level)), (host, int(port)))
            except (OSError, OverflowError) as error:
                raise Problem(f"The OSC message could not be sent to {value['to']} ({error}).") from None

    # The rules at work: `logic_step` is one look at everything they wait for, taken twenty times a
    # second by `start_rules` and one at a time by the tests.

    def start_rules(self):
        def work():
            while not self._logic_stop.wait(0.05):
                try:
                    self.logic_step(time.monotonic())
                except Exception:    # one bad moment must not end the rules for the evening
                    print(f"rules hit a bug:\n{traceback.format_exc()}", file=sys.stderr, flush=True)
                    self._logic_stop.wait(2.0)
        if self._rules_allowed:
            threading.Thread(target=work, daemon=True).start()

    def _rules_show(self):
        """The show whose rules are at work: the one whose cues run, else the one being watched."""
        try:
            return self._cue_show()
        except Problem:
            return None

    def logic_step(self, now):
        show = self._rules_show()
        path = os.path.join(self.shows_dir, show) if show else None
        try:
            stamp = os.stat(self._panel_path(path)).st_mtime_ns if path else None
        except OSError:
            stamp = None
        if self._logic_of != (show, stamp):
            if not self._logic_of or self._logic_of[0] != show:
                self._logic = control.Logic()    # another show: nothing of the last one's waits goes on
                self._logic_seen = {}
            self._logic_of = (show, stamp)
            self._logic.set_rules(self._control_file(path)["rules"] if stamp else [])
        logic = self._logic
        slots = [list(entry) for entry in logic.slots()]
        asked = self._learned
        learning = bool(asked and asked["until"] > now and not asked.get("midi"))
        followed = self._followed(path)
        timed = bool(followed and followed["follow"]) or time.monotonic() - self._timecode_asked < 5
        if self._relay_running() and (slots or learning or timed or self._logic_told):
            if not self._logic_ear:
                self._logic_ear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self._logic_ear.bind(("127.0.0.1", 0))
                self._logic_ear.setblocking(False)
            told = {"port": self._logic_ear.getsockname()[1], "slots": slots, **({"learn": True} if learning else {}), **({"timecode": True} if timed else {})} if slots or learning or timed else None
            if told != self._logic_told or (told and self._control.get("tell") != told):
                self._logic_told = told
                self._order(tell=told)
        deeds = []
        if logic.rules:
            cue = self.cue_state()
            logic.cue_in = cue.get("cue") if cue.get("show") == show else None
        if self._logic_ear:
            for _ in range(500):
                try:
                    said = json.loads(self._logic_ear.recv(65536))
                except (BlockingIOError, ConnectionError):
                    break
                except (OSError, ValueError):
                    continue
                if "timecode" in said:
                    self._hear_timecode(said["timecode"], "Art-Net", time.monotonic())
                logic.stand(said.get("dmx", []))
                for universe, slot, level in said.get("dmx", []):
                    deeds += logic.dmx(universe, slot, level, now)
                asked = self._learned
                if "learned" in said and learning and asked and not asked.get("slot"):
                    asked["slot"] = said["learned"]
        while self._midi_queue:
            event = self._midi_queue.popleft()
            self._learn_midi(event)
            deeds += logic.midi(event, now)
        self._follow_timecode(show, followed)
        if logic.rules:
            cue = logic.cue_in
            if cue != self._logic_seen.get("cue"):
                self._logic_seen["cue"] = cue
                if cue:
                    deeds += logic.cue(cue, now)
            run = self._run
            if self._watching() == show and self._logic_seen.get("opened") != run["started"] and any("beams are on stage" in line["text"] for line in self._read_log(run)["lines"]):
                self._logic_seen["opened"] = run["started"]
                deeds += logic.opened(now)
            if any(rule["when"]["kind"] == "tracker" for rule in logic.rules) and now >= self._logic_seen.get("trackers", 0):
                self._logic_seen["trackers"] = now + 0.25
                for tracker in ((self._monitor() or {}).get("psn") or {}).get("trackers", []):
                    # As the visualizer places them: a system's x runs to the house's right, which is stage left, its z upstage (vizcore/psn.h).
                    deeds += logic.tracker(tracker["id"], tracker["position"][0], tracker["position"][2], now)
        deeds += logic.due(now)
        self._do_deeds(show, deeds, now)

    def _do_deeds(self, show, deeds, now):
        """Does what rules say. A fader's level is done a few times a second, the latest; and a rule that
        sets itself off again and again is stopped short."""
        for deed in deeds:
            if control.ACTIONS[deed["action"]][1] == "level" and deed["action"] != "osc":
                self._logic_levels[(deed["action"], json.dumps(deed["value"]), deed["rule"])] = deed
                continue
            self._do_deed(show, deed, now)
        if self._logic_levels and now >= self._logic_seen.get("levels", 0):
            self._logic_seen["levels"] = now + 0.1
            waiting, self._logic_levels = self._logic_levels, {}
            for deed in waiting.values():
                self._do_deed(show, deed, now)

    def _do_deed(self, show, deed, now):
        label = control.ACTIONS[deed["action"]][0]
        if not show:
            return
        while self._logic_done and now - self._logic_done[0] > 1.0:
            self._logic_done.popleft()
        if len(self._logic_done) >= control.MOST_A_SECOND:
            said = f"not done: more than {control.MOST_A_SECOND} actions a second, which looks like a rule that sets itself off"
            if self._logic_log and self._logic_log[-1]["result"] == said:
                return
        else:
            self._logic_done.append(now)
            try:
                self._perform(show, deed["action"], deed["value"], deed["level"])
                said = "done"
            except Problem as problem:
                said = f"not done: {problem}"
        level = control.ACTIONS[deed["action"]][1] == "level"
        entry = {"at": time.strftime("%H:%M:%S"), "rule": deed["rule"], "action": label + (f" {round(deed['level'] * 100)}%" if level else ""), "result": said}
        if level and self._logic_log and self._logic_log[-1]["rule"] == entry["rule"] and self._logic_log[-1]["action"].startswith(label):
            self._logic_log[-1] = entry    # a fader on its way: one line, not a hundred
        else:
            self._logic_log.append(entry)

    def _rules_hear(self, address, arguments):
        """Gives an OSC message to the show's rules. Whether one waits for it."""
        show = self._rules_show()
        deeds = self._logic.osc(address, arguments, time.monotonic()) if show and self._logic_of and self._logic_of[0] == show else None
        if deeds is None:
            return False
        self._do_deeds(show, deeds, time.monotonic())
        return True

    # MIDI and timecode. What comes in is taken by the rules at their next step; timecode is heard at once.

    def midi_apply(self, make=None):
        """Starts, stops or restarts listening to match the settings (`make`: tests give an input of their own)."""
        with self._lock:
            settings = self.settings()
            wanted = settings["midi"] and (self._midi_allowed or make is not None)
            listener = self._midi
            if listener and (not wanted or listener.only != settings["midi_input"] or not listener.is_alive()):
                self._midi = None
                listener.stop()
            if wanted and not self._midi:
                self._quarters = {}
                self._midi = midi.Listener(self._hear_midi, settings["midi_input"], make)
                self._midi.start()
        return self.midi_state()

    def midi_state(self):
        self._timecode_asked = time.monotonic()
        settings, listener = self.settings(), self._midi
        return {"on": settings["midi"], "input": settings["midi_input"], "running": bool(listener and listener.is_alive()), "inputs": list(listener.names) if listener else [],
                "listening": list(listener.listening) if listener else [], "trouble": listener.trouble if listener else "", "heard": list(self._midi_heard)[::-1],
                "timecode": self._timecode.state(time.monotonic())}

    def _hear_midi(self, name, event, now):
        """Called from the system's own thread: quick."""
        if event[0] == "quarter":
            made = self._quarters.setdefault(name, timecode.Quarters()).heard(event[1])
            if made:
                self._timecode.heard(timecode.seconds(*made) + timecode.LATER / timecode.RATES[made[4]], made[4], f"MIDI, {name}", now)
        elif event[0] == "timecode":
            place = timecode.seconds(*event[1:])
            if place is not None:
                self._timecode.stands(place, event[5], f"MIDI, {name}", now)
        else:
            self._midi_queue.append(event)
            line = {"at": time.strftime("%H:%M:%S"), "input": name, "text": midi.told(event), "of": (name, *event[:2], event[2] if event[0] != "bend" else 0)}
            last = self._midi_heard[-1] if self._midi_heard else None
            if last and last["of"] == line["of"] and event[0] in ("cc", "bend"):
                self._midi_heard[-1] = line    # a fader on its way: one line
            else:
                self._midi_heard.append(line)

    def _hear_timecode(self, said, source, now):
        place = timecode.seconds(*said) if isinstance(said, list) and len(said) == 5 and all(isinstance(part, int) for part in said) else None
        if place is not None:
            self._timecode.heard(place, said[4], source, now)

    def _learn_midi(self, event):
        """A button pressed, or a fader moved some way, for whoever waits to learn which it is."""
        asked = self._learned
        if not asked or not asked.get("midi") or asked.get("slot"):
            return
        message, number, value = event[0], event[2] if event[0] != "bend" else 0, event[-1]
        if asked["midi"] == "midi":
            found = message == "program" or message in ("note", "cc") and value >= (1 if message == "note" else 64)
        else:
            first = asked["first"].setdefault(event[:-1], value)
            found = message in ("cc", "bend") and abs(value - first) >= (1000 if message == "bend" else 8)
        if found:
            asked["slot"] = {"message": message, "channel": event[1], "number": number}

    def _followed(self, path):
        """What is kept of a show's timeline for following timecode, read again only when its file has changed."""
        try:
            stamp = os.stat(self._cues_path(path)).st_mtime_ns if path else None
        except OSError:
            stamp = None
        if stamp is None:
            self._follow = None
        elif not self._follow or self._follow["of"] != (path, stamp):
            kept = self._cue_file(path)
            self._follow = {"of": (path, stamp), "follow": kept["timeline"]["follow"], "from": timecode.parse(kept["timeline"]["follow_from"]), "length": None}
        return self._follow

    def _follow_timecode(self, show, followed):
        """Has the timeline of the show that is open keep to the timecode: it plays while that runs, from
        the place that belongs to it, and pauses when it stops. Its sound is left to whoever sends the
        timecode. Stopped by hand, it waits until the timecode has stopped and starts again."""
        if self._timecode.at(time.monotonic()) is None:
            self._follow_held = False
        if not show or not followed or not followed["follow"]:
            return
        with self._cue_lock, self._handed_over():
            run = self._cue_run
            mine = run if run and run["show"] == show and run["timeline"] and run["player"].is_alive() else None
            now = time.monotonic()
            place = self._timecode.at(now)
            if place is None or self._follow_held:
                if mine and mine.get("following"):
                    mine["following"] = False
                    if place is None:
                        mine["player"].ask("pause")
                return
            start = timecode.seconds(*followed["from"], self._timecode.rate)
            at = place - (start if start is not None else timecode.seconds(*followed["from"][:3], 0, self._timecode.rate))
            if mine is None:
                path = self._show_path(show)
                if followed["length"] is None:
                    followed["length"] = self._timeline_facts(self._cue_file(path))["length"]
                if not 0 <= at < followed["length"]:
                    return
                self.play_stop()
                self._stop_cues(handing_over=True)
                kept = self._cue_file(path)
                tape = timeline.Timeline(self._rig_slots(path), self._cues_in_play(path, kept), self._scene_levels(path, kept), kept["timeline"]["marks"], followed["length"])
                at += time.monotonic() - now    # reading the rig took a moment
                tape.play(min(at, followed["length"]), time.monotonic())
                self._start_player(show, tape, plays_timeline=True)["following"] = True
                return
            state = mine["player"].state()
            here = state["timeline"]
            at += time.monotonic() - now
            if not 0 <= at < here["length"]:
                if at < 0 and here["playing"]:
                    mine["player"].ask("pause")
                return
            if not mine.get("following"):
                self._hush(mine)
                mine["following"] = True
            if not here["playing"]:
                mine["player"].ask("play", at)
            elif abs(here["at"] - at) > 0.5:
                mine["player"].ask("seek", at)
            elif abs(here["at"] - at) > 0.03:
                mine["player"].ask("nudge", at)

    def learn_midi(self, kind, seconds=10.0):
        """Waits until a button of a MIDI controller is pressed ("midi") or a fader moved ("midi_fader"), and says which."""
        if not self._midi:
            raise Problem("Receive MIDI is off. See Connections.")
        self._midi_queue.clear()
        return self._learn({"until": time.monotonic() + seconds, "midi": kind, "first": {}}, seconds)

    def learn_slot(self, seconds=10.0):
        """Waits until a slot of the console's DMX moves far, and says which: for setting up a rule by
        moving its fader. {"universe", "slot"}, or None if none did."""
        if not self._relay_running():
            raise Problem("Openviz is not receiving the console's DMX. See DMX Input.")
        found = self._learn({"until": time.monotonic() + seconds}, seconds)
        return {"universe": found[0], "slot": found[1]} if found else None

    def _learn(self, asked, seconds):
        self._learned = asked
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end:
                if not self._rules_allowed:
                    self.logic_step(time.monotonic())    # nobody else takes the steps
                if asked.get("slot"):
                    return asked["slot"]
                time.sleep(0.05)
        finally:
            self._learned = None
        return None

    # What phones and tablets see (remote.py): the panel of the show that is open, and nothing else.

    def remote_apply(self, new_code=False):
        """Starts, stops or restarts the panel's page to match the settings; makes its passcode when there is none."""
        with self._lock:
            settings = self.settings()
            if settings["remote"] and (new_code or not settings["remote_code"]):
                settings = self.update_settings({"remote_code": f"{secrets.randbelow(1000000):06d}"})
            wanted = settings["remote"] and self._remote_allowed
            panel = self._remote
            if panel and (not wanted or panel.port != settings["remote_port"] or panel.code != settings["remote_code"]):
                panel.stop()
                self._remote = panel = None
            if wanted and not panel:
                self._remote = remote.RemotePanel(self, settings["remote_port"], settings["remote_code"]).start()
        return self.remote_state()

    def remote_state(self):
        settings = self.settings()
        panel = self._remote
        return {"on": settings["remote"], "port": settings["remote_port"], "code": settings["remote_code"] if settings["remote"] else "", "running": bool(panel and panel.running),
                "trouble": panel.trouble if panel else "", "addresses": [f"http://{address}:{settings['remote_port']}" for address in local_addresses() if not address.startswith("127.")],
                "devices": panel.devices() if panel else []}

    def remote_panel(self):
        """The panel as a phone gets it: the show that is open, its controls and how they stand."""
        show = self._rules_show()
        if not show:
            return {"show": None, "controls": []}
        state = self.control_state(show)
        return {"show": show[:-4], "watching": state["watching"],
                "controls": [{"id": row["id"], "kind": row["kind"], "label": row["label"] or control.ACTIONS[row["action"]][0], "colour": row["colour"], "state": state["controls"].get(row["id"])}
                             for row in self._control_file(self._show_path(show))["controls"]]}

    def remote_press(self, ident, level=None):
        show = self._rules_show()
        if not show:
            raise Problem("No show is open.", code="not_running")
        self.press(show, ident, level)
        return self.remote_panel()

    def stored_views(self, name):
        """Which of 1 to 9 a show has a view stored under (the visualizer keeps them beside the show)."""
        try:
            with open(self._show_path(name)[:-4] + ".views.txt", encoding="utf-8", errors="replace") as handle:
                return sorted({int(line.split()[0]) for line in handle if line.split() and line.split()[0].isdigit() and 1 <= int(line.split()[0]) <= 9})
        except (OSError, Problem):
            return []

    def stop(self):
        self.play_stop()    # nothing to play to once the visualizer is closed
        run = self._run
        if run and run["process"].poll() is None:
            run["stopped"] = True    # ended from here, whatever exit code that leaves
            run["process"].terminate()
            try:
                run["process"].wait(timeout=8)
            except subprocess.TimeoutExpired:
                run["process"].kill()
                run["process"].wait(timeout=8)
            render = run.get("render")
            if render and os.path.exists(render["out"] + ".part"):
                os.remove(render["out"] + ".part")    # a render stopped half-way leaves no half a movie
        return self.run_state()

    # ------------------------------------------------------------------------------------- DMX

    def dmx_check(self, seconds=2.0, port=None):
        """Listens the way the visualizer will and reports which universes have data arriving."""
        seen = self._monitor() if port is None else None
        if seen is not None:
            # Openviz is receiving already: say what it sees, without opening the port a second time.
            rows = [{"universe": row["universe"], "packets": 0, "rate": row["rate"], "slots_in_use": row["slots_in_use"],
                     "sources": [source["address"] for source in row["sources"]]} for row in seen["universes"]]
            return {"protocol": seen["protocol"], "address": seen["interface"], "seconds": 0.5, "universes": rows, "other_packets": seen["other"]}
        with self._lock:
            if self._run and self._run["process"].poll() is None:
                raise Problem("Close Unreal first: it is using the DMX port.", code="running")
        settings = self.settings()
        protocol = settings["protocol"]
        seconds = max(0.2, min(float(seconds), 10.0))
        port = port or (verify_capture.ARTNET_PORT if protocol == "artnet" else verify_capture.SACN_PORT)
        # sACN is sent to one multicast group per universe; a receiver has to ask for each. Asked
        # for here: every universe a show in the library uses, and no fewer than the first 64.
        highest = max([64] + [row.get("universes", 0) for row in self.shows()])
        groups = [f"239.255.{u >> 8}.{u & 255}" for u in range(1, min(highest, 512) + 1)] if protocol == "sacn" else []
        try:
            # The wildcard address, so broadcast and unicast both arrive, as they will for Unreal.
            sock = verify_capture.open_receiver(port, bind="", multicast_groups=groups, interface=settings["dmx_address"])
        except OSError as error:
            raise Problem(f"This computer's {'Art-Net' if protocol == 'artnet' else 'sACN'} port ({port}) cannot be opened: {error}. "
                          "Another program may be holding it, or the address under Network Interface on is not one of this computer's.",
                          code="port_busy") from None
        seen = {}
        other = 0
        deadline = time.monotonic() + seconds
        try:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                if not select.select([sock], [], [], min(left, 0.1))[0]:
                    continue
                while True:
                    try:
                        data, source = sock.recvfrom(2048)
                    except BlockingIOError:
                        break
                    found = dmx_record.levels_of(protocol, data)    # as a fixture would read it
                    if not found:
                        other += 1    # ArtPoll, sync and so on: traffic, but not levels
                        continue
                    row = seen.setdefault(found[0], {"universe": found[0], "packets": 0, "sources": [], "slots_in_use": 0})
                    row["packets"] += 1
                    if source[0] not in row["sources"]:
                        row["sources"].append(source[0])
                    row["slots_in_use"] = sum(1 for level in found[1] if level)
        finally:
            sock.close()
        universes = [dict(row, rate=round(row["packets"] / seconds, 1)) for row in sorted(seen.values(), key=lambda row: row["universe"])]
        return {"protocol": protocol, "address": settings["dmx_address"], "seconds": seconds, "universes": universes, "other_packets": other}

    # ------------------------------------------------------------------- recording and playback

    def record_start(self, seconds=600.0, port=None):
        """Starts recording the DMX that arrives, as the visualizer would receive it."""
        settings = self.settings()
        protocol = settings["protocol"]
        if port is None and self._relay_running():
            # The relay sees everything that is passed to the visualizer: it keeps the recording,
            # whether or not a show is open.
            with self._lock:
                if self._relay_take:
                    raise Problem("A recording is already in progress.", code="recording")
                os.makedirs(self.recordings_dir, exist_ok=True)
                self._relay_take = os.path.join(self.recordings_dir, f"{time.strftime('%Y-%m-%d %H%M%S')}.dmxrec")
                number = 2
                while os.path.exists(self._relay_take):
                    self._relay_take = os.path.join(self.recordings_dir, f"{time.strftime('%Y-%m-%d %H%M%S')} ({number}).dmxrec")
                    number += 1
                self._relay_take_started = time.time()
            self._order(record=self._relay_take)
            return self.record_state()
        with self._lock:
            if self._recorder and self._recorder.is_alive():
                raise Problem("A recording is already in progress.", code="recording")
            if protocol == "artnet" and port is None and self._run and self._run["process"].poll() is None:
                # sACN is multicast and reaches every listener; Art-Net to this computer reaches only one.
                raise Problem("Close Unreal first: while it is open, Art-Net sent to this computer goes to it and not to a recording.", code="running")
            port = port or (verify_capture.ARTNET_PORT if protocol == "artnet" else verify_capture.SACN_PORT)
            highest = max([64] + [row.get("universes", 0) for row in self.shows()])
            groups = [f"239.255.{u >> 8}.{u & 255}" for u in range(1, min(highest, 512) + 1)] if protocol == "sacn" else []
            try:
                sock = verify_capture.open_receiver(port, bind="", multicast_groups=groups, interface=settings["dmx_address"])
            except OSError as error:
                raise Problem(f"This computer's {'Art-Net' if protocol == 'artnet' else 'sACN'} port ({port}) cannot be opened: {error}.",
                              code="port_busy") from None
            os.makedirs(self.recordings_dir, exist_ok=True)
            path = os.path.join(self.recordings_dir, f"{time.strftime('%Y-%m-%d %H%M%S')}.dmxrec")
            number = 2
            while os.path.exists(path):    # two within one second
                path = os.path.join(self.recordings_dir, f"{time.strftime('%Y-%m-%d %H%M%S')} ({number}).dmxrec")
                number += 1
            self._recorder = dmx_record.Recorder(sock, protocol, path, max(1.0, min(float(seconds), dmx_record.LONGEST)))
            self._recorder.start()
        return self.record_state()

    def record_stop(self):
        take = self._relay_take
        if take:
            self._order(record=None)
            deadline = time.time() + 5    # the relay finishes the file when it next reads its orders
            while not os.path.exists(take) and time.time() < deadline and self._relay_running():
                time.sleep(0.05)
            self._relay_take = None
            if not os.path.exists(take):
                raise Problem("The recording could not be saved: Openviz's DMX receiver did not finish it.")
            facts = dmx_record.summary(take)
            return {"recording": False, "saved": os.path.basename(take), "seconds": facts["seconds"], "universes": facts["universes"],
                    "frames": facts["frames"]}
        with self._lock:
            recorder = self._recorder
        if not recorder:
            return {"recording": False}
        recorder.stop()
        with self._lock:
            self._recorder = None
        if recorder.error:
            raise Problem(f"The recording could not be saved: {recorder.error}")
        return {"recording": False, "saved": os.path.basename(recorder.path), "seconds": round(recorder.seconds(), 1),
                "universes": len(recorder.universes), "frames": recorder.frames}

    def record_state(self):
        recorder = self._recorder
        state = {"recording": bool(recorder and recorder.is_alive())}
        if self._relay_take:
            seen = self._monitor() or {}
            taking = seen.get("recording") or {}
            state.update(recording=True, name=os.path.basename(self._relay_take), seconds=taking.get("seconds", round(time.time() - self._relay_take_started, 1)),
                         universes=taking.get("universes", 0), frames=taking.get("frames", 0), limit=dmx_record.LONGEST)
        if recorder:
            state.update(name=os.path.basename(recorder.path), seconds=round(recorder.seconds(), 1), universes=len(recorder.universes),
                         frames=recorder.frames, limit=recorder.limit)
        player = self._player
        state["playing"] = self._playing if player and player.is_alive() else ""
        if state["playing"]:
            state.update(position=round(player.position, 1), length=round(player.length, 1), rounds=player.rounds)
        return state

    def recordings(self):
        """The recordings in the library, newest first, with how long each is and what it holds."""
        rows = []
        try:
            names = sorted(os.listdir(self.recordings_dir), reverse=True)
        except OSError:
            names = []
        for name in names:
            path = os.path.join(self.recordings_dir, name)
            if not name.endswith(".dmxrec") or not os.path.isfile(path):
                continue
            stat = os.stat(path)
            known = self._takes.get(path)
            if not known or known[:2] != (stat.st_mtime, stat.st_size):
                try:
                    facts = dmx_record.summary(path)
                except (OSError, ValueError):
                    facts = {"error": "this is not a recording Openviz can read"}
                known = (stat.st_mtime, stat.st_size, facts)
                self._takes[path] = known
            rows.append(dict(known[2], name=name, size=stat.st_size))
        return rows

    def trim_recording(self, name, start, end):
        """Keeps a part of a recording as a recording of its own, `start` to `end` seconds: the
        chorus of a song, say, to render. The recording itself is left as it is."""
        if not isinstance(name, str) or os.path.basename(name) != name or not name.endswith(".dmxrec"):
            raise Problem("That recording is not in the library.")
        path = os.path.join(self.recordings_dir, name)
        if not os.path.isfile(path):
            raise Problem(f"{name} is no longer in the library.")
        for value in (start, end):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value < 0:
                raise Problem("The start and the end are numbers of seconds, 0 or more.")
        if end <= start:
            raise Problem("The end must come after the start.")
        stem = name[:-len(".dmxrec")]
        target = os.path.join(self.recordings_dir, f"{stem} {start:g}-{end:g}s.dmxrec")
        try:
            facts = dmx_record.trim(path, target, float(start), float(end))
        except (OSError, ValueError) as error:
            raise Problem(f"The part could not be kept: {error}") from None
        return dict(facts, name=os.path.basename(target))

    def combine_recordings(self, first, second, offset=0.0):
        """Two recordings played together, as a recording of its own: `second` starting `offset`
        seconds after `first`, the higher level winning where both drive a slot. For a console's
        recording and a media server's pixels, say, recorded apart. Both are left as they are."""
        paths = []
        for name in (first, second):
            if not isinstance(name, str) or os.path.basename(name) != name or not name.endswith(".dmxrec"):
                raise Problem("That recording is not in the library.")
            path = os.path.join(self.recordings_dir, name)
            if not os.path.isfile(path):
                raise Problem(f"{name} is no longer in the library.")
            paths.append(path)
        if first == second:
            raise Problem("Choose another recording to play with this one.")
        if isinstance(offset, bool) or not isinstance(offset, (int, float)) or offset != offset or abs(offset) > dmx_record.LONGEST:
            raise Problem("The offset is a number of seconds.")
        stem = f"{first[:-len('.dmxrec')]} + {second[:-len('.dmxrec')]}"[:150]
        target, number = os.path.join(self.recordings_dir, stem + ".dmxrec"), 2
        while os.path.exists(target):
            target, number = os.path.join(self.recordings_dir, f"{stem} {number}.dmxrec"), number + 1
        try:
            facts = dmx_record.combine(paths[0], paths[1], target, float(offset))
        except (OSError, ValueError) as error:
            raise Problem(f"The recordings could not be combined: {error}") from None
        return dict(facts, name=os.path.basename(target))

    def play_start(self, name, loop=True, to=None):
        """Plays a recording to the visualizer, as Art-Net, the way a console would send it."""
        if not isinstance(name, str) or os.path.basename(name) != name or not name.endswith(".dmxrec"):
            raise Problem("That recording is not in the library.")
        path = os.path.join(self.recordings_dir, name)
        if not os.path.isfile(path):
            raise Problem(f"{name} is no longer in the library.")
        self.play_stop()
        self._stop_cues()
        to = to or self._visualizer_address()
        try:
            player = dmx_record.Player(path, to, loop=bool(loop))
        except (OSError, ValueError) as error:
            raise Problem(f"{name} cannot be played: {error}") from None
        if not player.records:
            raise Problem(f"{name} is empty: nothing arrived while it was recorded.")
        with self._lock:
            self._player = player
            self._playing = name
        self._settle_hold()
        player.start()
        return self.record_state()

    def _visualizer_address(self):
        """Where the visualizer listens for Art-Net: behind Openviz's relay, on this computer only."""
        settings = self.settings()
        behind = settings["protocol"] == "sacn" or (self.relay_enabled and self.relay_possible(settings))
        return "127.0.0.1" if behind else settings["dmx_address"], verify_capture.ARTNET_PORT

    # ------------------------------------------------------------------- DMX output, to the real rig
    #
    # While it is on, what the visualizer is shown of a show's cues and timeline goes to the rig as well
    # (dmx_out.py). It is switched on in Openviz's own window only: not by rules, OSC, phones or the
    # schedule, though cues they start go out while it is on. The master and the blackout are over both.

    _own_dmx = None    # what the relay is to know Openviz's own DMX by

    def _make_output(self, settings):
        """The way out as the settings have it. The tests' and the scratch copy's have one of their own, on this computer alone."""
        if not self._output_allowed:
            raise Problem("This copy of Openviz does not send DMX.")
        return dmx_out.Output(settings["output_protocol"], settings["output_address"], dmx_out.read_universes(settings["output_universes"]), dmx_out.read_receivers(settings["output_to"]),
                              settings["output_priority"], uuid.UUID(settings["output_uuid"]), "Openviz", oslayer.broadcast_address(settings["output_address"]))

    def _open_output(self):
        """Opens the way out, in the place of the one there is. If it cannot be opened, it is off and says why."""
        settings = self.settings()
        try:
            if not settings["output_address"]:
                raise Problem("Choose the network the rig is on first.")
            if not settings["output_uuid"]:
                settings = self.update_settings({"output_uuid": str(uuid.uuid4())})
            output = self._make_output(settings)
        except (dmx_out.OutputError, Problem) as error:
            self._set_output(None)
            self._output_trouble = str(error)
            raise Problem(str(error)) from None
        self._output_trouble = ""
        self._own_dmx = {"source": output.cid.hex(), "address": output.interface, "port": output.own_port}
        self._settle_hold()    # the relay hears of it before anything is sent
        self._set_output(output)

    def _set_output(self, output):
        with self._cue_lock:
            before, self._output = self._output, output
            run = self._cue_run
            if run:
                run["player"].set_output(output)
        if before:
            before.close()

    def output_switch(self, on):
        """DMX Output on or off. Off ends what is being sent at once; the cues go on in the visualizer."""
        if not isinstance(on, bool):
            raise Problem("DMX Output is on or off.")
        if on and not self._output:
            self._open_output()
        elif not on:
            self._output_trouble = ""
            self._set_output(None)
        return self.output_state()

    def _output_brief(self):
        output = self._output
        return {"on": bool(output), "sending": output.sending() if output else [], "blackout": self._grade.blackout, "master": self._grade.master,
                "trouble": self._output_trouble or (output.trouble if output else "")}

    def output_state(self):
        """DMX Output for the page: whether it is on, what goes out, and who else sends the same universes."""
        settings, output = self.settings(), self._output
        chosen = frozenset(dmx_out.read_universes(settings["output_universes"]))
        sending = output.sending() if output else []
        others = []
        if settings["output_protocol"] == settings["protocol"]:    # what the receiving side can hear of
            for row in (self._monitor() or {}).get("universes", []):
                if row["universe"] in sending if sending else not chosen or row["universe"] in chosen:
                    top = max((source["priority"] for source in row["sources"] if source["priority"] is not None), default=None)
                    others.append({"universe": row["universe"], "sources": [source["name"] or source["address"] for source in row["sources"]], "priority": top,
                                   "say": "both" if top is None or top == settings["output_priority"] else "console" if top > settings["output_priority"] else "openviz"})
        run = self.cue_state()
        return dict(self._output_brief(), sent=output.sent if output else 0, others=others, hears=settings["output_protocol"] == settings["protocol"] and self._relay_running(),
                    show=run["show"], networks=[address for address in local_addresses() if not address.startswith("127.")])

    def grade(self, changes):
        """The master (0 to 1) and the blackout over a show's cues, in the visualizer and on the rig."""
        if not isinstance(changes, dict) or not changes or set(changes) - {"master", "blackout"}:
            raise Problem("There is a master and a blackout over the cues.")
        if "blackout" in changes and not isinstance(changes["blackout"], bool):
            raise Problem("Blackout is on or off.")
        master = changes.get("master", self._grade.master)
        if isinstance(master, bool) or not isinstance(master, (int, float)) or not 0 <= master <= 1:
            raise Problem("The master is between 0% and 100%.")
        self._grade.master, self._grade.blackout = float(master), changes.get("blackout", self._grade.blackout)
        return self.cue_state()

    def _settle_hold(self):
        """While Openviz itself plays to the visualizer (cues, or a recording), the console's DMX is
        held back at the relay, or the two would take turns on every universe; then it goes through again."""
        if not self._relay_running():
            return
        player, cues = self._player, self._cue_run
        playing = bool(player and not player._halt.is_set()) or bool(cues and not cues["player"]._halt.is_set() and not cues.get("over"))
        self._order(hold_back=os.getpid() if playing else None, own=self._own_dmx)

    def play_stop(self):
        with self._lock:
            player, self._player, self._playing = self._player, None, ""
        if player and player.is_alive():
            player.stop()
        self._settle_hold()
        return self.record_state()

    # ---------------------------------------------------------------------------- scenes and cues

    @staticmethod
    def _cues_path(mvr_path):
        return mvr_path[:-4] + ".cues.json"    # a show's scenes, cues and schedule (show_control.py)

    @staticmethod
    def _levels_path(mvr_path):
        return mvr_path[:-4] + ".levels.json"    # and the levels its scenes speak of

    def _cue_file(self, mvr_path):
        try:
            with open(self._cues_path(mvr_path), encoding="utf-8") as handle:
                said = json.load(handle)
        except (OSError, ValueError):
            said = None
        kept = show_control.read_file(said)
        kept["timeline"] = timeline.read(said.get("timeline") if isinstance(said, dict) else None, {cue["id"] for cue in kept["cues"]})
        return kept

    def _write_cues(self, mvr_path, kept):
        """Keeps the list, and has cues that are running go on by it as it now is."""
        kept["cues"].sort(key=lambda cue: cue["number"])
        target = self._cues_path(mvr_path)
        kept["timeline"]["marks"].sort(key=lambda mark: mark["at"])
        if kept["scenes"] or kept["cues"] or kept["schedule"] or kept["loop"] or kept["timeline"] != timeline.empty():
            with open(target + ".part", "w", encoding="utf-8") as handle:
                json.dump(kept, handle, indent=1)
            os.replace(target + ".part", target)
        elif os.path.exists(target):
            os.remove(target)
        run = self._cue_run
        if run and run["show"] == os.path.basename(mvr_path) and run["player"].is_alive():
            if run["timeline"]:
                run["player"].ask("set_timeline", self._cues_in_play(mvr_path, kept), self._scene_levels(mvr_path, kept), kept["timeline"]["marks"], self._timeline_facts(kept)["length"])
            else:
                run["player"].ask("set_cues", self._cues_in_play(mvr_path, kept), self._scene_levels(mvr_path, kept), kept["loop"])

    def _scene_levels(self, mvr_path, kept):
        """{scene id: {universe: levels}} for the scenes the cues use."""
        store = show_control.read_store(self._levels_path(mvr_path))
        used = {cue["scene"] for cue in kept["cues"]} | {cue["effect"]["scene"] for cue in kept["cues"] if cue["effect"]}
        return {scene["id"]: show_control.unpack_levels(store.get(scene["levels"], {})) for scene in kept["scenes"] if scene["id"] in used}

    ROUNDS_KEPT = 200    # rounds of ready-made effects kept in memory, the longest unused let go first

    def _cues_in_play(self, mvr_path, kept):
        """The cues as they are played: those with ready-made effects with what the core makes of these for their looks
        ("rounds", show_control.read_rounds). Worked out once for each look, effect and state of the rig."""
        wanted = [cue for cue in kept["cues"] if cue["effects"]]
        if not wanted:
            return kept["cues"]
        rig = [mvr_path] + [os.path.getmtime(file) if os.path.exists(file) else 0 for file in (mvr_path, mvr_path[:-4] + ".edits.xml", mvr_path[:-4] + ".types.xml")]
        levels_of = {scene["id"]: scene["levels"] for scene in kept["scenes"]}
        groups = {row["id"]: row["uuids"] for row in self._group_list(mvr_path)}
        keys, asked, looks = {}, [], None
        for cue in wanted:
            for index, move in enumerate(cue["effects"]):
                who = "*" if not move["who"] else ",".join(groups.get(move["who"][6:], [])) if move["who"].startswith("group:") else move["who"]
                key = json.dumps([rig, levels_of.get(cue["scene"]), move["kind"], move["size"], move["colour"], move["mirrored"], who])
                keys[cue["id"], index] = key
                if key in self._rounds:
                    self._rounds.move_to_end(key)
                elif key not in [entry[0] for entry in asked]:
                    asked.append((key, cue["scene"], move, who))
        if asked:
            looks = self._scene_levels(mvr_path, kept)
            lines = []
            for at, (key, scene, move, who) in enumerate(asked):
                self._rounds[key] = []
                if not who:
                    continue    # a group that is gone, or empty
                lines += ["look"] + [f"{universe} {bytes(levels).hex()}" for universe, levels in looks.get(scene, {}).items()]
                lines.append("\t".join(["effect", str(at), move["kind"], f"{move['size']:g}", ",".join(f"{part:.5f}" for part in show_control.linear(move["colour"])), str(int(move["mirrored"])), who]))
            try:
                done = subprocess.run([self.inspector, "--effects", mvr_path, self.fixtures_dir], input="\n".join(lines) + "\n", capture_output=True, text=True, errors="replace", timeout=120)
            except (OSError, subprocess.TimeoutExpired) as error:
                done = None
                print(f"The effects could not be worked out: {error}", flush=True)
            if not done or done.returncode != 0:
                for key, *_ in asked:
                    self._rounds.pop(key, None)    # asked again next time
                raise Problem("The cues' effects could not be worked out: the show's fixtures could not be read.")
            for at, tracks in show_control.read_rounds(done.stdout).items():
                self._rounds[asked[int(at)][0]] = tracks
            while len(self._rounds) > max(self.ROUNDS_KEPT, len(keys)):
                self._rounds.popitem(last=False)
        return [dict(cue, rounds=[self._rounds[keys[cue["id"], index]] for index in range(len(cue["effects"]))],
                     rounds_of=[keys[cue["id"], index] for index in range(len(cue["effects"]))]) if cue["effects"] else cue for cue in kept["cues"]]

    def _rig_slots(self, mvr_path):
        """What the core says of the slots of a show's rig: which fade, and what they hold at rest."""
        try:
            done = subprocess.run([self.inspector, "--channels", mvr_path, self.fixtures_dir], capture_output=True, text=True, errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise Problem(f"The show's fixtures could not be read: {error}") from None
        if done.returncode != 0:
            raise Problem("The show's fixtures could not be read.")
        return show_control.Rig(done.stdout)

    def _live_levels(self):
        """The levels that are arriving at this moment, {universe: levels}, from the relay."""
        if not self._relay_running():
            raise Problem("Openviz is not receiving the console's DMX: see DMX Input.")
        os.makedirs(self.logs_dir, exist_ok=True)
        path = os.path.join(self.logs_dir, f"capture-{secrets.token_hex(6)}.dmxrec")
        self._order(capture=path)
        deadline = time.monotonic() + 3.0
        while not os.path.exists(path) and time.monotonic() < deadline:
            time.sleep(0.02)
        self._order(capture=None)
        try:
            return {universe: levels for _, universe, levels in dmx_record.read(path)}
        except (OSError, ValueError):
            raise Problem("The levels could not be captured: Openviz's DMX receiver did not answer.") from None
        finally:
            if os.path.exists(path):
                os.remove(path)

    def _look(self, mvr_path, fields):
        """The levels a scene is made of, and where they are from, in words: "live" (what the
        console sends now), "recording" (one of the library's at a time), "full" (every fixture at
        its defaults with its dimmers full) or "dark" (at its defaults)."""
        kind = fields.get("kind")
        if kind == "live":
            levels = self._live_levels()
            if not levels:
                raise Problem("Nothing is arriving from the console at the moment.")
            return levels, f"Console, {time.strftime('%Y-%m-%d %H:%M')}"
        if kind == "recording":
            name, seconds = fields.get("recording"), fields.get("seconds", 0)
            if not isinstance(name, str) or os.path.basename(name) != name or not name.endswith(".dmxrec") or not os.path.isfile(os.path.join(self.recordings_dir, name)):
                raise Problem("Choose one of the recordings.")
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 <= seconds <= dmx_record.LONGEST:
                raise Problem("The time in the recording is a number of seconds.")
            levels = {}
            try:
                for at, universe, data in dmx_record.read(os.path.join(self.recordings_dir, name)):
                    if at > seconds and levels:
                        break
                    levels[universe] = data
            except (OSError, ValueError) as error:
                raise Problem(f"The recording cannot be read: {error}") from None
            if not levels:
                raise Problem("That recording is empty.")
            return levels, f"{name[:-len('.dmxrec')]}, {seconds:g} s"[:80]
        if kind in ("full", "dark"):
            rig = self._rig_slots(mvr_path)
            levels = rig.full if kind == "full" else rig.home
            if not levels:
                raise Problem("No fixture of this show has a type and an address yet.")
            return levels, "Every dimmer full" if kind == "full" else "Every fixture at rest"
        if kind == "levels":    # built on the Stage tab, fixture by fixture
            levels = {universe: data.ljust(512, b"\0") for universe, data in self.levels_from(fields.get("levels")).items() if data}
            if not levels:
                raise Problem("There is nothing in this look yet.")
            return levels, f"Built on the Stage, {time.strftime('%Y-%m-%d %H:%M')}"
        raise Problem("A scene comes from the console, a recording, or the rig at full or dark.")

    def cues(self, name):
        """A show's scenes, cues and schedule, and how its cues are doing."""
        path = self._show_path(name)
        kept = self._cue_file(path)
        store = show_control.read_store(self._levels_path(path))
        scenes = []
        for scene in kept["scenes"]:
            packed = store.get(scene["levels"], {})
            scenes.append({"id": scene["id"], "name": scene["name"], "from": scene["from"], "universes": len(packed),
                           "trouble": "" if packed else "its levels are missing", "used": [cue["number"] for cue in kept["cues"] if scene["id"] in (cue["scene"], (cue["effect"] or {}).get("scene"))]})
        recordings = [{"name": row["name"], "seconds": row["seconds"]} for row in self.recordings() if not row.get("error") and row.get("frames")]
        return {"name": name, "scenes": scenes, "cues": kept["cues"], "loop": kept["loop"], "schedule": kept["schedule"], "recordings": recordings,
                "timeline": dict(kept["timeline"], **self._timeline_facts(kept)), "views": self.stored_views(name), "screens": self._screen_choices(name),
                "moves": [dict(move, kind=kind) for kind, move in show_control.MOVES.items()],
                "types": [{"value": f"type:{row['spec']}", "label": row["name"]} for row in self._types(path) if row["fixtures"]] if kept["cues"] else [],
                "actions": [{"key": key, "label": control.ACTIONS[key][0], "kind": control.ACTIONS[key][1], "names": control.ACTIONS[key][2], "group": control.ACTIONS[key][3]} for key in timeline.ACTIONS],
                "choices": {"group": [{"value": row["id"], "label": row["name"]} for row in self._group_list(path)], "layer": [{"value": row["name"], "label": row["name"]} for row in self._summary(path).get("layer_list", [])], "follow": self.performers(name)},
                "run": self.cue_state(), "live": self._relay_running(), "scheduled": self._schedule_said, "sun": self._sun_today()}

    def _bar_cues(self, name):
        """For the status bar while a show is watched: what its cues are at and what Go brings, or None if it has none."""
        path = os.path.join(self.shows_dir, name)
        if not os.path.exists(self._cues_path(path)):
            return None
        kept = self._cue_file(path)
        if not kept["cues"]:
            return None
        names = {scene["id"]: scene["name"] for scene in kept["scenes"]}
        said = {cue["id"]: f"{cue['number']:g} {cue['name'] or names[cue['scene']]}" for cue in kept["cues"]}
        state = self.cue_state()
        if state["show"] != name:
            return {"running": False, "now": "", "next": said[kept["cues"][0]["id"]]}
        if "timeline" in state:
            return {"running": True, "now": "releasing" if state["releasing"] else said.get(state["cue"], ""), "next": "", "timeline": state["timeline"]}
        return {"running": True, "now": "releasing" if state["releasing"] else said.get(state["cue"], ""), "next": said.get(state["next"], "")}

    def cue_state(self):
        """The cues that are running, for the page: {"show", "cue", "next", "faded", ...}, or {"show": None}; and the
        master over them, the blackout, and whether they go to the real rig."""
        run = self._cue_run
        over = {"master": self._grade.master, "blackout": self._grade.blackout, "output": bool(self._output)}
        if not run or not run["player"].is_alive():
            return {"show": None, **over}
        return dict(run["player"].state(), show=run["show"], **over)

    def _change_cues(self, name, change):
        """Runs `change` on what is kept of a show's cues and keeps it again; what is wrong is said in the page's words."""
        path = self._show_path(name)
        with self._lock:
            kept = self._cue_file(path)
            try:
                made = change(path, kept)
            except show_control.CueError as error:
                raise Problem(str(error)) from None
            self._write_cues(path, kept)
        return dict(self.cues(name), **({"made": made} if made else {}))

    @staticmethod
    def _entry(rows, ident, what):
        found = next((row for row in rows if row["id"] == ident), None)
        if found is None:
            raise Problem(f"That {what} is no longer in the show.")
        return found

    def add_scene(self, name, fields):
        """Keeps a look as a scene of the show (see _look). Its levels are taken before anything is locked: capturing takes a moment."""
        path = self._show_path(name)
        if not isinstance(fields, dict) or set(fields) - {"kind", "name", "recording", "seconds", "levels"}:
            raise Problem("A scene has a name and a source.")
        levels, said = self._look(path, fields)

        def change(path, kept):
            if len(kept["scenes"]) >= show_control.MOST_SCENES:
                raise Problem(f"A show can have up to {show_control.MOST_SCENES} scenes.")
            ident = show_control.next_id(kept["scenes"], "scene")
            called = fields.get("name") or {"full": "All On", "dark": "Dark"}.get(fields["kind"]) or f"Scene {ident.split('-')[1]}"
            key = show_control.keep_levels(self._levels_path(path), levels, [scene["levels"] for scene in kept["scenes"]])
            kept["scenes"].append({"id": ident, "name": show_control._name(called, "Scene names"), "from": said, "levels": key})
            return ident
        return self._change_cues(name, change)

    def set_scene(self, name, ident, changes):
        """Renames a scene, or with a "kind" gives it other levels: the console's as they are now, say."""
        path = self._show_path(name)
        if not isinstance(changes, dict) or not changes or set(changes) - {"kind", "name", "recording", "seconds", "levels"}:
            raise Problem("A scene has a name and a source.")
        self._entry(self._cue_file(path)["scenes"], ident, "scene")
        look = self._look(path, changes) if "kind" in changes else None

        def change(path, kept):
            scene = self._entry(kept["scenes"], ident, "scene")
            if "name" in changes:
                scene["name"] = show_control._name(changes["name"], "Scene names")
            if look:
                scene["levels"] = show_control.keep_levels(self._levels_path(path), look[0], [row["levels"] for row in kept["scenes"]])
                scene["from"] = look[1]
        return self._change_cues(name, change)

    def remove_scene(self, name, ident):
        def change(path, kept):
            scene = self._entry(kept["scenes"], ident, "scene")
            used = [f"{cue['number']:g}" for cue in kept["cues"] if ident in (cue["scene"], (cue["effect"] or {}).get("scene"))]
            if used:
                raise Problem(f"{scene['name']} is used by cue{'' if len(used) == 1 else 's'} {', '.join(used)}: remove {'it' if len(used) == 1 else 'them'} or choose another scene there first.")
            kept["scenes"].remove(scene)
        return self._change_cues(name, change)

    def add_cue(self, name, fields):
        """Adds a cue for a scene, after the last one unless it has a number of its own."""
        def change(path, kept):
            if not isinstance(fields, dict) or set(fields) - {"scene", "number", "name", "fade", "follow", "effect", "effects", *show_control.OWN_FADES.values()}:
                raise Problem("A cue has a number, a name, a scene, a fade and what it waits for.")
            if len(kept["cues"]) >= show_control.MOST_CUES:
                raise Problem(f"A show can have up to {show_control.MOST_CUES} cues.")
            last = max((cue["number"] for cue in kept["cues"]), default=0)
            cue = show_control.check_cue(dict({"number": math.floor(last) + 1, "name": "", "fade": 3.0, "follow": None}, **fields), {scene["id"] for scene in kept["scenes"]})
            self._number_is_free(kept, cue["number"])
            ident = show_control.next_id(kept["cues"], "cue")
            kept["cues"].append(dict(cue, id=ident))
            return ident
        return self._change_cues(name, change)

    @staticmethod
    def _number_is_free(kept, number, but=None):
        if any(cue["number"] == number and cue["id"] != but for cue in kept["cues"]):
            raise Problem(f"There is a cue {number:g} already.")

    def set_cue(self, name, ident, changes):
        def change(path, kept):
            cue = self._entry(kept["cues"], ident, "cue")
            if not isinstance(changes, dict) or not changes or set(changes) - {"scene", "number", "name", "fade", "follow", "effect", "effects", *show_control.OWN_FADES.values()}:
                raise Problem("A cue has a number, a name, a scene, a fade and what it waits for.")
            now = show_control.check_cue(dict(cue, **changes), {scene["id"] for scene in kept["scenes"]})
            self._number_is_free(kept, now["number"], ident)
            cue.update(now)
        return self._change_cues(name, change)

    def remove_cue(self, name, ident):
        def change(path, kept):
            kept["cues"].remove(self._entry(kept["cues"], ident, "cue"))
            kept["timeline"]["marks"] = [mark for mark in kept["timeline"]["marks"] if mark.get("cue") != ident]
            for event in kept["schedule"]:
                if event["cue"] == ident:
                    event["cue"] = ""    # from the first, then
        return self._change_cues(name, change)

    def set_cue_list(self, name, changes):
        def change(path, kept):
            if not isinstance(changes, dict) or set(changes) != {"loop"} or not isinstance(changes["loop"], bool):
                raise Problem("The list starts over after its last cue, or not.")
            kept["loop"] = changes["loop"]
        return self._change_cues(name, change)

    EVENT_KEYS = {"time", "sun", "offset", "from", "to", "days", "action", "cue", "on"}

    def add_event(self, name, fields):
        """A time of day at which the show's cues start, or are released, by themselves."""
        def change(path, kept):
            if not isinstance(fields, dict) or set(fields) - self.EVENT_KEYS:
                raise Problem("A scheduled time has a time of day, days and what happens.")
            if len(kept["schedule"]) >= show_control.MOST_EVENTS:
                raise Problem(f"A show can have up to {show_control.MOST_EVENTS} scheduled times.")
            ident = show_control.next_id(kept["schedule"], "event")
            kept["schedule"].append(dict(show_control.check_event(fields, {cue["id"] for cue in kept["cues"]}), id=ident))
            return ident
        return self._change_cues(name, change)

    def set_event(self, name, ident, changes):
        def change(path, kept):
            event = self._entry(kept["schedule"], ident, "scheduled time")
            if not isinstance(changes, dict) or not changes or set(changes) - self.EVENT_KEYS:
                raise Problem("A scheduled time has a time of day, days and what happens.")
            event.update(show_control.check_event(dict(event, **changes), {cue["id"] for cue in kept["cues"]}))
        return self._change_cues(name, change)

    def remove_event(self, name, ident):
        return self._change_cues(name, lambda path, kept: kept["schedule"].remove(self._entry(kept["schedule"], ident, "scheduled time")))

    def _cue_show(self):
        """Whose cues a control surface means: the show whose cues are running, else the one being watched."""
        run = self._cue_run
        name = run["show"] if run and run["player"].is_alive() else self._watching()
        if not name:
            raise Problem("Open a show with Watch Live first, or start its cues in Openviz.", code="not_running")
        return name

    def _stop_cues(self, handing_over=False):
        """Ends cues at once, wherever they are. `handing_over`: others come in at once in their place, so that
        what goes to the real rig is not ended in between (_handed_over sees to it if they do not come)."""
        with self._cue_lock:
            run, self._cue_run = self._cue_run, None
            if run:
                self._hush(run)
                run["player"].stop(handing_over)
        self._settle_hold()
        return run

    @contextlib.contextmanager
    def _handed_over(self):
        """Around whatever may stop cues to start others: if none are running at the end of it, the rig is let go."""
        try:
            yield
        finally:
            run, output = self._cue_run, self._output
            if output and not (run and run["player"].is_alive()):
                output.finish()

    def run_cues(self, name, what, ident=None):
        """Go, back, a cue of its own ("start" with its id) or release, for a show's cues. The first
        of these takes the visualizer over from the console and from a recording that is playing."""
        path = self._show_path(name)
        if what not in ("go", "back", "start", "release"):
            raise Problem("Cues go, go back, start at one of them, or are released.")
        with self._cue_lock, self._handed_over():
            self._follow_held = True    # by hand from here on, until timecode starts anew
            return self._run_cues(path, name, what, ident)

    def _run_cues(self, path, name, what, ident):
        run, before = self._cue_run, None
        if run and (run["show"] != name or not run["player"].is_alive() or (run["timeline"] and what != "release")):
            before = self._stop_cues(handing_over=True)
            run = None
        if what == "release":
            if run:
                self._hush(run)
                run["player"].ask("release")
            return self.cue_state()
        kept = self._cue_file(path)
        if not kept["cues"]:
            raise Problem("The show has no cues yet.")
        if what == "start":
            self._entry(kept["cues"], ident, "cue")
        if run is None:
            self.play_stop()
            engine = show_control.Engine(self._rig_slots(path), self._cues_in_play(path, kept), self._scene_levels(path, kept), kept["loop"])
            engine.begin_with({universe: levels for universe, levels in self._on_stage(name, before).items() if universe in engine.now})
            engine.start(ident, time.monotonic()) if what == "start" else engine.go(time.monotonic())
            self._start_player(name, engine)
        elif what == "start":
            run["player"].ask("start", ident)
        elif run["player"].ask(what) is None:
            raise Problem("That was the last cue." if what == "go" else "There is no cue before this one.")
        return self.cue_state()

    def _on_stage(self, name, before):
        """What cues that go to the real rig find there, for the first of them to come in from: the look of the
        cues or the timeline they take over from (`before`), or the console's. {universe: levels}."""
        if not self._output:
            return {}
        if before and before["show"] == name and not before["over"]:
            return {universe: bytes(levels) for universe, levels in before["player"].engine.now.items()}
        if not (self._monitor() or {}).get("universes"):
            return {}
        try:
            return self._live_levels()
        except Problem:
            return {}

    def _start_player(self, name, engine, plays_timeline=False):
        """Has an engine play to the visualizer in the console's place, until it is released."""
        run = {"show": name, "over": False, "timeline": plays_timeline, "sound": None}

        def ended():
            run["over"] = True    # released: the console's DMX goes through again
            if not self._schedule_stop.is_set():
                self._settle_hold()

        def tell(view):
            if isinstance(view, dict):    # an action on the timeline: done, and noted, as a rule's
                self._do_deed(name, dict(view, rule="timeline"), time.monotonic())
                return
            if self._watching() == name:
                try:
                    self.visualizer("view", str(view))
                except Problem:
                    pass    # it is closing
        run["player"] = show_control.Player(engine, self._visualizer_address(), ended, tell, self._films_keep_to if plays_timeline else None, self._output, self._grade)
        self._cue_run = run
        self._settle_hold()
        run["player"].start()
        return run

    # --------------------------------------------------------------------------------- the timeline

    @staticmethod
    def _screen_marks(shows):
        """What a timeline has screens show, as the visualizer reads it."""
        return [{"at": at, "screen": screen, "section": -1 if section is None else section, "source": source, "value": value} for at, screen, section, source, value in shows]

    def _films_keep_to(self, runs):
        """Writes down how the timeline runs (Timeline.clock()), or None when it is over, for a visualizer that is
        open or comes to be: the films on its screens stand where the timeline stands. By the clock of this computer,
        which both know."""
        if runs is None:
            clock = {"follow": False}
        else:
            playing, at, since, length, shows = runs
            clock = {"follow": True, "playing": playing, "at": round(at, 4), "until": length,
                     "epoch": round(time.time() + ((since - time.monotonic()) if playing else 0.0), 4), "shows": self._screen_marks(shows)}
        try:
            with open(self._film_clock_path + ".part", "w", encoding="utf-8") as handle:
                json.dump(clock, handle)
            os.replace(self._film_clock_path + ".part", self._film_clock_path)
        except OSError:
            pass    # the films then run by themselves

    SOUNDS_KEPT = 8    # converted sounds kept in library/sounds/, the longest unused let go first

    def _sound_wav(self, source):
        """A timeline's sound as a 16-bit WAV, converted once and kept in library/sounds/."""
        if not os.path.isfile(source):
            raise Problem(f"{os.path.basename(source)} is no longer there.")
        facts = os.stat(source)
        folder = os.path.join(self.library, "sounds")
        kept = os.path.join(folder, hashlib.sha256(f"{source}\n{facts.st_size}\n{facts.st_mtime_ns}".encode("utf-8")).hexdigest()[:20] + ".wav")
        with self._sound_lock:
            if not os.path.exists(kept):
                os.makedirs(folder, exist_ok=True)
                making = kept[:-4] + ".part.wav"
                made = self._sound_for_video(source, making)
                if made != making:
                    shutil.copyfile(made, making)    # a WAV, where the system has no converter
                try:
                    timeline.sound_length(making)
                except show_control.CueError as error:
                    os.remove(making)
                    raise Problem(str(error)) from None
                os.replace(making, kept)
                others = sorted((os.path.join(folder, file) for file in os.listdir(folder) if re.fullmatch(r"[0-9a-f]{20}\.wav", file)), key=os.path.getmtime)
                for old in others[:-self.SOUNDS_KEPT]:
                    if old != kept:
                        os.remove(old)
            else:
                os.utime(kept)
        return kept

    def _timeline_facts(self, kept):
        """What goes with a show's timeline: how long it is, its sound's name and length, and what is wrong with the sound."""
        said = {"length": 0.0, "set_length": kept["timeline"]["length"], "sound_name": os.path.basename(kept["timeline"]["sound"]), "sound_seconds": 0.0, "trouble": ""}
        if kept["timeline"]["sound"]:
            try:
                said["sound_seconds"] = timeline.sound_length(self._sound_wav(kept["timeline"]["sound"]))
            except (Problem, show_control.CueError) as error:
                said["trouble"] = str(error)
        said["length"] = timeline.length_of(kept["timeline"], kept["cues"], said["sound_seconds"])
        return said

    def timeline_peaks(self, name):
        """How loud a timeline's sound is along its length, for drawing it."""
        kept = self._cue_file(self._show_path(name))
        if not kept["timeline"]["sound"]:
            return {"peaks": [], "seconds": 0.0}
        path = self._sound_wav(kept["timeline"]["sound"])
        try:
            return {"peaks": timeline.peaks(path), "seconds": timeline.sound_length(path)}
        except show_control.CueError as error:
            raise Problem(str(error)) from None

    def set_timeline(self, name, changes):
        """The sound ("" for none), where in it the timeline starts, and how long the timeline is (0: as long as what is on it)."""
        def change(path, kept):
            if not isinstance(changes, dict) or not changes or set(changes) - {"sound", "sound_start", "length", "follow", "follow_from"}:
                raise Problem("A timeline has a sound, where the sound starts, a length, and the timecode it follows.")
            if "follow" in changes:
                if not isinstance(changes["follow"], bool):
                    raise Problem("Following timecode is on or off.")
                kept["timeline"]["follow"] = changes["follow"]
            if "follow_from" in changes:
                parts = timecode.parse(changes["follow_from"])
                if not parts:
                    raise Problem("A timecode is hours, minutes, seconds and frames, such as 01:00:00:00.")
                kept["timeline"]["follow_from"] = ":".join(f"{part:02d}" for part in parts)
            if "sound" in changes:
                sound = changes["sound"]
                if sound != "":
                    if not isinstance(sound, str) or not os.path.isabs(sound) or not sound.lower().endswith(self.SOUND_ENDINGS):
                        raise Problem("Choose a sound file (WAV, MP3, AAC, AIFF or FLAC).")
                    self._sound_wav(sound)    # says what is wrong with it now, not when it is to play
                kept["timeline"]["sound"] = sound
            if "sound_start" in changes:
                kept["timeline"]["sound_start"] = round(show_control._number(changes["sound_start"], -timeline.LONGEST, timeline.LONGEST, "Where the sound starts is a number of seconds."), 3)
            if "length" in changes:
                kept["timeline"]["length"] = round(show_control._number(changes["length"], 0, timeline.LONGEST, "A timeline is at most four hours long."), 3)
        return self._change_cues(name, change)

    MARK_FIELDS = {"at", "cue", "view", "glide", "screen", "section", "source", "value", "action", "level"}

    def _checked_mark(self, name, fields, kept):
        mark = timeline.check_mark(fields, {cue["id"] for cue in kept["cues"]})
        if "screen" in mark:
            if not any(choice["id"] == mark["screen"] and choice["section"] == mark["section"] for choice in self._screen_choices(name)):
                raise Problem("That screen is not in this show.")
            if mark["source"] == "fixtures":
                raise Problem("A timeline cannot give a screen's place back to its fixtures.")
            told = self._checked_screen({"source": mark["source"], "value": mark["value"], "nits": 1000.0}, added=False)
            mark.update(source=told["source"], value=told["value"])
        return mark

    def add_mark(self, name, fields):
        """Puts a cue ({"at", "cue"}), a stored view ({"at", "view"}) or what a screen shows from there on
        ({"at", "screen", "section", "source", "value"}) on the timeline."""
        def change(path, kept):
            if not isinstance(fields, dict) or set(fields) - self.MARK_FIELDS:
                raise Problem("A mark has a time and brings in a cue or a view, changes what a screen shows, or does an action.")
            if len(kept["timeline"]["marks"]) >= timeline.MOST_MARKS:
                raise Problem(f"A timeline can have up to {timeline.MOST_MARKS} marks.")
            ident = show_control.next_id(kept["timeline"]["marks"], "mark")
            kept["timeline"]["marks"].append(dict(self._checked_mark(name, fields, kept), id=ident))
            return ident
        return self._change_cues(name, change)

    def set_mark(self, name, ident, changes):
        def change(path, kept):
            mark = self._entry(kept["timeline"]["marks"], ident, "mark")
            if not isinstance(changes, dict) or not changes or set(changes) - self.MARK_FIELDS:
                raise Problem("A mark has a time and brings in a cue or a view, changes what a screen shows, or does an action.")
            now = dict({"at": mark["at"]} if {"cue", "view", "action"} & set(changes) or ("screen" in changes and "screen" not in mark) else mark, **changes)
            now.pop("id", None)
            now = self._checked_mark(name, now, kept)
            mark.clear()
            mark.update(now, id=ident)
        return self._change_cues(name, change)

    def remove_mark(self, name, ident):
        return self._change_cues(name, lambda path, kept: kept["timeline"]["marks"].remove(self._entry(kept["timeline"]["marks"], ident, "mark")))

    def run_timeline(self, name, what, at=None):
        """Plays a show's timeline from `at` seconds (None: from where it stands), pauses it, goes to
        a place on it ("seek"), or stops it: its cues are released, and the console's DMX comes through again."""
        path = self._show_path(name)
        if what not in ("play", "pause", "seek", "stop"):
            raise Problem("A timeline plays, pauses, goes to a place, or stops.")
        if at is not None:
            try:
                at = show_control._number(at, 0, timeline.LONGEST, "A place on the timeline is a number of seconds.")
            except show_control.CueError as error:
                raise Problem(str(error)) from None
        if what == "stop":
            return self.run_cues(name, "release")
        with self._cue_lock, self._handed_over():
            self._follow_held = what != "play" or not self._followed(path) or not self._followed(path)["follow"]    # Play takes the timecode up again
            if what == "play" and not self._follow_held and self._timecode.at(time.monotonic()) is not None:
                self._follow_timecode(name, self._followed(path))
                return self.cue_state()
            run = self._cue_run
            if run and (run["show"] != name or not run["player"].is_alive() or not run["timeline"]):
                if what == "pause":
                    return self.cue_state()
                self._stop_cues(handing_over=True)
                run = None
            if run is None and what != "play":
                return self.cue_state()    # nothing plays: a place is the page's own business until it does
            if run is None:
                kept = self._cue_file(path)
                facts = self._timeline_facts(kept)
                if not any("cue" in mark or "screen" in mark or "action" in mark for mark in kept["timeline"]["marks"]) and not facts["sound_seconds"]:
                    raise Problem("Add a cue or a sound to the timeline first.")
                self.play_stop()
                tape = timeline.Timeline(self._rig_slots(path), self._cues_in_play(path, kept), self._scene_levels(path, kept), kept["timeline"]["marks"], facts["length"])
                tape.seek(at or 0.0, 0.0)
                run, at = self._start_player(name, tape, plays_timeline=True), None    # it stands there already
            player = run["player"]
            self._hush(run)
            if what == "pause":
                player.ask("pause")
            else:
                if at is not None:
                    player.ask("seek", at)
                before = player.state()["timeline"]
                if what == "play" or before["playing"]:
                    here = before["at"] if before["at"] < before["length"] else 0.0
                    wait = oslayer.SOUND_LEAD if self._sound_from(run, path, here, before["length"]) else 0.0    # until the sound is heard
                    player.ask("play", here if at is not None or here != before["at"] or before["playing"] else None, wait)
            return self.cue_state()

    def _sound_from(self, run, mvr_path, at, length):
        """Has a timeline's sound heard from a place on to the end. Whether there is one there."""
        kept = self._cue_file(mvr_path)["timeline"]
        if not kept["sound"] or not self._sound_allowed:
            return False
        playing = os.path.join(self.library, "sounds", "playing.wav")
        command = oslayer.play_sound_command(playing)
        try:
            source = self._sound_wav(kept["sound"])
            if command is None or at + kept["sound_start"] >= timeline.sound_length(source):
                return False
            timeline.cut(source, at + kept["sound_start"], playing, length - at)
            run["sound"] = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, Problem, show_control.CueError) as error:
            print(f"The timeline's sound could not be played: {error}", flush=True)
            return False

    @staticmethod
    def _hush(run):
        sound, run["sound"] = run.get("sound"), None
        if sound and sound.poll() is None:
            sound.terminate()
            try:
                sound.wait(timeout=2)
            except subprocess.TimeoutExpired:
                sound.kill()

    def export_timeline(self, name):
        """A show's timeline as a recording among the others."""
        path = self._show_path(name)
        kept = self._cue_file(path)
        length = self._timeline_facts(kept)["length"]
        return self._as_recording(f"{name[:-4]} timeline", lambda target: timeline.export(
            self._rig_slots(path), self._cues_in_play(path, kept), self._scene_levels(path, kept), kept["timeline"]["marks"], length, target))

    def render_timeline(self, name, rate=30):
        """Renders a show's timeline to video, with its sound and its views."""
        kept = self._cue_file(self._show_path(name))["timeline"]
        made = self.export_timeline(name)
        shows = timeline.Timeline(self._rig_slots(self._show_path(name)), [], {}, kept["marks"], 1.0).shows
        return self.render(name, made["name"], rate, 0, timeline.camera_keys(kept["marks"]), kept["sound"], kept["sound_start"], self._screen_marks(shows), timeline.follows(kept["marks"]))

    def _as_recording(self, stem, make):
        """Has `make` write a recording among the others, under a name that is free."""
        os.makedirs(self.recordings_dir, exist_ok=True)
        target, number = os.path.join(self.recordings_dir, stem + ".dmxrec"), 2
        while os.path.exists(target):
            target, number = os.path.join(self.recordings_dir, f"{stem} {number}.dmxrec"), number + 1
        try:
            facts = make(target)
        except show_control.CueError as error:
            raise Problem(str(error)) from None
        except OSError as error:
            raise Problem(f"The recording could not be written: {error}") from None
        return dict(facts, name=os.path.basename(target))

    def export_cues(self, name, hold=5):
        """A show's cues, first to last, as a recording among the others, to play back or render to
        video. A cue that waits for a Go is held `hold` seconds once it is in."""
        path = self._show_path(name)
        if isinstance(hold, bool) or not isinstance(hold, (int, float)) or not 0 <= hold <= 3600:
            raise Problem("A cue is held for 0 to 3600 seconds.")
        kept = self._cue_file(path)
        return self._as_recording(f"{name[:-4]} cues", lambda target: show_control.export(
            self._rig_slots(path), self._cues_in_play(path, kept), self._scene_levels(path, kept), target, float(hold)))

    def watch_schedules(self):
        """Has shows' cues start and stop at their times for as long as Openviz is open."""
        def watch():
            before = time.localtime()
            while not self._schedule_stop.wait(1.0):
                now = time.localtime()
                self.schedule_step(before, now)
                before = now
        if self._scheduled:
            threading.Thread(target=watch, daemon=True).start()

    def _place(self):
        """Where the shows are, for the sun: (latitude, longitude), or None if not said."""
        settings = self.settings()
        return (settings["latitude"], settings["longitude"]) if settings["latitude"] is not None and settings["longitude"] is not None else None

    def _sun_today(self):
        """Today's sunrise and sunset as "HH:MM", or empty."""
        place = self._place()
        found = sun.times(time.localtime(), *place) if place else None
        return {"place": list(place) if place else None, "sunrise": time.strftime("%H:%M", time.localtime(found[0])) if found else "", "sunset": time.strftime("%H:%M", time.localtime(found[1])) if found else ""}

    def schedule_step(self, before, now):
        """Does what shows' schedules have between two moments. What fell due while the computer
        slept is left alone after ten minutes: a pre-show look is not wanted in the middle of the night."""
        if time.mktime(now) - time.mktime(before) > 600:
            before = time.localtime(time.mktime(now) - 600)
        try:
            shows = sorted(file[:-len(".cues.json")] + ".mvr" for file in os.listdir(self.shows_dir) if file.endswith(".cues.json"))
        except OSError:
            return
        for show in shows:
            path = os.path.join(self.shows_dir, show)
            if not os.path.isfile(path):
                continue
            for event in show_control.due(self._cue_file(path)["schedule"], before, now, self._place()):
                try:
                    if event["action"] == "release":
                        self.run_cues(show, "release")
                        said = "released"
                    else:
                        if self._watching() != show:
                            self.launch("show", show)
                        if event["action"] == "play":
                            self.run_timeline(show, "play", 0)
                            self._schedule_said = {"show": show, "time": event["time"], "said": "timeline started", "trouble": False}
                            continue
                        run = self._cue_run
                        first = event["cue"] or self._cue_file(path)["cues"][0]["id"]
                        if run and run["show"] == show and run["player"].is_alive() and not run["timeline"] and run["player"].state()["cue"] == first:
                            continue    # as it already is
                        self.run_cues(show, "start", first)
                        said = "started"
                    self._schedule_said = {"show": show, "time": event["time"], "said": said, "trouble": False}
                except (Problem, IndexError) as error:
                    self._schedule_said = {"show": show, "time": event["time"], "said": str(error) if isinstance(error, Problem) else "the show has no cues", "trouble": True}

    # ---------------------------------------------------------------------------------- parity

    def parity(self, tracker=PARITY_TRACKER):
        """Where the project stands against Depence and Capture, read from docs/parity-tracker.md."""
        sections = []
        try:
            with open(tracker, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except OSError:
            raise Problem("The parity tracker (docs/parity-tracker.md) is not there.") from None
        for line in lines:
            if line.startswith("## "):
                sections.append({"name": line[3:].strip(), "rows": []})
            elif line.startswith("|") and sections:
                cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                if len(cells) < 4 or cells[0] == "Feature" or not cells[0].strip("-: "):
                    continue
                status = "|".join(cells[3:]).strip()
                state, _, note = status.partition(":")
                state = state.strip().lower()
                if state not in ("todo", "stock", "wip", "done"):
                    state, note = "todo", status
                sections[-1]["rows"].append({"feature": cells[0].replace("`", ""), "has": cells[1], "phase": cells[2],
                                             "state": state, "note": note.strip().replace("`", "")})
        sections = [section for section in sections if section["rows"]]
        totals = {state: sum(1 for section in sections for row in section["rows"] if row["state"] == state)
                  for state in ("done", "wip", "stock", "todo")}
        return {"sections": sections, "totals": totals}

    def reveal(self, what):
        folder = {"shows": self.shows_dir, "fixtures": self.fixtures_dir, "logs": self.logs_dir, "exports": self.exports_dir,
                  "pictures": self.pictures_dir, "recordings": self.recordings_dir, "videos": self.videos_dir, "models": self.models_dir, "gobos": self.gobos_dir}.get(what)
        if folder:
            os.makedirs(folder, exist_ok=True)    # exports and pictures only exist once something was saved
        if not folder:
            raise Problem("There is no such folder.")
        opener = "open" if sys.platform == "darwin" else "explorer" if sys.platform == "win32" else "xdg-open"
        try:
            subprocess.Popen([opener, folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            raise Problem(f"The folder could not be opened: {error}") from None
        return {"folder": folder}


def panorama_jpeg(jpeg, width, height):
    """A JPEG with the XMP that says it is a 360-degree picture (Google's GPano, which photo sites,
    players and headsets read), put just after its start."""
    if jpeg[:2] != b"\xff\xd8":
        return jpeg
    xmp = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/">'
           '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
           'xmlns:GPano="http://ns.google.com/photos/1.0/panorama/" GPano:ProjectionType="equirectangular" GPano:UsePanoramaViewer="True" '
           f'GPano:FullPanoWidthPixels="{width}" GPano:FullPanoHeightPixels="{height}" GPano:CroppedAreaImageWidthPixels="{width}" '
           f'GPano:CroppedAreaImageHeightPixels="{height}" GPano:CroppedAreaLeftPixels="0" GPano:CroppedAreaTopPixels="0"/>'
           '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>').encode("utf-8")
    body = b"http://ns.adobe.com/xap/1.0/\x00" + xmp
    return jpeg[:2] + b"\xff\xe1" + (len(body) + 2).to_bytes(2, "big") + body + jpeg[2:]


def bare_type(spec):
    """A fixture type's name as the rig file writes it, without its ".gdtf"."""
    return spec[:-5] if spec.lower().endswith(".gdtf") else spec


def pixel_names(field):
    """Rows of pixels ("Plate 1") or kinds of row ("Plate") as the core lists them, comma-separated."""
    return [name.strip() for name in field.split(",") if name.strip()]


def pixel_rows(field):
    """A fixture's rows of pixels as the core lists them, "Plate 1:7,Plate 2:7": each row's name and how many cells it has."""
    rows = []
    for entry in pixel_names(field):
        row, _, cells = entry.rpartition(":")
        if row and cells.isdigit():
            rows.append({"name": row, "cells": int(cells)})
    return rows


def checked_pixel_names(names):
    """Names of rows or kinds of row from the page, as a list without repeats; refused if not names."""
    if isinstance(names, str):
        names = [names]
    if not isinstance(names, (list, tuple)) or len(names) > 64:
        raise Problem("Rows of pixels are given by name.")
    found = []
    for name in names:
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or "," in name or any(ord(character) < 32 for character in name):
            raise Problem("Rows of pixels are given by name.")
        if name.strip().casefold() not in (other.casefold() for other in found):
            found.append(name.strip())
    return found


def type_words(text):
    """The words of a fixture's name for telling like from like: lower case, letters and figures
    apart ("MH6" and "MH 6" are the same two words), without the words that say nothing."""
    words = re.findall(r"[a-z]+|\d+", text.lower())
    return [word for word in words if word not in ("dummy", "gdtf", "professional", "lighting", "pro", "the")]


def likeness(wanted, offered):
    """How like a fixture's name another is, 0 to 1: the share of the wanted name's words the other
    has, the words of the fixture's own name (after the "@") counting double those of its maker."""
    maker, _, model = wanted.partition("@")
    their = set(type_words(offered))
    if not model:
        maker, model = "", wanted
    weights = [(word, 2.0) for word in type_words(model)] + [(word, 1.0) for word in type_words(maker)]
    total = sum(weight for _, weight in weights)
    if not total or not their:
        return 0.0
    # Words the other name has and this one lacks count a little against it: "MAC Viper" is not "MAC Viper AirFX".
    extra = len(their - {word for word, _ in weights})
    return max(0.0, sum(weight for word, weight in weights if word in their) / total - 0.05 * extra)


# What a screen can show, and the files the visualizer can put on one: pictures through the
# engine's image readers, films through the system's own player (H.264, HEVC and ProRes on a Mac).
SCREEN_SOURCES = ("pattern", "picture", "film", "ndi", "citp", "view", "pixels", "off")
CAMERA_LENS = 30    # degrees across the picture, unless said: a long lens from the back of the house


# Whom a camera follows and how, as the core reads it (vizcore/follow.h): a set piece's id, the shot, how eagerly, and whether the camera travels along.
FOLLOWS = re.compile(r"[A-Za-z0-9-]{1,80}(:(lens|head|waist|full|wide)(:(tight|smooth|loose)(:(stay|along))?)?)?")


def camera_view(value):
    """What a camera on the stage sees, as the visualizer reads it (ULvScreenFeeds::ReadView): the number
    of the stored view it stands at and how wide its lens sees, "5@20", and whom it follows if anybody,
    "5@20>piece-3:waist:smooth:stay". View 1 where nothing is said."""
    place, follows, whom = str(value).strip().partition(">")
    number, _, lens = place.partition("@")
    number, lens = number.strip() or "1", lens.strip().replace(",", ".") or str(CAMERA_LENS)
    if not re.fullmatch(r"[1-9]", number):
        raise Problem("A camera stands at one of the show's stored views, 1 to 9.")
    if not re.fullmatch(r"\d{1,3}(\.\d{1,3})?", lens) or not 1 <= float(lens) <= 120:
        raise Problem("A camera's lens sees from 1° to 120° wide.")
    if follows and not FOLLOWS.fullmatch(whom):
        raise Problem("Choose whom the camera follows, and how close.")
    return f"{number}@{float(lens):g}" + (f">{whom}" if follows else "")


PIXEL_WIRINGS = ("rows", "snake", "columns", "snake-columns")
PIXEL_CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")    # where the first pixel is, seen from the front
MAX_SPLIT = 16    # a screen is split into at most this many sections each way


def pixel_map(text):
    """A screen lit pixel by pixel over DMX, read from its line: "<universe>.<address> <across>x<down>
    [order] [wiring] [corner]", as the visualizer reads it (vizcore/screens.h: keep the two alike). Returns
    its parts, the universes it reaches over and the line as it is kept. Raises Problem."""
    words = text.split() if isinstance(text, str) else []
    where = re.fullmatch(r"(\d{1,7})\.(\d{1,7})", words[0]) if words else None
    if not where:
        raise Problem("Enter the first pixel's patch as universe.address, for example 20.1.")
    universe, address = int(where.group(1)), int(where.group(2))
    if not 1 <= universe <= 32767 or not 1 <= address <= 512:
        raise Problem("The universe must be 1 to 32767 and the address 1 to 512.")
    size = re.fullmatch(r"(\d{1,7})[xX](\d{1,7})", words[1]) if len(words) > 1 else None
    if not size:
        raise Problem("Enter the pixel count as across x down, for example 40x10.")
    across, down = int(size.group(1)), int(size.group(2))
    if not 1 <= across <= 1024 or not 1 <= down <= 1024 or across * down > 262144:
        raise Problem("A screen has 1 to 1024 pixels each way and no more than 262,144 in all.")
    order, wiring, start = "RGB", "rows", "top-left"
    for word in words[2:]:
        if word.lower() in PIXEL_WIRINGS:
            wiring = word.lower()
        elif word.lower() in PIXEL_CORNERS:
            start = word.lower()
        elif len(word) in (3, 4) and sorted(word.upper()) in (sorted("RGB"), sorted("RGBW")):
            order = word.upper()
        else:
            raise Problem(f"\"{word}\" is neither an order of colours (RGB, GRB, RGBW and so on) nor a wiring ({', '.join(PIXEL_WIRINGS)}) nor a corner ({', '.join(PIXEL_CORNERS)}).")
    each = len(order)
    first = (512 - (address - 1)) // each     # how many pixels fit in the first universe: a pixel is never split over two
    universes = 1 if across * down <= first else 1 + -(-(across * down - first) // (512 // each))
    if universe + universes - 1 > 32767:
        raise Problem("The pixels run past the last universe.")
    return {"universe": universe, "address": address, "across": across, "down": down, "order": order, "wiring": wiring, "start": start, "universes": universes,
            "text": f"{universe}.{address} {across}x{down} {order} {wiring}" + ("" if start == "top-left" else f" {start}")}

PICTURE_ENDINGS = (".png", ".jpg", ".jpeg", ".bmp", ".tga")
LOGO_PIXELS = 600            # a PNG logo is read at most this many pixels across (the paper draws it a few centimetres wide)
LOGO_BYTES = 8 * 1024 * 1024    # and a JPEG one is taken as it is up to this size
FILM_ENDINGS = (".mp4", ".mov", ".m4v") + ((".avi", ".wmv") if sys.platform == "win32" else ())
# A screen as it is added: 16 to 9, four metres wide, its foot a metre up, three metres upstage, facing the house.
SCREEN_DEFAULTS = {"name": "Screen", "width": 4000.0, "height": 2250.0, "x": 0.0, "y": 3000.0, "z": 1000.0, "turn": 0.0,
                   "source": "pattern", "value": "", "nits": 1000.0}
# What a projector throws, and one as it is added: ten metres into the house and three up, throwing
# 16 by 9 upstage at 1.5 : 1 with 10,000 lumens. Its place is its lens's, in the rig file's
# millimetres; turned anticlockwise as seen from above (as a screen is), tilted up, and rolled about
# the lens clockwise as seen from behind it (90 for a picture standing upright).
PROJECTOR_SOURCES = ("pattern", "picture", "film", "ndi", "citp", "view", "off")
PROJECTOR_DEFAULTS = {"name": "Projector", "x": 0.0, "y": -10000.0, "z": 3000.0, "turn": 0.0, "tilt": 0.0, "roll": 0.0, "throw": 1.5, "aspect": round(16 / 9, 6),
                      "shift_x": 0.0, "shift_y": 0.0, "lumens": 10000.0, "source": "pattern", "value": ""}

# Where lengths are in feet and inches, and where paper is Letter and Tabloid rather than A4 and A3.
INCH_REGIONS = {"US", "LR", "MM"}
LETTER_REGIONS = {"US", "CA", "MX", "PH", "CL", "CO", "VE", "GT", "SV", "HN", "NI", "CR", "PA", "DO", "PR"}


def region_of(locale_name):
    """The country in a locale's name: "US" from "en_US"; "" if it names none."""
    return oslayer.region_of(locale_name)


def rig_totals(fixtures):
    """What the fixtures that will be on stage weigh and draw together, and how far that can be trusted.

    A fixture type whose file states no weight counts as nothing ("no_weight" says how many fixtures
    that is). Where a file rates the fixture's power draw that is used; where it only gives what the
    light sources consume, that is ("sources_only"), and the real draw is higher.
    """
    on_stage = [row for row in fixtures if "notype" not in row["notes"] and "removed" not in row["notes"]]
    return {"fixtures": len(on_stage),
            "weight": round(sum(row["weight"] for row in on_stage), 3),
            "power": round(sum(row["power"] for row in on_stage), 1),
            "no_weight": sum(1 for row in on_stage if not row["weight"]),
            "sources_only": sum(1 for row in on_stage if row["power"] and not row["power_rated"]),
            "no_power": sum(1 for row in on_stage if not row["power"])}


def check_patch(fixtures):
    """Marks what is wrong with a patch and sums up each universe.

    Each fixture gains "end" (its last slot) and "problems": "unpatched", "past_end" (it runs off
    the end of its universe, where the rest is not received), "overlap" (it shares slots with
    another fixture). Returns {"fixtures", "universes", "conflicts"}.
    """
    by_universe = {}
    for fixture in fixtures:
        fixture["end"] = fixture["address"] + max(fixture["slots"], 1) - 1
        if "notype" in fixture["notes"] or "removed" in fixture["notes"]:
            continue    # it will not be on stage, so it occupies nothing
        if fixture["universe"] <= 0:
            fixture["problems"].append("unpatched")
            continue
        if fixture["end"] > 512:
            fixture["problems"].append("past_end")
        by_universe.setdefault(fixture["universe"], []).append(fixture)

    conflicts = []
    universes = []
    for universe in sorted(by_universe):
        members = sorted(by_universe[universe], key=lambda fixture: (fixture["address"], fixture["end"]))
        used = set()
        clashing = False
        for index, fixture in enumerate(members):
            last = min(fixture["end"], 512)
            used.update(range(fixture["address"], last + 1))
            for other in members[index + 1:]:
                if other["address"] > last:
                    break    # sorted by address: nothing later can reach back
                clashing = True
                conflicts.append({"universe": universe, "a": fixture["name"], "b": other["name"],
                                  "from": other["address"], "to": min(last, other["end"], 512)})
                for both in (fixture, other):
                    if "overlap" not in both["problems"]:
                        both["problems"].append("overlap")
        universes.append({"universe": universe, "fixtures": len(members), "used": len(used), "conflict": clashing})
    return {"fixtures": fixtures, "universes": universes, "conflicts": conflicts}


def _same_file(a, b):
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as first, open(b, "rb") as second:
        while True:
            one, two = first.read(1 << 20), second.read(1 << 20)
            if one != two:
                return False
            if not one:
                return True


# -------------------------------------------------------------------------------------------- HTTP

STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/stage3d.js": ("stage3d.js", "text/javascript; charset=utf-8"), "/stage.js": ("stage.js", "text/javascript; charset=utf-8"), "/sheets.js": ("sheets.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"), "/icon.png": ("icon.png", "image/png")}


# The page's requests that change a show, and what each is called when it is offered for undoing.
UNDOABLE = {
    "/api/edits/discard": "Discard Edits", "/api/show/add": "Add Fixtures", "/api/show/set": "Edit Fixtures",
    "/api/types/remove": "Remove Fixture Type", "/api/types/set": "Replace Fixture Type", "/api/types/clear": "Revert Fixture Type",
    "/api/types/moves": "Fixture Type Movement", "/api/types/curve": "Dimmer Curve", "/api/types/beams": "Light Output, Zoom and Frost", "/api/types/pixels": "Pixel Order", "/api/types/gobo": "Custom Gobo", "/api/types/share": "Replace Fixture Type", "/api/types/all": "Auto-Match Fixture Types",
    "/api/builder/build": "Build Fixture Type",
    "/api/control/add": "Add Control", "/api/control/set": "Edit Control", "/api/control/remove": "Remove Control", "/api/control/move": "Move Control",
    "/api/rule/add": "Add Rule", "/api/rule/set": "Edit Rule", "/api/rule/remove": "Remove Rule",
    "/api/screen/stream": "Rename NDI Stream", "/api/group/add": "Add Group", "/api/group/set": "Change Group", "/api/group/remove": "Remove Group",
    "/api/focus/add": "Add Focus Point", "/api/focus/set": "Edit Focus Point", "/api/focus/remove": "Remove Focus Point",
    "/api/citp/patch": "Apply Console Patch",
    "/api/presentation/set": "Presentation Settings",
    "/api/stage/move": "Move", "/api/stage/copy": "Duplicate", "/api/stage/object": "Edit Scenery",
    "/api/piece/add": "Add Set Piece", "/api/piece/set": "Edit Set Piece", "/api/piece/remove": "Remove Set Piece",
    "/api/screen/set": "Edit Screen", "/api/screen/add": "Add Screen", "/api/screen/remove": "Remove Screen",
    "/api/projector/add": "Add Projector", "/api/projector/set": "Edit Projector", "/api/projector/remove": "Remove Projector",
    "/api/scene/add": "Add Scene", "/api/scene/set": "Edit Scene", "/api/scene/remove": "Remove Scene",
    "/api/cue/add": "Add Cue", "/api/cue/set": "Edit Cue", "/api/cue/remove": "Remove Cue", "/api/cues/set": "Edit Cue List",
    "/api/timeline/set": "Edit Timeline", "/api/mark/add": "Add Mark", "/api/mark/set": "Edit Mark", "/api/mark/remove": "Remove Mark",
    "/api/schedule/add": "Add Scheduled Time", "/api/schedule/set": "Edit Scheduled Time", "/api/schedule/remove": "Remove Scheduled Time",
    "/api/screen/split": "Split Screen", "/api/screen/section": "Edit Screen Section", "/api/screen/wall": "Convert LED Wall to Screen",
    "/api/show/hidden": "Layer Visibility", "/api/paper/set": "Paperwork Settings",
}


def undo_label(path, body):
    """What a request is called in the show's history, or None if it changes no show."""
    if path == "/api/show/remove":
        return "Restore Fixtures" if body.get("restore") else "Remove Fixtures"
    if path == "/api/stage/remove":
        return "Restore from MVR" if body.get("restore") else "Remove from Stage"
    if path == "/api/types/remove":
        return "Restore Fixture Type" if body.get("restore") else "Remove Fixture Type"
    if path == "/api/piece/remove":
        return "Duplicate Set Piece" if body.get("copy") else "Remove Set Piece"
    return UNDOABLE.get(path)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "OpenvizLauncher"

    # What the page asks over and over while it is open. Logged, an Openviz left open for two weeks
    # had written 47 MB of these lines (2026-11-10): they are left out unless they fail.
    ROUTINE = ("/api/run", "/api/control/state", "/api/remote", "/api/cues/state", "/api/xchange", "/api/here", "/api/dmx/monitor", "/api/setup", "/api/psn", "/api/osc", "/api/recordings", "/api/citp", "/api/midi", "/api/output")

    def log_request(self, code="-", size="-"):
        status = getattr(code, "value", code)
        if isinstance(status, int) and status < 400 and self.command == "GET" and urllib.parse.urlsplit(self.path).path in self.ROUTINE:
            return
        if isinstance(status, int) and status < 400 and self.command == "POST" and urllib.parse.urlsplit(self.path).path == "/api/show/mark":
            return    # every click in a patch list while its show is watched
        super().log_request(code, size)

    def log_message(self, *args):
        if self.server.verbose:
            super().log_message(*args)

    def _length(self):
        """The request body's length as the header gives it; anything that is not a count is none."""
        try:
            return max(int(self.headers.get("Content-Length") or 0), 0)
        except ValueError:
            return 0

    def _send(self, status, body, content_type="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        # A request whose body was not read (refused before it was, or never needed) leaves that body on
        # the connection, where it would be taken for the start of the next request (2026-11-02: a page
        # left with an old token after a restart got "Bad request" for its reload). Such a connection ends here.
        unread = self._length() > 0 and not getattr(self, "_body_read", False)
        if unread:
            self.close_connection = True
        self.send_response(status)
        if unread:
            self.send_header("Connection", "close")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # A preview of a PDF is shown in a frame from a blob of the page's own making.
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; frame-src 'self' blob:; frame-ancestors 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _allowed(self):
        """Only this computer's own launcher page may talk to the launcher."""
        port = self.server.server_address[1]
        if self.headers.get("Host", "") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False    # a page elsewhere that resolves its own name to 127.0.0.1
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}"):
            return False
        return True

    def _token_ok(self):
        return hmac.compare_digest(self.headers.get("X-Launcher-Token", "").encode("utf-8", "replace"), self.server.token.encode("utf-8"))

    def _json_body(self):
        length = self._length()
        if length > 1 << 20:
            raise Problem("That request is too large.")
        self._body_read = True
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            raise Problem("That request is not valid JSON.") from None
        if not isinstance(body, dict):
            raise Problem("That request is not a set of names and values.")
        return body

    def _upload(self, launcher, name):
        length = self._length()
        if length <= 0:
            raise Problem("The file is empty.")
        if length > MAX_UPLOAD:
            raise Problem(f"The file is larger than {MAX_UPLOAD >> 30} GB")
        handle, path = tempfile.mkstemp(prefix="drop-", dir=launcher.library)
        self._body_read = True
        try:
            with os.fdopen(handle, "wb") as out:
                left = length
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        raise Problem("The upload was interrupted.")
                    out.write(chunk)
                    left -= len(chunk)
            return launcher.add_file(name, path)
        finally:
            if os.path.exists(path):
                os.remove(path)

    def _route(self, method, path, query):
        launcher = self.server.launcher
        if method == "GET":
            if path == "/api/state":
                return launcher.state()
            if path == "/api/here":    # the page saying it is still open (see _exit_with_window)
                return {"here": True}
            if path == "/api/setup":
                asked = query.get("fresh", [""])[0] == "1"
                return launcher.setup_state(fresh=asked, again=asked)
            if path == "/api/reports":
                return launcher.error_reports()
            if path == "/api/update":
                return launcher.update_state(fresh=query.get("fresh", [""])[0] == "1")
            if path == "/api/shows":
                return {"shows": launcher.shows(), "found": launcher.found_exports(), "removed": launcher.removed_shows()}
            if path == "/api/fixtures":
                return {"fixtures": launcher.fixtures()}
            if path == "/api/run":
                return launcher.run_state()
            if path == "/api/output":
                return launcher.output_state()
            if path == "/api/dmx/monitor":
                watched = query.get("universe", [""])[0]
                traced = [int(part) for part in query.get("slots", [""])[0].split(",") if part.strip().isdigit()][:8]
                return launcher.dmx_monitor(int(watched) if watched.isdigit() else None, traced)
            if path == "/api/recordings":
                return {"recordings": launcher.recordings(), "state": launcher.record_state(), "videos": launcher.videos(), "shows": launcher.show_names(), "performers": {name: launcher.performers(name) for name in launcher.show_names()}}
            if path == "/api/show/screens":
                return launcher.screens(query.get("name", [""])[0])
            if path == "/api/show/projectors":
                return launcher.projectors(query.get("name", [""])[0])
            if path == "/api/show/cues":
                return launcher.cues(query.get("name", [""])[0])
            if path == "/api/cues/state":
                return dict(launcher.cue_state(), timecode=launcher.midi_state()["timecode"])
            if path == "/api/midi":
                return launcher.midi_state()
            if path == "/api/timeline/peaks":
                return launcher.timeline_peaks(query.get("name", [""])[0])
            if path == "/api/osc":
                return launcher.osc_state()
            if path == "/api/citp":
                return launcher.citp_state()
            if path == "/api/screen/preview":
                section = query.get("section", [""])[0]
                return launcher.screen_preview(query.get("name", [""])[0], query.get("id", [""])[0], int(section) if section.isdigit() else None)
            if path == "/api/psn":
                return launcher.psn_state()
            if path == "/api/paper":
                return launcher.paper_settings(query.get("name", [""])[0])
            if path == "/api/paper/sheet":
                return launcher.paper_sheet(query.get("name", [""])[0], query.get("sheet", [""])[0], query.get("paper", [""])[0], query.get("units", [""])[0], query.get("ghosts", [""])[0] == "1")
            if path == "/api/paper/types":
                return launcher.paper_types(query.get("name", [""])[0])
            if path == "/api/export/preview":
                return launcher.preview_paper(query.get("name", [""])[0], query.get("what", [""])[0], query.get("paper", [""])[0], query.get("units", [""])[0])
            if path == "/api/show/groups":
                return launcher.groups(query.get("name", [""])[0])
            if path == "/api/presentation":
                return launcher.presentation(query.get("name", [""])[0])
            if path == "/api/stage/light":
                return launcher.stage_light(query.get("name", [""])[0], query.get("look", [""])[0])
            if path == "/api/stage":
                return launcher.stage(query.get("name", [""])[0])
            if path == "/api/show/pieces":
                return launcher.pieces(query.get("name", [""])[0])
            if path == "/api/show/types":
                return launcher.show_types(query.get("name", [""])[0])
            if path == "/api/fixtures/thumbnail":
                return launcher.fixture_thumbnail(query.get("file", [""])[0])
            if path == "/api/builder":
                return launcher.builder(query.get("name", [""])[0], query.get("type", [""])[0], query.get("file", [""])[0])
            if path == "/api/types/gobos":
                return launcher.type_gobos(query.get("name", [""])[0], query.get("type", [""])[0])
            if path == "/api/types/find":
                return launcher.share_for_type(query.get("name", [""])[0], query.get("type", [""])[0])
            if path == "/api/show/control":
                return launcher.control(query.get("name", [""])[0])
            if path == "/api/control/state":
                name = query.get("name", [""])[0]
                return dict(launcher.control_state(name), log=list(launcher._logic_log)[-12:][::-1])
            if path == "/api/remote":
                return launcher.remote_state()
            if path == "/api/ndi":
                return launcher.ndi_sources()
            if path == "/api/xchange":
                return launcher.xchange_state()
            if path == "/api/xchange/groups":
                return launcher.xchange_groups()
            if path == "/api/show":
                return launcher.show_detail(query.get("name", [""])[0])
            if path == "/api/parity":
                return launcher.parity()
            if path == "/api/share/search":
                return launcher.share_search(query.get("q", [""])[0], query.get("limit", ["60"])[0])
        elif method == "POST":
            if path == "/api/files":
                return self._upload(launcher, query.get("name", [""])[0])
            body = self._json_body()
            what = undo_label(path, body)
            if what and isinstance(body.get("name"), str):
                # A change to a show made from this page: kept, so that it can be undone.
                with launcher.changing(body["name"], what):
                    return self._post(launcher, path, query, body)
            return self._post(launcher, path, query, body)
        raise Problem("Not found.", status=404)

    def _post(self, launcher, path, query, body):
        if path == "/api/settings":
            return {"settings": launcher.update_settings(body)}
        if path == "/api/share/login":
            return launcher.share_login(body.get("user"), body.get("password"), body.get("remember") is True)
        if path == "/api/share/logout":
            return launcher.share_logout()
        if path == "/api/share/refresh":
            return launcher.share_refresh()
        if path == "/api/share/download":
            if isinstance(body.get("rid"), bool) or not isinstance(body.get("rid"), int):
                raise Problem("No revision was specified.")
            return launcher.share_download(body["rid"])
        if path == "/api/launch":
            return launcher.launch(body.get("kind"), body.get("name"), str(body.get("mode") or ""), bool(body.get("editor")))
        if path == "/api/dmx/check":
            return launcher.dmx_check()
        if path == "/api/record/start":
            return launcher.record_start()
        if path == "/api/record/stop":
            return launcher.record_stop()
        if path == "/api/recording/trim":
            return launcher.trim_recording(body.get("name"), body.get("start"), body.get("end"))
        if path == "/api/recording/combine":
            return launcher.combine_recordings(body.get("name"), body.get("with"), body.get("offset", 0))
        if path == "/api/play/start":
            return launcher.play_start(body.get("name"), bool(body.get("loop", True)))
        if path == "/api/play/stop":
            return launcher.play_stop()
        if path == "/api/edits/discard":
            return launcher.discard_edits(body.get("name"))
        if path == "/api/export":
            return launcher.export_show(body.get("name"))
        if path == "/api/package":
            return launcher.package_show(body.get("name"))
        if path == "/api/paper/set":
            return launcher.set_paper(body.get("name"), body.get("changes"))
        if path == "/api/report":
            return launcher.crash_report()
        if path == "/api/reports/reveal":
            return launcher.reveal_report(body.get("id"))
        if path == "/api/reports/delete":
            return launcher.delete_reports(body.get("ids"))
        if path == "/api/build":
            engine = None
            if body.get("engine"):
                engine = launcher.engines().get(body["engine"])
                if not engine:
                    raise Problem("That Unreal Engine is not on this computer, or Openviz does not work with it.")
            return launcher.build_visualizer(reason="asked", engine=engine)
        if path == "/api/engines/default":
            return {"engines": launcher.set_default_engine(body.get("version"))}
        if path == "/api/shows/engine":
            return launcher.set_show_engine(body.get("name"), body.get("version") or "")
        if path == "/api/setup/act":
            return launcher.setup_act(body.get("key"))
        if path == "/api/update/install":
            return launcher.update_install()
        if path == "/api/update/restart":
            return launcher.update_restart()
        if path == "/api/export/patch":
            return launcher.export_patch(body.get("name"))
        if path == "/api/export/paper":
            return launcher.export_paper(body.get("name"), body.get("what"), body.get("paper"), body.get("units"))
        if path == "/api/export/open":
            return launcher.open_export(body.get("file"))
        if path == "/api/show/add":
            return launcher.add_fixtures(body.get("name"), body.get("fixture"), body.get("mode") or "", body.get("count", 1),
                                         body.get("universe", 0), body.get("address", 1), body.get("first_id", 0))
        if path == "/api/show/remove":
            if "uuids" in body:
                return launcher.remove_fixtures(body.get("name"), body.get("uuids"), bool(body.get("restore")))
            return launcher.remove_fixture(body.get("name"), body.get("uuid"), bool(body.get("restore")))
        if path == "/api/types/remove":
            return launcher.remove_type(body.get("name"), body.get("type"), bool(body.get("restore")))
        if path == "/api/show/update":
            return launcher.update_show(body.get("name"), body.get("newer"))
        if path == "/api/shows/rename":
            return launcher.rename_show(body.get("name"), body.get("new_name"))
        if path == "/api/shows/new":
            return launcher.new_show(body.get("name") or "")
        if path == "/api/shows/duplicate":
            return launcher.duplicate_show(body.get("name"))
        if path == "/api/shows/remove":
            return launcher.remove_show(body.get("name"))
        if path == "/api/shows/restore":
            return launcher.restore_show(body.get("id"))
        if path == "/api/shows/delete":
            return launcher.delete_removed_show(body.get("id"))
        if path == "/api/shows/replace":
            return launcher.replace_show_file(body.get("name"))
        if path == "/api/shows/reveal":
            return launcher.reveal_show(body.get("name"))
        if path == "/api/fixtures/update":
            return launcher.update_fixture(body.get("file"))
        if path == "/api/builder/ranges":
            return launcher.builder_ranges(body.get("key"), body.get("text", ""), body.get("colors"), body.get("gobos", 0))
        if path == "/api/builder/template":
            return launcher.builder_template(body.get("template"), body.get("spec"), body.get("keep_modes"))
        if path in ("/api/control/add", "/api/rule/add"):
            return (launcher.add_control if path == "/api/control/add" else launcher.add_rule)(body.get("name"), body.get("control" if path == "/api/control/add" else "rule"))
        if path in ("/api/control/set", "/api/rule/set"):
            return launcher.set_control(body.get("name"), "controls" if path == "/api/control/set" else "rules", body.get("id"), body.get("changes"))
        if path in ("/api/control/remove", "/api/rule/remove"):
            return launcher.remove_control(body.get("name"), "controls" if path == "/api/control/remove" else "rules", body.get("id"))
        if path == "/api/control/move":
            return launcher.move_control(body.get("name"), body.get("id"), body.get("by"))
        if path == "/api/control/press":
            return launcher.press(body.get("name"), body.get("id"), body.get("level"))
        if path == "/api/rule/learn":
            return {"learned": launcher.learn_midi(body["kind"]) if body.get("kind") in control.MIDI else launcher.learn_slot()}
        if path == "/api/remote":
            launcher.update_settings({key: body[key] for key in ("remote", "remote_port") if key in body})
            return launcher.remote_apply(new_code=body.get("new_code") is True)
        if path == "/api/builder/laser":
            return launcher.add_show_laser(body.get("watts"), body.get("scan"))
        if path == "/api/builder/build":
            return launcher.build_fixture(body.get("spec"), body.get("name") or "", body.get("type") or "")
        if path == "/api/types/set":
            return launcher.set_stand_in(body.get("name"), body.get("type"), body.get("file"))
        if path == "/api/types/clear":
            return launcher.clear_stand_in(body.get("name"), body.get("type"))
        if path == "/api/types/curve":
            return launcher.set_type_curve(body.get("name"), body.get("type"), body.get("curve"))
        if path == "/api/types/beams":
            return launcher.set_type_beams(body.get("name"), body.get("type"), body.get("beams"))
        if path == "/api/types/pixels":
            return launcher.set_type_pixels(body.get("name"), body.get("type"), body.get("invert") or [], body.get("swap") or [])
        if path == "/api/types/gobo":
            return launcher.set_type_gobo(body.get("name"), body.get("type"), body.get("wheel"), body.get("slot"), body.get("file") or "", body.get("source") or "", body.get("dark", False))
        if path == "/api/gobo/choose":
            return launcher.choose_file("gobo")
        if path == "/api/types/moves":
            return launcher.set_type_moves(body.get("name"), body.get("type"), body.get("invert_pan", False), body.get("invert_tilt", False),
                                           body.get("pan_offset", 0.0), body.get("tilt_offset", 0.0))
        if path == "/api/midi":
            launcher.update_settings({key: body[key] for key in ("midi", "midi_input") if key in body})
            return launcher.midi_apply()
        if path == "/api/osc":
            launcher.update_settings({key: body[key] for key in ("osc", "osc_port", "osc_feedback") if key in body})
            return launcher.osc_apply()
        if path == "/api/citp":
            launcher.update_settings({key: body[key] for key in ("citp", "citp_name") if key in body})
            return launcher.citp_apply()
        if path == "/api/show/mark":
            return launcher.mark_fixtures(body.get("name"), body.get("uuids"))
        if path == "/api/citp/patch":
            return launcher.citp_take_patch(body.get("name"))
        if path == "/api/citp/select":
            return launcher.citp_select(body.get("name"), body.get("uuids"))
        if path == "/api/psn":
            launcher.update_settings({key: body[key] for key in ("psn", "psn_group", "psn_port") if key in body})
            return launcher.psn_state()
        if path == "/api/visualizer":
            return launcher.visualizer(body.get("command"), body.get("value", ""))
        if path == "/api/show/set":
            return launcher.set_fixtures(body.get("name"), body.get("uuids"), body.get("changes"))
        if path == "/api/screen/stream":
            return launcher.rename_stream(body.get("name"), body.get("old"), body.get("new"))
        if path == "/api/group/add":
            return launcher.add_group(body.get("name"), body.get("group"), body.get("uuids"))
        if path == "/api/group/set":
            return launcher.set_group(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/group/remove":
            return launcher.remove_group(body.get("name"), body.get("id"))
        if path == "/api/focus/add":
            return launcher.add_focus_point(body.get("name"), body.get("point"), body.get("place"))
        if path == "/api/focus/set":
            return launcher.set_focus_point(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/focus/remove":
            return launcher.remove_focus_point(body.get("name"), body.get("id"))
        if path == "/api/presentation/set":
            return launcher.set_presentation(body.get("name"), body.get("changes"))
        if path == "/api/presentation/export":
            return launcher.export_presentation(body.get("name"))
        if path == "/api/presentation/render":
            return launcher.render_presentation(body.get("name"))
        if path == "/api/stage/program":
            return launcher.stage_program(body.get("name"), body.get("levels"), body.get("asked"), body.get("start"), bool(body.get("bare")))
        if path == "/api/stage/shapes":
            return launcher.stage_shapes(body.get("name"), body.get("keys"))
        if path == "/api/stage/view":
            return launcher.stage_view(body.get("name"), body.get("number"), body.get("eye"), body.get("way"))
        if path == "/api/stage/move":
            return launcher.stage_move(body.get("name"), body.get("moves"))
        if path == "/api/stage/remove":
            return launcher.stage_remove(body.get("name"), body.get("items"), bool(body.get("restore")))
        if path == "/api/stage/copy":
            return launcher.stage_copy(body.get("name"), body.get("items"), body.get("by"), bool(body.get("mirror")))
        if path == "/api/stage/object":
            return launcher.stage_object(body.get("name"), body.get("ids"), body.get("changes"))
        if path == "/api/piece/add":
            return launcher.add_piece(body.get("name"), body.get("kind"), body.get("changes"))
        if path == "/api/piece/set":
            return launcher.set_piece(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/piece/remove":
            return launcher.remove_piece(body.get("name"), body.get("id"), bool(body.get("copy")))
        if path == "/api/types/share":
            return launcher.share_stand_in(body.get("name"), body.get("type"), body.get("rid"))
        if path == "/api/types/all":
            return launcher.stand_in_all(body.get("name"))
        if path == "/api/screen/split":
            return launcher.split_screen(body.get("name"), body.get("id"), body.get("columns"), body.get("rows"), body.get("widths"), body.get("heights"))
        if path == "/api/screen/section":
            return launcher.set_section(body.get("name"), body.get("id"), body.get("section"), body.get("changes"))
        if path == "/api/screen/wall":
            return launcher.add_wall_screen(body.get("name"), body.get("fixtures"))
        if path == "/api/xchange/set":
            return launcher.xchange_set(body.get("on"), body.get("group"), body.get("name"))
        if path == "/api/xchange/fetch":
            return launcher.xchange_fetch(body.get("uuid"))
        if path == "/api/xchange/send":
            return launcher.xchange_send(body.get("name"), body.get("comment") or "")
        if path == "/api/screen/set":
            return launcher.set_screen(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/screen/add":
            return launcher.add_screen(body.get("name"), body.get("screen"))
        if path == "/api/screen/remove":
            return launcher.remove_screen(body.get("name"), body.get("id"))
        if path == "/api/scene/add":
            return launcher.add_scene(body.get("name"), body.get("scene"))
        if path == "/api/scene/set":
            return launcher.set_scene(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/scene/remove":
            return launcher.remove_scene(body.get("name"), body.get("id"))
        if path == "/api/cue/add":
            return launcher.add_cue(body.get("name"), body.get("cue"))
        if path == "/api/cue/set":
            return launcher.set_cue(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/cue/remove":
            return launcher.remove_cue(body.get("name"), body.get("id"))
        if path == "/api/cues/set":
            return launcher.set_cue_list(body.get("name"), body.get("changes"))
        if path == "/api/output":
            return launcher.output_switch(body.get("on"))
        if path == "/api/cues/grade":
            return launcher.grade(body.get("changes"))
        if path == "/api/cues/run":
            return launcher.run_cues(body.get("name"), body.get("what"), body.get("cue"))
        if path == "/api/cues/export":
            return launcher.export_cues(body.get("name"), body.get("hold", 5))
        if path == "/api/timeline/set":
            return launcher.set_timeline(body.get("name"), body.get("changes"))
        if path == "/api/timeline/run":
            return launcher.run_timeline(body.get("name"), body.get("what"), body.get("at"))
        if path == "/api/timeline/export":
            return launcher.export_timeline(body.get("name"))
        if path == "/api/timeline/render":
            return launcher.render_timeline(body.get("name"), body.get("rate", 30))
        if path == "/api/mark/add":
            return launcher.add_mark(body.get("name"), body.get("mark"))
        if path == "/api/mark/set":
            return launcher.set_mark(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/mark/remove":
            return launcher.remove_mark(body.get("name"), body.get("id"))
        if path == "/api/schedule/add":
            return launcher.add_event(body.get("name"), body.get("event"))
        if path == "/api/schedule/set":
            return launcher.set_event(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/schedule/remove":
            return launcher.remove_event(body.get("name"), body.get("id"))
        if path == "/api/projector/add":
            return launcher.add_projector(body.get("name"), body.get("projector"))
        if path == "/api/projector/set":
            return launcher.set_projector(body.get("name"), body.get("id"), body.get("changes"))
        if path == "/api/projector/remove":
            return launcher.remove_projector(body.get("name"), body.get("id"))
        if path == "/api/sound/choose":
            return launcher.choose_file("sound")
        if path == "/api/logo/choose":
            return launcher.choose_file("logo")
        if path == "/api/screen/choose":
            return launcher.choose_file(body.get("kind"))
        if path == "/api/model/choose":
            return launcher.import_model()
        if path == "/api/show/hidden":
            return launcher.set_hidden(body.get("name"), body.get("layers"), body.get("classes"))
        if path == "/api/import":
            return launcher.import_export(body.get("path"))
        if path == "/api/stop":
            return launcher.stop()
        if path == "/api/render":
            return launcher.render(body.get("name"), body.get("recording"), body.get("rate", 30), body.get("view", 0), body.get("path", ""),
                                   body.get("sound") or "", body.get("sound_start", 0.0), follow=body.get("follow") if isinstance(body.get("follow"), str) else "")
        if path == "/api/reveal":
            return launcher.reveal(body.get("what"))
        if path == "/api/quit":
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return {"quitting": True}
        if path == "/api/undo":
            return launcher.undo(body.get("name"))
        if path == "/api/redo":
            return launcher.redo(body.get("name"))
        raise Problem("Not found.", status=404)

    def _handle(self, method):
        self._body_read = False    # a handler serves one connection's requests in turn
        self.server.last_request = time.time()
        parts = urllib.parse.urlsplit(self.path)
        if not self._allowed():
            return self._send(403, {"error": "this launcher only answers its own page", "code": "forbidden"})
        if method == "GET" and parts.path in STATIC:
            name, content_type = STATIC[parts.path]
            with open(os.path.join(WEB, name), "rb") as handle:
                return self._send(200, handle.read(), content_type)
        if not parts.path.startswith("/api/"):
            return self._send(404, {"error": "there is no such page", "code": "not_found"})
        if not self._token_ok():
            return self._send(403, {"error": "open the launcher from its own window", "code": "forbidden"})
        try:
            result = self._route(method, parts.path, urllib.parse.parse_qs(parts.query))
            if isinstance(result, PdfBytes):
                self._send(200, bytes(result), "application/pdf")
            elif isinstance(result, PictureBytes):
                self._send(200, bytes(result), result.content_type)
            else:
                self._send(200, result)
        except Problem as problem:
            self._send(problem.status, {"error": str(problem), "code": problem.code})
        except Exception as error:    # a bug: say so on the page instead of dropping the connection
            # And keep where it happened: the app's log (stderr) is all there is to find it by afterwards.
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {method} {parts.path} hit a bug:\n{traceback.format_exc()}", file=sys.stderr, flush=True)
            self._send(500, {"error": f"Openviz hit a bug: {type(error).__name__}: {error}", "code": "bug"})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, launcher, port=0, token=None, verbose=False):
        super().__init__(("127.0.0.1", port), Handler)
        self.launcher = launcher
        self.token = token or secrets.token_urlsafe(24)
        self.verbose = verbose
        self.last_request = time.time()    # when the page last asked anything: see _exit_with_window

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}/#{self.token}"


def _exit_with_parent(parent, server):
    """The Mac app starts this as a child; if the app goes away, so does this."""
    while True:
        time.sleep(1.0)
        if not oslayer.process_alive(parent):
            server.shutdown()
            return


def _exit_with_window(window, server, started):
    """With --window: Openviz ends when its window is closed, as the Mac app does.

    The window is an Edge of its own (see oslayer.app_window_command), so its process ends when the
    window closes. An Edge that ends at once has handed the window to an Edge that was already
    running with that profile; then the page itself is the sign of life (it asks every half a
    minute, a hidden window at least every minute), and Openviz ends when it has not been heard
    from for two and a half minutes."""
    window.wait()
    if time.time() - started > 10:
        server.shutdown()
        return
    while time.time() - server.last_request < 150:
        time.sleep(5)
    server.shutdown()


def _running_file(library):
    return os.path.join(library, "logs", "launcher-running.json")


def _already_running(library):
    """The address of an Openviz that is already running on this library, or None. Two would both
    take the console's DMX and write the same files."""
    try:
        with open(_running_file(library), encoding="utf-8") as file:
            running = json.load(file)
        pid, url = int(running["pid"]), str(running["url"])
        port = urllib.parse.urlsplit(url).port
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if pid == os.getpid() or not port or not oslayer.process_alive(pid):
        return None
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return url
    except OSError:
        return None


def _open_window(url, library):
    """The page in a window of its own where the system has one (Edge on Windows), else in the
    browser. The window's process, or None."""
    command = oslayer.app_window_command(url, os.path.join(os.path.abspath(library), "logs", "window"))
    if command:
        try:
            return subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    webbrowser.open(url)
    return None


def _tell(message):
    """A message to someone who started Openviz without a console: a Windows message box."""
    print(message, file=sys.stderr)
    if oslayer.WINDOWS:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "Openviz", 0x10)
        except (OSError, AttributeError):
            pass


def main(argv=None):
    if oslayer.WINDOWS and argv is None and not sys.flags.utf8_mode:
        # Windows reads and writes text in its own code page unless told otherwise, and Openviz's
        # files, the page's words and the core's output are UTF-8 everywhere. So Openviz runs again
        # in Python's UTF-8 mode, and the helpers it starts inherit it.
        os.environ["PYTHONUTF8"] = "1"
        return subprocess.call([sys.executable, "-X", "utf8", os.path.abspath(__file__)] + sys.argv[1:])
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--library", default=DEFAULT_LIBRARY, help="folder for shows, fixtures and settings (default library/)")
    p.add_argument("--port", type=int, default=0, help="port to listen on (default: any free one)")
    p.add_argument("--no-open", action="store_true", help="do not open the page in the browser")
    p.add_argument("--parent", type=int, help="quit when the process with this id is gone")
    p.add_argument("--token", help=argparse.SUPPRESS)        # a fixed token, for development and tests
    p.add_argument("--share-url", default=gdtf_share.DEFAULT_URL, help=argparse.SUPPRESS)    # for the tests
    p.add_argument("--verbose", action="store_true", help="log every request")
    p.add_argument("--no-relay", action="store_true", help="do not receive DMX here: Unreal listens itself (no live monitor)")
    p.add_argument("--no-sound", action="store_true", help="play timelines without their sound (for checks)")
    p.add_argument("--window", action="store_true", help="show the page in a window of its own and quit when it is closed (Windows: an Edge app window)")
    args = p.parse_args(argv)
    for name in set(os.environ) - set(oslayer.without_pythons_sdk(os.environ)):
        del os.environ[name]    # Unreal, its builds and everything else started from here find their own
    if sys.stdout is None or sys.stderr is None:
        # Started without a console (pythonw, from the Windows shortcut): what would have been
        # printed goes into a file, as the Mac app's does, and the programs Openviz runs do not
        # each open a console window.
        os.makedirs(os.path.join(args.library, "logs"), exist_ok=True)
        log = open(os.path.join(args.library, "logs", "launcher.log"), "a", encoding="utf-8", buffering=1)    # noqa: SIM115
        sys.stdout, sys.stderr = sys.stdout or log, sys.stderr or log
        oslayer.hide_console_windows()
    if args.window:
        url = _already_running(args.library)
        if url:
            _open_window(url, args.library)
            return 0

    launcher = Launcher(args.library, share_url=args.share_url, relay=not args.no_relay, xchange=True, osc_allowed=True, build_when_stale=True, citp_allowed=True, scheduled=True, sound_allowed=not args.no_sound, rules_allowed=True, remote_allowed=True, midi_allowed=True, output_allowed=True)
    try:
        launcher.xchange_apply()    # if it was on when Openviz was last open
    except Problem as error:
        print(f"MVR-xchange: {error}", file=sys.stderr)
    launcher.osc_apply()    # likewise
    launcher.midi_apply()
    launcher.watch_schedules()
    launcher.citp_apply()
    launcher.start_rules()
    launcher.remote_apply()
    try:
        server = Server(launcher, args.port, args.token, args.verbose)
    except OSError as error:
        _tell(f"Openviz cannot listen on port {args.port}: {error}")
        return 1
    launcher.ensure_relay()    # from the start: what the console sends is seen before any show is opened
    print(f"URL {server.url}", flush=True)
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    if args.parent:
        launcher.app_pid = args.parent    # the app, which an update is opened in place of
        threading.Thread(target=_exit_with_parent, args=(args.parent, server), daemon=True).start()
    running = _running_file(args.library)
    if args.window:
        window = _open_window(server.url, args.library)
        if window:
            threading.Thread(target=_exit_with_window, args=(window, server, time.time()), daemon=True).start()
        try:
            with open(running, "w", encoding="utf-8") as file:
                json.dump({"pid": os.getpid(), "url": server.url}, file)
        except OSError:
            running = None
    elif not args.no_open:
        webbrowser.open(server.url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        launcher.close()
        if args.window and running:
            with contextlib.suppress(OSError):
                os.remove(running)
    return 0


if __name__ == "__main__":
    sys.exit(main())
