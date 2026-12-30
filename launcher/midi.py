"""MIDI in, with nothing but what the system brings: CoreMIDI on a Mac, winmm on Windows, through ctypes.

`Parser` turns the bytes of one input into events:

    ("note", channel, number, velocity)      velocity 0: let go. Channels count from 1
    ("cc", channel, number, value)           a controller: 0 to 127
    ("program", channel, number)
    ("bend", channel, value)                 0 to 16383; what motor faders send
    ("quarter", byte)                        a quarter frame of MIDI timecode
    ("timecode", hours, minutes, seconds, frames, rate)    a whole one, as sent when timecode is moved by hand

`Listener` opens the inputs of this computer, all or the one named, keeps to them as devices are plugged in
and out, and calls `heard(input, event, when)` from the system's own thread: it has to be quick. Nothing is
ever sent.

    python3 launcher/midi.py            lists the inputs and prints what comes in
"""
from __future__ import annotations

import ctypes
import ctypes.util
import sys
import threading
import time


class Parser:
    """The bytes of one input, in whatever pieces they come."""

    def __init__(self):
        self.status = 0       # what the next data bytes belong to (a status byte need not be sent again)
        self.data = []
        self.long = None      # a system exclusive message that has begun

    def feed(self, data):
        out = []
        for byte in data:
            if byte >= 0xF8:
                continue    # clock, start, stop and the like may come in the middle of anything
            if byte == 0xF7:
                if self.long is not None:
                    out += self._exclusive(bytes(self.long))
                self.long = None
                continue
            if byte >= 0x80:
                self.long = bytearray() if byte == 0xF0 else None
                self.status = byte if byte != 0xF0 else 0
                self.data = []
                continue
            if self.long is not None:
                if len(self.long) < 1024:
                    self.long.append(byte)
                continue
            if not self.status:
                continue
            self.data.append(byte)
            kind = self.status & 0xF0
            if len(self.data) < (1 if kind in (0xC0, 0xD0) or self.status in (0xF1, 0xF3) else 2):
                continue
            data_, self.data = self.data, []
            channel = (self.status & 15) + 1
            if self.status == 0xF1:
                out.append(("quarter", data_[0]))
            elif kind in (0x80, 0x90):
                out.append(("note", channel, data_[0], data_[1] if kind == 0x90 else 0))
            elif kind == 0xB0:
                out.append(("cc", channel, data_[0], data_[1]))
            elif kind == 0xC0:
                out.append(("program", channel, data_[0]))
            elif kind == 0xE0:
                out.append(("bend", channel, data_[0] | data_[1] << 7))
            if self.status >= 0xF0:
                self.status = 0
        return out

    @staticmethod
    def _exclusive(data):
        if len(data) == 8 and data[0] == 0x7F and data[2] == 0x01 and data[3] == 0x01:    # full timecode, whichever device it is for
            return [("timecode", data[4] & 0x1F, data[5], data[6], data[7], data[4] >> 5 & 3)]
        return []


def told(event):
    """An event in words."""
    kind = event[0]
    if kind == "note":
        return f"Note {event[2]} on channel {event[1]}, " + (f"pressed ({event[3]})" if event[3] else "released")
    if kind == "cc":
        return f"Controller {event[2]} on channel {event[1]} at {event[3]}"
    if kind == "program":
        return f"Program {event[2]} on channel {event[1]}"
    if kind == "bend":
        return f"Pitch bend on channel {event[1]} at {event[2]}"
    return ""


class _Mac:
    """CoreMIDI. Its list of inputs is only kept up to date for a program that runs an event loop on the
    thread it was first used from: that is what `turn` does."""

    def __init__(self, take):
        self.midi = ctypes.CDLL("/System/Library/Frameworks/CoreMIDI.framework/CoreMIDI")
        self.core = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        midi, core = self.midi, self.core
        self.READ = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        core.CFStringCreateWithCString.restype = ctypes.c_void_p
        core.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        core.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        core.CFRelease.argtypes = [ctypes.c_void_p]
        core.CFRunLoopRunInMode.restype = ctypes.c_int32
        core.CFRunLoopRunInMode.argtypes = [ctypes.c_void_p, ctypes.c_double, ctypes.c_bool]
        midi.MIDIClientCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        midi.MIDIInputPortCreate.argtypes = [ctypes.c_uint32, ctypes.c_void_p, self.READ, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        midi.MIDIGetNumberOfSources.restype = ctypes.c_ulong
        midi.MIDIGetSource.restype = ctypes.c_uint32
        midi.MIDIGetSource.argtypes = [ctypes.c_ulong]
        midi.MIDIPortConnectSource.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        midi.MIDIPortDisconnectSource.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        midi.MIDIObjectGetStringProperty.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        midi.MIDIClientDispose.argtypes = [ctypes.c_uint32]
        self.mode = ctypes.c_void_p.in_dll(core, "kCFRunLoopDefaultMode")
        self.display = ctypes.c_void_p.in_dll(midi, "kMIDIPropertyDisplayName")
        self.client, self.port = ctypes.c_uint32(), ctypes.c_uint32()
        name = self._string("Openviz")
        error = midi.MIDIClientCreate(name, None, None, ctypes.byref(self.client))
        self.take = take
        self.reader = self.READ(self._read)    # kept: the system holds on to it
        error = error or midi.MIDIInputPortCreate(self.client, name, self.reader, None, ctypes.byref(self.port))
        core.CFRelease(name)
        if error:
            raise OSError(f"CoreMIDI said {error}")

    def _string(self, words):
        return self.core.CFStringCreateWithCString(None, words.encode(), 0x08000100)

    def _read(self, packets, _, source):
        """A MIDIPacketList: how many, then each {when (8 bytes), length (2), data}, on a Mac with Apple's
        chip each beginning at a multiple of four."""
        try:
            now = time.monotonic()
            count, at = ctypes.c_uint32.from_address(packets).value, packets + 4
            for _ in range(count):
                length = ctypes.c_uint16.from_address(at + 8).value
                self.take(source or 0, ctypes.string_at(at + 10, length), now)
                at += 10 + length
                if ARM:
                    at = at + 3 & ~3
        except Exception as error:    # nothing may go up into CoreMIDI
            print(f"MIDI could not be read: {error}", file=sys.stderr, flush=True)

    def inputs(self):
        """{endpoint: name}."""
        out = {}
        for index in range(self.midi.MIDIGetNumberOfSources()):
            source, text = self.midi.MIDIGetSource(index), ctypes.c_void_p()
            buffer = ctypes.create_string_buffer(512)
            if source and not self.midi.MIDIObjectGetStringProperty(source, self.display, ctypes.byref(text)) and text:
                self.core.CFStringGetCString(text, buffer, 512, 0x08000100)
                self.core.CFRelease(text)
            if source:
                out[source] = buffer.value.decode("utf-8", "replace") or f"Input {index + 1}"
        return out

    def connect(self, source):
        return self.midi.MIDIPortConnectSource(self.port, source, ctypes.c_void_p(source)) == 0

    def disconnect(self, source):
        self.midi.MIDIPortDisconnectSource(self.port, source)

    def turn(self, seconds):
        if self.core.CFRunLoopRunInMode(self.mode, seconds, False) == 1:    # "finished": nothing to wait for there
            time.sleep(seconds)

    def close(self):
        self.midi.MIDIClientDispose(self.client)


ARM = False
if sys.platform == "darwin":
    import platform
    ARM = platform.machine() == "arm64"


class _Windows:
    """winmm. Short messages only: timecode moved by hand (a long message) is taken up when it runs."""

    class Caps(ctypes.Structure):
        _fields_ = [("maker", ctypes.c_uint16), ("product", ctypes.c_uint16), ("version", ctypes.c_uint32), ("name", ctypes.c_wchar * 32), ("support", ctypes.c_uint32)]

    def __init__(self, take):
        self.winmm = ctypes.WinDLL("winmm")
        self.HEAR = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t)
        self.winmm.midiInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint, self.HEAR, ctypes.c_size_t, ctypes.c_uint32]
        self.winmm.midiInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.c_void_p, ctypes.c_uint]
        for call in ("midiInStart", "midiInStop", "midiInClose"):
            getattr(self.winmm, call).argtypes = [ctypes.c_void_p]
        self.take = take
        self.hearer = self.HEAR(self._hear)
        self.open = {}

    def _hear(self, _, message, source, data, when):
        if message == 0x3C3:    # MIM_DATA: status and up to two data bytes in one number
            status = data & 0xFF
            count = 1 if status in (0xF1, 0xF3) or status & 0xF0 in (0xC0, 0xD0) else 2
            self.take(source, bytes([status] + [data >> 8 * (k + 1) & 0x7F for k in range(count)]), time.monotonic())

    def inputs(self):
        out = {}
        for index in range(self.winmm.midiInGetNumDevs()):
            caps = self.Caps()
            if not self.winmm.midiInGetDevCapsW(index, ctypes.byref(caps), ctypes.sizeof(caps)):
                out[index + 1] = caps.name or f"Input {index + 1}"
        return out

    def connect(self, source):
        handle = ctypes.c_void_p()
        if self.winmm.midiInOpen(ctypes.byref(handle), source - 1, self.hearer, source, 0x30000):    # CALLBACK_FUNCTION
            return False
        self.open[source] = handle
        return self.winmm.midiInStart(handle) == 0

    def disconnect(self, source):
        handle = self.open.pop(source, None)
        if handle:
            self.winmm.midiInStop(handle)
            self.winmm.midiInClose(handle)

    def turn(self, seconds):
        time.sleep(seconds)

    def close(self):
        for source in list(self.open):
            self.disconnect(source)


def system():
    """What opens MIDI inputs on this computer, or None."""
    return _Mac if sys.platform == "darwin" else _Windows if sys.platform == "win32" else None


class Listener(threading.Thread):
    """Hears the inputs of this computer: all of them, or the one called `only`."""

    LOOKS = 1.0    # seconds between two looks at which inputs there are

    def __init__(self, heard, only="", make=None):
        super().__init__(daemon=True)
        self.heard = heard
        self.only = only
        self.make = make or system()
        self.names = []         # the inputs there are
        self.listening = []     # those that are open
        self.trouble = ""
        self._parsers = {}
        self._halt = threading.Event()

    def _take(self, source, data, now):
        name, parser = self._parsers.get(source, (None, None))
        for event in parser.feed(data) if parser else ():
            self.heard(name, event, now)

    def run(self):
        if not self.make:
            self.trouble = "MIDI is only heard on a Mac or on Windows."
            return
        try:
            inputs = self.make(self._take)
        except (OSError, AttributeError, ValueError) as error:
            self.trouble = f"This computer's MIDI could not be opened ({error})."
            return
        connected = {}
        try:
            while not self._halt.is_set():
                there = inputs.inputs()
                for source in [source for source, name in connected.items() if there.get(source) != name]:
                    inputs.disconnect(source)
                    connected.pop(source)
                    self._parsers.pop(source, None)
                refused = []
                for source, name in there.items():
                    if source in connected or (self.only and name != self.only):
                        continue
                    self._parsers[source] = (name, Parser())
                    if inputs.connect(source):
                        connected[source] = name
                    else:
                        self._parsers.pop(source, None)
                        refused.append(name)
                self.names, self.listening = sorted(there.values()), sorted(connected.values())
                self.trouble = f"{', '.join(refused)} could not be opened: another program may be using it." if refused else ""
                inputs.turn(self.LOOKS)
        finally:
            for source in connected:
                inputs.disconnect(source)
            inputs.close()

    def stop(self):
        self._halt.set()
        if self.is_alive():
            self.join(timeout=3)


def main():
    listener = Listener(lambda name, event, when: print(f"{when:.3f}  {name}: {told(event) or event}", flush=True))
    listener.start()
    time.sleep(0.5)
    print("\n".join(listener.names) or "This computer has no MIDI inputs.", listener.trouble, sep="\n", flush=True)
    try:
        while listener.is_alive():
            time.sleep(1)
    except KeyboardInterrupt:
        listener.stop()


if __name__ == "__main__":
    main()
