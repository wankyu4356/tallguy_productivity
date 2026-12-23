/* Clawd's box: snacks, games, clothes and his notebook of secrets.
 *
 * Opens with the right mouse button (or the menu key) on him, and with
 * anything that has data-clawd-box. The names of what is in it are in
 * clawd-lines.js ("things"), the secrets in clawd-eggs.js. Games on the page
 * itself (hide and seek, the ball) lead him by hand: his state is "led".
 */
(function () {
  'use strict';

  const C = window.Clawd, K = window.ClawdCore;
  const { BODY_W, BODY_H, BOOK, CROP, paintThing } = K;
  const { rand, pick, hand, prefs, REDUCED } = C;
  const { things: THINGS, lines: LINES } = BOOK;
  const root = document.documentElement;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  function make(tag, cls = '', text = '') {
    const e = document.createElement(tag);
    if (tag === 'button') e.type = 'button';
    if (cls) e.className = cls;
    if (text) e.textContent = text;
    return e;
  }

  /* One of the drawings, as big as fits into so many pixels. */
  function picture(group, name, wide = 48, high = 39) {
    const c = make('canvas');
    c.setAttribute('aria-hidden', 'true');
    paintThing(c, group, name);
    c.style.width = c.width * clamp(Math.floor(Math.min(wide / c.width, high / c.height)), 1, 3) + 'px';
    return c;
  }

  function tile(art, name, act, on) {
    const b = make('button', 'cb-tile');
    b.append(picture(...art), make('span', '', name));
    if (on !== undefined) b.setAttribute('aria-pressed', String(on));
    b.addEventListener('click', () => act(b));
    return b;
  }

  // ---- what he does for the box -----------------------------------------------------
  Object.assign(C.prototype, {
    feed(food) {
      this._now(() => {
        this.meals = (this.meals || []).filter((t) => this.t - t < 180e3).concat(this.t);
        const full = this.meals.length >= 5;
        this.play(full ? 'stuffed' : 'eat', food);
        if (full) C.found('full'); else this.todo.unshift(() => this.say('@eat ' + food));
      });
    },

    perform(name) {
      this._now(() => { this.play(name); });
    },

    wearThis(kind, name) {
      C.change({ [kind]: name });
      this._now(() => {
        this.actor.puff('poof', -1, -8);
        this.play(name ? pick(['wink', 'twirl', 'jump']) : 'stretch');
        this.say(name ? '@dress' : '@undress');
      });
    }
  });

  // ---- the box -------------------------------------------------------------------------
  const TABS = { snacks: '간식', games: '놀이', clothes: '옷장', notes: '수첩' };
  const box = make('div', 'clawd-box');
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-label', 'Clawd 상자');
  box.hidden = true;
  box.innerHTML = '<div class="cb-head"><canvas aria-hidden="true"></canvas><strong>Clawd 상자</strong>' +
    '<button type="button" class="cb-x" aria-label="상자 닫기">닫기</button></div>' +
    '<div class="cb-tabs" role="tablist"></div><div class="cb-body" role="tabpanel"></div><div class="cb-foot"></div>';
  document.body.appendChild(box);
  const [head, tabs, body, foot] = box.children;

  let him = null;                       // whose box it is
  let last = 'snacks';                  // the page of it that was open
  let timers = [];
  let onLeave = null;                   // a game in the box tidies up
  let desk = null;                      // what the app knows of the Clawd on the desktop

  const later = (ms, what) => { timers.push(setTimeout(what, ms)); };
  function tidy() {
    timers.forEach(clearTimeout);
    timers = [];
    const f = onLeave;
    onLeave = null;
    if (f) f();
  }

  Object.entries(TABS).forEach(([id, name]) => {
    const b = make('button', '', name);
    b.setAttribute('role', 'tab');
    b.dataset.tab = id;
    b.addEventListener('click', () => show(id));
    tabs.append(b);
  });
  tabs.addEventListener('keydown', (ev) => {
    const way = { ArrowRight: 1, ArrowLeft: -1 }[ev.key], list = [...tabs.children];
    if (!way) return;
    const next = list[(list.indexOf(document.activeElement) + way + list.length) % list.length];
    next.focus();
    show(next.dataset.tab);
  });

  function show(id) {
    tidy();
    last = id;
    [...tabs.children].forEach((b) => {
      const on = b.dataset.tab === id;
      b.setAttribute('aria-selected', String(on));
      b.tabIndex = on ? 0 : -1;
    });
    body.className = 'cb-body is-' + id;
    body.replaceChildren(...{ snacks, games, clothes, notes }[id]());
    body.scrollTop = 0;
    place();
  }

  // A game has the body to itself; one button leads back.
  function view(title, build) {
    tidy();
    const bar = make('div', 'cb-bar'), back = make('button', 'cb-back', '◀ 놀이'), room = make('div', 'cb-game');
    back.addEventListener('click', () => show('games'));
    bar.append(back, make('strong', '', title));
    body.className = 'cb-body is-game';
    body.replaceChildren(bar, room);
    build(room);
    place();
  }

  function open(whose, tab, byKey) {
    if (whose.game) whose.game.end();
    him = whose;
    him.wake(true);
    him.attending = true;
    C.paint(head.firstChild, { eyes: 'happy', arms: 'wave2' });
    box.hidden = false;
    footer();
    show(tab || last);
    if (byKey) tabs.querySelector('[aria-selected="true"]').focus();
    if (desk === null) {
      fetch('/api/clawd').then((r) => r.json()).then((d) => { desk = d; footer(); place(); }).catch(() => { desk = {}; });
    }
  }

  function close(focus) {
    if (box.hidden) return;
    tidy();
    box.hidden = true;
    him.attending = false;
    if (focus && him.hit.tabIndex >= 0) him.hit.focus();
  }

  // Beside him, inside the window.
  function place() {
    const r = him.hit.getBoundingClientRect(), w = box.offsetWidth, h = box.offsetHeight;
    let x = r.right + 24;
    if (x + w > root.clientWidth - 15) x = r.left - 24 - w;
    if (x < 12) x = clamp(r.left + r.width / 2 - w / 2, 12, root.clientWidth - 15 - w);
    box.style.left = Math.round(x) + 'px';
    box.style.top = Math.round(clamp(r.bottom - h, 12, Math.max(12, root.clientHeight - h - 18))) + 'px';
  }

  head.querySelector('.cb-x').addEventListener('click', () => close(true));
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && !box.hidden) { ev.stopPropagation(); close(true); }
  });
  window.addEventListener('pointerdown', (ev) => {
    if (box.hidden || box.contains(ev.target) || (him && him.el.contains(ev.target)) || ev.target.closest('[data-clawd-box]')) return;
    close();
  });
  window.addEventListener('resize', () => { if (!box.hidden) place(); });
  document.addEventListener('contextmenu', (ev) => {
    const hit = ev.target.closest && ev.target.closest('.clawd-hit'), c = hit && C.all.find((o) => o.hit === hit);
    if (!c) return;
    ev.preventDefault();
    if (c.pressed) c.release();
    if (c.state === 'free' || c.state === 'in') open(c, null, ev.button !== 2);
  });
  document.addEventListener('click', (ev) => {
    const b = ev.target.closest && ev.target.closest('[data-clawd-box]');
    if (!b || !C.primary()) return;
    if (box.hidden) open(C.primary(), null, ev.detail === 0); else close();
  });

  // ---- what is in it ---------------------------------------------------------------------
  const snacks = () => Object.entries(THINGS.snacks).map(([id, name]) => tile(['props', id], name, () => him.feed(id)));

  const ICONS = { dance: ['signs', 'note'], sing: ['props', 'mic'], juggle: ['items', 'ballY'], magic: ['props', 'wand'],
                  roll: ['signs', 'spin'], skate: ['items', 'skate'], bubbles: ['items', 'bubble'], hero: ['wear', 'cape'],
                  peekaboo: ['signs', 'heart'], uke: ['props', 'uke'], nap: ['items', 'pillow'] };
  const PLAY = {
    hide: ['숨바꼭질', ['props', 'binos'], () => { const h = him; close(); h.game = new Hide(h); }],
    rps: ['가위바위보', ['signs', 'vee'], () => view('가위바위보', rps)],
    cham: ['참참참', ['signs', 'ways'], () => view('참참참', cham)],
    hats: ['모자 찾기', ['hats', 'tophat'], () => view('모자 찾기', hats), true],
    ball: ['공 던지기', ['items', 'ball'], () => { const h = him; close(); h.game = new Fetch(h); }, true],
    cookie: ['오늘의 운세', ['signs', 'cookie'], () => view('오늘의 운세', cookie)],
    photo: ['사진 찍기', ['props', 'camera'], () => view('사진 찍기', photo)]
  };

  function games() {
    return [
      ...Object.values(PLAY).filter((g) => !(REDUCED && g[3])).map(([name, art, act]) => {
        const t = tile(art, name, act);
        t.classList.add('is-game');
        return t;
      }),
      ...Object.entries(THINGS.games).map(([id, name]) => tile(ICONS[id], name, () => him.perform(id)))
    ];
  }

  function clothes() {
    const found = C.secrets ? C.secrets.count() : 0;
    const worn = (kind, group, name, label) => {
      const art = name ? [group, name] : ['signs', 'swirl'];
      const t = tile(art, label, (b) => {
        const on = b.getAttribute('aria-pressed') === 'true' ? null : name;
        him.wearThis(kind, on);
        body.querySelectorAll(`[data-kind="${kind}"]`).forEach((o) => o.setAttribute('aria-pressed', String(on !== null && o === b)));
      }, prefs[kind] === name);
      t.dataset.kind = kind;
      return t;
    };
    const locked = ([id, [name, after]]) => {
      if (found >= after) return worn('hat', 'hats', id, name);
      const t = make('button', 'cb-tile is-locked');
      t.append(make('b', '', '?'), make('span', '', `비밀 ${after}개`));
      t.setAttribute('aria-label', `아직 잠긴 모자. 비밀을 ${after}개 찾으면 열려요`);
      t.addEventListener('click', () => him.say('@locked', { important: true }));
      return t;
    };
    return [
      ...Object.entries(THINGS.clothes).map(([id, name]) => worn('hat', 'hats', id, name)),
      ...Object.entries(THINGS.finds).map(locked),
      ...Object.entries(THINGS.extras).map(([id, name]) => worn('wear', 'wear', id, name))
    ];
  }

  function notes() {
    const all = C.secrets ? C.secrets.all() : [], n = all.filter((s) => s.found).length;
    const top = make('p', 'cb-say', `찾은 비밀 ${n} / ${all.length}`), hint = make('p', 'cb-hint', '물음표를 누르면 귀띔해 드려요.');
    const bar = make('div', 'cb-count');
    bar.style.setProperty('--done', `${Math.round(n / Math.max(1, all.length) * 100)}%`);
    const list = make('div', 'cb-grid');
    all.forEach((s) => {
      const t = s.found ? tile(s.art, s.name, () => { hint.textContent = `${s.name}: ${s.told}`; })
        : Object.assign(make('button', 'cb-tile is-locked'), { innerHTML: '<b>?</b><span>아직</span>' });
      if (!s.found) {
        t.setAttribute('aria-label', '아직 못 찾은 비밀. 귀띔 듣기');
        t.addEventListener('click', () => { hint.textContent = '귀띔: ' + s.hint; });
      }
      list.append(t);
    });
    return [top, bar, list, hint];
  }

  function footer() {
    const quiet = make('button', 'cb-chip', '조용히 있기');
    quiet.setAttribute('aria-pressed', String(prefs.quiet));
    quiet.addEventListener('click', () => {
      C.change({ quiet: !prefs.quiet });
      quiet.setAttribute('aria-pressed', String(prefs.quiet));
      him.say(prefs.quiet ? '@quiet' : '@talk again', { important: true });
    });
    const sleep = make('button', 'cb-chip', '재우기');
    sleep.addEventListener('click', () => { const h = him; close(); h._now(() => h.sleepNow()); });
    foot.replaceChildren(quiet, ...(REDUCED ? [] : [sleep]));
    if (him.away) {
      const home = make('button', 'cb-chip', '집으로');
      home.addEventListener('click', () => { const h = him; close(); h.goHome(); });
      foot.append(home);
    }
    if (desk && desk.possible) {
      const out = make('button', 'cb-chip', '바탕화면으로');
      out.addEventListener('click', () => { const h = him; close(); toDesktop(h); });
      foot.append(out);
    }
  }

  /* Out onto the desktop with him; the one on the page comes back after a while. */
  function toDesktop(whose) {
    return fetch('/api/clawd/call', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
      .then((r) => r.json()).then((d) => {
        if (!d.ok) { whose.say(d.message || '지금은 못 나가요.', { ms: 4000 }); return d; }
        whose.say('@to desktop', { important: true });
        whose._rest = 1500;
        whose.actor.stop();
        whose.todo = [() => whose.leave(null, () => setTimeout(() => {
          if (whose.state === 'gone') whose.appear('@twin');
        }, 25e3))];
        return d;
      }).catch(() => ({ ok: false }));
  }

  // ---- 가위바위보, 참참참 -------------------------------------------------------------------
  // One choice, three beats, and what came of it.
  function duel(room, { choices, ask, lines, beat, verdict, words, streak }) {
    const say = make('p', 'cb-say', ask), row = make('div', 'cb-row'), score = make('p', 'cb-hint', '');
    const tally = [0, 0, 0];
    let busy = false, run = 0;
    Object.entries(choices).forEach(([id, [name, art]]) => row.append(tile(art, name, () => {
      if (busy) return;
      busy = true;
      row.classList.add('is-busy');
      [...row.children].forEach((b, i) => b.classList.toggle('is-mine', Object.keys(choices)[i] === id));
      const his = pick(Object.keys(choices)), how = verdict(id, his);       // 0 won, 1 lost, 2 a draw (the person)
      say.textContent = words;
      him._now(() => {
        him.actor.play([...beat, ...lines.show(his), { ms: 500 }], 'duel');
        him.say('@' + lines.start, { important: true, ms: 1200 });
      });
      later(1450, () => {
        tally[how]++;
        run = how === 0 ? run + 1 : 0;
        say.textContent = `나는 ${name}, Clawd는 ${choices[his][0]}! ${['이겼어요!', '졌어요.', '비겼어요.'][how]}`;
        score.textContent = `${tally[0]}승 ${tally[1]}패` + (tally[2] ? ` ${tally[2]}무` : '');
      });
      later(2000, () => {
        him._now(() => {
          him.playFor(new Set([['sad', 'cheer', 'surprise'][how]]));
          him.say('@' + (run === 3 ? 'streak' : lines.after[how]), { important: true });
        });
        if (run === 3 && streak) C.found(streak);
        busy = false;
        row.classList.remove('is-busy');
      });
    })));
    room.append(say, row, score);
  }

  const rps = (room) => {
    const beats = { vee: 'palm', fist: 'vee', palm: 'fist' };
    him.say('@rps go', { important: true });
    duel(room, {
      ask: '무엇을 낼까요?', words: '가위… 바위… 보!',
      choices: { vee: ['가위', ['signs', 'vee']], fist: ['바위', ['signs', 'fist']], palm: ['보', ['signs', 'palm']] },
      beat: ['vee', 'fist', 'palm'].flatMap((s) => [{ arms: 'high', sq: -1, sign: [s, 330], ms: 170 }, { arms: 'up', sq: 1, ms: 170 }]),
      lines: { start: 'rps', after: ['rps lose', 'rps win', 'rps draw'],
               show: (his) => [{ sq: 0, arms: 'high', eyes: 'wide', sign: [his, 1500], hop: 4 }] },
      verdict: (mine, his) => (mine === his ? 2 : beats[mine] === his ? 0 : 1), streak: 'rps'
    });
  };

  const cham = (room) => {
    // He turns his head: left or right as the person sees it.
    const turned = (way) => [{ flip: way === 'left', eyes: 'wide', lean: 2, arms: 'point', ms: 1300 }, { lean: 0, arms: 'down', ms: 200 }];
    duel(room, {
      ask: 'Clawd가 고개를 돌릴 쪽을 맞혀 보세요.', words: '참… 참… 참!',
      choices: { left: ['왼쪽', ['signs', 'ways']], right: ['오른쪽', ['signs', 'ways']] },
      beat: [0, 1, 2].flatMap((i) => [{ eyes: 'squint', arms: 'hold', lean: i % 2 ? 1 : -1, ms: 170 }, { lean: 0, ms: 170 }]),
      lines: { start: 'cham', after: ['cham caught', 'cham safe', ''], show: turned },
      verdict: (mine, his) => (mine === his ? 0 : 1)
    });
    room.querySelectorAll('canvas').forEach((c, i) => {
      const him2 = K.frame({ flip: !i, arms: 'point', eyes: 'right' });
      c.width = CROP[2] + 4;
      c.height = CROP[3] - 6;
      K.paint(c.getContext('2d'), him2, [CROP[0] - 2, CROP[1] + 6, c.width, c.height]);
      c.style.width = c.width * 2 + 'px';
    });
  };

  // ---- 모자 찾기 -----------------------------------------------------------------------------
  function hats(room) {
    const say = make('p', 'cb-say', ''), table = make('div', 'cb-table'), again = make('button', 'cb-chip', '시작!');
    const slots = [15, 117, 219], face = make('canvas', 'cb-hidden-him');
    const list = [0, 1, 2].map((i) => {
      const b = make('button', 'cb-hat');
      const c = make('canvas');
      paintThing(c, 'items', 'bighat');
      c.style.width = c.width * 3 + 'px';
      b.append(c);
      b.disabled = true;
      b.addEventListener('click', () => choose(b));
      b.at = i;
      return b;
    });
    let there = null, level = 1;
    const sit = () => list.forEach((b) => {
      b.style.left = slots[b.at] + 'px';
      b.setAttribute('aria-label', ['왼쪽', '가운데', '오른쪽'][b.at] + ' 모자');
    });
    C.paint(face, { eyes: 'happy' });
    face.style.width = face.width * 2 + 'px';
    table.append(face, ...list);
    room.append(say, table, again);
    sit();
    const h = him;
    say.textContent = h.voice.pick('hats');
    h._now(() => h.leave('tophat'));
    onLeave = () => { if (h.state === 'gone' || h.state === 'out') { h.state = 'gone'; h.appear(); } };

    const lift = (b, up) => b.classList.toggle('is-up', up);
    const show = (b) => { face.style.left = slots[b.at] + 13 + 'px'; };

    function deal() {
      again.hidden = true;
      table.classList.remove('is-done');
      there = pick(list);
      list.forEach((b) => { b.disabled = true; lift(b, false); });
      face.hidden = false;
      show(there);
      lift(there, true);
      say.textContent = '이 모자에 숨을게요. 잘 보세요!';
      later(1100, () => lift(there, false));
      const every = Math.max(190, 470 - level * 45), swaps = 4 + level;
      later(1500, () => { face.hidden = true; table.style.setProperty('--swap', every - 40 + 'ms'); });
      for (let i = 0; i < swaps; i++) {
        later(1600 + i * every, () => {
          const [a, b] = list.slice().sort(() => Math.random() - 0.5);
          [a.at, b.at] = [b.at, a.at];
          a.style.zIndex = 2;
          b.style.zIndex = 1;
          sit();
        });
      }
      later(1650 + swaps * every, () => {
        say.textContent = '어느 모자일까요?';
        list.forEach((b) => { b.disabled = false; });
      });
    }

    function choose(b) {
      const right = b === there;
      list.forEach((o) => { o.disabled = true; });
      face.hidden = false;
      C.paint(face, { eyes: right ? 'wide' : 'happy', arms: 'high' });
      show(there);
      lift(b, true);
      later(right ? 0 : 600, () => lift(there, true));
      say.textContent = h.voice.pick(right ? 'hats found' : 'hats miss');
      level = right ? Math.min(6, level + 1) : 1;
      if (right && level === 6) C.found('hats');
      again.textContent = right ? `더 빠르게! (${level}단계)` : '한 번 더';
      later(700, () => { again.hidden = false; again.focus({ preventScroll: true }); });
    }
    again.addEventListener('click', deal);
  }

  // ---- 오늘의 운세 ---------------------------------------------------------------------------
  const today = () => { const d = new Date(); return [d.getFullYear(), d.getMonth() + 1, d.getDate()]; };

  // The same all day long, but not the same for everybody.
  function dayNumber(what) {
    let salt = '';
    try {
      salt = localStorage.getItem('clawd-salt') || String(Math.random());
      localStorage.setItem('clawd-salt', salt);
    } catch (_) { /* private mode */ }
    let h = 2166136261;
    for (const c of today().join('-') + what + salt) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
    return h >>> 0;
  }

  function cookie(room) {
    const text = LINES.fortune[dayNumber('fortune') % LINES.fortune.length];
    const names = Object.keys(THINGS.snacks), snack = names[dayNumber('snack') % names.length];
    const colors = ['하늘색', '노란색', '주황색', '초록색', '보라색', '분홍색', '벽돌색'];
    const slip = make('div', 'cb-slip'), facts = make('div', 'cb-row');
    slip.append(make('small', '', today().join('. ')), make('p', '', text));
    facts.append(tile(['props', snack], '행운의 간식', () => him.feed(snack)));
    const number = make('div', 'cb-lucky'), color = make('div', 'cb-lucky');
    number.append(make('b', '', String(dayNumber('number') % 45 + 1)), make('span', '', '행운의 숫자'));
    const c = dayNumber('color') % colors.length;
    const dot = make('i', 'is-c' + c);
    dot.title = colors[c];
    color.append(dot, make('span', '', '행운의 색'));
    facts.append(number, color);
    him._now(() => {
      him.actor.play([{ sign: ['cookie', 1500], arms: 'high', eyes: 'happy', hop: 4 }, { ms: 1200 },
                      { prop: 'paper', arms: 'hold', eyes: 'down', puff: ['twinkle', 15, -8], ms: 3200 }, { prop: null, eyes: 'happy', ms: 500 }], 'cookie');
      him.say('@cookie', { important: true, ms: 1700 });
    });
    slip.classList.add('is-folded');
    later(1500, () => { slip.classList.remove('is-folded'); });
    room.append(slip, facts);
  }

  // ---- 사진 찍기 -------------------------------------------------------------------------------
  const SCENES = [
    { sky: ['#9FCBEA', '#C9E4F5'], ground: ['#5FA05A', '#C99D63'], stars: 0 },
    { sky: ['#2B2F55', '#4A4C7C'], ground: ['#3A6B37', '#7A5F3E'], stars: 26 },
    { sky: ['#F7D9B0', '#FBE9CF'], ground: ['#C98A1B', '#9A6A45'], stars: 0 },
    { sky: ['#E9C6D3', '#F6E3EA'], ground: ['#8D6CC0', '#5F4590'], stars: 0 }
  ];
  const POSES = [{ eyes: 'happy', arms: 'wave2' }, { eyes: 'wink', arms: 'up', mouth: 'smile' }, { eyes: 'star', arms: 'high' },
                 { eyes: 'love', arms: 'hold' }, { eyes: 'happy', arms: 'high', mouth: 'open' }, { eyes: 'open', mouth: 'cat', arms: 'wave1' }];

  function photo(room) {
    const say = make('p', 'cb-say', '하나, 둘…'), frame = make('div', 'cb-photo'), row = make('div', 'cb-row');
    const again = make('button', 'cb-chip', '다시 찍기'), save = make('a', 'cb-chip', '저장하기');
    row.append(save, again);
    row.hidden = true;
    room.append(say, frame, row);
    const shoot = () => {
      row.hidden = true;
      say.textContent = '하나, 둘…';
      frame.replaceChildren();
      him._now(() => { him.play('selfie'); });
      later(REDUCED ? 100 : 1700, () => {
        const c = develop();
        frame.replaceChildren(c);
        frame.classList.remove('is-new');
        void frame.offsetWidth;
        frame.classList.add('is-new');
        save.href = c.toDataURL('image/png');
        save.download = `clawd-${today().map((n) => String(n).padStart(2, '0')).join('')}.png`;
        say.textContent = '찰칵! 마음에 드세요?';
        row.hidden = false;
        him.todo.push(() => him.say('@photo taken', { important: true }));
        place();
      });
    };
    again.addEventListener('click', shoot);
    shoot();
  }

  /* A picture of him in what he wears, on white paper with the date under it. */
  function develop() {
    const S = 8, W = 60, H = 46, edge = 4, foot = 13;                    // in art pixels; shown at half its size
    const c = make('canvas'), g = c.getContext('2d'), scene = pick(SCENES), dot = (x, y, w, h, color) => {
      g.fillStyle = color;
      g.fillRect((x + edge) * S, (y + edge) * S, w * S, h * S);
    };
    c.width = (W + 2 * edge) * S;
    c.height = (H + edge + foot) * S;
    g.fillStyle = '#FFFDF7';
    g.fillRect(0, 0, c.width, c.height);
    dot(0, 0, W, 22, scene.sky[0]);
    dot(0, 22, W, 16, scene.sky[1]);
    dot(0, 37, W, 2, scene.ground[0]);
    dot(0, 39, W, H - 39, scene.ground[1]);
    for (let i = 0; i < scene.stars; i++) dot(Math.floor(rand(1, W - 1)), Math.floor(rand(1, 34)), 1, 1, i % 3 ? '#F6EEDF' : '#F2B33D');
    if (!scene.stars) for (let i = 0; i < 34; i++) dot(Math.floor(rand(1, W - 2)), Math.floor(rand(1, 36)), pick([1, 2]), 1, pick(['#D97757', '#F2B33D', '#4E7FB8', '#5FA05A', '#FFFFFF']));
    // He himself, on a canvas of his own first: the paper must show through around him.
    const small = make('canvas');
    small.width = K.W;
    small.height = K.H;
    K.paint(small.getContext('2d'), K.frame(Object.assign({}, him.actor.base, pick(POSES), { sq: 0 })));
    g.imageSmoothingEnabled = false;
    g.drawImage(small, (edge + W / 2 - K.BX - BODY_W / 2) * S, (edge + 38 - K.BY - BODY_H) * S, K.W * S, K.H * S);
    g.fillStyle = '#2B2118';
    g.font = '24px Galmuri11, sans-serif';
    const words = `${today().join('. ')}.  Clawd`;
    g.fillText(words, Math.round((c.width - g.measureText(words).width) / 4) * 2, (edge + H + 8) * S);
    c.setAttribute('role', 'img');
    c.setAttribute('aria-label', 'Clawd 사진');
    return c;
  }

  // ---- 숨바꼭질: on the page itself -------------------------------------------------------------
  /* He hides behind the edges of cards and peeps out here and there. */
  class Hide {
    constructor(whose) {
      this.him = whose;
      this.peeps = 0;
      this.phase = 'going';
      whose.say('@hide', { important: true });
      whose.attending = false;
      whose._now(() => whose.actor.play([{ eyes: 'happy', arms: 'wave2', ms: 900 }], 'hide'));
      whose.todo = [() => whose.leave('poof', () => {
        if (!whose.away) whose.away = new C.Away(whose);
        whose.away.stand(null);
        whose.state = 'led';
        whose.actor.pose.hide = true;
        this.from = performance.now();
        this.next(900);
      })];
    }

    next(wait) {
      this.phase = 'hidden';
      this.at = this.him.t + wait;
      this.spot = null;
    }

    // Somewhere on an edge that can be seen, and not where he was.
    choose() {
      const s = this.him.s, list = C.edges(this.him).filter((e) => e.kind !== 'home').map((e) => [e, C.measure(e)])
        .filter(([, m]) => m && m.top - window.scrollY > 63 + 12 * s && m.top - window.scrollY <= root.clientHeight && m.right - m.left > 30 * s);
      const other = list.filter(([e]) => e.el !== this.was || list.length === 1), [edge, m] = pick(other.length ? other : list);
      this.was = edge.el;
      this.spot = { edge, x: rand(m.left + 4 * s, m.right - (BODY_W + 4) * s) - m.left };
    }

    tick() {
      const h = this.him, t = h.t;
      if (h.state !== 'led') return;
      if (this.phase === 'hidden') {
        if (!this.spot && t > this.at - 500) {
          this.choose();
          this.sink(11);
          if (this.peeps && Math.random() < 0.35) h.say('@hide hint', { important: true, ms: 1500 });
        }
        if (t < this.at) return;
        if (this.peeps === 8) { this.out('@hide lost', false); return; }
        this.phase = 'up';
        this.at = t;
        this.stay = Math.max(900, rand(1500, 2500) - this.peeps * 90);
      }
      const p = h.actor.pose, since = t - this.at, deep = 4;
      p.hide = false;
      p.eyes = since < 500 ? 'left' : since < 900 ? 'right' : Math.floor(since / 350) % 5 ? 'open' : 'blink';
      if (REDUCED) this.sink(deep);
      else if (since < 220) this.sink(11 - (11 - deep) * since / 220);
      else if (since < this.stay) this.sink(deep);
      else this.sink(deep + (11 - deep) * Math.min(1, (since - this.stay) / 160));
      if (since > this.stay + 160) {
        p.hide = true;
        this.peeps++;
        this.next(rand(500, 1400));
      }
    }

    // So many art pixels of him are behind the edge.
    sink(deep) {
      const { him: h, spot } = this, m = C.measure(spot.edge);
      if (!m) { this.next(300); return; }
      const d = Math.round(deep);
      h.away.stand(null);
      h.away.place(m.left + spot.x, m.top + d * h.s);
      h.actor.pose.clip = BODY_H - d;
      h.hit.style.bottom = d * h.s + 'px';              // only what can be seen takes the click
    }

    pressed() {
      if (this.him.state === 'led' && !this.him.actor.pose.hide) this.out('@hide found', true);
      return true;
    }

    out(line, found) {
      const h = this.him, spot = this.spot, m = C.measure(spot.edge) || C.measure(C.onFloor());
      const seconds = Math.max(1, Math.round((performance.now() - this.from) / 1000));
      this.done();
      h.away.place(m.left + spot.x, m.top);
      h.away.stand(spot.edge);
      h.away.until = h.t + 6000;
      h.play(found ? pick(['surprisebig', 'surprise', 'startle']) : 'cheerspin');
      h.say(line, { important: true });
      if (found) {
        h.todo = [() => { h.play('wink'); h.say(seconds <= 60 ? `${seconds}초 만에 찾으셨어요!` : '드디어 찾으셨네요!', { ms: 2600 }); }];
        if (seconds <= 4) C.found('hide');
      }
      h.todo.push(() => h.goHome());
    }

    done() {
      const h = this.him;
      h.game = null;
      h.hit.style.bottom = '';
      h.actor.stop();
      h.actor.pose.hide = false;
      h.actor.pose.clip = null;
      h.state = 'free';
    }

    end() {
      if (this.him.state === 'led') { this.done(); this.him.homeAtOnce(); } else { this.him.game = null; }
    }
  }

  // ---- 공 던지기: along the bottom of the window ---------------------------------------------------
  class Fetch {
    constructor(whose) {
      this.him = whose;
      this.caught = 0;
      this.ball = null;                 // {x, y, vx, vy, at: hand, air, his, back}
      this.idle = 0;
      this.trail = [];
      this.up = 0;                      // how fast he goes up when he jumps for it
      whose.attending = false;
      const cover = this.cover = make('div', 'clawd-throw'), chip = make('div', 'clawd-chip');
      this.score = make('span', '', '공을 끌었다가 던지세요');
      const stop = make('button', 'cb-chip', '그만하기');
      stop.addEventListener('click', () => this.end());
      chip.append(this.score, stop);
      this.el = make('canvas', 'clawd-ball');
      paintThing(this.el, 'items', pick(['ball', 'ballB', 'ballY', 'ballG']));
      this.r = this.el.width * Math.max(4, whose.s) / 2;                   // small ones are hard to catch
      this.el.style.width = this.r * 2 + 'px';
      cover.append(chip, this.el);
      this.el.hidden = true;
      cover.addEventListener('pointerdown', (ev) => {
        if (ev.target.closest('.clawd-chip') || !this.ball || this.ball.at !== 'hand') return;
        this.grip = true;
        this.trail = [[performance.now(), ev.clientX, ev.clientY]];
      });
      cover.addEventListener('pointermove', (ev) => {
        if (this.grip) this.trail = this.trail.concat([[performance.now(), ev.clientX, ev.clientY]]).slice(-20);
      });
      cover.addEventListener('pointerup', () => { if (this.grip) this.toss(); });
      this.keys = (ev) => { if (ev.key === 'Escape') this.end(); };
      document.addEventListener('keydown', this.keys);
      document.body.append(cover);
      whose._now(() => whose.stepOut(() => {
        whose.actor.stop();
        whose.state = 'led';
        whose.say('@throw ball', { important: true });
        this.ball = { x: root.clientWidth / 2, y: root.clientHeight / 3, vx: 0, vy: 0, at: 'hand' };
        this.el.hidden = false;
      }));
    }

    toss() {
      this.grip = false;
      this.idle = 0;
      const now = performance.now(), late = this.trail.filter((p) => now - p[0] < 120), a = late[0], z = late[late.length - 1];
      const s = late.length > 1 ? Math.max(16, z[0] - a[0]) / 1000 : 1;
      let [vx, vy] = late.length > 1 ? [(z[1] - a[1]) / s, (z[2] - a[2]) / s] : [0, 0];
      if (Math.hypot(vx, vy) < 120) [vx, vy] = [rand(-420, 420), -700];             // only clicked: a gentle throw
      Object.assign(this.ball, { at: 'air', vx: clamp(vx, -2200, 2200), vy: clamp(vy, -2000, 1600) });
    }

    tick(ms) {
      const h = this.him, b = this.ball, dt = ms / 1000, s = h.s;
      if (!b || h.state !== 'led') return;
      const floor = root.clientHeight, wide = root.clientWidth, him = h.away.middle - window.scrollX;
      this.idle += ms;
      if (this.idle > 30e3) { this.end(); return; }

      if (b.at === 'hand') {
        const inside = hand.x > -999;
        b.x += ((inside ? clamp(hand.x, this.r, wide - this.r) : wide / 2) - b.x) * Math.min(1, dt * 24);
        b.y += ((inside ? clamp(hand.y, this.r, floor - this.r) : floor / 3) - b.y) * Math.min(1, dt * 24);
      } else if (b.at === 'air') {
        b.vy += 1700 * dt;
        b.x += b.vx * dt;
        b.y += b.vy * dt;
        if (b.x < this.r || b.x > wide - this.r) { b.x = clamp(b.x, this.r, wide - this.r); b.vx *= -0.7; }
        if (b.y > floor - this.r) {
          b.y = floor - this.r;
          b.vy = b.vy > 160 ? -b.vy * 0.62 : 0;
          b.vx *= 0.8;
          if (Math.abs(b.vx) < 12) b.vx = 0;
        }
      } else if (b.at === 'his') {
        [b.x, b.y] = [him, floor - (h.actor.alt + BODY_H + 5) * s];
      } else {                                              // back to the hand in an arc
        b.t = Math.min(1, b.t + dt * 1.9);
        const [x, y] = hand.x > -999 ? [hand.x, hand.y] : [wide / 2, floor / 3];
        b.x = b.x0 + (x - b.x0) * b.t;
        b.y = b.y0 + (y - b.y0) * b.t - 220 * b.t * (1 - b.t);
        if (b.t === 1) b.at = 'hand';
      }
      this.el.style.transform = `translate(${Math.round(b.x - this.r)}px, ${Math.round(b.y - this.r)}px)`;
      this.run(dt, b, him, floor);
    }

    // He runs under it, jumps for it, and brings it back.
    run(dt, b, him, floor) {
      const h = this.him, s = h.s, p = h.actor.pose, a = h.actor;
      if (a.busy) return;
      if (this.up || a.alt > 0) {
        this.up -= 460 * dt;
        a.alt = Math.max(0, a.alt + this.up * dt);
        if (a.alt === 0) this.up = 0;
      }
      const goal = b.at === 'air' ? b.x + clamp(b.vx * 0.25, -160, 160) : b.at === 'his' ? (hand.x > -999 ? hand.x : root.clientWidth / 2) : him;
      const far = goal - him, near = b.at === 'his' ? 70 : 5;
      const running = Math.abs(far) > near;
      if (running) {
        p.flip = far < 0;
        a.x += Math.sign(far) * Math.min(Math.abs(far) / s, 92 * dt);
      }
      const high = (floor - b.y) / s - a.alt;
      Object.assign(p, {
        eyes: b.at === 'his' ? 'happy' : b.y < floor - 40 * s ? 'up' : Math.abs(b.x - him) < 8 * s ? 'open' : 'right',
        arms: b.at === 'his' || (b.at === 'air' && Math.abs(b.x - him) < 30 * s) ? 'high' : 'down',
        legs: a.alt > 0 ? 'tuck' : running ? ['runA', 'runB'][Math.floor(h.t / 85) % 2] : 'stand', mouth: null
      });
      if (b.at === 'air') {
        if (Math.abs(b.x - him) < 13 * s && high < 13) this.take();
        else if (Math.abs(b.x - him) < 12 * s && high < 42 && high > 13 && b.vy > 0 && a.alt === 0) this.up = 118;
      } else if (b.at === 'his' && !running && a.alt === 0) {
        a.play([{ sq: 1, arms: 'high', eyes: 'up', ms: 160 }, { sq: -1, ms: 90 }, { sq: 0, ms: 120 }], 'throw back');
        Object.assign(b, { at: 'back', t: 0, x0: b.x, y0: b.y });
      }
    }

    take() {
      this.caught++;
      this.idle = 0;
      this.ball.at = 'his';
      this.score.textContent = `${this.caught}번 잡았어요`;
      this.him.actor.puff('twinkle', 15, -8);
      if (this.caught % 3 === 1) this.him.say('@got ball', { important: true, ms: 1300 });
      if (this.caught % 5 === 0) this.him.actor.burst(20);
      if (this.caught === 10) C.found('ball');
    }

    pressed() { return true; }

    end() {
      const h = this.him, playing = h.state === 'led';
      document.removeEventListener('keydown', this.keys);
      this.cover.remove();
      h.game = null;
      if (!playing) return;
      h.actor.alt = 0;
      h.actor.stop();
      h.state = 'free';
      h.play('wavebig');
      h.say(this.caught ? '@ball bye' : '@go home', { important: true });
      h.todo = [() => h.goHome()];
    }
  }

  Object.assign(C, { openBox: open, closeBox: close, toDesktop, picture, beside: () => (box.hidden ? null : box.getBoundingClientRect()) });
})();
