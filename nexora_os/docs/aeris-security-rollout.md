# AERIS private rollout

The Worker must not be deployed with the new authentication gate until Cloudflare Access and connector credentials have been configured. Without them, the gate intentionally returns `503` for private APIs. The previous production deployment remains exposed until the Access application is active.

## Owner Access

1. In Cloudflare Dashboard, open **Zero Trust > Settings > Team name and domain**. Record the full `<team>.cloudflareaccess.com` domain.
2. Create a **self-hosted Access application** for `aeris-cloud.aeris-cloud.workers.dev` (hostname-based, not Worker-level, because AERIS uses WebSockets). Allow only the owner email. Add a separate **Service Auth** policy for one Edge service token. Record the application AUD tag and the service-token client ID.
3. Set Worker secrets with `npx wrangler secret put` from `nexora_os/cloud`: `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`, `ACCESS_OWNER_EMAIL`, `EDGE_ACCESS_CLIENT_ID`, `EDGE_DEVICE_ID`, and `EDGE_DEVICE_TOKEN`. Never store token values in Git, a `.env` file, or chat. `EDGE_DEVICE_ID` must equal the connector's `--device-id` value. Rotate the device token by changing the Worker secret and connector credential together.
4. From `nexora_os`, run `python scripts/configure-edge-auth.py` interactively to store the connector credentials in Windows Credential Manager. Environment variables `CF_ACCESS_CLIENT_ID`, `CF_ACCESS_CLIENT_SECRET`, and `AERIS_EDGE_DEVICE_TOKEN` are also supported as a fallback. The connector refuses to start without credentials.

## Release gates

1. Back up remote D1 to a private file outside the repository. Check all additive migrations in staging.
2. Run `npm run check`, `npm test`, and `npm run deploy:dry` in `nexora_os/cloud`; run `npm run check` and `npm run build` in `nexora_os/frontend`; run the complete `nexora_os/tests` Python suite from the repository virtual environment.
3. Activate Access before deploying. Confirm unauthenticated `/health`, `/api/edge/screen/latest`, `/api/edge/devices`, `/api/chat`, `/api/edge/remote/click`, and `/ws/session` are denied. Confirm the owner can sign in and the Edge service token is restricted to device routes.
4. Deploy the Worker. Verify owner chat, screen capture, device registration, emergency stop, and a harmless Notepad task using observed postconditions. Do not treat a queued task or changed screenshot hash as proof of completion.

An emergency stop cancels queued and claimed cloud tasks, blocks new cloud actions, and is checked by the Windows connector between actions. It cannot interrupt a single OS call already in progress. Local port-8000 emergency stop is separately persistent; it is not yet synchronized with the cloud stop.
