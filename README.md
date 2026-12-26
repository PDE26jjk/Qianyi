# Qianyi · 牵衣

Draft a panel in Blender, sew its edges, then fit and animate the cloth on
the same timeline as the character. Qianyi supplies the editor and Python API.
[Qianyi_DP](https://github.com/PDE26jjk/Qianyi_DP) handles meshing and simulation on the GPU.

[Feature guide and roadmap](Qianyi/README.md) · [中文说明](Qianyi/README.zh-CN.md) · [Demos by PDE26jjk](https://space.bilibili.com/8300902)

## Alpha 3

Download **Qianyi-0.1.0-alpha.3-blender52-windows-x64-nvidia.zip** from
[Releases](https://github.com/PDE26jjk/Qianyi/releases). The matching
**Source.zip** contains both codebases and build instructions.
The six demo scenes and the skirt component are distributed separately
in the cloud drive folder.

## First session

The Alpha 3 package targets Windows x64, Blender 5.2 with CPython 3.13
and an NVIDIA GPU with a compatible driver. Blender 5.2.2 LTS was tested.
In Blender Preferences, choose **Add-ons → Install from Disk**, select
the unopened NVIDIA ZIP, enable Qianyi and restart Blender. The default
PDNewton solver uses the bundled engine without a separate model download.

## Optional examples

Keep the entire Examples folder together, including Components.

| What to try | Example | First action |
| --- | --- | --- |
| Fit a garment | `05_Polar.blend` | Inspect the jacket seams in 2D and the corresponding layers in 3D. |
| Pull cloth | `01_Cuff.blend` | Start free simulation and pull the lower edge. |
| Edit a generator | `06_Skirt24.blend` | Review the local component, trust its folder, then change the pleat count and inspect the waistband seam. |
| Explore pressure | `02_Drift.blend` | Inspect the inflated whale panels and the separate hammock. |
| Compare fixed and driven cloth | `03_Rainbell.blend`, `04_Rainbell_Motion.blend` | Pull between the ribs in the first file. Record the second from frame 1. |

- [Drawing and measurements](docs/2d-strokes-and-measurements.md)
- [Project component libraries](docs/project-library.md)
- [Solver presets and JSON transfer (development)](docs/solver-presets.md)
- [Recording, playback and resume](docs/animation-cache.md)
- [Agent API](docs/agent-api.md) and [fitting workflow](docs/agent-fitting.md)
- [Editor credits](Qianyi/README.md#credits) and [engine algorithms](https://github.com/PDE26jjk/Qianyi_DP/blob/main/docs/algorithm-references.md)

## The name

*Qianyi* (牵衣) evokes a child tugging at a grown-up's robe, a recurring
image in classical Chinese poetry. The name also comes from a Chinese
*gufeng* song of the same title with lyrics written to an existing melody.

The Blender add-on uses [GPL-3.0-or-later](Qianyi/LICENSE).
See [NOTICE](Qianyi/NOTICE) for component scope. Original engine code is
Apache-2.0. The wheel includes separate notices for gCDT, gDel2D and other
third-party code. The demo assets are described in [Examples](docs/examples.md).
