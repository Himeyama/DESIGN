import { readFileSync, readdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { inflateSync, inflateRawSync } from 'node:zlib';
import { SaxesParser } from 'saxes';

export const pngSignature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
const maxData = 64 * 1024 * 1024;
const utf8 = new TextDecoder('utf-8', { fatal: true });
export const readText = path => utf8.decode(readFileSync(path));

export function element(name, attributes = {}, children = []) {
  return { name, local: name, attributes, children };
}
export const attr = (node, key, fallback = null) => node?.attributes[key] ?? fallback;
export const children = (node, name) =>
  (node?.children ?? []).filter(child => typeof child !== 'string' && (!name || child.name === name));
export const child = (node, name) => children(node, name)[0];
export const cells = graph => children(child(graph, 'root'), 'mxCell');
export const textContent = node => node.children.filter(part => typeof part === 'string').join('');

export function* descendants(node, stopAtCell = false) {
  if (!node) return;
  for (const entry of children(node)) {
    if (stopAtCell && attr(entry, 'data-cell-id')) continue;
    yield entry;
    yield* descendants(entry, stopAtCell);
  }
}

export function parseXml(xml) {
  const stack = [];
  let root;
  const parser = new SaxesParser({ xmlns: true });
  parser.on('opentag', tag => {
    if (stack.length >= 256) throw new Error('XML nesting exceeds limit');
    const attributes = Object.fromEntries(Object.values(tag.attributes).map(a => [a.name, a.value]));
    const node = element(tag.name, attributes);
    node.local = tag.local;
    node.xlink = Object.values(tag.attributes).find(a =>
      a.uri === 'http://www.w3.org/1999/xlink' && a.local === 'href')?.value;
    if (stack.length) stack.at(-1).children.push(node);
    else root = node;
    stack.push(node);
  });
  const appendText = text => {
    if (stack.length) stack.at(-1).children.push(text);
  };
  parser.on('text', appendText);
  parser.on('cdata', appendText);
  parser.on('closetag', () => stack.pop());
  parser.write(xml).close();
  return root;
}

const encodeText = value => String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
export function writeXml(node) {
  if (typeof node === 'string') return encodeText(node);
  const attributes = Object.entries(node.attributes).map(([key, value]) =>
    ' ' + key + '="' + encodeText(value).replaceAll('"', '&quot;')
      .replaceAll('\t', '&#9;').replaceAll('\n', '&#10;').replaceAll('\r', '&#13;') + '"').join('');
  if (!node.children.length) return '<' + node.name + attributes + '/>';
  return '<' + node.name + attributes + '>' + node.children.map(writeXml).join('') + '</' + node.name + '>';
}

export function canonical(node) {
  const attributes = Object.entries(node.attributes)
    .filter(([key, value]) => !(node.name === 'mxGeometry' && ['x', 'y'].includes(key) && value === '0'))
    .filter(([key, value]) => !(node.name === 'mxCell' && key === 'connectable' && value === '1'))
    .sort(([a], [b]) => (a < b ? -1 : a === b ? 0 : 1));
  return [node.name, attributes, textContent(node).trim(), children(node).map(canonical)];
}

export function base64(value) {
  if (!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(value)) {
    throw new Error('Invalid base64 data');
  }
  return Buffer.from(value, 'base64');
}

function inflate(data, raw = false) {
  return (raw ? inflateRawSync : inflateSync)(data, { maxOutputLength: maxData });
}

// urllib.parse.unquote leaves malformed percent escapes alone.
const unquote = text => text.replace(/(?:%[\da-f]{2})+/gi, run =>
  Buffer.from(run.replaceAll('%', ''), 'hex').toString('utf8'));

export function diagrams(xml) {
  const root = parseXml(xml);
  if (root.name === 'mxGraphModel') return [root];
  if (root.name !== 'mxfile') throw new Error('Expected mxfile or mxGraphModel');
  const pages = children(root, 'diagram').map(page => {
    const embedded = child(page, 'mxGraphModel');
    if (embedded) return embedded;
    const compressed = textContent(page).trim();
    if (!compressed) throw new Error('Empty diagram page');
    const graph = parseXml(unquote(utf8.decode(inflate(base64(compressed), true))));
    if (graph.name !== 'mxGraphModel') throw new Error('Page is not an mxGraphModel');
    return graph;
  });
  if (!pages.length) throw new Error('No diagram pages');
  return pages;
}

const crcTable = Uint32Array.from({ length: 256 }, (_, index) => {
  let crc = index;
  for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  return crc;
});

function* pngChunks(data) {
  if (!data.subarray(0, 8).equals(pngSignature)) throw new Error('PNG signature is invalid');
  for (let offset = 8; offset + 12 <= data.length;) {
    const size = data.readUInt32BE(offset);
    const end = offset + size + 12;
    if (size > maxData || end > data.length) throw new Error('PNG chunk length is invalid');
    const kind = data.toString('ascii', offset + 4, offset + 8);
    let crc = 0xffffffff;
    for (let i = offset + 4; i < end - 4; i++) crc = (crc >>> 8) ^ crcTable[(crc ^ data[i]) & 255];
    if ((~crc >>> 0) !== data.readUInt32BE(end - 4)) throw new Error('PNG chunk CRC mismatch');
    yield [kind, data.subarray(offset + 8, end - 4), offset];
    if (kind === 'IEND') return;
    offset = end;
  }
  throw new Error('PNG missing IEND');
}

export function readPng(data) {
  const found = [];
  let width, height;
  for (const [kind, payload, offset] of pngChunks(data)) {
    if (kind === 'IHDR') {
      if (offset !== 8 || payload.length !== 13) throw new Error('PNG IHDR is invalid');
      width = payload.readUInt32BE(0);
      height = payload.readUInt32BE(4);
    }
    if (!['tEXt', 'zTXt', 'iTXt'].includes(kind)) continue;
    const separator = payload.indexOf(0);
    if (separator < 0 || !['mxfile', 'mxGraphModel'].includes(payload.toString('ascii', 0, separator))) continue;
    let value = payload.subarray(separator + 1);
    if (kind === 'zTXt') {
      if (value[0] !== 0) throw new Error('Unsupported PNG compression');
      value = inflate(value.subarray(1));
    }
    if (kind === 'iTXt') {
      if (![0, 1].includes(value[0]) || value[1] !== 0) throw new Error('Invalid PNG international text');
      const languageEnd = value.indexOf(0, 2);
      const keywordEnd = languageEnd < 0 ? -1 : value.indexOf(0, languageEnd + 1);
      if (keywordEnd < 0) throw new Error('Invalid PNG international text fields');
      value = value[0] ? inflate(value.subarray(keywordEnd + 1)) : value.subarray(keywordEnd + 1);
    }
    found.push(unquote(utf8.decode(value)));
  }
  if (!width || !height) throw new Error('PNG missing IHDR or IEND');
  if (found.length !== 1) throw new Error('PNG must contain exactly one embedded draw.io diagram');
  return { xml: found[0], width, height };
}

function paeth(left, above, corner) {
  const estimate = left + above - corner;
  const a = Math.abs(estimate - left), b = Math.abs(estimate - above), c = Math.abs(estimate - corner);
  if (a <= b && a <= c) return left;
  return b <= c ? above : corner;
}

export function labelAlphaBounds(data) {
  let header;
  const compressed = [];
  for (const [kind, payload] of pngChunks(data)) {
    if (kind === 'IHDR') header = payload;
    if (kind === 'IDAT') compressed.push(payload);
  }
  if (!header || header.length !== 13) throw new Error('Missing or invalid label PNG header');
  const width = header.readUInt32BE(0), height = header.readUInt32BE(4);
  if (!width || !height || width * height > 4_000_000 ||
      !header.subarray(8).equals(Buffer.from([8, 6, 0, 0, 0]))) {
    throw new Error('Unsupported label PNG format');
  }
  const raw = inflate(Buffer.concat(compressed)), stride = width * 4;
  if (raw.length !== (stride + 1) * height) throw new Error('Invalid label PNG pixels');
  let previous = Buffer.alloc(stride), bounds = null;
  for (let y = 0; y < height; y++) {
    const start = y * (stride + 1), filter = raw[start];
    const row = raw.subarray(start + 1, start + 1 + stride);
    if (filter > 4) throw new Error('Unsupported label PNG filter');
    // Only the alpha channel is needed; PNG predictors operate on each channel independently.
    for (let i = 3; i < stride; i += 4) {
      const left = i >= 4 ? row[i - 4] : 0, above = previous[i], corner = i >= 4 ? previous[i - 4] : 0;
      const prediction = [0, left, above, Math.floor((left + above) / 2), paeth(left, above, corner)][filter];
      row[i] = (row[i] + prediction) & 255;
      if (!row[i]) continue;
      const x = (i - 3) / 4;
      bounds = bounds ? [Math.min(bounds[0], x), bounds[1], Math.max(bounds[2], x + 1), y + 1] : [x, y, x + 1, y + 1];
    }
    previous = row;
  }
  return { bounds, width, height };
}

export const digest = data => createHash('sha256').update(data).digest('hex');
export const svgDataPrefix = 'data:image/svg+xml;base64,';
export function libraryHashes(directory) {
  const hashes = new Set();
  for (const name of readdirSync(directory)) {
    if (!name.endsWith('.xml')) continue;
    const root = parseXml(readText(directory + '/' + name));
    if (root.name !== 'mxlibrary') continue;
    for (const { data } of JSON.parse(textContent(root) || '[]')) {
      if (typeof data === 'string' && data.startsWith(svgDataPrefix)) {
        hashes.add(digest(base64(data.slice(svgDataPrefix.length))));
      }
    }
  }
  if (!hashes.size) throw new Error('No SVG entries in library directory');
  return hashes;
}
