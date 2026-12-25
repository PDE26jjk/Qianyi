"""Read a snapshot of occupied vertex indices on verified Blender builds.

Use the public RNA API for the weights themselves. Never keep a Blender
pointer or weight array across calls, including calls on the same mesh.
"""

import ctypes
import struct
import sys
import threading

import bpy
import numpy as np


# The verifier accepts only this audited layout. No offsets or pointers
# are ever taken from a user file, a preferences entry or the result cache.
_COUNTS = 432
_VERT_DATA = 480
_GROUP_NAMES = 1472
_LAYER = struct.Struct("<i92xQ")  # CustomDataLayer.type and .data
_LAYER_SIZE = 112
_DEFORM = np.dtype([("address", "<u8"), ("count", "<i4"), ("flag", "<i4")])
_DEFORM_TYPE = 2


def supported_host():
    return (sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8
            and sys.byteorder == "little" and bpy.app.version >= (5, 2, 0)
            and threading.current_thread() is threading.main_thread())


def _reader():
    if not supported_host():
        return None
    try:
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        process = kernel.GetCurrentProcess()
        read = kernel.ReadProcessMemory
        read.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t))
        read.restype = ctypes.c_int
    except (AttributeError, OSError):
        return None

    def snapshot(address, size):
        # Copy only into Python-owned storage. A failed or partial read must
        # fall back to RNA, never turn into an empty pin group.
        if address < 65536 or address % 8 or size <= 0:
            raise ValueError("Invalid mesh storage")
        result = np.empty(size, dtype=np.uint8)
        copied = ctypes.c_size_t()
        if not read(process, address, result.ctypes.data, size, ctypes.byref(copied)) or copied.value != size:
            raise OSError("Could not read mesh storage")
        return result

    return snapshot


_snapshot = None


def occupied_vertices(obj):
    """Return sparse indices, or None to request a regular full traversal."""
    return _occupied(obj, _snapshot)


def _occupied(obj, snapshot):
    if snapshot is None or threading.current_thread() is not threading.main_thread():
        return None
    mesh = obj.data
    n = len(mesh.vertices)
    if (obj.mode != 'OBJECT' or mesh.is_editmode or obj.is_evaluated or mesh.is_evaluated
            or not 256 <= n <= 4_000_000 or not mesh.polygons or not obj.vertex_groups):
        return None
    try:
        # Check the RNA anchors on both sides of the custom data before
        # following any pointers. Fetch the polygon first (copy-on-write).
        face_offsets = mesh.polygons[0].as_pointer()
        header = snapshot(mesh.as_pointer(), _GROUP_NAMES + 16)
        counts = struct.unpack_from("<4iQ", header, _COUNTS)
        if counts != (n, len(mesh.edges), len(mesh.polygons), len(mesh.loops), face_offsets):
            return None
        group_ends = struct.unpack_from("<QQ", header, _GROUP_NAMES)
        if group_ends != (obj.vertex_groups[0].as_pointer(), obj.vertex_groups[-1].as_pointer()):
            return None
        layers, = struct.unpack_from("<Q", header, _VERT_DATA)
        slot, = struct.unpack_from("<i", header, _VERT_DATA + 8 + 4 * _DEFORM_TYPE)
        total, capacity = struct.unpack_from("<ii", header, _VERT_DATA + 220)
        if not 0 <= total <= capacity <= 1024:
            return None
        if total == 0:
            return () if not layers and slot == -1 else None
        if not layers or not 0 <= slot < total:
            return None
        layer = snapshot(layers + slot * _LAYER_SIZE, _LAYER_SIZE)
        kind, data = _LAYER.unpack_from(layer)
        if kind != _DEFORM_TYPE or not data:
            return None
        records = snapshot(data, n * _DEFORM.itemsize).view(_DEFORM)
        counts = records["count"]
        if counts.min() < 0 or counts.max() > len(obj.vertex_groups):
            return None
        present = counts != 0
        if not np.array_equal(present, records["address"] != 0):
            return None
        if np.count_nonzero(present) > n // 4:
            return None  # Dense groups are cheaper to iterate sequentially.
        indices = np.flatnonzero(present).tolist()
        # Cross-check both occupied and unoccupied records through RNA.
        checks = [0, n // 2, n - 1]
        if indices:
            checks.extend((indices[0], indices[len(indices) // 2], indices[-1]))
        for i in checks:
            groups = mesh.vertices[i].groups
            if len(groups) != counts[i]:
                return None
            if groups and groups[0].as_pointer() != int(records["address"][i]):
                return None
        return indices
    except (OSError, ValueError, IndexError, struct.error, MemoryError, OverflowError, RuntimeError):
        return None
