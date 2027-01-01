// Run from board/ with run_local.sh going: mkdir -p local/shots; node browser-tests/apps.js
// The Allow page and the setup page for each app: an app registers, a person signs in and presses Allow, and the browser is sent to that app with a code.
const { chromium } = require('playwright');
const crypto = require('crypto');
const BASE = 'http://127.0.0.1:8130/kalam/checklist';
const APPS = { Claude: 'https://claude.ai/api/mcp/auth_callback', ChatGPT: 'https://chatgpt.com/connector/oauth/aB3_x-9', Gemini: 'https://oauth-redirect.googleusercontent.com/r/user_bound_custom-mcp-52daa21e', Grok: 'https://grok.com/connectors-oauth-exchange-code/' };
// Gemini registers six addresses at once and asks for a secret
const twins = (address) => !address.includes('google') ? [address] : ['-sandbox', '-test', ''].flatMap((site) => ['r', 'a'].map((way) => address.replace('redirect.', `redirect${site}.`).replace('/r/', `/${way}/`)));
const register = (address) => fetch(`${BASE}/register`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ client_name: 'Claude', redirect_uris: twins(address), ...(address.includes('google') && { scope: 'board offline_access' }), grant_types: ['authorization_code', 'refresh_token'], response_types: ['code'], token_endpoint_auth_method: address.includes('google') ? 'client_secret_post' : 'none' }) });
const check = (ok, what) => { if (!ok) throw new Error(what); console.log('ok', what); };
(async () => {
  check((await register('https://evil.example/cb')).status === 400, 'a stranger is refused');
  const browser = await chromium.launch({ channel: 'chrome' });
  for (const [name, address] of Object.entries(APPS)) {
    const client = await (await register(address)).json();
    const secret = client.client_secret ? { client_secret: client.client_secret } : {};
    const verifier = crypto.randomBytes(32).toString('base64url');
    const query = new URLSearchParams({ response_type: 'code', client_id: client.client_id, redirect_uri: address, state: 's1', code_challenge: crypto.createHash('sha256').update(verifier).digest('base64url'), code_challenge_method: 'S256', resource: `${BASE}/mcp`, scope: name === 'Gemini' ? 'board offline_access' : 'board' });
    const context = await browser.newContext({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
    const page = await context.newPage();
    page.on('pageerror', (error) => console.log('ERR', error.message));
    let back;
    await context.route((url) => ['claude.ai', 'chatgpt.com', 'oauth-redirect.googleusercontent.com', 'grok.com'].includes(url.hostname), (route) => { back = route.request().url(); return route.fulfill({ body: 'back in the app' }); });
    await page.goto(`${BASE}/authorize?${query}`);
    const popup = page.waitForEvent('popup');
    await page.click('#in');
    const sign = await popup;
    
    await sign.waitForLoadState(); await sign.getByText('ali@example.com', { exact: true }).click();
    await page.waitForSelector('#ask:not([hidden])');
    const text = await page.locator('#place').textContent();
    check(text === `${name} (${new URL(address).hostname})`, `the page says ${text}`);
    await page.screenshot({ path: `local/shots/allow-${name}.png`, fullPage: true });
    await page.click('#allow');
    await page.waitForURL((url) => url.hostname === new URL(address).hostname);
    const code = new URL(back).searchParams.get('code');
    check(back.startsWith(address) && code, `${name} gets its code at its own address`);
    const keys = await (await fetch(`${BASE}/token`, { method: 'POST', body: new URLSearchParams({ grant_type: 'authorization_code', code, client_id: client.client_id, redirect_uri: address, code_verifier: verifier, ...secret }) })).json();
    const call = await fetch(`${BASE}/mcp`, { method: 'POST', headers: { Authorization: `Bearer ${keys.access_token}`, 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list', params: {} }) });
    check(call.status === 200 && (await call.text()).includes('read_board'), `${name}'s key opens the board`);
    const renewed = await fetch(`${BASE}/token`, { method: 'POST', body: new URLSearchParams({ grant_type: 'refresh_token', refresh_token: keys.refresh_token, client_id: client.client_id, ...secret }) });
    check(renewed.status === 200 && ((await renewed.json()).refresh_token === keys.refresh_token) === (name === 'Gemini'), `${name} can renew its key`);
    await context.close();
  }
  const page = await browser.newPage({ viewport: { width: 375, height: 812 }, deviceScaleFactor: 2 });
  await page.goto(`${BASE}/`);
  const popup = page.waitForEvent('popup');
  await page.click('#in');
  const sign = await popup;
  await sign.waitForLoadState(); await sign.getByText('ali@example.com', { exact: true }).click();
  await page.click('#take-part-open');
  await page.locator('summary', { hasText: 'Set it up by hand' }).click();
  await page.locator('h3', { hasText: 'ChatGPT, Gemini and Grok' }).scrollIntoViewIfNeeded();
  await page.locator('h3', { hasText: 'ChatGPT, Gemini and Grok' }).evaluate((title) => title.scrollIntoView());
  await page.mouse.wheel(0, -90);
  await page.waitForTimeout(400);
  await page.screenshot({ path: 'local/shots/setup.png' });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the setup page fits a phone');
  await browser.close();
})().catch((error) => { console.log('FAIL', error.message); process.exit(1); });
