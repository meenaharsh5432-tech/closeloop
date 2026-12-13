// Browser verification of the demonstration scenarios, with optional footage capture.
//   node tests/browser.mjs [capture-directory]
import {join, resolve} from 'node:path';
import {mkdirSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const module = process.env.CLOSELOOP_PLAYWRIGHT;
const playwright = await import(module ? pathToFileURL(resolve(module)).href : 'playwright');
const {chromium} = playwright.default ?? playwright;
const capture = process.argv[2] ? resolve(process.argv[2]) : null;
const browser = await chromium.launch({headless: true, channel: process.env.CLOSELOOP_CHANNEL || undefined, executablePath: process.env.CLOSELOOP_CHROMIUM || undefined});
const page = await browser.newPage({viewport: {width: 1440, height: 900}, colorScheme: 'light'});
const base = process.env.CLOSELOOP_BROWSER_URL || 'http://127.0.0.1:8080';
const frames = [];
const captions = [];
const errors = [];
const started = performance.now();
const elapsed = () => (performance.now() - started) / 1000;
const cdp = capture ? await page.context().newCDPSession(page) : null;
page.on('pageerror', error => errors.push(error.message));
page.on('console', message => { if (message.type() === 'error' && message.text().includes('Content Security Policy')) errors.push(message.text()); });

if (capture) {
  mkdirSync(capture, {recursive: true});
  cdp.on('Page.screencastFrame', data => {
    const file = join(capture, `frame-${String(frames.length).padStart(5, '0')}.jpg`);
    writeFileSync(file, Buffer.from(data.data, 'base64'));
    frames.push({file, time: elapsed()});
    void cdp.send('Page.screencastFrameAck', {sessionId: data.sessionId}).catch(() => {});
  });
  await cdp.send('Page.startScreencast', {format: 'jpeg', quality: 85, maxWidth: 1440, maxHeight: 900, everyNthFrame: 1});
}

async function shot(name) {
  if (capture) await page.screenshot({path: join(capture, `${name}.png`)});
}

async function hold(text, seconds = 4) {
  if (!capture) return;
  // Caption drawn inside the page so it is part of the footage.
  await page.evaluate(value => {
    let box = document.querySelector('#caption');
    if (!box) { box = document.createElement('div'); box.id = 'caption'; document.body.append(box); }
    Object.assign(box.style, {position: 'fixed', left: '50%', bottom: '18px', transform: 'translateX(-50%)', zIndex: 99, background: '#0b0c1af2', color: '#fff', padding: '13px 22px', borderRadius: '12px', font: '600 17px Segoe UI, sans-serif', maxWidth: '900px', textAlign: 'center'});
    box.textContent = value;
  }, text);
  captions.push({text, start: elapsed()});
  await page.waitForTimeout(seconds * 1000);
  await page.evaluate(() => document.querySelector('#caption')?.remove());
}

const button = name => page.getByRole('button', {name, exact: true});
const status = name => page.locator('.head-case .badge').getByText(name, {exact: true}).waitFor();
const tab = name => page.locator('.tab').filter({hasText: name}).click();
const nav = name => page.locator('.nav-item').filter({hasText: name}).click();

async function login(name) {
  if (await button('Sign out').isVisible()) await button('Sign out').click();
  await button(name).click();
  await button('Sign out').waitFor();
}

async function scenario(name) {
  await nav('Demo scenarios');
  await page.locator('.scenario').filter({has: page.getByRole('heading', {name, exact: true})}).getByRole('button').click();
  await page.waitForURL(/#case\//);
  await page.locator('.head-case').waitFor();
}

async function reply(text) {
  await page.getByLabel('Reply to this request').fill(text);
  await button('Send reply').click();
  await page.locator('.bubble p').filter({hasText: text}).last().waitFor({timeout: 60000});
}

async function note(action, label, value, submit) {
  await button(action).click();
  await page.getByLabel(label).fill(value);
  await page.locator('dialog').getByRole('button', {name: submit, exact: true}).click();
  await page.locator('dialog').waitFor({state: 'hidden'});
}

try {
  await page.goto(base);
  await page.locator('.login').waitFor();
  await shot('login');
  await hold('Closeloop: an AI product and engineering agent that takes a vague complaint to a verified outcome.', 5);
  await login('Alex · requester');
  await shot('queue');

  await scenario('Dashboard discrepancy');
  await status('Needs details');
  await hold('Scenario 1. Closeloop challenges the assumption and asks only for what is missing.', 5);
  await reply('Date: 2026-06-15; Expected: Finance ledger shows 700');
  await status('Fix ready for review');
  await tab('Evidence');
  await page.locator('.trace').waitFor();
  await shot('evidence');
  await hold('The agent trace: logs, live data, source code, then a tested fix.', 5);
  await tab('Delivery');
  await page.getByRole('heading', {name: 'Local pull request'}).waitFor();
  await hold('A real Git branch with the diff and passing checks. Nothing is deployed.', 4);
  await login('Dev · engineer');
  await tab('Delivery');
  await note('Accept patch', 'Review notes', 'Reconciles the ledger and passes regressions.', 'Save review');
  await status('Awaiting validation');
  await login('Alex · requester');
  await note('Confirm outcome', 'What did you verify?', 'The daily total is 700.', 'Save validation');
  await status('Closed');
  await shot('closed');
  await hold('Only the original requester can close the request.', 4);

  await scenario('Agent productivity');
  await status('Needs details');
  await hold('Scenario 2. "We need AI" is challenged before any solution is written.', 5);
  await reply('Problem: agents spend too long writing wrap-up notes; Users: collections agents; Baseline: 90 seconds median; Target: reduce median wrap-up time to 60 seconds; Constraint: agents must review all suggestions before saving');
  await status('Awaiting approval');
  await tab('Requirements');
  await shot('prd');
  await hold('A versioned PRD with alternatives, acceptance criteria and open questions.', 5);
  await login('Sam · lead');
  await tab('Requirements');
  await button('Approve this PRD').click();
  await page.locator('dialog').getByRole('button', {name: 'Approve', exact: true}).click();
  await status('In delivery');
  await hold('Lead approval creates engineering tickets tied to that exact revision.', 4);

  await login('Alex · requester');
  await scenario('After-hours call block');
  await status('Awaiting validation');
  await page.getByText('Classification history', {exact: true}).click();
  await tab('Evidence');
  await page.getByText('19:00 local · Call blocked').waitFor();
  await shot('policy');
  await hold('Scenario 3. First read as a bug, then corrected: the 7 PM block is a compliance policy.', 5);

  await scenario('Conflicting requirements');
  await reply('Problem: reconciliation is manual; Users: finance analysts; Target: cut report prep time to 10 minutes; Visibility: all agents');
  await status('Awaiting approval');
  await login('Mira · stakeholder');
  await reply('Visibility: managers only');
  await status('Needs decision');
  await tab('Requirements');
  await shot('conflict');
  await hold('Scenario 4. Both statements are kept with their authors. Nothing is overwritten.', 5);
  await login('Sam · lead');
  await tab('Requirements');
  await page.locator('.option').filter({hasText: 'managers only'}).getByRole('button', {name: 'Select'}).click();
  await page.getByLabel('Why did you select this requirement?').fill('Only managers have an operational need.');
  await button('Save decision').click();
  await status('Awaiting approval');
  await page.getByRole('heading', {name: /PRD v2/}).waitFor();
  await hold('The lead records a reason. PRD v2 is created and v1 stays visible.', 4);

  await login('Alex · requester');
  await scenario('Failed fix recovery');
  await reply('Date: 2026-06-15; Expected: Finance net ledger shows 550');
  await status('Escalated');
  await tab('Evidence');
  await page.getByRole('heading', {name: 'Candidate 2'}).evaluate(element => element.scrollIntoView({block: 'center'}));
  await shot('failed-fix');
  await hold('Scenario 5. Two hypotheses fail the refund check, so Closeloop stops guessing.', 5);
  await tab('Delivery');
  await page.getByRole('heading', {name: 'Engineering handoff'}).waitFor();
  await hold('It hands over the evidence, failed checks and the assumption to revisit.', 4);

  await scenario('WhatsApp not delivering');
  await reply('Date: 2026-06-15; Actual: customers receive nothing');
  await status('Fix ready for review');
  await tab('Evidence');
  await page.getByRole('heading', {name: 'Candidate 2'}).evaluate(element => element.scrollIntoView({block: 'center'}));
  await hold('Self-correction: the first fix fails 2 checks, the revised one passes all 5.', 5);

  await login('Sam · lead');
  await nav('Insights');
  await page.getByRole('heading', {name: 'AI quality'}).waitFor();
  await page.evaluate(() => scrollTo(0, 0));
  await shot('insights');
  await hold('Insights: outcomes, AI quality, latency and cost, computed from the audit trail.', 5);

  if (capture) {
    await cdp.send('Page.stopScreencast');
    writeFileSync(join(capture, 'timeline.json'), JSON.stringify({frames, captions, end: elapsed()}));
  }
  await button('Theme').click();
  await shot('insights-dark');
  await nav('Requests');
  await page.locator('.queue-row').first().click();
  await page.locator('.head-case').waitFor();
  await shot('case-dark');
  await page.setViewportSize({width: 390, height: 844});
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'Case view should fit a phone');
  await shot('mobile');
  await page.reload();
  await page.locator('.head-case').waitFor();
  assert.deepEqual(errors, []);
  console.log('Browser verified the scenarios, role switches, persistence, dark theme and the mobile layout.');
} finally {
  await browser.close();
}
