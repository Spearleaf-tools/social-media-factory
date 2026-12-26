/* Going out: every post one brand sent, leaving for its network and staying where it lands. A tab of Explore (explore.js). Reads
   api/going-out (smf/board_all/going_out.py) and writes nothing. It plays once, tells its own story with the camera, and gives the
   camera up the moment somebody drags. It follows the app's light or dark mode: a night sky, or the same light printed as ink on
   white paper. Everything is let go when they leave, as in map.js. */
const MCOut = (() => {
  const box = () => document.getElementById('view-going-out');
  let shown = null, stop = null, turn = 0;
  const played = new Set();                                 // seen to the end: it opens on the finished picture, with Replay

  function close() {
    if (shown === null) return;
    turn++; shown = null;
    if (stop) stop();
    stop = null; box().replaceChildren();
  }
  async function show() {
    const c = current(), key = c ? c.key : 'all';
    if (shown === key) return;                              // app.js draws every 20 seconds: a picture somebody is looking at is left alone
    close();
    shown = key;
    const me = turn, b = box();
    if (!c) { b.innerHTML = pick(); return; }
    if (!c.connected) { b.innerHTML = notConnected(c); return; }
    b.innerHTML = hero('Reading every post…');
    try {
      const [d] = await Promise.all([exRead('api/going-out?client=' + encodeURIComponent(key)), MC3D()]);
      if (me !== turn) return;
      if (d.posts.length) stop = draw(d, b, key); else b.innerHTML = nothing(d);
    } catch (e) {
      if (me === turn) { b.innerHTML = `<div class="err"><h2>This picture could not be drawn</h2><p class="lead">${esc(e.message)}</p></div>`; }
    }
  }
  const pick = () => hero('Whose posts <em>do you want to watch?</em>', 'This shows one brand at a time: every post leaving for its network, and which ones took off.') +
    `<div class="wrap"><div class="btnrow">${live().map(c => `<button class="btn" type="button" data-scope-go="${esc(c.key)}" href="#going-out">${esc(c.name)}</button>`).join('')}</div></div>`;
  const nothing = d => hero('This starts with <em>your first post</em>', 'Every post that goes out shows up here, on its way to its network.') +
    `<div class="wrap narrow">${d.could_not_read.length ? `<div class="box"><b>Not the whole picture.</b> ${esc(d.could_not_read.join(' '))}</div>` : ''}${sayBox(SNAP.asks.plan)}</div>`;

  /* ---------- the picture itself. Gives back the way to stop it. ---------- */
  function draw(D, home0, brandKey) {
    const T = THREE, still = matchMedia('(prefers-reduced-motion: reduce)').matches, TAU = Math.PI * 2;
    const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), mix = (a, b, k) => a + (b - a) * k, smooth = (a, b, x) => { x = clamp((x - a) / (b - a)); return x * x * (3 - 2 * x); };
    const hash = (i, k) => { const x = Math.sin(i * 127.1 + k * 311.7) * 43758.5453; return x - Math.floor(x); };
    // each network: its light at night, the same for words and buttons at night, and its ink on paper
    const LIGHTS = {facebook: ['#4F8DF7', '#6FA5FF', '#1F5FD6'], instagram: ['#F0558C', '#FF7DA8', '#D42A6B'], tiktok: ['#34D6CE', '#4FE3DC', '#0B8F88'], youtube: ['#FF5747', '#FF7A6C', '#D9301F'], linkedin: ['#8FB8E8', '#A9C8E8', '#4A7FB5'], twitter: ['#F2F0EA', '#F2F0EA', '#4A443D']};
    const MORE = [['#F8C04A', '#FFD27A', '#A86E00'], ['#A78BFA', '#BBA5FF', '#6F4FD0'], ['#9BD65B', '#B2E37D', '#4F8A17'], ['#F58B5B', '#FFA57D', '#C2561F']];
    const NIGHT = {hot: '#FFFFFF', sun: '#FFCB70', glow: '#F08A24', dust: '#7C93A6', dusty: .55, orbit: '#6F8696', waits: '#FFF1CC', link: '#FFE3A6', bars: '#55656E', halo: .3, aura: .9, burn: .55, far: .35};
    const PAPER = {hot: '#1B1714', sun: '#F08A12', glow: '#F8B040', dust: '#B9B4A8', dusty: 0, orbit: '#8F887B', waits: '#B47A00', link: '#A86E00', bars: '#CFC8BA', halo: .16, aura: .42, burn: .18, far: .75};
    const isNight = () => document.documentElement.classList.contains('mc-dark');
    const lights = D.networks.map((n, i) => LIGHTS[n] || MORE[i % MORE.length]), HUE = lights.map(() => new T.Color()), CSS = lights.map(() => ''), HOT = new T.Color();
    let night = true, look3 = NIGHT;
    const inks = () => { night = isNight(); look3 = night ? NIGHT : PAPER; HOT.set(look3.hot); lights.forEach((l, i) => { HUE[i].set(l[night ? 0 : 2]); CSS[i] = l[night ? 1 : 2]; }); };
    inks();
    const N = D.networks.length, name = n => NET[D.networks[n]] || D.networks[n];
    // The story always runs on the same clock, however many days it covers: K turns days into its units.
    const SPAN = 146, K = SPAN / D.span, END = SPAN + 10;
    const date = (x, how = {month: 'short', day: 'numeric', year: 'numeric'}) => { const d = new Date(D.start + 'T12:00:00'); d.setDate(d.getDate() + Math.floor(x / K + 1e-6)); return d.toLocaleDateString('en-US', how); };

    home0.innerHTML = `<div class="go"><div class="go-stage"></div><div class="go-labels"></div>
      ${D.could_not_read.length ? `<div class="go-head"><p><b>Not the whole picture.</b> ${esc(D.could_not_read.join(' '))}</p></div>` : ''}
      <button type="button" class="go-follow" hidden>Back to the story</button>
      <div class="go-card" aria-live="polite" hidden><button type="button" class="go-shut" aria-label="Close">×</button><p class="go-words"></p><p class="go-seen"></p><p class="go-meta"></p><p class="go-also"></p></div>
      <div class="go-foot"><div class="go-nets" role="group" aria-label="Networks to show"></div><div class="go-bar"><button type="button" class="go-play">Pause</button><span class="go-when"></span>
        <div class="go-time"><canvas class="go-bars" aria-hidden="true"></canvas><div class="go-track"><div></div></div><input type="range" min="0" max="1000" value="0" aria-label="Move through time"></div></div></div></div>`;
    const $$ = s => home0.querySelector(s), root = $$('.go'), stage = $$('.go-stage');

    // where everything lives
    const around = N === 6 ? [0, 2, 4, 3, 1, 5] : D.networks.map((_, i) => i), wide = 1.5 * Math.max(1, N / 6);
    const CTR = around.map((i, n) => new T.Vector3(Math.cos(i * TAU / N) * wide, n % 2 ? .2 : -.2, Math.sin(i * TAU / N) * wide));
    const perNet = D.networks.map((_, n) => D.posts.reduce((a, p) => a + (p[1] === n), 0)), room = .036 * Math.min(1, Math.cbrt(900 / Math.max(...perNet)));
    const spinOf = n => n % 2 ? -.07 : .07, shell = j => .06 + room * Math.cbrt(j);
    // The biggest hits get the camera, the next ones a flare. A hit is five times this brand's own usual, never a fixed number.
    const counted = D.posts.map(p => p[3]).filter(v => v > 0).sort((a, b) => a - b), top = counted.length ? counted[counted.length - 1] : 0, usual = counted.length ? counted[counted.length >> 1] : 0;
    const swell = clamp(4 + Math.sqrt(top) / 95, 4, 14);
    const together = new Map(), pieces = new Map();
    D.posts.forEach(([at, , piece], i) => {
      const k = Math.floor(at) + '|' + piece; together.set(k, Math.min(together.get(k) ?? 1e9, at));
      if (!pieces.has(piece)) pieces.set(piece, []); pieces.get(piece).push(i);
    });
    const hits = D.posts.map((p, i) => [p[3], i]).filter(([v, i]) => v >= Math.max(1, usual * 5) && D.posts[i][0] >= 0).sort((a, b) => b[0] - a[0]).slice(0, 8).map(([, i]) => i);
    const P = D.posts.map(([when, n, piece, v, words, page], i) => {
      const at = when < 0 ? -99 : together.get(Math.floor(when) + '|' + piece) * K, rank = hits.indexOf(i);        // one idea leaves once, then splits
      const fly = 3.4 + hash(i, 1) * 2.6 + (rank >= 0 && rank < 4 ? 1.5 : 0);
      const trunk = new T.Vector3(hash(piece, 2) - .5, hash(piece, 3) * 1.1 - .25, hash(piece, 4) - .5).normalize().multiplyScalar(.55 + hash(piece, 5) * .35);
      return {i, n, piece, v, words, page, when: when * K, at, fly, land: at + fly, trunk, rank, size: 1.5 + (top ? Math.sqrt(Math.max(v, 0) / top) * swell : 0)};
    });
    const seen = Array(N).fill(0);
    [...P].sort((a, b) => a.land - b.land || a.when - b.when).forEach(p => {
      const j = seen[p.n]++, y = 1 - 2 * ((j * .5698403 + .31) % 1), q = Math.sqrt(1 - y * y), a = j * .7548777 * TAU, r = shell(j);
      p.off = new T.Vector3(Math.cos(a) * q * r, y * r, Math.sin(a) * q * r);
      p.near = CTR[p.n].clone().multiplyScalar(.72).add(new T.Vector3(hash(p.i, 6) - .5, hash(p.i, 7) - .3, hash(p.i, 8) - .5).multiplyScalar(.7));
    });
    const upTo = (list, t) => { let a = 0, b = list.length; while (a < b) { const m = (a + b) >> 1; list[m] <= t ? a = m + 1 : b = m; } return a; };
    const landed = D.networks.map((_, n) => P.filter(p => p.n === n).map(p => p.land).sort((a, b) => a - b)), count = (n, t) => upTo(landed[n], t);
    const stars = hits.map(i => P[i]), scenes = stars.slice(0, 4).sort((a, b) => a.land - b.land), launches = P.filter(p => p.at >= 0).map(p => p.at).sort((a, b) => a - b);
    const PACE = 5.2 * clamp(120 / Math.max(1, launches.length), 1, 2);                // a brand with few posts does not wait through empty weeks

    let W = 1, H = 1, fit = 1, dpr = 1, clock = 0, prev = 0, pinned = null, over = null, guided = true, trip = null, busy = 0;
    let t = still || played.has(brandKey) ? END : 0, playing = t < END;
    const on = D.networks.map(() => true), fade = D.networks.map(() => 1), v3 = new T.Vector3(), p3 = new T.Vector3(), q3 = new T.Vector3(), UP = new T.Vector3(0, 1, 0);
    function place(p, t, out) {                             // the same path the graphics card draws
      out.copy(p.off).applyAxisAngle(UP, clock * spinOf(p.n)).add(CTR[p.n]);
      const x = clamp((t - p.at) / p.fly); if (x >= 1) return out;
      const k = 1 - Math.pow(1 - x, 1.7), q = 1 - k;
      return out.multiplyScalar(k * k * k).addScaledVector(p.trunk, 3 * q * q * k).addScaledVector(p.near, 3 * q * k * k);
    }

    // the scene
    const scene = new T.Scene(), camera = new T.PerspectiveCamera(45, 1, .01, 80), renderer = new T.WebGLRenderer({antialias: true, powerPreference: 'high-performance'}), canvas = renderer.domElement;
    const sky = new T.Color('#05080B');
    stage.append(canvas); canvas.tabIndex = 0; canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', `The posts of ${D.name} flying out to ${D.networks.map((_, n) => name(n)).join(', ')} and settling into clouds. Arrow keys turn the view, plus and minus zoom.`);
    const controls = new T.OrbitControls(camera, canvas);
    Object.assign(controls, {enableDamping: !still, dampingFactor: .07, minDistance: .25, maxDistance: 18, zoomToCursor: true});
    const composer = new T.EffectComposer(renderer), bloom = new T.UnrealBloomPass(new T.Vector2(1, 1), .55, .5, .1);
    // the stock glow cuts its blur off early, which shows as faint squares: let it fade out fully inside its reach
    bloom.separableBlurMaterials.forEach(m => {
      const R = m.defines.KERNEL_RADIUS, w = Array.from({length: R}, (_, i) => Math.exp(-.5 * (i / (R / 2.6)) ** 2)), sum = w.reduce((a, x, i) => a + x * (i ? 2 : 1), 0);
      m.uniforms.gaussianCoefficients.value = w.map(x => x / sum);
    });
    composer.addPass(new T.RenderPass(scene, camera)); composer.addPass(bloom); composer.addPass(new T.OutputPass());

    // on paper there is nothing to glow against: the light is added up as before, then printed as ink, its colour from the average and its strength from the sum
    const sum = new T.WebGLRenderTarget(1, 1, {type: T.HalfFloatType, samples: 4}), print = new T.Scene(), flat = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1), sheet = new T.PlaneGeometry(2, 2);
    const ink3 = new T.ShaderMaterial({depthTest: false, uniforms: {light: {value: sum.texture}}, vertexShader: 'varying vec2 at; void main(){ at = uv; gl_Position = vec4(position.xy, 0., 1.); }',
      fragmentShader: `uniform sampler2D light; varying vec2 at; void main(){ vec4 l = texture2D(light, at); vec3 c = clamp(l.rgb / max(l.a, 1e-4), 0., 1.);
        c = mix(c * 12.92, 1.055 * pow(c, vec3(1. / 2.4)) - .055, step(.0031308, c)); gl_FragColor = vec4(mix(vec3(1.), c, 1. - exp(-l.a * 2.3)), 1.); }`});
    print.add(new T.Mesh(sheet, ink3));

    const U = {hot: {value: HOT}, burn: {value: 0}, t: {value: 0}, clock: {value: 0}, scale: {value: 1}, on: {value: fade}, focus: {value: -1}, dim: {value: 0}, fit: {value: 1}};
    const LAGS = still ? 1 : 44, M = P.length * LAGS, geo = new T.BufferGeometry();   // every post, and the tail it pulls behind it
    const put = (key, size, fill) => { const a = new Float32Array(M * size); for (let l = 0, w = 0; l < LAGS; l++) for (let i = 0; i < P.length; i++, w += size) fill(a, w, P[i], l); geo.setAttribute(key, new T.BufferAttribute(a, size)); };
    put('position', 3, (a, w, p) => p.off.toArray(a, w)); put('ctr', 3, (a, w, p) => CTR[p.n].toArray(a, w)); put('trunk', 3, (a, w, p) => p.trunk.toArray(a, w)); put('near', 3, (a, w, p) => p.near.toArray(a, w));
    put('color', 3, (a, w, p) => HUE[p.n].toArray(a, w)); put('time', 4, (a, w, p, l) => { a[w] = p.at; a[w + 1] = p.fly; a[w + 2] = l / LAGS; a[w + 3] = spinOf(p.n); }); put('what', 3, (a, w, p) => { a[w] = p.size; a[w + 1] = p.n; a[w + 2] = p.piece; });
    const dots = new T.Points(geo, new T.ShaderMaterial({
      uniforms: U, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
      vertexShader: `attribute vec3 ctr, trunk, near, color; attribute vec4 time; attribute vec3 what;
        uniform float t, clock, scale, focus, dim, fit; uniform vec3 hot; uniform float on[${N}]; varying vec3 c; varying float a, star;
        void main(){
          float lag = time.z, raw = (t - time.x) / time.y, x = clamp(raw - lag * .17, 0., 1.), show = on[int(what.y + .5)];
          float s = sin(clock * time.w), o = cos(clock * time.w);
          vec3 end = ctr + vec3(position.x * o + position.z * s, position.y, position.z * o - position.x * s);
          float k = 1. - pow(1. - x, 1.7), q = 1. - k;
          vec3 at = end * k * k * k + trunk * 3. * q * q * k + near * 3. * q * k * k;
          bool flying = raw > 0. && raw < 1.2;
          if (raw <= 0. || show < .01 || (lag > 0. && (!flying || x <= 0. || x >= 1.))) { gl_Position = vec4(2., 2., 2., 1.); gl_PointSize = 0.; return; }
          vec4 m = modelViewMatrix * vec4(at, 1.); gl_Position = projectionMatrix * m;
          float fresh = raw >= 1. ? exp(-(t - time.x - time.y) * .55) : 0., air = raw < 1. ? 1. : 0.;
          float size = what.x * (lag > 0. ? .95 * (1. - lag) + .1 : 1. + fresh * mix(1.3, .25, smoothstep(3., 6., what.x)) + air * .5);
          gl_PointSize = clamp(size * scale / -m.z * 3., 2.2, 420.); star = smoothstep(3., 6., what.x);
          float mine = focus < -.5 ? 0. : (abs(what.z - focus) < .5 ? 1. : -1.);
          c = mix(color, hot, clamp(max(fresh * .8, air * (lag > 0. ? .15 : .85)), 0., 1.));
          a = show * (lag > 0. ? .34 * pow(1. - lag, 1.5) : .62 + star * .38 + fresh + air * .4) * smoothstep(9., 2., -m.z * .8 / fit);
          if (mine > .5) { c = mix(c, hot, .5); a = 1.4; gl_PointSize = max(gl_PointSize * 1.5, 22.); }
          if (mine < -.5) a *= mix(1., .16, dim);
        }`,
      fragmentShader: `uniform vec3 hot; uniform float burn; varying vec3 c; varying float a, star; void main(){ float r = length(gl_PointCoord - .5) * 2.; if (r > 1.) discard;
        float core = smoothstep(.38, .24, r), halo = pow(1. - r, 3.) * .5; gl_FragColor = vec4(mix(c, hot, core * star * burn), (core + halo) * a); }`,
    }));
    dots.frustumCulled = false; scene.add(dots);

    const cosmos = new Float32Array(1500 * 3);
    for (let i = 0; i < 1500; i++) v3.setFromSphericalCoords(5 + hash(i, 20) * 13, Math.acos(2 * hash(i, 21) - 1), hash(i, 22) * TAU).toArray(cosmos, i * 3);
    const cosmosGeo = new T.BufferGeometry(); cosmosGeo.setAttribute('position', new T.BufferAttribute(cosmos, 3));
    const dust = new T.PointsMaterial({size: .03, transparent: true, depthWrite: false}), track = new T.LineBasicMaterial({transparent: true, opacity: .16});
    scene.add(new T.Points(cosmosGeo, dust));
    scene.add(new T.LineLoop(new T.BufferGeometry().setFromPoints(Array.from({length: 160}, (_, i) => new T.Vector3(Math.cos(i / 160 * TAU) * wide, 0, Math.sin(i / 160 * TAU) * wide))), track));

    // the brand, which beats with every launch
    const paper = document.createElement('canvas'); paper.width = paper.height = 128;
    const ink = paper.getContext('2d'), glow = ink.createRadialGradient(64, 64, 0, 64, 64, 64);
    [[0, 1], [.12, .6], [.25, .3], [.4, .13], [.58, .045], [.78, .01], [1, 0]].forEach(([at, a]) => glow.addColorStop(at, `rgba(255,255,255,${a})`));
    ink.fillStyle = glow; ink.fillRect(0, 0, 128, 128);
    const soft = new T.CanvasTexture(paper);
    const halo = (color, size) => { const s = new T.Sprite(new T.SpriteMaterial({map: soft, color, transparent: true, depthWrite: false, blending: T.AdditiveBlending})); s.scale.setScalar(size); scene.add(s); return s; };
    const sun = new T.Mesh(new T.SphereGeometry(.06, 40, 28), new T.MeshBasicMaterial()), sunGlow = halo('#fff', .7);
    scene.add(sun);
    const nodes = D.networks.map((_, n) => { const s = halo(HUE[n], .3); s.position.copy(CTR[n]); return s; });

    // a shockwave for every post that took off: a big one for the four the camera visits
    const ringGeo = new T.RingGeometry(.985, 1, 96);
    const waves = stars.flatMap(p => (p.rank < 4 ? [0, 1] : [0]).map(j => {
      const m = new T.Mesh(ringGeo, new T.MeshBasicMaterial({transparent: true, side: T.DoubleSide, depthWrite: false, blending: T.AdditiveBlending}));
      m.visible = false; scene.add(m); return {m, j, p};
    }));

    // what is booked waits on a ring, in the order it goes out
    const B = D.networks.flatMap((_, n) => { const mine = D.booked.filter(b => b[1] === n), R = shell(landed[n].length) + .13; return mine.map(([when], i) => ({n, when: when * K, first: i === 0, a: i / Math.max(mine.length, 24) * TAU, R})); });
    const bGeo = new T.BufferGeometry();
    bGeo.setAttribute('position', new T.BufferAttribute(new Float32Array(Math.max(1, B.length) * 3), 3)); bGeo.setAttribute('big', new T.BufferAttribute(new Float32Array([...B.map(b => b.first ? 1 : 0), 0]), 1)); bGeo.setAttribute('order', new T.BufferAttribute(new Float32Array([...B.map(b => b.a), 0]), 1));
    const bMat = new T.ShaderMaterial({uniforms: {show: {value: 0}, clock: U.clock, scale: U.scale, tint: {value: new T.Color()}}, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
      vertexShader: 'attribute float big, order; uniform float scale, clock; varying float b; void main(){ vec4 m = modelViewMatrix * vec4(position, 1.); gl_Position = projectionMatrix * m; b = .5 + .5 * pow(.5 + .5 * sin(clock * 1.6 - order * 2.), 6.) + big; gl_PointSize = clamp((3.2 + big * 3.) * scale * 2. / -m.z, 4., 24. + big * 16.); }',
      fragmentShader: 'uniform float show; uniform vec3 tint; varying float b; void main(){ float r = length(gl_PointCoord - .5) * 2.; gl_FragColor = vec4(tint, show * b * smoothstep(.98, .82, r) * smoothstep(.5, .68, r)); }'});
    const ring = new T.Points(bGeo, bMat); ring.frustumCulled = false; scene.add(ring);
    const waits = (b, out) => { const a = b.a + clock * .06; return out.set(CTR[b.n].x + Math.cos(a) * b.R, CTR[b.n].y + Math.sin(a) * b.R * .22, CTR[b.n].z + Math.sin(a) * b.R); };

    // lines between the same idea on different networks
    const LINK = 40, linkGeo = new T.BufferGeometry(); linkGeo.setAttribute('position', new T.BufferAttribute(new Float32Array(LINK * 12 * 6), 3));
    const links = new T.LineSegments(linkGeo, new T.LineBasicMaterial({transparent: true, opacity: .85, depthWrite: false, blending: T.AdditiveBlending}));
    links.frustumCulled = false; links.visible = false; scene.add(links);

    // the app's light or dark mode: every colour changes in place, and what somebody was looking at stays
    function dress() {
      inks();
      scene.background = night ? sky : null; renderer.setClearColor(0x000000, night ? 1 : 0);
      const a = geo.attributes.color; for (let l = 0, w = 0; l < LAGS; l++) for (let i = 0; i < P.length; i++, w += 3) HUE[P[i].n].toArray(a.array, w); a.needsUpdate = true;
      U.burn.value = look3.burn; dust.color.set(look3.dust); dust.opacity = look3.dusty; track.color.set(look3.orbit); sun.material.color.set(look3.sun); sunGlow.material.color.set(look3.glow); sunGlow.material.opacity = look3.aura;
      nodes.forEach((h, n) => h.material.color.copy(HUE[n])); waves.forEach(({m, p}) => m.material.color.copy(HUE[p.n]).lerp(HOT, .35));
      bMat.uniforms.tint.value.set(look3.waits); links.material.color.set(look3.link);
      home0.querySelectorAll('.go-nets button').forEach((b, n) => b.style.setProperty('--hue', CSS[n]));
      if (pinned || over) card(pinned || over);
    }

    // names. The networks' are buttons: they fly there
    const label = (cls, html, tag = 'div') => { const e = document.createElement(tag); if (tag === 'button') e.type = 'button'; e.className = 'go-lb go-is-' + cls; e.innerHTML = html; $$('.go-labels').append(e); return e; };
    const names = D.networks.map((_, n) => { const e = label('net', `<b>${esc(name(n))}</b><span></span>`, 'button'); e.setAttribute('aria-label', 'Fly to ' + name(n)); e.onclick = () => visit(n); return e; });
    const me = label('me', esc(D.name), 'button'); me.setAttribute('aria-label', 'Back to the whole picture'); me.onclick = () => follow();
    const hitLabel = label('hit', '<b></b><span></span>'), nextLabels = B.filter(b => b.first).map(b => [b, label('next', `<b>Next</b><span>${date(b.when, {month: 'short', day: 'numeric'})}</span>`)]);
    function pin(e, at, dy = 0, alpha = 1, keep = false) {
      v3.copy(at).project(camera);
      let x = (v3.x + 1) / 2 * W; const y = (1 - v3.y) / 2 * H + dy;
      if (keep) x = clamp(x, 170, W - 170);
      const show = v3.z < 1 && alpha > .03 && x > -80 && x < W + 80 && y > -40 && y < H + 40;
      e.style.visibility = show ? 'visible' : 'hidden';
      if (show) { e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) translate(-50%,0)`; e.style.opacity = alpha; }
    }

    // the camera that tells the story, until somebody takes it
    const wantAt = new T.Vector3(), wantTo = new T.Vector3();
    function story(t) {
      const start = 1 - smooth(0, 15, t), end = smooth(SPAN + 1, END, t), tall = fit > 1.3;
      let dist = mix(4.45, 1.55, start) * mix(1, 1.18, end) * fit * wide / 1.5, yaw = .55 + t * .017 + clock * .018, lift = mix(tall ? .95 : .42, .16, start) + end * (tall ? .1 : .24);
      wantTo.set(0, 0, 0);
      for (const p of scenes) {                             // ride out to a big one, stay for the landing, leave
        const w = smooth(p.land - 5.5, p.land - 1, t) * (1 - smooth(p.land + 3, p.land + 8, t)); if (w <= 0 || !on[p.n]) continue;
        wantTo.lerp(CTR[p.n], w * .92); dist = mix(dist, (p.rank ? 1.9 : 1.5) * Math.sqrt(fit), w);
        const out = Math.atan2(CTR[p.n].x, CTR[p.n].z); yaw += Math.atan2(Math.sin(out + .5 - yaw), Math.cos(out + .5 - yaw)) * w; lift = mix(lift, .3, w);
      }
      wantAt.set(Math.sin(yaw) * Math.cos(lift), Math.sin(lift), Math.cos(yaw) * Math.cos(lift)).multiplyScalar(dist).add(wantTo);
    }
    const usualDays = launches.length / SPAN * 4, hurry = t => t >= SPAN ? 1 : mix(3.5, 1, clamp((upTo(launches, t + 4) - upTo(launches, t)) / Math.max(1, usualDays * .3)));      // quiet weeks go by quickly
    const speed = t => hurry(t) * scenes.reduce((s, p) => on[p.n] ? s * (1 - (p.rank ? .7 : .86) * Math.exp(-(((t - p.land - .7) / 2) ** 2))) : s, 1);      // slow motion for the big landings
    function free() { guided = false; trip = null; $$('.go-follow').hidden = false; }
    function follow() { guided = true; trip = null; $$('.go-follow').hidden = true; if (still) paint(0, true); }
    function visit(n) {
      free();
      trip = {to: CTR[n].clone(), at: CTR[n].clone().normalize().multiplyScalar(1.2).add(new T.Vector3(0, .55, 0)).multiplyScalar(Math.sqrt(fit)).add(CTR[n])};
      if (still) { camera.position.copy(trip.at); controls.target.copy(trip.to); trip = null; }
    }
    controls.addEventListener('start', free);
    function look(dt, jump) {
      if (guided) { story(t); const q = jump ? 1 : 1 - Math.exp(-dt * 3.2); camera.position.lerp(wantAt, q); controls.target.lerp(wantTo, q); }
      else if (trip) { const q = 1 - Math.exp(-dt * 3); camera.position.lerp(trip.at, q); controls.target.lerp(trip.to, q); if (camera.position.distanceTo(trip.at) < .004) trip = null; }
      if (guided || trip) camera.lookAt(controls.target); else controls.update();
    }

    // pointing at a post
    const spot = e => { const r = stage.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    function under(x, y) {
      let best = null, score = 1e9;
      for (const p of P) {
        if (!on[p.n] || t < p.land) continue;
        place(p, t, p3); const deep = -q3.copy(p3).applyMatrix4(camera.matrixWorldInverse).z; if (deep <= 0) continue;
        q3.copy(p3).project(camera);
        const d = Math.hypot((q3.x + 1) / 2 * W - x, (1 - q3.y) / 2 * H - y);
        if (d < Math.max(11, p.size * U.scale.value * .6 / deep / dpr) && d + deep * 2 < score) { score = d + deep * 2; best = p; }
      }
      return best;
    }
    function card(p) {
      const e = $$('.go-card');
      e.hidden = !p; U.focus.value = p ? p.piece : -1; if (!p) return;
      const others = [...new Set(pieces.get(p.piece).filter(i => P[i].n !== p.n).map(i => P[i].n))].map(name);
      e.style.setProperty('--hue', CSS[p.n]);
      $$('.go-words').textContent = p.words || 'No words were saved with this post.';
      $$('.go-seen').textContent = p.v < 0 ? 'No view count saved' : `${fmt(p.v)} view${p.v === 1 ? '' : 's'}`;
      $$('.go-meta').textContent = [name(p.n), D.pages[p.page], date(p.when)].filter(Boolean).join(' · ');
      $$('.go-also').textContent = others.length && p.words ? 'Same idea also on ' + others.join(', ').replace(/, ([^,]*)$/, ' and $1') : '';
    }
    function drawLinks() {
      const p = pinned || over, mine = p && p.words ? pieces.get(p.piece).map(i => P[i]).filter(q => q !== p && on[q.n] && t >= q.land).slice(0, LINK) : [];
      links.visible = mine.length > 0; if (!mine.length) return;
      const a = linkGeo.attributes.position.array, from = place(p, t, new T.Vector3()), to = new T.Vector3(), mid = new T.Vector3(), here = new T.Vector3(), last = new T.Vector3(); let w = 0;
      for (const q of mine) {
        place(q, t, to); mid.copy(from).add(to).multiplyScalar(.5); mid.y += .35; last.copy(from);
        for (let j = 1; j <= 12; j++) { const k = j / 12, x = 1 - k; here.set(0, 0, 0).addScaledVector(from, x * x).addScaledVector(mid, 2 * x * k).addScaledVector(to, k * k); last.toArray(a, w); here.toArray(a, w + 3); w += 6; last.copy(here); }
      }
      linkGeo.setDrawRange(0, w / 3); linkGeo.attributes.position.needsUpdate = true;
    }
    const shut = () => { pinned = over = null; card(null); };
    let press = null;
    canvas.addEventListener('pointermove', e => { if (e.buttons || pinned || e.pointerType === 'touch') return; const p = under(...spot(e)); if (p !== over) { over = p; card(p); canvas.style.cursor = p ? 'pointer' : ''; } });
    canvas.addEventListener('pointerleave', () => { if (!pinned) shut(); });
    canvas.addEventListener('pointerdown', e => press = [e.clientX, e.clientY]);
    canvas.addEventListener('pointerup', e => { if (!press || Math.hypot(e.clientX - press[0], e.clientY - press[1]) > 6) return; pinned = under(...spot(e)); over = null; card(pinned); });
    $$('.go-shut').onclick = shut;
    canvas.addEventListener('keydown', e => {
      const by = {ArrowLeft: [-.14, 0], ArrowRight: [.14, 0], ArrowUp: [0, -.1], ArrowDown: [0, .1]}[e.key], zoom = {'+': .86, '=': .86, '-': 1.16}[e.key];
      if (e.key === 'Escape') return shut(); if (!by && !zoom) return;
      e.preventDefault(); free();
      const s = new T.Spherical().setFromVector3(camera.position.clone().sub(controls.target));
      if (by) { s.theta += by[0]; s.phi = clamp(s.phi + by[1], .1, 3.04); } else s.radius *= zoom;
      camera.position.setFromSpherical(s).add(controls.target);
    });

    // one moment, drawn
    function paint(dt = 0, jump = false) {
      U.t.value = t; U.clock.value = clock; geo.setDrawRange(0, t >= END ? P.length : M);
      fade.forEach((f, n) => { fade[n] = jump || still ? +on[n] : f + (on[n] - f) * (1 - Math.exp(-dt * 7)); });
      U.dim.value += ((U.focus.value > -.5 ? 1 : 0) - U.dim.value) * (jump || still ? 1 : 1 - Math.exp(-dt * 9));
      look(dt, jump); camera.updateMatrixWorld();
      let beat = 0; if (playing) for (let i = upTo(launches, t) - 1; i >= 0 && t - launches[i] < 1; i--) beat += 1 - (t - launches[i]);
      beat = Math.min(beat, 14); sun.scale.setScalar(1 + beat * .022); sunGlow.scale.setScalar(.95 + beat * .024);
      nodes.forEach((h, n) => { h.scale.setScalar(shell(count(n, t)) * 5); h.material.opacity = look3.halo * fade[n]; });
      for (const {m, j, p} of waves) {
        const x = (t - p.land - j * .7) / 7; m.visible = x > 0 && x < 1 && on[p.n]; if (!m.visible) continue;
        place(p, t, m.position); m.quaternion.copy(camera.quaternion);
        m.scale.setScalar(.02 + (1 - Math.pow(1 - x, 3)) * (p.rank < 4 ? .12 + p.size * .03 : .12)); m.material.opacity = Math.pow(1 - x, 1.7) * (j ? .35 : .7);
      }
      const late = smooth(SPAN, SPAN + 6, t); bMat.uniforms.show.value = late; ring.visible = late > 0 && B.length > 0;
      if (ring.visible) { const a = bGeo.attributes.position.array; B.forEach((b, i) => { waits(b, p3); if (!on[b.n]) p3.set(0, 99, 0); p3.toArray(a, i * 3); }); bGeo.attributes.position.needsUpdate = true; }
      drawLinks();
      if (night) composer.render(); else { renderer.setRenderTarget(sum); renderer.clear(); renderer.render(scene, camera); renderer.setRenderTarget(null); renderer.render(print, flat); }

      const quiet = U.focus.value > -.5 ? .35 : 1;
      names.forEach((e, n) => {
        const c = count(n, t), deep = camera.position.distanceTo(CTR[n]);
        e.lastChild.textContent = `${fmt(c)} post${c === 1 ? '' : 's'}`; p3.copy(CTR[n]); p3.y -= shell(c) + .03 + late * .02;
        pin(e, p3, 6, fade[n] * quiet * clamp(1.5 - deep / (7 * fit), look3.far, 1) * smooth(.15, .5, deep));
      });
      pin(me, p3.set(0, -.12, 0), 4, quiet * (guided && wantTo.length() > .8 ? .5 : 1));
      const hit = stars.find(p => on[p.n] && t >= p.land && t < p.land + 7);           // stars come biggest first
      if (hit && quiet === 1) {
        hitLabel.firstChild.textContent = `${fmt(Math.round(playing ? hit.v * (1 - Math.pow(1 - clamp((t - hit.land) / 1.6), 3)) : hit.v))} views`;
        hitLabel.lastChild.textContent = hit.words ? `“${hit.words.length > 62 ? hit.words.slice(0, 60).replace(/[\s….,]*\S*$/, '') + '…' : hit.words}”` : '';
        const deep = camera.position.distanceTo(place(hit, t, p3)); pin(hitLabel, p3, -70 - Math.min(150, hit.size * U.scale.value * 1.15 / deep / dpr), 1 - smooth(hit.land + 5, hit.land + 7, t), true);
      } else hitLabel.style.visibility = 'hidden';
      nextLabels.forEach(([b, e]) => pin(e, waits(b, p3), 8, W <= 760 ? 0 : late * fade[b.n] * quiet));

      const total = D.networks.reduce((a, _, n) => a + (on[n] ? count(n, t) : 0), 0);
      $$('.go-sum').textContent = `${fmt(total)} post${total === 1 ? ' has' : 's have'} gone out`;
      $$('.go-when').textContent = date(Math.min(t, SPAN - K * .5));
      $$('.go-time input').value = t / END * 1000; $$('.go-track div').style.width = t / END * 100 + '%';
      $$('.go-play').textContent = playing ? 'Pause' : t >= END ? 'Replay' : 'Play';
    }

    // controls
    function bars() {                                       // the busy and quiet days, behind the slider
      const c = $$('.go-bars'), g = c.getContext('2d'), w = c.width = c.clientWidth * 2, h = c.height = c.clientHeight * 2, day = Array(D.span + 1).fill(0), one = w / END * K;
      P.forEach(p => { if (p.when >= 0 && on[p.n]) day[Math.floor(p.when / K + 1e-6)]++; });
      const most = Math.max(1, ...day);
      g.fillStyle = look3.bars; day.forEach((v, d) => { const y = v / most * h * .8; g.fillRect(d * one, h - y, Math.max(1, one - 2), y); });
      stars.forEach(p => { if (!on[p.n]) return; g.fillStyle = CSS[p.n]; g.beginPath(); g.arc(p.land / END * w, 9, p.rank < 4 ? 8 : 5, 0, 7); g.fill(); });
    }
    D.networks.forEach((_, n) => {
      const b = document.createElement('button'); b.type = 'button'; b.innerHTML = `<i></i>${esc(name(n))}`; b.style.setProperty('--hue', CSS[n]); b.setAttribute('aria-pressed', true);
      b.onclick = () => { on[n] = !on[n]; b.setAttribute('aria-pressed', on[n]); if (pinned && !on[pinned.n]) shut(); bars(); }; $$('.go-nets').append(b);
    });
    $$('.go-nets').insertAdjacentHTML('beforeend', `<div class="go-fresh">${exWhen(D)}<span class="go-sum"></span></div>`);
    $$('.go-play').onclick = () => { if (t >= END) { t = 0; follow(); } playing = !playing; };
    $$('.go-time input').oninput = e => { playing = false; t = e.target.value / 1000 * END; };
    $$('.go-follow').onclick = follow;

    function size() {
      root.style.height = Math.max(520, innerHeight - (root.getBoundingClientRect().top + scrollY)) + 'px';
      W = stage.clientWidth; H = stage.clientHeight; dpr = Math.min(devicePixelRatio, 1.5);
      renderer.setPixelRatio(dpr); renderer.setSize(W, H); composer.setPixelRatio(dpr); composer.setSize(W, H); sum.setSize(W * dpr, H * dpr);
      camera.aspect = W / H; fit = Math.max(1, 1.2 / camera.aspect); U.fit.value = fit; camera.setViewOffset(W, H, 0, W <= 760 ? 34 : 52, W, H); camera.updateProjectionMatrix();
      U.scale.value = H * dpr * .0062 * (W <= 760 ? 1.9 : 1); bars(); paint(0, true);
    }
    window.addEventListener('resize', size);
    dress(); size();
    const mode = new MutationObserver(() => { if (isNight() !== night) { dress(); bars(); } });
    mode.observe(document.documentElement, {attributes: true, attributeFilter: ['class']});
    let next = 0, frames = 0;
    const rest = exRest(root, () => { prev = 0; next = requestAnimationFrame(loop); });
    function loop(now) {
      const dt = clamp((now - prev) / 1000 || 0, 0, .05);
      if (prev && now - prev > 34 && playing) busy++;
      prev = now;
      if (++frames === 150 && busy > 75) { bloom.enabled = false; dpr = 1; renderer.setPixelRatio(1); composer.setPixelRatio(1); sum.setSize(W, H); U.scale.value = H * .0062; }      // an older computer: drop the glow, keep it smooth
      if (!still) clock += dt;
      if (playing) { t = Math.min(END, t + dt * PACE * speed(t)); if (t >= END) { playing = false; played.add(brandKey); } }
      paint(dt);
      if (playing) rest.seen(); if (!rest.due()) next = requestAnimationFrame(loop);
    }
    loop(0);
    return () => {
      cancelAnimationFrame(next); window.removeEventListener('resize', size); mode.disconnect(); rest.stop();
      controls.dispose(); composer.passes.forEach(p => p.dispose && p.dispose()); composer.dispose(); soft.dispose(); sum.dispose(); sheet.dispose(); ink3.dispose();
      scene.traverse(x => { if (x.geometry) x.geometry.dispose(); if (x.material) x.material.dispose(); });
      renderer.dispose(); renderer.forceContextLoss();
    };
  }
  return {show, close};
})();
