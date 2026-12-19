## Context

The existing PDNewton engine evaluates a world-space velocity field, adds gust and curl noise and computes per-face aerodynamic loads from velocity relative to the cloth. A prior garment animation changed the global vector at selected frame boundaries. The frontend already has a curated solver schema and separate scene, stepped and live states.

## Goals / Non-Goals

Expose the existing global airflow model and make a Blender Wind object a convenient controller. Exclude full Blender effector evaluation, local fans, occlusion, multiple sources, spatial falloff and per-fabric overrides from the first version. Keep pressure independent and avoid an application-wide force-field scan.

## Decisions

### Deliver manual wind first

Use a collapsed Wind section in the 3D solver panel. Show a world vector in m/s and its magnitude. Group gust and turbulence under variation and air properties under advanced settings. In Manual mode an agent can reproduce the initial reference vector (1.1, 0.15, 0.09) m/s with gust 0.37, frequency 0.77, turbulence 0.35 and spatial scale 4, then apply (2.5, 0.61, 0.09) at sample 10. Adopt explicit frontend units and preserve the engine's initial values.

| Managed engine fields | Defaults | Interpretation |
| --- | --- | --- |
| wind_x, wind_y, wind_z | 0, 0, 0 | World velocity in m/s |
| wind_gust, wind_gust_frequency | 0, 0.5 | Relative amplitude and frequency in inverse seconds |
| wind_turbulence, wind_turbulence_scale, wind_turbulence_speed | 0, 0.5, 1 | Curl amplitude, spatial frequency in inverse metres and advection multiplier |
| air_density | 1.225 | kg/m³ |
| wind_drag_coefficient, wind_lift_coefficient | 1, 0 | Global aerodynamic coefficients |

Register supported keys in the existing managed settings contract. Validate finite values, positive frequency and spatial scale, and nonnegative amplitudes, advection, density and coefficients. Use the legacy custom entries when typed fields are unset. If mode is unset and stored wind velocity or turbulence is nonzero, infer Manual. An explicit Off always wins. Submit the complete disabled field including zero turbulence, keeping authored values for re-enabling. Disclose that a previous raw script dictionary may include unsupported debug keys and must use managed names.

### Use one native controller

Store a scene object pointer filtered to Wind objects. Evaluate the object on the main thread using the current dependency graph. Normalize its transformed local +Z axis and multiply by evaluated signed field strength and a user-visible conversion scale. Reject a degenerate axis or a missing field. Default the scale to 1 m/s per strength unit as a mapping convention. Show the resulting speed and vector. Blender strength has no implied physical conversion to this solver. Rotation, parent transforms and keyframes affect the sampled direction. Translation and local falloff do not affect a uniform field. A warning identifies unsupported nonuniform field settings.

### Synchronize inputs at update boundaries

Propose `sim.wind()` for authored and last submitted samples, `sim.configure(wind=...)` for scene edits, `sim.prepare(wind=...)` for temporary overrides and `data.simulation.set_wind(run_id, ...)` for a validated update before the next step. Reject ambiguous simultaneous object and manual vector inputs. A stepped client samples on the calling thread at explicit update boundaries. Animation samples evaluated values once per timeline frame and holds them across its subdivisions. Free simulation publishes immutable numeric samples from the main thread to a latest-value slot. The simulation worker consumes the slot immediately before an engine update. Avoid accessing Blender data on the worker or modifying the native map concurrently. Coalesce unchanged settings. Clear queued data on stop, reload, undo and rebind.

Give each sample a frame or step stamp. Store authored source information separately from resolved numbers and include the latter in scene capture. Preserve the source across explicit persistence. Do not bake a single evaluated vector over a live object reference. Expose manual external control honestly when automatic submission is disabled.

## Risks / Trade-offs

- A global controller cannot match Blender's full field behavior. Keep local effects out of the first version and label the approximation.
- Updating every substep can invalidate engine parameter caches. Compare steady and animated wind cost, including repeated identical samples.
- Guard unsupported solvers and stale source references. Confirm authorization for the simulation manager and capture code before implementation.
