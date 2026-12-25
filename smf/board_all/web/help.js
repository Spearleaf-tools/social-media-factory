/* The Help tab: guides, what you can make, content styles, videos. Its words come from api/help (smf/board_all/help_view.py).
   app.js shows and hides its box, #view-help, and never redraws it; this file fills it and follows the address. */
(() => {                                                    // its names stay its own: every script here shares one page
const HELP_TABS = {help: 'Guides', make: 'What you can make', styles: 'Content styles', videos: 'Videos'};
const HELP_BASE = ownBoard ? '../../' : '';                 // Help is the app's, not one brand's
const helpBrand = () => (!noBrandYet() && current() || {}).plain || 'my brand';     // the name its sentences use
const cap1 = s => s[0].toUpperCase() + s.slice(1);

/* ---------- pieces ---------- */
const factRow = (x, chip) => `<div class="planrow"><div><b>${esc(cap1(x.name))}</b><small>${esc([x.for, x.setup].filter(Boolean).join(' '))}</small></div>${chip ? `<span class="chip line">${chip}</span>` : ''}</div>`;

/* The drawings: what the viewer sees, for the six styles most people use. Colours come from help.css, so they follow light and dark. */
const person = (x, y, k = 1) => `<g transform="translate(${x} ${y}) scale(${k})"><path class="d-body" d="M-36 74c0-32 14-46 36-46s36 14 36 46z"/><circle class="d-body" r="20"/></g>`;
const loaf = (x, y, k = 1) => `<g transform="translate(${x} ${y}) scale(${k})"><path class="d-loaf" d="M-34 0c0-24 68-24 68 0z"/><path class="d-line" d="M-14-9l6-7M2-9l6-7"/></g>`;
const panel = (x, y, w, h, t) => `<rect class="d-paper" x="${x}" y="${y}" width="${w}" height="${h}" rx="6"/>${t ? `<text class="d-text" x="${x + w / 2}" y="${y + h / 2 + 4}">${t}</text>` : ''}`;
const PICTURES = {
  'talk': ['One person looking straight at you, with a few words above their head.', panel(26, 26, 98, 28, 'Flat loaf?') + person(75, 116)],
  'voice and cutaways': ['A close shot of a loaf on a bench. No person, only a voice.', '<path class="d-line" d="M8 150h134"/>' + loaf(75, 149, 1.5) + '<path class="d-line" d="M45 48v14M55 40v30M65 46v18M75 34v42M85 46v18M95 40v30M105 48v14"/><text class="d-text" x="75" y="96">voice only</text>'],
  'screen show': ['A computer screen filling the picture, with a finger pointing at one line.', panel(20, 40, 110, 92) + '<path class="d-line" d="M32 58h52M32 74h86M32 90h70M32 106h80"/><rect class="d-mark" x="29" y="83" width="78" height="14" rx="4"/><path class="d-body" d="M92 178l4-58c1-9 13-9 14 0l2 28 18 6 4 24z"/>'],
  'asked': ['One person looking to the side, answering a question from somebody off camera.', panel(16, 28, 92, 28, 'Why is it flat?') + '<path class="d-paper" d="M24 55l-10 14 22-13z"/>' + person(92, 118) + '<path class="d-line" d="M72 118l-14 4"/>'],
  'prop or place': ['A loaf held up close to the lens, with the person behind it.', person(75, 72, .9) + loaf(75, 168, 1.6) + '<circle class="d-body" cx="22" cy="164" r="9"/><circle class="d-body" cx="128" cy="164" r="9"/>'],
  'react': ['A video playing in a box at the top, with the person below it saying what they think.', panel(22, 24, 106, 66) + loaf(75, 78, .9) + '<path class="d-mark" d="M68 34l16 8-16 8z"/>' + person(75, 134, .8)]
};
const picture = name => `<svg class="shot" viewBox="0 0 150 250" role="img" aria-label="${PICTURES[name][0]}"><rect class="d-phone" x="4" y="4" width="142" height="242" rx="20"/>${PICTURES[name][1]}<rect class="d-cap" x="26" y="202" width="98" height="22" rx="4"/><text class="d-capt" x="75" y="217">your words</text></svg>`;

/* ---------- the four tabs ---------- */
function helpGuides(d) {
  const tile = (k, name, what, page) => `<div class="tile guide"><span class="k">${k}</span><h3>${name}</h3><p>${what}</p><a class="btn sm" href="${HELP_BASE}help/${page}" target="_blank" rel="noopener">Open the guide</a></div>`;
  const row = s => { const waiting = s.items.filter(i => i.not_ready).length;
    return `<div class="planrow"><div><b>${esc(s.name)}</b><small>${s.items.map(i => esc(i.name + (i.not_ready ? ` (${i.not_ready.toLowerCase()})` : ''))).join(' · ')}</small></div><span class="chip ${waiting ? 'line' : ''}">${waiting ? `${s.items.length - waiting} of ${s.items.length} ready` : 'Ready'}</span></div>`; };
  return `<div class="grid3">${tile('Read first', 'Start Here', 'Setting up, your first week, what it costs, and what to do if something goes wrong.', 'start-here.html')}
      ${tile('Keep nearby', 'Playbook', 'Your week, step by step, with the sentence to say at each step.', 'playbook.html')}</div>
    ${sayBox('What can you do?')}
    <details class="box fold" id="features"><summary>Everything it can do, and what is ready on this computer</summary>${d.features.map(row).join('')}</details>`;
}
function helpMake(d) {
  const OPEN = ['W01', 'S01'];                              // one written post and one video open to begin with, to show what is inside
  const ways = d.styles.filter(s => !s.only_when_asked).map(s => `<b>${esc(cap1(s.name))}</b>: ${esc(s.for)}`).join('<br>');
  const entry = i => `<details class="entry" data-kind-id="${esc(i.id)}" ${OPEN.includes(i.id) ? 'open' : ''}><summary>${esc(i.label)}${i.not_ready ? ` <span class="chip line">${esc(i.not_ready)}</span>` : ''}</summary><div>
      <dl class="dl"><dt>When</dt><dd>${esc(i.when)}</dd><dt>It needs</dt><dd>${esc(i.needs)}</dd><dt>You get</dt><dd>${esc(i.gives)}</dd><dt>Good to know</dt><dd>${esc(i.note)}</dd>${i.id === 'S01' ? `<dt>Ways to film it</dt><dd>${ways}</dd>` : ''}</dl>${sayBox(i.prompt.replaceAll('[brand]', helpBrand()), true)}</div></details>`;
  return `<section class="sec"><div class="sec-h"><span class="label">Start with these</span><span class="note-sm">In the order you would do them</span></div>
      <div class="grid3">${d.starters.map((s, n) => `<div class="tile guide ${n ? '' : 'hl'}"><h3>${esc(s.name)}</h3><p>${esc(s.what)}</p>${s.note ? `<p class="note-sm">${esc(s.note)}</p>` : ''}${sayBox(s.say, n)}</div>`).join('')}</div></section>
    <section class="sec"><span class="label">Or ask for one thing</span><p class="lead">Pick a kind, open one, and copy its sentence into the chat with your AI. Nothing starts until you say it there.</p>
      ${d.kinds.map(k => `<details class="box kind" ${k.items.some(i => OPEN.includes(i.id)) ? 'open' : ''}><summary><b>${esc(k.name)}</b><span class="chip">${k.items.length} to choose from</span><small>${esc(k.hint)}</small></summary><div>${k.items.map(entry).join('')}</div></details>`).join('')}</section>`;
}
function helpStyles(d) {
  const shown = Object.keys(PICTURES).map(n => d.styles.find(s => s.name === n)).filter(s => s && d.sample[s.name]);
  const styleBox = (s, n) => {
    const x = d.sample[s.name], name = cap1(s.name), tag = l => l.own ? name : 'Talk';
    return `<section class="box styled" ${n ? '' : 'id="styleFirst"'}><div class="styletop">${picture(s.name)}<div class="stack"><h2>${esc(name)}</h2><p class="lead">${esc(s.for)}</p>
        <dl class="dl"><dt>What you do</dt><dd>${esc(s.setup)}</dd><dt>What the editor does</dt><dd>${esc(x.editor)}</dd></dl>${sayBox(`Write me some video scripts, filmed as ${name}.`, true)}</div></div>
      <div class="reel" aria-hidden="true">${x.lines.map((l, i) => `<span class="${l.own ? 'own' : ''}">${i + 1}<small>${esc(tag(l))}</small></span>`).join('')}</div>
      <details class="fold" ${n ? '' : 'open'}><summary>Read the example script, for a made-up bakery</summary><ol class="script">${x.lines.map((l, i) =>
        `<li><span class="fmt2">${i + 1}. ${esc(tag(l))}</span><p>“${esc(l.says)}”</p><small><b>You:</b> ${esc(l.you)}</small><small><b>On screen:</b> ${esc(l.on_screen)}</small></li>`).join('')}</ol></details></section>`;
  };
  const list = (label, rows) => `<section class="sec"><span class="label">${label}</span><div class="box snug">${rows}</div></section>`;
  return `<div class="split even"><p class="lead">A content style is how a video is filmed. Here is one short video, filmed ${shown.length} different ways, with the same message each time, so you can see what changes. It is an example for Maple &amp; Main, a made-up bakery.</p>${sayBox('What kinds of videos can I make?')}</div>
    ${shown.map(styleBox).join('')}
    ${list('More ways to film', d.styles.filter(s => !shown.includes(s)).map(s => factRow(s, s.only_when_asked && 'Only when you ask')).join(''))}
    <div class="split even">${list('Then choose how it\'s laid out', d.shapes.map(x => factRow(x)).join(''))}${list('And what it\'s for', d.jobs.map(x => factRow(x)).join(''))}</div>`;
}
const helpVideos = d => `<p class="lead">Short videos, one per topic. They open in a new tab.</p><div class="grid3">${d.videos.map(v =>
  `<a class="vid" href="${esc(v.url)}" target="_blank" rel="noopener noreferrer"><span class="slot" aria-hidden="true"></span><b>${esc(v.title)}</b><span class="note-sm">Opens in a new tab</span></a>`).join('')}</div>`;

function helpHTML(d) {
  const views = {help: helpGuides(d), make: helpMake(d), styles: helpStyles(d), ...(d.videos.length ? {videos: helpVideos(d)} : {})};
  const tour = d.stops ? `<br><button class="linkbtn" type="button" data-tour>Take the full tour</button> <span class="note-sm">${d.stops} short stops, about what each screen is for.</span>` : '';
  return hero('Help', 'What do you want <em>to do?</em>', 'Start with a big ask, like your next 30 days. Or read a guide, or see the ways to film.' + tour) +
    `<div class="subnav-wrap" id="helpTabs"><nav class="subnav" aria-label="Help">${Object.keys(views).map(k => `<a href="#${k}" data-help-tab="${k}">${HELP_TABS[k]}</a>`).join('')}</nav></div>
    <div class="wrap">${Object.entries(views).map(([k, html]) => `<div class="stack" data-help-view="${k}" hidden>${html}</div>`).join('')}</div>`;
}

/* ---------- putting it on the page ---------- */
const box = $('#view-help');
box.className = 'help';
let helpFor = null;                                         // the brand it was drawn for; null when the person has left
async function helpLoad(name) {
  if (!box.querySelector('#helpTabs')) box.innerHTML = '<div class="wrap"><p class="lead">Loading…</p></div>';
  let html;
  try { html = helpHTML(await api(HELP_BASE + 'api/help')); }
  catch (_) { html = hero('Help', 'Help could not be read', 'Reload the page to try again. If it keeps happening, tell your AI.'); }
  if (helpFor === name) { box.innerHTML = html; helpShow(); }
}
function helpShow() {
  const tab = location.hash.slice(1);
  if (!SNAP) return;                                        // not known yet whose Help it is; the first drawing of #main comes back here
  if (!(tab in HELP_TABS)) { helpFor = null; return; }      // the next visit reads it afresh, so what is ready is never old
  if (helpFor !== helpBrand()) { helpFor = helpBrand(); helpLoad(helpFor); }
  const on = box.querySelector(`[data-help-view="${tab}"]`) ? tab : 'help';
  box.querySelectorAll('[data-help-view]').forEach(v => v.hidden = v.dataset.helpView !== on);
  box.querySelectorAll('[data-help-tab]').forEach(a => a.setAttribute('aria-current', a.dataset.helpTab === on ? 'page' : 'false'));
}
new MutationObserver(helpShow).observe(main, {childList: true});         // app.js draws #main at every change of address or brand
helpShow();
})();
