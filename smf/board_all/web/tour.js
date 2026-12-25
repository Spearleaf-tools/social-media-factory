/* The guided tour: it goes from screen to screen on the person's own work, lights one real part at a time and says what it is
   for in a bubble beside it. The words, and which part each stop points at, are in smf/board_all/tour_stops.json.
   While TOUR is set, api() refuses every change, load() leaves the page alone, and the page behind cannot be pressed. */
const tourSeen = () => { try { return !!localStorage.getItem('mc-tour'); } catch (_) { return true; } };       // a browser that remembers nothing is not asked every time
const tourDone = () => { try { localStorage.setItem('mc-tour', 'done'); } catch (_) {} };

async function startTour() {
  if (TOUR || startTour.busy) return;
  if (typing()) { toast('Save your edits first, then take the tour.'); return; }
  startTour.busy = true;
  let stops;
  try { stops = (await api('api/tour')).stops; } catch (e) { toast('The tour could not start: ' + e.message); return; } finally { startTour.busy = false; }
  const box = document.createElement('dialog');
  box.id = 'tour'; box.className = 'tour'; box.setAttribute('aria-labelledby', 'tourTitle'); box.setAttribute('aria-describedby', 'tourText');
  box.innerHTML = `<div class="tour-spot" id="tourSpot"></div><div class="tour-pop" id="tourPop"><span class="tour-tip" id="tourTip"></span>
    <h2 id="tourTitle" tabindex="-1"></h2><p id="tourText"></p><div id="tourVideo"></div>
    <div class="tour-nav"><span class="note-sm" id="tourCount"></span><button class="linkbtn" type="button" id="tourSkip">Close</button><button class="btn sm" type="button" id="tourBack">Back</button><button class="btn sm ink" type="button" id="tourNext">Next</button></div></div>`;
  document.body.append(box);
  TOUR = {stops: stops.filter(s => s.early || !fresh()), n: 0, was: location.hash, day: calDay};      // before there is any work, most screens are not there to show
  if (typeof MCSettings !== 'undefined') MCSettings.readOnly(true);       // Settings asks the server itself, so it has its own switch
  toastT && clearTimeout(toastT); $('#toast').hidden = true; closeSwitch();
  box.addEventListener('cancel', e => { e.preventDefault(); endTour(); });
  box.addEventListener('click', e => ({tourSkip: endTour, tourNext: nextStop, tourBack: backStop}[e.target.id] || (() => {}))());
  box.showModal();
  TOUR.redrawn = new MutationObserver(() => showPart(tourTarget()));       // a script that arrives late moves the part
  TOUR.redrawn.observe(main, {childList: true, subtree: true});
  goStop(0);
}
async function goStop(n) {
  const s = TOUR.stops[TOUR.n = n], last = n === TOUR.stops.length - 1;
  $('#tourCount').textContent = `${n + 1} of ${TOUR.stops.length}`; $('#tourTitle').textContent = s.title; $('#tourText').textContent = s.text;
  $('#tourVideo').innerHTML = /^https:\/\//.test(s.video) ? `<a class="linkbtn" href="${esc(s.video)}" target="_blank" rel="noopener noreferrer">Watch this part (opens in a new tab)</a>` : '';
  $('#tourBack').hidden = !n; $('#tourSkip').hidden = last; $('#tourNext').textContent = last ? 'Done' : 'Next';
  if (location.hash !== '#' + s.screen) history.replaceState(null, '', '#' + s.screen);
  calDay = null; render();
  for (let i = 0; i < 100 && TOUR && TOUR.n === n; i++) {               // a screen that asks for its work draws itself a second time
    if (s.open_day && !calDay && $('.cday')) { calDay = tourDay(); render(); }
    if (tourTarget()) break;
    $('#tourSpot').style.left = '-5000px';                                 // nothing is lit until the part is there
    await new Promise(go => setTimeout(go, 50));
  }
  if (!TOUR || TOUR.n !== n) return;
  showPart(tourTarget() || main); $('#tourTitle').focus({preventScroll: true});
}
// Brings the stop's part into view and lights it. A part in the bar is at the top of the page: on a phone the bar scrolls away.
function showPart(at) {
  if (!at) return;
  const bar = $('.appbar');
  at.scrollIntoView({inline: 'end', block: 'nearest'});          // sideways too: the board is wider than a small window, and its row names cover the left
  window.scrollTo(0, bar.contains(at) ? 0 : at.getBoundingClientRect().top + scrollY - bar.offsetHeight - 40);
  placeTour();
}
// The day the calendar stop opens: today or the next one with a post, or else the last one that had any, or else today.
function tourDay() {
  const days = calData ? [...new Set(calData.posts.map(p => p.day))].sort() : [];
  return days.find(d => d >= calData.today) || days[days.length - 1] || (calData && calData.today);
}
// The first thing on the stop's list that is on the screen.
const tourTarget = () => TOUR.stops[TOUR.n].at.flatMap(sel => [...document.querySelectorAll(sel)]).find(e => e.getBoundingClientRect().height) || null;
function placeTour() {                                    // the bubble goes beside the lit part, or under it, or over it, with its tip on it
  if (!TOUR || !$('#tourPop')) return;
  const at = tourTarget() || main, r = at.getBoundingClientRect(), pop = $('#tourPop'), W = document.documentElement.clientWidth, H = innerHeight, gap = 18, m = 12;
  const top = Math.max(4, r.top - 6), left = Math.max(4, r.left - 6), right = Math.min(W - 4, r.right + 6);
  const pw = pop.offsetWidth, ph = pop.offsetHeight, bottom = Math.min(r.bottom + 6, H - 4);
  const side = right + gap + pw + m <= W ? 'right' : left - gap - pw >= m ? 'left' : top - gap - ph >= m && H - bottom < ph + gap + m ? 'above' : 'below';
  const end = side === 'below' ? Math.max(top + 40, Math.min(bottom, H - m - ph - gap)) : bottom;          // a part taller than the screen is lit as far as the bubble
  const across = side === 'right' || side === 'left', mid = across ? Math.min((top + end) / 2, top + 60) : Math.min((left + right) / 2, left + 180);
  const x = Math.max(m, Math.min(side === 'right' ? right + gap : side === 'left' ? left - gap - pw : mid - pw / 2, W - pw - m));      // its buttons are always in reach
  const y = across ? Math.max(m, Math.min(mid - 40, H - ph - m)) : side === 'above' ? top - gap - ph : end + gap;
  Object.assign($('#tourSpot').style, {left: left + 'px', top: top + 'px', width: right - left + 'px', height: Math.max(30, end - top) + 'px'});
  Object.assign(pop.style, {left: x + 'px', top: y + 'px'});
  const along = across ? mid - y : mid - x;
  pop.className = 'tour-pop ' + side;
  Object.assign($('#tourTip').style, {left: across ? '' : Math.max(18, Math.min(along, pw - 18)) + 'px', top: across ? Math.max(18, Math.min(along, ph - 18)) + 'px' : ''});
}
const nextStop = () => TOUR.n === TOUR.stops.length - 1 ? endTour() : goStop(TOUR.n + 1), backStop = () => { if (TOUR.n) goStop(TOUR.n - 1); };
function endTour() {                                      // back to the screen it was started from
  if (!TOUR) return;
  if (typeof MCSettings !== 'undefined') MCSettings.readOnly(false);
  tourDone(); TOUR.redrawn.disconnect();
  history.replaceState(null, '', TOUR.was || '#home'); calDay = TOUR.day;
  TOUR = null; $('#tour').remove();
  render(); window.scrollTo(0, 0);
}

// On window, so it comes before every other shortcut on the page: none of them may act during the tour.
window.addEventListener('keydown', e => {
  if (!TOUR) return;
  e.stopImmediatePropagation();
  if (e.key === 'Escape') { e.preventDefault(); endTour(); }
  else if (e.key === 'ArrowRight' || (e.key === 'Enter' && !e.target.closest('button,a'))) { e.preventDefault(); nextStop(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); backStop(); }
}, true);
document.addEventListener('click', e => {
  if (e.target.closest('[data-tour]')) startTour();
  if (e.target.closest('[data-tour-no]')) { tourDone(); render(); }
});
window.addEventListener('hashchange', () => { if (TOUR) goStop(TOUR.n); });     // the browser's own Back button
window.addEventListener('resize', placeTour);
window.addEventListener('scroll', placeTour, {passive: true});
