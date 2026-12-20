# Scene wind verification

Blender 5.2.2 with PDNewton and the separately built two-sided wind correction.
The correction changes the normal convention for aerodynamic drag and lift.
Pressure remains signed relative to the material front. No wheel or archived
garment package was updated.

## Reproduction

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/probe_wind.py
blender -b --factory-startup --python-exit-code 1 --python tools/probe_solver_settings.py
```

A 120 mm square with 10 mm spacing, pinned top row, gravity and ground off,
was advanced ten times at 1 ms from the same flat pose. With the earlier
build the free vertices moved +4.48 mm and +5.93 mm under +4 and −4 m/s
normal flow respectively. With the correction they moved +4.48 mm and
−4.48 mm. Reflected and regular placement agreed. Zero flow was neutral.
The regression reports the mean over all vertices including pins, giving
0, +4.13, −4.13 and +1.46 mm for still air, positive wind, negative wind
and 3 Pa pressure with wind disabled.

A parented and nonuniformly scaled controller with signed strength ±3 and
scale 2 produced (0, 0, 6), (6, 0, 0) and (−6, 0, 0) m/s. The object link
survived rename, save and reload. Free and timeline sampling, invalid source
shutdown, repeated samples, capture metadata, file changes and stale bindings
were checked. Blender logged a dependency graph warning about an animation
to rigid-body relation for the keyframed field. Values at the evaluated
frames were verified. An independent interactive session exercised all
three layouts, one undo and one redo.

## Scripted input and prior work

A pinned swatch used the first 120 intervals of the gown's gust sequence
at 14 updates of 1 ms per interval. Two direct-engine runs took 2.54 and
2.49 s. Two public API runs took 2.57 and 2.50 s. Compared to the first
direct run, the largest point difference was 0.016 mm. The binding ID did
not change. This timing includes sampling and does not certify viewport speed.

The saved garment checks used the pre-fix development binary, the corrected
binary and a second run of the corrected binary. They compare the effect of
the patch on the same current workflow. Historical binaries, solver changes,
initial velocities and contact histories prevent exact reconstruction of
the old film.

- Tideglass started from its saved drape with all 34,977 positions identical
  between runs. The first 120 intervals used the archived wind changes and
  14 updates of 3 ms per interval. At 2.73 s, median differences between
  the earlier and corrected builds were 89.49 mm on the front skirt, 5.46 mm
  on the right wing sleeve and 4.47 mm on the front waistband. The two
  corrected runs differed by 1.15, 0.06 and 0.03 mm on the same pieces.
  At 5.04 s the whole garment median was 53.51 mm versus 1.22 mm between
  repeats. Neither run had detected self-intersections at the final sample.
- Rainbell restarted from recorded sample 98 while the umbrella was open,
  without restoring motion history. After 21 intervals of 16 updates at
  1/384 s, the median difference was 0.03 mm, P95 10.70 mm and maximum
  32.05 mm. Repeat P95 was 0.019 mm. The comparison excludes opening and
  closing. Neither endpoint check found self-intersections.

Existing solver, garment, rest-shape, cuff, capture and API checks passed.
The backend quick suite passed all 16 selected tests. The earlier and corrected
builds are identified in the local build log and backup.
