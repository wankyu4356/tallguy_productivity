/* What Clawd keeps secret, and what he notices by himself.
 *
 * Found secrets are written into his notebook (clawd-box.js) and kept on this
 * PC by the app (state/clawd.json); so many of them open a new hat each.
 * The sky, the ground and the sign on the home page can be clicked, words typed
 * outside of any field are understood, and there is an old code of games.
 */
(function () {
  'use strict';

  const C = window.Clawd, K = window.ClawdCore;
  const { ART, BOOK, BODY_W, BODY_H, W, H, BX, BY, paint, frame, paintThing } = K;
  const { rand, pick, REDUCED } = C;
  const root = document.documentElement;
  const store = (box) => ({
    get(key) { try { return box().getItem(key); } catch (_) { return null; } },      // private mode
    set(key, v) { try { box().setItem(key, String(v)); } catch (_) { /* private mode */ } }
  });
  const session = store(() => sessionStorage), local = store(() => localStorage);

  // ---- the notebook ----------------------------------------------------------------
  // id: [name, drawing, a hint, what is told once it is found]
  const SECRETS = {
    konami: ['옛날 암호', ['props', 'signbang'], '위, 위, 아래, 아래… 오락실에서 배웠어요.', '위위아래아래 왼오왼오 B A. 파티가 열려요!'],
    name: ['이름 부르기', ['signs', 'bang'], '입력 칸 밖에서 제 이름을 자판으로 쳐 보세요.', 'clawd나 클로드라고 치면 대답해요.'],
    magic: ['마법의 말', ['props', 'wand'], '이름 말고 다른 말도 알아들어요. 마술이라든가…', '마술, 춤, 뉴스, 야옹, 배고파, 피곤, 퇴근을 알아들어요.'],
    kind: ['고운 말', ['signs', 'heart'], '듣기 좋은 말을 자판으로 쳐 보세요.', '사랑해, 고마워, 안녕. 언제 들어도 좋아요.'],
    night: ['해님 재우기', ['items', 'crescent'], '홈 화면 하늘에 누를 수 있는 게 있어요.', '해님을 누르면 밤이 돼요.'],
    rain: ['구름 간지럽히기', ['items', 'umbrella'], '하늘에 떠다니는 걸 눌러 보세요.', '구름을 누르면 소나기가 와요.'],
    sign: ['간판 장난', ['props', 'sign'], '홈 화면 간판을 자꾸 눌러 보세요.', '간판 글씨가 자꾸 바뀌어요.'],
    garden: ['꽃밭', ['items', 'bloom'], '홈 화면 땅을 여기저기 눌러 보세요.', '심은 꽃은 하루 동안 피어 있어요.'],
    version: ['행운의 일곱 번', ['props', 'laptop'], '맨 아래 글씨를 일곱 번 눌러 보세요.', '저도 이제 개발자예요.'],
    dizzy: ['빙글빙글', ['signs', 'swirl'], '저를 들고 마구 흔들어 보세요.', '다음에는 살살요…'],
    splat: ['납작', ['signs', 'shock'], '저를 아주 세게 던져 보세요.', '그래도 금방 펴져요.'],
    jump: ['하늘 높이', ['items', 'rocket'], '저를 꾹 오래 눌렀다가 놓아 보세요.', '오래 누를수록 높이 뛰어요.'],
    card: ['명당 자리', ['items', 'pillow'], '저를 카드 위에 올려 주세요.', '카드 위가 은근히 따뜻해요.'],
    full: ['배부른 하루', ['props', 'donut'], '간식을 쉬지 않고 주세요.', '다섯 개면 배가 빵빵해져요.'],
    wake: ['잠 깨우기', ['hats', 'night'], '제가 잠들 때까지 기다렸다가 눌러 보세요.', '5분만 더 자고 싶었어요.'],
    pokes: ['백 번째 손님', ['hats', 'crown'], '저를 백 번 눌러 보세요.', '축하해요! 백 번이라니.'],
    rps: ['3연승', ['signs', 'vee'], '가위바위보를 세 번 내리 이겨 보세요.', '존경합니다.'],
    hide: ['매의 눈', ['props', 'binos'], '숨바꼭질에서 4초 안에 찾아보세요.', '숨자마자 들켰어요.'],
    hats: ['모자 박사', ['hats', 'tophat'], '모자 찾기를 다섯 번 내리 맞혀 보세요.', '눈이 정말 빠르시네요.'],
    ball: ['공놀이 대장', ['items', 'ball'], '공을 열 번 던져 주세요.', '열 번 다 잡았어요!'],
    peek: ['손가락 사이', ['signs', 'huh'], '비밀번호 칸을 눌러 보세요. 저는 안 봐요. 아마도요.', '사실 조금 궁금했어요.'],
    clock: ['딱 그 시각', ['items', 'alarm'], '11시 11분에 여기서 만나요.', '12시 34분, 22시 22분도 좋아해요.'],
    rare: ['희귀한 말', ['items', 'star'], '저는 아주 가끔만 하는 말이 있어요.', '들으셨다니 운이 좋으시네요!'],
    holiday: ['특별한 날', ['items', 'gift'], '명절이나 기념일에 들러 주세요.', '좋은 날에 만나서 더 반가웠어요.']
  };
  const found = new Set((document.body.dataset.clawdSecrets || '').split(',').filter((id) => id in SECRETS));

  C.secrets = {
    count: () => found.size,
    all: () => Object.entries(SECRETS).map(([id, [name, art, hint, told]]) => ({ id, name, art, hint, told, found: found.has(id) }))
  };

  /* Something was found: written down, and said. True the first time. */
  C.found = (id) => {
    if (!(id in SECRETS) || found.has(id)) return false;
    found.add(id);
    fetch('/api/clawd', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ secret: id }) }).catch(() => {});
    const total = Object.keys(SECRETS).length, hat = Object.entries(BOOK.things.finds).find(([, [, after]]) => after === found.size);
    badge(SECRETS[id], `${found.size} / ${total}`, hat && [hat[0], hat[1][0]]);
    const him = C.primary();
    if (him) him.todo.push(() => { him.say(found.size === total ? '@all eggs' : '@egg', { important: true }); });
    if (found.size === total) setTimeout(parade, 2500);
    return true;
  };

  const badges = [];
  function badge([name, art], count, hat) {
    const b = document.createElement('div');
    b.className = 'clawd-badge';
    b.setAttribute('role', 'status');
    const words = document.createElement('span'), title = document.createElement('b');
    title.textContent = `비밀 발견! ${name}`;
    words.append(title, `수첩에 적었어요 (${count})`);
    b.append(C.picture(art[0], art[1], 42, 36), words);
    if (hat) {
      const more = document.createElement('span');
      more.className = 'is-hat';
      more.append(C.picture('hats', hat[0], 36, 27), `새 모자가 생겼어요: ${hat[1]}`);
      b.append(more);
    }
    badges.push(b);
    if (badges.length === 1) next();
    function next() {
      document.body.append(badges[0]);
      setTimeout(() => { badges.shift().remove(); if (badges.length) next(); }, badges[0].querySelector('.is-hat') ? 5600 : 3800);
    }
  }

  // ---- the parade --------------------------------------------------------------------
  let marching = false;
  const MARCH = [['party', 'flag'], ['crown', 'trophy'], ['santa', 'gift'], ['chef', 'ramen'], ['bunny', 'cone'], ['frog', 'uke'],
                 ['gat', 'news'], ['witch', 'wand'], ['press', 'camera'], ['chick', 'maraca'], ['tophat', 'mic']];

  /* A dozen of him along the bottom of the window. */
  function parade() {
    if (marching) return;
    const him = C.primary();
    if (him) { him._now(() => him.play('cheerpop')); him.say('@party', { important: true }); }
    if (REDUCED) return;
    marching = true;
    const S = 3, gap = 78;
    const row = MARCH.map(([hat, prop], i) => {
      const el = document.createElement('canvas');
      el.width = W;
      el.height = H;
      el.className = 'clawd-extra';
      el.style.cssText = `width:${W * S}px;height:${H * S}px`;
      document.body.append(el);
      return { ctx: el.getContext('2d'), el, hat: ART.hats[hat] ? hat : null, prop: ART.props[prop] ? prop : null, x: -90 - i * gap, i, n: -1 };
    });
    let t = 0;
    const step = (ms) => {
      t += ms;
      let left = 0;
      row.forEach((o) => {
        const x = o.x + t * 0.19, beat = Math.floor(t / 130 + o.i * 0.5), hop = Math.max(0, Math.sin(t / 210 - o.i * 0.7)) * 7;
        if (beat !== o.n) {
          o.n = beat;
          const p = { hat: o.hat, prop: o.prop, arms: o.prop ? 'hold' : 'high', legs: beat % 2 ? 'walkA' : 'walkB', eyes: beat % 9 ? 'happy' : 'open', beat };
          paint(o.ctx, frame(p));
        }
        o.el.style.transform = `translate(${Math.round(x / S) * S - BX * S}px, ${(BY + BODY_H - H) * -S - Math.round(hop) * S}px)`;
        if (x < root.clientWidth + 60) left++;
      });
      if (!left) {
        C.also.delete(step);
        row.forEach((o) => o.el.remove());
        marching = false;
      }
    };
    C.also.add(step);
    rainOf(['c0', 'c1', 'c2', 'c3', 'c4'], 60);
  }

  // Little things falling over the whole window: confetti, hearts, papers.
  function rainOf(what, n, group) {
    if (REDUCED) return;
    const box = document.createElement('div');
    box.className = 'clawd-falling';
    for (let i = 0; i < n; i++) {
      const one = group ? C.picture(group, pick(what), 30, 30) : document.createElement('i');
      if (!group) one.className = 'is-' + pick(what);
      one.style.cssText += `;left:${rand(0, 100).toFixed(1)}%;animation-delay:${rand(0, 1800).toFixed(0)}ms;animation-duration:${rand(2200, 4200).toFixed(0)}ms`;
      box.append(one);
    }
    document.body.append(box);
    setTimeout(() => box.remove(), 6200);
  }

  // ---- words ----------------------------------------------------------------------------
  const him = () => C.primary();
  const act = (name, line) => { const c = him(); if (!c) return; c.wake(true); if (c.game) c.game.end(); c._now(() => { c.play(name); c.say(line, { important: true }); }); };
  const WORDS = [
    [/clawd|zmffhem|zmffhdn/, 'name', () => act(pick(['surprise', 'wavebig', 'highfive']), '@word clawd')],
    [/news|sbtm/, 'magic', () => { act('readwalk', '@word news'); rainOf(['paper', 'news'], 26, 'props'); }],
    [/magic|aktnf/, 'magic', () => act('magic', '@word magic')],
    [/dance|cna/, 'magic', () => { act('disco', '@word dance'); }],
    [/meow|didhd/, 'magic', () => { const c = him(); if (c) c._now(() => { c.actor.play([{ mouth: 'cat', eyes: 'happy', arms: 'hold', sq: 1, ms: 300 }, { sq: 0, arms: 'wave2', sign: ['heartS', 900], ms: 700 }, { arms: 'wave1', ms: 260 }, { arms: 'wave2', ms: 700 }], 'meow'); c.say('@word meow', { important: true }); }); }],
    [/hungry|qorhvk/, 'magic', () => { const c = him(); if (c) { c.say('@word hungry', { important: true }); c.feed(pick(Object.keys(BOOK.things.snacks))); } rainOf(Object.keys(BOOK.things.snacks), 24, 'props'); }],
    [/tired|vlrhs/, 'magic', () => { const c = him(); if (c) c._now(() => { c.say('@word tired', { important: true, ms: 1800 }); c.actor.play([{ eyes: 'tired', arms: 'down', ms: 1500 }], 'tired'); c.todo.push(() => c.sleepNow()); }); }],
    [/xhlrms/, 'magic', () => { const c = him(); if (c && !c.away) c._now(() => { c.actor.play([{ prop: 'case', arms: 'hold', eyes: 'happy', ms: 1500 }], 'home'); c.say('@word home', { important: true }); c.todo = [() => c.leave('door', () => setTimeout(() => { if (c.state === 'gone') c.appear(); }, 4000))]; }); }],
    [/love|tkfkdgo/, 'kind', () => { act('loveeyes', '@word love'); rainOf(['heart', 'heartS'], 34, 'signs'); }],
    [/thanks|rhakdn/, 'kind', () => act('bow', '@word thanks')],
    [/hello|dkssud/, 'kind', () => act('wavebig', '@word hello')]
  ];
  const CODE = ['ArrowUp', 'ArrowUp', 'ArrowDown', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ArrowLeft', 'ArrowRight', 'KeyB', 'KeyA'];
  let typed = '', step = 0;

  // By the place of the key, so that it does not matter which language is on.
  document.addEventListener('keydown', (ev) => {
    if (ev.ctrlKey || ev.altKey || ev.metaKey || ev.repeat) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName) || ev.target.isContentEditable) return;
    step = ev.code === CODE[step] ? step + 1 : ev.code === CODE[0] ? (step === 2 ? 2 : 1) : 0;
    if (step === CODE.length) {
      step = 0;
      typed = '';
      parade();
      C.found('konami');
      return;
    }
    if (!/^Key[A-Z]$/.test(ev.code)) return;
    typed = (typed + ev.code[3].toLowerCase()).slice(-12);
    const hit = WORDS.find(([word]) => new RegExp(`(${word.source})$`).test(typed));
    if (hit) {
      typed = '';
      hit[2]();
      C.found(hit[1]);
    }
  });

  // ---- the stage of the home page ------------------------------------------------------------
  const stage = document.querySelector('.stage');
  if (stage) {
    const sky = stage.querySelector('.stage-sky'), sign = stage.querySelector('.stage-sign'), ground = stage.querySelector('.stage-ground');
    const now = new Date(), hour = now.getHours() + now.getMinutes() / 60, tags = K.tags(now);
    const air = document.createElement('i');
    air.className = 'stage-air';
    sky.prepend(air);

    // The sky knows the hour, the ground the season.
    if (hour >= 19 || hour < 5.5) stage.classList.add('is-night');
    else if (hour >= 17) stage.classList.add('is-dusk');
    else if (hour < 8) stage.classList.add('is-dawn');
    const season = ['winter', 'spring', 'summer', 'autumn'].find((s) => tags.has(s));
    stage.dataset.season = season;

    // A piece of sky with so many specks in it, to be repeated and moved.
    const specks = (w, h, n, draw) => {
      const c = document.createElement('canvas'), g = c.getContext('2d');
      c.width = w;
      c.height = h;
      for (let i = 0; i < n; i++) draw(g, Math.floor(rand(0, w / 3)) * 3, Math.floor(rand(0, h / 3)) * 3, i);
      return `url(${c.toDataURL()})`;
    };
    const dots = (colors) => (g, x, y, i) => {
      g.fillStyle = colors[i % colors.length];
      g.fillRect(x, y, i % 4 ? 3 : 6, i % 4 === 1 ? 6 : 3);
    };
    const FALLS = { winter: ['#FFFFFF'], spring: ['#F49AB0', '#FBC9D6'], autumn: ['#D97757', '#C98A1B', '#B4573A'] };
    const SKY = {
      stars: specks(420, 240, 30, (g, x, y, i) => { g.fillStyle = i % 5 ? '#E9E6FF' : '#F7D774'; g.fillRect(x, y, 3, 3); }),
      drops: specks(240, 180, 46, (g, x, y) => { g.fillStyle = '#5E86A8'; g.fillRect(x, y, 3, 9); }),
      falls: FALLS[season] ? specks(420, 270, season === 'winter' ? 26 : 13, dots(FALLS[season])) : 'none'
    };
    Object.entries(SKY).forEach(([k, v]) => stage.style.setProperty('--' + k, v));

    // What stands about on some days.
    const put = (group, name, left, hang) => {
      const c = C.picture(group, name, 99, 99);
      c.className = 'stage-thing' + (hang ? ' is-hung' : '');
      c.style.left = left + '%';
      stage.append(c);
    };
    if (tags.has('christmas')) { put('items', 'tree', 13.5); put('items', 'gift', 18.5); }
    if (tags.has('halloween')) put('hats', 'pumpkin', 14);
    if (tags.has('seollal') || tags.has('chuseok')) { put('items', 'lantern', 47, true); put('items', 'lantern', 53, true); put('items', 'lantern', 59, true); }

    // ---- flowers: planted with a click, they last for the day
    ['y', 'b', 'v', 'w', 'r'].forEach((c) => { ART.items['bloom ' + c] = { rows: ART.items.bloom.rows.map((r) => r.replace(/[iI]/g, c)) }; });
    const KINDS = ['bloom', 'bloom y', 'bloom b', 'bloom v', 'bloom w', 'bloom r'], today = now.toDateString();
    let beds = [];
    try {
      const saved = JSON.parse(local.get('clawd-garden') || '{}');
      if (saved.day === today && Array.isArray(saved.beds)) beds = saved.beds.filter(([x, k]) => x >= 0 && x <= 100 && KINDS[k]).slice(0, 14);
    } catch (_) { /* written by something else */ }
    const plant = ([x, kind], grown) => {
      const c = document.createElement('canvas');
      c.className = 'stage-thing';
      c.style.left = x + '%';
      stage.append(c);
      const show = (name) => { paintThing(c, 'items', name); c.style.width = c.width * 3 + 'px'; };
      if (grown || REDUCED) { show(KINDS[kind]); return; }
      show('sprout1');
      setTimeout(() => show('sprout2'), 900);
      setTimeout(() => show(KINDS[kind]), 2100);
    };
    beds.forEach((b) => plant(b, true));

    const TEXTS = ['NEWS ▶', '특종 ▶', '간식 ▶', '◀ 퇴근', '여기 ▼', '메롱 ▶'];
    let swings = 0, rainEnds = 0;
    const inside = (el, ev, more = 6) => {
      const r = el.getBoundingClientRect();
      return ev.clientX > r.left - more && ev.clientX < r.right + more && ev.clientY > r.top - more && ev.clientY < r.bottom + more;
    };

    stage.addEventListener('click', (ev) => {
      if (ev.target.closest('.clawd, .stage-box, a')) return;
      const c = C.all.find((o) => stage.contains(o.host)), say = (line) => { if (c) c.say(line, { important: true }); };
      if (inside(stage.querySelector('.sun'), ev, 9)) {
        const night = stage.classList.toggle('is-night');
        stage.classList.remove('is-dusk', 'is-dawn');
        say(night ? '@night' : '@day');
        if (c && c.state === 'free' && !c.pressed) c._now(() => c.play(night ? 'yawn' : 'stretch'));
        C.found('night');
      } else if ([...sky.querySelectorAll('.cloud')].some((o) => inside(o, ev, 12))) {
        stage.classList.add('is-rain');
        clearTimeout(rainEnds);
        rainEnds = setTimeout(() => stage.classList.remove('is-rain'), 8000);
        if (c && c.state === 'free' && !c.pressed) c._now(() => c.play('rain'));
        say('@drizzle');
        C.found('rain');
      } else if (inside(sign, ev, 3)) {
        swings++;
        sign.textContent = TEXTS[swings % TEXTS.length];
        sign.classList.remove('is-hit');
        void sign.offsetWidth;
        sign.classList.add('is-hit');
        say('@sign');
        if (swings >= 5) C.found('sign');
      } else if (inside(ground, ev, 9)) {
        const r = stage.getBoundingClientRect(), x = Math.round((ev.clientX - r.left) / r.width * 1000) / 10;
        if (beds.length >= 14 || beds.some(([o]) => Math.abs(o - x) < 1.6)) return;
        const bed = [x, Math.floor(Math.random() * KINDS.length)];
        beds.push(bed);
        plant(bed);
        local.set('clawd-garden', JSON.stringify({ day: today, beds }));
        if (c && c.state === 'free' && !c.pressed && !c.job && (beds.length % 3 === 1)) c.todo.push(() => water(c, x));
        if (beds.length === 5) C.found('garden');
      }
    });

    // He comes along and waters it.
    const water = (c, x) => {
      if (c.away) return;
      const r = stage.getBoundingClientRect(), h = c.host.getBoundingClientRect();
      const there = (r.left + r.width * x / 100 - h.left) / c.s - BODY_W - 5, far = Math.max(0, Math.min(c.maxX, there)) - c.actor.x;
      const back = (far < 0) === (c.actor.facing > 0);
      c.actor.play([...(back ? [{ turn: true, ms: 110 }] : []), { run: Math.abs(far) }], 'to the flower');
      c.todo.unshift(() => { c.actor.pose.flip = false; c.play('water'); });
    };
  }

  // ---- seven times on the last line of the page --------------------------------------------------
  const foot = document.querySelector('body > footer p');
  let taps = [];
  if (foot) {
    foot.addEventListener('click', (ev) => {
      if (ev.target.closest('a')) return;
      taps = taps.filter((t) => ev.timeStamp - t < 4000).concat(ev.timeStamp);
      if (taps.length < 7) return;
      taps = [];
      act('type', '@version');
      C.found('version');
    });
  }

  // ---- what he notices ------------------------------------------------------------------------------
  // Somebody types a password: he covers his eyes. Mostly.
  document.addEventListener('focusin', (ev) => {
    const c = him();
    if (!c || c.job || c.game || !(ev.target.matches && ev.target.matches('input[type="password"], [data-secret]'))) return;
    const looks = Math.random() < 0.3;
    c.wake(true);
    c._now(() => {
      c.actor.play([{ arms: 'cover', eyes: 'squint', hop: 3 }, { arms: 'cover', ms: looks ? rand(1800, 3200) : 6e5 },
                    { arms: 'peek', eyes: 'open', ms: 700 }, { arms: 'peek', eyes: 'wide', ms: 500 }, { arms: 'cover', eyes: 'squint', sign: ['sweat', 900], ms: 6e5 }], 'eyes shut');
      c.say('@secret field', { important: true });
    });
    if (looks) setTimeout(() => { if (c.actor.playing === 'eyes shut') { c.say('@peek', { important: true }); C.found('peek'); } }, 3600);
  });
  document.addEventListener('focusout', () => { const c = him(); if (c && c.actor.playing === 'eyes shut') c.actor.stop(); });

  // Back again after a while, or in front of the screen for too long.
  let leftAt = 0;
  document.addEventListener('visibilitychange', () => {
    const now = Date.now();
    if (document.hidden) { leftAt = now; return; }
    if (now - leftAt > 10 * 6e4) session.set('clawd-since', now);
    if (leftAt && now - leftAt > 3 * 6e4) {
      const c = him();
      if (c && !c.job) act(pick(['wavebig', 'wave', 'jump']), '@welcome back');
    }
  });
  if (!session.get('clawd-since')) session.set('clawd-since', Date.now());

  let minute = '';
  setInterval(() => {
    const now = new Date(), c = him(), at = `${now.getHours()}:${now.getMinutes()}`;
    if (!c || document.hidden) return;
    if (at !== minute) {
      minute = at;
      const line = K.rightNow(now);
      if (line) { act('cheer', '@' + line); C.found('clock'); }
    }
    if (Date.now() - Number(session.get('clawd-since')) > 50 * 6e4) {
      session.set('clawd-since', Date.now());
      if (!c.job) act('stretch', '@long sit');
    }
  }, 5000);

  window.addEventListener('offline', () => act('signal', '@offline'));
  window.addEventListener('online', () => act('jump', '@online'));

  // The first page of the day, or at least of this window: he makes an entrance.
  const first = !root.classList.contains('boot-skip') && document.getElementById('boot');
  const greet = () => {
    const c = him(), day = new Date().toDateString();
    if (!c) return;
    const topics = K.topics(new Date()), keys = topics.filter((k) => /^(hi |on |before )/.test(k)).map((k) => '@' + k);
    let days = Number(local.get('clawd-days') || 0);
    if (local.get('clawd-day') !== day) {
      local.set('clawd-day', day);
      local.set('clawd-days', ++days);
      if (days > 1 && days % 5 === 0) keys.splice(0, keys.length, '@days');
    }
    c.say(pick(keys.length ? keys : ['@page home']), { facts: { count: days } });
  };
  if (first && !REDUCED) {
    const c = him();
    if (c && !c.calm) {
      c.state = 'gone';
      c.actor.pose.hide = true;
      let come = () => { come = () => {}; if (c.state === 'gone') { c.come(); c.todo.unshift(() => { c.play(pick(['wave', 'wavebig', 'bow'])); greet(); }); } };
      document.addEventListener('pl:done', () => setTimeout(() => come(), 250), { once: true });
      setTimeout(() => come(), 4000);
    }
  }

  if (window.console && console.log) {
    console.log('%c▗▟████▙▖\n▐█▘██▝█▌  안녕하세요, Clawd예요!\n ▜████▛   여기까지 와 보시다니, 혹시 개발자세요?\n  ▌▌▐▐', 'color:#D97757;font:14px/1.1 monospace');
  }

  Object.assign(C, { parade, rainOf });
})();
