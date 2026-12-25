"""Run with python -m unittest tools.test_animation_cache outside Blender."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

module = Path(__file__).resolve().parents[1]/"Qianyi"/"simulation"/"animation_cache.py"
spec = importlib.util.spec_from_file_location("animation_cache", module)
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)


def write(store, frame, segment, state=b""):
    store.write(frame, segment, "layout", "binding", "driver",
                np.full(6, float(frame), "f"), state)


class FrameTests(unittest.TestCase):
    def test_ranges_and_stale_tail(self):
        s = cache.FrameStore()
        self.addCleanup(s.close)
        for f in (20, 21, 22, 23):
            write(s, f, "late", b"a" if f == 20 else b"")
        write(s, 1, "early", b"b")
        write(s, 2, "early")
        self.assertEqual(s.bands, ((1, 2, False), (20, 23, False)))
        write(s, 21, "new", b"c")
        self.assertEqual(s.bands, ((1, 2, False), (20, 21, False), (22, 23, True)))
        self.assertEqual(s.restart_frame(2), 1)
        with self.assertRaises(ValueError):
            s.restart_frame(22)
        np.testing.assert_array_equal(s.read(23)[3], 23)
        s.clear(21)
        self.assertEqual(s.size, 4*24 + 3)
        s.clear()
        self.assertFalse(s.bands)
        self.assertEqual(s.size, 0)

    def test_nonfinite_or_failed_write_preserves_sample(self):
        s = cache.FrameStore()
        self.addCleanup(s.close)
        write(s, 3, "first", b"seed")
        with self.assertRaises(ValueError):
            s.write(3, "bad", "", "", "", [np.nan])
        s.db.execute("PRAGMA query_only=ON")
        with self.assertRaises(cache.sqlite3.Error):
            write(s, 3, "other")
        self.assertEqual(s.read(3, restore=True)[4], b"seed")

    def test_reopen_and_detect_damage(self):
        with TemporaryDirectory() as folder:
            path = cache.disk_path(str(Path(folder)/"cloth.blend"), "Scene")
            s = cache.FrameStore(path)
            write(s, -10, "one")
            s.seal(-10, b"test")
            s.close()
            t = cache.FrameStore(path)
            try:
                self.assertEqual(t.read(-10, restore=True)[4], b"test")
                with t.db:
                    t.db.execute("UPDATE frames SET pose=zeroblob(24)")
                with self.assertRaises(ValueError):
                    t.read(-10)
            finally:
                t.close()

    def test_external_writer(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)/"one.db"
            s = cache.FrameStore(p)
            write(s, 1, "a")
            other = cache.FrameStore(p)
            try:
                write(s, 2, "a")
                with self.assertRaises(ValueError):
                    other.clear()
                self.assertEqual(len(s.index), 2)
            finally:
                s.close()
                other.close()
