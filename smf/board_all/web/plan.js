/* Plan: the topics planning has saved, week by week (smf/board_all/plan_view.py). It only shows them: topics are chosen
   and changed in the chat with the AI. */
let planData = null, planFor = null, planScope = null;
const folds = new Set();                                    // the fold-outs a person opened stay open when the page is drawn again
const fold = (id, title, body) => `<details class="box fold" data-fold="${esc(id)}" ${folds.has(id) ? 'open' : ''}><summary>${title}</summary>${body}</details>`;
document.addEventListener('toggle', e => { const id = e.target.dataset && e.target.dataset.fold; if (id) e.target.open ? folds.add(id) : folds.delete(id); }, true);
const WRITE_SAY = "Write this week's content from the plan.", CHOOSE_SAY = 'Show me the topics that need my yes.';
const nTopics = n => `${fmt(n)} topic${n === 1 ? '' : 's'}`;

function topicRow(client, t) {
  const [words, look] = t.status === 'proposed' ? ['Choose in the chat', 'bare'] : t.status === 'revise' ? ['You asked for a change', ''] : [t.stand ? t.stand.words : 'Chosen', 'line'];
  const go = t.stand && t.stand.go;
  const where = t.where.map(w => `${w.who ? esc(w.who) + ', ' : ''}${esc(NET[w.platform] || w.platform)}${w.as ? ` <small>as ${esc(w.as)}</small>` : ''}`).join('<br>');
  const rows = [['For', esc(t.for.join(', '))], ['Looks like', esc(t.looks.join(', '))], ['Where', where], ['Your note', esc(t.note)]].filter(([, v]) => v);
  return `<div class="topic"><div><b>${esc(t.title)}</b>${t.from ? `<small>From: ${esc(t.from)}</small>` : ''}</div>
    ${rows.length ? `<dl class="dl">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>` : `<p class="note-sm">${t.status === 'proposed' ? 'Say yes to it in the chat, and your AI plans the picture and the networks.' : ''}</p>`}
    <div class="stand">${go === 'review' ? `<a class="btn sm" href="${esc(brandPage(client, ''))}">${esc(words)}</a>` : go ? `<a class="btn sm" href="#${esc(go)}" data-scope-go="${esc(client)}">${esc(words)}</a>` : `<span class="chip ${look}">${esc(words)}</span>`}</div></div>`;
}
function runHTML(client, r) {
  const n = s => r.topics.filter(t => t.status === s).length;
  const said = [[n('approved'), 'chosen'], [n('proposed'), 'to choose in the chat'], [n('revise'), 'to be changed']].filter(([k]) => k).map(([k, w]) => `${k} ${w}`).join(' · ');
  return `<section class="sec"><div class="sec-h"><h2>${esc(r.week ? r.week.title : r.run)}</h2><span class="note-sm">${said}</span></div><div class="box snug">${r.topics.map(t => topicRow(client, t)).join('') || '<p class="lead" style="padding:12px 0">No topics are left in this one.</p>'}</div></section>`;
}
function noPlan() {
  return hero('Plan', 'What are you making in <em>the next 30 days?</em>', 'Nothing is planned yet. One sentence gets you started.') + `<div class="wrap narrow">${sayBox(PLAN_SAY)}
    ${noBrandYet() ? '<p class="note-box2">No brand is set up yet, so your AI will do that with you first. <a href="#home">See how that goes</a></p>' : ''}
    <section class="sec"><span class="label">What happens then</span><div class="box snug">${[
      ['1. It looks for topics in your own material', 'Your subjects, what you sell, and the questions customers ask you.'],
      ['2. It suggests them, and says where each one came from', 'You say yes, no, or "change this". Nothing is written before that.'],
      ['3. It plans the ones you chose, week by week', 'What each one is for, what kind of picture it needs, and a different angle for each network.']]
      .map(([b, s]) => `<div class="planrow"><div><b>${b}</b><small>${s}</small></div></div>`).join('')}</div>
      <p class="lead">Not sure you have enough to say? Three good topics is a full week for one person.</p>
      ${inApp ? '<button class="btn" type="button" data-tour="plan" style="align-self:flex-start">See an example plan</button>' : ''}</section></div>`;
}
SCREENS.plan = () => {
  const c = current(); if (c && !c.connected) return notConnected(c);
  const asked = scope, key = scope + '|' + SNAP.generated;
  if (planFor !== key) { planFor = key; api('api/plan?client=' + encodeURIComponent(scope)).then(d => { planData = d; planScope = asked; if (location.hash === '#plan') render(); }).catch(e => toast(e.message)); }
  if (!planData || planScope !== scope) return hero('Plan', 'What you are making', '') + '<div class="wrap"><p class="lead">Loading…</p></div>';
  const cs = planData.clients, runs = cs.flatMap(x => x.runs), bad = cs.flatMap(x => x.could_not_read.map(w => cs.length > 1 ? `${x.name}: ${w}` : w));
  const warn = bad.length ? `<div class="box"><b>Not the whole picture.</b> ${esc(bad.join(' '))}</div>` : '';
  if (!runs.length && !bad.length && !cs.some(x => x.later.length)) return noPlan();
  const soon = runs.filter(r => r.week && r.week.soon).flatMap(r => r.topics), yes = soon.filter(t => t.status === 'approved'), wait = soon.filter(t => t.status === 'proposed').length;
  const write = yes.some(t => !t.stand || t.stand.words === 'Ready to write');      // a chosen topic nothing is made from yet: that comes next
  const choose = runs.some(r => r.topics.some(t => t.status === 'proposed')), says = [write && WRITE_SAY, choose && CHOOSE_SAY].filter(Boolean);
  const mix = ['New people', 'Enquiries', 'Trust'].map(l => [l, yes.filter(t => t.for.includes(l)).length]).filter(([, n]) => n);
  return hero(`${esc(scopeName())} · what you're making`, `The next 30 days: <em>${soon.length ? nTopics(soon.length) : 'nothing planned yet'}</em>`,
      soon.length ? `You have chosen ${yes.length}.${wait ? ` ${wait} more ${wait === 1 ? 'is' : 'are'} yours to choose, in the chat.` : ''}` : 'What was planned before, and plans with no week in their name, are below.',
      mix.length ? `<div class="timebox"><span class="label">What the chosen topics are for</span><div class="mix">${mix.map(([l, n]) => `<span><b class="num">${n}</b> ${l}</span>`).join('')}</div></div>` : '') +
    `<div class="wrap">${warn}<div class="${says.length > 1 ? 'split even' : ''}" id="planSay">${(says.length ? says : [PLAN_SAY]).map((s, i) => sayBox(s, i)).join('')}</div>
    <div class="stack" id="plan">${cs.map(x => {
      const list = keep => x.runs.filter(keep).map(r => runHTML(x.client, r)).join(''), over = r => r.week && r.week.over;
      const other = list(r => !r.week), past = x.runs.filter(over).length;
      return `${cs.length > 1 && (x.runs.length || x.later.length) ? `<h2>${esc(clientOf(x.client).name)}</h2>` : ''}${list(r => r.week && !r.week.over)}
        ${other ? `<span class="label">Other plans, by their own names</span>${other}` : ''}
        ${past ? fold(x.client + '|past', `Earlier weeks (${past})`, `<div class="stack">${list(over)}</div>`) : ''}
        ${x.later.length ? fold(x.client + '|later', `Ideas kept for later (${x.later.length})`, `<ul>${x.later.map(t => `<li>${esc(t)}</li>`).join('')}</ul>`) : ''}
        ${x.turned_down.length ? fold(x.client + '|down', `Turned down (${x.turned_down.length})`, `<ul>${x.turned_down.map(t => `<li>${esc(t)}</li>`).join('')}</ul>`) : ''}`;
    }).join('')}</div>
    ${says.length ? `<section class="sec"><span class="label">When you want more</span>${sayBox(PLAN_SAY, true)}</section>` : ''}
    <p class="foot">This page shows the plan. You choose topics and change them in the chat with your AI. Once something is made from a topic it moves through the <a href="#pipeline">pipeline</a>, and once it is booked its day shows on the <a href="#calendar">calendar</a>.</p></div>`;
};
