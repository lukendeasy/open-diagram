#!/usr/bin/env python3
"""Exercise the same algorithm bodies with rustc. No Rattle verdict is produced."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import diagram


def build(work):
    print("Host test only (rustc). No Rattle verification.", file=sys.stderr)
    source = ROOT / "geometry/src/lib.rt"
    library = work / "geometry.rs"
    # Rattle-only lines in this library are single-line contracts and attributes.
    lines = [s for s in source.read_text().splitlines()
             if not s.strip().startswith(("#![targets(", "#[total]", "ensures {"))]
    library.write_text("\n".join(lines) + "\n")
    cli = work / "cli"
    shutil.copytree(ROOT / "cli/src", cli)
    main = cli / "main.rt"
    main.write_text(main.read_text().removeprefix("#![dialect(Rust)]\n"))
    compiler = ["rustc", "--edition=2024", "-Dwarnings", "-C", "overflow-checks=yes"]
    rlib = work / "libgeometry.rlib"
    subprocess.run([*compiler, "--crate-type=rlib", library, "-o", rlib], check=True)
    binary = work / "host-test"
    subprocess.run([*compiler, main, "--extern", f"geometry={rlib}", "-o", binary], check=True)
    return binary


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        executable = build(Path(tmp))
        if sys.argv[1:2] == ["test"]:
            from compare import run
            run(executable, Path(sys.argv[2]))
        else:
            sys.exit(diagram.main(sys.argv[1:], executable))
