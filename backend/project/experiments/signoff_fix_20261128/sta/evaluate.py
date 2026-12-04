"""Verify a routed candidate in the pinned LibreLane container, using the original scenario generators."""
import argparse
import collections
import concurrent.futures
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parents[1] / "real_signoff_20261128" / "sta"
sys.path.insert(0, str(PREVIOUS))
import measure as original
import report as historical

CHECKS = HERE / "checks.tcl"
SCOPE_FILE = HERE / "signoff_scope.json"
SIGNOFF_SCOPE = json.loads(SCOPE_FILE.read_text())
PVT = ("ff_n40C_1v95", "tt_025C_1v80", "ss_100C_1v60")
CORNERS = tuple(rc + "_" + pvt for rc in ("min", "nom", "max") for pvt in PVT)
LOW = "max_ss_100C_1v40"
EXTRA = {
    "joint_io_limits": dict(imin=0., imax=6., omin=-1., omax=6.),
    "joint_hold_stress": dict(imin=0., imax=2., omin=-1., omax=2., derate=10, rise=.1, fall=.1, unc_hold=.5)
}


def only_file(directory, pattern):
    files = sorted(directory.glob(pattern))
    if len(files) != 1:
        raise ValueError("Expected one {} in {}: {}".format(pattern, directory, files))
    return files[0]


def reset_tree(netlist):
    outputs, async_pins = {}, {}
    for cell, name, body in re.findall(r"^\s*sky130_fd_sc_hd__(\w+)\s+(\S+)\s*\((.*?)\);", netlist.read_text(), re.M | re.S):
        pins = {k: v.strip().lstrip("\\") for k, v in re.findall(r"\.(\w+)\s*\(([^()]*)\)", body)}
        name = name.lstrip("\\")
        for reset_pin in ("RESET_B", "SET_B"):
            if reset_pin in pins and ("CLK" in pins or "CLK_N" in pins):
                async_pins[name] = (reset_pin, pins[reset_pin])
        for key in ("Q", "Q_N", "X", "Y"):
            if key in pins:
                outputs[pins[key]] = (name, cell, pins)
    origins = {}
    for name, (pin, wire) in async_pins.items():
        seen = set()
        while wire in outputs:
            inst, cell, pins = outputs[wire]
            is_delay_or_buffer = "buf" in cell or "inv" in cell or cell.startswith(("dlygate", "dlymetal"))
            if not (is_delay_or_buffer and "A" in pins):
                break
            if wire in seen:
                raise ValueError("Combinational loop on reset tree")
            seen.add(wire)
            wire = pins["A"]
        origin = wire if wire not in outputs else outputs[wire][0]
        origins[name] = origin
    groups = collections.defaultdict(list)
    for name, (pin, _) in async_pins.items():
        node = name
        route = []
        while node in origins:
            if node in route:
                raise ValueError("Reset feedback loop " + str(route))
            route.append(node)
            node = origins[node]
        if node != "rst_n":
            raise ValueError("Unidentified reset root " + str((node, route)))
        groups["tier" + str(len(route))].append(name + "/" + pin)
    if not groups:
        raise ValueError("No asynchronous reset endpoints identified")
    return dict(sorted((k, sorted(v)) for k, v in groups.items()))


def parse_run(folder, frequency, settings, reset_groups):
    log = (folder / "sta.log").read_text()
    bad = re.findall(r"^Error.*", log, re.M)
    if bad:
        raise ValueError(str(folder) + ": " + str(bad[:5]))
    warn = re.findall(r"^Warning:.*", log, re.M)
    if any(not any(cell in msg for cell in historical.ALLOWED_MISSING) for msg in warn):
        raise ValueError("Unreviewed STA warning {}: {}".format(folder, warn[:10]))
    names = ["setup", "hold"]
    for side in ("min", "max"):
        names += [key + "_" + side for key in ("async", "raw_reset", "data_in", "output", "reg2reg")]
        names += ["gate_" + g + "_" + side for g in original.GATES]
        names += ["reset_" + tier + "_" + side for tier in reset_groups]
    paths = {}
    for name in names:
        blocks = original.path_blocks((folder / (name + ".rpt")).read_text())
        if not blocks:
            raise ValueError("No valid timed endpoints in " + str(folder / name))
        paths[name] = min(blocks, key=lambda b: b["slack_ns"])
    rule_slacks = {}
    for name in original.RULES:
        part = re.search(r"^RULE " + name + r"\n(.*?)^ENDRULE$", log, re.M | re.S).group(1)
        values = re.findall(r"\s(-?\d+(?:\.\d+)?)\s*(?:\((?:MET|VIOLATED)\))?\s*$", part, re.M)
        if not values and name != "min_period":
            raise ValueError("Missing rule " + name)
        rule_slacks[name] = float(values[-1]) if values else None
        if name == "max_fanout":
            printed = re.search(r"^\S+\s+(\d+)\s+(\d+)\s+(?:-?\d+\s+)?\((?:MET|VIOLATED)\)", part, re.M)
            if not printed:
                raise ValueError("No fanout limit and load in " + str(folder))
            rule_slacks[name] = int(printed[1]) - int(printed[2])
    wave = re.search(r"^clk\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", log, re.M)
    endpoints = re.search(r"^ENDPOINTS (\d+) (\d+)", log, re.M)
    r = dict(frequency=frequency, waveform=list(map(float, wave.groups())), paths=paths, rules=rule_slacks,
             endpoint_counts=list(map(int, endpoints.groups())), rule_violations=(folder / "violations.rpt").read_text().count("(VIOLATED)"))
    match = r"^(\S+) \^\s+[\d.eE+-]+:\s*[\d.eE+-]+ v\s+[\d.eE+-]+:\s*[\d.eE+-]+"
    r["clock_pins"] = int(re.search(r"^CLOCK_PINS (\d+)", log, re.M)[1])
    r["leaf_slew_count"] = len(re.findall(match, log.split("\nLEAF_SLEWS\n")[1].split("\nEND_SLEWS")[0], re.M))
    assert r["leaf_slew_count"] == r["clock_pins"] >= len(sum(reset_groups.values(), []))
    historical.verify_settings(folder, r, settings)
    exceptions = re.findall(r"^(?:set_false_path|set_disable_timing|set_clock_groups|set_multicycle_path|set_max_delay|set_min_delay)\b.*", (folder / "applied.sdc").read_text(), re.M)
    if exceptions:
        raise ValueError("Unexpected timing exceptions: " + str(exceptions))
    r["passed"] = (all(p["slack_ns"] >= 0 for p in paths.values()) and not any(r["endpoint_counts"])
                   and not r["rule_violations"] and all(v is None or v >= 0 for v in rule_slacks.values()))
    return r


def choose(args, plans):
    if args.mode == "point":
        return [(n, f, c) for n in args.cases.split(",") for f in map(int, args.freq.split(",")) for c in args.corners.split(",")]
    if args.mode == "quick":
        worst = ((n,c) for n,c in [
            ("reference", "nom_tt_025C_1v80"), ("in_min_0", "max_ss_100C_1v60"),
            ("out_min_-1.0", "min_ff_n40C_1v95"), ("out_max_6", "max_ss_100C_1v60"),
            ("unc_hold_0.5", "min_ff_n40C_1v95"), ("unc_hold_0.5", "max_ss_100C_1v60"),
            ("derate_10", "max_ss_100C_1v60"), ("slew_0.75", "min_ss_100C_1v60"),
            ("reference", LOW), ("io_window", LOW)])
        return [(n, 100, c) for n,c in worst]
    points = [(n, f, c) for n in plans for f in (100, 50) for c in CORNERS]
    return points + [(n, 100, c) for n in ("reference","io_window") for c in (LOW,"max_ss_100C_1v60") if (n,100,c) not in points]


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--final", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--mode", choices=["quick","full","point"], required=True)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--cases", default="reference")
    parser.add_argument("--freq", default="100")
    parser.add_argument("--corners", default="nom_tt_025C_1v80")
    args = parser.parse_args()
    final, out = args.final.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    plans = {n: s["settings"] for n,s in original.scenarios().items()}
    plans.update(EXTRA)
    excluded = set(SIGNOFF_SCOPE["excluded_cases"])
    requested = choose(args, plans)
    if args.mode == "point" and any(p[0] in excluded for p in requested):
        parser.error("Requested case is outside final signoff scope: " + str(sorted(excluded)))
    queue = [p for p in requested if p[0] not in excluded]
    if not queue or len(queue) != len(set(queue)):
        raise ValueError("Empty or duplicated signoff points")
    if args.mode == "full" and len(queue) != SIGNOFF_SCOPE["expected_points"]:
        raise ValueError("Final signoff point count differs from the declared scope")
    net = only_file(final / "nl", "*.v")
    resets = reset_tree(net)
    design_hash = original.digest(net)
    libdir = Path('@PDK_ROOT@/sky130A/libs.ref/sky130_fd_sc_hd/lib')
    inputs = {}
    for _, _, corner in queue:
        if corner not in CORNERS + (LOW,):
            raise ValueError("Unknown corner " + corner)
        rc, pvt = corner.split("_", 1)
        inputs[corner] = (libdir / ("sky130_fd_sc_hd__" + pvt + ".lib"), only_file(final / "spef" / rc, "*.spef"))
    hashes = {str(x): original.digest(x) for x in {x for files in inputs.values() for x in files}}
    hashes[str(net)] = design_hash
    checks = CHECKS.read_text()
    base = {f:(original.OLD / ("clk_{:.2f}MHz.sdc".format(f))).read_text() for f in set(x[1] for x in queue)}
    stamp = original.digest(Path(__file__)) + original.digest(CHECKS) + original.digest(SCOPE_FILE)
    source_dir = out / "scripts"
    source_dir.mkdir(exist_ok=True)
    for source in (Path(__file__), CHECKS, SCOPE_FILE, Path(original.__file__), Path(historical.__file__)):
        shutil.copyfile(source, source_dir / source.name)
    original.save(out / "manifest.json", dict(final=str(final), inputs=hashes, reset_groups=resets, mode=args.mode,
                  signoff_scope=SIGNOFF_SCOPE,
                  queue=queue, tool=subprocess.check_output(["sta","-version"], text=True).strip(),
                  base_sdc_sha256={f:hashlib.sha256(t.encode()).hexdigest() for f,t in base.items()}, script_signature=stamp))
    def work(point):
        name, freq, corner = point
        folder = out / str(freq) / name / corner
        folder.mkdir(parents=True, exist_ok=True)
        sdc = folder / "input.sdc"
        sdc.write_text(original.build_sdc(base[freq], plans[name], freq))
        lib, spef = inputs[corner]
        header = ("read_liberty {%s}\nread_verilog {%s}\nlink_design tt_um_tiny_bw_classifier\n"
                  "read_spef {%s}\nread_sdc {%s}\nset dump_violators %d\nset reset_groups [dict create]\n"
                  % (lib,net,spef,sdc,int(args.mode!="full")))
        for tier, pins in resets.items():
            header += "dict set reset_groups %s [list %s]\n"%(tier," ".join("{%s}"%pin for pin in pins))
        driver = folder / "run.tcl"
        driver.write_text(header + checks)
        signature = hashlib.sha256((stamp+design_hash+hashes[str(lib)]+hashes[str(spef)]+original.digest(sdc)+original.digest(driver)).encode()).hexdigest()
        result = folder / "parsed.json"
        old = json.loads(result.read_text()) if result.is_file() else {}
        if old.get("signature") == signature:
            return old
        with (folder / "sta.log").open("w") as log:
            subprocess.run(["sta","-no_init","-exit",str(driver)],cwd=folder,stdout=log,stderr=subprocess.STDOUT,check=True)
        res = parse_run(folder, freq, plans[name], resets)
        res.update(case=name,corner=corner,signature=signature,applied_sdc_sha256=original.digest(folder/"applied.sdc"))
        original.save(result,res)
        return res
    finished = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for row in pool.map(work,queue):
            finished.append(row)
            print("{} {} {} {} setup {:.6f} min {:.6f} counts {}".format(row["frequency"],row["case"],row["corner"],
                "PASS" if row["passed"] else "FAIL",row["paths"]["setup"]["slack_ns"],row["paths"]["hold"]["slack_ns"],row["endpoint_counts"]),flush=True)
    original.save(out/"rows.json",finished)
    print("COMPLETE {}/{} passing".format(sum(r["passed"] for r in finished),len(finished)),flush=True)
    if not all(r["passed"] for r in finished):
        raise SystemExit("A final signoff point failed; inspect rows.json and the detailed reports")


if __name__ == "__main__":
    main()
