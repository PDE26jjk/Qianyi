# Qianyi garment v1

Use `patternlib.GarmentSpec.from_dict(document)` for offline validation, `to_dict()` for a copy and `save(path)` or `GarmentSpec.load(path)` for UTF-8 JSON. Only the requested document is read. Validation reports deferred engine checks. No component code is loaded from a document.

## Minimal document

```json
{
  "format": "qianyi.garment", "version": 1,
  "units": {"geometry":"mm","translation":"m","angles":"rad"},
  "fabrics": [{"id":"cotton"}],
  "sketches": [{"id":"panel","outline":{
    "id":"outline","vertices":[[0,0],[200,0],[100,180]],
    "edges":[{"id":"a","ends":[0,1]},{"id":"b","ends":[1,2]},{"id":"c","ends":[2,0]}]
  }}],
  "patterns":[{"id":"front","sketch":"panel","fabric":"cotton"}],
  "sewings":[]
}
```

## Two instances with an internal seam

```json
{
  "format":"qianyi.garment","version":1,
  "units":{"geometry":"mm","translation":"m","angles":"rad"},
  "fabrics":[{"id":"shell","weight":180}],
  "sketches":[{"id":"chest","outline":{
    "id":"outline","vertices":[[0,0],[200,0],[200,200],[0,200]],
    "edges":[{"id":"bottom","ends":[0,1]},{"id":"right","ends":[1,2]},
             {"id":"top","ends":[2,3]},{"id":"left","ends":[3,0]}]},
    "internal_lines":[{"id":"quilt","vertices":[[30,90],[170,90]],
      "edges":[{"id":"stitch","ends":[0,1],"kind":"spline","points":[[100,105]]}]}]}],
  "patterns":[{"id":"outer","sketch":"chest","fabric":"shell"},
              {"id":"lining","sketch":"chest","fabric":"shell","mirror":true}],
  "sewings":[{"id":"q1",
    "a":{"pattern":"outer","spans":[{"path":"quilt","start":["stitch",0],"end":["stitch",1]}]},
    "b":{"pattern":"lining","spans":[{"path":"quilt","start":["stitch",1],"end":["stitch",0],"reverse":true}]}}]
}
```

## Optional material settings

Outline and internal edges can store `shortening`, a signed fractional
reduction of rest length below 1. Internal edges away from holes can also
store `fold_angle_rad`, a signed angle from flat in radians within ±π.
A sewing accepts one `fold_angle_rad`. Its `a` and `b` records each accept
`shortening`. Missing values are neutral. A shared sketch owns its edge
settings, while sewing sides apply to named instances. Only nonzero fields
are written. Older strict readers can reject documents with these fields.
The final mesh determines whether an actual hinge exists and whether
overlapping assignments can be represented. See [Folds and shortening](agent-api.md#folds-and-shortening).

## Contract

`qyapi.garments.validate` and `import_spec` take the dictionary directly.
`export_spec` returns the document and omissions. `load` and `save` use explicit
paths. A future native IO registry entry can delegate to these exact calls
under a dedicated extension. Do not register a catch-all JSON handler.
Source identities are optional inert metadata, separate from the returned
document-to-project ID table. Set `rename=True` to report and disambiguate
duplicate names. The working file retains the drape, UVs and constraints.

| Record | Fields |
| --- | --- |
| Root | Required format, version, units, fabrics, sketches and patterns. Optional name (Garment), sewings (empty), inert provenance. |
| Entity | Nonempty string id, unique within collection. Optional source object with string format, version, type and id. Names default to IDs. |
| Sketch | One CCW outline, internal_lines (empty), symmetry_axis (OFF, X or Y), symmetry_offset_mm (0). |
| Path | Vertices in mm, ordered directed edges. Outline ID is outline. Internal paths default open. Set closed for loops and hole for a cutout. |
| Edge | ends indexes path vertices from zero. Optional label, sewable (true), kind (straight, bezier or spline), two absolute handles and types (FREE for Bezier, otherwise VECTOR), ordered interpolation points for a spline. |
| Pattern | Sketch and fabric IDs, mirror (false), anchor_mm ([0,0]), rotation_rad and grain_dir_rad (0), granularity_mm (20), collision_layer and pressure_pa (0), simulation_state (SIMULATE), stiffness_scale (1). Optional matrix_world is the effective affine placement, row-major, translation in metres. |
| Fabric | weight (100 g/m²), thickness (0.1 mm), friction (0.03), legacy stretch and bending ([1,1,1]), color ([0.85,0.85,0.9]). |
| Optional physical fabric | `physical` selects absolute units (default false). Include this flag when storing `membrane_n_m` (warp, weft, shear, 1 to 1e7 N/m) or `flexural_unm` (warp, weft, 1e-6 to 1e9 µN m). Both sets of values may be saved for switching. The nominal warp arrow follows the design grain angle plus π/2. |
| Seam | Two instance sides a and b with ordered spans, optional RGB color. Start and end are [edge ID, normalized arc fraction]. Reverse defaults false. Only closed paths wrap. |

Compare resolved graphs by ID mappings, never by display name. Use absolute tolerances of 0.001 mm for control coordinates and 0.000001 m for positions, and 0.000001 for fractions and angles in representative human-scale garments. Check direction and topology exactly. Large coordinates may exceed Blender single-precision accuracy.


## Revision check

On Blender 5.2.2 with engine SHA-256 `8048397a1d4c73f526e84f3ee01c446c65c98961035c724ae77be2a79b951b42`,
a local Polar editable sample was read through the public API, exported in memory
and imported as a new project. The original and result both matched the reference
needle table by ordered owner and material position (maximum absolute error
0.000030 mm). Both contain 64 panels, 13 fabrics and 178 seams with 4,874 pairs,
including 24 internal quilting seams and two unequal-break trouser seams of
133 pairs each. This checks the design and sampling, not the draped animation.
A separate generated interactive fixture imported 20 instances and 10 seams
in about 0.82 s including linking and rebuilding. A single undo restored the
baseline. No local garment file is required by the automated examples.
