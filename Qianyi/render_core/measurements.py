"""View-independent measurements and screen-space placement for 2D annotations."""

import math

import numpy as np


def polyline(points):
    """Length, arc midpoint and unit normal of an open polyline, ignoring duplicate samples."""
    xy = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if len(xy) < 2:
        return None
    delta = np.diff(xy, axis=0)
    lengths = np.hypot(delta[:, 0], delta[:, 1])
    distances = lengths.cumsum()
    total = float(distances[-1])
    if not math.isfinite(total) or total <= 1e-9:
        return None
    i = int(np.searchsorted(distances, total * .5))
    tangent = delta[i] / lengths[i]
    mid = xy[i + 1] - tangent * (distances[i] - total * .5)
    return total, tuple(mid), (-tangent[1], tangent[0])


def seam_text(a, b, digits):
    """Keep directed distances separate from unsigned side lengths."""
    a, b = abs(a), abs(b)
    delta = round(b - a, digits) or 0.
    ratio = f"   B/A {b / a:.3f}" if a > 1e-9 else ""
    return f"A {a:.{digits}f}   B {b:.{digits}f}   Δ {delta:+.{digits}f} mm{ratio}"


def place(center, normal, size, bounds, occupied):
    """Prefer a normal offset. Try the other side before moving farther away."""
    w, h = size
    width, height = bounds
    x, y = center
    if (w + 8 > width or h + 8 > height or not (0 <= x < width and 0 <= y < height)):
        return None
    nx, ny = normal
    distance = 6 + .5 * (abs(nx) * w + abs(ny) * h)
    for direction in (1, -1, 2, -2, 3, -3):
        d = math.copysign(distance + (abs(direction) - 1) * (h + 4), direction)
        left = round(min(width - 4 - w, max(4, x + nx * d - w / 2)))
        bottom = round(min(height - 4 - h, max(4, y + ny * d - h / 2)))
        right, top = left + w, bottom + h
        if any(left < r + 3 and right > l - 3 and bottom < t + 3 and top > b - 3
               for l, b, r, t in occupied):
            continue
        rect = (left, bottom, right, top)
        occupied.append(rect)
        return rect
