// Interactive browser verification and optional footage capture for the five scenarios.
import {join, resolve} from 'node:path';
import {mkdirSync, writeFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const module = process.env.RELAY_PLAYWRIGHT;
const {chromium} = await import(module ? pathToFileURL(resolve(module)).href : 'playwright');
const capture = process.argv[2] ? resolve(process.argv[2]) : null;
const browser = await chromium.launch({headless:true, executablePath:process.env.RELAY_CHROMIUM || undefined});
const page = await browser.newPage({viewport:{width:1440,height:900}, deviceScaleFactor:1});
const base = process.env.RELAY_BROWSER_URL || 'http://127.0.0.1:8080';
const frames = [];
const captions = [];
const errors = [];
const started = performance.now();
const elapsed = () => (performance.now() - started) / 1000;
const cdp = capture ? await page.context().newCDPSession(page) : null;
page.on('pageerror', error => errors.push(error.message));

if (capture) {
  mkdirSync(capture,{recursive:true});
  cdp.on('Page.screencastFrame', data => {
    const file = join(capture,`frame-${String(frames.length).padStart(5,'0')}.jpg`);
    writeFileSync(file,Buffer.from(data.data,'base64'));
    frames.push({file,time:elapsed()});
    void cdp.send('Page.screencastFrameAck',{sessionId:data.sessionId}).catch(()=>{});
  });
  await cdp.send('Page.startScreencast',{format:'jpeg',quality:83,maxWidth:1440,maxHeight:900,everyNthFrame:1});
}

async function hold(text, seconds = 3) {
  if (!capture) return;
  captions.push({text,start:elapsed(),end:elapsed() + seconds});
  await page.waitForTimeout(seconds * 1000);
}

const button = name => page.getByRole('button',{name,exact:true});
const status = async name => {
  await page.locator('.head-case').getByText(name,{exact:true}).waitFor();
};
const tab = async name => {await button(name).click();};

async function login(name) {
  if (await button('Sign out').isVisible()) await button('Sign out').click();
  await button(name).click();
  await button('Sign out').waitFor();
}

async function scenario(name) {
  await button('Demo scenarios').click();
  await page.getByRole('heading',{name,exact:true}).waitFor();
  await page.locator('.scenario').filter({has:page.getByRole('heading',{name,exact:true})}).getByRole('button').click();
  await page.waitForURL(/#case\//);
  await button('Conversation').waitFor();
}

async function reply(text) {
  await page.getByLabel('Reply to this request').fill(text);
  await button('Send reply').click();
  await page.locator('.bubble p').filter({hasText:text}).last().waitFor();
}

async function note(action, label, value, submit) {
  await button(action).click();
  await page.getByLabel(label).fill(value);
  await button(submit).click();
  await page.locator('dialog').waitFor({state:'hidden'});
}

try {
  await page.goto(base);
  await login('Alex · requester');
  await hold('Relay takes an operational report from intake to verified outcome.',4);

  await scenario('Dashboard discrepancy');
  await status('Needs details');
  await hold('1 / Dashboard discrepancy: Relay asks for the date and the Finance total.');
  await reply('Date: 2026-06-15; Expected: Finance ledger shows 700');
  await status('Fix ready for review');
  await tab('Evidence');
  await page.getByText('Dashboard returns 800. Finance fixture expects 700.').waitFor();
  await hold('The simulated API returns 800. The ledger expects 700.');
  await tab('Delivery');
  await page.getByRole('heading',{name:'Local pull request'}).waitFor();
  await hold('A settlement-date edit passes all three checks and creates a local Git review.',4);
  await login('Dev · engineer');
  await tab('Delivery');
  await note('Accept patch','Review notes','The candidate reconciles the fixture and passes the regression checks.','Save review');
  await status('Awaiting validation');
  await login('Alex · requester');
  await note('Confirm outcome','What did you verify?','The candidate reconciles the daily total to 700.','Save validation');
  await status('Closed');
  await hold('Engineering accepts the patch. The requester verifies the result and closes the case.');

  await scenario('Agent productivity');
  await status('Needs details');
  await hold('2 / Agent productivity: Relay asks which task is slow and who is affected.');
  await reply('Problem: agents spend too long writing wrap-up notes; Users: collections agents; Baseline: 90 seconds median; Target: reduce median wrap-up time to 60 seconds; Constraint: agents must review all suggestions before saving');
  await status('Awaiting approval');
  await tab('Requirements');
  await hold('The PRD records the 90-second baseline, 60-second target and agent review requirement.',4);
  await login('Sam · lead');
  await tab('Requirements');
  await button('Approve this PRD').click();
  await button('Approve').click();
  await status('In delivery');
  await page.getByRole('heading',{name:'Build the approved pilot'}).waitFor();
  await hold('Lead approval creates engineering tasks tied to the exact PRD revision.',3.5);

  await login('Alex · requester');
  await scenario('After-hours call block');
  await status('Operational issue');
  await page.getByText('Classification history',{exact:true}).click();
  await tab('Evidence');
  await page.getByText('19:00 local · Call blocked').waitFor();
  await hold('3 / After-hours calls: the current policy confirms the 19:00 cutoff. Relay revises Bug to Operational issue.',4.5);

  await scenario('Conflicting requirements');
  await reply('Problem: reconciliation is manual; Users: finance analysts; Target: cut report prep time to 10 minutes; Visibility: all agents');
  await status('Awaiting approval');
  await login('Mira · stakeholder');
  await reply('Visibility: managers only');
  await status('Needs decision');
  await tab('Requirements');
  await page.getByText('Decision pending',{exact:true}).waitFor();
  await hold('4 / Stakeholder conflict: Relay preserves both proposals and pauses approval.',4);
  await login('Sam · lead');
  await tab('Requirements');
  const manager = page.locator('.card p').filter({hasText:'managers only'}).getByRole('button',{name:'Select'});
  await manager.click();
  await page.getByLabel('Why did you select this requirement?').fill('Restrict the pilot report to managers with an operational need.');
  await button('Save decision').click();
  await status('Awaiting approval');
  await page.getByRole('heading',{name:/PRD v2/}).waitFor();
  await hold('The lead records a rationale. PRD v2 reflects the decision and PRD v1 remains available.',4);

  await login('Alex · requester');
  await scenario('Failed fix recovery');
  await reply('Date: 2026-06-15; Expected: Finance net ledger shows 550');
  await status('Escalated');
  await tab('Evidence');
  const candidate = page.getByRole('heading',{name:'Candidate 2'});
  await candidate.waitFor();
  await candidate.evaluate(element=>element.scrollIntoView({block:'center'}));
  await hold('5 / Failed fix: two date hypotheses improve the result to 700, but Finance expects 550.',4);
  await tab('Delivery');
  await page.getByRole('heading',{name:'Engineering handoff'}).waitFor();
  await hold('The handoff preserves the failed checks and asks Engineering to inspect partial refunds.',4);
  await tab('Audit');
  await page.getByRole('heading',{name:'Activity history'}).waitFor();
  await hold('The audit trail records planner decisions, tool calls, test results and the handoff.',4);

  if (capture) {
    await cdp.send('Page.stopScreencast');
    writeFileSync(join(capture,'timeline.json'),JSON.stringify({frames,captions,end:elapsed()},null,2));
    await page.screenshot({path:join(capture,'desktop.png')});
  }
  await page.setViewportSize({width:390,height:844});
  await tab('Delivery');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth),true,'Mobile detail should fit the viewport');
  if (capture) await page.screenshot({path:join(capture,'mobile.png')});
  await page.reload();
  await status('Escalated');
  assert.deepEqual(errors,[]);
  console.log('Chromium verified all five scenarios, role switches, persistence and the mobile detail layout.');
} finally {
  await browser.close();
}
