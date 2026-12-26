/* Home's welcome (before there is a brand), the seven-step path, and two pieces every screen uses: the box with a sentence
   to say to the AI, and what an empty screen shows. The steps and the next step come from smf/board_all/path.py.
   Loaded after app.js and decide.js and uses their helpers. */
const COPIED = "Copied. Paste it into your AI's chat. Nothing starts until you do.";
const noBrandYet = () => !SNAP.own && !ownBoard;
const fresh = () => noBrandYet() && !SNAP.clients.some(c => c.items_total);        // and the example brand holds no work either

/* ---------- "say this to your AI": sayBox(sentence) draws it, and any element with data-say copies its sentence.
   The sentences are in smf/board_all/asks.json, and each one names the brand that is open. ---------- */
const brandName = c => (c = c || current()) ? c.plain || c.name : noBrandYet() ? 'my brand' : 'one of my brands (ask me which)';
const forBrand = (sentence, c) => sentence.replaceAll('[brand]', () => noBrandYet() ? 'my brand' : brandName(c));
const ask = (name, c) => forBrand(SNAP.asks[name], c);
/* A long sentence shows its opening, and Copy still gives all of it. Its first full stop is looked for from the 60th letter on,
   so one inside a brand's name ("Dr. Lee Dental") does not end it. sayCut is 0 when all of it is shown. */
const sayCut = s => { if (s.length <= 220) return 0; const end = s.slice(60, 170).search(/[.?](?=\s)/); return end < 0 ? s.lastIndexOf(' ', 150) : 61 + end; };
const sayWords = (s, cut = sayCut(s)) => cut ? `${esc(s.slice(0, cut))}<span class="say-dots"></span><span class="say-rest" hidden>${esc(s.slice(cut))}</span>` : esc(s);
const sayAll = s => sayCut(s) ? '<button class="linkbtn" type="button" data-say-all aria-expanded="false">Show all of it</button>' : '';
function sayBox(sentence, quiet) {
  sentence = forBrand(sentence);
  return `<div class="say"><span class="label">Say this to ${esc(theAI())}</span><div class="say-row"><p class="say-line">${sayWords(sentence)}</p>${sayAll(sentence)}<button class="btn ${quiet ? '' : 'ink'}" type="button" data-say="${esc(sentence)}">Copy</button></div></div>`;
}
function stayToast(m) {                     // stays until it is closed: it says what to do next, in another window
  toast(m); clearTimeout(toastT);
  const b = document.createElement('button');
  b.type = 'button'; b.className = 'btn sm'; b.textContent = 'Close'; b.style.marginLeft = '10px';
  b.onclick = () => { $('#toast').hidden = true; };
  $('#toast').append(b);
}
const copySay = text => copyText(text, COPIED, TOUR ? tourSay : stayToast);        // the one helper for every sentence to say to the AI
document.addEventListener('click', e => { const t = e.target.closest('[data-say]'); if (t) copySay(t.dataset.say); });
document.addEventListener('click', e => {
  const t = e.target.closest('[data-say-all]'), rest = t && t.closest('.say, .banner').querySelector('.say-rest');
  if (!rest) return;
  rest.hidden = !rest.hidden; t.setAttribute('aria-expanded', String(!rest.hidden)); t.textContent = rest.hidden ? 'Show all of it' : 'Show less';
});

/* ---------- an empty screen: what will be here and who makes it, then the one next step ---------- */
const nextSay = () => { const cs = inScope(); return noBrandYet() ? SNAP.asks.setup : cs.length === 1 ? cs[0].next.say : ask('next'); };
const emptyHTML = (title, what, say) => `<div class="later"><h3>${title}</h3><p class="lead">${what}</p>${sayBox(noBrandYet() ? SNAP.asks.setup : say || nextSay())}</div>`;

/* ---------- the path ---------- */
const appTop = ownBoard ? '../../' : '';
const setupIsFor = c => SNAP.setup_open && SNAP.setup_brand === c.key;            // never another brand's, or a new one's
const goTo = (c, go) => ({review: brandPage(c.key, ''), details: brandPage(c.key, 'board-details'), setup: setupIsFor(c) ? appTop + 'onboarding' : '#settings'}[go] || '#' + go);
const STEP_GO = ['setup', 'plan', 'scripts', 'shoot', 'review', 'calendar', 'results'];
function stepsHTML(c) {
  return `<div class="flow path">${SNAP.path.map((s, i) => {
    const r = c.path[i], on = c.next.step === i;
    const open = (i ? i === 1 || r.state !== 'not yet' : inApp) &&
      (STEP_GO[i] !== 'review' || c.batches.some(b => b.items.some(x => x.id.startsWith('post:'))));      // a clip or a script can start this step: there is no post to open
    const inside = `${on ? '<span class="pill">You are here</span>' : ''}<span class="k">Step ${i + 1}</span><b>${esc(s.name)}</b><span class="o">${esc(r.detail || s.what)}</span>${r.says ? `<span class="chip ${r.state === 'done' ? 'line' : r.state === 'not yet' ? 'bare' : 'or'}">${esc(r.says)}</span>` : ''}`;
    return open ? `<a class="stage plain ${on ? 'bn' : ''}" href="${esc(goTo(c, STEP_GO[i]))}">${inside}</a>` : `<div class="stage ${on ? 'bn' : ''}">${inside}</div>`;
  }).join('')}</div>`;
}
function nextHTML(c) {                      // one black button on Home: the first task's, or this one when there is no task
  const n = c.next, button = n.go && (n.go !== 'setup' || setupIsFor(c)), [task] = tasksOf([c]), below = task && task.step === n.step;
  return `<div class="nextrow"><p class="lead"><b>Next:</b> ${esc(n.sentence)}</p>${button && !below ? `<a class="btn ${task ? '' : 'ink'}" href="${esc(goTo(c, n.go))}">${esc(n.button)}</a>` : ''}</div>${button || below ? '' : sayBox(n.say, task)}`;
}
function nextUp(cs) {                       // the first thing on Home: one next step for each brand
  if (cs.length > 1) return `<section class="sec"><span class="label">Where each brand is</span><div class="box snug">${cs.map(c => `<div class="prow named"><span class="who">${esc(c.name)}</span><div><b>${c.next.step === null ? 'Needs a look' : `Step ${c.next.step + 1} of ${SNAP.path.length}: ${esc(SNAP.path[c.next.step].name)}`}</b><div class="s">${esc(c.next.sentence)}</div></div><button class="btn sm" type="button" data-scope-go="${esc(c.key)}">Open</button></div>`).join('')}</div></section>`;
  return cs.map(c => `<section class="sec">${nextHTML(c)}</section>`).join('');
}
function pathHTML(cs) {                     // where that brand stands; with several, each one's row above says it
  return cs.filter(c => cs.length === 1 && c.path.length).map(c => `<section class="sec" id="path"><span class="label">Where you are</span>${stepsHTML(c)}
    ${c.batches.some(b => b.items.some(i => i.id.startsWith('earlier:'))) ? '<p class="note-sm">Work brought in from before is not counted in these steps. Your tasks count it.</p>' : ''}</section>`).join('');
}

/* ---------- a new brand, from the brand menu: the setup the chat opens, on an empty page. Several can be unfinished ---------- */
const addNote = () => { const n = (SNAP.setups || []).length; return n ? (n === 1 ? 'One setup is' : n + ' setups are') + ' not finished yet' : 'Six short steps, right here'; };
async function openSetup(mark) {
  if (openSetup.busy) return;
  openSetup.busy = true; toast('Opening the setup…');
  try { await api(appTop + 'api/setup/open', {setup: mark}); location.href = appTop + 'onboarding'; }
  catch (e) { toast(e.message); }
  finally { openSetup.busy = false; }
}
function addBrand() {
  const all = SNAP.setups || [], building = all.find(s => s.state === 'building'), old = $('#askBox');
  if (!all.length) return openSetup('');
  if (old) old.remove();
  const name = s => (s.brand ? 'changes to ' : '') + (s.name || 'a brand with no name yet');
  const says = s => ({answering: `Last saved ${ago(s.saved)}.`, ready: 'Your answers are in. Your AI builds it next.', building: 'Your AI is building it now.'}[s.state]);
  const go = (s, ink) => `<button class="btn ${ink ? 'ink' : ''}" type="button" data-setup="${esc(s.mark)}">${s.state === 'answering' ? 'Carry on with it' : 'Open it'}</button>`;
  const fresh = building ? '' : '<button class="btn" type="button" data-setup="">Start a new brand</button>', later = '<button class="linkbtn" type="button" data-setup-later>Not now</button>';
  const box = document.createElement('dialog');
  box.id = 'askBox'; box.className = 'askbox'; box.setAttribute('aria-labelledby', 'askTitle');
  box.innerHTML = `<div class="sec"><h2 id="askTitle">Carry on, or start a new one?</h2>
    ${all.length === 1 ? `<p class="lead">You have a setup that is not finished: <b>${esc(name(all[0]))}</b>. ${says(all[0])}</p><div class="btnrow">${go(all[0], true)}${fresh}${later}</div>`
      : `<p class="lead">You have ${all.length} setups that are not finished.</p><div>${all.map(s => `<div class="prow named"><div><b>${esc(name(s))}</b><div class="s">${says(s)}</div></div>${go(s)}</div>`).join('')}</div><div class="btnrow">${fresh}${later}</div>`}
    <p class="note-sm">${building ? 'You can start a new brand when your AI is done.' : `If you start a new one, ${all.length === 1 ? 'this one is' : 'these are'} kept. You can come back here any time.`}</p></div>`;
  document.body.append(box);
  box.addEventListener('close', () => box.remove());
  box.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    box.close(); if ('setup' in b.dataset) openSetup(b.dataset.setup);
  });
  box.showModal();
}
document.addEventListener('click', e => { if (e.target.closest('[data-add-brand]')) { closeSwitch(); addBrand(); } });

/* ---------- the welcome: one job, so one main button. Everything else on it is quiet ---------- */
function welcome() {
  const open = SNAP.setup_open, kept = !open && (SNAP.setups || []).length;
  return hero('Your next 30 days of content, <em>in your words</em>', 'Welcome to the Social Media Factory. Nothing goes out until you say yes.') + `<div class="wrap">
    <section class="sec" style="max-width:760px"><h2>${open ? 'Your brand setup is open' : kept ? 'Your brand setup is not finished' : 'Set up your brand'}</h2>
      <p class="lead">${open || kept ? 'Carry on where you left off. What you typed is kept.' : 'Your AI reads your website first, if you have one, so there is less to type. Then a few short steps open in this app for you to correct.'}</p>
      ${open ? '<a class="btn ink" href="onboarding" style="align-self:flex-start">Carry on with setup</a>' : kept ? '<button class="btn ink" type="button" data-add-brand style="align-self:flex-start">Carry on with setup</button>' : sayBox(SNAP.asks.setup) + '<p class="note-sm">Paste it into the chat with your AI, the one that has your Social Media Factory folder open.</p>'}
      <button class="linkbtn" type="button" data-tour>Or take a quick look around first</button></section>
    <ol class="pathline" aria-label="The whole path">${SNAP.path.map((s, i) => `<li ${i ? '' : 'class="on"'}>${esc(s.name)}</li>`).join('')}</ol>
    <p class="foot">Everything here runs on your computer.</p></div>`;
}
