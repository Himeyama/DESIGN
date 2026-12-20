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
    def test_multi_az(self):
        spec = example("multi-az-web")
        tree = generate.generate(spec)
        cells = {c.get("id"): c for c in tree.iter("mxCell")}
        self.assertEqual(cells["_asg"].get("awsGroupMembers"), "ec2a,ec2c")
        self.assertEqual(len(tree.findall(".//mxCell[@edge='1']")), 17)
        for i, link in enumerate(spec["edges"], 1):
            edge = cells[f"edge-{i}"]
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

    def test_serverless_order(self):
        spec = example("serverless")
        spec["nodes"].reverse()
        tree = generate.generate(spec)
        self.assertIsNone(tree.find(".//mxCell[@id='_vpc']"))
        xs = [int(tree.find(f".//mxCell[@id='{k}']/mxGeometry").get("x"))
              for k in ("api", "handler", "table")]
        self.assertEqual(xs, sorted(xs))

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
