#!/usr/bin/env python3
"""Run the original six UVM suites against src/ on a licensed VCS installation."""
import argparse
import datetime
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "UVM"
FIELDS = ("seed", "status", "checks", "functional_coverage_percent", "uvm_report_counts", "returncode", "timed_out")

def main():
    recipes = json.loads((HERE / "regression.json").read_text())["suites"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["all"] + [x["name"] for x in recipes], default="all")
    parser.add_argument("--run-name", default=datetime.datetime.utcnow().strftime("regression_%Y%m%dT%H%M%SZ"))
    parser.add_argument("--check-only", action="store_true", help="Check source hashes and filelists without VCS")
    parser.add_argument("--no-report", action="store_true", help="Keep coverage databases without invoking URG")
    args = parser.parse_args()
    validation = runpy.run_path(str(HERE / "check_package.py"))["validate"]()
    if args.check_only:
        print(json.dumps(validation, indent=2))
        return 0
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.run_name):
        parser.error("run-name must contain only letters, digits, underscore and hyphen")
    selected = [x for x in recipes if args.suite == "all" or x["name"] == args.suite]
    out = ROOT / "build/uvm" / args.run_name
    if out.exists() or any((ROOT / "build/uvm" / (args.run_name + "_" + x["name"])).exists() for x in selected):
        parser.error("Output already exists; choose a new --run-name")
    out.mkdir(parents=True)
    expected = {x["name"]: x for x in json.loads((HERE / "reference/results.json").read_text())["suites"]}
    summary = {"status": "running", "source_validation": validation, "suites": []}
    result_path = out / "summary.json"
    def save():
        result_path.write_text(json.dumps(summary, indent=2) + "\n")
    save()
    for suite in selected:
        name = args.run_name + "_" + suite["name"]
        command = [sys.executable, str(HERE / "run.py"), "--module", suite["module"],
                   "--seed"] + [str(s) for s in suite["seeds"]] + ["--random-cases", str(suite["random_cases"]),
                   "--test", suite["test"], "--run-name", name]
        if suite["waves"]:
            command.append("--waves")
        if args.no_report:
            command.append("--no-report")
        print("SUITE " + suite["name"], flush=True)
        result = subprocess.run(command, cwd=str(ROOT))
        path = ROOT / "build/uvm" / name / "result.json"
        item = {"suite": suite["name"], "returncode": result.returncode,
                "result": str(path.relative_to(ROOT)), "matches_reference_counters": False}
        if path.is_file():
            actual = json.loads(path.read_text())
            item["status"] = actual["status"]
            runs = actual.get("modules", {}).get(suite["module"], {}).get("runs", [])
            fields = lambda values: [{k: x.get(k) for k in FIELDS} for x in values]
            item["matches_reference_counters"] = fields(runs) == fields(expected[suite["name"]]["runs"])
        else:
            item["status"] = "failed"
        summary["suites"].append(item)
        save()
        if result.returncode or item["status"] != "passed" or not item["matches_reference_counters"]:
            summary["status"] = "failed"
            save()
            print("Regression differs or failed; inspect " + str(path), file=sys.stderr)
            return 1
    summary["status"] = "passed"
    save()
    print("REGRESSION_RESULT " + str(result_path))
    return 0

if __name__ == "__main__":
    sys.exit(main())
