"""Checked material edits shared by the editor and qyapi."""

from numbers import Real
import math

import bpy
import numpy as np

from ..model import symmetry
from ..model.geometry import Edge2D
from ..model.internal_line import InternalLine
from ..model.sewing import SewingOneSide
from . import sim
from .errors import QyapiError


def _checked(value, key):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise QyapiError("Expected a number", entity=key)
    try:
        value = float(value)
    except OverflowError as exc:
        raise QyapiError("Number outside the supported range", entity=key) from exc
    if not math.isfinite(value) or abs(value) > float(np.finfo(np.float32).max):
        raise QyapiError("Expected a finite float32 value", entity=key)
    if key == "fold_angle" and abs(value) > float(np.float32(math.pi)):
        raise QyapiError("Fold angle must be within ±pi radians", entity=key)
    if key == "shortening" and np.float32(value) >= 1.:
        raise QyapiError("Shortening must be below 100 percent", entity=key)
    return float(np.float32(value))


def expand_edges(edges, whole_line):
    """Resolve shared and symmetric records once per sketch before making any edit."""
    result, peers = {}, {}
    for edge in edges:  # One authored target per RNA edge.
        if not isinstance(edge, Edge2D):
            raise QyapiError("Select only edges or only seam sides")
        parent = edge.get_parent()
        if whole_line and not isinstance(parent, InternalLine):
            raise QyapiError("Whole-line editing requires an internal line")
        sketch = edge.sketch
        if any(p.generator_uuid != -1 for p in sketch.reading_patterns()):
            raise QyapiError("Detach generated geometry before changing edge settings")
        if sketch.symmetry_axis != "OFF" and sketch not in peers:
            try:
                mapping, _, _ = symmetry.counterparts(symmetry.read(sketch), symmetry.axis_of(sketch.owner))
                peers[sketch] = mapping, {e.global_uuid: e for e in sketch.all_edges()}
            except symmetry.GeometryRefused as exc:
                raise QyapiError(str(exc), code="REST_CONFLICT") from exc
        for target in (parent.edges if whole_line else [edge]):  # Each segment has its own identity.
            result[target.global_uuid] = target
            if sketch in peers:
                mapping, table = peers[sketch]
                other = mapping.get(target.global_uuid)
                if other not in table:
                    raise QyapiError("Missing symmetric edge", code="REST_CONFLICT")
                result[other] = table[other]
    return tuple(result.values())


def apply(changes):
    """Validate the complete edit before stopping an old binding. Caller owns undo."""
    sim._require_synced()
    plan = {}
    for item, field, raw in changes:  # Every scalar has an independently addressed RNA owner.
        if raw is None:
            continue
        value = _checked(raw, field)
        if field == "fold_angle" and value and isinstance(item, Edge2D):
            parent = item.get_parent()
            if not isinstance(parent, InternalLine) or parent.is_hole:
                raise QyapiError("A boundary has no fold hinge. Set the seam angle instead.",
                                 code="INVALID_REST_SHAPE", entity=item.global_uuid)
        key = item.as_pointer(), field
        if key in plan and plan[key][1] != value:
            raise QyapiError("Different assignments for one target", code="REST_CONFLICT")
        plan[key] = item, value
    if not plan:
        raise QyapiError("Specify an angle or shortening")
    edits = [(item, field, getattr(item, field), value)
             for (_, field), (item, value) in plan.items() if getattr(item, field) != value]
    if not edits:
        return 0
    if sim.simulation_manager.running:
        controls = bpy.context.scene.qmyi.simulation
        if controls.enable_free_simulation:
            controls.enable_free_simulation = False
        if controls.simulation_with_animation:
            controls.simulation_with_animation = False
    sim._discard_payload()
    try:
        for item, field, _, value in edits:  # Commit the preflighted RNA writes.
            setattr(item, field, value)
    except Exception as exc:
        for item, field, old, _ in edits:  # Restore all selected targets.
            setattr(item, field, old)
        raise QyapiError(str(exc), code="WRITE_FAILED") from exc
    return len(edits)


def edit_selection(items, field, value, whole_line=False):
    if not items:
        raise QyapiError("Selection is empty")
    if all(isinstance(item, SewingOneSide) for item in items):
        targets = [side.sewing if field == "fold_angle" else side for side in items]
        if any(item is None for item in targets):
            raise QyapiError("Missing seam")
    else:
        targets = expand_edges(items, whole_line)
    return apply([(item, field, value) for item in targets])
