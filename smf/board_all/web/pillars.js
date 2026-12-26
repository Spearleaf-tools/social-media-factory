/* Pillars, a tab under Plan: one table a person edits, cell by cell (smf/board_all/pillars.py). It draws itself inside #view-pillars, which
   app.js shows and hides and never redraws. What is typed and not saved stays here while they look at another screen or another brand. */
const MCPillars = (() => {
  const box = () => document.getElementById('view-pillars');
  const HOW = [['get', 'What people should get from it'], ['words', 'Phrases to use'], ['always', 'Always'], ['never', 'Never'], ['note', 'For one topic only']];
  const REACHES = [['', 'Not set'], ['close', 'Likely buyers'], ['wide', 'More people']];
  const drafts = {};                                        // brand -> its table, as typed so far: {rows, seen, posts, name, typed, open, draft: the AI's suggestion, not saved}
  let shown = null, turn = 0, saving = false;
  const fit = t => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };
  const fitAll = () => box().querySelectorAll('textarea').forEach(fit);
  const mostlyWide = d => { const m = d.rows.filter(r => r.focus && r.circle); return m.length > 1 && m.filter(r => r.circle === 'wide').length * 2 > m.length; };      // the same rule as mix_note in topics.py
  const split = s => s.split(/[,\n]/).map(t => t.trim()).filter(Boolean);
  const head = () => hero('Your <em>pillars</em>', 'The subjects you want to be known for. Click any cell to change it.') + planTabs('pillars');

  async function show() {
    const c = current(), key = c ? c.key : 'all';
    if (shown === key) return;                              // app.js draws every 20 seconds: a table somebody is typing in is left alone
    shown = key;
    const me = ++turn, b = box();
    if (!c) { b.innerHTML = head() + `<div class="wrap"><p class="lead">Whose pillars?</p><div class="btnrow">${live().map(x => `<button class="btn" type="button" data-scope-go="${esc(x.key)}" href="#pillars">${esc(x.name)}</button>`).join('')}</div></div>`; return; }
    if (!c.connected) { b.innerHTML = notConnected(c); return; }
    if (drafts[key] && drafts[key].typed) return draw();
    b.innerHTML = head() + '<div class="wrap"><p class="lead">Loading…</p></div>';
    try {
      const d = await api('api/pillars?client=' + encodeURIComponent(key));
      drafts[key] = {...d, open: null, typed: false};
      if (me === turn) draw();
    } catch (e) { if (me === turn) b.innerHTML = head() + `<div class="wrap"><div class="err"><h2>Your pillars could not be read</h2><p class="lead">${esc(e.message)}</p></div></div>`; }
  }
  function close() { shown = null; turn++; }

  const star = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.8l2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4L2.8 9.5l6.4-.8z"/></svg>';
  function row(d, r, i) {
    const open = d.open === i, set = HOW.some(([k]) => r[k]);
    return `<tr><td><textarea class="pl-name" rows="1" data-pl="name" data-i="${i}" aria-label="Pillar" placeholder="Name it">${esc(r.name)}</textarea></td>
      <td><textarea class="pl-topics" rows="1" data-pl="topics" data-i="${i}" aria-label="Topics inside ${esc(r.name || 'this pillar')}" placeholder="Topics, with a comma between them">${esc(typeof r.typed === 'string' ? r.typed : r.topics.join(', '))}</textarea>${(d.suggested[r.id] || []).map(s => `<p class="pl-new">Add “${esc(s.name)}”? ${fmt(s.posts)} posts are about it. <button type="button" class="linkbtn" data-pl-yes="${i}" data-topic="${esc(s.name)}">Add</button> <button type="button" class="linkbtn" data-pl-no="${i}" data-topic="${esc(s.name)}">No</button></p>`).join('')}</td>
      <td class="n num">${r.id ? fmt(d.posts[r.id]) : 0}</td>
      <td class="c"><button type="button" class="pl-star" data-pl-star="${i}" aria-pressed="${!!r.focus}" aria-label="Focus on ${esc(r.name || 'this pillar')}">${star}</button></td>
      <td><select class="pl-reach" data-pl="circle" data-i="${i}" aria-label="Who ${esc(r.name || 'this pillar')} reaches">${REACHES.map(([v, l]) => `<option value="${v}"${v === (r.circle || '') ? ' selected' : ''}>${l}</option>`).join('')}</select></td>
      <td><button type="button" class="linkbtn" data-pl-open="${i}" aria-expanded="${open}">${open ? 'Close' : set ? 'Instructions' : 'Add instructions'}</button></td>
      <td><button type="button" class="pl-x" data-pl-x="${i}" aria-label="Remove ${esc(r.name || 'this row')}">×</button></td></tr>
      ${open ? `<tr class="pl-how"><td colspan="7"><div>${HOW.map(([k, l]) => `<p class="${k}"><label for="pl-${k}">${l}</label><textarea id="pl-${k}" rows="2" data-pl="${k}" data-i="${i}" ${k === 'note' ? 'placeholder="Backlinks: always show a real example."' : ''}>${esc(r[k])}</textarea></p>`).join('')}</div></td></tr>` : ''}`;
  }
  function draw() {
    const d = drafts[shown];
    box().innerHTML = head() + `<div class="wrap">${d.rows.length ? (d.draft ? '<p class="lead">Worked out from your answers. Change anything, then press Save. Nothing is used until you do.</p>' : '') : `<p class="lead">You have none yet. Your AI can suggest them from what you do and what you already post, or you can type your own.</p>${sayBox(SNAP.asks.pillars)}`}
      <div class="pl-scroll"><table class="pl"><thead><tr><th>Pillar</th><th>Topics inside it</th><th class="n">Posts so far</th><th class="c">Focus</th><th class="r">Reaches</th><th></th><th></th></tr></thead><tbody>${d.rows.map((r, i) => row(d, r, i)).join('')}</tbody></table></div>
      <p class="lead" id="plMix" role="status"${mostlyWide(d) ? '' : ' hidden'}>${esc(d.mostly_wide)}</p>
      <div class="btnrow"><button type="button" class="btn" data-pl-add>Add a pillar</button><button type="button" class="btn ink" data-pl-save ${(d.typed || d.draft) && !saving ? '' : 'disabled'}>${saving ? 'Saving…' : 'Save'}</button><span class="note-sm" id="plSaid" role="status">${d.typed || d.draft ? 'Not saved yet' : ''}</span></div>
      <p class="foot">Star the three to five to focus on: they come first when your next posts are planned. The instructions are followed in every new post and script. What you already have stays as it is.<br>Reaches is your own mark, and Not set is fine. Likely buyers: a subject right next to what you sell, so fewer people care. More people: a broader subject, so fewer of them buy.</p>
      ${d.rows.length ? `<section class="sec"><span class="label">When you want more</span>${sayBox(SNAP.asks.pillars, true)}</section>` : ''}</div>`;
    fitAll();
  }
  function typed(d) { d.typed = true; const b = box().querySelector('[data-pl-save]'); if (b) b.disabled = saving; const s = document.getElementById('plSaid'); if (s) s.textContent = 'Not saved yet'; }
  async function save() {
    const key = shown, d = drafts[key];
    if (saving || !(d.typed || d.draft)) return;
    saving = true; draw();
    try {
      const got = await api('api/pillars', {client: key, seen: d.seen, declined: d.declined || [], rows: d.rows.map(r => ({...r, typed: undefined}))});
      drafts[key] = {...got, open: null, typed: false};
      toast('Saved. Your AI follows this from now on.');
    } catch (e) { toast(e.message); }
    saving = false;
    if (shown === key) draw();
  }
  document.addEventListener('input', e => {
    const k = e.target.dataset && e.target.dataset.pl, d = drafts[shown];
    if (!k || !d) return;
    const r = d.rows[+e.target.dataset.i];
    if (k === 'topics') { r.typed = e.target.value; r.topics = split(r.typed); } else r[k] = e.target.value;
    if (k === 'circle') document.getElementById('plMix').hidden = !mostlyWide(d); else fit(e.target);
    typed(d);
  });
  document.addEventListener('keydown', e => {                // Enter goes to the next row, as in any table
    const k = e.target.dataset && e.target.dataset.pl;
    if (e.key !== 'Enter' || !['name', 'topics'].includes(k)) return;
    e.preventDefault();
    const all = [...box().querySelectorAll(`[data-pl="${k}"]`)], next = all[all.indexOf(e.target) + 1];
    if (next) next.focus(); else e.target.blur();
  });
  document.addEventListener('click', e => {
    const t = e.target.closest('[data-pl-yes],[data-pl-no],[data-pl-star],[data-pl-open],[data-pl-x],[data-pl-add],[data-pl-save]'), d = drafts[shown];
    if (!t || !d) return;
    const x = t.dataset, again = s => { draw(); const el = box().querySelector(s); if (el) el.focus({preventScroll: true}); };
    if (x.plYes || x.plNo) {
      const i = +(x.plYes || x.plNo), r = d.rows[i];
      d.suggested[r.id] = d.suggested[r.id].filter(s => s.name !== x.topic);
      if (x.plYes) { r.topics.push(x.topic); delete r.typed; } else (d.declined = d.declined || []).push(x.topic);
      d.typed = true; again(`[data-pl="topics"][data-i="${i}"]`);
    }
    else if (x.plStar) { const r = d.rows[+x.plStar]; r.focus = !r.focus; d.typed = true; again(`[data-pl-star="${x.plStar}"]`); const n = d.rows.filter(r => r.focus).length; if (n > 5) toast(`That is ${n} to focus on. Three to five is easier to keep up.`); }
    else if (x.plOpen) { d.open = d.open === +x.plOpen ? null : +x.plOpen; again(d.open === null ? `[data-pl-open="${x.plOpen}"]` : '#pl-get'); }
    else if (x.plX) {
      const i = +x.plX, [gone] = d.rows.splice(i, 1);
      d.open = null; d.typed = true; draw();
      toast(`${gone.name || 'The empty row'} is taken out. `);
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'btn sm'; b.textContent = 'Undo';
      b.onclick = () => { d.rows.splice(i, 0, gone); $('#toast').hidden = true; if (drafts[shown] === d) draw(); };
      $('#toast').append(b);
    }
    else if ('plAdd' in x) { d.rows.push({name: '', topics: [], focus: false, circle: '', get: '', words: '', always: '', never: '', note: ''}); d.open = null; d.typed = true; draw(); const all = box().querySelectorAll('.pl-name'); all[all.length - 1].focus(); }
    else save();
  });
  window.addEventListener('resize', () => { if (shown) fitAll(); });
  window.addEventListener('beforeunload', e => { if (Object.values(drafts).some(d => d.typed)) e.preventDefault(); });
  return {show, close};
})();
