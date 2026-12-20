#!/usr/bin/env python3
"""Evaluate the upstream reference grammar. This checks syntax only."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]

# The reference grammar reads a function's body separately from its header.
PROBE = """from Rattle.syntax.specs.Grammar use file, body
from Rattle.syntax.specs.Ast use Ast, Sort
from Prim.Native.Nat use ℕ
from std.List use List, [], ◌∷◌, ◌++◌
from std.Bool use Bool, true, false, ◌&&◌
from std.Option use some, none

abbrev valid : {s : Sort} → Ast s → Bool
valid (Ast.function_item _ _ _ _ _ _ _ (some input)) = elim (body input) [ some _ ↦ true | none ↦ false ]
valid (Ast.impl_item _ _ _ _ _ _ members) = valid members
valid (Ast.declared _ _ _ what) = valid what
valid (Ast.cons first rest) = valid first && valid rest
valid _ = true

abbrev accept : List ℕ → Bool
accept src = elim (file src) [ some items ↦ valid items | none ↦ false ]

parsed : Bool
parsed = accept (
"""


def run(checker, upstream):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "src").mkdir()
        (work / "antt-project.json").write_text(json.dumps({
            "name": "SyntaxCheck",
            "mounts": {"Rattle.syntax.specs": str(upstream / "rattle/reference/mounts/syntax"),
                       "std": str(upstream / "antt/lib")},
            "native-extensions": ["nat", "char", "string"],
        }))

        def parse(data):
            chunks = ["[ " + ", ".join(map(str, data[i:i+60])) + " ]" for i in range(0, len(data), 60)]
            (work / "src/Lib.antt").write_text(PROBE + "    " + " ++\n    ".join(chunks) + ")\n")
            result = subprocess.run([checker, "nf", "--no-cache", "src/Lib.antt", "parsed"],
                                    cwd=work, text=True, stdout=subprocess.PIPE, check=True)
            return result.stdout.strip()

        if parse(b"fn broken() { let x = ; }") != "false":
            raise RuntimeError("reference syntax check missed an invalid function body")
        sources = sorted(HERE.glob("*/src/**/*.r[ts]"))
        if not sources:
            raise RuntimeError("no source files found")
        for source in sources:
            if parse(source.read_bytes()) != "true":
                raise RuntimeError(f"reference grammar refused {source.name}")
            print("Parsed", source.relative_to(HERE))


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
