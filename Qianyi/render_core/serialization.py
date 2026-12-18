"""JSON-compatible transport helpers for render plans."""

from __future__ import annotations

import json

from .protocol import (
    BlendMode,
    LayerKind,
    PickEntry,
    PickPlan,
    Primitive,
    RenderLayer,
    RenderPlan,
)


def _layer_to_dict(layer: RenderLayer):
    return {
        "name": layer.name,
        "kind": layer.kind.value,
        "primitive": layer.primitive.value,
        "positions": layer.positions.tolist(),
        "indices": None if layer.indices is None else layer.indices.tolist(),
        "colors": None if layer.colors is None else layer.colors.tolist(),
        "pick_ids": None if layer.pick_ids is None else layer.pick_ids.tolist(),
        "line_width": layer.line_width,
        "point_size": layer.point_size,
        "blend": layer.blend.value,
        "order": layer.order,
    }


def _layer_from_dict(data):
    return RenderLayer(
        name=str(data["name"]),
        kind=LayerKind(data["kind"]),
        primitive=Primitive(data["primitive"]),
        positions=data["positions"],
        indices=data.get("indices"),
        colors=data.get("colors"),
        pick_ids=data.get("pick_ids"),
        line_width=float(data.get("line_width", 1.0)),
        point_size=float(data.get("point_size", 1.0)),
        blend=BlendMode(data.get("blend", BlendMode.ALPHA.value)),
        order=int(data.get("order", 0)),
    )


def _entry_to_dict(entry):
    if entry is None:
        return None
    return {
        "document_id": entry.document_id,
        "pattern_uuid": entry.pattern_uuid,
        "kind": entry.kind,
        "element_uuid": entry.element_uuid,
    }


def _entry_from_dict(data):
    if data is None:
        return None
    return PickEntry(
        document_id=str(data["document_id"]),
        pattern_uuid=int(data["pattern_uuid"]),
        kind=str(data["kind"]),
        element_uuid=int(data["element_uuid"]),
    )


def plan_to_dict(plan: RenderPlan) -> dict:
    """Convert a plan to values accepted by JSON and typed-array bridges."""
    return {
        "document_id": plan.document_id,
        "revision": plan.revision,
        "edit_mode": plan.edit_mode,
        "edit_sub_mode": plan.edit_sub_mode,
        "layers": [_layer_to_dict(layer) for layer in plan.layers],
        "pick": {
            "layers": [_layer_to_dict(layer) for layer in plan.pick.layers],
            "entries": [_entry_to_dict(entry) for entry in plan.pick.entries],
        },
    }


def plan_from_dict(data: dict) -> RenderPlan:
    """Reconstruct a plan received from a JSON or typed-array bridge."""
    pick = data["pick"]
    return RenderPlan(
        document_id=str(data["document_id"]),
        revision=int(data["revision"]),
        edit_mode=str(data["edit_mode"]),
        edit_sub_mode=str(data["edit_sub_mode"]),
        layers=tuple(_layer_from_dict(layer) for layer in data["layers"]),
        pick=PickPlan(
            layers=tuple(_layer_from_dict(layer) for layer in pick["layers"]),
            entries=tuple(_entry_from_dict(entry) for entry in pick["entries"]),
        ),
    )


def plan_to_json(plan: RenderPlan) -> str:
    """Serialize a plan without any Blender or NumPy-specific values."""
    return json.dumps(plan_to_dict(plan), ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def plan_from_json(payload: str) -> RenderPlan:
    """Deserialize a plan produced by :func:`plan_to_json`."""
    return plan_from_dict(json.loads(payload))
