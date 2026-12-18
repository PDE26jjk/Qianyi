"""Named project pose snapshots. Solver history is intentionally excluded."""
from __future__ import annotations

import base64
import json
import numpy as np
from . import _address as address, sim
from .data import mesh
from .errors import QyapiError

_STORE = "qy_named_poses_v1"


def names(project=None):
    """List saved pose names on this project."""
    tree = address.project_or_refuse(project)
    return sorted(tree.get(_STORE, {}).keys())


def save(name, patterns=None, *, overwrite=False, project=None):
    """Save selected LOCAL vertices and world matrices with owner and sampling signature."""
    sim._require_synced()
    tree = address.project_or_refuse(project)
    if not isinstance(name, str) or not name or len(name.encode()) > 60:
        raise QyapiError("Use a pose name between 1 and 60 UTF-8 bytes")
    if name in names(tree.name) and not overwrite:
        raise QyapiError("Pose already exists", code="NAME_CONFLICT", entity=name)
    snapshots = mesh.read_many(patterns, ["vertices","matrix_world"], project=tree.name)
    if not snapshots or len({s["owner"]["id"] for s in snapshots}) != len(snapshots):
        raise QyapiError("Choose a nonempty set of unique panels")
    records = []
    for s in snapshots:  # Each pose member has a separate ordered vertex buffer.
        records.append(dict(owner=s["owner"], mesh_signature=s["mesh_signature"],
                            matrix_world=s["matrix_world"].tolist(),
                            vertices=base64.b64encode(s["vertices"].astype("<f4",copy=False)).decode("ascii")))
    if _STORE not in tree:
        tree[_STORE] = {}
    tree[_STORE][name] = json.dumps(records, allow_nan=False)
    address.write_done("save pose")
    return {"pose":name,"patterns":len(records),"solver_history":False}


def restore(name, project=None):
    """Restore a pose atomically. Prepare a new run to continue fitting."""
    tree = address.project_or_refuse(project)
    if name not in tree.get(_STORE, {}):
        raise QyapiError("Unknown pose", entity=name)
    try:
        records = json.loads(tree[_STORE][name])
        for row in records:  # Decode independent arrays before writing any member.
            raw = base64.b64decode(row["vertices"],validate=True)
            row["vertices"] = np.frombuffer(raw, dtype="<f4").reshape(-1,3)
    except (ValueError,KeyError,TypeError) as exc:
        raise QyapiError("Invalid pose data",entity=name) from exc
    return dict(mesh.write_many(records,tree.name), pose=name, solver_history=False, requires_prepare=True)


def remove(name, project=None):
    """Remove a saved pose without changing current vertices."""
    tree = address.project_or_refuse(project)
    if name not in tree.get(_STORE, {}):
        raise QyapiError("Unknown pose",entity=name)
    del tree[_STORE][name]
    address.write_done("remove pose")
    return {"removed":name}
