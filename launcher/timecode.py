"""Timecode: what it says, and a clock that follows it.

A timecode names a frame, "01:02:03:04", counted at one of four rates (RATES, numbered as MIDI and Art-Net
number them). It comes as MIDI timecode, a frame spread over eight small messages (Quarters), or as an
Art-Net packet of its own (dmx_packets.parse_arttimecode). A Clock is told each one with the time it came and says where
the timecode is now, between two of them and for a moment after the last: whether it runs, and at what
place, in seconds. It has no clock of its own, so it can be tested.
"""
from __future__ import annotations

import re

RATES = {0: 24.0, 1: 25.0, 2: 30000 / 1001, 3: 30.0}                       # the number MIDI and Art-Net give each: frames a second
NAMES = {0: "24 fps", 1: "25 fps", 2: "29.97 fps, drop frame", 3: "30 fps"}
HOLDS = 0.5         # seconds without a word after which timecode has stopped; until then it is taken to go on
JUMP = 0.1          # seconds off from where it should be: somebody has moved it


def seconds(hours, minutes, secs, frames, rate):
    """Where a timecode lies, in seconds from 00:00:00:00, or None if there is no such frame. Drop frame
    leaves out two numbers a minute, but not every tenth, so that it keeps to the clock."""
    if rate not in RATES or not (0 <= hours < 24 and 0 <= minutes < 60 and 0 <= secs < 60 and 0 <= frames < round(RATES[rate])):
        return None
    count = ((hours * 60 + minutes) * 60 + secs) * round(RATES[rate]) + frames
    if rate == 2:
        whole = hours * 60 + minutes
        count -= 2 * (whole - whole // 10)
    return count / RATES[rate]


def text(place, rate=3):
    """A place in seconds as a timecode at a rate."""
    count = max(int(round(place * RATES[rate], 4)), 0)
    if rate == 2:    # puts the numbers back that are left out: 17982 frames are ten minutes, 1798 a minute
        tens, rest = divmod(count, 17982)
        count += 18 * tens + (2 * ((rest - 2) // 1798) if rest >= 2 else 0)
    whole = round(RATES[rate])
    secs, frames = divmod(count, whole)
    return f"{secs // 3600 % 24:02d}:{secs // 60 % 60:02d}:{secs % 60:02d}:{frames:02d}"


def parse(words):
    """(hours, minutes, seconds, frames) of "1:02:03:04", "1:02:03" or "1", which is an hour; None if it is no timecode."""
    if not isinstance(words, str) or not re.fullmatch(r"\s*\d{1,2}(?:[:;.]\d{1,2}){0,3}\s*", words):
        return None
    parts = [int(part) for part in re.split(r"[:;.]", words.strip())]
    parts += [0] * (4 - len(parts))
    return tuple(parts) if parts[0] < 24 and parts[1] < 60 and parts[2] < 60 and parts[3] < 30 else None


class Quarters:
    """MIDI timecode's quarter frames: eight messages, two frames long together, each with half a
    number. Told each message's byte, it answers with the timecode as it is at that moment once all eight
    have come in order, else None. (hours, minutes, seconds, frames, rate), frames with a fraction."""

    def __init__(self):
        self.parts = {}
        self.next = 0

    def heard(self, byte):
        piece, value = byte >> 4 & 7, byte & 15
        if piece != self.next:
            self.parts = {}
            self.next = 0
            if piece:
                return None    # in the middle, or running backwards: from the next beginning on
        self.parts[piece] = value
        self.next = (piece + 1) % 8
        if piece != 7 or len(self.parts) < 8:
            return None
        part, self.parts = self.parts, {}
        made = ((part[6] | (part[7] & 1) << 4), part[4] | part[5] << 4, part[2] | part[3] << 4, part[0] | part[1] << 4, part[7] >> 1 & 3)
        # It names the frame the first of the eight came at; the last came seven quarters later.
        return made if seconds(*made) is not None else None


LATER = 7 / 4    # frames between what Quarters.heard names and when it says so


class Clock:
    """Where timecode is. Told `heard(place, rate, source, now)`; asked `at(now)`: a place in seconds
    while it runs, else None."""

    def __init__(self):
        self.offset = None      # its place less our time
        self.last = -1e9        # when it was last heard
        self.place = 0.0        # what it last said
        self.rate = 3
        self.source = ""
        self.jumps = 0

    def heard(self, place, rate, source, now):
        """Small differences are how messages travel and are evened out; a large one is a jump. What says
        the same place again stands still. Of two sources at once the one heard first counts, until it stops."""
        running = now - self.last <= HOLDS
        if running and source != self.source:
            return
        if source == self.source and self.offset is not None and abs(place - self.place) < 1e-6:
            return    # standing: sent again and again by some
        offset = place - now
        if self.offset is None or not running or abs(offset - self.offset) > JUMP:
            self.offset = offset
            self.jumps += 1
        else:
            self.offset += (offset - self.offset) * 0.1
        self.last, self.place, self.rate, self.source = now, place, rate, source

    def stands(self, place, rate, source, now):
        """It has been put somewhere without running, as when somebody moves it by hand."""
        if now - self.last > HOLDS or source == self.source:
            self.offset, self.last, self.place, self.rate, self.source = place - now, -1e9, place, rate, source

    def at(self, now):
        return self.offset + now if self.offset is not None and now - self.last <= HOLDS else None

    def state(self, now):
        place = self.at(now)
        return {"running": place is not None, "text": text(self.place if place is None else place, self.rate) if self.offset is not None else "", "rate": NAMES[self.rate] if self.offset is not None else "", "source": self.source}
