/* A stand-in browser: reads the real index.html (or the page given as `page`) into a small tree, runs every script it names or
   holds, in order, and says what is on the page after each step. It lays nothing out: what a screen looks like needs a real
   browser. `run` is a piece of page code whose answer is given back; in it, showing(element) is that part as it stands, without
   what is hidden. */
const fs = require('fs'), vm = require('vm');
const given = JSON.parse(fs.readFileSync(0, 'utf8'));
const VOID = ['meta', 'link', 'br', 'img', 'input', 'hr'];
const unesc = s => s.replace(/&(amp|lt|gt|quot|#39);/g, (_, k) => ({amp: '&', lt: '<', gt: '>', quot: '"', '#39': "'"}[k]));
const camel = s => s.replace(/-(\w)/g, (_, c) => c.toUpperCase());
const watched = [];

class El {
  constructor(tag) { this.tag = tag; this.at = {}; this.kids = []; this.parentNode = null; this.style = {setProperty() {}}; this.heard = {}; }
  getAttribute(k) { return k in this.at ? this.at[k] : null; }
  setAttribute(k, v) { this.at[k] = String(v); }
  hasAttribute(k) { return k in this.at; }
  get nodeType() { return 1; } get tagName() { return this.tag.toUpperCase(); } get children() { return this.kids.filter(k => k instanceof El); } get childNodes() { return this.kids; }
  get value() { return this.typed ?? this.at.value ?? ''; } set value(v) { this.typed = String(v); }
  get id() { return this.at.id || ''; } set id(v) { this.at.id = v; }
  get className() { return this.at.class || ''; } set className(v) { this.at.class = v; }
  get hidden() { return 'hidden' in this.at; } set hidden(v) { if (v) this.at.hidden = ''; else delete this.at.hidden; }
  get classList() { const all = () => this.className.split(/\s+/).filter(Boolean); return {contains: c => all().includes(c),
    add: c => { this.className = [...new Set([...all(), c])].join(' '); }, remove: c => { this.className = all().filter(x => x !== c).join(' '); },
    toggle: (c, on) => { this.className = [...all().filter(x => x !== c), ...(on ? [c] : [])].join(' '); }}; }
  get dataset() { return new Proxy({}, {get: (_, k) => Object.entries(this.at).filter(([n]) => n.startsWith('data-')).map(([n, v]) => [camel(n.slice(5)), v]).find(([n]) => n === k)?.[1],
    has: (_, k) => Object.keys(this.at).some(n => n.startsWith('data-') && camel(n.slice(5)) === k),
    set: (_, k, v) => { this.at['data-' + k.replace(/[A-Z]/g, c => '-' + c.toLowerCase())] = String(v); return true; }}); }
  get textContent() { return this.kids.map(k => typeof k === 'string' ? k : k.textContent).join(''); }
  set textContent(v) { this.kids = [String(v)]; this.changed(); }
  get innerHTML() { return this.raw || ''; }
  set innerHTML(v) { this.raw = String(v); this.kids = []; parse(this.raw, this); this.changed(); }
  changed() { watched.filter(w => w.on === this).forEach(w => { if (!w.due) { w.due = true; queueMicrotask(() => { w.due = false; w.tell(); }); } }); }
  append(...els) { els.forEach(e => { if (e instanceof El) e.parentNode = this; this.kids.push(e); }); this.changed(); }
  replaceChildren(...els) { this.kids = []; this.append(...els); }
  appendChild(e) { this.append(e); return e; }
  insertAdjacentHTML(where, html) {
    if (where === 'beforeend') return parse(html, this);
    if (where !== 'afterend') throw new Error('mini_page.js cannot insert ' + where);
    const box = new El('div'), at = this.parentNode; parse(html, box); box.kids.forEach(k => { if (k instanceof El) k.parentNode = at; });
    at.kids.splice(at.kids.indexOf(this) + 1, 0, ...box.kids);
  }
  removeAttribute(k) { delete this.at[k]; }
  removeChild(e) { e.remove(); }
  remove() { if (this.parentNode) this.parentNode.kids = this.parentNode.kids.filter(k => k !== this); }
  getBoundingClientRect() { return {top: 0, bottom: 0, left: 0, right: 0, width: 0, height: 0}; }
  showModal() { this.at.open = ''; } close() { delete this.at.open; } scrollIntoView() {} scrollBy() {}
  addEventListener(k, f) { (this.heard[k] = this.heard[k] || []).push(f); }
  all() { return this.kids.filter(k => k instanceof El).flatMap(k => [k, ...k.all()]); }
  one(simple) {
    const parts = simple.match(/^[\w-]+|#[\w-]+|\.[\w-]+|\[[^\]]+\]/g);
    if (!parts || parts.join('') !== simple) throw new Error('mini_page.js cannot read the selector ' + simple);
    return parts.every(p => p[0] === '#' ? this.id === p.slice(1) : p[0] === '.' ? this.classList.contains(p.slice(1))
      : p[0] === '[' ? (([, k, how, v]) => v === undefined ? k in this.at : how === '^' ? (this.at[k] || '').startsWith(v) : how === '$' ? (this.at[k] || '').endsWith(v) : this.at[k] === v)(/^\[([\w-]+)(?:([\^$]?)=["']?([^"']*)["']?)?\]$/.exec(p)) : this.tag === p);
  }
  matches(sel) {
    return sel.split(',').some(s => { const chain = s.trim().split(/\s+/); if (!this.one(chain.pop())) return false;
      let up = this.parentNode; while (chain.length) { while (up && !up.one(chain[chain.length - 1])) up = up.parentNode; if (!up) return false; chain.pop(); up = up.parentNode; } return true; });
  }
  querySelectorAll(sel) { return this.all().filter(e => e.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  closest(sel) { let e = this; while (e && !e.matches(sel)) e = e.parentNode; return e; }
  contains(e) { return e === this || this.all().includes(e); }
  focus() {}
}
const safe = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
function showing(e) {                       // what a person could get to: nothing hidden, no code, and a dialog only while it is open
  if (typeof e === 'string') return safe(e);
  if (e.hidden || ['script', 'style', 'head'].includes(e.tag) || (e.tag === 'dialog' && !e.hasAttribute('open'))) return '';
  return `<${e.tag}${Object.entries(e.at).map(([k, v]) => v === '' ? ' ' + k : ` ${k}="${safe(v).replace(/"/g, '&quot;')}"`).join('')}>${e.kids.map(showing).join('')}</${e.tag}>`;
}
function parse(html, root) {
  let at = root;
  const token = /<!--[\s\S]*?-->|<!doctype[^>]*>|<(script|style)\b([^>]*)>([\s\S]*?)<\/\1>|<\/([\w-]+)>|<([\w-]+)((?:\s+[\w:-]+(?:=(?:"[^"]*"|'[^']*'))?)*)\s*(\/?)>|([^<]+)/gi;
  const make = (tag, attrs) => { const e = new El(tag.toLowerCase()); for (const [, k, a, b] of attrs.matchAll(/([\w:-]+)(?:=(?:"([^"]*)"|'([^']*)'))?/g)) e.at[k] = unesc(a ?? b ?? ''); e.parentNode = at; at.kids.push(e); return e; };
  for (const m of html.matchAll(token)) {
    if (m[1]) make(m[1], m[2]).code = m[3];
    else if (m[4]) { let up = at; while (up !== root && up.tag !== m[4].toLowerCase()) up = up.parentNode; if (up !== root) at = up.parentNode; }
    else if (m[5]) { const e = make(m[5], m[6]); if (!m[7] && !VOID.includes(e.tag)) at = e; }
    else if (m[8]) at.kids.push(unesc(m[8]));
  }
}

const doc = new El('#document');
parse(fs.readFileSync(given.page || given.web + '/index.html', 'utf8'), doc);
doc.documentElement = doc.querySelector('html'); doc.body = doc.querySelector('body');
doc.createElement = tag => new El(tag); doc.createTextNode = words => String(words); doc.getElementById = id => doc.all().find(e => e.id === id) || null;
const asked = [], copied = [], onWindow = {}, every = [];
const location = {pathname: '/', search: '', hash: given.hash};
class IntersectionObserver {                // every card is in full view, so each is looked at
  constructor(f) { this.f = f; }
  observe(target) { const r = {height: 100}; this.f([{target, isIntersecting: true, boundingClientRect: r, rootBounds: {height: 900}, intersectionRect: r}]); }
  disconnect() {}
}
const page = {console, URLSearchParams, showing, IntersectionObserver, CSS: {escape: s => s}, document: doc, location, setTimeout, clearTimeout, setInterval: f => every.push(f), clearInterval: n => { if (n) every[n - 1] = () => {}; },
  localStorage: {getItem: k => k === 'mc-tour' ? 'done' : null, setItem() {}}, sessionStorage: {getItem: () => null, setItem() {}, removeItem() {}},
  history: {replaceState() {}}, navigator: {clipboard: {writeText: async t => { copied.push(t); }}}, scrollTo() {}, innerHeight: 800, innerWidth: 1200, scrollY: 0, getComputedStyle: () => ({}),
  matchMedia: () => ({matches: false, addEventListener() {}}), addEventListener: (k, f) => (onWindow[k] = onWindow[k] || []).push(f), DOMParser: class { parseFromString() { return {}; } },
  MutationObserver: class { constructor(f) { this.f = f; } observe(on) { if (!on) throw new Error('nothing to watch'); watched.push({on, tell: this.f}); } },
  fetch: async url => { asked.push(url); const got = given.answers[url]; return {ok: !!got, status: got ? 200 : 404, json: async () => got || {error: 'not here'}, text: async () => ''}; }};
page.window = page;
vm.createContext(page);
const settle = () => new Promise(go => setTimeout(go, 5));
page.go = async hash => { location.hash = hash; (onWindow.hashchange || []).forEach(f => f()); await settle(); await settle(); };        // an address, opened and drawn
const box = doc.querySelector('#view-help');
function look() {
  const open = box.querySelectorAll('[data-help-view]').filter(v => !v.hidden).map(v => v.dataset.helpView);
  const current = (box.querySelector('[data-help-tab][aria-current="page"]') || {at: {}}).at.href;
  return {html: box.innerHTML, open: box.hidden ? null : open, current: box.hidden ? null : current, help_hidden: box.hidden,
    main_hidden: doc.querySelector('#main').hidden, bar: (doc.querySelector('#appnav a[aria-current="page"]') || {at: {}}).at.href,
    asked: asked.filter(a => a.startsWith('api/')), copied: [...copied], toast: doc.querySelector('#toast').textContent};
}
(async () => {
  for (const s of doc.querySelectorAll('script')) vm.runInContext(s.at.src ? fs.readFileSync(given.web + '/' + s.at.src.replace('mc/', ''), 'utf8') : s.code, page, {filename: s.at.src || 'the page'});
  (doc.heard.DOMContentLoaded || []).forEach(f => f());
  await settle();
  const seen = given.run ? [await vm.runInContext(given.run, page)] : [look()];       // `run`: what one piece of the page's own code gives back
  for (const step of given.steps) {
    const was = box.kids[0];
    if (step[0] === '#') { location.hash = step; onWindow.hashchange.forEach(f => f()); }
    else if (step === 'refresh') every.forEach(f => f());
    else if (step === 'copy') { const target = box.querySelectorAll('[data-help-view]').find(v => !v.hidden).querySelector('[data-say]'); doc.heard.click.forEach(f => f({target, preventDefault() {}})); }
    else throw new Error('no such step: ' + step);
    await settle();
    seen.push({...look(), same_box: box.kids[0] === was});
  }
  process.stdout.write(JSON.stringify(seen), () => process.exit(0));
})().catch(e => { console.error(e); process.exit(1); });
