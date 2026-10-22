// API fixtures: validate one dispatch and history restoration, never operate the desktop.
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
let playwright;
try { playwright = require('playwright'); }
catch { playwright = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')); }
const base = process.env.AERIS_UI_URL || 'http://127.0.0.1:8000';
async function main() {
  await require('./wait-for-runtime.cjs')(base);
  const browser = await playwright.chromium.launch({channel: 'chrome', headless: true});
  const reports = [];
  try {
    for (const width of [1440, 320]) {
      const page = await browser.newPage({viewport: {width, height: 1000}});
      const requests = [];
      const turns = [{id: 1, role: 'user', content: 'Earlier project context', timestamp: 1792108800}];
      await page.route('**/api/chat/capabilities', route => route.fulfill({json: {version: 1, execution_modes: ['auto', 'answer', 'desktop']}}));
      await page.addInitScript(() => localStorage.setItem('aeris-active-goal', 'goal_fixture'));
      await page.route('**/api/memory/conversations?*', route => route.fulfill({json: {turns, session_id: 'aeris-main'}}));
      await page.route('**/api/goals/goal_fixture', route => route.fulfill({json: {goal: {id: 'goal_fixture', status: 'ACTIVE', task_count: 1}, tasks: []}}));
      await page.route('**/api/chat', route => {
        const request = route.request().postDataJSON();
        requests.push(request);
        turns.push({id: 2, role: 'user', content: request.text, timestamp: 1792108801});
        turns.push({id: 3, role: 'assistant', content: 'Handoff response observed', timestamp: 1792108802});
        return route.fulfill({json: {session_id: 'aeris-main', goal_id: 'goal_fixture', response: 'Handoff response observed'}});
      });
      await page.goto(`${base}/apps`);
      const input = page.getByRole('textbox', {name: 'Command', exact: true});
      await input.waitFor();
      await page.keyboard.press('Control+k');
      assert.equal(await input.evaluate(element => document.activeElement === element), true);
      await input.fill('make it bigger');
      const send = page.getByRole('button', {name: 'Send command', exact: true});
      const rect = await send.boundingBox();
      assert.ok(rect.x >= 0 && rect.x + rect.width <= width);
      assert.ok((await input.boundingBox()).width > 40);
      const brand = await page.locator('header').getByText('AERIS', {exact: true}).boundingBox();
      const connection = await page.locator('header').getByRole('status').boundingBox();
      assert.ok(brand.x + brand.width <= connection.x);
      await page.screenshot({path: path.join(__dirname, `../docs/artifacts/command-${width}.png`), fullPage: true});
      await send.click();
      await page.getByText('Handoff response observed', {exact: true}).waitFor();
      assert.equal(requests.length, 1);
      assert.equal(requests[0].session_id, 'aeris-main');
      assert.equal(requests[0].goal_id, 'goal_fixture');
      assert.equal(await page.evaluate(() => history.state.usr?.aerisCommand || null), null);
      await page.reload();
      await page.getByText('Earlier project context', {exact: true}).waitFor();
      await page.getByText('Handoff response observed', {exact: true}).waitFor();
      assert.equal(requests.length, 1);
      for (const [label, mode] of [['Answer mode', 'answer'], ['Computer mode', 'desktop']]) {
        await page.getByRole('button', {name: label, exact: true}).click();
        await page.locator('textarea').fill(`Mode routing fixture ${mode}`);
        await Promise.all([
          page.waitForResponse(r => new URL(r.url()).pathname === '/api/chat' && r.request().method() === 'POST'),
          page.getByRole('button', {name: 'Send', exact: true}).click(),
        ]);
        assert.equal(requests.at(-1).execution_mode, mode);
        assert.equal(await page.getByRole('button', {name: label, exact: true}).getAttribute('aria-pressed'), 'true');
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
        const sendBounds = await page.getByRole('button', {name: 'Send', exact: true}).boundingBox();
        const speech = page.getByTitle('Disable spoken replies');
        if (await speech.count()) {
          const speechBounds = await speech.boundingBox();
          assert.ok(speechBounds.x + speechBounds.width <= sendBounds.x, JSON.stringify({error: 'Speech and Send controls overlap', width, speechBounds, sendBounds}));
        }
      }
      await page.screenshot({path: path.join(__dirname, `../docs/artifacts/dialog-modes-${width}.png`), fullPage: true});
      await page.route('**/api/chat/capabilities', route => route.fulfill({status: 404, json: {detail: 'Older backend'}}));
      await page.reload();
      await page.getByText('Earlier project context', {exact: true}).waitFor();
      assert.equal(await page.getByRole('group', {name: 'Request mode'}).count(), 0);
      await page.close();
      reports.push({width, singleDispatch: 'PASS', goalContinuity: 'PASS', refreshHistory: 'PASS', sendButtonFits: 'PASS', explicitModes: 'PASS'});
    }
    console.log(JSON.stringify({reports, fixtureOnly: true}, null, 2));
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
