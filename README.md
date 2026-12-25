# Qianyi · 牵衣

Draft a panel in Blender, sew its edges, then fit and animate the cloth on
the same timeline as the character. Qianyi supplies the editor and Python API.
[Qianyi_DP](https://github.com/PDE26jjk/Qianyi_DP) handles meshing and simulation on the GPU.

[Feature guide and roadmap](Qianyi/README.md) · [中文说明](Qianyi/README.zh-CN.md) · [Demos by PDE26jjk](https://space.bilibili.com/8300902)

## First session

The Alpha 3 test package targets Windows x64, Blender 5.2 with CPython 3.13
and an NVIDIA GPU with a compatible driver. Blender 5.2.2 LTS was tested.
Extract the outer archive and use **Install from Disk** on the inner extension
ZIP. Keep the supplied component directory next to the examples. The default
PDNewton solver uses the bundled engine without a separate model download.

| What to try | Example | First action |
| --- | --- | --- |
| Fit a garment | `05_Polar.blend` | Inspect the jacket seams in 2D and the corresponding layers in 3D. |
| Pull cloth | `01_Cuff.blend` | Start free simulation and pull the lower edge. |
| Edit a generator | `06_Skirt24.blend` | Review the local component, trust its folder, then change the pleat count and inspect the waistband seam. |
| Explore pressure | `02_Drift.blend` | Inspect the inflated whale panels and the separate hammock. |
| Compare fixed and driven cloth | `03_Rainbell.blend`, `04_Rainbell_Motion.blend` | Pull between the ribs in the first file. Record the second from frame 1. |

- [Drawing and measurements](docs/2d-strokes-and-measurements.md)
- [Project component libraries](docs/project-library.md)
- [Recording, playback and resume](docs/animation-cache.md)
- [Agent API](docs/agent-api.md) and [fitting workflow](docs/agent-fitting.md)
- [Editor credits](Qianyi/README.md#credits) and [engine algorithms](https://github.com/PDE26jjk/Qianyi_DP/blob/main/docs/algorithm-references.md)

## The name

*Qianyi* (牵衣) evokes a child tugging at a grown-up's robe, a recurring
image in classical Chinese poetry. The name also comes from a Chinese
*gufeng* song of the same title with lyrics written to an existing melody.

The Blender add-on uses [GPL-3.0-or-later](Qianyi/LICENSE).
See the engine repository for its separate license and third-party credits.
