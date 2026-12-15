#!/usr/bin/env python3
"""Project-rule-driven high-voltage PCB geometry verification."""
from __future__ import annotations

import argparse
import hashlib
import heapq
import json
import math
import sys
from pathlib import Path
from typing import Any

try:
    from shapely.geometry import Point, LineString, Polygon, box
    from shapely.geometry.base import BaseGeometry
    from shapely.ops import nearest_points, transform
except ImportError:
    Point = LineString = Polygon = box = None
    BaseGeometry = Any
    nearest_points = transform = None

TOOL_NAME = "hv_geometry_check"
TOOL_VERSION = "1.0.0"
UNIT_TO_MM = {"mm": 1.0, "um": 0.001, "mil": 0.0254, "in": 25.4}
UNIT_TO_V = {"V": 1.0, "mV": 0.001, "kV": 1000.0}
CURVE_RESOLUTION = 64
MAX_VISIBILITY_NODES = 350
NUMERIC_EPSILON_MM = 1e-9


class HVGeometryError(ValueError):
    pass


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _quantity_mm(value: Any, default_unit: str | None, label: str, positive: bool = False) -> float:
    unit = default_unit
    number = value
    if isinstance(value, dict):
        number = value.get("value")
        unit = value.get("unit")
    if not _finite(number) or unit not in UNIT_TO_MM:
        raise HVGeometryError(f"{label}: finite value and supported unit are required")
    result = float(number) * UNIT_TO_MM[unit]
    if result < 0 or (positive and result <= 0):
        raise HVGeometryError(f"{label}: value must be {'positive' if positive else 'non-negative'}")
    return result

def _voltage(value: Any, label: str) -> float:
    if not isinstance(value, dict) or not _finite(value.get("value")) or value.get("unit") not in UNIT_TO_V:
        raise HVGeometryError(f"{label}: finite value and V, mV or kV unit are required")
    result = float(value["value"]) * UNIT_TO_V[value["unit"]]
    if result < 0:
        raise HVGeometryError(f"{label}: maximum potential difference must be non-negative")
    return result


def _points(values: Any, scale: float, label: str) -> list[tuple[float, float]]:
    if not isinstance(values, list) or not values:
        raise HVGeometryError(f"{label}: points are required")
    result = []
    for index, value in enumerate(values):
        if not isinstance(value, list) or len(value) != 2 or not all(_finite(v) for v in value):
            raise HVGeometryError(f"{label}: invalid point {index}")
        result.append((float(value[0]) * scale, float(value[1]) * scale))
    return result


def _ensure_valid(shape: BaseGeometry, label: str) -> BaseGeometry:
    if shape.is_empty or not shape.is_valid:
        raise HVGeometryError(f"{label}: empty or invalid geometry")
    return shape


class ShapeFactory:
    def __init__(self, scale: float, tolerance_mm: float):
        if Point is None:
            raise HVGeometryError("Shapely is required for high-voltage geometry verification")
        self.scale = scale
        self.tolerance_mm = tolerance_mm

    def _expand(self, shape: BaseGeometry, curve_radius_mm: float = 0.0) -> BaseGeometry:
        chord_error = 2 * curve_radius_mm * (1 - math.cos(math.pi / (4 * CURVE_RESOLUTION)))
        amount = self.tolerance_mm + chord_error
        if amount <= 0:
            return shape
        expanded = shape.buffer(amount, quad_segs=CURVE_RESOLUTION)
        outer_curve_radius = curve_radius_mm + amount
        buffer_error = 2 * outer_curve_radius * (1 - math.cos(math.pi / (4 * CURVE_RESOLUTION)))
        return expanded.buffer(buffer_error, cap_style=3, join_style=2, quad_segs=CURVE_RESOLUTION)

    def parse(self, data: Any, label: str) -> BaseGeometry:
        if not isinstance(data, dict):
            raise HVGeometryError(f"{label}: shape object is required")
        kind = data.get("type")
        s = self.scale
        curve_radius = 0.0
        if kind == "polygon":
            shell = _points(data.get("points"), s, label)
            holes = [_points(hole, s, label) for hole in data.get("holes", [])]
            shape = Polygon(shell, holes)
        elif kind in ("segment", "polyline"):
            points = _points(data.get("points"), s, label)
            width = _quantity_mm(data.get("width"), "mm", f"{label}.width") if isinstance(data.get("width"), dict) else float(data.get("width", 0)) * s
            if not _finite(width) or width < 0:
                raise HVGeometryError(f"{label}: invalid width")
            line = Point(points[0]) if len(points) == 1 else LineString(points)
            if width == 0:
                shape = line
            else:
                cap = data.get("cap", "round")
                cap_styles = {"round": 1, "flat": 2, "square": 3}
                if cap not in cap_styles:
                    raise HVGeometryError(f"{label}: unsupported cap {cap}")
                join = data.get("join", "round")
                join_styles = {"round": 1, "mitre": 2, "bevel": 3}
                if join not in join_styles:
                    raise HVGeometryError(f"{label}: unsupported join {join}")
                shape = line.buffer(width / 2, cap_style=cap_styles[cap], join_style=join_styles[join], quad_segs=CURVE_RESOLUTION)
                if cap == "round" or join == "round":
                    curve_radius = width / 2
        elif kind == "circle":
            center = _points([data.get("center")], s, label)[0]
            radius = _quantity_mm(data.get("radius"), "mm", f"{label}.radius", positive=True) if isinstance(data.get("radius"), dict) else float(data.get("radius", 0)) * s
            if not _finite(radius) or radius <= 0:
                raise HVGeometryError(f"{label}: invalid radius")
            shape = Point(center).buffer(radius, quad_segs=CURVE_RESOLUTION)
            curve_radius = radius
        elif kind == "ellipse":
            center = _points([data.get("center")], s, label)[0]
            rx = float(data.get("radius_x", 0)) * s
            ry = float(data.get("radius_y", 0)) * s
            rotation = float(data.get("rotation_deg", 0))
            if not all(_finite(v) for v in (rx, ry, rotation)) or rx <= 0 or ry <= 0:
                raise HVGeometryError(f"{label}: invalid ellipse parameters")
            shape = Point(0, 0).buffer(1, quad_segs=CURVE_RESOLUTION)
            shape = transform(lambda x, y, z=None: (x * rx, y * ry), shape)
            shape = transform(lambda x, y, z=None: (x * math.cos(math.radians(rotation)) - y * math.sin(math.radians(rotation)), x * math.sin(math.radians(rotation)) + y * math.cos(math.radians(rotation))), shape)
            shape = transform(lambda x, y, z=None: (x + center[0], y + center[1]), shape)
            curve_radius = max(rx, ry)
        elif kind == "rect":
            center = _points([data.get("center")], s, label)[0]
            width = float(data.get("width", 0)) * s
            height = float(data.get("height", 0)) * s
            rotation = float(data.get("rotation_deg", 0))
            if not all(_finite(v) for v in (width, height, rotation)) or width <= 0 or height <= 0:
                raise HVGeometryError(f"{label}: invalid rectangle parameters")
            shape = box(-width / 2, -height / 2, width / 2, height / 2)
            shape = transform(lambda x, y, z=None: (x * math.cos(math.radians(rotation)) - y * math.sin(math.radians(rotation)), x * math.sin(math.radians(rotation)) + y * math.cos(math.radians(rotation))), shape)
            shape = transform(lambda x, y, z=None: (x + center[0], y + center[1]), shape)
        else:
            raise HVGeometryError(f"{label}: unsupported shape type {kind}")
        return _ensure_valid(self._expand(shape, curve_radius), label)

    def outline(self, data: Any, label: str) -> BaseGeometry:
        if not isinstance(data, dict) or data.get("type") != "polygon":
            raise HVGeometryError(f"{label}: board outline must be an exact polygon")
        shape = Polygon(_points(data.get("points"), self.scale, label), [_points(hole, self.scale, label) for hole in data.get("holes", [])])
        if shape.area <= 0:
            raise HVGeometryError(f"{label}: board outline has no area")
        return _ensure_valid(shape, label)


def _vertices(shape: BaseGeometry) -> list[tuple[float, float]]:
    if shape.is_empty:
        return []
    kind = shape.geom_type
    if kind == "Point":
        return [(shape.x, shape.y)]
    if kind in ("LineString", "LinearRing"):
        return list(shape.coords)
    if kind == "Polygon":
        return list(shape.exterior.coords) + [point for ring in shape.interiors for point in ring.coords]
    if hasattr(shape, "geoms"):
        return [point for part in shape.geoms for point in _vertices(part)]
    return []


def _unique_points(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    result = {}
    for point in points:
        result[(round(point[0], 12), round(point[1], 12))] = point
    return list(result.values())


def _visibility_path(a: BaseGeometry, b: BaseGeometry, allowed: BaseGeometry) -> tuple[float, list[list[float]]]:
    nearest_a, nearest_b = nearest_points(a, b)
    starts = _unique_points(_vertices(a) + [nearest_a.coords[0]])
    goals = _unique_points(_vertices(b) + [nearest_b.coords[0]])
    starts = [point for point in starts if allowed.covers(Point(point))]
    goals = [point for point in goals if allowed.covers(Point(point))]
    if not starts or not goals:
        raise HVGeometryError("creepage endpoint is outside the usable board surface")
    points = _unique_points(starts + goals + _vertices(allowed))
    if len(points) > MAX_VISIBILITY_NODES:
        raise HVGeometryError("creepage visibility graph exceeds supported complexity")
    start_indices = {index for index, point in enumerate(points) if point in starts}
    goal_indices = {index for index, point in enumerate(points) if point in goals}
    adjacency: list[list[tuple[int, float]]] = [[] for _ in points]
    for i, p1 in enumerate(points):
        for j in range(i + 1, len(points)):
            p2 = points[j]
            line = LineString([p1, p2])
            if allowed.covers(line):
                distance = math.dist(p1, p2)
                adjacency[i].append((j, distance))
                adjacency[j].append((i, distance))
    distances = [math.inf] * len(points)
    parents: list[int | None] = [None] * len(points)
    queue = []
    for index in start_indices:
        distances[index] = 0
        heapq.heappush(queue, (0, index))
    target = None
    while queue:
        distance, index = heapq.heappop(queue)
        if distance > distances[index] + NUMERIC_EPSILON_MM:
            continue
        if index in goal_indices:
            target = index
            break
        for other, weight in adjacency[index]:
            candidate = distance + weight
            if candidate + NUMERIC_EPSILON_MM < distances[other]:
                distances[other] = candidate
                parents[other] = index
                heapq.heappush(queue, (candidate, other))
    if target is None or not math.isfinite(distances[target]):
        raise HVGeometryError("no continuous creepage path exists on the board surface")
    best_distance = distances[target]
    path = []
    while target is not None:
        path.append([round(points[target][0], 9), round(points[target][1], 9)])
        target = parents[target]
    path.reverse()
    return best_distance, path


def _creepage(a: dict, b: dict, layer: str, objects: list[dict], surface: BaseGeometry) -> tuple[float, list[list[float]]]:
    allowed = surface
    for obj in objects:
        if obj["id"] not in (a["id"], b["id"]) and layer in obj["layers"] and obj["obstacle"]:
            allowed = allowed.difference(obj["shape"])
    if allowed.is_empty:
        raise HVGeometryError("no usable board surface remains for creepage evaluation")
    nearest_a, nearest_b = nearest_points(a["shape"], b["shape"])
    direct = LineString([nearest_a.coords[0], nearest_b.coords[0]])
    if allowed.covers(direct):
        return a["shape"].distance(b["shape"]), [[round(nearest_a.x, 9), round(nearest_a.y, 9)], [round(nearest_b.x, 9), round(nearest_b.y, 9)]]
    if a["shape"].geom_type != "Point" or b["shape"].geom_type != "Point":
        raise HVGeometryError("non-direct creepage with non-point endpoints requires a continuous-endpoint solver")
    return _visibility_path(a["shape"], b["shape"], allowed)


def _base_audit(intent: dict, spec: dict, geometry_sha256: str) -> dict:
    rule_payload = {key: value for key, value in spec.items() if key != "geometry"}
    rules_sha256 = hashlib.sha256(json.dumps(rule_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {
        "project": intent.get("project"),
        "version": intent.get("version"),
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "ruleset": spec.get("ruleset", {}),
        "geometry_sha256": geometry_sha256,
        "rules_sha256": rules_sha256,
        "classification": {"complete": False, "net_count": 0},
        "results": [],
        "violations": [],
        "errors": [],
        "status": "BLOCKED",
        "summary": {"rules": 0, "layers": 0, "clearance_failures": 0, "creepage_failures": 0},
    }


def _rule_key(rule: dict) -> tuple[str, str]:
    return tuple(sorted((rule.get("net_a"), rule.get("net_b"))))


def build_high_voltage_audit(intent: dict, geometry: dict, geometry_sha256: str) -> dict:
    spec = intent.get("safety", {}).get("high_voltage", {})
    audit = _base_audit(intent, spec, geometry_sha256)
    errors = audit["errors"]
    try:
        if spec.get("applicable") is not True:
            raise HVGeometryError("high-voltage profile is not applicable")
        if not intent.get("project") or not intent.get("version"):
            raise HVGeometryError("high-voltage audit requires project and version identity")
        if not isinstance(spec.get("reason"), str) or not spec["reason"].strip():
            raise HVGeometryError("high-voltage applicability reason is required")
        geometry_spec = spec.get("geometry", {})
        if not isinstance(geometry_spec, dict):
            raise HVGeometryError("high-voltage geometry declaration is required")
        source_path = geometry.get("source_path")
        source_sha256 = geometry.get("source_sha256")
        if not isinstance(source_path, str) or not source_path or not isinstance(source_sha256, str) or not source_sha256:
            raise HVGeometryError("geometry final PCB source path and SHA256 are required")
        if source_path != geometry_spec.get("source_path") or source_sha256 != geometry_spec.get("source_sha256"):
            raise HVGeometryError("geometry does not match the declared final PCB source")
        audit["source_pcb"] = {"path": source_path, "sha256": source_sha256}
        if type(geometry.get("schema_version")) is not int or geometry.get("schema_version") != 1:
            raise HVGeometryError("geometry schema_version must be integer 1")
        scale = UNIT_TO_MM.get(geometry.get("units"))
        if scale is None:
            raise HVGeometryError("geometry units must be mm, um, mil or in")
        tolerance = _quantity_mm(geometry.get("curve_tolerance"), geometry.get("units"), "geometry.curve_tolerance")
        factory = ShapeFactory(scale, tolerance)
        ruleset = spec.get("ruleset", {})
        if not all(isinstance(ruleset.get(key), str) and ruleset.get(key).strip() for key in ("id", "version")):
            raise HVGeometryError("ruleset id and version are required")
        if not isinstance(ruleset.get("conditions"), dict) or not ruleset["conditions"]:
            raise HVGeometryError("ruleset conditions must describe the actual project environment")
        if not isinstance(ruleset.get("sources"), list) or not ruleset["sources"] or not all(isinstance(source, str) and source.strip() for source in ruleset["sources"]):
            raise HVGeometryError("ruleset sources are required")
        classes = spec.get("classes", {})
        nets = spec.get("nets", {})
        if not classes or not nets:
            raise HVGeometryError("high-voltage classes and nets are required")
        for name, data in classes.items():
            if not isinstance(data, dict) or not isinstance(data.get("hazardous"), bool):
                raise HVGeometryError(f"class {name}: hazardous boolean is required")
        expected_nets = {net for component in intent.get("components", {}).values() for net in component.get("pins", {}).values()}
        for name, data in nets.items():
            if not isinstance(data, dict) or data.get("class") not in classes:
                raise HVGeometryError(f"net {name}: valid class is required")
            if not isinstance(data.get("basis"), str) or not data["basis"].strip():
                raise HVGeometryError(f"net {name}: project-specific normal/transient/fault classification basis is required")
        missing_classification = sorted(expected_nets - set(nets))
        if missing_classification:
            errors.append(f"unclassified schematic nets: {missing_classification}")
        raw_objects = geometry.get("objects")
        if not isinstance(raw_objects, list) or not raw_objects:
            raise HVGeometryError("geometry objects are required")
        objects = []
        ids = set()
        for index, raw in enumerate(raw_objects):
            label = f"objects[{index}]"
            object_id = raw.get("id")
            net = raw.get("net")
            layers = raw.get("layers")
            if not isinstance(object_id, str) or not object_id or object_id in ids:
                raise HVGeometryError(f"{label}: unique id is required")
            if net not in nets:
                errors.append(f"unclassified geometry net: {net}")
            if not isinstance(layers, list) or not layers or not all(isinstance(layer, str) and layer for layer in layers):
                raise HVGeometryError(f"{label}: layers are required")
            ids.add(object_id)
            boundary_only = raw.get("boundary_only", False)
            obstacle = raw.get("obstacle", not boundary_only)
            if not isinstance(boundary_only, bool) or not isinstance(obstacle, bool):
                raise HVGeometryError(f"{label}: boundary_only and obstacle must be boolean")
            shape = factory.parse(raw.get("shape"), label)
            if boundary_only:
                shape = shape.boundary
            objects.append({"id": object_id, "net": net, "layers": layers, "shape": shape, "obstacle": obstacle})
        audit["classification"] = {"complete": not errors, "net_count": len(nets)}
        rules = spec.get("pair_rules")
        if not isinstance(rules, list) or not rules:
            raise HVGeometryError("pair_rules are required")
        rule_map = {}
        rule_limits = {}
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict) or not isinstance(rule.get("id"), str) or not rule["id"]:
                raise HVGeometryError(f"pair_rules[{index}]: id is required")
            if rule["id"] in rule_limits:
                raise HVGeometryError(f"duplicate pair rule id {rule['id']}")
            key = _rule_key(rule)
            if None in key or key[0] == key[1] or any(net not in nets for net in key):
                raise HVGeometryError(f"pair rule {rule['id']}: two classified nets are required")
            if key in rule_map:
                raise HVGeometryError(f"duplicate pair rule for {key}")
            rule_limits[rule["id"]] = (
                _quantity_mm(rule.get("clearance"), None, f"pair rule {rule['id']}.clearance", positive=True),
                _quantity_mm(rule.get("creepage"), None, f"pair rule {rule['id']}.creepage", positive=True),
            )
            _voltage(rule.get("max_potential_difference"), f"pair rule {rule['id']}.max_potential_difference")
            basis = rule.get("basis", {})
            if not isinstance(basis, dict) or not isinstance(basis.get("source"), str) or not basis["source"].strip() or not isinstance(basis.get("rationale"), str) or not basis["rationale"].strip():
                raise HVGeometryError(f"pair rule {rule['id']}: source and project-specific rationale are required")
            if "layers" in rule and (not isinstance(rule["layers"], list) or not rule["layers"] or not all(isinstance(layer, str) and layer for layer in rule["layers"])):
                raise HVGeometryError(f"pair rule {rule['id']}: invalid layers")
            rule_map[key] = rule
        required_pairs = set()
        net_names = sorted(nets)
        for i, net_a in enumerate(net_names):
            for net_b in net_names[i + 1:]:
                if classes[nets[net_a]["class"]]["hazardous"] or classes[nets[net_b]["class"]]["hazardous"]:
                    required_pairs.add((net_a, net_b))
        missing_rules = sorted(required_pairs - set(rule_map))
        if missing_rules:
            errors.append(f"missing high-voltage pair rules: {missing_rules}")
        if errors:
            return audit
        surfaces = {}
        for layer, surface_data in geometry.get("surfaces", {}).items():
            outline = factory.outline(surface_data.get("outline"), f"surfaces.{layer}.outline")
            cutouts = [factory.parse(cutout, f"surfaces.{layer}.cutouts[{index}]") for index, cutout in enumerate(surface_data.get("cutouts", []))]
            surface = outline
            for cutout in cutouts:
                surface = surface.difference(cutout)
            surfaces[layer] = _ensure_valid(surface, f"surfaces.{layer}")
        objects_by_net = {net: [obj for obj in objects if obj["net"] == net] for net in nets}
        for key, rule in sorted(rule_map.items()):
            net_a, net_b = key
            candidates = [(a, b, layer) for a in objects_by_net[net_a] for b in objects_by_net[net_b] for layer in a["layers"] if layer in b["layers"]]
            if not candidates:
                errors.append(f"pair rule {rule['id']}: no geometry object pair")
                continue
            layers = sorted({layer for _, _, layer in candidates})
            if "layers" in rule and set(rule["layers"]) != set(layers):
                errors.append(f"pair rule {rule['id']}: declared layers must cover every common geometry layer {layers}")
            for layer in layers:
                pairs = [(a, b) for a, b, candidate_layer in candidates if candidate_layer == layer]
                result = {"rule_id": rule["id"], "net_a": net_a, "net_b": net_b, "layer": layer}
                if not pairs:
                    errors.append(f"pair rule {rule['id']} layer {layer}: no geometry object pair")
                    continue
                distances = []
                for a, b in pairs:
                    pa, pb = nearest_points(a["shape"], b["shape"])
                    distances.append({"a": a, "b": b, "distance": a["shape"].distance(b["shape"]), "points": [[round(pa.x, 9), round(pa.y, 9)], [round(pb.x, 9), round(pb.y, 9)]]})
                nearest = min(distances, key=lambda item: item["distance"])
                actual_clearance = nearest["distance"]
                clearance_required, creepage_required = rule_limits[rule["id"]]
                clearance_margin = actual_clearance - clearance_required
                clearance_state = "PASS" if clearance_margin + NUMERIC_EPSILON_MM >= 0 else "FAIL"
                result["clearance"] = {"status": clearance_state, "actual_mm": round(actual_clearance, 9), "required_mm": clearance_required, "margin_mm": round(clearance_margin, 9), "a_object": nearest["a"]["id"], "b_object": nearest["b"]["id"], "points_mm": nearest["points"]}
                if clearance_state == "FAIL":
                    audit["violations"].append({"rule_id": rule["id"], "layer": layer, "kind": "clearance", "actual_mm": round(actual_clearance, 9), "required_mm": clearance_required})
                try:
                    if layer not in surfaces:
                        raise HVGeometryError(f"layer {layer}: board surface definition is required")
                    best_distance = math.inf
                    best_path = None
                    best_pair = None
                    blocked = []
                    for item in sorted(distances, key=lambda value: value["distance"]):
                        if item["distance"] > best_distance + NUMERIC_EPSILON_MM:
                            break
                        try:
                            distance, path = _creepage(item["a"], item["b"], layer, objects, surfaces[layer])
                        except HVGeometryError as exc:
                            blocked.append(str(exc))
                            continue
                        if distance < best_distance:
                            best_distance, best_path, best_pair = distance, path, item
                    if blocked:
                        raise HVGeometryError("; ".join(sorted(set(blocked))))
                    if best_pair is None:
                        raise HVGeometryError("no measurable creepage object pair")
                    creepage_margin = best_distance - creepage_required
                    creepage_state = "PASS" if creepage_margin + NUMERIC_EPSILON_MM >= 0 else "FAIL"
                    result["creepage"] = {"status": creepage_state, "actual_mm": round(best_distance, 9), "required_mm": creepage_required, "margin_mm": round(creepage_margin, 9), "a_object": best_pair["a"]["id"], "b_object": best_pair["b"]["id"], "path_mm": best_path}
                    if creepage_state == "FAIL":
                        audit["violations"].append({"rule_id": rule["id"], "layer": layer, "kind": "creepage", "actual_mm": round(best_distance, 9), "required_mm": creepage_required})
                except HVGeometryError as exc:
                    result["creepage"] = {"status": "BLOCKED", "actual_mm": None, "required_mm": creepage_required, "margin_mm": None}
                    errors.append(f"pair rule {rule['id']} layer {layer}: {exc}")
                audit["results"].append(result)
        audit["classification"]["complete"] = not any("unclassified" in error for error in errors)
        audit["summary"] = {"rules": len(rule_map), "layers": len(audit["results"]), "clearance_failures": sum(v["kind"] == "clearance" for v in audit["violations"]), "creepage_failures": sum(v["kind"] == "creepage" for v in audit["violations"])}
        audit["status"] = "BLOCKED" if errors else ("FAIL" if audit["violations"] else "PASS")
        return audit
    except (HVGeometryError, TypeError, ValueError, AttributeError) as exc:
        errors.append(str(exc))
        audit["status"] = "BLOCKED"
        return audit


def _delivery_path(base: Path, relative: Any, label: str) -> Path:
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise HVGeometryError(f"{label} path must stay inside the delivery directory")
    path = (base / relative).resolve()
    try:
        path.relative_to(base.resolve())
    except ValueError:
        raise HVGeometryError(f"{label} escapes the delivery directory")
    if not path.is_file() or path.stat().st_size == 0:
        raise HVGeometryError(f"{label} is missing or empty")
    return path


def run_from_intent(intent_path: Path) -> dict:
    intent_path = intent_path.resolve()
    intent = json.loads(intent_path.read_text(encoding="utf-8"))
    spec = intent.get("safety", {}).get("high_voltage", {})
    geometry_spec = spec.get("geometry", {})
    path = _delivery_path(intent_path.parent, geometry_spec.get("path"), "high-voltage geometry")
    actual_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    expected_hash = geometry_spec.get("sha256")
    if not isinstance(expected_hash, str) or expected_hash.lower() != actual_hash:
        raise HVGeometryError("high-voltage geometry SHA256 mismatch")
    source_path = _delivery_path(intent_path.parent, geometry_spec.get("source_path"), "high-voltage final PCB source")
    actual_source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    expected_source_hash = geometry_spec.get("source_sha256")
    if not isinstance(expected_source_hash, str) or expected_source_hash.lower() != actual_source_hash:
        raise HVGeometryError("high-voltage final PCB source SHA256 mismatch")
    geometry = json.loads(path.read_text(encoding="utf-8"))
    return build_high_voltage_audit(intent, geometry, actual_hash)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("design_intent", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        audit = run_from_intent(args.design_intent)
    except Exception as exc:
        print(f"HV CHECKER ERROR: {exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": audit["status"], "summary": audit["summary"], "errors": audit["errors"], "output": str(args.output)}, ensure_ascii=False))
    return 0 if audit["status"] == "PASS" else (1 if audit["status"] == "FAIL" else 2)


if __name__ == "__main__":
    raise SystemExit(main())
