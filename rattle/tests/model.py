#!/usr/bin/env python3
"""Check the model and two deliberate errors independently of the compiler."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GEOMETRY = Path(__file__).resolve().parents[1] / "geometry"


def run(checker, library):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "antt-project.json").write_text(json.dumps({
            "name": "Rattle",
            "mounts": {"std": str(library), "native": str(library / "native")},
            "native-extensions": ["nat"],
        }))
        pkg = work / "src/geometry"
        pkg.mkdir(parents=True)
        (work / "src/Lib.antt").write_text("pub mod geometry\n")
        (work / "src/geometry.antt").write_text("pub mod specs\npub mod Rules\n")
        specs = pkg / "specs.antt"
        rules = pkg / "Rules.antt"
        shutil.copyfile(GEOMETRY / "specs/Lib.antt", specs)
        shutil.copyfile(GEOMETRY / "proofs/Rules.antt", rules)
        command = [checker, "check", "--no-cache", "src"]
        subprocess.run(command, check=True, cwd=work)
        for file, old, new, claim in [
            (rules, "ltb (b.0 - a.2) m", "ltb (b.0 - a.2) (m + 1)", "positive-minimum"),
            (specs, "ltb g (bias + m)", "leb g (bias + m)", "equality-passes"),
        ]:
            original = file.read_text()
            if original.count(old) != 1:
                raise RuntimeError(f"mutation site changed: {old}")
            file.write_text(original.replace(old, new))
            result = subprocess.run(command, cwd=work, text=True, capture_output=True)
            log = result.stdout + result.stderr
            if result.returncode != 1 or f"NoProofFound: in `{claim}`" not in log:
                raise RuntimeError(f"expected a proof failure for {claim}\n{log}")
            print(f"AnTT rejected {new} in {claim}", flush=True)
            file.write_text(original)
        subprocess.run(command, check=True, cwd=work)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: model.py PATH_TO_ANTT PATH_TO_ANTT_LIB")
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
