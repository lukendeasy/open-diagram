# Changelog

Versions up to 0.6.3 were published from Orrae-Labs/open-diagram-rs as the `open-diagram-rs`, `open-diagram-rs-cli` and `open-diagram-rs-mcp` crates.

## Unreleased

- `Diagram::rows` and JSON `rows` place aligned levels from top to bottom. JSON links can use left and right lanes. The `avoid` routing option tries right-angle paths around intervening blocks.

- The Rust code moved into lukendeasy/open-diagram, beside the Python package, under `rust/`. Its history came with it.
- The crates are renamed `open-diagram`, `open-diagram-cli` and `open-diagram-mcp`, and the library is imported as `open_diagram`. The commands are `open-diagram` and `open-diagram-mcp`, the same names the Python package installs.
- The MCP server reads `OPEN_DIAGRAM_OUT`, `OPEN_DIAGRAM_ICONS` and `OPEN_DIAGRAM_SKILLS`, writes to `./open-diagram` by default, reports its name as `open-diagram`, and offers the skill in `skills/open-diagram`.
- `serde_json` is now 1.0.157 or later and `serde` 1.0.230. This fixes RUSTSEC-2026-0650, where parsing a deeply nested JSON value could overflow the stack, and RUSTSEC-2026-0649 and RUSTSEC-2026-0659. TJ Challstrom found them in Orrae-Labs/open-diagram-rs PR 21.
- The tests compare every picture with the root `docs/images`, the same files the Python tests check. A new test fails when a template the crate carries differs from the one in the root `templates/` folder.
- `Diagram::save_html` and `render_html`, `--html` on `open-diagram draw`, and `html` on the MCP `draw` tool write an interactive page: drag to move, zoom, and point at or click a box or a line to light up what it connects to. It is the same page, byte for byte, as the Python package writes. `render_tagged` returns the SVG it holds.

## 0.6.3

This release comes before open-diagram has a 0.6.3. It has every open-diagram change up to 3d281382eeae250069fdd19e6b72546cc2d95834, which is everything open-diagram 0.6.2 has, plus the fixes made after it. If open-diagram's own 0.6.3 adds more, those changes ship in a later version here.

- A quoted Mermaid label or line label can hold `;` and `%%`. `a["a;b"] --> b` and `a -->|"x; y"| b` used to be cut at the separator and reported as unreadable. Outside quotes, `;` still separates statements and `%%` still starts a comment. Ported from open-diagram e99256ae9bfce8def8df11ed361cbe861b5ad2e8.
- The GitHub Action example in `docs/cli.md` kept `states.json` inside the folder its `*.json` pattern reads, so the run stopped with `unknown key(s)`. The example now keeps it outside, and the page says every name in a states file must be in each diagram. Ported from open-diagram 3d281382eeae250069fdd19e6b72546cc2d95834, as are the next three entries.
- The agent skill and the MCP server's guide list the specific layout problems first, so `sits on the title of group` and `group ... overlaps` no longer match the general rows. They gain rows for `groups ... overlap` and `graph: the labels ... touch`.
- `docs/json.md` and the agent skill describe `legend` and `theme.link_labels`.
- The comparison table has corrected entries for Mermaid, D2 and archify.
- The skills carry `license: MIT`. Ported from open-diagram d40f02f65fd0bca697efbfa6ed660f279d8b5087.
- The README links the server's MCP listing.

## 0.6.2

The version number jumps from 0.1.0 to 0.6.2. From here on, a version has the features of the open-diagram release with the same number.

This release does not yet have one fix in open-diagram 0.6.2: quoted Mermaid labels that hold `;` or `%%` (e99256ae9bfce8def8df11ed361cbe861b5ad2e8). It is listed under Unreleased.

- Lines can be drawn as straight runs that meet at right angles. Set `"routing": "orthogonal"` at the top of a JSON file, or on one link. In Rust, use `Diagram::routing("orthogonal")` or `LinkSpec::routing`. A Mermaid flowchart whose `curve` is `step`, `stepBefore` or `stepAfter` gets right angles too. Lines that share a gap get their own tracks, ordered to avoid crossing each other. The default is still curved, so existing pictures don't change. Ported from open-diagram bd276519b62301fcf76d91aacab95c30eff4a925.
- `from_mermaid_with` reads a Mermaid flowchart with a given routing. `from_mermaid` keeps its 0.1.0 signature.
- Mermaid `RL` and `BT` flowcharts are laid out in reverse step order instead of being mirrored afterwards, so the space above a group's title stays on the side where the group starts. Ported from open-diagram 49982c0b93766aec4c2483da24afbda18e60c239.
- `base64` is now 0.23. The SVG output is unchanged.
- The README and the guides under `docs/` were rewritten. Release steps moved to `docs/releasing.md`.

## 0.1.0

The first crates.io release of the Rust tree. It was published without a git tag.

- `open-diagram-rs` measures every label from the bundled Inter fonts and writes a deterministic SVG.
- `open-diagram-rs-cli` is the `open-diagram-rs` command. It reads JSON and Mermaid.
- `open-diagram-rs-mcp` is the stdio MCP server. Its tools are `format_guide`, `template`, `check`, `describe`, and `draw`.
