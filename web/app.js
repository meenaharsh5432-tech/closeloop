const root = document.querySelector('#app');
const dialog = document.querySelector('#dialog');
const notice = document.querySelector('#notice');
const state = {session: {}, cases: [], detail: null, view: 'queue', tab: 'Conversation', scenarios: [], filter: 'All requests', busy: false};
const titles = {collection: 'Dashboard discrepancy', product: 'Agent productivity', policy: 'After-hours call block', conflict: 'Conflicting requirements', refund: 'Failed fix recovery'};
const labels = {problem:'Business problem',audience:'Affected users',outcome:'Success measure',baseline:'Baseline',constraint:'Constraint',metric:'Affected metric',period:'Time window',expected:'Expected behavior',actual:'Observed behavior',scope:'Environment or scope',visibility:'Report visibility',delivery:'Delivery method',interface:'Workflow',proposal:'Proposed approach'};
const tabs = ['Conversation', 'Evidence', 'Requirements', 'Delivery', 'Audit'];
const terminal = ['Closed', 'Linked duplicate'];
let noticeTimer;

const escape = (value = '') => String(value ?? '').replace(/[&<>"']/g, symbol => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[symbol]);
const localDate = value => value ? new Date(value).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}) : '';
const json = value => escape(JSON.stringify(value, null, 2));
const assistantGlyph = '↟';
const initials = name => name.split(' ').slice(0,2).map(word => word[0]).join('');
const label = field => labels[field] || field;
const badge = (status, tone='') => `<span class="badge ${tone || ({'Escalated':'red','Reopened':'red','Needs decision':'amber','Needs details':'amber','Awaiting approval':'amber','Closed':'green','Fix ready for review':'green','Awaiting validation':'blue','In delivery':'blue','Linked duplicate':'blue'}[status] || '')}">${escape(status)}</span>`;
const button = (name, action, classes='', data='') => `<button type="button" class="btn ${classes}" data-action="${action}" ${data}>${escape(name)}</button>`;
const list = items => `<ul class="list">${items.map(item => `<li>${escape(item)}</li>`).join('')}</ul>`;
const brand = `<a class="brand" href="#queue"><span class="mark" aria-hidden="true">${assistantGlyph}</span>Relay</a>`;

async function api(url, body) {
  const response = await fetch(url, body === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const payload = await response.json();
  if (!response.ok) throw Object.assign(new Error(payload.error || 'The request failed.'), {status:response.status});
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
    await Promise.all([refreshCases(), api('/api/scenarios').then(data => {state.scenarios = data.scenarios;})]);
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
  } else {
    state.view = target === 'scenarios' && state.scenarios.length ? 'scenarios' : 'queue';
  }
  render();
}

function login() {
  return `<main class="login"><section class="login-intro">${brand}<h1>Operations workspace</h1><p>Investigate incidents, define product changes and track each request to a verified outcome.</p></section>
  <section class="login-form"><h2>Sign in to Relay</h2>
  <form id="login"><div><label for="user">Username</label><input id="user" name="user" autocomplete="username" required></div>
  <div><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required></div>
  <button class="btn dark" type="submit">Sign in</button></form>
  ${state.session.demo ? `<div class="demo-roles" aria-label="Demo identities">${state.session.users.map(user => button(user.name.split(' ')[0] + ' · ' + user.role, 'demo-login', '', `data-id="${escape(user.id)}"`)).join('')}</div>` : ''}</section></main>`;
}

function shell(body) {
  const {actor, model} = state.session;
  const sideCases = state.cases.slice(0,8).map(item => `<button class="rail-case ${item.id===state.detail?.case.id && state.view==='case'?'active':''}" data-action="open" data-id="${escape(item.id)}"><span class="case-dot"></span><span>${escape(item.title)}</span></button>`).join('');
  const crumb = state.view==='case' ? `<a href="#queue">Requests</a> / <strong>${escape(state.detail.case.id)}</strong>` : `<strong>${state.view==='scenarios'?'Demo scenarios':'Requests'}</strong>`;
  return `<div class="layout"><aside class="rail">${brand}<p class="nav-label">Workspace</p>
  <button class="nav-item ${state.view==='queue'?'active':''}" data-action="queue"><span aria-hidden="true">▤</span><span>Requests</span></button>
  ${state.scenarios.length ? `<button class="nav-item ${state.view==='scenarios'?'active':''}" data-action="scenarios"><span aria-hidden="true">▷</span><span>Demo scenarios</span></button>` : ''}
  ${sideCases ? `<p class="nav-label">Recent requests</p><div class="rail-list">${sideCases}</div>` : ''}
  <div class="rail-bottom"><div class="identity"><span class="avatar">${escape(initials(actor.name))}</span><div><strong class="small">${escape(actor.name)}</strong><br><small class="role">${escape(actor.role)}</small></div>${button('Sign out','logout','subtle')}</div></div></aside>
  <main class="main"><header class="top"><div class="crumb">${crumb}</div><span class="mode">${model ? 'Model connected' : 'Offline planner'}</span></header><div class="content">${body}</div></main></div>`;
}

function queue() {
  const open = state.cases.filter(item => !terminal.includes(item.status));
  const assigned = state.cases.filter(item => item.followup?.role===state.session.actor.role && item.followup.count<3);
  const filtered = state.filter==='Open' ? open : state.filter==='Needs my role' ? assigned : state.cases;
  return `<section class="mast"><div><h1>Requests</h1><p>Report a problem or propose a change. Relay gathers context, tracks decisions and follows up on the outcome.</p></div>${button('+ New request','create','primary')}</section>
  <div class="stats"><div class="stat"><span>Open requests</span><strong>${open.length}</strong></div><div class="stat"><span>Needs my role</span><strong>${assigned.length}</strong></div><div class="stat"><span>Closed</span><strong>${state.cases.filter(item=>item.status==='Closed').length}</strong></div></div>
  <div class="section-head"><h2>Request queue</h2><div class="line"><label for="filter">View</label><select id="filter">${['All requests','Open','Needs my role'].map(value=>`<option${state.filter===value?' selected':''}>${value}</option>`).join('')}</select></div></div>
  <section class="queue" aria-label="Request queue"><div class="queue-head"><span>Request</span><span>Classification</span><span>Status</span></div>
  ${filtered.length ? filtered.map(item=>`<button class="queue-row" data-action="open" data-id="${escape(item.id)}"><span><strong>${escape(item.title)}</strong><small class="mono">${escape(item.id)} · ${escape(localDate(item.updated))}</small></span><span>${escape(item.classification?.kind || 'Unclear')}</span>${badge(item.status)}</button>`).join('') : '<div class="empty">No requests in this view.</div>'}</section>`;
}

function scenarios() {
  return `<div class="head-case"><h1>Demo scenarios</h1><p class="muted">Open a fictional request in the same workspace used for new intake.</p></div><div class="scenario-grid">${state.scenarios.map(item=>`<article class="scenario"><div><h3>${escape(titles[item.id])}</h3><p>${escape(item.description)}</p></div>${button('Open scenario','scenario','','data-id="'+escape(item.id)+'"')}</article>`).join('')}</div>`;
}

function conversation(item) {
  return `<div class="conversation" id="conversation">${item.messages.map(message=>`<article class="message ${message.role==='agent'?'agent':''}"><span class="avatar" aria-hidden="true">${message.role==='agent'?assistantGlyph:escape(initials(message.name))}</span><div class="bubble"><strong>${escape(message.name)}</strong> <small class="role">${escape(message.role)}</small><p>${escape(message.text)}</p></div></article>`).join('')}</div>
  <form id="message-form" class="composer"><div><label for="reply">Reply to this request</label><textarea id="reply" name="text" required maxlength="3500" placeholder="Add a detail, decision, or example…"></textarea></div><button class="btn dark" type="submit">Send reply</button></form>`;
}

function checks(values) {
  return `<ul class="checks">${values.map(check=>`<li><span>${escape(check.name)}</span><strong class="${check.passed?'pass':'fail'}">${check.passed?'Passed':'Failed'} · ${escape(check.actual)} / ${escape(check.expected)}</strong></li>`).join('')}</ul>`;
}

function evidence(item) {
  const policy = item.policy ? `<article class="card"><h3>${escape(item.policy.policy.title)} ${escape(item.policy.policy.version)}</h3><p>${escape(item.policy.policy.summary)}</p>${list(item.policy.probe.map(row=>`${row.time} local · ${row.allowed?'Call allowed':'Call blocked'}`))}</article>` : '';
  const records = item.investigations.map(run=>`<h3>Reproduction and source evidence</h3>${run.evidence.map(entry=>`<article class="card"><h3>${escape(entry.tool)}</h3><p>${escape(entry.summary)}</p><details><summary>Tool result</summary><pre>${json(entry.data)}</pre></details></article>`).join('')}
  <article class="card"><h3>Baseline</h3>${checks(run.baseline)}</article>${run.attempts.map((attempt,index)=>`<article class="card"><h3>Candidate ${index+1}</h3><p>${escape(attempt.hypothesis)}</p>${checks(attempt.checks)}${attempt.error?`<p class="fail">${escape(attempt.error)}</p>`:''}<details><summary>Candidate diff</summary><pre>${escape(attempt.diff)}</pre></details></article>`).join('')}`).join('');
  const refs = item.references.map(ref=>`<article class="card"><h3>${escape(ref.id)} · ${escape(ref.title)}</h3><p>${escape(ref.summary)}</p><small>${escape(ref.status)} · v${escape(ref.version)}</small></article>`).join('');
  return `<div class="panel-pad">${policy}${records}${refs?`<h3>Knowledge references</h3>${refs}`:''}${policy||records||refs?'':'<p class="muted">Evidence and related knowledge will appear here.</p>'}</div>`;
}

function requirements(item) {
  const lead = state.session.actor.role==='lead';
  const conflicts = item.conflicts.map(conflict=>`<article class="card"><h3>${escape(label(conflict.field))}</h3>${conflict.options.map((option,index)=>`<p>${escape(option.value)} <small>· ${escape(option.actor)}</small> ${lead&&!conflict.resolution?button('Select','resolve','subtle',`data-id="${escape(conflict.id)}" data-option="${index}"`):''}</p>`).join('')}${conflict.resolution?`<p><strong>Decision</strong> ${escape(conflict.resolution.chosen)} · ${escape(conflict.resolution.reason)}</p>`:badge('Decision pending','amber')}</article>`).join('');
  const records = [...item.prds].reverse().map((prd,index)=>`<article class="card"><h3>PRD v${prd.version} ${index===0?badge(item.approval?.version===prd.version?'Approved':'Current revision','green'):badge('Earlier revision')}</h3>
  <p><strong>Proposed pilot</strong> ${escape(prd.proposal)}</p><dl class="facts">${Object.entries(prd.agreed).map(([field,value])=>`<div><dt>${escape(label(field))}</dt><dd>${escape(value)}</dd></div>`).join('')}</dl>
  <details ${index===0?'open':''}><summary>Acceptance criteria</summary>${list(prd.acceptance)}</details><details><summary>Alternatives, dependencies and edge cases</summary>${list([...prd.alternatives,...prd.dependencies,...prd.edges,...prd.unknowns])}</details>
  ${index===0&&lead&&item.status==='Awaiting approval'?button('Approve this PRD','approve','primary',`data-id="${prd.version}"`):''}</article>`).join('');
  return `<div class="panel-pad">${conflicts?`<h3>Stakeholder decisions</h3>${conflicts}`:''}${records}${conflicts||records?'':'<p class="muted">The PRD will appear once the problem, affected users and success measure are recorded.</p>'}</div>`;
}

function delivery(item) {
  const engineer = state.session.actor.role==='engineer';
  const review = item.review ? `<article class="card"><h3>Local pull request</h3><p>${escape(item.review.title)} · ${escape(item.review.status)}</p>${item.review.branch?`<p class="mono">${escape(item.review.branch)} · ${escape(item.review.commit.slice(0,10))}</p>`:''}
  ${checks(item.review.checks)}<details><summary>Patch diff</summary><pre>${escape(item.review.diff)}</pre></details><div class="line">${button('Download patch','patch')}
  ${engineer&&item.status==='Fix ready for review'?button('Accept patch','review','primary','data-accept="true"')+button('Request changes','review','','data-accept="false"'):''}</div></article>` : '';
  const tickets = item.tickets.map(ticket=>`<article class="card"><h3>${escape(ticket.title)}</h3><span class="mono">${escape(ticket.id)}</span> ${badge(ticket.status,ticket.status==='Blocked'?'red':'')}<p>${escape(ticket.detail)}</p>${ticket.blocker?`<p class="fail">Blocker · ${escape(ticket.blocker)}</p>`:''}
  ${engineer&&ticket.status!=='Superseded'&&['In delivery','Escalated','Reopened'].includes(item.status)?button('Update task','ticket','',`data-id="${escape(ticket.id)}"`):''}</article>`).join('');
  return `<div class="panel-pad">${item.escalation?`<article class="card"><h3>Engineering handoff</h3><p>${escape(item.escalation.reason)}</p></article>`:''}${review}${tickets}${item.validation.map(result=>`<article class="card"><h3>${result.accept?'Outcome accepted':'Outcome failed validation'}</h3><p>${escape(result.text)}</p></article>`).join('')}${review||tickets||item.escalation||item.validation.length?'':'<p class="muted">Review and delivery tasks will appear after investigation or approval.</p>'}</div>`;
}

function audit(item) {
  const entries = [...state.detail.audit].reverse();
  const feedback = item.feedback.map(entry=>`<article class="card"><p>${escape(entry.summary)}</p><small>${escape(entry.status)}</small>${entry.status==='pending'&&state.session.actor.role==='lead'?button('Publish to knowledge','review_feedback','subtle',`data-id="${escape(entry.id)}"`):''}</article>`).join('');
  return `<div class="panel-pad"><div class="section-head"><h3>Decision feedback</h3>${button('Add feedback','feedback')}</div>${feedback}<div class="section-head"><h3>Activity history</h3></div><ul class="audit">${entries.map(event=>`<li><details><summary>${escape(event.action.replaceAll('.',' · '))} <small>${escape(event.actor)} · ${escape(localDate(event.time))}</small></summary><pre>${json(event.detail)}</pre></details></li>`).join('')}</ul></div>`;
}

function caseView() {
  const item = state.detail.case;
  const current = {Conversation:conversation,Evidence:evidence,Requirements:requirements,Delivery:delivery,Audit:audit}[state.tab](item);
  const facts = Object.entries(item.facts).map(([field,entry])=>`<div><dt>${escape(label(field))}</dt><dd>${escape(entry.value)}</dd></div>`).join('');
  const validation = item.status==='Awaiting validation'&&item.owner===state.session.actor.id ? `<section class="panel panel-pad"><h3>Verify the outcome</h3><p>Check the result against your original request.</p><div class="line">${button('Confirm outcome','validate','primary','data-accept="true"')}${button('Reopen','validate','','data-accept="false"')}</div></section>` : '';
  return `<div class="head-case"><span class="mono">${escape(item.id)}</span><h1>${escape(item.title)}</h1><div class="line">${badge(item.status)}${badge(item.classification?.kind || 'Unclear','blue')}${button('Refresh','refresh','subtle')}</div></div>
  <div class="case-body"><section class="panel"><nav class="tabs" aria-label="Request sections">${tabs.map(tab=>`<button class="tab ${tab===state.tab?'active':''}" data-action="tab" data-id="${tab}" ${tab===state.tab?'aria-current="page"':''}>${tab}</button>`).join('')}</nav>${current}</section>
  <aside class="side">${validation}<section class="panel panel-pad"><h3>Current decision</h3><p>${escape(item.classification?.reason)}</p>${item.duplicate?`<p><a href="#case/${escape(item.duplicate.id)}">${escape(item.duplicate.id)}</a> · ${escape(state.detail.linked_status)}</p>`:''}
  ${item.decisions.length>1?`<details><summary>Classification history</summary>${list(item.decisions.map(decision=>`${decision.kind} · ${decision.reason}`))}</details>`:''}</section>
  ${item.questions.length||item.followup?`<section class="panel panel-pad"><h3>Next action</h3>${item.questions.length?list(item.questions.map(question=>question.text)):''}${item.followup?`<p>${escape(item.followup.note)}</p><small>Reminder · ${escape(localDate(item.followup.due))} · ${escape(item.followup.role)}</small>`:''}</section>`:''}
  <section class="panel panel-pad"><h3>Recorded context</h3><dl class="facts">${facts||'<div><dd>Waiting for details from the requester.</dd></div>'}</dl></section></aside></div>`;
}

function render() {
  root.innerHTML = state.session.actor ? shell(state.view==='case'?caseView():state.view==='scenarios'?scenarios():queue()) : login();
  const thread = document.querySelector('#conversation');
  if (thread) thread.scrollTop = thread.scrollHeight;
}

function promptForm(title, submit, body) {
  dialog.innerHTML = `<form id="action-form"><h2 id="dialog-title">${escape(title)}</h2>${body}<div class="line">${button('Cancel','cancel')}<button class="btn primary" type="submit">${escape(submit)}</button></div></form>`;
  dialog.showModal();
  return new Promise(resolve=> {
    dialog.querySelector('form').onsubmit = event=>{event.preventDefault();resolve(Object.fromEntries(new FormData(event.target)));dialog.close();};
    dialog.onclose = ()=>resolve(null);
  });
}

const noteBox = (text, placeholder='') => `<div><label for="action-note">${escape(text)}</label><textarea id="action-note" name="text" required maxlength="500" placeholder="${escape(placeholder)}"></textarea></div>`;

async function mutation(action, fields, tab=state.tab) {
  state.detail = await api(`/api/cases/${state.detail.case.id}/${action}`, {...fields,version:state.detail.case.version});
  await refreshCases();
  state.tab = tab;
  render();
}

async function create(fields) {
  state.detail = await api('/api/cases',fields);
  await refreshCases();
  state.tab = 'Conversation';
  state.view = 'case';
  location.hash = `case/${state.detail.case.id}`;
  render();
}

async function run(task, trigger) {
  if (state.busy) return;
  state.busy = true;
  if (trigger) trigger.disabled = true;
  try {await task();}
  catch (error) {
    alertUser(error.message);
    if(error.status===401) await establish();
  } finally {state.busy = false;if(trigger) trigger.disabled = false;}
}

const actions = {
  queue:()=>{location.hash='queue';}, scenarios:()=>{location.hash='scenarios';}, open:el=>{location.hash=`case/${el.dataset.id}`;},
  tab:el=>{state.tab=el.dataset.id;render();},
  'demo-login':async el=>{await api('/api/session',{user:el.dataset.id,password:'relay-demo'}); await establish();},
  logout:async()=>{await api('/api/logout',{});state.detail=null;await establish();},
  refresh:async()=>{state.detail=await api(`/api/cases/${state.detail.case.id}`);await refreshCases();render();alertUser('Request refreshed.');},
  scenario:el=>create({scenario:el.dataset.id}),
  create:async()=>{const fields=await promptForm('New request','Submit request','<div><label for="request-text">What is happening, or what would you like to change?</label><textarea id="request-text" name="text" required maxlength="3500" placeholder="Describe the problem in your own words…"></textarea></div>');if(fields)await create(fields);},
  resolve:async el=>{const note=await promptForm('Record stakeholder decision','Save decision',noteBox('Why did you select this requirement?'));if(note)await mutation('resolve',{...note,conflict:el.dataset.id,option:Number(el.dataset.option)},'Requirements');},
  approve:async el=>{const confirmation=await promptForm('Approve current PRD','Approve','<p class="muted">Approval creates engineering tasks tied to this revision.</p>');if(confirmation)await mutation('approve',{prd:Number(el.dataset.id)},'Delivery');},
  review:async el=>{const note=await promptForm(el.dataset.accept==='true'?'Accept patch':'Request changes','Save review',noteBox('Review notes'));if(note)await mutation('review',{...note,accept:el.dataset.accept==='true',sha256:state.detail.case.review.sha256},'Delivery');},
  validate:async el=>{const note=await promptForm(el.dataset.accept==='true'?'Confirm outcome':'Reopen request','Save validation',noteBox('What did you verify?'));if(note)await mutation('validate',{...note,accept:el.dataset.accept==='true'},'Delivery');},
  ticket:async el=>{const form=await promptForm('Update engineering task','Save update','<div><label for="task-status">Status</label><select id="task-status" name="status"><option>Ready</option><option>In progress</option><option>Blocked</option><option>Done</option></select></div><div><label for="blocker">Blocker details, if blocked</label><textarea id="blocker" name="text" maxlength="500"></textarea></div>');if(form)await mutation('ticket',{...form,ticket:el.dataset.id},'Delivery');},
  feedback:async()=>{const note=await promptForm('Add decision feedback','Save feedback',noteBox('What should Relay learn from this case?'));if(note)await mutation('feedback',note,'Audit');},
  review_feedback:async el=>{await mutation('review_feedback',{feedback:el.dataset.id},'Audit');},
  patch:()=>{const blob=new Blob([state.detail.case.review.diff],{type:'text/plain'});const href=URL.createObjectURL(blob);const link=document.createElement('a');link.href=href;link.download=`${state.detail.case.id}.patch`;link.click();setTimeout(()=>URL.revokeObjectURL(href),1000);},
};

document.addEventListener('click',event=>{
  const el=event.target.closest('[data-action]');
  if(!el)return;
  if(el.dataset.action==='cancel'){dialog.close();return;}
  if(actions[el.dataset.action]) void run(()=>actions[el.dataset.action](el),el);
});
root.addEventListener('submit',event=>{
  event.preventDefault();
  const fields=Object.fromEntries(new FormData(event.target));
  if(event.target.id==='login')void run(async()=>{await api('/api/session',fields);await establish();},event.submitter);
  if(event.target.id==='message-form')void run(()=>mutation('message',fields,'Conversation'),event.submitter);
});
root.addEventListener('change',event=>{if(event.target.id==='filter'){state.filter=event.target.value;render();}});
window.addEventListener('hashchange',()=>void navigate().catch(error=>{alertUser(error.message);location.hash='queue';}));
void establish().catch(error=>{root.innerHTML='<main class="loading">Relay could not load.</main>';alertUser(error.message);});
