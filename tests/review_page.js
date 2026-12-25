/* A stand-in browser for tests/test_review_words.py: runs the review page's own script on made-up posts, does the given
   steps, and says what is on the page after each. Every card on the page counts as in full view, so each is looked at,
   except those in `unseen`, which wait for a {look: id} step. Changes go to made-up posts that refuse an old `rev`, as the
   Factory does; {disk: {id: {...}}} changes one behind the page's back.
   It lays nothing out and sends nothing: what a screen looks like needs a real browser. */
const fs = require('fs'), given = JSON.parse(fs.readFileSync(0, 'utf8'));
const script = fs.readFileSync(given.page, 'utf8').split('<script>')[1].split('</script>')[0];
const all = {}, heard = {}, copied = [], sent = [], looks = [];
let due = [];
class El {
  constructor(tag) { this.tag = tag; this.nodeType = 1; this.kids = []; this.dataset = {}; this.hidden = false; this.at = {}; this.style = {setProperty() {}}; this.elements = {}; }
  append(...k) { k.forEach(e => { if (e.tag) e.parentNode = this; }); this.kids.push(...k); }
  get id() { return this.at.id || ''; }
  get textContent() { return this.kids.map(k => typeof k === 'string' ? k : k.textContent).join(''); }
  set textContent(v) { this.kids = v ? [String(v)] : []; }
  get children() { return this.kids.filter(k => k.tag); }
  get childNodes() { return this.kids; } get firstChild() { return this.children[0]; }
  get classList() { return {toggle() {}, add() {}, remove() {}}; }
  setAttribute(k, v) { this.at[k] = v; }
  replaceWith(e) { e.parentNode = this.parentNode; this.parentNode.kids[this.parentNode.kids.indexOf(this)] = e; }
  get tagName() { return this.tag.toUpperCase(); }
  get className() { return this.at.class || ''; } set className(v) { this.at.class = v; }
  get value() { return this.typed || ''; } set value(v) { this.typed = String(v).replace(/\r\n?/g, '\n'); }    // as a real box does
  get name() { return this.at.name; } get type() { return this.at.type; }
  contains(e) { for (; e; e = e.parentNode) if (e === this) return true; return false; }
  put(e, by) { const all = this.parentNode.kids; e.parentNode = this.parentNode; all.splice(all.indexOf(this) + by, 0, e); }
  after(...k) { k.reverse().forEach(e => this.put(e, 1)); }
  prepend(e) { e.parentNode = this; this.kids.unshift(e); }
  one(s) {
    return s.match(/^\w+|#[\w-]+|\.[\w-]+|\[[^\]]+\]/g).every(p => p[0] === '#' ? this.id === p.slice(1) : p[0] === '.' ? this.className.split(' ').includes(p.slice(1))
      : p[0] === '[' ? (([, k, how, v]) => v === undefined ? k in this.at || (k.startsWith('data-') && k.slice(5) in this.dataset) : how ? (this.at[k] || '').startsWith(v) : this.at[k] === v)(/^\[([\w-]+)(?:(\^?)="?([^"]*)"?)?\]$/.exec(p)) : this.tag === p);
  }
  matches(sel) { return sel.split(', ').some(s => { const [last, up] = s.match(/\S+\[[^\]]+\]|\S+/g).reverse(); if (!this.one(last)) return false;
    let e = this.parentNode; while (up && e && !e.one(up)) e = e.parentNode; return !up || !!e; }); }
  querySelectorAll(sel) { return this.find(e => e.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  find(test) { return this.children.flatMap(k => [...(test(k) ? [k] : []), ...k.find(test)]); }
  closest(sel) { let e = this; while (e && !e.matches(sel)) e = e.parentNode; return e || null; }
  focus() { document.activeElement = this; } scrollIntoView() {} setSelectionRange() {} showModal() {} close() {}
  remove() { if (this.parentNode) this.parentNode.kids = this.parentNode.kids.filter(k => k !== this); }
}
const cards = () => (all.feed ? all.feed.find(e => /^card /.test(e.className || '')) : []);
const byId = id => all[id] || (all.feed && all.feed.find(e => e.id === id)[0]) || (/^(card|ack|rest)/.test(id) ? null : (all[id] = new El('div'), all[id].at.id = id, all[id]));
const document = {createElement: t => new El(t), createTextNode: t => ({nodeType: 3, textContent: t}), documentElement: new El('html'), body: new El('body'),
  getElementById: byId, querySelectorAll: sel => sel === '#feed .card' ? cards() : [], querySelector: sel => (all.feed && all.feed.querySelector(sel)) || null, addEventListener: (k, f) => (heard[k] = heard[k] || []).push(f)};
class IntersectionObserver {
  constructor(f) { this.f = f; }
  observe(target) { if (hidden.has(target.dataset.id)) { watchers.push([this, target]); return; }
    const r = {height: 100}; this.f([{target, isIntersecting: true, boundingClientRect: r, rootBounds: {height: 900}, intersectionRect: r}]); }
  disconnect() {}
}
const hidden = new Set(given.unseen || []), watchers = [], disk = given.info.posts;
const DOES = {approve: {status: 'approved', approval: 'current', approve_block: 'This post is already approved.'}, remake: {status: 'regen_queued', approve_block: 'A remake has been asked for.'},
  reject: {status: 'rejected', approve_block: 'This post was turned down.'}, undo: {status: 'lint_pass', approve_block: ''}};
const change = (post, to) => Object.assign(post, to, {rev: post.rev + 1, content_sha: ['text', 'first_comment', 'thread', 'media'].some(k => k in to) ? post.content_sha + '+' : post.content_sha});
const window = {matchMedia: () => ({matches: false}), addEventListener() {}, IntersectionObserver};
const navigator = {clipboard: {writeText: async t => { copied.push(t); }}};
let down = false, again = null;
const setInterval = f => { again = f; return 1; }, clearInterval = () => { again = null; };
const fetch = async (url, o) => {
  if (down) throw new Error('lost connection');
  if (o && o.method === 'POST') {
    const body = JSON.parse(o.body), [, id, what] = /^api\/post\/(.+)\/(\w+)$/.exec(url) || [0, '', 'approve-all'], post = disk.find(p => p.id === decodeURIComponent(id));
    sent.push([id, what, body]);
    const answer = (status, data) => ({ok: status === 200, status, json: async () => JSON.parse(JSON.stringify(data))});
    if (!post) return answer(200, {approved: body.posts.map(p => p.id), skipped: []});
    if (what === 'seen' ? body.content_sha !== post.content_sha : body.rev !== post.rev) return answer(409, {error: 'This post was changed by something else after you opened it.', post});
    if (what === 'seen') post.seen = true;
    else change(post, what === 'edit' ? {text: body.text, first_comment: body.first_comment, thread: body.thread || []} : DOES[what]);
    return answer(200, {post});
  }
  const one = disk.find(p => 'api/post/' + p.id === url);
  if (one) return {ok: true, json: async () => JSON.parse(JSON.stringify({post: one}))};
  if (url !== 'api/batch') throw new Error(url);
  return {ok: true, json: async () => JSON.parse(JSON.stringify(given.info))};
};
const localStorage = {getItem: () => null}, CSS = {escape: t => t};
window.addEventListener = (k, f) => (heard[k] = heard[k] || []).push(f);
const later = (f, ms) => { if (ms === 700) due.push(f); return due.length; };
new Function('setInterval', 'clearInterval', 'CSS', 'document', 'window', 'navigator', 'fetch', 'localStorage', 'location', 'setTimeout', 'clearTimeout', 'IntersectionObserver', script)(
  setInterval, clearInterval, CSS, document, window, navigator, fetch, localStorage, {hash: given.hash || ''}, later, n => { due[n - 1] = () => {}; }, IntersectionObserver);
const settle = () => new Promise(go => setTimeout(go, 5));
async function look() {
  await settle();
  const now = due; due = []; now.forEach(f => f());
  await settle();
  const done = all.done, all_open = all['all-open'], rest = byId('rest');
  looks.push({done: done.hidden || !done.kids.length ? null : done.textContent, counts: all.counts.textContent, feed: all.feed.textContent, rest: rest && rest.textContent,
    cards: cards().map(c => c.dataset.id), said: all.toasts ? all.toasts.children.map(t => t.textContent) : [],
    boxes: Object.fromEntries(cards().map(c => [c.dataset.id, Object.fromEntries(c.querySelectorAll('textarea, input[type=text]').map(t => [t.name, t.value]))])),
    ticked: cards().filter(c => c.find(e => e.dataset.act === 'tick' && e.checked).length).map(c => c.dataset.id), go: (all['all-go'] || {}).textContent,
    status: Object.fromEntries(disk.map(p => [p.id, p.status])),
    seen: sent.filter(s => s[1] === 'seen').map(s => s[0]), all_open: all_open.hidden ? null : all_open.textContent,
    buttons: Object.fromEntries(cards().map(c => [c.dataset.id, c.find(e => e.className === 'actions').flatMap(a => a.children.map(b => b.textContent + (b.at.disabled === undefined ? '' : ' (greyed)')))]))});
}
(async () => {
  await look();
  const tell = (kind, ev) => (heard[kind] || []).forEach(f => f({preventDefault() {}, ...ev}));
  const card = id => cards().find(c => c.dataset.id === id);
  for (const step of given.steps) {
    if (typeof step === 'object') {
      if (all.toasts) all.toasts.kids = [];
      if (step.press) { const target = step.press.length === 1 ? byId(step.press[0]) : card(step.press[0]).find(e => e.dataset.act === step.press[1])[0];
        if (!target) throw new Error('no such button: ' + step.press); for (let i = 0; i < (step.times || 1); i++) tell('click', {target, detail: step.detail || i + 1}); }
      if (step.type) { const box = card(step.type[0]).querySelector('[name="' + step.type[1] + '"]'); box.focus(); box.value = step.type[2]; }
      if (step.key) for (let i = 0; i < (step.times || 1); i++) { tell('keydown', {key: step.key, repeat: !step.sly && i > 0}); await settle(); }
      if (step.key) tell('keyup', {key: step.key});
      if ('down' in step) { down = step.down; if (!down && again) again(); }
      if (step.on) card(step.on).focus();
      if (step.disk) Object.entries(step.disk).forEach(([id, to]) => change(disk.find(p => p.id === id), to));
      if (step.look) { hidden.delete(step.look); watchers.splice(0).forEach(([w, t]) => w.observe(t)); }
      if (step.filter) tell('change', {target: {form: {id: 'filters'}, name: step.filter[0], value: step.filter[1]}});
      await look();
      continue;
    }
    const target = step === 'rest' ? byId('rest') : cards().flatMap(c => c.find(e => e.dataset.act === 'tick' && step === 'tick'))[0];
    if (step === 'tick') target.checked = !target.checked;
    if (!target) throw new Error('no such step: ' + step);
    heard.click.forEach(f => f({target}));
    await look();
  }
  all.done.find(e => e.dataset.act === 'copy-next').forEach(target => heard.click.forEach(f => f({target})));
  process.stdout.write(JSON.stringify({looks, copied, sent}), () => process.exit(0));
})().catch(e => { console.error(e); process.exit(1); });
