/* What hands can do with Clawd.
 *
 * Stroke him, poke him, press and let go, pick him up, shake him, throw him.
 * Away from home he falls on whatever is below: the top edge of a card, or the
 * bottom of the window. He looks about there for a while and goes home by
 * himself. Places are pixels of the page; how high he jumps and how fast he
 * falls is counted in art pixels, as on the desktop (app/clawd/pet.py).
 */
(function () {
  'use strict';

  const C = window.Clawd, { BODY_W, BODY_H } = window.ClawdCore;
  const { rand, pick, REDUCED } = C;
  const root = document.documentElement;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  const GRAVITY = 460, FASTEST = 430;         // art pixels: a second a second, a second
  const HOLD = [330, 620, 950, 1350];         // pressed for so long: flatter and flatter
  const EDGES = '.card, .stage, .pending-review, .daily, .guide-box, .action-bar';
  const HEADER = 63;

  // Where he is while he is not at home: over the page, but never in the way of a click.
  const layer = document.createElement('div');
  layer.className = 'clawd-layer';
  document.body.appendChild(layer);

  // ---- what he can stand on ------------------------------------------------------
  const sticks = (el) => {
    for (let e = el; e && e !== document.body; e = e.parentElement) {
      if (/sticky|fixed/.test(getComputedStyle(e).position)) return true;
    }
    return false;
  };

  /* Top edges on this page, his own floor, and the bottom of the window. */
  function edges(him) {
    const list = [{ kind: 'floor', stuck: true }, { kind: 'home', el: him.host, stuck: false }];
    document.querySelectorAll(EDGES).forEach((el) => {
      if (el.offsetParent && el.offsetWidth >= 40 * him.s) list.push({ kind: 'card', el, stuck: sticks(el) });
    });
    return list;
  }

  /* Where such an edge is right now, in pixels of the page; null when it is gone. */
  function measure(edge) {
    if (edge.kind === 'floor') {
      return { left: window.scrollX, right: window.scrollX + root.clientWidth, top: window.scrollY + root.clientHeight };
    }
    const r = edge.el.getBoundingClientRect();
    if (!r.width) return null;
    return { left: r.left + window.scrollX, right: r.right + window.scrollX,
             top: (edge.kind === 'home' ? r.bottom : r.top - 3) + window.scrollY };
  }

  /* His place on the page while he is not at home. */
  class Away {
    constructor(him) {
      const r = him.host.getBoundingClientRect();
      this.him = him;
      this.edge = null;                       // what he stands on
      this.base = r.left + window.scrollX;    // where the actor's x = 0 is
      this.ground = r.bottom + window.scrollY - him.actor.alt * him.s;
      this.until = Infinity;                  // when he has seen enough
      this.unseen = 0;
      him.actor.alt = 0;
      layer.append(him.el, him.bubbleEl);
    }

    get left() { return this.base + this.him.actor.x * this.him.s; }
    get middle() { return this.left + BODY_W / 2 * this.him.s; }
    get stands() { return !!this.edge; }
    get stuck() { return !!this.edge && this.edge.stuck; }    // moves with the window, not with the page

    place(left, ground) {
      this.base = left - this.him.actor.x * this.him.s;
      this.ground = ground;
    }

    stand(edge) {
      this.edge = edge;
      [this.him.el, this.him.bubbleEl].forEach((e) => e.classList.toggle('is-stuck', this.stuck));
    }

    origin() { return this.stuck ? [0, 0] : [-window.scrollX, -window.scrollY]; }

    at() {
      const [dx, dy] = this.stuck ? [window.scrollX, window.scrollY] : [0, 0];
      return [Math.round(this.left - dx), Math.round(this.ground - dy)];
    }

    /* How far there is something to stand on, in art pixels. He may have one foot in the air. */
    room(right) {
      const s = this.him.s, m = this.edge && measure(this.edge);
      if (!m) return 0;
      const over = this.edge.kind === 'card' ? 3 * s : 0;
      return Math.max(0, right ? m.right + over - this.left - BODY_W * s : this.left - m.left + over) / s;
    }

    // Nothing to do: look about, and go home in the end.
    next() {
      const him = this.him, dice = Math.random();
      if (him.t > this.until) { him.goHome(); return; }
      if (him.job) him._help();
      else if (dice < 0.4) him._stroll();
      else him.playFor(new Set(['idle', 'break']));
      him._rest = rand(700, 3400);
    }
  }

  // ---- being held ------------------------------------------------------------------
  Object.assign(C.prototype, {
    byHand(ms) {
      if (this.state === 'held') this._hang();
      else if (this.state === 'air') this._fall(ms);
      else if (this.pressed) this._squeeze();
      else if (this.away) this._stand(ms);
    },

    press(x, y, when) {
      if (this.game && this.game.pressed()) return;
      if (this.asleep) { this.wake(); return; }
      if (this.state !== 'free' && this.state !== 'air') return;
      this.pressed = { t: this.t, x, y, level: 0 };
      this.trail = [[when, x, y]];
      if (this.state === 'air') this._take(); else this.actor.stop();        // caught in the air
    },

    drag(x, y, when) {
      const [t0, x0] = this.trail[this.trail.length - 1];
      this.trail.push([when, x, y]);
      if (this.trail.length > 40) this.trail.shift();
      if (this.state !== 'held') {
        if (Math.hypot(x - this.pressed.x, y - this.pressed.y) < Math.max(5, 1.5 * this.s)) return;
        this._take();
      }
      // To and fro, to and fro...
      const way = Math.sign(x - x0);
      if (way && Math.abs(x - x0) / Math.max(1, when - t0) * 1000 > 90 * this.s) {
        if (this._way && way !== this._way) this._turns.push(this.t);
        this._way = way;
      }
    },

    _take() {
      if (C.closeBox) C.closeBox();
      if (!this.away) this.away = new Away(this);
      this.away.stand(null);
      this.state = 'held';
      this.actor.stop();
      this.todo = [];
      this._turns = [];
      this._way = 0;
      this._dizzy = false;
      this.pressed.since = this.t;
      this.pressed.from = [this.away.left, this.away.ground];
      this._carryAt = this.t + rand(1800, 3200);
      this.el.classList.add('is-held');
      root.classList.add('clawd-held');
      this.say('@grab');
    },

    // From the hand that holds him, feet dangling.
    _hang() {
      const since = this.t - this.pressed.since, [, x, y] = this.trail[this.trail.length - 1];
      const to = [x + window.scrollX - BODY_W * this.s / 2, y + window.scrollY + (BODY_H + 0.5) * this.s];
      const k = REDUCED ? 1 : Math.min(1, since / 140), from = this.pressed.from;
      this.away.place(from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k);

      const [vx] = this._speed();
      if (!this._dizzy && this._turns.filter((t) => this.t - t < 1300).length >= 5) {
        this._dizzy = true;
        this.say('@shaken');
        C.found('dizzy');
      }
      Object.assign(this.actor.pose, {
        arms: 'high', mouth: null, rot: 0, sq: since < 260 && !REDUCED ? -1 : 0,
        lean: REDUCED ? 0 : clamp(Math.round(vx / 70), -2, 2) * this.actor.facing,
        legs: REDUCED ? 'tuck' : ['swingA', 'stand', 'swingB', 'stand'][Math.floor(this.t / 170) % 4],
        eyes: this._dizzy ? 'dizzy' : since < 700 ? 'wide' : Math.abs(vx) > 60 ? 'happy' : 'down'
      });
      if (this.t > this._carryAt && !this.bubble) {
        this._carryAt = this.t + rand(3500, 6500);
        this.say('@carry');
      }
    },

    // Of the hand, over the last moment, in art pixels a second.
    _speed() {
      const end = Math.max(this.trail[this.trail.length - 1][0], performance.now() - 40);
      const late = this.trail.filter((p) => end - p[0] <= 110);
      if (late.length < 2) return [0, 0];
      const [t0, x0, y0] = late[0], [t1, x1, y1] = late[late.length - 1], s = Math.max(16, t1 - t0) / 1000 * this.s;
      return [(x1 - x0) / s, (y1 - y0) / s];
    },

    _squeeze() {
      const level = HOLD.filter((at) => this.t - this.pressed.t > at).length;
      if (level > this.pressed.level) {
        this.pressed.level = level;
        if (level === 2) this.say('@press');
      }
      Object.assign(this.actor.pose, level
        ? { sq: 1 + level, eyes: 'squint', arms: 'out', legs: 'stand' }
        : { sq: 1, eyes: 'open', arms: 'down', legs: 'stand' });
    },

    release() {
      const { level } = this.pressed;
      this.pressed = null;
      this.el.classList.remove('is-held');
      root.classList.remove('clawd-held');
      if (this.state === 'held') {
        let [vx, vy] = this._speed().map((v) => clamp(v, -420, 420));
        this._thrown = Math.hypot(vx, vy) > 150;
        if (this._thrown) this.say('@thrown');
        else if ((window.scrollY + root.clientHeight - this.away.ground) / this.s > 90) this.say('@drop high');
        if (!this._thrown) [vx, vy] = [vx * 0.4, Math.max(0, vy * 0.4)];
        this._fly(vx, vy);
      } else {
        this.actor.reset();
        if (level) this._bigJump(level); else this._click();
      }
    },

    _bigJump(level) {
      const high = 8 + level * 11;
      if (level === HOLD.length) C.found('jump');
      this.say('@big jump');
      this.actor.play([
        { sq: -2, arms: 'high', eyes: 'wide', ms: 50 }, { sq: 0, eyes: 'happy', puff: [['dust', -4, 7], ['dust', 18, 7]], hop: high, ms: 300 + high * 9 },
        { sq: 2, arms: 'out', eyes: 'squint', puff: [['dust', -4, 7], ['dust', 18, 7]], ms: 110 }, { sq: -1, ms: 90 }, { sq: 0, eyes: 'happy', ms: 500 }
      ], 'big jump');
    },

    // ---- clicks -------------------------------------------------------------------
    _click() {
      const now = performance.now(), before = this.pokes[this.pokes.length - 1] || -1e4;
      this.pokes = this.pokes.concat(now).slice(-12);
      const lately = this.pokes.filter((t) => now - t < 5000).length;
      if (C.pokedOnce() === 100) {
        this.play('finished');
        this.say('@poke hundred');
        C.found('pokes');
      } else if (lately >= 10) {
        this.pokes = [];
        this.play('pout');
      } else if (lately === 6 || lately === 7) {
        this.play('grumble');
        this.say('@poke much');
      } else if (now - before < 380 && lately < 6) {
        this.play('highfive');
      } else {
        this.poke();
      }
    },

    // ---- in the air ------------------------------------------------------------------
    /* Off his feet with that speed, in art pixels a second. */
    _fly(vx, vy) {
      this.away.stand(null);
      this.state = 'air';
      this.vx = vx;
      this.vy = vy;
      this._spin = this._bounces = 0;
      this._edges = edges(this);
      // Let go below the bottom of the window he would never meet it.
      this.away.ground = Math.min(this.away.ground, window.scrollY + root.clientHeight - 1);
      if (REDUCED) this._settle(this._below(this.away.ground - 1, Infinity));     // straight to where it would end
    },

    // The first edge he meets on the way down.
    _below(y0, y1) {
      const m = this.away.middle, over = 3 * this.s, top = window.scrollY + HEADER + 6 * this.s;
      let best = null, high = Infinity;
      for (const edge of this._edges) {
        const e = measure(edge);
        if (!e || e.top < y0 || e.top > y1 || e.top >= high) continue;
        if (edge.kind !== 'floor' && (m < e.left - over || m > e.right + over || e.top < top)) continue;
        [best, high] = [edge, e.top];
      }
      return best;
    },

    _fall(ms) {
      const a = this.away, s = this.s, dt = ms / 1000;
      const floor = window.scrollY + root.clientHeight, before = Math.min(a.ground, floor - 1);
      this.vy = Math.min(FASTEST, this.vy + GRAVITY * dt);
      a.place(a.left + this.vx * s * dt, a.ground + this.vy * s * dt);

      // The sides of the window are walls.
      const low = window.scrollX, high = low + root.clientWidth - BODY_W * s;
      if ((a.left < low && this.vx < 0) || (a.left > high && this.vx > 0)) {
        if (Math.abs(this.vx) > 90) {
          this.actor.puff('ring', (this.vx < 0) === (this.actor.facing > 0) ? -4 : 13, 1);
          this.say('@wall');
        }
        a.place(clamp(a.left, low, high), a.ground);
        this.vx *= -0.55;
      }

      const fast = Math.abs(this.vx) > 130 || this._spin;
      if (fast) this._spin += this.vx * this.actor.facing * dt / 9;
      Object.assign(this.actor.pose, {
        arms: 'high', legs: 'tuck', mouth: this.vy > 260 ? 'o' : null, sq: 0, lean: 0,
        eyes: this._dizzy ? 'dizzy' : this.vy > 330 ? 'squint' : this.vy > 40 || this._thrown ? 'wide' : 'happy',
        rot: fast && this.vy < 300 ? Math.floor(this._spin) % 4 : 0
      });

      const met = this.vy > 0 && this._below(before, a.ground >= floor ? Infinity : a.ground);
      if (!met) return;
      if (this.vy > 210 && this._bounces < 2 && this._thrown) {
        a.place(a.left, measure(met).top);
        this._bounces++;
        this.actor.puff('dust', -4, 7);
        this.actor.puff('dust', 18, 7);
        this.vy *= -0.42;
        this.vx *= 0.6;
      } else {
        this._settle(met);
      }
    },

    // Back on his feet.
    _settle(edge) {
      const a = this.away, speed = this.vy, thrown = this._thrown, dizzy = this._dizzy;
      this._thrown = this._dizzy = false;
      this.state = 'free';
      this._rest = 500;
      this.actor.reset();
      a.place(a.left, measure(edge).top);
      a.until = this.t + rand(26e3, 42e3);
      a.stand(edge);
      if (edge.kind === 'home') this._moveIn(a.left);
      if (dizzy) {
        this.play(pick(['dizzy', 'dizzyfall']));
        this.say('@dizzy');
      } else if (speed > 330) {
        const flat = thrown && speed > 400;
        this.play(flat ? 'splat' : 'landhard');
        this.say('@land hard');
        if (flat) C.found('splat');
      } else {
        this.play(speed > 120 ? 'land' : 'landsoft');
        if (edge.kind === 'card') this.say('@card');
        else if (edge.kind === 'floor') this.say('@lost');
        else if (!this.bubble && Math.random() < 0.6) this.say('@drop');
      }
      if (edge.kind === 'card') C.found('card');
    },

    // ---- on a card -----------------------------------------------------------------------
    _stand(ms) {
      const a = this.away, m = a.edge && measure(a.edge), leaving = this.state === 'out';
      if (!a.edge || this.state === 'gone' || (leaving && !m)) return;
      if (!m) {                               // the card went away under him
        this.actor.stop();
        this.say('@ledge gone');
        this._fly(0, -40);
        return;
      }
      const s = this.s, over = 4 * s;
      a.place(leaving ? a.left : clamp(a.left, m.left - over, Math.max(m.left, m.right - BODY_W * s + over)), m.top);
      if (leaving) return;
      // Scrolled out of sight: home at once, nobody sees it.
      const y = a.ground - window.scrollY;
      a.unseen = y < HEADER || y > root.clientHeight + BODY_H * s ? a.unseen + ms : 0;
      if (a.unseen > 2500 && !this.game) this.homeAtOnce();
    },

    goHome() {
      this.say(this.away.edge && this.away.edge.kind === 'floor' ? '@lost' : '@go home');
      this._rest = 900;
      this.actor.ended = this.actor.now;
      this.todo = [() => this.leave(null, () => this.appear())];
    },

    /* At home again, one way or another. */
    appear(line = '@came home') {
      this._moveIn();
      this.come();
      this.todo.push(() => this.say(line));
    },

    homeAtOnce() {
      this.actor.stop();
      this.hush();
      this.todo = [];
      this.state = 'free';
      this.actor.pose.hide = false;
      this._moveIn();
    },

    // Into his own place, where he was put down or where he likes to be.
    _moveIn(left) {
      const r = this.host.getBoundingClientRect(), s = this.s, a = this.away;
      this.away = null;
      if (a) [this.el, this.bubbleEl].forEach((e) => e.classList.remove('is-stuck'));
      this.host.append(this.el, this.bubbleEl);
      const x = left === undefined
        ? this.maxX * (this.goal !== null ? this.goal : this.mode === 'wander' ? rand(0.2, 0.8) : parseFloat(this.host.dataset.clawdX || '0.5'))
        : (left - window.scrollX - r.left) / s;
      this.actor.x = clamp(x, 0, this.maxX);
      this.actor.alt = 0;
    },

    /* Out onto the page without being carried: to the bottom of the window. */
    stepOut(then, x = root.clientWidth * rand(0.35, 0.65)) {
      this.leave('poof', () => {
        if (!this.away) this.away = new Away(this);
        const edge = { kind: 'floor', stuck: true };
        this.away.place(window.scrollX + clamp(x, 0, root.clientWidth - BODY_W * this.s), measure(edge).top);
        this.away.stand(edge);
        this.away.until = this.t + 40e3;
        this.come('hole');
        this.todo.push(then);
      });
    },

    // ---- stroking -------------------------------------------------------------------------
    hover(x, now) {
      if (this.state !== 'free' || this.pressed || this.asleep || this.game) { this._rubAt = null; return; }
      const [x0, t0] = this._rubAt || [x, -1e4], dt = now - t0;
      this._rub = dt < 400 ? Math.max(0, (this._rub || 0) - dt * 0.03 * this.s) + Math.abs(x - x0) : 0;
      this._rubAt = [x, now];
      if (this._rub > 3.4 * BODY_W * this.s && now - (this._petted || -1e4) > 5000 && this.actor.playing !== 'pout') {
        this._petted = now;
        this._rub = 0;
        if (REDUCED) this.actor.play([{ eyes: 'love', cheeks: true, sign: 'heart', ms: 1200 }], 'pet');
        else this.playFor(new Set(['pet', 'love']));
        this.say('@pet');
      }
    }
  });

  // ---- the mouse ----------------------------------------------------------------------------
  // Listened for on the window: he moves about in the page while he is held.
  let held = null;
  const himOf = (ev) => {
    const hit = ev.target.closest && ev.target.closest('.clawd-hit');
    return hit && C.all.find((c) => c.hit === hit);
  };
  const letGo = () => {
    if (!held) return;
    const { him } = held;
    held = null;
    if (him.pressed) him.release();
  };
  window.addEventListener('pointerdown', (ev) => {
    const him = ev.button === 0 && !held && himOf(ev);
    if (!him) return;
    him.press(ev.clientX, ev.clientY, performance.now());
    if (him.pressed) held = { him, id: ev.pointerId };
  });
  window.addEventListener('pointermove', (ev) => {
    if (held && ev.pointerId === held.id) {
      if (ev.pointerType === 'mouse' && !(ev.buttons & 1)) letGo();       // let go outside the window
      else held.him.drag(ev.clientX, ev.clientY, performance.now());
      return;
    }
    const him = !held && !ev.buttons && himOf(ev);
    if (him) him.hover(ev.clientX, performance.now());
  }, { passive: true });
  window.addEventListener('pointerup', (ev) => { if (held && ev.pointerId === held.id) letGo(); });
  window.addEventListener('pointercancel', letGo);
  window.addEventListener('blur', letGo);

  // He stands on the page, not on the glass: stay with it while it scrolls.
  window.addEventListener('scroll', () => C.all.forEach((c) => { if (c.away && c.state !== 'held') c.render(); }), { passive: true });

  // How often he has been poked, ever.
  C.pokedOnce = () => {
    let n = 1;
    try {
      n += Number(localStorage.getItem('clawd-pokes') || 0);
      localStorage.setItem('clawd-pokes', String(n));
    } catch (_) { /* private mode */ }
    return n;
  };

  C.layer = layer;
  C.onFloor = () => ({ kind: 'floor', stuck: true });
  C.edges = edges;
  C.measure = measure;
  C.Away = Away;
})();
