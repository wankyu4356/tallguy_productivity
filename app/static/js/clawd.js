/* Clawd — the little pixel friend who lives in the clipper.
 *
 * An original pixel rendition drawn for this app. How he looks, moves and
 * talks is in clawd-core.js; this is his life on a page. What hands can do
 * with him is in clawd-play.js, his box of snacks, games and clothes in
 * clawd-box.js, and what he keeps secret in clawd-eggs.js.
 *
 *   <div class="clawd-stage" data-clawd="wander" data-clawd-scale="4"></div>
 *
 * data-clawd         "wander" (walks and hops about), "idle" (stays where he is),
 *                    "track" (walks along a progress track, see trackTo)
 * data-clawd-primary the one the page talks to
 * data-clawd-x       where he starts, 0 to 1
 * data-clawd-page    which lines he knows for this page ("page home", ...)
 * data-clawd-tips    "one|another": hints of the page, said when he is clicked
 * data-clawd-calm    keeps still and quiet: pages where people read
 * data-clawd-room    how far he may reach out of his place, in art pixels
 * data-clawd-hat     wears that here, whatever is in his wardrobe
 *
 * Pages talk to him with   Clawd.emit(kind, data):
 *   cheer wave dizzy sad surprise love think   how he feels; {text, big}
 *   say {text | line}   hop {text}             a word, a little jump
 *   work {stage, text, detail, percent}        a job runs: he helps, until `rest`
 *   progress {detail, percent}                 how far it is
 *   rest                                       nothing to do any more
 *
 * Reduced motion: he shows poses instead of moving, and does nothing by himself.
 */
(function () {
  'use strict';

  const K = window.ClawdCore;
  const { W, H, BX, BY, BODY_W, BODY_H, CROP, PLAYS, Actor, Voice, frame, paint, needs } = K;
  const REDUCED = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const HOLIDAYS = ['christmas', 'seollal', 'chuseok', 'halloween'];
  // What he does while the page checks something, by name.
  const CHECKING = ['look', 'study', 'think', 'scope', 'hourglass', 'binos'];
  // Before pages named the step of the work, they named what he carries.
  const STAGE_OF = { paper: 'crawl', lens: 'check', pencil: 'classify', box: 'build' };

  const all = [];
  const rand = (a, b) => a + Math.random() * (b - a);
  const pick = (list) => list[Math.floor(Math.random() * list.length)];
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  function weighted(pool) {
    const names = Object.keys(pool).filter((n) => pool[n] > 0);
    let left = Math.random() * names.reduce((sum, n) => sum + pool[n], 0);
    return names.find((n) => (left -= pool[n]) < 0) || names[names.length - 1];
  }

  // What he said lately, also on the page before this one.
  const heard = (() => {
    let list = [];
    try { list = JSON.parse(sessionStorage.getItem('clawd-heard') || '[]'); } catch (_) { /* private mode */ }
    return {
      has: (text) => list.includes(text),
      add(text) {
        list = list.filter((t) => t !== text).concat(text).slice(-90);
        try { sessionStorage.setItem('clawd-heard', JSON.stringify(list)); } catch (_) { /* private mode */ }
      }
    };
  })();

  // His wardrobe and manners, shared with the one on the desktop.
  const prefs = {
    hat: document.body.dataset.clawdHat || null,
    wear: document.body.dataset.clawdWear || null,
    quiet: document.body.dataset.clawdQuiet === '1'
  };

  // Where the mouse is, and when somebody last did something.
  const hand = { x: -9999, y: -9999, at: Date.now() };
  const seen = () => { hand.at = Date.now(); };
  window.addEventListener('pointermove', (ev) => { hand.x = ev.clientX; hand.y = ev.clientY; seen(); }, { passive: true });
  ['pointerdown', 'keydown', 'wheel'].forEach((e) => window.addEventListener(e, seen, { passive: true }));
  document.documentElement.addEventListener('pointerleave', () => { hand.x = hand.y = -9999; });

  class Clawd {
    constructor(host) {
      const d = host.dataset;
      this.host = host;
      this.mode = d.clawd || 'idle';
      this.s = parseInt(d.clawdScale || '4', 10);
      this.calm = 'clawdCalm' in d;
      this.page = d.clawdPage || '';
      this.tips = (d.clawdTips || '').split('|').filter(Boolean);
      this.margin = parseInt(d.clawdRoom || (this.mode === 'wander' ? '4' : '9'), 10);
      this.headroom = this.calm ? 22 : Math.max(40, Math.round(host.clientHeight / this.s) + 12);
      this.pause = this.calm ? [70e3, 160e3] : this.mode === 'wander' ? [5e3, 11e3] : [11e3, 24e3];

      this.actor = new Actor({ still: REDUCED });
      this.actor.speak = (what, ms) => this.say(what, { ms });
      this.actor.room = (forward) => this.room(forward);
      this.actor.leaveHeight = () => Math.max(60, this.host.getBoundingClientRect().bottom / this.s + 14);
      this.voice = new Voice();
      this.voice.heard = heard;

      this.t = 0;
      this.state = 'free';              // gone, in, free, out; in people's hands: held, air; in a game: led
      this.away = null;                 // not at home: where he is (clawd-play.js)
      this.game = null;                 // what is being played with him (clawd-box.js)
      this.attending = false;           // his box is open: he stays where he is
      this.job = null;                  // {stage, detail, percent} of what is being done
      this.goal = null;                 // where on the track he should be, 0 to 1
      this.todo = [];
      this.bubble = null;
      this.asleep = false;
      this.pokes = [];

      this._rest = this.calm ? rand(9000, 20000) : 900;
      this._recent = [];
      this._chatAt = this.calm ? rand(40e3, 90e3) : rand(2600, 6000);
      this._blink = 0;
      this._glance = ['open', 0];
      this._reach = 0;
      this._minute = '';
      this._inView = true;

      this._build();
      this.dress();
      this.actor.x = this.maxX * parseFloat(d.clawdX || '0.5');
      this.render();
      all.push(this);
      if (window.IntersectionObserver) {
        new IntersectionObserver((e) => { this._inView = e[e.length - 1].isIntersecting; }).observe(host);
      }
    }

    _build() {
      const el = document.createElement('div');
      el.className = 'clawd';
      el.style.width = BODY_W * this.s + 'px';
      el.style.height = BODY_H * this.s + 'px';
      el.innerHTML = '<i class="clawd-shadow" aria-hidden="true"></i>' +
        `<canvas class="clawd-canvas" width="${W}" height="${H}" aria-hidden="true"></canvas>` +
        '<button type="button" class="clawd-hit" aria-label="Clawd 부르기"></button>';
      const bubble = document.createElement('div');
      bubble.className = 'clawd-bubble';
      bubble.setAttribute('aria-hidden', 'true');
      bubble.innerHTML = '<span></span><span class="unsaid"></span>';
      this.el = el;
      this.canvas = el.querySelector('canvas');
      this.ctx = this.canvas.getContext('2d');
      this.shadow = el.firstChild;
      this.hit = el.querySelector('.clawd-hit');
      this.bubbleEl = bubble;
      this.canvas.style.cssText = `width:${W * this.s}px;height:${H * this.s}px;left:${-BX * this.s}px;top:${-BY * this.s}px`;
      if (this.calm || this.host.closest('[aria-hidden="true"]')) this.hit.tabIndex = -1;
      this.hit.addEventListener('click', (ev) => { if (ev.detail === 0) this.poke(); });     // the keyboard
      this.host.append(el, bubble);
    }

    // ---- where he is ----------------------------------------------------------
    get maxX() { return Math.max(0, this.host.clientWidth / this.s - BODY_W); }

    /* How far he can go forward (or backward), in art pixels. */
    room(forward) {
      if (this.state === 'out') return 1e9;
      const right = forward === (this.actor.facing > 0);
      if (this.away) return this.away.room(right);
      return Math.max(0, right ? this.maxX - this.actor.x : this.actor.x);
    }

    dress() {
      const own = this.host.dataset.clawdHat;
      this.actor.base = { hat: own || (K.ART.hats[prefs.hat] ? prefs.hat : null), wear: K.ART.wear[prefs.wear] ? prefs.wear : null };
      Object.assign(this.actor.pose, this.actor.base);
    }

    render() {
      const p = this.actor.view(), s = this.s, key = JSON.stringify(p);
      if (key !== this._painted && (this._inView || this.away)) {
        this._painted = key;
        paint(this.ctx, frame(p));
      }
      // On the grid of art pixels, so that he never sits between two.
      const alt = Math.round(this.actor.alt) * s;
      const [x, y] = this.away ? this.away.at() : [Math.round(this.actor.x) * s, 0];
      this.el.style.transform = `translate(${x}px, ${y - alt}px)`;
      this.shadow.style.transform = `translateY(${alt}px) scaleX(${(1 - Math.min(1, alt / (14 * s)) * 0.45).toFixed(2)})`;
      this.shadow.style.opacity = p.hide || p.clip !== null || (this.away && !this.away.stands) ? '0' : '';
      this.hit.style.visibility = p.hide ? 'hidden' : '';
      if (this.bubble) this._placeBubble(x, y - alt);
    }

    // ---- talking -----------------------------------------------------------------
    facts() {
      const now = new Date(), m = now.getMinutes();
      const out = { time: m ? `${now.getHours()}시 ${m}분` : `${now.getHours()}시` };
      if (this.job) {
        out.percent = this.job.percent;
        const detail = (this.job.detail || '').trim();
        if (this.job.stage === 'crawl') out.section = detail.split(' - ').pop();
        if (this.job.stage === 'fetch') out.title = detail;
      }
      return out;
    }

    /* "@key" (a line of that kind) or the words themselves, which come first. */
    say(what, { ms = 0, important = what[0] !== '@', facts = {} } = {}) {
      const held = this.bubble && this.bubble.important && this.t < this.bubble.end;
      if (!important && (prefs.quiet || held)) return '';
      const text = this.voice.line(what, Object.assign(this.facts(), facts));
      if (!text) return '';
      heard.add(text);
      ms = ms || Math.min(5600, 1600 + 90 * text.length);
      this.bubble = { text, important, start: this.t, end: this.t + ms, shown: -1 };
      const [a, b] = this.job ? [3e3, 7e3] : this.pause;
      this._chatAt = Math.max(this._chatAt, this.t + ms + rand(a, b));
      this._reach = 0;
      const el = this.bubbleEl;
      el.classList.remove('is-on');
      this._spell();
      this.bubble.wide = el.offsetWidth;   // (asking also makes it pop again)
      this.bubble.high = el.offsetHeight;
      el.classList.add('is-on');
      return text;
    }

    hush() {
      this.bubble = null;
      this.bubbleEl.classList.remove('is-on');
    }

    // Letter by letter; the rest is there already, unseen, so that nothing shifts.
    _spell() {
      const b = this.bubble, n = REDUCED ? b.text.length : Math.min(b.text.length, 1 + Math.floor((this.t - b.start) / 28));
      if (n === b.shown) return;
      b.shown = n;
      const [said, unsaid] = this.bubbleEl.children;
      said.textContent = b.text.slice(0, n);
      unsaid.textContent = b.text.slice(n);
    }

    // Where the window has what we call (0, 0): his floor at home, or the page.
    _origin() {
      if (this.away) return this.away.origin();
      const r = this.host.getBoundingClientRect();
      return [r.left, r.bottom];
    }

    // Over whatever he is up to (or under his feet), and inside the window.
    _placeBubble(x, y) {
      const el = this.bubbleEl, s = this.s, { wide, high } = this.bubble, [x0, y0] = this._origin();
      this._reach = Math.max(this.actor.reach(), this._reach - 0.8);
      const middle = x + (BODY_W / 2 + this.actor.pose.ox * this.actor.facing) * s;
      let least = 9 - x0, most = document.documentElement.clientWidth - 12 - x0;
      const other = this.attending && Clawd.beside && Clawd.beside();
      if (other) { if (other.left - x0 > middle) most = other.left - x0 - 12; else least = other.right - x0 + 12; }
      const left = clamp(middle - wide / 2, Math.min(least, most - wide), Math.max(least, most - wide));
      const over = Math.round(y - this._reach * s) - 9, under = !!this.away && y0 + over - high < 6;
      el.classList.toggle('is-under', under);
      el.style.setProperty('--tail', Math.round(clamp(middle - left, 12, wide - 12)) + 'px');
      el.style.transform = `translate(${Math.round(left)}px, ${under ? Math.round(y) + 15 + high : over}px)`;
    }

    _chat() {
      const topics = K.topics(new Date()), special = topics.filter((t) => /^(on |before |lunch|snack|off)/.test(t));
      const each = (keys, w) => Object.fromEntries(keys.map((k) => [k, w]));
      const key = weighted(this.job
        ? Object.assign({ ['at ' + this.job.stage]: 9, 'page any': 4, chat: 3, trivia: 1 }, each(special, 1))
        : Object.assign({ tips: this.tips.length ? 3 : 0, ['page ' + this.page]: 5, 'page hint': this.calm ? 1 : 3,
                          chat: this.calm ? 2 : 8, trivia: this.calm ? 1 : 3, rare: 0.3 }, each(topics, 1), each(special, 3)));
      if (key === 'tips') this.say(pick(this.tips), { important: false });
      else this.say('@' + key);
      if (key === 'rare') Clawd.found('rare');
      if (key.startsWith('on ')) Clawd.found('holiday');
    }

    // Not while somebody is writing, and not to an empty chair.
    _mayChat() {
      const at = document.activeElement;
      return this._inView && !this.asleep && !(at && /^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName) && at.type !== 'checkbox');
    }

    // ---- a moment of his life --------------------------------------------------------
    tick(ms) {
      this.t += ms;
      if (this.game) this.game.tick(ms);
      if (this.state !== 'gone') {
        if (this.byHand) this.byHand(ms);           // carried, falling, squeezed: clawd-play.js
        this.actor.tick(ms);
        if (!this.actor.busy) {
          if (this.state === 'out') this._isGone();
          else if (this.state === 'in') { this.state = 'free'; this._rest = 300; }
          else if (this.state === 'free' && !this.pressed) this._live();
        }
      }
      if (this.bubble) {
        if (this.t >= this.bubble.end) this.hush(); else this._spell();
      } else if (this.state === 'free' && !this.game && !this.actor.busy && this.t >= this._chatAt && !REDUCED) {
        this._chatAt = this.t + 4000;
        if (this._mayChat()) this._chat();
      }
      this.render();
    }

    _live() {
      const since = this.actor.now - this.actor.ended;
      if (this.todo.length) {                       // what comes next does not wait for a long rest
        if (since >= Math.min(this._rest, 600)) { this._rest = 250; this.todo.shift()(); }
      } else if (since >= this._rest) {
        this._next();
      } else {
        this._idle();
      }
    }

    // Standing about: he blinks, and watches the mouse when it is near.
    _idle() {
      if (REDUCED) return;
      const pose = this.actor.pose, now = this.t;
      if (now >= this._blink) this._blink = now + rand(1800, 4600);
      if (this._blink - now > 1700 && now - (this._blink - 4600) < 130) { pose.eyes = 'blink'; return; }
      const r = this.hit.getBoundingClientRect();
      const dx = hand.x - (r.left + r.width / 2), dy = hand.y - (r.top + r.height / 2);
      if (Math.hypot(dx, dy) < 340) {
        if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy) * 0.6) pose.eyes = (dx > 0) === (this.actor.facing > 0) ? 'right' : 'left';
        else pose.eyes = dy < -30 ? 'up' : dy > 60 ? 'down' : 'open';
      } else {
        if (now >= this._glance[1]) this._glance = [pick(['open', 'open', 'open', 'left', 'right', 'up']), now + rand(700, 2200)];
        pose.eyes = this._glance[0];
      }
    }

    // Nothing to do: think of something.
    _next() {
      if (REDUCED) { this._rest = 1e9; return; }
      const tags = K.tags(new Date()), dice = Math.random();
      if (this.game || this.attending) return;
      if (this.away) { this.away.next(); return; }
      if (this.mode === 'track' && this._toGoal()) return;
      if (this.job) {
        if (dice < 0.62 || this.mode !== 'wander') this._help();
        else if (dice < 0.8) this._stroll();
        else this.playFor(new Set(['idle', ...tags]));
        this._rest = rand(300, 1500);
        return;
      }
      if (Date.now() - hand.at > 90e3 && !this.calm) { this.sleepNow(); return; }
      if (this.calm) {
        this.playFor(new Set(['idle', 'break']));
        this._rest = rand(16e3, 42e3);
      } else if (this.mode === 'wander') {
        if (dice < 0.34) this._stroll();
        else if (dice < 0.42) this._chase();
        else this.playFor(new Set(['idle', 'break', ...tags]));
        this._rest = rand(700, 3200);
      } else {
        this.playFor(new Set(['idle', 'break', ...tags]));
        this._rest = rand(3500, 10e3);
      }
    }

    // ---- doing things ------------------------------------------------------------------
    // Is there room for it here, one way round or the other?
    fits(name) {
      const n = needs(name), [a, b] = this._sides();
      return n.up <= (this.away ? 60 : this.headroom) && ((n.back <= a && n.front <= b) || (n.back <= b && n.front <= a));
    }

    // How far he may reach to the left and to the right.
    _sides() {
      if (this.away) return [this.away.room(false) + 9, this.away.room(true) + 9];
      return [this.actor.x + this.margin, this.maxX - this.actor.x + this.margin];
    }

    // Turned so that there is room for it.
    _turn({ back, front }) {
      const [a, b] = this._sides(), right = this.actor.facing > 0;
      const now = right ? back <= a && front <= b : back <= b && front <= a;
      const then = right ? back <= b && front <= a : back <= a && front <= b;
      if (!now && then) this.actor.pose.flip = !this.actor.pose.flip;
    }

    /* One of the acts for that (or of these), not one of the last few. */
    playFor(tags, names) {
      const holiday = HOLIDAYS.filter((h) => tags.has(h)), pool = {}, fresh = {};
      Object.entries(PLAYS.acts).forEach(([name, act]) => {
        const is = (act.for || '').split(' ');
        if (!(names ? names.includes(name) : is.some((t) => tags.has(t))) || !this.fits(name)) return;
        pool[name] = (act.w || 1) * (holiday.some((h) => is.includes(h)) ? 4 : 1);
        if (!this._recent.includes(name)) fresh[name] = pool[name];
      });
      const name = weighted(Object.keys(fresh).length ? fresh : pool);
      if (name) this.play(name);
      return name || '';
    }

    play(name, given = null) {
      this._turn(needs(name));
      this._recent = this._recent.concat(name).slice(-8);
      this.actor.given = given;
      this.actor.play(PLAYS.acts[name].steps, name);
    }

    _stroll() {
      const ahead = this.room(true), behind = this.room(false);
      const turn = ahead < 8 || (behind > 12 && Math.random() < 0.35);
      this._go(Math.min(rand(10, 48), (turn ? behind : ahead) - 1) * (turn ? -1 : 1));
    }

    // That far forward (or back), on foot, at a run or in hops.
    _go(far, fast) {
      const steps = far < 0 ? [{ turn: true, ms: 110 }] : [], dice = Math.random();
      far = Math.abs(far);
      if (far < 3) { this.play('look about'); return; }
      if (fast || dice > 0.86) {
        steps.push({ run: far }, { legs: 'stand', slide: Math.min(3, far / 4), puff: ['dust', 15, 7], ms: 160 });
      } else if (dice < 0.52) {
        steps.push({ walk: far });
      } else {
        const hops = Math.max(1, Math.round(far / 7));
        steps.push({ eyes: 'happy', rep: hops, do: [{ hop: 4, dx: far / hops }, { ms: 60 }] });
      }
      this.actor.play(steps, 'stroll');
    }

    // Runs up to a mouse that lies still on his stage, and is proud of it.
    _chase() {
      const r = this.hit.getBoundingClientRect();
      const far = (hand.x - (r.left + r.width / 2)) / this.s * this.actor.facing;
      if (Date.now() - hand.at < 900 || hand.y < r.top - 120 || hand.y > r.bottom + 30 || Math.abs(far) < 22 || Math.abs(far) > 140) {
        this._stroll();
        return;
      }
      const go = Math.min(Math.abs(far) - 14, this.room(far > 0));
      this.actor.play([...(far < 0 ? [{ turn: true, ms: 110 }] : []), { eyes: 'wide', sign: 'bang', ms: 400 }, { run: go },
                       { arms: 'point', eyes: 'happy', say: '@cursor', hop: 5 }, { ms: 900 }], 'chase');
    }

    // ---- while the app works ---------------------------------------------------------------
    work({ stage, prop, text, detail = '', percent = 0 }) {
      const before = this.job;
      stage = stage || STAGE_OF[prop] || 'crawl';
      this.job = { stage, detail, percent };
      if (before && before.stage === stage) { if (text) this.say(text); return; }
      this.todo = [];
      this._chatAt = this.t + rand(3500, 7000);
      this._now(() => { this._help(); this.say(text || '@at ' + stage); });
    }

    _help() {
      const stage = this.job.stage;
      if (stage === 'check') this.playFor(new Set(), CHECKING);
      else if (!this.playFor(new Set([stage]))) this.playFor(new Set(['idle']));
    }

    // Progress tracks: he should be at `fraction` (0 to 1) of the way.
    trackTo(fraction) {
      this.goal = clamp(fraction, 0, 1);
      if (REDUCED) this.actor.x = this.maxX * this.goal;
    }

    _toGoal(fast) {
      if (this.goal === null) return false;
      const far = this.maxX * this.goal - this.actor.x;
      if (Math.abs(far) < 4) return false;
      this._go(far * this.actor.facing, fast || Math.abs(far) > 60);
      this._rest = 300;
      return true;
    }

    // ---- how he feels ------------------------------------------------------------------------
    // Right away, unless somebody has him in hand.
    _now(what) {
      if (this.state === 'free' && !this.pressed) { this.actor.stop(); what(); } else { this.todo.push(what); }
    }

    _mood(tag, { text, ms, big } = {}) {
      this._now(() => {
        if (!this.playFor(new Set([tag]))) this.play('jump');
        if (text) this.say(text, { ms });
        if (big && !REDUCED) this.actor.burst(34);
      });
    }

    react(kind, data = {}) {
      seen();
      this.wake(true);
      if (this.game && !['say', 'hop', 'progress', 'rest'].includes(kind)) this.game.end();
      switch (kind) {
        case 'cheer':
          this.job = null;
          this.todo = [];
          if (this.mode === 'track' && this.goal !== null && !REDUCED) this._now(() => this._toGoal(true));
          if (this.actor.busy) this.todo.push(() => this._mood('cheer', data)); else this._mood('cheer', data);
          break;
        case 'sad': case 'dizzy':
          this.job = null;
          this.todo = [];
          this._mood(kind, data);
          break;
        case 'wave': case 'surprise': case 'love':
          this._mood(kind, data);
          break;
        case 'think':
          if (data.prop) this.work(Object.assign({}, data, { stage: 'check', text: data.text || '@look check' }));
          else this._mood('ask', data);
          break;
        case 'work': this.work(data); break;
        case 'progress': if (this.job) Object.assign(this.job, data); break;
        case 'rest':
          this.todo = [];
          if (this.job && this.state === 'free') this.actor.stop();
          this.job = null;
          break;
        case 'say': case 'hop':
          if (data.text) this.say(data.text, { ms: data.ms || (kind === 'hop' ? 2400 : 0) });
          else if (data.line) this.say('@' + data.line, { facts: data });
          if (this.state === 'free' && !this.pressed && !this.actor.busy) {
            this.actor.play([{ eyes: 'happy', hop: data.text ? 5 : 4 }, { ms: 130 }], 'hop');
          }
          break;
        default:
      }
    }

    // A click, or the keyboard.
    poke() {
      seen();
      if (this.asleep) { this.wake(); return; }
      if (this.state !== 'free') return;
      this._rest = 600;
      this.playFor(new Set(['poke']));
      if (this.actor.playing === 'tickle') return;
      this.say(this.job && this.job.percent && Math.random() < 0.4 ? '@status'
        : this.tips.length && Math.random() < 0.4 ? pick(this.tips) : '@poke', { important: !prefs.quiet });
    }

    sleepNow() {
      if (this.asleep || REDUCED) return;
      this.asleep = true;
      this.actor.play([{ eyes: 'tired', mouth: 'o', arms: 'high', say: '@yawn', ms: 1300 },
                       { arms: 'down', mouth: null, hat: 'night', legs: 'sit', dy: 1, eyes: 'blink', ms: 700 },
                       { rep: 99999, do: [{ eyes: 'sleep', sign: ['zed', 1700], ms: 2900 }] }], 'asleep');
    }

    wake(quietly) {
      if (!this.asleep) return;
      this.asleep = false;
      this.actor.stop();
      if (quietly) return;
      Clawd.found('wake');
      this.play(pick(['stretch', 'surprise', 'yawn']));
      this.say('@wake up');
    }

    // ---- coming and going ------------------------------------------------------------------------
    come(how) {
      const ways = this._ways('enter');
      this.actor.stop();
      this.actor.pose.hide = false;
      this.state = 'in';
      if (REDUCED) { this.actor.play([{ ms: 1 }], 'enter'); return; }
      this.actor.play(PLAYS.enter[how || weighted(ways)].steps, 'enter');
    }

    /* Away with him; `then` once he is gone. */
    leave(how, then) {
      this.actor.stop();
      this.todo = [];
      this.state = 'out';
      this._gone = then || null;
      const name = PLAYS.leave[how] ? how : weighted(this._ways('leave'));
      this._turn(needs(name, 'leave'));
      this.actor.play(REDUCED ? [{ hide: true, ms: 1 }] : PLAYS.leave[name].steps, 'leave');
    }

    _ways(group) {
      const tags = K.tags(new Date());
      return Object.fromEntries(Object.entries(PLAYS[group])
        .filter(([, a]) => (a.for || '').split(' ').filter(Boolean).every((t) => tags.has(t) || (t === 'high' && this.mode === 'wander')))
        .map(([n, a]) => [n, a.w || 1]));
    }

    _isGone() {
      this.state = 'gone';
      this.actor.pose.hide = true;
      const then = this._gone;
      this._gone = null;
      if (then) then();
    }

    destroy() {
      this.el.remove();
      this.bubbleEl.remove();
      const i = all.indexOf(this);
      if (i >= 0) all.splice(i, 1);
    }
  }

  // ---- page-wide -------------------------------------------------------------
  // also: whatever else moves with him (a parade); found: a secret came out (clawd-eggs.js).
  Object.assign(Clawd, { all, REDUCED, frame, prefs, hand, rand, pick, weighted, also: new Set(), found: () => {} });
  Clawd.primary = () => all.find((c) => 'clawdPrimary' in c.host.dataset) || all[0] || null;
  Clawd.emit = (kind, data) => { document.dispatchEvent(new CustomEvent('clawd', { detail: { kind, data: data || {} } })); };
  document.addEventListener('clawd', (ev) => {
    const c = Clawd.primary();
    if (c && ev.detail) c.react(ev.detail.kind, ev.detail.data);
  });

  /* Paint one still frame onto any canvas (splash, dialogs). */
  Clawd.paint = (canvas, pose) => {
    canvas.width = CROP[2];
    canvas.height = CROP[3];
    paint(canvas.getContext('2d'), frame(Object.assign({ hat: prefs.hat, wear: prefs.wear }, pose)), CROP);
  };

  /* New clothes or manners: for every Clawd here, and the one on the desktop. */
  Clawd.change = (news) => {
    Object.assign(prefs, news);
    all.forEach((c) => { c.dress(); if (prefs.quiet) c.hush(); });
    const body = Object.fromEntries(Object.entries(news).map(([k, v]) => [k, v === null ? '' : v]));
    return fetch('/api/clawd', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .catch(() => null);
  };

  Clawd.boot = (root) => {
    (root || document).querySelectorAll('[data-clawd]').forEach((host) => {
      if (!host._clawd) host._clawd = new Clawd(host);
    });
  };

  // Some thirty moments a second; none while the tab is in the background.
  let last = 0;
  function loop(now) {
    requestAnimationFrame(loop);
    if (now - last < 30) return;
    const ms = Math.min(120, now - last);
    last = now;
    all.slice().forEach((c) => c.tick(ms));
    Clawd.also.forEach((f) => f(ms));
  }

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
  function bootAll() { PixelIcons.render(); Clawd.boot(); }
  bootAll();
  if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', bootAll); }
  requestAnimationFrame(loop);

  // Keep him on stage when the window is resized.
  window.addEventListener('resize', () => all.forEach((c) => { if (!c.away) c.actor.x = Math.min(c.actor.x, c.maxX); }));
})();
