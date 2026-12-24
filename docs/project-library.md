# Project GC Library

A project component is Python with a data-only manifest. A Blender file can reference multiple folders. Every Qianyi node tree stores the IDs it uses. Two garments from the same source can have different values.

## When to use this guide

For "make a pattern", first decide whether to [create or edit an ordinary panel](agent-api.md#choose-how-to-make-a-pattern).
Use this guide when the user wants reusable logic, adjustable controls or an
update to a component. For an existing linked piece, try its own parameters first.
Changing the component source affects every linked generator in that project.
A one-off request such as "make a skirt with 24 pleats" does not by itself
authorize creating a library, detaching geometry or replacing an existing skirt.

## Before authoring

1. Inspect `qyapi.components.libraries()`. Choose an explicit project when several are present. Prefer an existing suitable library.
2. Before creating a library, tell the user the absolute destination and its purpose. Ask if the target is ambiguous. For example, "I will create <resolved folder> for editable skirt components." Never initialize a folder as a side effect of listing, binding or scaffolding.
3. Bind the chosen library. Trust only code you have reviewed, including its helpers. Python has normal process privileges. A binding or saved document cannot grant execution permission. Local approval lasts for the current session. Revoke it with `trust(root, enable=False)`.
4. Create the 2D panels and seams first. Offer initial 3D placement separately. Ask the user before starting any simulation. Building, editing, updating and arranging never start a run.

## Example from an empty saved file

Enable Qianyi. Run these blocks in Blender's Python console. Use a new folder. The example deliberately leaves simulation stopped.

```python
import bpy, sys
api = next(m.qyapi for k,m in tuple(sys.modules.items())
           if k.split(".")[-1] == "Qianyi" and hasattr(m,"qyapi"))
c, g = api.components, api.generators
project = api.projects.create("Wardrobe")["name"]
print(c.libraries(project))
assert bpy.data.filepath
root = bpy.path.abspath("//Qianyi/components/")
print(root)
```

After notifying the user of that destination and purpose, create the folder explicitly. An unsaved document needs an absolute path. A non-empty folder cannot be initialized. To use an existing library skip creation and bind its root.

```python
c.create_library(root, "Garments", project=project)
lib = c.bind(root, project=project)
entry = c.scaffold(lib["id"], "skirt", template="knife_pleats",
                   label="Knife skirt", project=project)
print(entry["file"], entry["index"])
```

Review the generated file before trusting this folder. For a minimal component use the default rectangle template with a different ID.

```python
c.trust(root)
key = entry["component"]
print(c.info(key, project=project))
draft = c.build(key, {"count":16}, project=project)
print(draft["schema"], draft["seams"][0])
one = g.create(key, {"count":16}, "Short", project=project)
two = g.create(key, {"count":24}, "Long", project=project)
g.set_params("Short", {"height":520., "count":32}, project=project)
```

Each skirt has two panels. The default flat width is waist + 2 × count × depth. The 5 mm example requires depth at least 10 mm and a finished pitch at least depth + 10 mm. Its three seams join the exposed intervals to the band and close the two sides. All units are mm except signed folds in radians. The optional guide puts the waistband at 850 mm around the world origin. It overwrites the selected garment's 3D pose, leaves its supports unchanged, and does not fit an avatar. Arrange garments separately to avoid coincident poses.

```python
# Optional, only if initial placement was requested.
api.data.mesh.rebuild(project=project)
g.arrange("Short", project=project)
```

## Publish a source change

Edit the declared file in an ordinary text editor. For example add a parameter to SCHEMA or change both crease targets. Inspect the plan before applying it.

```python
plan = c.preview_update(key, project=project)
print(plan["instances"])
report = c.reload(key, token=plan["token"], project=project)
print(report)
```

Opening the 2D editor can initialize unused straight-line handles. This does not count as a manual edit. The first successful update of an older instance upgrades its geometry check in place. Actual changes to folds, outlines or owned seams still block replacement.

An edited file does not change an existing instance until publication. The preview checks the pure descriptions and attachment references. Real sampling and mesh errors can still arise during application. A stale plan requires a fresh preview. A renamed field can use `migrate={"old":"new"}` in both calls. Use an explicit mapping to None to drop an obsolete field and use defaults. Resolve range conflicts before applying. Keep output slot names stable. Removed slots with external attachments or shared copies block publication. Detach to retain manual changes. An active writer or outstanding simulation results must be stopped or synchronized first. Changes retire the old simulation payload. Pending meshes respect Auto Rebuild Mesh.

The GC Library sidebar has source filters and search. Bind Library opens a directory picker. Refresh reads metadata. The image action generates thumbnails for trusted components. Update all linked shows the affected count. Parameters edits only the selected instance. Initial 3D layout and Simulate scene are separate actions with confirmation. The latter acts on the whole scene. Neither adds supports automatically.

## Contract and recovery

* Each root contains `qianyi.json` with `id`, `name` and a `components` array. Each entry has an identifier, e.g. `{"id":"skirt","label":"Knife skirt","file":"skirt.py","helpers":["maths.py"]}`. Use simple local filenames. Helpers execute in order before the entry. Use module-level relative imports such as `from .maths import pitch`. A change to any declared file changes the revision.
* The host supplies `qy` from `patternlib.spec`. Define `SCHEMA["params"]` with type (float, int, bool, text), default, optional numeric min/max, unit and label. Pure `build(params)` returns named counterclockwise `qy.PatternSpec` loops with labeled `qy.EdgeSpec` boundaries. Optional `folds` contain `qy.Fold(key, points, angle)`. Use positive or negative radians in the material frame. `spacing` sets the initial and maximum supported mesh spacing.
* Optional `seams(params, patterns)` returns `qy.Seam(key, slot_a, spans_a, slot_b, spans_b)`. Each `qy.Span(edge, start, end)` covers one boundary edge in normalized arc length. A decreasing pair reverses direction. Disjoint spans skip intervening fabric. Keep semantic keys stable. Optional `placement(params, panels, stitches)` returns world XYZ arrays in mm keyed by slot from material XY and local vertex pairs.
* A qualified key is `library_id:component_id`. Use `global:square` for a conflicting installed ID. Global reload with no arguments keeps its original behavior. Move the whole folder with the blend. Save As preserves the resolved location. To reconnect a moved folder call `c.bind(new_path, project=project, relink=lib["id"])`. Missing sources leave saved geometry available for `g.detach(name, project=project)`. Saved Python stays inert. If the last revision is unavailable in a new session, review the current disk source before reloading.
* Use `tools/probe_project_library.py` with a blank background Blender, and `tools/probe_library_undo.py` in a disposable factory-startup UI session. Both use temporary libraries. Neither runs physics. For the original separate physical experiment see [knife pleats](knife-pleat-probe.md).


## Installed GC components

The built-in shirt components create the right half only. The center edges remain available for the other half. Sleeve caps pair shoulder to shoulder and armpit to armpit, including the upper and lower sleeve seams. The optional collar styles are NoPanelsCollar, Turtle, SimpleLapel and Hood. The fitted bodice includes side and waist darts. The pants preset is also a right half. Its crotch edges are reserved for the other half. The dedicated hood, simple lapel, godet, skirt-panel and sleeve components are individual pieces.

New managed generators own their declared seams. Changing the number of skirt panels or adding/removing sleeves reconciles the corresponding panels and sewing records. Previously saved, unmanaged generators retain the legacy behavior so a file open does not add stitches or replace the user's seams. Create a fresh instance to use the new defaults.

Run `tools/probe_builtin_seams.py` in a blank background Blender to check every installed component, variants with different panel counts, hem and side openings, the two sides of a dart, asymmetric radial edges, expanded neckline curves and directional sleeve attachments. These checks read the actual mesh and pairs without running the solver.
