/* Home's welcome (before there is a brand), the seven-step path, and two pieces every screen uses: the box with a sentence
   to say to the AI, and what an empty screen shows. The steps and the next step come from smf/board_all/path.py.
   Loaded after app.js and decide.js and uses their helpers. */
const PLAN_SAY = 'Plan my next 30 days of content.', SETUP_SAY = 'Set up my brand.';
const COPIED = "Copied. Paste it into your AI's chat. Nothing starts until you do.";
const noBrandYet = () => !SNAP.own && !ownBoard;
const fresh = () => noBrandYet() && !SNAP.clients.some(c => c.items_total);        // and the example brand holds no work either

/* ---------- "say this to your AI": sayBox(sentence) draws it, and any element with data-say copies its sentence ---------- */
function sayBox(sentence, quiet) {
  return `<div class="say"><span class="label">Say this to ${esc(theAI())}</span><div class="say-row"><p class="say-line">${esc(sentence)}</p><button class="btn ${quiet ? '' : 'ink'}" type="button" data-say="${esc(sentence)}">Copy</button></div></div>`;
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

/* ---------- an empty screen: what will be here and who makes it, then the one next step ---------- */
const nextSay = () => { const cs = inScope(); return noBrandYet() ? SETUP_SAY : cs.length === 1 ? cs[0].next.say : "What's next?"; };
const emptyHTML = (title, what, say) => `<div class="later"><h3>${title}</h3><p class="lead">${what}</p>${sayBox(noBrandYet() ? SETUP_SAY : say || nextSay())}</div>`;

/* ---------- the path ---------- */
const setupLink = () => SNAP.setup_open ? (ownBoard ? '../../' : '') + 'onboarding' : '#settings';
const goTo = (c, go) => ({review: brandPage(c.key, ''), details: brandPage(c.key, 'board-details'), setup: setupLink()}[go] || '#' + go);
const STEP_GO = ['setup', 'plan', 'scripts', 'shoot', 'review', 'calendar', 'results'];
function stepsHTML(c) {
  return `<div class="flow path">${SNAP.path.map((s, i) => {
    const r = c.path[i], on = c.next.step === i;
    const open = i ? i === 1 || r.state !== 'not yet' : inApp;
    const inside = `${on ? '<span class="pill">You are here</span>' : ''}<span class="k">Step ${i + 1}</span><b>${esc(s.name)}</b><span class="o">${esc(r.detail || s.what)}</span>${r.says ? `<span class="chip ${r.state === 'done' ? 'line' : r.state === 'not yet' ? 'bare' : 'or'}">${esc(r.says)}</span>` : ''}`;
    return open ? `<a class="stage plain ${on ? 'bn' : ''}" href="${esc(goTo(c, STEP_GO[i]))}">${inside}</a>` : `<div class="stage ${on ? 'bn' : ''}">${inside}</div>`;
  }).join('')}</div>`;
}
function nextHTML(c) {                      // one black button on Home: the first task's, or this one when there is no task
  const n = c.next, button = n.go && (n.go !== 'setup' || SNAP.setup_open), [task] = tasksOf([c]), below = task && task.step === n.step;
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

/* ---------- the welcome: one job, so one main button. Everything else on it is quiet ---------- */
function welcome() {
  const open = SNAP.setup_open;
  return hero('Welcome to the Social Media Factory', 'Your next 30 days of content, <em>in your words</em>', 'Nothing goes out until you say yes.') + `<div class="wrap">
    <section class="sec" style="max-width:760px"><h2>${open ? 'Your brand setup is open' : 'Set up your brand'}</h2>
      <p class="lead">${open ? 'Carry on where you left off. What you typed is kept.' : 'Your AI reads your website first, if you have one, so there is less to type. Then a few short steps open in this app for you to correct.'}</p>
      ${open ? '<a class="btn ink" href="onboarding" style="align-self:flex-start">Carry on with setup</a>' : sayBox(SETUP_SAY) + '<p class="note-sm">Paste it into the chat with your AI, the one that has your Social Media Factory folder open.</p>'}
      <button class="linkbtn" type="button" data-tour="short">Or take the short tour first</button></section>
    <ol class="pathline" aria-label="The whole path">${SNAP.path.map((s, i) => `<li ${i ? '' : 'class="on"'}>${esc(s.name)}</li>`).join('')}</ol>
    <p class="foot">Everything here runs on your computer.</p></div>`;
}
