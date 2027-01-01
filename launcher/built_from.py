"""What something here was built from, kept beside it, so that "up to date" is what the files say.

Dates do not say it. An update's files carry the date they were published, which can be older than a
build made with the version before, and then old code passed for current; and files that an update only
wrote again, with nothing new in them, had everything built anew. So a build that succeeds leaves a
list of its sources' checksums beside what it made (NAME), with the dates of what it made: somebody
else's later build makes the list void, and then the dates are all there is to go by.

Sources are {name: path}, what was built is {name: path} too. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import time

NAME = "openviz-built-from.json"
LATER = 2_000_000_000    # nanoseconds

_known = {}    # path -> (size, date, checksum): a file is only read again once it has changed


def files(prefix, base, folders, endings):
    """{prefix/name: path} of every source under these folders of `base`."""
    out = {}
    for folder in folders:
        for where, _, entries in os.walk(os.path.join(base, folder)):
            for entry in entries:
                if entry.endswith(endings):
                    path = os.path.join(where, entry)
                    out[f"{prefix}/{os.path.relpath(path, base).replace(os.sep, '/')}"] = path
    return out


def marks(sources):
    """{name: checksum} of the sources as they are now."""
    out = {}
    for name, path in sources.items():
        try:
            facts = os.stat(path)
            kept = _known.get(path)
            if not kept or kept[:2] != (facts.st_size, facts.st_mtime_ns):
                with open(path, "rb") as handle:
                    kept = (facts.st_size, facts.st_mtime_ns, hashlib.sha256(handle.read()).hexdigest())
                _known[path] = kept
            out[name] = kept[2]
        except OSError:
            continue    # gone since it was listed
    return out


def dates(built):
    out = {}
    for name, path in built.items():
        try:
            out[name] = os.stat(path).st_mtime_ns
        except OSError:
            continue
    return out


def write(folder, made_from, built):
    """Keeps what `marks` said before the build, beside what the build made."""
    path = os.path.join(folder, NAME)
    try:
        with open(path + ".part", "w", encoding="utf-8") as handle:
            json.dump({"built": dates(built), "from": made_from}, handle, indent=0, sort_keys=True)
        os.replace(path + ".part", path)
    except OSError:
        pass    # without it the dates are gone by


def changed(folder, sources, built):
    """The names of the sources that are not as they were when this was built, or None if that is not known."""
    try:
        with open(os.path.join(folder, NAME), encoding="utf-8") as handle:
            kept = json.load(handle)
        was, when = kept["from"], kept["built"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(was, dict) or not built or when != dates(built):
        return None
    now = marks(sources)
    return sorted(name for name in {*was, *now} if was.get(name) != now.get(name))


def freshen(folder, sources, built):
    """Before a build: compilers' tools go by dates, and would leave a changed source with an old date out. Such get a new
    one, and one that is later than what is built by more than Unreal's build lets pass as the same moment (a second)."""
    newest = max(dates(built).values(), default=0) + LATER
    for name in changed(folder, sources, built) or ():
        try:
            if name in sources and os.stat(sources[name]).st_mtime_ns < newest:
                when = max(time.time_ns(), newest)
                os.utime(sources[name], ns=(when, when))
        except OSError:
            continue
