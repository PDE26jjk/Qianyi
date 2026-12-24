"""Session thumbnails. Only explicit actions can run project code."""
import bpy
import bpy.utils.previews

from ...patternlib import component, registry, preview

_icons = None
_records = {}
_schemas = {}


def clear():
    global _icons
    if _icons is not None:
        bpy.utils.previews.remove(_icons)
        _icons = None
    _records.clear()
    _schemas.clear()


def key(tree, item):
    from ... import project_library as lib
    return lib.digest([tree.session_uid, item["id"], item["path"], item["disk"]])


def store(token, spec):
    global _icons
    pixels = preview.render_component(spec)
    if bpy.app.background:
        return
    if _icons is None:
        _icons = bpy.utils.previews.new()
    if token in _icons:
        del _icons[token]
    icon = _icons.new(token)
    icon.image_size = pixels.shape[:2]
    icon.image_pixels_float = pixels.ravel()
    icon.icon_size = pixels.shape[:2]
    icon.icon_pixels_float = pixels.ravel()


def icon(token):
    return _icons[token].icon_id if _icons and token in _icons else 0


def globals_refresh():
    if bpy.app.background:
        return
    for info in registry.infos():  # One cached icon per installed component.
        try:
            store(info.component_id, component.build_component(info.component_id))
        except Exception:
            if _icons and info.component_id in _icons:
                del _icons[info.component_id]


def refresh(tree, render=False):
    from ... import project_library as lib
    rows = list(lib.entries(tree))
    _records[tree.session_uid] = rows
    for item in rows:  # Untrusted rows remain placeholders.
        token = key(tree, item)
        if render and item["status"] == "ready" and not icon(token):
            try:
                module, record = lib.load(tree, item["id"], disk=True)
                store(token, component.build_project(item["id"], module, {}))
                _schemas[token] = record["schema"]
            except Exception as exc:
                item["error"] = str(exc)
        item["params"] = _schemas.get(token, item["params"])
    return rows


def catalog(tree):
    return _records.get(tree.session_uid, [])


@bpy.app.handlers.persistent
def invalidate(_dummy=None):
    from ... import project_library as lib
    _records.clear()
    for tree in lib.trees():  # History and file changes only read inert metadata.
        refresh(tree)


def setup(enable):
    for callbacks in (bpy.app.handlers.load_post, bpy.app.handlers.undo_post, bpy.app.handlers.redo_post):
        if enable and invalidate not in callbacks:
            callbacks.append(invalidate)
        if not enable and invalidate in callbacks:
            callbacks.remove(invalidate)
    if enable:
        if not bpy.app.background:
            bpy.app.timers.register(globals_refresh, first_interval=.2)
    else:
        if bpy.app.timers.is_registered(globals_refresh):
            bpy.app.timers.unregister(globals_refresh)
        clear()
