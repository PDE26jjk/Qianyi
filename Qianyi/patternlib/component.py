"""Building components: schema defaults, generation, and the stability check."""

from __future__ import annotations

from . import registry
from .spec import Seam, Span, ComponentSpec, PatternSpec, SeamSpec, finalize_pattern


def build_component(component_id: str, params: dict | None = None) -> ComponentSpec:
    """Generate one component and finalise its patterns.

    Parameters missing from ``params`` fall back to the component's schema
    defaults, so a generator can grow a parameter without invalidating the
    generators that already exist.
    """
    module = registry.get(component_id)
    merged = registry.default_params(component_id)
    if params:
        merged.update(params)
    merged = clamp_to_schema(component_id, merged)
    raw_patterns = module.build(dict(merged))
    patterns: list[PatternSpec] = [finalize_pattern(pattern) for pattern in raw_patterns]
    if not patterns:
        raise ValueError(f"component '{component_id}' produced no patterns")
    return ComponentSpec(component_id=component_id, params=dict(merged), patterns=patterns,
                         seams=_component_seams(module, dict(merged), patterns))


def _component_seams(module, params: dict, patterns: list[PatternSpec]) -> list[SeamSpec | Seam]:
    """The component's declared internal seams, if it has any."""
    factory = getattr(module, "seams", None)
    if factory is None:
        return []
    result = []
    # Deliberate loop: one SeamSpec per declared Python tuple.
    for entry in factory(params, patterns):
        result.append(entry if isinstance(entry, (SeamSpec, Seam)) else SeamSpec(*entry))
    return result


def clamp_to_schema(component_id: str, values: dict) -> dict:
    """Force numeric parameters into the range their schema declares.

    Blender can only give an RNA property a range at registration time, and a
    generator builds its parameter list at runtime, so the range is enforced
    here instead - for every caller, inside Blender or outside it. A value
    outside the range is pulled back to the nearest bound, which is what the
    slider would have allowed in the first place.
    """
    module = registry.get(component_id)
    return clamp_values(getattr(module, "SCHEMA", {}).get("params", {}), values)


def clamp_values(specs, values):
    clamped = dict(values)
    for key, spec in specs.items():
        if key not in clamped:
            continue
        value = clamped[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        low, high = spec.get("min"), spec.get("max")
        if low is not None:
            value = max(value, low)
        if high is not None:
            value = min(value, high)
        clamped[key] = value
    return clamped


def pattern_by_name(spec: ComponentSpec, name: str) -> PatternSpec | None:
    for pattern in spec.patterns:
        if pattern.name == name:
            return pattern
    return None


def build_project(key, module, values):
    """Build a pure project component and normalize legacy pairs to directed runs."""
    import numpy as np
    schema = module.SCHEMA["params"]
    if unknown := set(values) - schema.keys():
        raise ValueError(f"{key}: unknown parameters {sorted(unknown)}")
    params = {name: entry["default"] for name, entry in schema.items()}
    params.update(values)
    types = {"int": (int,), "float": (float, int), "bool": (bool,), "text": (str,)}
    for name, value in params.items():  # Schema properties have distinct types.
        if type(value) not in types[schema[name].get("type", "float")]:
            raise ValueError(f"{key}: incompatible value for {name}")
        if type(value) in (float, int) and not np.isfinite(value):
            raise ValueError(f"{key}: non-finite value for {name}")
    params = clamp_values(schema, params)
    panels = [finalize_pattern(p) for p in module.build(dict(params))]
    slots = {p.name: {e.name for e in p.edges if e.sewable} for p in panels}
    if not panels or len(slots) != len(panels):
        raise ValueError(f"{key}: missing or duplicate output")
    seams = {}
    for i, seam in enumerate(getattr(module, "seams", lambda *_: [])(params, panels)):  # One seam object.
        if not isinstance(seam, Seam):
            old = seam if isinstance(seam, SeamSpec) else SeamSpec(*seam)
            other = Span(old.edge_b, 1., 0.) if old.reverse else Span(old.edge_b)
            key_pair = (old.pattern_a, old.edge_a, old.pattern_b, old.edge_b)
            seam = Seam(repr(key_pair), old.pattern_a, [Span(old.edge_a)], old.pattern_b, [other])
        if not seam.key or seam.key in seams:
            raise ValueError(f"{key}: duplicate or empty seam key {seam.key}")
        for slot, spans in ((seam.pattern_a, seam.a), (seam.pattern_b, seam.b)):  # Named sides.
            if not spans or slot not in slots:
                raise ValueError(f"{key}: invalid seam {seam.key} on {slot}")
            for span in spans:  # Each span has its own semantic reference.
                if (span.edge not in slots[slot] or not 0 <= span.start <= 1
                        or not 0 <= span.end <= 1 or abs(span.start-span.end) < 1e-7):
                    raise ValueError(f"{key}: invalid span {slot}.{span.edge} on {seam.key}")
        seams[seam.key] = seam
    return ComponentSpec(key, params, panels, list(seams.values()))
