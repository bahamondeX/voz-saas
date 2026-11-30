import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import test from 'node:test';
import { brandAccent } from '../app/utils/integrationBrands.ts';

const json = (relative) => JSON.parse(readFileSync(new URL(relative, import.meta.url), 'utf8'));
const es = json('../app/locales/es.json');
const en = json('../app/locales/en.json');
const markers = (message) => [...message.matchAll(/\{(\w+)\}/g)].map((match) => match[1]).sort();

test('Studio locale catalogs have matching keys and interpolation arguments', () => {
  assert.deepEqual(Object.keys(en).sort(), Object.keys(es).sort());
  for (const key of Object.keys(es)) {
    assert.ok(es[key] && en[key], key);
    assert.deepEqual(markers(es[key]), markers(en[key]), key);
  }
});

test('all 22 catalog descriptions have a local themed SVG and bilingual copy', () => {
  const ids = Object.keys(es)
    .filter((key) => key.startsWith('integration.') && key.endsWith('.description'))
    .map((key) => key.split('.')[1]).sort();
  assert.equal(ids.length, 22);
  const assets = readdirSync(new URL('../public/brands/', import.meta.url))
    .filter((file) => file.endsWith('.svg')).map((file) => file.slice(0, -4)).sort();
  assert.deepEqual(assets, ids);
  for (const id of ids) {
    const svg = readFileSync(new URL(`../public/brands/${id}.svg`, import.meta.url), 'utf8');
    assert.match(svg, /<svg\b[^>]*\bviewBox=/);
    assert.match(brandAccent(id), /^#[\da-f]{6}$/i);
  }
});
