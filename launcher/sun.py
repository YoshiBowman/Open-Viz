"""When the sun rises and sets, to about a minute: the sunrise equation, for a day and a place on Earth."""
from __future__ import annotations

import math
import time

NOON_2000 = 2451545.0       # the Julian day the equation counts from
EPOCH = 2440587.5           # the Julian day of 1970


def times(day, latitude, longitude):
    """(sunrise, sunset) of a local day (a time.localtime of any moment of it) as seconds since 1970, for
    degrees north and east. None where the sun does not rise or does not set that day."""
    noon = time.mktime((day.tm_year, day.tm_mon, day.tm_mday, 12, 0, 0, 0, 0, -1)) / 86400 + EPOCH
    count = round(noon - NOON_2000 - 0.0008 + longitude / 360)    # the day whose solar noon is nearest the clock's
    mean = count - longitude / 360
    turn = math.radians((357.5291 + 0.98560028 * mean) % 360)
    centre = 1.9148 * math.sin(turn) + 0.02 * math.sin(2 * turn) + 0.0003 * math.sin(3 * turn)
    along = math.radians((math.degrees(turn) + centre + 180 + 102.9372) % 360)
    transit = NOON_2000 + mean + 0.0053 * math.sin(turn) - 0.0069 * math.sin(2 * along)
    tilt = math.asin(math.sin(along) * math.sin(math.radians(23.4397)))
    north = math.radians(latitude)
    # 0.833 degrees below the horizon: half the sun's disc, and how far the air bends its light.
    half = (math.sin(math.radians(-0.833)) - math.sin(north) * math.sin(tilt)) / max(math.cos(north) * math.cos(tilt), 1e-9)
    if not -1 <= half <= 1:
        return None
    share = math.degrees(math.acos(half)) / 360
    return (transit - share - EPOCH) * 86400, (transit + share - EPOCH) * 86400
