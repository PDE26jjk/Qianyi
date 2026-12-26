# Solver presets

This panel is in the development version after Alpha 3. In the 3D Viewport
press **N**, open **Qianyi → Solver** and stop simulation before switching.
If an API run has pending results, synchronize or discard them first.

## Keep a setup

1. Select **Save Preset**, enter a name such as `Jacket`, and accept. The
   list belongs to the current Blender scene. Save the blend file to keep it.
   Overwriting a name requires **Replace existing preset**.
2. Open **Preset** to select a built-in or a scene entry. Editing the
   selected solver configuration changes its label to **Custom**. The saved
   entry stays intact. Select a named entry to bring it back.
3. **Restore Previous** swaps the current and previous settings. The slot
   survives saving and reopening. A second click switches back. Another
   switch, reset or import can replace that slot. Use a named preset to
   keep a setup through several switches.
4. The trash icon removes the selected scene entry after confirmation.
   Current solver values stay in the scene.

## Built-ins

| Choice | Scope |
| --- | --- |
| Default / Load Defaults | Reset managed controls, select PDNewton, enable Apply on start and turn off wind. |
| Fast Fitting | Apply the original `fitting_v1` overlay. It selects PDNewton with a 4.5 ms limit, two outer iterations and PCG budgets 20/6. |
| Accurate | Apply the fitting overlay with a 1 ms limit, seven outer iterations and PCG budgets 20/13. Measure quality and cost in your own scene. |
| Polar | Start from managed defaults and load the Alpha 3 Polar solver values, including strict protection, damping and spring grabbing. |

Fast Fitting and Accurate keep unrelated controls, including wind and contact
mode. Default and Polar preserve unknown developer entries. The presets
exclude fabric, pressure, brush settings, animation controls, geometry and
caches. They do not change the scene merely by being available. No preset
is automatically applied to older files.

**Apply to Engine** sends settings to the backend. **Apply on start**
controls automatic submission at simulation start. Changes retire prepared
simulation data. Prepare again before stepping from a script. A panel preset
does not replace or rename the existing `qyapi.sim.presets()` API overlays.

## Transfer between projects

Use **Export JSON** on the source scene, then **Import JSON** on the
destination. This transfers one current configuration, including solver,
application policy, wind and custom entries. Save it under a local name
after import. The versioned file requires a compatible parameter schema.
A linked Blender wind object must exist under the same name in the other
scene. Verify the selected object after import.

Existing flat files such as `{"step_h": 0.001, "pd_iters": 7}` still
change only listed parameters. Unknown numeric keys become developer
entries. A rejected import keeps the current and previous settings intact.

For a regression check run Blender in background mode with factory startup,
the engine available and `--python-exit-code 1 -P tools/probe_solver_presets.py`.
