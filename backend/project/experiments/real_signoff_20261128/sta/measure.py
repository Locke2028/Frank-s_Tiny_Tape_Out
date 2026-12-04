"""Rerun frozen post-layout OpenSTA cases. Run inside the project's pinned container."""
import collections
import copy
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
PREV = HERE.parents[1] / "backend_full_explore_20261126"
OLD = PREV / "results/FINAL_clean_rerun/eval_eco/sta_base"
RULES = ("max_slew", "max_capacitance", "max_fanout", "min_pulse_width", "min_period", "recovery", "removal")
GATES = ("weight0", "weight1", "pixels", "biases", "scores", "mac")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(p, value):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
    tmp.replace(p)


def scenarios():
    items = {}
    def add(name, group, label, parent="reference", **patch):
        inherited = copy.deepcopy(items[parent]["settings"]) if parent in items else {}
        inherited.update(patch)
        items[name] = dict(group=group, label=label, parent=parent, settings=inherited)
    add("reference", "基准", "历史约束", parent=None)
    for n in (5, 20, 50):
        add("load_" + str(n), "01", "输出负载 {} fF".format(n), load=n)
    for pct in (7.5, 10):
        add("derate_" + str(pct), "02", "flat OCV ±{}%".format(pct), derate=pct)
    for n in (.05, .1, .2, .5, .75):
        add("slew_" + str(n), "04", "全部输入驱动上游 rise/fall={} ns".format(n), rise=n, fall=n)
    for cls in ("data", "clock", "reset"):
        add("slew_01_" + cls, "04", "仅 {} 的驱动上游 rise/fall=0.1 ns".format(cls), rise=.1, fall=.1, slew_class=cls)
    add("mux_data_A", "04", "同步数据驱动 and2_2 A→X", "slew_0.1", mux="A")
    add("mux_data_B", "04", "同步数据驱动 and2_2 B→X", "slew_0.1", mux="B")
    add("asym_rise", "04", "上游 rise/fall=0.2/0.1 ns", "slew_0.1", rise=.2)
    add("asym_fall", "04", "上游 rise/fall=0.1/0.2 ns", "slew_0.1", fall=.2)
    add("in_min_0", "05", "同步输入 min=0、max=2 ns", imin=0.)
    for n in (4, 6):
        add("in_max_"+str(n), "05", "同步输入 min=0、max={} ns".format(n), "in_min_0", imax=float(n))
    for n in (0., -.5, -1.):
        add("out_min_"+str(n), "05", "输出 min={}、max=2 ns".format(n), omin=n)
    for n in (4, 6):
        add("out_max_"+str(n), "05", "输出 min=−0.5、max={} ns".format(n), "out_min_-0.5", omax=float(n))
    add("io_window", "05", "联合窗口：输入 0/2、输出 −0.5/2 ns", "in_min_0", omin=-.5)
    add("io_slew_joint", "05", "联合窗口＋驱动上游 0.1 ns", "io_window", rise=.1, fall=.1)
    for n in (.3,.5):
        add("unc_setup_"+str(n), "06", "仅 Setup uncertainty={} ns".format(n), unc_setup=n)
        add("unc_hold_"+str(n), "06", "仅 Hold uncertainty={} ns".format(n), unc_hold=n)
    for n in (45,55):
        add("duty_"+str(n), "06", "时钟高电平占比 {}%".format(n), duty=n)
    return items


def build_sdc(base, s, mhz):
    lines=[]
    for line in base.splitlines():
        if line.startswith("create_clock ") and "duty" in s:
            line=line.replace(" [get_ports", " -waveform {0 %.8f} [get_ports" % (1000.0/mhz*s["duty"]/100))
        elif line.startswith("set_clock_uncertainty ") and ("unc_setup" in s or "unc_hold" in s):
            lines.extend(["set_clock_uncertainty -setup {} clk".format(s.get("unc_setup",.2)),
                          "set_clock_uncertainty -hold {} clk".format(s.get("unc_hold",.2))])
            continue
        elif line.startswith("set_load ") and "load" in s:
            line=line.replace("0.0100", "{:.5f}".format(s["load"]/1000.))
        elif line.startswith("set_driving_cell ") and "rise" in s:
            port=re.search(r"\[get_ports \{(.+?)\}\]",line).group(1)
            cls={"clk":"clock","rst_n":"reset"}.get(port,"data")
            if s.get("slew_class",cls)==cls:
                line=re.sub(r"(?<=_rise )0\.0000",str(s["rise"]),line)
                line=re.sub(r"(?<=_fall )0\.0000",str(s["fall"]),line)
                if s.get("mux") and cls=="data":
                    line=line.replace("sky130_fd_sc_hd__inv_2 -pin {Y}", "sky130_fd_sc_hd__and2_2 -from_pin {%s} -pin {X}" % s["mux"])
        elif line.startswith("set_input_delay ") and "{rst_n}" not in line and ("imin" in s or "imax" in s):
            lines.extend(line.replace("2.0000", "{} -{}".format(s.get("i"+k,2.),k),1) for k in ("min","max"))
            continue
        elif line.startswith("set_output_delay ") and ("omin" in s or "omax" in s):
            lines.extend(line.replace("2.0000", "{} -{}".format(s.get("o"+k,2.),k),1) for k in ("min","max"))
            continue
        elif line.startswith("set_timing_derate ") and "derate" in s:
            line="set_timing_derate -{} {:.4f}".format("early" if "-early" in line else "late",1+(-1 if "-early" in line else 1)*s["derate"]/100)
        lines.append(line)
    return "\n".join(lines)+"\n"


def report_tcl():
    lines=["set sta_report_default_digits 6", "set_propagated_clock [all_clocks]","check_setup -verbose", "report_clock_properties",
           "report_units", "write_sdc applied.sdc"]
    options=" -format full_clock_expanded -fields {input_pin slew capacitance} -digits 6"
    for name, flags in [("setup","-path_delay max"),("hold","-path_delay min"),
                        ("data_in_max","-from [get_ports {ui_in* uio_in* ena}] -to [all_registers -data_pins] -path_delay max"),
                        ("data_in_min","-from [get_ports {ui_in* uio_in* ena}] -to [all_registers -data_pins] -path_delay min"),
                        ("output_max","-to [all_outputs] -path_delay max"),
                        ("output_min","-to [all_outputs] -path_delay min"),
                        ("recovery","-from [get_ports rst_n] -path_group asynchronous -path_delay max"),
                        ("removal","-from [get_ports rst_n] -path_group asynchronous -path_delay min")]:
        lines.append("report_checks "+flags+options+" > "+name+".rpt")
    lines.append("set fp [open gates.rpt w]; close $fp")
    for gate in GATES:
        lines += ["set pin [get_pins -quiet {u_core.u_gate_"+gate+".u_icg/GATE}]",
                  "if {[llength $pin] != 1} {error {Expected one gate for "+gate+"}}"]
        for side in ("max","min"):
            lines.append("report_checks -to $pin -path_delay "+side+options+" >> gates.rpt")
    for rule in RULES:
        lines += ["puts {RULE "+rule+"}","report_check_types -"+rule+" -digits 6","puts {ENDRULE}"]
    lines += ["report_check_types -max_slew -max_capacitance -max_fanout -min_pulse_width -min_period -recovery -removal -violators -digits 6 > violations.rpt",
              'puts "ENDPOINTS [sta::endpoint_violation_count max] [sta::endpoint_violation_count min]"',
              'puts {PIN_SLEWS}', 'foreach p [all_inputs] {report_slews [get_full_name $p]}',
              'puts {LEAF_SLEWS}', 'foreach p [all_registers -clock_pins] {report_slews [get_full_name $p]}',
              'puts {END_SLEWS}', 'exit']
    return "\n".join(lines)+"\n"


def path_blocks(text):
    paths=[]
    for block in re.split(r"(?=^Startpoint:)",text,flags=re.M):
        slack=re.search(r"([-+.\deE]+)\s+slack\s+\((?:VIOLATED|MET)\)",block)
        if slack:
            def field(tag):
                return re.search(r"^"+tag+r":\s*(.+)$", block,re.M).group(1)
            paths.append(dict(slack_ns=float(slack.group(1)),start=field("Startpoint"),end=field("Endpoint"),group=field("Path Group")))
    return paths


def parse(folder):
    log=(folder/"sta.log").read_text()
    if re.search(r"^Error",log,re.M):
        raise ValueError(str(folder)+" STA errors: "+str(re.findall(r"^Error.*",log,re.M)[:3]))
    def worst(file):
        return min(path_blocks((folder/(file+".rpt")).read_text()),key=lambda x:x["slack_ns"])
    paths={s:worst(s) for s in ("setup","hold","data_in_max","data_in_min","output_max","output_min","recovery","removal")}
    gates=path_blocks((folder/"gates.rpt").read_text())
    if len(gates)!=12:raise ValueError("Expected 12 gating path reports: "+str(folder))
    paths["gating_setup"]=min(gates[::2],key=lambda x:x["slack_ns"])
    paths["gating_hold"]=min(gates[1::2],key=lambda x:x["slack_ns"])
    rule_slacks={}
    for name in RULES:
        part=re.search(r"^RULE "+name+r"\n(.*?)^ENDRULE$",log,re.M|re.S).group(1)
        vals=re.findall(r"\s(-?\d+(?:\.\d+)?)\s*(?:\((?:MET|VIOLATED)\))?\s*$",part,re.M)
        rule_slacks[name]=float(vals[-1]) if vals else None
        if not vals and name!="min_period": raise ValueError("Missing "+name)
    slews={}
    for name,num in [("PIN_SLEWS",19),("LEAF_SLEWS",235)]:
        delimiter="LEAF_SLEWS" if name=="PIN_SLEWS" else "END_SLEWS"
        part=re.search(r"^"+name+r"\n(.*?)^"+delimiter+"$",log,re.M|re.S).group(1)
        parsed={n:list(map(float,values)) for n,*values in re.findall(
            r"^(\S+) \^\s+([\d.eE+-]+):\s*([\d.eE+-]+) v\s+([\d.eE+-]+):\s*([\d.eE+-]+)",part,re.M)}
        if len(parsed)!=num: raise ValueError("Unexpected {} count {}/{}: {}".format(name,len(parsed),num,part[:300]))
        if name=="PIN_SLEWS":slews["ports"]=parsed
        else:
            slews["leaf_count"]=len(parsed)
            slews["leaf_example"]=parsed["_963_/CLK"]
            slews["leaf_max"]=[max(v[i] for v in parsed.values()) for i in range(4)]
    count=(folder/"violations.rpt").read_text().count("(VIOLATED)")
    ep=re.search(r"^ENDPOINTS (\d+) (\d+)",log,re.M)
    wave=re.search(r"^clk\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",log,re.M)
    return dict(paths=paths,rules=rule_slacks,violations=count,endpoint_counts=list(map(int,ep.groups())),
                waveform=list(map(float,wave.groups())),slews=slews,
                passed=all(x["slack_ns"]>=0 for x in paths.values()) and all(v is None or v>=0 for v in rule_slacks.values()) and count==0)


def main():
    plans=scenarios()
    corners=sorted(d for d in OLD.iterdir() if d.is_dir() and (d/"eval.tcl").is_file())
    assert len(corners)==9
    setups={}
    design={}
    for d in corners:
        t=(d/"eval.tcl").read_text().split("read_sdc")[0]
        setups[d.name]=t
        files=[Path(path) for path in re.findall(r"^read_(?:liberty|spef|verilog) \{([^}]+)\}",t,re.M)]
        for path in files:
            if str(path) not in design:design[str(path)]=digest(path)
    sdcdir=HERE/"sdc";sdcdir.mkdir(exist_ok=True)
    manifest=dict(files=design,corners={k:re.findall(r"^read_(?:liberty|spef|verilog) \{([^}]+)\}",v,re.M) for k,v in setups.items()},
                  source_sdc={},scenarios=plans,sta_version=subprocess.check_output(["sta","-version"],text=True).strip())
    rows=[]
    pathsig=digest(Path(__file__))
    for mhz in (100,50):
        source=OLD/("clk_{:.2f}MHz.sdc".format(mhz))
        base=source.read_text()
        manifest["source_sdc"][str(source)]=digest(source)
        for name,case in plans.items():
            sdc=sdcdir/("{}_{}.sdc".format(mhz,name));sdc.write_text(build_sdc(base,case["settings"],mhz))
            for corner,setup in setups.items():
                f=HERE/"reports"/str(mhz)/name/corner;f.mkdir(parents=True,exist_ok=True)
                driver=f/"run.tcl"
                driver.write_text(setup+"read_sdc {"+str(sdc)+"}\n"+report_tcl())
                signature=hashlib.sha256((pathsig+digest(sdc)+digest(driver)+"".join(design[p] for p in manifest["corners"][corner])).encode()).hexdigest()
                result=f/"parsed.json"
                old=json.loads(result.read_text()) if result.is_file() else {}
                if old.get("signature")==signature:
                    row=old
                else:
                    with (f/"sta.log").open("w") as log:
                        ret=subprocess.run(["sta","-exit",str(driver)],cwd=f,stdout=log,stderr=subprocess.STDOUT)
                    if ret.returncode:raise RuntimeError("STA return "+str(ret.returncode)+" "+str(f))
                    row=dict(parse(f),signature=signature,frequency=mhz,case=name,corner=corner,sdc_sha256=digest(sdc),
                             applied_sdc_sha256=digest(f/"applied.sdc"))
                    if name=="reference":
                        archived=OLD/corner/("{:.2f}MHz".format(mhz))
                        for nr in ("setup","hold"):
                            orig=min(p["slack_ns"] for p in path_blocks((archived/(nr+".rpt")).read_text()))
                            if abs(row["paths"][nr]["slack_ns"]-orig)>1.1e-6:raise ValueError("Baseline differs "+str((f,nr,orig,row["paths"][nr])))
                    save(result,row)
                rows.append(row)
            print(datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),mhz,name,sum(x["passed"] for x in rows[-9:]),flush=True)
            save(HERE/"progress.json",dict(expected=2*len(plans)*9,finished=len(rows),last=[mhz,name]))
    save(HERE/"manifest.json",manifest)
    save(HERE/"rows.json",rows)


if __name__=="__main__":
    main()
