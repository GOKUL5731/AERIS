// Isolated workerd/SQLite smoke test. No production resources or desktop input.
const assert = require('node:assert/strict');
const path = require('node:path');
const { build } = require('esbuild');
const { Miniflare, convertV4MiniflareOptions } = require('miniflare');

async function main() {
  const bundled = await build({
    stdin: { contents: `import { AerisSession } from './src/durable/aeris_session.ts';
      export { AerisSession };
      export default { fetch(request, env) {
        const id = env.TEST_SESSION.idFromName('isolated-owner');
        return env.TEST_SESSION.get(id).fetch(request);
      }};`, resolveDir: path.join(__dirname, '..'), sourcefile: 'local-stage-entry.ts' },
    bundle: true, write: false, format: 'esm', platform: 'neutral', target: 'es2022',
  });
  const runtime = new Miniflare(convertV4MiniflareOptions({ name: 'isolated-stage', modules: true, script: bundled.outputFiles[0].text,
    compatibilityDate: '2026-09-27',
    durableObjects: { TEST_SESSION: { className: 'AerisSession', useSQLite: true } },
  }));
  const call = (url, body) => runtime.dispatchFetch(`http://isolated-stage.test${url}`, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  try {
    const resolve = async () => (await (await call('/goals/resolve', { session_id: 'owner' })).json()).goal;
    const [first, second] = await Promise.all([resolve(), resolve()]);
    assert.equal(first.id, second.id, 'Concurrent follow-ups must select one durable goal');
    const task = { task_id: 'task_stage', goal_id: first.id, protocol_version: 2,
      command: 'fixture only', actions: [{ type: 'ui.inspect', target: 'fixture' }] };
    assert.equal((await call('/edge/enqueue', task)).status, 200);
    await call(`/goals/${first.id}/pause`, {});
    assert.equal((await (await call('/edge/tasks/next?protocol_version=2')).json()).task, null);
    await call(`/goals/${first.id}/resume`, {});
    assert.equal((await (await call('/edge/tasks/next')).json()).reason, 'CONNECTOR_UPGRADE_REQUIRED');
    const claimed = await (await call('/edge/tasks/next?protocol_version=2')).json();
    assert.equal(claimed.task.task_id, task.task_id);
    await call('/edge/tasks/complete', { task_id: task.task_id, ok: true, status: 'SUCCESS', verification: { verified: true } });
    assert.equal((await (await call('/edge/enqueue', task)).json()).duplicate, true);
    assert.equal((await call(`/goals/${first.id}/complete`, {})).status, 200);
    console.log('PASS: isolated workerd SQLite goals, concurrent resolve, pause/resume, protocol gate, verified completion, duplicate suppression');
  } finally { await runtime.dispose(); }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
