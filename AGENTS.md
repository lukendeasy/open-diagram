# AGENTS.md

Instructions for coding agents working on the open-diagram library itself. To **draw a diagram with** the library,
read [`skills/open-diagram/SKILL.md`](skills/open-diagram/SKILL.md) instead.

## What this is

A Python library that turns a short script into a dense architecture diagram (SVG, plus PNG through a headless
browser). A Rust version in `rust/` reads the same JSON and Mermaid and writes the same SVG bytes; see "Python and
Rust" below and [`rust/AGENTS.md`](rust/AGENTS.md). Its core promise: every label is measured from the font before
anything is placed, and the build reports layout problems as plain sentences that name the parts involved, so an
agent can fix them without looking at the picture. Preserve that promise in every change.

## Commands

```bash
python3 -m unittest discover -s tests                         # all tests; they add src/ to sys.path themselves
PYTHONPATH=src python3 examples/systems_map.py                # build one example into docs/images/
for f in examples/*.py; do PYTHONPATH=src python3 "$f"; done  # rebuild every picture
pip install -e .                                               # optional: editable install instead of PYTHONPATH
python3 -m build                                               # sdist and wheel into dist/ (needs `pip install build`)
PYTHONPATH=src python3 -m open_diagram check examples/*.py examples/*.json examples/*.mmd   # the CLI, without installing
```

Rust, run inside `rust/` (needs Rust 1.100; `rust/rust-toolchain.toml` selects it):

```bash
cargo test --workspace --all-features --locked                                  # includes every picture, byte for byte
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings
cargo fmt --all --check
```

PNG output needs Chrome, Chromium or Edge; set `CHROME` to the binary if `find_chrome()` misses it. SVG output never
needs a browser. CI (`.github/workflows/test.yml`) runs the tests on Linux and Windows, Python 3.10 and 3.14;
`.github/workflows/rust.yml` runs the Rust checks on Linux and Windows, and `cargo audit` on pushes to `main`.

## Map

| Path | Role |
| --- | --- |
| `src/open_diagram/fonts.py` | `Face` (fontTools): glyph outlines, advance widths, GPOS pair kerning. `text_width`, `cap_height`, `wrap`, `fmt` |
| `src/open_diagram/svg.py` | `Canvas`: SVG primitives; `text()` emits outline paths with a `<title>` holding the string |
| `src/open_diagram/theme.py` | `Theme` (colors, statuses, tones, type sizes, spacing, 3D `lid`/`depth`), `Status`, `shade()` |
| `src/open_diagram/blocks.py` | `Block` base and `Resource`, `Tile`, `Tiles`, `Text`, `Card`, `Note`, `Graph`, `Row`, `Panel`; shared `_panel_frame` for panels and resource containers |
| `src/open_diagram/diagram.py` | `Diagram`: placement, `link`/`group`, routing, `_check()`, legend and header, `render()`, `save()` |
| `src/open_diagram/describe.py` | `describe(diagram)`: the plain-text description behind `Diagram.describe()` and the SVG `<desc>`; `details()` and `states()` for the interactive page |
| `src/open_diagram/page.py`, `page.html` | The interactive page (`save_html`, `render_html`, `--html`): `page.html` holds the page's layout, style and script, and `page.py` fills in the title, the state buttons and the tagged SVG from `render(tagged=True)` |
| `src/open_diagram/spec.py` | `from_spec(dict)` / `load_spec(path)`: JSON descriptions; `SpecError` names the place of every mistake |
| `src/open_diagram/mermaid.py` | `parse()` and `from_mermaid(text)`: Mermaid flowchart subset (listed in the module docstring) and its layered, banded layout |
| `src/open_diagram/cli.py` | The `open-diagram` command (`draw`, `check`, `describe`, `png`, `new`, `mcp`) and `load(path)` for .json, .mmd and .py |
| `src/open_diagram/catalog.py` | Where templates and icons live (`template_dir()`, `icon_dir()`), the template table read from `templates/README.md`, and `find_icon()`, which never returns a file outside the icon folders |
| `src/open_diagram/mcp_server.py` | The MCP server (`open-diagram mcp`, also `open-diagram-mcp`): tools `format_guide`, `check`, `draw`, `describe`, `template`; the MCP toolkit is imported only inside `create_server()` |
| `tests/test_mcp_server.py` | Helper tests (any Python) and protocol tests over memory and stdio (skipped when the MCP toolkit is missing) |
| `tests/test_release.py` | `pyproject.toml`, `__version__` and `server.json` name one version; the README carries the registry's `mcp-name` line |
| `server.json` | The MCP Registry listing (`io.github.lukendeasy/open-diagram`): apps run `uvx open-diagram mcp` |
| `src/open_diagram/render.py` | `find_chrome()`, `svg_to_png()` and `png_error()` (headless browser screenshot into a temporary file, optional Pillow crop; a failed run leaves an existing PNG alone and says why) |
| `src/open_diagram/fonts/` | Inter 4.1, four weights, under the SIL OFL (`OFL.txt`). Do not replace or subset without updating the license note |
| `examples/` | One script per example; each defines `build() -> Diagram` and saves to `docs/images/<name>` |
| `templates/` | JSON cloud templates, their icons in `assets/` with credits, and the template standard in `README.md`. Ships in the package as `open_diagram.templates` (see `pyproject.toml`) |
| `docs/` | The reference, one file per topic: `python.md`, `json.md`, `mermaid.md`, `cli.md`, `agents.md`, plus `comparison.md`. open-diagram.dev/docs.html is drawn from these files, `templates/README.md` and the fix table in `skills/open-diagram/SKILL.md` |
| `docs/images/` | Committed SVG and PNG output of the examples; the README and `docs/` embed them |
| `skills/open-diagram/SKILL.md` | Agent Skill for *using* the library; its fix table keys on problem-message wording |
| `action.yml` | The GitHub Action (composite): installs the package from the action's own checkout, then runs `open-diagram check` or `draw` |
| `.github/workflows/diagrams.yml` | Runs that action on this repo's examples (`uses: ./`) |
| `tests/test_open_diagram.py` | unittest suite; `EXAMPLES` lists every example that must build with zero problems |
| `tests/test_cloud.py` | Resource measurement/attachment, enclosure nesting/styles, template checks, and byte-identical existing SVGs |
| `rust/` | The Rust workspace: the `open-diagram` library crate, the `open-diagram-cli` crate (the `open-diagram` command) and the `open-diagram-mcp` crate (the MCP server). Its own map and rules are in `rust/AGENTS.md` |
| `docs/rust.md` | The Rust reference: install lines, how the command and server differ from Python's, and the library API |

## Python and Rust

The two versions must draw the same bytes from the same input.

- The Rust tests render every picture in `rust/crates/open-diagram/src/examples.rs` and compare it, byte for byte, with
  the committed `docs/images/<name>.svg`. A Python change that alters a picture fails the Rust tests until `rust/`
  draws the same picture.
- A change to a picture, a problem message, a JSON key, the Mermaid subset, a command or an MCP tool goes into `src/`
  and `rust/` in the same change. Python-only features stay Python-only: `.py` scripts and the `mcp` command.
- A crate publishes only files inside its own folder, so `rust/crates/open-diagram/` keeps copies of the fonts, the
  templates and their icons, `examples/email_delivery.json`, `release_cycle.json` and `signup_flow.mmd`, and
  `src/open_diagram/page.html`. The Rust tests fail when an example, template JSON or `page.html` copy differs from
  the root file. When you change one, copy it.
- Both test suites compare the interactive page of `systems_map` with the committed `docs/images/systems_map.html`.
  Rebuild it with `PYTHONPATH=src python3 examples/systems_map.py` after a change to the page or the tags.
- A new example picture needs a builder in `examples.rs` and an entry in `examples::pictures()`, as well as the
  Python script.

## Experimental Rattle port

Keep the opt-in port in `rattle/`. Its adapter uses the Python loader, font metrics, routing, block descriptions, and SVG drawing code. When any of these change, compare the same inputs in all three implementations using [rattle/README.md](rattle/README.md). Run `./rattle/verify` on isolated x86-64 Linux with trusted inputs only. Never run proof builds on untrusted pull requests. Report standalone AnTT checks, host tests, and Rattle build verdicts separately.

## How a build flows

1. `Block.measure(theme)` returns `(w, h)` computed from text widths. It never guesses.
2. `Diagram.add / right_of / below / stack / columns / rows` place blocks and return `Placed` records.
3. `Diagram.link` and `Diagram.group` record lines and shaded areas.
4. `render()`: `_route()` and `_shape()` compute line paths, `_check()` collects problems, everything is drawn,
   and a `Report(svg, width, height, min_text, problems, files)` comes back.
5. `save(path)` writes the SVG (and PNG), prints a one-line summary, then raises
   `LayoutError(problems, files)` when `strict=True` and problems exist. Files are written before it raises.
6. `save_html(path)` renders again with `tagged=True`, which wraps each block (`od-block`, with its box, states,
   name and details), line (`od-link`), line label (`od-label`) and group (`od-group`) in a `<g>`, and writes the
   page. A plain render writes no tags, so the committed pictures stay the same bytes.

## Invariants (do not break)

- **Measure, then draw.** `draw()` may receive more space than `measure()` asked for, never less. If it gets less,
  call `report(...)` with a named problem rather than clipping or shrinking text.
- **Everything drawn stays inside the measured box.** The 3D lid on panels and the raised faces on tiles are counted
  in `measure()`, so overlap and crossing checks see the whole shape. Any new decoration must do the same.
- **Text is drawn as outlines and measured from the font.** Use `text_width` / `wrap` / `Canvas.text`. Never
  estimate width from character counts, and never emit `<text>` elements.
- **Output is deterministic.** The same script must produce a byte-identical SVG (the example test asserts this).
  No timestamps, randomness, absolute paths or environment-dependent values in the SVG. Write SVG files with
  `newline="\n"` so Windows does not change line endings, and compare files as bytes in tests.
- **Problem messages are an API.** Agents act on them. Each message names parts by their labels and, where
  possible, says how to fix it. Keep these substrings stable: `overlap`, `px apart`, `crosses`, `sits on`,
  `needs N px`, `smallest text`, `group ... overlaps`, `groups ... overlap`, `sits on the title of group`, `facing away`,
  `graph: the label ... touches`, `graph: the labels ... touch`, `graph: the line ... runs through`. If you add or change one, update the fix table in `skills/open-diagram/SKILL.md`.
- **Existing layouts must not move.** New shapes and options are opt-in (`ring`, `panels`, `rows`, `start="auto"`,
  `routing="orthogonal"`, `routing="avoid"`); the
  `columns` layout and explicit sides behave exactly as before, and every committed picture must stay byte-identical
  unless a change is meant to alter it.
- **Colors come from `Theme`.** Blocks read colors from the theme (derived shades via `shade()` are fine). Do not
  hard-code hex values in blocks or the diagram code. The interactive page's own controls take their colors from
  `page.html`. Header text color is chosen by contrast in
  `Theme.header_colors()`; keep tones usable with either light or dark headers.
- **Minimum text size.** Nothing is drawn below `theme.min_text` (10 px); `Report.min_text` tracks the smallest.
- **Python 3.10+** (since 0.6.2, when the MCP toolkit joined the main install). Modules use
  `from __future__ import annotations`.
- **Dependencies.** Runtime depends on `fonttools` and `mcp` only; Pillow is optional (the `png` extra). Do not add
  others. The `mcp` extra is kept empty so install lines from before 0.6.2 still work.
- **Public API** is `__all__` in `src/open_diagram/__init__.py`. Changing it means updating the tables in `docs/python.md`.
- **JSON and Mermaid errors name the place** (`columns[1][0].tiles[2]`, `line 7`). Keep that when adding keys or syntax,
  and keep the key table in `docs/json.md` in step with `spec.py`.
- **`describe()` wording is relied on** by tests and by agents comparing a picture with a request: `->` for lines,
  `labeled "..."`, state words in parentheses, `[step N, state]` after panel titles.
- **MCP server rules.** Never print to stdout (it carries the protocol; wrap work in `redirect_stdout(sys.stderr)`
  and never call `Diagram.save()`, which prints). Accept JSON and Mermaid only, never Python. Write only inside the
  output folder (`safe_name()`). Read icons only from the built-in folder and `--icons` folders
  (`catalog.find_icon()`), never from a path in the diagram text. Keep the `GUIDE` example clean (a test draws it). The MCP toolkit is still imported
  only inside `create_server()`, so `import open_diagram` stays fast.
- **Easter egg:** `open-diagram --soundtrack` prints The Gathering Field's Spotify link and is hidden from `--help`.
  Keep it, and keep it hidden.

## Common changes

**Add a block.** Subclass `Block` in `blocks.py`. Implement `measure`, `draw`, `statuses()` (what the key should
list) and, if lines attach to it, `ports()`. Export it in `__init__.py`, add a row to the "Building blocks"
table in `docs/python.md`, and add a test.

**Add a layout check.** Add it to `Diagram._check()`. Write the message in plain words with the parts' labels and a
fix. Add a test that triggers it, and a row to the SKILL.md fix table.

**Change the default look** (`Theme` defaults, header, tiles, 3D). Rebuild every example, look at every PNG, and
commit the SVG and PNG files together with the code. All examples must still report `0 layout problem(s)`.

**Add an example.** One script in `examples/` with all words in lists at the top, a `build()` that returns the
`Diagram`, and a `__main__` block that saves to `docs/images/<name>`. Use an invented organization and say so in a
`Note`; never real company names, logos or data. Prefer technical subjects that show a different kind of diagram.
Add the name to `EXAMPLES` in the tests and a row to the README examples table.

**Add a template.** Follow "The standard" and "Add a template" in `templates/README.md`; `tests/test_cloud.py` checks
each rule it can. Templates are JSON, may name cloud services and use unmodified provider architecture icons, with
pinned provenance and license notices in `templates/assets/README.md`. Use fictional workloads, and commit the
SVG/PNG preview together with the JSON. Keep resource and
enclosure additions opt-in; existing example SVGs must remain byte-identical.
Enclosures with `style="panel"` reuse the original panel frame; measure their lid and full header band,
including nested containers. Keep section headings clear of connections in the template previews.

**Edit the README quick start.** It mirrors `examples/quickstart.py` line for line; change both.

## Releasing

1. Set the same version in `pyproject.toml`, `src/open_diagram/__init__.py` (`__version__`) and both `version`
   fields in `server.json` (`tests/test_release.py` checks), and update the `lukendeasy/open-diagram@vX.Y.Z` line in
   the GitHub Action example in `docs/cli.md`.
2. Make sure tests pass and every picture is rebuilt. If the MCP server or a setup line changed, test the apps in
   the "Tested with" table in `docs/agents.md` again and update the table.
3. Publish a GitHub release tagged `vX.Y.Z`. `.github/workflows/publish.yml` builds the package and uploads it to
   PyPI through trusted publishing (no token), then its `registry` job lists the version in the MCP Registry from
   `server.json`, signed in through GitHub (no token). The registry checks the `mcp-name` line in the README that
   PyPI shows, so keep that line. PyPI never accepts the same version twice; fix forward with a new patch version.
4. The release workflow publishes the Python package only. The Rust crates are not on crates.io; people install them
   from this repository with `cargo install --git`. Keep the version in the three `rust/crates/*/Cargo.toml` files,
   and in their path dependencies on `open-diagram`, the same as the Python version, and add an entry to
   `rust/CHANGELOG.md`.

## Done means

- `python3 -m unittest discover -s tests` passes.
- In `rust/`, `cargo test`, `cargo clippy -- -D warnings` and `cargo fmt --check` pass (full commands above).
- Every example builds with `0 layout problem(s)` and the committed pictures match the code.
- README, `docs/`, SKILL.md and this file still describe the code as it is.
