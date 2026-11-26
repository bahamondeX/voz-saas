import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import test from 'node:test';
import { createApp, createRouter, toNodeListener } from 'h3';
import { createServerAuth } from '@oscarbahamonde/auth/server';
import { createAuthClient } from '@oscarbahamonde/auth/core';

test('OB Auth SDK replaces, checks and revokes opaque grants', async (t) => {
  const app = createApp();
  const router = createRouter();
  app.use(router);
  const server = createServer(toNodeListener(app));
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const appOrigin = 'http://127.0.0.1:' + server.address().port;
  const portal = 'https://portal.example';
  const user = { sub: 'stable-sub', email: 'fixture@example.com', emailVerified: true, mfa: false, provider: 'Google' };
  const granted = new Map();
  let serial = 0;
  let activeChallenge;
  const sdk = createServerAuth({
    appOrigin, domain: portal, clientId: 'voz-fixture',
    clientSecret: 'private-client-auth-for-ob-auth-fixture',
    sessionKey: Buffer.alloc(32, 7).toString('base64url'),
  }, async (url, options) => {
    assert.equal(url.origin, portal);
    assert.match(options.headers.Authorization, /^Basic /);
    const body = JSON.parse(options.body);
    if (url.pathname.endsWith('/ticket')) {
      const { createHash } = await import('node:crypto');
      assert.equal(body.redirectUri, appOrigin + '/auth/callback');
      assert.equal(createHash('sha256').update(body.verifier).digest('base64url'), activeChallenge);
      const grant = 'opaque-grant-' + (++serial);
      const profile = { user, expiresAt: Math.floor(Date.now()/1000) + 180 };
      granted.set(grant, profile);
      return Response.json({ grant, ...profile });
    }
    if (url.pathname.endsWith('/introspect')) {
      const session = granted.get(body.grant);
      return session ? Response.json(session) : new Response(null, { status: 401 });
    }
    assert.ok(url.pathname.endsWith('/end-grant'));
    return new Response(null, { status: granted.delete(body.grant) ? 204 : 401 });
  });
  router.get('/auth/login', sdk.login);
  router.get('/auth/callback', sdk.callback);
  router.get('/auth/session', async (event) => ({ session: await sdk.getSession(event) }));
  router.post('/auth/logout', sdk.logout);
  const request = (path, options = {}) => fetch(appOrigin + path, { redirect: 'manual', ...options });
  const cookiePair = (cookies, name) => cookies.find(cookie => cookie.includes('-' + name + '=')).split(';')[0];
  async function signIn(oldCookie) {
    const begin = await request('/auth/login?returnTo=%2Fpanel');
    assert.equal(begin.status, 303);
    const target = new URL(begin.headers.get('location'));
    assert.equal(target.origin, portal);
    assert.equal(target.searchParams.get('code_challenge_method'), 'S256');
    activeChallenge = target.searchParams.get('code_challenge');
    const state = target.searchParams.get('state');
    const flowCookie = cookiePair(begin.headers.getSetCookie(), 'state');
    const path = '/auth/callback?code=' + 'a'.repeat(40) + '&state=';
    const headers = { Cookie: [flowCookie, oldCookie].filter(Boolean).join('; ') };
    assert.equal((await request(path + 'wrong', { headers })).status, 400);
    const finish = await request(path + state, { headers });
    assert.equal(finish.status, 303);
    assert.equal(finish.headers.get('location'), '/panel');
    const setCookies = finish.headers.getSetCookie();
    assert.match(setCookies.find(cookie => cookie.includes('-session=')), /HttpOnly/);
    return cookiePair(setCookies, 'session');
  }
  const client = (cookie) => createAuthClient((path, options) => request(path, {
    ...options, headers: { ...options.headers, Cookie: cookie, Origin: appOrigin },
  }));
  const first = await signIn();
  assert.deepEqual(await client(first).getUser(), user);
  const renewed = await signIn(first);
  assert.equal(await client(first).getSession(), null);
  assert.equal(await client(renewed).isAuthenticated(), true);
  granted.get('opaque-grant-2').expiresAt = Math.floor(Date.now()/1000) - 1;
  assert.equal(await client(renewed).getSession(), null);
  const third = await signIn();
  await client(third).logout();
  assert.equal(await client(third).getSession(), null);
});
