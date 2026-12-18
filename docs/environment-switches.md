# Environment switches

Three environment variables change what the add-on does in a session. They are
read when the add-on is imported, so a change needs a new Blender session (or a
reload of the package).

| Variable | Values | Default | What it changes |
| --- | --- | --- | --- |
| `QYI_DRAW_BACKEND` | `batched`, `legacy` | `batched` | Which renderer draws the pattern editor. |
| `QYI_PERF_STATUS` | `1`, `true`, `yes`, `on` | off | Writes the editor's own draw time into Blender's status bar. |
| `QYI_LOG_LEVEL` | `debug`, `info`, `warning`, `error`, `off` | `warning` | The lowest console level a session prints. |

## QYI_DRAW_BACKEND

`batched` is the default. The pattern editor is drawn from the
frontend-neutral render plan in `Qianyi/render_core`: the project is read
into a snapshot of plain arrays, the plan is built from it, and every layer is
drawn as one batch.

`legacy` draws through the per-object renderers the editor used before
that change. Both paths read the same model and answer the same picks. The
legacy path stays until the checks in
`openspec/changes/pattern-editor-draw-batching/tasks.md` are closed, and
it is what to switch to when a problem appears that only the batched path shows.

```sh
QYI_DRAW_BACKEND=legacy blender.exe
```

## QYI_PERF_STATUS

Off by default. With it on, every redraw of the pattern editor writes one line
into Blender's status bar:

```
total time: 6.61 ms
```

The number is the editor draw callback's own wall time, from its first line to
the end of the ID pass, on both render paths. It is a maintainer's instrument:
it is written on every frame, so it is not a readout a user should have to see.

## QYI_LOG_LEVEL

Every console line carries a level, and a session prints the levels at or above
its threshold. The default is `warning`: a user sees the reports that ask
for something, and the timing and state notes stay out of the console.

| Level | What it is for | Examples from the code |
| --- | --- | --- |
| `debug` | Timing, state and per-frame notes. `console_print` without a level writes here. | `generate_pattern_mesh: 0.41`, `edit_mode = EDGE / ADD_VERTEX` |
| `info` | Progress and refusals. | `Importing ...`, `draw a sewing: no outline under the pointer` |
| `warning` | Something the user has to know about. | `pattern X outline intersects itself`, `mesh not regenerated` |
| `error` | An operation failed. | `写入PC2文件失败: ...`, `qyapi.sim.step failed: ...` |

`off` prints nothing at all, including the console line `report_error`
writes when a popup cannot be shown.

The threshold can also be set from Python, which is what a probe does when it
wants the notes:

```python
from Qianyi.utilities.console import console

console.set_level("debug")
```
