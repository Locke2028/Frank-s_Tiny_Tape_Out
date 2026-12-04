#!/usr/bin/env python3
"""Run the original 15 Tiny Tapeout checks with pinned tools on fresh final outputs.

Host Python 3.11 runs the official Python checker. Magic/KLayout execute in the
same immutable LibreLane image as the backend. No commercial tools are used.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import traceback
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
TOP = "tt_um_tiny_bw_classifier"
SOURCE_URL = "https://github.com/TinyTapeout/tt-support-tools.git"
SOURCE_COMMIT = "01d5d2814fa9dd61e9d211e0b235a4a592a9316a"
SOURCE_HASHES = {
    "precheck/requirements.txt": "c293754de101b7a22bb25261718a7aa2801cc4f4defa5b7f7d92b40312d8e463",
    "precheck/precheck.py": "373d64678888bab22b38bbb3751ecb04293d76a4c2a960766f1825f6e85a8c6a",
    "tech/sky130A/def/tt_block_1x1_pg.def": "8553d36f040373e9f8be4cc072043e8ed0a5f77418ab58d0757d80473942299c",
}
EXPECTED_CHECKS = (
    "Magic DRC", "KLayout FEOL", "KLayout BEOL", "KLayout offgrid",
    "KLayout pin label overlapping drawing", "KLayout zero area", "KLayout Checks",
    "Pin check", "Boundary check", "Power pin check", "Layer check", "Cell name check",
    "urpm/nwell check", "Analog pin check", "Verilog syntax check",
)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")

def under_root(value, label):
    path = Path(value).resolve()
    try:
        path.relative_to(ROOT)
    except ValueError:
        raise ValueError(label + " must be inside the repository: " + str(path))
    if path == ROOT:
        raise ValueError(label + " cannot be the repository root")
    return path

def command(args, log, cwd=None, env=None):
    with log.open("a") as output:
        output.write("COMMAND " + json.dumps(list(map(str, args))) + "\n")
        output.flush()
        result = subprocess.run(list(map(str, args)), cwd=str(cwd) if cwd else None,
                                env=env, stdout=output, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError("Command failed with exit {}. See {}".format(result.returncode, log))

def get_source(tools, log):
    source = tools / ("tt-support-tools-" + SOURCE_COMMIT)
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if not source.exists():
        source.mkdir(parents=True)
        command(["git", "init", str(source)], log, env=env)
        command(["git", "remote", "add", "origin", SOURCE_URL], log, cwd=source, env=env)
        command(["git", "fetch", "--depth", "1", "origin", SOURCE_COMMIT], log, cwd=source, env=env)
        command(["git", "checkout", "--detach", "FETCH_HEAD"], log, cwd=source, env=env)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(source), text=True).strip()
    if actual != SOURCE_COMMIT:
        raise RuntimeError("Precheck source commit does not match the pinned revision")
    command(["git", "diff", "--exit-code", "HEAD", "--", "precheck", "tech"], log, cwd=source, env=env)
    for filename, expected in SOURCE_HASHES.items():
        if digest(source / filename) != expected:
            raise RuntimeError("Pinned precheck source hash mismatch: " + filename)
    return source

def get_python(tools, source, log):
    requirement = source / "precheck/requirements.txt"
    environment = tools / ("precheck-py311-" + SOURCE_HASHES["precheck/requirements.txt"][:12])
    python = environment / "bin/python"
    if not environment.exists():
        command([sys.executable, "-m", "venv", str(environment)], log)
    if not python.is_file():
        raise RuntimeError("Incomplete precheck virtual environment: " + str(environment))
    command([python, "-m", "pip", "install", "--disable-pip-version-check", "-r", requirement], log)
    expected = dict(re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([^\s#]+)\s*$", requirement.read_text()))
    expression = "import importlib.metadata as m,json;print(json.dumps({x:m.version(x) for x in " + repr(sorted(expected)) + "}))"
    actual = json.loads(subprocess.check_output([str(python), "-c", expression], text=True))
    if actual != expected:
        raise RuntimeError("Installed precheck Python dependencies do not match the pinned requirements")
    return python, actual

def start_container(out, image, pdk, engine, status):
    name = "tiny-npu-precheck-" + str(os.getpid()) + "-" + uuid.uuid4().hex[:10]
    temporary = out / "tmp"
    temporary.mkdir()
    options = ["run", "--detach", "--rm", "--pull=never", "--name", name,
               "--network", "none", "--user", str(os.getuid()) + ":" + str(os.getgid()),
               "--mount", "type=bind,src=" + str(ROOT) + ",dst=" + str(ROOT),
               "--mount", "type=bind,src=" + str(pdk) + ",dst=" + str(pdk) + ",readonly",
               "--workdir", str(ROOT), "-e", "PDK_ROOT=" + str(pdk), "-e", "PDK=sky130A",
               "-e", "OMP_NUM_THREADS=1", "-e", "OPENBLAS_NUM_THREADS=1", "-e", "MKL_NUM_THREADS=1",
               "-e", "HOME=/tmp", "-e", "XDG_CACHE_HOME=/tmp",
               "-e", "TMPDIR=" + str(temporary), "-e", "TMP=" + str(temporary), "-e", "TEMP=" + str(temporary)]
    if Path(engine[0]).name == "podman":
        options += ["--userns=keep-id", "--security-opt", "label=disable"]
    command(engine + options + [image, "sleep", "infinity"], out / "dependencies.log")
    status["native_container"] = name
    config = {"repo": str(ROOT), "pdk_root": str(pdk), "engine": engine, "image": image,
              "container": name, "temporary_directory": str(temporary), "network": "none"}
    save(out / "native_config.json", config)
    return name, temporary

def write_wrappers(out):
    code = r'''import json,os,sys
from pathlib import Path
out=Path(__file__).resolve().parent.parent
config=json.loads((out/'native_config.json').read_text())
tool=Path(sys.argv[0]).name
args=['thr=1' if tool=='klayout' and value.startswith('thr=') else value for value in sys.argv[1:]]
cmd=config['engine']+['exec','--workdir',os.getcwd(),config['container'],tool]+args
with (out/'native_commands.jsonl').open('a') as output:
    output.write(json.dumps({'tool':tool,'cwd':os.getcwd(),'arguments':args,'command':cmd})+'\n')
os.execv(cmd[0],cmd)
'''
    directory = out / "bin"
    directory.mkdir()
    for name in ("magic", "klayout"):
        path = directory / name
        path.write_text("#!" + sys.executable + "\n" + code)
        path.chmod(0o755)
    return directory

def parse_checks(report):
    elements = ET.parse(report).findall(".//testcase")
    checks = []
    for element in elements:
        errors = list(element.findall("error")) + list(element.findall("failure")) + list(element.findall("skipped"))
        checks.append({"name": element.get("name"), "passed": not errors,
                       "seconds": element.get("time"),
                       "errors": [{"kind": x.tag, "message": x.get("message", ""), "detail": x.text or ""} for x in errors]})
    if len(checks) != len(EXPECTED_CHECKS) or set(x["name"] for x in checks) != set(EXPECTED_CHECKS):
        raise RuntimeError("Expected exactly the original 15 Sky130 checks; received " + repr([x["name"] for x in checks]))
    return checks

def run(args, out, final, status):
    log = out / "dependencies.log"
    pdk = Path(args.pdk_root).resolve()
    if not (pdk / "sky130A/libs.tech/magic/sky130A.magicrc").is_file():
        raise ValueError("Expected a prepared Sky130 PDK root containing sky130A/")
    engine = json.loads(args.engine_prefix) if args.engine_prefix else [args.engine]
    if not isinstance(engine, list) or not engine or any(not isinstance(value, str) or not value for value in engine):
        raise ValueError("--engine-prefix must be a nonempty JSON list of command arguments")
    executable = shutil.which(engine[0])
    if not executable:
        raise ValueError("Container engine is not on PATH: " + engine[0])
    engine[0] = executable
    if not re.fullmatch(r"[^\s]+@sha256:[0-9a-f]{64}", args.image):
        raise ValueError("--image must use an immutable image@sha256:digest reference")
    tools = under_root(args.tools_root, "--tools-root")
    tools.mkdir(parents=True, exist_ok=True)
    source = get_source(tools, log)
    python, versions = get_python(tools, source, log)
    status.update(precheck_source_commit=SOURCE_COMMIT, source_sha256=SOURCE_HASHES,
                  python_dependencies=versions, tool_image=args.image, pdk_root=str(pdk))
    info = ROOT / "info.yaml"
    data = json.loads(subprocess.check_output([str(python), "-c", "import json,yaml,sys;print(json.dumps(yaml.safe_load(open(sys.argv[1]))))", str(info)], text=True))
    project = data["project"]
    if project.get("top_module") != TOP or project.get("tiles") != "1x1" or project.get("analog_pins", 0) != 0 or project.get("uses_vapwr", project.get("uses_3v3", False)):
        raise ValueError("info.yaml must describe the original digital 1x1 tt_um_tiny_bw_classifier design")
    copied = out / "tools"
    copied.mkdir()
    for directory in ("precheck", "tech"):
        shutil.copytree(source / directory, copied / directory,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    inputs = out / "input"
    inputs.mkdir()
    status["inputs"] = {}
    for kind, suffix in (("gds", ".gds"), ("lef", ".lef"), ("pnl", ".pnl.v")):
        original = final / kind / (TOP + suffix)
        target = inputs / (TOP + (".v" if kind == "pnl" else suffix))
        value = digest(original)
        shutil.copyfile(original, target)
        if digest(target) != value:
            raise RuntimeError("Copied precheck input differs: " + kind)
        status["inputs"][kind] = {"source": str(original), "input": str(target), "sha256": value}
    shutil.copyfile(info, inputs / "info.yaml")
    status["inputs"]["info"] = {"source": str(info), "input": str(inputs / "info.yaml"), "sha256": digest(info)}
    container, temporary = start_container(out, args.image, pdk, engine, status)
    try:
        wrappers = write_wrappers(out)
        env = dict(os.environ, PATH=str(wrappers) + os.pathsep + str(python.parent) + os.pathsep + os.environ.get("PATH", ""),
                   PDK_ROOT=str(pdk), PDK="sky130A", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1",
                   OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
                   XDG_CACHE_HOME=str(out / "cache"), TMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary))
        cmd = [str(python), str(copied / "precheck/precheck.py"), "--gds", str(inputs / (TOP + ".gds")), "--tech", "sky130A"]
        status["command"] = cmd
        status["temporary_directory"] = str(temporary)
        save(out / "verification.json", status)
        with (out / "precheck.log").open("w") as output:
            result = subprocess.run(cmd, cwd=str(copied / "precheck"), env=env, stdout=output, stderr=subprocess.STDOUT)
    finally:
        with (out / "dependencies.log").open("a") as output:
            cleanup = subprocess.run(engine + ["rm", "--force", container], stdout=output, stderr=subprocess.STDOUT)
        status["native_container_removed"] = cleanup.returncode == 0
    status["exit_code"] = result.returncode
    reports = out / "reports"
    shutil.copytree(copied / "precheck/reports", reports)
    checks = parse_checks(reports / "results.xml")
    status["checks"] = checks
    status["checks_total"] = len(checks)
    status["checks_passed"] = sum(x["passed"] for x in checks)
    status["inputs_unchanged"] = all(digest(Path(x["source"])) == digest(Path(x["input"])) == x["sha256"] for x in status["inputs"].values())
    status["passed"] = result.returncode == 0 and all(x["passed"] for x in checks) and status["inputs_unchanged"]
    status["status"] = "passed" if status["passed"] else "failed"
    status["results_md"] = (reports / "results.md").read_text()
    return 0 if status["passed"] else 1

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="Pinned LibreLane image@sha256:digest used by the backend")
    parser.add_argument("--pdk-root", required=True, help="Host PDK directory containing sky130A/")
    parser.add_argument("--final", default="build/final_version/final")
    parser.add_argument("--out", default="build/final_version/precheck")
    parser.add_argument("--tools-root", default="build/tools")
    parser.add_argument("--engine", choices=("docker", "podman"), default="docker")
    parser.add_argument("--engine-prefix", help="Optional JSON command prefix, for example a local Podman storage configuration")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11):
        parser.error("Use host Python 3.11 for the pinned precheck dependencies")
    os.chdir(ROOT)
    out = under_root(args.out, "--out")
    final = under_root(args.final, "--final")
    if out.exists():
        parser.error("Select a fresh output directory; refusing to reuse " + str(out))
    out.mkdir(parents=True)
    status = {"status": "running", "passed": False, "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "expected_checks": list(EXPECTED_CHECKS), "final": str(final), "output": str(out)}
    save(out / "verification.json", status)
    try:
        result = run(args, out, final, status)
    except Exception as error:
        status.update(status="failed", passed=False, error=str(error), traceback=traceback.format_exc())
        result = 1
    status["finished_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    save(out / "verification.json", status)
    save(out / "summary.json", status)
    print(json.dumps({k: v for k, v in status.items() if k not in ("results_md", "traceback")}, indent=2))
    if result:
        print("Precheck failed; inspect " + str(out / "precheck.log") + " and " + str(out / "dependencies.log"), file=sys.stderr)
    return result

if __name__ == "__main__":
    sys.exit(main())
