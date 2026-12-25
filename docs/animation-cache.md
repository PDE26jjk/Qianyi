# Recording, scrubbing and resuming cloth animation

The Simulation panel works on one scene at a time. The frame number addresses a single recorded pose. An independent recording may begin anywhere, including before a previous range.

## Recording and editing

1. Save the blend. For persistent storage enable **Disk Cache** and save that preference in the blend. The default RAM store and the disk store are independent. Switching does not copy samples.
2. Choose the first frame and cloth pose. Enable **Record**, then **Simulation with Animation**. The starting frame is written immediately. Move forward one frame at a time. Use Blender's Play Every Frame sync mode. A seek, a loop or reverse playback stops the run before writing that step. The simulation toggle also guards unrecorded runs.
3. Stop the timeline, then turn off simulation. An ordinary stop attempts to checkpoint the final accepted frame. **Play Frame Cache** applies the current sample immediately and lets you scrub without solving. A gap leaves the last displayed pose unchanged.
4. To continue a recorded motion, select a valid frame and press **Resume**. Play forward. The existing sample at the selected frame stays intact. The next frame is the first possible write. Starting a new simulation with Record enabled instead uses the displayed pose and starts a new solver history.
5. **Clear After** keeps the selected frame. **Clear All** removes all samples from the selected store. Both ask for confirmation. These actions, including overwrites, are outside Blender's undo stack.

Timeline colours describe sample availability. Teal indicates a matching layout, orange indicates an older continuation displaced by an overwrite, and red indicates an incompatible layout. Orange remains playable. Red cannot be applied. The panel lists up to four ranges and shows the total count and storage size. RAM size covers pose and state payloads only.

Overwriting 25 through 40 of an original 1 through 100 segment leaves frames 1 through 24 untouched and marks 41 through 100 stale. A separate take beginning at 120 remains independent. The old continuation does not automatically become valid just because later frames still exist.

## Binding and storage

Playback verifies the complete participating cloth layout before applying any mesh. Cloth identity, object names, triangle indices and ordered material coordinates matter. A pending rebuild prevents playback. Adding a panel or changing tessellation leaves existing frames on disk or in memory. A matching layout can play them again. New recordings overwrite only the frame numbers they visit.

Resume additionally checks the solver settings, frame timing, material values, pins, rest data, object order and seam tables. Changes to these can block resume even if the old pose is still playable. Evaluated transforms, collider positions and sampled wind are checked at the checkpoint and during catch-up. Earlier animation history is not re-evaluated. After changing keyframes before the anchor, discard downstream frames explicitly. Make topology changes with the simulation stopped.

A disk store is a SQLite sidecar named `<file>.blend.qianyi-<scene-name-hash>.sqlite3`. Keep it next to the project when moving files. Save As, a different filename or a scene rename selects another store. Close Blender before copying the database. Do not edit it by hand or share it between concurrent writers. Each frame is committed as a transaction. A CRC checks accidental corruption. Assets should come from trusted sources.

## Checkpoints and cost

Resume requires an updated Qianyi_DP engine, PDNewton and **Apply on Start**. Other solvers and older engines can still record poses. Active interactive picks, brush strokes and experimental lagged feedback are outside restart support. The solver stores local and world positions, velocities and previous velocities, sewing and gravity progression, attachment mappings, enabled plasticity and prediction state. A fresh binding reconstructs topology and collision acceleration structures. No device addresses are persisted.

The first sample and periodic checkpoints use the interval in the panel (default 30). The first new sample after a resume is also a checkpoint. Stop cleanly for an exact restart at the end. Between checkpoints, resume replays each intermediate frame synchronously, which can take time on a dense garment. Floating-point reduction order can produce differences during replay. An interval of 1 retains restart data at every frame, with higher write cost and storage use.

A playback pose costs 12 bytes per cloth vertex. A basic checkpoint adds about 48 bytes per simulated vertex, including colliders, plus stitch, attachment, plasticity and other state where applicable. The disk store streams frames on demand. Its index and SQLite page cache use process memory. Writes are synchronous.

## Reproduction

Run `python -m unittest tools.test_animation_cache` for storage tests. With a matching extension on the module path, run Blender in background mode with factory startup and Python exit code 1 using these scripts.

- `tools/probe_animation_cache.py` creates a disposable project for edits, gaps, interrupted recording, stale frames, driver changes and reopen.
- `tools/bench_animation_cache.py` measures 120 generated samples at three mesh densities. The timed I/O excludes simulation, viewer redraw and RNA mesh updates.
- `tools/bench_animation_resume.py -- --scene <example.blend>` copies an explicitly selected scene. It compares a continuous pass, an independent pass, a restart from the same fourth frame, and a catch-up from frame 5 to 6. Use self-contained examples. The source is never saved.

See the [verification notes](../openspec/changes/segmented-animation-cache/verification.md) for the short-run measurements.
