"""Owned numeric snapshots. No Blender objects or device pointers escape here."""
from . import geometry, mesh, sewing, constraints, mapping, simulation, diagnostics

MODULES = (geometry, mesh, sewing, constraints, mapping, simulation, diagnostics)
