"""Compile the 32-unit drawings in toolbar.svg into Blender workspace icons.

Run from the checkout with Blender 5.2:
    blender -b --factory-startup --python-exit-code 1 --python tools/build_toolbar_icons.py

The top-level groups position the drawings on a contact sheet. Inside each
group use local coordinates, paths (M L H V C Z), circles and round strokes.
The installed add-on needs only the generated .dat files.
"""

from math import cos, sin, tau
from pathlib import Path
from xml.etree import ElementTree

from io_curve_svg.import_svg import SVGPathParser
from mathutils import Vector, geometry


SOURCE = Path(__file__).with_name("toolbar.svg")
OUTPUT = SOURCE.parents[1] / "Qianyi" / "workspacetools" / "icons"
SIZE = 32


def circle(center, radius, segments):
    return [center + Vector((cos(tau * i / segments), sin(tau * i / segments))) * radius
            for i in range(segments)]


def contours(shape):
    if shape.tag.endswith("}circle"):
        center = Vector((float(shape.get("cx")), float(shape.get("cy"))))
        yield circle(center, float(shape.get("r")), 20), True
        return
    if not shape.tag.endswith("}path"):
        raise ValueError(f"Unsupported icon shape {shape.tag}")
    path = SVGPathParser(shape.attrib["d"], False)
    path.parse()
    for spline in path.getSplines():
        knots = spline["points"]
        closed = spline["closed"]
        points = []
        for a, b in zip(knots, knots[1:] + (knots[:1] if closed else [])):
            start, end = Vector((a["x"], a["y"])), Vector((b["x"], b["y"]))
            right = Vector(a["handle_right"] or start)
            left = Vector(b["handle_left"] or end)
            if right == start and left == end:
                points.append(start)
            else:
                points.extend(geometry.interpolate_bezier(start, right, left, end, 13)[:-1])
        if not closed:
            points.append(end)
        yield points, closed


def stroke(points, closed, radius):
    # A strip with shared joins for curves, and round caps at sharp turns.
    pairs = []
    for a, b in zip(points, points[1:] + (points[:1] if closed else [])):
        direction = (b - a).normalized()
        pairs.append(Vector((-direction.y, direction.x)))
    ends = []
    for i, p in enumerate(points):
        before = pairs[i - 1] if i or closed else pairs[0]
        after = pairs[i % len(pairs)] if i < len(pairs) or closed else before
        if before.dot(after) < 0.7 or (not closed and i in (0, len(points) - 1)):
            yield circle(p, radius, 12)
            ends.append((before * radius, after * radius))
        else:
            offset = (before + after) * (radius / (1 + before.dot(after)))
            ends.append((offset, offset))
    for i in range(len(pairs)):
        j = (i + 1) % len(points)
        a, b = points[i], points[j]
        u, v = ends[i][1], ends[j][0]
        yield [a - u, a + u, b + v, b - v]


def encode(group, default_width):
    coordinates = bytearray()
    colors = bytearray()

    def polygon(points, color, opacity=1.0):
        rgba = bytes.fromhex(color.removeprefix("#")) + bytes([round(255 * opacity)])
        # Blender uses an unsigned 8-bit, bottom-left coordinate system.
        xy = [(round(x * 255 / SIZE), round((SIZE - y) * 255 / SIZE)) for x, y in points]
        for i, j, k in geometry.tessellate_polygon([points]):
            a, b, c = xy[i], xy[j], xy[k]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross == 0:
                continue
            if cross < 0:
                b, c = c, b
            coordinates.extend((*a, *b, *c))
            colors.extend(rgba * 3)

    for shape in group:
        for points, closed in contours(shape):
            if shape.get("fill"):
                polygon(points, shape.get("fill"), float(shape.get("fill-opacity", 1)))
            if shape.get("stroke"):
                width = float(shape.get("stroke-width", default_width))
                for piece in stroke(points, closed, width / 2):
                    polygon(piece, shape.get("stroke"))
    if not coordinates:
        raise ValueError(f"No triangles in {group.get('id')}")
    # VCO v0 stores all triangle coordinates before all vertex colors.
    return b"VCO\x00\xff\xff\x00\x00" + coordinates + colors


def main():
    sheet = ElementTree.parse(SOURCE).getroot()
    OUTPUT.mkdir(exist_ok=True)
    for group in sheet.findall("{*}g"):
        target = OUTPUT / (group.attrib["id"] + ".dat")
        data = encode(group, sheet.attrib["stroke-width"])
        target.write_bytes(data)
        print(target.name, (len(data) - 8) // 18, "triangles")


if __name__ == "__main__":
    main()
