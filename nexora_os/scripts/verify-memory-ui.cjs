// Rendering fixtures only; never write synthetic episodes to the production DB.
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
      let fail = false;
      let content = 'Verified outcome fixture';
      let corrected = false;
      let deleted = false;
      await page.route('**/api/memory/entries/fixture', async route => {
        if (route.request().method() === 'PATCH') {
          const body = route.request().postDataJSON();
          assert.equal(body.expected_content, content);
          content = body.content; corrected = true;
          return route.fulfill({json: {corrected: true}});
        }
        assert.equal(route.request().method(), 'DELETE'); deleted = true;
        return route.fulfill({json: {deleted: true}});
      });
      await page.route('**/api/memory?*', route => {
        if (fail) return route.fulfill({status: 503, json: {detail: 'Memory read failed'}});
        const type = new URL(route.request().url()).searchParams.get('memory_type');
        return route.fulfill({json: {entries: deleted ? [] : [{id: 'fixture', memory_type: type, content, created_at: 1792108800,
          metadata: {source: 'fixture', evidence_ref: 'a'.repeat(64), evidence: {method: 'readback'}}}], total: 1}});
      });
      await page.goto(`${base}/memory`);
      await page.getByText('Verified outcome fixture', {exact: true}).waitFor();
      await page.getByRole('button', {name: 'episodic', exact: true}).click();
      await page.getByText('episodic', {exact: true}).last().waitFor();
      assert.equal((await page.locator('body').innerText()).includes('[object Object]'), false);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      const expectedTime = await page.evaluate(() => new Date(1792108800 * 1000).toLocaleTimeString());
      await page.getByText(expectedTime, {exact: true}).waitFor();
      await page.screenshot({path: path.join(__dirname, `../docs/artifacts/memory-${width}.png`), fullPage: true});
      await page.getByRole('button', {name: 'Correct memory', exact: true}).click();
      await page.getByRole('textbox', {name: 'Corrected content'}).fill('Owner corrected fixture');
      await page.getByRole('button', {name: 'Save correction'}).click();
      await page.getByText('Owner corrected fixture', {exact: true}).waitFor();
      assert.equal(corrected, true);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      page.once('dialog', dialog => dialog.accept());
      await page.getByRole('button', {name: 'Delete memory', exact: true}).click();
      await page.getByText('No episodic memory entries found', {exact: true}).waitFor();
      assert.equal(deleted, true);
      fail = true;
      await page.getByRole('button', {name: 'Refresh', exact: true}).click();
      await page.getByRole('alert').waitFor({timeout: 15000});
      assert.match(await page.getByRole('alert').innerText(), /Memory read failed/);
      await page.close();
      reports.push({width, tabs: 'PASS', timestamp: 'PASS', metadataRendering: 'PASS', errorState: 'PASS', overflow: 'PASS'});
    }
    console.log(JSON.stringify({reports, fixtureOnly: true}, null, 2));
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
