import copy
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hv_geometry_check import build_high_voltage_audit
from shapely.geometry import LineString, Point, box


def make_intent(clearance=2.0, creepage=2.0):
    return {
        "project": "Synthetic",
        "version": "Synthetic",
        "components": {"U1": {"pins": {"1": "A", "2": "B"}}},
        "safety": {"high_voltage": {
            "applicable": True,
            "reason": "Synthetic hazardous-energy classification",
            "ruleset": {
                "id": "synthetic-rules",
                "version": "1",
                "conditions": {"insulation": "test-defined", "environment": "test-defined"},
                "sources": ["synthetic rule derivation"],
            },
            "classes": {"HV": {"hazardous": True}, "LV": {"hazardous": False}},
            "nets": {"A": {"class": "HV", "basis": "synthetic normal/transient/fault potentials"}, "B": {"class": "LV", "basis": "synthetic low-voltage reference domain"}},
            "pair_rules": [{
                "id": "A-B",
                "net_a": "A",
                "net_b": "B",
                "clearance": {"value": clearance, "unit": "mm"},
                "creepage": {"value": creepage, "unit": "mm"},
                "max_potential_difference": {"value": 1, "unit": "kV"},
                "basis": {"source": "synthetic calculation", "rationale": "test-specific acceptance limit"},
            }],
            "geometry": {
                "path": "geometry.json", "sha256": "synthetic-geometry-hash",
                "source_path": "synthetic.epcb2", "source_sha256": "synthetic-source-hash",
            },
        }}
    }


def rect(center, width=2, height=2, rotation=0):
    return {"type": "rect", "center": center, "width": width, "height": height, "rotation_deg": rotation}


def make_geometry(shape_a=None, cutouts=None):
    return {
        "schema_version": 1,
        "source_path": "synthetic.epcb2",
        "source_sha256": "synthetic-source-hash",
        "units": "mm",
        "curve_tolerance": 0,
        "surfaces": {"F.Cu": {
            "outline": {"type": "polygon", "points": [[0, 0], [40, 0], [40, 40], [0, 40]]},
            "cutouts": cutouts or [],
        }},
        "objects": [
            {"id": "a", "net": "A", "layers": ["F.Cu"], "shape": shape_a or rect([5, 20])},
            {"id": "b", "net": "B", "layers": ["F.Cu"], "shape": rect([15, 20])},
        ],
    }


class HVGeometryTests(unittest.TestCase):
    def evaluate(self, intent=None, geometry=None):
        return build_high_voltage_audit(intent or make_intent(), geometry or make_geometry(), "synthetic-hash")

    def test_project_rule_passes_at_exact_threshold(self):
        audit = self.evaluate(make_intent(8, 8))
        self.assertEqual("PASS", audit["status"], audit["errors"])
        self.assertEqual(8, audit["results"][0]["clearance"]["actual_mm"])
        self.assertEqual(8, audit["results"][0]["creepage"]["actual_mm"])

    def test_same_geometry_uses_current_project_rule(self):
        self.assertEqual("PASS", self.evaluate(make_intent(7, 7))["status"])
        self.assertEqual("FAIL", self.evaluate(make_intent(9, 7))["status"])

    def test_clearance_failure_is_independent(self):
        audit = self.evaluate(make_intent(9, 8))
        result = audit["results"][0]
        self.assertEqual("FAIL", result["clearance"]["status"])
        self.assertEqual("PASS", result["creepage"]["status"])

    def test_creepage_failure_is_independent(self):
        audit = self.evaluate(make_intent(8, 9))
        result = audit["results"][0]
        self.assertEqual("PASS", result["clearance"]["status"])
        self.assertEqual("FAIL", result["creepage"]["status"])

    def test_creepage_routes_around_cutout(self):
        cutout = {"type": "polygon", "points": [[4, -1], [6, -1], [6, 1], [4, 1]]}
        geometry = make_geometry(cutouts=[cutout])
        geometry["surfaces"]["F.Cu"]["outline"]["points"] = [[-20, -20], [20, -20], [20, 20], [-20, 20]]
        geometry["objects"][0]["shape"] = {"type": "segment", "points": [[0, 0]], "width": 0}
        geometry["objects"][1]["shape"] = {"type": "segment", "points": [[10, 0]], "width": 0}
        audit = self.evaluate(make_intent(10, 10.3), geometry)
        result = audit["results"][0]
        self.assertEqual(10, result["clearance"]["actual_mm"])
        self.assertAlmostEqual(10.2462112512, result["creepage"]["actual_mm"], places=8)
        self.assertEqual("FAIL", result["creepage"]["status"])
        self.assertEqual("PASS", self.evaluate(make_intent(10, 10.24), geometry)["status"])

    def test_non_direct_area_endpoint_creepage_is_blocked(self):
        cutout = {"type": "polygon", "points": [[8, 0], [12, 0], [12, 30], [8, 30]]}
        audit = self.evaluate(make_intent(8, 9), make_geometry(cutouts=[cutout]))
        self.assertEqual("BLOCKED", audit["status"])
        self.assertEqual("BLOCKED", audit["results"][0]["creepage"]["status"])

    def test_disconnected_surface_blocks_creepage(self):
        cutout = {"type": "polygon", "points": [[8, 0], [12, 0], [12, 40], [8, 40]]}
        geometry = make_geometry(cutouts=[cutout])
        geometry["objects"][0]["shape"] = {"type": "segment", "points": [[5, 20]], "width": 0}
        geometry["objects"][1]["shape"] = {"type": "segment", "points": [[15, 20]], "width": 0}
        audit = self.evaluate(make_intent(), geometry)
        self.assertEqual("BLOCKED", audit["status"])
        self.assertEqual("BLOCKED", audit["results"][0]["creepage"]["status"])

    def test_supported_shapes_and_degenerate_segment(self):
        shapes = [
            {"type": "circle", "center": [5, 20], "radius": 1},
            {"type": "ellipse", "center": [5, 20], "radius_x": 1, "radius_y": 2, "rotation_deg": 30},
            rect([5, 20], rotation=45),
            {"type": "segment", "points": [[5, 20], [5, 20]], "width": 2, "cap": "round"},
            {"type": "polyline", "points": [[4, 20], [5, 20]], "width": 1, "cap": "flat"},
        ]
        for shape in shapes:
            with self.subTest(shape=shape["type"]):
                audit = self.evaluate(make_intent(2, 2), make_geometry(shape_a=shape))
                self.assertEqual("PASS", audit["status"], audit["errors"])

    def test_mil_geometry_is_converted_without_rule_changes(self):
        geometry = {
            "schema_version": 1, "source_path": "synthetic.epcb2", "source_sha256": "synthetic-source-hash", "units": "mil", "curve_tolerance": 0,
            "surfaces": {"F.Cu": {"outline": {"type": "polygon", "points": [[0, 0], [2000, 0], [2000, 2000], [0, 2000]]}, "cutouts": []}},
            "objects": [
                {"id": "a", "net": "A", "layers": ["F.Cu"], "shape": rect([200, 1000], 80, 80)},
                {"id": "b", "net": "B", "layers": ["F.Cu"], "shape": rect([600, 1000], 80, 80)},
            ],
        }
        audit = self.evaluate(make_intent(8.128, 8.128), geometry)
        self.assertEqual("PASS", audit["status"], audit["errors"])
        self.assertAlmostEqual(8.128, audit["results"][0]["clearance"]["actual_mm"], places=6)

    def test_unknown_shape_is_blocked(self):
        geometry = make_geometry(shape_a={"type": "unknown", "points": []})
        self.assertEqual("BLOCKED", self.evaluate(geometry=geometry)["status"])

    def test_missing_surface_is_blocked(self):
        geometry = make_geometry()
        geometry["surfaces"] = {}
        self.assertEqual("BLOCKED", self.evaluate(geometry=geometry)["status"])

    def test_unclassified_geometry_net_is_blocked(self):
        geometry = make_geometry()
        geometry["objects"].append({"id": "c", "net": "C", "layers": ["F.Cu"], "shape": rect([25, 20])})
        audit = self.evaluate(geometry=geometry)
        self.assertEqual("BLOCKED", audit["status"])
        self.assertTrue(any("unclassified geometry net" in error for error in audit["errors"]))

    def test_missing_hazardous_pair_rule_is_blocked(self):
        intent = make_intent()
        intent["components"]["U1"]["pins"]["3"] = "C"
        intent["safety"]["high_voltage"]["nets"]["C"] = {"class": "LV", "basis": "synthetic third net"}
        geometry = make_geometry()
        geometry["objects"].append({"id": "c", "net": "C", "layers": ["F.Cu"], "shape": rect([25, 20])})
        audit = self.evaluate(intent, geometry)
        self.assertEqual("BLOCKED", audit["status"])
        self.assertTrue(any("missing high-voltage pair rules" in error for error in audit["errors"]))

    def test_declared_pair_without_objects_is_blocked(self):
        intent = make_intent()
        intent["safety"]["high_voltage"]["nets"]["C"] = {"class": "LV", "basis": "synthetic third net"}
        intent["safety"]["high_voltage"]["pair_rules"].append({
            "id": "A-C", "net_a": "A", "net_b": "C",
            "clearance": {"value": 2, "unit": "mm"}, "creepage": {"value": 2, "unit": "mm"},
            "max_potential_difference": {"value": 1, "unit": "kV"},
            "basis": {"source": "synthetic calculation", "rationale": "test missing objects"},
        })
        self.assertEqual("BLOCKED", self.evaluate(intent)["status"])

    def test_rule_basis_and_conditions_are_mandatory(self):
        intent = make_intent()
        intent["safety"]["high_voltage"]["ruleset"]["conditions"] = {}
        self.assertEqual("BLOCKED", self.evaluate(intent)["status"])

    def test_net_basis_and_pair_voltage_are_mandatory(self):
        intent = make_intent()
        del intent["safety"]["high_voltage"]["nets"]["A"]["basis"]
        self.assertEqual("BLOCKED", self.evaluate(intent)["status"])
        intent = make_intent()
        del intent["safety"]["high_voltage"]["pair_rules"][0]["max_potential_difference"]
        self.assertEqual("BLOCKED", self.evaluate(intent)["status"])

    def test_rule_hash_is_stable_and_tracks_project_basis(self):
        first = make_intent()
        second = copy.deepcopy(first)
        audit_a = self.evaluate(first)
        audit_b = self.evaluate(first)
        self.assertEqual(audit_a, audit_b)
        second["safety"]["high_voltage"]["nets"]["A"]["basis"] = "changed project fault analysis"
        self.assertNotEqual(audit_a["rules_sha256"], self.evaluate(second)["rules_sha256"])

    def test_curve_export_tolerance_is_conservative(self):
        geometry = make_geometry()
        geometry["curve_tolerance"] = 0.1
        audit = self.evaluate(make_intent(8, 8), geometry)
        self.assertEqual("FAIL", audit["results"][0]["clearance"]["status"])
        self.assertLessEqual(audit["results"][0]["clearance"]["actual_mm"], 7.8)
        self.assertGreater(audit["results"][0]["clearance"]["actual_mm"], 7.79)

    def test_flat_cap_round_join_is_conservative_at_threshold(self):
        points = [[5, 20], [5, 25], [10, 25]]
        shape = {"type": "polyline", "points": points, "width": 2, "cap": "flat", "join": "round"}
        reference_shape = LineString(points).buffer(1, cap_style=2, join_style=1, quad_segs=4096)
        reference = reference_shape.distance(box(14, 19, 16, 21))
        geometry = make_geometry(shape_a=shape)
        intent = make_intent(2, 2)
        actual = self.evaluate(intent, geometry)["results"][0]["clearance"]["actual_mm"]
        self.assertLess(actual, reference)
        intent["safety"]["high_voltage"]["pair_rules"][0]["clearance"]["value"] = (actual + reference) / 2
        self.assertEqual("FAIL", self.evaluate(intent, geometry)["results"][0]["clearance"]["status"])

    def test_tolerance_only_corner_expansion_is_conservative(self):
        angle = math.radians(225 + 90 / 64 / 2)
        point = [4 + 2.5 * math.cos(angle), 4 + 2.5 * math.sin(angle)]
        geometry = make_geometry(shape_a=rect([5, 5]))
        geometry["curve_tolerance"] = 1
        geometry["objects"][1]["shape"] = {"type": "segment", "points": [point], "width": 0}
        reference = box(4, 4, 6, 6).buffer(1, quad_segs=4096).distance(Point(point).buffer(1, quad_segs=4096))
        intent = make_intent(reference, 0.1)
        audit = self.evaluate(intent, geometry)
        actual = audit["results"][0]["clearance"]["actual_mm"]
        self.assertLess(actual, reference)
        self.assertEqual("FAIL", audit["results"][0]["clearance"]["status"])

    def test_requested_layer_without_object_pair_is_blocked(self):
        intent = make_intent()
        intent["safety"]["high_voltage"]["pair_rules"][0]["layers"] = ["B.Cu"]
        self.assertEqual("BLOCKED", self.evaluate(intent)["status"])

    def test_rule_cannot_exclude_another_common_layer(self):
        intent = make_intent()
        intent["safety"]["high_voltage"]["pair_rules"][0]["layers"] = ["F.Cu"]
        geometry = make_geometry()
        geometry["objects"][0]["layers"] = ["F.Cu"]
        geometry["objects"][1]["layers"] = ["F.Cu"]
        geometry["objects"].extend([
            {"id": "a-bottom", "net": "A", "layers": ["B.Cu"], "shape": rect([5, 20])},
            {"id": "b-bottom", "net": "B", "layers": ["B.Cu"], "shape": rect([5, 20])},
        ])
        geometry["surfaces"]["B.Cu"] = copy.deepcopy(geometry["surfaces"]["F.Cu"])
        audit = self.evaluate(intent, geometry)
        self.assertEqual("BLOCKED", audit["status"])
        self.assertEqual({"F.Cu", "B.Cu"}, {result["layer"] for result in audit["results"]})
        bottom = next(result for result in audit["results"] if result["layer"] == "B.Cu")
        self.assertEqual(0, bottom["clearance"]["actual_mm"])
        del intent["safety"]["high_voltage"]["pair_rules"][0]["layers"]
        self.assertEqual("FAIL", self.evaluate(intent, geometry)["status"])

    def test_non_boolean_object_flags_are_blocked(self):
        for key, value in (("obstacle", "true"), ("boundary_only", "false")):
            with self.subTest(key=key):
                geometry = make_geometry()
                geometry["objects"][0][key] = value
                self.assertEqual("BLOCKED", self.evaluate(geometry=geometry)["status"])

    def test_standalone_reason_and_source_binding_are_mandatory(self):
        intent = make_intent()
        intent["safety"]["high_voltage"]["reason"] = ""
        self.assertEqual("BLOCKED", self.evaluate(intent)["status"])
        geometry = make_geometry()
        geometry["source_sha256"] = "stale-source"
        self.assertEqual("BLOCKED", self.evaluate(geometry=geometry)["status"])

    def test_board_edge_boundary_is_evaluated(self):
        intent = make_intent(4, 4)
        hv = intent["safety"]["high_voltage"]
        hv["nets"]["EDGE"] = {"class": "LV", "basis": "synthetic accessible board boundary"}
        hv["pair_rules"][0]["clearance"] = {"value": 8, "unit": "mm"}
        hv["pair_rules"][0]["creepage"] = {"value": 8, "unit": "mm"}
        hv["pair_rules"].append({
            "id": "A-EDGE", "net_a": "A", "net_b": "EDGE",
            "clearance": {"value": 4, "unit": "mm"}, "creepage": {"value": 4, "unit": "mm"},
            "max_potential_difference": {"value": 1, "unit": "kV"},
            "basis": {"source": "synthetic calculation", "rationale": "test board-edge boundary"},
        })
        geometry = make_geometry()
        geometry["objects"].append({
            "id": "edge", "net": "EDGE", "layers": ["F.Cu"], "boundary_only": True, "obstacle": False,
            "shape": {"type": "polygon", "points": [[0, 0], [40, 0], [40, 40], [0, 40]]},
        })
        audit = self.evaluate(intent, geometry)
        self.assertEqual("PASS", audit["status"], audit["errors"])
        self.assertEqual(2, len(audit["results"]))

    def test_command_line_generates_release_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            intent = make_intent()
            geometry = make_geometry()
            source_path = base / "synthetic.epcb2"
            source_path.write_bytes(b"synthetic final PCB source")
            source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
            geometry["source_sha256"] = source_hash
            geometry_path = base / "geometry.json"
            geometry_path.write_text(json.dumps(geometry), encoding="utf-8")
            intent["safety"]["high_voltage"]["geometry"] = {
                "path": "geometry.json",
                "sha256": hashlib.sha256(geometry_path.read_bytes()).hexdigest(),
                "source_path": "synthetic.epcb2",
                "source_sha256": source_hash,
            }
            intent_path = base / "design_intent.json"
            intent_path.write_text(json.dumps(intent), encoding="utf-8")
            output = base / "high_voltage.json"
            result = subprocess.run([
                sys.executable, "-B", str(Path(__file__).with_name("hv_geometry_check.py")),
                str(intent_path), "--output", str(output),
            ], capture_output=True, text=True, timeout=30)
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual("PASS", json.loads(output.read_text(encoding="utf-8"))["status"])


if __name__ == "__main__":
    unittest.main()
