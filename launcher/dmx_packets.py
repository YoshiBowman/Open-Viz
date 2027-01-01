"""Reading and writing the two kinds of DMX-over-network packet Openviz deals in.

Read the way a fixture would read them, not the way a conformance checker would: a console whose
packets bend the standard somewhere (an oddly formed sender id, say) is still a console. The strict
checkers in tools/dmx_sender/verify_capture.py are for testing our own sender.
"""
from __future__ import annotations

import struct

SACN_PORT = 5568
ARTNET_PORT = 6454
ACN_ID = b"ASC-E1.17\x00\x00\x00"


PER_ADDRESS_PRIORITY = 0xDD    # ETC's START code for a priority per slot, sent beside the levels (E1.31's draft extension)


def read_sacn(data):
    """What an E1.31 packet says, as a dict, or None if it is nothing Openviz takes.

    A data packet with START code 0 ("levels") or 0xDD ("priorities": one priority per slot,
    0 meaning that this source does not drive that slot, 1 to 200 its priority there):
    {"kind", "universe", "priority", "source", "slots", "terminated", "name", "sync"}, where
    "slots" are the levels or the priorities and "sync" the synchronisation address the levels
    wait for (0: none). A synchronisation packet (E1.31-2016): {"kind": "sync", "source",
    "sync"}. Preview data is for visualizers that asked for it, not for the rig, and is passed by."""
    if len(data) < 49 or data[4:16] != ACN_ID:
        return None
    root = struct.unpack_from(">I", data, 18)[0]
    if root == 0x00000008 and struct.unpack_from(">I", data, 40)[0] == 0x00000001:
        sync = struct.unpack_from(">H", data, 45)[0]
        return {"kind": "sync", "source": bytes(data[22:38]), "sync": sync} if 1 <= sync <= 63999 else None
    if len(data) < 126 or root != 0x00000004 or struct.unpack_from(">I", data, 40)[0] != 0x00000002:
        return None    # discovery and the like
    if data[117] != 0x02 or data[125] not in (0x00, PER_ADDRESS_PRIORITY):
        return None    # not a DMP "set property", or another START code (RDM, text): not levels
    options = data[112]
    if options & 0x80:
        return None    # preview data
    count = struct.unpack_from(">H", data, 123)[0] - 1    # the count includes the START code
    if count < 0 or count > 512 or len(data) < 126 + count:
        return None
    universe = struct.unpack_from(">H", data, 113)[0]
    if not 1 <= universe <= 63999:
        return None
    sync = struct.unpack_from(">H", data, 109)[0]
    return {"kind": "levels" if data[125] == 0 else "priorities", "universe": universe, "priority": data[108], "source": bytes(data[22:38]),
            "slots": bytes(data[126:126 + count]), "terminated": bool(options & 0x40),
            "name": bytes(data[44:108]).split(b"\x00", 1)[0].decode("utf-8", "replace"), "sync": sync if sync <= 63999 else 0}


def parse_sacn(data):
    """(universe, priority, source id, levels, terminated, source name) of an E1.31 data packet carrying DMX levels, else None."""
    said = read_sacn(data)
    if not said or said["kind"] != "levels":
        return None
    return said["universe"], said["priority"], said["source"], said["slots"], said["terminated"], said["name"]


def sacn(universe, sequence, levels, source, name="Openviz", priority=100, ended=False):
    """An E1.31 data packet with a universe's levels; with `ended`, one that says the stream is over."""
    slots = bytes(levels)[:512]
    dmp = struct.pack(">HBBHHH", 0x7000 | (11 + len(slots)), 0x02, 0xA1, 0x0000, 0x0001, len(slots) + 1) + b"\x00" + slots
    framing = struct.pack(">HI", 0x7000 | (77 + len(dmp)), 0x00000002) + name.encode("utf-8")[:63].decode("utf-8", "ignore").encode("utf-8").ljust(64, b"\0")
    framing += struct.pack(">BHBBH", priority, 0, sequence & 0xFF, 0x40 if ended else 0x00, universe)
    root = struct.pack(">HI", 0x7000 | (22 + len(framing) + len(dmp)), 0x00000004) + bytes(source)[:16].ljust(16, b"\0")
    return struct.pack(">HH", 0x0010, 0x0000) + ACN_ID + root + framing + dmp


def sacn_sync(source, sync, sequence=0):
    """An E1.31 synchronisation packet: the levels sent with this synchronisation address are to be used now."""
    framing = struct.pack(">HIBHH", 0x7000 | 11, 0x00000001, sequence & 0xFF, sync, 0)
    root = struct.pack(">HI", 0x7000 | (22 + len(framing)), 0x00000008) + bytes(source)[:16].ljust(16, b"\0")
    return struct.pack(">HH", 0x0010, 0x0000) + ACN_ID + root + framing


def is_artsync(data):
    """Whether a datagram is an ArtSync: the ArtDmx sent before it by the same sender are to be shown now."""
    return len(data) >= 12 and data[:8] == b"Art-Net\x00" and data[8] | data[9] << 8 == 0x5200


def artsync():
    return b"Art-Net\x00" + struct.pack("<H", 0x5200) + struct.pack(">HBB", 14, 0, 0)


def parse_arttimecode(data):
    """(hours, minutes, seconds, frames, rate) of an ArtTimeCode packet, else None. Its rates are numbered as MIDI's (timecode.RATES)."""
    if len(data) < 19 or data[:8] != b"Art-Net\x00" or data[8] | data[9] << 8 != 0x9700:
        return None
    frames, secs, minutes, hours, rate = data[14:19]
    return (hours, minutes, secs, frames, rate) if hours < 24 and minutes < 60 and secs < 60 and frames < 30 and rate < 4 else None


def arttimecode(hours, minutes, secs, frames, rate):
    return b"Art-Net\x00" + struct.pack("<H", 0x9700) + struct.pack(">HBB", 14, 0, 0) + bytes((frames, secs, minutes, hours, rate))


def parse_artdmx(data):
    """(universe, levels) of an ArtDmx packet, else None: the name, the opcode, and as many levels as its length field says."""
    if len(data) < 18 or data[:8] != b"Art-Net\x00" or data[8] | data[9] << 8 != 0x5000:
        return None
    count = data[16] << 8 | data[17]
    if not 1 <= count <= 512 or len(data) < 18 + count:
        return None
    return data[14] | (data[15] & 0x7F) << 8, bytes(data[18:18 + count])


def whole(levels):
    """A universe's levels as all 512 slots, the rest at zero. Unreal's Art-Net reader takes
    512 slots out of every packet whatever length it states: a shorter one fails to read and is
    then a universe of zeros. So what is passed to Unreal is always passed whole."""
    return levels if len(levels) >= 512 else levels + bytes(512 - len(levels))


def artdmx(universe, sequence, levels):
    """An ArtDmx packet. Art-Net asks for an even number of slots, at least two."""
    if len(levels) % 2 or len(levels) < 2:
        levels = levels + bytes(max(2 - len(levels), len(levels) % 2))
    return (b"Art-Net\x00" + struct.pack("<H", 0x5000) + struct.pack(">HBBBBH", 14, sequence, 0, universe & 0xFF, universe >> 8, len(levels))
            + levels)
