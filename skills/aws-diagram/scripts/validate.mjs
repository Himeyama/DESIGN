#!/usr/bin/env node
/** Check mechanically verifiable AWS diagram rules; report all other checks as unknown. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { pngSignature, readText, readPng, diagrams, canonical, libraryHashes } from './diagram-io.mjs';
import { checkGraph, checkRequirements, reportTo } from './diagram-graph.mjs';
import { checkRenderedSvg } from './diagram-rendered.mjs';

const utf8 = new TextDecoder('utf-8', { fatal: true });
const stripBom = text => text.startsWith('\uFEFF') ? text.slice(1) : text;

export function validate(inputPath, {
  source = null,
  requirements = null,
  libraryDir = null,
  renderedSvg = null,
  maxWhitespace = 8,
} = {}) {
  const report = [];
  const add = reportTo(report, null);
  const data = readFileSync(inputPath);
  let xml;
  if (data.subarray(0, pngSignature.length).equals(pngSignature)) {
    const png = readPng(data);
    xml = png.xml;
    add('PASS', 'png_embedded', `PNG ${png.width} × ${png.height} contains draw.io data`);
  } else {
    xml = stripBom(utf8.decode(data));
    add('UNKNOWN', 'image', 'No PNG image supplied; export and visual checks remain');
  }
  const graphs = diagrams(xml);
  if (source) {
    const expected = diagrams(stripBom(readText(source)));
    const equal = JSON.stringify(graphs.map(canonical)) === JSON.stringify(expected.map(canonical));
    add(equal ? 'PASS' : 'FAIL', 'source_compare',
      equal ? 'Embedded graph matches source' : 'Graph differs from source');
  } else {
    add('UNKNOWN', 'source_compare', 'No source supplied; embedded graph cannot be compared');
  }
  const hashes = libraryDir ? libraryHashes(libraryDir) : null;
  for (let i = 0; i < graphs.length; i++) {
    checkGraph(graphs[i], report, i + 1, hashes, maxWhitespace);
  }
  if (renderedSvg) {
    checkRenderedSvg(renderedSvg, graphs, report);
  }
  if (requirements) {
    checkRequirements(graphs, requirements, report);
  } else {
    add('UNKNOWN', 'requirements',
      'No requirements supplied; intended services, ownership and relationships are unverified');
  }
  for (const [code, detail] of [
    ['recognition', 'Unrecognized/custom shapes and text labels require review'],
    ['visual', 'Rendering, image background, label bounds, overlap and 400% export require visual inspection'],
    ['routing', 'Actual rendered edge routes, obstacle avoidance, shortest paths and semantics are unverified'],
    ['topology', 'AWS topology, AZ layout, grouping and RDS roles require review against requirements'],
  ]) {
    add('UNKNOWN', code, detail);
  }
  return report;
}

function parseMaxWhitespace(value) {
  const trimmed = String(value).trim();
  if (!trimmed || !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(trimmed)) {
    throw new Error('max-whitespace must be between 0.25 and 1000 gdot');
  }
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed < 0.25 || parsed > 1000) {
    throw new Error('max-whitespace must be between 0.25 and 1000 gdot');
  }
  return parsed;
}

const USAGE = `Usage: node validate.mjs <input> [options]

Options:
  --source FILE          Original .drawio XML to compare with embedded diagram
  --requirements FILE    JSON file with required nodes/edges
  --library-dir DIR      draw.io XML libraries for matching embedded official SVGs
  --rendered-svg FILE    SVG export with embedded diagram (-e) for collision checks
  --max-whitespace N     Deprecated compatibility option; no effect (0.25-1000)
  --json                 Output machine-readable JSON
  -h, --help             Show this help message

PowerShell-style parameters (-Source, -Requirements, ...) belong to validate.ps1.`;

function main() {
  try {
    const { values, positionals } = parseArgs({
      allowPositionals: true,
      strict: true,
      options: {
        source: { type: 'string' },
        requirements: { type: 'string' },
        'library-dir': { type: 'string' },
        'rendered-svg': { type: 'string' },
        'max-whitespace': { type: 'string', default: '8' },
        json: { type: 'boolean', default: false },
        help: { type: 'boolean', short: 'h', default: false },
      },
    });
    if (values.help) {
      console.log(USAGE);
      return 0;
    }
    if (positionals.length !== 1) {
      throw new Error(USAGE);
    }
    const maxWhitespace = parseMaxWhitespace(values['max-whitespace']);
    const report = validate(positionals[0], {
      source: values.source ?? null,
      requirements: values.requirements ?? null,
      libraryDir: values['library-dir'] ?? null,
      renderedSvg: values['rendered-svg'] ?? null,
      maxWhitespace,
    });
    if (values.json) {
      console.log(JSON.stringify(report, null, 2));
    } else {
      for (const item of report) {
        const location = (item.page ? ` page=${item.page}` : '') + (item.cell ? ` cell=${item.cell}` : '');
        console.log(`[${item.status}] ${item.code}${location}: ${item.detail}`);
      }
      console.log('UNKNOWN and WARN checks require review; absence of FAIL is not full compliance.');
    }
    return report.some(item => item.status === 'FAIL') ? 1 : 0;
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error('ERROR:', message);
    if (error && error.code === 'ERR_PARSE_ARGS_UNKNOWN_OPTION') {
      console.error('Hint: validate.mjs uses GNU-style options (e.g. --requirements FILE). For PowerShell-style parameters (e.g. -Requirements), use validate.ps1.');
    }
    return 2;
  }
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  process.exit(main());
}
