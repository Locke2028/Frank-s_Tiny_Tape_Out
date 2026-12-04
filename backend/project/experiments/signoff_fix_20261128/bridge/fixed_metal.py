"""Apply contact-compatible cell swaps without moving cells or changing any wires."""
import json
from pathlib import Path
import runpy
import click
from reader import click_odb


@click.command()
@click_odb
def cli(reader):
    plan = json.loads(Path(reader.config["NPU_PADDING"]).read_text())
    timing_lib = next(paths[0] for corner, paths in reader.config["LIB"].items() if "tt_025C_1v80" in corner)
    reader.design.evalTclString("read_liberty {" + str(timing_lib) + "}")
    if plan.get("chains"):
        raise ValueError("This ECO retains all original nets")
    switches = dict(plan.get("sizing", {}), **plan.get("substitutions", {}))
    survey = runpy.run_path(str(Path(__file__).with_name("mask_access.py")))["check"]
    allowed = survey(reader.db, {name: [choice] for name, choice in switches.items()},
                     plan.get("use_free_sites", False))
    for name, choice in switches.items():
        if choice not in allowed[name]["allowed"]:
            raise ValueError((name, choice, allowed[name]))
    for name, choice in switches.items():
        inst = reader.block.findInst(name)
        location = inst.getLocation()
        if not inst.swapMaster(reader.db.findMaster("sky130_fd_sc_hd__" + choice)):
            raise ValueError((name, choice))
        inst.setLocation(*location)
    if plan.get("metal_extensions"):
        add = runpy.run_path(str(Path(__file__).with_name("extend_wire.py")))["add_extensions"]
        add(reader.block, reader.db.getTech(), Path(plan["reference_def"]).read_text(), plan["metal_extensions"])
    reader.design.evalTclString("check_placement")
    print("Contact-compatible physical substitutions:", len(switches))


if __name__ == "__main__":
    cli()
