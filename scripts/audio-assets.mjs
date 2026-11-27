import { createHash } from 'node:crypto';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';

// Copy exact installed processors to immutable same-origin URLs.
export function prepareAudioAssets() {
  const target = new URL('../frontend/public/vendor/audio/', import.meta.url);
  mkdirSync(target, { recursive: true });
  function asset(source, name) {
    const data = readFileSync(new URL('../frontend/node_modules/' + source, import.meta.url));
    const hash = createHash('sha256').update(data).digest('hex').slice(0, 16);
    const filename = `${name}.${hash}.js`;
    writeFileSync(new URL(filename, target), data);
    return '/vendor/audio/' + filename;
  }
  const base = '@elevenlabs/client/worklets/';
  const paths = {
    rawAudioProcessor: asset(base + 'rawAudioProcessor.js', 'raw'),
    audioConcatProcessor: asset(base + 'audioConcatProcessor.js', 'concat'),
    libsampleratePath: asset('@alexanderolsen/libsamplerate-js/dist/libsamplerate.worklet.js', 'resampler'),
  };
  for (const [source, destination] of [
    ['@elevenlabs/client/LICENSE', 'elevenlabs-LICENSE.txt'],
    ['@alexanderolsen/libsamplerate-js/LICENSE.md', 'resampler-LICENSE.txt'],
  ]) {
    try { writeFileSync(new URL(destination, target), readFileSync(new URL('../frontend/node_modules/' + source, import.meta.url))); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
  return paths;
}
