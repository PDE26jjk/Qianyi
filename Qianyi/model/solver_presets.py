"""Undoable scene presets for the Solver panel. No file-load handlers."""

import json
import math
import os
from pathlib import Path
import tempfile

from . import solver_settings as settings
from .solver_params import PARAMETERS, FITTING_V1, SOLVERS, ENUM

FORMAT = "qianyi.solver/1"
BUILTINS = {
    "Default": "Restore managed defaults and disable wind",
    "Fast Fitting": "Apply fitting_v1: PDNewton, 4.5 ms, 2 outer iterations, PCG 20/6",
    "Accurate": "Use PDNewton, 1 ms and additional iterations. Keep contact and material settings",
    "Polar": "Load the Polar example solver setup, including strict contact and damping",
}
FIELDS = {spec.name: spec for spec in PARAMETERS}
BASE = ("solver_name", "apply_on_start", "wind_mode", "wind_scale")
NAMES = (*BASE, *FIELDS)
RESERVED = {s.casefold() for s in (*BUILTINS, "Custom", "Imported")}
POLAR = dict(step_h=.001, smooth_times=0, pd_iters=7, linear_iters=13,
             pd_hessian_every=2, max_vel=1.85, velocity_damping=17., creep_damping=32.,
             creep_speed=.027, base_spring_stiffness=1960., bending_k=.000105,
             query_radius=.0023, ee_force_k=.235, sewing_k=23500.,
             sewing_snap_dist=.011, sewing_snap_max_dist=.018, sewing_forced_connect_frame=0)


def capture(panel):
    """Keep inactive solver fields and legacy custom entries, including their order."""
    return dict(solver=panel.solver_name, apply_on_start=panel.apply_on_start,
                wind_mode=panel.wind_mode, wind_scale=panel.wind_scale,
                parameters={s.name: panel.numeric_value(s) for s in PARAMETERS},
                custom=[[e.key, e.value] for e in panel.custom],
                unset=[k for k in NAMES if not panel.is_property_set(k)])


def _encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _store(slot, name, payload, wind):
    slot.name = name
    slot.payload = payload
    slot.wind = wind


def _name(value):
    if (not isinstance(value, str) or not value.strip() or len(value.strip()) > 64
            or not value.isprintable() or value.strip().casefold() in RESERVED):
        raise ValueError("Use a unique, non-reserved preset name (1–64 characters)")
    return value.strip()


def _find(panel, name):
    return next((p for p in panel.saved_presets if p.name.casefold() == name.casefold()), None)


def current(panel):
    slot = panel.applied_preset
    if slot.payload:
        if panel.wind_mode == "BLENDER" and panel.wind_object is None:
            return "Custom"
        if slot.wind == panel.wind_object and slot.payload == _encode(capture(panel)):
            return slot.name
        return "Custom"
    if not panel.custom and not any(panel.is_property_set(k) for k in NAMES):
        return "Default"
    return "Custom"


def _validate(data, wind, scene):
    if not isinstance(data, dict) or set(data) != {
            "solver", "apply_on_start", "wind_mode", "wind_scale", "parameters", "custom", "unset"}:
        raise ValueError("Incomplete preset or unexpected fields")
    if data["solver"] not in SOLVERS or type(data["apply_on_start"]) is not bool:
        raise ValueError("Unavailable solver or invalid Apply on Start")
    if data["wind_mode"] not in ("OFF", "MANUAL", "BLENDER"):
        raise ValueError("Unknown wind mode")
    scale = data["wind_scale"]
    if type(scale) not in (int, float) or not math.isfinite(scale) or not 0 <= scale <= 1000:
        raise ValueError("Invalid wind scale")
    if data["wind_mode"] == "BLENDER" and not (
            wind and scene.objects.get(wind.name) == wind and wind.field and wind.field.type == 'WIND'):
        raise ValueError("The preset requires a Wind object in this scene")
    fields = data["parameters"]
    if not isinstance(fields, dict) or fields.keys() != FIELDS.keys():
        raise ValueError("Parameter list does not match this engine build")
    unset = data["unset"]
    if (not isinstance(unset, list) or not all(isinstance(k, str) for k in unset)
            or len(set(unset)) != len(unset) or not set(unset).issubset(NAMES)):
        raise ValueError("Invalid property list")
    if not isinstance(data["custom"], list):
        raise ValueError("Expected custom entries")
    for key, value in fields.items():  # Validate against each field's own RNA type.
        settings._validated(key, value, developer=True)
    for entry in data["custom"]:  # Custom entries may be legacy aliases.
        if not isinstance(entry, list) or len(entry) != 2 or not isinstance(entry[0], str):
            raise ValueError("Invalid custom entry")
        # An empty row is an unfinished Blender UI entry. The resolver ignores it.
        settings._validated(entry[0].strip() or "_blank", entry[1], developer=True)


def _write(panel, data, wind):
    values = dict(solver_name=data["solver"], apply_on_start=data["apply_on_start"],
                  wind_mode=data["wind_mode"], wind_scale=data["wind_scale"], wind_object=wind)
    for key, raw in data["parameters"].items():  # Blender enums need their string IDs.
        value = settings._validated(key, raw, developer=True)
        values[key] = str(value) if FIELDS[key].kind == ENUM else value
    for key, value in values.items():  # RNA stores absence separately from an explicit default.
        if key in data["unset"]:
            panel.property_unset(key)
        else:
            setattr(panel, key, value)
    panel.custom.clear()
    panel.custom_index = 0
    for key, value in data["custom"]:  # Preserve the original order in Blender's collection.
        panel.add_custom(key, value)


def save(panel, name, replace=False):
    name = _name(name)
    slot = _find(panel, name)
    if slot is not None and not replace:
        raise ValueError("Name already in use. Enable Replace to overwrite it")
    data = capture(panel)
    _validate(data, panel.wind_object, panel.id_data)
    settings.resolve(panel)
    payload = _encode(data)
    if slot is None:
        slot = panel.saved_presets.add()
    elif panel.previous_preset.name.casefold() == slot.name.casefold():
        # The restore point still contains the superseded revision.
        panel.previous_preset.name = "Custom"
    _store(slot, name, payload, panel.wind_object)
    _store(panel.applied_preset, name, payload, panel.wind_object)


def remove(panel, name):
    slot = _find(panel, name)
    if slot is None:
        raise ValueError("Select a saved preset first")
    panel.saved_presets.remove(panel.saved_presets.find(slot.name))
    for state in (panel.applied_preset, panel.previous_preset):  # Keep the recovery values.
        if state.name.casefold() == name.casefold():
            state.name = "Custom"


def _change(panel, label, action):
    from ..qyapi import sim
    sim._require_idle()
    before = capture(panel)
    old_name, old_wind, index = current(panel), panel.wind_object, panel.custom_index
    try:
        action()
        settings.resolve(panel)
        after = capture(panel)
        payload = _encode(after)
    except Exception:
        if capture(panel) != before or panel.wind_object != old_wind:
            _write(panel, before, old_wind)
            panel.custom_index = index
        raise
    if after != before or old_wind != panel.wind_object:
        _store(panel.previous_preset, old_name, _encode(before), old_wind)
        sim._discard_payload(keep_colors=True)
        panel.last_applied = ""
    _store(panel.applied_preset, label, payload, panel.wind_object)


def _builtin(panel, name):
    if name in ("Default", "Polar"):
        panel.load_defaults()
        panel.apply_on_start = True
        if name == "Default":
            return
        fields = {**FITTING_V1, **settings.presets()["strict"]["parameters"], **POLAR}
    else:
        fields = dict(FITTING_V1)
        if name == "Accurate":
            fields.update(step_h=.001, pd_iters=7, linear_iters=13)
    settings.commit(panel, "PDNewton", fields)


def select(panel, name):
    if name in BUILTINS:
        return _change(panel, name, lambda: _builtin(panel, name))
    slot = _find(panel, name)
    if slot is None:
        raise ValueError("Preset no longer exists")
    data = json.loads(slot.payload)
    _validate(data, slot.wind, panel.id_data)
    _change(panel, slot.name, lambda: _write(panel, data, slot.wind))


def restore(panel):
    slot = panel.previous_preset
    if not slot.payload:
        raise ValueError("No previous setup")
    data = json.loads(slot.payload)
    _validate(data, slot.wind, panel.id_data)
    _change(panel, slot.name, lambda: _write(panel, data, slot.wind))


def export_file(panel, filename):
    data = capture(panel)
    _validate(data, panel.wind_object, panel.id_data)
    settings.resolve(panel)
    obj = panel.wind_object
    content = dict(format=FORMAT, settings=data, wind_object=obj.name if obj else None)
    text = json.dumps(content, ensure_ascii=False, allow_nan=False, indent=2)
    path = Path(filename)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(text + "\n")
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def import_file(panel, filename):
    with open(filename, encoding="utf-8-sig") as f:
        doc = json.load(f, object_pairs_hook=settings.unique_fields)
    if not isinstance(doc, dict) or not doc:
        raise ValueError("Expected a nonempty JSON object")
    if "format" not in doc:
        _change(panel, "Imported", lambda: settings.import_values(panel, doc))
        return
    if doc["format"] != FORMAT or set(doc) != {"format", "settings", "wind_object"}:
        raise ValueError("Unsupported solver preset format")
    data, ref = doc["settings"], doc["wind_object"]
    if ref is not None and not isinstance(ref, str):
        raise ValueError("Expected a wind object name")
    wind = panel.id_data.objects.get(ref) if ref else None
    if ref is not None and wind is None:
        raise ValueError("Wind object missing from this scene")
    if wind and (not wind.field or wind.field.type != 'WIND'):
        raise ValueError("Expected a Wind object")
    _validate(data, wind, panel.id_data)
    # Preserve inheritance for unchanged defaults. A hand-edited JSON value or
    # a different build default must still reproduce the exported value.
    values = dict(data["parameters"], solver_name=data["solver"],
                  apply_on_start=data["apply_on_start"], wind_mode=data["wind_mode"],
                  wind_scale=data["wind_scale"])

    def matches_default(key):
        if key in FIELDS:
            return settings._float32(values[key]) == settings._float32(FIELDS[key].default)
        return values[key] == panel.bl_rna.properties[key].default

    data["unset"] = [k for k in data["unset"] if matches_default(k)]
    _change(panel, "Imported", lambda: _write(panel, data, wind))
