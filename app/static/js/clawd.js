/* Clawd — the little pixel friend who lives in the clipper.
 *
 * An original pixel rendition drawn for this app. Each frame is painted on a
 * tiny canvas (one canvas pixel = one art pixel) and scaled up by CSS with
 * image-rendering: pixelated, so he stays crisp at any size.
 *
 *   <div class="clawd-stage" data-clawd="wander" data-clawd-scale="4"></div>
 *
 * data-clawd: "wander" (walks and hops about), "idle" (stays put, reacts),
 *             "track" (stands on a progress track, see Clawd.trackTo)
 * Pages talk to him with   Clawd.emit('cheer' | 'wave' | 'dizzy' | 'think' |
 *   'work' | 'rest' | 'surprise' | 'love' | 'sad' | 'say', {text, prop})
 *
 * Reduced motion: he stays still (no walking, hopping, blinking or confetti)
 * but still answers clicks with a speech bubble.
 */
(function () {
  'use strict';

  var REDUCED = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

  var COLORS = {
    o: '#D97757',   // body
    l: '#F0A585',   // highlight
    d: '#B4573A',   // shade
    k: '#2B2118',   // eyes, ink
    p: '#F5A3A0',   // cheeks
    w: '#FFFBF2',   // paper
    g: '#B8AC99',   // paper lines
    y: '#F2B33D',   // yellow
    b: '#4E7FB8',   // blue
    B: '#3A6396',   // dark blue
    r: '#D2495B',   // red
    n: '#9A6A45',   // cardboard
    N: '#7A5033',   // dark cardboard
    t: '#9ED8D0',   // lens
    s: '#FFFFFF',   // shine
    x: '#2B2118'    // outline
  };

  var W = 24, H = 21;      // canvas, in art pixels
  var BX = 3, BY = 9;      // where the 18 x 10 body starts

  // ---- props: drawn over the body, relative to the body's top-left --------
  var PROPS = {
    paper: { at: [5, 3], rows: [
      'wwwwwwww',
      'wkkkkwgw',
      'wwwwwwww',
      'wggwgggw',
      'wggwgggw',
      'wwwwwwww'] },
    box: { at: [4, 3], rows: [
      'NnnnNnnnnN',
      'nnnnynnnnn',
      'nnnnynnnnn',
      'NnnnynnnnN',
      'NNNNNNNNNN'] },
    lens: { at: [12, 1], rows: [
      '.kkk..',
      'ktsxk.',
      'kttxk.',
      '.kkkk.',
      '....kk',
      '.....k'] },
    pencil: { at: [13, 2], rows: [
      '....y',
      '...yy',
      '..yy.',
      '.yy..',
      'wk...'] },
    flag: { at: [16, -6], rows: [
      'krrrr',
      'krrrr',
      'krr..',
      'k....',
      'k....',
      'k....',
      'k....'] }
  };
  var HATS = {
    cap: { at: [2, -2], rows: [
      '..bbbbbbbbbb...',
      '.bbbbbbbbbbbBBB'] },
    party: { at: [7, -5], rows: [
      '..y..',
      '.ryr.',
      '.yry.',
      'ryryr',
      'yryry'] },
    crown: { at: [5, -3], rows: [
      'y..y..y.',
      'yyyyyyyy',
      'yryyyryy'] }
  };

  // ---- one frame ----------------------------------------------------------
  function frame(o) {
    var g = [], x, y, r, c;
    for (y = 0; y < H; y++) { g.push(new Array(W).fill(null)); }
    var dy = o.dy || 0, y0 = BY + dy;
    function px(cx, cy, col) {
      cx = BX + cx; cy = y0 + cy;
      if (cx >= 0 && cx < W && cy >= 0 && cy < H) { g[cy][cx] = col; }
    }
    // body
    for (r = 0; r < 8; r++) { for (c = 3; c <= 14; c++) { px(c, r, 'o'); } }
    for (r = 1; r < 8; r++) { px(14, r, 'd'); }
    for (c = 3; c <= 14; c++) { px(c, 7, 'd'); }
    px(4, 0, 'l'); px(5, 0, 'l'); px(6, 0, 'l'); px(3, 1, 'l');
    // arms
    var arms = o.arms || 'down';
    var left = { down: [4, 5], up: [1, 2], high: [-1, 0], out: [3, 4] }[arms === 'wave1' || arms === 'wave2' ? 'down' : arms] || [4, 5];
    var right = { down: [4, 5], up: [1, 2], high: [-1, 0], out: [3, 4], wave1: [1, 2], wave2: [-1, 0] }[arms] || [4, 5];
    [1, 2].forEach(function (ax) { px(ax, left[0], 'o'); px(ax, left[1], ax === 1 ? 'o' : 'd'); });
    [15, 16].forEach(function (ax) { px(ax, right[0], 'o'); px(ax, right[1], 'd'); });
    if (arms === 'high') { px(2, 1, 'o'); px(15, 1, 'o'); }
    if (arms === 'wave2') { px(15, 1, 'o'); }
    // legs
    var legs = o.legs || 'stand';
    var all = [4, 6, 11, 13];
    var long = { stand: all, walkA: [4, 11], walkB: [6, 13], crouch: [], tuck: [] }[legs] || all;
    all.forEach(function (lx) {
      px(lx, 8, 'o');
      if (long.indexOf(lx) >= 0) { px(lx, 9, 'd'); }
    });
    // face
    var e = o.eyes || 'open';
    var ex = e === 'left' ? -1 : e === 'right' ? 1 : 0;
    var ey = e === 'up' ? -1 : 0;
    if (e === 'blink' || e === 'sleep' || e === 'sad') {
      px(4, 3, 'k'); px(5, 3, 'k'); px(12, 3, 'k'); px(13, 3, 'k');
    } else if (e === 'happy') {
      px(5, 2, 'k'); px(12, 2, 'k'); px(4, 3, 'k'); px(6, 3, 'k'); px(11, 3, 'k'); px(13, 3, 'k');
      px(5, 3, 'o'); px(12, 3, 'o');
    } else if (e === 'dizzy') {
      px(5, 2, 'k'); px(12, 3, 'k'); px(4, 3, 'k'); px(13, 2, 'k');
    } else if (e === 'wide') {
      px(4, 2, 'k'); px(5, 2, 'k'); px(4, 3, 'k'); px(5, 3, 'k');
      px(12, 2, 'k'); px(13, 2, 'k'); px(12, 3, 'k'); px(13, 3, 'k');
      px(4, 2, 's'); px(12, 2, 's');
    } else {
      px(5 + ex, 2 + ey, 'k'); px(5 + ex, 3 + ey, 'k');
      px(12 + ex, 2 + ey, 'k'); px(12 + ex, 3 + ey, 'k');
    }
    if (o.cheeks || e === 'happy') { px(3, 4, 'p'); px(14, 4, 'p'); }
    // props and hats
    [o.prop && PROPS[o.prop], o.hat && HATS[o.hat]].forEach(function (p) {
      if (!p) { return; }
      p.rows.forEach(function (row, ry) {
        for (var rx = 0; rx < row.length; rx++) {
          var ch = row[rx];
          if (ch !== '.') { px(p.at[0] + rx, p.at[1] + ry, ch); }
        }
      });
    });
    // outline: every empty pixel touching something
    var out = [];
    for (y = 0; y < H; y++) {
      for (x = 0; x < W; x++) {
        if (g[y][x]) { continue; }
        if ((y > 0 && g[y - 1][x] && g[y - 1][x] !== 'x') ||
            (y < H - 1 && g[y + 1][x] && g[y + 1][x] !== 'x') ||
            (x > 0 && g[y][x - 1] && g[y][x - 1] !== 'x') ||
            (x < W - 1 && g[y][x + 1] && g[y][x + 1] !== 'x')) { out.push([x, y]); }
      }
    }
    out.forEach(function (p) { g[p[1]][p[0]] = 'x'; });
    return g;
  }

  function paint(ctx, g) {
    ctx.clearRect(0, 0, W, H);
    for (var y = 0; y < H; y++) {
      var row = g[y];
      for (var x = 0; x < W; x++) {
        if (row[x]) { ctx.fillStyle = COLORS[row[x]]; ctx.fillRect(x, y, 1, 1); }
      }
    }
  }

  var cache = {};
  function frameKey(o) {
    return [o.eyes, o.arms, o.legs, o.dy, o.prop, o.hat, o.cheeks ? 1 : 0].join('|');
  }

  // ---- little helpers ------------------------------------------------------
  function rand(a, b) { return a + Math.random() * (b - a); }
  function pick(list) { return list[Math.floor(Math.random() * list.length)]; }
  function sleep(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }
  function easeOut(t) { return 1 - (1 - t) * (1 - t); }
  function easeIn(t) { return t * t; }

  var TIPS = [
    'Shift+클릭으로 기사를 한 번에 여러 개 골라요!',
    '목차는 끌어다 놓아서 순서를 바꿀 수 있어요.',
    '오늘도 깔끔한 클리핑, 제가 도와드릴게요!',
    '브라우저를 닫아도 저는 트레이에서 일하고 있어요.',
    '저를 끌어서 옮겨 보세요. 살살요!',
    '자동 클리핑은 설정에서 켤 수 있어요.',
    '폴짝! 오늘 뉴스는 어떤 게 있을까요?',
    'Ctrl+클릭으로 하나씩 골라 담을 수 있어요.'
  ];

  var all = [];

  // ---- the character -------------------------------------------------------
  function Clawd(host, opts) {
    opts = opts || {};
    this.host = host;
    this.mode = opts.mode || host.getAttribute('data-clawd') || 'idle';
    this.scale = parseInt(opts.scale || host.getAttribute('data-clawd-scale') || '4', 10);
    var tips = host.getAttribute('data-clawd-tips');
    this.tips = opts.tips || (tips ? tips.split('|') : TIPS);
    this.pose = { eyes: 'open', arms: 'down', legs: 'stand', dy: 0, prop: null, hat: opts.hat || host.getAttribute('data-clawd-hat') || null, cheeks: false };
    this.x = 0; this.alt = 0; this.dir = 1;
    this.busy = 0; this.asleep = false; this.alive = true; this.dragging = false;
    this.lastActivity = Date.now();
    this._build();
    var start = host.getAttribute('data-clawd-x');
    this.x = start != null ? this.maxX() * parseFloat(start) : this.maxX() / 2;
    this.render();
    all.push(this);
    if (!REDUCED) {
      this._blinkLoop();
      if (this.mode === 'wander') { this._brain(); }
    }
  }

  Clawd.prototype._build = function () {
    var el = document.createElement('div');
    el.className = 'clawd';
    el.setAttribute('aria-hidden', 'true');
    el.style.setProperty('--clawd-scale', this.scale);
    var shadow = document.createElement('div');
    shadow.className = 'clawd-shadow';
    var canvas = document.createElement('canvas');
    canvas.width = W; canvas.height = H;
    canvas.className = 'clawd-canvas';
    canvas.style.width = (W * this.scale) + 'px';
    canvas.style.height = (H * this.scale) + 'px';
    var bubble = document.createElement('div');
    bubble.className = 'clawd-bubble';
    el.appendChild(shadow); el.appendChild(canvas); el.appendChild(bubble);
    this.host.appendChild(el);
    this.el = el; this.canvas = canvas; this.ctx = canvas.getContext('2d');
    this.shadow = shadow; this.bubble = bubble;
    this.ctx.imageSmoothingEnabled = false;

    var self = this;
    // Click: a hop and a tip. Five quick clicks: dizzy. Drag: pick him up.
    var down = null;
    el.addEventListener('pointerdown', function (ev) {
      if (ev.button !== 0) { return; }
      down = { x: ev.clientX, y: ev.clientY, t: Date.now(), id: ev.pointerId };
      ev.preventDefault();
    });
    window.addEventListener('pointermove', function (ev) {
      self.lastActivity = Date.now();
      if (down && !self.dragging && Math.hypot(ev.clientX - down.x, ev.clientY - down.y) > 6) {
        self._grab(ev);
      }
      if (self.dragging) { self._dragTo(ev); }
      else { self._lookAt(ev); }
    }, { passive: true });
    window.addEventListener('pointerup', function () {
      if (!down) { return; }
      down = null;
      if (self.dragging) { self._drop(); } else { self.poke(); }
    });
    window.addEventListener('keydown', function () { self.lastActivity = Date.now(); });
  };

  Clawd.prototype.maxX = function () {
    return Math.max(0, this.host.clientWidth - W * this.scale);
  };

  Clawd.prototype.set = function (patch) {
    for (var k in patch) { if (Object.prototype.hasOwnProperty.call(patch, k)) { this.pose[k] = patch[k]; } }
    this.render();
  };

  Clawd.prototype.render = function () {
    var key = frameKey(this.pose);
    var g = cache[key] || (cache[key] = frame(this.pose));
    paint(this.ctx, g);
    var s = this.scale;
    // Snap to the art-pixel grid so he never sits between pixels.
    var x = Math.round(this.x / s) * s;
    var y = Math.round(this.alt / s) * s;
    this.el.style.transform = 'translate(' + x + 'px,' + (-y) + 'px)';
    this.canvas.style.transform = this.dir < 0 ? 'scaleX(-1)' : '';
    var lift = Math.min(1, this.alt / (14 * s));
    this.shadow.style.transform = 'translate(0,' + y + 'px) scaleX(' + (1 - lift * 0.45).toFixed(2) + ')';
    this.shadow.style.opacity = (0.32 - lift * 0.18).toFixed(2);
  };

  // ---- primitives ---------------------------------------------------------
  Clawd.prototype._tween = function (ms, step) {
    var self = this;
    return new Promise(function (res) {
      var t0 = performance.now();
      function tick(now) {
        if (!self.alive) { return res(); }
        var t = Math.min(1, (now - t0) / ms);
        step(t);
        self.render();
        if (t < 1) { requestAnimationFrame(tick); } else { res(); }
      }
      requestAnimationFrame(tick);
    });
  };

  Clawd.prototype.face = function (dx) {
    if (dx) { this.dir = dx < 0 ? -1 : 1; }
  };

  Clawd.prototype.walkTo = function (x, speed) {
    if (REDUCED) { this.x = x; this.render(); return Promise.resolve(); }
    var self = this, from = this.x, dist = Math.abs(x - from);
    if (dist < 2) { return Promise.resolve(); }
    speed = speed || 38 * this.scale / 4;     // CSS px per second
    this.face(x - from);
    var ms = dist / speed * 1000, step = 0;
    return this._tween(ms, function (t) {
      self.x = from + (x - from) * t;
      var s = Math.floor(t * ms / 130);
      if (s !== step) { step = s; }
      self.pose.legs = step % 2 ? 'walkA' : 'walkB';
      self.alt = step % 4 === 1 ? self.scale * 0.5 : 0;
    }).then(function () { self.alt = 0; self.set({ legs: 'stand' }); });
  };

  Clawd.prototype.hop = function (height, dist) {
    if (REDUCED) { this.x += dist || 0; this.render(); return Promise.resolve(); }
    var self = this, s = this.scale;
    height = (height || 7) * s;
    dist = dist || 0;
    if (dist) { this.face(dist); }
    var from = this.x, big = height > 9 * s;
    this.set({ legs: 'crouch', dy: 1, arms: big ? 'out' : this.pose.arms });
    return sleep(70).then(function () {
      self.set({ legs: 'tuck', dy: 0, arms: big ? 'high' : 'up' });
      var air = 150 + height / s * 9;
      return self._tween(air, function (t) {
        self.x = from + dist * t;
        self.alt = t < 0.5 ? height * easeOut(t * 2) : height * (1 - easeIn((t - 0.5) * 2));
      });
    }).then(function () {
      self.alt = 0;
      self.set({ legs: 'crouch', dy: 1, arms: 'out' });
      self._puff();
      return sleep(80);
    }).then(function () { self.set({ legs: 'stand', dy: 0, arms: 'down' }); });
  };

  // 폴짝폴짝 — hop along to x
  Clawd.prototype.hopTo = function (x) {
    var self = this, s = this.scale;
    var hops = Math.max(1, Math.round(Math.abs(x - this.x) / (9 * s)));
    var each = (x - this.x) / hops, chain = Promise.resolve();
    for (var i = 0; i < hops; i++) {
      chain = chain.then(function () { return self.hop(rand(4, 7), each); }).then(function () { return sleep(40); });
    }
    return chain;
  };

  Clawd.prototype.say = function (text, ms) {
    var b = this.bubble, self = this;
    clearTimeout(this._sayTimer);
    clearInterval(this._typeTimer);
    b.textContent = '';
    b.classList.add('is-on');
    if (REDUCED) { b.textContent = text; }
    else {
      var i = 0;
      this._typeTimer = setInterval(function () {
        i += 1;
        b.textContent = text.slice(0, i);
        if (i >= text.length) { clearInterval(self._typeTimer); }
      }, 28);
    }
    this._sayTimer = setTimeout(function () { b.classList.remove('is-on'); }, ms || 3200);
  };

  Clawd.prototype.hush = function () {
    clearTimeout(this._sayTimer); clearInterval(this._typeTimer);
    this.bubble.classList.remove('is-on');
  };

  // ---- effects -------------------------------------------------------------
  Clawd.prototype._spawn = function (cls, x, y) {
    var p = document.createElement('i');
    p.className = cls;
    p.style.left = x + 'px'; p.style.top = y + 'px';
    this.el.appendChild(p);
    return p;
  };

  Clawd.prototype._puff = function () {
    if (REDUCED || !this.el.animate) { return; }
    var s = this.scale, self = this;
    [-1, 1].forEach(function (side) {
      var p = self._spawn('clawd-dust', (W * s) / 2 + side * 7 * s, (BY + 9) * s);
      p.animate([{ transform: 'translate(0,0)', opacity: 0.8 },
                 { transform: 'translate(' + (side * 3 * s) + 'px,' + (-2 * s) + 'px)', opacity: 0 }],
                { duration: 320, easing: 'steps(4)' }).onfinish = function () { p.remove(); };
    });
  };

  Clawd.prototype.confetti = function (n) {
    if (REDUCED || !this.el.animate) { return; }
    var s = this.scale, colors = ['#D97757', '#F2B33D', '#4E7FB8', '#5FA05A', '#D2495B', '#8D6CC0'];
    for (var i = 0; i < (n || 22); i++) {
      var p = this._spawn('clawd-confetti', (W * s) / 2, (BY + 2) * s);
      p.style.background = pick(colors);
      var dx = rand(-90, 90) * s / 4, up = rand(50, 110) * s / 4, fall = rand(30, 70) * s / 4;
      p.animate([
        { transform: 'translate(0,0) rotate(0deg)', opacity: 1 },
        { transform: 'translate(' + dx * 0.6 + 'px,' + (-up) + 'px) rotate(180deg)', opacity: 1, offset: 0.45 },
        { transform: 'translate(' + dx + 'px,' + fall + 'px) rotate(360deg)', opacity: 0 }
      ], { duration: rand(900, 1400), easing: 'steps(14)' }).onfinish = (function (el) { return function () { el.remove(); }; })(p);
    }
  };

  Clawd.prototype._icon = function (cls, text, ms) {
    var s = this.scale, p = this._spawn('clawd-icon ' + cls, (W * s) / 2, (BY - 6) * s);
    p.textContent = text;
    setTimeout(function () { p.remove(); }, ms || 1400);
    return p;
  };

  // ---- moods -----------------------------------------------------------------
  Clawd.prototype.react = function (kind, data) {
    data = data || {};
    var self = this;
    this.wake();
    this.lastActivity = Date.now();
    this.busy += 1;
    var done = function () { self.busy = Math.max(0, self.busy - 1); };
    var p;
    switch (kind) {
      case 'cheer':
        this.set({ eyes: 'happy', cheeks: true });
        this.confetti(data.big ? 36 : 22);
        p = this.hop(12, 0).then(function () { return self.hop(8, 0); })
          .then(function () { self.set({ arms: 'high' }); return sleep(500); })
          .then(function () { self.set({ arms: 'down', eyes: 'open', cheeks: false }); });
        if (data.text) { this.say(data.text, data.ms || 3600); }
        break;
      case 'wave':
        p = [0, 1, 2, 3, 4, 5].reduce(function (ch, i) {
          return ch.then(function () { self.set({ arms: i % 2 ? 'wave2' : 'wave1' }); return sleep(REDUCED ? 0 : 160); });
        }, Promise.resolve()).then(function () { self.set({ arms: 'down' }); });
        if (data.text) { this.say(data.text, data.ms); }
        break;
      case 'dizzy':
        this.set({ eyes: 'dizzy' });
        this._icon('is-stars', '✦ ✧ ✦', 1500);
        p = sleep(1500).then(function () { self.set({ eyes: 'open' }); });
        if (data.text) { this.say(data.text, data.ms || 4200); }
        break;
      case 'sad':
        this.set({ eyes: 'sad' });
        this._icon('is-drop', '', 1600);
        p = sleep(1700).then(function () { self.set({ eyes: 'open' }); });
        if (data.text) { this.say(data.text, data.ms || 4200); }
        break;
      case 'surprise':
        this.set({ eyes: 'wide' });
        this._icon('is-bang', '!', 900);
        p = this.hop(5, 0).then(function () { return sleep(500); }).then(function () { self.set({ eyes: 'open' }); });
        if (data.text) { this.say(data.text, data.ms); }
        break;
      case 'love':
        this.set({ eyes: 'happy', cheeks: true });
        this._icon('is-heart', '♥', 1300);
        p = sleep(1300).then(function () { self.set({ eyes: 'open', cheeks: false }); });
        if (data.text) { this.say(data.text, data.ms); }
        break;
      case 'think':
        this.set({ eyes: 'up', prop: data.prop || null });
        this._icon('is-think', '?', 1200);
        p = sleep(1200).then(function () { self.set({ eyes: 'open' }); });
        if (data.text) { this.say(data.text, data.ms); }
        break;
      case 'work':           // carry something while a job runs
        this.set({ prop: data.prop || 'paper', hat: data.hat || this.pose.hat });
        if (data.text) { this.say(data.text, data.ms); }
        p = this.hop(5, 0);
        break;
      case 'rest':
        this.set({ prop: null, eyes: 'open', arms: 'down' });
        p = Promise.resolve();
        break;
      case 'say':
        if (data.text) { this.say(data.text, data.ms); }
        p = this.hop(4, 0);
        break;
      case 'hop':            // a small hop, skipped while he is busy with something else
        p = this.busy > 1 || this.dragging ? Promise.resolve() : this.hop(data.height || 5, 0);
        if (data.text) { this.say(data.text, data.ms || 2200); }
        break;
      default:
        p = Promise.resolve();
    }
    return p.then(done, done);
  };

  Clawd.prototype.poke = function () {
    var now = Date.now(), self = this;
    this._pokes = (this._pokes || []).filter(function (t) { return now - t < 2200; });
    this._pokes.push(now);
    if (this.asleep) { this.wake(); this.react('surprise', { text: '앗, 깜빡 졸았어요!' }); return; }
    if (this._pokes.length >= 5) { this._pokes = []; this.react('dizzy', { text: '어지러워요…' }); return; }
    if (this.busy) { return; }
    this.busy += 1;
    this.say(pick(this.tips), 3600);
    this.hop(10, 0).then(function () { self.busy -= 1; }, function () { self.busy -= 1; });
  };

  Clawd.prototype._lookAt = function (ev) {
    if (this.busy || this.asleep || this.dragging || REDUCED) { return; }
    if (this.pose.legs !== 'stand' || this.pose.eyes === 'blink') { return; }
    var r = this.canvas.getBoundingClientRect();
    var cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    var dx = ev.clientX - cx, dy = ev.clientY - cy;
    var eyes = 'open';
    if (Math.abs(dx) < 420 && Math.abs(dy) < 320) {
      if (dy < -90 && Math.abs(dx) < 120) { eyes = 'up'; }
      else if (dx < -36) { eyes = this.dir < 0 ? 'right' : 'left'; }
      else if (dx > 36) { eyes = this.dir < 0 ? 'left' : 'right'; }
    }
    if (eyes !== this.pose.eyes) { this.set({ eyes: eyes }); }
  };

  Clawd.prototype._grab = function (ev) {
    if (REDUCED) { return; }
    this.dragging = true;
    this.wake();
    this.hush();
    this.el.classList.add('is-held');
    this.set({ legs: 'tuck', arms: 'high', eyes: 'wide' });
    this._grabOffset = W * this.scale / 2;
    this._dragTo(ev);
  };

  Clawd.prototype._dragTo = function (ev) {
    var r = this.host.getBoundingClientRect();
    var x = ev.clientX - r.left - this._grabOffset;
    this.x = Math.max(0, Math.min(this.maxX(), x));
    var sky = parseInt(this.host.getAttribute('data-clawd-sky') || '180', 10);
    this.alt = Math.max(0, Math.min(sky, r.bottom - ev.clientY - (BY + 2) * this.scale));
    this.render();
  };

  Clawd.prototype._drop = function () {
    var self = this, h = this.alt;
    this.dragging = false;
    this.el.classList.remove('is-held');
    this.busy += 1;
    var fall = Math.max(160, Math.sqrt(h) * 34);
    this._tween(fall, function (t) { self.alt = h * (1 - easeIn(t)); })
      .then(function () {
        self.alt = 0;
        self.set({ legs: 'crouch', dy: 1, arms: 'out', eyes: 'blink' });
        self._puff();
        return sleep(140);
      })
      .then(function () { return h > 40 ? self.hop(4, 0) : null; })
      .then(function () {
        self.set({ legs: 'stand', dy: 0, arms: 'down', eyes: 'open' });
        self.say(h > 120 ? '휴~ 높았어요!' : '여기가 좋겠어요.', 2000);
        self.busy -= 1;
      });
  };

  Clawd.prototype.sleepNow = function () {
    if (this.asleep || REDUCED) { return; }
    this.asleep = true;
    this.set({ eyes: 'sleep', arms: 'down', legs: 'crouch', dy: 1 });
    this.el.classList.add('is-asleep');
  };

  Clawd.prototype.wake = function () {
    if (!this.asleep) { return; }
    this.asleep = false;
    this.el.classList.remove('is-asleep');
    this.set({ eyes: 'open', legs: 'stand', dy: 0 });
  };

  Clawd.prototype._blinkLoop = function () {
    var self = this;
    (function loop() {
      if (!self.alive) { return; }
      setTimeout(function () {
        if (!self.asleep && !self.busy && !self.dragging && self.pose.eyes === 'open' && !document.hidden) {
          self.set({ eyes: 'blink' });
          setTimeout(function () { if (self.pose.eyes === 'blink') { self.set({ eyes: 'open' }); } }, 130);
        }
        loop();
      }, rand(2200, 5200));
    })();
  };

  // Where to wander, and how: walk, hop along, look around, nap.
  Clawd.prototype._brain = function () {
    var self = this;
    (async function () {
      await sleep(rand(600, 1400));
      while (self.alive) {
        if (document.hidden || self.busy || self.dragging) { await sleep(500); continue; }
        if (Date.now() - self.lastActivity > 45000) {
          self.sleepNow();
          while (self.asleep && self.alive) { await sleep(600); if (Date.now() - self.lastActivity < 1500) { self.wake(); } }
          continue;
        }
        var r = Math.random(), max = self.maxX();
        var target = Math.max(0, Math.min(max, self.x + rand(-0.45, 0.45) * max));
        if (r < 0.32) { await self.walkTo(target); }
        else if (r < 0.62) { await self.hopTo(target); }
        else if (r < 0.72) { await self.hop(6, 0); await sleep(60); await self.hop(6, 0); }
        else if (r < 0.82) {
          self.set({ eyes: 'left' }); await sleep(500);
          self.set({ eyes: 'right' }); await sleep(500);
          self.set({ eyes: 'open' });
        } else if (r < 0.88) { await self.react('wave'); }
        else { await sleep(rand(1200, 2600)); }
        await sleep(rand(700, 2100));
      }
    })();
  };

  // Progress tracks: stand at `fraction` (0–1) of the host's width.
  Clawd.prototype.trackTo = function (fraction) {
    var x = this.maxX() * Math.max(0, Math.min(1, fraction));
    if (Math.abs(x - this.x) < 2) { return Promise.resolve(); }
    var self = this;
    if (this._tracking) { this._next = x; return this._tracking; }
    this._tracking = (Math.abs(x - this.x) > 12 * this.scale ? this.hopTo(x) : this.walkTo(x, 60))
      .then(function () {
        self._tracking = null;
        if (self._next != null) { var n = self._next; self._next = null; return self.trackTo(n / (self.maxX() || 1)); }
      });
    return this._tracking;
  };

  Clawd.prototype.destroy = function () {
    this.alive = false;
    this.el.remove();
    all.splice(all.indexOf(this), 1);
  };

  // ---- page-wide -------------------------------------------------------------
  Clawd.all = all;
  Clawd.REDUCED = REDUCED;
  Clawd.frame = frame;          // for tests / the sprite sheet
  Clawd.size = { w: W, h: H };
  Clawd.primary = function () {
    return all.filter(function (c) { return c.host.hasAttribute('data-clawd-primary'); })[0] || all[0] || null;
  };
  Clawd.emit = function (kind, data) {
    document.dispatchEvent(new CustomEvent('clawd', { detail: { kind: kind, data: data || {} } }));
  };
  document.addEventListener('clawd', function (ev) {
    var c = Clawd.primary();
    if (c && ev.detail) { c.react(ev.detail.kind, ev.detail.data); }
  });

  function boot(root) {
    (root || document).querySelectorAll('[data-clawd]').forEach(function (host) {
      if (!host._clawd) { host._clawd = new Clawd(host); }
    });
  }
  Clawd.boot = boot;
  // Paint one still frame onto any canvas (splash, dialogs).
  Clawd.paint = function (canvas, pose) {
    canvas.width = W; canvas.height = H;
    var ctx = canvas.getContext('2d');
    ctx.imageSmoothingEnabled = false;
    paint(ctx, frame(pose || {}));
  };

  // ---- pixel icons -----------------------------------------------------------
  // '#' takes the text colour, the letters are fixed palette colours.
  var ICON_COLORS = { o: 'var(--clay)', y: 'var(--sun)', g: 'var(--leaf)', b: 'var(--sky)', r: 'var(--berry)', w: '#fff', k: 'var(--ink)' };
  var ICONS = {
    window:   ['#########', '#########', '#.......#', '#.......#', '#.......#', '#########'],
    key:      ['.###.....', '#...#....', '#...#####', '#...#.#.#', '.###.....'],
    case:     ['...###...', '...#.#...', '#########', '#.......#', '####.####', '#.......#', '#########'],
    bars:     ['.......##', '.......##', '....##.##', '....##.##', '.##.##.##', '.##.##.##', '#########'],
    trend:    ['.....####', '.......##', '......#.#', '.....#...', '#...#....', '.#.#.....', '..#......'],
    factory:  ['.......##', '.......##', '#..#...##', '##.##.###', '#########', '#.#.#.#.#', '#########'],
    doc:      ['#####...', '#...##..', '#.#..##.', '#......#', '#.####.#', '#......#', '#.####.#', '#......#', '########'],
    check:    ['........#', '.......##', '#.....##.', '##...##..', '.##.##...', '..###....', '...#.....'],
    cross:    ['#.....#', '##...##', '.##.##.', '..###..', '.##.##.', '##...##', '#.....#'],
    star:     ['....#....', '...###...', '#########', '.#######.', '..#####..', '.###.###.', '.##...##.', '.#.....#.'],
    download: ['...###...', '...###...', '...###...', '#########', '.#######.', '..#####..', '...###...', '....#....', '.........', '#########'],
    upload:   ['....#....', '...###...', '..#####..', '.#######.', '#########', '...###...', '...###...', '...###...', '.........', '#########'],
    gear:     ['....#....', '.#.###.#.', '..#####..', '.##...##.', '###...###', '.##...##.', '..#####..', '.#.###.#.', '....#....'],
    heart:    ['.##...##.', '####.####', '#########', '#########', '.#######.', '..#####..', '...###...', '....#....'],
    clock:    ['..#####..', '.#.....#.', '#...#...#', '#...#...#', '#...###.#', '#.......#', '#.......#', '.#.....#.', '..#####..'],
    robot:    ['....#....', '....#....', '#########', '#.......#', '#.##.##.#', '#.......#', '#..###..#', '#########'],
    lock:     ['..#####..', '.#.....#.', '.#.....#.', '#########', '####.####', '####.####', '####.####', '#########'],
    play:     ['#....', '##...', '###..', '####.', '###..', '##...', '#....'],
    back:     ['....#', '...##', '..###', '.####', '..###', '...##', '....#'],
    paper:    ['#########', '#.###...#', '#.......#', '#.##.##.#', '#.......#', '#.##.##.#', '#########'],
    calendar: ['.#.....#.', '#########', '#########', '#.......#', '#.#.#.#.#', '#.......#', '#.#.#.#.#', '#########'],
    folder:   ['####.....', '#########', '#.......#', '#.......#', '#.......#', '#.......#', '#########'],
    refresh:  ['..####.#.', '.#....##.', '#....###.', '#........', '#.......#', '........#', '.###....#', '.##....#.', '.#.####..'],
    box:      ['.#######.', '#...#...#', '#########', '#...#...#', '#...#...#', '#.......#', '#.......#', '#########'],
    eye:      ['..#####..', '.#..#..#.', '#..###..#', '.#..#..#.', '..#####..'],
    person:   ['...###...', '..#####..', '..#####..', '...###...', '.........', '.#######.', '#########', '#########'],
    flag:     ['######.', '#####..', '######.', '#......', '#......', '#......', '#......'],
    open:     ['...#####', '......##', '.....#.#', '....#..#', '...#....', '#.#....#', '#......#', '########'],
    grip:     ['#.#', '...', '#.#', '...', '#.#', '...', '#.#'],
    info:     ['.#.', '...', '##.', '.#.', '.#.', '.#.', '###'],
    warn:     ['....#....', '...###...', '...#.#...', '..##.##..', '..##.##..', '.#######.', '.###.###.', '#########'],
    trash:    ['..#####..', '#########', '.........', '.#.#.#.#.', '.#.#.#.#.', '.#.#.#.#.', '.#.#.#.#.', '..#####..'],
    sparkle:  ['...#...', '...#...', '..###..', '#######', '..###..', '...#...', '...#...']
  };
  var PixelIcons = {
    names: Object.keys(ICONS),
    svg: function (name, scale) {
      var rows = ICONS[name];
      if (!rows) { return ''; }
      var s = scale || 2, h = rows.length, w = rows[0].length, out = [];
      rows.forEach(function (row, y) {
        var x = 0;
        while (x < w) {
          var ch = row.charAt(x);
          if (ch === '.') { x += 1; continue; }
          var x0 = x;
          while (x < w && row.charAt(x) === ch) { x += 1; }
          out.push('<rect x="' + x0 + '" y="' + y + '" width="' + (x - x0) + '" height="1"' +
                   (ch === '#' ? ' fill="currentColor"' : ' style="fill:' + ICON_COLORS[ch] + '"') + '/>');
        }
      });
      return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + w + ' ' + h + '" width="' + (w * s) +
             '" height="' + (h * s) + '" shape-rendering="crispEdges" aria-hidden="true" focusable="false">' +
             out.join('') + '</svg>';
    },
    render: function (root) {
      (root || document).querySelectorAll('[data-pxi]').forEach(function (el) {
        if (el.getAttribute('data-pxi-done') === el.getAttribute('data-pxi')) { return; }
        el.innerHTML = PixelIcons.svg(el.getAttribute('data-pxi'), parseInt(el.getAttribute('data-s') || '2', 10));
        el.setAttribute('data-pxi-done', el.getAttribute('data-pxi'));
        el.classList.add('pxi');
        el.setAttribute('aria-hidden', 'true');
      });
    }
  };

  window.Clawd = Clawd;
  window.PixelIcons = PixelIcons;
  // Scripts load at the end of <body>, so the hosts are already parsed: start
  // now (pages call Clawd.primary() straight away) and again once the rest is in.
  function bootAll() { PixelIcons.render(); boot(); }
  bootAll();
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', bootAll); }

  // Keep him on stage when the window is resized.
  window.addEventListener('resize', function () {
    all.forEach(function (c) { c.x = Math.min(c.x, c.maxX()); c.render(); });
  });
})();
