#!/usr/bin/env python3
"""Check mechanically verifiable AWS diagram rules; report all other checks as unknown."""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zlib

PNG = b'\x89PNG\r\n\x1a\n'
MAX_DATA = 64 * 1024 * 1024


def inflate(data, raw=False):
    decoder = zlib.decompressobj(-15 if raw else 15)
    result = decoder.decompress(data, MAX_DATA + 1)
    if len(result) > MAX_DATA or decoder.unconsumed_tail or not decoder.eof:
        raise ValueError('Compressed data exceeds limit or is incomplete')
    return result


def parse_png(data):
    if not data.startswith(PNG):
        raise ValueError('PNG signature is invalid')
    chunks, offset, width, height = [], 8, None, None
    ended = False
    while offset + 12 <= len(data):
        size = struct.unpack_from('>I', data, offset)[0]
        if size > MAX_DATA or offset + size + 12 > len(data):
            raise ValueError('PNG chunk length is invalid')
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:offset + 8 + size]
        crc = struct.unpack_from('>I', data, offset + 8 + size)[0]
        if zlib.crc32(kind + payload) & 0xffffffff != crc:
            raise ValueError('PNG chunk CRC mismatch')
        if kind == b'IHDR':
            if offset != 8 or size != 13:
                raise ValueError('PNG IHDR is invalid')
            width, height = struct.unpack_from('>II', payload)
        if kind in (b'tEXt', b'zTXt', b'iTXt'):
            key, sep, value = payload.partition(b'\0')
            if sep and key in (b'mxfile', b'mxGraphModel'):
                if kind == b'zTXt':
                    if not value or value[0] != 0:
                        raise ValueError('Unsupported PNG compression')
                    value = inflate(value[1:])
                elif kind == b'iTXt':
                    if len(value) < 2 or value[1] != 0 or value[0] not in (0, 1):
                        raise ValueError('Invalid PNG international text')
                    compressed = value[0]
                    fields = value[2:].split(b'\0', 2)
                    if len(fields) != 3:
                        raise ValueError('Invalid PNG international text fields')
                    value = inflate(fields[2]) if compressed else fields[2]
                chunks.append(urllib.parse.unquote(value.decode('utf-8')))
        offset += size + 12
        if kind == b'IEND':
            ended = True
            break
    if not ended or width is None or not width or not height:
        raise ValueError('PNG missing IHDR or IEND')
    if len(chunks) != 1:
        raise ValueError('PNG must contain exactly one embedded draw.io diagram')
    return chunks[0], (width, height)


def diagrams(xml):
    root = ET.fromstring(xml)
    if root.tag == 'mxGraphModel':
        return [root]
    if root.tag != 'mxfile':
        raise ValueError('Expected mxfile or mxGraphModel')
    result = []
    for page in root.findall('diagram'):
        graph = page.find('mxGraphModel')
        if graph is None:
            if not page.text or not page.text.strip():
                raise ValueError('Empty diagram page')
            decoded = inflate(base64.b64decode(page.text.strip(), validate=True), raw=True)
            graph = ET.fromstring(urllib.parse.unquote(decoded.decode('utf-8')))
        if graph.tag != 'mxGraphModel':
            raise ValueError('Page is not an mxGraphModel')
        result.append(graph)
    if not result:
        raise ValueError('No diagram pages')
    return result


def canonical(element):
    attributes = element.attrib
    if element.tag == 'mxGeometry':
        # draw.io omits zero coordinates on SVG export.
        attributes = {k: v for k, v in attributes.items() if k not in ('x', 'y') or v != '0'}
    if element.tag == 'mxCell' and attributes.get('connectable') == '1':
        # draw.io omits the default value when re-encoding cells.
        attributes = {key: value for key, value in attributes.items() if key != 'connectable'}
    return (element.tag, tuple(sorted(attributes.items())), (element.text or '').strip(),
            tuple(canonical(child) for child in element))


def style_map(style):
    result = dict(part.split('=', 1) for part in style.split(';') if '=' in part)
    match = re.search(r'(?:^|;)image=(data:image/svg\+xml;base64,[^;]*)', style)
    if match:
        result['image'] = match.group(1)
    return result


def number(value, default=0):
    try:
        result = float(value if value is not None else default)
    except (TypeError, ValueError):
        raise ValueError('Invalid geometry value')
    if not math.isfinite(result):
        raise ValueError('Non-finite geometry value')
    return result


def is_service(style):
    shape = style.get('shape', '')
    return (shape.startswith('mxgraph.aws4.') and not shape.startswith(('mxgraph.aws4.group', 'mxgraph.aws4.container'))
            or style.get('resIcon', '').startswith('mxgraph.aws4.')
            or shape == 'image' and style.get('image', '').startswith('data:image/svg+xml'))


def group_label(cell):
    return ' '.join(re.sub(r'<[^>]*>', ' ', cell.get('value', '')).casefold().split())


def scaling_group(cell):
    style = style_map(cell.get('style', ''))
    return 'auto scaling group' in group_label(cell) or (
        'auto_scaling_group' in style.get('grIcon', '').casefold()
    )


def scaling_members(group, cells):
    explicit = group.get('awsGroupMembers')
    if explicit is not None:
        return [member.strip() for member in explicit.split(',') if member.strip()]
    return [ident for ident, cell in cells.items()
            if cell.get('parent') == group.get('id') and cell.get('vertex') == '1'
            and is_service(style_map(cell.get('style', '')))]


def inside_gaps(inner, outer):
    left, top, right, bottom = inner
    return left-outer[0], top-outer[1], outer[2]-right, outer[3]-bottom


def load_library_hashes(directory):
    hashes = set()
    for path in sorted(Path(directory).glob('*.xml')):
        root = ET.parse(path).getroot()
        if root.tag != 'mxlibrary':
            continue
        for item in json.loads(root.text or '[]'):
            data = item.get('data', '')
            if data.startswith('data:image/svg+xml;base64,'):
                hashes.add(hashlib.sha256(base64.b64decode(data.split(',', 1)[1], validate=True)).hexdigest())
    if not hashes:
        raise ValueError('No SVG entries in library directory')
    return hashes


def check_graph(graph, report, page, library_hashes=None, max_whitespace=8):
    def add(level, code, detail, cell=None):
        report.append(dict(status=level, code=code, page=page, cell=cell, detail=detail))
    cells = graph.findall('./root/mxCell')
    if not cells:
        add('FAIL', 'cells_missing', 'mxGraphModel has no direct mxCell elements')
        return
    ids = [c.get('id') for c in cells]
    if any(not i for i in ids) or len(set(ids)) != len(ids):
        add('FAIL', 'ids', 'Cell IDs are missing or duplicated')
        return
    by_id = {c.get('id'): c for c in cells}
    if '0' not in by_id or '1' not in by_id or by_id['1'].get('parent') != '0':
        add('FAIL', 'layers', 'Root and default layer are missing or invalid')
    grid = number(graph.get('gridSize'), 0)
    if graph.get('grid') != '1' or grid <= 0:
        add('FAIL', 'grid', 'Grid must be enabled with an explicit positive gridSize')
    background = graph.get('background')
    if background and background.lower() not in ('#ffffff', 'white', 'none'):
        add('WARN', 'background', 'Diagram background is not white; inspect the exported image')
    if not background or background.lower() == 'none':
        add('UNKNOWN', 'background', 'Rendered background is not explicitly white')
    def position(cell):
        x = y = 0.0
        seen = set()
        current = cell
        while current is not None:
            ident = current.get('id')
            if ident in seen:
                raise ValueError('Cycle in parent chain')
            seen.add(ident)
            geom = current.find('mxGeometry')
            if geom is not None:
                x += number(geom.get('x'))
                y += number(geom.get('y'))
            parent = current.get('parent')
            if parent and parent not in by_id:
                raise ValueError('Missing parent ' + parent)
            current = by_id.get(parent)
        return x, y
    scaling_groups = {
        ident: scaling_members(cell, by_id)
        for ident, cell in by_id.items() if cell.get('vertex') == '1' and scaling_group(cell)
    }

    def ancestors(ident):
        visited = set()
        while ident in by_id and ident not in visited:
            visited.add(ident)
            ident = by_id[ident].get('parent')
        return visited

    overlay_ancestors = {
        ident: {ancestor for member in members for ancestor in ancestors(member)}
        for ident, members in scaling_groups.items() if by_id[ident].get('awsGroupMembers') is not None
    }
    services = []
    for cell in cells:
        ident = cell.get('id')
        try:
            x, y = position(cell)
        except ValueError as error:
            add('FAIL', 'parent', str(error), ident)
            continue
        style = style_map(cell.get('style', ''))
        geom = cell.find('mxGeometry')
        if cell.get('vertex') == '1' and style.get('shape', '').startswith('mxgraph.aws4.group'):
            if group_label(cell).startswith('private subnet') and style.get('align') != 'left':
                add('FAIL', 'subnet_heading_alignment', 'Private Subnet heading must be left-aligned beside its icon', ident)
            has_stroke = style.get('grStroke') != '0' and style.get('strokeColor') != 'none'
            has_fill = style.get('fillColor') not in (None, '', 'none')
            if not has_stroke and not has_fill:
                add('FAIL', 'group_border', 'AWS group requires a visible boundary or fill', ident)
            if geom is not None and grid > 0:
                try:
                    unit = grid * 4
                    values = (x, y, number(geom.get('width')), number(geom.get('height')))
                    if any(abs(value / unit - round(value / unit)) > 1e-6 for value in values):
                        add('FAIL', 'group_alignment', f'Group position and size must be multiples of {unit:g}', ident)
                except ValueError as error:
                    add('FAIL', 'geometry', str(error), ident)
        if geom is not None and geom.get('relative') == '1' and cell.get('vertex') == '1':
            anchor_for = cell.get('awsLabelAnchorFor')
            if anchor_for:
                parent = by_id.get(anchor_for)
                valid = (cell.get('parent') == anchor_for and parent is not None
                         and is_service(style_map(parent.get('style', '')))
                         and style.get('opacity') == '0')
                if not valid:
                    add('FAIL', 'label_standoff', 'Invisible label standoff must be a child of its target service', ident)
                else:
                    add('UNKNOWN', 'label_standoff', 'Transparent target below the label requires rendered SVG verification', ident)
                continue
            add('UNKNOWN', 'relative_geometry', 'Relative vertex coordinates cannot be checked automatically', ident)
            continue
        parent = by_id.get(cell.get('parent'))
        parent_geom = parent.find('mxGeometry') if parent is not None else None
        if cell.get('vertex') == '1' and geom is not None and parent_geom is not None and parent.get('vertex') == '1':
            try:
                px, py = position(parent)
                w, h = number(geom.get('width')), number(geom.get('height'))
                pw, ph = number(parent_geom.get('width')), number(parent_geom.get('height'))
                if x < px - 1e-6 or y < py - 1e-6 or x + w > px + pw + 1e-6 or y + h > py + ph + 1e-6:
                    add('FAIL', 'containment', 'Vertex rectangle extends outside its parent rectangle', ident)
                elif (grid > 0 and style.get('shape', '').startswith('mxgraph.aws4.group')
                      and style_map(parent.get('style', '')).get('shape', '').startswith('mxgraph.aws4.group')):
                    unit = grid * 4
                    gaps = (x-px, y-py, px+pw-(x+w), py+ph-(y+h))
                    if any(gap < unit-1e-6 for gap in gaps):
                        add('FAIL', 'group_padding', 'Nested groups require at least 1 gdot between boundaries', ident)
                    if any(abs(gap/unit-round(gap/unit)) > 1e-6 for gap in gaps):
                        add('FAIL', 'group_padding_grid', 'Nested group boundary gaps must use whole gdot units', ident)
            except ValueError as error:
                add('FAIL', 'geometry', str(error), ident)
        if cell.get('vertex') == '1' and is_service(style):
            services.append(ident)
            if geom is None:
                add('FAIL', 'geometry', 'Service has no geometry', ident)
                continue
            try:
                width, height = number(geom.get('width')), number(geom.get('height'))
            except ValueError as error:
                add('FAIL', 'geometry', str(error), ident)
                continue
            if grid > 0:
                unit = grid * 4
                if abs(width - unit) > 1e-6 or abs(height - unit) > 1e-6:
                    add('FAIL', 'icon_size', f'Expected {unit:g} × {unit:g}; got {width:g} × {height:g}', ident)
                if any(abs(v / unit - round(v / unit)) > 1e-6 for v in (x, y)):
                    add('FAIL', 'icon_alignment', f'Absolute position ({x:g}, {y:g}) is not on the {unit:g} grid', ident)
            if style.get('fontSize') != '12':
                add('FAIL', 'label_font', 'Service label must explicitly use fontSize=12', ident)
            if not (cell.get('value') or '').strip():
                add('WARN', 'label_missing', 'Service has no label; grouped/separate labels require review', ident)
            elif re.search(r'\b(?:AWS|Amazon)\b', cell.get('value', ''), re.I):
                add('FAIL', 'label_prefix', 'Remove AWS/Amazon from the service label', ident)
            if style.get('verticalLabelPosition') != 'bottom':
                add('WARN', 'label_position', 'Label position is not explicitly below icon', ident)
            expected_ports = {(a / 4, b / 4, 0) for a in range(5) for b in range(5) if a in (0, 4) or b in (0, 4)}
            try:
                actual_ports = [tuple(point) for point in json.loads(style.get('points', '[]'))]
                if style.get('outlineConnect') != '0' or len(actual_ports) != 16 or set(actual_ports) != expected_ports:
                    add('FAIL', 'ports', 'Expected all 16 perimeter connection points and outlineConnect=0', ident)
            except (TypeError, ValueError):
                add('FAIL', 'ports', 'Connection point data is invalid', ident)
            image = style.get('image', '')
            if image.startswith(('data:image/svg+xml;base64,', 'data:image/svg+xml,')) and library_hashes is not None:
                try:
                    digest = hashlib.sha256(base64.b64decode(image.split(',', 1)[1], validate=True)).hexdigest()
                    if digest not in library_hashes:
                        add('WARN', 'icon_origin', 'Embedded SVG does not match the supplied library byte-for-byte', ident)
                except ValueError:
                    add('FAIL', 'icon_data', 'Embedded SVG base64 is invalid', ident)
            else:
                add('UNKNOWN', 'icon_origin', 'Verify the complete icon style and official provenance', ident)
        if cell.get('edge') == '1':
            if geom is None:
                add('FAIL', 'edge_geometry', 'Edge is missing mxGeometry', ident)
            for endpoint in ('source', 'target'):
                if not cell.get(endpoint) or cell.get(endpoint) not in by_id:
                    add('FAIL', 'edge_endpoint', f'{endpoint} is missing or refers to a missing cell', ident)
            if style.get('strokeColor', '').lower() not in ('#000000', '#000', 'black'):
                add('FAIL', 'edge_color', 'Edge must explicitly be black', ident)
            if style.get('rounded') != '1' or style.get('edgeStyle') != 'orthogonalEdgeStyle':
                add('FAIL', 'edge_style', 'Edge must use a rounded orthogonal connector', ident)
            if style.get('jumpStyle') not in ('arc', 'gap', 'sharp'):
                add('WARN', 'edge_jump', 'Crossing jump style is not explicitly configured', ident)
            if style.get('endArrow') in (None, 'none'):
                add('WARN', 'edge_arrow', 'Target arrow is not explicitly specified', ident)
    if not services:
        add('UNKNOWN', 'services', 'No supported AWS service shapes were recognized; inspect other shape formats')
    else:
        add('PASS', 'services_scanned', f'{len(services)} recognized service icons checked')

    if grid > 0:
        unit = grid * 4
        for ident, members in scaling_groups.items():
            group = by_id[ident]
            if not members or len(set(members)) != len(members):
                add('FAIL', 'asg_members', 'List each member exactly once in awsGroupMembers for an overlay', ident)
                continue
            try:
                gx, gy = position(group)
                geom = group.find('mxGeometry')
                if geom is None:
                    raise ValueError('Auto Scaling group has no geometry')
                bounds = gx, gy, gx+number(geom.get('width')), gy+number(geom.get('height'))
                for member in members:
                    cell = by_id.get(member)
                    geometry = cell.find('mxGeometry') if cell is not None else None
                    if (geometry is None or cell.get('vertex') != '1' or geometry.get('relative') == '1'
                            or not is_service(style_map(cell.get('style', '')))):
                        add('FAIL', 'asg_members', f'{member} is not an absolute AWS service vertex', ident)
                        continue
                    x, y = position(cell)
                    icon = x, y, x+number(geometry.get('width')), y+number(geometry.get('height'))
                    if min(inside_gaps(icon, bounds)) < unit - 1e-6:
                        add('FAIL', 'asg_member_padding',
                            f'Auto Scaling group {ident} must leave at least 1 gdot around the member icon', member)
            except ValueError as error:
                add('FAIL', 'geometry', str(error), ident)

        # Compare declared rectangles, not rendered text or paths.
        rectangles_by_parent = {}
        for cell in cells:
            geom = cell.find('mxGeometry')
            if cell.get('vertex') != '1' or geom is None or geom.get('relative') == '1':
                continue
            style = style_map(cell.get('style', ''))
            if not (is_service(style) or style.get('shape', '').startswith('mxgraph.aws4.group')):
                continue
            try:
                x, y = position(cell)
                width, height = number(geom.get('width')), number(geom.get('height'))
                if width > 0 and height > 0:
                    rectangles_by_parent.setdefault(cell.get('parent'), []).append((cell, x, y, x + width, y + height))
            except ValueError:
                continue
        for parent_id, children in rectangles_by_parent.items():
            groups = [child for child in children if style_map(child[0].get('style', '')).get('shape', '').startswith('mxgraph.aws4.group')]
            for i, a in enumerate(groups):
                for b in groups[i+1:]:
                    aid, bid = a[0].get('id'), b[0].get('id')
                    if aid in overlay_ancestors.get(bid, ()) or bid in overlay_ancestors.get(aid, ()):
                        continue
                    gx = max(a[1]-b[3], b[1]-a[3], 0)
                    gy = max(a[2]-b[4], b[2]-a[4], 0)
                    if gx == 0 and gy == 0:
                        add('FAIL', 'group_spacing', f'Group boundaries overlap or touch {b[0].get("id")}', a[0].get('id'))
                    elif (gx == 0 or gy == 0):
                        gap = gx + gy
                        if gap < unit-1e-6 or abs(gap/unit-round(gap/unit)) > 1e-6:
                            add('FAIL', 'group_spacing', f'Gap to {b[0].get("id")} must be at least 1 gdot in whole units', a[0].get('id'))
            parent = by_id.get(parent_id)
            if parent is not None and style_map(parent.get('style', '')).get('shape', '').startswith('mxgraph.aws4.group'):
                geom = parent.find('mxGeometry')
                if geom is not None:
                    try:
                        px, py = position(parent)
                        right, bottom = px + number(geom.get('width')), py + number(geom.get('height'))
                        margins = {'left': min(c[1] for c in children) - px,
                                   'right': right - max(c[3] for c in children),
                                   'top': min(c[2] for c in children) - py,
                                   'bottom': bottom - max(c[4] for c in children)}
                        for child, left, top, child_right, child_bottom in children:
                            if is_service(style_map(child.get('style', ''))):
                                gaps = (left-px, top-py, right-child_right, bottom-child_bottom)
                                if min(gaps) < unit - 1e-6:
                                    add('FAIL', 'service_padding',
                                        f'Service icon must be at least 1 gdot inside group {parent_id}', child.get('id'))
                    except ValueError:
                        pass
            icons = [c for c in children if is_service(style_map(c[0].get('style', '')))]
            for axis in ('horizontal', 'vertical'):
                ordered = sorted(icons, key=lambda c: c[1] if axis == 'horizontal' else c[2])
                for i, a in enumerate(ordered):
                    for b in ordered[i+1:]:
                        if axis == 'horizontal':
                            aligned = min(a[4], b[4]) > max(a[2], b[2])
                            gap = b[1] - a[3]
                            between = any(min(a[3], b[1]) < c[1] < max(a[3], b[1]) and min(a[4], c[4]) > max(a[2], c[2]) for c in ordered if c is not a and c is not b)
                        else:
                            aligned = min(a[3], b[3]) > max(a[1], b[1])
                            gap = b[2] - a[4]
                            between = any(min(a[4], b[2]) < c[2] < max(a[4], b[2]) and min(a[3], c[3]) > max(a[1], c[1]) for c in ordered if c is not a and c is not b)
                        if aligned and not between and (gap >= 0 or axis == 'horizontal') and (gap < unit - 1e-6 or abs(gap/unit-round(gap/unit)) > 1e-6):
                            add('FAIL', 'service_spacing', f'{axis} gap to {b[0].get("id")} must be at least 1 gdot in whole units', a[0].get('id'))

    # These checks use only topology and explicit intermediate waypoints. draw.io
    # may alter or add segments during rendering, so they cannot prove clearance.
    def service_kind(cell):
        style = style_map(cell.get('style', ''))
        shape = (style.get('resIcon') or style.get('shape', '')).lower()
        label = (cell.get('value') or '').strip().lower().replace(' ', '')
        if shape.endswith('.route_53') or label in ('route53', 'amazonroute53'):
            return 'route53'
        if shape.endswith('.cloudfront') or label in ('cloudfront', 'amazoncloudfront'):
            return 'cloudfront'
        if shape.endswith('.waf') or label in ('waf', 'awswaf'):
            return 'waf'
        return None

    rectangles = []
    for cell in cells:
        geom = cell.find('mxGeometry')
        if cell.get('vertex') != '1' or geom is None or not is_service(style_map(cell.get('style', ''))):
            continue
        try:
            x, y = position(cell)
            rectangles.append((cell.get('id'), x, y, x + number(geom.get('width')), y + number(geom.get('height'))))
        except ValueError:
            continue
    explicit_segments = []
    side_ports = {}
    for edge in (c for c in cells if c.get('edge') == '1'):
        src, dst = by_id.get(edge.get('source')), by_id.get(edge.get('target'))
        edge_style = style_map(edge.get('style', ''))
        for kind, endpoint, prefix in (('source', src, 'exit'), ('target', dst, 'entry')):
            if endpoint is None:
                continue
            anchor_for = endpoint.get('awsLabelAnchorFor')
            if anchor_for:
                logical = by_id.get(anchor_for)
                geometry = endpoint.find('mxGeometry')
                if logical is None or geometry is None or not is_service(style_map(logical.get('style', ''))):
                    add('FAIL', 'label_standoff', 'Standoff has no valid target service', edge.get('id'))
                    continue
                try:
                    x, y = float(geometry.get('x')), float(geometry.get('y'))
                    if geometry.get('relative') != '1' or abs(y - 1) > 1e-6 or not 0 < x < 1:
                        raise ValueError('Invalid bottom anchor')
                    side_ports.setdefault((anchor_for, 'bottom'), []).append((x, edge.get('id'), kind))
                except (ValueError, TypeError):
                    add('FAIL', 'label_standoff', 'Standoff must specify a bottom-side relative position', edge.get('id'))
                continue
            if not is_service(style_map(endpoint.get('style', ''))):
                continue
            try:
                if prefix+'X' not in edge_style or prefix+'Y' not in edge_style:
                    raise ValueError('No explicit port')
                x, y = float(edge_style[prefix+'X']), float(edge_style[prefix+'Y'])
                if x in (0, 1) and 0 < y < 1:
                    side, offset = ('left' if x == 0 else 'right'), y
                elif y in (0, 1) and 0 < x < 1:
                    side, offset = ('top' if y == 0 else 'bottom'), x
                    marker_style = 'endArrow' if kind == 'target' else 'startArrow'
                    default_marker = 'classic' if kind == 'target' else 'none'
                    if y == 1 and edge_style.get(marker_style, default_marker) != 'none' and endpoint.get('value', '').strip():
                        add('FAIL', 'label_standoff',
                            'Bottom arrowhead requires a child anchor below the service label', edge.get('id'))
                else:
                    add('FAIL', 'port_position', 'Use quarter, middle or three-quarter positions on an edge; corners are not allowed', edge.get('id'))
                    continue
                side_ports.setdefault((endpoint.get('id'), side), []).append((offset, edge.get('id'), kind))
            except (ValueError, TypeError):
                add('UNKNOWN', 'port_position', 'Explicit connection coordinates are required to check side positions', edge.get('id'))
        if src is not None and dst is not None:
            # An unpinned, straight connection from below normally enters the
            # bottom of the target and crosses its label.
            edge_geom = edge.find('mxGeometry')
            points = edge_geom.findall("./Array[@as='points']/mxPoint") if edge_geom is not None else []
            if (is_service(style_map(src.get('style', ''))) and is_service(style_map(dst.get('style', '')))
                    and dst.get('value', '').strip() and edge_style.get('endArrow', 'classic') != 'none'
                    and 'entryX' not in edge_style and 'entryY' not in edge_style and not points):
                try:
                    sx, sy = position(src)
                    tx, ty = position(dst)
                    sg, tg = src.find('mxGeometry'), dst.find('mxGeometry')
                    if (sy >= ty + number(tg.get('height'))
                            and min(sx + number(sg.get('width')), tx + number(tg.get('width'))) > max(sx, tx)):
                        add('FAIL', 'label_standoff',
                            'Implicit bottom arrowhead requires a child anchor below the service label', edge.get('id'))
                except (ValueError, AttributeError):
                    pass
            source_kind = service_kind(src)
            target_service = by_id.get(dst.get('awsLabelAnchorFor'), dst)
            target_kind = service_kind(target_service)
            if target_kind == 'route53' or (target_kind == 'waf' and source_kind == 'cloudfront'):
                source_geom = src.find('mxGeometry')
                target_geom = target_service.find('mxGeometry')
                if source_geom is not None and target_geom is not None:
                    try:
                        _, source_y = position(src)
                        _, target_y = position(target_service)
                        bottom_entry = (target_service is not dst
                                        and number(edge_style.get('entryX'), -1) == .5
                                        and number(edge_style.get('entryY'), -1) == 1)
                        if source_y >= target_y + number(target_geom.get('height')) and not bottom_entry:
                            add('FAIL', 'preferred_bottom_entry',
                                'Source is below its target; connect upward to a child anchor below the target label',
                                edge.get('id'))
                    except ValueError:
                        pass
            if source_kind == 'route53' and target_kind == 'cloudfront':
                add('FAIL', 'dns_as_proxy', 'Route 53 must not forward traffic to CloudFront; show client DNS and HTTPS separately', edge.get('id'))
            if source_kind == 'waf' and target_kind != 'cloudfront':
                add('FAIL', 'waf_as_proxy', 'WAF is an association, not an origin or traffic-forwarding hop', edge.get('id'))
        geom = edge.find('mxGeometry')
        points = geom.findall('./Array[@as="points"]/mxPoint') if geom is not None else []
        try:
            parent = by_id.get(edge.get('parent'))
            ox, oy = position(parent) if parent is not None else (0, 0)
            coords = [(number(p.get('x')) + ox, number(p.get('y')) + oy) for p in points]
        except ValueError:
            continue
        # draw.io may reroute terminal segments; confirm candidates in the SVG.
        if coords:
            for terminal, prefix, waypoint in ((src, 'exit', coords[0]), (dst, 'entry', coords[-1])):
                if terminal is None or not is_service(style_map(terminal.get('style', ''))):
                    continue
                rect = next((r for r in rectangles if r[0] == terminal.get('id')), None)
                try:
                    if rect is None:
                        continue
                    x, y = float(edge_style[prefix + 'X']), float(edge_style[prefix + 'Y'])
                    _, left, top, right, bottom = rect
                    endpoint = (left + (right-left)*x, top + (bottom-top)*y)
                    hit = (abs(waypoint[0]-endpoint[0]) < 1e-6 and left <= endpoint[0] <= right
                           and max(min(waypoint[1], endpoint[1]), top) < min(max(waypoint[1], endpoint[1]), bottom)
                           or abs(waypoint[1]-endpoint[1]) < 1e-6 and top <= endpoint[1] <= bottom
                           and max(min(waypoint[0], endpoint[0]), left) < min(max(waypoint[0], endpoint[0]), right))
                    if hit:
                        add('WARN', 'terminal_icon_overlap', f'Terminal waypoint may cross or run along icon {terminal.get("id")}; confirm rendered route', edge.get('id'))
                except (KeyError, ValueError):
                    pass
        for a, b in zip(coords, coords[1:]):
            if a == b or (a[0] != b[0] and a[1] != b[1]):
                continue
            for ident, left, top, right, bottom in rectangles:
                hits = (a[0] == b[0] and left <= a[0] <= right and max(min(a[1], b[1]), top) < min(max(a[1], b[1]), bottom)
                        or a[1] == b[1] and top <= a[1] <= bottom and max(min(a[0], b[0]), left) < min(max(a[0], b[0]), right))
                if hits:
                    add('WARN', 'waypoint_icon_overlap', f'Waypoint segment crosses or runs along icon {ident}; confirm rendered route', edge.get('id'))
            for other_id, c, d in explicit_segments:
                if other_id == edge.get('id'):
                    continue
                overlap = (a[0] == b[0] == c[0] == d[0] and max(min(a[1], b[1]), min(c[1], d[1])) < min(max(a[1], b[1]), max(c[1], d[1]))
                           or a[1] == b[1] == c[1] == d[1] and max(min(a[0], b[0]), min(c[0], d[0])) < min(max(a[0], b[0]), max(c[0], d[0])))
                if overlap:
                    add('WARN', 'waypoint_shared_segment', f'Waypoint segment overlaps edge {other_id}; confirm rendered route', edge.get('id'))
            explicit_segments.append((edge.get('id'), a, b))
    expected_by_count = {1: [0.5], 2: [0.25, 0.75], 3: [0.25, 0.5, 0.75]}
    for (ident, side), connections in side_ports.items():
        values = sorted(item[0] for item in connections)
        expected = expected_by_count.get(len(values))
        if expected is None or any(abs(a-b) > 1e-6 for a,b in zip(values, expected)):
            add('FAIL', 'port_distribution', f'{side} side uses {values}; expected {expected or "at most three connections"}', ident)


def check_requirements(graphs, path, report):
    requirements = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(requirements, dict) or set(requirements) - {'nodes', 'edges'}:
        raise ValueError('Requirements must be an object containing nodes and/or edges')
    cells = [c for graph in graphs for c in graph.findall('./root/mxCell')]
    for kind in ('nodes', 'edges'):
        entries = requirements.get(kind, [])
        if not isinstance(entries, list):
            raise ValueError(f'{kind} must be an array')
        allowed = {'id', 'label', 'parent'} if kind == 'nodes' else {'id', 'source', 'target'}
        for item in entries:
            if not isinstance(item, dict) or not item.get('id') or set(item) - allowed:
                raise ValueError(f'Invalid {kind} requirement: {item!r}')
            candidates = [c for c in cells if c.get('id') == item['id'] and c.get('vertex' if kind == 'nodes' else 'edge') == '1']
            mapping = {'label': 'value', 'parent': 'parent', 'source': 'source', 'target': 'target'}
            ok = len(candidates) == 1 and all(candidates[0].get(mapping[k], '') == str(v) for k, v in item.items() if k != 'id')
            report.append(dict(status='PASS' if ok else 'FAIL', code='requirement', page=None,
                               cell=item['id'], detail=f'{kind} requirement ' + ('matched' if ok else 'missing or mismatched')))


def label_alpha_bounds(data):
    """Return nontransparent bounds of a draw.io RGBA label raster, or None."""
    if not data.startswith(PNG): raise ValueError('Invalid label PNG')
    offset = 8; compressed = []; header = None
    while offset + 12 <= len(data):
        size = struct.unpack_from('>I', data, offset)[0]
        end = offset + size + 12
        if end > len(data) or size > MAX_DATA: raise ValueError('Invalid label PNG chunk')
        kind = data[offset+4:offset+8]; payload = data[offset+8:offset+8+size]
        if zlib.crc32(kind + payload) & 0xffffffff != struct.unpack_from('>I', data, offset+8+size)[0]: raise ValueError('Invalid label PNG CRC')
        if kind == b'IHDR': header = struct.unpack('>IIBBBBB', payload)
        if kind == b'IDAT': compressed.append(payload)
        offset = end
        if kind == b'IEND': break
    if not header: raise ValueError('Missing label PNG header')
    width,height,depth,color,compression,filter_method,interlace = header
    if not width or not height or width*height > 4_000_000 or (depth,color,compression,filter_method,interlace) != (8,6,0,0,0):
        raise ValueError('Unsupported label PNG format')
    raw = inflate(b''.join(compressed)); stride=width*4
    if len(raw) != (stride+1)*height: raise ValueError('Invalid label PNG pixels')
    previous=bytearray(stride); bounds=None
    for y in range(height):
        start=y*(stride+1); filter_type=raw[start]; row=bytearray(raw[start+1:start+1+stride])
        if filter_type > 4: raise ValueError('Unsupported label PNG filter')
        for i in range(stride):
            left=row[i-4] if i >= 4 else 0; above=previous[i]; upper_left=previous[i-4] if i >= 4 else 0
            if filter_type == 1: prediction=left
            elif filter_type == 2: prediction=above
            elif filter_type == 3: prediction=(left+above)//2
            elif filter_type == 4:
                p=left+above-upper_left; pa=abs(p-left); pb=abs(p-above); pc=abs(p-upper_left)
                prediction=left if pa <= pb and pa <= pc else above if pb <= pc else upper_left
            else: prediction=0
            row[i]=(row[i]+prediction)&255
        for x in range(width):
            if row[x*4+3]:
                bounds=(x,y,x+1,y+1) if bounds is None else (min(bounds[0],x),min(bounds[1],y),max(bounds[2],x+1),max(bounds[3],y+1))
        previous=row
    return bounds, width, height


def distance(a, b):
    return abs(a[0]-b[0]) + abs(a[1]-b[1])


def terminal_straight(pieces):
    """Return visible straight-run length before the first change of direction."""
    length = 0
    direction = None
    for start, end in pieces:
        dx, dy = end[0]-start[0], end[1]-start[1]
        step = (0 if abs(dx) < .05 else (1 if dx > 0 else -1),
                0 if abs(dy) < .05 else (1 if dy > 0 else -1))
        if step == (0, 0):
            continue
        # A curved jump whose endpoints lie on the same axis keeps its direction.
        if (step[0] and step[1]) or (direction is not None and step != direction):
            return length
        direction = step
        length += distance(start, end)
    return None


def collinear_overlap(a, b, c, d, tolerance=.05):
    for axis in (0, 1):
        other = 1 - axis
        if (abs(a[axis]-b[axis]) < tolerance and abs(c[axis]-d[axis]) < tolerance
                and abs(a[axis]-c[axis]) < tolerance
                and max(min(a[other], b[other]), min(c[other], d[other])) + tolerance
                < min(max(a[other], b[other]), max(c[other], d[other]))):
            return True
    return False


def check_arrowheads(edge, cells, pieces, heads, icons, labels, add):
    ident = edge.get('id')
    style = style_map(edge.get('style', ''))
    source, target = pieces[0][0], pieces[-1][1]
    endpoints = []
    if style.get('startArrow', 'none') != 'none':
        endpoints.append(('source', style['startArrow'], source, target))
    if style.get('endArrow', 'classic') != 'none':
        endpoints.append(('target', style.get('endArrow', 'classic'), target, source))
    for side, marker, endpoint, other in endpoints:
        terminal = cells.get(edge.get(side))
        if terminal is None:
            continue
        anchor = terminal.get('awsLabelAnchorFor')
        service_id = anchor or terminal.get('id')
        if service_id not in icons:
            continue
        candidates = heads if len(endpoints) == 1 else [
            (points, radius) for points, radius in heads
            if distance(points[0], endpoint) < distance(points[0], other)
        ]
        if len(candidates) != 1 or marker not in ('classic', 'classicThin', 'block', 'blockThin'):
            add('UNKNOWN', 'rendered_arrow_direction',
                f'Could not identify a supported {side} arrowhead for {service_id}', ident)
            if anchor:
                add('UNKNOWN', 'rendered_standoff', 'Cannot verify arrowhead position below its target label', ident)
            continue

        # draw.io starts classic and block markers at the tip. The remaining
        # points are symmetric about the shaft, including the classic notch.
        (tip, *base), radius = candidates[0]
        x, y = tip
        left, top, right, bottom = icons[service_id]
        dx, dy = (tip[axis] - sum(point[axis] for point in base) / len(base) for axis in (0, 1))
        horizontal = abs(dy) <= .05 and abs(dx) > .05 and top < y < bottom
        vertical = abs(dx) <= .05 and abs(dy) > .05 and left < x < right
        upward = vertical and dy < 0 and y >= bottom - .5
        inward = (upward or (vertical and dy > 0 and y <= top + .5)
                  or (horizontal and (x <= left + .5 if dx > 0 else x >= right - .5)))
        if not (upward if anchor else inward):
            add('FAIL', 'rendered_arrow_direction', f'Arrowhead must point perpendicularly toward icon {service_id}', ident)
        if anchor or (left < x < right and y >= bottom - .5):
            label = labels.get(service_id)
            if label is None and (anchor or terminal.get('value')):
                add('UNKNOWN', 'rendered_standoff', 'Cannot verify arrowhead position below its target label', ident)
            elif label is not None and min(point[1] for point in (tip, *base)) - radius < label[3] - .05:
                add('FAIL', 'rendered_standoff', 'Arrowhead is not completely below the target label', ident)
            elif label is not None:
                add('PASS', 'rendered_standoff', 'Arrowhead is below the target label', ident)


def check_rendered_svg(path, graphs, report):
    def add(level, code, detail, cell=None):
        report.append(dict(status=level, code=code, page=1, cell=cell, detail=detail))
    svg = ET.parse(path).getroot()
    content = svg.get('content')
    if len(graphs) != 1 or not content:
        raise ValueError('SVG must contain one embedded diagram (-e export)')
    embedded = diagrams(content)
    def cell_map(graph):
        return {c.get('id'): canonical(c) for c in graph.findall('./root/mxCell')}
    if len(embedded) != 1 or cell_map(embedded[0]) != cell_map(graphs[0]):
        raise ValueError('SVG embedded diagram does not match input')
    cells = {c.get('id'): c for c in graphs[0].findall('./root/mxCell')}
    elements = {e.get('data-cell-id'): e for e in svg.iter() if e.get('data-cell-id')}
    def pos(cell):
        x = y = 0
        seen = set()
        while cell is not None:
            if cell.get('id') in seen: raise ValueError('Cycle in SVG source graph')
            seen.add(cell.get('id'))
            g = cell.find('mxGeometry')
            if g is not None: x += number(g.get('x')); y += number(g.get('y'))
            cell = cells.get(cell.get('parent'))
        return x, y
    # An AWS group rectangle's first move is its top-left. The same export
    # translation applies to its paths and to service and edge paths.
    offset = None
    for ident, cell in cells.items():
        if not style_map(cell.get('style', '')).get('shape', '').startswith('mxgraph.aws4.group') or ident not in elements:
            continue
        pathnode = next((e for e in elements[ident].iter() if e.tag.endswith('path') and e.get('d')), None)
        if pathnode is not None:
            match = re.match(r'M\s*([-\d.]+)[ ,]+([-\d.]+)', pathnode.get('d'))
            if match:
                x,y = pos(cell); offset = (float(match[1])-x, float(match[2])-y); break
    if offset is None:
        add('UNKNOWN', 'rendered_offset', 'Could not determine SVG translation from a group rectangle')
        return
    def own_elements(element):
        for child in element:
            if child.get('data-cell-id') is None:
                yield child
                yield from own_elements(child)

    def rendered_label(ident):
        element = elements.get(ident)
        images = [] if element is None else [
            child for child in own_elements(element)
            if child.tag.rsplit('}', 1)[-1] == 'image'
            and child.get('{http://www.w3.org/1999/xlink}href', '').startswith('data:image/png;base64,')
        ]
        if len(images) != 1:
            add('UNKNOWN', 'rendered_label', 'Could not identify exactly one rendered label raster', ident)
            return None
        image = images[0]
        try:
            data = image.get('{http://www.w3.org/1999/xlink}href').split(',', 1)[1]
            bounds, pw, ph = label_alpha_bounds(base64.b64decode(data, validate=True))
            if not bounds:
                add('UNKNOWN', 'rendered_label', 'Label raster is empty', ident)
                return None
            x, y, w, h = (number(image.get(k)) for k in ('x', 'y', 'width', 'height'))
            return (x+bounds[0]*w/pw, y+bounds[1]*h/ph,
                    x+bounds[2]*w/pw, y+bounds[3]*h/ph)
        except (ValueError, zlib.error, struct.error) as error:
            add('UNKNOWN', 'rendered_label', f'Could not inspect label raster: {error}', ident)
            return None

    def intersects(a, b):
        return min(a[2], b[2]) - max(a[0], b[0]) > .5 and min(a[3], b[3]) - max(a[1], b[1]) > .5

    rects = {}
    group_borders = []
    group_bounds = {}
    group_headers = {}
    vertex_bounds = {}
    label_bounds = {}
    for ident, cell in cells.items():
        geom = cell.find('mxGeometry')
        if cell.get('vertex') != '1' or geom is None:
            continue
        style = style_map(cell.get('style', ''))
        service = is_service(style)
        group = style.get('shape', '').startswith('mxgraph.aws4.group') or scaling_group(cell)
        if not (service or group):
            continue
        x, y = pos(cell)
        x += offset[0]
        y += offset[1]
        right, bottom = x+number(geom.get('width')), y+number(geom.get('height'))
        bounds = (x, y, right, bottom)
        vertex_bounds[ident] = bounds
        if service:
            rects[ident] = bounds
        if group:
            group_bounds[ident] = bounds
            group_headers[ident] = []
            if style.get('shape') == 'mxgraph.aws4.group' and 'grIcon' in style:
                # draw.io's standard AWS group header icon occupies 25x25 units.
                icon = (x, y, x+25, y+25)
                rects[ident + ':group-icon'] = icon
                group_headers[ident].append(icon)
            elif 'grIcon' in style:
                add('UNKNOWN', 'rendered_group_icon', 'Group icon position is not supported', ident)
            if style.get('grStroke') != '0' and style.get('strokeColor') != 'none':
                group_borders.extend(((ident, (x, y), (right, y)), (ident, (x, bottom), (right, bottom)),
                                      (ident, (x, y), (x, bottom)), (ident, (right, y), (right, bottom))))
        if cell.get('value'):
            label = rendered_label(ident)
            if label is not None:
                label_bounds[ident] = label
                if group:
                    group_headers[ident].append(label)

    grid = number(graphs[0].get('gridSize'))
    for ident, bounds in vertex_bounds.items():
        label = label_bounds.get(ident)
        parent_id = cells[ident].get('parent')
        if parent_id in group_bounds:
            if any(intersects(area, header) for area in (bounds, label) if area is not None
                   for header in group_headers[parent_id]):
                add('FAIL', 'rendered_group_header_overlap', f'Child overlaps the header of {parent_id}', ident)
        if label is None:
            continue
        group_id = ident if ident in group_bounds else parent_id
        if group_id in group_bounds:
            left, top, right, bottom = group_bounds[group_id]
            clearance = 0 if group_id == ident else max(grid, 0)
            gaps = (label[0]-left, label[1]-top, right-label[2], bottom-label[3])
            if min(gaps) < clearance - .5:
                add('FAIL', 'rendered_label_padding',
                    f'Label does not fit within group {group_id} with {clearance:g} units of clearance', ident)

    for group_id, bounds in group_bounds.items():
        if not scaling_group(cells[group_id]):
            continue
        headers = group_headers[group_id]
        members = scaling_members(cells[group_id], cells)
        for ident, icon in vertex_bounds.items():
            if ident not in group_bounds and ident not in members and intersects(icon, bounds):
                add('FAIL', 'rendered_asg_nonmember',
                    f'Auto Scaling group {group_id} encloses or overlaps an unlisted service', ident)
        for member in members:
            if member in vertex_bounds and headers:
                header_bottom = max(rect[3] for rect in headers)
                if vertex_bounds[member][1] - header_bottom < grid - .5:
                    add('FAIL', 'rendered_asg_header_padding',
                        f'Member must start at least 1 dot below Auto Scaling group {group_id} header', member)
            if member in label_bounds and min(inside_gaps(label_bounds[member], bounds)) < grid - .5:
                add('FAIL', 'rendered_asg_label_padding',
                    f'Member label must stay at least 1 dot inside Auto Scaling group {group_id}', member)

    segments = []
    arrow_segments = []
    for ident, edge in cells.items():
        if edge.get('edge') != '1': continue
        element = elements.get(ident)
        paths = [] if element is None else [p for p in own_elements(element) if p.tag.endswith('path') and p.get('d')]
        lines = [p for p in paths if p.get('pointer-events') == 'stroke']
        if len(lines) != 1:
            add('UNKNOWN', 'rendered_edge', 'Could not identify exactly one rendered edge path', ident); continue
        radius = number(lines[0].get('stroke-width'), 1) / 2
        tokens = re.findall(r'[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?', lines[0].get('d'))
        i=0; current=None; valid=True
        first_segment = len(segments)
        pieces = []
        while i < len(tokens):
            cmd=tokens[i]; i += 1
            try:
                start = current
                if cmd in ('M','L'):
                    point=(float(tokens[i]),float(tokens[i+1])); i+=2
                    if cmd == 'L' and current is not None:
                        segments.append((ident, current, point, radius))
                    current=point
                elif cmd == 'Q':
                    control=(float(tokens[i]),float(tokens[i+1])); end=(float(tokens[i+2]),float(tokens[i+3])); i+=4
                    if current is None: raise ValueError('Q before M')
                    # Sample rounded corners for icon collision checks; only exact
                    # straight segments are used for collinear overlap checks.
                    prev=current
                    for step in range(1, 9):
                        t=step/8; point=((1-t)**2*current[0]+2*(1-t)*t*control[0]+t*t*end[0], (1-t)**2*current[1]+2*(1-t)*t*control[1]+t*t*end[1])
                        segments.append((ident, prev, point, radius)); prev=point
                    current=end
                elif cmd == 'C':
                    c1=(float(tokens[i]),float(tokens[i+1])); c2=(float(tokens[i+2]),float(tokens[i+3])); end=(float(tokens[i+4]),float(tokens[i+5])); i+=6
                    if current is None: raise ValueError('C before M')
                    prev=current
                    for step in range(1, 13):
                        t=step/12; u=1-t
                        point=(u**3*current[0]+3*u*u*t*c1[0]+3*u*t*t*c2[0]+t**3*end[0], u**3*current[1]+3*u*u*t*c1[1]+3*u*t*t*c2[1]+t**3*end[1])
                        segments.append((ident, prev, point, radius)); prev=point
                    current=end
                else: valid=False; break
                if start is not None:
                    pieces.append((start, current))
            except (ValueError, IndexError): valid=False; break
        if not valid or len(segments) == first_segment:
            add('UNKNOWN', 'rendered_edge', 'Unsupported or empty SVG path; manual review required', ident)
        else:
            length = sum(distance(start, end) for start, end in pieces)
            direct = distance(pieces[0][0], pieces[-1][1])
            excess = length - direct
            if grid > 0 and edge.get('source') != edge.get('target'):
                if excess > max(4 * grid, .5) or excess > max(.25 * direct, 2 * grid):
                    add('WARN', 'rendered_edge_detour',
                        f'Path measures {length:g} units versus {direct:g} directly; compare shorter routes', ident)
                for side, trace in (('source', pieces), ('target', [(end, start) for start, end in reversed(pieces)])):
                    straight = terminal_straight(trace)
                    if straight is not None and straight < grid - .05:
                        add('FAIL', 'rendered_terminal_bend',
                            f'{side} has only {straight:g} straight units before a turn; at least 1 dot required', ident)
        heads = []
        for arrow in paths:
            if arrow.get('pointer-events') != 'all' or not any(
                    arrow.get(key, '').lower() not in ('none', '') for key in ('fill', 'stroke')):
                continue
            tokens = re.findall(r'[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?', arrow.get('d'))
            try:
                pts=[]; j=0
                while j < len(tokens):
                    command=tokens[j]; j+=1
                    if command in ('M','L'):
                        pts.append((float(tokens[j]),float(tokens[j+1]))); j+=2
                    elif command == 'Z': break
                    else: raise ValueError('Unsupported arrowhead path')
                if pts and pts[0] == pts[-1]:
                    pts.pop()
                if len(pts) < 3:
                    raise ValueError('Invalid arrowhead path')
                head_radius = number(arrow.get('stroke-width'), 1) / 2
                heads.append((pts, head_radius))
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    arrow_segments.append((ident, a, b, head_radius))
            except (ValueError, IndexError):
                add('UNKNOWN', 'rendered_arrowhead', 'Could not inspect arrowhead outline', ident)
        if valid and pieces:
            check_arrowheads(edge, cells, pieces, heads, rects, label_bounds, add)

    def hits(a, b, rect, inset=.5):
        left, top, right, bottom = rect
        # Liang–Barsky intersection. The icon inset allows contact at a port.
        l, t, r, bot = left + inset, top + inset, right - inset, bottom - inset
        dx=b[0]-a[0]; dy=b[1]-a[1]; low=0.; high=1.
        for p,q in ((-dx,a[0]-l),(dx,r-a[0]),(-dy,a[1]-t),(dy,bot-a[1])):
            if abs(p)<1e-9:
                if q<0: return False
            else:
                v=q/p
                if p<0: low=max(low,v)
                else: high=min(high,v)
                if low>high: return False
        return True
    for ident, label in label_bounds.items():
        for group_id, a, b in group_borders:
            if group_id != ident and hits(a, b, label):
                add('FAIL', 'rendered_border_label_overlap', f'Group boundary {group_id} crosses the label', ident)

    collisions, icon_edge_hits, label_collisions = set(), set(), set()
    overlaps, border_overlaps = set(), set()
    icon_sides = {
        ident: (((l, t), (r, t)), ((l, b), (r, b)), ((l, t), (l, b)), ((r, t), (r, b)))
        for ident, (l, t, r, b) in rects.items()
    }
    for ident, a, b, radius in segments + arrow_segments:
        for icon, rect in rects.items():
            if hits(a, b, rect):
                collisions.add((ident, icon))
            if any(collinear_overlap(a, b, c, d) for c, d in icon_sides[icon]):
                icon_edge_hits.add((ident, icon))
        for label, rect in label_bounds.items():
            if hits(a, b, rect, -radius):
                label_collisions.add((ident, label + ':label'))
    for idx, (ident, a, b, _) in enumerate(segments):
        for other, c, d, _ in segments[:idx]:
            if other != ident and collinear_overlap(a, b, c, d):
                overlaps.add(tuple(sorted((ident, other))))
        for group_id, c, d in group_borders:
            if collinear_overlap(a, b, c, d):
                border_overlaps.add((ident, group_id))
    for edge,icon in sorted(collisions): add('FAIL','rendered_icon_overlap',f'Rendered line or arrowhead crosses icon {icon}',edge)
    for edge, icon in sorted(icon_edge_hits):
        add('FAIL', 'rendered_icon_edge_overlap', f'Rendered line or arrowhead runs along the edge of icon {icon}', edge)
    for edge,label in sorted(label_collisions): add('FAIL','rendered_label_overlap',f'Rendered line or arrowhead crosses label {label}',edge)
    for first,second in sorted(overlaps): add('FAIL','rendered_edge_overlap',f'Rendered line overlaps edge {second}',first)
    for edge,group_id in sorted(border_overlaps): add('FAIL','rendered_group_border_overlap',f'Rendered line overlaps group boundary {group_id}',edge)
    add('PASS','rendered_checked',f'Examined {len(segments)} rendered path segments; unsupported paths remain UNKNOWN')


def validate(path, source=None, requirements=None, library_dir=None, rendered_svg=None, max_whitespace=8):
    report = []
    data = Path(path).read_bytes()
    if data.startswith(PNG):
        xml, dimensions = parse_png(data)
        report.append(dict(status='PASS', code='png_embedded', page=None, cell=None,
                           detail=f'PNG {dimensions[0]} × {dimensions[1]} contains draw.io data'))
    else:
        xml = data.decode('utf-8-sig')
        report.append(dict(status='UNKNOWN', code='image', page=None, cell=None,
                           detail='No PNG image supplied; export and visual checks remain'))
    graphs = diagrams(xml)
    if source:
        expected = diagrams(Path(source).read_text(encoding='utf-8-sig'))
        equal = [canonical(g) for g in graphs] == [canonical(g) for g in expected]
        report.append(dict(status='PASS' if equal else 'FAIL', code='source_compare', page=None, cell=None,
                           detail='Embedded graph matches source' if equal else 'Graph differs from source'))
    else:
        report.append(dict(status='UNKNOWN', code='source_compare', page=None, cell=None,
                           detail='No source supplied; embedded graph cannot be compared'))
    hashes = load_library_hashes(library_dir) if library_dir else None
    for index, graph in enumerate(graphs, 1):
        check_graph(graph, report, index, hashes, max_whitespace)
    if rendered_svg:
        check_rendered_svg(rendered_svg, graphs, report)
    if requirements:
        check_requirements(graphs, requirements, report)
    else:
        report.append(dict(status='UNKNOWN', code='requirements', page=None, cell=None,
                           detail='No requirements supplied; intended services, ownership and relationships are unverified'))
    for code, detail in [
        ('recognition', 'Unrecognized/custom shapes and text labels require review'),
        ('visual', 'Rendering, image background, label bounds, overlap and 400% export require visual inspection'),
        ('routing', 'Actual rendered edge routes, obstacle avoidance, shortest paths and semantics are unverified'),
        ('topology', 'AWS topology, AZ layout, grouping and RDS roles require review against requirements'),
    ]:
        report.append(dict(status='UNKNOWN', code=code, page=None, cell=None, detail=detail))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', help='Editable .drawio.png or .drawio XML')
    parser.add_argument('--source', help='Original .drawio XML to compare with embedded diagram')
    parser.add_argument('--requirements', help='JSON file containing required node/edge IDs and attributes')
    parser.add_argument('--library-dir', help='draw.io XML libraries for matching embedded official SVGs')
    parser.add_argument('--rendered-svg', help='SVG export with embedded diagram, for actual line collision checks')
    parser.add_argument('--max-whitespace', type=float, default=8, help='Deprecated compatibility option; no effect (0.25-1000)')
    parser.add_argument('--json', action='store_true', help='Output machine-readable JSON')
    args = parser.parse_args()
    try:
        if not math.isfinite(args.max_whitespace) or not 0.25 <= args.max_whitespace <= 1000:
            raise ValueError('max-whitespace must be between 0.25 and 1000 gdot')
        report = validate(args.input, args.source, args.requirements, args.library_dir, args.rendered_svg, args.max_whitespace)
    except (OSError, ValueError, ET.ParseError, zlib.error, UnicodeError, json.JSONDecodeError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for item in report:
            location = ''.join((f" page={item['page']}" if item['page'] else '',
                                f" cell={item['cell']}" if item['cell'] else ''))
            print(f"[{item['status']}] {item['code']}{location}: {item['detail']}")
        print('UNKNOWN and WARN checks require review; absence of FAIL is not full compliance.')
    return 1 if any(item['status'] == 'FAIL' for item in report) else 0


if __name__ == '__main__':
    sys.exit(main())
