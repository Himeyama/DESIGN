"""Compile logical AWS JSON to editable draw.io. Coordinates below are 10px dots."""
import argparse
import heapq
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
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


SPA_POSITIONS = {
    "client": (8, 32), "route53": (8, 16), "cloudfront": (16, 32),
    "s3": (28, 16), "api_gateway": (28, 32), "lambda": (40, 32),
    "dynamodb": (52, 32), "cloudwatch": (40, 16),
}
SPA_PORTS = {
    ("cloudfront", "s3"): (0, -1), ("s3", "cloudfront"): (-1, 0),
    ("client", "cloudwatch"): (-1, 0), ("cloudwatch", "api_gateway"): (-1, 0),
    ("cloudwatch", "lambda"): (0, 1), ("cloudwatch", "dynamodb"): (1, 0),
}


def is_spa(nodes):
    kinds = {n["type"] for n in nodes.values()}
    return (len(kinds) == len(nodes) and kinds <= SPA_POSITIONS.keys()
            and not any("az" in n for n in nodes.values())
            and {"client", "cloudfront", "s3", "api_gateway", "lambda", "dynamodb"} <= kinds)


def spa_layout(nodes, region):
    # Keep storage and monitoring out of the horizontal API request path.
    boxes = {"_region": ("region", "1", 24, 4, 36, 36, f"Region ({region})")}
    for key, node in nodes.items():
        kind = node["type"]
        boxes[key] = (kind, "1" if kind in GLOBAL else "_region", *SPA_POSITIONS[kind], 4, 4, None)
    return boxes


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

    if is_spa(nodes) and not asg:
        return spa_layout(nodes, region)

    top_y = 12 if rows or shared else 8
    vy_base = top_y+8 if top else 8
    framed = asg or any("role" in n for n in nodes.values())
    # Public and private subnets share a height and icon baseline across AZs.
    subnet_height = 20 if framed else 12
    row_pitch = subnet_height + 12
    # DNS and WAF sit immediately above their clients.
    columns = []
    for pair in (("route53", "client"), ("waf", "cloudfront"), (None, "iam")):
        lanes = [[k for k in outside if nodes[k]["type"] == t] for t in pair]
        for i in range(max(map(len, lanes))):
            columns.append([lane[i] if i < len(lane) else None for lane in lanes])
    for i, column in enumerate(columns):
        for j, key in enumerate(column):
            if key:
                y = 4+j*12
                if nodes[key]["type"] == "iam" and rows:
                    y = vy_base+row_pitch*len(rows)
                elif j and not column[0] and not rows and not shared:
                    y = top_y
                put(key, nodes[key]['type'], '1', 8+i*8, y)
    if asg and not rows:
        raise ValueError('asg requires EC2 instances')
    if not (top or shared or rows):
        return boxes
    rx = 8 + len(columns)*8
    vx, vy = rx+4, vy_base
    ax = vx + (20 if shared else 4)
    widths, slots, insets = {}, {}, {}
    for subnet in ("public", "private"):
        for row in rows.values():
            row[subnet].sort(key=lambda k: (nodes[k]["type"] == "rds", nodes[k]["type"] != "ec2"))
        # Size each aligned column to its widest member, including any frame.
        count = max((len(row[subnet]) for row in rows.values()), default=0)
        sizes = []
        for j in range(count):
            items = [nodes[row[subnet][j]] for row in rows.values() if len(row[subnet]) > j]
            sizes.append(16 if any("role" in n or (asg and n["type"] == "ec2")
                                   for n in items) else 4)
        widths[subnet] = max(16, sum(sizes)+4*(count+1)) if count else 0
        # A spanning ASG crosses later subnet headers. Leave a routing lane beside the title.
        spans = asg and sum(any(nodes[k]["type"] == "ec2" for k in row[subnet])
                            for row in rows.values()) > 1
        insets[subnet] = 16 if spans else 4
        widths[subnet] += insets[subnet]-4
        slots[subnet] = sizes
    aw = max(32, sum(widths.values()) + (12 if all(widths.values()) else 8))
    vw = (ax-vx+aw+4) if rows else 24
    # Keep the ALB approach above the aligned NAT row.
    shared_pitch = 8 if framed else 12
    vh = max(4+row_pitch*len(rows), 4+shared_pitch*len(shared))
    # Allow extra space only for labels wider than the normal 8-dot pitch.
    positions = []
    cursor = 4
    for k in top:
        kind = nodes[k]["type"]
        span = {"secrets": 12, "cloudwatch": 8, "api_gateway": 8,
                "dynamodb": 8, "lambda": 6}.get(kind, 4)
        # Round the left edge up to the next 4-dot grid line.
        center = ((cursor + span//2 + 1)//4)*4+2
        positions.append(center-2)
        cursor = center+span//2+1
    top_width = max(cursor, positions[-1]+8) if top else 0
    rw = max(20, vw+8 if rows or shared else 0, top_width)
    rw = (rw+3)//4*4
    put("_region", "region", "1", rx, 4, rw, vy+vh if rows or shared else 12,
        f"Region ({region})")
    for i, k in enumerate(top):
        put(k, nodes[k]["type"], "_region", rx+positions[i], top_y)
    if rows or shared:
        put("_vpc", "vpc", "_region", vx, vy, vw, vh)
    for i, k in enumerate(sorted(shared, key=lambda k: SHARED.index(nodes[k]["type"]))):
        put(k, nodes[k]["type"], "_vpc", vx+8, vy+4+i*shared_pitch)
    for i, (zone, row) in enumerate(sorted(rows.items())):
        ay = vy+4+i*row_pitch
        az = f"_az{i}"
        put(az, "az1", "_vpc", ax, ay, aw, row_pitch-4, f"Availability Zone ({zone})")
        sx = ax+4
        for subnet, width in widths.items():
            group = az+subnet
            if row[subnet]:
                put(group, "pub1" if subnet == "public" else "priv1", az, sx, ay+4, width, subnet_height)
            left = sx+insets[subnet]
            for j, k in enumerate(row[subnet]):
                size = slots[subnet][j]
                x = left + (4 if size == 16 else 0)
                y = ay + 4 + (subnet_height - 4)//2
                left += size+4
                parent = group
                if "role" in nodes[k]:
                    x += 4
                    parent = "_db"+k
                    put(parent, "db-primary", group, x-8, y-4, 16, 12, f"RDS ({nodes[k]['role']})")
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
        put("_asg", "asg", "_vpc", x-4, min(ys)-4, 16, max(ys)-min(ys)+12)
    # A trailing support service can face the right port of its framed client
    # without spreading the rest of the regional row or growing the Region.
    if top and rows:
        k = top[-1]
        clients = [boxes[a][2] for _, _, a, b in edges
                   if b == k and nodes[a]["type"] == "ec2"]
        if clients and nodes[k]["type"] in ("secrets", "cloudwatch"):
            x = min(rx+rw-8, max(clients)+16)
            if x > boxes[k][2]:
                put(k, nodes[k]["type"], "_region", x, top_y)
    return boxes

def assign_ports(nodes, boxes, edges):
    spa = is_spa(nodes)
    sides = defaultdict(list)
    for _, key, a, b in edges:
        for source, target in ((a, b), (b, a)):
            x, y = boxes[source][2:4]
            tx, ty = boxes[target][2:4]
            preferred = None
            if spa:
                pair = nodes[source]["type"], nodes[target]["type"]
                preferred = SPA_PORTS.get(pair)
                if preferred is None and "cloudwatch" in pair and "s3" not in pair:
                    preferred = (0, -1)
            options = []
            # Aligned databases use a side lane to bypass both labels and role headings.
            replication = nodes[source]['type'] == nodes[target]['type'] == 'rds' and x == tx
            for dx, dy in DIRECTIONS:
                if dy == 1 and source == a:
                    continue  # Never exit through a service label.
                # A compact frame header directly above the icon blocks a top port.
                if dy == -1 and any(w > 4 and gy+4 == y and gx <= x < gx+16
                                    for _, _, gx, gy, w, _, _ in boxes.values()):
                    continue
                side = (source, dx, dy)
                count = len(sides.get(side, ()))
                if count < 3:
                    score = dx*(tx-x) + dy*(ty-y) - count*12
                    if nodes[source]["type"] == "igw" and tx > x and dx == 1:
                        score += abs(ty-y)+20
                    if replication and dx == 1:
                        score += abs(ty-y)+20
                    if preferred == (dx, dy):
                        score += 100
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


class RouteError(ValueError):
    pass


class Router:
    def __init__(self, boxes, ports):
        self.blocked, self.segments, self.used = set(), set(), set()
        self.obstacles = defaultdict(set)
        self.right = self.bottom = 0
        for kind, _, x, y, w, h, label in boxes.values():
            self.right = max(self.right, x+w+8)
            self.bottom = max(self.bottom, y+h+8)
            if w == 4:
                self.block(x-1, y-1, x+5, y+5, "icon")
                pad = 1 if kind == "rds" else 2 if kind == "ec2" else 4
                self.block(x-pad, y+4, x+4+pad, y+6, "label")
            else:
                title = {"db-primary": 13, "priv1": 11, "pub1": 11, "az1": 24}.get(kind, max(16, len(label or "")+1))
                self.block(x, y, x+min(w, title), y+3, "heading")
                for i in (x, x+w):
                    for j in range(y, y+h):
                        self.reserve((i,j), (i,j+1))
                for j in (y, y+h):
                    for i in range(x, x+w):
                        self.reserve((i,j), (i+1,j))
        self.short = {p for p, direction, _, _ in ports.values()
                      if any(kind == "rds" and p[0] == x+4 and y < p[1] < y+4
                             for kind, _, x, y, *_ in boxes.values())}
        # Reserve the approach to every port before routing earlier edges.
        for p, direction, _, _ in ports.values():
            for i in range(2 if p in self.short else 3):
                cell = step(p, direction, i)
                self.block(*cell, *cell, kind="port")

    def block(self, left, top, right, bottom, kind="other"):
        cells = {(x, y) for x in range(left, right+1) for y in range(top, bottom+1)}
        self.blocked.update(cells)
        self.obstacles[kind].update(cells)

    def snapshot(self, reached=(), frontier=None, start=None, end=None):
        reached = set(reached)
        frontier = frontier or {}
        frontier_cells = {b for (_, b), reasons in frontier.items() if "bounds" not in reasons}
        marks = {"icon": "I", "label": "L", "heading": "H", "port": "P", "other": "#"}
        grid = dict.fromkeys(reached, "+")
        grid.update(dict.fromkeys(self.used, "o"))
        for kind, cells in self.obstacles.items():
            grid.update(dict.fromkeys(cells, marks[kind]))
        grid.update(dict.fromkeys(frontier_cells - self.blocked - reached, "!"))
        if start is not None:
            grid.update({start: "S", end: "T"})
        left = min([0, *(x for x, _ in grid)])
        top = min([0, *(y for _, y in grid)])
        right = max([self.right, *(x for x, _ in grid)])
        bottom = max([self.bottom, *(y for _, y in grid)])
        return {
            "bounds": [0, 0, self.right, self.bottom],
            "blocked": {kind: sorted(cells) for kind, cells in sorted(self.obstacles.items())},
            "reserved_segments": sorted((a, b) for a, b in self.segments if a < b),
            "reached": sorted(reached),
            "frontier": [{"from": a, "to": b, "reasons": sorted(reasons)}
                         for (a, b), reasons in sorted(frontier.items())],
            "grid_origin": [left, top],
            "grid": ["".join(grid.get((x, y), ".") for x in range(left, right+1))
                     for y in range(top, bottom+1)],
            "legend": {**{mark: kind for kind, mark in marks.items()},
                       ".": "open", "+": "reached", "o": "previous route",
                       "!": "rejected move", "S": "search start", "T": "search target"},
        }

    def reserve(self, a, b):
        self.segments.update(((a,b), (b,a)))

    def route(self, first, last, *, diagnostic=None):
        p, out = first[:2]
        q, back = last[:2]
        # Short facing approaches overlap before the search can start.
        if any(step(p, out, n) == q and step(q, back, n) == p for n in (4, 5)):
            return []
        start, end = step(p,out,2 if p in self.short else 3), step(q,back,2 if q in self.short else 3)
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
                total = cost + 2*(direction != inward)
                if total < best:
                    best, finish = total, state
                continue
            for d in DIRECTIONS:
                nxt = step(pos, d)
                if (nxt in self.blocked or (pos,nxt) in self.segments or
                        not (0 <= nxt[0] <= self.right and 0 <= nxt[1] <= self.bottom)):
                    continue
                price = cost + 1 + 2*(direction != d) + 2*(nxt in self.used)
                if price < costs.get((nxt,d), float("inf")):
                    costs[nxt,d] = price
                    prev[nxt,d] = state
                    distance = abs(end[0]-nxt[0])+abs(end[1]-nxt[1])
                    heapq.heappush(queue, (price+distance, price, nxt, d))
        if not finish:
            reached = {pos for pos, _ in costs}
            frontier = {}
            for pos in reached:
                for d in DIRECTIONS:
                    nxt = step(pos, d)
                    reasons = [kind for kind, cells in self.obstacles.items() if nxt in cells]
                    if nxt in self.blocked and not reasons:
                        reasons.append("blocked")
                    if (pos, nxt) in self.segments:
                        reasons.append("reserved_segment")
                    if not (0 <= nxt[0] <= self.right and 0 <= nxt[1] <= self.bottom):
                        reasons.append("bounds")
                    if reasons:
                        frontier[pos, nxt] = reasons
            counts = Counter(reason for reasons in frontier.values() for reason in reasons)
            closest = min(reached, key=lambda pos: (abs(pos[0]-end[0])+abs(pos[1]-end[1]), pos))
            if diagnostic is not None:
                diagnostic["failure"] = {"ports": [p, q], "start": start, "target": end,
                                         "closest": closest, "rejections": dict(sorted(counts.items()))}
                diagnostic["routing"] = self.snapshot(reached, frontier, start, end)
            summary = ", ".join(f"{reason}={count}" for reason, count in sorted(counts.items()))
            raise RouteError(f"No clear route between {p} and {q}: search {start} -> {end}; "
                             f"reached {len(reached)} cells, closest {closest}; rejected moves: {summary}")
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


def generate(spec, *, diagnostic=None):
    nodes, edges = parse(spec)
    boxes = layout(nodes, edges, spec.get("region", "ap-northeast-1"), spec.get("asg", False))
    if diagnostic is not None:
        diagnostic["boxes"] = [
            {"id": key, "kind": kind, "parent": parent, "rect": [x, y, w, h], "label": label}
            for key, (kind, parent, x, y, w, h, label) in boxes.items()
        ]
    ports = assign_ports(nodes, boxes, edges)
    router = Router(boxes, ports)
    if diagnostic is not None:
        diagnostic["ports"] = [
            {"edge": edge, "node": node, "cell": cell, "direction": direction, "fraction": [u, v]}
            for (edge, node), (cell, direction, u, v) in ports.items()
        ]
        diagnostic["routes"] = []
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
        try:
            corners = router.route(first, last, diagnostic=diagnostic)
        except RouteError as exc:
            if diagnostic is not None:
                diagnostic["failure"].update(edge=key, source=a, target_node=b)
            raise RouteError(f"{key} ({a} -> {b}): {exc}. Run with --debug for the grid.") from exc
        if diagnostic is not None:
            diagnostic["routes"].append({"edge": key, "source": a, "target": b, "corners": corners})
        u,v = last[2:]
        if v == 1:
            anchor = ET.SubElement(root, "mxCell", id="_anchor"+key, vertex="1", parent=b,
                                   awsLabelAnchorFor=b, style=templates["dns-anchor"].get("style"))
            geo = ET.SubElement(anchor, "mxGeometry", x=str(u), y="1", width="2", height="2",
                                relative="1", **{"as":"geometry"})
            ET.SubElement(geo, "mxPoint", x="-1", y="28", **{"as":"offset"})
            b, u = anchor.get("id"), 0.5
        style = ("edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=8;"
                 "jumpStyle=arc;jumpSize=6;endArrow=block;endFill=1;strokeColor=#000000;"
                 f"exitX={first[2]};exitY={first[3]};exitPerimeter=0;exitDx={first[1][0]};exitDy={first[1][1]};"
                 f"entryX={u};entryY={v};entryPerimeter=0;dashed={int(dashed)};")
        edge = ET.SubElement(root, "mxCell", id=key, source=a, target=b, style=style, edge="1", parent="1")
        geo = ET.SubElement(edge, "mxGeometry", relative="1", **{"as":"geometry"})
        if corners:
            points = ET.SubElement(geo, "Array", **{"as":"points"})
            # The block arrow and rounded bend consume about 12 px of a
            # 20 px side approach. Leave one full dot of visible straight line.
            clearance = 3 if (first[0] in router.short and last[0] in router.short
                              and len(corners) == 2 and corners[0][0] == corners[1][0]) else 0
            for x,y in corners:
                ET.SubElement(points, "mxPoint", x=str(10*x+clearance), y=str(10*y))
    ET.indent(doc)
    if diagnostic is not None:
        diagnostic["routing"] = router.snapshot()
    return ET.ElementTree(doc)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--debug", action="store_true", help="write routing diagnostics as JSON to stdout")
    args = parser.parse_args()
    if args.output is None and not args.debug:
        parser.error("output is required unless --debug is specified")
    diagnostic = {} if args.debug else None
    try:
        diagram = generate(json.loads(args.input.read_text(encoding="utf-8-sig")), diagnostic=diagnostic)
        if args.output is not None:
            with args.output.open("xb") as stream:
                diagram.write(stream, encoding="utf-8", xml_declaration=True)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        if diagnostic is not None:
            print(json.dumps({"status": "error", "error": str(exc), **diagnostic}, indent=2))
        parser.error(str(exc))
    if diagnostic is not None:
        print(json.dumps({"status": "ok", **diagnostic}, indent=2))


if __name__ == "__main__":
    main()
