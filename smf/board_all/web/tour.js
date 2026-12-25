/* The guided tour. The words are in smf/board_all/tour_stops.json and the example work is made by smf/board_all/tour.py;
   this file only shows them. While TOUR is set, api() answers from the example and refuses every change, load() leaves
   the page alone, and everything behind the popup is out of reach. The page is loaded afresh at the end, so no example work
   is ever left on screen. data-tour="short" starts the three stops a first visit gets; any other data-tour starts all of
   them (data-tour="plan" at that stop). */
const SHORT = ['path', 'scripts', 'help'];                // where the work goes, where you say yes, where Help is
const TOUR_AT = {home: '#path', setup: '#exSetup', plan: '#plan .sec', pipeline: '.lanes', scripts: '.rvgrid', shoot: '#main .split',
  calendar: '.tablewrap', results: '#main .grid4', history: '#histRows', help: '#appnav a[href="#help"]'};
// What a lit button would do with real work. The first line that fits is used.
const TOUR_WOULD = [['#rvApprove', 'say yes to this script'], ['#rvAll', 'list every waiting script by its title, and approve them once you confirm'],
  ['[data-rvreason]', 'send this script back to your AI with that reason'], ['[data-made-switch]', 'change how this video gets made'],
  ['[data-plan-add]', 'put this script on the shoot'], ['[data-hundo]', 'put it back the way it was'], ['tr[data-day]', 'show the posts of that day'],
  ['a', 'open that page'], ['*', 'do what it says']];

async function tourAnswer(path, body) {
  const [what, asked] = path.split('?'), x = TOUR.example;
  if (body) throw new Error('this is the example, so nothing is changed');
  if (what === 'api/item') return x.items[new URLSearchParams(asked).get('id')];
  const got = {'api/history': x.history, 'api/calendar': x.calendar, 'api/plan': x.plan}[what];
  if (!got) throw new Error('the example has nothing at that address');
  return got;
}
function tourSay(m) { $('#tourSaid').textContent = m; placeTour(); }

SCREENS.setup = () => hero('Set up your brand', 'What we found', 'We drafted some of your answers from what you shared. Please check them as you go.') + `<div class="wrap narrow">
  <section class="sec" id="exSetup"><span class="label">What your AI read</span><div class="box snug">
    <div class="planrow"><div><b>mapleandmain.example</b><small>Read: the home page, About, Bread and buns, Saturday class</small></div><span class="chip">Read</span></div>
    <div class="planrow"><div><b>Bread class handout</b><small>Partly read: the words, not the photos</small></div><span class="chip line">Partly read</span></div></div>
    <span class="label">Your steps</span><div class="box snug">${['Your business', 'Your ideal customer', 'What you sell', 'What you want to make', 'How you sound'].map((s, i) => `<div class="planrow"><b>${i + 1}. ${s}</b><span class="chip line">${i ? 'Not yet' : 'Done'}</span></div>`).join('')}</div></section></div>`;

async function startTour(at) {
  if (TOUR || startTour.busy) return;
  if (typing()) { toast('Save your edits first, then take the tour.'); return; }
  startTour.busy = true;
  let got;
  try { got = await api('api/tour'); } catch (e) { toast('The tour could not start: ' + e.message); return; } finally { startTour.busy = false; }
  const box = document.createElement('dialog');
  box.id = 'tour'; box.className = 'tour'; box.setAttribute('aria-labelledby', 'tourTitle'); box.setAttribute('aria-describedby', 'tourText');
  box.innerHTML = `<div class="tour-spot" id="tourSpot"></div><div class="tour-pop" id="tourPop">
    <div class="tour-top"><span class="note-sm"><span class="pill inline">Example</span> <span id="tourCount"></span></span><button class="linkbtn" type="button" id="tourSkip">Skip the tour</button></div>
    <h2 id="tourTitle" tabindex="-1"></h2><p id="tourText"></p><div id="tourWords"></div>
    <p class="note-sm" id="tourSaid" role="status"></p>
    <div class="tour-nav"><button class="btn" type="button" id="tourBack">Back</button><button class="btn ink" type="button" id="tourNext">Next</button></div></div>`;
  document.body.append(box);
  TOUR = {...got, stops: at === 'short' ? got.stops.filter(s => SHORT.includes(s.id)) : got.stops, n: 0, was: location.hash};
  if (typeof MCSettings !== 'undefined') MCSettings.readOnly(true);       // Settings asks the server itself, so it has its own switch
  SNAP = got.example.snapshot; scope = SNAP.clients[0].key;
  // Whatever was being looked at is put aside; the page is loaded afresh when the tour ends.
  srBatch = rvSel = rvKey = histData = histFor = calData = calFor = calDay = planData = planFor = null;
  madeFilter = histWho = 'all'; mineOnly = false; shootMode = 'plan'; openCards.clear(); folds.clear();
  Object.keys(itemCache).forEach(k => delete itemCache[k]);
  ['#approvebar', '#movebar', '#toast'].forEach(s => { if ($(s)) $(s).hidden = true; });
  $('#exbar').hidden = false;
  main.style.paddingBottom = '60vh';                      // so a short screen can be scrolled until its lit part has the popup under it
  paintSwitch(); closeSwitch();
  box.addEventListener('cancel', e => { e.preventDefault(); endTour(false); });
  box.addEventListener('click', tourClick);
  box.showModal();
  goStop(Math.max(0, TOUR.stops.findIndex(s => s.screen === at)));
}
async function goStop(n) {
  const s = TOUR.stops[TOUR.n = n], video = /^https:\/\//.test(s.video) ? `<a class="linkbtn" href="${esc(s.video)}" target="_blank" rel="noopener noreferrer">Watch this part (opens in a new tab)</a>` : '';
  $('#tourCount').textContent = `Stop ${n + 1} of ${TOUR.stops.length}`; $('#tourTitle').textContent = s.title; $('#tourText').textContent = s.text;
  $('#tourWords').innerHTML = (s.say ? sayBox(s.say, true) : '') + video; $('#tourSaid').textContent = '';
  $('#tourBack').hidden = !n; $('#tourNext').textContent = n === TOUR.stops.length - 1 ? 'Finish' : 'Next';
  history.replaceState(null, '', '#' + s.screen);
  render();
  await new Promise(go => setTimeout(go));              // a screen that asks for its example draws itself a second time
  if (!TOUR || TOUR.n !== n) return;
  const at = tourTarget(), bar = $('.appbar');
  window.scrollTo(0, bar.contains(at) ? 0 : at.getBoundingClientRect().top + scrollY - (getComputedStyle(bar).position === 'sticky' ? bar.offsetHeight : 0) - 22);
  placeTour(); $('#tourTitle').focus({preventScroll: true});
}
// On a narrow screen the answer buttons sit under the whole script, so that stop lights the buttons.
const tourTarget = () => { const at = TOUR.stops[TOUR.n].screen; return $(at === 'scripts' && innerWidth <= 1100 ? '.rvgrid > :last-child' : TOUR_AT[at]) || main; };
// How far down the light can go: the last line above `most` that cuts through no title, button or card.
const PIECES = 'h2,h3,b,p,small,button,a,dt,dd,.k,.c,.o,.d,.n,.label,.chip,.card2,.stage,.planrow,.topic,.hrow,tr';
function wholeTo(pieces, most) {
  const ends = pieces.map(r => r.bottom).filter(b => b <= most && !pieces.some(r => r.top < b - 1 && r.bottom > b + 1));
  return ends.length ? Math.max(...ends) : most;
}
function placeTour() {                                    // the popup goes beside the lit part, or low and wide under it
  if (!TOUR || !$('#tourPop')) return;
  const at = tourTarget(), r = at.getBoundingClientRect(), pop = $('#tourPop'), W = document.documentElement.clientWidth, H = innerHeight, gap = 16, m = 12;
  const floor = $('.appbar').contains(at) ? 6 : Math.max(6, $('.appbar').getBoundingClientRect().bottom + 6);
  pop.classList.remove('low');
  const top = Math.max(floor, r.top - 8), left = Math.max(6, r.left - 8), right = Math.min(W - 6, r.right + 8), beside = pop.offsetWidth + gap + m;
  const onRight = W > 700 && right + beside <= W, onLeft = W > 700 && !onRight && left >= beside;
  pop.classList.toggle('low', W > 700 && !onRight && !onLeft);
  const pw = pop.offsetWidth, ph = pop.offsetHeight, most = onRight || onLeft ? H - 6 : H - m - ph - gap;
  const pieces = () => [...at.querySelectorAll(PIECES)].map(e => e.getBoundingClientRect()).filter(p => p.height && p.bottom > top);
  const bottom = r.bottom + 8 <= most ? r.bottom + 8 : wholeTo(pieces(), most);
  const x = onRight ? right + gap : onLeft ? left - gap - pw : W > 700 ? Math.min(left, W - pw - m) : (W - pw) / 2;
  let y = onRight || onLeft ? top : bottom + gap;
  y = Math.max(m, Math.min(y, H - ph - m));
  Object.assign($('#tourSpot').style, {left: left + 'px', top: top + 'px', width: right - left + 'px', height: Math.max(40, bottom - top) + 'px'});
  Object.assign(pop.style, {left: x + 'px', top: y + 'px'});
}
function tourClick(e) {
  if (e.target.id === 'tourSkip') return endTour(false);
  if (e.target.id === 'tourNext') return nextStop();
  if (e.target.id === 'tourBack') return backStop();
  if (e.target.closest('#tourPop')) return;
  const inside = el => { const r = el.getBoundingClientRect(); return e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom; };
  if (!inside($('#tourSpot'))) return;                    // the page behind cannot be pressed, so look up what was meant
  const el = [...tourTarget().querySelectorAll('button,a,tr[data-day]')].filter(inside).pop();
  if (el) tourSay(`With your own work, this would ${TOUR_WOULD.find(([s]) => el.matches(s))[1]}. Nothing changes in the tour.`);
}
const nextStop = () => TOUR.n === TOUR.stops.length - 1 ? endTour(true) : goStop(TOUR.n + 1), backStop = () => { if (TOUR.n) goStop(TOUR.n - 1); };
function endTour(finished) {
  if (!TOUR) return;
  if (typeof MCSettings !== 'undefined') MCSettings.readOnly(false);
  try {
    localStorage.setItem('mc-tour', 'done');
    sessionStorage.setItem('mc-tour-said', finished ? "That's the tour." : 'Skipped.');
  } catch (_) {}
  history.replaceState(null, '', finished ? '#home' : TOUR.was || '#home');      // done: Home has the next thing to do. Skipped: back where they were
  location.reload();
}
function afterFirstLoad() {                               // called by load() once, when the first picture is on screen
  let seen = 'done', said = null;                         // a browser that remembers nothing would start the tour every time
  try { seen = localStorage.getItem('mc-tour'); said = sessionStorage.getItem('mc-tour-said'); sessionStorage.removeItem('mc-tour-said'); } catch (_) {}
  if (said) toast(`${said} The full tour is in Help whenever you want it.`);
  if (!seen && !ownBoard && !location.search && ['', '#home'].includes(location.hash)) startTour('short');
}

// On window, so it comes before every other shortcut on the page: none of them may act during the tour.
window.addEventListener('keydown', e => {
  if (!TOUR) return;
  e.stopImmediatePropagation();
  if (e.key === 'Escape') { e.preventDefault(); endTour(false); }
  else if (e.key === 'ArrowRight' || (e.key === 'Enter' && !e.target.closest('button,a'))) { e.preventDefault(); nextStop(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); backStop(); }
}, true);
document.addEventListener('click', e => { const t = e.target.closest('[data-tour]'); if (t) startTour(t.dataset.tour); });
window.addEventListener('hashchange', () => { if (TOUR) goStop(TOUR.n); });     // the browser's own Back button
window.addEventListener('resize', placeTour);
window.addEventListener('scroll', placeTour, {passive: true});
