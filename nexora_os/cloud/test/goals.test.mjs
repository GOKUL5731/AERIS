import test from "node:test";
import assert from "node:assert/strict";
import { AerisSession } from "../src/durable/aeris_session.ts";

function fixture() {
  const values = new Map();
  const storage = {
    get: async key => structuredClone(values.get(key)),
    put: async (key, value) => { values.set(key, structuredClone(value)); },
    delete: async key => values.delete(key),
    list: async ({ prefix, limit = Infinity }) => new Map([...values].filter(([key]) => key.startsWith(prefix)).slice(0, limit)),
    transaction: async callback => callback(storage),
  };
  return { worker: new AerisSession({ storage }, {}), values, storage };
}

function request(worker, path, body) {
  return worker.fetch(new Request(`https://aeris.session${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }));
}

async function resolve(worker, body = {}) {
  return (await (await request(worker, "/goals/resolve", { session_id: "owner", ...body })).json()).goal;
}

test("follow-ups and object restart retain the same goal; explicit new goal starts separately", async () => {
  const { worker, storage } = fixture();
  const first = await resolve(worker);
  assert.equal((await resolve(worker)).id, first.id);
  const restarted = new AerisSession({ storage }, {});
  assert.equal((await resolve(restarted)).id, first.id);
  assert.notEqual((await resolve(restarted, { new_goal: true })).id, first.id);
  assert.equal((await request(worker, "/goals/resolve", { session_id: "other", goal_id: first.id })).status, 409);
});

test("pause prevents claim, resume delivers the original task, cancel blocks subsequent actions", async () => {
  const { worker } = fixture();
  const goal = await resolve(worker);
  const task = { task_id: "task_1", goal_id: goal.id, actions: [{ type: "window.maximize" }] };
  assert.equal((await request(worker, "/edge/enqueue", task)).status, 200);
  await request(worker, `/goals/${goal.id}/pause`, {});
  assert.equal((await (await request(worker, "/edge/tasks/next")).json()).task, null);
  assert.equal((await request(worker, "/goals/resolve", { session_id: "owner" })).status, 409);
  await request(worker, `/goals/${goal.id}/resume`, {});
  assert.equal((await (await request(worker, "/edge/tasks/next")).json()).task.task_id, task.task_id);
  await request(worker, `/goals/${goal.id}/cancel`, {});
  const status = await (await request(worker, `/edge/emergency-status?goal_id=${goal.id}`)).json();
  assert.equal(status.goal_status, "CANCELLED");
  assert.equal((await request(worker, `/goals/${goal.id}/resume`, {})).status, 409);
});

test("duplicate enqueue and result do not inflate task count; completion needs verified results", async () => {
  const { worker } = fixture();
  const goal = await resolve(worker);
  const task = { task_id: "task_1", goal_id: goal.id, actions: [{ type: "window.maximize" }] };
  await request(worker, "/edge/enqueue", task);
  await request(worker, "/edge/enqueue", task);
  assert.equal((await request(worker, `/goals/${goal.id}/complete`, {})).status, 409);
  await request(worker, "/edge/tasks/complete", { task_id: task.task_id, ok: true, verification: { verified: true } });
  assert.equal((await (await request(worker, "/edge/enqueue", task)).json()).duplicate, true);
  assert.equal((await (await request(worker, "/edge/tasks/next")).json()).task, null);
  assert.equal((await request(worker, "/edge/enqueue", { ...task, command: "changed" })).status, 409);
  await request(worker, "/edge/tasks/complete", { task_id: task.task_id, ok: true, verification: { verified: true } });
  const detail = await (await request(worker, `/goals/${goal.id}`)).json();
  assert.equal(detail.goal.task_count, 1);
  assert.equal(detail.tasks[0].status, "SUCCESS");
  assert.equal((await request(worker, `/goals/${goal.id}/complete`, {})).status, 200);
});

test("unverified result cannot complete goal and paused work remains queued for resume", async () => {
  const { worker } = fixture();
  const goal = await resolve(worker);
  const task = { task_id: "task_1", goal_id: goal.id, actions: [] };
  await request(worker, "/edge/enqueue", task);
  await request(worker, "/edge/tasks/complete", { task_id: task.task_id, status: "BLOCKED",
    verification: { verified: false, error_type: "GOAL_PAUSED" } });
  assert.equal((await (await request(worker, "/edge/tasks/next")).json()).task.task_id, task.task_id);
  assert.equal((await request(worker, `/goals/${goal.id}/complete`, {})).status, 409);
});

test("legacy connectors cannot claim tasks requiring goal cancellation support", async () => {
  const { worker } = fixture();
  const goal = await resolve(worker);
  await request(worker, "/edge/enqueue", { task_id: "task_new", goal_id: goal.id, protocol_version: 2, actions: [] });
  const legacy = await (await request(worker, "/edge/tasks/next")).json();
  assert.equal(legacy.task, null);
  assert.equal(legacy.reason, "CONNECTOR_UPGRADE_REQUIRED");
  assert.equal((await (await request(worker, "/edge/tasks/next?protocol_version=2")).json()).task.task_id, "task_new");
});
