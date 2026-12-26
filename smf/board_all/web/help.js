/* The Help tab, and the three tabs under Plan (what you can make, content styles, skills). Their words come from api/help (smf/board_all/help_view.py).
   app.js shows and hides its box, #view-help, and never redraws it; this file fills it and follows the address. */
(() => {                                                    // its names stay its own: every script here shares one page
const HELP_TABS = {help: 'Help', videos: 'Videos'}, DRAWN = [...Object.keys(HELP_TABS), 'make', 'styles', 'skills'];
const HELP_BASE = ownBoard ? '../../' : '';                 // Help is the app's, not one brand's
const helpBrand = () => forBrand('[brand]');               // the name its sentences use
const cap1 = s => s[0].toUpperCase() + s.slice(1);

/* ---------- pieces ---------- */
const factRow = x => `<div class="planrow"><div><b>${esc(cap1(x.name))}</b><small>${esc(x.for)}</small></div></div>`;

/* The drawings: what the viewer sees, for each content style. Colors come from help.css, so they follow light and dark. */
const person = (x, y, k = 1) => `<g transform="translate(${x} ${y}) scale(${k})"><path class="d-body" d="M-36 74c0-32 14-46 36-46s36 14 36 46z"/><circle class="d-body" r="20"/></g>`;
const loaf = (x, y, k = 1) => `<g transform="translate(${x} ${y}) scale(${k})"><path class="d-loaf" d="M-34 0c0-24 68-24 68 0z"/><path class="d-line" d="M-14-9l6-7M2-9l6-7"/></g>`;
const words = (x, y, t, how = 'd-text') => `<text class="${how}" x="${x}" y="${y}">${t}</text>`;
const note = (x, y, t) => words(x, y, t, 'd-note');           // what a part is, left out of the small drawings at the top
const panel = (x, y, w, h, t = '', how = '') => `<rect class="d-paper ${how}" x="${x}" y="${y}" width="${w}" height="${h}" rx="5"/>${t ? words(x + w / 2, y + h / 2 + 4, t) : ''}`;
const mic = (x, y) => `<path class="d-line" d="M${x} ${y + 6}v20"/><circle class="d-mark" cx="${x}" cy="${y}" r="5"/>`;
const wave = y => `<path class="d-line" d="${Array.from({length: 17}, (_, i) => { const h = [4, 8, 12, 6, 10][i % 5]; return `M${27 + i * 6} ${y - h}v${2 * h}`; }).join('')}"/>`;
const arrow = (x1, y1, x2, y2) => `<path class="d-line" d="M${x1} ${y1}L${x2} ${y2}"/><circle class="d-mark" cx="${x2}" cy="${y2}" r="4"/>`;
const rows = (names, y, step, filled) => names.map((n, i) => panel(16, y + i * step, 20, step - 3, n) + panel(39, y + i * step, 95, step - 3, '', 'd-soft') + (filled[i] || '')).join('');
const PICTURES = {
  'talk': ['One person talking to the camera, with a written hook, a picture and a label over them.', panel(20, 14, 110, 24, 'Flat loaf?') + person(80, 128, .88) + panel(12, 48, 56, 44) + loaf(40, 82, .65) + panel(92, 72, 48, 20, 'Warm') + note(40, 104, 'picture over you') + note(116, 104, 'label')],
  'point': ['One person pointing up at an empty space where a picture will land.', panel(74, 18, 62, 52, '', 'd-dash') + words(105, 41, 'picture') + words(105, 55, 'lands here') + person(54, 122, .95) + arrow(84, 164, 104, 80) + note(120, 128, 'you point')],
  'asked': ['A question as text at the top, a small helper asking it, and one person answering.', panel(12, 14, 126, 30, 'Why is it flat?') + `<g class="d-dash">${person(30, 70, .46)}</g>` + note(32, 117, 'helper,') + note(32, 128, 'on or off') + note(32, 139, 'camera') + person(94, 118, .95)],
  'podcast': ['Two people with a microphone each, one above the other as on a video call. A bar above shows one short clip cut from a long recording.', panel(16, 13, 118, 9) + '<rect class="d-cap" x="62" y="13" width="24" height="9"/>' + note(75, 33, 'a clip from a long recording') + panel(16, 40, 118, 74) + person(75, 64, .64) + mic(108, 86) + note(32, 53, 'host') + panel(16, 119, 118, 74) + person(75, 143, .64) + mic(108, 165) + note(33, 132, 'guest')],
  'screen show': ['A computer screen filmed close with a phone, one step circled, and a small picture of the person who opens and closes the video.', panel(12, 16, 126, 100) + '<path class="d-line" d="M24 34h76M24 48h100M24 62h84M24 76h60"/>' + panel(26, 86, 66, 18, 'overnight') + '<ellipse class="d-mark" cx="59" cy="95" rx="42" ry="17"/>' + note(75, 129, 'phone held close to the screen') + panel(88, 136, 48, 58) + person(112, 158, .46) + note(48, 162, 'you, to open') + note(48, 173, 'and to close')],
  'prop or place': ['A person holding a real loaf up to the lens.', panel(24, 14, 102, 24, 'Flat loaf?') + person(75, 66, .95) + loaf(75, 176, 1.65) + '<circle class="d-body" cx="17" cy="172" r="8"/><circle class="d-body" cx="133" cy="172" r="8"/>' + note(75, 192, 'the real thing, held to the lens')],
  'characters': ['The same person twice in one frame, side by side, with a label over each head and vs between them.', '<path class="d-soft d-dash" d="M75 16v146"/>' + panel(9, 38, 62, 20, 'Customer') + panel(79, 38, 62, 20, 'Baker') + person(40, 94, .8) + person(110, 94, .8) + '<circle class="d-paper" cx="75" cy="112" r="11"/>' + words(75, 116, 'vs') + note(75, 174, 'same person, filmed twice') + note(75, 186, 'the camera never moves')],
  'voice and cutaways': ['A clip of a loaf fills the screen while a sound wave shows the voice still talking.', panel(12, 14, 126, 122) + words(75, 38, 'a clip') + note(75, 50, 'no face') + '<path class="d-line" d="M20 122h110"/>' + loaf(75, 121, 1.35) + wave(162) + note(75, 190, 'your voice keeps going')],
  'react': ['One person reacting. The original plays in a box at the lower right, and a verdict card is at the top.', panel(14, 13, 122, 36) + words(75, 31, 'HALF RIGHT', 'd-text d-big') + note(75, 43, 'verdict card') + person(48, 98, .98) + panel(82, 104, 56, 88) + '<path class="d-mark" d="M102 130l18 12-18 12z"/>' + note(110, 178, 'the original')],
  'ai two voices': ['An AI voice asks a question at the top. A second AI voice answers below, over a photo.', panel(12, 14, 66, 18, 'Customer') + note(110, 27, 'AI voice') + panel(12, 38, 126, 30, 'Why is it flat?') + wave(84) + '<path class="d-soft" d="M10 102h130"/>' + panel(12, 110, 40, 18, 'You') + note(98, 123, 'AI voice, or a copy') + panel(48, 132, 54, 60) + person(75, 156, .48) + note(122, 166, 'a photo')],
  'ai narrator': ['A picture and a card with words, over a sound wave for one voice. No face.', panel(14, 14, 122, 82) + words(75, 36, 'a picture') + loaf(75, 84, 1.1) + panel(14, 104, 122, 34, 'Fridge overnight') + wave(162) + note(75, 190, 'one voice, no face')],
  'kinetic text': ['Large words on a grid, with no face.', '<path class="d-soft" d="M34 12v154M62 12v154M90 12v154M118 12v154M10 40h130M10 70h130M10 100h130M10 130h130M10 160h130"/>' + words(75, 74, 'TOO', 'd-text d-huge') + words(75, 104, 'WARM', 'd-text d-huge') + panel(24, 122, 102, 28, 'FRIDGE FIRST') + note(75, 178, 'words move, no face')],
  'ranking': ['A person pointing at a board above them. Its rows fill in one at a time, from the bottom.', panel(10, 12, 130, 88) + rows(['1', '2', '3'], 17, 27, {1: note(86, 60, 'filling in'), 2: words(86, 87, 'More flour')}) + person(52, 132, .82) + arrow(80, 166, 104, 108) + note(118, 146, 'row by row')],
  'tier list': ['A person pointing at a chart with rows S, A, B, C and D. One thing is dropping into a row.', panel(10, 12, 130, 104) + rows(['S', 'A', 'B', 'C', 'D'], 16, 20, {0: panel(43, 18, 40, 13, 'fridge'), 2: panel(43, 58, 40, 13, 'water', 'd-dash') + note(110, 68, 'dropping in'), 3: panel(43, 78, 40, 13, 'pan'), 4: panel(43, 98, 40, 13, 'flour')}) + person(52, 142, .7) + arrow(76, 172, 106, 122) + note(118, 154, 'you point')]
};
const picture = id => `<svg class="shot" viewBox="0 0 150 250" role="img" aria-label="${PICTURES[id][0]}"><rect class="d-phone" x="4" y="4" width="142" height="242" rx="20"/>${PICTURES[id][1]}<rect class="d-cap" x="26" y="204" width="98" height="20" rx="4"/>${words(75, 218, 'captions', 'd-capt')}</svg>`;

/* ---------- the tabs ---------- */
function guideTiles() {
  const tile = (k, name, what, page) => `<div class="tile guide"><span class="k">${k}</span><h3>${name}</h3><p>${what}</p><a class="btn sm" href="${HELP_BASE}help/${page}" target="_blank" rel="noopener">Open the guide</a></div>`;
  return tile('Read first', 'Start Here', 'Setting up, your first week, what it costs, and what to do if something goes wrong.', 'start-here.html')
    + tile('Keep nearby', 'Playbook', 'Your week, step by step, with the sentence to say at each step.', 'playbook.html');
}
function helpGuides(d) {
  return `<div class="grid3">${d.stops ? '<div class="tile guide hl"><span class="k">About a minute</span><h3>Show me around</h3><p>Points at the parts of this app one by one, on your own screens, and says what each is for.</p><button class="btn sm ink" type="button" data-tour>Start</button></div>' : ''}${guideTiles()}</div>
    <section class="sec"><span class="label">Find your question</span><div class="box snug">${d.answers.map(a => `<details class="entry"><summary>${esc(a.q)}</summary><div><p>${esc(a.a)}</p>${sayBox(a.say, true)}</div></details>`).join('')}</div></section>
    <section class="sec"><span class="label">Not on the list?</span>${sayBox(SNAP.asks.can)}<p class="lead"><a href="#skills">See everything it can do, and what is ready on this computer</a></p></section>`;
}
function helpSkills(d) {
  const count = n => `${n} skill${n === 1 ? '' : 's'}`;
  const state = s => { const n = s.gives.length, left = s.gives.filter(g => g.not_ready);
    return !n ? '<span class="chip or">New</span>' : !left.length ? '<span class="chip">Ready</span>' : `<span class="chip line">${left.length < n ? `${n - left.length} of ${n} ready` : esc(left[0].not_ready)}</span>`; };
  const card = s => `<details class="box kind" data-skill="${esc(s.id)}"><summary><b>${esc(s.name)}</b>${state(s)}<small>${esc(s.what || 'Its file does not say what it does yet.')}${s.extra && !/^optional/i.test(s.what) ? ' <i>Optional extra.</i>' : ''}</small></summary><div class="stack">
      ${s.gives.length ? `<div>${s.gives.map(g => `<div class="planrow"><div><b>${esc(g.name)}</b><small>${esc(g.output)}</small>${g.needs === 'nothing' ? '' : `<small><b>Needs:</b> ${esc(g.needs)}</small>`}</div>${g.not_ready && s.gives.length > 1 ? `<span class="chip line">${esc(g.not_ready)}</span>` : ''}</div>`).join('')}</div>` : ''}
      ${s.phrases.length ? `<p class="note-sm">It also starts when you say: ${s.phrases.map(p => `“${esc(p)}”`).join(', ')}</p>` : ''}${sayBox(s.say, true)}</div></details>`;
  return `<p class="lead">A skill is one job your AI knows how to do from start to finish. All ${d.skills.flatMap(g => g.skills).length} are here, in the order you would use them. Add a new one and its card shows here by itself.</p>
    <div class="skillnav">${d.skills.map(g => `<button class="btn sm" type="button" data-skill-go="${esc(g.id)}">${esc(g.name)} <span class="num">${g.skills.length}</span></button>`).join('')}</div>
    ${d.skills.map(g => `<section class="sec" data-skill-group="${esc(g.id)}"><div class="sec-h"><h2>${esc(g.name)}</h2><span class="note-sm">${count(g.skills.length)}</span></div><p class="lead">${esc(g.about)}</p><div class="skillgrid">${g.skills.map(card).join('')}</div></section>`).join('')}`;
}
function helpMake(d) {
  const OPEN = ['W01', 'S01'];                              // one written post and one video open to begin with, to show what is inside
  const ways = d.styles.filter(s => !s.only_when_asked).map(s => `<b>${esc(cap1(s.label || s.name))}</b>: ${esc(s.for)}`).join('<br>');
  const entry = i => `<details class="entry" data-kind-id="${esc(i.id)}" ${OPEN.includes(i.id) ? 'open' : ''}><summary>${esc(i.label)}${i.not_ready ? ` <span class="chip line">${esc(i.not_ready)}</span>` : ''}</summary><div>
      <dl class="dl"><dt>When</dt><dd>${esc(i.when)}</dd><dt>It needs</dt><dd>${esc(i.needs)}</dd><dt>You get</dt><dd>${esc(i.gives)}</dd><dt>Good to know</dt><dd>${esc(i.note)}</dd>${i.id === 'S01' ? `<dt>Ways to film it</dt><dd>${ways}</dd>` : ''}</dl>${sayBox(i.prompt, true)}</div></details>`;
  return `<section class="sec"><div class="sec-h"><span class="label">Start with these</span><span class="note-sm">In the order you would do them, for ${esc(helpBrand())}</span></div>
      <div class="grid3">${d.starters.map((s, n) => `<div class="tile guide ${n ? '' : 'hl'}"><h3>${esc(s.name)}</h3><p>${esc(s.what)}</p>${s.note ? `<p class="note-sm">${esc(s.note)}</p>` : ''}${s.ask === 'plan' ? '<p><a href="#plan">See your plan, or an example of one</a></p>' : ''}${sayBox(s.say, n)}</div>`).join('')}</div></section>
    <section class="sec"><span class="label">Or ask for one thing</span><p class="lead">Pick a kind, open one, and copy its sentence into the chat with your AI. Nothing starts until you say it there.</p>
      ${d.kinds.map(k => `<details class="box kind" ${k.items.some(i => OPEN.includes(i.id)) ? 'open' : ''}><summary><b>${esc(k.name)}</b><span class="chip">${k.items.length} to choose from</span><small>${esc(k.hint)}</small></summary><div>${k.items.map(entry).join('')}</div></details>`).join('')}</section>
    ${typeof MCExplore !== 'undefined' ? MCExplore.door('map') : ''}
    <section class="sec"><span class="label">Guides to keep beside you</span><div class="grid3">${guideTiles()}</div></section>`;
}
const LOOKS = [['film', 'You film it', 'What you do on camera. The words stay yours in every one.'],
  ['none', 'No filming', 'Your AI makes the whole video from the words. Nobody stands in front of a camera.'],
  ['shape', 'Shapes with their own look', 'These are ways to lay a video out. You film them in one of the styles above, and the board on screen gives them a look of their own.']];
const strip = lines => `<ol class="reel">${lines.map(l => `<li class="${l.tag === 'Talk' ? '' : 'own'}"><b>${esc(l.tag)}</b><small>${esc(l.role)}</small></li>`).join('')}</ol>`;
const script = (lines, heads = ['You say', 'You do', 'On screen']) => `<table class="script"><thead><tr><th>#</th><th>Style</th>${heads.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${lines.map((l, i) =>
  `<tr><td>${i + 1}</td><td class="${l.tag === 'Talk' ? '' : 'own'}">${esc(l.tag)}</td>${[l.says, l.does, l.screen].map((v, n) => `<td data-is="${esc(heads[n])}">${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
function helpStyles(d) {
  const then = "Ask me what I want to talk about and who it is for, one question at a time. Find what I've said about it, or ask me to explain it in my own words. Show me the idea and the opening line, and wait for my yes before writing. Give me the words to say, what to show and a copy to read from, and let me approve the exact words before filming.";
  const all = d.looks.filter(x => PICTURES[x.id]).map(x => { const s = d.styles.find(s => s.name === x.id) || {}; return {name: s.label || s.name, for: s.for, you: s.setup, asked: s.only_when_asked, ...x}; });
  const chip = x => x.later ? `<span class="chip line">${esc(x.later)}</span>` : x.asked ? '<span class="chip line">Only when you ask for it</span>' : '';
  const styleBox = (x, open) => {
    const facts = [['What you do', x.you], [x.group === 'none' ? 'Who makes it' : 'What the editor does', x.editor], ['Hard to film?', x.film], [x.group === 'none' ? 'Hard to make?' : 'Hard to edit?', x.edit], ['Good for', x.good], ['Good to know', x.note]];
    return `<section class="box styled" data-style-box="${esc(x.id)}"><div class="styletop"><figure>${picture(x.id)}<figcaption>What the viewer sees</figcaption></figure><div class="stack"><h3>${esc(cap1(x.name))}</h3>${chip(x)}<p class="lead">${esc(x.for)}</p>
        <dl class="dl">${facts.filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>${x.later ? '' : sayBox(x.say || `For [brand], write a video script, filmed as ${x.as}. ${then}`, true)}</div></div>
      ${strip(x.lines)}<details class="fold" ${open ? 'open' : ''}><summary>${x.id === 'podcast' ? 'See the example talking points' : 'Read the example script'}, for a made-up bakery</summary>${script(x.lines, x.heads)}</details></section>`;
  };
  const ask = (name, say) => `<button class="btn sm" type="button" data-say="${esc(forBrand(say))}">Copy the ask<span class="sr-only"> for ${esc(name)}</span></button>`;
  const row = (name, what, say) => `<div class="planrow"><div><b>${esc(cap1(name))}</b><small>${esc(what)}</small></div>${ask(name, say)}</div>`;
  const list = (label, html) => `<section class="sec"><span class="label">${label}</span><div class="box snug">${html}</div></section>`;
  const group = (html, title, about) => `<section class="sec"><div class="sec-h"><h2>${title}</h2></div><p class="lead">${about}</p>${html}</section>`;
  const plain = d.shapes.filter(s => !PICTURES[s.name]);
  return `<div class="split even"><p class="lead">A content style is how a video is made. Here is one short video, made ${all.length} different ways. The message stays the same, so you can see what changes. It is an example for Maple &amp; Main, a made-up bakery.</p>${sayBox(SNAP.asks.kinds)}</div>
    <div class="glances">${LOOKS.map(([g, title]) => `<section class="sec"><span class="label">${title}</span><div class="glance">${all.filter(x => x.group === g).map(x => `<button type="button" data-style-go="${esc(x.id)}">${picture(x.id)}<b>${esc(cap1(x.name))}</b><small>${esc(x.later || (g === 'none' ? x.film : `Filming: ${x.film.split('.')[0].toLowerCase()}`))}</small></button>`).join('')}</div></section>`).join('')}</div>
    <p class="note-box2">Every line of a script has one style. The strip under each example shows it: a thin box is plain talk, a thick box is any other style. All the same is one style. A mix is a blend.</p>
    ${LOOKS.map(([g, title, about]) => group(all.filter(x => x.group === g).map((x, n) => styleBox(x, g === 'film' && !n)).join(''), title, about)).join('')}
    ${group(`<div class="box styled">${strip(d.blend.lines)}<details class="fold"><summary>Read the example script, for a made-up bakery</summary>${script(d.blend.lines)}</details>${sayBox(d.blend.say, true)}</div>`,
      'Blending', 'One video, several styles. A switch at the start stops people scrolling, and one in the middle wins them back. Each extra style is one more thing to set up when you film.')}
    ${group(`<div class="grid3 two">${d.mixes.map(m => `<div class="tile guide"><h3>${esc(m.name)}</h3><div class="mixbar">${m.parts.map(([k, n]) => `<span><b class="num">${n}</b> ${esc(k)}</span>`).join('')}</div><p>${esc(m.what)}</p>${sayBox(m.say, true)}</div>`).join('')}</div>`,
      'A mix for the week', 'Choose how many of each you want. Your AI groups the filming, so you set up once for each style.')}
    ${list('More kinds of video, made from these styles', d.ideas.map(x => row(x.name, `${x.what} Film it as ${x.how}.`, `For [brand], write a video script for this kind of video: ${x.name}. ${x.what} Suggest how to film it: ${x.how}. ${then}`)).join(''))}
    <div class="split even">${list('Other ways to lay it out', plain.map(x => row(x.name, x.for, `For [brand], write a video script laid out as ${x.name}: ${x.for[0].toLowerCase() + x.for.slice(1)} ${then}`)).join(''))}${list('And what it\'s for', d.jobs.map(factRow).join(''))}</div>`;
}
const helpVideos = d => `<p class="lead">Short videos, one per topic. They open in a new tab.</p><div class="grid3">${d.videos.map(v =>
  `<a class="vid" href="${esc(v.url)}" target="_blank" rel="noopener noreferrer"><span class="slot" aria-hidden="true"></span><b>${esc(v.title)}</b><span class="note-sm">Opens in a new tab</span></a>`).join('')}</div>`;

function helpHTML(d) {
  const tabs = d.videos.length ? `<div class="subnav-wrap"><nav class="subnav" aria-label="Help">${Object.keys(HELP_TABS).map(k => `<a href="#${k}" data-help-tab="${k}">${HELP_TABS[k]}</a>`).join('')}</nav></div>` : '';
  const stuck = hero('Stuck, or <em>not sure how?</em>', 'Find your question, copy its sentence into the chat with your AI, and it takes it from there.') + tabs;
  const views = {help: [stuck, helpGuides(d)],
    make: [hero('What do you want <em>to make?</em>', 'Start with a big ask, like your next 30 days, or pick one thing.') + planTabs('make'), helpMake(d)],
    styles: [hero('How do you want <em>your video to look?</em>', 'Pick a style, and the script comes written for that way of making it.') + planTabs('styles'), helpStyles(d)],
    skills: [hero('What can your AI <em>do for you?</em>', 'Every skill it has, step by step through the process. Open one to see what you get and how to ask.') + planTabs('skills'), helpSkills(d)],
    ...(d.videos.length ? {videos: [stuck, helpVideos(d)]} : {})};
  return Object.entries(views).map(([k, [head, html]]) => `<div data-help-view="${k}" hidden>${head}<div class="wrap"><div class="stack">${html}</div></div></div>`).join('');
}

/* ---------- putting it on the page ---------- */
const box = $('#view-help');
box.className = 'help';
let helpFor = null;                                         // the brand it was drawn for; null when the person has left
async function helpLoad(name) {
  if (!box.querySelector('[data-help-view]')) box.innerHTML = '<div class="wrap"><p class="lead">Loading…</p></div>';
  let html;
  try { html = helpHTML(await api(HELP_BASE + 'api/help')); }
  catch (_) { html = hero('Help could not be read', 'Reload the page to try again. If it keeps happening, tell your AI.'); }
  if (helpFor === name) { box.innerHTML = html; helpShow(); }
}
function helpShow() {
  const tab = location.hash.slice(1);
  if (!SNAP) return;                                        // not known yet whose Help it is; the first drawing of #main comes back here
  if (!DRAWN.includes(tab)) { helpFor = null; return; }      // the next visit reads it afresh, so what is ready is never old
  if (helpFor !== helpBrand()) { helpFor = helpBrand(); helpLoad(helpFor); }
  const on = box.querySelector(`[data-help-view="${tab}"]`) ? tab : 'help';
  box.querySelectorAll('[data-help-view]').forEach(v => v.hidden = v.dataset.helpView !== on);
  box.querySelectorAll('[data-help-tab]').forEach(a => a.setAttribute('aria-current', a.dataset.helpTab === on ? 'page' : 'false'));
}
box.addEventListener('click', e => { const t = e.target.closest('[data-style-go],[data-skill-go]'); if (t) box.querySelector(t.dataset.skillGo ? `[data-skill-group="${t.dataset.skillGo}"]` : `[data-style-box="${t.dataset.styleGo}"]`).scrollIntoView({behavior: 'smooth'}); });
new MutationObserver(helpShow).observe(main, {childList: true});         // app.js draws #main at every change of address or brand
helpShow();
})();
