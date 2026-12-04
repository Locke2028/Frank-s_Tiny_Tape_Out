#!/usr/bin/env python3
"""Compile selected UVM 1.2 modules with Synopsys VCS.

Use UVM/run_regression.py for the six original regression suites.

All generated files stay in build/uvm. RTL is read-only; --rtl-root allows
isolated fault-injection copies without changing the implemented design.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
MODULES = ("tiny_bw_classifier", "tiny_bw_mac", "tiny_bw_hostif",
           "tiny_bw_core", "tt_um_tiny_bw_classifier")
CM = "line+cond+branch+tgl+fsm"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def execute(command, cwd, logfile, timeout):
    started = time.monotonic()
    print("Running: " + " ".join(str(x) for x in command), flush=True)
    child = subprocess.Popen([str(x) for x in command], cwd=str(cwd),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             universal_newlines=True, start_new_session=(os.name != "nt"))
    timed_out = False
    try:
        output, _ = child.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        if os.name != "nt":
            os.killpg(child.pid, signal.SIGKILL)
        else:
            child.kill()
        output, _ = child.communicate()
    Path(logfile).write_text(output, encoding="utf-8")
    return {"command": [str(x) for x in command], "returncode": child.returncode,
            "timed_out": timed_out, "elapsed_seconds": round(time.monotonic() - started, 3),
            "log": str(logfile)}, output


def materialize_filelist(module, rtl_root, destination):
    original = HERE / module / "files.f"
    if not original.is_file():
        raise RuntimeError("Missing source list: " + str(original))
    converted = []
    sources = []
    include_dirs = []
    for raw in original.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "//")):
            continue
        if line.startswith("+incdir+"):
            paths = [(ROOT / item).resolve() for item in line[len("+incdir+"):].split("+")]
            if not all(path.is_dir() for path in paths):
                raise RuntimeError("Missing include directory: " + line)
            include_dirs.extend(paths)
            converted.append("+incdir+" + "+".join(str(path) for path in paths))
        elif line.startswith(("+", "-")):
            raise RuntimeError("Unsupported file-list directive: " + line)
        else:
            path = (rtl_root / line[4:]) if line.startswith("src/") else (ROOT / line)
            path = path.resolve()
            if not path.is_file():
                raise RuntimeError("Missing source: " + str(path))
            if any(character.isspace() for character in str(path)):
                raise RuntimeError("VCS file-list path contains whitespace: " + str(path))
            sources.append(path)
            converted.append(str(path))
    destination.write_text("\n".join(converted) + "\n")
    # Class files are included inside packages, not separate compilation units.
    # Record their hashes too, without adding duplicate files to the VCS file list.
    seen = set(sources)
    pending = list(sources)
    while pending:
        owner = pending.pop()
        for name in re.findall(r'(?m)^\s*`include\s+"([^"]+)"', owner.read_text()):
            if name == "uvm_macros.svh":
                continue  # Supplied by the selected VCS UVM installation.
            candidates = [owner.parent / name] + [directory / name for directory in include_dirs]
            dependency = next((p.resolve() for p in candidates if p.is_file()), None)
            if dependency is None:
                raise RuntimeError("Missing project include {} from {}".format(name, owner))
            if dependency not in seen:
                seen.add(dependency)
                sources.append(dependency)
                pending.append(dependency)
    return sources


def inspect_simulation(record, output):
    counts = {}
    for severity in ("WARNING", "ERROR", "FATAL"):
        found = re.findall(r"(?m)^\s*UVM_" + severity + r"\s*:\s*(\d+)\s*$", output)
        if not found:
            raise RuntimeError("Missing UVM report summary for " + severity)
        counts[severity.lower()] = int(found[-1])
    record["uvm_report_counts"] = counts
    checks = re.findall(r"UVM_CHECKS\s+checks=(\d+)", output)
    coverage = re.findall(r"UVM_COVERAGE\s+percent=([0-9.]+)", output)
    record["checks"] = sum(int(value) for value in checks)
    record["functional_coverage_percent"] = [float(value) for value in coverage]
    if record["returncode"] or record["timed_out"]:
        raise RuntimeError("Simulation process failed or timed out")
    if counts["error"] or counts["fatal"]:
        raise RuntimeError("UVM reported errors or fatals")
    if re.search(r"(?m)^\s*(?:Error-|Fatal-|Error:|Fatal:)", output):
        raise RuntimeError("Simulator reported an error outside the UVM summary")
    if record["checks"] <= 0 or not coverage:
        raise RuntimeError("Missing nonempty scoreboard or functional coverage evidence")
    if any(value < 0 or value > 100 for value in record["functional_coverage_percent"]):
        raise RuntimeError("Invalid functional coverage value")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", choices=("all",) + MODULES, default="all")
    parser.add_argument("--seed", type=int, nargs="+", default=[20261016])
    parser.add_argument("--random-cases", type=int, default=100)
    parser.add_argument("--test", help="Factory test override, for a single module only")
    parser.add_argument("--run-name", default=datetime.datetime.utcnow().strftime("uvm_%Y%m%dT%H%M%SZ"))
    parser.add_argument("--rtl-root", type=Path, default=ROOT / "src")
    parser.add_argument("--no-coverage", action="store_true", help="Disable code coverage/URG; functional covergroups remain active")
    parser.add_argument("--no-report", action="store_true", help="Collect coverage without invoking URG; retain the VDB for later reporting")
    parser.add_argument("--waves", action="store_true", help="Ask each testbench to write a VCD")
    parser.add_argument("--timeout", type=int, default=180, help="Timeout per simulation in seconds")
    args = parser.parse_args()
    if args.test and args.module == "all":
        parser.error("--test requires one --module")
    if args.random_cases < 0 or args.timeout <= 0 or len(set(args.seed)) != len(args.seed):
        parser.error("Invalid random count, timeout or duplicate seeds")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.run_name):
        parser.error("run-name must contain only letters, digits, underscore and hyphen")
    vcs = shutil.which("vcs")
    urg = shutil.which("urg")
    if not vcs or (not args.no_coverage and not args.no_report and not urg):
        parser.error("VCS and (unless --no-coverage) URG must be on PATH")
    out = ROOT / "build/uvm" / args.run_name
    if out.exists():
        parser.error("Output already exists; choose a different --run-name: " + str(out))
    out.mkdir(parents=True)
    selected = MODULES if args.module == "all" else (args.module,)
    rtl_root = args.rtl_root.resolve()
    report = {"status": "running", "run_name": args.run_name,
              "utc_started": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "uvm": "VCS bundled UVM 1.2", "vcs": vcs, "urg": urg,
              "rtl_root": str(rtl_root), "random_cases": args.random_cases,
              "seeds": args.seed, "code_coverage_enabled": not args.no_coverage,
              "coverage_report_requested": not args.no_coverage and not args.no_report,
              "rtl_sha256": {p.name: digest(p) for p in sorted(rtl_root.glob("*.sv"))},
              "verification_sha256": {str(p.relative_to(ROOT)): digest(p)
                  for p in sorted(HERE.rglob("*")) if p.is_file() and p.suffix in (".sv", ".svh", ".f", ".py")},
              "modules": {}}
    result_path = out / "result.json"
    started = time.monotonic()
    for module in selected:
        module_out = out / module
        module_out.mkdir()
        item = {"status": "running", "runs": [], "test": args.test or module + "_test"}
        report["modules"][module] = item
        save(result_path, report)
        try:
            filelist = module_out / "sources.f"
            sources = materialize_filelist(module, rtl_root, filelist)
            item["compiled_sources"] = {str(path): digest(path) for path in sources}
            binary = module_out / "simv"
            hierarchy = module_out / "coverage_hierarchy.cfg"
            hierarchy.write_text("+tree tb_" + module + ".dut 0\n")
            coverage_db = module_out / "coverage.vdb"
            command = [vcs, "-full64", "-sverilog", "-ntb_opts", "uvm-1.2", "-timescale=1ns/1ps",
                       "-top", "tb_" + module, "-f", filelist, "-o", binary,
                       "-Mdir=" + str(module_out / "csrc")]
            if not args.no_coverage:
                command += ["-cm", CM, "-cm_dir", coverage_db, "-cm_hier", hierarchy]
            item["compile"], output = execute(command, module_out, module_out / "compile.log", 300)
            if item["compile"]["returncode"] or item["compile"]["timed_out"] or not binary.is_file():
                print(output[-6000:], flush=True)
                raise RuntimeError("VCS compile failed")
            for seed in args.seed:
                run_out = module_out / ("seed_" + str(seed))
                run_out.mkdir()
                command = [binary, "+UVM_TESTNAME=" + item["test"], "+ntb_random_seed=" + str(seed),
                           "+N_RANDOM=" + str(args.random_cases), "+UVM_VERBOSITY=UVM_LOW",
                           "+UVM_MAX_QUIT_COUNT=20,NO"]
                if args.waves:
                    command.append("+WAVES")
                if not args.no_coverage:
                    command += ["-cm", CM, "-cm_dir", coverage_db, "-cm_name", "seed_" + str(seed)]
                record, output = execute(command, run_out, run_out / "simulation.log", args.timeout)
                record.update({"seed": seed, "status": "running"})
                item["runs"].append(record)
                try:
                    inspect_simulation(record, output)
                    record["status"] = "passed"
                    print("PASS {} seed={} checks={} coverage={}".format(
                        module, seed, record["checks"], record["functional_coverage_percent"]), flush=True)
                except RuntimeError as error:
                    record["status"] = "failed"
                    record["error"] = str(error)
                    print(output[-6000:], flush=True)
                save(result_path, report)
            if any(record["status"] != "passed" for record in item["runs"]):
                raise RuntimeError("One or more simulations failed")
            if not args.no_coverage and not args.no_report:
                item["coverage_report"], output = execute(
                    [urg, "-full64", "-dir", coverage_db, "-format", "both", "-report", module_out / "coverage_report"],
                    module_out, module_out / "urg.log", 180)
                if item["coverage_report"]["returncode"] or item["coverage_report"]["timed_out"]:
                    print(output[-4000:], flush=True)
                    raise RuntimeError("URG report generation failed")
            item["status"] = "passed"
        except (RuntimeError, OSError, ValueError, KeyError) as error:
            item["status"] = "failed"
            item["error"] = str(error)
            print("FAIL {}: {}".format(module, error), flush=True)
        save(result_path, report)
    report["status"] = "passed" if all(item["status"] == "passed" for item in report["modules"].values()) else "failed"
    if any(digest(rtl_root / name) != value for name, value in report["rtl_sha256"].items()):
        report["status"] = "failed"
        report["error"] = "RTL inputs changed during verification"
    verification_after = {str(p.relative_to(ROOT)): digest(p)
        for p in sorted(HERE.rglob("*")) if p.is_file() and p.suffix in (".sv", ".svh", ".f", ".py")}
    report["verification_sources_unchanged"] = verification_after == report["verification_sha256"]
    if not report["verification_sources_unchanged"]:
        report["status"] = "failed"
        report["error"] = "Verification inputs changed during execution"
    report["elapsed_seconds"] = round(time.monotonic() - started, 3)
    save(result_path, report)
    print("UVM_RESULT " + str(result_path), flush=True)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
