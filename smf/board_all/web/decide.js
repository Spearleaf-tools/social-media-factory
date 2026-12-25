/* What a person presses: every decision goes to the Factory, which saves it. Script review, Shoot day, History, the board's buttons, and
   live updates when a chat or tool logs something. Loaded after app.js and uses its helpers. */
const SCREENS = {};
const mine = new Set();                     // ledger events created from this tab (no "someone else did this" toast)
const itemCache = {};                       // client|id -> /api/item payload
const WHO = k => ({person: 'You', chat: AI() + ' in chat', tool: 'A tool', editor: 'Editor'}[k] || k);
const OP = {approve: 'approved', changes: 'sent back', recorded: 'marked filmed', made: 'switched how it\'s made', edit: 'edited', note: 'added a take note to', undo: 'undid a change on', added: 'added', detected: 'saw in the files:', ok: 'OK\'d to post', reopen: 'reopened', drop: 'took off the board:'};

async function api(path, body) {
  if (TOUR && body) throw new Error('nothing is changed during the tour');
  const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {})
    .catch(() => { throw new Error('the app did not answer. Is it still open?'); });
  const j = await r.json();
  if (!r.ok || j.error) throw new Error(j.error || r.status);
  return j;
}
function undoToast(msg, client, ev, saved = [{...ev, client}]) {        // `saved`: every line this one press saved, when it was for several brands
  const t = $('#toast');
  t.innerHTML = `<span>${esc(msg)}</span> <button type="button" class="btn sm" id="tUndo" style="margin-left:10px;background:transparent;color:inherit;border-color:currentColor">Undo</button>`;
  t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => t.hidden = true, 7000);
  $('#tUndo').onclick = async () => {
    t.hidden = true; let n = 0, why = '';
    try { for (const e of [...saved].reverse()) { const u = await api('api/undo', {client: e.client, event: e.id}); mine.add(u.id); n++; } } catch (e) { why = e.message; }
    await load(true); toast(!why ? 'Undone. It stays in History, crossed out.' : (n ? 'Only some of it was undone: ' : 'That was not undone: ') + why);
  };
}
async function act(client, op, ids, note, extra, msg, saved = []) {        // `saved` collects the lines of one press that goes to several brands, so its Undo undoes them all
  try {
    const ev = await api('api/action', {client, op, ids, note: note || '', ...(extra || {})});
    mine.add(ev.id); saved.push({...ev, client});
    ids.forEach(id => delete itemCache[client + '|' + id]);
    await load(true);
    undoToast(msg || `${op === 'made' ? 'Changed how it\'s made for' : OP[op][0].toUpperCase() + OP[op].slice(1)} ${ids.length} item${ids.length > 1 ? 's' : ''}.`, client, ev, saved);
    return ev;
  } catch (e) { if (!typing()) await load(true); toast((saved.length ? 'Some were saved, and History can undo them. The rest didn\'t save: ' : 'That didn\'t save: ') + e.message); }     // some of a batch may have been saved: show what stands
}
const askItem = (client, id) => api(`api/item?client=${encodeURIComponent(client)}&id=${encodeURIComponent(id)}`);
async function getItem(client, id) {
  const k = client + '|' + id;
  if (!itemCache[k]) itemCache[k] = await askItem(client, id);
  return itemCache[k];
}
// What a screen asked for comes back to the newest request only. An older one, for another brand or from before, is dropped.
const asking = {};
function askFor(screen, url, take, failed) {
  const me = asking[screen] = {};
  api(url).then(d => { if (asking[screen] !== me) return; take(d); if (location.hash === '#' + screen) render(); })
    .catch(e => { if (asking[screen] !== me) return; failed(); tryAgain(e); });
}
const ofKey = k => { const at = k.indexOf('|'); return [k.slice(0, at), k.slice(at + 1)]; };      // client|id, and an id can hold a | too
// There is news: the script or video on screen is asked for again before the page is drawn, and the rest when they are opened.
async function freshen() {
  try {
    const box = $('[data-rvfor],[data-shootfor],[data-fcfor]'), k = box && (box.dataset.rvfor || box.dataset.shootfor || box.dataset.fcfor);
    const now = k ? await askItem(...ofKey(k)).catch(() => null) : null;
    if (shootEdit || shootSaving) return;        // words typed on set meanwhile are in what is kept here, and not in this answer
    Object.keys(itemCache).forEach(x => delete itemCache[x]);
    if (now) itemCache[k] = now;
  } catch (_) {}
}

/* ---------- words typed on a page ----------
   They go with the fingerprint of the version they were typed over (`seen`). When the script was changed somewhere else
   meanwhile, nothing is saved over it: the newer version is shown, with the typed words kept beside it. */
const sameWords = (a, b) => (a || '').split(/\s+/).filter(Boolean).join(' ') === (b || '').split(/\s+/).filter(Boolean).join(' ');    // however the lines are broken
const kept = {};                            // client|id -> [words that could not be saved]
const keepWords = w => { const k = w.client + '|' + w.id; (kept[k] = kept[k] || []).push([w.visual, w.text].filter(Boolean).join('\n\n')); };
async function saveWords(w) {               // -> {digest}; when it throws, `newer` says the script was changed somewhere else
  try {
    const ev = await api('api/edit', {client: w.client, id: w.id, text: w.text, visual: w.visual, seen: w.seen});
    mine.add(ev.id); return ev;
  } catch (e) {
    const now = await askItem(w.client, w.id).catch(() => null);
    if (now && now.digest !== w.seen) {
      if (sameWords(now.script.text, w.text) && (w.visual === undefined || sameWords(now.script.visual, w.visual))) return now;     // it was saved; only the answer was lost
      e.newer = true; itemCache[w.client + '|' + w.id] = now;
    }
    throw e;
  }
}
const keptHTML = k => !kept[k] ? '' : `<div class="box keptbox"><b>Your words are not saved</b><p class="note-sm">They could not be saved over this script, so the version below is without them. Copy what you still want, and put it in.</p>
  <p class="cap">${esc(kept[k].join('\n\n'))}</p><div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn sm" type="button" data-kept-copy="${esc(k)}">Copy my words</button><button class="btn sm ghost" type="button" data-kept-done="${esc(k)}">I don't need them</button></div></div>`;
window.addEventListener('beforeunload', e => { if (srEdited || shootEdit || Object.keys(kept).length) e.preventDefault(); });      // the browser asks before it closes on them
/* ---------- approving from a list (Approve all, one board row) ----------
   Every title is on screen before anything is approved. A bare question (no words, no opening shot: its title is all there
   is) goes as `seen`: all of it was on screen. A script with words goes as `listed`: only its title was. Either way one that
   changed after the list was opened gets no yes. */
let pendingApprove = null;
async function readForApproval(list) {      // [{client, id, title?}]; title: the one on screen, when the caller shows one
  const got = await Promise.all(list.map(x => askItem(x.client, x.id)));
  return list.map((x, n) => ({client: x.client, id: x.id, title: got[n].title, digest: got[n].digest,
    bare: !got[n].script.text && !got[n].script.visual && (x.title === undefined || x.title === got[n].title)}));
}
async function sendApproval(rows, note) {
  const groups = {};
  rows.forEach(r => { const g = r.client + (r.bare ? '|title' : '|words'); (groups[g] = groups[g] || []).push(r); });
  const saved = []; let n = 0;
  for (const g of Object.values(groups)) {
    const extra = {[g[0].bare ? 'seen' : 'listed']: Object.fromEntries(g.map(r => [r.id, r.digest]))};
    n += g.length;
    if (!await act(g[0].client, 'approve', g.map(r => r.id), note, extra, `Approved ${n} item${n > 1 ? 's' : ''}.`, saved)) return false;
  }
  return true;
}
async function confirmApprove(list, note, then) {
  let rows;
  try { rows = await readForApproval(list); } catch (e) { toast('Nothing was approved: ' + e.message); return; }
  if (!rows.length) return;
  pendingApprove = {rows, note, then};
  let bar = $('#approvebar');
  if (!bar) { bar = document.createElement('div'); bar.id = 'approvebar'; bar.className = 'toast'; bar.style.cssText = 'border-radius:12px;max-height:70vh;overflow:auto;text-align:left'; document.body.appendChild(bar); }
  bar.innerHTML = `<b>${rows.length === 1 ? 'Approve this one?' : `Approve these ${rows.length}?`}</b><ol style="margin:8px 0;padding-left:22px">${rows.map(r => `<li>${esc(r.title)}</li>`).join('')}</ol><button type="button" class="btn sm" id="approveYes">${rows.length === 1 ? 'Approve' : `Approve all ${rows.length}`}</button> <button type="button" class="btn sm" id="approveNo">Cancel</button>`;
  bar.hidden = false;
}
const clientOf = key => SNAP.clients.find(c => c.key === key);
function itemsWhere(fn) {
  const out = [];
  inScope().forEach(c => c.batches.forEach(b => b.items.forEach(i => { if (fn(i, b)) out.push({...i, made: b.made, batch: b.batch, client: c.key}); })));
  return out;
}

/* ---------- script text helpers (one document, paragraphs or line by line) ---------- */
const paraSplit = t => (t || '').split(/\n\s*\n/).map(p => p.split('\n').map(l => l.trim()).filter(Boolean)).filter(p => p.length);
function docHTML(text, view, attrs, spans) {
  let k = 0;
  const line = l => spans ? `<span class="pl ${missed.has(k) ? 'missed' : ''}" data-k="${k++}">${esc(l)}</span>` : esc(l);
  return `<div ${attrs}>${paraSplit(text).map(p => view === 'line'
    ? p.map(l => `<p class="lineview">${line(l)}</p>`).join('') + '<div class="pgap"></div>'
    : `<p>${p.map(line).join(' ')}</p>`).join('')}</div>`;
}
// Every visible character in the editor, in order: its paragraphs, and text typed or pasted straight into it (a bare
// text node, bold or a span, a <br> line break). Refuses, rather than saves less than what is on screen.
function docText(el, view) {
  const paras = []; let cur = [], loose = '';
  const block = t => {
    t = t.trim(); if (!t) return;
    if (view === 'line') cur.push(t);
    else paras.push(t.split(/(?<=[.!?…]["”]?)\s+(?=["“A-Z0-9])/).join('\n'));
  };
  [...el.childNodes].forEach(ch => {
    if (ch.nodeType === 3) { loose += ch.textContent; return; }
    if (ch.nodeType !== 1) return;
    if (ch.nodeName === 'BR') { loose += '\n'; return; }
    if (!/^(P|DIV|LI|UL|OL|H[1-6]|BLOCKQUOTE|PRE)$/.test(ch.nodeName)) { loose += ch.innerText; return; }   // inline: part of the text around it
    block(loose); loose = '';
    if (ch.classList.contains('pgap')) { if (cur.length) paras.push(cur.join('\n')); cur = []; return; }
    block(ch.innerText);
  });
  block(loose);
  if (cur.length) paras.push(cur.join('\n'));
  const text = paras.join('\n\n'), words = s => s.split(/\s+/).filter(Boolean).join(' ');
  if (words(text) !== words(el.innerText)) throw new Error('the editor holds words this page could not read in order, so nothing was saved. Reload the script and edit it again');
  return text;
}
function madeBar(it) {
  const filmable = FILMABLE.includes(it.made);
  const shape = it.made === 'long' ? 'long' : 'short';
  const who = `data-made-client="${esc(it.client)}" data-made-id="${esc(it.id)}"`;   // the button acts on this script, wherever it is drawn
  const tag = `<span class="shape ${shape}" title="${shape === 'long' ? 'Horizontal, for YouTube' : 'Vertical, for phones'}"><i aria-hidden="true"></i>${shape === 'long' ? '16:9' : '9:16'}</span>`;
  if (filmable) return `<div class="mbbar">${mb(it.made)}${tag}<span class="d">${it.made === 'client' ? 'The client films this' : 'You film this on Shoot day'}.</span>${it.made === 'client' ? '</div>' : `<button class="btn sm ghost" type="button" data-made-switch="solo" ${who} style="margin-left:auto">Make AI video instead</button></div>`}`;
  if (it.made === 'solo') return `<div class="mbbar">${mb('solo')}${tag}<span class="d">Your AI avatar makes this one.</span><button class="btn sm ghost" type="button" data-made-switch="filmed" ${who} style="margin-left:auto">Film it instead</button></div>`;
  return `<div class="mbbar">${mb(it.made)}${tag}<span class="d">${esc(MADE_D[it.made] || '')}.</span></div>`;
}

/* ---------- Script review ---------- */
let srBatch = null, srView = 'para', srEdited = false;        // the screen itself is in review.js

/* ---------- Shoot day ---------- */
let shootMode = 'plan', shootCur = 0, splitPct = 34, fontPx = 24, sup = false, shootView = 'para';
const takes = {}, missed = new Set();        // takes by client|id; the lines marked belong to the script on the prompter, `onPrompter`
let onPrompter = null;
try { const v = +localStorage.getItem('mc-split'); if (v >= 20 && v <= 60) splitPct = v; } catch (_) {}
let planBrand = null, planLink = null;     // a ready-made shoot from a link, and whose it is
const shootClient = () => scope !== 'all' ? scope : planBrand ? planBrand
  : ((live().find(c => c.batches.some(b => FILMABLE.includes(b.made) && b.items.some(i => i.stage === 'approved'))) || SNAP.clients[0] || {}).key);
const toFilm = c => c.batches.reduce((a, b) => a + (FILMABLE.includes(b.made) ? b.items.filter(i => i.stage === 'approved').length : 0), 0);
function otherShoots(c) {                   // a shoot is one brand's: with every brand on, say whose this is and who else has some
  const others = scope === 'all' ? live().filter(x => x.key !== c.key && toFilm(x)) : [];
  return others.length ? `<div class="box" style="padding:14px 18px"><b>One brand at a time. This is ${esc(c.name)}.</b> Also ready to film: ${others.map(x => `<a href="#shoot" data-scope-go="${esc(x.key)}">${esc(x.name)}, ${toFilm(x)}</a>`).join(' · ')}</div>` : '';
}
// The shoot is what the person put on it here, or else the filming sheet their AI made for the next filming day.
const sheetOf = key => (clientOf(key) || {}).sheet || null, sheetMark = s => s ? s.day + ' ' + s.ids.join(',') : '';
function planIds() {
  const key = shootClient(), sheet = sheetOf(key); let ids = null, had = '';
  try { ids = JSON.parse(localStorage.getItem('mc-shoot-' + key)); had = localStorage.getItem('mc-sheet-' + key) || ''; } catch (_) {}
  if (!Array.isArray(ids)) ids = null;
  if (ids && sheet && had !== sheetMark(sheet)) { const ready = new Set(shootPool().map(i => i.id)); if (!ids.some(id => ready.has(id))) ids = null; }      // an old shoot, filmed by now
  return ids || (sheet ? sheet.ids : []);
}
function savePlan(ids) { const key = shootClient(); try { localStorage.setItem('mc-shoot-' + key, JSON.stringify(ids)); localStorage.setItem('mc-sheet-' + key, sheetMark(sheetOf(key))); } catch (_) {} }
function sheetNote(c, plan, byId) {         // which filming sheet this shoot is, or one that is ready to use instead
  const on = c.sheet ? c.sheet.ids.filter(id => byId[id]) : []; if (!on.length) return '';
  const day = new Date(c.sheet.day + 'T12:00:00').toLocaleDateString('en-US', {weekday: 'long', month: 'long', day: 'numeric'});
  return on.length === plan.length && on.every(id => plan.includes(id)) ? `<p class="note-sm">These are the scripts on your filming sheet for ${day}.</p>`
    : `<p class="note-sm">Your filming sheet for ${day} has ${on.length} script${on.length === 1 ? '' : 's'}. <button class="linkbtn" type="button" data-use-sheet>Use the sheet for this shoot</button></p>`;
}
function shootPool() {
  const c = clientOf(shootClient()); if (!c || !c.connected) return [];
  const out = [];
  c.batches.forEach(b => { if (FILMABLE.includes(b.made)) b.items.forEach(i => { if (i.stage === 'approved') out.push({...i, made: b.made, batch: b.batch, client: c.key}); }); });
  return out;
}
SCREENS.shoot = () => {
  if (planLink) {                           // a link that names no brand: the one its first script belongs to
    const ids = planLink; planLink = null;
    planBrand = (live().find(c => c.batches.some(b => b.items.some(i => i.id === ids[0]))) || {}).key || null;
    savePlan(ids);
  }
  const c = clientOf(shootClient());
  if (!c) return hero('Shoot day', 'No clients <em>yet</em>', `Ask ${esc(theAI())} to set one up.`);
  if (!c.connected) return notConnected(c);
  const pool = shootPool(), byId = Object.fromEntries(pool.map(i => [i.id, i]));
  const plan = planIds().filter(id => byId[id]);
  const head = `<div class="crumbs"><a href="#home">Home</a> / Shoot day</div><div class="eyebrow">${esc(c.name)} · ${new Date().toLocaleDateString('en-US', {weekday: 'long', month: 'long', day: 'numeric'})}</div>`;
  const tabs = `<div class="subnav-wrap"><nav class="subnav" aria-label="Shoot day views"><a href="#shoot" data-smode="plan" aria-current="${shootMode === 'plan' ? 'page' : 'false'}">Plan the shoot</a><a href="#shoot" data-smode="set" aria-current="${shootMode === 'set' ? 'page' : 'false'}">On set</a></nav></div>`;
  if (!pool.length && !plan.length) return `<section class="hero"><div class="hero-in"><div>${head}<h1>Nothing approved <em>to film</em> yet</h1><p class="sub">Scripts you film land here once you approve them in Script review.</p></div></div></section>${tabs}<div class="wrap">${otherShoots(c)}${srQueue().length ? '<a class="btn ink" href="#scripts" style="align-self:flex-start">Go to Script review</a>' : emptyHTML('No scripts to film yet', 'Your AI writes the ones you like, and you approve them. Then you choose here which to film, and in what order.', SNAP.asks.scripts)}</div>`;
  const items = plan.map(id => byId[id]);
  const mins = items.length * 8;
  const heroH = `<section class="hero"><div class="hero-in"><div>${head}<h1>${items.length ? `${items.length} script${items.length === 1 ? '' : 's'}, <em>about ${mins} minutes</em>` : `<em>${pool.length}</em> approved script${pool.length === 1 ? '' : 's'} ready to film`}</h1><p class="sub">${shootMode === 'plan' ? 'Only scripts you film land here. Add them, then set the order.' : 'Horizontal long-form first, then vertical shorts. Drag the divider to give the script more room.'}</p></div></div></section>`;
  if (shootMode === 'plan' || !items.length) {
    const rest = pool.filter(i => !plan.includes(i.id));
    return heroH + tabs + `<div class="wrap">${otherShoots(c)}<div class="split even">
      <section class="sec"><span class="label">Approved, not filmed yet · ${rest.length}</span><div class="box" style="padding:4px 18px">${rest.map(i => `<div class="planrow"><div><b>${esc(i.title)}</b><small>${esc(SNAP.made[i.made])} · ${esc(i.batch)}${i.updated ? ' · approved ' + esc(ago(i.updated)) : ''}</small></div><button class="btn sm" type="button" data-plan-add="${esc(i.id)}">Add</button></div>`).join('') || '<p class="lead" style="padding:14px 0">Everything approved is on this shoot.</p>'}</div></section>
      <section class="sec"><span class="label">This shoot · ${items.length}</span>${sheetNote(c, plan, byId)}<div class="box" style="padding:4px 18px">${items.map((i, n) => `<div class="planrow"><div style="display:grid;grid-template-columns:34px minmax(0,1fr);gap:10px;align-items:center"><span class="sq" style="width:34px;height:34px;font-size:12px;border-radius:8px">${String(n + 1).padStart(2, '0')}</span><div><b>${esc(i.title)}</b><small>${esc(SNAP.made[i.made])}</small></div></div><div class="ord"><button type="button" data-plan-mv="${n}:-1" aria-label="Move up">↑</button><button type="button" data-plan-mv="${n}:1" aria-label="Move down">↓</button><button type="button" data-plan-rm="${esc(i.id)}" aria-label="Remove">×</button></div></div>`).join('') || '<p class="lead" style="padding:14px 0">Nothing here yet. Press Add beside a script.</p>'}</div>
        ${items.length ? `<div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn" type="button" data-copy-all>Copy ${items.length === 1 ? 'the script' : `all ${items.length} scripts`}</button><button class="btn ink" type="button" data-smode="set">Go on set</button></div>` : ''}</section></div></div>`;
  }
  const order = [...items].sort((a, b) => (b.made === 'long') - (a.made === 'long'));
  if (shootCur >= order.length) shootCur = 0;
  const it = order[shootCur], k = it.client + '|' + it.id, data = itemCache[k];
  if (onPrompter !== k) { missed.clear(); onPrompter = k; }
  if (!data) getItem(it.client, it.id).then(render).catch(tryAgain);
  const s = data ? data.script : null, t = takes[k] || {n: 1, notes: []};
  return heroH + tabs + `<div class="wrap wide" style="max-width:1400px"><div class="onset" id="onset" style="grid-template-columns:${splitPct}% 14px minmax(0,1fr)">
    <div class="runlist"><span class="label" style="padding:0 2px 4px">Run order</span>${order.map((x, n) => `${n === 0 || order[n - 1].made !== x.made ? `<div class="group">${x.made === 'long' ? 'Horizontal · long-form, 16:9' : 'Vertical · shorts, 9:16'}</div>` : ''}<button type="button" class="rl ${n === shootCur ? 'now' : ''}" data-pick="${n}"><span class="sq">${String(n + 1).padStart(2, '0')}</span><span><b>${esc(x.title)}</b><small>${n === shootCur ? 'On the prompter now' : esc(x.batch)}${takes[x.client + '|' + x.id] ? ' · take ' + takes[x.client + '|' + x.id].n : ''}</small></span></button>`).join('')}
      <button class="btn sm ghost" type="button" data-smode="plan" style="align-self:flex-start;margin-top:4px">Add or reorder</button></div>
    <div class="handle" id="handle" role="separator" aria-orientation="vertical" aria-label="Resize the run order and script" aria-valuenow="${splitPct}" aria-valuemin="20" aria-valuemax="60" tabindex="0"></div>
    <section class="pane ${sup ? 'sup' : ''}" data-shootfor="${esc(k)}" data-shootdigest="${data ? esc(data.digest) : ''}">
      <div class="ptools"><div class="row" style="justify-content:space-between"><div><span class="fmt2">${String(shootCur + 1).padStart(2, '0')} of ${order.length}${s ? ' · ' + s.text.split(/\s+/).length + ' words' : ''}</span><h2 style="margin-top:4px">${esc(it.title)}</h2></div><span class="chip ${t.n > 1 ? 'or' : ''}" style="font-size:13px">Take ${t.n}</span></div>
        <div class="row"><button class="btn sm ink" type="button" data-copy-one>Copy for prompter</button><button class="btn sm" type="button" data-copy-all>Copy all ${order.length}</button>
          <span class="seg" role="group" aria-label="Text size"><button type="button" data-fs="-2" aria-label="Smaller text">A−</button><button type="button" data-fs="2" aria-label="Bigger text">A+</button></span>
          <span class="seg" role="group" aria-label="Layout"><button type="button" data-sview="para" aria-pressed="${shootView === 'para'}">Paragraphs</button><button type="button" data-sview="line" aria-pressed="${shootView === 'line'}">Line by line</button></span>
          <button class="fchip" type="button" data-sup aria-pressed="${sup}" style="margin-left:auto">Supervisor mode</button></div>
        ${sup ? '<p class="suphint">Follow along. Tap any line that was skipped or said wrong. It\'s logged against this take.</p>' : ''}</div>
      ${keptHTML(k)}${s && s.visual ? `<div class="showfirst"><span class="label">Show first, before you speak</span><p class="pl ${missed.has(-1) ? 'missed' : ''}" data-k="-1" ${sup ? '' : 'contenteditable="true" spellcheck="true" data-doc="shootvis"'}>${esc(s.visual)}</p></div>` : ''}
      ${s ? docHTML(s.text, shootView, `class="prompt ${sup ? '' : 'docbody'}" style="font-size:${fontPx}px" ${sup ? '' : 'contenteditable="true" spellcheck="true" data-doc="shoot"'}`, sup) : '<p class="lead" style="padding:24px">Loading the script…</p>'}
      ${t.notes.length ? `<div class="takenotes"><span class="label">Take notes</span>${t.notes.map(n => `<span>${esc(n)}</span>`).join('')}</div>` : ''}
      <div class="takebar"><span id="takeinfo"><b>Take ${t.n}</b>${missed.size ? ` · <span style="color:var(--orange);font-weight:700">${missed.size} flagged</span>` : ''}</span><span style="flex:1"></span>
        <button class="btn sm" type="button" data-take-again>Another take</button><button class="btn sm ink" type="button" data-take-good>Good take, next script</button></div>
    </section></div></div>`;
};
function shootOrder() { const pool = shootPool(), byId = Object.fromEntries(pool.map(i => [i.id, i])); return planIds().filter(id => byId[id]).map(id => byId[id]).sort((a, b) => (b.made === 'long') - (a.made === 'long')); }
function copyText(text, label, say = toast) {      // the one way anything is copied; `say` shows the message
  const ok = () => say(label);
  const fail = () => { const ta = document.createElement('textarea'); ta.value = text; const had = document.activeElement; ($('dialog[open]') || document.body).appendChild(ta); ta.select(); let d = false; try { d = document.execCommand('copy'); } catch (_) {} ta.remove(); if (had) had.focus(); say(d ? label : 'Copy was blocked. Select the text and press ⌘C.'); };
  try { navigator.clipboard.writeText(text).then(ok, fail); } catch (_) { fail(); }
}
/* What is typed on set saves itself. The words are taken as they are typed, with the script they are for, and are saved a moment
   later, or at once when anything draws the page again (render and load both ask for it). One save at a time, in order. */
let editTimer = null, shootEdit = null, shootSaving = null;
function queueShootEdit() {
  const pane = $('[data-shootfor]'), el = $('[data-doc="shoot"]'), vis = $('[data-doc="shootvis"]'); if (!pane || !el) return;
  const k = pane.dataset.shootfor, [client, id] = ofKey(k), had = itemCache[k];
  const w = {client, id, pane, visual: vis ? vis.innerText.trim() : undefined,
    before: shootEdit ? shootEdit.before : had ? {...had.script} : {}};
  try { w.text = docText(el, shootView); } catch (e) { w.text = el.innerText; w.bad = e; }
  shootEdit = w;
  if (had) had.script = {text: w.text, visual: w.visual === undefined ? had.script.visual : w.visual};      // so whatever is drawn or copied next has them
  clearTimeout(editTimer); editTimer = setTimeout(flushShoot, 1200);
}
function flushShoot() {                     // -> true when everything typed on set is saved
  clearTimeout(editTimer);
  const w = shootEdit; shootEdit = null;
  if (!w || (sameWords(w.text, w.before.text) && (w.visual === undefined || sameWords(w.visual, w.before.visual)))) return shootSaving || Promise.resolve(true);
  const saving = shootSaving = (shootSaving || Promise.resolve()).then(() => saveShoot(w));
  return saving.finally(() => { if (shootSaving === saving) shootSaving = null; });
}
async function saveShoot(w) {
  const k = w.client + '|' + w.id, seen = w.pane.dataset.shootdigest;       // of the drawing it was typed on: this page's own saves move it on, nothing else does
  try {
    if (w.bad) throw w.bad;
    const {digest} = await saveWords({...w, seen});
    w.pane.dataset.shootdigest = digest;
    if (itemCache[k] && itemCache[k].digest === seen) itemCache[k].digest = digest;
    const pane = $('[data-shootfor]'); if (pane && pane.dataset.shootfor === k && pane.dataset.shootdigest === seen) pane.dataset.shootdigest = digest;       // drawn again while it was saving
    return true;
  } catch (e) {
    const pane = $('[data-shootfor]'), more = shootEdit && shootEdit.client + '|' + shootEdit.id === k ? shootEdit : null, last = more || w;
    if (!e.newer && pane && pane.dataset.shootfor === k && (more || !shootEdit)) shootEdit = last;       // still on the prompter: it is tried again with the next word, or on leaving
    else {
      if (more) shootEdit = null;
      keepWords(last); if (!e.newer) delete itemCache[k];
      render();
    }
    toast('Your edit didn\'t save: ' + e.message);
    return false;
  }
}

/* ---------- History ---------- */
let histData = null, histWho = 'all', histFor = null;
SCREENS.history = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);        // a record that cannot be read is not "nothing has changed"
  const key = scope;
  if (histFor !== key) {
    histFor = key; histData = null;
    askFor('history', 'api/history?client=' + encodeURIComponent(key) + '&limit=400', d => { histData = d; }, () => { histFor = null; });
  }
  const head = hero(`Every change · ${esc(scopeName())}`, 'What changed, <em>and who changed it</em>', `The app, your chats with ${esc(theAI())}, the tools and the editor all write here. Nothing is deleted. Undo adds a reversing entry.`);
  if (!histData) return head + '<div class="wrap"><p class="lead">Loading…</p></div>';
  const rows = histData.filter(e => histWho === 'all' || e.by.kind === histWho);
  let out = '', day = '';
  rows.forEach(e => {
    const d = new Date(e.ts), dl = d.toLocaleDateString('en-US', {weekday: 'long', month: 'short', day: 'numeric'});
    if (dl !== day) { out += `<div class="hday">${dl}</div>`; day = dl; }
    const n = e.items.length, names = e.titles || [];
    const what = e.op === 'undo' ? esc(e.note) : /^(Script|Post) /.test(e.what || '') ? `${esc(e.what)}: ${esc(names[0] || e.items[0])}` : e.op === 'said' ? `${esc(e.what)}${names[0] ? ': ' + esc(names[0]) : ''}` : `${esc(OP[e.op] || e.op)} ${n === 1 ? esc(names[0] || e.items[0]) : n + ' items'}${e.op === 'made' && e.made ? ' → ' + esc(SNAP.made[e.made] || e.made) : ''}`;
    const diff = e.op === 'edit' && (e.before || e.text) ? `<details><summary style="cursor:pointer;color:var(--ink2);font-size:12.5px;margin-top:6px">See the change</summary><div class="diff"><del>${esc((e.before || '').slice(0, 600))}</del><ins>${esc((e.text != null ? e.text : '(saved to the file: ' + (e.file || '') + ')').slice(0, 600))}</ins></div></details>` : '';
    const list = n > 1 ? `<details><summary style="cursor:pointer;color:var(--ink2);font-size:12.5px;margin-top:6px">${n} items</summary><div class="n">${names.map(esc).join(' · ')}</div></details>` : '';
    const canUndo = e.can_undo && !e.undone_at;
    out += `<div class="hrow ${e.undone_at ? 'undone' : ''}"><span class="t">${d.toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit'})}</span><div class="hwho"><span class="src">${esc(WHO(e.by.kind))}</span>${e.by.name && e.by.kind !== 'person' ? `<small>${esc(e.by.name)}</small>` : ''}</div>
      <div><div class="a"><b>${what}</b> · ${esc((clientOf(e.client) || {name: e.client_name}).name)}</div>${e.note && e.op !== 'undo' ? `<div class="n">${esc(e.note)}</div>` : ''}${e.undone_at ? `<div class="n" style="text-decoration:none">Undone ${esc(ago(e.undone_at))}</div>` : ''}${list}${diff}</div>
      ${canUndo ? `<button class="btn sm ghost" type="button" data-hundo="${esc(e.id)}" data-hclient="${esc(e.client)}">Undo</button>` : '<span></span>'}</div>`;
  });
  if (!histData.length) return head + `<div class="wrap">${emptyHTML('Nothing has changed yet', 'Every yes, every edit and everything sent back on your scripts, posts and finished videos is listed here as it happens, from this app or from the chat.')}</div>`;
  return head + `<div class="wrap"><div class="filters" role="group" aria-label="Who made the change">${[['all', 'Everyone'], ['person', 'You'], ['chat', esc(AI()) + ' in chat'], ['tool', 'Tools'], ['editor', 'Editor']].map(([k, l]) => `<button class="fchip" type="button" data-hwho="${k}" aria-pressed="${histWho === k}">${l}</button>`).join('')}</div>
    <div id="histRows">${out || '<p class="lead" style="padding:20px 0">Nothing from them yet.</p>'}</div></div>`;
};

/* ---------- events ---------- */
document.addEventListener('click', async e => {
  const t = e.target.closest('[data-review-client],[data-made-switch],[data-srview],[data-sr-all],[data-sr-batch],[data-smode],[data-plan-add],[data-plan-rm],[data-plan-mv],[data-use-sheet],[data-pick],[data-copy-one],[data-copy-all],[data-fs],[data-sview],[data-sup],[data-take-again],[data-take-good],[data-hundo],[data-hwho],[data-card-act],[data-item-act],[data-kept-copy],[data-kept-done],#approveYes,#approveNo,.pane.sup .pl');
  if (!t) return;
  if (t.dataset.reviewClient) { e.preventDefault(); srBatch = t.dataset.reviewBatch || null; setScope(t.dataset.reviewClient, 'scripts'); return; }
  if (t.dataset.madeSwitch) { return act(t.dataset.madeClient, 'made', [t.dataset.madeId], '', {made: t.dataset.madeSwitch}, t.dataset.madeSwitch === 'solo' ? 'Switched to an AI video. Off the shoot list.' : 'Back to Filmed by you.'); }
  if (t.dataset.srview) { if (srEdited) { toast('Save or approve your edits first, then switch the layout.'); return; } srView = t.dataset.srview; render(); return; }
  if (t.dataset.keptCopy) { copyText(kept[t.dataset.keptCopy].join('\n\n'), 'Your words are copied.'); return; }
  if (t.dataset.keptDone) { delete kept[t.dataset.keptDone]; render(); return; }
  if (t.hasAttribute('data-sr-all')) { srBatch = null; render(); return; }
  if (t.dataset.srBatch) { e.preventDefault(); srBatch = t.dataset.srBatch; location.hash = 'scripts'; render(); return; }
  if (t.dataset.smode) { e.preventDefault(); shootMode = t.dataset.smode; render(); return; }
  if (t.dataset.planAdd) { savePlan([...planIds(), t.dataset.planAdd]); render(); return; }
  if (t.hasAttribute('data-use-sheet')) { savePlan(sheetOf(shootClient()).ids); render(); return; }
  if (t.dataset.planRm) { savePlan(planIds().filter(x => x !== t.dataset.planRm)); render(); return; }
  if (t.dataset.planMv) { const ids = shootOrder().map(i => i.id), [i, d] = t.dataset.planMv.split(':').map(Number), j = i + d; if (j < 0 || j >= ids.length) return; [ids[i], ids[j]] = [ids[j], ids[i]]; savePlan(ids); render(); return; }
  if (t.dataset.pick !== undefined) { shootCur = +t.dataset.pick; missed.clear(); render(); return; }
  if (t.hasAttribute('data-copy-one')) { const it = shootOrder()[shootCur]; flushShoot(); const d = await getItem(it.client, it.id); copyText(d.script.text, 'Copied. Paste it into any teleprompter app.'); return; }
  if (t.hasAttribute('data-copy-all')) { const order = shootOrder(); const texts = await Promise.all(order.map(i => getItem(i.client, i.id))); copyText(order.map((i, n) => `${n + 1}. ${i.title}\n\n${texts[n].script.text}`).join('\n\n\n'), `Copied all ${order.length} scripts, numbered in run order.`); return; }
  if (t.dataset.fs) { fontPx = Math.min(44, Math.max(16, fontPx + +t.dataset.fs)); const p = $('.prompt'); if (p) p.style.fontSize = fontPx + 'px'; return; }
  if (t.dataset.sview) { shootView = t.dataset.sview; render(); return; }
  if (t.hasAttribute('data-sup')) { sup = !sup; render(); return; }
  if (t.classList.contains('pl')) { const k = +t.dataset.k; missed.has(k) ? missed.delete(k) : missed.add(k); t.classList.toggle('missed'); const n = (takes[onPrompter] || {n: 1}).n; $('#takeinfo').innerHTML = `<b>Take ${n}</b>` + (missed.size ? ` · <span style="color:var(--orange);font-weight:700">${missed.size} flagged</span>` : ''); return; }
  if (t.hasAttribute('data-take-again')) {
    const it = shootOrder()[shootCur], k = it.client + '|' + it.id, tk = takes[k] = takes[k] || {n: 1, notes: []};
    const lines = [...document.querySelectorAll('.pl.missed')].map(x => '"' + x.textContent.slice(0, 48) + (x.textContent.length > 48 ? '…' : '') + '"');
    const note = `Take ${tk.n}: ` + (lines.length ? 'missed ' + lines.join(', ') : 'no notes');
    tk.notes.push(note); tk.n++; missed.clear();
    await flushShoot();                          // the words first: two saves at once can get in each other's way
    let said = 'Notes from the last take are saved.';
    try { mine.add((await api('api/action', {client: it.client, op: 'note', ids: [it.id], note})).id); }
    catch (e) { said = `The notes from the last take are not saved: ${e.message} They stay on this page until you close it.`; }
    render(); toast(`Take ${tk.n}. ${said}`); return;
  }
  if (t.hasAttribute('data-take-good')) {
    const order = shootOrder(), it = order[shootCur], tk = takes[it.client + '|' + it.id] || {n: 1};
    if (!await flushShoot()) return;             // never marked filmed with words that are not in the script
    missed.clear();
    await act(it.client, 'recorded', [it.id], `Good take on take ${tk.n}`, null, `${it.title}: marked filmed on take ${tk.n}.`);
    shootCur = Math.min(shootCur, Math.max(0, shootOrder().length - 1)); window.scrollTo(0, 0); return;
  }
  if (t.dataset.hundo) { try { const u = await api('api/undo', {client: t.dataset.hclient, event: t.dataset.hundo}); mine.add(u.id); histFor = null; await load(true); toast('Undone. The original stays in History, crossed out.'); } catch (err) { toast(err.message); } return; }
  if (t.dataset.hwho) { histWho = t.dataset.hwho; render(); return; }
  if (t.id === 'approveYes' || t.id === 'approveNo') {
    const p = pendingApprove; pendingApprove = null; $('#approvebar').hidden = true;     // one press, one approval
    if (p && t.id === 'approveYes' && await sendApproval(p.rows, p.note) && p.then) p.then();
    return;
  }
  if (t.dataset.cardAct === 'approve') {      // every title listed first (the card shows only some of them)
    const x = cardsFor(inScope()).find(c => c.key === t.dataset.key); if (!x) return;
    return confirmApprove(x.items.filter(i => i.waits).map(i => ({client: x.client.key, id: i.id})), 'Approved the batch from the board');
  }
  if (t.dataset.itemAct === 'approve') {      // one row: its title is on screen
    try { await sendApproval(await readForApproval([{client: t.dataset.client, id: t.dataset.id, title: t.dataset.title}]), ''); } catch (err) { toast('That didn\'t save: ' + err.message); }
    return;
  }
  if (t.dataset.cardAct) {
    const [op, key] = [t.dataset.cardAct, t.dataset.key], x = cardsFor(inScope()).find(c => c.key === key); if (!x) return;
    if (t.dataset.confirm !== '1') { t.dataset.confirm = '1'; t.textContent = `Yes, ${op === 'approve' ? 'approve' : op === 'ok' ? 'OK' : 'mark'} ${allOf(x.n - x.away)}`; t.classList.add('ink'); return; }
    const ids = x.items.filter(i => i.waits).map(i => i.id); if (!ids.length) return;
    const seen = op === 'ok' ? {seen: Object.fromEntries(x.items.filter(i => i.waits).map(i => [i.id, i.sha256]))} : null;       // the videos as this list has them
    return act(x.client.key, op, ids, op === 'approve' ? 'Approved the batch from the board' : op === 'ok' ? 'OK to post, whole batch' : 'Marked the batch filmed from the board', seen);
  }
  if (t.dataset.itemAct) { return act(t.dataset.client, t.dataset.itemAct, [t.dataset.id], '', t.dataset.sha ? {seen: {[t.dataset.id]: t.dataset.sha}} : null); }
});
document.addEventListener('input', e => {
  const d = e.target.closest && e.target.closest('[data-doc]'); if (!d) return;
  if (d.dataset.doc.startsWith('review')) { srEdited = true; return; }
  if (d.dataset.doc.startsWith('shoot')) queueShootEdit();
});
document.addEventListener('keydown', e => {
  if (e.target.isContentEditable || e.target.matches('input,textarea,select') || e.metaKey || e.ctrlKey) return;
  if (e.target.id === 'handle' && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); splitPct = Math.min(60, Math.max(20, splitPct + (e.key === 'ArrowRight' ? 3 : -3))); $('#onset').style.gridTemplateColumns = `${splitPct}% 14px minmax(0,1fr)`; try { localStorage.setItem('mc-split', splitPct); } catch (_) {} }
});
let dragging = false;
document.addEventListener('pointerdown', e => { if (e.target.id !== 'handle') return; dragging = true; e.target.classList.add('drag'); e.target.setPointerCapture(e.pointerId); });
document.addEventListener('pointermove', e => { if (!dragging) return; const g = $('#onset'); if (!g) return; const r = g.getBoundingClientRect(); splitPct = Math.round(Math.min(60, Math.max(20, (e.clientX - r.left) / r.width * 100))); g.style.gridTemplateColumns = `${splitPct}% 14px minmax(0,1fr)`; });
document.addEventListener('pointerup', () => { if (!dragging) return; dragging = false; const h = $('#handle'); h && h.classList.remove('drag'); try { localStorage.setItem('mc-split', splitPct); } catch (_) {} });

/* ---------- live: a chat or a tool logged something ---------- */
let lastSig = null, lastSeen = new Date().toISOString();
setInterval(async () => {
  if (busy()) return;
  try {
    const v = await api('api/version'), sig = v.sig.join(',');
    if (busy()) return;
    if (lastSig && sig !== lastSig) {
      await load(true);
      const h = await api('api/history?client=all&limit=5');
      const fresh = h.filter(e => e.ts > lastSeen && !mine.has(e.id));
      if (fresh.length) { const e = fresh[0]; toast(`${WHO(e.by.kind)} ${OP[e.op] || e.what || e.op} ${e.items.length === 1 ? (e.titles[0] || e.items[0]) : e.items.length + ' items'} · ${e.client_name}`); }
      if (h[0] && h[0].ts > lastSeen) lastSeen = h[0].ts;
      if (location.hash === '#history') { histFor = null; render(); }
    }
    lastSig = sig;
  } catch (_) {}
}, 4000);

/* A link like /?plan=<id>,<id>&mode=set#shoot opens a ready-made shoot. */
(() => {
  const q = new URLSearchParams(location.search);
  const ids = (q.get('plan') || '').split(',').filter(Boolean), whose = q.get('client') || scope;
  if (ids.length && whose === 'all') planLink = ids;
  else if (ids.length) try { localStorage.setItem('mc-shoot-' + whose, JSON.stringify(ids)); } catch (_) {}
  if (q.get('mode') === 'set') shootMode = 'set';
})();
