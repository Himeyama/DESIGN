import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import generate


def example(name):
    return json.loads((ROOT / "examples" / (name + ".json")).read_text(encoding="utf-8"))


class GeneratorTests(unittest.TestCase):
    def test_spa_monitoring_and_origins(self):
        spec = example("serverless-spa")
        tree = generate.generate(spec)
        cells = {c.get("id"): c for c in tree.iter("mxCell")}
        actual = []
        for cell in cells.values():
            if cell.get("edge") == "1":
                target = cells[cell.get("target")]
                actual.append((cell.get("source"), target.get("awsLabelAnchorFor", target.get("id"))))
        self.assertCountEqual(actual, [(e["source"], e["target"]) for e in spec["edges"]])
        self.assertEqual(cells["s3"].get("parent"), "_region")
        self.assertEqual(cells["cloudfront"].get("parent"), "1")

    def test_debug_preserves_generated_xml(self):
        spec = example("multi-az-web")
        diagnostic = {}
        tree = generate.generate(spec, diagnostic=diagnostic)
        self.assertEqual(ET.tostring(tree.getroot()), ET.tostring(generate.generate(spec).getroot()))
        self.assertEqual(len(diagnostic["routes"]), len(spec["edges"]))
        self.assertEqual(set(diagnostic["routing"]["blocked"]), {"icon", "label", "heading", "port"})
        self.assertTrue(diagnostic["routing"]["grid"])
        json.dumps(diagnostic)

    def test_failed_route_reports_reachable_cells_and_reasons(self):
        router = generate.Router({}, {})
        router.right, router.bottom = 4, 2
        router.block(2, 0, 2, 2, "label")
        diagnostic = {}
        with self.assertRaisesRegex(generate.RouteError, r"reached 6 cells.*label=3"):
            router.route(((-3, 1), (1, 0)), ((7, 1), (-1, 0)), diagnostic=diagnostic)
        self.assertEqual(diagnostic["failure"]["closest"], (1, 1))
        routing = diagnostic["routing"]
        self.assertEqual(routing["grid"][1], "S+L.T")
        self.assertIn({"from": (1, 1), "to": (2, 1), "reasons": ["label"]}, routing["frontier"])

    def test_multi_az(self):
        spec = example("multi-az-web")
        tree = generate.generate(spec)
        cells = {c.get("id"): c for c in tree.iter("mxCell")}
        self.assertEqual(cells["_asg"].get("awsGroupMembers"), "ec2a,ec2c")
        self.assertEqual(len(tree.findall(".//mxCell[@edge='1']")), 17)
        for i, link in enumerate(spec["edges"], 1):
            edge = cells[f"edge-{i}"]
            style = dict(item.split("=", 1) for item in edge.get("style").split(";") if "=" in item)
            self.assertEqual(style.get("edgeStyle"), "orthogonalEdgeStyle")
            self.assertEqual(style.get("rounded"), "1")
            self.assertNotEqual(style.get("noEdgeStyle"), "1")
            self.assertEqual(edge.get("source"), link["source"])
            terminal = cells[edge.get("target")]
            self.assertEqual(terminal.get("awsLabelAnchorFor", terminal.get("id")), link["target"])
        self.assertEqual(ET.tostring(tree.getroot()), ET.tostring(generate.generate(spec).getroot()))

    def test_no_shared_segments_or_icon_crossings(self):
        spec = example("multi-az-web")
        nodes, edges = generate.parse(spec)
        boxes = generate.layout(nodes, edges, spec["region"], True)
        ports = generate.assign_ports(nodes, boxes, edges)
        router = generate.Router(boxes, ports)
        seen = set()
        for _, key, source, target in edges:
            start, end = ports[key, source], ports[key, target]
            points = [start[0], *router.route(start, end), end[0]]
            def distance(a, b):
                return abs(a[0]-b[0]) + abs(a[1]-b[1])
            length = sum(distance(a, b) for a, b in zip(points, points[1:]))
            self.assertLessEqual(length - distance(points[0], points[-1]), 4, key)
            for (x,y), (u,v) in zip(points, points[1:]):
                self.assertTrue((x == u) ^ (y == v))
                dx, dy = (u > x)-(u < x), (v > y)-(v < y)
                while (x,y) != (u,v):
                    segment = frozenset(((x,y), (x+dx,y+dy)))
                    self.assertNotIn(segment, seen)
                    seen.add(segment)
                    for node in nodes:
                        a,b = boxes[node][2:4]
                        self.assertFalse(a < x < a+4 and b < y < b+4)
                    x,y = x+dx,y+dy

    def test_matching_group_sizes_with_asymmetric_contents(self):
        spec = example("multi-az-web")
        for node in spec["nodes"]:
            if node["id"] == "standby":
                del node["role"]
        boxes = generate.layout(*generate.parse(spec), spec["region"], False)
        for suffix in ("", "public", "private"):
            self.assertEqual(boxes["_az0"+suffix][4:6], boxes["_az1"+suffix][4:6])

    def test_serverless_order(self):
        spec = example("serverless")
        spec["nodes"].reverse()
        tree = generate.generate(spec)
        self.assertIsNone(tree.find(".//mxCell[@id='_vpc']"))
        xs = [int(tree.find(f".//mxCell[@id='{k}']/mxGeometry").get("x"))
              for k in ("api", "handler", "table")]
        self.assertEqual([b-a for a, b in zip(xs, xs[1:])], [80, 80])

    def test_compact_multi_az(self):
        spec = example("multi-az-web")
        boxes = generate.layout(*generate.parse(spec), spec["region"], spec["asg"])
        # One gdot (4 dots) between neighboring edges, even in a wide Region.
        for left, right in (("client", "cloudfront"), ("s3", "cloudwatch"),
                            ("_az0public", "_az0private"), ("_asg", "_dbprimary")):
            self.assertEqual(boxes[right][2] - boxes[left][2] - boxes[left][4], 4)
        self.assertEqual(boxes["_az1"][3] - boxes["_az0"][3] - boxes["_az0"][5], 4)
        self.assertEqual(boxes["_vpc"][2] - boxes["_region"][2], 4)

        for i, db in enumerate(("_dbprimary", "_dbstandby")):
            public = boxes[f"_az{i}public"]
            private = boxes[f"_az{i}private"]
            self.assertEqual((public[3], public[5]), (private[3], private[5]))
            self.assertEqual(private[3]+private[5] - boxes[db][3]-boxes[db][5], 4)
            self.assertEqual(boxes[f"nat{i+1}"][3], boxes[db][3]+4)

    def test_three_zones(self):
        spec = example("multi-az-web")
        spec["nodes"].append({"id":"extra", "type":"ec2", "az":"ap-northeast-1d"})
        spec["edges"].append({"source":"alb", "target":"extra"})
        tree = generate.generate(spec)
        self.assertIsNotNone(tree.find(".//mxCell[@id='_az2']"))

    def test_invalid_input(self):
        for change in ({"id":"api"}, {"type":"typo"}, {"type":"ec2"}, {"x":42}):
            spec = example("serverless")
            spec["nodes"][0].update(change)
            with self.assertRaises(ValueError):
                generate.generate(spec)
        spec = example("serverless")
        spec["edges"][0]["target"] = "missing"
        with self.assertRaises(ValueError):
            generate.generate(spec)
