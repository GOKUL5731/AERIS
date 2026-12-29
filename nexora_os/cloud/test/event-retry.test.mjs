import test from "node:test";
import assert from "node:assert/strict";
import { recordEvent } from "../src/runtime/event_service.ts";

test("duplicate events retain their stored timestamp and cannot change payload", async () => {
  const saved = {id:"e1", source:"edge", topic:"ready", task_id:null, payload:'{"ok":true}', created_at:"2026-01-01T00:00:00Z"};
  const env = {
    DB: { prepare: () => ({ bind: () => ({
      run: async () => ({meta:{changes:0}}), first: async () => saved
    }) }) },
    AERIS_JOBS: {send: () => assert.fail("duplicate dispatch")}
  };
  const retry = ok => recordEvent(env, "ready", {ok}, "edge", undefined, "e1");
  assert.equal((await retry(true)).created_at, saved.created_at);
  await assert.rejects(retry(false), /conflict/);
});
