import test from 'node:test';
import assert from 'node:assert/strict';
import { diagrams } from '../scripts/diagram-io.mjs';
import { checkGraph } from '../scripts/diagram-graph.mjs';

const ports = JSON.stringify(Array.from({ length: 5 }, (_, x) =>
  Array.from({ length: 5 }, (_, y) => x === 0 || x === 4 || y === 0 || y === 4 ? [x / 4, y / 4, 0] : null)).flat().filter(Boolean));
const icon = (id, x, y) => `<mxCell id="${id}" parent="group" vertex="1" value="S3" style="shape=mxgraph.aws4.s3;fontSize=12;verticalLabelPosition=bottom;outlineConnect=0;points=${ports};"><mxGeometry x="${x}" y="${y}" width="40" height="40"/></mxCell>`;

test('service gaps use whole gdot units without a maximum', () => {
  for (const axis of ['horizontal', 'vertical']) {
    for (const [gap, fails] of [[40, false], [400, false], [20, true], [0, true], [-20, true]]) {
      const [x, y] = axis === 'horizontal' ? [80 + gap, 80] : [40, 120 + gap];
      const xml = `<mxGraphModel grid="1" gridSize="10" background="#FFFFFF"><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="group" parent="1" vertex="1" style="shape=mxgraph.aws4.group;dashed=1;grStroke=1;"><mxGeometry x="40" y="40" width="800" height="600"/></mxCell>${icon('first', 40, 80)}${icon('second', x, y)}</root></mxGraphModel>`;
      const report = [];
      checkGraph(diagrams(xml)[0], report, 1, null, 8);
      assert.equal(report.some(item => item.code === 'service_spacing' && item.status === 'FAIL'), fails, `${axis} gap ${gap}`);
      assert.equal(report.some(item => ['group_whitespace', 'service_whitespace'].includes(item.code)), false);
    }
  }
});


test('implicit upward arrow to a labeled service requires a standoff', () => {
  const target = icon('target', 40, 80);
  const source = icon('source', 40, 240);
  const anchor = '<mxCell id="anchor" parent="target" vertex="1" awsLabelAnchorFor="target" style="shape=rectangle;fillColor=none;strokeColor=none;opacity=0;"><mxGeometry x="0.5" y="1" width="2" height="2" relative="1"><mxPoint x="-1" y="24" as="offset"/></mxGeometry></mxCell>';
  for (const [dest, entry, arrow, points, expected] of [
    ['target', '', '', '', true],
    ['target', 'entryX=0;entryY=0.5;', '', '', false],
    ['target', '', 'endArrow=none;', '', false],
    ['target', '', '', '<Array as="points"><mxPoint x="160" y="180"/></Array>', false],
    ['anchor', 'entryX=0.5;entryY=1;', '', '', false],
  ]) {
    const edge = `<mxCell id="edge" parent="group" edge="1" source="source" target="${dest}" style="edgeStyle=orthogonalEdgeStyle;rounded=1;strokeColor=#000000;${entry}${arrow}"><mxGeometry relative="1">${points}</mxGeometry></mxCell>`;
    const xml = `<mxGraphModel grid="1" gridSize="10"><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="group" parent="1" vertex="1" style="shape=mxgraph.aws4.group;dashed=1;"><mxGeometry width="400" height="400"/></mxCell>${target}${source}${anchor}${edge}</root></mxGraphModel>`;
    const report = [];
    checkGraph(diagrams(xml)[0], report, 1, null, 8);
    assert.equal(report.some(item => item.code === 'label_standoff' && item.status === 'FAIL'), expected, dest + entry + arrow + points);
  }
});


test('terminal waypoints warn of icon crossings and edge overlap', () => {
  for (const [mode, x, y, expected] of [['target',60,160,true], ['target',60,40,false], ['source',80,160,true], ['source',120,100,false]]) {
    const terminals = mode === 'target' ? 'source="origin" target="service"' : 'source="service" target="origin"';
    const port = mode === 'target' ? 'entryX=0.5;entryY=0;' : 'exitX=1;exitY=0.5;';
    const graph = `<mxGraphModel grid="1" gridSize="10"><root><mxCell id="0"/><mxCell id="1" parent="0"/>${icon('service',40,80).replace('parent="group"','parent="1"')}<mxCell id="origin" parent="1" vertex="1"><mxGeometry x="200" y="200" width="40" height="40"/></mxCell><mxCell id="edge" parent="1" edge="1" ${terminals} style="${port}"><mxGeometry relative="1"><Array as="points"><mxPoint x="${x}" y="${y}"/></Array></mxGeometry></mxCell></root></mxGraphModel>`;
    const report = [];
    checkGraph(diagrams(graph)[0], report, 1, null, 8);
    assert.equal(report.some(item => item.code === 'terminal_icon_overlap'), expected, `${mode} ${x},${y}`);
  }
});


test('AWS groups can use a solid boundary or a filled area', () => {
  for (const [groupStyle, fails] of [['strokeColor=#8C4FFF;dashed=0;fillColor=none;',false], ['grStroke=0;fillColor=#E6F6F7;',false], ['grStroke=0;fillColor=none;',true], ['strokeColor=none;fillColor=none;',true]]) {
    const xml = `<mxGraphModel grid="1" gridSize="10"><root><mxCell id="0"/><mxCell id="1" parent="0"/><mxCell id="group" vertex="1" parent="1" style="shape=mxgraph.aws4.group;${groupStyle}"><mxGeometry width="400" height="400"/></mxCell></root></mxGraphModel>`;
    const report = [];
    checkGraph(diagrams(xml)[0], report, 1, null, 8);
    assert.equal(report.some(item => item.code === 'group_border' && item.status === 'FAIL'), fails, groupStyle);
  }
});
