# Rust

open-diagram also comes as a Rust library, a command and an MCP server. They read the same JSON and Mermaid as the Python package and draw the same SVG, byte for byte. TJ Challstrom wrote the Rust version. Its code is in [rust/](../rust).

Each part needs Rust 1.100 or later.

```bash
cargo add open-diagram --git https://github.com/lukendeasy/open-diagram                    # the library
cargo install open-diagram-cli --git https://github.com/lukendeasy/open-diagram --locked   # the open-diagram command
cargo install open-diagram-mcp --git https://github.com/lukendeasy/open-diagram --locked   # the MCP server
```

## The command and the MCP server

The Rust `open-diagram` command has the same commands and options as the Python one, described in [cli.md](cli.md), with two differences: it reads JSON and Mermaid files but not Python scripts, and it has no `mcp` command. The MCP server is a separate command, `open-diagram-mcp`, with the same five tools, the same `--out` and `--icons` options, and the same `OPEN_DIAGRAM_OUT` and `OPEN_DIAGRAM_ICONS` variables. To add it to Claude Code:

```bash
claude mcp add open-diagram -- open-diagram-mcp
```

For the other setups in [agents.md](agents.md), use `open-diagram-mcp` as the command and leave `open-diagram` and `mcp` out of the arguments.

## The library

The library crate is `open-diagram`, imported as `open_diagram`.

You build a picture by creating blocks, placing each one on a `Diagram`, and linking them. `render` lays everything out and returns the SVG along with any layout problems:

```rust
use open_diagram::{Diagram, DiagramError, LinkSpec, Panel, Tile, Tiles};

fn search() -> Result<Diagram, DiagramError> {
    let mut diagram = Diagram::new("How a search request is answered");
    let app = diagram.add(
        Panel::new("Web app")
            .section(Tiles::new(vec![Tile::new("Search box"), Tile::new("Results page")], None, None)?.into())
            .footer("Owner: Web team"),
        0.0,
        0.0,
    )?;
    let api = diagram.right_of(
        &app,
        Panel::new("Search API").section(
            Tiles::new(
                vec![Tile::new("Checks access"), Tile::new("Caches results").status("building")],
                None,
                None,
            )?
            .into(),
        ),
        None,
        "center",
        None,
        None,
    )?;
    diagram.link(&app, &api, LinkSpec::default())?;
    Ok(diagram)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut diagram = search()?;
    let report = diagram.render()?;
    for problem in &report.problems {
        eprintln!("{problem}");
    }
    std::fs::write("search.svg", &report.svg)?;
    Ok(())
}
```

To read the other formats instead, use `from_spec` or `load_spec` for JSON and `from_mermaid` or `load_mermaid` for Mermaid. `from_mermaid_with` also takes a routing. Their errors, `SpecError` and `MermaidError`, name the place of the mistake.

### Blocks

| Type | What it draws |
| --- | --- |
| `Panel::new(title)`, then `.section`, `.subtitle`, `.status`, `.step`, `.footer`, `.tone`, `.name` | The main box: a header, sections stacked inside it, and an optional footer such as "Owner: Data team" |
| `Tiles::new(items, cols, label)` | A grid of tiles that share one cell size |
| `Tile::new(label)`, then `.subtitle`, `.status`, `.icon` | One small box. `.icon` takes the path of a PNG or SVG file, or an icon name such as `aws/s3` when the diagram comes from JSON |
| `Resource::new(...)` | A cloud resource: a large icon with its label and service name underneath |
| `Card::new(title, rows, intro)` | A worked example, as rows of names and values |
| `Graph::new(...)` | Points on a grid joined by labelled lines. `render` reports a label that touches a point |
| `Row::new(items, gap)` | Sections side by side inside a panel |
| `Text::new(text)` | A wrapped paragraph |
| `Note::new(title, lines)` | A boxed note for the top right corner |

Each of these converts into `Block` with `.into()`. `Panel::section` takes a `Block`.

### Diagram methods

| Method | What it does |
| --- | --- |
| `Diagram::new(title)`, then `.subtitle`, `.tag`, `.note`, `.theme`, `.steps`, `.routing` | Starts a picture. `.routing("orthogonal")` draws right-angle lines, described below |
| `add(block, x, y)` | Places a block at a position |
| `right_of(other, block, gap, align, width, name)` and `below(...)` | Places a block next to another one. `gap` and `width` are `Option<f64>`. `align` is `center`, `left`, `right`, `top` or `bottom` |
| `columns(cols, origin, gap, row_gap, valign, same_width)` | Places columns of blocks left to right. `valign` is `top`, `center` or `bottom` |
| `rows(rows, origin, gap, col_gap, valign)` | Places rows top to bottom. Rows of equal length share column widths. `gap` separates levels and `col_gap` separates neighbors. `LinkSpec::default()` connects levels vertically and neighbors horizontally |
| `stack(blocks, x, y, gap)` | Places blocks in one column, top to bottom |
| `ring(blocks, x, y, gap, start_angle, center)` | Places blocks around a circle and returns `(ring, center)` |
| `group(label, members, sub, pad)` | Draws a shaded area around some blocks |
| `enclosure(label, members, opts)` | Draws a boundary around resources or other enclosures. `EnclosureOpts` sets the border, style, padding, fill, stroke and tone. `style = "panel"` adds a sloped lid and a filled header |
| `link(a, b, spec)` | Draws an arrow. For example: `LinkSpec::default().kind("planned").label("new").start("auto").end("auto").via_y(y).dash("dashed").routing("orthogonal")`. `.routing` sets curved or right-angle for this line only |
| `set_statuses(map)` | Sets states by panel title, panel id or tile label |
| `render()` | Returns a `Report` with the SVG text and the list of problems |
| `save(path, png, scale, strict)` | Writes `<path>.svg`, and `<path>.png` when `png` is true. With `strict`, it returns `SaveError::Layout` if problems remain, after writing the files |
| `save_html(path)` | Writes `<path>.html`, the interactive page described in the [README](../README.md#interactive-page), and returns its path |
| `render_html()` | Returns that page as a `String`. `render_tagged()` returns the SVG it holds, with each block, line and group in a named `<g>` |
| `describe()` | Returns what the picture says in plain words. The SVG carries the same text in its `<desc>` element |

### Right-angle lines

`Diagram::new(title).routing("orthogonal")` draws every line the diagram routes itself as straight runs that meet at right angles, with slightly rounded corners. The default, `curved`, draws smooth curves. `routing_style()` returns the current setting.

When two blocks face each other and their sides overlap, the line runs straight across. Lines that would share a gap each get their own track, 12 px apart where there is room, ordered so they cross as little as possible. A track stays between the stubs at its two ends. A line with `via_x` or `via_y` already turns at right angles, and graph blocks inside panels keep their own straight lines. The same layout checks apply to every routing style.

`Diagram::new(title).routing("avoid")` and `LinkSpec::default().routing("avoid")` try a clear horizontal or vertical lane when a right-angle line would hit an intervening block. Explicit routes take precedence. If the router finds no clear lane, the checks still report any box crossings.

### States, colors and sizes

The states are Live, Being built, In trial, Planned and Retiring. To add your own, insert into `theme.statuses`, for example `theme.statuses.insert("pilot".into(), Status { ... })`.

Panel headers are light gray by default. `tone` `accent` makes a header soft yellow, and `tone` `dark` makes it charcoal with white text. Step numbers are yellow, unless some panel uses the `accent` tone. Then they turn charcoal, so that yellow means only one thing in the picture.

Panels have a sloped top and tiles have a raised edge. Set the `Theme` fields `lid` and `depth` to `0.0` for flat boxes.

No text is drawn smaller than the theme's minimum, 10 px. `Report.min_text` records the smallest size in the picture.

### Example pictures

`examples::pictures()` returns the builder of every picture in [docs/images](images). The test suite renders each one and compares it with the committed SVG. `examples::quickstart()` builds the search diagram from the README.
