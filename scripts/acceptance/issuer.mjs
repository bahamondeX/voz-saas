// Loopback-only Google issuer for the OB Auth server SDK. Never loads the portal's AWS configuration.
import { createServer } from "node:http";
import { createHash, randomBytes, timingSafeEqual } from "node:crypto";
import { readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { pathToFileURL } from "node:url";
import { createRequire } from "node:module";

const [stateDir, authPackage] = process.argv.slice(2);
const fromAuth = createRequire(authPackage);
const oidc = await import(
  pathToFileURL(fromAuth.resolve("openid-client")).href
);
const config = JSON.parse(
  readFileSync(join(stateDir, "registration.json"), "utf8"),
);
const issuer = "http://localhost:19491";
const app = "http://127.0.0.1:19492";
const callback = app + "/auth/callback";
const googleCallback = issuer + "/google/callback";
const token = () => randomBytes(32).toString("base64url");
const digest = (value) =>
  createHash("sha256").update(value).digest("base64url");
const equal = (one, two) =>
  timingSafeEqual(Buffer.from(digest(one)), Buffer.from(digest(two)));
const unix = () => Math.floor(Date.now() / 1000);
const db = new DatabaseSync(join(stateDir, "registry.sqlite"));
db.exec(`CREATE TABLE IF NOT EXISTS clients (
    id TEXT PRIMARY KEY, callback TEXT NOT NULL, owner TEXT NOT NULL, subject TEXT NOT NULL,
    secret_hash TEXT NOT NULL, google_sub TEXT);
  CREATE TABLE IF NOT EXISTS grants (hash TEXT PRIMARY KEY, expires INTEGER NOT NULL);`);
db.prepare("INSERT OR IGNORE INTO clients VALUES(?,?,?,?,?,NULL)").run(
  config.clientId,
  callback,
  config.owner,
  config.subject,
  digest(config.secret),
);
const client = db
  .prepare("SELECT * FROM clients WHERE id=?")
  .get(config.clientId);
if (
  client.callback !== callback ||
  client.owner !== config.owner ||
  client.subject !== config.subject ||
  !equal(client.secret_hash, digest(config.secret))
)
  throw Error("Registration mismatch");

function fail(status, message) {
  throw Object.assign(new Error(message), { status });
}
let googleConfig;
async function google() {
  if (googleConfig) return googleConfig;
  const path = join(stateDir, "google-web.json");
  let web;
  try {
    if ((statSync(path).mode & 0o077) !== 0)
      fail(503, "El JSON OAuth de laboratorio requiere permisos privados.");
    web = JSON.parse(readFileSync(path, "utf8")).web;
  } catch (e) {
    if (e.status) throw e;
    fail(503, "Falta el cliente web OAuth de Google del laboratorio.");
  }
  if (
    !web?.client_id?.endsWith(".apps.googleusercontent.com") ||
    !web.client_secret ||
    ![googleCallback, app + "/api/v1/oauth/calendar/callback"].every((url) =>
      web.redirect_uris?.includes(url),
    )
  )
    fail(
      503,
      "Comprueba los dos callbacks registrados del cliente web de laboratorio.",
    );
  const cfg = await oidc.discovery(
    new URL("https://accounts.google.com"),
    web.client_id,
    web.client_secret,
  );
  oidc.enableNonRepudiationChecks(cfg);
  googleConfig = cfg;
  return cfg;
}
const flows = new Map(),
  tickets = new Map();
function prune() {
  for (const entries of [flows, tickets]) {
    for (const [k, v] of entries) if (v.expires <= unix()) entries.delete(k);
  }
  db.prepare("DELETE FROM grants WHERE expires<=?").run(unix());
}
function redirect(res, url) {
  res.writeHead(303, { Location: String(url) });
  res.end();
}
function json(res, obj) {
  res.setHeader("Content-Type", "application/json");
  res.end(JSON.stringify(obj));
}
function session(expires) {
  return {
    user: {
      sub: client.subject,
      email: client.owner,
      emailVerified: true,
      provider: "google",
      mfa: false,
    },
    expiresAt: expires,
  };
}
const server = createServer(async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("Referrer-Policy", "no-referrer");
  res.setHeader("X-Content-Type-Options", "nosniff");
  try {
    if (req.headers.host !== new URL(issuer).host)
      fail(400, "Origen no autorizado.");
    const url = new URL(req.url, issuer),
      p = url.searchParams;
    prune();
    if (req.method === "GET" && url.pathname === "/authorize") {
      if (
        p.get("client_id") !== client.id ||
        p.get("redirect_uri") !== client.callback ||
        p.get("code_challenge_method") !== "S256" ||
        !/^[\w-]{43}$/.test(p.get("code_challenge") || "") ||
        !/^[\w.~-]{32,256}$/.test(p.get("state") || "")
      )
        fail(400, "Solicitud o callback no autorizado.");
      const cfg = await google();
      if (flows.size >= 100) fail(429, "Hay demasiados intentos en curso.");
      const browser = token(),
        verifier = oidc.randomPKCECodeVerifier();
      const row = {
        browser: digest(browser),
        nonce: oidc.randomNonce(),
        verifier,
        expires: unix() + 600,
        appState: p.get("state"),
        challenge: p.get("code_challenge"),
      };
      const state = oidc.randomState();
      flows.set(state, row);
      res.setHeader(
        "Set-Cookie",
        "voz_lab_flow=" +
          browser +
          "; HttpOnly; SameSite=Lax; Path=/google/callback; Max-Age=600",
      );
      return redirect(
        res,
        oidc.buildAuthorizationUrl(cfg, {
          scope: "openid email",
          response_type: "code",
          redirect_uri: googleCallback,
          state,
          nonce: row.nonce,
          login_hint: client.owner,
          code_challenge: await oidc.calculatePKCECodeChallenge(verifier),
          code_challenge_method: "S256",
        }),
      );
    }
    if (req.method === "GET" && url.pathname === "/google/callback") {
      const state = p.get("state"),
        row = flows.get(state);
      const cookie = req.headers.cookie?.match(
        /(?:^|; *)voz_lab_flow=([\w-]{43})(?:;|$)/,
      )?.[1];
      if (!row || !cookie || !equal(row.browser, digest(cookie)))
        fail(400, "Solicitud de Google caducada o ajena.");
      flows.delete(state);
      res.setHeader(
        "Set-Cookie",
        "voz_lab_flow=; HttpOnly; SameSite=Lax; Path=/google/callback; Max-Age=0",
      );
      const result = await oidc.authorizationCodeGrant(await google(), url, {
        pkceCodeVerifier: row.verifier,
        expectedState: state,
        expectedNonce: row.nonce,
        idTokenExpected: true,
      });
      const claims = result.claims();
      if (
        !claims?.sub ||
        claims.email_verified !== true ||
        claims.email?.toLowerCase() !== client.owner
      )
        fail(403, "Esta cuenta no es la propietaria del laboratorio.");
      const linked = db
        .prepare(
          "UPDATE clients SET google_sub=? WHERE id=? AND (google_sub IS NULL OR google_sub=?)",
        )
        .run(claims.sub, client.id, claims.sub);
      if (!linked.changes)
        fail(403, "La identidad de Google no coincide con la registrada.");
      const code = token(),
        until = Math.min(claims.exp, unix() + 900);
      tickets.set(digest(code), {
        challenge: row.challenge,
        until,
        expires: Math.min(until, unix() + 60),
      });
      const next = new URL(callback);
      next.searchParams.set("state", row.appState);
      next.searchParams.set("code", code);
      return redirect(res, next);
    }
    if (
      req.method === "POST" &&
      [
        "/api/auth/ticket",
        "/api/auth/introspect",
        "/api/auth/end-grant",
      ].includes(url.pathname)
    ) {
      const expected =
        "Basic " +
        Buffer.from(client.id + ":" + config.secret).toString("base64");
      if (!equal(req.headers.authorization || "", expected))
        fail(401, "Cliente no autenticado.");
      const chunks = [];
      let n = 0;
      for await (const chunk of req) {
        n += chunk.length;
        if (n > 4096) fail(413, "Solicitud demasiado grande.");
        chunks.push(chunk);
      }
      let body;
      try {
        body = JSON.parse(Buffer.concat(chunks).toString());
      } catch {
        fail(400, "Solicitud inválida.");
      }
      if (url.pathname.endsWith("/ticket")) {
        const key = digest(String(body.code)),
          ticket = tickets.get(key);
        if (
          !ticket ||
          body.redirectUri !== callback ||
          !/^[\w.~-]{43,128}$/.test(body.verifier || "") ||
          !equal(ticket.challenge, digest(body.verifier))
        )
          fail(401, "Ticket inválido.");
        tickets.delete(key);
        const grant = token();
        db.prepare("INSERT INTO grants VALUES(?,?)").run(
          digest(grant),
          ticket.until,
        );
        return json(res, { grant, ...session(ticket.until) });
      }
      const key = digest(String(body.grant));
      if (url.pathname.endsWith("/end-grant")) {
        db.prepare("DELETE FROM grants WHERE hash=?").run(key);
        res.writeHead(204);
        return res.end();
      }
      const grant = db
        .prepare("SELECT expires FROM grants WHERE hash=? AND expires>?")
        .get(key, unix());
      if (!grant) fail(401, "Sesión ausente o vencida.");
      return json(res, session(grant.expires));
    }
    fail(404, "Ruta no disponible.");
  } catch (e) {
    res.writeHead(e.status || 502, {
      "Content-Type": "text/plain; charset=utf-8",
    });
    res.end(e.status ? e.message : "Google no confirmó la identidad.");
  }
});
server.listen(19491, "127.0.0.1");
