// Serve the exact bundled Worker against a loopback-only API in an isolated test namespace.
import { createServer } from 'node:http';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { Readable } from 'node:stream';

const proxySecret = process.env.PROXY_SECRET;
if (!proxySecret || proxySecret.length < 32) throw new Error('Set a disposable proxy secret.');
const { default: worker } = await import(pathToFileURL(resolve(process.argv[2])).href);
const publicOrigin = 'https://voz-smoke.invalid';
const upstreamOrigin = 'https://api.voz-smoke.invalid';
const localFetch = globalThis.fetch;
globalThis.fetch = (input, options) => {
  const url = new URL(input);
  if (url.origin !== upstreamOrigin) throw new Error('Unexpected request outside the release fixture.');
  const local = new URL('http://127.0.0.1:8192');
  local.pathname = url.pathname;
  local.search = url.search;
  return localFetch(local, { ...options, redirect: 'manual', duplex: 'half' });
};

createServer(async (incoming, outgoing) => {
  try {
    const url = new URL(publicOrigin);
    const path = new URL(incoming.url, publicOrigin);
    url.pathname = path.pathname;
    url.search = path.search;
    const request = new Request(url, {
      method: incoming.method,
      headers: incoming.headers,
      body: ['GET', 'HEAD'].includes(incoming.method) ? undefined : Readable.toWeb(incoming),
      duplex: 'half',
    });
    const response = await worker.fetch(request, { VOZ_API_ORIGIN: upstreamOrigin, VOZ_PROXY_SECRET: proxySecret });
    for (const [name, value] of response.headers) {
      if (name !== 'set-cookie') outgoing.setHeader(name, value);
    }
    if (response.headers.has('set-cookie')) outgoing.setHeader('set-cookie', response.headers.getSetCookie());
    outgoing.writeHead(response.status);
    if (response.body) Readable.fromWeb(response.body).pipe(outgoing);
    else outgoing.end();
  } catch {
    outgoing.writeHead(500).end();
  }
}).listen(8191, '127.0.0.1');
