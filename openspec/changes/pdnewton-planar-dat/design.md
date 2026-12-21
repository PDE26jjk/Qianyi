## Context
The existing panel, scripts and capture use a shared solver parameter block. The engine is a singleton accessed by a live thread or by synchronous calls.

## Goals / Non-Goals
Offer editable recommendations, protect existing settings and keep collision checks explicit. No automatic repair or rendering guarantee.

## Decisions
Use the current parameter block for presets and overrides. Check simulation surfaces independently of 2D outlines. Keep frame uploads and readbacks. Read diagnostics at safe points and distinguish unavailable state, a stalled step and successful simulation.

## Risks / Trade-offs
Older extensions must not silently accept strict settings. Report unsupported configurations and require preparation when the active state cannot be reused.
