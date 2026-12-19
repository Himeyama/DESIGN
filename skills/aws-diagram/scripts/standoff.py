#!/usr/bin/env python3
"""Attach a diagram edge to an invisible child anchor below a service label."""
import argparse
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from validate import is_service, style_map


def attach(graph, edge_id, service_id, offset_y, fraction=.5, waypoints=None):
    root = graph.find('root')
    if root is None: raise ValueError('Diagram has no root')
    cells = {c.get('id'): c for c in root.findall('mxCell')}
    service, edge = cells.get(service_id), cells.get(edge_id)
    if service is None or service.get('vertex') != '1' or not is_service(style_map(service.get('style', ''))):
        raise ValueError('Target must be a recognized service icon')
    if edge is None or edge.get('edge') != '1' or not edge.get('source') or edge.get('source') not in cells:
        raise ValueError('Edge must have an existing source cell')
    if fraction not in (.25,.5,.75): raise ValueError('Fraction must be 0.25, 0.5 or 0.75')
    if not -2 <= offset_y <= 10000: raise ValueError('Invalid standoff offset')
    target = cells.get(edge.get('target'))
    if target is not None and target.get('awsLabelAnchorFor') == service_id and target.get('parent') == service_id:
        anchor = target
    else:
        used = {c.get('target') for c in cells.values() if c.get('edge') == '1' and c is not edge}
        unused = [c for c in cells.values() if c.get('awsLabelAnchorFor') == service_id and c.get('parent') == service_id and c.get('id') not in used]
        if len(unused) == 1:
            anchor = unused[0]
        else:
            anchor_id = 'label-standoff-' + edge_id
            if anchor_id in cells: raise ValueError('Anchor ID already exists')
            anchor = ET.SubElement(root,'mxCell',id=anchor_id,parent=service_id,vertex='1',connectable='1',
                                   awsLabelAnchorFor=service_id,style='shape=rectangle;fillColor=none;strokeColor=none;opacity=0;')
    geom=anchor.find('mxGeometry')
    if geom is None: geom=ET.SubElement(anchor,'mxGeometry')
    geom.clear(); geom.attrib.update(x=str(fraction), y='1', width='2', height='2', relative='1', **{'as':'geometry'})
    ET.SubElement(geom,'mxPoint',x='-1',y=str(offset_y),**{'as':'offset'})
    edge.set('target',anchor.get('id'))
    parts=[p for p in edge.get('style','').split(';') if p and not p.startswith(('entryX=','entryY=','entryPerimeter=','entryDx=','entryDy='))]
    edge.set('style',';'.join(parts+['entryX=0.5','entryY=1','entryPerimeter=0'])+';')
    if waypoints is not None:
        g=edge.find('mxGeometry')
        if g is None: g=ET.SubElement(edge,'mxGeometry')
        g.clear(); g.attrib.update(relative='1',**{'as':'geometry'})
        points=ET.SubElement(g,'Array',**{'as':'points'})
        for x,y in waypoints: ET.SubElement(points,'mxPoint',x=str(x),y=str(y))
    return anchor.get('id')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input'); parser.add_argument('output')
    parser.add_argument('--edge',required=True); parser.add_argument('--service',required=True)
    parser.add_argument('--offset-y',type=float,required=True,help='Anchor top offset below icon in diagram units')
    parser.add_argument('--fraction',type=float,choices=(.25,.5,.75),default=.5)
    parser.add_argument('--waypoint',action='append',help='X,Y relative to the edge parent; repeat in order')
    args=parser.parse_args()
    try:
        if Path(args.input).resolve() == Path(args.output).resolve(): raise ValueError('Output must differ from input')
        tree=ET.parse(args.input); root=tree.getroot()
        graphs=[root] if root.tag=='mxGraphModel' else list(root.findall('./diagram/mxGraphModel'))
        if len(graphs)!=1: raise ValueError('Input must contain one uncompressed mxGraphModel')
        points=None
        if args.waypoint:
            points=[]
            for point in args.waypoint:
                x,y=point.split(','); points.append((float(x),float(y)))
        anchor=attach(graphs[0],args.edge,args.service,args.offset_y,args.fraction,points)
        tree.write(args.output,encoding='utf-8',xml_declaration=True)
        print(f'Created {args.output}; anchor {anchor}. Render and check label and routes before use.')
    except (OSError,ValueError,ET.ParseError) as error:
        print('ERROR:',error,file=sys.stderr); return 2
    return 0


if __name__=='__main__': sys.exit(main())
