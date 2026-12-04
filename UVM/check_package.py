#!/usr/bin/env python3
"""Validate packaged UVM source provenance and resolve every original filelist."""
import ast
import hashlib
import json
from pathlib import Path
import runpy
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "UVM"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def validate():
    provenance = json.loads((HERE / "provenance.json").read_text())
    for item in provenance["files"]:
        path = ROOT / item["file"]
        if not path.is_file() or sha(path) != item["sha256"]:
            raise RuntimeError("Packaged file changed: " + item["file"])
    for path in HERE.glob("*.py"):
        ast.parse(path.read_text(), filename=str(path))
    runner = runpy.run_path(str(HERE / "run.py"))
    recipe = json.loads((HERE / "regression.json").read_text())["suites"]
    reference = json.loads((HERE / "reference/results.json").read_text())
    expected = {suite["name"]: suite for suite in reference["suites"]}
    if len(recipe) != 6 or set(x["name"] for x in recipe) != set(expected):
        raise RuntimeError("The six original regression suites must be retained")
    resolved = {}
    with tempfile.TemporaryDirectory(prefix="tiny_npu_uvm_") as temporary:
        for suite in recipe:
            old = expected[suite["name"]]
            for key in ("name", "module", "seeds", "random_cases", "test", "waves"):
                if suite[key] != old[key]:
                    raise RuntimeError("Regression recipe changed: " + suite["name"] + "/" + key)
            sources = runner["materialize_filelist"](
                suite["module"], ROOT / "src", Path(temporary) / (suite["name"] + ".f"))
            actual = {str(path.relative_to(ROOT)): sha(path) for path in sources}
            if actual != old["compiled_sources_sha256"]:
                raise RuntimeError("Compiled source set differs: " + suite["name"])
            resolved[suite["name"]] = len(sources)
    return {"status": "passed", "provenance_files_checked": len(provenance["files"]),
            "regression_suites": len(recipe), "compiled_sources_per_suite": resolved,
            "scope": "Source hashes, original regression recipes and filelist/include resolution only; no simulator was executed."}

if __name__ == "__main__":
    print(json.dumps(validate(), indent=2))
