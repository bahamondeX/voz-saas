import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('../dist/server/index.js',import.meta.url),'utf8');
const {default:worker}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

test('Vue assets and private route shell are served',async()=>{
  for(const path of ['/','/panel','/acceder','/favicon.svg']){
    const r=await worker.fetch(new Request('https://voz.test'+path),{});
    assert.equal(r.status,200);assert.ok((await r.text()).length>100);
  }
  assert.equal((await worker.fetch(new Request('https://voz.test/missing'),{})).status,404);
});
test('public pages contain rendered content and private routes are excluded from indexing', async () => {
  for (const [path, title] of [['/', 'Tu agente de voz empieza con una conversación'], ['/guia', 'De una conversación']]) {
    const page = await worker.fetch(new Request('https://voz.test' + path), {});
    assert.equal(page.headers.get('x-robots-tag'), null);
    const html = await page.text();
    assert.ok(html.includes(title));
    assert.ok(html.includes('rel="canonical" href="https://voz.oscarbahamonde.com' + path + '"'));
  }
  for (const path of ['/panel', '/acceder', '/auth/session', '/api/v1/state', '/studio-preview']) {
    const page = await worker.fetch(new Request('https://voz.test' + path), {});
    assert.equal(page.headers.get('x-robots-tag'), 'noindex, nofollow');
  }
  const recording = await worker.fetch(new Request('https://voz.test/studio-demo/taller.m4a'), {});
  assert.equal(recording.status, 200);
  assert.equal(recording.headers.get('content-type'), 'audio/mp4');
  const robots = await worker.fetch(new Request('https://voz.test/robots.txt'), {});
  assert.match(await robots.text(), /Sitemap: https:\/\/voz.oscarbahamonde.com\/sitemap.xml/);
  const sitemap = await worker.fetch(new Request('https://voz.test/sitemap.xml'), {});
  assert.match(sitemap.headers.get('content-type'), /^application\/xml/);
  assert.deepEqual([...((await sitemap.text()).matchAll(/<loc>([^<]+)<\/loc>/g))].map(match => match[1]),
    ['https://voz.oscarbahamonde.com/', 'https://voz.oscarbahamonde.com/guia']);
  const llms = await worker.fetch(new Request('https://voz.test/llms.txt'), {});
  assert.match(await llms.text(), /^# Voz Studio/);
});
test('an unconfigured or insecure backend fails closed',async()=>{
  for(const env of [{},{VOZ_API_ORIGIN:'http://localhost:8000'},{VOZ_API_ORIGIN:'https://user:pass@example.com'}]){
    const r=await worker.fetch(new Request('https://voz.test/api/v1/state'),env);
    assert.equal(r.status,503);assert.equal(r.headers.get('cache-control'),'no-store');
  }
});
test('proxy preserves CSRF, protects internal credential and never follows provider redirects',async()=>{
  const real=globalThis.fetch;
  globalThis.fetch=async(url,options)=>{
    assert.equal(String(url),'https://api.example.com/api/v1/oauth/google/start');
    assert.equal(options.redirect,'manual');
    assert.equal(options.headers.get('X-VOZ-Proxy-Secret'),'server-only');
    assert.equal(options.headers.get('X-CSRF-Token'),'csrf');
    assert.equal(options.headers.get('X-VOZ-Client-IP'),'1.2.3.4');
    assert.equal(options.headers.get('Authorization'),null);
    return new Response(null,{status:302,headers:{Location:'https://accounts.google.com/', 'Set-Cookie':'voz_oauth=example; HttpOnly; Path=/api/v1/oauth/; Secure; SameSite=Lax'}});
  };
  try{
    const r=await worker.fetch(new Request('https://voz.test/api/v1/oauth/google/start',{headers:{'CF-Connecting-IP':'1.2.3.4','X-CSRF-Token':'csrf','Authorization':'Bearer should-not-leak','X-VOZ-Proxy-Secret':'attacker'}}),{VOZ_API_ORIGIN:'https://api.example.com',VOZ_PROXY_SECRET:'server-only'});
    assert.equal(r.status,302);assert.match(r.headers.get('set-cookie'),/HttpOnly/);
    assert.equal(r.headers.get('location'),'https://accounts.google.com/');
  }finally{globalThis.fetch=real;}
});
test('OB Auth callback forwards both SDK cookies and keeps the response private', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(String(url), 'https://api.example.com/auth/callback?code=ticket&state=state');
    assert.equal(options.redirect, 'manual');
    assert.equal(options.headers.get('cookie'), 'ob-state=browser');
    assert.equal(options.headers.get('x-voz-proxy-secret'), null);
    const headers = new Headers({ Location: '/acceder' });
    headers.append('Set-Cookie', 'ob-state=; Path=/; Max-Age=0');
    headers.append('Set-Cookie', 'ob-session=sealed; Path=/; Secure; HttpOnly');
    return new Response(null, { status: 303, headers });
  });
  const request = new Request('https://voz.test/auth/callback?code=ticket&state=state', {
    headers: { Cookie: 'ob-state=browser', 'X-VOZ-Proxy-Secret': 'caller-supplied' },
  });
  const response = await worker.fetch(request, { VOZ_API_ORIGIN: 'https://api.example.com' });
  assert.equal(response.status, 303);
  assert.equal(response.headers.get('location'), '/acceder');
  assert.equal(response.headers.get('referrer-policy'), 'no-referrer');
  assert.equal(response.headers.getSetCookie().length, 2);
});

test('document preview forwards multipart CSRF and returns the download intact', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(String(url), 'https://api.example.com/api/v1/document-lab/docx');
    assert.equal(options.headers.get('x-voz-request'), '1');
    assert.equal(options.headers.get('origin'), 'https://voz.test');
    assert.equal(options.headers.get('x-voz-proxy-secret'), 'server-only');
    assert.equal(options.headers.get('authorization'), null);
    const proxied = new Request(url, { ...options, duplex: 'half' });
    const form = await proxied.formData();
    assert.equal(form.get('payload'), '{"client":"Example"}');
    assert.equal(await form.get('template').text(), 'fixture');
    return new Response(new Uint8Array([0x50, 0x4b]), { headers: {
      'Content-Disposition': 'attachment; filename="borrador-cotizacion.docx"',
      'X-VOZ-Total': '236.00',
    } });
  });
  const body = new FormData();
  body.set('payload', '{"client":"Example"}');
  body.set('template', new Blob(['fixture']), 'plantilla.docx');
  const request = new Request('https://voz.test/api/v1/document-lab/docx', { method: 'POST',
    body, headers: { Origin: 'https://voz.test', 'X-VOZ-Request': '1', Authorization: 'caller-input' } });
  const response = await worker.fetch(request, { VOZ_API_ORIGIN: 'https://api.example.com', VOZ_PROXY_SECRET: 'server-only' });
  assert.equal(response.headers.get('x-voz-total'), '236.00');
  assert.match(response.headers.get('content-disposition'), /borrador-cotizacion/);
  assert.equal(response.headers.get('cache-control'), 'no-store');
  assert.deepEqual(new Uint8Array(await response.arrayBuffer()), new Uint8Array([0x50, 0x4b]));
});

test('preview carries the WebSocket upgrade and does not unwrap the upstream response', async (t) => {
  const upgrade = { status: 101, webSocket: {} };
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(String(url), 'https://api.example.com/api/v1/agent/preview/stream/session-id?source=js');
    assert.equal(options.headers.get('upgrade'), 'websocket');
    assert.equal(options.headers.get('sec-websocket-protocol'), 'convai, bearer.fixture');
    assert.equal(options.headers.get('origin'), 'https://voz.test');
    assert.equal(options.headers.get('x-voz-proxy-secret'), 'only-server');
    return upgrade;
  });
  const response = await worker.fetch(new Request('https://voz.test/api/v1/agent/preview/stream/session-id?source=js', {
    headers: { Upgrade: 'websocket', 'Sec-WebSocket-Protocol': 'convai, bearer.fixture', Origin: 'https://voz.test' },
  }), { VOZ_API_ORIGIN: 'https://api.example.com', VOZ_PROXY_SECRET: 'only-server' });
  assert.equal(response, upgrade);
});
