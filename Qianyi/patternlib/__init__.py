"""Parametric pattern library.

Pure Python plus numpy: nothing in this package may import Blender, so
components can be developed, generated and tested outside the add-on.
"""

from .curves import Arc, Bezier, Curve, FrontendEdge, Line, Polyline
from .spec import ComponentSpec, EdgeSpec, PatternSpec, PatternSpecError, SeamSpec
from .noise import noise_run
from .garment import GarmentSpec, GarmentError

__all__ = [
    "GarmentSpec",
    "GarmentError",
    "Arc",
    "Bezier",
    "Curve",
    "FrontendEdge",
    "Line",
    "Polyline",
    "ComponentSpec",
    "EdgeSpec",
    "PatternSpec",
    "PatternSpecError",
    "SeamSpec",
    "noise_run",
]
