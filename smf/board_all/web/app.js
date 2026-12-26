/* Mission Control: Home, Pipeline and Results. Reads api/snapshot, which the Factory builds from every brand's own
   files (smf/board_all/mission.py). Addresses are relative, so the page works for every brand at / and for one at /board.
   Every word that came from a file goes through esc() before it is drawn, and the page's policy runs no inline code. */
const $ = s => document.querySelector(s);
const main = $('#main');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// A post's address came from a record: only a web address becomes a link, anything else is shown as the words it is.
const postLink = (url, words, style = '') => /^https?:\/\//i.test(url) ? `<a class="btn sm" href="${esc(url)}" target="_blank" rel="noopener" style="${style}">${words}</a>`
  : `<span class="s" style="overflow-wrap:anywhere">${esc(url)}</span>`;
const fmt = n => Number(n || 0).toLocaleString('en-US');

let SNAP = null, scope = 'all', madeFilter = 'all', mineOnly = false;
let TOUR = null;                                      // the guided tour while it is open (tour.js): the page saves nothing
const openCards = new Set(), showAll = new Set();
try { scope = localStorage.getItem('mc-scope') || 'all'; } catch (_) {}

const AI = () => SNAP.helper;                          // what this computer calls the AI that does the work
const theAI = () => AI() === 'Your AI' ? 'your AI' : AI();      // the same, inside a sentence
const ownBoard = /\/board$/.test(location.pathname);    // opened for one brand, beside its review page
const inApp = !ownBoard || location.pathname.startsWith('/b/');     // one brand's board can also run by itself, with no app around it
const brandPage = (key, rest) => (ownBoard ? './' : 'b/' + encodeURIComponent(key) + '/') + rest;
const SCRIPTED = ['filmed', 'long', 'client', 'conv', 'solo', 'stills'], FILMABLE = ['filmed', 'long', 'client'];
const WITH_AI = ['stale', 'needs changes', 'being written'];

const MADE_D = {filmed:'You on camera, vertical shorts', long:'Horizontal YouTube videos, 16:9', client:'The client on camera',
  conv:'AI owner asks, AI you answers', solo:'AI you, talking to camera', stills:'Photos and cloned voices',
  clip:'Cut from podcasts and recordings', post:'Text and carousels'};
const ICON_OF = {filmed:'cam', long:'wide', client:'cam', conv:'ai', solo:'ai', stills:'ai', clip:'cut', post:'post'};
const ICON = {
  cam:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="2.5" y="6.5" width="13" height="11" rx="2"/><path d="M15.5 10.5l6-3.5v10l-6-3.5z"/></svg>',
  wide:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"><rect x="2" y="5.5" width="20" height="13" rx="2"/><path d="M10 9.5l5 2.5-5 2.5z" fill="currentColor"/></svg>',
  ai:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l2.2 6.6L21 11l-6.8 2.4L12 20l-2.2-6.6L3 11l6.8-2.4z" fill="currentColor"/></svg>',
  cut:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12"/></svg>',
  post:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h10"/></svg>'
};
const VIEW_OF = {help: 'help', make: 'help', styles: 'help', skills: 'help', pillars: 'pillars', videos: 'help', settings: 'settings', explore: 'explore', map: 'explore', 'going-out': 'explore'};     // address -> the box that draws itself (help.js, settings.js, explore.js)
const COLS = [
  {k:'idea', l:'Ideas', o:'{ai} writes'},
  {k:'draft', l:'Scripts', o:'You approve'},
  {k:'approved', l:'Approved', o:'You film · {ai} renders'},
  {k:'recorded', l:'Filmed or rendered', o:'Editor cuts · {ai} renders'},
  {k:'finished', l:'Ready to post', o:'You say when'},
  {k:'scheduled', l:'Scheduled', o:'Goes out on its date, or you post it by hand'},
  {k:'posted', l:'Posted', o:'Live'}
];
const STEP = {
  filmed:{recorded:'Filmed', finished:'Edited'}, long:{recorded:'Filmed, 16:9', finished:'Editing and packaging'},
  client:{recorded:'Filmed', finished:'Edited'}, conv:{recorded:'Rendering', finished:'Rendered'},
  solo:{recorded:'Rendering', finished:'Rendered'}, stills:{recorded:'Rendering', finished:'Rendered'},
  clip:{idea:null, draft:null, approved:null, recorded:'Cut', finished:'Captioned'}, post:{recorded:null, finished:'Built'}
};
const NET = {youtube:'YouTube', instagram:'Instagram', tiktok:'TikTok', linkedin:'LinkedIn', facebook:'Facebook', twitter:'X', threads:'Threads', bluesky:'Bluesky', pinterest:'Pinterest', gmb:'Google Business Profile', google_business:'Google Business Profile'};
const owns = col => col.o.replace(/\{ai\}/g, AI());
const mb = (k, sm) => `<span class="mb ${sm ? 'sm' : ''}">${ICON[ICON_OF[k]]}${esc(SNAP.made[k])}</span>`;
const ago = iso => {
  if (!iso) return '';
  const d = new Date(iso), days = Math.floor((Date.now() - d) / 864e5);
  if (days <= 0) return 'today';
  if (days === 1) return 'yesterday';
  if (days < 21) return days + ' days ago';
  return d.toLocaleDateString('en-US', {month:'short', day:'numeric'});
};
const live = () => SNAP.clients.filter(c => c.connected);
const current = () => scope === 'all' ? null : SNAP.clients.find(c => c.key === scope);
const inScope = () => scope === 'all' ? live() : [current()].filter(c => c && c.connected);
const scopeName = () => scope === 'all' ? 'All clients' : (current() || {}).name || 'All clients';

let toastT;
function toast(m) { const t = $('#toast'); t.textContent = m; t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => t.hidden = true, 4200); }

/* ---------- data ---------- */
// `force` is true to read every brand's files again, or the brand a press was for: then the others are read only if they changed too.
async function load(force) {
  if (TOUR) return;
  try {
    await flushShoot();
    const r = await fetch('api/snapshot' + (force ? '?refresh=' + (force === true ? 1 : encodeURIComponent(force)) : ''));
    const j = await r.json();
    if (j.error) throw new Error(j.error);
    if (TOUR || (SNAP && !force && busy())) return;      // it opened, or somebody began to type or to watch, while this was on its way
    // Nothing new: the page is left alone, with what is open on it. The Calendar and the plan ask for more than this holds.
    const now = JSON.stringify({...j, generated: 0}), same = now === load.was;
    if (SNAP && same && !force && !['#calendar', '#plan'].includes(location.hash)) { SNAP.generated = j.generated; return; }
    await freshen();
    if (TOUR) return;
    load.was = now;
    SNAP = j;
    SNAP.clients.forEach(c => { c.plain = c.name; if ((SNAP.examples || []).includes(c.key)) c.name += ' (example)'; });      // made-up work says so wherever its name is
    const q = new URLSearchParams(location.search), asked = q.get('client');
    if (asked) {                                        // read once and taken off the address, with the shoot it named (decide.js kept that): a reload keeps the brand picked since
      scope = asked; if (SNAP.clients.length > 1) try { localStorage.setItem('mc-scope', asked); } catch (_) {}
      q.delete('client'); q.delete('plan');
      history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q : '') + location.hash);
    }
    if (SNAP.clients.length === 1) scope = SNAP.clients[0].key;
    if (scope !== 'all' && !SNAP.clients.some(c => c.key === scope)) scope = 'all';
    paintSwitch(); render();
  } catch (e) {
    if (!SNAP) main.innerHTML = `<div class="err"><h2>Couldn't read the pipeline</h2><p class="lead" style="margin-top:6px">${esc(e.message)}</p></div>`;
  }
}

/* ---------- pieces ---------- */
function cardsFor(clients) {
  // one card per batch per stage, so a batch spread across stages shows in each column it touches
  const out = [];
  clients.forEach(c => c.batches.forEach(b => {
    Object.entries(b.stages).forEach(([stage, n]) => {
      const items = b.items.filter(i => i.stage === stage);
      const stale = items.filter(i => i.flags.includes('stale')).length;
      const nodrive = items.filter(i => i.flags.includes('not in Drive')).length;
      const hand = items.filter(i => i.flags.includes('by hand')).length;
      const waits = items.filter(i => i.waits).length;      // marked where Home's tasks are counted (mission.py)
      const away = n - waits, need = waits > 0;
      out.push({key: `${c.key}|${b.made}|${b.batch}|${stage}`, client: c, made: b.made, batch: b.batch, stage, n, items, stale, hand, nodrive, away, need,
        updated: items.reduce((a, i) => (i.updated || '') > a ? i.updated : a, '')});
    });
  }));
  return out;
}
const waitingOnYou = clients => clients.flatMap(c => c.tasks.you).reduce((a, t) => a + t.n, 0);
// With no task, a step can still wait on them: topics to choose in the chat, or a sign-off. Then nothing says "nothing" or "all set".
const stepsOnYou = clients => waitingOnYou(clients) ? 0 : clients.flatMap(c => c.path).filter(r => r.says === 'Waiting on you').length;
const nSteps = n => `${n} step${n === 1 ? '' : 's'}`;
const forYou = cs => waitingOnYou(cs) ? fmt(waitingOnYou(cs)) : stepsOnYou(cs) ? nSteps(stepsOnYou(cs)) : '';
// What that number is made of, from the same work: "2 to film · 3 to look over".
const TO_DO = {Film: 'to film', Approve: 'to approve', 'Look over': 'to look over', Check: 'to check'};
const waitingFor = cs => Object.entries(TO_DO).map(([verb, words]) => [cs.flatMap(c => c.tasks.you).filter(t => t.verb === verb).reduce((a, t) => a + t.n, 0), words])
  .filter(([n]) => n).map(([n, words]) => `${fmt(n)} ${words}`).join(' · ');
function sourcesHTML(c) {
  return `<div class="src">${c.sources.map(s => `<span><b>${esc(s.name)}</b> · ${esc(s.path)}${s.note ? ' · ' + esc(s.note) : ''}</span><span>${s.ok ? 'updated ' + ago(s.updated) : 'missing'}</span>`).join('')}</div>`;
}
function runwayHTML(c) {
  if (!c.runway || !c.runway.length) return '';
  return `<div class="box gap">${scope === 'all' ? `<span class="label">${esc(c.name)}</span>` : ''}${c.runway.map(r => `<div class="row"><span class="name">${esc(NET[r.platform] || r.platform)}</span><div class="track"><div class="fill" style="width:${Math.min(r.days / 30, 1) * 100}%;background:${r.days <= 3 ? 'var(--orange)' : 'var(--ink)'};${r.days ? 'min-width:6px' : ''}"></div></div><span class="n" style="white-space:nowrap">${r.days ? r.days + (r.days === 1 ? ' day' : ' days') : r.next ? 'none until ' + new Date(r.next + 'T12:00:00').toLocaleDateString('en-US', {month: 'short', day: 'numeric'}) : 'none'}</span></div>`).join('')}
    <div class="note"><span>Days in a row with something booked, or saved to post by hand, starting today. Bars run to 30 days. Counted from this computer's records and the last channel check.</span></div></div>`;
}
function winnersHTML(c, limit) {
  const r = c.results;
  if (r && r.window_posts && !r.median_views) return `<p class="lead">No views are recorded yet for most posts from the last ${r.window_days} days, so there is nothing to pick a winner by.</p>`;
  if (!r || !r.winners.length) return `<p class="lead">No post has beaten the median by 3x in the last ${r ? r.window_days : 60} days yet.</p>`;
  return r.winners.slice(0, limit || 3).map(w => `<div class="win" style="grid-template-columns:96px minmax(0,1fr)"><div class="thumb"><span class="net">${esc(NET[w.network] || w.network)}</span></div>
    <div style="display:flex;flex-direction:column;gap:4px"><span class="x">${w.multiple}x</span><h3>${esc(w.title)}</h3><span class="s">${fmt(w.views)} views · ${new Date(w.published_at).toLocaleDateString('en-US', {month:'short', day:'numeric'})} · median ${fmt(r.median_views)}</span>${w.url ? postLink(w.url, 'Open the post', 'align-self:flex-start;margin-top:4px') : ''}</div></div>`).join('');
}
const howLong = m => m >= 90 ? Math.round(m / 60) + ' hours' : m + ' min';
function tasksOf(clients) {
  const rows = [];
  clients.forEach(c => c.tasks.you.forEach(t => rows.push({...t, c})));
  const later = t => t.step !== t.c.next.step;           // the task that is the next step comes first, so Home says one thing
  rows.sort((a, b) => later(a) - later(b) || (a.verb !== 'Film') - (b.verb !== 'Film') || (a.verb !== 'Check') - (b.verb !== 'Check') || (b.age_days || 0) - (a.age_days || 0));
  return rows;
}
// The buttons at the top of Pipeline: one for each kind of work that waits, the one that comes first in black.
function waitingButtons(clients) {
  const ways = {Film: () => ['#shoot', 'Plan the shoot'], Approve: () => ['#scripts', 'Review scripts'], Check: () => ['#final', 'Check the videos'],
    'Look over': t => [brandPage(t.c.key, t.review === true ? '' : t.review), 'Look over the posts']};
  return tasksOf(clients).filter((t, i, all) => all.findIndex(x => x.verb === t.verb) === i).map((t, i) => { const [href, words] = ways[t.verb](t); return `<a class="btn sm ${i ? '' : 'ink'}" href="${esc(href)}">${words}</a>`; }).join('');
}
function taskRows(clients) {
  return tasksOf(clients).map((t, i) => `<div class="task ${i === 0 ? 'first' : ''}"><div class="sq">${String(i + 1).padStart(2, '0')}</div><div>
      <h3>${esc(t.verb)} ${t.n} ${esc(t.what)}</h3>
      <div class="meta">${mb(t.made, 1)}<span class="chip ${i === 0 ? 'or' : ''}">about ${howLong(t.minutes)}</span>${scope === 'all' ? `<span class="chip">${esc(t.c.name)}</span>` : ''}${t.age_days ? `<span class="chip line">waiting ${t.age_days} day${t.age_days === 1 ? '' : 's'}</span>` : ''}</div></div>
      ${t.review ? `<a class="btn ${i === 0 ? 'ink' : ''}" href="${esc(brandPage(t.c.key, t.review === true ? '' : t.review))}">Review</a>` : t.verb === 'Approve' ? `<a class="btn ${i === 0 ? 'ink' : ''}" href="#scripts" data-review-client="${esc(t.c.key)}" data-review-batch="${esc(t.batch)}">Review</a>` : t.verb === 'Check' ? `<a class="btn ${i === 0 ? 'ink' : ''}" href="#final" data-scope-go="${esc(t.c.key)}">Check</a>` : `<a class="btn ${i === 0 ? 'ink' : ''}" href="#shoot" data-scope-go="${esc(t.c.key)}">Plan the shoot</a>`}</div>`).join('');
}
function otherRows(clients) {
  const rows = [];
  clients.forEach(c => c.tasks.others.forEach(t => rows.push({...t, c})));
  if (!rows.length) return '<p class="lead" style="padding:12px 0">Nothing is waiting for you to ask.</p>';
  return rows.map(t => `<div class="prow"><span class="who">${esc(t.owner === 'helper' ? AI() : t.owner)}</span><div><b>${esc(t.verb)} ${t.n} ${esc(t.what)}</b>${scope === 'all' ? `<div class="s">${esc(t.c.name)}</div>` : ''}</div><div></div></div>`).join('');
}
function flowHTML(c) {
  const wait = {};                                     // what waits on the person in each stage, not everything in it
  cardsFor([c]).forEach(x => wait[x.stage] = (wait[x.stage] || 0) + x.n - x.away);
  const max = Math.max(...Object.values(wait), 0), on = s => max && wait[s.k] === max;
  return `<div class="flow">${COLS.map(s => `<a class="stage ${on(s) ? 'bn' : ''}" href="#pipeline" style="text-decoration:none;color:inherit">${on(s) ? '<span class="pill">Waiting on you</span>' : ''}<span class="k">${s.l}</span><span class="c num">${fmt(c.counts[s.k])}</span><span class="o">${esc(owns(s))}</span></a>`).join('')}</div>`;
}

/* ---------- screens ---------- */
// The top of every screen: one line that says where you are and what waits, with its buttons beside it. The bar above already
// names the screen and the brand, so nothing here says them again, except that a made-up brand is made up.
function hero(h1, sub = '', side = '') {
  const c = SNAP && current(), madeUp = c && (SNAP.examples || []).includes(c.key) ? ` <span class="chip line">${esc(c.name)}</span>` : '';
  return `<section class="hero"><div class="hero-in"><div><h1>${h1}</h1>${madeUp}${sub ? `<p class="sub">${sub}</p>` : ''}</div>${side ? `<div class="hero-side">${side}</div>` : ''}</div></section>`;
}
function home() {
  if (noBrandYet()) return welcome();
  const c = current();
  if (c && !c.connected) return notConnected(c);
  const cs = inScope();
  const waiting = waitingOnYou(cs), steps = stepsOnYou(cs);
  const alerts = cs.flatMap(x => x.tasks.alerts.map(a => ({...a, c: x}))), wrong = alerts.filter(a => a.wrong), quiet = alerts.filter(a => !a.wrong);
  const minutes = cs.reduce((a, x) => a + x.tasks.you.reduce((m, t) => m + t.minutes, 0), 0);
  const goal = c && c.mission && c.mission.headline;            // the count is said once: in the headline, or under a headline of their own
  const title = goal ? esc(goal) : `<em>${waiting ? fmt(waiting) : steps ? nSteps(steps) : 'Nothing'}</em> waiting on you`;
  const sub = [!c && live().length < SNAP.clients.length ? `${live().length} of ${SNAP.clients.length} clients connected so far.` : '', c && c.mission && c.mission.purpose ? 'Mission: ' + esc(c.mission.purpose) : '',
    waiting ? `${goal ? `<b>${fmt(waiting)} waiting on you:</b> ` : ''}${waitingFor(cs)}, about ${howLong(minutes)} of review and filming` : ''].filter(Boolean).join('<br>');
  let html = hero(title, sub) + '<div class="wrap">';
  if (inApp && !tourSeen()) html += '<div class="note-box2 btnrow"><span>New here? See what is where, on your own screens. It takes about a minute.</span><button class="btn sm" type="button" data-tour>Show me around</button><button class="linkbtn" type="button" data-tour-no>No thanks</button></div>';
  const banner = wrong.length ? `<div class="banner"><svg viewBox="0 0 64 64" aria-hidden="true"><rect x="8" y="12" width="48" height="44" rx="6" fill="none" stroke="#1B1714" stroke-width="5"/><path d="M8 24 H56" stroke="#1B1714" stroke-width="5"/><path d="M22 40 L42 40" stroke="#1B1714" stroke-width="5" stroke-linecap="round"/></svg>
      <div><h3>${esc(wrong.map(a => a.text.replace(a.c.plain, () => a.c.name)).join(' · '))}</h3><p>Ask ${esc(theAI())}: “${sayWords(wrong[0].say)}”</p>${sayAll(wrong[0].say)}</div><button class="btn" type="button" data-say="${esc(wrong[0].say)}">Copy</button></div>` : '';
  html += banner + failedHTML(cs) + nextUp(cs);       // with a banner nothing under it can be trusted, so it comes first
  if (cs.some(x => x.tasks.you.length)) html += `<section class="sec"><div class="sec-h"><span class="label">Your tasks</span><span class="label" style="color:var(--cobalt)">Oldest first</span></div><div class="tasks">${taskRows(cs)}</div></section>`;
  html += (quiet.length ? `<section class="sec" id="booked"><span class="label">What is booked</span>${scope === 'all'
    ? `<div class="box snug">${quiet.map(a => `<div class="prow named"><span class="who">${esc(a.c.name)}</span><div>${esc(a.text)}</div><div></div></div>`).join('')}</div>`
    : quiet.map(a => `<p class="lead">${esc(a.text)}</p>${a.say && a.say !== a.c.next.say ? sayBox(a.say, true) : ''}`).join('')}</section>` : '') + pathHTML(cs);
  // A file that could not be read is never behind the fold: the other screens send people here to see which.
  html += cs.map(x => ({...x, sources: x.sources.filter(s => !s.ok)})).filter(x => x.sources.length).map(x => `<section class="sec"><span class="label">${scope === 'all' ? esc(x.name) + ' · ' : ''}Could not be read</span>${sourcesHTML(x)}</section>`).join('') + unreadHTML();
  if (scope === 'all') html += `<section class="sec"><span class="label">Your brands</span><div class="split even">${SNAP.clients.map(brandCard).join('')}</div></section>`;
  const more = moreHTML(cs);
  if (more) html += fold('home', 'More about this week', `<div class="stack">${more}</div>`);
  if (inApp && tourSeen()) html += '<button class="linkbtn" type="button" data-tour>Show me around again</button>';
  return html + '</div>';
}
function moreHTML(cs) {                      // the rest of Home, behind one fold. A block with nothing in it is left out
  const asked = cs.some(x => x.tasks.others.length), ahead = cs.filter(x => x.runway.some(r => r.days || r.next));
  return cs.filter(x => x.items_total).map(x => `<section class="sec"><div class="sec-h"><span class="label">${scope === 'all' ? esc(x.name) + ' · ' : ''}Where everything is</span><a class="label" href="#pipeline" data-scope-go="${esc(x.key)}" style="text-decoration:none;color:var(--cobalt)">Open pipeline →</a></div>${flowHTML(x)}</section>`).join('')
    + weekHTML()
    + (asked || ahead.length ? `<div class="split">${asked ? `<section class="sec"><span class="label">Ready when you ask</span><div class="box" style="padding:6px 20px">${otherRows(cs)}</div></section>` : ''}
    ${ahead.length ? `<section class="sec"><span class="label">Feed runway</span>${ahead.map(runwayHTML).join('')}</section>` : ''}</div>` : '')
    + cs.filter(x => x.results.winners.length).map(x => `<section class="sec"><div class="sec-h"><span class="label">${scope === 'all' ? esc(x.name) + ' · ' : ''}Winners · 3x the median or more, last ${x.results.window_days} days</span><a class="label" href="#results" style="text-decoration:none;color:var(--cobalt)">All results →</a></div><div class="grid3">${winnersHTML(x)}</div></section>`).join('')
    + cs.filter(x => x.sources.length).map(x => `<section class="sec"><span class="label">${scope === 'all' ? esc(x.name) + ' · ' : ''}Read from</span>${sourcesHTML(x)}</section>`).join('');
}
function brandCard(c) {
  if (!c.connected) return `<div class="tile dim" style="gap:10px"><div style="display:flex;gap:12px;align-items:center"><span class="av" style="width:40px;height:40px;flex-basis:40px;font-size:13px">${esc(c.ini)}</span><div><h3 style="font-size:18px">${esc(c.name)}</h3><span class="label">Could not be read</span></div></div><p style="margin:0">${esc(c.error)}</p></div>`;
  const w = forYou([c]);
  return `<div class="tile ${w ? 'hl' : ''}" style="gap:12px">${w ? `<span class="pill">${w} for you</span>` : ''}
    <div style="display:flex;gap:12px;align-items:center"><span class="av" style="width:40px;height:40px;flex-basis:40px;font-size:13px">${esc(c.ini)}</span><div><h3 style="font-size:18px">${esc(c.name)}</h3><span class="label">${esc(c.kind)}</span></div></div>
    <div class="src" style="font-size:13px;color:var(--ink2)"><span>Items in the pipeline</span><b>${fmt(c.items_total)}</b><span>Posted this month</span><b>${fmt(c.results.posted_this_month)}</b><span>Posted, last 30 days</span><b>${fmt(c.results.posted_30d)}</b></div>
    <button class="btn sm" type="button" data-scope-go="${esc(c.key)}" style="align-self:flex-start">Open ${esc(c.name)}</button></div>`;
}
function notConnected(c) {
  return hero(`${esc(c.name)}: <em>could not be read</em>`, esc(c.error));
}
function pipeline() {
  const c = current();
  if (c && !c.connected) return notConnected(c);
  const cs = inScope();
  const all = cardsFor(cs);
  const vis = all.filter(x => (madeFilter === 'all' || x.made === madeFilter) && (!mineOnly || x.need));
  const lanes = Object.keys(SNAP.made).filter(k => vis.some(x => x.made === k));
  const present = [...new Set(all.map(x => x.made))];
  const waiting = waitingOnYou(cs);
  const head = COLS.map(col => `<div class="ch"><span class="k">${col.l}</span><span class="c num">${fmt(vis.filter(x => x.stage === col.k).reduce((a, x) => a + x.n, 0))}</span><span class="o">${esc(owns(col))}</span></div>`).join('');
  const rows = lanes.map(k => {
    const lc = vis.filter(x => x.made === k), tot = lc.reduce((a, x) => a + x.n, 0);
    const cells = COLS.map(col => {
      const lab = STEP[k] && col.k in STEP[k] ? STEP[k][col.k] : undefined;
      if (lab === null) return '<div class="cell skip"><span>Skips this step</span></div>';
      const cards = lc.filter(x => x.stage === col.k);
      return `<div class="cell ${cards.some(x => x.need) ? 'you' : ''}" data-drop-made="${k}" data-drop-stage="${col.k}">${lab ? `<span class="cl">${esc(lab)}</span>` : ''}${cards.map(card).join('')}</div>`;
    }).join('');
    return `<div class="lane-h">${mb(k)}<span class="d">${esc(MADE_D[k])}</span><span class="n num">${fmt(tot)}</span></div>${cells}`;
  }).join('');
  return hero(waiting ? `<em>${fmt(waiting)}</em> waiting on you in the pipeline` : 'Nothing in the pipeline <em>needs you</em>', waitingFor(cs), waiting ? waitingButtons(cs) : '') +
    (typeof subnav2 === 'function' ? subnav2('pipeline') : '') +
    (all.length ? '' : `<div class="wrap">${emptyHTML('Nothing in the pipeline yet.', 'Every script, clip and post shows up here as your AI makes it, and moves from left to right until it is out.')}</div>`) +
    (!all.length ? '' : `<div class="wrap wide"><div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center">
      <div class="filters" role="group" aria-label="How it's made"><button class="fchip" type="button" data-made="all" aria-pressed="${madeFilter === 'all'}">Everything</button>${present.map(k => `<button class="fchip" type="button" data-made="${k}" aria-pressed="${madeFilter === k}">${esc(SNAP.made[k])}</button>`).join('')}</div>
      <button class="fchip" type="button" id="mine" aria-pressed="${mineOnly}" style="margin-left:auto">Only what needs me</button></div>
    <div class="lanes">${lanes.length ? `<div class="corner"><span class="label">Made by</span></div>${head}${rows}` : '<p class="lead">Nothing matches these filters.</p>'}</div>
    <p class="foot">Counts are items: one script, clip or post each. Stale means untouched for 45 days or more.</p></div>`);
}
function card(x) {
  const open = openCards.has(x.key), full = showAll.has(x.key);
  const list = full ? x.items : x.items.slice(0, 12);
  return `<div class="card2 ${x.need ? 'need' : ''} ${x.stale === x.n ? 'dim' : ''}" draggable="true" data-drag="${esc(x.key)}">
    <div class="card2-h" role="button" tabindex="0" ${SCRIPTED.includes(x.made) && x.stage !== 'idea'
       ? `data-review-client="${esc(x.client.key)}" data-review-batch="${esc(x.batch)}" title="Open in Script review"`
       : `data-card="${esc(x.key)}" aria-expanded="${open}"`}>
      ${scope === 'all' ? `<span class="fmt">${esc(x.client.name)}</span>` : ''}
      <span class="t">${esc(x.batch)}</span>
      <span class="row2"><span class="n num">${fmt(x.n)}</span><span class="s">${x.stale ? `${x.stale === x.n ? 'all' : x.stale} stale · ` : ''}${x.hand ? `${x.hand === x.n ? '' : x.hand + ' '}to post by hand · ` : ''}${x.updated ? 'changed ' + ago(x.updated) : ''}</span></span>
      ${x.nodrive ? `<span class="forme">${x.nodrive === x.n ? 'Not in Drive' : x.nodrive + ' not in Drive'}</span>` : ''}
      ${x.need ? `<span class="forme">${{idea: 'To approve', draft: x.made === 'post' ? 'To look over' : 'To approve', approved: 'To film', finished: 'To check'}[x.stage] || 'Waiting on you'}</span>` : ''}
    </div>
    ${SCRIPTED.includes(x.made) && x.stage !== 'idea' ? `<button type="button" class="cardmore" data-card="${esc(x.key)}" aria-expanded="${open}">${open ? 'Hide' : 'Move or approve all'}</button>` : ''}
    ${open ? `<div class="items">${typeof moveMenu === 'function' ? moveMenu(x) : ''}${cardActions(x)}${list.map(i => `<div class="itrow" title="${esc(i.source)}"><span>${esc(i.title)}${i.flags.includes('needs changes') ? ' <b class="st">· sent back</b>' : i.flags.includes('being written') ? ` <b class="st">· with ${esc(theAI())}</b>` : ''}${i.flags.includes('not in Drive') ? ' <b class="st">· not in Drive</b>' : ''}</span><span>${itemAction(x, i)}</span></div>`).join('')}
      ${x.items.length > 12 && !full ? `<button class="btn sm ghost" type="button" data-all="${esc(x.key)}" style="margin-top:6px;align-self:flex-start">Show all ${fmt(x.items.length)}</button>` : ''}</div>` : ''}
  </div>`;
}
const allOf = n => n === 1 ? '1' : 'all ' + n;
function cardActions(x) {
  const live = x.n - x.away;
  if (x.stage === 'draft' && live && SCRIPTED.includes(x.made))
    return `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px"><a class="btn sm ink" href="#scripts" data-review-client="${esc(x.client.key)}" data-review-batch="${esc(x.batch)}">Review these</a><button class="btn sm" type="button" data-card-act="approve" data-key="${esc(x.key)}">Approve ${allOf(live)}</button></div>`;
  if (x.stage === 'idea' && live)
    return `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px"><a class="btn sm ink" href="#scripts" data-review-client="${esc(x.client.key)}" data-review-batch="${esc(x.batch)}">Review these ideas</a></div>`;
  if (x.stage === 'draft' && x.made === 'post' && live)
    return `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px"><a class="btn sm ink" href="${esc(brandPage(x.client.key, x.items.some(i => i.id.startsWith('earlier:')) ? 'board-details' : ''))}">Look over ${live}</a></div>`;
  if (x.stage === 'finished' && live)
    return `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px"><a class="btn sm ink" href="#final" data-scope-go="${esc(x.client.key)}">Check these</a><button class="btn sm" type="button" data-card-act="ok" data-key="${esc(x.key)}">OK ${allOf(live)}</button></div>`;
  if (x.stage === 'approved' && FILMABLE.includes(x.made))
    return `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px"><a class="btn sm ink" href="#shoot" data-scope-go="${esc(x.client.key)}">Plan the shoot</a><button class="btn sm" type="button" data-card-act="recorded" data-key="${esc(x.key)}">Mark ${allOf(live)} filmed</button></div>`;
  return '';
}
function itemAction(x, i) {
  const b = (op, l) => `<button class="btn sm ghost" type="button" data-item-act="${op}" data-client="${esc(x.client.key)}" data-id="${esc(i.id)}" data-title="${esc(i.title)}" ${i.sha256 ? `data-sha="${esc(i.sha256)}"` : ''} style="padding:1px 9px;font-size:11px">${l}</button>`;
  if (WITH_AI.some(f => i.flags.includes(f))) return ago(i.updated);
  if (i.flags.includes('your yes')) return b('approve', 'Approve');
  if (x.stage === 'draft' && x.made !== 'post') return b('approve', 'Approve');
  if (x.stage === 'approved' && FILMABLE.includes(x.made)) return b('recorded', 'Filmed');
  if (i.flags.includes('to check')) return b('ok', 'OK');
  return ago(i.updated);
}
function results() {
  const c = current();
  if (c && !c.connected) return notConnected(c);
  const cs = inScope(), door = typeof MCExplore !== 'undefined' ? MCExplore.door('going-out') : '';
  return hero('What <em>actually went out</em>') + `<div class="wrap">${cs.map(x => {
    const r = x.results;
    if (!r.posted_total) return `<section class="sec"><span class="label">${esc(x.name)}</span>${emptyHTML('Nothing has gone out yet', 'Once posts are out, this shows how many, and which ones did far better than your usual. Your AI saves the numbers when you ask it how last week did.', x.next.say)}</section>`;
    return `<section class="sec"><span class="label">${esc(x.name)}</span><div class="grid4">
      <div class="tile"><span class="k">Posted this month</span><span class="big num">${fmt(r.posted_this_month)}</span></div>
      <div class="tile"><span class="k">Last 30 days</span><span class="big num">${fmt(r.posted_30d)}</span></div>
      <div class="tile"><span class="k">All time</span><span class="big num">${fmt(r.posted_total)}</span></div>
      <div class="tile"><span class="k">Median views, ${r.window_days} days</span><span class="big num">${fmt(r.median_views)}</span><p>${fmt(r.window_posts)} posts</p></div></div>${c ? door : ''}
      <span class="label" style="margin-top:8px">Winners · 3x the median or more</span><div class="grid3">${winnersHTML(x, 3)}</div></section>`;
  }).join('')}${c ? '' : door}</div>`;
}
/* ---------- shell ---------- */
function render() {
  if (!SNAP) return;
  const h = (location.hash || '#home').slice(1);
  const id = ['home', 'plan', 'pipeline', 'scripts', 'final', 'results', 'shoot', 'calendar', 'history', ...(inApp ? Object.keys(VIEW_OF) : [])].includes(h) ? h : 'home';
  const view = VIEW_OF[id] || '';
  flushShoot(); rvKeepTyped();                           // what is on the page is about to go
  main.hidden = !!view;
  $('#view-help').hidden = view !== 'help';             // the Help tab
  $('#view-settings').hidden = view !== 'settings';     // Settings, behind the gear
  $('#view-pillars').hidden = view !== 'pillars';       // Pillars, under Plan
  if (typeof MCPillars !== 'undefined') view === 'pillars' ? MCPillars.show() : MCPillars.close();
  $('#view-explore').hidden = view !== 'explore';       // Explore, and its tabs
  if (typeof MCExplore !== 'undefined') view === 'explore' ? MCExplore.show(id) : MCExplore.close();
  const S = typeof SCREENS !== 'undefined' ? SCREENS : {};
  main.innerHTML = view ? '<p></p>' : id === 'home' ? home() : id === 'pipeline' ? pipeline() : id === 'results' ? results() : S[id]();
  rvPutBack();
  // Home and Calendar say so themselves; the other screens must not look complete when a file could not be read.
  const short = ['pipeline', 'scripts', 'final', 'shoot', 'results', 'history'].includes(id) ? (scope === 'all' ? SNAP.clients : inScope()).filter(c => !c.connected || (c.sources || []).some(s => !s.ok)) : [];
  if (short.length) { const h = main.querySelector('.hero'); h && h.insertAdjacentHTML('afterend', `<div class="wrap" style="padding-bottom:16px"><div class="box" style="padding:14px 18px"><b>Not the whole picture.</b> Some files of ${esc(short.map(c => c.name).join(', '))} could not be read. <a href="#home">Home says which.</a></div></div>`); }
  const top = id === 'scripts' || id === 'final' ? 'pipeline' : ['plan', 'make', 'styles', 'skills', 'pillars'].includes(id) && inApp ? 'make' : view || id;
  document.querySelectorAll('#appnav a').forEach(a => a.hidden = (fresh() && !('early' in a.dataset)) || (!inApp && ['#help', '#explore'].includes(a.getAttribute('href'))));      // nothing to see in the rest yet
  $('#switch').hidden = fresh();
  $('#gear').setAttribute('aria-current', view === 'settings' ? 'page' : 'false');
  document.querySelectorAll('#appnav a').forEach(a => a.setAttribute('aria-current', a.getAttribute('href') === '#' + top ? 'page' : 'false'));
  const on = $('#appnav a[aria-current="page"]'), nav = $('#appnav');
  if (on) nav.scrollLeft = on.offsetLeft - nav.offsetLeft - 40;       // a narrow bar scrolls: keep the open tab in sight
  const w = waitingOnYou(inScope()), pc = $('#pipeCount');
  pc.textContent = fmt(w); pc.hidden = !w;
}
function paintSwitch() {
  $('#swLabel').textContent = scopeName();
  const av = $('#swAv'); av.textContent = scope === 'all' ? 'All' : current().ini; av.className = 'av' + (scope === 'all' ? ' all' : '');
  const opt = (k, ini, name, status, n) => `<button class="swopt" role="option" type="button" data-scope="${esc(k)}" aria-selected="${scope === k}"><span class="av ${k === 'all' ? 'all' : ''}">${esc(ini)}</span><span><b>${esc(name)}</b><small>${esc(status)}</small></span>${n ? `<span class="need">${n} for you</span>` : '<span class="ok">' + (status.startsWith('Could not') ? '' : 'All set') + '</span>'}</button>`;
  $('#swMenu').innerHTML = opt('all', 'All', 'All clients', 'Everything, together', forYou(live())) + '<div class="swsep"></div>' +
    SNAP.clients.map(c => opt(c.key, c.ini, c.name, c.connected ? `${fmt(c.items_total)} items · ${fmt(c.results.posted_this_month)} posted this month` : 'Could not be read', c.connected ? forYou([c]) : '')).join('') +
    (inApp ? `<div class="swsep"></div><button class="swopt" role="option" type="button" data-add-brand aria-selected="false"><span class="av add">+</span><span><b>Add a brand</b><small>${addNote()}</small></span></button>` : '') +
    '<div class="swtip">Your pick follows you to every screen. Press <kbd>/</kbd> to switch.</div>';
}
function setScope(k, go) {
  if (srEdited) { closeSwitch(); return leaveEdit(() => setScope(k, go)); }
  scope = k; try { localStorage.setItem('mc-scope', k); } catch (_) {}
  closeSwitch(); paintSwitch();
  if (go && location.hash !== '#' + go) location.hash = go; else { render(); window.scrollTo(0, 0); }
}
function openSwitch() { $('#swMenu').hidden = false; $('#swBtn').setAttribute('aria-expanded', 'true'); const s = $('#swMenu').querySelector('[aria-selected="true"]'); s && s.focus(); }
function closeSwitch() { $('#swMenu').hidden = true; $('#swBtn').setAttribute('aria-expanded', 'false'); }

const MOON = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" fill="none" stroke="#1B1714" stroke-width="2" stroke-linejoin="round"/></svg>';
const SUN = '<svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="none" stroke="#1B1714" stroke-width="2"/><path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" stroke="#1B1714" stroke-width="2" stroke-linecap="round"/></svg>';
function setTheme(dark) {
  document.documentElement.classList.toggle('mc-dark', dark);
  const b = $('#themeBtn'); b.innerHTML = dark ? SUN : MOON; b.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
  try { localStorage.setItem('mc-theme', dark ? 'dark' : 'light'); } catch (_) {}
}

$('#swBtn').addEventListener('click', e => { e.stopPropagation(); $('#swMenu').hidden ? openSwitch() : closeSwitch(); });
document.addEventListener('click', e => {
  const t = e.target.closest('[data-scope],[data-scope-go],[data-card],[data-all],[data-made],#mine,#themeBtn');
  if (!e.target.closest('#switch')) closeSwitch();
  if (!t) return;
  if (t.dataset.scope) { setScope(t.dataset.scope); return; }
  if (t.dataset.scopeGo) { e.preventDefault(); setScope(t.dataset.scopeGo, t.getAttribute('href') ? t.getAttribute('href').slice(1) : 'home'); return; }
  if (t.dataset.card) { openCards.has(t.dataset.card) ? openCards.delete(t.dataset.card) : openCards.add(t.dataset.card); render(); return; }
  if (t.dataset.all) { showAll.add(t.dataset.all); render(); return; }
  if (t.dataset.made) { madeFilter = t.dataset.made; render(); return; }
  if (t.id === 'mine') { mineOnly = !mineOnly; render(); return; }
  if (t.id === 'themeBtn') setTheme(!document.documentElement.classList.contains('mc-dark'));
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape') closeSwitch();
  if (e.key === '/' && !e.target.matches('input,textarea,select,[contenteditable]')) { e.preventDefault(); openSwitch(); }
});
window.addEventListener('hashchange', () => {
  const to = location.hash;
  if (srEdited && to !== '#scripts') { history.replaceState(null, '', '#scripts'); return leaveEdit(() => { location.hash = to; }); }     // the words are still on the page
  render(); window.scrollTo(0, 0);
});

let dark = false; try { dark = localStorage.getItem('mc-theme') === 'dark'; } catch (_) {}
setTheme(dark);
fetch('mc-logo').then(r => r.status === 200 ? r.text() : '').then(t => {        // this computer's own logo, drawn as a picture part
  const svg = t && new DOMParser().parseFromString(t, 'image/svg+xml').documentElement;
  if (!svg || svg.nodeName !== 'svg') return;
  svg.querySelectorAll('script,foreignObject').forEach(n => n.remove());
  svg.setAttribute('class', 'logo'); $('#logo').replaceChildren(document.importNode(svg, true));
}).catch(() => {});
if (!inApp) $('#appnav a[href="#make"]').setAttribute('href', '#plan');      // by itself, a board has the saved topics and no Help to draw the rest
$('#gear').hidden = !inApp;                             // Help and Settings belong to the whole app
document.addEventListener('DOMContentLoaded', () => load());      // every script is in by then
const typing = () => !!TOUR || !!(document.activeElement && document.activeElement.type === 'time') || (typeof srEdited !== 'undefined' && (srEdited || !!shootEdit)) || !!(document.activeElement && document.activeElement.isContentEditable);   // redrawing now would wipe the words being typed
// A video that was started and is not finished: drawing the page again would put it back to the start.
const watching = () => [...document.querySelectorAll('#main video')].some(v => (v.paused === false || v.currentTime > 0) && !v.ended);
const busy = () => typing() || watching();
const tryAgain = e => { load.was = null; toast(e.message); };      // what this screen asked for did not come: the next look draws it again, news or not
setInterval(() => busy() || load(), 20000);
