# Python

Build a diagram from blocks, place them, and set its colors and sizes with a theme.

## Building blocks

| Block | What it draws |
| --- | --- |
| `Panel(title, *sections, sub=, status=, step=, footer=, tone=)` | The main box: a colored header, sections stacked inside, an optional footer such as "Owner: Data team" |
| `Tiles(items, cols=, label=)` | A grid of tiles with one cell size. A plain list of labels inside a `Panel` becomes `Tiles` |
| `Tile(label, sub=, status=, icon=)` | One small box. `icon` takes a PNG or SVG file you supply; for AWS, Azure and Google Cloud, see [Cloud service icons](agents.md#cloud-service-icons) |
| `Resource(label, icon=, sub=, icon_size=64, border=)` | A standalone cloud resource: large icon above its workload label and service name, with no panel or raised tile |
| `Card(title, rows, intro=)` | A worked example: rows of name and value |
| `Graph(nodes, links, at)` | Things on a grid, joined by labelled lines. The build reports labels that touch nodes |
| `Row(*sections)` | Sections side by side inside a panel |
| `Text(text)` | A wrapped paragraph |
| `Note(title, *lines)` | A boxed note for the top right, such as "Draft" |

| Diagram method | What it does |
| --- | --- |
| `Diagram(title, subtitle=, tag=, note=, theme=, legend=, steps=, routing=)` | Start a picture. `routing="orthogonal"` draws every line as straight runs that meet at right angles; the default, `"curved"`, draws smooth curves |
| `add(block, x, y)` | Place a block at a position |
| `right_of(ref, block, align=)` and `below(ref, block, align=)` | Place a block next to another, with the theme's gap |
| `columns([[...], [...]])` and `stack([...])` | Place columns left to right, each one top to bottom |
| `rows([[...], [...]], x=, y=, gap=, col_gap=, valign=)` | Place centered rows from top to bottom. Rows with the same number of blocks share column widths |
| `ring(blocks, center=[...])` | Place blocks around a circle, with optional blocks in the middle; returns both lists |
| `group(label, members, sub=)` | A shaded, dashed area around some blocks |
| `enclosure(label, members, border=, sub=, pad=, fill=, stroke=, style=, tone=)` | A boundary around resources or nested enclosures; `style="panel"` adds the original sloped lid and a filled header; borders are `solid`, `dashed` or `dotted`, independent of deployment state |
| `link(a, b, kind=, label=, start=, end=, via_x=, via_y=, dash=, routing=)` | An arrow. `kind="planned"` is dotted. `dash` optionally overrides the stroke style. `start="auto"` and `end="auto"` pick the sides that face each other. `via_y` routes it through a lane, for example above everything. `routing` sets curved or right-angle for this line only |
| `save(path)` | Write the SVG and PNG, print a summary, raise `LayoutError` if there are problems |
| `render()` | Return the SVG text and a report without writing files. `render(tagged=True)` wraps each block, line and group in a named `<g>`, for the interactive page |
| `save_html(path)` | Write `path.html`, an interactive page: drag, zoom, and point at or click a box or a line to light up what it connects to |
| `render_html()` | Return that page as text without writing a file |
| `describe()` | Return what the picture says in plain words |
| `set_statuses({name: state})` | Set states by panel title, id or tile label, for example from a file |

## Top-to-bottom diagrams

Put each level in its own list. Use the values returned by `rows()` to connect the panels.

```python
from open_diagram import Diagram, Panel

d = Diagram("Publish a recording", legend=False)
(upload,), (audio, cover), (review,) = d.rows([
    [Panel("Upload", ["Recording", "Artwork"])],
    [Panel("Process audio", ["Normalize levels"]), Panel("Prepare cover", ["Resize artwork"])],
    [Panel("Review", ["Listen", "Preview"])],
])
for task in (audio, cover):
    d.link(upload, task)
    d.link(task, review)
d.save("recording")
```

Arrows leave the bottom of a panel and enter the top of the next one. A link back to an earlier row points up. Within a row, arrows run left or right. Explicit `start` and `end` take precedence. For a return path around the left edge, use `d.link(review, upload, start="left", end="left", via_x=-60)`.

`gap` sets the space between rows and `col_gap` sets the space between neighbors. Both default to the theme's column gap (72 px). `valign` lines up blocks of different heights within each row at the `top`, `center` (default), or `bottom`. A narrow stack can use less than the usual 640 px canvas width.

## Right-angle lines

`Diagram(..., routing="orthogonal")` draws every line as straight runs that meet at right angles, with slightly rounded corners. When two blocks face each other and their sides overlap, the line runs straight across. Lines that would share the same gap each get their own track, 12 px apart, ordered so they cross as little as possible. The same layout checks apply to every routing style.

When one hub connects to several rows of boxes, try `Diagram("Hosts", routing="avoid")` or set `routing="avoid"` on an individual `link()`. This starts with a right-angle path. If a box or group title blocks it, the router tries a horizontal or vertical lane along the measured edges. It favors fewer line crossings, then shorter paths. An explicit `via_x` or `via_y` takes precedence. If no lane works, the original path remains and the usual checks still report crossings through boxes.

## Statuses, colors and sizes

Panels have light gray headers and yellow step numbers (charcoal instead when any panel uses the yellow `accent` header, so yellow keeps one meaning). Each panel has a sloped top and each tile a raised edge, for a light 3D look; `Theme(lid=0, depth=0)` turns it off. `tone="accent"` gives a panel a soft yellow header, and `tone="dark"` a charcoal one. Header text turns white by itself on a dark header.

Statuses are shown by color and by word: Live, Being built, In trial, Planned and Retiring. Change them, or anything else, with a `Theme`:

```python
from open_diagram import Diagram, Status, Theme

theme = Theme(tones={"default": "#2B3036", "neutral": "#6A7078", "accent": "#FFC83D", "dark": "#111418"})
theme.statuses["pilot"] = Status("Pilot", stroke="#8E24AA", fill="#F6EDF9", dash="dashed")
d = Diagram("My picture", theme=theme)
```

## The picture explains itself

`d.describe()`, or `open-diagram describe`, returns what the picture says in plain words: each block and its tiles with their states, the groups, every line and its label, and the key. The same text goes into the SVG as its description, so screen readers can read it. An agent can compare it with the request without looking at the picture.

```text
- Processing [step 1]: Upload checks; Transcoding; GPU encoding (being built); Auto captions (planned). Owner: Media team
- Video record -> Recommendations (connection to build)
```
