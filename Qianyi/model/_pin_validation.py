"""Validate read-only vertex group acceleration once per local installation."""

import hashlib
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

import bpy

if __name__ == "__main__":
    # The factory-startup worker must not enable the add-on or initialize CUDA.
    import importlib.util
    spec = importlib.util.spec_from_file_location("_pin_indices", Path(__file__).with_name("_pin_indices.py"))
    pins = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pins)
else:
    from . import _pin_indices as pins


# Bump when the verification contract changes. The cache is a pass/fail
# receipt, never a source of layout parameters or executable data.
_REVISION = 1
_status = "pending"
_LABELS = {
    "pending": "Vertex group acceleration pending",
    "active": "Vertex group acceleration verified",
    "changed": "Blender changed. Verify again to enable acceleration",
    "failed": "Verification failed. Using standard vertex group reads",
    "unsupported": "Using standard vertex group reads on this platform",
    "storage": "Cannot save verification. Using standard vertex group reads",
}


def status_label():
    return _LABELS[_status]


def _schema(raw):
    """Decode only the structures needed from our own empty, uncompressed library."""
    if not raw.startswith(b"BLENDER") or raw.count(b"SDNANAME") != 1:
        raise ValueError("Missing or ambiguous SDNA")
    data = raw[raw.index(b"SDNANAME"):]
    pos = 8

    def read(fmt):
        nonlocal pos
        value = struct.unpack_from("<" + fmt, data, pos)
        pos += struct.calcsize("<" + fmt)
        return value

    def tag(expected):
        nonlocal pos
        pos = (pos + 3) & ~3
        if data[pos:pos + 4] != expected:
            raise ValueError("Unexpected SDNA section")
        pos += 4

    def count():
        n, = read("I")
        if not 0 < n <= 65535:
            raise ValueError("Invalid SDNA count")
        return n

    def strings():
        nonlocal pos
        values = []
        for _ in range(count()):
            end = data.index(0, pos)
            values.append(data[pos:end].decode("ascii"))
            pos = end + 1
        return values

    names = strings()
    tag(b"TYPE")
    types = strings()
    tag(b"TLEN")
    sizes = read(f"{len(types)}H")
    tag(b"STRC")
    tables = {}
    for _ in range(count()):
        ti, n = read("HH")
        name = types[ti]
        if name not in {"Mesh", "CustomData", "CustomDataLayer", "MDeformVert", "MDeformWeight"}:
            pos += n * 4
            if pos > len(data):
                raise ValueError("Truncated SDNA")
            continue
        fields = {}
        offset = 0
        for _ in range(n):
            field_type, field_name = read("HH")
            key = names[field_name]
            size = 8 if "*" in key else sizes[field_type]
            size *= math.prod(map(int, re.findall(r"\[(\d+)\]", key)))
            if key in fields or size <= 0:
                raise ValueError("Invalid SDNA field")
            fields[key] = (types[field_type], offset, size)
            offset += size
        if offset != sizes[ti] or name in tables:
            raise ValueError("Inconsistent SDNA size")
        tables[name] = (offset, fields)
    return tables


def _matches(tables):
    # SDNA uses historical on-disk names. Include types and lengths as well
    # as offsets. Refuse a new layout until the reader has been reviewed.
    base = pins._COUNTS
    expected = {
        "Mesh": {
            "totvert": ("int", base, 4), "totedge": ("int", base + 4, 4),
            "totpoly": ("int", base + 8, 4), "totloop": ("int", base + 12, 4),
            "*poly_offset_indices": ("int", base + 16, 8),
            "vdata": ("CustomData", pins._VERT_DATA, 248),
            "vertex_group_names": ("ListBase", pins._GROUP_NAMES, 16),
        },
        "CustomData": {
            "*layers": ("CustomDataLayer", 0, 8), "typemap[53]": ("int", 8, 212),
            "totlayer": ("int", 220, 4), "maxlayer": ("int", 224, 4),
        },
        "CustomDataLayer": {"type": ("int", 0, 4), "*data": ("void", 96, 8)},
        "MDeformVert": {"*dw": ("MDeformWeight", 0, 8), "totweight": ("int", 8, 4)},
        "MDeformWeight": {"def_nr": ("int", 0, 4), "weight": ("float", 4, 4)},
    }
    for name, fields in expected.items():
        _, actual = tables.get(name, (0, {}))
        if any(actual.get(key) != spec for key, spec in fields.items()):
            return False
    return (tables["Mesh"][0] >= pins._GROUP_NAMES + 16 and tables["CustomData"][0] == 248
            and tables["CustomDataLayer"][0] == pins._LAYER_SIZE
            and tables["MDeformVert"][0] == pins._DEFORM.itemsize
            and tables["MDeformWeight"][0] == 8)


def _test_reader(data, reader):
    mesh = data.meshes.new("QianyiVerify")
    n = 513
    mesh.from_pydata([(i, i % 2, 0) for i in range(n)], [], [(0, 1, 2)])
    obj = data.objects.new("QianyiVerify", mesh)
    a, b = (obj.vertex_groups.new(name=key) for key in ("A", "B"))

    def agrees():
        observed = pins._occupied(obj, reader)
        expected = [i for i, v in enumerate(mesh.vertices) if v.groups]
        return observed is not None and list(observed) == expected

    if not agrees():
        return False
    a.add([0, 7, 301, n - 1], 0.25, 'REPLACE')
    b.add([7, 155], 0.75, 'REPLACE')
    if not agrees():
        return False
    a.remove([0, 7, 301])
    a.add([12], 0.5, 'REPLACE')
    obj.vertex_groups.remove(b)
    if not agrees():
        return False
    a.add(list(range(n)), 0.25, 'REPLACE')
    return pins._occupied(obj, reader) is None


def _check_layout(data):
    with tempfile.TemporaryDirectory(prefix="qianyi_verify_") as directory:
        file = Path(directory) / "layout.blend"
        data.libraries.write(str(file), set(), compress=False)
        if file.stat().st_size > 4 * 1024 * 1024:
            return False
        tables = _schema(file.read_bytes())
    if not _matches(tables):
        return False
    reader = pins._reader()
    return bool(reader and _test_reader(data, reader))


def _build_id():
    return repr((bpy.app.version, bpy.app.build_hash, bpy.app.build_platform)).encode("ascii")


def _probe():
    # Keep the user's document, add-ons and GPU context out of verification.
    # Older Blender releases also have lifetime bugs in BlendData.temp_data().
    with tempfile.TemporaryDirectory(prefix="qianyi_worker_") as directory:
        env = os.environ.copy()
        for name in ("BLENDER_USER_RESOURCES", "BLENDER_USER_CONFIG", "BLENDER_USER_SCRIPTS",
                     "BLENDER_USER_EXTENSIONS", "TEMP", "TMP"):
            env[name] = directory
        for name in ("PYTHONPATH", "PYTHONHOME"):
            env.pop(name, None)
        result = subprocess.run(
            [bpy.app.binary_path, "--background", "--factory-startup", "--offline-mode",
             "--disable-autoexec", "--python-exit-code", "1", "--python", str(Path(__file__).resolve()),
             "--", "--qianyi-pin-probe"],
            cwd=directory, env=env, timeout=30, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    marker = b"QIAN_YI_PIN_OK " + _build_id()
    if result.returncode == 0 and marker in result.stdout.splitlines():
        return pins._reader()
    print(f"[Qianyi] Vertex group worker failed ({result.returncode})")
    return None


def _key():
    folder = bpy.utils.user_resource('CONFIG', path="Qianyi", create=True)
    if not folder:
        raise OSError("Cannot access configuration")
    module = Path(__file__).resolve()
    install = (str(module), module.stat().st_birthtime_ns)
    token = hashlib.sha256(repr(install).encode()).hexdigest()[:24]
    exe = Path(bpy.app.binary_path).resolve()
    info = exe.stat()
    build = (_REVISION, install, str(exe), info.st_size, info.st_mtime_ns,
             _build_id())
    return Path(folder) / f"pin-reader-{token}.txt", hashlib.sha256(repr(build).encode()).hexdigest()


def _save(path, value):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(value.encode("ascii"))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def initialize(*, manual=False):
    global _status
    pins._snapshot = None
    if not pins.supported_host():
        _status = "unsupported"
        return False
    try:
        path, key = _key()
        if not manual and path.exists():
            with path.open("rb") as stream:
                value = stream.read(128)
            if value == (key + " pass").encode():
                pins._snapshot = pins._reader()
                _status = "active" if pins._snapshot else "failed"
            else:
                _status = "failed" if value == (key + " fail").encode() else "changed"
            return pins._snapshot is not None
        # Revoke any previous pass before a manual check. Interrupted probes
        # leave a negative result and require an explicit retry.
        _save(path, key + " fail")
        try:
            reader = _probe()
        except Exception as error:
            print(f"[Qianyi] Vertex group verification failed: {error}")
            reader = None
        if reader:
            _save(path, key + " pass")
            pins._snapshot = reader
        _status = "active" if reader else "failed"
    except Exception as error:
        print(f"[Qianyi] Cannot restore vertex group verification: {error}")
        _status = "storage"
    return pins._snapshot is not None


if __name__ == "__main__" and bpy.app.background and sys.argv[-1] == "--qianyi-pin-probe":
    if pins.supported_host() and _check_layout(bpy.data):
        print("QIAN_YI_PIN_OK", _build_id().decode("ascii"), flush=True)
