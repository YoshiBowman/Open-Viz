"""A show laser as a GDTF fixture type: patched, hung and driven from the console like any other light.

Real show lasers take their pictures from a laser controller (Pangolin's BEYOND and others) over links
that are not open. What is open is DMX: many lasers have patterns built in that a console picks and
shapes. This writes such a laser, for a plot and for programming looks: a projector of a given
power and scan angle whose sixteen channels choose a pattern and its size, place, turning and colours.

    1 dimmer            2 shutter (0 closed, 32 open, 64 to 223 strobe 1 to 20 Hz, 224 open)
    3 pattern           twelve, 21 values each: Beam, Fan, Sheet, Circle, Square, Triangle, Star, Cross, Wave, Spiral, Grid, Rain
    4 rotation          0 to 127 an angle, 128 to 255 turning, 192 still
    5 size              0 to the full scan angle, from edge to edge
    6 width, 7 height   shares of the size
    8 x, 9 y            the pattern's middle, 128 the centre
    10 beams            the pattern as so many single beams (8 values each), 0 drawn through
    11 speed            how fast waves and rain move
    12 red, 13 green, 14 blue
    15 colour effect    0 as mixed, 64 a rainbow along the pattern, 128 to 255 running along it, slow to fast
    16 draw             how much of the pattern is drawn, from its start

The part that gives light is a `<Laser>` geometry, as GDTF 1.2 describes laser projectors. The channels GDTF
has attributes for use them (the pattern is gobo wheel 1, its turning Gobo1Pos, the size Zoom); the
rest are named Laser...: LaserWidth, LaserHeight, LaserPosX, LaserPosY, LaserBeams, LaserSpeed, LaserColorEffect,
LaserDraw (core/include/vizcore/laser.h draws them). Not tried in a console yet.
"""
from __future__ import annotations

import io
import math
import uuid
import xml.etree.ElementTree as ET
import zipfile

import fixture_builder as fb

PATTERNS = ["Beam", "Fan", "Sheet", "Circle", "Square", "Triangle", "Star", "Cross", "Wave", "Spiral", "Grid", "Rain"]    # as the core's LaserPattern
MODE = "Standard"
CHANNELS = 16


def check(watts, scan):
    """A laser's power (watts, optical) and scan angle (degrees, edge to edge), or BuildError."""
    for value, low, high, what in ((watts, 0.1, 200, "A laser's power is between 0.1 and 200 watts."), (scan, 5, 120, "A scan angle is between 5 and 120 degrees.")):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise fb.BuildError(what)
    return float(watts), float(scan)


def name_of(watts, scan):
    return f"Show Laser {watts:g} W" + (f" {scan:g} deg" if scan != 60 else "")


def file_name(watts, scan):
    return f"Openviz@{name_of(watts, scan)}@Openviz.gdtf"


def _lines(pattern):
    """A pattern's lines or dots for its picture, within -1 to 1: (list of polylines, list of dots)."""
    turn = lambda k, n, r=1.0: (r * math.sin(2 * math.pi * k / n), r * math.cos(2 * math.pi * k / n))
    return {
        "Beam": ([], [(0, 0)]), "Fan": ([], [(-1 + 2 * k / 7, 0) for k in range(8)]), "Sheet": ([[(-1, 0), (1, 0)]], []),
        "Circle": ([[turn(k, 48) for k in range(49)]], []), "Square": ([[(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)]], []),
        "Triangle": ([[turn(k, 3) for k in range(4)]], []), "Star": ([[turn(k, 10, 0.42 if k % 2 else 1.0) for k in range(11)]], []),
        "Cross": ([[(-1, 0), (1, 0)], [(0, -1), (0, 1)]], []), "Wave": ([[(-1 + k / 24, math.sin(2 * math.pi * 0.75 * (-1 + k / 24))) for k in range(49)]], []),
        "Spiral": ([[(k / 72 * math.cos(5 * math.pi * k / 72), k / 72 * math.sin(5 * math.pi * k / 72)) for k in range(73)]], []),
        "Grid": ([], [(-1 + k / 2, -1 + n / 2) for k in range(5) for n in range(5)]),
        "Rain": ([], [(math.sin(k * 12.9898) * 43758.5453 % 1 * 2 - 1, math.sin(k * 78.233) * 12543.123 % 1 * 2 - 1) for k in range(1, 25)]),
    }[pattern]


def picture(pattern, size=128):
    """A pattern's picture for the console's gobo pool: white lines on black. A soft dot is set down at
    every half point along each line."""
    lines, dots = _lines(pattern)
    grey = [bytearray(size) for _ in range(size)]

    def stamp(x, y, radius):
        i0, j0 = (x * 0.8 + 1) * size / 2, (1 - y * 0.8) * size / 2
        for j in range(max(0, int(j0 - radius - 1)), min(size, int(j0 + radius + 2))):
            row = grey[j]
            for i in range(max(0, int(i0 - radius - 1)), min(size, int(i0 + radius + 2))):
                level = int((radius + 0.5 - math.hypot(i + 0.5 - i0, j + 0.5 - j0)) * 255)
                if level > row[i]:
                    row[i] = min(level, 255)

    for x, y in dots:
        stamp(x, y, size * 0.042)
    for line in lines:
        for (ax, ay), (bx, by) in zip(line, line[1:]):
            steps = max(1, int(math.hypot(bx - ax, by - ay) * size * 0.8))
            for k in range(steps + 1):
                stamp(ax + (bx - ax) * k / steps, ay + (by - ay) * k / steps, size * 0.022)
    return fb._png(size, size, [bytes(row) for row in grey])


def _channel(channels, slot, functions):
    """One channel: `functions` rows of (name, attribute, start, default, from, to, wheel, channel sets)."""
    channel = ET.SubElement(channels, "DMXChannel", {"DMXBreak": "1", "Offset": str(slot), "Highlight": "None", "Geometry": "Aperture"})
    logical = ET.SubElement(channel, "LogicalChannel", {"Attribute": functions[0][1], "Snap": "No", "Master": "None", "MibFade": "0.000000", "DMXChangeTimeLimit": "0.000000"})
    initial = functions[0]
    for name, attribute, start, default, low, high, wheel, sets in functions:
        function = fb._function(logical, name, attribute, f"{start}/1", f"{default}/1", low, high, wheel)
        fb._sets(function, sets)
        if name == "Open":
            initial = (name, attribute)
    channel.set("InitialFunction", f"Aperture_{functions[0][1]}.{functions[0][1]}.{initial[0]}")


def description(watts=10.0, scan=60.0):
    name = name_of(watts, scan)
    gdtf = ET.Element("GDTF", {"DataVersion": "1.2"})
    fixture = ET.SubElement(gdtf, "FixtureType", {
        "Name": name, "ShortName": name[:20], "LongName": name, "Manufacturer": "Openviz", "RefFT": "", "Thumbnail": "thumbnail", "CanHaveChildren": "Yes",
        "Description": "A show laser for planning, driven by DMX. Made by Openviz.",
        "FixtureTypeID": str(uuid.uuid5(uuid.NAMESPACE_URL, f"openviz:show-laser:{watts:g}:{scan:g}")).upper()})    # the same every time it is made
    definitions = ET.SubElement(fixture, "AttributeDefinitions")
    groups = ET.SubElement(definitions, "ActivationGroups")
    ET.SubElement(groups, "ActivationGroup", {"Name": "Gobo1"})
    features = ET.SubElement(definitions, "FeatureGroups")
    for group, kinds in (("Dimmer", ["Dimmer"]), ("Gobo", ["Gobo"]), ("Color", ["Color", "RGB"]), ("Beam", ["Beam"]), ("Focus", ["Focus"])):
        element = ET.SubElement(features, "FeatureGroup", {"Name": group, "Pretty": group})
        for kind in kinds:
            ET.SubElement(element, "Feature", {"Name": kind})
    attributes = ET.SubElement(definitions, "Attributes")
    for attribute, pretty, feature, unit, group in (
            ("Dimmer", "Dim", "Dimmer.Dimmer", "LuminousIntensity", ""), ("Shutter1", "Sh1", "Beam.Beam", "None", ""), ("Shutter1Strobe", "Strobe1", "Beam.Beam", "Frequency", ""),
            ("Gobo1", "Pattern", "Gobo.Gobo", "None", "Gobo1"), ("Gobo1Pos", "Rotate", "Gobo.Gobo", "Angle", "Gobo1"), ("Gobo1PosRotate", "Spin", "Gobo.Gobo", "AngularSpeed", "Gobo1"),
            ("Zoom", "Size", "Focus.Focus", "Angle", ""), ("LaserWidth", "Width", "Beam.Beam", "None", ""), ("LaserHeight", "Height", "Beam.Beam", "None", ""),
            ("LaserPosX", "X", "Beam.Beam", "Angle", ""), ("LaserPosY", "Y", "Beam.Beam", "Angle", ""), ("LaserBeams", "Beams", "Beam.Beam", "None", ""),
            ("LaserSpeed", "Speed", "Beam.Beam", "Frequency", ""), ("ColorAdd_R", "R", "Color.RGB", "ColorComponent", ""), ("ColorAdd_G", "G", "Color.RGB", "ColorComponent", ""),
            ("ColorAdd_B", "B", "Color.RGB", "ColorComponent", ""), ("LaserColorEffect", "Colour FX", "Color.Color", "None", ""), ("LaserDraw", "Draw", "Beam.Beam", "None", "")):
        entry = {"Name": attribute, "Pretty": pretty, "Feature": feature, "PhysicalUnit": unit}
        if group:
            entry["ActivationGroup"] = group
        ET.SubElement(attributes, "Attribute", entry)
    wheel = ET.SubElement(ET.SubElement(fixture, "Wheels"), "Wheel", {"Name": "Patterns"})
    for pattern in PATTERNS:
        ET.SubElement(wheel, "Slot", {"Name": pattern, "Color": fb.WHITE, "MediaFileName": f"Openviz Laser {pattern}"})
    properties = ET.SubElement(ET.SubElement(fixture, "PhysicalDescriptions"), "Properties")
    ET.SubElement(properties, "Weight", {"Value": f"{8 + watts * 0.8:.6f}"})                    # as show lasers of such powers weigh and draw, roughly
    ET.SubElement(properties, "PowerConsumption", {"Value": f"{100 + watts * 25:.6f}"})
    models = ET.SubElement(fixture, "Models")
    ET.SubElement(models, "Model", {"Name": "Body", "File": "Body", "Length": "0.340000", "Width": "0.260000", "Height": "0.424000", "PrimitiveType": "Undefined"})
    ET.SubElement(models, "Model", {"Name": "Window", "Length": "0.012000", "Width": "0.012000", "Height": "0.002000", "PrimitiveType": "Cylinder"})
    body = ET.SubElement(ET.SubElement(fixture, "Geometries"), "Geometry", {"Name": "Body", "Model": "Body", "Position": fb._matrix()})
    ET.SubElement(body, "Laser", {
        "Name": "Aperture", "Model": "Window", "Position": fb._matrix(-0.426), "ColorType": "RGB", "OutputStrength": f"{watts:.6f}", "Emitter": "",
        "BeamDiameter": "0.006000", "BeamDivergenceMin": "1.000000", "BeamDivergenceMax": "1.500000", "ScanAnglePan": f"{scan:.6f}", "ScanAngleTilt": f"{scan:.6f}", "ScanSpeed": "40.000000"})
    mode = ET.SubElement(ET.SubElement(fixture, "DMXModes"), "DMXMode", {"Name": MODE, "Geometry": "Body", "Description": ""})
    channels = ET.SubElement(mode, "DMXChannels")
    plain = lambda name, attribute, default=0, low=0.0, high=1.0: [(name, attribute, 0, default, low, high, "", [])]
    rows = [
        plain("Dimmer", "Dimmer"),
        [("Closed", "Shutter1", 0, 0, 0, 0, "", []), ("Open", "Shutter1", 32, 32, 1, 1, "", []), ("Strobe", "Shutter1Strobe", 64, 64, 1, 20, "", []), ("Open 2", "Shutter1", 224, 224, 1, 1, "", [])],
        [("Pattern", "Gobo1", 0, 0, 0, 1, "Patterns", [(pattern, f"{k * 21}/1", k + 1, None, None) for k, pattern in enumerate(PATTERNS)])],
        [("Angle", "Gobo1Pos", 0, 0, 0, 360, "Patterns", []), ("Turning", "Gobo1PosRotate", 128, 192, -180, 180, "Patterns", [("Still", "192/1", 0, 0, 0), ("Turning 2", "193/1", 0, 2.857, 180)])],
        plain("Size", "Zoom", 128, 0, scan),
        plain("Width", "LaserWidth", 255), plain("Height", "LaserHeight", 255),
        plain("X", "LaserPosX", 128, -scan / 2 * 256 / 255, scan / 2 * 254 / 255), plain("Y", "LaserPosY", 128, -scan / 2 * 256 / 255, scan / 2 * 254 / 255),    # 128 is the very middle
        plain("Beams", "LaserBeams", 0, 0, 31.875),
        plain("Speed", "LaserSpeed", 64, 0, 2),
        plain("Red", "ColorAdd_R", 255), plain("Green", "ColorAdd_G", 255), plain("Blue", "ColorAdd_B", 255),
        [("Colour Effect", "LaserColorEffect", 0, 0, 0, 3, "", [("As Mixed", "0/1", 0, 0, 0), ("Rainbow", "64/1", 0, 1, 1), ("Running Rainbow", "128/1", 0, 1.05, 3)])],
        plain("Draw", "LaserDraw", 255),
    ]
    for slot, functions in enumerate(rows, 1):
        _channel(channels, slot, functions)
    ET.SubElement(mode, "Relations")
    ET.SubElement(mode, "FTMacros")
    ET.SubElement(ET.SubElement(fixture, "Revisions"), "Revision", {"Text": "Openviz show laser", "UserID": "0"})
    ET.indent(gdtf, space="  ")
    return '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n' + ET.tostring(gdtf, encoding="unicode") + "\n"


def build(watts=10.0, scan=60.0):
    """The GDTF file (bytes) of a show laser."""
    watts, scan = check(watts, scan)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("description.xml", description(watts, scan))
        archive.writestr("thumbnail.png", picture("Fan"))
        # Hung by its top, its window underneath: turned to face the house as any fixture is.
        archive.writestr("models/gltf/Body.glb", fb.glb([(fb._box(-0.17, 0.17, -0.13, 0.13, -0.42, 0), fb.BODY), (fb._box(-0.045, 0.045, -0.045, 0.045, -0.424, -0.42), fb.LENS)]))
        for pattern in PATTERNS:
            archive.writestr(f"wheels/Openviz Laser {pattern}.png", picture(pattern))
    return out.getvalue()
