## Why

Recording a second range currently discards every frame from the previous run. Playback also loses all data on file load. A displayed pose alone cannot preserve velocity or constitutive history on a restart.

## What Changes

- Overwrite only recorded frames. Show contiguous ranges, holes, resume points and stale continuations. Provide explicit range clearing and guard recording against time jumps.
- Add opt-in project-relative storage and periodic solver checkpoints. Restore a checkpoint and advance only the missing steps to the requested cached frame.
- Measure continuity, replay cost, latency and bytes. Keep playback available when a backend lacks checkpoint support.

## Capabilities

### New Capabilities
- `animation-cache`: Segment recording, playback, durable storage and verified restart.

### Modified Capabilities

None.

## Impact

Blender simulation manager, scene controls, timeline, regression probes and a companion Qianyi_DP state interface. Disk storage uses the Python standard library.
