import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { generate } from '../scripts/generate.js';
import { readText, cells, diagrams } from '../scripts/diagram-io.mjs';

const script = fileURLToPath(new URL('../scripts/generate.js', import.meta.url));
const example = name => fileURLToPath(new URL('../examples/' + name + '.json', import.meta.url));

for (const name of ['serverless', 'serverless-spa', 'multi-az-web']) {
  test(name + ' preserves every connection and parent', () => {
    const spec = JSON.parse(readText(example(name)));
    const debug = {};
    const xml = generate(spec, debug);
    assert.equal(xml, generate(spec));
    const all = cells(diagrams(xml)[0]);
    const byId = new Map(all.map(c => [c.attributes.id, c.attributes]));
    assert.equal(byId.size, all.length);
    for (const { id } of spec.nodes) assert.ok(byId.has(id));
    for (const { parent } of byId.values()) if (parent) assert.ok(byId.has(parent));
    spec.edges.forEach(({ id, source, target }, i) => {
      const edge = byId.get(id ?? 'edge-' + (i + 1));
      assert.equal(edge.source, source);
      const end = byId.get(edge.target);
      assert.equal(end.awsLabelAnchorFor ?? end.id, target);
    });
    assert.equal(debug.routes.length, spec.edges.length);
    assert.ok(debug.routing.grid.length);
    if (name === 'serverless-spa') {
      assert.equal(byId.get('s3').parent, '_region');
      assert.equal(byId.get('cloudfront').parent, '1');
      assert.ok(all.some(c => c.attributes.awsLabelAnchorFor === 'route53'));
    }
  });
}

test('rejects duplicate IDs, invalid services and invalid links', () => {
  const n = { id: 'a', type: 'client' };
  assert.throws(() => generate({ nodes: [n, n], edges: [] }), /duplicate/);
  assert.throws(() => generate({ nodes: [{ ...n, type: 'unknown' }], edges: [] }), /Unknown service/);
  assert.throws(() => generate({ nodes: [n], edges: [{source:'a',target:'missing'}] }), /Invalid connection/);
});

test('CLI runs without Python on PATH and never overwrites output', t => {
  const cwd = mkdtempSync(join(tmpdir(), 'aws-diagram-node-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const run = (...args) => spawnSync(process.execPath, [script, example('serverless-spa'), ...args], {
    cwd, encoding: 'utf8', env: { PATH: '' }
  });
  const diagnostic = run('--debug');
  assert.equal(diagnostic.status, 0, diagnostic.stderr);
  assert.equal(JSON.parse(diagnostic.stdout).status, 'ok');
  const output = join(cwd, '構成図.drawio');
  const result = run(output);
  assert.equal(result.status, 0, result.stderr);
  assert.equal(readText(output), generate(JSON.parse(readText(example('serverless-spa')))));
  assert.equal(run(output).status, 2);
  assert.equal(run().status, 2);
});
