"""The pattern component library, without a scene in the way.

A component turns a parameter block into patterns. Building one here returns the
outlines, the edge labels and the outline check, and changes nothing - which is
the loop to use when writing a component: build it, look at the outlines, then
put a generator into the project with it.
"""

from __future__ import annotations

from dataclasses import asdict

import numpy as np

from .. import project_library as lib
from ..project_library import libraries, create_library, bind, scaffold, trust

from . import _address as address
from .errors import QyapiError
from ..model.pattern import boundary_self_intersection
from ..patternlib import component, registry
from ..patternlib.land import land_pattern, landed_boundary


def list(project=None):  # noqa: A001 - the surface's name for this call
    """Every component the library offers, with its parameter schema."""
    _ensure_registered()
    entries = [_entry(info) for info in registry.infos()]
    if project is not None:
        entries.extend(lib.entries(lib.target(project)))
    return address.jsonify({"components": entries})


def info(component_id, project=None):
    """One component's entry."""
    _ensure_registered()
    if project or (":" in component_id and not component_id.startswith("global:")):
        tree = lib.target(project)
        component_id = lib.qualify(tree, component_id)
        if ":" in component_id and not component_id.startswith("global:"):
            entry = next((r for r in lib.entries(tree) if r["id"] == component_id), None)
            if not entry:
                raise QyapiError(f"Unknown component {component_id}")
            return entry
    return address.jsonify(_entry(_info_or_refuse(component_id.removeprefix("global:"))))


def build(component_id, params=None, *, project=None):
    """Build a component and return its outlines; the scene is untouched."""
    _ensure_registered()
    if project or (":" in component_id and not component_id.startswith("global:")):
        tree = lib.target(project)
        component_id = lib.qualify(tree, component_id)
    component_id = component_id.removeprefix("global:")
    schema = None
    try:
        if ":" in component_id:
            from ..project_generation import validate
            module, record = lib.load(tree, component_id, disk=True)
            schema = record["schema"]
            spec = component.build_project(component_id, module, params or {})
            validate(spec, {})
        else:
            info = _info_or_refuse(component_id)
            spec = component.build_component(component_id, _known_params(info, params))
    except Exception as error:
        raise QyapiError(f"component {component_id!r} could not be built: {error}",
                         ("its parameters may not describe a pattern",
                          "qyapi.components.info() has the schema")) from error
    patterns = []
    for pattern in spec.patterns:  # loop: one landed pattern per output
        landed = land_pattern(pattern)
        outline = [[float(point[0]), float(point[1])] for point in landed.vertices]
        boundary = (landed_boundary(landed) if any(e.kind == "bezier" for e in landed.edges)
                    else [outline[edge.v0] for edge in landed.edges])
        intersected, crossing = boundary_self_intersection(
            np.asarray(boundary, dtype="float32"))
        patterns.append({
            "name": landed.name,
            "folds": [asdict(f) for f in pattern.folds],
            "vertices": len(landed.vertices),
            "edges": [{"index": index, "label": edge.name or None, "kind": edge.kind,
                       "v0": edge.v0, "v1": edge.v1, "sewable": edge.sewable}
                      for index, edge in enumerate(landed.edges)],
            "outline": outline,
            "valid": not intersected,
            "crossing": None if crossing is None
            else [float(crossing[0]), float(crossing[1])],
        })
    return address.jsonify({"component": component_id, "params": spec.params,
                            "patterns": patterns, "schema": schema,
                            "seams": [asdict(s) for s in spec.seams]})


def preview_update(component_id, *, project=None, migrate=None):
    from ..project_generation import prepare
    tree = lib.target(project)
    return prepare(tree, lib.qualify(tree, component_id), migrate=migrate)[2]


def reload(component_id=None, *, project=None, token=None, migrate=None):
    """Publish a reviewed project revision, or refresh installed components with no arguments."""
    if component_id is not None:
        from ..project_generation import prepare, publish, ready
        ready()
        tree = lib.target(project)
        plan = prepare(tree, lib.qualify(tree, component_id), migrate=migrate)
        if token != plan[2]["token"]:
            raise QyapiError("Missing or stale preview. Run preview_update again")
        result = publish(tree, *plan)
        address.write_done(f"reload {component_id}")
        return result
    from .. import preferences

    errors = registry.reload_all(preferences.component_paths())
    return address.jsonify({"loaded": len(registry.infos()), "errors": errors})


# --- internals -------------------------------------------------------------

def _ensure_registered():
    if not registry.infos():
        registry.load_builtin()


def _entry(info):
    return {
        "id": info.component_id,
        "label": info.label,
        "category": info.category,
        "source": info.source,
        "description": info.description,
        "version": info.version,
        "params": info.params,
    }


def _info_or_refuse(component_id):
    try:
        return registry.info(component_id)
    except Exception as error:
        ids = ", ".join(info.component_id for info in registry.infos())
        raise QyapiError(f"no component named {component_id!r}",
                         (f"components: {ids}",)) from error


def _known_params(info, params):
    values = dict(params or {})
    unknown = sorted(set(values) - set(info.params))
    if unknown:
        raise QyapiError(f"component {info.component_id!r} has no parameter "
                         f"{', '.join(unknown)}",
                         (f"parameters: {', '.join(info.params)}",))
    return values
