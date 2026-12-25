/* Settings, behind the gear: which services have a key, and whether each one works. Reads /api/settings
   (smf/board_all/settings.py), which answers with states and fixed words, never a key or any part of one.
   It draws itself inside #view-settings whenever the address ends in #settings; app.js shows and hides that box.
   MCSettings.readOnly(true) is for the tour: every button is switched off, and the server refuses as well. */
const MCSettings = (() => {
  const LOOK = {missing: ['Missing', 'line'], unverified: ['Added, not checked', ''], verified: ['Working', 'ok'], not_working: ['Not working', 'or']};
  const box = () => document.getElementById('view-settings');
  const top = ownBoard ? '../../' : '';                    // Settings belongs to Mission Control, not to one brand's address
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
  let looking = false, busy = false, data = null, told = '';

  async function ask(path, method = 'GET') {
    const change = method !== 'GET', headers = change ? {'Content-Type': 'application/json'} : {};
    if (looking) headers['X-Factory-Read-Only'] = '1';
    let r, j;
    try { r = await fetch(top + 'api/settings' + path, {method, headers, body: change ? '{}' : undefined}); j = await r.json(); }
    catch (_) { throw new Error('Mission Control did not answer. Is it still open? Reload the page and try again.'); }
    if (!r.ok) throw new Error(j.error || 'That did not work. Nothing was changed.');
    return j;
  }

  const sayBox = words => `<div class="say"><span class="label">Or say this to your AI</span><p>“${esc(words)}”</p><button type="button" class="btn sm" data-say="${esc(words)}">Copy<span class="sr-only"> “${esc(words)}”</span></button></div>`;
  function service(s) {
    const [words, look] = LOOK[s.state];
    return `<section class="box service"><div><h3>${esc(s.name)} <span class="chip ${look}">${words}</span></h3>
      <p>${esc(cap(s.for))}.</p>
      ${s.notes.map(n => `<p class="why ${s.state === 'not_working' ? 'stop' : ''}">${esc(n)}</p>`).join('')}
      <p class="small"><b>What it costs:</b> ${esc(s.cost)}${s.checked ? ` Price checked ${esc(s.checked)}.` : ''} <a href="${esc(s.prices)}" target="_blank" rel="noopener noreferrer">Their price page</a></p>
      <details><summary>Where to find the key, and where it goes</summary>${s.find ? `<p>${esc(cap(s.find))}</p>` : ''}
        <p>In your keys file, paste ${s.lines.map(l => `${esc(l.what)} after <code>${esc(l.name)}=</code>`).join(' and ')}, with no spaces.</p></details></div>
      <div class="side"><a class="btn sm" href="${esc(s.get)}" target="_blank" rel="noopener noreferrer" aria-label="Get a key from ${esc(s.name)}, opens in a new tab">Get a key ↗</a>${sayBox(s.say)}</div></section>`;
  }
  function brandPart(list) {
    return list.length
      ? `<div class="box">${list.map(b => `<div class="planrow"><b>${esc(b.name)}</b><a class="btn sm" href="${top}summary/${encodeURIComponent(b.id)}/">See its summary</a></div>`).join('')}</div>${sayBox(data.asks.add_brand)}`
      : `<p class="lead">You have not set up a brand yet. Your AI asks what your business is, then a page opens here with a few short questions.</p>${sayBox(data.asks.setup)}`;
  }
  function draw() {
    const b = box();
    if (!b || !data) return;
    const off = looking || busy ? 'disabled' : '';
    b.innerHTML = hero('Settings', 'Your <em>keys</em> and your brand', 'Writing, carousels and cards, and reviewing are free and need no key. A key is only for the extras below.') + `<div class="wrap">
      <section class="sec"><h2>Keys</h2>
        <p class="lead">A key (some sites say API key, or token) is a long password that lets the Social Media Factory use a service as you. Keys are saved in a file on your computer. This page never shows them, and your AI is told never to read them.</p>
        <div class="btnrow"><button type="button" class="btn ink" data-set-do="check" aria-describedby="setCheckIs" ${off}>${busy ? 'Checking…' : 'Check my keys'}</button><span class="small" id="setCheckIs">Asks ${esc(data.can_check.join(', '))} whether each key works. Free, and it changes nothing there.</span></div>
        <div class="btnrow"><button type="button" class="btn" data-set-do="open-file" aria-describedby="setOpenIs" ${off}>Open my keys file</button><span class="small" id="setOpenIs">Opens the file in your computer’s text editor, so you can paste a key in and save. Do not do this while someone can see your screen.</span></div>
        <p role="status" id="setSaid" class="${told ? 'why' : ''}">${esc(told)}</p>
        ${data.problems.map(p => `<p class="why stop">Your keys file needs a look: ${esc(p)}.</p>`).join('')}
        ${data.services.map(service).join('')}</section>
      <section class="sec"><h2>Your brand</h2>${brandPart(data.brands)}</section></div>`;
  }
  function say(words) { told = words; const p = document.getElementById('setSaid'); if (p) { p.textContent = words; p.className = words ? 'why' : ''; } }

  async function show(again) {
    const b = box();
    if (!b) return;
    try {
      const got = await ask('');
      if (again && JSON.stringify(got) === JSON.stringify(data)) return;      // nothing new: leave the page as they have it
      data = got; draw();
    }
    catch (e) { data = null; b.innerHTML = `<div class="err"><h2>Settings could not be read</h2><p class="lead">${esc(e.message)}</p></div>`; }
  }
  async function press(what) {
    if (busy || looking) return;
    busy = what === 'check'; told = ''; draw();
    let words;
    try { const j = await ask('/' + what, 'PUT'); if (j.services) data = j; words = j.said; }
    catch (e) { words = e.message; }
    busy = false; draw(); say(words);                       // drawn first, then said, so a screen reader hears it
    const again = box() && box().querySelector(`[data-set-do="${what}"]`); if (again) again.focus({preventScroll: true});
  }

  document.addEventListener('click', e => {                // a sentence to say (data-say) is copied by start.js, with the one notice
    const t = e.target.closest('[data-set-do]');
    if (t && box() && box().contains(t)) press(t.dataset.setDo);
  });
  const here = () => { if (location.hash === '#settings') { told = ''; show(); } };
  window.addEventListener('hashchange', here);
  // They were away, perhaps editing the keys file: show what is true now.
  window.addEventListener('focus', () => { if (location.hash === '#settings' && !busy) show(true); });
  here();
  return {show: () => show(), readOnly(on) { looking = !!on; draw(); }};
})();
