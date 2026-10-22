import test from "node:test";
import assert from "node:assert/strict";
import { AerisSession } from "../src/durable/aeris_session.ts";

function session() {
  const values = new Map();
  const storage = {
    get: async (key) => values.get(key),
    put: async (key, value) => { values.set(key, value); },
    list: async ({ prefix }) => new Map([...values].filter(([key]) => key.startsWith(prefix))),
  };
  return new AerisSession({ storage }, {});
}

function post(path, body) {
  return new Request(`https://aeris.session${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

test("emergency stop cancels queued work and prevents further delivery", async () => {
  const worker = session();
  const task = { task_id: "task-1", actions: [{ type: "mouse.click" }] };
  assert.equal((await worker.fetch(post("/edge/enqueue", task))).status, 200);
  assert.deepEqual((await (await worker.fetch(post("/edge/emergency-stop", { active: true }))).json()), { ok: true, active: true });
  const next = await (await worker.fetch(new Request("https://aeris.session/edge/tasks/next"))).json();
  assert.equal(next.task, null);
  assert.equal(next.reason, "EMERGENCY_STOP");
  assert.equal((await worker.fetch(post("/edge/enqueue", { task_id: "task-2" }))).status, 423);
  await worker.fetch(post("/edge/emergency-stop", { active: false }));
  const afterClear = await (await worker.fetch(new Request("https://aeris.session/edge/tasks/next"))).json();
  assert.equal(afterClear.task, null);
});
