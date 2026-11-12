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
