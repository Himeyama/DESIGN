"""Compile logical AWS JSON to editable draw.io. Coordinates below are 10px dots."""
import argparse
import heapq
import json
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/multi-az-web.drawio"
GLOBAL = ["route53", "client", "waf", "cloudfront", "iam"]
SHARED = ["igw", "alb"]
ZONAL = ["nat", "ec2", "rds"]
EXTRA = {
    "lambda": ("Lambda", "#ED7100"), "api_gateway": ("API Gateway", "#E7157B"),
    "dynamodb": ("DynamoDB", "#C925D1"), "sqs": ("SQS", "#E7157B"),
    "sns": ("SNS", "#E7157B"), "ecs": ("ECS", "#ED7100"),
}
TYPES = dict.fromkeys(GLOBAL + SHARED + ["s3", "cloudwatch", "secrets"])
TYPES = {**{k: k for k in TYPES}, "nat": "nat1", "ec2": "ec2a", "rds": "rdsprimary"}
DIRECTIONS = [(1, 0), (-1, 0), (0, -1), (0, 1)]


def parse(spec):
    def check_fields(obj, fields):
        extra = set(obj) - set(fields.split())
        if extra:
            raise ValueError(f"Unsupported fields: {sorted(extra)}")

    check_fields(spec, "nodes edges region asg")
    nodes, edges = {}, []
    ids = set()

    def reserve(key):
        if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z][\w.-]*", key) or key in ids:
            raise ValueError(f"Invalid or duplicate ID: {key}")
        ids.add(key)
        return key

    for n in spec["nodes"]:
        check_fields(n, 'id type az subnet role')
        key = reserve(n["id"])
        kind = n["type"]
        if kind not in TYPES and kind not in EXTRA:
            raise ValueError(f"Unknown service {kind}. Choose from {sorted(set(TYPES) | EXTRA.keys())}")
        if kind in ZONAL and not n.get("az"):
            raise ValueError(f"{key} requires az")
        if "az" in n and (kind in GLOBAL + SHARED or not re.fullmatch(r"[\w-]+", n["az"])):
            raise ValueError(f"Invalid AZ for {key}")
        if "subnet" in n and ("az" not in n or n["subnet"] not in ("public", "private")):
            raise ValueError(f"Invalid subnet for {key}")
        if "role" in n and (kind != "rds" or n["role"] not in ("primary", "standby")):
            raise ValueError(f"Invalid RDS role for {key}")
        nodes[key] = n
    if type(spec.get('asg', False)) != bool or not re.fullmatch(r'[a-z0-9-]+', spec.get('region', 'ap-northeast-1')):
        raise ValueError('Expected boolean asg and a region code')
    if not nodes:
        raise ValueError("Empty nodes")
    for i, e in enumerate(spec["edges"], 1):
        check_fields(e, 'id source target dashed')
        a, b = e["source"], e["target"]
        if a == b or a not in nodes or b not in nodes or type(e.get("dashed", False)) != bool:
            raise ValueError(f"Invalid connection {a} -> {b}")
        edges.append((e.get("dashed", False), reserve(e.get("id", f"edge-{i}")), a, b))
    return nodes, sorted(edges, key=lambda e: e[0])


def flow_order(keys, edges):
    """Stable dependency order for the main flow. Keep input order to break cycles."""
    incoming = {k: set() for k in keys}
    for dashed, _, a, b in edges:
        if not dashed and a in incoming and b in incoming:
            incoming[b].add(a)
    while incoming:
        key = next((k for k, deps in incoming.items() if not deps), next(iter(incoming)))
        yield key
        del incoming[key]
        for deps in incoming.values():
            deps.discard(key)


def layout(nodes, edges, region, asg):
    # Boxes are absolute until serialization. Keep AZ columns aligned across rows.
    boxes = {}
    def put(key, template, parent, x, y, w=4, h=4, label=None):
        boxes[key] = (template, parent, x, y, w, h, label)

    outside, top, shared = [], [], []
    rows = defaultdict(lambda: {"public": [], "private": []})
    for key in flow_order(nodes, edges):
        n = nodes[key]
        kind = n["type"]
        if "az" in n:
            subnet = n.get("subnet", "public" if kind == "nat" else "private")
            rows[n["az"]][subnet].append(key)
        elif kind in GLOBAL:
            outside.append(key)
        elif kind in SHARED:
            shared.append(key)
        else:
            top.append(key)

    # DNS and WAF sit immediately above their clients.
    columns = []
    for pair in (("route53", "client"), ("waf", "cloudfront"), (None, "iam")):
        lanes = [[k for k in outside if nodes[k]["type"] == t] for t in pair]
        for i in range(max(map(len, lanes))):
            columns.append([lane[i] if i < len(lane) else None for lane in lanes])
    for i, column in enumerate(columns):
        for j, key in enumerate(column):
            if key:
                y = 4+j*16
                if nodes[key]["type"] == "iam" and rows:
                    y = 32+48*len(rows)
                elif j and not column[0] and not rows and not shared:
                    y = 16
                put(key, nodes[key]['type'], '1', 8+i*16, y)
    if asg and not rows:
        raise ValueError('asg requires EC2 instances')
    if not (top or shared or rows):
        return boxes
    rx = 8 + len(columns)*16
    vx, vy = rx+4, 28 if top else 12
    ax = vx + (24 if shared else 4)
    widths = {}
    for subnet in ("public", "private"):
        for row in rows.values():
            row[subnet].sort(key=lambda k: (nodes[k]["type"] == "rds", nodes[k]["type"] != "ec2"))
        widths[subnet] = max((len(row[subnet]) for row in rows.values()), default=0)*24
        if asg and widths[subnet]:
            widths[subnet] += 8
    aw = max(32, sum(widths.values()) + (12 if all(widths.values()) else 8))
    vw = (ax-vx+aw+4) if rows else 24
    vh = max(8+48*len(rows), 12+16*len(shared))
    rw = max(32, vw+8, 8+16*len(top))
    put("_region", "region", "1", rx, 4, rw, vy+vh if rows or shared else 28,
        f"Region ({region})")
    stride = 4*((rw-20)//(4*max(1,len(top)-1)))
    for i, k in enumerate(top):
        put(k, nodes[k]["type"], "_region", rx+8+i*stride, 16)
    if rows or shared:
        put("_vpc", "vpc", "_region", vx, vy, vw, vh)
    for i, k in enumerate(sorted(shared, key=lambda k: SHARED.index(nodes[k]["type"]))):
        put(k, nodes[k]["type"], "_vpc", vx+8, vy+8+i*16)
    for i, (zone, row) in enumerate(sorted(rows.items())):
        ay = vy+4+i*48
        az = f"_az{i}"
        put(az, "az1", "_vpc", ax, ay, aw, 44, f"Availability Zone ({zone})")
        sx = ax+4
        for subnet, width in widths.items():
            group = az+subnet
            if row[subnet]:
                put(group, "pub1" if subnet == "public" else "priv1", az, sx, ay+8, width, 32)
            for j, k in enumerate(row[subnet]):
                x, y = sx+8+j*24+(8 if asg else 0), ay+20
                parent = group
                if "role" in nodes[k]:
                    parent = "_db"+k
                    put(parent, "db-primary", group, x-4, y-8, 16, 24, f"RDS ({nodes[k]['role']})")
                put(k, nodes[k]["type"], parent, x, y)
            if width:
                sx += width+4
    if asg:
        members = [k for k in nodes if nodes[k]["type"] == "ec2"]
        if not members or len({boxes[k][2] for k in members}) != 1:
            raise ValueError("asg requires EC2 instances aligned in one subnet column")
        ys = [boxes[k][3] for k in members]
        x = boxes[members[0]][2]
        if any(boxes[k][2] == x and min(ys) <= boxes[k][3] <= max(ys)
               for k in nodes if k not in members):
            raise ValueError("Non-member in ASG column")
        put("_asg", "asg", "_vpc", x-4, min(ys)-8, 16, max(ys)-min(ys)+24)
    return boxes

def assign_ports(nodes, boxes, edges):
    sides = defaultdict(list)
    for _, key, a, b in edges:
        for source, target in ((a, b), (b, a)):
            x, y = boxes[source][2:4]
            tx, ty = boxes[target][2:4]
            options = []
            # Aligned databases use a side lane to bypass both labels and role headings.
            replication = nodes[source]['type'] == nodes[target]['type'] == 'rds' and x == tx
            for dx, dy in DIRECTIONS:
                if dy == 1 and source == a:
                    continue  # Never exit through a service label.
                side = (source, dx, dy)
                count = len(sides.get(side, ()))
                if count < 3:
                    score = dx*(tx-x) + dy*(ty-y) - count*12
                    if replication and dx == 1:
                        score += abs(ty-y)+20
                    options.append((score, side, ty if dx else tx))
            if not options:
                raise ValueError(f"No free ports on {source}")
            _, side, order = max(options)
            sides[side].append((order, key))
    ports = {}
    for (node, dx, dy), links in sides.items():
        offsets = {1: [2], 2: [1, 3], 3: [1, 2, 3]}[len(links)]
        x, y = boxes[node][2:4]
        for (_, key), offset in zip(sorted(links), offsets):
            u, v = (2+2*dx, offset) if dx else (offset, 2+2*dy)
            point = (x+u, y+v+(3 if dy == 1 else 0))
            ports[key, node] = point, (dx, dy), u/4, v/4
    return ports


def step(p, d, length=1):
    return p[0]+length*d[0], p[1]+length*d[1]


class Router:
    def __init__(self, boxes, ports):
        self.blocked, self.segments, self.used = set(), set(), set()
        self.right = self.bottom = 0
        for _, _, x, y, w, h, label in boxes.values():
            self.right = max(self.right, x+w+8)
            self.bottom = max(self.bottom, y+h+8)
            if w == 4:
                self.block(x-1, y-1, x+5, y+5)
                self.block(x-4, y+4, x+8, y+6)
            else:
                self.block(x, y, x+min(w, max(16, len(label or "")+1)), y+3)
                for i in (x, x+w):
                    for j in range(y, y+h):
                        self.reserve((i,j), (i,j+1))
                for j in (y, y+h):
                    for i in range(x, x+w):
                        self.reserve((i,j), (i+1,j))
        # Reserve the approach to every port before routing earlier edges.
        for p, direction, _, _ in ports.values():
            for i in range(3):
                self.blocked.add(step(p, direction, i))

    def block(self, left, top, right, bottom):
        self.blocked.update((x,y) for x in range(left,right+1) for y in range(top,bottom+1))

    def reserve(self, a, b):
        self.segments.update(((a,b), (b,a)))

    def route(self, first, last):
        p, out = first[:2]
        q, back = last[:2]
        start, end = step(p,out,3), step(q,back,3)
        inward = (-back[0], -back[1])
        # Direction is part of the state because turns have a cost.
        queue = [(0, 0, start, out)]
        costs = {(start,out): 0}
        prev = {}
        best, finish = float("inf"), None
        while queue:
            estimate, cost, pos, direction = heapq.heappop(queue)
            state = pos, direction
            if estimate >= best:
                break
            if cost != costs[state]:
                continue
            if pos == end:
                total = cost + 6*(direction != inward)
                if total < best:
                    best, finish = total, state
                continue
            for d in DIRECTIONS:
                nxt = step(pos, d)
                if (nxt in self.blocked or (pos,nxt) in self.segments or
                        not (0 <= nxt[0] <= self.right and 0 <= nxt[1] <= self.bottom)):
                    continue
                price = cost + 1 + 6*(direction != d) + 18*(nxt in self.used)
                if price < costs.get((nxt,d), float("inf")):
                    costs[nxt,d] = price
                    prev[nxt,d] = state
                    distance = abs(end[0]-nxt[0])+abs(end[1]-nxt[1])
                    heapq.heappush(queue, (price+distance, price, nxt, d))
        if not finish:
            raise ValueError(f"No clear route between {p} and {q}")
        path = []
        while finish:
            path.append(finish[0])
            finish = prev.get(finish)
        path.reverse()
        self.used.update(path)
        for a,b in zip(path, path[1:]):
            self.reserve(a,b)
        points = [p]+path+[q]
        return [b for a,b,c in zip(points,points[1:],points[2:])
                if (a[0] != c[0] and a[1] != c[1])]


def generate(spec):
    nodes, edges = parse(spec)
    boxes = layout(nodes, edges, spec.get("region", "ap-northeast-1"), spec.get("asg", False))
    ports = assign_ports(nodes, boxes, edges)
    router = Router(boxes, ports)
    templates = {c.get("id"): c for c in ET.parse(EXAMPLE).iter("mxCell")}
    doc = ET.Element("mxfile")
    page = ET.SubElement(doc, "diagram", name="AWS")
    model = ET.SubElement(page, "mxGraphModel", grid="1", gridSize="10", page="0", background="#FFFFFF")
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", id="0")
    ET.SubElement(root, "mxCell", id="1", parent="0")
    for key, (kind,parent,x,y,w,h,label) in boxes.items():
        template = templates[TYPES.get(kind, "ec2a" if kind in EXTRA else kind)]
        style = template.get("style")
        if kind in EXTRA:
            label, color = EXTRA[kind]
            style = style.replace("mxgraph.aws4.ec2;", f"mxgraph.aws4.{kind};").replace("#ED7100", color)
        cell = ET.SubElement(root, "mxCell", id=key, vertex="1", parent=parent,
                             value=label or template.get("value"), style=style)
        if kind == "asg":
            cell.set("awsGroupMembers", ",".join(k for k,n in nodes.items() if n["type"] == "ec2"))
        if parent != "1":
            x -= boxes[parent][2]
            y -= boxes[parent][3]
        ET.SubElement(cell, "mxGeometry", x=str(x*10), y=str(y*10), width=str(w*10),
                      height=str(h*10), **{"as":"geometry"})
    for dashed, key, a, b in edges:
        first, last = ports[key,a], ports[key,b]
        corners = router.route(first,last)
        u,v = last[2:]
        if v == 1:
            anchor = ET.SubElement(root, "mxCell", id="_anchor"+key, vertex="1", parent=b,
                                   awsLabelAnchorFor=b, style=templates["dns-anchor"].get("style"))
            geo = ET.SubElement(anchor, "mxGeometry", x=str(u), y="1", width="2", height="2",
                                relative="1", **{"as":"geometry"})
            ET.SubElement(geo, "mxPoint", x="-1", y="28", **{"as":"offset"})
            b, u = anchor.get("id"), 0.5
        style = ("edgeStyle=orthogonalEdgeStyle;noEdgeStyle=1;rounded=1;arcSize=8;"
                 "jumpStyle=arc;jumpSize=6;endArrow=block;endFill=1;strokeColor=#000000;"
                 f"exitX={first[2]};exitY={first[3]};exitPerimeter=0;exitDx={first[1][0]};exitDy={first[1][1]};"
                 f"entryX={u};entryY={v};entryPerimeter=0;dashed={int(dashed)};")
        edge = ET.SubElement(root, "mxCell", id=key, source=a, target=b, style=style, edge="1", parent="1")
        geo = ET.SubElement(edge, "mxGeometry", relative="1", **{"as":"geometry"})
        if corners:
            points = ET.SubElement(geo, "Array", **{"as":"points"})
            for x,y in corners:
                ET.SubElement(points, "mxPoint", x=str(10*x), y=str(10*y))
    ET.indent(doc)
    return ET.ElementTree(doc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        diagram = generate(json.loads(args.input.read_text(encoding="utf-8-sig")))
        with args.output.open("xb") as stream:
            diagram.write(stream, encoding="utf-8", xml_declaration=True)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
