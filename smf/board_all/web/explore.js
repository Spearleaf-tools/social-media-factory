/* Explore: one dark room for the pictures of a brand's posts, with a tab for each (map.js, going-out.js). Nothing of it runs,
   loads or moves until somebody opens it: app.js says when to show it and when to close it. The only things elsewhere are two
   still doors, on Results and on Plan. */
const MC3D = (() => {                                       // the 3D library, fetched once, by the first tab that needs it
  let library = null;
  return () => library = library || new Promise((done, failed) => {
    const s = document.createElement('script');
    s.src = 'mc/three.min.js'; s.onload = done;
    s.onerror = () => { library = null; s.remove(); failed(new Error('Part of this page did not load. Reload it and try again.')); };
    document.head.append(s);
  });
})();
const exSeen = {};                                          // what each tab was drawn from, to know when something newer came in
let exEarly = {};                                           // asked for while the mouse was still on its way (MCExplore.early)
const exRead = async path => { const soon = exEarly[path]; exEarly = {}; const d = await (soon || api(path)); exSeen[path] = JSON.stringify(d); return d; };
// The small print of both tabs: when the numbers were last fetched, and how many posts that is.
const exWhen = d => d.updated ? `<span>Updated ${esc(new Date(d.updated).toLocaleString('en-US', {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}))}</span>` : '';
// A picture is drawn again and again while somebody looks. After two minutes untouched it stands still, until the mouse is back.
const exRest = (el, wake) => {
  let last = performance.now(), asleep = false;
  const seen = () => { last = performance.now(); if (asleep) { asleep = false; wake(); } }, on = ['pointermove', 'pointerdown', 'wheel', 'keydown'];
  on.forEach(e => window.addEventListener(e, seen, {passive: true}));
  return {due: () => asleep = performance.now() - last > 120000, seen, stop: () => on.forEach(e => window.removeEventListener(e, seen))};
};
const MCExplore = (() => {
  const TABS = {map: ['Topics', MCMap], 'going-out': ['Going out', MCOut]};
  const DOORS = {map: ['explore-topics', 'See what you\'ve covered', 'Everything posted so far, by subject. The thin areas are what you haven\'t talked about.'],
    'going-out': ['explore-going-out', 'Watch it go out', 'Every post leaving for its network, and which ones took off.']};
  const room = document.getElementById('view-explore'), tabs = room.querySelector('.ex-tabs');
  let last = 'going-out';                                   // the menu opens the tab somebody was on
  tabs.innerHTML = `<nav aria-label="Explore">${Object.entries(TABS).map(([k, [l]]) => `<a href="#${k}">${l}</a>`).join('')}</nav><button type="button" ${document.fullscreenEnabled ? '' : 'hidden'}>Full screen</button><button type="button" class="ex-new" hidden>New numbers are in. Update</button>`;
  const fresh = tabs.querySelector('.ex-new');
  tabs.querySelector('button').onclick = () => document.fullscreenElement ? document.exitFullscreen() : room.requestFullscreen();
  document.addEventListener('fullscreenchange', () => { tabs.querySelector('button').textContent = document.fullscreenElement ? 'Leave full screen' : 'Full screen'; requestAnimationFrame(() => window.dispatchEvent(new Event('resize'))); });      // the picture fits itself again
  function show(id) {
    if (id in TABS && id !== last) { last = id; fresh.hidden = true; }
    tabs.querySelectorAll('a').forEach(a => a.setAttribute('aria-current', a.getAttribute('href') === '#' + last ? 'page' : 'false'));
    for (const [k, [, tab]] of Object.entries(TABS)) if (k !== last) { tab.close(); document.getElementById('view-' + k).hidden = true; }
    document.getElementById('view-' + last).hidden = false;
    TABS[last][1].show();
    if (!watch) { sig = ''; look(); watch = setInterval(look, 60000); }
  }
  // The morning pull (or anything else that saves for this brand) reaches a page that is left open. Nobody is interrupted: the picture
  // is only drawn again by itself when it is out of sight or was not touched for five minutes; otherwise a button offers it.
  let watch = 0, sig = '', touched = Date.now();
  for (const e of ['pointerdown', 'wheel', 'keydown']) room.addEventListener(e, () => touched = Date.now(), {passive: true});
  const again = () => { fresh.hidden = true; TABS[last][1].close(); TABS[last][1].show(); };
  fresh.onclick = again;
  async function look() {
    const c = current(), path = c && `api/${last}?client=${encodeURIComponent(c.key)}`;
    if (!c || !c.connected) return;
    try {
      const now = c.key + JSON.stringify((await api('api/version?client=' + encodeURIComponent(c.key))).sig), first = !sig.startsWith(c.key + '[');
      if (now === sig) return;
      sig = now; if (first || !exSeen[path]) return;
      const was = exSeen[path], d = JSON.stringify(await api(path));
      if (!watch || d === was || exSeen[path] !== was) return;
      if (document.hidden || Date.now() - touched > 300000) again(); else fresh.hidden = false;
    } catch (_) { sig = ''; }                               // the app was closed or is busy: the next look tries again
  }
  // The mouse on the menu item or on a door is a good sign: what is needed is fetched then, not after the press. Nothing is drawn.
  function early(id) {
    const c = current(), path = c && c.connected && `api/${id in TABS ? id : last}?client=${encodeURIComponent(c.key)}`;
    if (!inApp || watch || !path || exEarly[path]) return;
    exEarly = {[path]: api(path)}; exEarly[path].catch(() => { exEarly = {}; }); MC3D().catch(() => {});
    setTimeout(() => { exEarly = {}; }, 20000);
  }
  for (const e of ['pointerover', 'focusin']) document.addEventListener(e, x => {
    const a = x.target.closest && x.target.closest('#appnav a[href="#explore"],a.exdoor'); if (a) early(a.getAttribute('href').slice(1));
  });
  const close = () => { clearInterval(watch); watch = 0; fresh.hidden = true; Object.values(TABS).forEach(([, tab]) => tab.close()); };
  // A still picture and a button. Not there for a brand with nothing posted, or on a board that runs without the app around it.
  function door(id) {
    if (!inApp || !inScope().some(c => c.results && c.results.posted_total)) return '';
    const [picture, title, words] = DOORS[id];
    return `<a class="exdoor" href="#${id}">${['light', 'dark'].map(m => `<img class="ex-${m}" src="mc/${picture}-${m}.jpg" alt="" width="640" height="320" loading="lazy">`).join('')}<span><b>${title}</b><span>${words}</span></span><span class="btn sm">Open</span></a>`;
  }
  return {show, close, door, look};
})();
