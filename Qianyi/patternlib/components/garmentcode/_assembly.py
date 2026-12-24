"""Sewing definitions for the CCW pieces produced by the GC adapters."""
from dataclasses import replace

from ...spec import Seam, Span


def label(panel, index, name):
    panel.edges[index] = replace(panel.edges[index], name=name)


def skirt_sides(panel):
    # The hem cut leaves two free ends. Sew only the segments above it.
    label(panel, 2 if len(panel.edges) == 6 else 1, "right")
    label(panel, -2 if len(panel.edges) == 6 else -1, "left")
    return panel


def darts(panels):
    result = []
    for panel in panels:  # Each explicit pair joins at its existing apex.
        for i, edge in enumerate(panel.edges):
            if edge.name.startswith("dart") and edge.name.endswith("_0"):
                other = panel.edges[i+1]
                if other.name != edge.name[:-1]+"1":
                    raise ValueError(f"Unpaired dart on {panel.name}")
                result.append((panel.name, edge.name, panel.name, other.name, True))
    return result


def body_labels(panels, front_neck=0, back_neck=0, front_arm=0, back_arm=0):
    for i, (panel, neck, arm) in enumerate(zip(panels, (front_neck, back_neck),
                                             (front_arm, back_arm))):
        # The reversed torso starts with the centre, neck, shoulder and armhole.
        label(panel, 0, "centre")
        for j in range(neck):
            label(panel, 1+j, f"neck{j}")
        label(panel, 1+neck, "shoulder")
        for j in range(arm):
            label(panel, 2+neck+j, f"arm{j}")
        start = 2+neck+arm
        label(panel, start, "side")
        if panel.name.startswith("bodice"):
            if i == 1:
                label(panel, start+1, "side_lower")
            elif panel.edges[start+1].name.startswith("dart"):
                label(panel, start+3, "side_lower")


def run(panel, prefix):
    return [Span(e.name) for e in panel.edges if e.name.startswith(prefix)]


def body_seams(params, panels):
    front, back = panels[:2]
    return [Seam("shoulder", front.name, [Span("shoulder")], back.name, [Span("shoulder")]),
            Seam("side", front.name, run(front, "side"), back.name, run(back, "side")),
            *darts(panels)]


def edge(panel, i, reverse=False):
    key = panel.edges[i].name
    return Span(key, 1., 0.) if reverse else Span(key)


def is_band(panel):
    from ...curves import Line
    return all(isinstance(e.curve, Line) for e in panel.edges)


def lapel_seams(params, panels):
    front, back = panels[-2:]
    # At the shoulder the lapel starts at its neckline and extends outward.
    # A standing back band uses its bottom edge, a curved one its inner arc.
    join = 1 if is_band(back) else 0
    return [Seam("collar_join", front.name, [edge(front, 2)], back.name, [edge(back, join)])]


def shirt_seams(params, panels):
    result = body_seams(params, panels)
    slots = {p.name: p for p in panels}
    if "sleeve_front" in slots:
        front, back = slots["sleeve_front"], slots["sleeve_back"]
        for torso, sleeve in zip(panels[:2], (front, back)):  # Shoulder to armpit on both sides.
            result.append(Seam(sleeve.name, torso.name, run(torso, "arm"),
                               sleeve.name, [edge(sleeve, 2, True)]))
        result.extend([
            Seam("underarm", front.name, [edge(front, 1)], back.name, [edge(back, 1)]),
            Seam("overarm", front.name, [edge(front, i) for i in range(3, len(front.edges))],
                 back.name, [edge(back, i) for i in range(3, len(back.edges))])])
    if "hood" in slots:
        hood = slots["hood"]
        for i, torso in enumerate(panels[:2]):  # Both necklines run from centre to shoulder.
            result.append(Seam(f"neck{i}", torso.name, run(torso, "neck"),
                               hood.name, [edge(hood, 1-i, i == 0)]))
    if "collar_front" in slots:
        front, back = slots["collar_front"], slots["collar_back"]
        if params["collar_style"].strip() == "Turtle":
            result.append(Seam("collar_join", front.name, [edge(front, 1)], back.name, [edge(back, 1)]))
            bases = [edge(front, 0), edge(back, 0)]
        else:
            result.extend(lapel_seams(params, panels))
            bases = [edge(front, 1), edge(back, 0 if is_band(back) else -1)]
        for torso, collar, base in zip(panels[:2], (front, back), bases):
            result.append(Seam(collar.name, torso.name, run(torso, "neck"), collar.name, [base]))
    return result
