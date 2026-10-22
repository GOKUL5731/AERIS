import test from "node:test";
import assert from "node:assert/strict";
import { generateKeyPair, exportJWK, SignJWT } from "jose";
import { authorizeRequest } from "../src/security/access.ts";

const team = "aeris-access-test.invalid";
const audience = "aeris-audience";
const { publicKey, privateKey } = await generateKeyPair("RS256");
const jwk = { ...await exportJWK(publicKey), kid: "test-key", alg: "RS256", use: "sig" };
const originalFetch = globalThis.fetch;
globalThis.fetch = async (input, init) => {
  if (String(input).includes(`${team}/cdn-cgi/access/certs`)) {
    return Response.json({ keys: [jwk] });
  }
  return originalFetch(input, init);
};

const env = {
  ACCESS_TEAM_DOMAIN: team,
  ACCESS_AUD: audience,
  ACCESS_OWNER_EMAIL: "owner@example.test",
  EDGE_ACCESS_CLIENT_ID: "edge-service",
  EDGE_DEVICE_ID: "windows-test",
  EDGE_DEVICE_TOKEN: "device-secret",
};

async function token(claims) {
  return new SignJWT(claims)
    .setProtectedHeader({ alg: "RS256", kid: "test-key" })
    .setIssuer(`https://${team}`)
    .setAudience(audience)
    .setIssuedAt()
    .setExpirationTime("5m")
    .sign(privateKey);
}

function request(path, jwt, headers = {}, method = "GET") {
  return new Request(`https://aeris.example.test${path}`, {
    method,
    headers: { ...(jwt ? { "Cf-Access-Jwt-Assertion": jwt } : {}), ...headers },
  });
}

test("fails closed without configuration or Access token", async () => {
  assert.equal((await authorizeRequest(request("/api/edge/screen/latest"), {})).status, 503);
  assert.equal((await authorizeRequest(request("/api/edge/screen/latest"), env)).status, 401);
  assert.equal((await authorizeRequest(request("/health"), env)).status, 401);
});

test("only the configured owner can read private routes", async () => {
  assert.equal(await authorizeRequest(request("/api/edge/screen/latest", await token({ email: "owner@example.test" })), env), null);
  assert.equal((await authorizeRequest(request("/api/chat", await token({ email: "other@example.test" })), env)).status, 403);
});

test("device routes require service identity, device id and device token", async () => {
  const service = await token({ common_name: "edge-service" });
  const headers = { "X-AERIS-Device-ID": "windows-test", "X-AERIS-Device-Token": "device-secret" };
  assert.equal(await authorizeRequest(request("/api/edge/tasks/next?device_id=windows-test", service, headers), env), null);
  assert.equal((await authorizeRequest(request("/api/edge/tasks/next?device_id=other", service, headers), env)).status, 403);
  assert.equal((await authorizeRequest(request("/api/edge/register", service, { ...headers, "X-AERIS-Device-Token": "wrong" }), env)).status, 403);
  assert.equal((await authorizeRequest(request("/api/edge/register", await token({ email: "owner@example.test" }), headers), env)).status, 403);
  assert.equal((await authorizeRequest(request("/api/edge/remote/click", service, headers), env)).status, 403);
});

test("owner writes require the application origin", async () => {
  const owner = await token({ email: "owner@example.test" });
  assert.equal((await authorizeRequest(request("/api/chat", owner, {}, "POST"), env)).status, 403);
  assert.equal((await authorizeRequest(request("/api/chat", owner, { Origin: "https://other.example.test" }, "POST"), env)).status, 403);
  assert.equal(await authorizeRequest(request("/api/chat", owner, { Origin: "https://aeris.example.test" }, "POST"), env), null);
});
