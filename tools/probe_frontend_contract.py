"""Check that a minimal non-Blender sink can consume a render plan."""

from __future__ import annotations

import json

import numpy as np

from Qianyi.render_core import (
    DocumentSnapshot,
    PatternSnapshot,
    SelectionState,
    build_plan,
    plan_from_json,
    plan_to_json,
)


def main():
    pattern = PatternSnapshot(
        uuid=1,
        transform=((1, 0, 2), (0, 1, 3)),
        line_points=((0, 0), (4, 0), (4, 4), (0, 4)),
        line_offsets=(0, 4),
        line_uuids=(11,),
        line_closed=(True,),
        line_internal=(False,),
        vertex_points=((0, 0), (4, 0)),
        vertex_uuids=(21, 22),
        fill_positions=((0, 0), (4, 0), (4, 4), (0, 4)),
        fill_indices=((0, 1, 2), (0, 2, 3)),
    )
    plan = build_plan(DocumentSnapshot(
        document_id="contract",
        revision=1,
        patterns=(pattern,),
        edit_mode="EDGE",
        selection=SelectionState(edge_uuids=(11,), handle_edge_uuids=(11,)),
    ))
    payload = plan_to_json(plan)
    decoded = json.loads(payload)
    restored = plan_from_json(payload)
    assert "bpy" not in payload and "gpu" not in payload
    assert decoded["document_id"] == "contract"
    assert restored.pick.entries == plan.pick.entries
    assert all(isinstance(layer.positions, np.ndarray)
               for layer in restored.layers + restored.pick.layers)
    print(json.dumps({
        "layers": len(restored.layers),
        "pick_layers": len(restored.pick.layers),
        "pick_entries": len(restored.pick.entries),
        "neutral": True,
    }))


if __name__ == "__main__":
    main()
