/* UI contract fixtures; this does not perform desktop actions or model inference. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { createHash } = require('node:crypto');
let playwright;
try { playwright = require('playwright'); }
catch { playwright = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')); }

const base = process.env.AERIS_UI_URL || 'http://127.0.0.1:8000';
const artifacts = path.join(__dirname, '../docs/artifacts');
fs.mkdirSync(artifacts, { recursive: true });

async function fixtures(page, fallback = false) {
  const state = { status: 'ACTIVE', requests: [], runState: 'PAUSED', resumed: false };
  await page.addInitScript(() => localStorage.setItem('aeris-active-goal', 'goal_fixture'));
  if (fallback) await page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function(type, ...args) {
      return /webgl/.test(type) ? null : original.call(this, type, ...args);
    };
  });
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith('/api/')) return route.continue();
    let data = {};
    if (url.pathname.endsWith('/brain/status')) data = { status: 'PARTIAL', updated_at: new Date().toISOString(), loop: [] };
    if (url.pathname.endsWith('/brain/events')) data = { status: 'READY', events: [{
      id: 'fixture_1', topic: 'edge.action.verified', source: 'edge', task_id: 'task_fixture',
      created_at: new Date().toISOString(), metadata: { goal_id: 'goal_fixture', verified: true, method: 'uia_value_readback', status: 'verified' },
    }], next_cursor: 'fixture_cursor' };
    if (url.pathname.includes('/goals/')) {
      if (url.pathname.includes('/runs/')) {
        assert.equal(state.status, 'ACTIVE');
        state.resumed = true;
        state.runState = 'COMPLETED';
        return route.fulfill({json: {status: 'ok', result: {message: 'Checkpoint verified'}}});
      }
      if (route.request().method() === 'POST') {
        const operation = url.pathname.split('/').at(-1);
        state.status = { pause: 'PAUSED', resume: 'ACTIVE', cancel: 'CANCELLED', complete: 'COMPLETED' }[operation];
      }
      data = { goal: { id: 'goal_fixture', status: state.status, task_count: 1 }, tasks: [{ task_id: 'task_fixture', status: 'SUCCESS' }],
        execution: {runs: [{id: 'run_fixture', state: state.runState, next_step: 1, in_flight: null}], resources: []} };
    }
    if (url.pathname.endsWith('/chat')) {
      state.requests.push(route.request().postDataJSON());
      data = { id: 'task_fixture', goal_id: 'goal_fixture', text: 'Fixture command accepted.', execution_result: { status: 'EXECUTING' } };
    }
    await route.fulfill({ json: data });
  });
  return state;
}

async function run() {
  const browser = await playwright.chromium.launch({ channel: 'chrome', headless: true,
    args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
  const reports = [];
  try {
    if (process.argv.includes('--live')) {
      for (const width of [1440, 320]) {
        const page = await browser.newPage({viewport: {width, height: 1000}, reducedMotion: 'reduce'});
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        await page.goto(`${base}/brain`);
        await page.getByRole('heading', {name: 'Functional network'}).waitFor();
        await page.locator('canvas').waitFor();
        const status = await page.request.get(`${base}/api/brain/status`);
        assert.equal(status.status(), 200);
        assert.equal((await status.json()).status, 'PARTIAL');
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
        assert.deepEqual(errors, []);
        await page.screenshot({path: path.join(artifacts, `brain-live-upgrade-${width}.png`), fullPage: true});
        await page.close();
        reports.push({width, runtime: 'PASS', fixtureOnly: false});
      }
      console.log(JSON.stringify({reports, desktopActionsPerformed: false}, null, 2));
      return;
    }
    for (const width of process.argv.includes('--fallback-only') ? [] : [1440, 390, 320]) {
      const page = await browser.newPage({ viewport: { width, height: 1000 }, reducedMotion: 'reduce' });
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await fixtures(page);
      await page.goto(`${base}/brain`);
      try { await page.getByRole('heading', { name: 'Functional network' }).waitFor({ timeout: 12000 }); }
      catch (error) {
        await page.screenshot({ path: path.join(artifacts, `brain-error-${width}.png`), fullPage: true });
        console.error(JSON.stringify({ errors, text: await page.locator('body').innerText() }));
        throw error;
      }
      const canvas = page.locator('canvas');
      await canvas.waitFor();
      await page.waitForTimeout(1000);
      const before = await canvas.screenshot();
      const pixels = await page.evaluate(async base64 => {
        const image = new Image();
        image.src = `data:image/png;base64,${base64}`;
        await image.decode();
        const probe = document.createElement('canvas');
        probe.width = image.width; probe.height = image.height;
        const ctx = probe.getContext('2d'); ctx.drawImage(image, 0, 0);
        const data = ctx.getImageData(0, 0, image.width, image.height).data;
        const colors = new Set();
        for (let i = 0; i < data.length; i += 16) colors.add(`${data[i]},${data[i + 1]},${data[i + 2]}`);
        return colors.size;
      }, before.toString('base64'));
      assert(pixels > 20, `Canvas blank at ${width}px: ${pixels} colors`);
      await page.getByRole('button', { name: 'Zoom in', exact: true }).click();
      await page.waitForTimeout(200);
      const after = await canvas.screenshot();
      assert.notEqual(createHash('sha256').update(before).digest('hex'), createHash('sha256').update(after).digest('hex'));
      await page.getByRole('button', { name: 'Feedback', exact: true }).click();
      await page.getByText('uia_value_readback', { exact: true }).waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `Overflow at ${width}px`);
      await page.screenshot({ path: path.join(artifacts, `brain-${width}.png`), fullPage: true });
      assert.deepEqual(errors, []);
      await canvas.evaluate(element => {
        const context = element.getContext('webgl2') || element.getContext('webgl');
        const extension = context?.getExtension('WEBGL_lose_context');
        if (!extension) throw new Error('Context-loss test is unavailable');
        extension.loseContext();
      });
      await canvas.waitFor({state: 'detached'});
      await page.getByRole('button', {name: 'Feedback', exact: true}).first().click();
      await page.getByText('uia_value_readback', {exact: true}).waitFor();
      reports.push({ width, canvasColors: pixels, zoom: 'PASS', evidence: 'PASS', overflow: 'PASS', contextLoss: 'PASS' });
      await page.close();
    }
    const fallback = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const fallbackErrors = [];
    fallback.on('pageerror', error => fallbackErrors.push(error.message));
    await fixtures(fallback, true);
    await fallback.goto(`${base}/brain`);
    try { await fallback.getByRole('heading', { name: 'Functional network' }).waitFor(); }
    catch (error) {
      console.error(JSON.stringify({fallbackErrors, text: (await fallback.locator('body').innerText()).slice(0, 2000)}));
      throw error;
    }
    assert.equal(await fallback.locator('canvas').count(), 0);
    await fallback.getByRole('button', { name: 'Feedback', exact: true }).first().click();
    await fallback.getByText('uia_value_readback', { exact: true }).waitFor();
    await fallback.screenshot({ path: path.join(artifacts, 'brain-fallback.png'), fullPage: true });
    await fallback.close();
    const dialog = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const state = await fixtures(dialog);
    await dialog.goto(`${base}/dialog`);
    await dialog.getByRole('button', { name: 'Pause goal', exact: true }).click();
    await dialog.getByRole('button', { name: 'Resume goal', exact: true }).waitFor();
    assert.equal(state.status, 'PAUSED');
    assert.equal(await dialog.getByRole('button', { name: 'Continue from checkpoint', exact: true }).isDisabled(), true);
    await dialog.getByRole('button', { name: 'Resume goal', exact: true }).click();
    await dialog.getByRole('button', { name: 'Pause goal', exact: true }).waitFor();
    await dialog.getByRole('button', { name: 'Continue from checkpoint', exact: true }).click();
    await dialog.getByRole('button', { name: 'Continue from checkpoint', exact: true }).waitFor({state: 'detached'});
    assert.equal(state.resumed, true);
    await dialog.getByRole('button', { name: 'Start a new goal', exact: true }).click();
    await dialog.locator('textarea').fill('open notepad');
    await dialog.locator('textarea').press('Enter');
    await dialog.getByText('Fixture command accepted.', { exact: true }).waitFor();
    assert.equal(state.requests[0].new_goal, true);
    assert.equal(state.requests[0].goal_id, undefined);
    await dialog.screenshot({ path: path.join(artifacts, 'dialog-goals.png'), fullPage: true });
    await dialog.close();
    console.log(JSON.stringify({ reports, fallback: 'PASS', goalControls: 'PASS', fixtureOnly: true }, null, 2));
  } finally { await browser.close(); }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
