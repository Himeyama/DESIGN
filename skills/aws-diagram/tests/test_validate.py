import importlib.util
import base64
import json
from pathlib import Path
import struct
import tempfile
import unittest
import urllib.parse
import zlib
import xml.etree.ElementTree as ET
import sys

spec = importlib.util.spec_from_file_location('validator', Path(__file__).parents[1] / 'scripts' / 'validate.py')
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)
sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import standoff


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)


def png_with_xml(xml):
    payload = b'mxGraphModel\0\0' + zlib.compress(urllib.parse.quote(xml).encode())
    return validator.PNG + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0)) + chunk(b'zTXt', payload) + chunk(b'IEND', b'')


PORTS = json.dumps([[a / 4, b / 4, 0] for a in range(5) for b in range(5) if a in (0, 4) or b in (0, 4)], separators=(',', ':'))
XML = ('<mxGraphModel grid="1" gridSize="10" background="#FFFFFF"><root><mxCell id="0"/>'
       '<mxCell id="1" parent="0"/><mxCell id="service" parent="1" vertex="1" value="RDS" '
       'style="shape=mxgraph.aws4.rds;fontSize=12;verticalLabelPosition=bottom;outlineConnect=0;points=' + PORTS + ';">'
       '<mxGeometry x="40" y="80" width="40" height="40" as="geometry"/></mxCell></root></mxGraphModel>')


class ValidationTests(unittest.TestCase):
    def test_png_embedded_source_matches(self):
        with tempfile.TemporaryDirectory() as d:
            png, source = Path(d) / 'graph.png', Path(d) / 'graph.drawio'
            png.write_bytes(png_with_xml(XML))
            source.write_text(XML, encoding='utf-8')
            results = validator.validate(png, source)
            self.assertTrue(any(r['code'] == 'source_compare' and r['status'] == 'PASS' for r in results))
            self.assertFalse(any(r['status'] == 'FAIL' for r in results))
            self.assertTrue(any(r['status'] == 'UNKNOWN' for r in results))

    def test_export_may_omit_connectable_default(self):
        original = validator.diagrams(XML.replace('id="service"', 'id="service" connectable="1"'))[0]
        exported = validator.diagrams(XML)[0]
        disconnected = validator.diagrams(XML.replace('id="service"', 'id="service" connectable="0"'))[0]
        self.assertEqual(validator.canonical(original), validator.canonical(exported))
        self.assertNotEqual(validator.canonical(disconnected), validator.canonical(exported))

    def test_source_mismatch_and_size_failure(self):
        with tempfile.TemporaryDirectory() as d:
            png, source = Path(d) / 'graph.png', Path(d) / 'graph.drawio'
            png.write_bytes(png_with_xml(XML.replace('width="40"', 'width="30"')))
            source.write_text(XML, encoding='utf-8')
            codes = {r['code'] for r in validator.validate(png, source) if r['status'] == 'FAIL'}
            self.assertTrue({'source_compare', 'icon_size'} <= codes)

    def test_corrupt_png_is_rejected(self):
        png = bytearray(png_with_xml(XML))
        png[-1] ^= 1
        with self.assertRaisesRegex(ValueError, 'CRC'):
            validator.parse_png(bytes(png))

    def test_parent_cycle_and_missing_edge(self):
        graph = validator.diagrams(XML.replace('parent="1" vertex="1"', 'parent="service" vertex="1"'))[0]
        report = []
        validator.check_graph(graph, report, 1)
        self.assertTrue(any(r['code'] == 'parent' and r['status'] == 'FAIL' for r in report))
        with tempfile.TemporaryDirectory() as d:
            req = Path(d) / 'req.json'
            req.write_text('{"edges":[{"id":"missing","source":"service","target":"other"}]}')
            validator.check_requirements([graph], req, report)
            self.assertTrue(any(r['code'] == 'requirement' and r['status'] == 'FAIL' for r in report))

    def test_invalid_port_and_outside_parent(self):
        xml = XML.replace('<mxCell id="service"', '<mxCell id="box" parent="1" vertex="1"><mxGeometry x="0" y="0" width="50" height="50"/></mxCell><mxCell id="service"')
        xml = xml.replace('parent="1" vertex="1" value="RDS"', 'parent="box" vertex="1" value="RDS"').replace('outlineConnect=0', 'outlineConnect=1')
        report = []
        validator.check_graph(validator.diagrams(xml)[0], report, 1)
        self.assertTrue({'ports', 'containment'} <= {r['code'] for r in report if r['status'] == 'FAIL'})

    def test_dns_waf_and_group_checks(self):
        xml = XML.replace('</root>', '<mxCell id="route" value="Route 53" vertex="1" parent="1" style="shape=mxgraph.aws4.route_53"><mxGeometry x="0" y="0" width="40" height="40"/></mxCell><mxCell id="cf" value="CloudFront" vertex="1" parent="1" style="shape=mxgraph.aws4.cloudfront"><mxGeometry x="80" y="0" width="40" height="40"/></mxCell><mxCell id="waf" value="WAF" vertex="1" parent="1" style="shape=mxgraph.aws4.waf"><mxGeometry x="160" y="0" width="40" height="40"/></mxCell><mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;grStroke=0;"><mxGeometry x="0" y="0" width="400" height="200"/></mxCell><mxCell id="dns" edge="1" parent="1" source="route" target="cf"><mxGeometry relative="1"/></mxCell><mxCell id="wafproxy" edge="1" parent="1" source="waf" target="service"><mxGeometry relative="1"/></mxCell></root>')
        report = []
        validator.check_graph(validator.diagrams(xml)[0], report, 1)
        codes = {r['code'] for r in report if r['status'] == 'FAIL'}
        self.assertTrue({'dns_as_proxy', 'waf_as_proxy', 'group_border'} <= codes)

    def test_group_accepts_solid_border_or_filled_area(self):
        for group_style, fails in (('strokeColor=#8C4FFF;dashed=0;fillColor=none;', False),
                                   ('grStroke=0;fillColor=#E6F6F7;', False),
                                   ('grStroke=0;fillColor=none;', True),
                                   ('strokeColor=none;fillColor=none;', True)):
            with self.subTest(style=group_style):
                group = ('<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;'
                         + group_style + '"><mxGeometry width="400" height="400"/></mxCell>')
                report = []
                validator.check_graph(validator.diagrams(XML.replace('</root>', group + '</root>'))[0], report, 1)
                self.assertEqual(any(r['code'] == 'group_border' and r['status'] == 'FAIL' for r in report), fails)

    def test_rendered_icon_and_line_collisions(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;dashed=1;"><mxGeometry x="0" y="0" width="400" height="200"/></mxCell><mxCell id="edge1" edge="1" parent="1" source="service" target="service"><mxGeometry relative="1"/></mxCell><mxCell id="edge2" edge="1" parent="1" source="service" target="service"><mxGeometry relative="1"/></mxCell></root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id':'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 400 0')
        for ident, line in [('edge1','M 0 100 L 100 100'), ('edge2','M 20 100 L 120 100')]:
            el = ET.SubElement(svg, 'g', {'data-cell-id':ident})
            ET.SubElement(el, 'path', {'d':line, 'pointer-events':'stroke'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rendered.svg'
            ET.ElementTree(svg).write(path, encoding='utf-8')
            report = []
            validator.check_rendered_svg(path, [graph], report)
            codes = {r['code'] for r in report if r['status'] == 'FAIL'}
            self.assertTrue({'rendered_icon_overlap', 'rendered_edge_overlap'} <= codes)

    def test_connection_positions_by_side(self):
        for values, valid in [([.5], True), ([.25,.75], True), ([.25,.5,.75], True),
                              ([.25], False), ([.5,.75], False), ([.25,.25], False),
                              ([.25,.5,.75,.5], False)]:
            edges = ''.join(f'<mxCell id="e{i}" edge="1" parent="1" source="service" target="sink" style="exitX=1;exitY={v};strokeColor=#000000;edgeStyle=orthogonalEdgeStyle;rounded=1;endArrow=block;jumpStyle=arc;"><mxGeometry relative="1"/></mxCell>' for i,v in enumerate(values))
            xml = XML.replace('</root>', '<mxCell id="sink" vertex="1" parent="1"><mxGeometry x="200" y="200" width="40" height="40"/></mxCell>' + edges + '</root>')
            report = []
            validator.check_graph(validator.diagrams(xml)[0], report, 1)
            bad = any(r['code'] == 'port_distribution' and r['status'] == 'FAIL' for r in report)
            self.assertEqual(bad, not valid, values)
        xml = XML.replace('</root>', '<mxCell id="sink" vertex="1" parent="1"><mxGeometry x="200" y="200" width="40" height="40"/></mxCell><mxCell id="a" edge="1" parent="1" source="service" target="sink" style="exitX=0;exitY=0.5"/><mxCell id="b" edge="1" parent="1" source="service" target="sink" style="exitX=1;exitY=0.5"/></root>')
        report = []
        validator.check_graph(validator.diagrams(xml)[0], report, 1)
        self.assertFalse(any(r['code'] == 'port_distribution' for r in report))

    def test_service_spacing_and_large_margins(self):
        group = '<mxCell id="group" parent="1" vertex="1" style="shape=mxgraph.aws4.group;dashed=1;grStroke=1;"><mxGeometry x="40" y="40" width="800" height="600"/></mxCell>'
        for axis in ('horizontal', 'vertical'):
            for gap, fails in ((40, False), (400, False), (20, True), (0, True), (-20, True)):
                with self.subTest(axis=axis, gap=gap):
                    x, y = (80 + gap, 80) if axis == 'horizontal' else (40, 120 + gap)
                    second = (f'<mxCell id="service2" parent="group" vertex="1" value="S3" '
                              f'style="shape=mxgraph.aws4.s3;fontSize=12;verticalLabelPosition=bottom;outlineConnect=0;points={PORTS};">'
                              f'<mxGeometry x="{x}" y="{y}" width="40" height="40"/></mxCell>')
                    xml = XML.replace('<mxCell id="service"', group + '<mxCell id="service"').replace('id="service" parent="1"', 'id="service" parent="group"').replace('</root>', second + '</root>')
                    report = []
                    validator.check_graph(validator.diagrams(xml)[0], report, 1)
                    self.assertEqual(any(r['code'] == 'service_spacing' and r['status'] == 'FAIL' for r in report), fails)
                    self.assertFalse(any(r['code'] in ('group_whitespace', 'service_whitespace') for r in report))

    def test_service_icon_requires_one_gdot_inside_group(self):
        group = ('<mxCell id="group" parent="1" vertex="1" style="shape=mxgraph.aws4.group;dashed=1;">'
                 '<mxGeometry width="120" height="160"/></mxCell>')
        xml = XML.replace('<mxCell id="service"', group + '<mxCell id="service"')
        xml = xml.replace('id="service" parent="1"', 'id="service" parent="group"')
        for x, expected in ((40, False), (80, True)):
            with self.subTest(x=x):
                graph = validator.diagrams(xml.replace('x="40" y="80"', f'x="{x}" y="80"'))[0]
                report = []
                validator.check_graph(graph, report, 1)
                flagged = any(r['code'] == 'service_padding' and r['status'] == 'FAIL' for r in report)
                self.assertEqual(flagged, expected)

    def test_rendered_group_heading_and_service_label(self):
        group_xml = ('<mxCell id="group" parent="1" vertex="1" value="Auto Scaling Group" '
                     'style="shape=mxgraph.aws4.group;dashed=1;">'
                     '<mxGeometry width="120" height="160"/></mxCell>')
        xml = XML.replace('<mxCell id="service"', group_xml + '<mxCell id="service"')
        xml = xml.replace('id="service" parent="1"', 'id="service" parent="group"')
        xml = xml.replace('</root>', '<mxCell id="edge" edge="1" parent="1" source="group" target="service"/>'
                                     '</root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id': 'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 120 0')
        service = ET.SubElement(group, 'g', {'data-cell-id': 'service'})
        raster = (validator.PNG + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0))
                  + chunk(b'IDAT', zlib.compress(bytes((0, 0, 0, 0, 255)))) + chunk(b'IEND', b''))
        href = 'data:image/png;base64,' + base64.b64encode(raster).decode()
        heading = ET.SubElement(group, 'image', {'x': '40', 'y': '70', 'width': '60', 'height': '20',
                                               '{http://www.w3.org/1999/xlink}href': href})
        label = ET.SubElement(service, 'image', {'x': '40', 'y': '120', 'width': '90', 'height': '20',
                                                '{http://www.w3.org/1999/xlink}href': href})
        edge = ET.SubElement(svg, 'g', {'data-cell-id': 'edge'})
        line = ET.SubElement(edge, 'path', {'d': 'M 0 75 L 110 75', 'pointer-events': 'stroke'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rendered.svg'
            ET.ElementTree(svg).write(path, encoding='utf-8')
            report = []
            validator.check_rendered_svg(path, [graph], report)
            codes = {r['code'] for r in report if r['status'] == 'FAIL'}
            self.assertTrue({'rendered_label_padding', 'rendered_label_overlap',
                             'rendered_group_header_overlap'} <= codes)
            heading.set('y', '20')
            label.set('width', '50')
            line.set('d', 'M 0 100 L 40 100')
            ET.ElementTree(svg).write(path, encoding='utf-8')
            report = []
            validator.check_rendered_svg(path, [graph], report)
            self.assertFalse(any(r['status'] == 'FAIL' for r in report))

    def test_private_subnet_heading_and_cross_az_asg_padding(self):
        def group(ident, label, x, y, w, h, align='left', metadata=''):
            return (f'<mxCell id="{ident}" value="{label}" vertex="1" parent="1" {metadata} '
                    f'style="shape=mxgraph.aws4.group;dashed=1;align={align};">'
                    f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}"/></mxCell>')

        subnet_a = group('a', 'Private Subnet', 0, 40, 200, 200, 'right')
        subnet_c = group('c', 'Private Subnet', 0, 280, 200, 200)
        overlay = group('asg', 'Auto Scaling Group', 0, 80, 120, 320,
                        metadata='awsGroupMembers="service,second"')
        svc = XML[XML.index('<mxCell id="service"'):XML.index('</root>')]
        first = svc.replace('parent="1"', 'parent="a"')
        second = svc.replace('id="service"', 'id="second"').replace('parent="1"', 'parent="c"')
        def checks(overlay_style, first_subnet):
            xml = XML.replace(svc, first_subnet + subnet_c + overlay_style + first + second)
            report = []
            validator.check_graph(validator.diagrams(xml)[0], report, 1)
            return {(r['code'], r['cell']) for r in report if r['status'] == 'FAIL'}

        issues = checks(overlay, subnet_a)
        self.assertIn(('subnet_heading_alignment', 'a'), issues)
        self.assertIn(('asg_member_padding', 'second'), issues)
        self.assertNotIn(('group_spacing', 'a'), issues)
        larger = overlay.replace('height="320"', 'height="360"')
        self.assertEqual(checks(larger, subnet_a.replace('align=right', 'align=left')), set())
        self.assertIn(('asg_members', 'asg'), checks(overlay.replace(',second', ',missing'), subnet_a))

    def test_rendered_asg_overlay_checks_non_child_label_and_header(self):
        group_xml = ('<mxCell id="asg" parent="1" vertex="1" value="Auto Scaling group" awsGroupMembers="service" '
                     'style="shape=mxgraph.aws4.group;dashed=1;">'
                     '<mxGeometry width="120" height="160"/></mxCell>')
        xml = XML.replace('</root>', group_xml + '</root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id': 'asg'})
        ET.SubElement(group, 'path', d='M 0 0 L 120 0')
        service = ET.SubElement(svg, 'g', {'data-cell-id': 'service'})
        raster = (validator.PNG + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0))
                  + chunk(b'IDAT', zlib.compress(bytes((0, 0, 0, 0, 255)))) + chunk(b'IEND', b''))
        href = 'data:image/png;base64,' + base64.b64encode(raster).decode()
        heading = ET.SubElement(group, 'image', {'x': '32', 'y': '65', 'width': '60', 'height': '12',
                                               '{http://www.w3.org/1999/xlink}href': href})
        label = ET.SubElement(service, 'image', {'x': '40', 'y': '145', 'width': '40', 'height': '12',
                                                '{http://www.w3.org/1999/xlink}href': href})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rendered.svg'
            ET.ElementTree(svg).write(path, encoding='utf-8')
            report = []
            validator.check_rendered_svg(path, [graph], report)
            self.assertEqual({r['code'] for r in report if r['status'] == 'FAIL'},
                             {'rendered_asg_header_padding', 'rendered_asg_label_padding'})
            heading.set('y', '20')
            label.set('y', '130')
            ET.ElementTree(svg).write(path, encoding='utf-8')
            report = []
            validator.check_rendered_svg(path, [graph], report)
            self.assertFalse(any(r['status'] == 'FAIL' for r in report))

    def test_implicit_bottom_entry_requires_anchor(self):
        sender = ('<mxCell id="sender" value="LB" parent="1" vertex="1" '
                  'style="shape=mxgraph.aws4.network_load_balancer;">'
                  '<mxGeometry x="40" y="240" width="40" height="40"/></mxCell>')
        edge = ('<mxCell id="edge" edge="1" parent="1" source="sender" target="service" '
                'style="edgeStyle=orthogonalEdgeStyle;rounded=1;strokeColor=#000000;{style}">'
                '<mxGeometry relative="1">{points}</mxGeometry></mxCell>')
        for style, points, expected in (('', '', True),
                ('entryX=0;entryY=0.5;', '', False),
                ('endArrow=none;', '', False),
                ('', '<Array as="points"><mxPoint x="160" y="180"/></Array>', False)):
            with self.subTest(style=style, points=points):
                graph = validator.diagrams(XML.replace('</root>', sender + edge.format(style=style, points=points) + '</root>'))[0]
                report = []
                validator.check_graph(graph, report, 1)
                self.assertEqual(any(r['code'] == 'label_standoff' and r['status'] == 'FAIL' for r in report), expected)
                if expected:
                    standoff.attach(graph, 'edge', 'service', 24)
                    report = []
                    validator.check_graph(graph, report, 1)
                    self.assertFalse(any(r['code'] == 'label_standoff' and r['status'] == 'FAIL' for r in report))

    def test_route53_and_waf_use_bottom_standoffs_from_below(self):
        for name, shape, source in [('Route 53', 'route_53', 'client'), ('WAF', 'waf', 'CloudFront')]:
            with self.subTest(shape=shape):
                xml = XML.replace('value="RDS"', f'value="{name}"').replace('aws4.rds', f'aws4.{shape}')
                xml = xml.replace('</root>', f'<mxCell id="sender" value="{source}" parent="1" vertex="1">'
                                             '<mxGeometry x="40" y="240" width="40" height="40"/></mxCell>'
                                             '<mxCell id="edge" parent="1" edge="1" source="sender" target="service" '
                                             'style="entryX=0;entryY=0.5;exitX=0.5;exitY=0;"/>'
                                             '</root>')
                graph = validator.diagrams(xml)[0]
                report = []
                validator.check_graph(graph, report, 1)
                self.assertTrue(any(r['code'] == 'preferred_bottom_entry' and r['status'] == 'FAIL'
                                    for r in report))
                standoff.attach(graph, 'edge', 'service', 24)
                report = []
                validator.check_graph(graph, report, 1)
                self.assertFalse(any(r['code'] == 'preferred_bottom_entry' for r in report))

    def test_rendered_terminal_run_counts_round_turns_and_ignores_jumps(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;">'
                                     '<mxGeometry width="400" height="400"/></mxCell>'
                                     '<mxCell id="edge" edge="1" parent="1" source="group" target="service"/>'
                                     '</root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id': 'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 400 0')
        edge = ET.SubElement(svg, 'g', {'data-cell-id': 'edge'})
        line = ET.SubElement(edge, 'path', {'pointer-events': 'stroke'})
        cases = [
            ('M 100 200 L 140 200 Q 145 200 145 205 L 145 208', {'target'}),
            ('M 100 200 L 103 200 L 103 260', {'source'}),
            ('M 100 200 L 103 200 C 105 190 108 190 110 200 L 140 200 Q 145 200 145 205 L 145 220', set()),
            ('M 100 200 L 145 200', set()),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rendered.svg'
            for trace, expected in cases:
                with self.subTest(trace=trace):
                    line.set('d', trace)
                    ET.ElementTree(svg).write(path, encoding='utf-8')
                    report = []
                    validator.check_rendered_svg(path, [graph], report)
                    self.assertEqual({r['detail'].split()[0] for r in report
                                      if r['code'] == 'rendered_terminal_bend' and r['status'] == 'FAIL'}, expected)

    def test_rendered_route_detour(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;">'
                                     '<mxGeometry width="400" height="400"/></mxCell>'
                                     '<mxCell id="edge" edge="1" parent="1" source="group" target="service"/>'
                                     '</root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id': 'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 400 0')
        edge = ET.SubElement(svg, 'g', {'data-cell-id': 'edge'})
        line = ET.SubElement(edge, 'path', {'pointer-events': 'stroke'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rendered.svg'
            for trace, expected in [('M 40 200 L 140 200', False),
                                    ('M 40 200 L 40 214 L 140 214 L 140 200', True),
                                    ('M 40 200 L 40 320 L 140 320 L 140 200', True)]:
                with self.subTest(trace=trace):
                    line.set('d', trace)
                    ET.ElementTree(svg).write(path, encoding='utf-8')
                    report = []
                    validator.check_rendered_svg(path, [graph], report)
                    flagged = any(r['code'] == 'rendered_edge_detour' and r['status'] == 'WARN' for r in report)
                    self.assertEqual(flagged, expected)

    def test_group_grid_padding_and_sibling_spacing(self):
        def group(ident, parent, x, y, width, height):
            return (f'<mxCell id="{ident}" parent="{parent}" vertex="1" style="shape=mxgraph.aws4.group;dashed=1;grStroke=1;">'
                    f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}"/></mxCell>')
        outer = group('outer', '1', 40, 40, 400, 400)
        first = group('first', 'outer', 40, 40, 120, 120)
        second = group('second', 'outer', 200, 40, 120, 120)
        good = validator.diagrams(XML.replace('</root>', outer + first + second + '</root>'))[0]
        report = []
        validator.check_graph(good, report, 1)
        self.assertFalse(any(r['code'] in ('group_alignment', 'group_padding', 'group_padding_grid', 'group_spacing') for r in report))
        bad = validator.diagrams(XML.replace('</root>', outer + first + group('second', 'outer', 180, 20, 120, 120) + '</root>'))[0]
        report = []
        validator.check_graph(bad, report, 1)
        self.assertTrue({'group_alignment', 'group_padding', 'group_spacing'} <= {r['code'] for r in report if r['status'] == 'FAIL'})

    def test_rendered_group_icon_collision(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_vpc2;dashed=1;"><mxGeometry x="0" y="0" width="400" height="200"/></mxCell><mxCell id="edge" edge="1" parent="1" source="service" target="service"><mxGeometry relative="1"/></mxCell></root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id':'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 400 0')
        edge = ET.SubElement(svg, 'g', {'data-cell-id':'edge'})
        ET.SubElement(edge, 'path', {'d':'M 0 10 L 100 10', 'pointer-events':'stroke'})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'rendered.svg'
            ET.ElementTree(svg).write(path, encoding='utf-8')
            report = []
            validator.check_rendered_svg(path, [graph], report)
            self.assertTrue(any(r['code'] == 'rendered_icon_overlap' and 'group:group-icon' in r['detail'] for r in report))

    def test_rendered_group_border_overlap_and_crossing(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_vpc2;dashed=1;"><mxGeometry x="0" y="0" width="400" height="200"/></mxCell><mxCell id="edge" edge="1" parent="1" source="service" target="service"><mxGeometry relative="1"/></mxCell></root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id':'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 400 0')
        edge = ET.SubElement(svg, 'g', {'data-cell-id':'edge'})
        path = ET.SubElement(edge, 'path', {'d':'M 50 0 L 100 0', 'pointer-events':'stroke'})
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'rendered.svg'
            ET.ElementTree(svg).write(file, encoding='utf-8')
            report = []
            validator.check_rendered_svg(file, [graph], report)
            self.assertTrue(any(r['code'] == 'rendered_group_border_overlap' for r in report))
            path.set('d','M 60 -10 L 60 10')
            ET.ElementTree(svg).write(file, encoding='utf-8')
            report = []
            validator.check_rendered_svg(file, [graph], report)
            self.assertFalse(any(r['code'] == 'rendered_group_border_overlap' for r in report))

    def test_bottom_connection_and_label_collision(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;dashed=1;"><mxGeometry x="0" y="0" width="400" height="200"/></mxCell><mxCell id="edge" edge="1" parent="1" source="service" target="service" style="exitX=0.5;exitY=1;entryX=0;entryY=0.5;strokeColor=#000000;edgeStyle=orthogonalEdgeStyle;rounded=1;jumpStyle=arc;endArrow=block;"><mxGeometry relative="1"/></mxCell></root>')
        graph = validator.diagrams(xml)[0]
        report=[]
        validator.check_graph(graph,report,1)
        self.assertFalse(any(r['code'] in ('port_position','port_distribution') and r['status'] == 'FAIL' for r in report))
        pixels = b''.join(b'\0' + b''.join(bytes((0,0,0,255 if (x,y)==(5,5) else 0)) for x in range(10)) for y in range(10))
        raster = validator.PNG + chunk(b'IHDR',struct.pack('>IIBBBBB',10,10,8,6,0,0,0)) + chunk(b'IDAT',zlib.compress(pixels)) + chunk(b'IEND',b'')
        svg=ET.Element('svg',content=xml)
        group=ET.SubElement(svg,'g',{'data-cell-id':'group'})
        ET.SubElement(group,'path',d='M 0 0 L 400 0')
        service=ET.SubElement(svg,'g',{'data-cell-id':'service'})
        ET.SubElement(service,'image',{'x':'40','y':'120','width':'40','height':'40','{http://www.w3.org/1999/xlink}href':'data:image/png;base64,'+base64.b64encode(raster).decode()})
        edge=ET.SubElement(svg,'g',{'data-cell-id':'edge'})
        path=ET.SubElement(edge,'path',{'d':'M 62 120 L 62 160','pointer-events':'stroke'})
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/'rendered.svg'
            ET.ElementTree(svg).write(file,encoding='utf-8')
            report=[]; validator.check_rendered_svg(file,[graph],report)
            self.assertTrue(any(r['code']=='rendered_label_overlap' for r in report))
            path.set('d','M 50 120 L 50 130 L 62 130 L 62 120')
            ET.ElementTree(svg).write(file,encoding='utf-8')
            report=[]; validator.check_rendered_svg(file,[graph],report)
            self.assertFalse(any(r['code']=='rendered_label_overlap' for r in report))
            ET.SubElement(edge,'path',{'d':'M 58 139 L 66 139 L 62 146 Z','pointer-events':'all','fill':'#000000'})
            ET.ElementTree(svg).write(file,encoding='utf-8')
            report=[]; validator.check_rendered_svg(file,[graph],report)
            self.assertTrue(any(r['code']=='rendered_label_overlap' for r in report))

    def test_arrowhead_below_label_standoff(self):
        xml = XML.replace('</root>', '<mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;dashed=1;"><mxGeometry x="0" y="0" width="400" height="200"/></mxCell><mxCell id="anchor" vertex="1" parent="service" awsLabelAnchorFor="service" style="opacity=0;"><mxGeometry x="0.5" y="1" width="2" height="2" relative="1"/></mxCell><mxCell id="edge" edge="1" parent="1" source="service" target="anchor"><mxGeometry relative="1"/></mxCell></root>')
        graph=validator.diagrams(xml)[0]; svg=ET.Element('svg',content=xml)
        group=ET.SubElement(svg,'g',{'data-cell-id':'group'}); ET.SubElement(group,'path',d='M 0 0 L 400 0')
        pixels=b''.join(b'\0'+b''.join(bytes((0,0,0,255 if (x,y)==(5,5) else 0)) for x in range(10)) for y in range(10))
        raster=validator.PNG+chunk(b'IHDR',struct.pack('>IIBBBBB',10,10,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b'')
        service=ET.SubElement(svg,'g',{'data-cell-id':'service'})
        ET.SubElement(service,'image',{'x':'40','y':'120','width':'40','height':'40','{http://www.w3.org/1999/xlink}href':'data:image/png;base64,'+base64.b64encode(raster).decode()})
        edge=ET.SubElement(svg,'g',{'data-cell-id':'edge'})
        ET.SubElement(edge,'path',{'d':'M 62 170 L 62 152','pointer-events':'stroke'})
        head=ET.SubElement(edge,'path',{'d':'M 62 147 L 58 151 L 66 151 Z','pointer-events':'all','fill':'#000000'})
        # The glyph ends at y=144. A head below it can still point the wrong way.
        cases = (
            ('M 62 147 L 58 151 L 66 151 Z', 'PASS', False),
            ('M 62 155 L 58 151 L 66 151 Z', 'PASS', True),
            ('M 62 144.2 L 58 150 L 66 150 Z', 'FAIL', False),
        )
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'rendered.svg'
            for outline, position, wrong_direction in cases:
                with self.subTest(outline=outline):
                    head.set('d', outline)
                    ET.ElementTree(svg).write(file, encoding='utf-8')
                    report = []
                    validator.check_rendered_svg(file, [graph], report)
                    self.assertIn(position, {r['status'] for r in report if r['code'] == 'rendered_standoff'})
                    failures = {r['code'] for r in report if r['status'] == 'FAIL'}
                    self.assertEqual('rendered_arrow_direction' in failures, wrong_direction)

    def test_rendered_icon_edges_and_arrow_direction(self):
        xml = XML.replace('</root>',
            '<mxCell id="group" parent="1" vertex="1" style="shape=mxgraph.aws4.group;">'
            '<mxGeometry width="400" height="200"/></mxCell>'
            '<mxCell id="edge" parent="1" edge="1" source="service" target="service" '
            'style="startArrow=block;endArrow=block;">'
            '<mxGeometry relative="1"/></mxCell></root>')
        graph = validator.diagrams(xml)[0]
        svg = ET.Element('svg', content=xml)
        group = ET.SubElement(svg, 'g', {'data-cell-id': 'group'})
        ET.SubElement(group, 'path', d='M 0 0 L 400 0')
        connector = ET.SubElement(svg, 'g', {'data-cell-id': 'edge'})
        line = ET.SubElement(connector, 'path', {'pointer-events': 'stroke',
                             'd': 'M 33 100 L 20 100 L 20 60 L 60 60 L 60 73'})
        start = ET.SubElement(connector, 'path', {'pointer-events': 'all', 'fill': 'none', 'stroke': '#000',
                              'd': 'M 40 100 L 33 96 L 33 104 Z'})
        ET.SubElement(connector, 'path', {'pointer-events': 'all', 'fill': '#000',
                      'd': 'M 60 80 L 56 73 L 64 73 Z'})
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'rendered.svg'
            def failures():
                ET.ElementTree(svg).write(file, encoding='utf-8')
                report = []
                validator.check_rendered_svg(file, [graph], report)
                return {r['code'] for r in report if r['status'] == 'FAIL'}
            self.assertEqual(failures(), set())
            start.set('d', 'M 32 100 L 39 96 L 39 104 Z')
            self.assertEqual(failures(), {'rendered_arrow_direction'})
            connector.remove(start)
            line.set('d', 'M 40 110 L 40 80 L 60 80 L 60 73')
            self.assertEqual(failures(), {'rendered_icon_edge_overlap'})
            line.set('d', 'M 20 100 L 90 100 L 90 60 L 60 60 L 60 73')
            self.assertEqual(failures(), {'rendered_icon_overlap'})

    def test_terminal_waypoints_warn_when_crossing_or_running_along_icon(self):
        origin = '<mxCell id="origin" parent="1" vertex="1"><mxGeometry x="200" y="200" width="40" height="40"/></mxCell>'
        for mode, point, expected in (('target', (60, 160), True), ('target', (60, 40), False),
                                      ('source', (80, 160), True), ('source', (120, 100), False)):
            with self.subTest(mode=mode, point=point):
                terminals = 'source="origin" target="service"' if mode == 'target' else 'source="service" target="origin"'
                port = 'entryX=0.5;entryY=0;' if mode == 'target' else 'exitX=1;exitY=0.5;'
                edge = (f'<mxCell id="edge" parent="1" edge="1" {terminals} style="{port}">'
                        f'<mxGeometry relative="1"><Array as="points"><mxPoint x="{point[0]}" y="{point[1]}"/>'
                        '</Array></mxGeometry></mxCell>')
                report = []
                validator.check_graph(validator.diagrams(XML.replace('</root>', origin + edge + '</root>'))[0], report, 1)
                self.assertEqual(any(r['code'] == 'terminal_icon_overlap' for r in report), expected)

    def test_xml_requires_standoff_for_labeled_bottom_arrow(self):
        xml = XML.replace('</root>',
            '<mxCell id="edge" parent="1" edge="1" source="service" target="service" '
            'style="exitX=0;exitY=0.5;entryX=0.5;entryY=1;endArrow=block;">'
            '<mxGeometry relative="1"/></mxCell></root>')
        for marker, expected in (('block', True), ('none', False)):
            with self.subTest(marker=marker):
                graph = validator.diagrams(xml.replace('endArrow=block', 'endArrow=' + marker))[0]
                report = []
                validator.check_graph(graph, report, 1)
                self.assertEqual(any(r['code'] == 'label_standoff' and r['status'] == 'FAIL'
                                     for r in report), expected)

    def test_standoff_works_for_different_services_and_counts_bottom_ports(self):
        for shape,label in (('s3','S3'),('ec2','インスタンス'),('cloudfront','CloudFront')):
            xml = XML.replace('shape=mxgraph.aws4.rds', 'shape=mxgraph.aws4.'+shape).replace('value="RDS"','value="'+label+'"')
            xml = xml.replace('</root>', '<mxCell id="origin" vertex="1" parent="1"><mxGeometry x="240" y="240" width="40" height="40"/></mxCell><mxCell id="edge" edge="1" parent="1" source="origin" style="strokeColor=#000000;edgeStyle=orthogonalEdgeStyle;rounded=1;jumpStyle=arc;endArrow=block;"><mxGeometry relative="1"/></mxCell></root>')
            graph=validator.diagrams(xml)[0]
            before=next(c for c in graph.iter('mxCell') if c.get('id')=='service')
            style=before.get('style'); geom=ET.tostring(before.find('mxGeometry'))
            anchor=standoff.attach(graph,'edge','service',19,.5,[(80,200)])
            after=next(c for c in graph.iter('mxCell') if c.get('id')=='service')
            self.assertEqual((after.get('style'),ET.tostring(after.find('mxGeometry'))),(style,geom))
            self.assertEqual(next(c for c in graph.iter('mxCell') if c.get('id')=='edge').get('target'),anchor)
            report=[]; validator.check_graph(graph,report,1)
            self.assertFalse(any(r['status']=='FAIL' and r['code'] in ('label_standoff','port_distribution','edge_endpoint') for r in report))


if __name__ == '__main__':
    unittest.main()
