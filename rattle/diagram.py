#!/usr/bin/env python3
"""Adapt trusted Open Diagram inputs to the measured-scene executable."""
from __future__ import annotations

import argparse
import itertools
import json
import math
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))

from open_diagram.describe import _block, _name, _placed
from open_diagram.diagram import SIDES, Diagram
from open_diagram.mermaid import _EDGE, _LABELED, _node, _split_outside, from_mermaid
from open_diagram.spec import default_icons, from_spec
from open_diagram.theme import Theme

SCALE = 16384
OFFSET = 2**31
ENGINE = HERE / "bazel-bin/cli/diagram"


def ticks(value, where, *, position=False, size=False):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)) or not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number")
    if abs(value) > 2 * OFFSET or (value != 0 and abs(value) < 1 / SCALE):
        raise ValueError(f"{where}: {value} is outside the fixed-point grid")
    numerator, denominator = value.as_integer_ratio()
    n, rem = divmod(numerator * SCALE, denominator)
    if rem:
        raise ValueError(f"{where}: {value} is off the 1/{SCALE} px grid")
    if position and not -OFFSET <= n < OFFSET:
        raise ValueError(f"{where}: position exceeds signed 32-bit ticks")
    if not position and not int(size) <= n < 2 * OFFSET:
        raise ValueError(f"{where}: expected {'positive' if size else 'nonnegative'} 32-bit ticks")
    return n


def rectangle(r, where):
    x, y, w, h = r
    left = ticks(x, where + ".x", position=True)
    top = ticks(y, where + ".y", position=True)
    width = ticks(w, where + ".width", size=True)
    height = ticks(h, where + ".height", size=True)
    if left + width >= OFFSET or top + height >= OFFSET:
        raise ValueError(f"{where}: right or bottom exceeds signed 32-bit ticks")
    return left, top, width, height


def request(engine, fields):
    stream = " ".join(map(str, fields)) + "\n"
    result = subprocess.run([engine], input=stream, text=True, capture_output=True)
    if result.returncode:
        raise ValueError(f"{fields[0]}: engine exited {result.returncode} {result.stderr.strip()}")
    if result.stdout.splitlines()[-1:] != ["end"] or not result.stdout.endswith("\n"):
        raise ValueError(f"{fields[0]}: incomplete engine output")
    return result.stdout.removesuffix("end\n")


def invoke(engine, fields):
    for record in request(engine, fields).splitlines():
        tag, *values = record.split()
        yield (tag, *map(int, values))


def place(engine, d, spec, layout):
    theme = d.theme
    inner = "col_gap" if layout == "rows" else "row_gap"
    mode = ("top", "center", "bottom").index(spec.get("valign", "center"))
    gap = spec.get("gap")
    cross = spec.get(inner)
    fields = [layout, mode, ticks(theme.col_gap if gap is None else gap, "gap"),
              ticks(getattr(theme, inner) if cross is None else cross, inner), len(spec[layout])]
    items = iter(d.placed)
    for i, band in enumerate(spec[layout]):
        count = len(band) if isinstance(band, list) else 1
        fields.append(count)
        for j in range(count):
            w, h = next(items).block.measure(theme)
            where = f"{layout}[{i}][{j}]"
            fields.extend([ticks(w, where + ".width", size=True), ticks(h, where + ".height", size=True)])
    for p, record in zip(d.placed, invoke(engine, fields), strict=True):
        if record[0] != "box" or len(record) != 5:
            raise ValueError(f"{layout}: bad position record")
        p.x, p.y, p.w, p.h = (v / SCALE for v in record[1:])


def scene(d):
    fields = ["check", ticks(d.theme.min_gap, "theme.min_gap"), len(d.placed)]
    indices = {p: i for i, p in enumerate(d.placed)}
    for i, p in enumerate(d.placed):
        fields.extend(rectangle(p.rect(), f"blocks[{i}] ({p.name})"))
    fields.append(len(d.groups))
    for i, g in enumerate(d.groups):
        fields.extend(rectangle(g.rect, f"groups[{i}] ({g.label})"))
        fields.extend(d._group_title_box(g))
        fields.append(len(g.members))
        fields.extend(indices[p] for p in g.members)
    fields.append(len(d.links))
    for line in d.links:
        via = line.via_x is not None or line.via_y is not None
        fields.extend([indices[line.a], indices[line.b], int(via), int(line.cross_ok),
                       *SIDES[line.start], *SIDES[line.end], *line.start_pt, *line.tip, len(line.samples)])
        for point in line.samples:
            fields.extend(point)
        fields.append(int(bool(line.label)))
        if line.label:
            fields.extend(d._label_box(line))
    return fields


def message(d, tag, i, j):
    if tag == "unrelated":
        return (f"group '{d.groups[i].label}' overlaps '{d.placed[j].name}', which is not in it; "
                "add it to the group or move it")
    if tag == "groups":
        return f"groups '{d.groups[i].label}' and '{d.groups[j].label}' overlap"
    line = d.links[i]
    name = f"line '{line.a.name}' -> '{line.b.name}'"
    fix = "use start='auto' and end='auto', other sides, or a lane (via_x/via_y)"
    if tag == "leaves":
        return (f"{name} leaves '{line.a.name}' from its {line.start} side, facing away from "
                f"'{line.b.name}'; {fix}")
    if tag == "enters":
        return (f"{name} enters '{line.b.name}' from its {line.end} side, facing away from "
                f"'{line.a.name}'; {fix}")
    if tag == "crosses":
        return (f"{name} crosses '{d.placed[j].name}'; route it with via_x/via_y, move a block, "
                "or pass cross_ok=True")
    if tag == "label":
        return f"the label '{line.label}' on {name} sits on '{d.placed[j].name}'"
    if tag == "title":
        return (f"the label '{line.label}' on {name} sits on the title of group "
                f"'{d.groups[j].label}'; move the label's line, or the group")
    raise ValueError(f"unknown diagnostic {tag!r}")


def token(value):
    return "x" + (value or "").encode("utf-8").hex()


def description(d):
    t = d.theme
    indices = {p: i for i, p in enumerate(d.placed)}
    used = {state for p in d.placed for state in p.block.statuses()}
    states = [s.label for k, s in t.statuses.items() if k in used or k == "live" and "" in used]
    fields = ["describe", token(d.title), token(d.subtitle), token(", ".join(states))]
    kinds = [k for k in t.link_labels if any(line.kind == k for line in d.links)]
    fields.append(len(kinds))
    for k in kinds:
        default = "dotted" if k == "planned" else "solid"
        styles = dict.fromkeys((line.dash or default).capitalize() for line in d.links if line.kind == k)
        fields.extend([token("/".join(styles)), token(t.link_labels[k].lower())])
    steps = ""
    if d.steps:
        owners = {}
        for p in d.placed:
            owners.setdefault(getattr(p.block, "step", None), _name(p))
        parts = [f"{n}. {text}" + (f" ({owners[n]})" if n in owners else "") for n, text in d.steps]
        steps = d.steps_label + ": " + "; ".join(parts) + "."
    fields.extend([token(steps), len(d.placed)])
    for p in d.placed:
        fields.extend([p.x, p.y, token(_name(p)), token(_placed(t, p))])
    fields.append(len(d.groups))
    for group in d.groups:
        fields.extend([token(group.label), token(group.sub), len(group.members)])
        fields.extend(indices[p] for p in group.members)
    fields.append(len(d.links))
    for line in d.links:
        planned = t.link_labels["planned"].lower() if line.kind == "planned" else ""
        fields.extend([indices[line.a], indices[line.b], token(planned), token(line.label), token(line.dash)])
    fields.append(token(_block(t, d.note) if d.note else ""))
    return fields


class CheckedDiagram(Diagram):
    """Use the existing drawing pipeline with a per-instance replacement for its check step."""

    def __init__(self, source, engine):
        # Preserve object identity for link endpoints, group members, and row IDs.
        self.__dict__.update(vars(source))
        self.engine = engine
        self.pairs = []

    def describe(self):
        return request(self.engine, description(self)).removesuffix("\n")

    def _check(self):
        problems = list(self._early)
        self.pairs.clear()
        results = invoke(self.engine, scene(self))
        for i, j in itertools.combinations(range(len(self.placed)), 2):
            row = next(results, ())
            if len(row) != 5 or row[:3] != ("pair", i, j) or row[3] not in (0, 1, 2):
                raise ValueError(f"invalid pair trace at ({i}, {j})")
            a, b = self.placed[i].name, self.placed[j].name
            kind, gap = row[3], row[4] / SCALE
            self.pairs.append(dict(ids=[a, b], kind=("ok", "overlap", "too_close")[kind],
                                   gap=gap, minimum=self.theme.min_gap))
            if kind == 1:
                problems.append(f"'{a}' and '{b}' overlap; move one (right_of() and below() keep a gap)")
            elif kind == 2:
                problems.append(f"'{a}' and '{b}' are only {gap:.0f} px apart (minimum {self.theme.min_gap:.0f})")
        for tag, i, j in results:
            problems.append(message(self, tag, i, j))
        return problems


def validate(spec):
    if not isinstance(spec, dict):
        raise ValueError("diagram: expected a JSON object")
    if "ring" in spec:
        raise ValueError("diagram.ring: trigonometric positions are outside the fixed-point layout")
    for key in ("gap", "col_gap", "row_gap"):
        if spec.get(key) is not None:
            ticks(spec[key], key)
    for key in ("panels", "resources", "rows", "columns"):
        for i, band in enumerate(spec.get(key, [])):
            for j, obj in enumerate(band if isinstance(band, list) else [band]):
                if not isinstance(obj, dict):
                    continue
                where = f"{key}[{i}]" + (f"[{j}]" if key in ("rows", "columns") else "")
                for attr in ("x", "y", "width", "icon_size", "max_width"):
                    if attr in obj:
                        pos = attr in ("x", "y")
                        ticks(obj[attr], f"{where}.{attr}", position=pos, size=not pos)
    for i, group in enumerate(spec.get("groups", [])):
        if isinstance(group, dict) and not group.get("members"):
            raise ValueError(f"groups[{i}].members: expected at least one block")
    theme = spec.get("theme")
    if isinstance(theme, dict):
        for key in ("min_gap", "col_gap", "row_gap"):
            if key in theme:
                ticks(theme[key], f"theme.{key}")


def validate_mermaid(text):
    # Reject constructs the shared importer would silently omit, even
    # after a semicolon. Keep its quoting, comments, and edge grammar.
    states = Theme().statuses
    group = False
    metadata = False
    classes = {}
    nodes = set()
    for i, line in enumerate(text.splitlines(), 1):
        def reject(what):
            raise ValueError(f"line {i}: unsupported Mermaid {what}")

        if line.strip() == "---" and (i == 1 or metadata):
            metadata = not metadata
            continue
        if metadata:
            key = line.partition(":")[0].strip().lower()
            if key and key not in ("title", "config", "flowchart", "curve"):
                reject(key)
            continue
        if line.lstrip().startswith("%%{") and "curve" not in line:
            reject("directive")
        raw = _split_outside(line, "%%", 1)[0]
        for stmt in _split_outside(raw, ";"):
            stmt = stmt.strip()
            if not stmt:
                continue
            word = stmt.split()[0].lower()
            if word in ("flowchart", "graph"):
                continue
            if word in ("classdef", "style", "linkstyle", "click", "direction") and not _EDGE.search(stmt):
                reject(word)
            if word == "subgraph":
                if group:
                    reject("nested subgraph")
                group = True
                continue
            if word == "end":
                group = False
                continue
            if word == "class" and not _EDGE.search(stmt):
                parts = stmt.split()
                if len(parts) != 3 or parts[2] not in states:
                    reject(stmt)
                for name in parts[1].split(","):
                    classes[name] = i
                continue
            for pattern, replacement in _LABELED:
                stmt = pattern.sub(replacement, stmt)
            pieces = _EDGE.split(stmt)
            previous = set()
            for cell in pieces[::3]:
                current = set()
                for part in cell.split("&"):
                    name, _, state = _node(part, i)
                    if state and state not in states:
                        reject("class " + state)
                    if name in previous:
                        reject("self-link " + name)
                    current.add(name)
                nodes.update(current)
                previous = current
    for name, line in classes.items():
        if name not in nodes:
            raise ValueError(f"line {line}: class refers to missing node {name}")


def load(path, engine):
    ext = path.suffix.lower()
    if ext not in (".json", ".mmd", ".mermaid"):
        raise ValueError(f"{path.name}: unsupported file type, use JSON or Mermaid")
    text = path.read_text(encoding="utf-8")
    if ext == ".json":
        # Check source decimals before conversion to the renderer's binary64.
        validate(json.loads(text, parse_float=Decimal))
        spec = json.loads(text)
        d = from_spec(spec, icons=[str(path.resolve().parent), *default_icons()])
        for layout in ("rows", "columns"):
            if layout in spec:
                place(engine, d, spec, layout)
    else:
        validate_mermaid(text)
        d = from_mermaid(text)
    for i, block in enumerate(d.placed):
        rectangle(block.rect(), f"blocks[{i}] ({block.name})")
    return CheckedDiagram(d, engine)


def main(argv=None, engine=ENGINE):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "draw", "describe"])
    parser.add_argument("file", type=Path)
    parser.add_argument("-o", "--out", type=Path, help="SVG destination for draw")
    parser.add_argument("--json", action="store_true", help="include exact signed pair gaps in check output")
    args = parser.parse_args(argv)
    if (args.out and args.command != "draw") or (args.json and args.command != "check"):
        parser.error("-o applies to draw and --json applies to check")
    try:
        d = load(args.file, engine)
        if args.command == "describe":
            print(d.describe())
            return 0
        svg, report = d.render()
        if args.command == "draw":
            target = args.out or args.file.with_suffix(".svg")
            if target.suffix.lower() != ".svg" or target.resolve() == args.file.resolve():
                raise ValueError("draw: use a separate .svg output path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(svg.encode())
        if args.json:
            print(json.dumps(dict(pairs=d.pairs, problems=report.problems), ensure_ascii=False))
        else:
            print(f"{args.file}: {len(report.problems)} layout problem(s)")
            for issue in report.problems:
                print(f"  - {issue}")
        return int(bool(report.problems))
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError) as error:
        print(f"error: {args.file}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
