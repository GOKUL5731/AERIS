import { createRemoteJWKSet, jwtVerify } from "jose";
import type { Env } from "../types";

const edgePaths = new Set([
  "/api/edge/register",
  "/api/edge/tasks/next",
  "/api/edge/tasks/result",
  "/api/edge/emergency-status",
]);
const keySets = new Map<string, ReturnType<typeof createRemoteJWKSet>>();

function sameSecret(left: string, right: string): boolean {
  if (!left || !right || left.length !== right.length) return false;
  let difference = 0;
  for (let i = 0; i < left.length; i++) difference |= left.charCodeAt(i) ^ right.charCodeAt(i);
  return difference === 0;
}

export async function authorizeRequest(request: Request, env: Env): Promise<Response | null> {
  const url = new URL(request.url);
  if (url.pathname !== "/health" && !url.pathname.startsWith("/api/") && !url.pathname.startsWith("/ws/") && !url.pathname.startsWith("/edge/")) {
    return null;
  }
  const team = env.ACCESS_TEAM_DOMAIN?.trim().replace(/^https?:\/\//, "").replace(/\/$/, "");
  const audience = env.ACCESS_AUD?.trim();
  const owner = env.ACCESS_OWNER_EMAIL?.trim().toLowerCase();
  if (!team || !audience || !owner) return new Response("AERIS access is not configured", { status: 503 });
  const token = request.headers.get("Cf-Access-Jwt-Assertion");
  if (!token) return new Response("Authentication required", { status: 401 });

  try {
    let keys = keySets.get(team);
    if (!keys) {
      keys = createRemoteJWKSet(new URL(`https://${team}/cdn-cgi/access/certs`));
      keySets.set(team, keys);
    }
    const { payload } = await jwtVerify(token, keys, {
      issuer: `https://${team}`,
      audience,
      algorithms: ["RS256"],
    });
    if (edgePaths.has(url.pathname)) {
      const deviceId = request.headers.get("X-AERIS-Device-ID") || "";
      const deviceToken = request.headers.get("X-AERIS-Device-Token") || "";
      const serviceId = String(payload.common_name || "");
      if (serviceId !== env.EDGE_ACCESS_CLIENT_ID || deviceId !== env.EDGE_DEVICE_ID ||
          !sameSecret(deviceToken, env.EDGE_DEVICE_TOKEN || "")) {
        return new Response("Device not authorized", { status: 403 });
      }
      if (url.pathname.endsWith("/next") && url.searchParams.get("device_id") !== deviceId) {
        return new Response("Device mismatch", { status: 403 });
      }
      return null;
    }
    if (String(payload.email || "").toLowerCase() !== owner) {
      return new Response("Owner access required", { status: 403 });
    }
    const origin = request.headers.get("Origin");
    if (["POST", "PUT", "PATCH", "DELETE"].includes(request.method) &&
        origin !== url.origin) {
      return new Response("Same-origin request required", { status: 403 });
    }
    if (request.headers.get("Upgrade")?.toLowerCase() === "websocket" && origin !== url.origin) {
      return new Response("Same-origin WebSocket required", { status: 403 });
    }
    return null;
  } catch {
    return new Response("Invalid access token", { status: 401 });
  }
}
