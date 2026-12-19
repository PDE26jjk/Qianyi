## Why

Animated garments currently depend on scripts sending air velocities directly to PDNewton. A public wind control would let an agent reproduce those effects and let an artist direct the same airflow with a Blender Wind object.

## What Changes

- Add an opt-in scene wind source for PDNewton with Off, Manual and Blender Wind modes.
- Expose the existing velocity, gust, turbulence, density, drag and lift controls through the managed frontend schema. Report the effective world-space velocity and its source.
- Sample one explicitly chosen Blender Wind object's evaluated orientation and signed strength using an explicit velocity scale. Document the spatial limits of a single global wind vector.
- Support animation, live preview, synchronous scripts, clean shutdown and scene capture without per-vertex Python force loops.

## Capabilities

### New Capabilities

- `scene-wind-control` defines scene wind authoring, evaluated object sampling, dynamic updates, configuration handoff and limits.

### Modified Capabilities

None. Wind adds an optional input to the managed settings surface.

## Impact

Affects scene properties, solver settings, 3D controls, qyapi, animation and live updates, and capture. Protected simulation edits require separate authorization. Uses the existing PDNewton wind model. No Blender cloth dependency, new backend interface or automatic adoption of unrelated force fields.
