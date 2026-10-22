// UI fixtures only; real isolated Chrome export is covered by Python acceptance.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {createHash} = require('node:crypto');
const {chromium} = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
const base = process.env.AERIS_UI_URL || 'http://127.0.0.1:8000';
(async () => {
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  try {
    for (const width of [1440, 320]) {
      const page = await browser.newPage({viewport: {width, height: 1000}});
      let corrupt = false;
      let downloads = 0;
      page.on('download', () => downloads++);
      const content = JSON.stringify({version: 1, origin: 'https://example.org', content: 'Draft export fixture'});
      const observation = {ok: true, title: 'Draft fixture', origin: 'https://example.org', observation_id: 'observation_fixture', controls: [{id: 0, label: 'Draft', tag: 'textarea', protected: false}]};
      await page.route('**/api/browser/status', route => route.fulfill({json: {status: 'DISCOVERED', runtime_discovered: true, supported_actions: ['export'], sessions: [{session_id: 'fixture', goal_id: 'goal_fixture', origins: ['https://example.org'], state: 'OPEN'}]}}));
      await page.route('**/api/browser/sessions/fixture/actions', route => {
        const request = route.request().postDataJSON();
        if (request.action !== 'export') return route.fulfill({json: observation});
        assert.equal(request.text, 'Draft export fixture');
        return route.fulfill({json: {ok: true, verification: {verified: true, method: 'dom_value_readback_export'}, artifact: {filename: 'aeris-draft.json', content, sha256: corrupt ? '0'.repeat(64) : createHash('sha256').update(content).digest('hex')}}});
      });
      await page.goto(base + '/apps');
      await page.getByRole('button', {name: 'Inspect session', exact: true}).click();
      await page.getByRole('button', {name: 'Draft', exact: true}).click();
      await page.getByLabel('Draft value').fill('Draft export fixture');
      const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name: 'Export selected draft'}).click()]);
      assert.equal(download.suggestedFilename(), 'aeris-draft.json');
      assert.equal(JSON.parse(fs.readFileSync(await download.path(), 'utf8')).content, 'Draft export fixture');
      await page.getByRole('button', {name: 'Draft', exact: true}).click();
      corrupt = true;
      await page.getByRole('button', {name: 'Export selected draft'}).click();
      await page.getByRole('alert').getByText('Export checksum mismatch', {exact: true}).waitFor();
      assert.equal(downloads, 1);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
      await page.screenshot({path: path.join(__dirname, `../docs/artifacts/draft-export-${width}.png`), fullPage: true});
      await page.close();
    }
    console.log(JSON.stringify({widths: [1440, 320], downloadedReadback: 'PASS', checksumFailure: 'PASS', fixtureOnly: true}));
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
