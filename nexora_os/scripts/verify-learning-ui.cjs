// Rendering/dispatch fixtures only; does not fetch or store knowledge in production.
const assert = require('node:assert/strict');
const path = require('node:path');
const os = require('node:os');
const {chromium} = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const base = process.env.AERIS_UI_URL || 'http://127.0.0.1:8000';
(async () => {
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  try {
    for (const width of [1440, 320]) {
      const page = await browser.newPage({viewport: {width, height: 1000}});
      let stored = false;
      await page.route('**/api/knowledge?*', route => route.fulfill({json: {concepts: stored ? [{id: 'source_fixture', label: 'Python tutorial', node_type: 'source_excerpt', metadata: {source: 'https://docs.python.org/3/tutorial/appetite.html'}}] : [], total: stored ? 1 : 0}}));
      await page.route('**/api/learning/sessions', route => route.fulfill({json: {sessions: [], total: stored ? 1 : 0, status: 'STORED_SOURCES'}}));
      await page.route('**/api/learning/internet', route => {
        assert.equal(route.request().postDataJSON().topic, 'Python tutorial');
        stored = true;
        return route.fulfill({json: {message: 'Source excerpt stored in semantic memory.', training_performed: false}});
      });
      await page.goto(base + '/learning');
      await page.getByLabel('Learning topic').fill('Python tutorial');
      await page.getByLabel('Source URL').fill('https://docs.python.org/3/tutorial/appetite.html');
      await page.getByRole('button', {name: 'Store Source', exact: true}).click();
      await page.getByText('Source excerpt stored in semantic memory.', {exact: true}).waitFor();
      await page.getByRole('link', {name: 'Source for Python tutorial'}).waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      assert.equal((await page.locator('body').innerText()).includes('[object Object]'), false);
      await page.screenshot({path: path.join(__dirname, `../docs/artifacts/learning-${width}.png`), fullPage: true});
      await page.close();
    }
    console.log(JSON.stringify({widths: [1440, 320], dispatch: 'PASS', sourceLink: 'PASS', overflow: 'PASS', fixtureOnly: true}));
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
