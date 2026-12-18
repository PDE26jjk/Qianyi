"""Frontend-neutral exact ID color encoding."""

from __future__ import annotations

import numpy as np


def encode_pick_ids(pick_ids) -> np.ndarray:
    """Encode signed logical IDs into RGBA8-compatible float colors."""
    ids = np.asarray(pick_ids, dtype=np.int64).astype(np.uint32, copy=False)
    colors = np.empty((ids.shape[0], 4), dtype=np.float32)
    colors[:, 0] = ((ids >> 24) & 0xFF) / 255.0
    colors[:, 1] = ((ids >> 16) & 0xFF) / 255.0
    colors[:, 2] = ((ids >> 8) & 0xFF) / 255.0
    colors[:, 3] = (ids & 0xFF) / 255.0
    return colors


def decode_pick_colors(colors) -> np.ndarray:
    """Decode normalized RGBA colors back into signed 32-bit IDs."""
    values = np.asarray(colors, dtype=np.float32)
    channels = np.clip(np.rint(values * 255.0), 0, 255).astype(np.uint32)
    packed = ((channels[:, 0] << 24) | (channels[:, 1] << 16)
              | (channels[:, 2] << 8) | channels[:, 3])
    return packed.view(np.int32)
