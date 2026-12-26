# Qianyi Alpha 3 examples

Download the Examples folder separately to a writable location. Install the extension
ZIP from Blender Preferences, enable Qianyi and restart Blender. Open a
copy of a scene with **Load UI** enabled. No development launcher is needed.

| File | Panels / seams | First action |
| --- | --- | --- |
| 01_Cuff.blend | 4 / 6 | Start free simulation. Grab the lower edge and release it. |
| 02_Drift.blend | 33 / 74 | Inspect the whale at 18 Pa and the hammock. Keep the hidden supports. |
| 03_Rainbell.blend | 24 / 24 | Pull the canopy between two fixed ribs. |
| 04_Rainbell_Motion.blend | 24 / 24 | Enable Record at frame 1. Advance sequentially and use Resume to continue. Keep the animated joints. |
| 05_Polar.blend | 64 / 178 | Inspect the jacket seams. The jacket starts at 21 Pa with a 1 ms step and the strict preset. |
| 06_Skirt24.blend | 2 / 3 | Change Pleats in GC Library and inspect the waistband seam. |

Keep **Components** beside the skirt file. Inspect `qianyi.json` and
`skirt.py` before trusting that directory. Component code runs with your
user privileges. Keep global script execution disabled. Stop simulation,
change the count to 16 or 32, rebuild pending meshes and choose **Initial
3D layout**. The skirt has no waist support and will fall under gravity.

The Polar character uses VRoid Studio. The software licenses describe
code. They do not grant additional rights to third-party character assets.
The examples illustrate editing workflows. Save your own copy before
changing a scene. Strict mode can stop an unsafe step, and free mode can
allow intersections. Disk caches belong beside their saved projects.
