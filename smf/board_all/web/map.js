/* The Map: everything one brand has posted or booked, as a sky you can turn. Reads api/map (smf/board_all/map_view.py) and
   writes nothing: posts are sorted in the chat. It draws itself inside #view-map; it is the Topics tab of Explore, and
   explore.js says when to show it, when to close it, and fetches the 3D library. Everything is let go when they leave. */
const MCMap = (() => {
  const box = () => document.getElementById('view-map');
  // Every colour has three: the light on a night sky, the ink on a white page, and the ink for words on that page, which must be darker to read.
  const HUES = [['#5BB8F0', '#1E8FDB', '#1769A6'], ['#F8C04A', '#E79A00', '#8F5E00'], ['#4FD1B0', '#0FA383', '#0B7560'], ['#A78BFA', '#7C4DFF', '#6238D6'], ['#F2A0BC', '#E8488A', '#B52763'],
    ['#F58B5B', '#F0641E', '#B0430C'], ['#9BD65B', '#5FAE1E', '#417A12'], ['#6F8CFF', '#3D5BFF', '#2F47D1'], ['#E07BE0', '#C63BC8', '#972B99'], ['#C9B88A', '#B08A2A', '#77601F']];
  const OTHER = ['#8A7F69', '#9A8B6C', '#6E6450'], LOOSE = ['#46555B', '#B5B0A4', '#6E6658'], CENTRE = ['#FFFFFF', '#1B1714'], NETWORK = ['#DDE6EA', '#57524A'];
  const NONE = '-';                                         // the pieces nobody has sorted yet
  const inHue = (e, c) => { e.classList.add('cm-hue'); ['--night', '--day', '--word'].forEach((k, i) => e.style.setProperty(k, c[i])); };      // map.css picks the one for the mode the app is in
  const many = (n, w) => `${fmt(n)} ${w}${n === 1 ? '' : 's'}`;
  const day = d => new Date(d + 'T12:00:00').toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'});
  const net = n => NET[n] || n;
  let shown = null, stop = null, turn = 0;

  function close() {
    if (shown === null) return;
    turn++; shown = null;
    if (stop) stop();
    stop = null; box().replaceChildren();
  }
  async function show() {
    const c = current(), key = c ? c.key : 'all';
    if (shown === key) return;                              // app.js draws every 20 seconds: a map somebody is looking at is left alone
    close();
    shown = key;
    const me = turn, b = box();
    if (!c) { b.innerHTML = pick(); return; }
    if (!c.connected) { b.innerHTML = notConnected(c); return; }
    b.innerHTML = hero('Topics', 'Reading every post…');
    try {
      const [d] = await Promise.all([exRead('api/map?client=' + encodeURIComponent(key)), MC3D()]);
      if (me !== turn) return;
      if (d.pieces.length > d.unsorted) stop = draw(d, b); else b.innerHTML = nothing(c, d);
    } catch (e) {
      if (me === turn) b.innerHTML = `<div class="err"><h2>The Map could not be drawn</h2><p class="lead">${esc(e.message)}</p></div>`;
    }
  }
  const pick = () => hero('Whose <em>map?</em>', 'A map shows one brand at a time: everything it has posted, and what each post is about.') +
    `<div class="wrap"><div class="btnrow">${live().map(c => `<button class="btn" type="button" data-scope-go="${esc(c.key)}" href="#map">${esc(c.name)}</button>`).join('')}</div></div>`;
  const warn = d => d.could_not_read.length ? `<div class="box"><b>Not the whole picture.</b> ${esc(d.could_not_read.join(' '))}</div>` : '';
  function nothing(c, d) {
    if (!d.pieces.length) return hero('Your map starts with <em>your first post</em>', 'Everything you post or book shows up here, grouped by what it is about.') + `<div class="wrap narrow">${warn(d)}${sayBox(SNAP.asks.plan)}</div>`;
    return hero(`${many(d.pieces.length, 'piece')} <em>ready to sort</em>`, 'The same post on several networks is one piece. Your AI reads each one and files it under your pillars, and this page becomes a map of everything you have said.') +
      `<div class="wrap narrow">${warn(d)}${sayBox(SNAP.asks.map)}<p class="lead">You do this once. After that, only new posts need sorting.</p></div>`;
  }

  /* ---------- the map itself. Gives back the way to stop it. ---------- */
  function draw(D, home0) {
    const T = THREE, still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const el = (tag, cls, text) => Object.assign(document.createElement(tag), {className: cls || '', textContent: text || ''});
    home0.innerHTML = `<div class="cm"><div class="cm-stage"></div><div class="cm-labels" aria-hidden="true"></div>
      <div class="cm-fresh">${exWhen(D)}<span>${many(D.out, 'post')} ${D.out === 1 ? 'has' : 'have'} gone out${D.booked ? `, ${fmt(D.booked)} ${D.booked === 1 ? 'is' : 'are'} booked` : ''}</span></div>
      <div class="cm-legend"><span>Different pieces in each pillar <a href="#pillars">Change</a></span><ul></ul></div>
      ${D.could_not_read.length ? `<div class="cm-note"><p><b>Not the whole picture.</b> ${esc(D.could_not_read.join(' '))}</p></div>` : ''}
      <aside class="cm-panel" aria-label="What you chose" hidden><div class="cm-bar"><button type="button" class="cm-back">Back</button><button type="button" class="cm-all">Show everything</button></div><div class="cm-body" tabindex="-1"></div></aside>
      <div class="cm-tip" hidden><b></b><span></span></div></div>`;
    const at$ = s => home0.querySelector(s), root = at$('.cm'), stage = at$('.cm-stage'), panel = at$('.cm-panel'), tip = at$('.cm-tip');
    const P = D.pieces, V = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z);

    // where everything sits: the same map every time it opens
    let seed = 7;
    const rnd = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
    const gauss = () => Math.sqrt(-2 * Math.log(rnd() + 1e-9)) * Math.cos(6.2832 * rnd());
    const onSphere = (i, n) => { const y = 1 - (2 * (i + .5)) / n, r = Math.sqrt(1 - y * y), a = i * 2.39996; return V(Math.cos(a) * r, y, Math.sin(a) * r); };
    const wide = Math.max(1, D.subjects.length / 6.5), hue = {[NONE]: LOOSE}, nameOf = {[NONE]: 'Not sorted yet'}, size = new Map(), subjectAt = {}, topicAt = new Map(), netAt = {};
    const subjectOf = new Map(D.topics.map(t => [t.name, t.subject]));
    P.forEach(p => { p.s = p.s || NONE; p.k.forEach(k => size.set(k, (size.get(k) || 0) + 1)); });
    D.subjects.forEach((s, i) => {
      const a = (i / D.subjects.length) * 6.2832 + .5, mine = D.topics.filter(t => t.subject === s.id && size.has(t.name));
      hue[s.id] = s.id === 'other' ? OTHER : HUES[i % HUES.length]; nameOf[s.id] = s.name;
      subjectAt[s.id] = V(Math.cos(a) * 150 * wide, i % 2 ? 26 : -26, Math.sin(a) * 150 * wide);
      mine.forEach((t, j) => topicAt.set(t.name, onSphere(j, mine.length).multiplyScalar(34 + mine.length * 4).add(subjectAt[s.id].clone().multiplyScalar(1.12))));
    });
    D.networks.forEach((n, i) => { const a = (i / D.networks.length) * 6.2832; netAt[n] = V(Math.cos(a) * 285 * wide, Math.sin(a * 2) * 30, Math.sin(a) * 285 * wide); });
    const pos = P.map(p => {
      if (p.s === NONE) return V(gauss(), gauss() * .22, gauss()).normalize().multiplyScalar((60 + Math.sqrt(rnd()) * 200) * wide);
      const c = V();
      if (p.k.length) p.k.forEach(k => c.addScaledVector(topicAt.get(k), 1 / p.k.length)); else c.copy(subjectAt[p.s]);
      return c.add(V(gauss(), gauss(), gauss()).multiplyScalar(5 + Math.cbrt(p.k.length ? size.get(p.k[0]) : 60) * 2.3));
    });

    // the scene
    const renderer = new T.WebGLRenderer({antialias: true}), canvas = renderer.domElement;
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    renderer.setClearColor(0x000000, 0);
    stage.append(canvas);
    const scene = new T.Scene(), camera = new T.PerspectiveCamera(34, 1, 1, 6000);
    const shape = Math.max(.4, stage.clientWidth / Math.max(1, innerHeight - 70)), home = 860 * wide * Math.max(1, 1.5 / shape);
    camera.position.set(.1, .52, .85).setLength(still ? home : home * 1.6);
    const controls = new T.OrbitControls(camera, canvas);
    Object.assign(controls, {enableDamping: true, dampingFactor: .06, autoRotate: !still, autoRotateSpeed: .45, minDistance: 60, maxDistance: home * 1.7, enablePan: false});
    let fly = {to: V(), dist: home};
    controls.addEventListener('start', () => { fly = null; controls.autoRotate = false; });

    let night = document.documentElement.classList.contains('mc-dark');      // the app's own switch
    const rgb = c => new T.Color().setStyle(c[night ? 0 : 1], T.LinearSRGBColorSpace);
    const dots = P.map((p, i) => ({at: pos[i], s: p.s === NONE ? 2.2 : 2.6 + Math.min(p.r.length, 8) * .6, c: hue[p.s], beat: p.next.length ? 1 : 0, what: {piece: i}}));
    topicAt.forEach((at, k) => dots.push({at, s: 7 + Math.sqrt(size.get(k)) * .5, c: hue[subjectOf.get(k)], beat: 0, what: {topic: k}}));
    D.subjects.forEach(s => dots.push({at: subjectAt[s.id], s: 17, c: hue[s.id], beat: 0, what: {subject: s.id}}));
    D.networks.forEach(n => dots.push({at: netAt[n], s: 9, c: NETWORK, beat: 0, what: {net: n}}));
    dots.push({at: V(), s: 22, c: CENTRE, beat: 0, what: null});
    // the centre and the subjects burn brightest, then topics; a post is brighter the newer it is, and a booked one brightest
    const power = w => !w ? 1.7 : w.subject ? 1.6 : w.topic ? 1.3 : w.net ? .95 : 1;
    const days = P.map(p => Date.parse(p.r[0][2])), newest = Date.parse(D.today), oldest = Math.min(newest - 864e5, ...days);
    const shine = days.map(d => .45 + .8 * Math.pow(Math.min(1, (d - oldest) / (newest - oldest)), 2.2));

    const cloud = n => {
      const g = new T.BufferGeometry();
      for (const [name, w] of [['position', 3], ['color', 3], ['size', 1], ['beat', 1], ['on', 1]]) g.setAttribute(name, new T.Float32BufferAttribute(new Float32Array(n * w), w));
      return g;
    };
    const dotMat = new T.ShaderMaterial({
      transparent: true, depthWrite: false, depthTest: false, blending: T.AdditiveBlending,
      uniforms: {time: {value: 0}, scale: {value: 1}, away: {value: 860}, night: {value: 1}},
      vertexShader: `attribute float size, beat, on; attribute vec3 color; uniform float time, scale, away; varying vec3 c; varying float a;
        void main(){ c = color; vec4 m = modelViewMatrix * vec4(position, 1.); a = clamp(.8 + (away + m.z) / 480., .24, 1.15) * on;
        float s = size * (1. + beat * (.25 + .25 * sin(time * 2.4 + position.x * .2)));
        gl_PointSize = on < .004 ? 0. : max(2., s * 3. * scale / -m.z); gl_Position = projectionMatrix * m; }`,
      fragmentShader: `uniform float night; varying vec3 c; varying float a;
        void main(){ float r = length(gl_PointCoord - .5) * 2.; if (r > 1.) discard;
        float core = smoothstep(.36, .26, r), halo = pow(1. - r, 2.6) * .55, hot = smoothstep(.22, 0., r);
        gl_FragColor = vec4(mix(c, vec3(1.), hot * .5 * night), (core * mix(1.15 + hot * .35, .72 + hot * .9, night) + halo * 1.15) * a); }`,
    });
    const dotGeo = cloud(dots.length), set = dotGeo.attributes;
    dots.forEach((d, i) => { set.position.setXYZ(i, d.at.x, d.at.y, d.at.z); set.size.setX(i, d.s); set.beat.setX(i, d.beat); set.on.setX(i, 1); });
    const sky = new T.Points(dotGeo, dotMat);
    sky.renderOrder = 2; scene.add(sky);

    // each line knows the piece or the subject it belongs to, so it can fade with it
    const lines = (list, curve, strong) => {
      const pts = [], who = [];
      list.forEach(l => {
        const q = new T.QuadraticBezierCurve3(l.a, l.a.clone().add(l.b).multiplyScalar(.5 * curve), l.b).getPoints(curve === 1 ? 1 : 14);
        for (let i = 1; i < q.length; i++) { pts.push(q[i - 1], q[i]); who.push(l, l); }
      });
      const g = new T.BufferGeometry().setFromPoints(pts);
      g.setAttribute('color', new T.Float32BufferAttribute(new Float32Array(pts.length * 4), 4));
      scene.add(new T.LineSegments(g, new T.LineBasicMaterial({vertexColors: true, transparent: true, depthWrite: false, blending: T.AdditiveBlending})));
      return alpha => { who.forEach((l, i) => { const c = rgb(l.c).convertLinearToSRGB(); g.attributes.color.setXYZW(i, c.r, c.g, c.b, strong * (night ? 1 : 2.4) * alpha(l)); }); g.attributes.color.needsUpdate = true; };
    };
    const paintThreads = lines(P.flatMap((p, i) => p.k.length ? p.k.map(k => ({a: pos[i], b: topicAt.get(k), c: hue[subjectOf.get(k)], piece: i})) : p.s !== NONE ? [{a: pos[i], b: subjectAt[p.s], c: hue[p.s], piece: i}] : []), 1, .13);
    const paintBones = lines([...D.subjects.map(s => ({a: V(), b: subjectAt[s.id], c: hue[s.id], what: {subject: s.id}})),
      ...[...topicAt].map(([k, at]) => ({a: subjectAt[subjectOf.get(k)], b: at, c: hue[subjectOf.get(k)], what: {topic: k}}))], 1.12, .5);

    // booked posts travel to the network they are booked on
    const routes = P.flatMap((p, i) => p.next.map(n => ({piece: i, net: n, start: rnd(), path: new T.QuadraticBezierCurve3(pos[i], pos[i].clone().add(netAt[n]).multiplyScalar(.62), netAt[n])})));
    const PER = still ? 1 : 2, movers = cloud(routes.length * PER), go = movers.attributes;
    for (let i = 0; i < routes.length * PER; i++) { go.size.setX(i, 1.5); go.on.setX(i, .85); }
    const moving = new T.Points(movers, dotMat);
    moving.frustumCulled = false; moving.renderOrder = 1; scene.add(moving);

    // exposure: all the light is added up first, then turned down together, so a crowd keeps its colour and only the hottest spots lean to white.
    // On a white page the same light is printed as ink: its average colour, as strong as there is light, and deeper where it is hottest.
    const light = new T.WebGLRenderTarget(1, 1, {type: T.HalfFloatType, samples: 4}), print = new T.Scene(), flat = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const printMat = new T.ShaderMaterial({
      depthTest: false, uniforms: {light: {value: light.texture}, ground: {value: new T.Color().setStyle('#0B1013', T.LinearSRGBColorSpace)}, night: dotMat.uniforms.night},
      vertexShader: 'varying vec2 at; void main(){ at = uv; gl_Position = vec4(position.xy, 0., 1.); }',
      fragmentShader: `uniform sampler2D light; uniform vec3 ground; uniform float night; varying vec2 at;
        void main(){ vec4 sum = texture2D(light, at); vec3 c = sum.rgb; float m = night > .5 ? max(max(c.r, c.g), max(c.b, 1e-4)) : max(sum.a, 1e-4), x = m * .86;
        float shown = x < .5 ? x : .5 + .46 * (1. - exp(-(x - .5) / .5));
        if (night < .5) { gl_FragColor = vec4(mix(vec3(1.), pow(min(c / m, 1.), vec3(mix(1., 1.6, smoothstep(1.9, 6., m)))), shown), 1.); return; }
        vec3 lit = mix(c / m, vec3(1.), .62 * smoothstep(1.7, 6., m)) * shown;
        gl_FragColor = vec4(ground + lit * (1. - ground), 1.); }`,
    });
    const paper = new T.PlaneGeometry(2, 2);
    print.add(new T.Mesh(paper, printMat));

    const labels = [], label = (text, at, cls, what, colour) => {
      const e = el('div', 'cm-lb cm-is-' + cls, text);
      if (colour) inHue(e, colour);
      at$('.cm-labels').append(e);
      labels.push({e, at, cls, what, w: e.offsetWidth, h: e.offsetHeight, drop: {core: 32, subject: -26, net: 18, topic: -14}[cls], on: 1, seen: false});
    };
    label(D.name, V(), 'core', null);
    D.subjects.forEach(s => label(s.name, subjectAt[s.id], 'subject', {subject: s.id}, hue[s.id]));
    D.networks.forEach(n => label(net(n), netAt[n], 'net', {net: n}));
    topicAt.forEach((at, k) => label(k, at, 'topic', {topic: k}));

    // choosing something: a piece, a topic, a subject or a network
    const inside = (f, p, i) => !f || ('piece' in f ? f.piece === i : f.topic ? p.k.includes(f.topic) : f.subject ? p.s === f.subject : p.r.some(r => r[0] === f.net));
    let focus = null, back = null, paintLines = () => {};
    function choose(f, from) {
      focus = f; back = from || null;
      const lit = P.map((p, i) => inside(f, p, i)), topics = new Set(), subjects = new Set();
      if (f && f.subject) { subjects.add(f.subject); D.topics.forEach(t => t.subject === f.subject && topics.add(t.name)); }
      else if (f && !f.net) P.forEach((p, i) => { if (lit[i]) { subjects.add(p.s); p.k.forEach(k => { topics.add(k); subjects.add(subjectOf.get(k)); }); } });
      const nets = f && f.net ? new Set([f.net]) : f && 'piece' in f ? new Set(P[f.piece].r.map(r => r[0])) : null;
      const lights = w => !f || !w ? 1 : 'piece' in w ? (lit[w.piece] ? 1 : .07) : w.topic ? (f.net || topics.has(w.topic) ? 1 : .14) : w.subject ? (f.net || subjects.has(w.subject) ? 1 : .14) : !nets || nets.has(w.net) ? 1 : .14;
      dots.forEach((d, i) => {
        const piece = d.what && 'piece' in d.what ? d.what.piece : -1;
        set.on.setX(i, power(d.what) * (d.what || !f || f.net ? lights(d.what) : .22) * (piece >= 0 && !(f && lit[piece] && !f.net) ? shine[piece] : 1));
        set.size.setX(i, d.s * (f && f.piece === piece ? 2.4 : 1));
      });
      set.on.needsUpdate = set.size.needsUpdate = true;
      routes.forEach((r, i) => { for (let j = 0; j < PER; j++) go.on.setX(i * PER + j, lit[r.piece] && (!nets || nets.has(r.net)) ? .85 : 0); });
      go.on.needsUpdate = true;
      paintLines = () => { paintThreads(l => !f ? 1 : lit[l.piece] ? 2 : .05); paintBones(l => lights(l.what)); };
      paintLines();
      labels.forEach(l => l.on = lights(l.what));
      home0.querySelectorAll('.cm-legend button').forEach(b => b.setAttribute('aria-pressed', !!f && f.subject === b.dataset.subject));
      controls.autoRotate = !f && !still;
      fly = !f || f.net || f.subject === NONE ? {to: V(), dist: home} : 'piece' in f ? {to: pos[f.piece].clone(), dist: home * .42} : f.topic ? {to: topicAt.get(f.topic).clone(), dist: home * .36} : {to: subjectAt[f.subject].clone(), dist: home * .58};
      if (f) list();
      panel.hidden = !f;
      fit();
    }
    function tag(k, words, from) { const b = el('button', 'cm-tag', words); b.type = 'button'; inHue(b, hue[subjectOf.get(k)]); b.onclick = () => choose({topic: k}, from); return b; }
    function list() {
      const body = at$('.cm-body'), here = focus, tags = el('div', 'cm-tags');
      body.replaceChildren(); body.scrollTop = 0;
      at$('.cm-back').hidden = !back;
      if ('piece' in here) {
        const p = P[here.piece], ran = el('ul', 'cm-ran');
        p.k.forEach(k => tags.append(tag(k, k)));
        body.append(tags, el('p', 'cm-words', p.w));
        if (/(…|\.\.\.)$/.test(p.w)) body.append(el('p', 'cm-soft', 'Only the opening of this post was saved in our records.'));
        body.append(el('h3', '', many(p.r.length, 'post')));
        p.r.forEach(([n, page, d, state, says]) => { const li = el('li'); li.append(el('b', '', net(n)), el('span', '', page || 'Account not linked here'), el('span', state === 'failed' ? 'cm-bad' : 'cm-soft', `${says} · ${day(d)}`)); ran.append(li); });
        body.append(ran);
        return;
      }
      const mine = P.map((p, i) => ({p, i})).filter(x => inside(here, x.p, x.i)), booked = mine.filter(x => here.net ? x.p.next.includes(here.net) : x.p.next.length).length, all = el('ul', 'cm-list');
      body.append(el('h2', '', here.topic || (here.net ? net(here.net) : nameOf[here.subject])), el('p', 'cm-soft', `${many(mine.length, 'different piece')}${booked ? `, ${fmt(booked)} booked` : ''}. Newest first.`));
      if (here.subject === NONE) body.append(el('p', 'cm-soft', 'Ask your AI to sort them, and each one finds its place.'));
      if (here.subject) { D.topics.filter(t => t.subject === here.subject && size.has(t.name)).sort((a, b) => size.get(b.name) - size.get(a.name)).forEach(t => tags.append(tag(t.name, `${t.name} ${fmt(size.get(t.name))}`, here))); body.append(tags); }
      mine.forEach(({p, i}) => {
        const li = el('li'), b = el('button');
        b.type = 'button'; b.append(el('span', '', p.t), el('small', '', (p.next.length ? 'Booked through ' : '') + day(p.r[0][2]))); b.onclick = () => choose({piece: i}, here);
        li.append(b); all.append(li);
      });
      body.append(all);
    }
    at$('.cm-back').onclick = () => choose(back);
    at$('.cm-all').onclick = () => choose(null);
    const legend = [...D.subjects.map(s => s.id), ...(D.unsorted ? [NONE] : [])];
    legend.forEach(id => {
      const li = el('li'), b = el('button'), dot = el('i');
      b.type = 'button'; b.dataset.subject = id; inHue(dot, hue[id]);
      b.append(dot, el('span', '', nameOf[id]), el('b', '', fmt(P.filter(p => p.s === id).length)));
      b.onclick = () => choose(focus && focus.subject === id ? null : {subject: id});
      li.append(b); at$('.cm-legend ul').append(li);
    });

    // pointing and clicking
    const v = V();
    let unit = 1, down = null;                              // unit: pixels per unit of size at distance 1
    function under(e) {
      const edge = stage.getBoundingClientRect(), x = e.clientX - edge.left, y = e.clientY - edge.top, w = stage.clientWidth, h = stage.clientHeight;
      const name = labels.find(l => l.seen && l.what && l.on > .5 && Math.abs(l.x - x) < l.w / 2 + 3 && Math.abs(l.y - y) < l.h / 2 + 1);
      if (name) return name.what;
      let best = null, near = 1;
      dots.forEach((d, i) => {
        if (!d.what || set.on.getX(i) < .3) return;
        const depth = v.copy(d.at).distanceTo(camera.position);
        v.project(camera);
        if (v.z > 1) return;
        const off = Math.hypot(((v.x + 1) / 2) * w - x, ((1 - v.y) / 2) * h - y) / ((d.s * .54 * unit) / depth + 3);
        if (off < near) { near = off; best = d.what; }
      });
      return best;
    }
    canvas.addEventListener('pointerdown', e => down = [e.clientX, e.clientY]);
    canvas.addEventListener('pointerup', e => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;      // that was a drag
      const hit = under(e);
      tip.hidden = true;
      if (hit) choose(hit, 'piece' in hit && focus && !('piece' in focus) ? focus : null); else if (focus) choose(null);
    });
    canvas.addEventListener('pointermove', e => {
      const hit = e.buttons ? null : under(e);
      canvas.style.cursor = hit ? 'pointer' : 'grab';
      tip.hidden = !hit;
      if (!hit) return;
      const p = 'piece' in hit && P[hit.piece], out = p && [...new Set(p.r.filter(r => r[3] === 'out').map(r => net(r[0])))];
      tip.firstElementChild.textContent = p ? p.t : hit.topic || (hit.net ? net(hit.net) : nameOf[hit.subject]);
      tip.lastElementChild.textContent = p ? [p.k.join(' + ') || nameOf[p.s], out.length ? 'Went out on ' + out.join(', ') : '', p.next.length ? 'Booked on ' + p.next.map(net).join(', ') : ''].filter(Boolean).join('  ·  ')
        : many(P.filter((x, i) => inside(hit, x, i)).length, 'different piece') + '. Click to see them.';
      tip.style.left = Math.max(8, Math.min(e.clientX + 16, innerWidth - 336)) + 'px';
      tip.style.top = Math.min(e.clientY + 16, innerHeight - 130) + 'px';
    });
    canvas.addEventListener('pointerleave', () => tip.hidden = true);
    const key = e => { if (e.key === 'Escape' && focus && $('#swMenu').hidden) choose(back); };
    document.addEventListener('keydown', key);

    function fit() {
      root.style.height = Math.max(460, innerHeight - (root.getBoundingClientRect().top + scrollY)) + 'px';
      const w = stage.clientWidth, h = stage.clientHeight;
      renderer.setSize(w, h);
      light.setSize(w * renderer.getPixelRatio(), h * renderer.getPixelRatio());
      camera.aspect = w / h;
      if (focus && w > 900) camera.setViewOffset(w, h, panel.offsetWidth / 2, 0, w, h); else camera.clearViewOffset();      // the choice stays clear of the panel
      camera.updateProjectionMatrix();
      unit = h / (2 * Math.tan((camera.fov * Math.PI) / 360));
      dotMat.uniforms.scale.value = unit * renderer.getPixelRatio();
    }
    window.addEventListener('resize', fit);

    const clock = new T.Clock(), dir = V();
    let next = 0;
    const rest = exRest(root, () => { next = requestAnimationFrame(frame); });
    function frame() {
      const t = clock.getElapsedTime(), w = stage.clientWidth, h = stage.clientHeight;
      dotMat.uniforms.time.value = still ? 0 : t;
      if (fly) {
        const ease = still ? 1 : .045, d = camera.position.distanceTo(controls.target);
        dir.copy(camera.position).sub(controls.target).normalize();
        controls.target.lerp(fly.to, ease);
        camera.position.copy(controls.target).addScaledVector(dir, d + (fly.dist - d) * ease);
        if (Math.abs(fly.dist - d) < 1 && controls.target.distanceTo(fly.to) < .5) fly = null;
      }
      controls.update();
      routes.forEach((r, i) => { for (let j = 0; j < PER; j++) { r.path.getPoint(still ? .5 : (t * .07 + r.start + j / PER) % 1, v); go.position.setXYZ(i * PER + j, v.x, v.y, v.z); } });
      go.position.needsUpdate = true;
      const away = dotMat.uniforms.away.value = camera.position.distanceTo(controls.target), taken = [];
      labels.forEach(l => {
        const depth = v.copy(l.at).distanceTo(camera.position);
        v.project(camera);
        const near = Math.max(0, Math.min(1, (away + 150 - depth) / 230));
        l.x = ((v.x + 1) / 2) * w; l.y = ((1 - v.y) / 2) * h + l.drop;
        // the most important names come first in the list: a later one that would sit on an earlier one steps aside
        const clash = l.on > .5 && taken.some(o => Math.abs(o.x - l.x) < (o.w + l.w) / 2 + 6 && Math.abs(o.y - l.y) < (o.h + l.h) / 2 + 1);
        l.seen = v.z <= 1 && !clash;
        if (l.seen && l.on > .5) taken.push(l);
        l.e.style.transform = `translate(-50%,-50%) translate(${l.x}px,${l.y}px)`;
        l.e.style.opacity = !l.seen ? 0 : l.on < .5 ? .12 : l.cls === 'topic' ? .35 + near * .6 : .65 + near * .35;
      });
      renderer.setRenderTarget(light); renderer.render(scene, camera);
      renderer.setRenderTarget(null); renderer.render(print, flat);
      if (!rest.due()) next = requestAnimationFrame(frame);
    }
    // the app's light and dark: everything is painted again where it stands, so what is open stays open
    function paint() {
      night = document.documentElement.classList.contains('mc-dark');
      dotMat.uniforms.night.value = night ? 1 : 0;
      dots.forEach((d, i) => { const c = rgb(d.c); set.color.setXYZ(i, c.r, c.g, c.b); });
      const c = rgb(CENTRE);
      for (let i = 0; i < go.color.count; i++) go.color.setXYZ(i, c.r, c.g, c.b);
      set.color.needsUpdate = go.color.needsUpdate = true;
      paintLines();
    }
    const mode = new MutationObserver(() => { if (night !== document.documentElement.classList.contains('mc-dark')) paint(); });
    mode.observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    paint();
    choose(null);
    frame();
    return () => {
      cancelAnimationFrame(next); rest.stop();
      window.removeEventListener('resize', fit); document.removeEventListener('keydown', key);
      mode.disconnect(); controls.dispose(); light.dispose(); paper.dispose(); printMat.dispose(); dotMat.dispose();
      scene.children.forEach(x => { x.geometry.dispose(); x.material.dispose(); });
      renderer.dispose(); renderer.forceContextLoss();
    };
  }
  return {show, close};
})();
