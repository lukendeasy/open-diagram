# Experimental Open Diagram for Rattle

**Build status** — The standalone AnTT model checks. The algorithm bodies also run in a Rust host test. The Rattle library and executable still need their first proof-enabled Linux build. Treat this as work in progress.

## Try the boundary on a development machine

From the repository root, use Python 3.10 or later with the project dependencies installed and Rust 1.100 or later. The host test builds a temporary executable with `rustc` from the CLI and the geometry function bodies. It omits Rattle annotations, prints a notice, and never installs a binary or substitutes one for a Rattle build.

```sh
python3 rattle/tests/host.py check rattle/fixtures/short.json --json
python3 rattle/tests/host.py check rattle/fixtures/exact.json --json
python3 rattle/tests/host.py draw examples/email_delivery.json -o out/email.svg
python3 rattle/tests/host.py describe rattle/fixtures/rows.json
```

The first command exits 1. The measured gap between Mix and Encode is 15.75 px. The existing human-readable warning rounds that number to 16. The JSON keeps the exact value and calls the pair `too_close`. Changing only `gap` to 16 makes the second command exit 0. Both fixtures keep the same two blocks and link.

## Build and check on Linux

Use an isolated, trusted x86-64 Linux machine with AVX2, 32 GiB of RAM for bootstrap, Bash 4.4+, GNU coreutils 8.31+, GCC, Git, rustup, and Bazelisk installed as `bazel`. Allow several hours and space for the compiler and Bazel caches. Activate the normal Python development environment. Install the Rust workspace toolchain with Clippy and rustfmt. See [Anthropic's build instructions](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md).

```sh
./rattle/verify
```

The script fetches Anthropic revision `3237c1496bb7566637d2bacf51c67d8c984d4e56` into the user cache. To reuse a trusted checkout and its bootstrap outputs, set `RATTLE_SRC` to the checkout root containing both `antt/` and `rattle/`. The ignored `rattle/.toolchain` symlink supplies the external Bazel module. Keep that checkout outside this repository. Only run the script with trusted sources, build configuration, and caches. Never use it on an untrusted pull request.

The script checks the upstream `cat` program, the standalone model, both developer targets, and the normal library and binary builds. It changes the classifier's strict comparison to `<=` in a temporary copy and requires a failed return-value proof. It then rebuilds the original and runs the Python, Rust, and executable comparison tests. Read the log and inspect any reported assumptions. A syntax error, an unrelated failed goal, or a successful developer target cannot establish this result.

After the normal build succeeds, run the adapter from the repository root.

```sh
python3 rattle/diagram.py check examples/email_delivery.json
python3 rattle/diagram.py check rattle/fixtures/short.json --json
python3 rattle/diagram.py check rattle/fixtures/exact.json --json
python3 rattle/diagram.py draw rattle/fixtures/rows.json -o out/rows.svg
python3 rattle/diagram.py describe examples/signup_flow.mmd
```

`check` and `draw` exit 0 for a clean layout, 1 for layout problems, and 2 for an input or engine error. A layout problem still leaves the requested SVG. `describe` returns the description without checking for layout problems. The adapter calls a separate executable over standard input and output. There is no foreign function interface or host fallback.

## What runs where

| Stage | Implementation |
| --- | --- |
| Box placement | The Rattle CLI computes JSON rows and columns from measured sizes, including shared widths, alignment, and gaps. Python parses the spec, initially lays it out to resolve links and lanes, and replaces those grid positions with the engine's results before rendering. Explicit positions and Mermaid layering come from Python. |
| Box and group checks | The Rattle geometry library computes signed separation, pair classification, containment, group conflicts, and the unrelated-member check. The CLI validates extents, enumerates groups, and returns pair IDs in input order. |
| Links and labels | Python chooses ports, routes, samples, and label positions. The CLI checks facing, sampled crossings, and intersections with labels and group titles. Explicit routes and `cross_ok` keep their existing meanings. |
| Output | Python supplies measured Inter outlines, block text, state names, colors, and SVG drawing. The CLI orders blocks and assembles the description, including groups and links. Python formats problem messages and retains sizing, graph, and minimum-text warnings from drawing. |
| Outside the port | Rings, off-grid boxes, Python input scripts, PNG, HTML, MCP, arbitrary Mermaid styling, nested Mermaid groups, and self-links. The existing Python and Rust commands remain available separately. |

The CLI uses Rattle's [Rust dialect](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/dialect/README.md) for parsing and presentation. [The geometry library](geometry/src/lib.rt) uses plain Rattle with total functions and return contracts. The CLI uses the shared [JSON](../docs/json.md) and [Mermaid](../docs/mermaid.md) conventions, including ordinary box shapes and one-way arrows for the Mermaid variants described there. It rejects unsupported styling directives and unknown state classes with a line number.

## What the proofs say

Read [the specification](geometry/specs/Lib.antt) and [the lemmas](geometry/proofs/Rules.antt) together. A rectangle has left, top, right, and bottom edges. Its width and height must be positive. One tick is 1/16,384 px. Endpoints fit signed 32-bit ticks, from −131,072 px up to but excluding 131,072 px. Gaps for placement and the minimum use unsigned 32-bit ticks. The adapter rejects off-grid geometry and the engine rejects a center falling on half a tick. A scene allows up to 1,024 boxes and 1,024 groups.

The engine translates endpoints by 2³¹ and adds 2³² before subtracting edges in a 64-bit word. Subtracting that second bias recovers the signed gap. The largest of the four directed edge differences determines separation. A diagonal with two 12 px gaps still has a 12 px gap.

- `directed` proves the biased subtraction is exact and bounded. `below-iff` and `clear-iff` connect the maximum to four independent edge comparisons.
- `overlap-iff`, `close-iff`, and `pass-iff` work both ways. Negative means overlap. Touching gives zero. A nonnegative gap strictly below the minimum is too close. Equality passes, including at zero.
- `contains-iff`, `conflict-iff`, and `unrelated-iff` allow coincident boundaries, exclude nested group pairs, and distinguish members from unrelated blocks.
- `exactly-once` and `ordered-pairs` cover the model's complete trace for consecutively numbered boxes. Every earlier/later pair occurs once in lexicographic order, even for identical boxes. The adapter checks trace completeness and exposes passing pairs too.

**Proof boundary** — Standalone AnTT checks these mathematical definitions. The connection to the compiled functions depends on Rattle accepting their contracts and the linked executable. No such verdict has been observed here. Parsing, coordinate conversion, membership construction, placement, routing, floating-point link checks, diagnosis formatting, and rendering have no functional correctness proof here. Neither existing renderer is verified. The upstream [threat model](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md) explains the trusted compiler, AnTT, caches, system assumptions, and known limitations.

## Reproduce the local evidence

Use the same upstream revision. Set `ANTT` to a built checker and `RATTLE_SRC` to the upstream checkout. From this repository's root run the following commands.

```sh
python3 rattle/tests/model.py "$ANTT" "$RATTLE_SRC/antt/lib"
python3 rattle/tests/syntax.py "$ANTT" "$RATTLE_SRC"
export CARGO_TARGET_DIR="$(mktemp -d)"
(cd rust && cargo build --locked -p open-diagram-cli)
python3 rattle/tests/host.py test "$CARGO_TARGET_DIR/debug/open-diagram"
```

On macOS arm64, AnTT accepted 35 declarations with no holes or rejections using `check --no-cache src` with native natural numbers. It rejected a one-tick error in the positive-minimum experiment and rejected `<=` in the model at `equality-passes`. The restored model passed. This is a proof failure about a changed rule. The 15.75 px example instead exercises a correct rule on a bad layout.

The reference grammar parsed the five source files and rejected a deliberately malformed function. That checks syntax only. It does not check types, contracts, or compiler-generated proof obligations.

The Rust host run used seed 74031. It checked 17,216 pair decisions against a separate center-distance calculation, rejected 11 malformed requests and 15 unsupported or invalid diagrams, and matched Python and Rust on 52 diagram cases. Checks compared Python positions, the two existing commands' messages, exit codes, descriptions, and SVG bytes. The email example passed. Setting its gap to 15.75 produced five problems. The ring example was an expected rejection.

When extending the port, add a shared case to [the comparison suite](tests/compare.py), update the domain and contracts together, and run the full Linux command. Keep the developer targets for feedback only. Never infer a program verdict from the host tests or the model.
