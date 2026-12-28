"""Prepare an offline scan plan from STL geometry using PySLM."""

import argparse
import csv
import json
import math
import os
from itertools import chain, groupby, pairwise
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from pyslm import Part
from pyslm.geometry import BuildStyle, ContourGeometry, HatchGeometry, Layer, Model
from pyslm.hatching import Hatcher


def number(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name}: expected a finite number")
    return value


def fields(data, keys, optional=()):
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object with fields: {', '.join(keys)}")
    missing = set(keys) - data.keys()
    extra = data.keys() - set(keys) - set(optional)
    if missing or extra:
        raise ValueError(f"missing fields: {sorted(missing)}; unexpected fields: {sorted(extra)}")


def build_style(data, bid):
    style = BuildStyle()
    style.bid = bid
    style.laserPower = number(data["power_w"], "power_w")
    style.laserSpeed = number(data["speed_mm_s"], "speed_mm_s")
    if min(style.laserPower, style.laserSpeed) <= 0:
        raise ValueError("power_w and speed_mm_s must be positive")
    return style


def bounds(data, key, dimensions):
    if key not in data:
        return (-math.inf,) * dimensions, (math.inf,) * dimensions
    values = data[key]
    if not isinstance(values, list) or len(values) != 2 * dimensions:
        raise ValueError(f"{key}: expected {2 * dimensions} numbers")
    low, high = values[:dimensions], values[dimensions:]
    if any(number(a, key) >= number(b, key) for a, b in zip(low, high)):
        raise ValueError(f"{key}: lower bounds must precede upper bounds")
    return low, high


def read_settings(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    fields(data, (
        "layer_um", "hatch_spacing_mm", "hatch_angle_deg", "layer_rotation_deg",
        "contour_count", "spot_offset_mm", "hatch_inset_mm", "part", "support",
    ), ("overrides",))
    for key, minimum in (("layer_um", 1), ("contour_count", 0)):
        if type(data[key]) is not int or data[key] < minimum:
            raise ValueError(f"{key}: expected an integer >= {minimum}")
    if number(data["hatch_spacing_mm"], "hatch_spacing_mm") <= 0:
        raise ValueError("hatch_spacing_mm must be positive")
    for key in ("spot_offset_mm", "hatch_inset_mm"):
        if number(data[key], key) < 0:
            raise ValueError(f"{key} must be nonnegative")
    for key in ("hatch_angle_deg", "layer_rotation_deg"):
        data[key] = number(data[key], key) % 180

    defaults = {}
    for role in ("part", "support"):
        fields(data[role], ("power_w", "speed_mm_s"))
        defaults[role] = build_style(data[role], 1)
    overrides = data.get("overrides", [])
    if not isinstance(overrides, list):
        raise ValueError("overrides must be a list")
    rules = []
    for bid, rule in enumerate(overrides, start=2):
        fields(rule, ("power_w", "speed_mm_s"), ("role", "kind", "z_mm", "box_mm"))
        if rule.get("role") not in (None, "part", "support"):
            raise ValueError("role must be part or support")
        if rule.get("kind") not in (None, "contour", "hatch"):
            raise ValueError("kind must be contour or hatch")
        (z_min,), (z_max,) = bounds(rule, "z_mm", 1)
        (x_min, y_min), (x_max, y_max) = bounds(rule, "box_mm", 2)
        rules.append((rule.get("role"), rule.get("kind"), z_min, z_max,
                      x_min, y_min, x_max, y_max, build_style(rule, bid)))
    return data, defaults, rules


def make_hatcher(settings):
    hatcher = Hatcher()
    hatcher.hatchDistance = settings["hatch_spacing_mm"]
    hatcher.numOuterContours = settings["contour_count"]
    hatcher.numInnerContours = 0
    hatcher.spotCompensation = settings["spot_offset_mm"]
    hatcher.contourOffset = settings["spot_offset_mm"]
    hatcher.volumeOffsetHatch = settings["hatch_inset_mm"]
    hatcher.scanContourFirst = True
    return hatcher


def load_part(path):
    if path.suffix.lower() != ".stl" or not path.is_file():
        raise ValueError(f"expected an STL file: {path}")
    part = Part(path.name)
    part.setGeometry(str(path), fixGeometry=False)
    mesh = part.geometry
    if mesh.is_empty or not np.isfinite(mesh.bounds).all() or not mesh.is_volume:
        raise ValueError(f"{path}: expected a closed STL solid with outward normals")
    return part


def scan_segments(geometry):
    coords = geometry.coords
    if isinstance(geometry, ContourGeometry):
        return "contour", pairwise(coords)
    if isinstance(geometry, HatchGeometry):
        return "hatch", iter(coords.reshape(-1, 2, 2))
    raise ValueError(f"unsupported PySLM geometry: {type(geometry).__name__}")


def styled_geometry(geometry, mid, role, z, rules):
    kind, segments = scan_segments(geometry)

    def style_id(segment):
        start, end = segment
        x, y = (start + end) / 2
        for rule_role, rule_kind, z_min, z_max, x_min, y_min, x_max, y_max, style in rules:
            if (rule_role in (None, role) and rule_kind in (None, kind)
                    and z_min <= z < z_max and x_min <= x < x_max and y_min <= y < y_max):
                return style.bid
        return 1

    for bid, group in groupby(segments, key=style_id):
        pairs = np.asarray(list(group))
        if kind == "contour":
            styled = ContourGeometry(mid, bid)
            styled.coords = np.vstack((pairs[0, 0], pairs[:, 1]))
            styled.subType = geometry.subType
        else:
            styled = HatchGeometry(mid, bid)
            styled.coords = pairs.reshape(-1, 2)
        yield styled


def scan_layers(parts, settings, rules, hatcher):
    step = settings["layer_um"]
    bottom = min(part.boundingBox[2] for part, _, _ in parts)
    top = max(part.boundingBox[5] for part, _, _ in parts)
    first = math.ceil(bottom * 1000 / step - 0.5)
    last = math.floor(top * 1000 / step - 0.5)
    for index in range(first, last + 1):
        z = (index * step + step / 2) / 1000
        layer = Layer(z=index * step, id=index)
        hatcher.hatchAngle = (
            settings["hatch_angle_deg"] + index * settings["layer_rotation_deg"]
        ) % 180
        for part, role, model in parts:
            if not part.boundingBox[2] <= z < part.boundingBox[5]:
                continue
            paths = part.getVectorSlice(z, fixPolygons=False)
            sliced = hatcher.hatch(paths)
            if sliced is None:
                continue
            for geometry in sliced.geometry:
                for styled in styled_geometry(geometry, model.mid, role, z, rules):
                    layer.appendGeometry(styled)
        yield z, layer


def write_plan(output, parts, settings, rules, hatcher):
    if output.suffix.lower() != ".csv":
        raise ValueError("output must have the .csv extension")
    models = {
        model.mid: (part.name, role, {style.bid: style for style in model.buildStyles})
        for part, role, model in parts
    }
    count = 0
    temp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                dir=output.parent, delete=False) as stream:
            temp = Path(stream.name)
            writer = csv.writer(stream)
            writer.writerow(("layer", "z_mm", "order", "model_id", "source", "role",
                             "group", "kind", "style_id", "x1_mm", "y1_mm", "x2_mm",
                             "y2_mm", "power_w", "speed_mm_s"))
            for z, layer in scan_layers(parts, settings, rules, hatcher):
                order = 0
                for group, geometry in enumerate(layer.geometry, start=1):
                    source, role, styles = models[geometry.mid]
                    style = styles[geometry.bid]
                    kind, segments = scan_segments(geometry)
                    for start, end in segments:
                        if np.array_equal(start, end):
                            continue
                        order += 1
                        writer.writerow((layer.layerId, z, order, geometry.mid, source,
                                         role, group, kind, style.bid, *start, *end,
                                         style.laserPower, style.laserSpeed))
                count += order
        if count == 0:
            raise ValueError("no scan vectors; check layer thickness and hatching settings")
        os.replace(temp, output)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", type=Path, action="append", required=True, help="part STL; repeat for more")
    parser.add_argument("--support", type=Path, action="append", default=[], help="support STL; repeat for more")
    parser.add_argument("--config", type=Path, required=True, help="JSON settings")
    parser.add_argument("--output", type=Path, required=True, help="offline CSV output")
    args = parser.parse_args()
    try:
        settings, defaults, rules = read_settings(args.config)
        sources = chain(((path, "part") for path in args.part),
                        ((path, "support") for path in args.support))
        parts = []
        seen = set()
        for mid, (path, role) in enumerate(sources, start=1):
            if path.resolve() in seen:
                raise ValueError(f"duplicate STL: {path}")
            seen.add(path.resolve())
            model = Model(mid)
            model.buildStyles = [defaults[role], *(rule[-1] for rule in rules)]
            parts.append((load_part(path), role, model))
        count = write_plan(args.output, parts, settings, rules, make_hatcher(settings))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"error: {exc}\n")
    print(f"{args.output}: {count} vectors")


if __name__ == "__main__":
    main()
