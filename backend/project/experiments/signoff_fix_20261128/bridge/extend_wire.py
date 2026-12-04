"""Extend a routed signal on the same layer from an existing DEF segment endpoint."""
import re
import odb


def add_extensions(block, tech, definition, changes):
    nets = re.search(r"(?ms)^NETS \d+\s*;(.*?)^END NETS", definition).group(1)
    for change in changes:
        name, layer = change["net"], change["layer"]
        start, end = tuple(change["start"]), tuple(change["end"])
        if sum(a != b for a, b in zip(start, end)) != 1:
            raise ValueError(("Expected a straight wire", start, end))
        record = re.search(r"(?ms)^\s*- " + re.escape(name) + r"\s+.*?;", nets).group()
        pattern = r"(?:\+ (?:ROUTED|FIXED)|NEW) " + re.escape(layer) + r"\s+\(\s*(\d+)\s+(\d+)\s*\)\s+\(\s*(\*|\d+)\s+(\*|\d+)(?:\s+\d+)?\s*\)"
        endpoints = set()
        for x, y, u, v in re.findall(pattern, record):
            endpoints.update(((int(x), int(y)), (int(x if u == "*" else u), int(y if v == "*" else v))))
        if start not in endpoints:
            raise ValueError(("No wire endpoint", name, layer, start))
        net = block.findNet(name)
        if net.isSpecial() or net.getSigType() in ("POWER", "GROUND"):
            raise ValueError(name)
        wire = net.getWire()
        old = wire.getLength()
        encoder = odb.dbWireEncoder()
        encoder.append(wire)
        encoder.newPath(tech.findLayer(layer), "ROUTED")
        encoder.addPoint(*start)
        encoder.addPoint(*end)
        encoder.end()
        added = sum(abs(a - b) for a, b in zip(start, end))
        if wire.getLength() - old != added:
            raise ValueError(("Unexpected wire length", name, old, wire.getLength()))
        print("Extended", name, layer, start, end, "DBU", added)
