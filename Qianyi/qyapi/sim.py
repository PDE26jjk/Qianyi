"""Simulation control of the Qianyi script surface.

One call per intent, with the order the engine needs owned here instead of by
the caller: validate the outlines, apply the solver parameters, build the
payload, bind the engine, then advance it. See ``qyapi.__doc__`` and
``docs/agent-api.md`` for the whole contract.

Two ways to run, and they exclude each other:

* ``step(frames)`` advances the engine on the calling thread and applies the
  result before returning. This is the path a script uses: the number of engine
  substeps depends on the argument alone, not on machine load.
* ``start()``/``stop()`` drive the timer-based run a human watches in the
  viewport. ``start()`` refuses while a step is in flight, ``step()`` refuses
  while that run is going.
"""

from __future__ import annotations

import time
import uuid
import hashlib
from copy import deepcopy

import bpy
import numpy as np

from .errors import QyapiError
from ..model import solver_settings as settings
from ..model.model_data import refresh_all_uuids
from ..simulation.simulation_manager import participation_objects, simulation_manager
from ..utilities.console import console_print, console

MODE_IDLE = "idle"
MODE_PREPARED = "prepared"
MODE_STEPPING = "stepping"
MODE_LIVE = "live"
MODE_FAILED = "failed"

class _Session:
    """What the surface knows about the run: one place, one truth."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.mode = MODE_IDLE
        self.prepared = False
        self.substeps = 0
        self.wall_time = 0.0
        self.step_h = None
        self.last_error = None
        self.failed_contact = None
        self.prepared_summary = None
        self.run_id = None
        self.unsynced = False
        self.pending_vertices = None
        self.targets = {}
        self.binding = None
        self.settings = None
        self.last_wind = None


_session = _Session()


def _scene():
    return getattr(bpy.context, "scene", None)


def _solver_panel():
    scene = _scene()
    qmyi = getattr(scene, "qmyi", None)
    return getattr(qmyi, "solver", None)


def _invalid_patterns():
    try:
        return simulation_manager.invalid_simulated_patterns()
    except ValueError as error:
        raise QyapiError(str(error)) from error


def _refuse_invalid(invalid, action):
    broken = [f"{p.name}: {p.sewing_error}" for p in invalid if p.sewing_error]
    if broken:
        raise QyapiError(f"{action} not started: repair incomplete or invalid seams", tuple(broken))
    names = ", ".join(pattern.name or "(unnamed pattern)" for pattern in invalid)
    raise QyapiError(
        f"{action} not started: {len(invalid)} pattern outline(s) intersect themselves",
        (f"patterns: {names}",
         "fix the outline; the pattern editor draws an intersecting outline in red"))


def _bound_engine():
    engine = simulation_manager.simulator
    if engine is None:
        raise QyapiError("the engine is not bound",
                         ("call qyapi.sim.prepare() first",))
    return engine


def _require_synced():
    if _session.unsynced:
        raise QyapiError("Deferred results are waiting", code="UNSYNCED_RESULTS",
                         hint="Call data.simulation.sync(run_id) or discard(run_id) first.")


def _input_key():
    """Fingerprint ordered roles and material inputs without a GPU readback."""
    records = [_scene().session_uid]
    for obj in participation_objects():  # Different mesh and material records per RNA object.
        props = obj.qmyi_simulation_props
        key = (obj.session_uid, obj.data.session_uid, len(obj.data.vertices), props.collision_layer)
        if props.is_pattern_mesh:
            p = props.pattern
            f = p.fabric
            key += (p.global_uuid, p.project.rest_revision, p.mesh_signature, p.mesh_pending, p.granularity,
                    p.simulation_state, p.stiffness_scale if p.simulation_state == "STIFFENED" else 1.,
                    p.pressure, p.grain_dir, p.collision_layer, f.weight, f.friction, f.thickness,
                    tuple(f.stretch), tuple(f.bending), f.physical,
                    tuple(f.membrane_n_m), tuple(f.flexural_unm))
        else:
            evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
            triangles = np.empty(len(evaluated.loop_triangles)*3, np.int32)
            evaluated.loop_triangles.foreach_get("vertices", triangles)
            key += (len(evaluated.vertices), hashlib.blake2b(triangles, digest_size=16).digest())
        records.append(key)
    return records


def _check_run(run_id):
    if (simulation_manager.running or not _session.prepared or not isinstance(run_id, str)
            or run_id != _session.run_id
            or _session.binding != _input_key()):
        raise QyapiError("Simulation inputs or binding changed", code="STALE_RUN",
                         hint="Prepare again before stepping.")


def parameter_schema():
    """Return managed names, types, bounds, units and solver applicability."""
    return settings.schema()


def presets():
    """List editable solver and contact parameter overlays."""
    return settings.presets()


def _contact_query(method, *, scene=False, highlight=False):
    """Use the bound run, or inspect an idle scene without stepping or creating shape keys."""
    import Qianyi_DP
    from ..simulation.simulation_manager import build_scene_payload
    manager = simulation_manager
    engine = Qianyi_DP.simulator
    if not hasattr(engine, method) or not hasattr(engine, "inspect_meshes"):
        raise QyapiError("Update Qianyi_DP to use contact diagnostics.", code="UNSUPPORTED")
    if _session.mode == MODE_STEPPING:
        raise QyapiError("Finish the current step before inspecting contacts.")
    entries = manager.simulated_objects
    source = "live" if manager.running else "run"
    snapshot = None
    try:
        if not manager.running:
            if _session.prepared and not scene:
                _check_run(_session.run_id)
            elif method == "check_intersections":
                _require_synced()
                source = "scene"
                try:
                    entries, sewings = build_scene_payload(ensure_shape_keys=False, inspection=True)
                except ValueError as exc:
                    if "different sample counts" in str(exc):
                        raise QyapiError("Rebuild All in Patterns before checking intersections. "
                                         f"Stitch samples do not match: {exc}",
                                         code="REBUILD_REQUIRED") from exc
                    raise
                if not entries or entries[0]["object_type"] != 0:
                    raise QyapiError("No participating cloth mesh.")
                snapshot = {"mesh_list": entries, "sewings": sewings}
            elif manager.simulator is None:
                raise QyapiError("Prepare a simulation first.")
        if highlight and getattr(Qianyi_DP, "__cloth_controls__", 0):
            result = dict(engine.inspect_meshes(snapshot, mark=True) if snapshot is not None
                          else engine.check_intersections(mark=True))
            from ..utilities.contact_marks import paint
            paint(entries, result, result.pop("marked_vertices"))
        elif snapshot is not None:
            result = dict(engine.inspect_meshes(snapshot))
        else:
            result = dict(getattr(engine, method)())
        result["source"] = source
        if method == "check_intersections":
            result["objects"] = [entries[i]["obj"].name for i in (result["object_a"], result["object_b"])
                                 if 0 <= i < len(entries)]
            result["clear"] = not (result["crossings"] or result["degenerate"] or result["blocked"])
        return result
    except QyapiError:
        raise
    except Exception as error:
        raise QyapiError(str(error), code="SOLVER_FAILED") from error


def check_intersections(*, scene=False, _highlight=False):
    """Check the run, or the current scene if idle. Force a scene snapshot with scene=True."""
    if scene and simulation_manager.running:
        raise QyapiError("Stop live simulation before requesting a scene snapshot.")
    return _contact_query("check_intersections", scene=scene, highlight=_highlight)


def contact_status():
    """Return the last contact report, including a rejected run's bound feature names."""
    if not simulation_manager.running and _session.mode == MODE_FAILED and _session.failed_contact:
        return deepcopy(_session.failed_contact)
    return _contact_query("contact_status")


def memory_usage():
    """Return bytes and shares of tracked GPU buffers on the loaded simulator."""
    return _contact_query("memory_usage")


def wind(source="scene"):
    """Report authored wind and the last submitted sample. Use source='run' for a bound run."""
    if not isinstance(source, str) or source not in ("scene", "run"):
        raise QyapiError("Choose scene or run", entity="source")
    manager = simulation_manager
    live = manager.running
    if source == "run":
        if live:
            block = manager.live_settings
            if block is None:
                raise QyapiError("Live settings are externally controlled", code="EXTERNAL_SETTINGS")
        else:
            _check_run(_session.run_id)
            block = _session.settings
    else:
        block = _resolve()
    if block.wind is None:
        raise QyapiError("Wind requires PDNewton", code="UNSUPPORTED_FEATURE")
    step = (manager.run_count if live else _session.substeps) if source == "run" else 0
    sample = _sample_wind(block, step)
    last = manager.last_wind if live else (_session.last_wind if _session.prepared else None)
    return dict(source=source, authored=block.wind.report(block.values), resolved=sample.report(),
                last_submitted=last.report() if last else None,
                run_id=manager.live_id if live else (_session.run_id if _session.prepared else None),
                external_settings=bool(live and manager.live_settings is None))


def _sample_wind(block, step=0):
    try:
        return block.sample(step=step)
    except (settings.airflow.WindError, ReferenceError) as exc:
        raise QyapiError(str(exc), code="WIND_SOURCE", entity="wind.object",
                         hint="Choose a Wind object or switch to OFF.") from exc


def _update_wind(engine):
    """Sample once per explicit advance. Invalid input cannot advance the old field."""
    block = _session.settings
    if block.wind is None:
        return
    try:
        current = _sample_wind(block, _session.substeps + 1)
        last = _session.last_wind
        if last is None or current.numbers != last.numbers:
            engine.set_parameters(current.numeric())
            _session.last_wind = current
    except Exception as exc:
        _session.last_error = str(exc)
        # Keep deferred results available for explicit synchronization or discard.
        if not _session.unsynced:
            _session.mode = MODE_FAILED
            _session.prepared = False
        if isinstance(exc, QyapiError):
            raise
        raise QyapiError(str(exc), code="SOLVER_FAILED") from exc


def _resolve(**options):
    panel = _solver_panel()
    if panel is None:
        raise QyapiError("The scene has no solver settings")
    try:
        return settings.resolve(panel, **options)
    except settings.SettingError as exc:
        raise QyapiError(str(exc), entity=exc.field, hint="See sim.parameter_schema().") from exc


def _diff(before, after):
    changes = {}
    for key in sorted(before.values.keys() | after.values.keys()):  # Named configuration fields.
        a, b = before.values.get(key), after.values.get(key)
        if a != b:
            changes[key] = {"scene": a, "run": b}
    if before.wind and after.wind:
        original, current = before.wind.report(before.values), after.wind.report(after.values)
        for key in ("mode", "object", "scale"):  # A channel can change without a numeric edit.
            a, b = original[key], current[key]
            if a != b:
                changes["wind." + key] = {"scene": a, "run": b}
    if before.solver != after.solver:
        changes["solver"] = {"scene": before.solver, "run": after.solver}
    return changes


def _report(block, run_id=None):
    row = block.report()
    row["apply_on_start"] = bool(_solver_panel().apply_on_start)
    if run_id is not None:
        row.update(source="run", run_id=run_id, scene_differences=_diff(_resolve(), block))
    else:
        row.update(source="scene", stored=[k for k, v in block.origins.items() if v != "default"])
    return row


def parameters(source="scene"):
    """Inspect scene settings or the current run's frontend submission, without engine readback."""
    if not isinstance(source, str):
        raise QyapiError("Choose scene or run", entity="source")
    if source == "scene":
        return _report(_resolve())
    if source != "run":
        raise QyapiError("Choose scene or run", entity="source")
    if simulation_manager.running:
        if simulation_manager.live_settings is None:
            raise QyapiError("Live settings are externally controlled", code="EXTERNAL_SETTINGS")
        return _report(simulation_manager.live_settings, simulation_manager.live_id)
    _check_run(_session.run_id)
    return _report(_session.settings, _session.run_id)


def _require_idle():
    _require_synced()
    if simulation_manager.running or _session.mode == MODE_STEPPING:
        raise QyapiError("Stop simulation before editing settings", code="RUN_ACTIVE")


def _before_panel_application():
    _require_idle()
    _discard_payload(keep_colors=True)


def configure(*, solver=None, parameters=None, step_h=None, preset=None, run_id=None, wind=None):
    """Write a validated scene edit or persist one synchronized run. Does not save the file."""
    _require_idle()
    options = (solver, parameters, step_h, preset, wind)
    panel = _solver_panel()
    if run_id is not None:
        if any(v is not None for v in options):
            raise QyapiError("Specify run_id alone", entity="run_id")
        _check_run(run_id)
        block = _session.settings
        solver, fields = block.solver, block.values
        binding = block.wind
    else:
        if (solver is None and preset is None and step_h is None and wind is None
                and (parameters is None or isinstance(parameters, dict) and not parameters)):
            raise QyapiError("Provide a solver, a preset, parameters, a step limit or a run_id")
        block = _resolve(solver=solver, parameters=parameters, step_h=step_h,
                         preset=preset, wind=wind, editing=True)
        binding = block.wind if block.wind and block.wind.origin == "caller" else None
        fields = {k: v for k, v in block.values.items() if block.origins[k] in ("caller", "preset")}
        if preset is not None or solver is not None:
            solver = block.solver
    if binding is not None:
        _sample_wind(block)
    try:
        before = settings.resolve(panel)
    except settings.SettingError:
        # An explicit edit can resolve an old duplicate entry.
        before = None
    try:
        stored = settings.commit(panel, solver, fields, wind=binding)
    except Exception as exc:
        raise QyapiError(str(exc), code="WRITE_FAILED", entity=getattr(exc, "field", None)) from exc
    simulation_manager.contact_error = ""
    if _session.prepared and stored.identifier != _session.settings.identifier:
        _discard_payload(keep_colors=True)
    result = _report(stored)
    result["changed"] = {k: stored.values[k] for k in fields
                         if before is None or before.values.get(k) != stored.values[k]}
    if solver is not None and (before is None or before.solver != stored.solver):
        result["changed"]["solver"] = stored.solver
    if binding is not None and (before is None or before.wind != stored.wind):
        result["changed"]["wind"] = stored.wind.report(stored.values)
    result["undo_step"] = bool(_end_write("configure solver settings"))
    return result


def _source(block):
    if "caller" in block.origins.values() or (block.wind and block.wind.origin == "caller"):
        return "caller"
    return "preset" if block.preset else "scene"


def status():
    """What the surface is doing, and what the scene holds.

    ``live_running`` is read from the manager rather than from the mode, so a
    run started by a panel toggle is reported as live even though it did not go
    through this surface.
    """
    manager = simulation_manager
    live = bool(getattr(manager, "running", False))
    mode = MODE_LIVE if live else _session.mode
    block = manager.live_settings if live else _session.settings if _session.prepared else None
    scene = _scene()
    frame_hint = None
    step_h = block.values["step_h"] if block else None
    if scene is not None and getattr(scene, "qmyi", None) is not None:
        frame_hint = float(getattr(scene.qmyi.simulation, "next_n_frames", 0) or 0) or None
    return {
        "mode": mode,
        "prepared": bool(_session.prepared),
        "run_id": manager.live_id if live else (_session.run_id if _session.prepared else None),
        "configuration_id": block.identifier if block else None,
        "external_settings": bool(live and block is None),
        "unsynced": _session.unsynced,
        "engine_bound": manager.simulator is not None,
        "live_running": live,
        "objects": len(manager.simulated_objects),
        "substeps": int(_session.substeps),
        "wall_time_s": round(float(_session.wall_time), 6),
        "step_h_s": step_h,
        "solver": block.solver if block else None,
        "solver_source": block.solver_source if block else None,
        "parameters_source": _source(block) if block else None,
        "parameter_count": len(block.values) if block else 0,
        "last_error": _session.last_error or manager.contact_error or None,
        "panel_next_n_frames": frame_hint,
    }


def prepare(solver=None, parameters=None, step_h=None, *, preset=None, wind=None):
    """Make the scene runnable and bind it to the engine.

    Walks the order the engine needs: refresh the identities, test every
    participating outline, apply the solver name and parameter block, build the
    payload (which regenerates a mesh whose granularity changed) and hand it to
    the engine. Repeatable: the same arguments leave the same bound state.

    Scene settings are overlaid by the optional preset and caller values.
    Step limits are in seconds. Only configure writes solver settings to the scene.
    """
    _require_synced()
    manager = simulation_manager
    if getattr(manager, "running", False):
        raise QyapiError("a live run is active",
                         ("call qyapi.sim.stop() before preparing",))
    if _session.mode == MODE_STEPPING:
        raise QyapiError("a step is in flight", ("finish it before preparing again",))

    invalid = _invalid_patterns()
    if invalid:
        _refuse_invalid(invalid, "simulation preparation")

    block = _resolve(solver=solver, parameters=parameters, step_h=step_h, preset=preset, wind=wind)
    sample = _sample_wind(block)
    scene = _resolve()
    import Qianyi_DP
    if block.solver not in Qianyi_DP.simulator.get_all_solver():
        raise QyapiError(f"Unavailable solver {block.solver!r}", entity="solver")
    solver, values = block.solver, block.values
    solver_source, parameters_source = block.solver_source, _source(block)
    step_h = values["step_h"]
    # Once submission starts, an exception may leave the native map partially changed.
    _discard_payload(keep_colors=True)
    try:
        manager.setup_data(block)
        manager.simulator = block.submit(sample)
        manager.simulator.input_data({"mesh_list": manager.simulated_objects, "sewings": manager.sewings})
        manager.validate_contact_start(block)
        summary = _payload_summary(manager, solver, values, solver_source, parameters_source, step_h)
        binding = _input_key()
        summary["participants"] = _participants(manager)
    except Exception as error:
        _discard_payload(keep_colors=True)
        _session.mode = MODE_FAILED
        _session.last_error = str(error)
        manager.contact_error = str(error)
        from ..model.rest_shape import RestError
        code = "INVALID_REST_SHAPE" if isinstance(error, RestError) else "SOLVER_FAILED"
        raise QyapiError(str(error), code=code) from error
    _session.mode = MODE_PREPARED
    _session.prepared = True
    _session.run_id = uuid.uuid4().hex
    _session.binding = binding
    _session.settings = block
    _session.last_wind = sample
    summary["wind_sample"] = sample.report() if sample else None
    summary.update(block.report(), run_id=_session.run_id, scene_differences=_diff(scene, block),
                   apply_on_start=bool(_solver_panel().apply_on_start))
    _session.step_h = step_h
    _session.last_error = None
    _session.prepared_summary = deepcopy(summary)
    summary["undo_step"] = bool(_end_write(f"prepare simulation ({solver})"))
    return summary


def _participants(manager):
    from .refs import _ref
    table = []
    for i, item in enumerate(manager.simulated_objects):  # One bound object record.
        obj = item["obj"]
        pattern = obj.qmyi_simulation_props.pattern if not item["object_type"] else None
        table.append({"index": i, "object": obj.name, "role": "cloth" if pattern else "collider",
                      "owner": _ref(pattern.project, "pattern", pattern) if pattern else None,
                      "mesh_signature": pattern.mesh_signature if pattern else hashlib.blake2b(
                          item["triangles"],digest_size=16).hexdigest(),
                      "vertex_offset": item["vertices_offset"], "vertex_count": len(item["vertices"]) // 3,
                      "triangle_offset": item["faces_offset"], "triangle_count": len(item["triangles"]) // 3,
                      "edge_offset": item["edges_offset"], "edge_count": len(item["edges"]) // 2})
    return table


def _payload_summary(manager, solver, values, solver_source, parameters_source, step_h):
    vertices = 0
    triangles = 0
    # Loop over the payload entries: the counts come from per-object RNA arrays.
    for entry in manager.simulated_objects:
        vertices += len(entry["vertices"]) // 3
        triangles += len(entry["triangles"]) // 3
    stitches = 0
    for sewing in manager.sewings:
        # Each row is already one pair of mesh vertex indices.
        stitches += len(sewing["stitches"])
    return {
        "solver": str(solver),
        "solver_source": solver_source,
        "parameters_source": parameters_source,
        "parameter_count": len(values),
        "step_h_s": step_h,
        "objects": len(manager.simulated_objects),
        "vertices": vertices,
        "triangles": triangles,
        "sewings": len(manager.sewings),
        "stitches": stitches,
    }


def _failed_contact(engine, update):
    """Resolve one native failure against this run's frozen index table only."""
    try:
        report = dict(engine.contact_status())
        if not report.get("blocked") or not report.get("obstruction"):
            return None
        cause = dict(report["obstruction"])
        table = _session.prepared_summary["participants"]
        vertices = cause.get("vertices", ())
        split = {"VF": 1, "EE": 2}.get(cause.get("pair"), 0)
        features = []
        for side, indices in (("a", vertices[:split]), ("b", vertices[split:])):
            index = cause.get("object_" + side)
            if index is None:
                continue
            if not 0 <= index < len(table):
                return None
            row = table[index]
            item = {key: row[key] for key in ("index", "object", "role", "owner", "mesh_signature")}
            if indices:
                local = [v - row["vertex_offset"] for v in indices]
                if not all(0 <= v < row["vertex_count"] for v in local):
                    return None
                item["vertices"] = local
                if cause.get("driver") in indices:
                    item["driver"] = cause["driver"] - row["vertex_offset"]
            else:
                key = "edge" if side == "a" and "edge" in cause else "face"
                field = "edge" if key == "edge" else "triangle"
                local = cause[key] - row[field + "_offset"]
                if not 0 <= local < row[field + "_count"]:
                    return None
                item[key] = local
            features.append(item)
        cause.update(run_id=_session.run_id, update=update, features=features)
        return dict(report, source="run", obstruction=cause)
    except Exception:
        # A legacy or unavailable diagnostic must never hide the solve error.
        return None


def _failure_context():
    if not _session.failed_contact:
        return {}
    cause = deepcopy(_session.failed_contact["obstruction"])
    return {"entity": cause, "affected": list(dict.fromkeys(f["object"] for f in cause["features"]))}


def _substep(manager, engine, step_h, *, offset=0):
    """One engine update: the world matrices, then the step."""
    # Loop over the payload entries: one matrix comparison per object, which is
    # a per-object RNA read.
    for index, entry in enumerate(manager.simulated_objects):
        matrix = entry["obj"].matrix_world
        if matrix != manager.world_matrixs[index]:
            manager.world_matrixs[index] = matrix.copy()
            engine.update_world_matrix(index, manager.world_matrixs[index])
    try:
        engine.update(step_h)
        if manager.contact_check and "_colors" in manager.contact_check:
            manager.contact_check.pop("_colors", None)
            manager.contact_check.pop("_transforms", None)
    except Exception:
        _session.failed_contact = _failed_contact(engine, _session.substeps + offset + 1)
        raise


def _engine_statistics(engine):
    """Whatever the engine reports, passed through unchanged.

    A statistic the engine does not offer is absent rather than zero, so a
    missing residual cannot be read as a converged one.
    """
    statistics = {}
    getter = getattr(engine, "get_residual_metrics", None)
    if callable(getter):
        try:
            residuals = getter()
        except Exception:
            residuals = None
        if residuals is not None:
            statistics["residuals"] = {
                str(key): float(value) for key, value in dict(residuals).items()}
    if hasattr(engine, "contact_status"):
        statistics["contact"] = dict(engine.contact_status())
        simulation_manager.contact_stats = statistics["contact"]
    return statistics


def step(frames=1, dt=None):
    """Advance the engine by ``frames`` substeps on this thread, then report.

    Applies the resulting positions to the pattern meshes before returning, so
    the geometry a caller reads is the geometry of that substep. A failure
    raised by the engine is reported to the caller: the session leaves the
    stepping mode and needs a new ``prepare()``, because the engine's own state
    after a failed update is not knowable from here.
    """
    manager = simulation_manager
    if getattr(manager, "running", False):
        raise QyapiError("a live run is active",
                         ("call qyapi.sim.stop() before stepping",))
    if _session.mode == MODE_FAILED:
        raise QyapiError("the previous run failed",
                         (f"last error: {_session.last_error}",
                          "call qyapi.sim.prepare() again"))
    if not _session.prepared:
        raise QyapiError(_session.last_error or "nothing is prepared",
                         ("call qyapi.sim.prepare() first",))

    _require_synced()
    _check_run(_session.run_id)
    frames = int(frames)
    if frames < 1:
        raise QyapiError(f"frames must be at least 1, got {frames}")
    step_h = float(dt) if dt is not None else float(_session.step_h)
    if not np.isfinite(step_h) or not step_h > 0.0:
        raise QyapiError(f"dt must be positive, got {step_h}")

    engine = _bound_engine()
    _update_wind(engine)
    _session.mode = MODE_STEPPING
    start = time.perf_counter()
    try:
        # Loop over substeps: each one is an engine call, which is inherently
        # sequential and cannot be expressed as one array operation.
        for _index in range(frames):
            _substep(manager, engine, step_h, offset=_index)
        vertices = np.asarray(engine.get_simulation_data()).reshape(-1).copy()
        colors = None
        try:
            colors = np.asarray(engine.get_debug_colors()).reshape(-1).copy()
        except Exception:
            colors = None
        manager.apply_simulation_data(vertices, colors)
    except Exception as error:
        _session.mode = MODE_FAILED
        _session.prepared = False
        _session.last_error = f"{type(error).__name__}: {error}"
        manager.contact_error = _session.last_error
        console.error("qyapi.sim.step failed: ", _session.last_error)
        raise QyapiError(
            f"the engine failed during a step: {_session.last_error}",
            ("the session is no longer stepping",
             "call qyapi.sim.prepare() before running again"),
            code="SOLVER_FAILED", **_failure_context()) from error

    elapsed = time.perf_counter() - start
    manager.record_frame(step_h * frames, elapsed)
    _session.substeps += frames
    _session.wall_time += elapsed
    _session.mode = MODE_PREPARED
    _session.last_error = None
    return {
        "substeps": frames,
        "frames": int(_session.substeps),
        "wall_time_s": round(elapsed, 6),
        "total_wall_time_s": round(_session.wall_time, 6),
        "substeps_per_second": round(frames / elapsed, 3) if elapsed > 0 else None,
        "step_h_s": step_h,
        "mode": _session.mode,
        "engine_statistics": _engine_statistics(engine),
    }


def start():
    """Start live with the current prepared submission or the scene settings."""
    return _start(use_prepared=True)


def _start(*, use_prepared):
    _require_synced()
    manager = simulation_manager
    if _session.mode == MODE_STEPPING:
        raise QyapiError("a step is in flight",
                         ("step() is synchronous; start() refused",
                          "the active mode is stepping"))
    if getattr(manager, "running", False):
        return status()

    invalid = _invalid_patterns()
    if invalid:
        # Refusing here is what keeps the manager's own refusal (which reports
        # through a popup in a UI session) out of a scripted call.
        _refuse_invalid(invalid, "simulation")

    prepared = None
    if use_prepared and _session.prepared:
        _check_run(_session.run_id)
        prepared = _session.settings
    try:
        started = manager.start_simulation(prepared)
    except ValueError as error:
        raise QyapiError(str(error), entity=getattr(error, "field", None)) from error
    if not started:
        raise QyapiError("the run was refused", ("call qyapi.sim.status() to see why",))
    return status()


def stop():
    """End a live run, whichever path started it."""
    manager = simulation_manager
    if not getattr(manager, "running", False) and _session.mode != MODE_LIVE:
        return status()
    manager.stop_simulation()
    # The frame-driven flavour installs its own handler; end it as well so a
    # stop from here really stops whatever is running.
    manager.stop_simulation_with_animation()
    _session.clear()
    return status()


def _object_positions(obj):
    """Simulated local positions, the rest pose when nothing ran yet."""
    props = obj.qmyi_simulation_props
    mesh = obj.data
    count = len(mesh.vertices)
    simulated = None
    if props.is_pattern_mesh:
        simulated = props.get_simulation_vertices()
    if simulated is not None and len(simulated) == count:
        return np.asarray(simulated, dtype=np.float32)
    local = np.empty(count * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", local)
    return local.reshape(-1, 3)


def read(patterns=None):
    """The positions of every participating object, local and world.

    ``patterns`` filters by pattern name (one name or a list). Reading moves
    nothing: it reads the simulated shape key, falls back to the mesh, and
    counts the positions that are not finite instead of failing on them.
    """
    refresh_all_uuids()
    wanted = None
    if patterns is not None:
        wanted = {patterns} if isinstance(patterns, str) else {str(name) for name in patterns}

    entries = []
    for obj in participation_objects():  # loop: one RNA read per object
        props = obj.qmyi_simulation_props
        name = None
        if props.is_pattern_mesh:
            try:
                name = props.pattern.name
            except ValueError:
                name = None
        if wanted is not None and (name is None or name not in wanted):
            continue
        local = _object_positions(obj)
        matrix = np.asarray(obj.matrix_world, dtype=np.float32)
        world = local @ matrix[:3, :3].T + matrix[:3, 3]
        entries.append({
            "name": name or obj.name,
            "object": obj.name,
            "vertex_count": int(local.shape[0]),
            "local": local,
            "world": world,
            # Count vertices, not components: one bad coordinate is one vertex
            # a caller has to deal with.
            "non_finite": int(np.count_nonzero(~np.isfinite(local).all(axis=1))),
        })

    if wanted is not None:
        found = {entry["name"] for entry in entries}
        missing = sorted(wanted - found)
        if missing:
            raise QyapiError(f"no participating pattern named {', '.join(missing)}",
                             ("qyapi.sim.read() lists every participating object",
                              "call qyapi.state() for the pattern names of the scene"))
    return _plain({"objects": entries, "source":"scene", "unsynced":_session.unsynced})


def _plain(value):
    """Plain data out, without importing the surface's own converter."""
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    return value


def _discard_payload(*, keep_colors=False):
    """Retire the index table and stop its consumers before another prepare."""
    manager = simulation_manager
    if manager.running:
        manager.stop_simulation()
        manager.stop_simulation_with_animation()
    manager.contact_check = None
    manager.contact_memory = None
    manager.contact_stats = None
    manager.contact_error = ""
    manager.simulated_objects.clear()
    manager.world_matrixs.clear()
    manager.sewings.clear()
    if not keep_colors:
        manager.colored_objects.clear()
    manager.simulator = None
    _session.clear()


def invalidate_after_undo():
    """Detach the old payload without writing to restored Blender meshes."""
    _discard_payload()
    simulation_manager.stop_play_cache()


def invalidate_pattern_state(pattern, scene):
    """A changed participant or effective stiffness requires a fresh engine binding."""
    manager = simulation_manager
    if not manager.running and not _session.prepared:
        return
    obj = pattern.mesh_object
    if obj is None:
        return
    entry = next((item for item in manager.simulated_objects if item['obj'] == obj), None)
    state = pattern.simulation_state
    scale = pattern.stiffness_scale if state == 'STIFFENED' else 1.0
    if entry is None and state == 'EXCLUDED':
        return
    if (entry is not None and entry['simulation_state'] == state.lower()
            and entry['stiffness_scale'] == scale):
        return

    _discard_payload()
    if scene is not None:
        settings = scene.qmyi.simulation
        if settings.enable_free_simulation:
            settings.enable_free_simulation = False
        if settings.simulation_with_animation:
            settings.simulation_with_animation = False
    _session.last_error = f"{pattern.name}: simulation state changed. Restart or call qyapi.sim.prepare()."
    console.warning(_session.last_error)


def _begin_pattern_edit(scene):
    """Stop all frame writers before editing the displayed pose or layer order."""
    _require_synced()
    settings = scene.qmyi.simulation
    for field in ("enable_free_simulation", "simulation_with_animation", "play_frame_cache"):
        if getattr(settings, field):
            setattr(settings, field, False)
    _discard_payload(keep_colors=True)


def _restore_rest_pose(obj):
    """Copy the full local rest coordinates without replacing the shape key."""
    mesh = obj.data
    keys = mesh.shape_keys.key_blocks if mesh.shape_keys is not None else None
    if keys is None or "QYSim" not in keys or "QYBasis" not in keys:
        return False
    rest = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    keys["QYBasis"].data.foreach_get("co", rest)
    keys["QYSim"].data.foreach_set("co", rest)
    mesh.update()
    simulation_manager.colored_objects.discard(obj.name)
    return True


def reset():
    """Discard the simulated positions and go back to the rest pose.

    Patterns, sewings and solver parameters are untouched. The session becomes
    idle, so the next run needs a ``prepare()`` - which is also what re-binds
    the engine, and therefore what makes the following run start from rest.
    """
    _require_synced()
    refresh_all_uuids()
    cleared = 0
    for obj in participation_objects():  # loop: one shape-key write per object
        if _restore_rest_pose(obj):
            cleared += 1

    summary = status()
    simulation_manager.contact_check = None
    simulation_manager.contact_memory = None
    simulation_manager.contact_stats = None
    simulation_manager.contact_error = ""
    _session.clear()
    return {"objects": cleared, "mode": _session.mode, "before_reset": summary}


def _end_write(message):
    """Close a write call with one undo step (see qyapi.transaction)."""
    from . import end_write

    return end_write(message)


def inspect(project=None, *, adjacency="welded", intersections=True):
    """Summarize scene geometry and intersections. Lengths in mm. Unavailable checks return None."""
    from .data import diagnostics
    return diagnostics.inspect(project, adjacency=adjacency, intersections=intersections)["summary"]
