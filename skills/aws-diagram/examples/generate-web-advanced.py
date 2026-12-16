"""Create a two-AZ web architecture with NetworkX shortest-path routing."""
from pathlib import Path
import xml.etree.ElementTree as ET
import networkx as nx

model = ET.Element('mxGraphModel', grid='1', gridSize='10', page='1', pageWidth='1280', pageHeight='840')
root = ET.SubElement(model, 'root')
ET.SubElement(root, 'mxCell', id='0')
ET.SubElement(root, 'mxCell', id='1', parent='0')

def vertex(id, text, style, x, y, width, height):
    cell = ET.SubElement(root, 'mxCell', id=id, value=text, style=style, vertex='1', parent='1')
    ET.SubElement(cell, 'mxGeometry', x=str(x), y=str(y), width=str(width), height=str(height), **{'as': 'geometry'})

group = ('shape=mxgraph.aws4.group;html=1;whiteSpace=wrap;verticalAlign=top;align=left;'
         'spacingLeft=30;fontSize=11;gradientColor=none;')
def box(id, label, icon, color, fill, x, y, w, h, extra=''):
    vertex(id, label, group + f'grIcon=mxgraph.aws4.{icon};strokeColor={color};'
           f'fontColor={color};fillColor={fill};{extra}', x, y, w, h)

box('region', 'Region (ap-northeast-1)', 'group_region', '#00A4A6', 'none', 200, 40, 1040, 760, 'dashed=1;')
box('vpc', 'VPC', 'group_vpc2', '#8C4FFF', 'none', 240, 80, 960, 680)
for zone, y in [('a', 120), ('c', 440)]:
    box('az'+zone, f'Availability Zone (ap-northeast-1{zone})', 'group_availability_zone', '#545B64', 'none', 440, y, 720, 280, 'dashed=1;')
    box('public'+zone, 'Public Subnet', 'group_security_group', '#248814', '#E9F3E6', 480, y+40, 240, 200, 'grStroke=0;')
    box('private'+zone, 'Private Subnet', 'group_security_group', '#147EBA', '#E6F2F8', 760, y+40, 360, 200, 'grStroke=0;')
    for name, x in [('albsg', 520), ('websg', 800), ('dbsg', 960)]:
        box(name+zone, 'Security Group', 'group_security_group', '#DD3522', 'none', x, y+80, 120, 120, 'dashed=1;')

nodes = {
    'internet': ('Internet', 'internet_alt2', '#232F3D', 40, 400, False),
    'igw': ('Internet Gateway', 'internet_gateway', '#8C4FFF', 320, 400, False),
    'alba': ('NLB', 'network_load_balancer', '#8C4FFF', 560, 240, False),
    'albc': ('NLB', 'network_load_balancer', '#8C4FFF', 560, 560, False),
    'ec2a': ('インスタンス', 'ec2', '#ED7100', 840, 240, True),
    'ec2c': ('インスタンス', 'ec2', '#ED7100', 840, 560, True),
    'rds': ('RDS', 'rds', '#C925D1', 1000, 240, True),
    'standby': ('RDS', 'rds', '#C925D1', 1000, 560, True),
}
for id, (label, shape, color, x, y, resource) in nodes.items():
    shape_style = (f'shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{shape};strokeColor=#ffffff;'
                   if resource else f'shape=mxgraph.aws4.{shape};strokeColor=none;')
    vertex(id, label, shape_style + f'fillColor={color};outlineConnect=0;perimeter=rectanglePerimeter;'
           'points=[[0,0,0],[0.25,0,0],[0.5,0,0],[0.75,0,0],[1,0,0],[1,0.25,0],[1,0.5,0],[1,0.75,0],[1,1,0],[0.75,1,0],[0.5,1,0],[0.25,1,0],[0,1,0],[0,0.75,0],[0,0.5,0],[0,0.25,0]];verticalLabelPosition=bottom;verticalAlign=top;'
           'align=center;whiteSpace=wrap;html=1;fontSize=12;labelWidth=110;fontColor=#232F3E;', x, y, 40, 40)

# The unit-cost grid excludes labels, unrelated AZs, and previous paths.
# Ports are separated at the gateway; direct connections have zero bends.
occupied = set()
edges = [('internet','igw',(1,.5),(0,.5),None), ('igw','alba',(.5,0),(0,.5),'c'),
         ('igw','albc',(1,.5),(0,.5),'a'), ('alba','ec2a',(1,.5),(0,.5),'c'),
         ('albc','ec2c',(1,.5),(0,.5),'a'), ('ec2a','rds',(1,.5),(0,.5),'c'),
         ('ec2c','rds',(1,.5),(1,.5),None)]
for index, (src, dst, exit_port, entry_port, blocked_az) in enumerate(edges):
    graph = nx.grid_2d_graph(63, 41)
    graph.remove_nodes_from(occupied)
    if blocked_az:
        y = 120 if blocked_az == 'a' else 440
        graph.remove_nodes_from((a,b) for a in range(22,59) for b in range(y//20,(y+280)//20+1))
    for _, _, _, x, y, _ in nodes.values():
        graph.remove_nodes_from((a, b) for a in range((x-40)//20, (x+80)//20+1)
                                for b in range((y+40)//20, (y+80)//20+1))
        graph.remove_nodes_from((a, b) for a in range(x//20+1, (x+40)//20)
                                for b in range(y//20+1, (y+40)//20))
    sx, sy = nodes[src][3:5]
    tx, ty = nodes[dst][3:5]
    path = nx.shortest_path(graph, (int((sx+40*exit_port[0])//20), int((sy+40*exit_port[1])//20)),
                            (int((tx+40*entry_port[0])//20), int((ty+40*entry_port[1])//20)))
    occupied.update(path)
    edge = ET.SubElement(root, 'mxCell', id=f'edge{index}', edge='1', parent='1', source=src, target=dst,
                         style=f'edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=10;jumpStyle=arc;jumpSize=8;endArrow=block;endFill=1;strokeColor=#000000;exitX={exit_port[0]};exitY={exit_port[1]};exitPerimeter=0;entryX={entry_port[0]};entryY={entry_port[1]};entryPerimeter=0;')
    ET.SubElement(edge, 'mxGeometry', relative='1', **{'as': 'geometry'})

ET.ElementTree(model).write(Path(__file__).with_name('web-server-advanced.drawio'), encoding='utf-8', xml_declaration=True)
