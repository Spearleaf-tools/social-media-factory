/* Final check (finished videos that need a person's OK), Calendar, and "This week" on Home. */

/* ---------- Final check ---------- */
let fcIdx = 0;
function fcQueue() {
  return itemsWhere(i => i.flags.includes('to check'));
}
SCREENS.final = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);
  const q = fcQueue();
  if (!q.length) return `${hero('Nothing waiting for <em>your OK</em>')}${subnav2('final')}<div class="wrap">${emptyHTML('No finished videos to check', 'When your AI has finished a video, it waits here for you to watch it and say OK, before it can be posted.')}</div>`;
  if (fcIdx >= q.length) fcIdx = q.length - 1;
  const it = q[fcIdx], data = itemCache[it.client + '|' + it.id];
  if (!data) getItem(it.client, it.id).then(render).catch(tryAgain);
  const video = data && data.detail.file;
  return `${hero(`Video <em>${fcIdx + 1}</em> of ${q.length} waiting for your OK`, '', `<button class="btn sm" type="button" id="fcAll">OK ${allOf(q.length)}</button>`)}
    ${subnav2('final')}
    <div class="wrap"><div class="rv" data-fcfor="${esc(it.client + '|' + it.id)}" data-fcsha="${data ? esc(data.detail.sha256) : ''}">
      <div><div class="phone"><div class="screen" style="padding:0;display:block">${video ? `<video src="video/${encodeURIComponent(it.client)}?file=${encodeURIComponent(video)}&v=${data.detail.sha256.slice(0, 12)}" controls playsinline preload="metadata" style="width:100%;height:100%;object-fit:contain;display:block;background:#000"></video>` : '<p class="lead" style="padding:20px">Loading…</p>'}</div></div></div>
      <div style="display:flex;flex-direction:column;gap:18px">
        <div>${scope === 'all' ? `<span class="fmt2">${esc(clientOf(it.client).name)}</span>` : ''}${madeBar({...it, made: it.made}).replace(/<button[^>]*data-made-switch[^>]*>.*?<\/button>/, '')}<h2 style="margin-top:8px">${esc(it.title)}</h2>${data && data.detail.approval ? `<p class="lead" style="margin-top:4px">${esc(data.detail.approval)}</p>` : ''}</div>
        <div class="rec"><div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn ink" type="button" id="fcOk" style="padding:12px 24px;font-size:15px">OK to post</button><button class="btn ghost" type="button" id="fcSkip" style="padding:12px 20px;font-size:15px">Skip</button></div></div>
        <div><span class="label">Or send back to ${esc(theAI())}, one tap</span><div class="reasons" style="margin-top:8px">${['Hook is weak', 'Fact looks off', 'Audio or captions off', 'Doesn\'t sound like me', 'Something else'].map(r => `<button class="reason" type="button" data-fcreason="${esc(r)}">${esc(r)}</button>`).join('')}</div></div>
        <dl class="dl box" style="padding:14px 18px"><dt>Batch</dt><dd>${esc(it.batch)}</dd><dt>Finished</dt><dd>${esc(ago(it.updated))}</dd>${video ? `<dt>File</dt><dd style="word-break:break-all">${esc(video)}</dd>` : ''}</dl>
      </div></div></div>`;
};

// A wide video gets a wide frame, once its own size is known: a yes is for the whole picture. (This one does not bubble, so it is caught on the way down.)
document.addEventListener('loadedmetadata', e => {
  const v = e.target, box = v.closest && v.closest('[data-fcfor]'); if (!box || v.videoWidth <= v.videoHeight) return;
  box.classList.add('wide'); v.closest('.screen').style.aspectRatio = `${v.videoWidth} / ${v.videoHeight}`;
  const tag = box.querySelector('.shape'); if (tag) { tag.className = 'shape long'; tag.title = 'Horizontal'; tag.innerHTML = `<i aria-hidden="true"></i>${Math.abs(v.videoWidth / v.videoHeight - 16 / 9) < .05 ? '16:9' : 'Wide'}`; }
}, true);

/* ---------- pipeline sub-tabs, now with Final check ---------- */
function subnav2(active) {
  const s = srQueue().length, f = fcQueue().length;
  const a = (id, l, n) => `<a href="#${id}" aria-current="${active === id ? 'page' : 'false'}">${l}${n ? ` <span class="count">${fmt(n)}</span>` : ''}</a>`;
  return `<div class="subnav-wrap"><nav class="subnav" aria-label="Pipeline views">${a('pipeline', 'Board')}${a('scripts', 'Script review', s)}${a('final', 'Final check', f)}</nav></div>`;
}

/* ---------- Calendar ---------- */
let calData = null, calFor = null, calDay = null, calMonth = '';       // calMonth: "2027-01", or '' for the month it is now
const monthWords = (m, how = {month: 'long', year: 'numeric'}) => dayWords(m + '-01', how);
const monthFrom = (m, step) => { const d = new Date(m + '-01T12:00:00Z'); d.setUTCMonth(d.getUTCMonth() + step); return d.toISOString().slice(0, 7); };
function failedDays(fs) {
  const ds = [...new Set(fs.map(f => f.day))].sort().map(d => new Date(d + 'T12:00:00').toLocaleDateString('en-US', {month: 'short', day: 'numeric'}));
  return ds.length > 2 ? `${ds[0]} to ${ds[ds.length - 1]}` : ds.join(' and ');
}
// Posts that did not go out, in the same words here and on Home: one group for each client, network and reason.
const failedTitle = fs => `Didn't go out · ${fs.length} post${fs.length === 1 ? '' : 's'}`;
function failedGroups(fs) {
  const by = {};
  fs.forEach(f => { const k = (NET[f.platform] || f.platform) + ' · ' + ({ERROR: 'error', WAITING: 'waiting for confirmation'}[f.status] || 'not sure it went out'); (by[f.client + k] = by[f.client + k] || []).push(Object.assign(f, {k})); });
  return Object.values(by);
}
function failedHTML(cs) {                                    // Home's one line. Nothing closes it: it leaves when the post is settled
  const fs = cs.flatMap(c => c.failed || []), groups = failedGroups(fs);
  if (!fs.length) return '';
  const said = groups.slice(0, 2).map(g => (scope === 'all' ? esc(clientOf(g[0].client).name) + ' · ' : '') + `${esc(g[0].k)} · ${failedDays(g)}`);
  return `<p class="lead" id="failed"><span class="chip or">${failedTitle(fs)}</span> ${said.join('; ')}${groups.length > 2 ? `; and ${groups.length - 2} more` : ''}. <a href="#calendar">See the calendar</a></p>`;
}
const dayWords = (day, how) => new Date(day + 'T12:00:00').toLocaleDateString('en-US', how);
const LONG_DAY = {weekday: 'long', month: 'long', day: 'numeric'};
const clock = p => p.at === '' ? '' : new Date('2000-01-01T' + p.time.slice(11, 16)).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit'});
const dots = (...parts) => parts.filter(Boolean).join(' · ');      // a post recorded with its day only has no time to say
const netName = p => NET[p.platform] || p.platform;
// One piece can go to several networks, each with its own caption: the same topic, or else the same first words, is one piece.
function pieces(posts) {
  const by = {};
  posts.forEach((p, i) => { const k = p.client + '|' + (p.piece || p.title.toLowerCase().slice(0, 40) || i); (by[k] = by[k] || []).push(p); });
  return Object.values(by);
}
const nets = ps => { const names = [...new Set(ps.map(netName))]; return names.length > 1 ? names.length + ' networks' : names[0]; };
function dayCell(day, posts) {
  const all = pieces(posts), today = day === calData.today;
  return `<button class="cday ${posts.length ? 'has' : ''} ${today ? 'today' : day < calData.today ? 'past' : ''} ${day.startsWith(calData.month) ? '' : 'other'}" type="button" data-day="${day}" aria-expanded="${calDay === day}">
    <span class="cdate"><span class="cwd">${dayWords(day, {weekday: 'short'})} </span>${dayWords(day, day === calData.start || day.endsWith('-01') ? {month: 'short', day: 'numeric'} : {day: 'numeric'})}${today ? ' · Today' : ''}</span>
    ${all.slice(0, 3).map(ps => `<span class="cpost ${ps.every(p => p.status === 'posted') ? 'out' : ps.every(p => p.status === 'by-hand') ? 'hand' : ps.every(p => p.status === 'planned') ? 'plan' : ''}"><b>${esc(ps[0].title || '(no caption)')}</b><small>${dots(scope === 'all' && esc(clientOf(ps[0].client).ini), clock(ps[0]), esc(nets(ps)))}</small></span>`).join('')}
    ${all.length > 3 ? `<small class="cmore">+${all.length - 3} more</small>` : ''}</button>`;
}
function captionHTML(p, id) {
  const all = p.caption || '';
  return all.length <= 260 ? `<p class="cap">${esc(all || '(no caption)')}</p>` : fold(id, `<span class="cap short">${esc(all.slice(0, 200))}…</span> <u>Read all of it</u>`, `<p class="cap">${esc(all)}</p>`);
}
const giveOf = p => esc(JSON.stringify([p.client, p.batch, p.id, p.rev]));
// Approved posts that are booked nowhere: any of them can be given this day. It changes the plan on this computer and books nothing.
function giveHTML(day) {
  const free = calData.waiting.filter(p => p.day !== day); if (!free.length) return '';
  const row = p => `<div class="planrow"><div><b>${esc(p.title || '(no caption)')}</b><small>${dots(scope === 'all' && esc(clientOf(p.client).name), esc(netName(p)), esc(p.brand), p.day ? 'now planned for ' + dayWords(p.day, {month: 'short', day: 'numeric'}) : 'no day yet')}</small></div><button class="btn sm" type="button" data-give="${giveOf(p)}" data-on="${day}">Put it on this day</button></div>`;
  return `<div class="cpiece"><h3>Approved posts you can put here</h3><div class="box snug">${free.slice(0, 5).map(row).join('')}</div>${free.length > 5 ? fold('give|' + day, `${free.length - 5} more`, free.slice(5).map(row).join('')) : ''}</div>`;
}
function dayOpen(day, posts) {                               // opens right under the day that was pressed
  const past = day < calData.today, booked = posts.some(p => p.status !== 'posted'), planned = posts.some(p => p.status === 'planned'), brands = [...new Set(posts.map(p => p.client))];
  const what = past ? booked && 'stuck' : planned ? 'book_day' : booked ? 'change_day' : 'fill_day', say = what && ask(what, brands.length === 1 ? clientOf(brands[0]) : null).replace('[day]', dayWords(day, LONG_DAY));
  return `<section class="copen" aria-label="${dayWords(day, LONG_DAY)}"><div class="sec-h"><h2>${dayWords(day, LONG_DAY)}</h2><button class="linkbtn" type="button" data-day="${day}">Close</button></div>
    ${pieces(posts).map((ps, n) => `<div class="cpiece"><h3>${esc(ps[0].title || '(no caption)')}</h3>
      <p class="note-sm">${scope === 'all' ? esc(clientOf(ps[0].client).name) + ' · ' : ''}${ps.length > 1 ? `Goes to ${esc(nets(ps))}${ps.every(p => p.caption === ps[0].caption) ? ', with the same caption' : '. Each one has its own caption'}` : `Goes to ${esc(nets(ps))}`}</p>
      <div class="cnets">${ps.map((p, i) => `<div class="cnet"><div class="cnet-h"><b>${esc(netName(p))}</b><span class="chip ${p.status === 'posted' ? '' : 'line'}">${esc(p.says || 'Booked')}</span></div>
        <small>${dots(clock(p), esc(p.brand), p.views != null && fmt(p.views) + ' views')}</small>${captionHTML(p, `cal|${day}|${n}|${i}`)}${p.status === 'posted' && p.url ? postLink(p.url, 'Open the post', 'align-self:flex-start') : ''}
        ${p.status === 'planned' ? `<div class="btnrow"><input type="time" class="ctime" value="${esc(p.at)}" aria-label="Time for ${esc(p.title)} on ${esc(netName(p))}"><button class="btn sm" type="button" data-give="${giveOf(p)}" data-on="${day}" data-timed>Change the time</button></div>` : ''}</div>`).join('')}</div></div>`).join('')
      || `<p class="lead">${past ? 'Nothing went out this day.' : 'Nothing is booked for this day yet.'}</p>`}
    ${past ? '' : giveHTML(day)}${planned && !past ? `<p class="note-sm">Approved and planned, not booked: nothing goes out until ${esc(theAI())} has booked it, or saved it for you to post by hand.</p>` : ''}
    ${say ? sayBox(say, true) : ''}</section>`;
}
SCREENS.calendar = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);
  const asked = scope, key = [scope, calMonth, SNAP.generated].join('|');
  if (calFor !== key) {
    if (!calFor || calFor.split('|')[0] !== scope) calData = null;           // never one brand's days under another's name
    calFor = key;
    askFor('calendar', 'api/calendar?client=' + encodeURIComponent(scope) + '&month=' + calMonth, d => { calData = {waiting: [], ahead: [], ...d}; }, () => { calFor = asked + '|'; });      // asked for again at the next look
  }
  if (!calData) return hero('Calendar') + '<div class="wrap"><p class="lead">Loading…</p></div>';
  const go = (m, words, more = '') => `<button class="btn sm ghost" type="button" data-month="${m}" ${more}>${words}</button>`;
  const now = calData.today.slice(0, 7), want = calMonth || now;
  const arrows = go(monthFrom(want, -1), '‹', 'aria-label="The month before"') + go(now, 'Today', want === now ? 'disabled' : '') + go(monthFrom(want, 1), '›', 'aria-label="The month after"');
  if (calData.month && calData.month !== want) return hero(monthWords(want), 'Loading…', arrows) + '<div class="wrap"></div>';      // pressed, and on its way
  const old = !calData.month; if (old) calData.month = calData.today.slice(0, 7);      // the app that is running is from before the months
  const days = [];
  for (let i = 0; i < calData.days; i++) { const d = new Date(calData.start + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + i); days.push(d.toISOString().slice(0, 10)); }
  const inMonth = calData.posts.filter(p => p.day.startsWith(calData.month)), left = s => inMonth.filter(p => p.status === s && new Date(p.time) > Date.now()).length;     // a booked post whose time has passed is not still to come
  const n = (k, words) => k ? `<b>${fmt(k)}</b> ${words}` : '';
  const said = dots(n(left('scheduled'), 'booked'), n(left('by-hand'), 'to post by hand'), n(left('planned'), 'approved, not booked yet'), n(inMonth.filter(p => p.status === 'posted').length, 'went out'));
  const other = calData.ahead.filter(m => m.month !== calData.month);
  const by = {};
  calData.posts.forEach(p => { (by[p.day] = by[p.day] || []).push(p); });
  const fails = failedGroups(calData.failed);
  return hero(monthWords(calData.month), said || 'Nothing booked, and nothing went out',
      old ? 'Close the Social Media Factory and open it again to see the other months.' : arrows) + `<div class="wrap">
    ${calData.could_not_read.length ? `<div class="box"><b>Not the whole picture.</b> ${esc(calData.could_not_read.join(' '))}</div>` : ''}
    ${calData.posts.length ? '' : calData.waiting.length || other.length ? '' : emptyHTML('Nothing is booked yet', 'Your AI books the posts you approved, once you have seen the dates and said yes. Each one then shows on its day.', SNAP.asks.post)}
    ${fails.length ? `<section class="sec"><div class="sec-h"><span class="label">${failedTitle(calData.failed)}</span><span class="label">checked ${esc(ago(calData.failed_checked))}</span></div><div class="box" style="padding:6px 20px">${fails.map(fs => `<div class="prow named"><span class="who">${esc(clientOf(fs[0].client).name)}</span><div><b>${fs.length} · ${esc(fs[0].k)}</b><div class="s">${[failedDays(fs), esc([...new Set(fs.map(f => f.brand).filter(Boolean))].join(', ')), fs[0].title ? 'e.g. "' + esc(fs[0].title.slice(0, 70)) + '"' : ''].filter(Boolean).join(' · ')}</div></div><div></div></div>`).join('')}</div></section>` : ''}
    <section class="sec">${other.length ? `<div class="btnrow" id="ahead"><span class="label">Still to come</span>${other.map(m => go(m.month, `${monthWords(m.month, m.month.slice(0, 4) === now.slice(0, 4) ? {month: 'long'} : undefined)} <b class="num">${fmt(m.posts)}</b>`)).join('')}</div>` : ''}
      <p class="ckey note-sm"><span class="cpost out">Went out</span><span class="cpost">Booked</span>${calData.posts.some(p => p.status === 'by-hand') ? '<span class="cpost hand">For you to post by hand</span>' : ''}${calData.posts.some(p => p.status === 'planned') ? '<span class="cpost plan">Approved, not booked yet</span>' : ''}<span>Click a day to open it.</span></p>
      <div class="cal"><div class="cweek" aria-hidden="true">${days.slice(0, 7).map(d => `<span>${dayWords(d, {weekday: 'short'})}</span>`).join('')}</div>${days.map(d => dayCell(d, by[d] || []) + (calDay === d ? dayOpen(d, by[d] || []) : '')).join('')}</div></section>
    <p class="foot">Read from this computer's posting records and the last channel check. Each time is on that brand's own clock.</p></div>`;
};

/* ---------- Home: this week ---------- */
function weekHTML() {
  const cs = inScope(); if (!cs.length) return '';
  const sum = {}; cs.forEach(c => Object.entries(c.week || {}).forEach(([k, v]) => sum[k] = (sum[k] || 0) + v));
  if (!Object.values(sum).some(Boolean)) return '';
  const since = cs.map(c => c.since).filter(Boolean).sort()[0];
  const order = [['approved', 'Approved'], ['sent back', 'Sent back'], ['filmed', 'Filmed'], ['filmed or cut', 'Cut'], ['finished', 'Finished'], ['ok to post', 'OK to post'], ['scheduled', 'Scheduled'], ['posted', 'Posted']];
  const tiles = order.map(([k, l]) => `<div class="tile" style="padding:14px 16px"><span class="k">${l}</span><span class="big num" style="font-size:30px">${fmt(sum[k] || 0)}</span></div>`).join('');
  return `<section class="sec"><div class="sec-h"><span class="label">This week · what moved</span><span class="label">${since ? 'Tracking since ' + new Date(since).toLocaleDateString('en-US', {month: 'short', day: 'numeric'}) : ''}</span></div>
    <div class="grid4 week">${tiles}</div></section>`;
}

/* Home: files the board doesn't read yet (scripts saved somewhere new) */
function unreadHTML() {
  const keys = new Set(inScope().map(c => c.key));
  const us = (SNAP.unread || []).filter(u => scope === 'all' || keys.has(u.client));
  if (!us.length) return '';
  return `<section class="sec"><div class="sec-h"><span class="label">Not on the board yet · ${us.length} folder${us.length > 1 ? 's' : ''} with new scripts</span></div>
    <div class="box" style="padding:6px 20px">${us.map(u => `<div class="prow named"><span class="who">${esc((clientOf(u.client) || {name: u.client}).name)}</span><div><b>${u.files} file${u.files > 1 ? 's' : ''} · ${esc(u.folder.split('/').slice(-2).join(' / '))}</b><div class="s">e.g. ${esc(u.example)} · changed ${esc(ago(u.updated))}</div></div><div></div></div>`).join('')}</div>${sayBox(SNAP.asks.unread, true)}</section>`;
}

/* ---------- events ---------- */
// A yes or a no is for the video that is drawn, by its fingerprint: never for whatever is first in the list, or has its name, by then.
function fcPress(op, note, words) {
  return rvDecide(async () => {
    const box = $('[data-fcfor]'), it = box && fcQueue().find(i => i.client + '|' + i.id === box.dataset.fcfor);
    if (!it) return;
    if (!box.dataset.fcsha) { toast('The video is still loading, so nothing was saved. Watch it first.'); return; }
    await act(it.client, op, [it.id], note, {seen: {[it.id]: box.dataset.fcsha}}, words(it));
  });
}
const fcOk = () => fcPress('ok', '', it => `OK to post: ${it.title}`);
document.addEventListener('click', async e => {
  const t = e.target.closest('#fcOk,#fcSkip,#fcAll,[data-fcreason],[data-day],[data-month],[data-give]');
  if (!t) return;
  if (e.detail > 1 && (t.id === 'fcOk' || t.dataset.fcreason)) return;      // the second half of a double click would land on the next video
  if (t.id === 'fcOk') return fcOk();
  if (t.id === 'fcSkip') { fcIdx = (fcIdx + 1) % fcQueue().length; render(); return; }
  if (t.id === 'fcAll') {
    if (t.dataset.confirm !== '1') { t.dataset.confirm = '1'; t.textContent = `Yes, OK ${allOf(fcQueue().length)}`; t.classList.add('ink'); return; }
    return rvDecide(async () => {
      const byClient = {};
      fcQueue().forEach(i => (byClient[i.client] = byClient[i.client] || {})[i.id] = i.sha256);
      const saved = []; let n = 0;
      for (const [c, seen] of Object.entries(byClient)) {
        const ids = Object.keys(seen); n += ids.length;
        if (!await act(c, 'ok', ids, 'OK to post, whole batch', {seen}, `OK to post: ${n} video${n === 1 ? '' : 's'}.`, saved)) return;
      }
    });
  }
  if (t.dataset.fcreason) return fcPress('changes', t.dataset.fcreason, () => `Sent back to ${theAI()}: ${t.dataset.fcreason}.`);
  if (t.dataset.month) { calMonth = t.dataset.month === calData.today.slice(0, 7) ? '' : t.dataset.month; calDay = null; render(); return; }
  if (t.dataset.give) {
    const [client, batch, id, rev] = JSON.parse(t.dataset.give), day = t.dataset.on, from = scope, at = 'timed' in t.dataset ? t.parentNode.querySelector('input').value : '';
    if ('timed' in t.dataset && !at) { toast('Choose a time first.'); return; }
    t.disabled = true;
    try {
      const got = await api('api/day', {client, batch, id, rev, day, at});
      mine.add(got.id); if (scope === from) calFor = scope + '|'; await load(client);
      toast(`Planned for ${dayWords(got.when.slice(0, 10), LONG_DAY)} at ${clock({time: got.when.replace(' ', 'T')})}. Not booked yet.${got.check.length ? ' ' + got.check[0] : ''}`);
    } catch (err) { t.disabled = false; if (scope === from) calFor = scope + '|'; await load(client); toast(err.message); }
    return;
  }
  if (t.dataset.day) {
    calDay = calDay === t.dataset.day ? null : t.dataset.day; render();
    const day = $(`.cday[data-day="${t.dataset.day}"]`), open = $('.copen');       // the page was drawn again: stay on the day that was pressed
    if (day) day.focus({preventScroll: true});
    if (open) open.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  }
});
document.addEventListener('keydown', e => {
  if (location.hash !== '#final' || e.target.matches('input,textarea,select') || e.target.isContentEditable || e.metaKey || e.ctrlKey) return;
  if (e.key.toLowerCase() === 'a' && !e.repeat && rvKeyUp) { rvKeyUp = false; fcOk(); }       // a held key gives one yes (review.js sees it come up)
  if (e.key.toLowerCase() === 's') { fcIdx = (fcIdx + 1) % (fcQueue().length || 1); render(); }
});
