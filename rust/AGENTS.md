# AGENTS.md (Rust)

The Rust library, the `open-diagram` command and the `open-diagram-mcp` server. Every label is measured from the bundled Inter fonts, then the layout is checked. SVG bytes are deterministic and equal the Python package's.

The rules both languages share, including when a change must land in Python and Rust together, are in the [root AGENTS.md](../AGENTS.md). This file adds the Rust-only rules.

## Change

1. Edit the crates under `crates/`. The library is `open-diagram`. The command crate is `open-diagram-cli` (binary `open-diagram`). The MCP crate is `open-diagram-mcp` (binary `open-diagram-mcp`). `quickstart-consumer` is `publish = false`.
2. In this folder, run `cargo test --workspace --all-features --locked`, then `cargo clippy --workspace --all-targets --all-features --locked -- -D warnings`, then `cargo fmt --all --check`.
3. Done when all three pass. The tests include every picture in `examples::pictures()`, compared byte for byte with the committed `docs/images/<name>.svg` at the repository root.

`.github/workflows/rust.yml` at the repository root runs the same checks on Linux and Windows, and `cargo audit` on pushes to `main`.

## Map

| Path | Role |
| --- | --- |
| `crates/open-diagram` | Library. Fonts, templates and three example inputs are inside this package, because a crate publishes only files in its own folder |
| `crates/open-diagram/src/font.rs` | Inter outlines, advances, GPOS pair kerning |
| `crates/open-diagram/src/svg.rs` | `Canvas`. Text is outline paths plus a `<title>` |
| `crates/open-diagram/src/theme.rs` | `Theme`, `Status`, `shade` |
| `crates/open-diagram/src/blocks.rs` | `Block`, `Panel`, `Tile`, `Tiles`, `Resource`, `Card`, `Graph`, `Note`, `Row`, `Text` |
| `crates/open-diagram/src/diagram.rs` | Placement, links, groups, enclosures, routing, checks, `render`, `save` |
| `crates/open-diagram/src/describe.rs` | Plain-text description, also the SVG `<desc>`; `details` and `states` for the interactive page |
| `crates/open-diagram/src/page.rs`, `crates/open-diagram/page.html` | The interactive page. `page.html` is a copy of `src/open_diagram/page.html`, kept equal by a test |
| `crates/open-diagram/src/spec.rs` | JSON. `SpecError` names the place |
| `crates/open-diagram/src/mermaid.rs` | Mermaid flowchart subset |
| `crates/open-diagram/src/catalog.rs` | Templates and icon lookup. Bytes are embedded for `cargo install` |
| `crates/open-diagram/src/render.rs` | `find_chrome`, `svg_to_png` |
| `crates/open-diagram/src/examples.rs` | Picture builders. The picture test renders these |
| `crates/open-diagram/src/behavior.rs` | Behavior tests, including the checks that the crate's example and template copies equal the root ones |
| `crates/open-diagram-cli` | `draw`, `check`, `describe`, `png`, `new`, hidden `--soundtrack` |
| `crates/open-diagram-mcp` | stdio MCP server. Tools `format_guide`, `template`, `check`, `describe`, `draw` |
| `CHANGELOG.md` | Rust release notes |

## Invariants

- Measure, then draw. A draw call may receive more space than measure asked for. Less space is reported by name. Text is not clipped or shrunk.
- Everything drawn stays inside the measured box, including the 3D lid and raised tile faces.
- Widths come from `text_width` and `wrap`. The SVG has no `<text>` elements and no width guessed from character counts.
- The same inputs produce a byte-identical SVG. No timestamps, randomness, absolute paths, or host-dependent numbers. The renderer writes LF.
- Problem sentences are part of the interface. Stable substrings: `overlap`, `px apart`, `crosses`, `sits on`, `needs N px`, `smallest text`, `group ... overlaps`, `sits on the title of group`, `facing away`, `graph: the label ... touches`, `graph: the line ... runs through`.
- Colors come from `Theme`. Derived shades use `shade`. Nothing is drawn below `theme.min_text` (10 px).
- `describe()` shape: `->` for lines, `labeled "..."`, state words in parentheses, `[step N, state]` after panel titles.
- JSON and Mermaid errors name the place (`columns[1][0].tiles[2]`, `line 7`).
- Arithmetic that formats into the SVG uses `crate::num`. `mul_add` and `f64::midpoint` change those bytes. `ttf-parser` stays; its unmaintained advisory has no upgrade that keeps the outlines.

## Style

Clippy `pedantic` and `nursery` are warn at priority `-1` in the workspace `Cargo.toml`. That priority lets one lint be allowed without turning the group off. An allow is on one item, with a reason. The existing allow is `font.rs` `float_cmp`: SVG path `H` and `V` commands use exact coordinate equality before the numbers are formatted. `clippy.toml` sets `too-many-lines-threshold` to 200 because rustfmt counts wrapped lines and the longest formatted function is under that.

A comment records a constraint the code cannot show. A test that passes by weakening the assertion is a failure.

## Versions

The three published crates and the path dependencies between them carry one version. The library license field is `MIT AND OFL-1.1 AND Apache-2.0 AND CC-BY-ND-2.0`. Azure artwork also keeps Microsoft's icon terms, which are not SPDX. Leave those identifiers in place.

## MCP

`open-diagram-mcp` speaks MCP over stdio. Its tools are `format_guide`, `template`, `check`, `describe`, and `draw`. Input is JSON or Mermaid. Files go in the folder named by `--out`, `$OPEN_DIAGRAM_OUT`, or `./open-diagram`. When the root `skills/` folder is visible, or `$OPEN_DIAGRAM_SKILLS` points at a skills folder, the SDK skill catalog serves those folders and the server advertises Skills over MCP (`io.modelcontextprotocol/skills`, directory read included).

The command reads `.json`, `.mmd`, and `.mermaid`. It does not run a `.py` file. A Rust picture is a function that returns `Result<Diagram, DiagramError>`. `examples::pictures` and `quickstart-consumer` are that function.
