/* Final check (finished videos that need a person's OK), Calendar, and "This week" on Home. */
const PLATFORMS = ['youtube', 'instagram', 'tiktok', 'linkedin', 'facebook', 'twitter'];      // their order in the table

/* ---------- Final check ---------- */
let fcIdx = 0;
function fcQueue() {
  return itemsWhere(i => i.flags.includes('to check'));
}
SCREENS.final = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);
  const q = fcQueue();
  const head = `<div class="crumbs"><a href="#home">Home</a> / <a href="#pipeline">Pipeline</a> / Final check</div><div class="eyebrow">${esc(scopeName())} · finished videos waiting for your OK to post</div>`;
  if (!q.length) return `<section class="hero"><div class="hero-in"><div>${head}<h1>Nothing waiting for <em>your OK</em></h1><p class="sub">Finished videos that need a look before they post show up here.</p></div></div></section>${subnav2('final')}<div class="wrap">${emptyHTML('No finished videos to check', 'When your AI has finished a video, it waits here for you to watch it and say OK, before it can be posted.')}</div>`;
  if (fcIdx >= q.length) fcIdx = q.length - 1;
  const it = q[fcIdx], data = itemCache[it.client + '|' + it.id];
  if (!data) getItem(it.client, it.id).then(render).catch(e => toast(e.message));
  const video = data && data.detail.file;
  return `<section class="hero" style="padding-bottom:24px"><div class="hero-in"><div>${head}<h1 style="max-width:24ch">Video <em>${fcIdx + 1}</em> of ${q.length}</h1></div>
      <div class="timebox"><span class="label">Waiting for your OK</span><span class="big num">${q.length} <small>video${q.length === 1 ? '' : 's'}</small></span><button class="btn sm" type="button" id="fcAll">OK ${allOf(q.length)}</button></div></div></section>
    ${subnav2('final')}
    <div class="wrap"><div class="rv">
      <div><div class="phone"><div class="screen" style="padding:0;display:block">${video ? `<video src="video/${encodeURIComponent(it.client)}?file=${encodeURIComponent(video)}" controls playsinline preload="metadata" style="width:100%;height:100%;object-fit:cover;display:block;background:#000"></video>` : '<p class="lead" style="padding:20px">Loading…</p>'}</div></div></div>
      <div style="display:flex;flex-direction:column;gap:18px">
        <div>${scope === 'all' ? `<span class="fmt2">${esc(clientOf(it.client).name)}</span>` : ''}${madeBar({...it, made: it.made}).replace(/<button[^>]*data-made-switch[^>]*>.*?<\/button>/, '')}<h2 style="margin-top:8px">${esc(it.title)}</h2>${data && data.detail.approval ? `<p class="lead" style="margin-top:4px">${esc(data.detail.approval)}</p>` : ''}</div>
        <div class="rec"><div style="display:flex;flex-wrap:wrap;gap:8px"><button class="btn ink" type="button" id="fcOk" style="padding:12px 24px;font-size:15px">OK to post</button><button class="btn ghost" type="button" id="fcSkip" style="padding:12px 20px;font-size:15px">Skip</button></div></div>
        <div><span class="label">Or send back to ${esc(theAI())}, one tap</span><div class="reasons" style="margin-top:8px">${['Hook is weak', 'Fact looks off', 'Audio or captions off', 'Doesn\'t sound like me', 'Something else'].map(r => `<button class="reason" type="button" data-fcreason="${esc(r)}">${esc(r)}</button>`).join('')}</div></div>
        <dl class="dl box" style="padding:14px 18px"><dt>Batch</dt><dd>${esc(it.batch)}</dd><dt>Finished</dt><dd>${esc(ago(it.updated))}</dd>${video ? `<dt>File</dt><dd style="word-break:break-all">${esc(video)}</dd>` : ''}</dl>
      </div></div></div>`;
};

/* ---------- pipeline sub-tabs, now with Final check ---------- */
function subnav2(active) {
  const s = srQueue().length, f = fcQueue().length;
  const a = (id, l, n) => `<a href="#${id}" aria-current="${active === id ? 'page' : 'false'}">${l}${n ? ` <span class="count">${fmt(n)}</span>` : ''}</a>`;
  return `<div class="subnav-wrap"><nav class="subnav" aria-label="Pipeline views">${a('pipeline', 'Board')}${a('scripts', 'Script review', s)}${a('final', 'Final check', f)}</nav></div>`;
}

/* ---------- Calendar ---------- */
let calData = null, calFor = null, calDay = null;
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
SCREENS.calendar = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);
  const key = scope + '|' + SNAP.generated.slice(0, 15);
  if (calFor !== key) { calFor = key; api('api/calendar?client=' + encodeURIComponent(scope) + '&days=21').then(d => { calData = d; render(); }).catch(e => toast(e.message)); }
  const queued = calData ? calData.posts.filter(p => p.status === 'scheduled' && new Date(p.time) > Date.now()).length : 0;   // a booked post whose time has passed is not still to come
  const head = hero(`${esc(scopeName())} · last 7 days and the next 2 weeks`, calData ? `<em>${fmt(queued)}</em> post${queued === 1 ? '' : 's'} queued in the next 2 weeks` : 'Calendar', '');
  if (!calData) return head + '<div class="wrap"><p class="lead">Loading…</p></div>';
  const d0 = new Date(calData.start + 'T12:00:00'), days = [];
  for (let i = 0; i < calData.days; i++) { const d = new Date(d0); d.setDate(d0.getDate() + i); days.push(d.toISOString().slice(0, 10)); }
  const used = new Set([...inScope().flatMap(x => (x.runway || []).map(r => r.platform)), ...calData.posts.map(p => p.platform)].filter(Boolean));      // the networks they post to
  const nets = [...PLATFORMS.filter(n => used.has(n)), ...[...used].filter(n => !PLATFORMS.includes(n))];
  const by = {};
  calData.posts.forEach(p => { (by[p.day] = by[p.day] || []).push(p); });
  const fails = failedGroups(calData.failed);
  const rows = days.map(day => {
    const ps = by[day] || [], isToday = day === calData.today, past = day < calData.today;
    const label = new Date(day + 'T12:00:00').toLocaleDateString('en-US', {weekday: 'short', month: 'short', day: 'numeric'});
    const out = n => ps.every(p => p.status === 'posted' || (n && p.platform !== n));      // booked, and nobody saw it go out: not bold
    const cells = nets.map(n => { const k = ps.filter(p => p.platform === n).length; return `<td class="num">${k ? (out(n) ? `<b>${k}</b>` : k) : '·'}</td>`; }).join('');
    return `${day === calData.today ? `<tr class="divider"><td colspan="${nets.length + 2}"></td></tr>` : ''}<tr class="${isToday ? 'today' : ''} ${past ? '' : 'future'}" data-day="${day}" style="cursor:pointer"><td>${label}${isToday ? ' · today' : ''}</td>${cells}<td class="num">${ps.length && out() ? `<b>${ps.length}</b>` : ps.length || '·'}</td></tr>`;
  }).join('');
  const sel = calDay && by[calDay] ? by[calDay] : null;
  return head + `<div class="wrap">
    ${calData.could_not_read.length ? `<div class="box"><b>Not the whole picture.</b> ${esc(calData.could_not_read.join(' '))}</div>` : ''}
    ${calData.posts.length ? '' : emptyHTML('Nothing went out or is booked in these days', 'Your AI books the posts you approved, once you have seen the dates and said yes. Each one then shows on its day.', 'Post the approved ones.')}
    ${fails.length ? `<section class="sec"><div class="sec-h"><span class="label">${failedTitle(calData.failed)}</span><span class="label">checked ${esc(ago(calData.failed_checked))}</span></div><div class="box" style="padding:6px 20px">${fails.map(fs => `<div class="prow named"><span class="who">${esc(clientOf(fs[0].client).name)}</span><div><b>${fs.length} · ${esc(fs[0].k)}</b><div class="s">${[failedDays(fs), esc([...new Set(fs.map(f => f.brand).filter(Boolean))].join(', ')), fs[0].title ? 'e.g. "' + esc(fs[0].title.slice(0, 70)) + '"' : ''].filter(Boolean).join(' · ')}</div></div><div></div></div>`).join('')}</div></section>` : ''}
    ${calData.posts.length ? `<section class="sec"><div class="sec-h"><span class="label">Day by day · bold = went out, plain = booked</span><span class="label">Click a day to see its posts</span></div>
      <div class="tablewrap" style="overflow-x:auto"><table class="pgrid"><thead><tr><th>Day</th>${nets.map(n => `<th>${esc(NET[n] || n)}</th>`).join('')}<th>Total</th></tr></thead><tbody>${rows}</tbody></table></div></section>` : ''}
    ${sel ? `<section class="sec"><div class="sec-h"><h2>${new Date(calDay + 'T12:00:00').toLocaleDateString('en-US', {weekday: 'long', month: 'long', day: 'numeric'})}</h2><span class="label">${sel.length} post${sel.length === 1 ? '' : 's'}</span></div>
      <div class="box" style="padding:6px 20px">${sel.map(p => `<div class="prow"><span class="who">${esc(NET[p.platform] || p.platform)}</span><div><b>${esc(p.title || '(no caption)')}</b><div class="s">${scope === 'all' ? esc(clientOf(p.client).name) + ' · ' : ''}${new Date('2000-01-01T' + p.time.slice(11, 16)).toLocaleTimeString('en-US', {hour: 'numeric', minute: '2-digit'})}${p.brand ? ' · ' + esc(p.brand) : ''}${p.views != null ? ' · ' + fmt(p.views) + ' views' : ''}</div></div><div>${p.status === 'posted' && p.url ? postLink(p.url, 'Open') : `<span class="chip">${esc(p.says || 'Queued')}</span>`}</div></div>`).join('')}</div></section>` : ''}
    <p class="foot">Went out and queued = this computer's posting records and the last channel check. Each time is on that client's own clock.</p></div>`;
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
    <div class="box" style="padding:6px 20px">${us.map(u => `<div class="prow named"><span class="who">${esc((clientOf(u.client) || {name: u.client}).name)}</span><div><b>${u.files} file${u.files > 1 ? 's' : ''} · ${esc(u.folder.split('/').slice(-2).join(' / '))}</b><div class="s">e.g. ${esc(u.example)} · changed ${esc(ago(u.updated))}</div></div><div></div></div>`).join('')}</div>${sayBox('Connect these to Mission Control.', true)}</section>`;
}

/* ---------- events ---------- */
document.addEventListener('click', async e => {
  const t = e.target.closest('#fcOk,#fcSkip,#fcAll,[data-fcreason],tr[data-day]');
  if (!t) return;
  if (t.id === 'fcOk') { const it = fcQueue()[fcIdx]; return act(it.client, 'ok', [it.id], '', null, `OK to post: ${it.title}`); }
  if (t.id === 'fcSkip') { fcIdx = (fcIdx + 1) % fcQueue().length; render(); return; }
  if (t.id === 'fcAll') {
    if (t.dataset.confirm !== '1') { t.dataset.confirm = '1'; t.textContent = `Yes, OK ${allOf(fcQueue().length)}`; t.classList.add('ink'); return; }
    const q = fcQueue(); const byClient = {};
    q.forEach(i => (byClient[i.client] = byClient[i.client] || []).push(i.id));
    for (const [c, ids] of Object.entries(byClient)) await act(c, 'ok', ids, 'OK to post, whole batch', null, `OK to post: ${ids.length} videos.`);
    return;
  }
  if (t.dataset.fcreason) { const it = fcQueue()[fcIdx]; return act(it.client, 'changes', [it.id], t.dataset.fcreason, null, `Sent back to ${theAI()}: ${t.dataset.fcreason}.`); }
  if (t.dataset.day) { calDay = calDay === t.dataset.day ? null : t.dataset.day; render(); }
});
document.addEventListener('keydown', e => {
  if (location.hash !== '#final' || e.target.matches('input,textarea,select') || e.target.isContentEditable || e.metaKey || e.ctrlKey) return;
  if (e.key.toLowerCase() === 'a') { const it = fcQueue()[fcIdx]; if (it) act(it.client, 'ok', [it.id], '', null, `OK to post: ${it.title}`); }
  if (e.key.toLowerCase() === 's') { fcIdx = (fcIdx + 1) % (fcQueue().length || 1); render(); }
});
