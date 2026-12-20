import { attr, child, children, cells, readText, base64, digest, svgDataPrefix } from './diagram-io.mjs';

const epsilon = 1e-6;
export const id = cell => attr(cell, 'id');
export const vertex = cell => attr(cell, 'vertex') === '1';
export const edge = cell => attr(cell, 'edge') === '1';
export const geometry = cell => child(cell, 'mxGeometry');
export const indexCells = graph => new Map(cells(graph).map(cell => [id(cell), cell]));
export function style(cell) {
  const entries = attr(cell, 'style', '').split(';').flatMap(part => {
    const separator = part.indexOf('=');
    return separator < 0 ? [] : [[part.slice(0, separator), part.slice(separator + 1)]];
  });
  // Embedded data URIs can contain a semicolon.
  const result = Object.fromEntries(entries);
  const image = /(?:^|;)image=(data:image\/svg\+xml;base64,[A-Za-z0-9+/=]+)(?:;|$)/.exec(attr(cell, 'style', ''));
  if (image) result.image = image[1];
  if (result.image?.startsWith('data:image/svg+xml,')) {
    result.image = svgDataPrefix + result.image.split(',')[1];
  }
  return result;
}
export const isGroup = s => (s.shape ?? '').startsWith('mxgraph.aws4.group');
export function isService(s) {
  const shape = s.shape ?? '';
  return (shape.startsWith('mxgraph.aws4.') && !isGroup(s) && !shape.startsWith('mxgraph.aws4.container'))
    || (s.resIcon ?? '').startsWith('mxgraph.aws4.')
    || (shape === 'image' && (s.image ?? '').startsWith('data:image/svg+xml'));
}
const groupLabel = cell => attr(cell, 'value', '').replace(/<[^>]*>/g, ' ').trim().toLowerCase().replace(/\s+/g, ' ');
export const scalingGroup = cell => groupLabel(cell).includes('auto scaling group')
  || (style(cell).grIcon ?? '').toLowerCase().includes('auto_scaling_group');
export function scalingMembers(group, index) {
  const explicit = attr(group, 'awsGroupMembers');
  if (explicit !== null) return explicit.split(',').map(member => member.trim()).filter(Boolean);
  return [...index.values()].filter(cell =>
    attr(cell, 'parent') === id(group) && vertex(cell) && isService(style(cell))).map(id);
}

export function number(value, fallback = 0) {
  if (value == null) return fallback;
  if (!String(value).trim() || !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(String(value).trim())) {
    throw new Error('Invalid geometry value');
  }
  const result = Number(value);
  if (!Number.isFinite(result)) throw new Error('Non-finite geometry value');
  return result;
}
export const format = value => String(Number(value.toPrecision(6)));
export const onGrid = (value, unit) => Math.abs(value / unit - Math.round(value / unit)) <= epsilon;
export const gaps = ([left, top, right, bottom], outer) =>
  [left - outer[0], top - outer[1], outer[2] - right, outer[3] - bottom];
export const reportTo = (report, page) => (status, code, detail, cell = null) =>
  report.push({ status, code, page, cell, detail });

export function position(cell, index) {
  let x = 0, y = 0;
  const visited = new Set();
  while (cell) {
    if (visited.has(cell)) throw new Error('Cycle in parent chain');
    visited.add(cell);
    const geom = geometry(cell);
    x += number(attr(geom, 'x'));
    y += number(attr(geom, 'y'));
    const parent = attr(cell, 'parent');
    if (parent && !index.has(parent)) throw new Error('Missing parent ' + parent);
    cell = index.get(parent);
  }
  return [x, y];
}
export function bounds(cell, index, offset = [0, 0]) {
  const [x, y] = position(cell, index).map((value, axis) => value + offset[axis]);
  const geom = geometry(cell);
  return [x, y, x + number(attr(geom, 'width')), y + number(attr(geom, 'height'))];
}
function ancestors(member, index) {
  const visited = new Set();
  while (index.has(member) && !visited.has(member)) {
    visited.add(member);
    member = attr(index.get(member), 'parent');
  }
  return visited;
}
const expectedPorts = new Set();
for (let x = 0; x <= 4; x++) {
  for (let y = 0; y <= 4; y++) {
    if (x === 0 || x === 4 || y === 0 || y === 4) expectedPorts.add([x / 4, y / 4, 0].join(','));
  }
}
function checkService(cell, s, rect, unit, hashes, add) {
  const ident = id(cell), [x, y, right, bottom] = rect;
  const width = right - x, height = bottom - y;
  if (unit > 0) {
    if (Math.abs(width - unit) > epsilon || Math.abs(height - unit) > epsilon) {
      add('FAIL', 'icon_size', 'Expected ' + unit + ' × ' + unit + '; got ' + width + ' × ' + height, ident);
    }
    if (!onGrid(x, unit) || !onGrid(y, unit)) {
      add('FAIL', 'icon_alignment', 'Absolute position (' + x + ', ' + y + ') is not on the ' + unit + ' grid', ident);
    }
  }
  if (s.fontSize !== '12') add('FAIL', 'label_font', 'Service label must explicitly use fontSize=12', ident);
  const label = attr(cell, 'value', '').trim();
  if (!label) add('WARN', 'label_missing', 'Service has no label; grouped/separate labels require review', ident);
  else if (/\b(?:AWS|Amazon)\b/i.test(label)) {
    add('FAIL', 'label_prefix', 'Remove AWS/Amazon from the service label', ident);
  }
  if (s.verticalLabelPosition !== 'bottom') add('WARN', 'label_position', 'Label position is not explicitly below icon', ident);
  try {
    const points = JSON.parse(s.points ?? '[]');
    if (!Array.isArray(points) || points.some(point => !Array.isArray(point) || point.some(n => typeof n !== 'number'))) {
      throw new Error('Invalid ports');
    }
    const unique = new Set(points.map(point => point.join(',')));
    if (s.outlineConnect !== '0' || points.length !== 16 || unique.size !== 16 ||
        [...unique].some(point => !expectedPorts.has(point))) {
      add('FAIL', 'ports', 'Expected all 16 perimeter connection points and outlineConnect=0', ident);
    }
  } catch {
    add('FAIL', 'ports', 'Connection point data is invalid', ident);
  }
  if (hashes && s.image?.startsWith(svgDataPrefix)) {
    try {
      if (!hashes.has(digest(base64(s.image.slice(svgDataPrefix.length))))) {
        add('WARN', 'icon_origin', 'Embedded SVG does not match the supplied library byte-for-byte', ident);
      }
    } catch {
      add('FAIL', 'icon_data', 'Embedded SVG base64 is invalid', ident);
    }
  } else add('UNKNOWN', 'icon_origin', 'Verify the complete icon style and official provenance', ident);
}

function checkEdgeStyle(cell, index, add) {
  const s = style(cell), ident = id(cell);
  if (!geometry(cell)) add('FAIL', 'edge_geometry', 'Edge is missing mxGeometry', ident);
  for (const endpoint of ['source', 'target']) {
    if (!index.has(attr(cell, endpoint))) {
      add('FAIL', 'edge_endpoint', endpoint + ' is missing or refers to a missing cell', ident);
    }
  }
  if (!['#000000', '#000', 'black'].includes(s.strokeColor?.toLowerCase())) {
    add('FAIL', 'edge_color', 'Edge must explicitly be black', ident);
  }
  if (s.rounded !== '1' || s.edgeStyle !== 'orthogonalEdgeStyle') {
    add('FAIL', 'edge_style', 'Edge must use a rounded orthogonal connector', ident);
  }
  if (!['arc', 'gap', 'sharp'].includes(s.jumpStyle)) {
    add('WARN', 'edge_jump', 'Crossing jump style is not explicitly configured', ident);
  }
  if (s.endArrow == null || s.endArrow === 'none') add('WARN', 'edge_arrow', 'Target arrow is not explicitly specified', ident);
}

function checkSpacing(index, rectangles, groups, unit, maxWhitespace, add) {
  const byParent = new Map();
  for (const [ident, rect] of rectangles) {
    if (rect[2] <= rect[0] || rect[3] <= rect[1]) continue;
    const parent = attr(index.get(ident), 'parent');
    if (!byParent.has(parent)) byParent.set(parent, []);
    byParent.get(parent).push([ident, rect]);
  }
  const overlay = new Map([...groups].filter(([ident]) => attr(index.get(ident), 'awsGroupMembers') !== null)
    .map(([ident, members]) => [ident, new Set(members.flatMap(member => [...ancestors(member, index)]))]));
  for (const [parent, siblings] of byParent) {
    const frames = siblings.filter(([ident]) => isGroup(style(index.get(ident))));
    for (let i = 0; i < frames.length; i++) {
      const [first, a] = frames[i];
      for (const [second, b] of frames.slice(i + 1)) {
        if (overlay.get(first)?.has(second) || overlay.get(second)?.has(first)) continue;
        const dx = Math.max(a[0] - b[2], b[0] - a[2], 0);
        const dy = Math.max(a[1] - b[3], b[1] - a[3], 0);
        if (dx === 0 && dy === 0) add('FAIL', 'group_spacing', 'Group boundaries overlap or touch ' + second, first);
        else if ((dx === 0 || dy === 0) && (dx + dy < unit - epsilon || !onGrid(dx + dy, unit))) {
          add('FAIL', 'group_spacing', 'Gap to ' + second + ' must be at least 1 gdot in whole units', first);
        }
      }
    }
    const parentBounds = rectangles.get(parent);
    if (parentBounds && isGroup(style(index.get(parent)))) {
      for (const [ident, rect] of siblings) {
        if (isService(style(index.get(ident))) && Math.min(...gaps(rect, parentBounds)) < unit - epsilon) {
          add('FAIL', 'service_padding', 'Service icon must be at least 1 gdot inside group ' + parent, ident);
        }
      }
    }
    const icons = siblings.filter(([ident]) => isService(style(index.get(ident))));
    for (const axis of [0, 1]) {
      const cross = 1 - axis;
      const aligned = (a, b) => Math.min(a[cross + 2], b[cross + 2]) > Math.max(a[cross], b[cross]);
      const ordered = icons.slice().sort(([, a], [, b]) => a[axis] - b[axis]);
      for (let i = 0; i < ordered.length; i++) {
        const [first, a] = ordered[i];
        for (const [second, b] of ordered.slice(i + 1)) {
          const gap = b[axis] - a[axis + 2];
          if (!aligned(a, b) || (gap < 0 && axis === 1)) continue;
          if (!ordered.some(([, c]) => a[axis + 2] < c[axis] && c[axis] < b[axis] && aligned(a, c))) {
            if (gap < unit - epsilon || !onGrid(gap, unit)) {
              add('FAIL', 'service_spacing', ['horizontal', 'vertical'][axis] + ' gap to ' + second +
                ' must be at least 1 gdot in whole units', first);
            }
          }
        }
      }
    }
  }
}

const direction = v => Math.abs(v) < .05 ? 0 : Math.sign(v);
export function collinearOverlap(a, b, c, d, tolerance = .05) {
  return [0, 1].some(axis => {
    const next = 1 - axis;
    const near = (x, y) => tolerance ? Math.abs(x - y) < tolerance : x === y;
    return near(a[axis], b[axis]) && near(c[axis], d[axis]) && near(a[axis], c[axis])
      && Math.max(Math.min(a[next], b[next]), Math.min(c[next], d[next])) + tolerance
        < Math.min(Math.max(a[next], b[next]), Math.max(c[next], d[next]));
  });
}
export const distance = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]);
export function terminalStraight(pieces) {
  let total = 0, previous;
  for (const [a, b] of pieces) {
    const x = direction(b[0] - a[0]), y = direction(b[1] - a[1]);
    if (!x && !y) continue;
    if ((x && y) || (previous != null && x + y * 2 !== previous)) return total;
    previous = x + y * 2;
    total += distance(a, b);
  }
  return null;
}

function serviceKind(cell) {
  const s = style(cell), shape = (s.resIcon || s.shape || '').toLowerCase();
  const label = attr(cell, 'value', '').trim().toLowerCase().replaceAll(' ', '');
  return [['route53', 'route_53'], ['cloudfront', 'cloudfront'], ['waf', 'waf']]
    .find(([name, stencil]) => shape.endsWith('.' + stencil) || [name, 'amazon' + name, 'aws' + name].includes(label))?.[0];
}
function checkConnections(index, rectangles, add) {
  const sidePorts = new Map(), explicitSegments = [];
  function usePort(ident, side, fraction) {
    const key = JSON.stringify([ident, side]);
    if (!sidePorts.has(key)) sidePorts.set(key, []);
    sidePorts.get(key).push(fraction);
  }
  for (const cell of index.values()) {
    if (!edge(cell)) continue;
    const ident = id(cell), s = style(cell);
    const source = index.get(attr(cell, 'source')), target = index.get(attr(cell, 'target'));
    for (const [endpoint, prefix] of [[source, 'exit'], [target, 'entry']]) {
      if (!endpoint) continue;
      const anchorFor = attr(endpoint, 'awsLabelAnchorFor');
      if (anchorFor) {
        const logical = index.get(anchorFor), geom = geometry(endpoint);
        if (!logical || !geom || !isService(style(logical))) {
          add('FAIL', 'label_standoff', 'Standoff has no valid target service', ident);
          continue;
        }
        try {
          const x = number(attr(geom, 'x'), NaN), y = number(attr(geom, 'y'), NaN);
          if (attr(geom, 'relative') !== '1' || !(Math.abs(y - 1) <= epsilon && 0 < x && x < 1)) throw new Error();
          usePort(anchorFor, 'bottom', x);
        } catch {
          add('FAIL', 'label_standoff', 'Standoff must specify a bottom-side relative position', ident);
        }
        continue;
      }
      if (!isService(style(endpoint))) continue;
      try {
        const x = number(s[prefix + 'X'], NaN), y = number(s[prefix + 'Y'], NaN);
        if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error();
        if ([0, 1].includes(x) && y > 0 && y < 1) usePort(id(endpoint), x ? 'right' : 'left', y);
        else if ([0, 1].includes(y) && x > 0 && x < 1) {
          usePort(id(endpoint), y ? 'bottom' : 'top', x);
          const hasArrow = prefix === 'entry' ? s.endArrow !== 'none' : s.startArrow && s.startArrow !== 'none';
          if (y === 1 && hasArrow && attr(endpoint, 'value', '').trim()) add('FAIL', 'label_standoff',
            'Bottom arrowhead requires a child anchor below the service label', ident);
        }
        else add('FAIL', 'port_position', 'Use quarter, middle or three-quarter positions on an edge; corners are not allowed', ident);
      } catch {
        add('UNKNOWN', 'port_position', 'Explicit connection coordinates are required to check side positions', ident);
      }
    }
    if (source && target) {
      // Without a fixed entry or waypoints, vertically aligned services below
      // the target normally route straight into the target's bottom label.
      if (isService(style(source)) && isService(style(target)) && attr(target, 'value', '').trim() &&
          s.endArrow !== 'none' && s.entryX == null && s.entryY == null &&
          !children(geometry(cell), 'Array').some(array => attr(array, 'as') === 'points' && children(array, 'mxPoint').length)) {
        try {
          const a = bounds(source, index), b = bounds(target, index);
          if (a[1] >= b[3] && Math.min(a[2], b[2]) > Math.max(a[0], b[0])) {
            add('FAIL', 'label_standoff', 'Implicit bottom arrowhead requires a child anchor below the service label', ident);
          }
        } catch { /* Geometry errors are reported in the cell checks. */ }
      }
      const logical = index.get(attr(target, 'awsLabelAnchorFor')) ?? target;
      const from = serviceKind(source), to = serviceKind(logical);
      if ((to === 'route53' || (to === 'waf' && from === 'cloudfront')) && geometry(source) && geometry(logical)) {
        try {
          const bottomEntry = logical !== target && number(s.entryX, -1) === .5 && number(s.entryY, -1) === 1;
          if (!bottomEntry && position(source, index)[1] >= bounds(logical, index)[3]) {
            add('FAIL', 'preferred_bottom_entry',
              'Source is below its target; connect upward to a child anchor below the target label', ident);
          }
        } catch { /* Geometry errors are reported in the cell checks. */ }
      }
      if (from === 'route53' && to === 'cloudfront') add('FAIL', 'dns_as_proxy',
        'Route 53 must not forward traffic to CloudFront; show client DNS and HTTPS separately', ident);
      if (from === 'waf' && to !== 'cloudfront') add('FAIL', 'waf_as_proxy',
        'WAF is an association, not an origin or traffic-forwarding hop', ident);
    }
    let coords;
    try {
      const [ox, oy] = position(index.get(attr(cell, 'parent')), index);
      coords = children(geometry(cell), 'Array').filter(array => attr(array, 'as') === 'points')
        .flatMap(array => children(array, 'mxPoint')).map(p => [number(attr(p, 'x')) + ox, number(attr(p, 'y')) + oy]);
    } catch { continue; }
    // Endpoint-to-waypoint segments are only candidates: draw.io may route
    // them differently. The SVG check decides whether they actually collide.
    if (coords.length) for (const [terminal, prefix, waypoint] of [[source, 'exit', coords[0]], [target, 'entry', coords.at(-1)]]) {
      if (!terminal || !isService(style(terminal))) continue;
      const rect = rectangles.get(id(terminal));
      const x = Number(s[prefix + 'X']), y = Number(s[prefix + 'Y']);
      if (!rect || s[prefix + 'X'] == null || s[prefix + 'Y'] == null || !Number.isFinite(x) || !Number.isFinite(y)) continue;
      const [left, top, right, bottom] = rect;
      const endpoint = [left + (right - left) * x, top + (bottom - top) * y];
      const hit = (Math.abs(waypoint[0] - endpoint[0]) < epsilon && left <= endpoint[0] && endpoint[0] <= right && Math.max(Math.min(waypoint[1], endpoint[1]), top) < Math.min(Math.max(waypoint[1], endpoint[1]), bottom))
        || (Math.abs(waypoint[1] - endpoint[1]) < epsilon && top <= endpoint[1] && endpoint[1] <= bottom && Math.max(Math.min(waypoint[0], endpoint[0]), left) < Math.min(Math.max(waypoint[0], endpoint[0]), right));
      if (hit) add('WARN', 'terminal_icon_overlap', 'Terminal waypoint may cross or run along icon ' + id(terminal) + '; confirm rendered route', ident);
    }
    for (let i = 1; i < coords.length; i++) {
      const a = coords[i - 1], b = coords[i];
      if (!distance(a, b) || (a[0] !== b[0] && a[1] !== b[1])) continue;
      for (const [icon, [left, top, right, bottom]] of rectangles) {
        if (!isService(style(index.get(icon)))) continue;
        const hit = (a[0] === b[0] && left <= a[0] && a[0] <= right && Math.max(Math.min(a[1], b[1]), top) < Math.min(Math.max(a[1], b[1]), bottom))
          || (a[1] === b[1] && top <= a[1] && a[1] <= bottom && Math.max(Math.min(a[0], b[0]), left) < Math.min(Math.max(a[0], b[0]), right));
        if (hit) add('WARN', 'waypoint_icon_overlap', 'Waypoint segment crosses or runs along icon ' + icon + '; confirm rendered route', ident);
      }
      for (const [other, c, d] of explicitSegments) {
        if (ident !== other && collinearOverlap(a, b, c, d, 0)) add('WARN', 'waypoint_shared_segment',
          'Waypoint segment overlaps edge ' + other + '; confirm rendered route', ident);
      }
      explicitSegments.push([ident, a, b]);
    }
  }
  for (const [key, fractions] of sidePorts) {
    const [ident, side] = JSON.parse(key);
    const expected = [null, [.5], [.25, .75], [.25, .5, .75]][fractions.length];
    fractions.sort((a, b) => a - b);
    if (!expected || fractions.some((value, i) => Math.abs(value - expected[i]) > epsilon)) {
      add('FAIL', 'port_distribution', side + ' side uses [' + fractions.join(', ') + ']; expected ' +
        (expected ? '[' + expected.join(', ') + ']' : 'at most three connections'), ident);
    }
  }
}

export function checkGraph(graph, report, page, hashes, maxWhitespace) {
  const add = reportTo(report, page), entries = cells(graph), index = indexCells(graph);
  if (!entries.length) return add('FAIL', 'cells_missing', 'mxGraphModel has no direct mxCell elements');
  if (index.size !== entries.length || entries.some(cell => !id(cell))) {
    return add('FAIL', 'ids', 'Cell IDs are missing or duplicated');
  }
  if (!index.has('0') || attr(index.get('1'), 'parent') !== '0') {
    add('FAIL', 'layers', 'Root and default layer are missing or invalid');
  }
  const grid = number(attr(graph, 'gridSize')), unit = grid * 4;
  if (attr(graph, 'grid') !== '1' || grid <= 0) add('FAIL', 'grid', 'Grid must be enabled with an explicit positive gridSize');
  const background = attr(graph, 'background', '').toLowerCase();
  if (!background || background === 'none') add('UNKNOWN', 'background', 'Rendered background is not explicitly white');
  else if (!['#ffffff', 'white'].includes(background)) add('WARN', 'background', 'Diagram background is not white; inspect the exported image');
  const rectangles = new Map(), scaling = new Map();
  let services = 0;
  for (const cell of entries) {
    const ident = id(cell), geom = geometry(cell), s = style(cell);
    try { position(cell, index); }
    catch (error) { add('FAIL', 'parent', error.message, ident); continue; }
    if (edge(cell)) checkEdgeStyle(cell, index, add);
    if (!vertex(cell)) continue;
    if (scalingGroup(cell)) scaling.set(ident, scalingMembers(cell, index));
    if (isGroup(s)) {
      if (groupLabel(cell).startsWith('private subnet') && s.align !== 'left') {
        add('FAIL', 'subnet_heading_alignment', 'Private Subnet heading must be left-aligned beside its icon', ident);
      }
      const hasStroke = s.grStroke !== '0' && s.strokeColor !== 'none';
      const hasFill = s.fillColor && s.fillColor !== 'none';
      if (!hasStroke && !hasFill) add('FAIL', 'group_border', 'AWS group requires a visible boundary or fill', ident);
    }
    if (attr(geom, 'relative') === '1') {
      const anchor = attr(cell, 'awsLabelAnchorFor');
      if (!anchor) add('UNKNOWN', 'relative_geometry', 'Relative vertex coordinates cannot be checked automatically', ident);
      else if (attr(cell, 'parent') === anchor && isService(style(index.get(anchor))) && s.opacity === '0') {
        add('UNKNOWN', 'label_standoff', 'Transparent target below the label requires rendered SVG verification', ident);
      } else add('FAIL', 'label_standoff', 'Invisible label standoff must be a child of its target service', ident);
      continue;
    }
    if (isService(s)) services++;
    if (!geom) {
      if (isService(s)) add('FAIL', 'geometry', 'Service has no geometry', ident);
      continue;
    }
    try {
      const rect = bounds(cell, index);
      if (isGroup(s) || isService(s)) rectangles.set(ident, rect);
      if (isGroup(s) && grid > 0 && ![rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]].every(n => onGrid(n, unit))) {
        add('FAIL', 'group_alignment', 'Group position and size must be multiples of ' + unit, ident);
      }
      const parent = index.get(attr(cell, 'parent'));
      if (vertex(parent) && geometry(parent)) {
        const margins = gaps(rect, bounds(parent, index));
        if (Math.min(...margins) < -epsilon) {
          add('FAIL', 'containment', 'Vertex rectangle extends outside its parent rectangle', ident);
        } else if (grid > 0 && isGroup(s) && isGroup(style(parent))) {
          if (Math.min(...margins) < unit - epsilon) add('FAIL', 'group_padding',
            'Nested groups require at least 1 gdot between boundaries', ident);
          if (!margins.every(n => onGrid(n, unit))) add('FAIL', 'group_padding_grid',
            'Nested group boundary gaps must use whole gdot units', ident);
        }
      }
      if (isService(s)) checkService(cell, s, rect, unit, hashes, add);
    } catch (error) { add('FAIL', 'geometry', error.message, ident); }
  }
  if (!services) add('UNKNOWN', 'services', 'No supported AWS service shapes were recognized; inspect other shape formats');
  else add('PASS', 'services_scanned', services + ' recognized service icons checked');
  if (grid > 0) {
    for (const [group, members] of scaling) {
      if (!members.length || new Set(members).size !== members.length) {
        add('FAIL', 'asg_members', 'List each member exactly once in awsGroupMembers for an overlay', group);
        continue;
      }
      const frame = rectangles.get(group);
      if (!frame) {
        add('FAIL', 'geometry', 'Auto Scaling group has no geometry', group);
        continue;
      }
      for (const member of members) {
        const rect = rectangles.get(member);
        if (!rect || !isService(style(index.get(member)))) {
          add('FAIL', 'asg_members', member + ' is not an absolute AWS service vertex', group);
        } else if (Math.min(...gaps(rect, frame)) < unit - epsilon) {
          add('FAIL', 'asg_member_padding', 'Auto Scaling group ' + group + ' must leave at least 1 gdot around the member icon', member);
        }
      }
    }
    checkSpacing(index, rectangles, scaling, unit, maxWhitespace, add);
  }
  checkConnections(index, rectangles, add);
}

export function checkRequirements(graphs, path, report) {
  const requirements = JSON.parse(readText(path)), add = reportTo(report, null);
  const rules = { nodes: { label: 'value', parent: 'parent' }, edges: { source: 'source', target: 'target' } };
  if (!requirements || Array.isArray(requirements) || typeof requirements !== 'object' ||
      Object.keys(requirements).some(key => !Object.hasOwn(rules, key))) {
    throw new Error('Requirements must be an object containing nodes and/or edges');
  }
  const all = graphs.flatMap(cells);
  for (const [kind, keys] of Object.entries(rules)) {
    const entries = Object.hasOwn(requirements, kind) ? requirements[kind] : [];
    if (!Array.isArray(entries)) throw new Error(kind + ' must be an array');
    for (const item of entries) {
      if (!item || Array.isArray(item) || typeof item !== 'object' || !item.id ||
          Object.keys(item).some(key => key !== 'id' && !Object.hasOwn(keys, key))) {
        throw new Error('Invalid ' + kind + ' requirement: ' + JSON.stringify(item));
      }
      const matches = all.filter(cell => id(cell) === item.id && (kind === 'nodes' ? vertex(cell) : edge(cell)));
      const ok = matches.length === 1 && Object.entries(item).every(([key, value]) =>
        key === 'id' || attr(matches[0], keys[key], '') === String(value));
      add(ok ? 'PASS' : 'FAIL', 'requirement', kind + ' requirement ' + (ok ? 'matched' : 'missing or mismatched'), item.id);
    }
  }
}
