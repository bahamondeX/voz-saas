import { voicePreviewUrl } from '../app/utils/voiceText.ts';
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

test('catalog branding covers the entries that use local themed SVGs', () => {
  const ids = Object.keys(es)
    .filter((key) => key.startsWith('integration.') && key.endsWith('.description') && key !== 'integration.servicedesk.description')
    .map((key) => key.split('.')[1]).sort();
  assert.ok(es['integration.servicedesk.description'] && en['integration.servicedesk.description']);
  assert.equal(brandAccent('servicedesk'), '#0083c4');
  const serviceDeskLogo = readFileSync(new URL('../public/brands/servicedesk.png', import.meta.url));
  assert.equal(serviceDeskLogo.subarray(1, 4).toString('ascii'), 'PNG');
  const assets = readdirSync(new URL('../public/brands/', import.meta.url))
    .filter((file) => file.endsWith('.svg')).map((file) => file.slice(0, -4)).sort();
  const upcoming = Object.keys(es).filter(key => key.startsWith('upcoming.') && key.endsWith('.description'))
    .map(key => key.split('.')[1]).sort();
  assert.deepEqual(upcoming, ['docusign', 'quickbooks-online', 'salesforce', 'stripe', 'telegram', 'whatsapp']);
  assert.deepEqual(assets, [...ids, ...upcoming].sort());
  for (const id of [...ids, ...upcoming]) {
    const svg = readFileSync(new URL(`../public/brands/${id}.svg`, import.meta.url), 'utf8');
    assert.match(svg, /<svg\b[^>]*\bviewBox=/);
    assert.match(brandAccent(id), /^#[\da-f]{6}$/i);
  }
});

test('Studio text, controls and focus colors meet AA in both themes', () => {
  const css = readFileSync(new URL('../app/assets/studio-theme.css', import.meta.url), 'utf8');
  const luminance = (color) => {
    const [r, g, b] = color.slice(1).match(/../g).map((part) => {
      const channel = Number.parseInt(part, 16) / 255;
      return channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4;
    });
    return .2126 * r + .7152 * g + .0722 * b;
  };
  const variables = (selector) => {
    const body = css.split('\n' + selector + ' {')[1]?.split('}')[0] ?? css.split(selector + ' {')[1].split('}')[0];
    return Object.fromEntries([...body.matchAll(/--studio-([\w-]+): (#[\da-f]+);/g)]
      .map((match) => [match[1], match[2] === '#fff' ? '#ffffff' : match[2]]));
  };
  for (const [root, selector] of [[':root', '.app-shell'], [':root.dark', '.dark .app-shell']]) {
    const colors = {...variables(root), ...variables(selector)};
    const pairs = [
      ['text', 'canvas', 4.5], ['text', 'card', 4.5], ['muted', 'card', 4.5], ['muted', 'canvas', 4.5],
      ['muted', 'raised', 4.5], ['on-accent', 'accent', 4.5], ['accent', 'soft', 4.5],
      ['warning', 'warning-bg', 4.5], ['input-line', 'card', 3], ['input-line', 'raised', 3],
      ['input-line', 'canvas', 3], ['focus', 'canvas', 3], ['focus', 'card', 3],
    ];
    for (const [foreground, background, minimum] of pairs) {
      const values = [luminance(colors[foreground]), luminance(colors[background])];
      const ratio = (Math.max(...values) + .05) / (Math.min(...values) + .05);
      assert.ok(ratio >= minimum, `${selector} ${foreground}/${background}: ${ratio.toFixed(2)} < ${minimum}`);
    }
  }
});

test('Voice preview selects a matching verified variant and falls back to the root sample', () => {
  const spanish = { language: 'es', locale: 'es-es', previewUrl: 'https://example.test/es.mp3' };
  const withoutSample = { language: 'es', locale: 'es-mx' };
  const voice = { id: 'fixture', name: 'Matilda', previewUrl: 'https://example.test/root.mp3',
    languages: [withoutSample, spanish] };
  assert.equal(voicePreviewUrl(voice, 'es'), spanish.previewUrl);
  assert.equal(voicePreviewUrl(voice, ''), voice.previewUrl);
  assert.equal(voicePreviewUrl({ ...voice, languages: [withoutSample] }, 'es'), voice.previewUrl);
  assert.equal(voicePreviewUrl(voice, 'es', { ...withoutSample }), voice.previewUrl);
  assert.equal(voicePreviewUrl(voice, 'es-es'), spanish.previewUrl);
});
