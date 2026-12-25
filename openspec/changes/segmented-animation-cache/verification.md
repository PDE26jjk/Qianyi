# Animation cache verification

## What was exercised

The storage tests cover non-contiguous ranges, stale suffixes, a failed transaction, a damaged row, competing writers, reopening, and clear operations. The background Blender probe records a falling panel, closes the file, resumes frame 9 from the checkpoint at 6, then advances through 15. It also checks the final stop checkpoint, a continuation past 15, a jump from -4 to 5, reverse-order segments, recording disabled, changed material, a changed transform, adding and removing a panel, a new recording with a different layout, and remeshing. The final short probe measured less than 0.001 mm maximum component error after catch-up.

An isolated Blender UI session exercised Timeline drawing, playback, resume and clear-after. After a partial replacement and an extra-panel take the display had compatible frames 1–19 and 54–75, a stale continuation at 20–24, and an incompatible layout at 104–117. The Timeline uses a SpaceDopeSheetEditor POST_PIXEL draw callback with View2D projection. It never edits Blender markers or its native physics cache.

The companion PDNewton tests cover exact velocity restoration, stitched cloth in free and protected modes, moving attachments with plastic bending, malformed payloads and failed restore before any write. An initial failure after a nonzero restart exposed an uninitialized BVH when the update number skipped the periodic rebuild. The restore path now rebuilds it. The strict initial weld mask has cloth-vertex extent, while the cluster lock table covers all vertices.

## Continuous and interrupted runs

Blender 5.2.2, PDNewton. Independent disposable copies ran from frame 1 through 7. The native and packaged builds use different sampler version tags. For a repeatable comparison the test saved the original pose on the verified matching ordered mesh after initial preparation. An independently repeated solve measures run-to-run variation. The paired restart reopens the actual recording at frame 4, verifies exact positions and velocities against the continuous run, then advances to frame 7. Interval 3 places a checkpoint at 4. The first frame written after restart is 5. A second reopen at 6 exercises catch-up from 5.

| Scene | Frame 7 repeat peak (mm) | Frame 7 restart peak (mm) | Restart P95 / RMS (mm) | Restart velocity RMS (mm/s) | Direct restore / one-frame catch-up (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Drift | 1.329 | 0.506 | 0.439 / 0.265 | 14.323 | 0.406 / 0.729 |
| Rainbell Motion | 0.00336 | 0.00352 | 0.00117 / 0.00056 | 0.029 | 0.239 / 0.446 |
| Polar | 6.932 | 1.030 | 0.092 / 0.052 | 7.328 | 1.467 / 4.204 |

Times are single measurements including binding and excluding file open. Errors are Euclidean vertex norms. All reported endpoint intersection counts were zero on these runs. The extra catch-up test differed from the previously recorded frame 6 by up to 0.618 mm, 0.00156 mm and 0.060 mm respectively. Frame 6 peak velocity differences were 280.2, 0.205 and 48.4 mm/s. Only direct checkpoint restoration preserves the boundary exactly. Contact-sensitive trajectories diverge even when both runs start from identical inputs. One short comparison cannot establish equivalence over full animations or guarantee no inter-frame intersections.

## Disk and memory benchmark

Each generated 800 × 600 mm panel contributed 120 real float32 poses with four periodic checkpoints at interval 30 and a final stop checkpoint. The benchmark timed the store separately from the physics solve, per-frame viewport work, Blender object updates and driver fingerprinting. Reads are randomized after reopening with the filesystem cache warm. All rows were checked against RAM. These are samples on one machine, not storage requirements.

| Vertices | Disk MiB | Ordinary RAM median ms | Ordinary disk median / P95 ms | State capture median ms | Checkpoint write median ms | Disk mean including periodic captures ms | Random read median / P95 ms | Stop ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4,941 | 8.20 | 0.19 | 2.85 / 3.30 | 0.25 | 3.53 | 3.03 | 0.26 / 0.50 | 4.85 |
| 39,524 | 63.54 | 0.60 | 4.39 / 5.34 | 1.26 | 11.95 | 4.82 | 0.76 / 1.20 | 16.08 |
| 120,701 | 193.92 | 1.71 | 8.04 / 10.69 | 3.30 | 29.70 | 9.17 | 1.90 / 2.68 | 41.80 |

The stop column includes the last capture and updating the existing pose row. Mean recording time excludes that separate stop. Overall effective write rates were about 22, 107 and 170 MiB/s including finalization. The disk index opened in roughly 2–3 ms. A prototype using zlib level 1 saved about 1.2% total space on the medium panel before stop checkpointing but raised checkpoint write time to about 73 ms. The final path uses raw payloads with a CRC.

## Limits

PDNewton checkpoints require the companion backend and managed settings. Other solvers retain pose recording. No arbitrary Python objects are unpickled. Live brush or pick state and experimental lagged feedback are outside the restart contract. A different mesh, driver sample or setup can require a fresh segment. Earlier driver history is not replayed before the anchor. Changes to the blend path or scene name select a different disk store. A normal stop can take longer than a pose write, and a long gap from a checkpoint can block the UI during catch-up.
