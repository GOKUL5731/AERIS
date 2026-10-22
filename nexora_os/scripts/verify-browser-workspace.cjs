// Real local UI -> FastAPI -> isolated Chrome -> DOM readback. No API fixtures.
const assert = require('node:assert/strict');
const http = require('node:http');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
let playwright;
try { playwright = require('playwright'); }
catch { playwright = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')); }
const base = process.env.AERIS_UI_URL || 'http://127.0.0.1:8000';
const artifacts = path.join(__dirname, '../docs/artifacts');

async function main() {
  await require('./wait-for-runtime.cjs')(base);
  let writes = 0;
  const fixture = http.createServer((req, res) => {
    if (req.method !== 'GET' || req.url === '/save') { writes++; res.writeHead(204); return res.end(); }
    res.writeHead(200, {'Content-Type': 'text/html'});
    res.end('<!doctype html><title>Draft acceptance</title><textarea aria-label="Main draft" oninput="document.title=this.value;fetch(\'/save\',{method:\'POST\',body:this.value}).catch(()=>{});fetch(\'/save\').catch(()=>{})"></textarea><input type="password" aria-label="Password">');
  });
  await new Promise(resolve => fixture.listen(0, '127.0.0.1', resolve));
  const origin = `http://127.0.0.1:${fixture.address().port}`;
  const browser = await playwright.chromium.launch({channel: 'chrome', headless: true});
  const reports = [];
  fs.mkdirSync(artifacts, {recursive: true});
  try {
    for (const width of [1440, 390, 320]) {
      const page = await browser.newPage({viewport: {width, height: 1000}, reducedMotion: 'reduce'});
      let goalId, sessionId;
      let failure;
      const errors = [];
      await page.route('**/api/goals', route => {
        if (route.request().method() !== 'POST') return route.continue();
        return route.continue({postData: JSON.stringify({...route.request().postDataJSON(), purpose: 'evaluation'})});
      });
      page.on('pageerror', error => errors.push(error.message));
      try {
        await page.goto(`${base}/apps`);
        await page.getByRole('heading', {name: 'Applications', exact: true}).waitFor();
        await page.getByLabel('Goal', {exact: true}).fill(`Browser draft acceptance ${width}`);
        await page.getByLabel('URL', {exact: true}).fill(origin);
        await page.getByRole('checkbox', {name: `Approve origin ${origin}`, exact: true}).check();
        const goalResponse = page.waitForResponse(response => new URL(response.url()).pathname === '/api/goals' && response.request().method() === 'POST');
        const sessionResponse = page.waitForResponse(response => new URL(response.url()).pathname === '/api/browser/sessions' && response.request().method() === 'POST');
        await page.getByRole('button', {name: 'Open session', exact: true}).click();
        goalId = (await (await goalResponse).json()).goal.id;
        sessionId = (await (await sessionResponse).json()).session_id;
        assert.ok(sessionId);
        const field = page.getByRole('button', {name: 'Main draft', exact: true});
        await field.waitFor();
        assert.equal(await page.getByRole('button', {name: 'Password', exact: true}).isDisabled(), true);
        await field.click();
        const value = `AERIS VERIFIED ${width}`;
        await page.getByLabel('Draft value', {exact: true}).fill(value);
        await page.getByRole('button', {name: 'Fill draft', exact: true}).click();
        await page.getByText('Exact readback verified', {exact: true}).waitFor();
        await page.getByRole('heading', {name: value, exact: true}).waitFor();
        const detail = await (await page.request.get(`${base}/api/goals/${goalId}`)).json();
        assert.equal(detail.goal.purpose, 'evaluation');
        assert.equal(detail.tasks.length, 1);
        assert.equal(detail.tasks[0].status, 'SUCCESS');
        const memories = await (await page.request.get(`${base}/api/memory?memory_type=episodic&limit=500`)).json();
        assert.equal(memories.entries.some(row => row.metadata?.goal_id === goalId), false);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
        assert.deepEqual(errors, []);
        await page.screenshot({path: path.join(artifacts, `apps-live-${width}.png`), fullPage: true});
        await page.getByRole('button', {name: 'Close session', exact: true}).click();
        await page.getByRole('button', {name: 'Open session', exact: true}).waitFor();
        reports.push({width, actualChrome: true, exactReadback: 'PASS', independentDomTitle: 'PASS', protectedFields: 'PASS', overflow: 'PASS', goalTask: 'VERIFIED', evaluationExcludedFromLearning: true});
      } catch (error) {
        failure = error;
      } finally {
        try { if (sessionId) await page.request.delete(`${base}/api/browser/sessions/${sessionId}`); }
        catch (error) { failure ||= error; }
        try { if (goalId) await page.request.post(`${base}/api/goals/${goalId}/cancel`); }
        catch (error) { failure ||= error; }
        try { await page.close(); }
        catch (error) { failure ||= error; }
      }
      if (failure) throw failure;
    }
    assert.equal(writes, 0);
    console.log(JSON.stringify({reports, blockedSubmissionRequests: 'PASS', fixtureApiResponses: false}, null, 2));
  } finally {
    await browser.close();
    await new Promise(resolve => fixture.close(resolve));
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
