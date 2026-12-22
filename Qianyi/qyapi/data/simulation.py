"""Stepped solver access. All dynamic targets use local metres in bound vertex order."""
import math
import time
import numpy as np
import bpy
from .. import sim
from ..errors import QyapiError
from .mesh import _number_array


def register_collider(object_name, *, layer=-10, animated=True, enabled=True):
    """Configure an existing Blender mesh as a collider, before prepare."""
    from .. import _address as addr
    sim._require_synced()
    if sim.simulation_manager.running:
        raise QyapiError("Stop the live run first",code="RUN_ACTIVE")
    obj = bpy.data.objects.get(object_name)
    if not obj or obj.type != "MESH" or obj.qmyi_simulation_props.is_pattern_mesh:
        raise QyapiError("Expected a non-pattern mesh",entity=object_name)
    props = obj.qmyi_simulation_props
    props.collision_layer = int(layer)
    props.vertices_updated_every_frame = bool(animated)
    props.participate_in_simulation = bool(enabled)
    sim._discard_payload()
    addr.write_done("configure collider")
    return {"object":obj.name,"layer":props.collision_layer,"enabled":bool(enabled)}


def read(run_id, fields=("vertices",)):
    """Read solver-local XYZ in m, optional forces in solver units. Order follows prepare."""
    from .. import capabilities
    sim._check_run(run_id)
    engine = sim._bound_engine()
    result = {"run_id":run_id, "source":"solver","substeps":sim._session.substeps,
              "unsynced":sim._session.unsynced}
    for field in ([fields] if isinstance(fields,str) else fields):  # Each field invokes a different getter.
        if field == "vertices":
            result[field] = engine.get_simulation_data().reshape(-1,3).copy()
        elif field in ("forces","elastic_forces"):
            capabilities("forces")
            result[field] = engine.get_forces(field=="elastic_forces").reshape(-1,3).copy()
        elif field == "residuals":
            capabilities(field)
            stats = sim._engine_statistics(engine)
            if field not in stats:
                raise QyapiError("Residuals unavailable", code="UNSUPPORTED_FEATURE", entity=field)
            result[field] = stats[field]
        else:
            raise QyapiError("Unavailable simulation field", code="UNSUPPORTED_FEATURE", entity=field)
    return result


def _direct_pins(item):
    return (item["fixed_vertices"] > .01) & (item["attached_vertices"] <= .01)


def _motion(targets):
    table = sim._session.prepared_summary["participants"]
    plans = {}
    for target in targets:  # Per-participant topology and target array.
        if not isinstance(target, dict) or "vertices" not in target:
            raise QyapiError("Expected a participant row with vertices", code="INVALID_ARRAY")
        i = target.get("index")
        if type(i) is not int or not 0 <= i < len(table) or i in plans:
            raise QyapiError("Invalid or duplicate participant index",code="INVALID_INDICES")
        entry = table[i]
        if (entry["mesh_signature"] != target.get("mesh_signature")
                or entry["object"] != target.get("object")):
            raise QyapiError("Motion topology or owner changed",code="MESH_SIGNATURE_MISMATCH")
        item = sim.simulation_manager.simulated_objects[i]
        if entry["role"] == "cloth" and not np.any(_direct_pins(item)):
            raise QyapiError("Direct targets require fixed pins. Move the collider for attachments.",
                             entity=entry["object"])
        end = _number_array(target["vertices"], (entry["vertex_count"],3), "target").astype(np.float32)
        start = sim._session.targets.get(i, item.get("vertices_sim",item["vertices"]).reshape(-1,3))
        plans[i] = start, end
    return plans


def set_wind(run_id, wind=None, **fields):
    """Schedule wind for the next advance or step. Pass a dictionary or keyword fields."""
    from ...model.wind import update
    sim._check_run(run_id)
    if wind is not None and fields:
        raise QyapiError("Pass a wind dictionary or keyword fields, not both")
    try:
        block = update(sim._session.settings, fields if wind is None else wind)
    except sim.settings.SettingError as exc:
        raise QyapiError(str(exc), entity=exc.field) from exc
    sample = sim._sample_wind(block, sim._session.substeps + 1)
    sim._session.settings = block
    return dict(run_id=run_id, next_sample=sample.report(), configuration_id=block.identifier)


def _positions(engine):
    vertices = engine.get_simulation_data().reshape(-1, 3).copy()
    if not np.isfinite(vertices).all():
        raise QyapiError("Solver returned nonfinite positions", code="SOLVER_FAILED")
    return vertices


def _fixed_drift(vertices):
    """Compare the final cloth sample with commanded positions, in world mm."""
    session = sim._session
    manager = sim.simulation_manager
    count, maximum, worst = 0, None, None
    for row in session.prepared_summary["participants"]:
        if row["role"] != "cloth":
            continue
        i = row["index"]
        item = manager.simulated_objects[i]
        ids = np.flatnonzero(_direct_pins(item))
        if not len(ids):
            continue
        count += len(ids)
        target = session.targets.get(i, item["vertices_sim"].reshape(-1, 3))
        actual = vertices[row["vertex_offset"] + ids].astype(np.float64)
        # The translation cancels for a displacement. Preserve scale and reflection.
        basis = np.asarray(manager.world_matrixs[i], dtype=np.float64)[:3, :3]
        offset = ((actual - target[ids]) @ basis.T) * 1000.
        distances = np.linalg.norm(offset, axis=1)
        j = int(np.argmax(distances))
        if maximum is None or distances[j] > maximum:
            maximum = float(distances[j])
            worst = {"object": row["object"], "index": i, "vertex": int(ids[j]),
                     "offset_mm": offset[j].tolist()}
    return {"fixed_vertices": count, "max_mm": maximum, "worst": worst}


def advance(run_id, *, substeps=None, duration_s=None, targets=(), sample_every=None,
            defer=False, max_steps=10000, measure_fixed=False):
    """Advance by count or seconds. measure_fixed reports endpoint drift of direct cloth pins in mm."""
    sim._check_run(run_id)
    if not isinstance(measure_fixed, bool):
        raise QyapiError("measure_fixed must be a boolean")
    session = sim._session
    if (substeps is None) == (duration_s is None):
        raise QyapiError("Specify either substeps or duration_s")
    dt = session.step_h
    if duration_s is not None:
        if not np.isfinite(duration_s) or duration_s <= 0:
            raise QyapiError("Duration must be finite and positive")
        substeps = max(1,math.ceil(duration_s/dt))
        if substeps>1 and np.float32(duration_s/(substeps-1))<=np.float32(dt):
            substeps -= 1
        dt = duration_s/substeps
    if type(max_steps) is not int or type(substeps) is not int or not 1 <= substeps <= max_steps:
        raise QyapiError("Substep budget exceeded or invalid",code="STEP_LIMIT")
    if sample_every is not None and (type(sample_every) is not int or sample_every<1):
        raise QyapiError("Expected a positive sample interval")
    plans = _motion(targets)
    engine = sim._bound_engine()
    sim._update_wind(engine)
    manager = sim.simulation_manager
    session.mode = sim.MODE_STEPPING
    session.pending_vertices = None
    start = time.perf_counter()
    samples = []
    try:
        for i in range(1,substeps+1):  # Each solver update depends on the preceding state.
            for idx,(a,b) in plans.items():  # Separate buffers for each motion target.
                value = b if i==substeps else a + (b-a)*(i/substeps)
                engine.update_local_vertices(idx,np.ascontiguousarray(value,dtype=np.float32).ravel())
            sim._substep(manager,engine,dt)
            session.substeps += 1
            if sample_every and (i % sample_every == 0 or i==substeps):
                samples.append({"step": session.substeps, "vertices": _positions(engine)})
        session.targets.update({i:end for i,(_,end) in plans.items()})
        session.unsynced = True
        session.mode = sim.MODE_PREPARED
        # A sampling request always includes the endpoint. Never expose the
        # deferred writeback buffer to a caller that can edit its own sample.
        if samples:
            last = samples[-1]["vertices"]
            session.pending_vertices = last.copy() if defer else last
        elif measure_fixed:
            session.pending_vertices = _positions(engine)
        if measure_fixed:
            drift = _fixed_drift(session.pending_vertices)
        if not defer:
            sync(run_id)
    except Exception as exc:
        session.mode = sim.MODE_FAILED
        session.prepared = session.unsynced = False
        session.pending_vertices = None
        session.last_error = str(exc)
        raise QyapiError(str(exc), code="SOLVER_FAILED", hint="Call sim.prepare() again.",
                         **sim._failure_context()) from exc
    elapsed = time.perf_counter()-start
    session.wall_time += elapsed
    manager.record_frame(dt*substeps,elapsed)
    return {"run_id":run_id,"substeps":substeps,"total_substeps":session.substeps,
            **({"fixed_drift": drift} if measure_fixed else {}),
            "targets":{i:value.copy() for i,value in session.targets.items() if i in plans},
            "duration_s":dt*substeps,"step_h_s":dt,"wall_time_s":elapsed,
            "stop_reason":"completed","samples":samples,"unsynced":session.unsynced,
            "engine_statistics":sim._engine_statistics(engine)}


def sync(run_id):
    """Apply the latest local solver positions to the current Blender meshes once."""
    sim._check_run(run_id)
    if sim._session.unsynced:
        vertices = sim._session.pending_vertices
        if vertices is None:
            vertices = _positions(sim._bound_engine())
        sim.simulation_manager.apply_simulation_data(vertices.reshape(-1))
        sim._session.unsynced = False
        sim._session.pending_vertices = None
    return sim.status()


def discard(run_id):
    """Retire this prepared run without applying pending solver positions."""
    if not sim._session.prepared or sim._session.run_id != run_id or sim.simulation_manager.running:
        raise QyapiError("No matching stepped run",code="STALE_RUN")
    sim._discard_payload()
    return sim.status()
