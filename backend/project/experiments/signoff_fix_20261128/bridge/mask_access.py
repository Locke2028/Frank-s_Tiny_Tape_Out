"""Find same-site SKY130 replacements that retain every routed signal contact."""
import json
from pathlib import Path

import odb


def access_points(net):
    decoder = odb.dbWireDecoder()
    wire = net.getWire()
    if wire is None:
        return []
    decoder.begin(wire)
    points = []
    xy = None
    while True:
        op = decoder.next()
        if op == decoder.END_DECODE:
            break
        if op in (decoder.POINT, decoder.POINT_EXT):
            xy = decoder.getPoint()
        elif op in (decoder.TECH_VIA, decoder.VIA):
            via = decoder.getTechVia() if op == decoder.TECH_VIA else decoder.getVia()
            if xy is not None and via.getBottomLayer().getName() == "li1":
                points.append(tuple(xy))
    return sorted(set(points))


def pin_rectangles(term):
    return [rect for layer, rect in term.getGeometries() if layer.getName() == "li1"]


def contains(rectangles, point):
    x, y = point
    return any(rect.xMin() <= x <= rect.xMax() and rect.yMin() <= y <= rect.yMax()
               for rect in rectangles)


def shape(term):
    return {(layer.getName(), rect.xMin(), rect.yMin(), rect.xMax(), rect.yMax())
            for layer, rect in term.getGeometries()}


def check(db, request, use_free_sites=False):
    block = db.getChip().getBlock()
    cache = {}
    results = {}
    boxes = [inst.getBBox() for inst in block.getInsts()]
    boxes.extend(obstruction.getBBox() for obstruction in block.getBlockages())
    for name, options in request.items():
        inst = block.findInst(name)
        if inst is None:
            raise ValueError(name)
        master = inst.getMaster()
        origin = tuple(inst.getLocation())
        width = master.getWidth()
        if use_free_sites:
            bounds = inst.getBBox()
            right = min((box.xMin() for box in boxes if box.xMin() >= bounds.xMax()
                         and box.yMin() < bounds.yMax() and box.yMax() > bounds.yMin()),
                        default=block.getCoreArea().xMax())
            width = min(block.getCoreArea().xMax(), right) - bounds.xMin()
        pins = {}
        old_shapes = {}
        for term in inst.getITerms():
            net = term.getNet()
            if net is None or term.getSigType() in ("POWER", "GROUND"):
                continue
            if net.getName() not in cache:
                cache[net.getName()] = access_points(net)
            rects = pin_rectangles(term)
            name_on_cell = term.getMTerm().getName()
            old_shapes[name_on_cell] = shape(term)
            pins[name_on_cell] = [xy for xy in cache[net.getName()] if contains(rects, xy)]
        allowed = []
        if pins:
            for choice in options:
                target = db.findMaster("sky130_fd_sc_hd__" + choice)
                if not target or target.getWidth() > width or target.getHeight() != master.getHeight():
                    continue
                if target.getName() != inst.getMaster().getName():
                    if not inst.swapMaster(target):
                        raise ValueError((name, choice))
                    inst.setLocation(*origin)
                if all((old_shapes[pin] and old_shapes[pin] == shape(inst.findITerm(pin)))
                       or (points and all(contains(pin_rectangles(inst.findITerm(pin)), xy) for xy in points))
                       for pin, points in pins.items()):
                    allowed.append(choice)
            if inst.getMaster().getName() != master.getName():
                if not inst.swapMaster(master):
                    raise ValueError("Unable to restore " + name)
                inst.setLocation(*origin)
        results[name] = dict(original=master.getName().split("__")[-1], contacts=pins,
                             width_available_dbu=width, allowed=allowed)
    return results


def survey(odb_path, request_path, output, use_free_sites=False):
    db = odb.dbDatabase.create()
    odb.read_db(db, str(odb_path))
    result = check(db, json.loads(Path(request_path).read_text()), use_free_sites)
    Path(output).write_text(json.dumps(result, indent=2) + "\n")
