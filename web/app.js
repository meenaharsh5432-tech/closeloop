const root = document.querySelector('#app');
const dialog = document.querySelector('#dialog');
const notice = document.querySelector('#notice');
const state = {session: {}, cases: [], detail: null, view: 'queue', tab: 'Conversation', scenarios: [], filter: 'All', search: '', metrics: null, knowledge: [], busy: false};

const titles = {collection: 'Dashboard discrepancy', product: 'Agent productivity', policy: 'After-hours call block', conflict: 'Conflicting requirements', refund: 'Failed fix recovery', whatsapp: 'WhatsApp not delivering', dialer: 'Slow dialer'};
const scenarioTags = {collection: 'Required 1 · Bug', product: 'Required 2 · Product', policy: 'Required 3 · Reclassify', conflict: 'Required 4 · Conflict', refund: 'Required 5 · Recovery', whatsapp: 'Extra · Bug', dialer: 'Extra · Performance'};
const labels = {problem: 'Business problem', audience: 'Affected users', outcome: 'Success measure', baseline: 'Baseline', constraint: 'Constraint', impact: 'Business impact', metric: 'Affected metric', period: 'Time window', expected: 'Expected behavior', actual: 'Observed behavior', scope: 'Environment or scope', visibility: 'Report visibility', delivery: 'Delivery method', interface: 'Workflow', proposal: 'Proposed approach', clarification: 'Reviewer clarification'};
const tabs = ['Conversation', 'Evidence', 'Requirements', 'Delivery', 'Audit'];
const terminal = ['Closed', 'Linked duplicate'];
const toolNames = {read_logs: 'Read logs', query_data: 'Query data', read_source: 'Read source', test_fix: 'Test a fix', give_up: 'Stop and hand off', fallback: 'Fallback'};
const tones = {'Escalated': 'red', 'Reopened': 'red', 'Needs decision': 'amber', 'Needs details': 'amber', 'Awaiting approval': 'amber', 'Closed': 'green', 'Fix ready for review': 'green', 'Awaiting validation': 'blue', 'In delivery': 'blue', 'Linked duplicate': 'blue'};
let noticeTimer;

const escape = (value = '') => String(value ?? '').replace(/[&<>"']/g, symbol => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[symbol]);
const localDate = value => value ? new Date(value).toLocaleString(undefined, {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}) : '';
const show = value => escape(typeof value === 'string' ? value : JSON.stringify(value));
const json = value => escape(JSON.stringify(value, null, 2));
const initials = name => name.split(' ').slice(0, 2).map(word => word[0]).join('');
const label = field => labels[field] || field;
const badge = (status, tone) => `<span class="badge ${tone ?? tones[status] ?? ''}">${escape(status)}</span>`;
const button = (name, action, classes = '', data = '') => `<button type="button" class="btn ${classes}" data-action="${action}" ${data}>${escape(name)}</button>`;
const list = items => `<ul class="list">${items.map(item => `<li>${escape(item)}</li>`).join('')}</ul>`;
const empty = (heading, hint) => `<div class="empty"><strong>${escape(heading)}</strong><span>${escape(hint)}</span></div>`;
const isRole = (...roles) => roles.includes(state.session.actor?.role);
const logo = '<svg class="mark" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9"/><path d="M23.5 13a8 8 0 1 0 .3 5M12.5 16l3.5 3.5 8-8"/></svg>';
const brand = `<a class="brand" href="#queue">${logo}Closeloop</a>`;

async function api(url, body) {
  const response = await fetch(url, body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const payload = await response.json();
  if (!response.ok) throw Object.assign(new Error(payload.error || 'The request failed.'), {status: response.status});
  return payload;
}

function alertUser(message) {
  clearTimeout(noticeTimer);
  notice.textContent = message;
  noticeTimer = setTimeout(() => { notice.textContent = ''; }, 6500);
}

async function establish() {
  state.session = await api('/api/session');
  if (state.session.actor) {
    await Promise.all([refreshCases(), api('/api/scenarios').then(data => { state.scenarios = data.scenarios; })]);
    await navigate();
  } else render();
}

async function refreshCases() {
  state.cases = (await api('/api/cases')).cases;
}

async function navigate() {
  if (!state.session.actor) return render();
  const target = location.hash.slice(1) || 'queue';
  if (target.startsWith('case/')) {
    const id = target.slice(5);
    if (state.detail?.case.id !== id) {
      state.detail = await api(`/api/cases/${encodeURIComponent(id)}`);
      state.tab = 'Conversation';
    }
    state.view = 'case';
  } else if (target === 'insights' && !isRole('requester')) {
    state.metrics = await api('/api/metrics');
    state.view = 'insights';
  } else if (target === 'knowledge') {
    state.knowledge = (await api('/api/knowledge')).items;
    state.view = 'knowledge';
  } else {
    state.view = target === 'scenarios' && state.scenarios.length ? 'scenarios' : 'queue';
  }
  render();
}

function login() {
  const roles = {requester: 'Reports problems, verifies outcomes', stakeholder: 'Adds requirements', engineer: 'Reviews fixes and tickets', lead: 'Approves and decides'};
  return `<main class="login"><section class="login-intro">${brand}
    <h1>From vague complaint<br>to verified outcome.</h1>
    <p>Closeloop asks what is missing, challenges assumptions, investigates bugs in a sandbox, drafts requirements and keeps following up until the requester confirms it is solved.</p>
    <ol class="login-flow"><li><b>Understand</b>Contextual questions, no fixed form</li><li><b>Investigate</b>Logs, data, source and tests</li><li><b>Decide</b>Humans approve every change</li><li><b>Close</b>Only the requester can close it</li></ol></section>
  <section class="login-form"><div class="login-box">
    ${state.session.demo ? `<h2>Choose a demo identity</h2><div class="demo-roles">${state.session.users.map(user => `<button type="button" class="persona" data-action="demo-login" data-id="${escape(user.id)}" aria-label="${escape(user.name.split(' ')[0] + ' · ' + user.role)}"><span class="avatar">${escape(initials(user.name))}</span><span><strong>${escape(user.name)}</strong><small class="role">${escape(user.role)} · ${escape(roles[user.role])}</small></span></button>`).join('')}</div><p class="or">or sign in</p>` : '<h2>Sign in to Closeloop</h2>'}
    <form id="login"><div><label for="user">Username</label><input id="user" name="user" autocomplete="username" required></div>
    <div><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required></div>
    <button class="btn primary" type="submit">Sign in</button></form></div></section></main>`;
}

function shell(body) {
  const {actor, model} = state.session;
  const nav = (view, text, icon) => `<button class="nav-item ${state.view === view ? 'active' : ''}" data-action="go" data-id="${view}"><span class="nav-icon" aria-hidden="true">${icon}</span><span>${text}</span></button>`;
  const recent = state.cases.slice(0, 6).map(item => `<button class="rail-case ${item.id === state.detail?.case.id && state.view === 'case' ? 'active' : ''}" data-action="open" data-id="${escape(item.id)}"><span class="case-dot ${tones[item.status] || ''}"></span><span>${escape(item.title)}</span></button>`).join('');
  const names = {queue: 'Requests', scenarios: 'Demo scenarios', insights: 'Insights', knowledge: 'Knowledge'};
  const crumb = state.view === 'case' ? `<a href="#queue">Requests</a> / <strong>${escape(state.detail.case.id)}</strong>` : `<strong>${names[state.view]}</strong>`;
  return `<div class="layout"><aside class="rail">${brand}<nav aria-label="Workspace">
    ${nav('queue', 'Requests', '▤')}${state.scenarios.length ? nav('scenarios', 'Demo scenarios', '▷') : ''}${isRole('requester') ? '' : nav('insights', 'Insights', '◫')}${nav('knowledge', 'Knowledge', '❖')}</nav>
    ${recent ? `<p class="nav-label">Recent</p><div class="rail-list">${recent}</div>` : ''}
    <div class="rail-bottom"><div class="identity"><span class="avatar">${escape(initials(actor.name))}</span><div><strong>${escape(actor.name)}</strong><small class="role">${escape(actor.role)}</small></div></div>${button('Sign out', 'logout', 'ghost')}</div></aside>
  <main class="main"><header class="top"><div class="crumb">${crumb}</div><div class="line"><span class="mode ${model ? 'on' : ''}">${model ? escape(model) : 'Offline mode · no API key'}</span>${button('Theme', 'theme', 'subtle')}</div></header><div class="content">${body}</div></main></div>`;
}

function filtered() {
  const views = {All: () => true, Open: item => !terminal.includes(item.status), 'Needs my role': item => item.followup?.role === state.session.actor.role && item.followup.count < 3};
  const term = state.search.toLowerCase();
  return state.cases.filter(views[state.filter]).filter(item => !term || (item.title + item.id).toLowerCase().includes(term));
}

function rows() {
  const items = filtered();
  return items.length ? items.map(item => `<button class="queue-row" data-action="open" data-id="${escape(item.id)}"><span><strong>${escape(item.title)}</strong><small class="mono">${escape(item.id)} · ${escape(localDate(item.updated))}</small></span><span class="kind">${escape(item.classification?.kind || 'Unclear')}</span><span>${badge(item.status)}</span></button>`).join('') : empty('No requests here', 'Create one, or open a demo scenario.');
}

function queue() {
  const open = state.cases.filter(item => !terminal.includes(item.status)).length;
  const mine = state.cases.filter(item => item.followup?.role === state.session.actor.role && item.followup.count < 3).length;
  const escalated = state.cases.filter(item => item.status === 'Escalated' || item.status === 'Reopened').length;
  const closed = state.cases.filter(item => item.status === 'Closed').length;
  const tile = (name, value) => `<div class="stat"><span>${name}</span><strong>${value}</strong></div>`;
  return `<section class="hero"><div><h1>What needs solving?</h1><p>Describe it in your own words. Closeloop gathers context, investigates and follows it to a verified outcome.</p></div>
  <form id="quick" class="quick"><label for="quick-text" class="sr-only">Describe a problem or request</label><input id="quick-text" name="text" required maxlength="3500" placeholder="e.g. Customers are not receiving WhatsApp messages"><button class="btn primary" type="submit">Submit</button></form></section>
  <div class="stats">${tile('Open', open)}${tile('Waiting on my role', mine)}${tile('Escalated or reopened', escalated)}${tile('Closed', closed)}</div>
  <div class="section-head"><h2>Request queue</h2><div class="line"><input id="search" type="search" placeholder="Search requests" aria-label="Search requests" value="${escape(state.search)}"><div class="segmented" role="group" aria-label="View">${['All', 'Open', 'Needs my role'].map(value => `<button type="button" data-action="filter" data-id="${value}" aria-pressed="${state.filter === value}">${value}</button>`).join('')}</div>${button('+ New request', 'create', 'primary')}</div></div>
  <section class="queue" aria-label="Request queue"><div class="queue-head"><span>Request</span><span>Classification</span><span>Status</span></div><div id="rows">${rows()}</div></section>`;
}

function scenarios() {
  return `<div class="head-case"><h1>Demo scenarios</h1><p class="muted">The five scenarios from the assignment, plus two more. Each opens a real request that runs through the same engine as free-text intake.</p></div>
  <div class="scenario-grid">${state.scenarios.map(item => `<article class="scenario"><span class="tag">${escape(scenarioTags[item.id])}</span><h3>${escape(titles[item.id])}</h3><p>${escape(item.description)}</p>${button('Open scenario', 'scenario', '', `data-id="${escape(item.id)}"`)}</article>`).join('')}</div>`;
}

function bars(title, data) {
  const entries = Object.entries(data).sort((a, b) => b[1] - a[1]);
  const peak = Math.max(1, ...entries.map(entry => entry[1]));
  return `<section class="panel panel-pad"><h3>${escape(title)}</h3>${entries.length ? `<ul class="bars">${entries.map(([name, value]) => `<li title="${escape(name)}: ${value}"><span>${escape(name)}</span><svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><rect class="track" width="100" height="10" rx="2"/><rect class="fill" width="${(value / peak * 100).toFixed(1)}" height="10" rx="2"/></svg><b>${value}</b></li>`).join('')}</ul>` : '<p class="muted">No data yet.</p>'}</section>`;
}

function insights() {
  const data = state.metrics;
  const tile = (name, value, note = '') => `<div class="stat"><span>${name}</span><strong>${escape(value)}</strong>${note ? `<small>${escape(note)}</small>` : ''}</div>`;
  const {tiles, quality, cost} = data;
  return `<div class="section-head"><div><h1>Insights</h1><p class="muted">Computed from stored requests and the audit trail.</p></div>${state.session.demo ? button('Run follow-ups now', 'tick') : ''}</div>
  <div class="stats">${tile('Requests', tiles.requests)}${tile('Fixes drafted for review', tiles.fixes_drafted)}${tile('Escalations', tiles.escalated)}${tile('Outcomes accepted / rejected', `${tiles.outcomes_accepted} / ${tiles.outcomes_rejected}`)}</div>
  <h2>AI quality</h2><div class="stats">${tile('Classification corrections', quality.classification_corrections, `${Math.round(quality.correction_rate * 100)}% of classified requests`)}${tile('Fix attempts passing', `${quality.fix_attempts_passing} / ${quality.fix_attempts}`)}${tile('Model fallbacks', quality.model_fallbacks)}${tile('Conflicts caught', quality.conflicts, `${quality.followups} follow-ups sent`)}</div>
  <h2>Latency and cost</h2><div class="stats">${tile('Planner calls', cost.planner_calls)}${tile('Latency p50 / p95', `${cost.p50_ms} / ${cost.p95_ms} ms`)}${tile('Tokens used', cost.tokens)}${tile('Estimated cost', cost.estimated_cost, 'Offline and free tiers cost 0')}</div>
  <div class="split">${bars('Requests by status', data.status)}${bars('Requests by classification', data.classification)}${bars('Planner mode', data.planner_modes)}</div>`;
}

function knowledge() {
  return `<div class="head-case"><h1>Knowledge</h1><p class="muted">What Closeloop may cite. Superseded entries are shown here for audit and are never used in decisions.</p></div>
  <div class="scenario-grid">${state.knowledge.map(item => `<article class="scenario ${item.status === 'superseded' ? 'old' : ''}"><span class="tag">${escape(item.id)}${item.version ? ` · v${escape(item.version)}` : ''}</span><h3>${escape(item.title)}</h3><p>${escape(item.summary)}</p>${badge(item.status, item.status === 'superseded' ? 'red' : 'green')}</article>`).join('')}</div>`;
}

function stepper(item) {
  const product = ['New feature', 'Enhancement'].includes(item.classification?.kind);
  const steps = ['Understand', product ? 'Define' : 'Investigate', product ? 'Approve' : 'Review', product ? 'Deliver' : 'Release', 'Validate', 'Closed'];
  const position = {'Needs details': 0, 'Needs decision': 1, 'Escalated': 1, 'Reopened': 1, 'Awaiting approval': 2, 'Fix ready for review': 2, 'In delivery': 3, 'Awaiting validation': 4, 'Closed': 6, 'Linked duplicate': 1}[item.status] ?? 0;
  return `<ol class="stepper" aria-label="Progress">${steps.map((step, index) => `<li class="${index < position ? 'done' : index === position ? 'current' : ''} ${index === position && ['Escalated', 'Reopened'].includes(item.status) ? 'stuck' : ''}" ${index === position ? 'aria-current="step"' : ''}><span>${index < position ? '✓' : index + 1}</span>${step}</li>`).join('')}</ol>`;
}

function conversation(item) {
  return `<div class="conversation" id="conversation">${item.messages.map(message => `<article class="message ${message.role === 'agent' ? 'agent' : ''}"><span class="avatar" aria-hidden="true">${message.role === 'agent' ? 'AI' : escape(initials(message.name))}</span><div class="bubble"><strong>${escape(message.name)}</strong> <small><span class="role">${escape(message.role)}</span> · ${escape(localDate(message.time))}</small><p>${escape(message.text)}</p></div></article>`).join('')}</div>
  <form id="message-form" class="composer"><div><label for="reply">Reply to this request</label><textarea id="reply" name="text" required maxlength="3500" placeholder="Add a detail, decision, or example… plain sentences are fine"></textarea></div><button class="btn primary" type="submit">Send reply</button></form>`;
}

function checks(values) {
  return `<ul class="checks">${values.map(check => `<li><span><i class="${check.passed ? 'pass' : 'fail'}">${check.passed ? '✓' : '✕'}</i> ${escape(check.name)}</span><span class="${check.passed ? 'pass' : 'fail'}">${check.passed ? 'Passed' : 'Failed'} · got ${show(check.actual)}, expected ${show(check.expected)}</span></li>`).join('')}</ul>`;
}

const diffView = diff => `<pre class="diff">${diff.split('\n').map(line => `<span class="${line.startsWith('+') ? 'add' : line.startsWith('-') ? 'remove' : ''}">${escape(line)}</span>`).join('\n')}</pre>`;

function evidence(item) {
  const policy = item.policy ? `<article class="card"><h3>${escape(item.policy.policy.title)} ${escape(item.policy.policy.version)}</h3><p>${escape(item.policy.policy.summary)}</p>${list(item.policy.probe.map(row => `${row.time} local · ${row.allowed ? 'Call allowed' : 'Call blocked'}`))}</article>` : '';
  const runs = item.investigations.map(run => `<div class="section-head"><h3>Agent trace</h3><small>Driver: ${escape(run.driver)} · ${escape(run.latency_ms)} ms · ${escape(run.tokens)} tokens</small></div>
    <ol class="trace">${run.trace.map(step => `<li class="${step.tool}"><strong>${escape(toolNames[step.tool] || step.tool)}</strong><span>${escape(step.summary)}</span>${step.thought ? `<small>Why: ${escape(step.thought)}</small>` : ''}</li>`).join('')}</ol>
    <h3>Collected evidence</h3>${run.evidence.map(entry => `<article class="card"><p><strong>${escape(toolNames[entry.tool] || entry.tool)}</strong> ${escape(entry.summary)}</p><details><summary>Tool result</summary><pre>${entry.tool === 'read_logs' ? escape(entry.data.join('\n')) : entry.tool === 'read_source' ? escape(entry.data.source) : json(entry.data)}</pre></details></article>`).join('')}
    <article class="card"><h3>Current code, before any change</h3>${checks(run.baseline)}</article>
    ${run.attempts.map((attempt, index) => `<article class="card"><h3>Candidate ${index + 1}</h3><p>${escape(attempt.hypothesis)}</p>${checks(attempt.checks)}${attempt.error ? `<p class="fail">${escape(attempt.error)}</p>` : ''}${attempt.diff ? `<details><summary>Candidate diff</summary>${diffView(attempt.diff)}</details>` : ''}</article>`).join('')}`).join('');
  const refs = item.references.map(ref => `<article class="card"><p><strong>${escape(ref.id)} · ${escape(ref.title)}</strong></p><p>${escape(ref.summary)}</p><small>${escape(ref.status)} · v${escape(ref.version)}</small></article>`).join('');
  return `<div class="panel-pad">${policy}${runs}${refs ? `<h3>Knowledge used</h3>${refs}` : ''}${policy || runs || refs ? '' : empty('No evidence yet', 'Logs, data, source and test results appear once Closeloop has enough to investigate.')}</div>`;
}

function prdDocument(item, prd) {
  const section = (title, values) => `## ${title}\n${values.map(value => `- ${value}`).join('\n') || '- None recorded'}\n`;
  return [`# PRD v${prd.version}: ${prd.title}`, `Request ${item.id} · ${item.approval?.version === prd.version ? 'Approved' : 'Not approved'}`, '',
    section('Problem', [prd.agreed.problem]), section('Affected users', [prd.agreed.audience]), section('Business impact', [prd.impact]),
    section('Success metric', [prd.agreed.outcome]), section('Agreed facts', Object.entries(prd.agreed).map(([key, value]) => `${label(key)}: ${value}`)),
    section('Proposed pilot', [prd.proposal]), section('Alternatives', prd.alternatives), section('Dependencies and existing capabilities', prd.dependencies),
    section('Acceptance criteria', prd.acceptance), section('Edge cases', prd.edges), section('Open questions', prd.unknowns), section('Out of scope', prd.out_of_scope),
    section('Recorded decisions', prd.decisions.map(entry => `${label(entry.field)}: ${entry.chosen} (${entry.by}: ${entry.reason})`))].join('\n');
}

function requirements(item) {
  const lead = isRole('lead');
  const conflicts = item.conflicts.map(conflict => `<article class="card conflict"><h3>${escape(label(conflict.field))}</h3><div class="options">${conflict.options.map((option, index) => `<div class="option"><p>${escape(option.value)}</p><small>Stated by ${escape(option.actor)}</small> ${lead && !conflict.resolution ? button('Select', 'resolve', '', `data-id="${escape(conflict.id)}" data-option="${index}"`) : ''}</div>`).join('')}</div>${conflict.resolution ? `<p><strong>Decision</strong> ${escape(conflict.resolution.chosen)} · ${escape(conflict.resolution.reason)}</p>` : badge('Decision pending', 'amber')}</article>`).join('');
  const records = [...item.prds].reverse().map((prd, index) => `<article class="card"><div class="section-head"><h3>PRD v${prd.version} ${index === 0 ? badge(item.approval?.version === prd.version ? 'Approved' : 'Current revision', 'green') : badge('Earlier revision', '')}</h3>${button('Download PRD', 'download-prd', 'subtle', `data-id="${prd.version}"`)}</div>
    <p><strong>Proposed pilot</strong> ${escape(prd.proposal)}</p><p><strong>Business impact</strong> ${escape(prd.impact)}</p><dl class="facts two">${Object.entries(prd.agreed).map(([field, value]) => `<div><dt>${escape(label(field))}</dt><dd>${escape(value)}</dd></div>`).join('')}</dl>
    <details ${index === 0 ? 'open' : ''}><summary>Acceptance criteria</summary>${list(prd.acceptance)}</details><details><summary>Alternatives and dependencies</summary>${list([...prd.alternatives, ...prd.dependencies])}</details><details><summary>Edge cases, open questions, out of scope</summary>${list([...prd.edges, ...prd.unknowns, ...prd.out_of_scope])}</details>
    ${index === 0 && lead && item.status === 'Awaiting approval' ? `<div class="line">${button('Approve this PRD', 'approve', 'primary', `data-id="${prd.version}"`)}${button('Request changes', 'revise')}</div>` : ''}</article>`).join('');
  return `<div class="panel-pad">${conflicts ? `<h3>Stakeholder decisions</h3>${conflicts}` : ''}${records}${conflicts || records ? '' : empty('No PRD yet', 'It appears once the problem, affected users and success measure are known.')}</div>`;
}

function delivery(item) {
  const engineer = isRole('engineer');
  const review = item.review ? `<article class="card"><h3>Local pull request</h3><p>${escape(item.review.title)} · ${badge(item.review.status, item.review.status === 'Accepted' ? 'green' : 'amber')}</p><p class="mono">${escape(item.review.branch)} → ${escape(item.review.base)} · ${escape(item.review.commit.slice(0, 10))}</p>
    ${checks(item.review.checks)}${diffView(item.review.diff)}<div class="line">${button('Download patch', 'patch')}
    ${engineer && item.status === 'Fix ready for review' ? button('Accept patch', 'review', 'primary', 'data-accept="true"') + button('Request changes', 'review', '', 'data-accept="false"') : ''}</div></article>` : '';
  const tickets = item.tickets.map(ticket => `<article class="card"><div class="section-head"><h3>${escape(ticket.title)}</h3>${badge(ticket.status, ticket.status === 'Blocked' ? 'red' : ticket.status === 'Done' ? 'green' : '')}</div><span class="mono">${escape(ticket.id)} · ${escape(ticket.owner)}</span><p>${escape(ticket.detail)}</p>${ticket.blocker ? `<p class="fail">Blocker · ${escape(ticket.blocker)}</p>` : ''}
    ${engineer && ticket.status !== 'Superseded' && ['In delivery', 'Escalated', 'Reopened'].includes(item.status) ? button('Update task', 'ticket', '', `data-id="${escape(ticket.id)}"`) : ''}</article>`).join('');
  const results = item.validation.map(result => `<article class="card"><h3>${result.accept ? 'Outcome accepted' : 'Outcome failed validation'}</h3><p>${escape(result.text)}</p></article>`).join('');
  return `<div class="panel-pad">${item.escalation ? `<article class="card alert"><h3>Engineering handoff</h3><p>${escape(item.escalation.reason)}</p></article>` : ''}${review}${tickets}${results}${review || tickets || item.escalation || results ? '' : empty('Nothing to deliver yet', 'Review and delivery tasks appear after investigation or approval.')}</div>`;
}

function audit(item) {
  const entries = [...state.detail.audit].reverse();
  const feedback = item.feedback.map(entry => `<article class="card"><p>${entry.correction ? `<strong>Correction: ${escape(entry.was)} → ${escape(entry.correction)}.</strong> ` : ''}${escape(entry.summary)}</p><small>${escape(entry.status)}</small> ${entry.status === 'pending' && isRole('lead') ? button('Publish to knowledge', 'review_feedback', 'subtle', `data-id="${escape(entry.id)}"`) : ''}</article>`).join('');
  return `<div class="panel-pad"><div class="section-head"><h3>Decision feedback</h3>${button('Add feedback', 'feedback')}</div>${feedback}<div class="section-head"><h3>Activity history</h3><small>${entries.length} events</small></div><ul class="audit">${entries.map(event => `<li><details><summary>${escape(event.action.replaceAll('.', ' · '))} <small>${escape(event.actor)} · ${escape(localDate(event.time))}</small></summary><pre>${json(event.detail)}</pre></details></li>`).join('')}</ul></div>`;
}

function caseView() {
  const item = state.detail.case;
  const current = {Conversation: conversation, Evidence: evidence, Requirements: requirements, Delivery: delivery, Audit: audit}[state.tab](item);
  const facts = Object.entries(item.facts).map(([field, entry]) => `<div><dt>${escape(label(field))}</dt><dd>${escape(entry.value)} <small>· ${escape(entry.actor)}</small></dd></div>`).join('');
  const validation = item.status === 'Awaiting validation' && item.owner === state.session.actor.id ? `<section class="panel panel-pad highlight"><h3>Verify the outcome</h3><p>Check the result against your original request.</p><div class="line">${button('Confirm outcome', 'validate', 'primary', 'data-accept="true"')}${button('Reopen', 'validate', '', 'data-accept="false"')}</div></section>` : '';
  const correctable = isRole('lead', 'engineer') && !terminal.includes(item.status);
  const counts = {Evidence: item.investigations.length + (item.policy ? 1 : 0), Requirements: item.prds.length + item.conflicts.filter(c => !c.resolution).length, Delivery: item.tickets.filter(t => t.status !== 'Superseded').length + (item.review ? 1 : 0)};
  return `<div class="head-case"><div class="line">${badge(item.status)}${badge(item.classification?.kind || 'Unclear', 'blue')}<span class="mono">${escape(item.id)}</span>${button('Refresh', 'refresh', 'subtle')}</div><h1>${escape(item.title)}</h1></div>
  ${stepper(item)}
  <div class="case-body"><section class="panel"><nav class="tabs" aria-label="Request sections">${tabs.map(tab => `<button class="tab ${tab === state.tab ? 'active' : ''}" data-action="tab" data-id="${tab}" aria-label="${tab}" ${tab === state.tab ? 'aria-current="page"' : ''}>${tab}${counts[tab] ? `<em>${counts[tab]}</em>` : ''}</button>`).join('')}</nav>${current}</section>
  <aside class="side">${validation}<section class="panel panel-pad"><h3>Why this classification</h3><p>${escape(item.classification?.reason)}</p>${item.duplicate ? `<p><a href="#case/${escape(item.duplicate.id)}">${escape(item.duplicate.id)}</a> · ${escape(state.detail.linked_status)}</p>` : ''}
    ${item.decisions.length > 1 ? `<details><summary>Classification history</summary>${list(item.decisions.map(decision => `${decision.kind} · ${decision.reason}`))}</details>` : ''}${correctable ? button('Correct the AI', 'correct', 'subtle') : ''}</section>
  ${item.challenges?.length ? `<section class="panel panel-pad"><h3>Assumptions to check</h3>${list(item.challenges.map(entry => entry.text))}</section>` : ''}
  ${item.questions.length || item.followup ? `<section class="panel panel-pad"><h3>Next action</h3>${item.questions.length ? list(item.questions.map(question => question.text)) : ''}${item.followup ? `<p>${escape(item.followup.note)}</p><small>Reminder · ${escape(localDate(item.followup.due))} · ${escape(item.followup.role)}</small>` : ''}</section>` : ''}
  <section class="panel panel-pad"><h3>Remembered context</h3><dl class="facts">${facts || '<div><dd class="muted">Waiting for details.</dd></div>'}</dl></section></aside></div>`;
}

function render() {
  const views = {queue, scenarios, insights, knowledge, case: caseView};
  root.innerHTML = state.session.actor ? shell(views[state.view]()) : login();
  const thread = document.querySelector('#conversation');
  if (thread) thread.scrollTop = thread.scrollHeight;
}

function promptForm(title, submit, body) {
  dialog.innerHTML = `<form id="action-form"><h2 id="dialog-title">${escape(title)}</h2>${body}<div class="line end">${button('Cancel', 'cancel')}<button class="btn primary" type="submit">${escape(submit)}</button></div></form>`;
  dialog.showModal();
  return new Promise(resolve => {
    dialog.querySelector('form').onsubmit = event => { event.preventDefault(); resolve(Object.fromEntries(new FormData(event.target))); dialog.close(); };
    dialog.onclose = () => resolve(null);
  });
}

const noteBox = (text, placeholder = '') => `<div><label for="action-note">${escape(text)}</label><textarea id="action-note" name="text" required maxlength="500" placeholder="${escape(placeholder)}"></textarea></div>`;

async function mutation(action, fields, tab = state.tab) {
  state.detail = await api(`/api/cases/${state.detail.case.id}/${action}`, {...fields, version: state.detail.case.version});
  await refreshCases();
  state.tab = tab;
  render();
}

async function create(fields) {
  state.detail = await api('/api/cases', fields);
  await refreshCases();
  state.tab = 'Conversation';
  state.view = 'case';
  location.hash = `case/${state.detail.case.id}`;
  render();
}

async function run(task, trigger) {
  if (state.busy) return;
  state.busy = true;
  document.body.classList.add('busy');
  if (trigger) trigger.disabled = true;
  try { await task(); }
  catch (error) {
    alertUser(error.message);
    if (error.status === 401) await establish();
  } finally { state.busy = false; document.body.classList.remove('busy'); if (trigger) trigger.disabled = false; }
}

function download(name, text) {
  const href = URL.createObjectURL(new Blob([text], {type: 'text/plain'}));
  const link = document.createElement('a');
  link.href = href;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem('closeloop-theme', theme); } catch {}
}

const actions = {
  go: el => { if (location.hash === `#${el.dataset.id}`) void navigate(); else location.hash = el.dataset.id; },
  open: el => { location.hash = `case/${el.dataset.id}`; },
  tab: el => { state.tab = el.dataset.id; render(); },
  filter: el => { state.filter = el.dataset.id; render(); },
  theme: () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'),
  'demo-login': async el => { await api('/api/session', {user: el.dataset.id, password: 'closeloop-demo'}); await establish(); },
  logout: async () => { await api('/api/logout', {}); state.detail = null; await establish(); },
  refresh: async () => { state.detail = await api(`/api/cases/${state.detail.case.id}`); await refreshCases(); render(); alertUser('Request refreshed.'); },
  tick: async () => { await api('/api/tick', {}); await refreshCases(); state.detail = null; await navigate(); alertUser('Due follow-ups were sent.'); },
  scenario: el => create({scenario: el.dataset.id}),
  create: async () => { const fields = await promptForm('New request', 'Submit request', '<div><label for="request-text">What is happening, or what would you like to change?</label><textarea id="request-text" name="text" required maxlength="3500" placeholder="Describe the problem in your own words…"></textarea></div>'); if (fields) await create(fields); },
  resolve: async el => { const note = await promptForm('Record stakeholder decision', 'Save decision', noteBox('Why did you select this requirement?')); if (note) await mutation('resolve', {...note, conflict: el.dataset.id, option: Number(el.dataset.option)}, 'Requirements'); },
  approve: async el => { const confirmation = await promptForm('Approve current PRD', 'Approve', '<p class="muted">Approval creates engineering tasks tied to this exact revision.</p>'); if (confirmation) await mutation('approve', {prd: Number(el.dataset.id)}, 'Delivery'); },
  revise: async () => { const note = await promptForm('Request PRD changes', 'Send', noteBox('What needs to change?')); if (note) await mutation('revise', note, 'Conversation'); },
  correct: async () => { const form = await promptForm('Correct the classification', 'Save correction', `<div><label for="kind">It is actually</label><select id="kind" name="kind">${['Bug', 'New feature', 'Enhancement', 'Operational issue'].map(kind => `<option>${kind}</option>`).join('')}</select></div>${noteBox('Why was the AI wrong?', 'This reason is reused for similar requests once reviewed by a lead.')}`); if (form) await mutation('correct', form, 'Audit'); },
  review: async el => { const note = await promptForm(el.dataset.accept === 'true' ? 'Accept patch' : 'Request changes', 'Save review', noteBox('Review notes')); if (note) await mutation('review', {...note, accept: el.dataset.accept === 'true', sha256: state.detail.case.review.sha256}, 'Delivery'); },
  validate: async el => { const note = await promptForm(el.dataset.accept === 'true' ? 'Confirm outcome' : 'Reopen request', 'Save validation', noteBox('What did you verify?')); if (note) await mutation('validate', {...note, accept: el.dataset.accept === 'true'}, 'Delivery'); },
  ticket: async el => { const form = await promptForm('Update engineering task', 'Save update', '<div><label for="task-status">Status</label><select id="task-status" name="status"><option>Ready</option><option>In progress</option><option>Blocked</option><option>Done</option></select></div><div><label for="blocker">Blocker details, if blocked</label><textarea id="blocker" name="text" maxlength="500"></textarea></div>'); if (form) await mutation('ticket', {...form, ticket: el.dataset.id}, 'Delivery'); },
  feedback: async () => { const note = await promptForm('Add decision feedback', 'Save feedback', noteBox('What should Closeloop learn from this case?')); if (note) await mutation('feedback', note, 'Audit'); },
  review_feedback: el => mutation('review_feedback', {feedback: el.dataset.id}, 'Audit'),
  patch: () => download(`${state.detail.case.id}.patch`, state.detail.case.review.diff),
  'download-prd': el => { const item = state.detail.case; download(`${item.id}-PRD-v${el.dataset.id}.md`, prdDocument(item, item.prds.find(prd => prd.version === Number(el.dataset.id)))); },
};

document.addEventListener('click', event => {
  const el = event.target.closest('[data-action]');
  if (!el) return;
  if (el.dataset.action === 'cancel') { dialog.close(); return; }
  if (actions[el.dataset.action]) void run(() => actions[el.dataset.action](el), el);
});
root.addEventListener('submit', event => {
  event.preventDefault();
  const fields = Object.fromEntries(new FormData(event.target));
  if (event.target.id === 'login') void run(async () => { await api('/api/session', fields); await establish(); }, event.submitter);
  if (event.target.id === 'message-form') void run(() => mutation('message', fields, 'Conversation'), event.submitter);
  if (event.target.id === 'quick') void run(() => create(fields), event.submitter);
});
root.addEventListener('input', event => {
  if (event.target.id === 'search') { state.search = event.target.value; document.querySelector('#rows').innerHTML = rows(); }
});
window.addEventListener('hashchange', () => void navigate().catch(error => { alertUser(error.message); location.hash = 'queue'; }));

let saved = null;
try { saved = localStorage.getItem('closeloop-theme'); } catch {}
setTheme(saved || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
void establish().catch(error => { root.innerHTML = '<main class="loading">Closeloop could not load.</main>'; alertUser(error.message); });
