/* A stand-in browser for tests/test_review_words.py: runs the review page's own script on made-up posts, does the given
   steps, and says what is on the page after each. Every card on the page counts as in full view, so each is looked at.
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
  get childNodes() { return this.kids; }
  get classList() { return {toggle() {}, add() {}, remove() {}}; }
  setAttribute(k, v) { this.at[k] = v; }
  replaceWith(e) { e.parentNode = this.parentNode; this.parentNode.kids[this.parentNode.kids.indexOf(this)] = e; }
  contains() { return false; }
  find(test) { return this.children.flatMap(k => [...(test(k) ? [k] : []), ...k.find(test)]); }
  closest(sel) { const fits = {'[data-act]': e => e.dataset.act, '.card': e => /^card /.test(e.className || '')}[sel]; let e = this; while (fits && e && !fits(e)) e = e.parentNode; return fits && e || null; }
  focus() {} scrollIntoView() {} remove() {} showModal() {}
}
const cards = () => (all.feed ? all.feed.find(e => /^card /.test(e.className || '')) : []);
const byId = id => all[id] || (all.feed && all.feed.find(e => e.id === id)[0]) || (/^(card|ack|rest)/.test(id) ? null : (all[id] = new El('div')));
const document = {createElement: t => new El(t), createTextNode: t => ({nodeType: 3, textContent: t}), documentElement: new El('html'), body: new El('body'),
  getElementById: byId, querySelectorAll: sel => sel === '#feed .card' ? cards() : [], querySelector: () => null, addEventListener: (k, f) => (heard[k] = heard[k] || []).push(f)};
class IntersectionObserver {
  constructor(f) { this.f = f; }
  observe(target) { const r = {height: 100}; this.f([{target, isIntersecting: true, boundingClientRect: r, rootBounds: {height: 900}, intersectionRect: r}]); }
  disconnect() {}
}
const window = {matchMedia: () => ({matches: false}), addEventListener() {}, IntersectionObserver};
const navigator = {clipboard: {writeText: async t => { copied.push(t); }}};
const fetch = async (url, o) => {
  if (o && o.method === 'POST') {
    const [, id, what] = /^api\/post\/(.+)\/(\w+)$/.exec(url), post = given.info.posts.find(p => p.id === decodeURIComponent(id));
    sent.push([id, what, JSON.parse(o.body)]);
    return {ok: true, json: async () => ({post: Object.assign({}, post, {seen: true})})};
  }
  if (url !== 'api/batch') throw new Error(url);
  return {ok: true, json: async () => given.info};
};
const later = (f, ms) => { if (ms === 700) due.push(f); return due.length; };
new Function('document', 'window', 'navigator', 'fetch', 'localStorage', 'location', 'setTimeout', 'clearTimeout', 'IntersectionObserver', script)(
  document, window, navigator, fetch, {getItem: () => null}, {hash: given.hash || ''}, later, n => { due[n - 1] = () => {}; }, IntersectionObserver);
const settle = () => new Promise(go => setTimeout(go, 5));
async function look() {
  await settle();
  const now = due; due = []; now.forEach(f => f());
  await settle();
  const done = all.done, all_open = all['all-open'], rest = byId('rest');
  looks.push({done: done.hidden || !done.kids.length ? null : done.textContent, counts: all.counts.textContent, feed: all.feed.textContent, rest: rest && rest.textContent,
    cards: cards().map(c => c.dataset.id), seen: sent.filter(s => s[1] === 'seen').map(s => s[0]), all_open: all_open.hidden ? null : all_open.textContent,
    buttons: Object.fromEntries(cards().map(c => [c.dataset.id, c.find(e => e.className === 'actions').flatMap(a => a.children.map(b => b.textContent + (b.at.disabled === undefined ? '' : ' (greyed)')))]))});
}
(async () => {
  await look();
  for (const step of given.steps) {
    const target = step === 'rest' ? byId('rest') : cards().flatMap(c => c.find(e => e.dataset.act === 'tick' && step === 'tick'))[0];
    if (step === 'tick') target.checked = !target.checked;
    if (!target) throw new Error('no such step: ' + step);
    heard.click.forEach(f => f({target}));
    await look();
  }
  all.done.find(e => e.dataset.act === 'copy-next').forEach(target => heard.click.forEach(f => f({target})));
  process.stdout.write(JSON.stringify({looks, copied, sent}), () => process.exit(0));
})().catch(e => { console.error(e); process.exit(1); });
