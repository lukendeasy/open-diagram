"""Exercise a subprocess, then compare diagrams with both released interfaces."""
from __future__ import annotations

import io
import itertools
import json
import random
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import diagram
from open_diagram import cli
from open_diagram.diagram import _separation

SEED = 74031


def equal(actual, expected, where):
    if actual != expected:
        raise AssertionError(f"{where}: {str(actual)[:500]} != {str(expected)[:500]}")


def reference(a, b, m):
    # Twice the center distance less the two full widths (or heights).
    # Avoid computing any directed edge difference from the implementation.
    horizontal = abs(2 * a[0] + a[2] - 2 * b[0] - b[2]) - a[2] - b[2]
    vertical = abs(2 * a[1] + a[3] - 2 * b[1] - b[3]) - a[3] - b[3]
    gap = max(horizontal, vertical) // 2
    return (1 if gap < 0 else 2 if gap < m else 0), gap


def trace(engine, boxes, m):
    fields = ["check", m, len(boxes), *itertools.chain.from_iterable(boxes), 0, 0]
    results = list(diagram.invoke(engine, fields))
    expected = []
    for i, j in itertools.combinations(range(len(boxes)), 2):
        a, b = boxes[i], boxes[j]
        kind, gap = reference(a, b, m)
        equal(reference(b, a, m), (kind, gap), "reference symmetry")
        equal(_separation(a, b), gap, "Python gap in ticks")
        expected.append(("pair", i, j, kind, gap))
    equal(results, expected, f"trace at minimum {m}")
    return len(results)


def geometry(engine):
    s = diagram.SCALE
    base = (0, 0, 10 * s, 10 * s)
    points = [
        base, (s, s, s, s), (10*s, 0, s, s), (10*s, 10*s, s, s),
        (9*s, 9*s, 2*s, 2*s), (-2*s, -2*s, s, s), (22*s, 22*s, s, s),
        (8*s, 26*s, s, s), (26*s, -3*s, s, s),
        (26*s - s//4, 0, s, s), (26*s + s//4, 0, s, s),
        (26*s - 1, 0, s, s), (26*s + 1, 0, s, s),
        (-2**31, -2**31, 1, 1), (2**31 - 2, 2**31 - 2, 1, 1),
        (-2**31, -2**31, 2**32 - 1, 2**32 - 1),
    ]
    checked = 0
    rng = random.Random(SEED)
    for m in (0, 1, 16*s, 2**32 - 1):
        for boxes in ([base, *points], [*reversed(points), base]):
            checked += trace(engine, boxes, m)
        generated = [(rng.randrange(-100*s, 100*s), rng.randrange(-100*s, 100*s),
                      rng.randrange(1, 80*s), rng.randrange(1, 80*s)) for _ in range(64)]
        checked += trace(engine, generated, m)
        checked += trace(engine, generated[::-1], m)
    print(f"seed {SEED}: {checked} ordered comparisons against center-distance reference")

    bad = [
        "check 0 1 0 0 0 1 0 0", "check 0 1 0 0 1 -1 0 0",
        "check -1 1 0 0 1 1 0 0", "check 0 1 2147483647 0 1 1 0 0",
        "check 0 1 -2147483649 0 1 1 0 0", "check 0 1 0.25 0 1 1 0 0",
        "check 0 1 0 0 1 1 0", "check 0 1 0 0 1 1 0 0 extra",
        "rows 1 0 0 1 2 2 1 2 2", "columns 1 1 1 1 0", "columns 1 0 0 1025",
    ]
    for data in bad:
        result = subprocess.run([engine], input=data, capture_output=True, text=True)
        equal(result.returncode, 2, data)
        if "invalid or missing" not in result.stderr:
            raise AssertionError(result)
    print(f"{len(bad)} malformed requests rejected")


def capture(fn, args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = fn([str(arg) for arg in args])
    return code, stdout.getvalue(), stderr.getvalue()


def compare(engine, rust, path, tmp):
    def adapter(args):
        return diagram.main(args, engine)

    def command(*args):
        p = subprocess.run([rust, *args], text=True, capture_output=True)
        return p.returncode, p.stdout, p.stderr

    checked = capture(cli.main, ["check", path])
    if checked[0] not in (0, 1):
        raise AssertionError((path, checked))
    equal(capture(adapter, ["check", path]), checked, path)
    equal(command("check", path), checked, path)
    described = capture(cli.main, ["describe", path])
    equal(described[0], 0, path)
    equal(capture(adapter, ["describe", path]), described, path)
    equal(command("describe", path), described, path)
    original = cli.load(str(path))
    tested = diagram.load(path, engine)
    equal([p.rect() for p in tested.placed], [p.rect() for p in original.placed], path)
    original_svg, report = original.render()
    expected_svg = original_svg.encode()
    equal(checked[0], int(bool(report.problems)), path)
    dest = tmp / "experimental.svg"
    equal(capture(adapter, ["draw", path, "-o", dest])[0], checked[0], path)
    equal(dest.read_bytes(), expected_svg, f"{path} SVG")
    dest.unlink()
    equal(command("draw", path, "--no-png", "-o", tmp / "rust")[0], checked[0], path)
    produced = tmp / "rust.svg"
    equal(produced.read_bytes(), expected_svg, f"{path} Rust SVG")
    produced.unlink()
    code, output, _ = capture(adapter, ["check", path, "--json"])
    equal(code, checked[0], path)
    data = json.loads(output)
    equal(data["problems"], report.problems, path)
    pairs = []
    for a, b in itertools.combinations(original.placed, 2):
        gap = _separation(a.rect(), b.rect())
        m = original.theme.min_gap
        pairs.append(dict(ids=[a.name, b.name], gap=gap, minimum=m,
                          kind="overlap" if gap < 0 else "too_close" if gap < m else "ok"))
    equal(data["pairs"], pairs, path)
    return len(report.problems)


def cases(tmp):
    yield ROOT / "examples/email_delivery.json"
    yield ROOT / "examples/signup_flow.mmd"
    yield from sorted((ROOT / "templates").glob("*.json"))
    yield from sorted((HERE / "fixtures").glob("*.json"))

    def write(name, spec):
        path = tmp / (name + ".json")
        path.write_text(json.dumps(spec))
        return path

    yield write("unicode", {"title": "Signal Ω", "rows": [{"title": "Mélange"}],
                            "note": {"title": "Sound", "lines": ["First line", "Another line"]}})
    vertical = tmp / "levels.mmd"
    vertical.write_text("flowchart TD; A[Upload] --> B[Convert]; B -.-> C[Store]:::planned\n")
    yield vertical
    mail = json.loads((ROOT / "examples/email_delivery.json").read_text())
    yield write("broken-mail", dict(mail, gap=15.75))
    panels = [{"title": name, "x": x, "y": y} for name, x, y in
              [("One", -220, -20), ("Two", 50, -20), ("Three", 340, -20)]]
    spec = dict(title="Signal path", panels=panels, links=[{"from": "One", "to": "Three"}])
    for style in ("curved", "orthogonal", "avoid"):
        yield write(style, dict(spec, routing=style))
    for option in ({"cross_ok": True}, {"via_y": -140}, {"start": "left"}, {"end": "right"},
                   {"label": "Through"}, {"routing": "avoid", "via_y": -150, "label": "Back"}):
        yield write("route", dict(spec, links=[dict(spec["links"][0], **option)]))
    groups = [{"label": "West", "members": ["One", "Two"]},
              {"label": "East", "members": ["Two", "Three"]},
              {"label": "All", "members": ["One", "Two", "Three"]},
              {"label": "Outer", "members": ["One", "Three"]}]
    yield write("groups", dict(spec, groups=groups))
    rng = random.Random(SEED)
    for layout in ("columns", "rows"):
        for align in ("top", "center", "bottom"):
            for minimum in (0, 16, 16.25):
                bands = [[{"title": f"Cell {i}-{j}", "width": rng.randrange(201, 280),
                           "tiles": ["Pulse"] * (j + 1)} for j in range(n)]
                         for i, n in enumerate([1, 3, 2, 3])]
                yield write("bands", {"title": "Signal", layout: bands, "valign": align,
                                      "theme": {"min_gap": minimum}, "gap": rng.choice([0, 15.75, 16, 16.25])})
    for _ in range(12):
        nodes = [{"title": f"Node {i}", "x": rng.randrange(-1500, 1500) / 4,
                  "y": rng.randrange(-600, 600) / 4} for i in range(7)]
        yield write("free", dict(title="Nodes", panels=nodes))


def rejected(engine, tmp):
    examples = [
        (ROOT / "examples/release_cycle.json", "diagram.ring"),
        (tmp / "unsafe.py", ".py"),
    ]
    for i, (extra, location) in enumerate([
        ({"gap": 0.1}, "gap"), ({"theme": {"min_gap": -1}}, "theme.min_gap"),
        ({"rows": [[{"title": "Bad", "width": 0}]]}, "rows[0][0].width"),
        ({"groups": [{"label": "A", "members": []}]}, "groups[0].members"),
        ({"rows": [[{"title": "Bad", "colour": "blue"}]]}, "rows[0][0]"),
        ({"links": [{"from": "A", "to": "missing"}]}, "links[0].to"),
    ]):
        path = tmp / f"invalid-{i}.json"
        path.write_text(json.dumps({"title": "Invalid", "rows": [{"title": "A"}], **extra}))
        examples.append((path, location))
    mmd = tmp / "style.mmd"
    mmd.write_text("graph TD\nA --> B\nstyle A fill:red\n")
    examples.append((mmd, "line 3"))
    for i, statement in enumerate(["A --> A", "A:::blue", "direction LR", "class ghost live",
                                   "subgraph Outer; subgraph Inner", "A-->B; click A"]):
        path = tmp / f"bad-{i}.mmd"
        path.write_text("flowchart TD\n" + statement)
        examples.append((path, "line 2"))
    for file, location in examples:
        result = capture(lambda args: diagram.main(args, engine), ["check", file])
        if result[0] != 2 or location not in result[2]:
            raise AssertionError((file, location, result))
    print(f"{len(examples)} unsupported or invalid diagrams rejected with location")


def run(engine, rust):
    geometry(engine)
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        rejected(engine, tmp)
        outcomes = {}
        for i, path in enumerate(cases(tmp), 1):
            outcomes[path.stem] = compare(engine, rust, path, tmp)
        for name, count in [("short", 1), ("exact", 0), ("email_delivery", 0),
                            ("curved", 1), ("orthogonal", 1), ("avoid", 0)]:
            equal(outcomes[name], count, name)
        if not outcomes["broken-mail"]:
            raise AssertionError("broken email layout passed")
        print(f"{i} diagram cases: positions, checks, exit codes, descriptions, and SVG bytes agree")
        print(f"email_delivery: 0 problems, broken-mail: {outcomes['broken-mail']}")


if __name__ == "__main__":
    run(diagram.ENGINE, Path(sys.argv[1]))
