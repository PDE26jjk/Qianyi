"""Sparse local cloth poses and versioned restart records, without executable data."""
from dataclasses import dataclass
from hashlib import blake2b
from itertools import groupby
from pathlib import Path
import sqlite3
import zlib

import numpy as np


def disk_path(filepath, scene_name):
    if not filepath:
        raise ValueError("Save the blend before using a disk cache")
    name = blake2b(scene_name.encode(), digest_size=8).hexdigest()
    return Path(filepath + ".qianyi-" + name + ".sqlite3")


def ranges(frames):
    """Group a sparse index, never iterate across a hole."""
    result = []
    for _, group in groupby(enumerate(sorted(frames)), lambda pair: pair[1]-pair[0]):
        first = last = next(group)[1]
        for _, last in group:
            pass
        result.append((first, last))
    return result


@dataclass(frozen=True)
class Entry:
    segment: str
    stale: bool
    pose_bytes: int
    state_bytes: int


def checksum(meta, pose, state):
    # Accidental corruption detection. Avoid compressing transient float buffers on the UI thread.
    value = zlib.crc32(repr(meta).encode())
    return zlib.crc32(state, zlib.crc32(pose, value)).to_bytes(4, 'little')


class FrameStore:
    """One scene. Frame metadata stays resident, disk payloads remain lazy."""
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.index = {}
        self.size = 0
        self.db = None
        self._bands = None
        self._last = None
        self.layouts = {}
        self._display = None
        if self.path is None or self.path.exists():
            self._open()

    def _open(self):
        if self.path and self.path.is_symlink():
            raise ValueError("Refusing a linked cache file")
        existing = self.path and self.path.exists()
        db = sqlite3.connect(str(self.path or ":memory:"), timeout=.15)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA cache_size=-4096")
            if existing:
                if db.execute("PRAGMA application_id").fetchone()[0] != 0x51594333:
                    raise ValueError("Not a Qianyi animation cache")
            else:
                db.execute("PRAGMA auto_vacuum=FULL")
                db.execute("""CREATE TABLE frames(
                    frame INTEGER PRIMARY KEY, segment TEXT NOT NULL,
                    layout TEXT NOT NULL, binding TEXT NOT NULL, driver TEXT NOT NULL,
                    pose BLOB NOT NULL, state BLOB NOT NULL, digest BLOB NOT NULL)""")
                db.execute("CREATE INDEX frames_segment ON frames(segment,frame)")
                # Keep invalidation away from the large pose blobs.
                db.execute("CREATE TABLE stale(frame INTEGER PRIMARY KEY)")
                db.execute("PRAGMA application_id=0x51594333")
            # SQLite rows contain immutable metadata only.
            for f, seg, stale, p, s in db.execute(
                    "SELECT f.frame,segment,s.frame IS NOT NULL,length(pose),length(state) "
                    "FROM frames f LEFT JOIN stale s ON s.frame=f.frame"):
                if seg not in self.layouts:
                    self.layouts[seg] = db.execute("SELECT layout FROM frames WHERE frame=?", (f,)).fetchone()[0]
                self.index[f] = Entry(seg, bool(stale), p, s)
                self.size += p+s
            self.db = db
            self._version = db.execute("PRAGMA data_version").fetchone()[0]
            self._last = max(self.index, default=None)
        except Exception:
            db.close()
            raise

    def _lock_writer(self):
        self.db.execute("BEGIN IMMEDIATE")
        if self.path and self.db.execute("PRAGMA data_version").fetchone()[0] != self._version:
            raise ValueError("Cache changed in another process. Reopen before recording")

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    @property
    def bands(self):
        if self._bands is None:
            self._bands = tuple(sorted((a, b, flag) for flag in (False, True)
                                       for a, b in ranges(f for f, row in self.index.items() if row.stale == flag)))
        return self._bands

    def display_bands(self, layout):
        if self._display is None or self._display[0] != layout:
            if all(value == layout for value in self.layouts.values()):
                return self.bands
            # A foreign layout is stronger than stale. It cannot even be displayed.
            groups = {0: [], 1: [], 2: []}
            for f, entry in self.index.items():
                flag = 2 if self.layouts[entry.segment] != layout else int(entry.stale)
                groups[flag].append(f)
            self._display = layout, tuple(sorted((a, b, flag) for flag, frames in groups.items()
                                                 for a, b in ranges(frames)))
        return self._display[1]

    def write(self, frame, segment, layout, binding, driver, vertices, checkpoint=b""):
        values = np.ascontiguousarray(vertices, dtype='<f4').reshape(-1)
        if not values.size or not np.isfinite(values).all():
            raise ValueError("Invalid cloth positions")
        pose = memoryview(values).cast('B')
        if self.layouts.get(segment, layout) != layout:
            raise ValueError("Recording layout changed")
        state = checkpoint
        meta = (frame, segment, layout, binding, driver)
        digest = checksum(meta, pose, state)
        old = self.index.get(frame)
        replaced = old and not old.stale
        if self.db is None:
            self._open()
        with self.db:
            self._lock_writer()
            if replaced:
                self.db.execute("INSERT OR IGNORE INTO stale SELECT frame FROM frames "
                                "WHERE segment=? AND frame>?", (old.segment, frame))
            if old and old.stale:
                self.db.execute("DELETE FROM stale WHERE frame=?", (frame,))
            self.db.execute("INSERT OR REPLACE INTO frames VALUES(?,?,?,?,?,?,?,?)",
                            (frame, segment, layout, binding, driver, pose, state, digest))
        if replaced:
            for f, row in self.index.items():  # Each affected row belongs to an older continuation.
                if f > frame and row.segment == old.segment:
                    self.index[f] = Entry(row.segment, True, row.pose_bytes, row.state_bytes)
        if old:
            self.size -= old.pose_bytes+old.state_bytes
        self.layouts[segment] = layout
        self._display = None
        self.index[frame] = Entry(segment, False, len(pose), len(state))
        self.size += len(pose)+len(state)
        if self._bands and self._last is not None and frame == self._last+1 and not self._bands[-1][2]:
            self._bands = self._bands[:-1]+((self._bands[-1][0], frame, False),)
        else:
            self._bands = None
        self._last = max(self._last, frame) if self._last is not None else frame

    def read(self, frame, *, restore=False):
        if frame not in self.index:
            raise ValueError("Frame is not cached")
        row = self.db.execute(
            "SELECT segment,layout,binding,driver,pose,state,digest FROM frames WHERE frame=?",
            (frame,)).fetchone()
        if not row:
            raise ValueError("Cache changed on disk. Reopen the project")
        seg, layout, binding, driver, pose, state, digest = row
        if seg != self.index[frame].segment or checksum(
                (frame, seg, layout, binding, driver), pose, state) != digest:
            raise ValueError("Damaged animation cache frame")
        vertices = np.frombuffer(pose, dtype='<f4')
        if not np.isfinite(vertices).all():
            raise ValueError("Invalid cached coordinates")
        return layout, binding, driver, vertices, state if restore else b""

    def seal(self, frame, checkpoint):
        """Persist the final accepted state so a normal stop needs no replay."""
        if frame not in self.index or self.index[frame].state_bytes:
            return
        row = self.index[frame]
        layout, binding, driver, pose, _ = self.read(frame)
        meta = (frame, row.segment, layout, binding, driver)
        digest = checksum(meta, pose, checkpoint)
        with self.db:
            self._lock_writer()
            self.db.execute("UPDATE frames SET state=?,digest=? WHERE frame=?", (checkpoint, digest, frame))
        self.index[frame] = Entry(row.segment, row.stale, row.pose_bytes, len(checkpoint))
        self.size += len(checkpoint)

    def restart_frame(self, frame):
        current = self.index.get(frame)
        if current is None or current.stale:
            raise ValueError("Choose a cached frame outside a stale range")
        while (row := self.index.get(frame)) and row.segment == current.segment and not row.stale:
            if row.state_bytes:
                return frame
            frame -= 1
        raise ValueError("No compatible checkpoint in this segment")

    def clear(self, after=None):
        if not self.index:
            return
        with self.db:
            self._lock_writer()
            if after is None:
                self.db.execute("DELETE FROM stale")
                self.db.execute("DELETE FROM frames")
            else:
                self.db.execute("DELETE FROM stale WHERE frame>?", (after,))
                self.db.execute("DELETE FROM frames WHERE frame>?", (after,))
        for f in tuple(self.index):  # Retire the rows deleted in the transaction.
            if after is None or f > after:
                row = self.index.pop(f)
                self.size -= row.pose_bytes+row.state_bytes
        self._bands = None
        self._last = max(self.index, default=None)
        self._display = None
        self.layouts = {row.segment: self.layouts[row.segment] for row in self.index.values()}
