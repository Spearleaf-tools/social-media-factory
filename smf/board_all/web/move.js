/* Board: drag a batch card (or use "Move all to…") to change how it's made, approve it, or mark it filmed.
   Every move asks to confirm first and comes with Undo. */
const MOVABLE = ['filmed', 'long', 'conv', 'solo', 'stills'];
const STEP_OP = {'draft>approved': ['approve'], 'approved>recorded': ['recorded'], 'draft>recorded': ['approve', 'recorded']};
let pendingMove = null;

function planMove(key, toMade, toStage) {
  const x = cardsFor(inScope()).find(c => c.key === key); if (!x) return null;
  const steps = [];
  if (toMade && toMade !== x.made) {
    if (!MOVABLE.includes(x.made) || !MOVABLE.includes(toMade)) return {error: 'Only scripted videos can change how they\'re made.'};
    steps.push({op: 'made', extra: {made: toMade}, ids: x.items.map(i => i.id), say: `to ${SNAP.made[toMade]}`});
  }
  if (toStage && toStage !== x.stage) {
    const ops = STEP_OP[x.stage + '>' + toStage];
    if (!ops) return {error: 'From the board you can approve scripts and mark them filmed. Scheduling and posting happen in the tools.'};
    if (ops.includes('approve')) return {error: 'To approve a batch, open its card and press Approve all: it lists every title before anything is approved.'};
    const ids = x.items.filter(i => !WITH_AI.some(f => i.flags.includes(f))).map(i => i.id);
    if (!ids.length) return {error: `Nothing in that card can move: everything in it is parked or with ${theAI()}.`};
    ops.forEach(op => steps.push({op, ids, say: op === 'approve' ? 'approved' : 'marked filmed'}));
  }
  if (!steps.length) return null;
  const what = `${x.n} ${x.n === 1 ? 'item' : 'items'} in "${x.batch}"`;
  const text = steps[0].op !== 'made' ? `Mark ${what} filmed?` : `Move ${what} ${steps[0].say}${steps[1] ? ', then mark filmed' : ''}?`;
  return {x, steps, text};
}
function askMove(plan) {
  if (!plan) return;
  if (plan.error) { toast(plan.error); return; }
  pendingMove = plan;
  let bar = $('#movebar');
  if (!bar) { bar = document.createElement('div'); bar.id = 'movebar'; bar.className = 'toast movebar'; document.body.appendChild(bar); }
  bar.innerHTML = `<span>${esc(plan.text)}</span> <button type="button" class="btn sm" id="moveYes">Move</button> <button type="button" class="btn sm" id="moveNo">Cancel</button>`;
  bar.hidden = false;
}
async function doMove() {
  const p = pendingMove; pendingMove = null; const bar = $('#movebar'); if (bar) bar.hidden = true; if (!p) return;
  const saved = [];
  for (const s of p.steps) if (!await act(p.x.client.key, s.op, s.ids, s.op === 'made' ? 'Moved from the board' : 'From the board', s.extra || null,
    `${p.x.n} ${p.x.n === 1 ? 'item' : 'items'} ${s.say}.`, saved)) return;
}
function moveMenu(x) {
  if (!MOVABLE.includes(x.made)) return '';
  const lanes = MOVABLE.filter(m => m !== x.made);
  const next = {draft: [['approved', 'Approved'], ['recorded', 'Filmed']], approved: [['recorded', 'Filmed']]}[x.stage] || [];
  return `<select class="movesel" data-move-key="${esc(x.key)}" aria-label="Move this batch"><option value="">Move all ${x.n} to…</option><optgroup label="How it's made">${lanes.map(m => `<option value="made:${m}">${esc(SNAP.made[m])}</option>`).join('')}</optgroup>${next.length ? `<optgroup label="Stage">${next.map(([k, l]) => `<option value="stage:${k}">${l}</option>`).join('')}</optgroup>` : ''}</select>`;
}

document.addEventListener('dragstart', e => {
  const c = e.target.closest && e.target.closest('[data-drag]'); if (!c) return;
  e.dataTransfer.setData('text/plain', c.dataset.drag); e.dataTransfer.effectAllowed = 'move'; c.classList.add('dragging');
});
document.addEventListener('dragend', () => document.querySelectorAll('.dragging,.dropok').forEach(el => el.classList.remove('dragging', 'dropok')));
document.addEventListener('dragover', e => {
  const cell = e.target.closest && e.target.closest('[data-drop-made]'); if (!cell) return;
  e.preventDefault();
  document.querySelectorAll('.dropok').forEach(el => el !== cell && el.classList.remove('dropok'));
  cell.classList.add('dropok');
});
document.addEventListener('drop', e => {
  const cell = e.target.closest && e.target.closest('[data-drop-made]'); if (!cell) return;
  e.preventDefault(); cell.classList.remove('dropok');
  askMove(planMove(e.dataTransfer.getData('text/plain'), cell.dataset.dropMade, cell.dataset.dropStage));
});
document.addEventListener('change', e => {
  if (!e.target.dataset || !e.target.dataset.moveKey) return;
  const v = e.target.value; e.target.value = '';
  if (!v) return;
  const [kind, val] = v.split(':');
  askMove(planMove(e.target.dataset.moveKey, kind === 'made' ? val : null, kind === 'stage' ? val : null));
});
document.addEventListener('click', e => {
  if (e.target.id === 'moveYes') doMove();
  if (e.target.id === 'moveNo') { pendingMove = null; const bar = $('#movebar'); if (bar) bar.hidden = true; }
});
