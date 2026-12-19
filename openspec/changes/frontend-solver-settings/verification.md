# Frontend solver settings verification

Run date 2026-12-20. Blender 5.2.2, PDNewton, CPython 3.13. The installed extension reported `dev` and had SHA-256 `f5bb645afd87dbfbdedf119b7e66c3aab992312c884c85fd1c48b167a6f59c28`. These checks used the source add-on and installed development engine. The distribution wheel was outside this change.

## Reproducible frontend checks

Run each command in a separate factory-startup process. Use a new output folder for the cuff.

```sh
blender -b --factory-startup --python-exit-code 1 --python tools/probe_solver_settings.py
blender -b --factory-startup --python-exit-code 1 --python tools/probe_agent_api.py
blender -b --factory-startup --python-exit-code 1 --python tools/probe_agent_api.py -- --blank
blender -b --factory-startup --python-exit-code 1 --python tools/probe_agent_garment.py
blender -b --factory-startup --python-exit-code 1 --python tools/agent_cuff.py -- --out build/cuff-settings
```

The settings probe passed. API checks passed 70/70 and 14/14. Garment discovery, arrays, diagnostics, mapping, identity, motion, interchange and editing passed. Capturing the generated four-panel fixture twice with `probe_capture_operator.py` produced identical results. The moving cuff closed 106 and 118 pairs in the two revisions, each in 53 updates. Both retained the same managed configuration on reopen. Neither endpoint had self or collider intersections.

Separate interactive verification used one undo and one redo after configuring gravity and the preset. Each restored the expected configuration identifier. A second process opened a generated delivery file and confirmed that preparation without overrides reproduced the saved run identifier for the **configuration**. Each binding still received its own run ID. Additional injected failures covered rollback, duplicate JSON names, live and animated startup refusal, and external control.

## Saved garment checks

Each trial explicitly loaded the selected file without saving it. The figures cover sampled states. They cannot establish continuous collision freedom or bitwise determinism.

### Fitted gown

The 14-panel, 980-pair example retained both original colliders. Three fresh starts and three starts following other configurations used the same managed identifier. At 300 updates of 4.5 ms, waistband descent ranged from 0.205 to 0.236 mm and the largest displacement on either sash ranged from 9.78 to 9.93 mm. Whole-garment absolute strain P99 was 3.20–3.22 percent and the highest panel P99 was 11.39–11.41 percent. Measured gaps and intersection counts were zero at 120 and 300 updates. Eager stepping took 7.93–8.54 ms per update. A deliberate old-budget control dropped 276.33 mm and had 91 self and 566 collider face pairs at update 300. Reopening with an empty override restored the new settings.

### Layered garment

The 64-panel, 4,874-pair example stored 7 outer iterations, 13 linear iterations and a 2.4 ms limit. The inherited first budget was 20. Starting after 90 updates, the right cuff was pulled 32 mm in 16 updates, held for 12, reversed to minus 16 mm in 16 updates and released for 60. The control used the same saved values with the new acceleration and regularization settings restored to their earlier values.

| Three trials per setting | Earlier control | Inherited settings |
| --- | ---: | ---: |
| Median eager update time, ms | 26.63 | 30.00 |
| Wall seconds per simulated second | 11.10 | 12.50 |
| Absolute strain P99 after release, percent | 5.40 | 4.74 |
| Pick center offset after release, mm | 5.5–7.1 | 2.9–3.3 |

The inherited combination cost about 13 percent more wall time. No intersections appeared at the four sampled states. The motion used engine picking and frontend stepping, excluding viewport rendering.

### First closure

Two horizontal 100 mm squares with 10 mm sampling started 20 mm apart with 11 stitch pairs. The default produced transient self-intersections in all three trials. One still had an intersection at 120 updates. The earlier budget showed none at the sampled times. At equal physical duration, a temporary 2.25 ms step and four outer iterations showed none in three trials at the seven sampled times, at roughly 2.7 times the default median wall cost. The documented override is a starting point for testing first closure. No automatic parameter switch was added.
