"""Project GC libraries. Index reads never import Python or traverse folders."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from types import ModuleType
import uuid

import bpy

from .patternlib import registry, spec
from .qyapi import _address
from .qyapi.errors import QyapiError

INDEX = "qianyi.json"
_trusted = set()
_verified = set()


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def trees():
    return [t for t in bpy.data.node_groups if t.bl_idname == 'QianyiNodeTree' and not t.library]


def target(project):
    options = trees()
    if not project and len(options) > 1:
        raise QyapiError("Choose a project: " + ", ".join(t.name for t in options))
    tree = _address.project_or_refuse(project)
    if tree.library:
        raise QyapiError("A linked project is read-only")
    return tree


def resolve(path):
    value = str(path)
    if value.startswith("//") and bpy.data.filepath:
        return Path(bpy.path.abspath(value)).resolve()
    if not value.startswith("//") and Path(value).is_absolute():
        return Path(value).resolve()
    raise QyapiError("Save the document for // paths or provide an absolute directory")


def inside(root, name):
    file = (root / name).resolve()
    if not file.is_relative_to(root) or file == root or Path(name).anchor or ":" in name:
        raise ValueError(f"Outside library: {name}")
    return file


def identifier(key):
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,80}", key):
        raise ValueError(f"Invalid ID {key!r}")
    return key


def index(root):
    doc = json.loads(inside(root, INDEX).read_text(encoding="utf-8-sig"))
    if identifier(doc["id"]) in {"global", "ALL", "PERSONAL", "BUILTIN"}:
        raise ValueError("Reserved library ID")
    if not doc["name"].strip():
        raise ValueError("Missing library name")
    keys = set()
    for row in doc["components"]:  # One manifest record per entry.
        key = identifier(row["id"])
        if key in keys:
            raise ValueError(f"Duplicate component ID {key}")
        keys.add(key)
        if (not isinstance(row.get("label", key), str) or not isinstance(row.get("category", ""), str)
                or not isinstance(row.get("helpers", []), list)):
            raise ValueError(f"Invalid metadata for {key}")
        files = [*row.get("helpers", []), row["file"]]
        for name in files:  # Resolve each declared path after following symlinks.
            inside(root, name)
            if not re.fullmatch(r"[a-zA-Z_]\w*\.py", name):
                raise ValueError(f"Expected a local Python filename: {name}")
        if len(set(map(os.path.normcase, files))) != len(files):
            raise ValueError("Duplicate file in bundle")
    return doc


def create_library(path, name, *, project=None):
    target(project)
    root = resolve(path)
    data = dict(id="lib_" + uuid.uuid4().hex, name=name.strip(), components=[])
    if not data["name"] or (root.exists() and any(root.iterdir())):
        raise QyapiError("Use a name and an empty library directory")
    root.mkdir(parents=True, exist_ok=True)
    with (root / INDEX).open("x", encoding="utf8") as handle:
        json.dump(data, handle, indent=2)
    return dict(path=str(root), **data)


def bundle(root, row):
    files = [*row.get("helpers", []), row["file"]]
    return dict(entry=row, files={f: inside(root, f).read_text(encoding="utf-8-sig") for f in files})


def allowed(root):
    return root in _trusted and not bpy.app.autoexec_fail


def inspect_binding(item):
    root = resolve(item.root)
    rows = json.loads(item.catalog)
    state = "missing"
    try:
        doc = index(root)
        if doc["id"] != item.name:
            raise ValueError("Different library ID")
        rows = []
        for row in doc["components"]:  # Read only the declared sources.
            rows.append(dict(row, revision=digest(bundle(root, row))))
        state = "ready" if allowed(root) else "untrusted"
    except Exception as exc:
        state = "unavailable: " + str(exc)
        rows = json.loads(item.catalog)
    return dict(id=item.name, name=item.label, path=str(root), stored_path=item.root,
                trusted=allowed(root), writable=os.access(root, os.W_OK),
                status=state, components=rows)


def libraries(project=None):
    owner = target(project) if project or len(trees()) == 1 else None
    groups = {}
    for tree in trees():  # One persisted reference per project binding.
        for item in tree.component_libraries:
            if item.name not in groups:
                groups[item.name] = dict(inspect_binding(item), projects=[])
            groups[item.name]["projects"].append(tree.name)
    return dict(libraries=list(groups.values()), projects=[t.name for t in trees()],
                bound=[b.name for b in owner.component_libraries] if owner else [])


def bind(path, *, project=None, relink=None):
    tree = target(project)
    root = resolve(path)
    doc = index(root)
    key = doc["id"]
    if relink is not None and (relink != key or not tree.component_libraries.get(key)):
        raise QyapiError("Relink requires the original library ID")
    refs = [t.component_libraries[key] for t in trees() if key in t.component_libraries]
    if not relink and any(resolve(r.root) != root for r in refs):
        raise QyapiError("ID already bound elsewhere; use explicit relink")
    if key not in tree.component_libraries:
        tree.component_libraries.add().name = key
    for t in trees():  # The same document library may serve several trees.
        item = t.component_libraries.get(key)
        if item:
            item.label = doc["name"]
            item.root = stored_path(root, bpy.data.filepath)
            item.catalog = json.dumps(doc["components"])
    from .ui.panels import gc_cache
    for t in trees():  # A relink affects every tree using this library.
        if key in t.component_libraries:
            gc_cache.refresh(t)
    return inspect_binding(tree.component_libraries[key])


def trust(path, *, enable=True):
    """Approve the explicit resolved directory for this process, never via file metadata."""
    root = resolve(path)
    if enable:
        index(root)
        _trusted.add(root)
    else:
        _trusted.discard(root)
    from .ui.panels import gc_cache
    for tree in trees():  # Cache only metadata on a trust change.
        gc_cache.refresh(tree)
    return allowed(root)


def scaffold(library, component_id, *, project=None, label=None, template="rectangle"):
    tree = target(project)
    root = resolve(tree.component_libraries[library].root)
    doc = index(root)
    key = identifier(component_id)
    if not key.isidentifier() or doc["id"] != library or any(r["id"] == key for r in doc["components"]):
        raise QyapiError("Expected a new Python identifier in the bound library")
    if template not in {"rectangle", "knife_pleats"}:
        raise QyapiError("Unknown template")
    source = Path(__file__).with_name("patternlib") / "templates" / (template + ".txt")
    dest = inside(root, key + ".py")
    if dest.exists() or any(dest.name in [r["file"], *r.get("helpers", [])] for r in doc["components"]):
        raise QyapiError("Component file already exists or is reserved")
    doc["components"].append(dict(id=key, file=dest.name, label=label or key, category="Project"))
    tmp = root / (uuid.uuid4().hex + ".tmp")
    with dest.open("x", encoding="utf8") as handle:
        handle.write(source.read_text(encoding="utf8"))
    try:
        with tmp.open("x", encoding="utf8") as handle:
            json.dump(doc, handle, indent=2)
        os.replace(tmp, root / INDEX)
    except Exception:
        dest.unlink()
        raise
    bind(root, project=tree.name)
    return dict(component=library + ":" + key, file=str(dest), index=str(root / INDEX))


def entries(tree):
    saved = json.loads(tree.applied_sources)
    for item in tree.component_libraries:  # A preview record is inert manifest data.
        lib = inspect_binding(item)
        for row in lib["components"]:
            key = item.name + ":" + row["id"]
            old = saved.get(key, {})
            yield dict(id=key, label=row.get("label", row["id"]), category=row.get("category","Project"),
                       library=item.name, source=item.label, path=lib["path"], file=row["file"],
                       status=lib["status"], revision=old.get("revision"), disk=row.get("revision"),
                       pending=bool(old and old["revision"] != row.get("revision")),
                       params=old.get("schema", {}), version=old.get("version", 1),
                       placement=old.get("placement"), description="")


def qualify(tree, key):
    if ":" in key:
        return key
    options = [r["id"] for r in entries(tree) if r["id"].split(":")[1] == key]
    if key in registry.component_ids():
        options.append("global:" + key)
    if len(options) > 1:
        raise QyapiError("Choose a qualified component: " + ", ".join(options))
    return options[0] if options and not options[0].startswith("global:") else key


def load(tree, key, *, disk=False):
    lib, cid = key.split(":", 1)
    item = tree.component_libraries.get(lib)
    if not item:
        raise QyapiError(f"Unbound library {lib}")
    root = resolve(item.root)
    if not allowed(root):
        raise QyapiError(f"Trust {root} locally before running its Python")
    doc = index(root)
    row = next((r for r in doc["components"] if r["id"] == cid), None)
    if row is None or doc["id"] != lib:
        raise QyapiError(f"Missing source for {key}; relink or detach")
    data = bundle(root, row)
    revision = digest(data)
    _verified.add((root, key, revision))
    old = json.loads(tree.applied_sources).get(key)
    if not disk and old and old["revision"] != revision:
        data = old["bundle"]
        revision = digest(data)
        if revision != old["revision"] or (root, key, revision) not in _verified:
            raise QyapiError("Saved Python is inert. Preview and reload the trusted disk revision first")
    # Private, short-lived modules. No path injection, import hooks or stale bytecode.
    prefix = __package__ + "._gc_" + digest([tree.session_uid, key, revision])
    package = ModuleType(prefix)
    package.__path__ = []
    sys.modules[prefix] = package
    names = [prefix]
    try:
        row = data["entry"]
        for name in [*row.get("helpers", []), row["file"]]:  # Ordered helper imports.
            stem = Path(name).stem
            module = ModuleType(prefix + "." + stem)
            module.__package__ = prefix
            module.__file__ = str(root / name)
            module.qy = spec
            sys.modules[module.__name__] = module
            names.append(module.__name__)
            setattr(package, stem, module)
            exec(compile(data["files"][name], module.__file__, "exec"), module.__dict__)
    finally:
        for name in names:  # Remove only private module slots.
            sys.modules.pop(name, None)
    if not callable(getattr(module, "build", None)) or hasattr(module, "after_build"):
        raise ValueError("Expected a pure build(params) function")
    record = dict(revision=revision, bundle=data, schema=module.SCHEMA["params"],
                  version=int(getattr(module, "VERSION", 1)),
                  placement=callable(getattr(module, "placement", None)))
    json.dumps(record, allow_nan=False)
    return module, record


def stored_path(root, filename):
    if filename:
        try:
            return "//" + os.path.relpath(root, Path(filename).parent)
        except ValueError:  # Different Windows volumes.
            pass
    return str(root)


_before_save = []


@bpy.app.handlers.persistent
def before_save(filename):
    _before_save.clear()
    if not filename:
        return
    for tree in trees():  # Custom RNA strings are not remapped by Blender.
        for item in tree.component_libraries:
            try:
                root = resolve(item.root)
            except (ValueError, OSError, QyapiError):
                continue
            new = stored_path(root, filename)
            if item.root != new:
                _before_save.append((tree, item.name, item.root))
                item.root = new


@bpy.app.handlers.persistent
def restore_paths(_filename):
    for tree, key, old in _before_save:  # Failed saves and Save Copy keep the old base.
        tree.component_libraries[key].root = old
    _before_save.clear()


@bpy.app.handlers.persistent
def after_save(filename):
    if filename != bpy.data.filepath:
        restore_paths(filename)
    _before_save.clear()


def save_handlers(enable):
    handlers = bpy.app.handlers
    for group, handler in ((handlers.save_pre, before_save), (handlers.save_post, after_save),
                           (handlers.save_post_fail, restore_paths)):  # Blender callback lists.
        if enable and handler not in group:
            group.append(handler)
        elif not enable and handler in group:
            group.remove(handler)
    if not enable:
        _trusted.clear()
        _verified.clear()
