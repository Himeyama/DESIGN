import { attr, descendants, parseXml, readText, diagrams, canonical, base64, labelAlphaBounds } from './diagram-io.mjs';
import {
  id, vertex, edge, geometry, indexCells, style, isGroup, isService, scalingGroup, scalingMembers,
  reportTo, number, position, bounds, gaps, distance, terminalStraight, collinearOverlap, format,
} from './diagram-graph.mjs';

const pngPrefix = 'data:image/png;base64,';
function labelRect(element, ident, add) {
  const labels = [...descendants(element, true)].filter(node =>
    node.local === 'image' && node.xlink?.startsWith(pngPrefix));
  if (labels.length !== 1) {
    add('UNKNOWN', 'rendered_label', 'Could not identify exactly one rendered label raster', ident);
    return null;
  }
  try {
    const image = labels[0];
    const { bounds: glyph, width, height } = labelAlphaBounds(base64(image.xlink.slice(pngPrefix.length)));
    if (!glyph) {
      add('UNKNOWN', 'rendered_label', 'Label raster is empty', ident);
      return null;
    }
    const [x, y, w, h] = ['x', 'y', 'width', 'height'].map(key => number(attr(image, key)));
    return [x + glyph[0] * w / width, y + glyph[1] * h / height,
      x + glyph[2] * w / width, y + glyph[3] * h / height];
  } catch (error) {
    add('UNKNOWN', 'rendered_label', 'Could not inspect label raster: ' + error.message, ident);
    return null;
  }
}
const overlapsArea = (a, b) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > .5
  && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > .5;

function crosses(a, b, rect) {
  // Liang–Barsky intersection, with an inset so touching an icon port is allowed.
  const [left, top, right, bottom] = rect;
  const dx = b[0] - a[0], dy = b[1] - a[1];
  let low = 0, high = 1;
  for (const [p, q] of [[-dx, a[0] - left - .5], [dx, right - .5 - a[0]],
    [-dy, a[1] - top - .5], [dy, bottom - .5 - a[1]]]) {
    if (Math.abs(p) < 1e-9) {
      if (q < 0) return false;
    } else {
      if (p < 0) low = Math.max(low, q / p);
      else high = Math.min(high, q / p);
      if (low > high) return false;
    }
  }
  return true;
}

function elementsAndOffset(svg, index) {
  const elements = new Map([svg, ...descendants(svg)]
    .filter(node => attr(node, 'data-cell-id')).map(node => [attr(node, 'data-cell-id'), node]));
  // The standard group perimeter starts at the declared top-left. Its export
  // translation applies to each edge and vertex on the page.
  for (const [ident, cell] of index) {
    if (!isGroup(style(cell))) continue;
    const outline = [...descendants(elements.get(ident), true)].find(node => node.local === 'path' && attr(node, 'd'));
    const origin = /^M\s*([-\d.]+)[ ,]+([-\d.]+)/.exec(attr(outline, 'd', ''));
    if (origin) {
      const [x, y] = position(cell, index);
      return { elements, offset: [number(origin[1]) - x, number(origin[2]) - y] };
    }
  }
  return { elements, offset: null };
}

function checkVertices(index, elements, offset, grid, add) {
  const icons = new Map(), labels = new Map(), groups = new Map(), boxes = new Map(), borders = [];
  for (const [ident, cell] of index) {
    if (!vertex(cell) || !geometry(cell)) continue;
    const s = style(cell), service = isService(s), group = isGroup(s) || scalingGroup(cell);
    if (!service && !group) continue;
    const rect = bounds(cell, index, offset);
    const [x, y, right, bottom] = rect;
    boxes.set(ident, rect);
    if (service) icons.set(ident, rect);
    const label = attr(cell, 'value') ? labelRect(elements.get(ident), ident, add) : null;
    if (label) labels.set(ident, label);
    if (!group) continue;
    const headers = label ? [label] : [];
    groups.set(ident, { rect, headers });
    if (s.shape === 'mxgraph.aws4.group' && s.grIcon != null) {
      const icon = [x, y, x + 25, y + 25];
      icons.set(ident + ':group-icon', icon);
      headers.push(icon);
    } else if (s.grIcon != null) add('UNKNOWN', 'rendered_group_icon', 'Group icon position is not supported', ident);
    borders.push([ident, [x, y], [right, y]], [ident, [x, bottom], [right, bottom]],
      [ident, [x, y], [x, bottom]], [ident, [right, y], [right, bottom]]);
  }
  for (const [ident, rect] of boxes) {
    const label = labels.get(ident), parent = attr(index.get(ident), 'parent');
    if (groups.get(parent)?.headers.some(header =>
      overlapsArea(rect, header) || (label && overlapsArea(label, header)))) {
      add('FAIL', 'rendered_group_header_overlap', 'Child overlaps the header of ' + parent, ident);
    }
    if (!label) continue;
    const groupId = groups.has(ident) ? ident : parent;
    const frame = groups.get(groupId);
    const clearance = groupId === ident ? 0 : Math.max(grid, 0);
    if (frame && Math.min(...gaps(label, frame.rect)) < clearance - .5) {
      add('FAIL', 'rendered_label_padding',
        'Label does not fit within group ' + groupId + ' with ' + clearance + ' units of clearance', ident);
    }
    for (const [other, a, b] of borders) {
      if (other !== ident && crosses(a, b, label)) {
        add('FAIL', 'rendered_border_label_overlap', 'Group boundary ' + other + ' crosses the label', ident);
      }
    }
  }
  for (const [groupId, frame] of groups) {
    const group = index.get(groupId);
    if (!scalingGroup(group)) continue;
    const members = scalingMembers(group, index);
    for (const [ident, rect] of boxes) {
      if (!groups.has(ident) && !members.includes(ident) && overlapsArea(rect, frame.rect)) {
        add('FAIL', 'rendered_asg_nonmember',
          'Auto Scaling group ' + groupId + ' encloses or overlaps an unlisted service', ident);
      }
    }
    for (const member of members) {
      const rect = boxes.get(member), label = labels.get(member);
      if (rect && frame.headers.length && rect[1] - Math.max(...frame.headers.map(r => r[3])) < grid - .5) {
        add('FAIL', 'rendered_asg_header_padding',
          'Member must start at least 1 dot below Auto Scaling group ' + groupId + ' header', member);
      }
      if (label && Math.min(...gaps(label, frame.rect)) < grid - .5) {
        add('FAIL', 'rendered_asg_label_padding',
          'Member label must stay at least 1 dot inside Auto Scaling group ' + groupId, member);
      }
    }
  }
  return { icons, labels, borders };
}

function pathTokens(path) {
  return attr(path, 'd').match(/[A-Za-z]|[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?/g) ?? [];
}
function coordinates(tokens, i) {
  if (i + 1 >= tokens.length || !Number.isFinite(Number(tokens[i])) || !Number.isFinite(Number(tokens[i + 1]))) {
    throw new Error('Invalid path point');
  }
  return [Number(tokens[i]), Number(tokens[i + 1])];
}
function readPath(path, ident, segments, add) {
  const tokens = pathTokens(path), pieces = [];
  const initialLength = segments.length;
  let current;
  try {
    for (let i = 0; i < tokens.length;) {
      const command = tokens[i++], start = current;
      if (command === 'M' || command === 'L') {
        current = coordinates(tokens, i);
        i += 2;
        if (start && command === 'L') segments.push([ident, start, current]);
      } else if (start && (command === 'Q' || command === 'C')) {
        const quadratic = command === 'Q';
        const control = coordinates(tokens, i);
        const second = quadratic ? null : coordinates(tokens, i + 2);
        current = coordinates(tokens, i + (quadratic ? 2 : 4));
        i += quadratic ? 4 : 6;
        const steps = quadratic ? 8 : 12;
        let previous = start;
        for (let step = 1; step <= steps; step++) {
          const t = step / steps, u = 1 - t;
          const point = [0, 1].map(j => quadratic
            ? u ** 2 * start[j] + 2 * u * t * control[j] + t ** 2 * current[j]
            : u ** 3 * start[j] + 3 * u ** 2 * t * control[j] + 3 * u * t ** 2 * second[j] + t ** 3 * current[j]);
          segments.push([ident, previous, point]);
          previous = point;
        }
      } else throw new Error('Unsupported SVG path command');
      if (start) pieces.push([start, current]);
    }
    if (segments.length === initialLength) throw new Error('Empty SVG path');
    return pieces;
  } catch {
    add('UNKNOWN', 'rendered_edge', 'Unsupported or empty SVG path; manual review required', ident);
    return [];
  }
}
function readArrow(path, ident, arrows, add) {
  try {
    const tokens = pathTokens(path), points = [];
    for (let i = 0; i < tokens.length;) {
      const command = tokens[i++];
      if (command === 'Z') break;
      if (!['M', 'L'].includes(command)) throw new Error();
      points.push(coordinates(tokens, i));
      i += 2;
    }
    if (points.length < 3) throw new Error();
    points.forEach((a, i) => arrows.push([ident, a, points[(i + 1) % points.length]]));
  } catch { add('UNKNOWN', 'rendered_arrowhead', 'Could not inspect arrowhead outline', ident); }
}
function checkRoutes(index, elements, grid, add) {
  const segments = [], arrows = [];
  for (const [ident, cell] of index) {
    if (!edge(cell)) continue;
    const paths = [...descendants(elements.get(ident), true)]
      .filter(node => node.local === 'path' && attr(node, 'd'));
    const line = paths.filter(node => attr(node, 'pointer-events') === 'stroke');
    if (line.length !== 1) {
      add('UNKNOWN', 'rendered_edge', 'Could not identify exactly one rendered edge path', ident);
      continue;
    }
    const pieces = readPath(line[0], ident, segments, add);
    if (pieces.length && grid > 0 && attr(cell, 'source') !== attr(cell, 'target')) {
      const length = pieces.reduce((total, [a, b]) => total + distance(a, b), 0);
      const direct = distance(pieces[0][0], pieces.at(-1)[1]), extra = length - direct;
      if (extra > Math.max(4 * grid, .5) || extra > Math.max(.25 * direct, 2 * grid)) {
        add('WARN', 'rendered_edge_detour', 'Path measures ' + format(length) + ' units versus ' +
          format(direct) + ' directly; compare shorter routes', ident);
      }
      for (const [side, trace] of [['source', pieces], ['target', pieces.slice().reverse().map(([a, b]) => [b, a])]]) {
        const run = terminalStraight(trace);
        if (run !== null && run < grid - .05) add('FAIL', 'rendered_terminal_bend',
          side + ' has only ' + format(run) + ' straight units before a turn; at least 1 dot required', ident);
      }
    }
    for (const arrow of paths.filter(p =>
      attr(p, 'pointer-events') === 'all' && !['', 'none'].includes(attr(p, 'fill', '').toLowerCase()))) {
      readArrow(arrow, ident, arrows, add);
    }
  }
  return { segments, arrows };
}

function checkCollisions(segments, arrows, icons, labels, borders, add) {
  const overlaps = new Set(), iconHits = new Set(), labelHits = new Set(), borderHits = new Set();
  const record = (set, a, b) => set.add(JSON.stringify([a, b]));
  for (const [line, a, b] of [...segments, ...arrows]) {
    for (const [icon, rect] of icons) if (crosses(a, b, rect)) record(iconHits, line, icon);
    for (const [label, rect] of labels) if (crosses(a, b, rect)) record(labelHits, line, label + ':label');
  }
  for (let i = 0; i < segments.length; i++) {
    const [line, a, b] = segments[i];
    for (let j = 0; j < i; j++) {
      const [other, c, d] = segments[j];
      if (other !== line && collinearOverlap(a, b, c, d)) record(overlaps, ...[line, other].sort());
    }
    for (const [group, c, d] of borders) {
      if (collinearOverlap(a, b, c, d)) record(borderHits, line, group);
    }
  }
  const findings = [
    [iconHits, 'rendered_icon_overlap', 'Rendered line or arrowhead crosses icon '],
    [labelHits, 'rendered_label_overlap', 'Rendered line or arrowhead crosses label '],
    [overlaps, 'rendered_edge_overlap', 'Rendered line overlaps edge '],
    [borderHits, 'rendered_group_border_overlap', 'Rendered line overlaps group boundary '],
  ];
  for (const [pairs, code, message] of findings) {
    for (const pair of [...pairs].sort()) {
      const [line, other] = JSON.parse(pair);
      add('FAIL', code, message + other, line);
    }
  }
}

export function checkRenderedSvg(path, graphs, report) {
  const add = reportTo(report, 1), svg = parseXml(readText(path)), content = attr(svg, 'content');
  if (graphs.length !== 1 || !content) throw new Error('SVG must contain one embedded diagram (-e export)');
  const embedded = diagrams(content), index = indexCells(graphs[0]);
  const cellMap = entries => JSON.stringify([...entries.keys()].sort().map(key => [key, canonical(entries.get(key))]));
  if (embedded.length !== 1 || cellMap(indexCells(embedded[0])) !== cellMap(index)) {
    throw new Error('SVG embedded diagram does not match input');
  }
  const { elements, offset } = elementsAndOffset(svg, index);
  if (!offset) return add('UNKNOWN', 'rendered_offset', 'Could not determine SVG translation from a group rectangle');
  const grid = number(attr(graphs[0], 'gridSize'));
  const { icons, labels, borders } = checkVertices(index, elements, offset, grid, add);
  const { segments, arrows } = checkRoutes(index, elements, grid, add);
  for (const [ident, cell] of index) {
    if (!edge(cell)) continue;
    const anchor = attr(index.get(attr(cell, 'target')), 'awsLabelAnchorFor');
    if (!anchor) continue;
    const label = labels.get(anchor), head = arrows.filter(([line]) => line === ident);
    if (!label || !head.length) add('UNKNOWN', 'rendered_standoff',
      'Cannot verify arrowhead position below its target label', ident);
    else if (head.some(([, a, b]) => Math.min(a[1], b[1]) < label[3] - .05)) {
      add('FAIL', 'rendered_standoff', 'Arrowhead is not completely below the target label', ident);
    } else add('PASS', 'rendered_standoff', 'Arrowhead is below the target label', ident);
  }
  checkCollisions(segments, arrows, icons, labels, borders, add);
  add('PASS', 'rendered_checked', 'Examined ' + segments.length + ' rendered path segments; unsupported paths remain UNKNOWN');
}
