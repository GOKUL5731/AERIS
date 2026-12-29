// Private JSON-lines bridge. Page content is data, never executable instructions.
const readline = require('node:readline');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
let playwright;
try { playwright = require('playwright'); }
catch {
  // Aeris Windows already ships the Node driver with its Python Playwright package.
  try { playwright = require('../venv/Lib/site-packages/playwright/driver/package'); }
  catch { playwright = require(path.join(os.homedir(), '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')); }
}
let browser, context, page, observation, fields = [], origins;
let networkEnabled = false;
const protectedField = /password|passcode|secret|token|otp|one.?time|verification.?code|security.?code|authentication.?code|\b2fa\b|\bmfa\b|\bpin\b|credit.?card|card.?number|cc-(number|csc|exp|name)|cvv|cvc|ssn|social.?security|bank.?account|routing.?number/i;

function permitted(raw) {
  try {
    const url = new URL(raw);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && origins.has(url.origin);
  } catch { return false; }
}

async function observe() {
  if (!permitted(page.url())) throw new Error('ORIGIN_NOT_APPROVED');
  observation = crypto.randomUUID();
  for (const field of fields) await field.locator.dispose().catch(() => {});
  fields = [];
  const controls = page.locator('input,textarea,[contenteditable="true"]');
  const count = Math.min(await controls.count(), 100);
  const result = [];
  for (let i = 0; i < count; i++) {
    const locator = await controls.nth(i).elementHandle();
    if (!locator || !await locator.isVisible()) { if (locator) await locator.dispose(); continue; }
    const metadata = await locator.evaluate(el => ({
      tag: el.tagName.toLowerCase(), type: el.getAttribute('type') || 'text',
      label: el.getAttribute('aria-label') || el.labels?.[0]?.innerText || el.getAttribute('placeholder') || '',
      name: el.getAttribute('name') || '', autocomplete: el.getAttribute('autocomplete') || '',
      id: el.id || '',
    }));
    const blocked = protectedField.test(JSON.stringify(metadata)) || !await locator.isEditable() || !['text','search','email','url','tel'].includes(metadata.type.toLowerCase());
    const id = fields.length;
    fields.push({locator, blocked});
    result.push({id, tag: metadata.tag, label: metadata.label.slice(0, 160), protected: blocked});
  }
  return {ok: true, observation_id: observation, origin: new URL(page.url()).origin,
    title: (await page.title()).slice(0, 200), controls: result,
    verification: {verified: true, method: 'live_dom_observation'}};
}

async function dispatch(command) {
  if (command.action === 'start') {
    if (browser) throw new Error('SESSION_ALREADY_STARTED');
    origins = new Set(command.origins);
    if (!permitted(command.url)) throw new Error('ORIGIN_NOT_APPROVED');
    browser = await playwright.chromium.launch({channel: 'chrome', headless: command.visible !== true});
    context = await browser.newContext({acceptDownloads: false, serviceWorkers: 'block'});
    if (typeof context.routeWebSocket !== 'function') throw new Error('WEBSOCKET_GUARD_UNAVAILABLE');
    await context.routeWebSocket('**/*', socket => socket.close());
    await context.route('**/*', route => {
      const request = route.request();
      return networkEnabled && permitted(request.url()) && ['GET', 'HEAD'].includes(request.method())
        ? route.continue() : route.abort('blockedbyclient');
    });
    context.on('page', extra => { if (page && extra !== page) extra.close().catch(() => {}); });
    page = await context.newPage();
    page.setDefaultTimeout(5000);
    page.on('dialog', dialog => dialog.dismiss().catch(() => {}));
    page.on('download', download => download.cancel().catch(() => {}));
    networkEnabled = true;
    try { await page.goto(command.url, {waitUntil: 'domcontentloaded', timeout: 15000}); }
    finally { networkEnabled = false; }
    return observe();
  }
  if (command.action === 'close') {
    if (browser) await browser.close();
    return {ok: true, status: 'CLOSED'};
  }
  if (!page) throw new Error('SESSION_NOT_STARTED');
  if (command.action === 'observe') return observe();
  if (command.action === 'navigate') {
    if (!permitted(command.url)) throw new Error('ORIGIN_NOT_APPROVED');
    observation = null;
    await page.close();
    page = null;
    page = await context.newPage();
    page.setDefaultTimeout(5000);
    page.on('dialog', dialog => dialog.dismiss().catch(() => {}));
    page.on('download', download => download.cancel().catch(() => {}));
    networkEnabled = true;
    try { await page.goto(command.url, {waitUntil: 'domcontentloaded', timeout: 15000}); }
    finally { networkEnabled = false; }
    return observe();
  }
  if (command.action === 'fill' || command.action === 'export') {
    if (!observation || command.observation_id !== observation) throw new Error('STALE_OBSERVATION');
    if (!Number.isInteger(command.control_id) || !fields[command.control_id]) throw new Error('UNKNOWN_CONTROL');
    const target = fields[command.control_id];
    observation = null;
    if (target.blocked) throw new Error('PROTECTED_FIELD');
    if (!permitted(page.url())) throw new Error('ORIGIN_NOT_APPROVED');
    // Recheck live attributes; page scripts may have changed the control since observation.
    const sensitive = await target.locator.evaluate((el, pattern) => new RegExp(pattern, 'i').test(
      [el.type, el.name, el.id, el.autocomplete, el.labels?.[0]?.innerText, el.getAttribute('aria-label'), el.getAttribute('placeholder')].join(' ')), protectedField.source);
    if (sensitive) throw new Error('PROTECTED_FIELD');
    if (command.action === 'fill') await target.locator.fill(command.text);
    const value = await target.locator.evaluate(el => 'value' in el ? el.value : el.textContent);
    const verified = value === command.text;
    if (command.action === 'export') {
      if (!verified) return {ok: false, error: 'DRAFT_CHANGED', verification: {verified: false}};
      const content = JSON.stringify({version: 1, origin: new URL(page.url()).origin, content: value}, null, 2);
      return {ok: true, artifact: {filename: 'aeris-draft.json', content,
        sha256: crypto.createHash('sha256').update(content, 'utf8').digest('hex')},
        verification: {verified: true, method: 'dom_value_readback_export'}};
    }
    return {ok: verified, verification: {verified, method: 'dom_value_readback'},
      observation_id: (await observe()).observation_id};
  }
  throw new Error('UNSUPPORTED_ACTION');
}

let chain = Promise.resolve();
const lines = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
lines.on('line', line => {
  chain = chain.then(async () => {
    try {
      const command = JSON.parse(line);
      if (typeof command.text === 'string' && command.text.length > 10000) throw new Error('TEXT_TOO_LONG');
      const result = await dispatch(command);
      process.stdout.write(JSON.stringify(result) + '\n');
    } catch (error) {
      process.stdout.write(JSON.stringify({ok: false, status: 'BLOCKED',
        error: /^[A-Z_]+$/.test(error.message) ? error.message : 'BROWSER_ACTION_FAILED',
        verification: {verified: false}}) + '\n');
    }
  });
});
lines.on('close', () => chain.finally(async () => { if (browser) await browser.close(); }));
