## Context

The simulation manager owns a single active solver. Cached local cloth positions are distinct from persistent solver state. Animation samples moving collision meshes at frame boundaries and interpolates inside a frame.

## Goals / Non-Goals

Preserve independent segments, support PDNewton restart with matching inputs and allow scrub playback after reopening. Do not splice incompatible topologies, promise bitwise deterministic CUDA reductions, or persist an in-flight interactive tool.

## Decisions

- Index frames per document and scene. Write a pose and optional checkpoint atomically. Use an in-memory database by default and an explicit adjacent SQLite file for saved projects. Use typed bytes, checksums and version checks without executable deserialization. Do not open arbitrary user-supplied database paths.
- A fresh run creates a segment. Replacing its middle keeps the old tail playable but marks the affected continuation stale. A resume starts after the selected frame and never records intermediate replay. Sequential advancement is mandatory while simulating.
- Save checkpoints at a segment start and periodic intervals. Rebuild topology from the scene, verify binding and settings, restore dynamic fields, interpolate from the checkpoint collider state and replay forward under recorded driver checks. Reject invalid states, unsupported solvers and gaps. Report the actual supported scope.
- Show timeline bands, frame ranges and storage totals. Clearing is explicit. Do not materialize all disk frames in memory.

## Risks / Trade-offs

Synchronous storage can add latency. Benchmark representative frame sizes and report effective throughput. Rebuilding broad phase may change floating-point order. Compare against repeated uninterrupted solves. Reopening or editing a scene can change the binding. Fail closed for resume and avoid partial mesh writes.

## Migration Plan

No automatic conversion of old volatile data. Existing files use RAM unless opted into disk recording. Older engines can record poses without resume.
