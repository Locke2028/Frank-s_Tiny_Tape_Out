"""Summarize measured nine-corner STA runs and archive detailed paths and inputs."""
import collections
import hashlib
import json
import re
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWED_MISSING = ("sky130_fd_sc_hd__tapvpwrvgnd_1", "sky130_fd_sc_hd__fill_1", "sky130_fd_sc_hd__fill_2")
CN = {"max_slew":"最大转换时间", "max_capacitance":"最大电容", "max_fanout":"最大扇出",
      "recovery":"恢复", "removal":"移除", "min_pulse_width":"最小脉宽", "min_period":"最小周期"}


def load(p):
    return json.loads(p.read_text())


def at_min(rows, getter):
    finite=[r for r in rows if getter(r) is not None]
    if finite:
        r=min(finite,key=getter)
        return dict(corner=r["corner"],value=getter(r))
    return None


def group_rows(rows):
    assert len(rows)==9 and len({r["corner"] for r in rows})==9
    paths={}
    for key in rows[0]["paths"]:
        r=min(rows,key=lambda x:x["paths"][key]["slack_ns"])
        paths[key]=dict(r["paths"][key],corner=r["corner"])
    rules={key:at_min(rows,lambda r:r["rules"][key]) for key in rows[0]["rules"]}
    failing=[]
    for r in rows:
        if r["passed"]:continue
        fail={k:v for k,v in r["paths"].items() if v["slack_ns"]<0}
        failed_rules={k:v for k,v in r["rules"].items() if v is not None and v<0}
        failing.append(dict(corner=r["corner"],paths=fail,rules=failed_rules,
                            endpoint_counts=r["endpoint_counts"],extra_violations=r["violations"]))
    return dict(pass_count=sum(r["passed"] for r in rows),paths=paths,rules=rules,
                worst_endpoints={k:max(r["endpoint_counts"][i] for r in rows) for i,k in enumerate(["max","min"])},
                failures=failing,rule_violator_records=sum(r["violations"] for r in rows))


def fmt(n,prec=6):
    return ("{:.%df}"%prec).format(n) if n is not None else "无适用弧"

def verify_settings(folder, r, s):
    """Round-trip the settings actually accepted by OpenSTA at every corner."""
    actual=collections.defaultdict(list)
    for line in (folder/"applied.sdc").read_text().splitlines():
        actual[line.split(" ")[0]].append(line)
    def flag(line, string):
        return float(re.search(string+r" ([-.0-9]+)",line).group(1))
    def port(line):
        return re.search(r"\[get_ports \{([^}]+)\}\]",line).group(1)
    period=1000/r["frequency"]
    assert r["waveform"]==[period,0,round(period*s.get("duty",50)/100,2)], str(folder)
    assert len(actual["set_propagated_clock"])==1 and len(actual["create_clock"])==1
    def assignments(command, keys, value):
        out={}
        for line in actual[command]:
            for key in keys:
                if any("-"+other in line for other in keys if other!=key):
                    continue
                out[key,port(line) if "[get_ports" in line else "clk"]=flag(line,value)
        return out
    for side in ("setup","hold"):
        matching=[l for l in actual["set_clock_uncertainty"] if ("-setup" not in l and "-hold" not in l) or "-"+side in l]
        assert len(matching)==1 and float(matching[0].split()[-2])==s.get("unc_"+side,.2), str(folder)
    dr={l.split()[1]:float(l.split()[2]) for l in actual["set_timing_derate"]}
    pct=s.get("derate",5)/100
    assert all(abs(dr[k]-v)<1e-8 for k,v in (("-early",1-pct),("-late",1+pct)))
    inputs={"ui_in["+str(i)+"]" for i in range(8)}|{"uio_in["+str(i)+"]" for i in range(8)}|{"ena","rst_n"}
    outputs={p+"["+str(i)+"]" for p in ("uio_oe","uio_out","uo_out") for i in range(8)}
    for cmd,ports,abbr in (("set_input_delay",inputs,"i"),("set_output_delay",outputs,"o")):
        delays=assignments(cmd,("min","max"),cmd)
        expect={(side,name):(2 if name=="rst_n" else s.get(abbr+side,2)) for name in ports for side in ("min","max")}
        assert delays==expect, (folder,cmd)
    loads={port(l):flag(l,"-pin_load") for l in actual["set_load"]}
    assert loads==dict.fromkeys(outputs,s.get("load",10)/1000), str(folder)
    assert {port(l) for l in actual["set_driving_cell"]}==inputs|{"clk"}
    for line in actual["set_driving_cell"]:
        name=port(line)
        kind={"clk":"clock","rst_n":"reset"}.get(name,"data")
        sel=(s.get("slew_class",kind)==kind)
        for side in ("rise","fall"):
            assert flag(line,"-input_transition_"+side)==(s.get(side,0) if sel else 0), str(folder)
        if kind=="data" and s.get("mux"):
            assert "sky130_fd_sc_hd__and2_2 -from_pin {%s} -pin {X}" % s["mux"] in line
        else:
            assert "sky130_fd_sc_hd__inv_2 -pin {Y}" in line

def table(head,values):
    def row(vals):
        return "| "+" | ".join(str(x).replace("|","\\|") for x in vals)+" |"
    return ["",row(head),row(["---"]*len(head))]+[row(x) for x in values]+[""]


def build():
    manifest=load(HERE/"manifest.json")
    rows=load(HERE/"rows.json")
    audit=load(HERE/"model_inventory.json")
    specs=manifest["scenarios"]
    assert len(rows)==len(specs)*18
    groups=collections.defaultdict(list)
    for r in rows:groups[(r["frequency"],r["case"])].append(r)
    summary={str(mhz):{k:group_rows(groups[mhz,k]) for k in specs} for mhz in (50,100)}
    diagnostics=collections.Counter()
    unusual=[]
    for r in rows:
        f=HERE/"reports"/str(r["frequency"])/r["case"]/r["corner"]/"sta.log"
        verify_settings(f.parent,r,specs[r["case"]]["settings"])
        for line in f.read_text(errors="replace").splitlines():
            if "Warning:" in line:
                module=re.search(r"module (\S+) not found\. Creating black box",line)
                if module and module.group(1) in ALLOWED_MISSING:
                    diagnostics[module.group(1)]+=1
                else:
                    unusual.append([str(f.relative_to(HERE)),line])
    (HERE/"summary.json").write_text(json.dumps({"groups":summary,"verified_applied_constraints":len(rows),"warning_counts":diagnostics,"other_warnings":unusual},
                                                 ensure_ascii=False,indent=1)+"\n",encoding="utf8")
    doc=["# 冻结版图的接口、时钟和变化裕量补验","","分析对象为 `RD02_slew30 / FINAL_clean_rerun_eco`。"
         "共 {} 组约束，分别在 50 MHz 和 100 MHz 下测试三组 PVT 与三组提取寄生的全部九种组合，共 {} 次独立 OpenSTA 分析。"
         "各次分析重新读取同一份布线后网表、对应 Liberty 和 SPEF，使用传播时钟。"
         .format(len(specs),len(rows)),"",
         "历史基线的两个频率、九个角均逐角重现归档 Setup 和 Hold 余量，允许的数值误差为 0.0000011 ns。"
         "基线模型是 10 fF 输出负载、inv_2/Y 输入驱动、上游 rise/fall 0 ns、I/O min=max=2 ns、0.2 ns 时钟不确定度、"
         "50% 占空比和 0.95/1.05 flat OCV。额外 source latency 为 0。每次运行均用 OpenSTA 写出的 SDC 和时钟报告核对实际设置，"
         "包括 19 个输入驱动、18 个输入和 24 个输出的早晚窗口、全部输出负载、传播时钟、波形、不确定度及早晚 derate。"]
    ref=summary["100"]["reference"]
    doc+=["","100 MHz 基线最差 Setup 为 {} ns，Hold 为 {} ps。".format(fmt(ref["paths"]["setup"]["slack_ns"]),fmt(1000*ref["paths"]["hold"]["slack_ns"],3))]
    doc+=["","本次最敏感的条件是输入最早到达时间。只把同步输入的 min 从 2 ns 改成 0 ns，"
          "最差输入 Hold 从 +0.543840 ns 降至 −1.456160 ns，两个频率都在九个角出现违例。"
          "在其余条件固定时把输出 min 从 2 ns 改为 −0.5 ns，最差输出 Hold 从 +2.475544 ns 降至 −0.024456 ns。"
          "这两项应优先与上层主机的发送和采样时序核对。","",""
          "提高最大输出负载的主要影响在输出 Setup。5 fF 到 50 fF 对应的九角最差值从 +4.684306 ns 降至 +4.527045 ns，"
          "全设计最差 Hold 仍为 +0.010164 ns。将上游 rise/fall 固定为 0.1 ns 后，把同步数据驱动从 inv_2/Y 改为 and2_2 A→X，"
          "同步输入 Setup 从 +5.233415 ns 降至 +5.210652 ns，Hold 从 +0.540778 ns 升至 +0.559853 ns。","",""
          "加强 flat OCV 后，两组最差早路径均为 rst_n 到 _896_ 的复位移除检查，±7.5% 为 −50.749 ps，±10% 为 −119.138 ps。"
          "单独将 Hold uncertainty 从 0.2 ns 提到 0.3 ns，基线寄存器路径 _745_ 到 _890_ 从 +10.164 ps 变为 −89.836 ps。"
          "时钟高电平改为 45% 和 55% 时，100 MHz 的最差脉宽余量分别为 +3.561019 ns 和 +3.974476 ns。"]
    doc+=["","## 汇总","","通过要求九角中的每一个角满足适用的路径、门控、脉宽、恢复／移除与电气规则。"
          "表中 Setup／Hold 列为 100 MHz 全设计 max／min 路径的最差值，包含异步恢复／移除路径。行内各项的最差角可能不同。低于 0 记为违例。"
          "同一组内比较时，驱动单元 A/B 两行和非对称边沿行的对照为 inv_2/Y、0.1 ns；输入 max 行的对照是输入 min=0 ns；"
          "输出 max 行的对照是输出 min=−0.5 ns。联合窗口和联合窗口＋边沿另列。"]
    labels={"基准":"两频基准","01":"01　输出电容","02":"02　flat OCV 压力测试","04":"04　驱动与边沿",
            "05":"05　I/O 早晚窗口","06":"06　时钟质量"}
    for cat,title in labels.items():
        cases=[k for k in specs if specs[k]["group"]==cat]
        doc+=["","### "+title]
        values=[]
        for k in cases:
            a,b=summary["50"][k],summary["100"][k]
            why=[]
            for path,display in (("setup","Setup"),("hold","Hold"),("gating_setup","门控 Setup"),("gating_hold","门控 Hold")):
                if b["paths"][path]["slack_ns"]<0:why.append(display)
            for rule,m in b["rules"].items():
                if m and m["value"]<0:why.append(CN[rule])
            values.append([specs[k]["label"],str(a["pass_count"])+"/9",str(b["pass_count"])+"/9",fmt(b["paths"]["setup"]["slack_ns"]),fmt(1000*b["paths"]["hold"]["slack_ns"],3), "、".join(why) if why else "通过"])
        doc+=table(["场景","50 MHz","100 MHz","Setup（ns）","Hold（ps）","100 MHz 判定／失败项"],values)
        if cat=="01":
            rv=[]
            for lib, caps in sorted(audit["illustrative_mux4_pin_plus_diode"].items()):
                rv.append([lib.split("__")[-1].removesuffix(".lib")] + [fmt(caps["cell_plus_diode_fF"][pin],3) for pin in ("A0","A1","A2","A3")])
            doc+=["代表 mux 的四个接收分支采用实际 Liberty 中 mux4_2 数据引脚与 diode_2/DIODE 的标称引脚电容之和（fF）。此处尚缺实际 shuttle 的上层走线电容。"]
            doc+=table(["库","A0＋diode","A1＋diode","A2＋diode","A3＋diode"],rv)
    doc+=["","## 路径和约束解释","","以下为 100 MHz、九角最差的同类路径。同步输入依据 tile 上升沿，输出负 min 表示为外部接收器保留 Hold 预算。"
          "输入窗口只作用于同步数据和 `ena`，`rst_n` 维持原 2 ns 模型，恢复／移除另列。输入和输出路径可分别变差，即使全设计最差端点未改变。"]
    io=[]
    for k in ["reference","in_min_0","in_max_6","out_min_-0.5","out_max_6","io_window","io_slew_joint"]:
        p=summary["100"][k]["paths"]
        io.append([specs[k]["label"]]+[fmt(p[n]["slack_ns"]) for n in ["data_in_max","data_in_min","output_max","output_min","recovery","removal"]])
    doc+=table(["场景","同步输入 Setup","同步输入 Hold","输出 Setup","输出 Hold","复位 Recovery","复位 Removal"],io)
    doc+=["上述路径余量单位均为 ns。每个最差路径的起点、终点、路径组、工艺／寄生角均在机器汇总中。","","### 最差违例端点"]
    failed=[]
    for k in specs:
        b=summary["100"][k]
        if b["pass_count"]==9:continue
        p=min((b["paths"][v] for v in ("setup","hold","gating_setup","gating_hold","recovery","removal")),key=lambda z:z["slack_ns"])
        if p["slack_ns"]>=0:
            kbad=[CN[q] for q,m in b["rules"].items() if m and m["value"]<0]
            failed.append([specs[k]["label"],"适用电气／脉宽规则","、".join(kbad),"见 violations.rpt"])
        else:failed.append([specs[k]["label"],p["corner"],p["start"].split(" (")[0]+" → "+p["end"].split(" (")[0],fmt(p["slack_ns"])])
    doc+=table(["失败场景","最差角","对象","余量（ns）"],failed)
    doc+=["在冻结网表中，输入 ui_in[2] 的最差 Hold 终点 _955_ 保存 u_core.weight_bank0[62]，"
          "两组加严 flat OCV 的复位移除终点 _896_ 保存 u_core.weight_bank0[3]。"
          "输出最差 Hold 路径从 _735_ 到其驱动的端口 uo_out[3]。"
          "基线的 _745_ 到 _890_ 对应 u_core.weight_write_data1_q[5] 到 u_core.weight_bank1[61]。"]
    doc+=["","## 实际输入和时钟叶端转换时间","","下表记录 100 MHz、nominal RC、TT 25°C / 1.8 V 的实际 max 上升／下降 slew（ns），"
          "取自时序传播后的 `report_slews`。数据端口列选 ui_in[0]，固定时钟叶端选 _963_/CLK。"
          "每个角都保存 19 个输入和全部 235 个寄存器时钟端的 rise/fall、min/max。"
          "代表 mux 单元仅替换同步数据驱动，时钟和复位在相同上游边沿下仍用原驱动。A→X、B→X 均作为可复核的代表驱动弧。"]
    sv=[]
    for k in ["reference","slew_0.05","slew_0.1","slew_0.2","slew_0.5","slew_0.75","mux_data_A","mux_data_B","asym_rise","asym_fall","slew_01_clock","slew_01_reset"]:
        r=next(r for r in groups[100,k] if r["corner"]=="nom_tt_025C_1v80")
        s=r["slews"]
        vals=[s["ports"][port] for port in ("ui_in[0]","clk","rst_n")]+[s["leaf_example"],s["leaf_max"]]
        sv.append([specs[k]["label"]]+["{:.6f}/{:.6f}".format(v[1],v[3]) for v in vals])
    doc+=table(["场景","ui_in[0]","clk","rst_n","_963_/CLK","全叶端最大值"],sv)
    doc+=["","## 门控、脉宽及电气规则","","每一角均测 6 个 ICG 使能端的 Setup 与 Hold。"
          "下表为九角最差余量。脉宽、恢复、移除和 slew 以 ns 计，电容以 pF 计，扇出以负载数计。"
          "三份用于 STA 的 Liberty 的 minimum_period/min_period 条目和运行报告同时核查；无适用弧会显示为缺项。"]
    rr=[]
    for k in ["reference","load_50","slew_0.5","io_window","derate_7.5","derate_10","unc_setup_0.5","unc_hold_0.5","duty_45","duty_55"]:
        b=summary["100"][k]
        rr.append([specs[k]["label"]]+[fmt(b["paths"][p]["slack_ns"]) for p in ("gating_setup","gating_hold")]+[fmt(b["rules"][q]["value"] if b["rules"][q] else None) for q in ("min_pulse_width","recovery","removal","max_slew","max_capacitance","max_fanout","min_period")])
    doc+=table(["场景","门控 Setup","门控 Hold","脉宽","恢复","移除","slew","cap","fanout","周期弧"],rr)
    missing=[x for x in audit["liberty"] if x["statistical_fields"]]
    doc+=["","## 模型覆盖与使用范围","","已检索当前安装的 {} 份 SKY130A HD Liberty，匹配统计字段的库为 {} 份。"
          "PDK 内按文件名筛选出的 AOCV／POCV／SOCV／LVF 候选文件为 {} 个。"
          "本轮 ±7.5% 和 ±10% 为 flat OCV 压力分析；完整统计 AOCV／POCV 仍缺与当前单元及工艺角匹配的可用模型。"
          .format(len(audit["liberty"]),len(missing),len(audit["candidate_files_by_name"])),"",
          "负载、上下游边沿和 I/O 窗口均为工程假设。实际 shuttle 位置和上层走线、主机时钟边沿及接口时序预算尚待绑定。"
          "这些结果适用于当前块级约束；真实复位释放相位对门控启动的影响归入单独的 SDF 协议实验。","",
          "逐次读取 Liberty 时存在与历史基线相同的填充单元、tap 单元黑盒提示。其他工具警告（如有）保存在机器汇总。","",
          "[角与场景汇总](summary.json) · [输入及设置清单](manifest.json) · [库核查](model_inventory.json) · [原始路径与实际 SDC 归档](sta_evidence.zip)"]
    (HERE/"STA.md").write_text("\n".join(doc)+"\n",encoding="utf8")
    bundle=HERE/"sta_evidence.zip"
    with zipfile.ZipFile(str(bundle.with_suffix(".tmp")), "w", zipfile.ZIP_DEFLATED, compresslevel=4) as z:
        for name in ("rows.json","manifest.json","model_inventory.json","summary.json","STA.md","measure.py","report.py","model_audit.py","run.log"):
            z.write(HERE/name, name)
        for directory in ("reports","sdc"):
            for p in (HERE/directory).rglob("*"):
                if p.is_file(): z.write(p, p.relative_to(HERE).as_posix())
    bundle.with_suffix(".tmp").replace(bundle)
    print("Evidence SHA256",hashlib.sha256(bundle.read_bytes()).hexdigest(),bundle.stat().st_size)


if __name__=="__main__":
    build()
