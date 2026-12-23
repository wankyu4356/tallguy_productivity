// Plays every act with clawd-core.js and prints what it looked like, for
// tests/test_clawd.py to compare with the Clawd of the desktop (app/clawd/).
//   node tests/clawd_twin.js <folder of the page scripts> <seed> <every nth frame>
'use strict';
const crypto = require('crypto'), fs = require('fs'), path = require('path'), vm = require('vm');

const [dir, seed, nth] = [process.argv[2], Number(process.argv[3]), Number(process.argv[4])];
for (const f of ['clawd-art.js', 'clawd-acts.js', 'clawd-lines.js', 'clawd-core.js']) {
  // A page has a `window`; here the global object stands in for it.
  vm.runInThisContext(`var window = globalThis;\n${fs.readFileSync(path.join(dir, f), 'utf8')}`, { filename: f });
}
const C = globalThis.ClawdCore;

// The same dice as in the test: a plain old Lehmer generator.
function dice(n) {
  let s = n;
  return () => { s = s * 16807 % 2147483647; return s / 2147483647; };
}

function picture(view) {
  const rows = Array.from({ length: C.H }, () => new Array(C.W).fill('.'));
  for (const [i, v] of C.frame(view)) rows[Math.floor(i / C.W)][i % C.W] = v;
  return rows.map((r) => r.join('')).join('\n');
}

const out = { acts: {}, needs: {}, lines: [], days: {} };
for (const group of ['acts', 'enter', 'leave']) {
  for (const [name, act] of Object.entries(C.PLAYS[group])) {
    const a = new C.Actor({ random: dice(seed) }), said = [], seen = [];
    a.speak = (what) => said.push(what);
    a.room = (forward) => (forward ? 60 : 20);
    a.given = 'apple';
    a.base = { hat: seed % 2 ? 'cap' : null, wear: seed % 2 ? 'scarf' : 'cape' };
    a.reset();
    a.play(act.steps, name);
    for (let i = 0; i < 1500 && a.busy; i++) {
      a.tick(40);
      if (i % nth === 0) seen.push(crypto.createHash('md5').update(picture(a.view())).digest('hex').slice(0, 10), Math.round(a.x * 100), Math.round(a.alt * 100), a.reach());
    }
    out.acts[`${group}/${name}`] = { seen, said, now: Math.round(a.now) };
  }
}
const voice = new C.Voice(dice(seed));
for (const key of Object.keys(C.BOOK.lines)) {
  for (let i = 0; i < 3; i++) out.lines.push(voice.pick(key, { percent: 42, title: '가나다라마바사아자차카타파하 가나다라마바사아자차카타파하', section: i ? '인수·매각' : '' }));
}
for (const day of process.argv.slice(5)) {
  const now = new Date(day);
  out.days[day] = [C.topics(now), C.rightNow(now), [...C.tags(now)].sort()];
}
console.log(JSON.stringify(out));
