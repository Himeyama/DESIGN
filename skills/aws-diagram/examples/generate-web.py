"""Generate the editable draw.io source for the example. Requires networkx."""
from pathlib import Path
import xml.etree.ElementTree as ET
import networkx as nx

model = ET.Element('mxGraphModel', grid='1', gridSize='10', page='1', pageWidth='600', pageHeight='360')
root = ET.SubElement(model, 'root')
ET.SubElement(root, 'mxCell', id='0')
ET.SubElement(root, 'mxCell', id='1', parent='0')

def vertex(id, value, style, x, y, w, h):
    cell = ET.SubElement(root, 'mxCell', id=id, value=value, style=style, vertex='1', parent='1')
    ET.SubElement(cell, 'mxGeometry', x=str(x), y=str(y), width=str(w), height=str(h), **{'as': 'geometry'})

group = ('shape=mxgraph.aws4.group;whiteSpace=wrap;html=1;verticalAlign=top;'
         'align=left;spacingLeft=30;fontSize=11;gradientColor=none;')
vertex('region', 'AWS Region', group + 'grIcon=mxgraph.aws4.group_region;strokeColor=#00A4A6;fillColor=none;fontColor=#147EBA;dashed=1;', 40, 40, 480, 280)
vertex('vpc', 'VPC', group + 'grIcon=mxgraph.aws4.group_vpc2;strokeColor=#8C4FFF;fillColor=none;fontColor=#8C4FFF;', 80, 80, 400, 200)
vertex('subnet', 'Public Subnet', group + 'grIcon=mxgraph.aws4.group_security_group;grStroke=0;strokeColor=#248814;fillColor=#E9F3E6;fontColor=#248814;', 120, 120, 320, 120)
icons = [('elb', 'Elastic Load Balancing', 'elastic_load_balancing', '#8C4FFF', 160),
         ('ec2', 'Amazon EC2', 'ec2', '#ED7100', 240),
         ('rds', 'Amazon RDS', 'rds', '#C925D1', 320)]
for id, label, shape, color, x in icons:
    style = (f'shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{shape};fillColor={color};'
             'strokeColor=#ffffff;verticalLabelPosition=bottom;verticalAlign=top;align=center;'
             'whiteSpace=wrap;html=1;fontSize=9;fontColor=#232F3E;')
    vertex(id, label, style, x, 160, 40, 40)

# 10-unit Manhattan grid. Minimize length; interior icon/label cells are blocked.
graph = nx.grid_2d_graph(57, 33)
for _, _, _, _, x in icons:
    graph.remove_nodes_from((a, b) for a in range(x // 10 + 1, x // 10 + 4)
                            for b in range(17, 23))
for n, (source, target) in enumerate(zip(icons, icons[1:])):
    start, end = ((source[4] + 40) // 10, 18), (target[4] // 10, 18)
    path = nx.shortest_path(graph, start, end)
    edge = ET.SubElement(root, 'mxCell', id=f'edge{n}', edge='1', parent='1',
                         source=source[0], target=target[0],
                         style='edgeStyle=none;rounded=0;endArrow=block;endFill=1;strokeColor=#555555;exitX=1;exitY=0.5;entryX=0;entryY=0.5;')
    geometry = ET.SubElement(edge, 'mxGeometry', relative='1', **{'as': 'geometry'})
    turns = [path[i] for i in range(1, len(path)-1)
             if (path[i][0]-path[i-1][0], path[i][1]-path[i-1][1]) !=
                (path[i+1][0]-path[i][0], path[i+1][1]-path[i][1])]
    if turns:
        points = ET.SubElement(geometry, 'Array', **{'as': 'points'})
        for x, y in turns:
            ET.SubElement(points, 'mxPoint', x=str(x*10), y=str(y*10))

ET.ElementTree(model).write(Path(__file__).with_name('web-server.drawio'), encoding='utf-8', xml_declaration=True)
