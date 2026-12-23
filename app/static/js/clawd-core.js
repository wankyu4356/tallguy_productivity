/* How Clawd is drawn, how he moves and what he says.
 *
 * The same three things as app/clawd/art.py, actor.py and voice.py do for the
 * Clawd on the desktop, from the same files (clawd-art.js, clawd-acts.js,
 * clawd-lines.js); the steps of an act are explained in actor.py.
 * tests/test_clawd.py runs both and compares them. Needs no page.
 */
(function (root) {
  'use strict';

  const ART = root.CLAWD_ART, PLAYS = root.CLAWD_ACTS, BOOK = root.CLAWD_LINES;
  const W = 76, H = 52;                 // the grid of one frame, in art pixels
  const BODY_W = 18, BODY_H = 10;
  const BX = 29, BY = 38;               // where his body starts in it
  const CROP = [26, 29, 24, 21];        // just him: for dialogs and icons
  const ALPHA = '123';                  // see-through letters
  const OUTLINE = 'x';

  const NEUTRAL = {
    eyes: 'open', mouth: null, cheeks: false, arms: 'down', legs: 'stand',
    dy: 0, sq: 0, lean: 0, rot: 0, back: false, hide: false,
    prop: null, prop2: null, px: 0, py: 0, hat: null, wear: null, bite: 0,
    ox: 0, oy: 0, clip: null, kx: 1, ky: 1, gone: 0, wipe: 0, items: [], flip: false
  };

  // ---- drawing (art.py) ------------------------------------------------------
  // Cells are kept in a Map: one number for a place, a palette letter for each.
  const ROW = 512;
  const at = (x, y) => (y + 128) * ROW + x + 128;
  const xOf = (k) => (k & (ROW - 1)) - 128;
  const yOf = (k) => (k >> 9) - 128;
  const mod = (a, n) => ((a % n) + n) % n;
  const near = (v) => Math.floor(v + 0.5);

  const GROUPS = {};
  Object.keys(ART.hats).forEach((n) => { GROUPS['hat-' + n] = ART.hats[n]; });
  Object.assign(GROUPS, ART.props, ART.items, ART.signs, ART.puffs);

  const framesOf = (s) => s.frames || [s.rows];

  function cellsOf(rows, x0 = 0, y0 = 0) {
    const out = new Map();
    rows.forEach((row, y) => {
      for (let x = 0; x < row.length; x++) if (row[x] !== '.') out.set(at(x0 + x, y0 + y), row[x]);
    });
    return out;
  }

  function outlined(cells) {
    const out = new Map();
    for (const [k, c] of cells) {
      if (ALPHA.includes(c)) continue;
      for (const n of [k - ROW, k + ROW, k - 1, k + 1]) if (!cells.has(n)) out.set(n, OUTLINE);
    }
    for (const [k, c] of cells) out.set(k, c);
    return out;
  }

  const drawn = new Map();              // the things around him, ready to place
  function item(name, number, mirrored) {
    if (name.length === 1) return { cells: new Map([[at(0, 0), name], [at(0, 1), name]]), width: 1, back: false };
    const s = GROUPS[name], frames = framesOf(s), i = mod(number, frames.length);
    const turn = mirrored && !s.nf, id = name + '/' + i + (turn ? '/m' : '');
    if (!drawn.has(id)) {
      const rows = turn ? frames[i].map((r) => r.split('').reverse().join('')) : frames[i];
      const cells = cellsOf(rows);
      drawn.set(id, { cells: s.line === 0 ? cells : outlined(cells), width: rows[0].length, back: !!s.back });
    }
    return drawn.get(id);
  }

  const ARMS = {                        // the upper row of [left, right]
    down: [4, 4], up: [1, 1], high: [-1, -1], out: [3, 3], hold: [5, 5],
    wave1: [4, 1], wave2: [4, -1], left: [-1, 4], left1: [1, 4],
    tilt: [1, 5], tilt2: [5, 1], point: [4, 2], salute: [4, 0],
    cover: [null, null], peek: [null, null], none: [null, null]
  };
  const LONG = { stand: [0, 1, 2, 3], walkA: [0, 2], walkB: [1, 3], wide: [0, 1, 2, 3], crouch: [], tuck: [] };
  const SHIFT = {
    swingA: [-1, -1, -1, -1], swingB: [1, 1, 1, 1], wide: [-1, 0, 0, 1],
    runA: [-1, 1, -1, 1], runB: [1, -1, 1, -1], kickL: [-2, 0, 0, 0], kickR: [0, 0, 0, 2]
  };

  function body(p) {
    const c = new Map();
    const put = (v, ...places) => { for (let i = 0; i < places.length; i += 2) c.set(at(places[i], places[i + 1]), v); };
    const sq = p.sq, top = sq, half = 6 + sq, low = Math.floor(Math.max(0, sq) / 2);
    const left = 9 - half, right = 8 + half;
    for (let y = top; y < 8; y++) for (let x = left; x <= right; x++) put('o', x, y);
    for (let y = top + 1; y < 8; y++) put('d', right, y);
    for (let x = left; x <= right; x++) put('d', x, 7);
    put('l', left + 1, top, left + 2, top, left + 3, top, left, top + 1);

    let [a, b] = ARMS[p.arms] || ARMS.down;
    if (a !== null) {
      a += low;
      put('o', left - 2, a, left - 1, a, left - 2, a + 1);
      put('d', left - 1, a + 1);
      if (a <= top - 1) put('o', left - 1, a + 2);
    }
    if (b !== null) {
      b += low;
      put('o', right + 1, b, right + 2, b);
      put('d', right + 1, b + 1, right + 2, b + 1);
      if (b <= top - 1) put('o', right + 1, b + 2);
      if (p.arms === 'point') { put('o', right + 3, b, right + 4, b); put('d', right + 3, b + 1); }
    }

    const feet = [left + 1, left + 3, right - 3, right - 1];
    if (p.legs === 'sit') {
      put('d', left + 1, 8, left + 2, 8, right - 2, 8, right - 1, 8);
    } else {
      feet.forEach((x) => put('o', x, 8));
      const shift = SHIFT[p.legs] || [0, 0, 0, 0], kicks = p.legs === 'kickL' || p.legs === 'kickR';
      (LONG[p.legs] || [0, 1, 2, 3]).forEach((i) => put('d', feet[i] + shift[i], kicks && shift[i] ? 8 : 9));
    }
    if (!p.back) face(c, p, left, right, Math.min(top + 2, 6), Math.trunc(sq / 2));
    return c;
  }

  function face(c, p, left, right, e, spread) {
    const a = 5 - spread, b = 12 + spread, eyes = p.eyes;
    const put = (v, ...places) => { for (let i = 0; i < places.length; i += 2) c.set(at(places[i], places[i + 1]), v); };
    // Mirrored: the same for the left eye (counted from a) and the right (b).
    const dots = (v, ...places) => {
      for (let i = 0; i < places.length; i += 2) put(v, a + places[i], e + places[i + 1], b - places[i], e + places[i + 1]);
    };
    switch (eyes) {
      case 'blink': case 'sleep': dots('k', -1, 1, 0, 1); break;
      case 'happy': dots('k', 0, 0, -1, 1, 1, 1); break;
      case 'sad': dots('k', 0, 1, 0, 2, -1, 0, 0, -1); break;
      case 'cry': dots('k', -1, 1, 0, 1, 1, 1); dots('U', 0, 2, 0, 3, 0, 4); break;
      case 'angry': dots('k', 0, 1, 0, 0, -1, -1, 1, 0); break;
      case 'squint': dots('k', -1, 0, 0, 1, -1, 2); break;
      case 'dead': dots('k', -1, 0, 1, 0, 0, 1, -1, 2, 1, 2); break;
      case 'star': dots('y', 0, 0, -1, 1, 1, 1, 0, 2); dots('s', 0, 1); break;
      case 'love': dots('r', -1, 0, 1, 0, -1, 1, 0, 1, 1, 1, 0, 2); break;
      case 'tired': dots('k', -1, 0, 0, 0, 1, 0, 0, 1); break;
      case 'dizzy': put('k', a, e, a - 1, e + 1, b, e + 1, b + 1, e); break;
      case 'wide':
        [a - 1, a, b, b + 1].forEach((x) => put('k', x, e, x, e + 1));
        put('s', a - 1, e, b, e);
        break;
      case 'wink': put('k', a, e, a, e + 1, b, e, b - 1, e + 1, b + 1, e + 1); break;
      case 'none': break;
      default: {
        const dx = { left: -1, right: 1 }[eyes] || 0, dy = { up: -1, down: 1 }[eyes] || 0;
        [a, b].forEach((x) => put('k', x + dx, e + dy, x + dx, e + 1 + dy));
      }
    }
    if (p.cheeks || eyes === 'happy' || eyes === 'love') put('p', left, e + 2, right, e + 2);

    const m = e + 2;
    switch (p.mouth) {
      case 'o': put('k', 8, m, 8, m + 1, 9, m, 9, m + 1); break;
      case 'smile': put('k', 7, m, 10, m, 8, m + 1, 9, m + 1); break;
      case 'open': put('k', 7, m, 8, m, 9, m, 10, m); put('r', 8, m + 1, 9, m + 1); break;
      case 'shout':
        [7, 8, 9, 10].forEach((x) => put('k', x, m - 1, x, m));
        put('r', 8, m + 1, 9, m + 1);
        break;
      case 'flat': put('k', 8, m, 9, m); break;
      case 'cat':
        put('k', 6, m, 7, m + 1, 8, m + 1, 10, m + 1, 11, m, 9, m, 9, m + 1);
        put('o', 9, m);
        break;
      case 'tongue': put('k', 7, m, 8, m, 9, m, 10, m); put('r', 9, m + 1, 10, m + 1); break;
      case 'chew': put('k', 7, m, 8, m, 9, m, 10, m); break;
      case 'wavy': put('k', 7, m, 9, m, 8, m + 1, 10, m + 1); break;
      default:
    }

    if (p.arms === 'cover') {
      [a - 1, b - 1].forEach((x0) => {
        for (let x = 0; x < 3; x++) { put('l', x0 + x, e, x0 + x, e + 1); put('d', x0 + x, e + 2); }
      });
    } else if (p.arms === 'peek') {
      for (let x = 0; x < 3; x++) {
        put('l', a - 1 + x, e, a - 1 + x, e + 1); put('d', a - 1 + x, e + 2);
        put('l', b - 1 + x, e + 2); put('d', b - 1 + x, e + 3);
      }
    }
  }

  function wearing(c, s, dx = 0, dy = 0, number = 0, bite = 0) {
    const frames = framesOf(s), rows = frames[mod(number, frames.length)];
    const x0 = s.at[0] + dx, y0 = s.at[1] + dy, left = rows[0].length * (3 - bite);
    for (const [k, v] of cellsOf(rows)) {
      const x = xOf(k), y = yOf(k), place = at(x0 + x, y0 + y);
      if ((ALPHA.includes(v) && c.has(place)) || (bite && (x + y % 2) * 3 >= left)) continue;
      c.set(place, v);
    }
  }

  // A fixed "random" number for a pixel, the same in both programs.
  const speck = (x, y) => mod(x * 73 + y * 151 + x * y * 37, 101) / 101;

  function moved(c, to) {
    const out = new Map();
    for (const [k, v] of c) { const [x, y] = to(xOf(k), yOf(k)); out.set(at(x, y), v); }
    return out;
  }

  function himself(p) {
    let c = body(p);
    const sq = p.sq, beat = p.beat || 0;
    if (p.wear) {
      p.wear.split('+').forEach((name) => {
        const s = ART.wear[name];
        if (s.back) {
          const behind = new Map();
          wearing(behind, s, 0, Math.max(0, sq), beat);
          c = new Map([...behind, ...c]);
        } else {
          wearing(c, s, 0, Math.min(Math.max(0, sq), 4), beat);
        }
      });
    }
    if (p.prop2) wearing(c, ART.props[p.prop2], 0, 0, beat, 0);
    if (p.prop) wearing(c, ART.props[p.prop], p.px, p.py, beat, p.bite);
    if (p.hat) wearing(c, ART.hats[p.hat], 0, sq);
    if (p.lean) {
      const far = p.lean, half = Math.trunc(far / 2);
      c = moved(c, (x, y) => [x + (y <= sq + 3 ? far : y <= 6 ? half : 0), y]);
    }
    const rot = mod(p.rot, 4);          // on his side or his head, still on the floor
    if (rot) c = moved(c, [null, (x, y) => [13 - y, x - 7], (x, y) => [17 - x, 9 - y], (x, y) => [y + 4, 10 - x]][rot]);
    if (p.kx !== 1 || p.ky !== 1) c = scaled(c, p.kx, p.ky);
    return outlined(c);
  }

  // Scaled about the middle of his feet; a negative kx shows his other side.
  function scaled(c, kx, ky) {
    const out = new Map();
    if (Math.abs(kx) < 0.05 || ky < 0.05 || !c.size) return out;
    let x1 = Infinity, x2 = -Infinity, y1 = Infinity, y2 = -Infinity;
    for (const k of c.keys()) {
      const x = xOf(k), y = yOf(k);
      x1 = Math.min(x1, x); x2 = Math.max(x2, x); y1 = Math.min(y1, y); y2 = Math.max(y2, y);
    }
    const reach = Math.trunc(Math.max(Math.abs(x1 - 8.5), Math.abs(x2 - 8.5)) * Math.abs(kx)) + 2;
    for (let y = Math.trunc(9 - (9 - y1) * ky) - 1; y < y2 + 2; y++) {
      const sy = Math.round(9 - (9 - y) / ky - 0.001);
      for (let x = 9 - reach; x < 9 + reach; x++) {
        const v = c.get(at(Math.trunc((x - 8.5) / kx + 9), sy));
        if (v) out.set(at(x, y), v);
      }
    }
    return out;
  }

  // Taken by the wind from the front to the back, pixel by pixel.
  function blown(c, t) {
    const out = new Map();
    for (const [k, v] of c) {
      const x = xOf(k), y = yOf(k);
      const late = t - ((1 - (x + 2) / 22) * 0.45 + speck(x, y) * 0.25);
      if (late <= 0) out.set(k, v);
      else if (late < 0.3) out.set(at(Math.trunc(x + late * 40), Math.trunc(y - late * (10 + 24 * speck(y, x)))), v);
    }
    return out;
  }

  /* The whole scene: a Map from y * W + x to a palette letter. */
  function frame(pose) {
    const p = Object.assign({}, NEUTRAL, pose), flip = !!p.flip;
    const layers = [], before = [];
    p.items.forEach((it) => {
      const [name, number, x, y] = it.length === 4 ? it : [it[0], 0, it[1], it[2]];
      const thing = item(name, Math.trunc(number), flip), x0 = BX + Math.trunc(x);
      (thing.back ? layers : before).push([thing.cells, flip ? W - x0 - thing.width : x0, BY + Math.trunc(y)]);
    });
    if (!p.hide) {
      const ox = Math.trunc(p.ox), oy = Math.trunc(p.oy) + p.dy;
      let him = moved(himself(p), (x, y) => [x + ox, y + oy]);
      if (p.clip !== null) him = new Map([...him].filter(([k]) => yOf(k) < p.clip));
      if (p.wipe && him.size) {
        const ys = [...him.keys()].map(yOf), low = Math.max(...ys), high = Math.min(...ys);
        const line = low + 1 - p.wipe * (low - high + 1);
        him = new Map([...him].filter(([k]) => yOf(k) < line)
          .map(([k, v]) => [k, yOf(k) >= line - 1 && mod(xOf(k) + yOf(k), 2) ? 's' : v]));
      }
      if (p.gone) him = blown(him, p.gone);
      if (flip) him = moved(him, (x, y) => [W - 1 - 2 * BX - x, y]);
      layers.push([him, BX, BY]);
    }
    const grid = new Map();
    for (const [cells, x0, y0] of layers.concat(before)) {
      for (const [k, v] of cells) {
        const x = x0 + xOf(k), y = y0 + yOf(k), i = y * W + x;
        if (x >= 0 && x < W && y >= 0 && y < H && !(ALPHA.includes(v) && grid.has(i))) grid.set(i, v);
      }
    }
    return grid;
  }

  const PALETTE = {};
  Object.keys(ART.colors).forEach((c) => {
    const v = ART.colors[c].slice(1);
    PALETTE[c] = [0, 2, 4, 6].map((i) => (i < v.length ? parseInt(v.slice(i, i + 2), 16) : 255));
  });

  // Paint a frame, or the part [x, y, w, h] of it, one canvas pixel per art pixel.
  function paint(ctx, grid, part) {
    const [x0, y0, w, h] = part || [0, 0, W, H], im = ctx.createImageData(w, h);
    for (const [i, v] of grid) {
      const x = i % W - x0, y = Math.floor(i / W) - y0;
      if (x >= 0 && x < w && y >= 0 && y < h) im.data.set(PALETTE[v], (y * w + x) * 4);
    }
    ctx.putImageData(im, 0, 0);
  }

  // One of the drawings by itself (a snack, a hat), for menus.
  function paintThing(canvas, group, name) {
    const s = ART[group][name], cells = s.line === 0 ? cellsOf(framesOf(s)[0], 1, 1) : outlined(cellsOf(framesOf(s)[0], 1, 1));
    canvas.width = framesOf(s)[0][0].length + 2;
    canvas.height = framesOf(s)[0].length + 2;
    const ctx = canvas.getContext('2d'), im = ctx.createImageData(canvas.width, canvas.height);
    for (const [k, v] of cells) im.data.set(PALETTE[v], (yOf(k) * canvas.width + xOf(k)) * 4);
    ctx.putImageData(im, 0, 0);
  }

  // ---- moving (actor.py) -------------------------------------------------------
  const SPEED = { walk: 13, run: 34, slide: 34 };         // art pixels a second
  const GAIT = { walk: [130, ['walkA', 'walkB']], run: [85, ['runA', 'runB']], swing: [260, ['swingA', 'swingB']] };
  const MS = 160;
  const TELLING = ['prop', 'say', 'items', 'add', 'eyes', 'sign', 'hat'];

  class Actor {
    constructor({ still = false, random = Math.random } = {}) {
      this.random = random;
      this.still = still;               // reduced motion: poses, no movement
      this.now = 0;
      this.x = this.alt = 0;            // art pixels: along the floor, above it
      this.pose = Object.assign({}, NEUTRAL);
      this.base = { hat: null, wear: null };
      this.items = new Map();
      this.puffs = [];
      this.bits = [];                   // confetti, snow: whatever falls by itself
      this.sign = null;
      this.shake = 0;
      this.script = null;
      this.playing = '';
      this.given = null;                // what "$" stands for in an act
      this.ended = 0;
      // Set by the owner. room(forward) says how far he can go that way.
      this.speak = () => {};
      this.room = () => 1e9;
      this.leaveHeight = () => 400;
    }

    uniform(a, b) { return a + (b - a) * this.random(); }
    choice(list) { return list[Math.floor(this.random() * list.length)]; }

    get busy() { return this.script !== null; }
    get facing() { return this.pose.flip ? -1 : 1; }

    /* Start an act; whatever he was doing ends here and now. */
    play(steps, name = '') {
      this.stop();
      this.playing = name;
      this.script = this.perform(steps);
    }

    stop() {
      if (this.script) {
        this.script = null;
        this.playing = '';
        this.ended = this.now;
      }
      this.clearUp();
      this.reset();
    }

    // What still stands around him goes up in little clouds.
    clearUp() {
      for (const [name, x, y] of this.items.values()) {
        const rows = framesOf(GROUPS[name])[0], w = rows[0].length, h = rows.length;
        if (w * h >= 24) {
          const kind = w * h >= 120 ? 'poof' : 'poofS', cloud = framesOf(GROUPS[kind])[0];
          this.puff(kind, x + (w - cloud[0].length) / 2, y + (h - cloud.length) / 2);
        }
      }
      this.items = new Map();
    }

    reset() {
      const { flip, beat } = this.pose;
      this.pose = Object.assign({}, NEUTRAL, this.base, { flip, beat: beat || 0 });
      this.items = new Map();
      this.sign = null;
      this.shake = 0;
    }

    tick(ms) {
      this.now += ms;
      this.pose.beat = Math.floor(this.now / 160);
      if (this.script && this.script.next().done) {
        const hidden = this.pose.hide;
        this.script = null; this.playing = ''; this.ended = this.now;
        this.clearUp();
        this.reset();
        this.pose.hide = hidden;        // gone is gone, until he is called
      }
      this.puffs = this.puffs.filter((p) => this._puffFrame(p) !== null);
      this._drift(ms);
      if (this.sign && this.now >= this.sign[1]) this.sign = null;
    }

    * perform(steps) {
      for (const s of steps) {
        if ('rep' in s) {
          const n = Array.isArray(s.rep) ? s.rep[0] + Math.floor(this.random() * (s.rep[1] - s.rep[0] + 1)) : s.rep;
          for (let i = 0; i < n; i++) yield* this.perform(s.do);
        } else if ('any' in s) {
          yield* this.perform(this.choice(s.any));
        } else {
          yield* this._step(s);
        }
      }
    }

    _ms(v) { return Array.isArray(v) ? this.uniform(v[0], v[1]) : v; }

    * _step(s) {
      for (const key of Object.keys(s)) {
        if (key in NEUTRAL && key !== 'items') this.pose[key] = s[key] === '$' ? this.given : s[key];
      }
      if (s.turn) this.pose.flip = !this.pose.flip;
      if (s.items) this.items = new Map();
      (s.drop || '').split(' ').forEach((name) => this.items.delete(name));     // first what goes
      [['items', true], ['add', true], ['under', false]].forEach(([key, front]) => {
        const come = Object.entries(s[key] || {}).map(([k, v]) => [k, [v[0], v[1], v[2], this.now]]);
        if (come.length) this.items = new Map(front ? [...this.items, ...come] : [...come, ...this.items]);
      });
      if (s.say) this.speak(s.say, s.hold);
      if (s.puff) (Array.isArray(s.puff[0]) ? s.puff : [s.puff]).forEach((p) => this.puff(...p));
      if (s.burst && !this.still) this.burst(s.burst);
      if (s.fall && !this.still) this.fall(...s.fall);
      if ('alt' in s) this.alt = s.alt === 'out' ? this.leaveHeight() : s.alt;
      if (this.still) {
        this.alt = 0;
        this.shake = 0;
        if (s.sign) this.show(s.sign, 900);
        const end = this.now + (TELLING.some((k) => k in s) ? Math.max(this._ms('ms' in s ? s.ms : MS), 700) : 0);
        while (this.now < end) yield;
        return;
      }

      const [moves, ms] = this._moves(s), start = this.now;
      if (s.sign) this.show(s.sign, ms);
      this.shake = s.shake || 0;
      for (;;) {
        const t = ms > 0 ? Math.min(1, (this.now - start) / ms) : 1;
        moves.forEach((move) => move(t, this.now - start));
        if (t >= 1) break;
        yield;
      }
      this.shake = 0;
      if (s.gait || 'walk' in s || 'run' in s) this.pose.legs = 'stand';
    }

    // What changes little by little during a step, and how long it takes.
    _moves(s) {
      const moves = [];
      let ms = 'ms' in s ? this._ms(s.ms) : null;
      ['walk', 'run', 'slide'].forEach((gait) => {
        if (!(gait in s)) return;
        const dist = this._fit(s[gait]);
        if (ms === null) ms = Math.abs(dist) / SPEED[gait] * 1000;
        moves.push(this._along(dist));
        if (gait !== 'slide') moves.push(this._stepping(gait));
      });
      if (s.gait) moves.push(this._stepping(s.gait));
      if ('hop' in s) {
        if (ms === null) ms = 150 + s.hop * 16;
        moves.push(this._along(this._fit(s.dx || 0)), this._jumping(s.hop, 'legs' in s));
      }
      if ('rise' in s) {
        const out = s.rise === 'out';
        const height = out ? this.leaveHeight() : s.rise === 'floor' ? -this.alt : s.rise;
        if (ms === null) ms = 700;
        moves.push(this._rising(height, 'ease' in s ? s.ease : out ? 'in' : ''));
        if (s.far) moves.push(this._along(out ? s.far : this._fit(s.far)));
      }
      if (s.off) moves.push(this._offset(s.off, s.arc || 0));
      Object.entries(s.move || {}).forEach(([name, to]) => {
        if (this.items.has(name)) moves.push(this._carry(name, to));
      });
      ['kx', 'ky', 'gone', 'wipe'].forEach((key) => {
        if ('to_' + key in s) moves.push(this._towards(key, s['to_' + key]));
      });
      return [moves, ms === null ? MS : ms];
    }

    // No further than there is room.
    _fit(dist) {
      const limit = Math.max(0, this.room(dist > 0));
      return Math.max(-limit, Math.min(limit, dist));
    }

    _along(dist) {
      const x0 = this.x, way = this.facing;
      return (t) => { this.x = x0 + way * dist * t; };
    }

    _stepping(gait) {
      const [every, legs] = GAIT[gait];
      return (_, passed) => { this.pose.legs = legs[Math.floor(passed / every) % 2]; };
    }

    _jumping(height, ownLegs) {
      const y0 = this.alt;
      return (t) => {
        this.alt = y0 + height * 4 * t * (1 - t);
        if (!ownLegs) this.pose.legs = t > 0 && t < 1 ? 'tuck' : 'stand';
      };
    }

    _rising(height, ease) {
      const y0 = this.alt;
      return (t) => { this.alt = y0 + height * (ease === 'in' ? t * t : ease === 'out' ? 1 - (1 - t) * (1 - t) : t); };
    }

    _offset(to, arc) {
      const x0 = this.pose.ox, y0 = this.pose.oy;
      return (t) => {
        this.pose.ox = x0 + (to[0] - x0) * t;
        this.pose.oy = y0 + (to[1] - y0) * t - arc * 4 * t * (1 - t);
      };
    }

    _carry(name, to) {
      const it = this.items.get(name), x0 = it[1], y0 = it[2], arc = to[2] || 0;
      return (t) => {
        it[1] = x0 + (to[0] - x0) * t;
        it[2] = y0 + (to[1] - y0) * t - arc * 4 * t * (1 - t);
      };
    }

    _towards(key, to) {
      const v0 = this.pose[key];
      return (t) => { this.pose[key] = v0 + (to - v0) * t; };
    }

    // --- what plays by itself
    show(sign, ms) {
      const [name, long] = Array.isArray(sign) ? sign : [sign, ms];
      this.sign = [name, this.now + long];
    }

    puff(name, x, y) { this.puffs.push({ name, x, y, t: this.now }); }

    burst(n, x = 9, y = 1) {
      for (let i = 0; i < n; i++) {
        this.bits.push({ what: this.choice(ART.confetti), x, y, vx: this.uniform(-22, 22), vy: this.uniform(-52, -20),
                         g: 62, left: this.uniform(900, 1500) });
      }
    }

    fall(name, n) {
      for (let i = 0; i < n; i++) {
        this.bits.push({ what: name, x: this.uniform(-18, 34), y: this.uniform(-60, -28),
                         vx: this.uniform(-3, 3), vy: this.uniform(9, 16), g: 0, left: 6000 });
      }
    }

    _drift(ms) {
      const s = ms / 1000;
      this.bits.forEach((b) => {
        b.vy += b.g * s; b.x += b.vx * s; b.y += b.vy * s; b.left -= ms;
      });
      this.bits = this.bits.filter((b) => b.left > 0 && b.y < 9);
    }

    _puffFrame(p) {
      const s = GROUPS[p.name], n = Math.floor((this.now - p.t) / s.ms);
      return n < s.frames.length ? n : null;
    }

    _number(name, since) {
      const s = GROUPS[name];
      return s.frames ? Math.floor((this.now - since) / s.ms) % s.frames.length : 0;
    }

    /* How high he and what is over his head go, in art pixels above his feet. */
    reach() {
      const p = this.pose;
      let top = p.hide ? 99 : Math.min(p.sq, 0) - (['high', 'wave2', 'tilt', 'tilt2'].includes(p.arms) ? 2 : 0);
      if (!p.hide) {
        [['hats', p.hat, p.sq], ['props', p.prop, p.py], ['props', p.prop2, 0]].forEach(([kind, name, down]) => {
          if (name) top = Math.min(top, ART[kind][name].at[1] + down);
        });
        top += near(p.oy) + p.dy;
      }
      for (const [name, x, y] of this.items.values()) {
        if (x < BODY_W + 4 && x + framesOf(GROUPS[name])[0][0].length > -4) top = Math.min(top, near(y));
      }
      if (this.sign) top = Math.min(top, 0) - framesOf(GROUPS[this.sign[0]])[0].length - 3;
      return Math.max(6, BODY_H + 1 - (top === 99 ? 0 : top));
    }

    /* The pose with everything around him, for frame(). */
    view() {
      const p = Object.assign({}, this.pose);
      p.ox = near(p.ox); p.oy = near(p.oy);
      let things = [...this.items.values()].map(([name, x, y, t]) => [name, this._number(name, t), near(x), near(y)]);
      this.puffs.forEach((f) => things.push([f.name, this._puffFrame(f) || 0, near(f.x), near(f.y)]));
      if (this.sign) {
        const name = this.sign[0], rows = framesOf(GROUPS[name])[0];
        const top = p.hat ? Math.min(0, ART.hats[p.hat].at[1]) : 0;
        things.push([name, this._number(name, 0), 9 - Math.floor(rows[0].length / 2) + p.ox,
                     -3 - rows.length + top + p.oy + p.dy + Math.max(0, p.sq)]);
      }
      this.bits.forEach((b) => things.push([b.what, 0, near(b.x), near(b.y)]));
      if (this.shake) {
        const by = Math.floor(this.now / 45) % 2 ? this.shake : -this.shake;
        p.ox += by;
        things = things.map(([name, n, x, y]) => [name, n, x + by, y]);
      }
      p.items = things;
      ['kx', 'ky', 'gone', 'wipe'].forEach((k) => { p[k] = near(p[k] * 100) / 100; });
      return p;
    }
  }

  /* How much room an act needs, in art pixels: behind him, in front, above his head. */
  const needed = new Map();
  function needs(name, group = 'acts') {
    const id = group + '/' + name;
    if (needed.has(id)) return needed.get(id);
    const n = { back: 0, front: 0, up: 0 };
    const wide = {};
    const look = (steps) => steps.forEach((s) => {
      [s.do, ...(s.any || [])].forEach((part) => part && look(part));
      ['items', 'add', 'under'].forEach((key) => Object.entries(s[key] || {}).forEach(([k, [thing, x, y]]) => {
        wide[k] = framesOf(GROUPS[thing])[0][0].length;
        n.back = Math.max(n.back, -x); n.front = Math.max(n.front, x + wide[k] - BODY_W); n.up = Math.max(n.up, -y);
      }));
      Object.entries(s.move || {}).forEach(([k, [x, y, arc]]) => {
        n.up = Math.max(n.up, -y, (arc || 0) - y);
        if (Math.abs(x) < 60) { n.back = Math.max(n.back, -x); n.front = Math.max(n.front, x + (wide[k] || 0) - BODY_W); }
      });
      n.front = Math.max(n.front, s.walk || 0, s.run || 0, s.slide || 0, s.dx || 0);
      n.back = Math.max(n.back, -(s.walk || 0), -(s.run || 0), -(s.dx || 0));
      if (s.off) { n.front = Math.max(n.front, s.off[0]); n.back = Math.max(n.back, -s.off[0]); }
      n.up = Math.max(n.up, s.hop || 0, s.rise > 0 ? s.rise : 0, s.sign ? 11 : 0,
        s.hat && s.hat !== '$' ? -ART.hats[s.hat].at[1] : 0);
    });
    look(PLAYS[group][name].steps);
    needed.set(id, n);
    return n;
  }

  // ---- talking (voice.py) ---------------------------------------------------------
  const LONGEST = { title: 24, section: 18 };

  class Voice {
    constructor(random = Math.random) {
      this.random = random;
      this.decks = {};
      this.last = '';
    }

    /* A line of that kind, filled in; "" when none fits what is known. */
    pick(key, facts = {}) {
      const known = {};
      Object.keys(facts).forEach((k) => { if (facts[k]) known[k] = facts[k]; });
      const fits = (BOOK.lines[key] || []).filter((t) => (t.match(/\{\w+\}/g) || []).every((m) => m.slice(1, -1) in known));
      if (!fits.length) return '';
      let deck = (this.decks[key] || []).filter((t) => fits.includes(t));
      if (!deck.length) {
        deck = fits.slice();
        for (let i = deck.length - 1; i > 0; i--) {
          const j = Math.floor(this.random() * (i + 1));
          [deck[i], deck[j]] = [deck[j], deck[i]];
        }
        if (deck.length > 1 && deck[deck.length - 1] === this.last) deck.reverse();
        // What was said on the page before this one waits for its turn.
        if (this.heard) deck.sort((p, q) => this.heard.has(q) - this.heard.has(p));
      }
      this.last = deck.pop();
      this.decks[key] = deck;
      return this.last.replace(/\{(\w+)\}/g, (_, k) => {
        const v = String(known[k]), most = LONGEST[k] || 40;
        return v.length <= most ? v : v.slice(0, most - 1).trimEnd() + '…';
      });
    }

    /* What an act wants said: "@key", or the words themselves. */
    line(what, facts) {
      const one = Array.isArray(what) ? what[Math.floor(this.random() * what.length)] : what;
      return one[0] === '@' ? this.pick(one.slice(1), facts) : one;
    }
  }

  const two = (n) => String(n).padStart(2, '0');
  const within = (v, from, to) => (from <= to ? from <= v && v <= to : v >= from || v <= to);

  function fitting(now) {
    const day = `${two(now.getMonth() + 1)}-${two(now.getDate())}`, hour = `${two(now.getHours())}:${two(now.getMinutes())}`;
    const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    const onDays = (e) => !e.days || e.days.includes(String(now.getDay()));
    const dates = BOOK.calendar.filter((e) => onDays(e) && (e.moon
      ? BOOK.days[e.moon].some((d) => {
        const [y, m, dd] = d.split('-').map(Number), far = Math.round((today - Date.UTC(y, m - 1, dd)) / 864e5);
        return e.from <= far && far <= e.to;
      })
      : !e.from || within(day, e.from, e.to)));
    return dates.concat(BOOK.clock.filter((e) => onDays(e) && within(hour, e.from, e.to)));
  }

  root.ClawdCore = {
    W, H, BX, BY, BODY_W, BODY_H, CROP, NEUTRAL, ART, PLAYS, BOOK, GROUPS,
    frame, paint, paintThing, framesOf, Actor, Voice, needs,
    /* The kinds of lines that fit the date and the hour. */
    topics: (now) => fitting(now).filter((e) => e.lines && !e.once).map((e) => e.lines),
    /* A kind of line for just this minute (11:11), or "". */
    rightNow: (now) => (fitting(now).find((e) => e.once) || { lines: '' }).lines,
    /* What acts may be for, besides the work: the season, a holiday, the hour. */
    tags: (now) => new Set(fitting(now).flatMap((e) => (e.tags || '').split(' ').filter(Boolean)))
  };
})(typeof window === 'undefined' ? globalThis : window);
