## Why

The one-click fitting preset can overwrite a carefully tuned garment. Designers need a visible choice, a way back, and portable settings independent of a garment file.

## What Changes

- Replace the fitting shortcut with named built-ins and scene-local user presets. Show Custom after manual changes.
- Add explicit save, import, export and one-step parameter restore. Preserve existing operator IDs and numeric JSON import.
- Keep old scenes untouched on load. Validate before writing and retire stale prepared runs.

## Capabilities

### New Capabilities

- `solver-preset-library`: Named solver configurations, portable files and recoverable switching.

### Modified Capabilities

None. Existing transient simulation API presets retain their semantics.

## Impact

Blender solver properties, menu and operators, existing configuration bridge, probes and user guidance. No engine ABI changes.
