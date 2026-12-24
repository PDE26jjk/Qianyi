"""Thumbnails for the library panel: a pattern outline drawn into an RGBA buffer."""

from __future__ import annotations

import numpy as np

from .land import LandedPattern, landed_boundary

BACKGROUND = np.array((0.16, 0.16, 0.18, 1.0), dtype=np.float32)
OUTLINE = np.array((0.85, 0.86, 0.90, 1.0), dtype=np.float32)


def render_preview(patterns: list[LandedPattern], size: int = 96) -> np.ndarray:
    """Rasterise the boundaries of ``patterns`` into a ``(size, size, 4)`` image.

    The outline is scattered into pixels and then thickened with a 3x3
    dilation, so the whole thing is numpy work: no per-pixel Python loop.
    """
    size = int(size)
    image = np.tile(BACKGROUND, (size, size, 1))
    boundaries = [landed_boundary(pattern, per_edge=24) for pattern in patterns]
    boundaries = [points for points in boundaries if points.size > 0]
    if not boundaries:
        return image

    all_points = np.concatenate(boundaries, axis=0)
    minimum = all_points.min(axis=0)
    maximum = all_points.max(axis=0)
    extent = np.maximum(maximum - minimum, 1e-6)
    margin = size * 0.12
    scale = (size - 2.0 * margin) / extent.max()

    mask = np.zeros((size, size), dtype=bool)
    for points in boundaries:
        pixels = (points - minimum) * scale + margin
        # Flip Y so the pattern is not drawn upside down in the thumbnail.
        columns = np.clip(np.rint(pixels[:, 0]).astype(np.int64), 0, size - 1)
        rows = np.clip(np.rint(size - 1 - pixels[:, 1]).astype(np.int64), 0, size - 1)
        mask[rows, columns] = True

    mask = _dilate(mask)
    image[mask] = OUTLINE
    return image


def _dilate(mask: np.ndarray) -> np.ndarray:
    """3x3 binary dilation with shifted copies instead of a neighbourhood loop."""
    out = mask.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            out |= np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
    return out


def to_pixels(image: np.ndarray) -> np.ndarray:
    """Flatten to the (N,) float sequence a Blender image expects."""
    return np.asarray(image, dtype=np.float32).reshape(-1)


def render_component(spec, size=128):
    """Stack panels at one scale and distinguish mountain and valley folds."""
    from .land import land_pattern
    image = np.tile(BACKGROUND, (size, size, 1))
    curves = []
    y = width = 0.
    bounds = [landed_boundary(land_pattern(p), 32) for p in spec.patterns]
    gap = max(np.ptp(b, axis=0).max() for b in bounds) * .07
    for panel, outline in zip(spec.patterns, bounds):  # One placement per distinct output.
        offset = [0., y] - outline.min(axis=0)
        width = max(width, np.ptp(outline[:, 0]))
        curves.append((np.vstack((outline, outline[:1])) + offset, OUTLINE))
        for f in panel.folds:
            color = (1., .54, .16, 1.) if f.angle > 0 else (.2, .75, 1., 1.)
            curves.append((np.asarray(f.points) + offset, color))
        y += np.ptp(outline[:, 1]) + gap
    extent = np.array((width, y-gap))
    scale = .88*size/max(1e-6, extent.max())
    for line, color in curves:  # Rasterize a complete polyline with one vectorized scatter.
        pts = (line - .5*extent)*scale + .5*size
        delta = np.diff(pts, axis=0)
        steps = max(2, int(np.ceil(np.abs(delta).max())) + 1)
        xy = pts[:-1, None, :] + delta[:, None, :]*np.linspace(0, 1, steps)[None, :, None]
        x, y = np.clip(np.rint(xy.reshape(-1, 2)).astype(int).T, 0, size-1)
        image[y, x] = color
    return image
