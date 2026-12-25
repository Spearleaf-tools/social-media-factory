/* Script review, batch view. Clicking a batch on the board opens it here: every script in the batch down the
   left (waiting, approved, sent back, filmed), the selected script in the middle, the decision on the right.
   Approved scripts stay in the list; "Undo approval" puts one back. Replaces the one-at-a-time queue. */
let rvFilter = 'waiting', rvSel = null, rvKey = null;
let rvGen = 0;        // which drawing of the screen is in the page: a failed draw leaves the last one (and its number) in place
const rvHold = {};    // script -> the drawing it may not be approved from (it showed a version that turned out not to be the saved one)
const RV_STATUS = i => i.flags.includes('stale') ? ['Parked', 'parked']
  : i.flags.includes('needs changes') ? ['Sent back', 'back']
  : i.flags.includes('being written') ? ['With ' + theAI(), 'done']
  : i.flags.includes('your yes') ? ['Waiting: an idea', 'wait']
  : i.stage === 'draft' ? ['Waiting', 'wait']
  : i.stage === 'approved' ? ['Approved', 'ok']
  : ['Done', 'done'];
function rvItems() {
  return itemsWhere((i, b) => SCRIPTED.includes(b.made) && !/^(video|film):/.test(i.id) && (i.stage !== 'idea' || i.flags.includes('your yes')) && (!srBatch || b.batch === srBatch))
    .sort((a, b) => a.batch.localeCompare(b.batch) || a.title.localeCompare(b.title));
}
function rvVisible(all) {
  return all.filter(i => rvFilter === 'all' ? true
    : rvFilter === 'waiting' ? RV_STATUS(i)[1] === 'wait'
    : rvFilter === 'approved' ? RV_STATUS(i)[1] === 'ok'
    : RV_STATUS(i)[1] === 'back');
}
function srQueue() { return rvItems().filter(i => RV_STATUS(i)[1] === 'wait'); }   // used by tabs and counts

SCREENS.scripts = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);
  const key = scope + '|' + (srBatch || ''), gen = ++rvGen;
  const all = rvItems();
  if (rvKey !== key) { rvKey = key; rvSel = null; rvFilter = all.some(i => RV_STATUS(i)[1] === 'wait') ? 'waiting' : 'all'; }
  const counts = {waiting: 0, approved: 0, back: 0, all: all.length};
  all.forEach(i => { const s = RV_STATUS(i)[1]; if (s === 'wait') counts.waiting++; if (s === 'ok') counts.approved++; if (s === 'back') counts.back++; });
  const vis = rvVisible(all);
  let it = all.find(i => i.client + '|' + i.id === rvSel) || vis[0] || all[0];
  if (it) rvSel = it.client + '|' + it.id;
  const title = srBatch ? esc(srBatch) : 'Every script';
  const head = `<div class="crumbs"><a href="#home">Home</a> / <a href="#pipeline">Pipeline</a> / Script review${srBatch ? ' / ' + esc(srBatch) : ''}</div><div class="eyebrow">${esc(scopeName())} · script review</div>`;
  const hero = `<section class="hero" style="padding-bottom:24px"><div class="hero-in"><div>${head}<h1 style="max-width:26ch">${title}: <em>${counts.waiting}</em> waiting</h1>
      <p class="sub">${counts.approved} approved${counts.back ? ` · ${counts.back} sent back` : ''} · ${counts.all} in all${srBatch ? ' · <a href="#scripts" data-rv-allbatches style="color:inherit">see every batch</a>' : ''}</p></div>
    ${counts.waiting ? `<div class="timebox"><span class="label">Approve the rest</span><button class="btn sm" type="button" id="rvAll">Approve all ${counts.waiting} waiting</button><span style="font-size:12px;color:var(--muted)">Each one stays in the list and can be undone.</span></div>` : ''}</div></section>`;
  if (!all.length) return hero + subnav2('scripts') + `<div class="wrap">${emptyHTML('No scripts here yet.', 'Your AI shows you ideas first and writes the ones you like. Each script then waits here for you to read, change and approve.', 'Write me some video scripts.')}</div>`;
  const chips = [['waiting', 'Waiting', counts.waiting], ['approved', 'Approved', counts.approved], ...(counts.back ? [['back', 'Sent back', counts.back]] : []), ['all', 'All', counts.all]]
    .map(([k, l, n]) => `<button class="fchip" type="button" data-rvfilter="${k}" aria-pressed="${rvFilter === k}">${l} ${n}</button>`).join('');
  const list = vis.map(i => { const [l, cls] = RV_STATUS(i); return `<button type="button" class="rvrow ${i.client + '|' + i.id === rvSel ? 'sel' : ''}" data-rvsel="${esc(i.client + '|' + i.id)}"><span class="rvt">${esc(i.title)}</span><span class="rvs ${cls}">${l}${!srBatch ? ' · ' + esc(i.batch) : ''}</span></button>`; }).join('')
    || `<p class="lead" style="padding:10px 4px;font-size:14px">Nothing ${rvFilter === 'waiting' ? 'waiting' : 'here'}.</p>`;
  const data = it && itemCache[it.client + '|' + it.id];
  if (it && !data) getItem(it.client, it.id).then(render).catch(e => toast(e.message));
  const s = data ? data.script : null, d = data ? data.detail : {};
  const [stLabel, st] = it ? RV_STATUS(it) : ['', ''];
  const doc = !it ? '' : data && d.pitch ? docHTML(s.text, 'para', 'class="docbody para"') : !data ? '<p class="lead">Loading the script…</p>' : !s.text ? `<p class="lead">This script's text isn't in a file Mission Control can read yet. Source: ${esc(it.source)}</p>`
    : `${s.visual ? `<div class="showfirst"><span class="label">Show first, before you speak</span><p contenteditable="true" spellcheck="true" data-doc="reviewvis">${esc(s.visual)}</p></div>` : ''}${docHTML(s.text, srView, `class="docbody ${srView}" contenteditable="true" spellcheck="true" data-doc="review"`)}`;
  const words = s ? s.text.split(/\s+/).filter(Boolean).length : 0;
  const pitch = d.pitch;
  const decide = st === 'wait' && pitch
    ? `<div class="rec"><p style="margin:0">An idea, not a script yet. Approve it and ${esc(theAI())} writes it.</p><div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn ink" type="button" id="rvApprove" style="padding:12px 24px;font-size:15px">Approve</button><button class="btn ghost" type="button" id="rvDrop" style="padding:12px 20px;font-size:15px">Not this one</button><button class="btn ghost" type="button" id="rvNext" style="padding:12px 20px;font-size:15px">Next</button></div></div>`
    : st === 'wait'
    ? `<div class="rec"><div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn ink" type="button" id="rvApprove" style="padding:12px 24px;font-size:15px">${srEdited ? 'Approve with my edits' : 'Approve'}</button><button class="btn ghost" type="button" id="rvNext" style="padding:12px 20px;font-size:15px">Next</button></div></div>
       <div><span class="label">Or send back to ${esc(theAI())}, one tap</span><div class="reasons" style="margin-top:8px">${['Hook is weak', 'Fact looks off', 'Too long', 'Doesn\'t sound like me', 'Something else'].map(r => `<button class="reason" type="button" data-rvreason="${esc(r)}">${esc(r)}</button>`).join('')}</div></div>`
    : st === 'ok' ? `<div class="rec"><span class="pill">Approved</span><p style="margin:0">It goes to ${MADE_D[it.made] && FILMABLE.includes(it.made) ? 'Shoot day' : esc(theAI()) + ' to render'} next.</p><div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn" type="button" id="rvReopen">Undo approval</button><button class="btn ghost" type="button" id="rvNext">Next</button></div><button class="btn sm ink" type="button" id="rvSaveEdit" style="align-self:flex-start"${srEdited ? '' : ' hidden'}>Save my edits</button></div>`
    : st === 'back' ? `<div class="rec"><span class="pill">Sent back</span><p style="margin:0">${esc(d.reason || `With ${theAI()} for changes.`)}</p><div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn ink" type="button" id="rvApprove">Approve anyway</button><button class="btn ghost" type="button" id="rvNext">Next</button></div></div>`
    : `<div class="rec"><span class="pill">${esc(stLabel)}</span><p style="margin:0">${st === 'done' && it.flags.includes('being written') ? `${esc(AI())} is writing or checking this one.` : `Already past review (${esc(it.stage)}).`}</p><button class="btn sm ink" type="button" id="rvSaveEdit" style="align-self:flex-start"${srEdited ? '' : ' hidden'}>Save my edits</button></div>`;
  return hero + subnav2('scripts') + `<div class="wrap wide" style="max-width:1400px"><div class="rvgrid">
    <aside class="rvlist"><div class="filters" role="group" aria-label="Show">${chips}</div><div class="rvrows">${list}</div></aside>
    <article class="doc">${it ? `${scope === 'all' ? `<span class="fmt2">${esc(clientOf(it.client).name)}</span>` : ''}${madeBar(it)}
      <h2 style="margin:6px 0 4px">${esc(it.title)}</h2>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap"><span class="rvs ${st}">${esc(stLabel)}</span><span class="seg" role="group" aria-label="Script layout"><button type="button" data-srview="para" aria-pressed="${srView === 'para'}">Paragraphs</button><button type="button" data-srview="line" aria-pressed="${srView === 'line'}">Line by line</button></span></div>${doc}` : ''}</article>
    <div style="display:flex;flex-direction:column;gap:16px" data-rvfor="${it ? esc(rvSel) : ''}" data-rvdigest="${data && data.title === it.title ? esc(data.digest) : ''}" data-rvtitle="${it ? esc(it.title) : ''}" data-rvgen="${gen}">${it ? decide + `<dl class="dl box" style="padding:14px 18px"><dt>Batch</dt><dd>${esc(it.batch)}</dd>${d.keyword ? `<dt>Search</dt><dd>"${esc(d.keyword)}"${d.volume ? ' · ' + esc(d.volume) + '/mo' : ''}</dd>` : ''}${words ? `<dt>Length</dt><dd>${words} words · about ${Math.max(1, Math.round(words / 150))} min</dd>` : ''}${d.checker ? `<dt>Checker</dt><dd>${esc(d.checker)}</dd>` : ''}${it.updated ? `<dt>Changed</dt><dd>${esc(ago(it.updated))}</dd>` : ''}</dl>${d.details ? `<a class="btn sm ghost" style="align-self:flex-start" href="${esc(brandPage(it.client, 'board-details'))}">Every part of this script</a>` : ''}${d.notes ? `<details class="box" style="padding:12px 16px"><summary style="cursor:pointer;font-weight:600">Notes for filming and posting</summary><p style="margin-top:8px;font-size:13.5px;color:var(--ink2);white-space:pre-line">${esc(d.notes)}</p></details>` : ''}${d.check_note ? `<details class="box" style="padding:12px 16px"><summary style="cursor:pointer;font-weight:600">What the checker said</summary><p style="margin-top:8px;font-size:13.5px;color:var(--ink2);white-space:pre-line">${esc(d.check_note)}</p></details>` : ''}` : ''}</div>
  </div></div>`;
};
function rvMove(dir) {
  const vis = rvVisible(rvItems()), idx = vis.findIndex(i => i.client + '|' + i.id === rvSel);
  const n = vis[Math.max(0, Math.min(vis.length - 1, idx + dir))];
  if (n) { rvSel = n.client + '|' + n.id; srEdited = false; render(); }
}
function rvNextWaiting(afterSel) {
  const all = rvItems(), idx = all.findIndex(i => i.client + '|' + i.id === afterSel);
  const n = all.slice(idx + 1).concat(all.slice(0, idx)).find(i => RV_STATUS(i)[1] === 'wait');
  rvSel = n ? n.client + '|' + n.id : afterSel;
}
const words1 = s => (s || '').split(/\s+/).filter(Boolean).join(' ');    // the same words, however the lines are broken
let rvKeyUp = true;   // the approve key has come up since it last approved
let rvBusy = false;   // one decision at a time, from any button or key: the others are ignored until it has finished
async function rvDecide(fn) {
  if (rvBusy) return;
  rvBusy = true;
  try { await fn(); } finally { rvBusy = false; }
}
async function rvSaveEdits(it) {
  const el = $('[data-doc="review"]'), vis = $('[data-doc="reviewvis"]'), text = docText(el, srView);
  const ev = await api('api/edit', {client: it.client, id: it.id, text, visual: vis ? vis.innerText.trim() : undefined});
  mine.add(ev.id); delete itemCache[it.client + '|' + it.id];
  return {text, visual: vis ? vis.innerText.trim() : ''};   // no shot box on screen: the shot shown was none, whatever was loaded since
}
// The script a decision is for: the one on screen when the button or key was pressed, never whatever is selected by then.
function rvShownFor(t) { const box = t.closest('[data-rvfor]'); return box ? rvItems().find(i => i.client + '|' + i.id === box.dataset.rvfor) : null; }

document.addEventListener('click', async e => {
  const t = e.target.closest('[data-rvfilter],[data-rvsel],#rvApprove,#rvDrop,#rvNext,#rvReopen,#rvSaveEdit,#rvAll,[data-rvreason],[data-rv-allbatches],[data-made-switch]');
  if (!t || (t.dataset.madeSwitch && !t.closest('.rvgrid'))) return;    // a made switch elsewhere is the board's own
  e.stopImmediatePropagation();
  if (t.dataset.rvfilter) { rvFilter = t.dataset.rvfilter; rvSel = null; render(); return; }
  if (t.dataset.rvsel) { rvSel = t.dataset.rvsel; srEdited = false; render(); return; }
  if (t.hasAttribute('data-rv-allbatches')) { e.preventDefault(); srBatch = null; render(); return; }
  if (t.id === 'rvNext') { rvMove(1); return; }
  if (t.id === 'rvAll') return rvDecide(() => confirmApprove(srQueue().map(i => ({client: i.client, id: i.id})), 'Approved the batch in Script review',
    () => { rvFilter = 'approved'; render(); }));      // every title is listed before anything is approved
  if (t.dataset.madeSwitch) return rvDecide(() => act(t.dataset.madeClient, 'made', [t.dataset.madeId], '', {made: t.dataset.madeSwitch}));
  const it = rvShownFor(t);
  if (!it) return;
  const k = it.client + '|' + it.id;
  if (t.id === 'rvApprove') return rvDecide(async () => {
    const edited = srEdited, was = rvSel, cached = itemCache[k], box = t.closest('[data-rvfor]');
    if (rvHold[k] === box.dataset.rvgen) {        // still the drawing that showed a version which was not the saved one
      toast('Nothing was approved: the saved version of this script has not been shown yet. Read it, then approve.');
      render(); return;
    }
    delete rvHold[k];
    let digest = box.dataset.rvdigest;            // the fingerprint of the version this screen rendered, nothing else
    if (edited) {
      let sent, back = null;
      try { sent = await rvSaveEdits(it); } catch (err) { toast('Your edit didn\'t save: ' + err.message); return; }
      srEdited = false;
      try { back = await getItem(it.client, it.id); } catch (err) { back = null; }   // read back what was saved
      // every part of the fingerprint (scripts.digest: title, words, opening shot) must read back as typed and shown
      const same = back && back.digest && back.title === box.dataset.rvtitle && words1(back.script.text) === words1(sent.text)
        && words1(back.script.visual) === words1(sent.visual);
      if (!same) {
        rvHold[k] = box.dataset.rvgen;
        toast('Nothing was approved: the saved script does not read back as what you typed. The version now on screen is the saved one: read it, then approve.');
        render(); await load(true);   // approval stays off until that version has rendered (its fingerprint is on the screen)
        return;
      }
      digest = back.digest;          // the words on screen are the ones typed, and they read back exactly
    } else if (!digest || !cached || cached.digest !== digest) {     // still loading, or the screen is behind what was loaded
      rvHold[k] = box.dataset.rvgen;
      toast('Nothing was approved: the script on screen was still loading or has changed. Read it, then approve.');
      render();
      return;
    }
    const ev = await act(it.client, 'approve', [it.id], edited ? 'Approved with edits' : '', {seen: {[it.id]: digest}}, edited ? `Approved with your edits: ${it.title}` : `Approved: ${it.title}`);
    if (ev) { if (rvSel === was) rvNextWaiting(was); } else delete itemCache[k];   // refused: stay on this script and load its words again
    render();
  });
  if (t.id === 'rvDrop') return rvDecide(async () => { const was = rvSel; if (await act(it.client, 'drop', [it.id], '', null, `Not this one: ${it.title}`) && rvSel === was) { rvNextWaiting(was); render(); } });
  if (t.id === 'rvReopen') return rvDecide(() => act(it.client, 'reopen', [it.id], 'Approval undone', null, `Back to waiting: ${it.title}`));
  if (t.id === 'rvSaveEdit') return rvDecide(async () => { try { await rvSaveEdits(it); srEdited = false; await load(true); toast('Edits saved. The before and after is in History.'); } catch (err) { toast(err.message); } });
  if (t.dataset.rvreason) return rvDecide(async () => {
    const was = rvSel;
    const ev = await act(it.client, 'changes', [it.id], t.dataset.rvreason, null, `Sent back to ${theAI()}: ${t.dataset.rvreason}.`);
    if (!ev) return;                 // failed: the screen and any edits on it stay exactly as they were
    srEdited = false;
    if (rvSel === was) { rvNextWaiting(was); render(); }   // the next script only once this one is saved, and only if still on it
  });
}, true);
document.addEventListener('keydown', e => {
  if (location.hash !== '#scripts' || e.target.isContentEditable || e.target.matches('input,textarea,select') || e.metaKey || e.ctrlKey) return;
  const k = e.key.toLowerCase();
  if (k === 'j' || e.key === 'ArrowDown') { e.preventDefault(); rvMove(1); }
  if (k === 'k' || e.key === 'ArrowUp') { e.preventDefault(); rvMove(-1); }
  if (k === 'a') {                   // one press, one approval: a held key repeats, so the key must come up before the next
    e.stopImmediatePropagation();
    if (e.repeat || !rvKeyUp) return;
    rvKeyUp = false;
    const b = $('#rvApprove'); if (b) b.click();
  }
}, true);
document.addEventListener('keyup', e => { if (e.key.toLowerCase() === 'a') rvKeyUp = true; }, true);
window.addEventListener('blur', () => { rvKeyUp = true; });   // a key let go in another window still counts as up

document.addEventListener('keydown', e => {
  if ((e.key === 'Enter' || e.key === ' ') && e.target.classList && e.target.classList.contains('card2-h')) { e.preventDefault(); e.target.click(); }
});
document.addEventListener('input', e => {
  if (e.target.closest && e.target.closest('[data-doc^="review"]')) {
    const b = $('#rvApprove'), save = $('#rvSaveEdit'); if (save) save.hidden = false;
    if (b && !b.textContent.includes('edits')) b.textContent = 'Approve with my edits';
  }
});
