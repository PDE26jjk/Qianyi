## Why
Fitting and editing need different contact tradeoffs. Artists and scripts need to inspect current crossings and GPU costs independently of simulation startup.

## What Changes
- Add editable Free and Strict presets, direct and spring picks and visible protection status.
- Add independent simulation mesh intersection inspection and tracked device allocation reporting in the 3D panel and public API.
- Preserve settings in scene capture and surface blocked steps safely.

## Capabilities
### New Capabilities
- `contact-controls`: Tunable presets, contact inspection and memory feedback.
### Modified Capabilities
None.

## Impact
Blender simulation settings, drivers, panel, qyapi, captured parameters and headless verification. Requires the companion Qianyi_DP extension for protection.
