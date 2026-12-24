// What Clawd can do. The pages (clawd.js) and the Clawd on the desktop
// (app/clawd/actor.py, which explains the steps) play the same acts.
//
// for      when it fits: a step of the work (start network login crawl
//          recommend fetch classify build deliver), idle, a mood (cheer sad ...)
//          or a season; acts without one are only played by name
// w        how likely it is next to the others (1 when left out)
//
// The floor is row 10, so a thing 7 rows high stands at y 3. While something
// stands beside him he moves with `off`: walking or hopping takes the whole
// scene along.
window.CLAWD_ACTS =
{
"acts": {

// ---- looking for news ---------------------------------------------------------
"read": {"for": "crawl idle", "w": 3, "steps": [
  {"prop": "news", "legs": "sit", "dy": 1, "arms": "hold", "eyes": "down", "say": "@read", "ms": 600},
  {"rep": [1, 2], "do": [
    {"eyes": "left", "ms": 420}, {"eyes": "down", "ms": 380}, {"eyes": "right", "ms": 460},
    {"eyes": "left", "ms": 380}, {"eyes": "down", "ms": 320}, {"eyes": "right", "ms": 480},
    {"prop": "news1", "ms": 120}, {"prop": "news2", "ms": 120}, {"prop": "newsB", "eyes": "down", "ms": 420},
    {"eyes": "left", "ms": 420}, {"eyes": "right", "ms": 460},
    {"prop": "news1", "ms": 120}, {"prop": "news2", "ms": 120}, {"prop": "news", "eyes": "down", "ms": 300}]},
  {"any": [
    [{"eyes": "wide", "sign": "bang", "say": "@found", "ms": 800}, {"eyes": "happy", "ms": 900}],
    [{"eyes": "happy", "say": "@funny", "shake": 1, "ms": 900}, {"ms": 500}],
    [{"eyes": "tired", "sign": "zed", "ms": 1500}, {"eyes": "wide", "sign": "bang", "say": "@awake", "ms": 700}]]}]},

"readwalk": {"for": "crawl idle", "steps": [
  {"prop": "newsB", "arms": "hold", "eyes": "down", "say": "@read", "walk": 14},
  {"prop": "news1", "ms": 120}, {"prop": "news2", "ms": 120}, {"prop": "news", "walk": 10},
  {"eyes": "wide", "sign": "bang", "hop": 5, "say": "@bump"},
  {"prop": null, "eyes": "blink", "arms": "salute", "ms": 700}]},

"fish": {"for": "crawl idle", "w": 2, "steps": [
  {"prop": "rod", "arms": "wave1", "legs": "sit", "dy": 1, "say": "@fish",
   "items": {"line": ["fline", 25, -6], "bob": ["bobber", 24, 8]}, "ms": 1100},
  {"rep": [2, 3], "do": [{"move": {"bob": [24, 9]}, "ms": 420}, {"move": {"bob": [24, 8]}, "ms": 420}]},
  {"eyes": "tired", "sign": "dots", "ms": 1300},
  {"eyes": "right", "sign": "bang", "move": {"bob": [24, 11]}, "ms": 260},
  {"rep": 3, "do": [{"lean": -1, "eyes": "squint", "ms": 90}, {"lean": 0, "ms": 90}]},
  {"legs": "stand", "dy": 0, "arms": "high", "eyes": "wide", "drop": "line bob",
   "add": {"cat": ["flyer", 22, 3]}, "move": {"cat": [6, -16, 6]}, "ms": 560},
  {"move": {"cat": [6, 1]}, "eyes": "up", "ms": 240},
  {"drop": "cat", "prop": "paper", "arms": "hold", "eyes": "star", "puff": ["twinkle", 14, -4], "say": "@catch", "ms": 1000},
  {"eyes": "happy", "hop": 5}, {"ms": 500}]},

"net": {"for": "crawl idle", "w": 2, "steps": [
  {"prop": "net", "arms": "wave1", "eyes": "up", "say": "@chase",
   "items": {"f": ["flyer", 30, -18]}, "puff": ["poofS", 30, -19], "move": {"f": [12, -21]}, "ms": 700},
  {"move": {"f": [-12, -17, 4]}, "eyes": "left", "ms": 700},
  {"hop": 9, "eyes": "squint", "move": {"f": [2, -22]}},
  {"eyes": "up", "move": {"f": [28, -15, 3]}, "ms": 650},
  {"hop": 10, "arms": "wave2", "eyes": "wide", "move": {"f": [17, -9]}, "ms": 420},
  {"drop": "f", "puff": ["poofS", 15, -9], "ms": 260},
  {"prop": "paper", "arms": "hold", "eyes": "happy", "puff": ["twinkle", 14, -4], "say": "@catch", "ms": 1300}]},

"dig": {"for": "crawl idle", "w": 2, "steps": [
  {"prop": "shovel", "hat": "hard", "arms": "wave1", "eyes": "down", "say": "@dig", "ms": 700},
  {"rep": 3, "do": [
    {"py": 3, "dy": 1, "legs": "crouch", "eyes": "squint", "puff": ["dust", 15, 7], "ms": 180},
    {"py": -2, "dy": 0, "legs": "stand", "eyes": "open", "drop": "d", "under": {"d": ["dirt", 25, 6]},
     "add": {"c": ["clod", 18, 5]}, "move": {"c": [29, 5, 10]}, "ms": 340},
    {"drop": "c", "ms": 60}]},
  {"py": 3, "dy": 1, "legs": "crouch", "eyes": "wide", "sign": "bang", "puff": ["ring", 13, 2], "ms": 520},
  {"prop": null, "py": 0, "dy": 0, "legs": "stand", "arms": "high", "eyes": "up",
   "add": {"n": ["leaflet", 15, 6]}, "move": {"n": [6, -11, 4]}, "ms": 460},
  {"eyes": "star", "say": "@catch", "puff": [["twinkle", 0, -11], ["twinkle", 14, -13]], "ms": 1400}]},

"pile": {"for": "crawl fetch", "w": 2, "steps": [
  {"hat": "stack", "arms": "high", "eyes": "up", "say": "@heavy", "ms": 600},
  {"eyes": "open", "walk": 9},
  {"rep": 2, "do": [{"lean": 1, "eyes": "wide", "ms": 170}, {"lean": 0, "ms": 90}, {"lean": -1, "ms": 170}, {"lean": 0, "ms": 90}]},
  {"eyes": "open", "walk": 8},
  {"any": [
    [{"lean": 2, "eyes": "wide", "say": "@wobble", "ms": 280}, {"lean": -2, "ms": 280},
     {"lean": 0, "hat": null, "arms": "up", "eyes": "squint",
      "add": {"a": ["leaflet", -4, -9], "b": ["leaflet", 6, -11], "c": ["leaflet", 16, -9]},
      "move": {"a": [-14, 3, 7], "b": [30, 3, 12], "c": [21, 3, 6]}, "ms": 600},
     {"eyes": "sad", "arms": "down", "sign": "sweat", "say": "@oops", "puff": [["dust", -12, 7], ["dust", 22, 7]], "ms": 1300},
     {"eyes": "down", "dy": 1, "legs": "crouch", "drop": "a", "ms": 260}, {"drop": "c", "ms": 260}, {"drop": "b", "ms": 260},
     {"dy": 0, "legs": "stand", "prop": "paper", "arms": "hold", "eyes": "happy", "ms": 900}],
    [{"eyes": "happy", "say": "@strong", "ms": 900},
     {"hat": null, "arms": "tilt2", "eyes": "right", "add": {"a": ["bundle", 17, 7], "b": ["bundle", 18, 3]},
      "puff": [["dust", 15, 7], ["dust", 28, 7]], "ms": 800}]]}]},

"look": {"for": "crawl recommend idle", "steps": [
  {"prop": "lens", "prop2": "paper", "arms": "wave1", "eyes": "right", "say": "@inspect", "ms": 800},
  {"px": -2, "py": 2, "eyes": "down", "ms": 600}, {"px": -5, "py": 3, "eyes": "left", "ms": 600},
  {"px": -3, "py": 1, "eyes": "down", "ms": 500}, {"px": 0, "py": 0, "eyes": "right", "ms": 400},
  {"any": [
    [{"eyes": "wide", "sign": "bang", "say": "@found", "ms": 1000}],
    [{"eyes": "up", "sign": "dots", "ms": 1100}, {"eyes": "happy", "sign": "bulb", "ms": 900}]]}]},

"scope": {"for": "crawl idle start", "steps": [
  {"prop": "scope", "arms": "wave1", "say": "@scope", "ms": 900},
  {"lean": 1, "ms": 500}, {"lean": 0, "ms": 300}, {"turn": true, "ms": 700}, {"lean": 1, "ms": 500}, {"lean": 0, "ms": 250},
  {"eyes": "wide", "sign": "bang", "ms": 500}, {"prop": null, "arms": "point", "eyes": "right", "say": "@found", "ms": 1000}]},

"binos": {"for": "crawl idle", "steps": [
  {"prop": "binos", "arms": "up", "eyes": "none", "say": "@scope", "ms": 900},
  {"lean": -1, "ms": 500}, {"lean": 0, "ms": 220}, {"lean": 1, "ms": 500}, {"lean": 0, "ms": 300},
  {"prop": null, "arms": "down", "eyes": "wide", "sign": "bang", "ms": 500}, {"eyes": "open", "run": 14}]},

"collect": {"for": "crawl fetch", "steps": [
  {"items": {"a": ["leaflet", 20, 3], "b": ["leaflet", -12, 3], "c": ["leaflet", 29, 3]}, "eyes": "wide", "say": "@collect", "ms": 600},
  {"off": [6, 0], "gait": "walk", "eyes": "right", "ms": 420}, {"dy": 1, "legs": "crouch", "eyes": "down", "drop": "a", "ms": 240},
  {"dy": 0, "legs": "stand", "prop": "paper", "arms": "hold", "off": [13, 0], "gait": "walk", "ms": 420},
  {"dy": 1, "legs": "crouch", "eyes": "down", "drop": "c", "ms": 240},
  {"dy": 0, "legs": "stand", "off": [-2, 0], "gait": "walk", "eyes": "left", "ms": 900},
  {"dy": 1, "legs": "crouch", "eyes": "down", "drop": "b", "ms": 240},
  {"dy": 0, "legs": "stand", "eyes": "happy", "off": [0, 0], "arc": 5, "say": "@strong", "ms": 400}, {"ms": 700}]},

// ---- choosing ---------------------------------------------------------------------
"choose": {"for": "recommend idle", "w": 3, "steps": [
  {"items": {"a": ["leaflet", -8, -3], "b": ["leaflet", 20, -3]}, "arms": "up", "eyes": "left", "say": "@choose", "ms": 800},
  {"eyes": "right", "ms": 700}, {"eyes": "left", "ms": 550}, {"eyes": "right", "ms": 550},
  {"eyes": "up", "sign": "dots", "ms": 1100},
  {"any": [
    [{"eyes": "left", "add": {"n": ["no", -8, -11]}, "ms": 550},
     {"drop": "n", "move": {"a": [-20, -16, 6]}, "ms": 380}, {"drop": "a", "add": {"y": ["yes", 20, -12]}, "eyes": "star", "say": "@chosen", "ms": 800},
     {"drop": "y", "move": {"b": [6, -11, 3]}, "arms": "high", "eyes": "up", "ms": 320}, {"hop": 6, "eyes": "happy"}, {"ms": 500}],
    [{"eyes": "right", "add": {"n": ["no", 21, -11]}, "ms": 550},
     {"drop": "n", "move": {"b": [32, -16, 6]}, "ms": 380}, {"drop": "b", "add": {"y": ["yes", -9, -12]}, "eyes": "star", "say": "@chosen", "ms": 800},
     {"drop": "y", "move": {"a": [6, -11, 3]}, "arms": "high", "eyes": "up", "ms": 320}, {"hop": 6, "eyes": "happy"}, {"ms": 500}],
    [{"eyes": "wide", "sign": "bang", "say": "@both", "ms": 800}, {"eyes": "love", "arms": "high", "hop": 6}, {"ms": 700}]]}]},

"petals": {"for": "recommend idle", "steps": [
  {"items": {"f": ["bloom", 16, -8]}, "arms": "wave1", "eyes": "right", "ms": 500},
  {"say": "고른다…", "hold": 1000, "add": {"p": ["petal", 16, -7]}, "move": {"p": [11, 7, 3]}, "ms": 900},
  {"say": "안 고른다…", "hold": 1000, "drop": "p", "add": {"q": ["petal", 21, -6]}, "move": {"q": [27, 7, 3]}, "ms": 900},
  {"say": "고른다…", "hold": 1000, "drop": "q", "add": {"p": ["petal", 18, -8]}, "move": {"p": [19, 7, 4]}, "ms": 900},
  {"any": [
    [{"say": "고른다! 이 기사로 할래요.", "drop": "p", "eyes": "happy", "sign": "heart", "ms": 1500}],
    [{"say": "안 고른… 한 번만 더 볼까요?", "drop": "p", "eyes": "sad", "sign": "sweat", "ms": 1600}]]}]},

"think": {"for": "recommend classify idle", "steps": [
  {"eyes": "up", "arms": "tilt", "sign": "dots", "say": "@think", "ms": 1500},
  {"lean": -1, "ms": 450}, {"lean": 0, "ms": 150}, {"lean": 1, "ms": 450}, {"lean": 0, "eyes": "blink", "sign": "dots", "ms": 900},
  {"eyes": "wide", "arms": "wave2", "sign": "bulb", "puff": ["twinkle", 15, -12], "say": "@idea", "ms": 1000},
  {"eyes": "happy", "arms": "up", "hop": 6}]},

"rate": {"for": "recommend", "w": 2, "steps": [
  {"prop": "paper", "arms": "hold", "eyes": "down", "say": "@rate", "ms": 1000},
  {"eyes": "up", "add": {"a": ["star", -4, -11]}, "puff": ["twinkle", -8, -13], "ms": 360},
  {"add": {"b": ["star", 6, -13]}, "puff": ["twinkle", 7, -18], "ms": 360},
  {"add": {"c": ["star", 16, -11]}, "puff": ["twinkle", 22, -13], "eyes": "star", "ms": 1200},
  {"eyes": "happy", "ms": 500}]},

// ---- cutting, printing, sorting, packing --------------------------------------------
"clip": {"for": "fetch idle", "w": 3, "steps": [
  {"items": {"n": ["cutme", -17, -1], "s": ["scissor", -6, 0]}, "arms": "left1", "eyes": "left", "say": "@clip", "ms": 700},
  {"drop": "s", "add": {"s": ["snip", -7, 2]}, "ms": 130}, {"drop": "s", "add": {"s": ["scissor", -8, 2]}, "ms": 150},
  {"drop": "s", "add": {"s": ["snip", -9, 3]}, "ms": 130}, {"drop": "s", "add": {"s": ["scissor", -10, 2]}, "ms": 150},
  {"drop": "s", "add": {"s": ["snip", -11, 3]}, "ms": 130}, {"drop": "s", "add": {"s": ["scissor", -10, 3]}, "ms": 150},
  {"drop": "s", "add": {"s": ["snip", -9, 4]}, "ms": 130}, {"drop": "s", "add": {"s": ["scissor", -7, 2]}, "ms": 200},
  {"drop": "s n", "under": {"n": ["cutout", -17, -1]}, "add": {"c": ["clipped", -16, 2]}, "move": {"c": [5, -9, 5]},
   "arms": "high", "eyes": "up", "puff": ["twinkle", -14, 1], "ms": 560},
  {"eyes": "happy", "say": "@clipped", "ms": 1300}]},

"stamp": {"for": "fetch build idle", "w": 2, "steps": [
  {"say": "@stamp", "ms": 60},
  {"rep": 2, "do": [
    {"items": {"d": ["blank", 5, 1], "s": ["stamp", 14, -7]}, "arms": "wave2", "eyes": "down", "ms": 480},
    {"move": {"s": [8, -10]}, "eyes": "squint", "ms": 260}, {"move": {"s": [7, -1]}, "ms": 90},
    {"sq": 1, "shake": 1, "puff": ["ring", 4, 1], "ms": 200},
    {"sq": 0, "drop": "d", "under": {"d": ["sealed", 5, 1]}, "move": {"s": [14, -7]}, "eyes": "happy", "ms": 320},
    {"ms": 420}, {"move": {"d": [32, 1]}, "eyes": "right", "ms": 300}, {"drop": "d", "ms": 60}]},
  {"drop": "s", "arms": "down", "eyes": "happy", "ms": 500}]},

"print": {"for": "fetch build", "w": 2, "steps": [
  {"items": {"p": ["printer", 17, 3]}, "eyes": "right", "say": "@print", "ms": 500},
  {"rep": 2, "do": [
    {"under": {"o": ["printout", 20, 3]}, "move": {"o": [20, -4]}, "eyes": "right", "arms": "out", "ms": 1200},
    {"move": {"o": [4, -10, 4]}, "arms": "high", "eyes": "up", "ms": 420},
    {"drop": "o", "prop": "paper", "arms": "hold", "eyes": "happy", "puff": ["twinkle", 13, -2], "ms": 700},
    {"prop": null, "ms": 120}]},
  {"eyes": "happy", "ms": 400}]},

"sort": {"for": "classify idle", "w": 3, "steps": [
  {"items": {"b": ["boxB", -13, 5], "y": ["boxY", 22, 5], "g": ["boxG", 5, 5]}, "arms": "up", "eyes": "down", "say": "@sort", "ms": 700},
  {"rep": 2, "do": [
    {"under": {"p": ["leaflet", 6, -10]}, "arms": "high", "eyes": "up", "ms": 260},
    {"move": {"p": [-12, 2, 9]}, "arms": "left", "eyes": "left", "ms": 380}, {"drop": "p", "puff": ["twinkle", -11, -2], "ms": 160},
    {"under": {"p": ["leaflet", 6, -10]}, "arms": "high", "eyes": "up", "ms": 260},
    {"move": {"p": [23, 2, 9]}, "arms": "wave2", "eyes": "right", "ms": 380}, {"drop": "p", "puff": ["twinkle", 24, -2], "ms": 160},
    {"under": {"p": ["leaflet", 6, -10]}, "arms": "high", "eyes": "up", "ms": 260},
    {"move": {"p": [6, 2]}, "arms": "down", "eyes": "down", "ms": 300}, {"drop": "p", "puff": ["twinkle", 7, -1], "ms": 160}]},
  {"eyes": "happy", "say": "@sorted", "ms": 900}]},

"note": {"for": "classify", "w": 2, "steps": [
  {"prop": "pencil", "prop2": "board", "arms": "wave1", "eyes": "down", "say": "@write", "ms": 500},
  {"rep": [3, 5], "do": [{"px": -6, "py": -1, "ms": 110}, {"px": -5, "py": 0, "ms": 110}, {"px": -4, "py": -1, "ms": 110}, {"px": -3, "py": 0, "ms": 110}]},
  {"px": 0, "py": -2, "eyes": "up", "sign": "dots", "ms": 1000},
  {"rep": [3, 5], "do": [{"px": -6, "py": 1, "eyes": "down", "ms": 110}, {"px": -5, "py": 2, "ms": 110}, {"px": -4, "py": 1, "ms": 110}, {"px": -3, "py": 2, "ms": 110}]},
  {"px": 0, "py": 0, "eyes": "happy", "sign": "yes", "ms": 900}]},

"type": {"for": "classify start idle", "steps": [
  {"prop": "laptop", "legs": "sit", "dy": 1, "arms": "none", "eyes": "down", "say": "@type", "ms": 500},
  {"rep": [5, 8], "do": [{"lean": -1, "ms": 90}, {"lean": 0, "ms": 90}, {"lean": 1, "ms": 90}, {"lean": 0, "ms": 90}]},
  {"eyes": "up", "ms": 600}, {"eyes": "down", "ms": 300},
  {"rep": [4, 6], "do": [{"lean": -1, "ms": 70}, {"lean": 1, "ms": 70}]},
  {"lean": 0, "sq": 1, "puff": ["ring", 5, 1], "ms": 160}, {"sq": 0, "eyes": "happy", "say": "@enter", "ms": 1000}]},

"study": {"for": "classify recommend idle", "steps": [
  {"prop": "book", "wear": "glasses", "arms": "hold", "eyes": "down", "say": "@study", "ms": 900},
  {"rep": [2, 3], "do": [{"eyes": "left", "ms": 500}, {"eyes": "right", "ms": 500}]},
  {"eyes": "up", "sign": "dots", "ms": 900}, {"eyes": "wide", "sign": "bulb", "ms": 900}]},

"pack": {"for": "build deliver", "w": 3, "steps": [
  {"items": {"i": ["cratein", 17, -2], "c": ["crate", 17, 0], "l": ["flapL", 11, -4], "r": ["flapR", 35, -4]}, "eyes": "right", "say": "@pack", "ms": 600},
  {"rep": 3, "do": [
    {"under": {"p": ["leaflet", 6, -10]}, "arms": "high", "eyes": "up", "ms": 160},
    {"move": {"p": [24, -7, 6]}, "arms": "wave1", "eyes": "right", "ms": 300}, {"move": {"p": [24, 3]}, "ms": 130}, {"drop": "p", "ms": 50}]},
  {"drop": "l r i", "puff": [["dust", 18, -4], ["dust", 32, -4]], "ms": 340},
  {"off": [18, -11], "arc": 7, "eyes": "squint", "ms": 420}, {"sq": 1, "ms": 110},
  {"sq": 0, "eyes": "happy", "arms": "up", "say": "@packed", "ms": 1300},
  {"off": [0, 0], "arc": 5, "arms": "out", "ms": 380}, {"sq": 1, "ms": 90}, {"sq": 0, "ms": 200}]},

"carry": {"for": "deliver build", "w": 2, "steps": [
  {"prop": "parcel", "arms": "high", "eyes": "open", "say": "@deliver", "ms": 400},
  {"run": 26}, {"eyes": "blink", "ms": 260}, {"turn": true, "eyes": "open", "run": 26}, {"eyes": "happy", "hop": 5}, {"ms": 500}]},

// ---- getting ready, logging in, waiting for the line -----------------------------------
"ready": {"for": "start", "w": 3, "steps": [
  {"sq": -1, "arms": "high", "eyes": "squint", "ms": 450}, {"sq": -2, "ms": 350}, {"sq": 1, "arms": "out", "eyes": "blink", "ms": 180},
  {"sq": 0, "arms": "salute", "hat": "press", "eyes": "open", "puff": ["twinkle", 15, -6], "say": "@ready", "ms": 1300}, {"arms": "down", "hop": 5}]},

"signal": {"for": "network", "w": 3, "steps": [
  {"items": {"a": ["antenna", 9, -6], "w": ["wifi", 5, -12]}, "arms": "up", "eyes": "up", "say": "@network", "ms": 2000},
  {"lean": -1, "ms": 500}, {"lean": 0, "ms": 200}, {"lean": 1, "ms": 500}, {"lean": 0, "ms": 1200}]},

"hourglass": {"for": "network login build", "steps": [
  {"items": {"h": ["hourglass", 19, 2]}, "legs": "sit", "dy": 1, "eyes": "right", "say": "@waiting", "ms": 1800},
  {"eyes": "blink", "ms": 300}, {"eyes": "right", "ms": 1200}, {"eyes": "tired", "sign": "dots", "ms": 1400}]},

"knock": {"for": "login", "w": 4, "steps": [
  {"items": {"d": ["door", 19, -7]}, "eyes": "right", "puff": ["poof", 17, -4], "say": "@knock", "ms": 600},
  {"rep": 2, "do": [
    {"arms": "point", "puff": ["ring", 15, -2], "ms": 130}, {"arms": "wave1", "ms": 130},
    {"arms": "point", "puff": ["ring", 15, -2], "ms": 130}, {"arms": "down", "ms": 420}]},
  {"eyes": "up", "sign": "dots", "ms": 1000},
  {"add": {"k": ["keyG", 4, -9]}, "arms": "high", "eyes": "up", "puff": ["twinkle", 14, -12], "say": "@key", "ms": 1000},
  {"move": {"k": [16, 0]}, "arms": "point", "eyes": "right", "ms": 320}, {"ms": 260},
  {"drop": "k d", "under": {"w": ["doorway", 19, -7]}, "add": {"l": ["doorleaf", 16, -8]}, "eyes": "star", "puff": ["twinkle", 25, -4], "say": "@open", "ms": 900},
  {"eyes": "happy", "off": [18, 0], "gait": "walk", "ms": 1000}, {"arms": "wave2", "ms": 160}, {"arms": "wave1", "ms": 160}, {"arms": "wave2", "ms": 260}]},

// ---- a little break -------------------------------------------------------------------------
"coffee": {"for": "idle break", "w": 2, "steps": [
  {"prop": "coffee", "arms": "hold", "eyes": "happy", "items": {"s": ["steam", 7, -4]}, "say": "@coffee", "ms": 1200},
  {"py": -1, "eyes": "blink", "ms": 800}, {"py": 0, "eyes": "wide", "ms": 140},
  {"eyes": "star", "puff": ["twinkle", 15, -4], "ms": 900}, {"eyes": "happy", "ms": 900}]},

"yawn": {"for": "idle network late", "steps": [
  {"eyes": "tired", "ms": 500}, {"eyes": "squint", "mouth": "o", "arms": "up", "sq": -1, "say": "@yawn", "ms": 1000},
  {"mouth": null, "sq": 0, "arms": "down", "eyes": "tired", "sign": "zed", "ms": 1100}, {"eyes": "blink", "ms": 220}, {"eyes": "open", "ms": 200}]},

"nap": {"for": "idle late", "steps": [
  {"legs": "sit", "dy": 1, "eyes": "sleep", "sign": ["zed", 5200], "say": "@nap", "ms": 900},
  {"rep": 2, "do": [
    {"add": {"n": ["nose1", 10, 6]}, "ms": 420}, {"drop": "n", "add": {"n": ["nose2", 10, 4]}, "ms": 420},
    {"drop": "n", "add": {"n": ["nose3", 10, 2]}, "ms": 650}, {"drop": "n", "add": {"n": ["nose2", 10, 4]}, "ms": 420}, {"drop": "n", "ms": 200}]},
  {"add": {"n": ["nose3", 10, 2]}, "ms": 420},
  {"drop": "n", "puff": ["splash", 8, 3], "eyes": "wide", "dy": 0, "legs": "stand", "sign": "bang", "say": "@awake", "ms": 700},
  {"eyes": "left", "ms": 350}, {"eyes": "right", "ms": 350}]},

"stretch": {"for": "idle start break", "steps": [
  {"arms": "high", "sq": -1, "eyes": "squint", "say": "@stretch", "ms": 700}, {"sq": -2, "ms": 600},
  {"sq": 0, "lean": -2, "eyes": "blink", "ms": 550}, {"lean": 0, "ms": 140}, {"lean": 2, "ms": 550}, {"lean": 0, "ms": 140},
  {"sq": 1, "arms": "out", "ms": 220}, {"sq": 0, "arms": "down", "eyes": "happy", "ms": 700}]},

"sing": {"for": "idle break", "steps": [
  {"prop": "mic", "arms": "hold", "eyes": "happy", "say": "@sing", "ms": 400},
  {"rep": 3, "do": [{"lean": -1, "sign": ["note", 420], "ms": 300}, {"lean": 0, "ms": 140}, {"lean": 1, "sign": ["note2", 420], "ms": 300}, {"lean": 0, "ms": 140}]},
  {"arms": "wave2", "eyes": "squint", "sq": -1, "sign": "note", "ms": 800}, {"sq": 0, "arms": "down", "eyes": "happy", "ms": 500}]},

"uke": {"for": "idle break", "steps": [
  {"prop": "uke", "arms": "none", "eyes": "happy", "say": "@sing", "ms": 400},
  {"rep": 4, "do": [{"lean": -1, "sign": ["note2", 380], "ms": 240}, {"lean": 0, "ms": 150}, {"lean": 1, "sign": ["note", 380], "ms": 240}, {"lean": 0, "ms": 150}]},
  {"eyes": "wink", "ms": 900}]},

"maracas": {"for": "idle break cheer", "steps": [
  {"prop": "maraca", "prop2": "maraca2", "arms": "up", "eyes": "happy", "say": "@dance", "ms": 200},
  {"rep": 4, "do": [
    {"arms": "tilt2", "lean": -1, "legs": "kickL", "ms": 190}, {"arms": "up", "lean": 0, "legs": "stand", "ms": 100},
    {"arms": "tilt", "lean": 1, "legs": "kickR", "ms": 190}, {"arms": "up", "lean": 0, "legs": "stand", "ms": 100}]},
  {"arms": "high", "eyes": "star", "ms": 700}]},

"dance": {"for": "idle break cheer", "w": 2, "steps": [
  {"eyes": "happy", "say": "@dance", "sign": ["note", 900], "ms": 120},
  {"any": [
    [{"rep": 4, "do": [
      {"arms": "left", "legs": "kickR", "lean": 1, "ms": 190}, {"arms": "out", "legs": "stand", "lean": 0, "ms": 90},
      {"arms": "wave2", "legs": "kickL", "lean": -1, "ms": 190}, {"arms": "out", "legs": "stand", "lean": 0, "ms": 90}]}],
    [{"rep": 4, "do": [
      {"sq": 1, "arms": "down", "ms": 130}, {"sq": -1, "arms": "high", "ms": 170},
      {"sq": 1, "arms": "down", "ms": 130}, {"sq": -1, "arms": "out", "ms": 170}]}],
    [{"rep": 3, "do": [
      {"lean": -2, "arms": "tilt", "ms": 170}, {"lean": -1, "ms": 90}, {"lean": 0, "ms": 90}, {"lean": 1, "ms": 90},
      {"lean": 2, "arms": "tilt2", "ms": 170}, {"lean": 1, "ms": 90}, {"lean": 0, "ms": 90}, {"lean": -1, "ms": 90}]}],
    [{"rep": 2, "do": [
      {"hop": 3, "dx": 4, "arms": "up"}, {"hop": 3, "dx": 4, "arms": "up"}, {"ms": 120},
      {"hop": 3, "dx": -4, "arms": "up"}, {"hop": 3, "dx": -4, "arms": "up"}, {"ms": 120}]}]]},
  {"sq": 0, "lean": 0, "legs": "wide", "arms": "wave2", "eyes": "wink", "puff": ["twinkle", 17, -5], "ms": 900}]},

"disco": {"for": "idle break cheer", "steps": [
  {"wear": "shades", "eyes": "open", "say": "@dance", "ms": 500},
  {"rep": 4, "do": [
    {"arms": "wave2", "lean": 1, "legs": "kickL", "ms": 230}, {"arms": "down", "lean": 0, "legs": "stand", "ms": 120},
    {"arms": "tilt", "lean": -1, "ms": 230}, {"lean": 0, "ms": 120}]},
  {"rep": 2, "do": [{"to_kx": -1, "ms": 220}, {"to_kx": 1, "ms": 220}]},
  {"arms": "wave2", "legs": "wide", "sign": "note", "ms": 1000}]},

"moonwalk": {"for": "idle break", "steps": [
  {"hat": "press", "wear": "shades", "arms": "salute", "say": "@moonwalk", "ms": 800},
  {"walk": -18, "arms": "down"}, {"arms": "wave2", "legs": "wide", "puff": ["twinkle", 17, -5], "ms": 900}]},

"sneeze": {"for": "idle winter", "steps": [
  {"eyes": "squint", "mouth": "o", "lean": -1, "say": "에… 에…", "hold": 900, "ms": 500}, {"lean": -2, "ms": 450}, {"eyes": "blink", "ms": 260},
  {"lean": 2, "eyes": "squint", "mouth": "shout", "say": "에취!", "hold": 1100, "puff": ["poofS", 18, 1], "slide": -4, "ms": 160},
  {"lean": 0, "mouth": null, "eyes": "wide", "ms": 400}, {"eyes": "blink", "arms": "salute", "say": "@sneeze", "ms": 1200}]},

"hiccup": {"for": "idle", "steps": [
  {"rep": 3, "do": [{"hop": 3, "eyes": "wide", "mouth": "o", "say": "딸꾹!", "hold": 600}, {"mouth": null, "eyes": "blink", "ms": 520}]},
  {"eyes": "sad", "sign": "sweat", "say": "@hiccup", "ms": 1500}]},

"butterfly": {"for": "idle spring", "steps": [
  {"items": {"b": ["bfly", 34, -20]}, "puff": ["twinkle", 34, -20], "move": {"b": [18, -10, 3]}, "eyes": "up", "ms": 1000},
  {"move": {"b": [-10, -8, 6]}, "eyes": "left", "say": "@butterfly", "ms": 1100}, {"move": {"b": [16, -14, 3]}, "eyes": "right", "ms": 1000},
  {"move": {"b": [6, -5]}, "eyes": "up", "ms": 700}, {"eyes": "up", "ms": 900}, {"eyes": "love", "ms": 900},
  {"move": {"b": [-22, -28, 4]}, "eyes": "left", "arms": "wave2", "ms": 1100}, {"drop": "b", "puff": ["twinkle", -22, -28], "arms": "wave1", "ms": 180}, {"arms": "wave2", "ms": 180}]},

"chick": {"for": "idle spring", "steps": [
  {"items": {"b": ["bird", 34, -22]}, "puff": ["poofS", 33, -23], "move": {"b": [6, -8, 4]}, "eyes": "up", "ms": 1300},
  {"drop": "b", "hat": "chick", "eyes": "wide", "ms": 500}, {"eyes": "up", "say": "@bird", "ms": 1200}, {"eyes": "happy", "walk": 8},
  {"hat": null, "items": {"b": ["bird", 6, -8]}, "move": {"b": [34, -28, 4]}, "eyes": "up", "arms": "wave2", "ms": 1100}, {"drop": "b", "puff": ["twinkle", 36, -28], "ms": 400}]},

"juggle": {"for": "idle break", "w": 2, "steps": [
  {"items": {"a": ["ball", 17, 2], "b": ["ballB", -4, 2], "c": ["ballY", 7, -16]}, "arms": "up", "eyes": "up", "say": "@juggle", "ms": 200},
  {"rep": 4, "do": [
    {"move": {"a": [7, -16, 3], "b": [17, 2], "c": [-4, 2, 0]}, "arms": "tilt", "ms": 260},
    {"move": {"a": [-4, 2, 0], "b": [7, -16, 3], "c": [17, 2]}, "arms": "tilt2", "ms": 260},
    {"move": {"a": [17, 2], "b": [-4, 2, 0], "c": [7, -16, 3]}, "arms": "tilt", "ms": 260}]},
  {"any": [
    [{"drop": "a b c", "arms": "high", "eyes": "happy", "burst": 10, "ms": 900}],
    [{"move": {"a": [24, 4], "b": [-12, 5], "c": [7, -4]}, "eyes": "squint", "ms": 260}, {"sq": 1, "puff": ["ring", 5, -4], "ms": 160},
     {"sq": 0, "move": {"c": [18, 5, 5]}, "eyes": "sad", "arms": "down", "say": "@oops", "ms": 500}, {"sign": "sweat", "ms": 900}]]}]},

"ball": {"for": "idle break", "steps": [
  {"items": {"b": ["ball", 19, 5]}, "eyes": "right", "say": "@ball", "ms": 500},
  {"rep": 3, "do": [{"move": {"b": [7, -6, 7]}, "arms": "out", "eyes": "up", "ms": 420}, {"sq": 1, "ms": 60}, {"sq": 0, "move": {"b": [19, 5, 7]}, "eyes": "right", "ms": 420}, {"move": {"b": [19, 5, 4]}, "ms": 260}]},
  {"legs": "kickR", "move": {"b": [36, -20, 6]}, "ms": 420}, {"drop": "b", "puff": ["twinkle", 37, -20], "arms": "high", "eyes": "happy", "ms": 900}]},

"rope": {"for": "idle break", "steps": [
  {"arms": "out", "eyes": "open", "say": "@exercise", "ms": 300},
  {"rep": [5, 7], "do": [{"items": {"r": ["ropeUp", -4, -7]}, "off": [0, 0], "ms": 170}, {"items": {"r": ["ropeDown", -4, 5]}, "off": [0, -5], "ms": 130}, {"off": [0, 0], "ms": 110}]},
  {"items": {}, "eyes": "squint", "arms": "down", "sign": "sweat", "ms": 900}, {"eyes": "happy", "ms": 500}]},

"lift": {"for": "idle break", "steps": [
  {"prop": "barbell", "py": 2, "arms": "hold", "eyes": "angry", "say": "@exercise", "ms": 700},
  {"shake": 1, "eyes": "squint", "ms": 700}, {"py": -3, "arms": "out", "shake": 1, "sign": "sweat", "ms": 700},
  {"py": -9, "arms": "high", "eyes": "star", "say": "@strong", "ms": 1200},
  {"py": 2, "arms": "hold", "sq": 1, "eyes": "blink", "puff": [["dust", -5, 7], ["dust", 19, 7]], "ms": 260}, {"prop": null, "sq": 0, "arms": "down", "eyes": "happy", "ms": 600}]},

"water": {"for": "idle spring break", "steps": [
  {"prop": "can", "arms": "wave1", "items": {"s": ["sprout1", 26, 8]}, "eyes": "right", "say": "@water", "ms": 600},
  {"add": {"d": ["drops", 22, 6]}, "ms": 1200},
  {"drop": "s", "add": {"s": ["sprout2", 25, 5]}, "puff": ["twinkle", 25, 0], "ms": 900},
  {"drop": "s", "add": {"s": ["bloom", 24, -1]}, "puff": [["twinkle", 20, -6], ["twinkle", 30, -5]], "eyes": "star", "ms": 700},
  {"drop": "d", "prop": null, "arms": "up", "eyes": "love", "say": "@bloom", "ms": 1400}]},

"sweep": {"for": "idle build", "steps": [
  {"prop": "broom", "arms": "wave1", "say": "@sweep", "ms": 300},
  {"rep": 3, "do": [{"px": 3, "eyes": "right", "puff": ["dust", 21, 6], "ms": 240}, {"px": 0, "ms": 200}, {"px": -2, "eyes": "down", "ms": 160}]},
  {"walk": 7}, {"rep": 2, "do": [{"px": 3, "puff": ["dust", 21, 6], "ms": 240}, {"px": 0, "ms": 200}]},
  {"eyes": "happy", "puff": ["twinkle", 17, -4], "ms": 800}]},

"call": {"for": "idle start deliver", "steps": [
  {"prop": "phonecall", "arms": "wave1", "eyes": "up", "say": "@call", "ms": 1800},
  {"eyes": "happy", "ms": 700}, {"rep": 2, "do": [{"dy": 1, "legs": "crouch", "eyes": "blink", "ms": 220}, {"dy": 0, "legs": "stand", "ms": 220}]},
  {"prop": null, "arms": "down", "eyes": "open", "ms": 300}]},

"bubbles": {"for": "idle summer break", "steps": [
  {"items": {"w": ["bubbler", 17, 2]}, "arms": "wave1", "mouth": "o", "eyes": "right", "say": "@bubbles", "ms": 500},
  {"add": {"a": ["bubbleT", 19, 1]}, "move": {"a": [24, -8, 1]}, "ms": 420}, {"add": {"b": ["bubbleS", 19, 0]}, "move": {"b": [30, -10, 2], "a": [22, -16]}, "ms": 700},
  {"add": {"c": ["bubbleS", 19, 0]}, "move": {"c": [14, -14, 2], "b": [33, -20], "a": [24, -24]}, "mouth": null, "eyes": "up", "ms": 900},
  {"move": {"c": [7, -5], "b": [34, -30]}, "ms": 700}, {"drop": "a b c", "puff": [["splash", 5, -4], ["splash", 34, -29], ["splash", 23, -24]], "eyes": "squint", "ms": 420}, {"drop": "w", "eyes": "happy", "arms": "down", "ms": 800}]},

"roll": {"for": "idle break", "w": 2, "steps": [
  {"arms": "high", "say": "@roll", "ms": 300}, {"sq": 1, "ms": 120}, {"sq": 0, "legs": "tuck", "ms": 10},
  {"rep": 2, "do": [{"rot": 1, "slide": 5, "ms": 110}, {"rot": 2, "oy": -1, "slide": 5, "ms": 110}, {"rot": 3, "oy": 0, "slide": 5, "ms": 110}, {"rot": 0, "slide": 5, "ms": 110}]},
  {"legs": "wide", "arms": "high", "eyes": "star", "puff": ["dust", 17, 7], "ms": 700}, {"eyes": "dizzy", "sign": "swirl", "lean": 1, "ms": 500}, {"lean": -1, "ms": 400}, {"lean": 0, "ms": 300}]},

"trip": {"for": "idle crawl fetch", "steps": [
  {"prop": "paper", "arms": "hold", "run": 12}, {"items": {"b": ["banana", 12, 7]}, "prop": null, "eyes": "wide", "arms": "high", "rot": 3, "off": [2, -5], "say": "@trip", "ms": 220},
  {"add": {"p": ["leaflet", 14, -4]}, "move": {"p": [26, 3, 9], "b": [30, 7]}, "rot": 3, "off": [3, 0], "ms": 300},
  {"rot": 0, "sq": 3, "off": [3, 0], "arms": "out", "eyes": "dead", "puff": [["dust", -4, 7], ["dust", 22, 7]], "ms": 900},
  {"sq": 0, "off": [0, 0], "arms": "down", "eyes": "dizzy", "sign": "swirl", "ms": 900}, {"eyes": "sad", "say": "@oops", "ms": 1000}, {"items": {}, "eyes": "open", "ms": 200}]},

"selfie": {"for": "idle break", "steps": [
  {"prop": "camera", "arms": "hold", "say": "@photo", "ms": 1100}, {"prop": null, "arms": "wave2", "eyes": "wink", "ms": 500},
  {"puff": ["flash", 3, -4], "ms": 260}, {"eyes": "happy", "puff": ["twinkle", 17, -6], "ms": 1000}]},

"plane": {"for": "idle break fetch", "steps": [
  {"prop": "paper", "arms": "hold", "eyes": "down", "say": "@fold", "ms": 700}, {"shake": 1, "ms": 300},
  {"prop": null, "arms": "wave2", "items": {"p": ["planeS", 14, -7]}, "eyes": "right", "ms": 500}, {"lean": -1, "ms": 220},
  {"lean": 1, "arms": "point", "move": {"p": [28, -14, 3]}, "ms": 500}, {"lean": 0, "eyes": "up", "move": {"p": [36, -18, 5]}, "ms": 700}, {"drop": "p", "puff": ["twinkle", 38, -18], "eyes": "happy", "ms": 900}]},

"magic": {"for": "idle break", "w": 2, "steps": [
  {"hat": "tophat", "prop": "wand", "arms": "wave1", "say": "@magic", "ms": 900},
  {"hat": null, "items": {"h": ["bighat", 21, -2]}, "eyes": "right", "ms": 400},
  {"rep": 2, "do": [{"py": -1, "arms": "wave2", "puff": ["twinkle", 24, -8], "ms": 200}, {"py": 0, "arms": "wave1", "ms": 200}]},
  {"under": {"r": ["rabbit", 28, 0]}, "puff": ["poof", 21, -12], "move": {"r": [28, -9]}, "eyes": "star", "say": "@tada", "ms": 500}, {"ms": 1300},
  {"move": {"r": [28, 1]}, "arms": "wave2", "ms": 400}, {"eyes": "happy", "puff": ["poof", 21, -4], "drop": "h r", "ms": 500}]},

"hero": {"for": "idle break cheer", "steps": [
  {"wear": "cape", "arms": "tilt2", "legs": "wide", "eyes": "angry", "say": "@hero", "ms": 1300},
  {"arms": "wave2", "legs": "tuck", "rise": 9, "ease": "out", "ms": 350}, {"ms": 700}, {"rise": "floor", "ease": "in", "ms": 260},
  {"legs": "wide", "sq": 1, "arms": "out", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 160}, {"sq": 0, "arms": "tilt2", "eyes": "wink", "ms": 1000}]},

"skate": {"for": "idle break", "steps": [
  {"items": {"s": ["skate", 1, 8]}, "off": [0, -2], "arms": "out", "eyes": "open", "say": "@skate", "ms": 500},
  {"slide": 24, "lean": -1, "ms": 900}, {"lean": 0, "arms": "high", "eyes": "happy", "off": [0, -8], "ms": 200}, {"off": [0, -2], "ms": 170},
  {"turn": true, "slide": 20, "lean": -1, "arms": "out", "ms": 800}, {"lean": 0, "items": {}, "off": [0, 0], "arms": "up", "eyes": "star", "ms": 700}]},

"handstand": {"for": "idle break", "steps": [
  {"arms": "high", "say": "@handstand", "ms": 400}, {"rot": 1, "ms": 110}, {"rot": 2, "off": [0, -1], "ms": 900},
  {"rep": 3, "do": [{"legs": "swingA", "ms": 240}, {"legs": "swingB", "ms": 240}]}, {"eyes": "squint", "shake": 1, "ms": 400},
  {"rot": 3, "off": [0, 0], "ms": 110}, {"rot": 0, "legs": "wide", "eyes": "happy", "puff": ["dust", 17, 7], "ms": 800}]},

"twirl": {"for": "idle break", "steps": [
  {"arms": "out", "eyes": "happy", "ms": 200}, {"rep": 3, "do": [{"to_kx": -1, "ms": 180}, {"to_kx": 1, "ms": 180}]},
  {"arms": "up", "eyes": "dizzy", "sign": "swirl", "lean": 1, "say": "@dizzy", "ms": 500}, {"lean": -1, "ms": 450}, {"lean": 1, "ms": 350}, {"lean": 0, "eyes": "blink", "ms": 400}]},

"peekaboo": {"for": "idle", "steps": [
  {"arms": "cover", "say": "까…", "hold": 900, "ms": 1000}, {"arms": "peek", "ms": 500}, {"arms": "cover", "ms": 500},
  {"arms": "high", "eyes": "happy", "mouth": "smile", "say": "까꿍!", "hold": 1300, "hop": 5}, {"ms": 700}]},

"tail": {"for": "idle", "steps": [
  {"eyes": "right", "ms": 300}, {"rep": 4, "do": [{"turn": true, "slide": 2, "gait": "run", "ms": 130}]},
  {"eyes": "dizzy", "sign": "swirl", "say": "@dizzy", "ms": 1200}, {"eyes": "blink", "ms": 300}]},

"doze": {"for": "late", "w": 2, "steps": [
  {"hat": "night", "eyes": "tired", "say": "@late", "ms": 1200}, {"eyes": "sleep", "sign": "zed", "dy": 1, "legs": "sit", "ms": 2600},
  {"eyes": "wide", "dy": 0, "legs": "stand", "sign": "bang", "ms": 500}, {"eyes": "tired", "ms": 600}]},

"cook": {"for": "idle lunch", "steps": [
  {"hat": "chef", "prop": "ramen", "arms": "hold", "eyes": "happy", "items": {"s": ["steam", 7, -10]}, "say": "@cook", "ms": 1400},
  {"items": {}, "eyes": "love", "ms": 900}]},

"call out": {"for": "cheer shout", "steps": [
  {"prop": "megaphone", "arms": "wave1", "say": "@shout", "ms": 400}, {"rep": 3, "do": [{"mouth": null, "sq": -1, "puff": ["ring", 20, -1], "ms": 200}, {"sq": 0, "ms": 200}]}, {"eyes": "happy", "ms": 500}]},

// ---- the seasons ---------------------------------------------------------------------------------
"snowman": {"for": "winter", "w": 2, "steps": [
  {"hat": "beanie", "wear": "scarf", "items": {"s": ["snowS", 17, 6]}, "eyes": "right", "say": "@snow", "ms": 600},
  {"off": [3, 0], "gait": "walk", "move": {"s": [21, 6]}, "ms": 500},
  {"drop": "s", "add": {"m": ["snowM", 21, 3]}, "move": {"m": [25, 3]}, "off": [6, 0], "gait": "walk", "ms": 600},
  {"off": [0, 0], "gait": "walk", "eyes": "right", "ms": 500}, {"drop": "m", "add": {"n": ["snowman", 23, -3]}, "puff": ["poof", 19, -3], "eyes": "star", "ms": 700},
  {"eyes": "happy", "arms": "up", "say": "@snowman", "ms": 1600}]},

"snow": {"for": "winter", "steps": [
  {"hat": "beanie", "wear": "scarf", "eyes": "up", "items": {"c": ["cloudy", -3, -35]}, "puff": ["poof", -1, -38], "fall": ["flake", 14], "say": "@snow", "ms": 2200}, {"arms": "high", "eyes": "happy", "ms": 900}, {"hop": 5}, {"hop": 5}, {"arms": "up", "ms": 900}]},

"tree": {"for": "christmas", "w": 3, "steps": [
  {"hat": "santa", "items": {"t": ["tree", 20, -2]}, "puff": ["poof", 16, -3], "eyes": "right", "say": "@xmas", "ms": 800},
  {"off": [4, 0], "arc": 5, "arms": "point", "puff": ["twinkle", 23, -5], "ms": 420}, {"puff": [["twinkle", 19, 2], ["twinkle", 28, 0]], "eyes": "star", "ms": 700},
  {"off": [0, 0], "gait": "walk", "add": {"g": ["gift", 31, 3]}, "puff": ["poofS", 31, 1], "ms": 500}, {"eyes": "happy", "arms": "up", "fall": ["flake", 10], "ms": 1700}]},

"gift": {"for": "christmas", "w": 2, "steps": [
  {"hat": "santa", "items": {"g": ["gift", 19, 3]}, "eyes": "right", "say": "@present", "ms": 900}, {"shake": 1, "ms": 400},
  {"drop": "g", "puff": ["poof", 14, -3], "burst": 16, "eyes": "wide", "ms": 400}, {"prop": "donut", "arms": "hold", "eyes": "love", "say": "@yum", "ms": 1500}]},

"petalfall": {"for": "spring", "steps": [
  {"eyes": "up", "fall": ["petal", 14], "say": "@spring", "ms": 2000}, {"eyes": "love", "arms": "up", "ms": 900}, {"hat": "flower", "eyes": "happy", "ms": 1200}]},
"leaffall": {"for": "autumn", "steps": [
  {"eyes": "up", "fall": ["leafR", 7], "say": "@autumn", "ms": 900}, {"fall": ["leafY", 6], "ms": 1300}, {"arms": "up", "eyes": "happy", "ms": 1200}]},
"melon": {"for": "summer", "steps": [
  {"hat": "straw", "items": {"m": ["melon", 4, 3]}, "arms": "hold", "eyes": "happy", "say": "@summer", "ms": 1300}, {"mouth": null, "eyes": "blink", "ms": 400}, {"eyes": "love", "ms": 1100}]},
"fan": {"for": "summer", "steps": [
  {"items": {"f": ["fan", 21, 2]}, "eyes": "blink", "arms": "out", "say": "@hot", "ms": 1600}, {"lean": -1, "eyes": "happy", "ms": 1400}, {"lean": 0, "ms": 300}]},
"rain": {"for": "rain", "steps": [
  {"items": {"u": ["umbrella", 6, -16], "c": ["cloudy", -3, -36]}, "puff": ["poof", -1, -38], "arms": "wave2", "eyes": "up", "fall": ["b", 26], "say": "@rain", "ms": 2400}, {"eyes": "open", "walk": 10}, {"eyes": "happy", "ms": 700}]},
"ghost": {"for": "halloween", "w": 3, "steps": [
  {"hat": "witch", "say": "@halloween", "ms": 800}, {"items": {"g": ["ghost", 26, 0]}, "puff": ["poof", 22, -3], "eyes": "wide", "sign": "bang", "ms": 700},
  {"move": {"g": [20, -4, 2]}, "eyes": "squint", "shake": 1, "ms": 900}, {"drop": "g", "puff": ["poof", 16, -5], "eyes": "happy", "ms": 900}]},
"lantern": {"for": "seollal chuseok", "w": 3, "steps": [
  {"hat": "gat", "arms": "out", "eyes": "happy", "say": "@holiday", "ms": 800}, {"dy": 1, "legs": "crouch", "sq": 1, "eyes": "blink", "ms": 1000}, {"dy": 0, "legs": "stand", "sq": 0, "eyes": "happy", "ms": 1200}]},
"moonwish": {"for": "chuseok", "w": 3, "steps": [
  {"hat": "gat", "items": {"m": ["moonie", 24, -24]}, "eyes": "up", "say": "@moon", "ms": 2000}, {"eyes": "blink", "arms": "hold", "ms": 1400}, {"eyes": "happy", "ms": 700}]},

// ---- moods (clawdSay('cheer') on the pages, and how a run ended) ------------------------------------
"cheer": {"for": "cheer", "w": 2, "steps": [
  {"eyes": "happy", "cheeks": true, "burst": 22, "hop": 12, "arms": "high"}, {"hop": 8, "arms": "up"}, {"arms": "high", "ms": 600}]},
"cheerpop": {"for": "cheer", "steps": [
  {"prop": "popper", "arms": "wave1", "eyes": "squint", "ms": 380}, {"burst": 26, "eyes": "happy", "puff": ["ring", 17, -6], "hop": 5}, {"prop": null, "arms": "high", "ms": 800}]},
"cheerup": {"for": "cheer", "steps": [
  {"prop": "trophy", "arms": "high", "eyes": "star", "burst": 14, "puff": [["twinkle", -3, -10], ["twinkle", 16, -11]], "hop": 6}, {"hop": 6}, {"ms": 700}]},
"cheerspin": {"for": "cheer", "steps": [
  {"arms": "high", "eyes": "happy", "sq": 1, "ms": 120}, {"sq": -1, "rise": 11, "ease": "out", "burst": 18, "ms": 240}, {"sq": 0, "to_kx": -1, "ms": 110}, {"to_kx": 1, "ms": 110},
  {"rise": "floor", "ease": "in", "ms": 220}, {"sq": 1, "arms": "out", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 110}, {"sq": 0, "arms": "high", "ms": 600}]},

"wave": {"for": "wave", "steps": [
  {"eyes": "happy", "rep": 1, "do": [{"eyes": "happy", "arms": "wave2", "ms": 170}]}, {"rep": 3, "do": [{"arms": "wave1", "ms": 160}, {"arms": "wave2", "ms": 160}]}, {"ms": 300}]},
"wavebig": {"for": "wave", "steps": [
  {"eyes": "happy", "hop": 5, "arms": "high"}, {"rep": 3, "do": [{"arms": "left", "lean": -1, "ms": 180}, {"arms": "wave2", "lean": 1, "ms": 180}]}, {"lean": 0, "ms": 240}]},
"bow": {"for": "wave", "steps": [
  {"arms": "hold", "eyes": "blink", "sq": 1, "lean": 1, "ms": 700}, {"sq": 0, "lean": 0, "eyes": "happy", "ms": 700}]},

"dizzy": {"for": "dizzy", "steps": [
  {"eyes": "dizzy", "sign": ["swirl", 1500], "lean": 1, "ms": 350}, {"lean": -1, "ms": 350}, {"lean": 1, "ms": 350}, {"lean": -1, "ms": 350}, {"lean": 0, "ms": 200}]},
"dizzyfall": {"for": "dizzy", "steps": [
  {"eyes": "dizzy", "sign": ["swirl", 1000], "lean": 2, "ms": 400}, {"lean": -2, "ms": 400}, {"lean": 0, "rot": 1, "off": [2, 0], "eyes": "dead", "puff": ["dust", 17, 7], "ms": 1000}, {"rot": 0, "off": [0, 0], "eyes": "blink", "ms": 400}]},

"sad": {"for": "sad", "steps": [
  {"eyes": "sad", "arms": "hold", "sign": ["sweat", 1200], "ms": 1700}]},
"cry": {"for": "sad", "steps": [
  {"eyes": "cry", "mouth": "wavy", "dy": 1, "legs": "sit", "ms": 900}, {"shake": 1, "ms": 600}, {"dy": 0, "legs": "stand", "mouth": null, "eyes": "sad", "arms": "salute", "ms": 700}]},

"surprise": {"for": "surprise", "steps": [
  {"eyes": "wide", "sign": ["bang", 900], "hop": 6, "arms": "up"}, {"ms": 600}]},
"surprisebig": {"for": "surprise", "steps": [
  {"eyes": "wide", "mouth": "o", "sq": -2, "arms": "high", "sign": ["bang", 900], "slide": -3, "ms": 160}, {"sq": 0, "ms": 700}, {"mouth": null, "ms": 200}]},

"love": {"for": "love", "steps": [
  {"eyes": "happy", "cheeks": true, "sign": ["heart", 1300], "ms": 1300}]},
"loveeyes": {"for": "love", "steps": [
  {"eyes": "love", "arms": "up", "puff": ["twinkle", 16, -5], "add": {"a": ["heartS", 3, -5], "b": ["heartS", 13, -5]}, "move": {"a": [-1, -14, 1], "b": [17, -15, 1]}, "ms": 1100}, {"items": {}, "ms": 300}]},

"puzzled": {"for": "ask", "steps": [
  {"eyes": "up", "lean": 1, "sign": ["huh", 1200], "arms": "tilt", "ms": 1300}, {"lean": 0, "ms": 200}]},
"pout": {"steps": [
  {"eyes": "angry", "mouth": "flat", "sign": "anger", "say": "@pout", "ms": 1100}, {"back": true, "ms": 2200}, {"back": false, "eyes": "left", "ms": 500}, {"eyes": "right", "ms": 400}, {"eyes": "happy", "say": "@forgive", "ms": 1200}]},
"melt": {"for": "pet", "steps": [
  {"eyes": "happy", "cheeks": true, "sq": 1, "ms": 220}, {"sq": 2, "sign": "heart", "ms": 900}, {"sq": 3, "ms": 700}, {"sq": 1, "ms": 120}, {"sq": -1, "ms": 120}, {"sq": 0, "ms": 300}]},
"purr": {"for": "pet", "steps": [
  {"eyes": "blink", "cheeks": true, "lean": -1, "sign": ["heartS", 500], "ms": 300}, {"lean": 1, "ms": 300}, {"lean": -1, "sign": ["heart", 600], "ms": 300}, {"lean": 0, "eyes": "happy", "ms": 600}]},
"highfive": {"steps": [
  {"arms": "wave2", "eyes": "happy", "say": "@highfive", "ms": 220}, {"off": [1, -4], "ms": 110}, {"puff": ["ring", 14, -8], "burst": 8, "ms": 160}, {"off": [0, 0], "ms": 140}, {"arms": "high", "ms": 600}]},
"tickle": {"for": "poke", "steps": [
  {"eyes": "squint", "mouth": "open", "shake": 1, "say": "@tickle", "ms": 700}, {"mouth": null, "eyes": "happy", "ms": 500}]},
"boing": {"for": "poke", "steps": [
  {"sq": 2, "eyes": "squint", "ms": 110}, {"sq": -1, "eyes": "wide", "hop": 9, "arms": "high"}, {"sq": 1, "arms": "out", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 100}, {"sq": 0, "eyes": "happy", "ms": 500}]},
"jump": {"for": "poke", "steps": [{"hop": 10, "eyes": "happy", "arms": "high"}, {"sq": 1, "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 90}, {"sq": 0, "ms": 500}]},
"flip": {"for": "poke", "steps": [
  {"sq": 1, "ms": 100}, {"sq": 0, "legs": "tuck", "arms": "high", "rise": 12, "ease": "out", "ms": 230}, {"rot": 1, "ms": 60}, {"rot": 2, "ms": 60}, {"rot": 3, "ms": 60},
  {"rot": 0, "rise": "floor", "ease": "in", "ms": 220}, {"sq": 1, "arms": "out", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 110}, {"sq": 0, "legs": "stand", "arms": "high", "eyes": "star", "ms": 600}]},
"blushing": {"for": "poke", "steps": [{"eyes": "right", "cheeks": true, "arms": "salute", "lean": 1, "ms": 900}, {"lean": 0, "eyes": "happy", "ms": 500}]},
// ---- fed, dropped, waiting for you ("$" is what he was given) ------------------------
"eat": {"steps": [
  {"prop": "$", "arms": "hold", "eyes": "love", "say": "@snack", "ms": 1300},
  {"py": -1, "eyes": "blink", "mouth": "o", "ms": 200}, {"bite": 1, "py": 0, "eyes": "happy", "puff": ["dust", 12, 2], "ms": 140}, {"rep": 3, "do": [{"mouth": "chew", "ms": 150}, {"mouth": null, "ms": 130}]},
  {"py": -1, "eyes": "blink", "mouth": "o", "ms": 200}, {"bite": 2, "py": 0, "eyes": "happy", "puff": ["dust", 9, 2], "ms": 140}, {"rep": 3, "do": [{"mouth": "chew", "ms": 150}, {"mouth": null, "ms": 130}]},
  {"py": -1, "eyes": "blink", "mouth": "o", "ms": 200}, {"prop": null, "bite": 0, "py": 0, "eyes": "happy", "puff": ["dust", 7, 2], "ms": 140}, {"rep": 3, "do": [{"mouth": "chew", "ms": 150}, {"mouth": null, "ms": 130}]},
  {"mouth": null, "eyes": "love", "cheeks": true, "arms": "up", "sign": ["heart", 1200], "say": "@ate", "ms": 1300}]},
"stuffed": {"steps": [
  {"prop": "$", "arms": "hold", "eyes": "tired", "say": "@full", "ms": 1400}, {"rep": 2, "do": [{"py": -1, "eyes": "squint", "mouth": "o", "ms": 260}, {"py": 0, "mouth": "chew", "ms": 300}]},
  {"prop": null, "mouth": null, "sq": 1, "eyes": "tired", "arms": "hold", "ms": 500}, {"sq": 2, "eyes": "dizzy", "sign": "sweat", "ms": 1500}, {"sq": 1, "eyes": "happy", "ms": 600}]},
"landsoft": {"steps": [{"sq": 1, "arms": "out", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 90}, {"sq": 0, "ms": 200}]},
"land": {"steps": [{"sq": 2, "arms": "out", "eyes": "squint", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 100}, {"sq": -1, "ms": 90}, {"sq": 0, "eyes": "happy", "ms": 500}]},
"landhard": {"steps": [
  {"sq": 4, "arms": "out", "eyes": "dead", "shake": 1, "puff": [["poofS", -8, 3], ["poofS", 17, 3]], "ms": 380}, {"ms": 500}, {"sq": 2, "ms": 110}, {"sq": -1, "eyes": "wide", "ms": 110}, {"sq": 0, "eyes": "dizzy", "sign": "swirl", "ms": 900}, {"eyes": "blink", "ms": 200}]},
"splat": {"steps": [
  {"sq": 5, "arms": "out", "eyes": "dead", "shake": 2, "puff": [["poof", -12, -2], ["poof", 10, -2]], "ms": 450}, {"ms": 900}, {"eyes": "wide", "ms": 300}, {"sq": 3, "ms": 120}, {"sq": 5, "ms": 160}, {"sq": -2, "arms": "high", "ms": 140},
  {"sq": 0, "eyes": "dizzy", "sign": "swirl", "lean": 1, "ms": 500}, {"lean": -1, "ms": 500}, {"lean": 0, "eyes": "blink", "ms": 300}]},
"beg": {"for": "wait", "w": 3, "steps": [
  {"prop": "signbang", "arms": "high", "eyes": "wide", "hop": 5}, {"eyes": "open", "ms": 1500}, {"eyes": "left", "ms": 500}, {"eyes": "right", "ms": 500}, {"hop": 4}, {"eyes": "happy", "ms": 1500}]},
"begdown": {"for": "wait", "w": 2, "steps": [
  {"prop": "signdown", "arms": "high", "eyes": "happy", "ms": 1300}, {"rep": 3, "do": [{"sq": 1, "ms": 120}, {"sq": 0, "ms": 160}]}, {"eyes": "open", "ms": 1600}]},
"beghere": {"for": "wait", "w": 2, "steps": [
  {"eyes": "happy", "hop": 6, "arms": "high"}, {"rep": 3, "do": [{"arms": "wave2", "ms": 170}, {"arms": "wave1", "ms": 170}]}, {"arms": "down", "eyes": "open", "ms": 1200}]},
"begpace": {"for": "wait", "steps": [
  {"eyes": "up", "arms": "hold", "walk": 9}, {"turn": true, "walk": 9}, {"eyes": "tired", "sign": "dots", "ms": 1200}, {"eyes": "open", "ms": 300}]},
"begpeek": {"for": "wait", "steps": [
  {"prop": "binos", "arms": "up", "eyes": "none", "ms": 1100}, {"lean": 1, "ms": 500}, {"lean": 0, "prop": null, "arms": "wave2", "eyes": "happy", "sign": "bang", "ms": 1200}]},
"finished": {"for": "finish", "w": 3, "steps": [
  {"prop": "signdone", "arms": "high", "eyes": "happy", "burst": 24, "hop": 9}, {"hop": 6}, {"eyes": "star", "ms": 1600}]},
"handover": {"for": "finish", "w": 2, "steps": [
  {"prop": "parcel", "arms": "high", "eyes": "happy", "run": 14}, {"prop": null, "arms": "out", "items": {"g": ["giftbox", 18, 1], "t": ["giftlid", 18, -4]}, "puff": ["dust", 16, 7], "ms": 700},
  {"move": {"t": [30, -26, 4]}, "burst": 26, "arms": "high", "eyes": "star", "ms": 500}, {"drop": "t", "under": {"p": ["pdf", 23, 0]}, "move": {"p": [23, -14]}, "puff": ["twinkle", 32, -16], "ms": 500}, {"eyes": "happy", "hop": 6}, {"ms": 1300}]},
"grumble": {"for": "poke", "w": 1, "steps": [{"eyes": "angry", "cheeks": true, "arms": "tilt2", "shake": 1, "ms": 500}, {"eyes": "happy", "arms": "down", "ms": 600}]},
"wink": {"for": "poke", "steps": [{"eyes": "wink", "arms": "wave2", "puff": ["twinkle", 16, -5], "ms": 1000}]},
"shiver": {"for": "poke", "steps": [{"eyes": "wide", "shake": 1, "arms": "up", "ms": 500}, {"eyes": "blink", "ms": 200}, {"eyes": "open", "ms": 400}]},
"look about": {"steps": [{"eyes": "left", "ms": 500}, {"eyes": "right", "ms": 600}, {"eyes": "up", "ms": 500}, {"eyes": "blink", "ms": 160}]},
"look down": {"steps": [{"eyes": "down", "lean": 1, "ms": 900}, {"eyes": "wide", "sign": "sweat", "ms": 700}, {"lean": 0, "eyes": "blink", "ms": 200}]},
"get ready": {"steps": [{"sq": 1, "eyes": "up", "arms": "out", "ms": 260}, {"sq": 2, "eyes": "squint", "ms": 200}]},
"whistle": {"for": "idle", "steps": [{"eyes": "up", "mouth": "o", "arms": "hold", "sign": ["note", 700], "walk": 8}, {"sign": ["note2", 700], "walk": 8}, {"mouth": null, "eyes": "blink", "ms": 200}]},
"hopping": {"for": "idle crawl", "steps": [{"eyes": "happy", "hop": 5, "dx": 6}, {"ms": 90}, {"hop": 5, "dx": 6}, {"ms": 90}, {"hop": 7, "dx": 7, "arms": "high"}, {"ms": 300}]},
"startle": {"for": "poke", "steps": [{"eyes": "wide", "sign": ["bang", 700], "hop": 6}, {"eyes": "blink", "arms": "hold", "ms": 500}, {"eyes": "happy", "ms": 400}]}
},

// ---- coming out -------------------------------------------------------------------------------------------
"enter": {
"smoke": {"steps": [
  {"hide": true, "puff": ["poof", -1, -3], "ms": 230}, {"hide": false, "arms": "high", "eyes": "happy", "ms": 700}]},
"chute": {"for": "high", "w": 2, "steps": [
  {"alt": "out", "legs": "swingA", "arms": "high", "eyes": "wide", "items": {"c": ["chute", -5, -16], "k": ["cords", -3, -9]}, "ms": 0},
  {"rise": "floor", "gait": "swing", "ms": 3400}, {"items": {}, "sq": 1, "arms": "out", "eyes": "blink", "puff": [["dust", -4, 7], ["dust", 18, 7]], "ms": 140}, {"sq": 0, "eyes": "happy", "arms": "high", "ms": 600}]},
"brolly": {"for": "high", "w": 2, "steps": [
  {"alt": "out", "arms": "wave2", "legs": "swingA", "eyes": "open", "items": {"u": ["umbrella", 6, -16]}, "ms": 0},
  {"rise": "floor", "gait": "swing", "ms": 3600}, {"items": {}, "arms": "out", "sq": 1, "puff": ["dust", 17, 7], "ms": 120}, {"sq": 0, "eyes": "happy", "ms": 500}]},
"hole": {"w": 2, "steps": [
  {"items": {"h": ["hole", -3, 8]}, "oy": 14, "clip": 10, "ms": 350}, {"off": [0, 6], "ms": 320}, {"eyes": "left", "ms": 420}, {"eyes": "right", "ms": 420},
  {"off": [0, 13], "ms": 150}, {"ms": 300}, {"off": [0, 0], "arc": 14, "arms": "high", "eyes": "happy", "ms": 520}, {"clip": null, "items": {}, "sq": 1, "arms": "out", "ms": 110}, {"sq": 0, "ms": 400}]},
"door": {"w": 2, "steps": [
  {"hide": true, "items": {"d": ["door", 1, -7]}, "puff": ["poof", -1, -4], "ms": 700},
  {"hide": false, "items": {"w": ["doorway", 1, -7], "l": ["doorleaf", -2, -8]}, "ms": 350}, {"eyes": "left", "ms": 260}, {"eyes": "right", "ms": 260},
  {"arms": "wave2", "eyes": "happy", "ms": 200}, {"arms": "wave1", "ms": 160}, {"arms": "wave2", "ms": 160}, {"arms": "down", "items": {}, "puff": ["poof", -1, -4], "ms": 420}]},
"crash": {"for": "high", "steps": [
  {"alt": "out", "rot": 2, "arms": "high", "legs": "tuck", "eyes": "wide", "ms": 0}, {"rise": "floor", "ease": "in", "ms": 900},
  {"rot": 0, "sq": 5, "arms": "out", "eyes": "dead", "shake": 1, "puff": [["poofS", -9, 2], ["poofS", 18, 2]], "ms": 500}, {"ms": 500}, {"sq": 3, "ms": 120}, {"sq": -1, "eyes": "wide", "ms": 120},
  {"sq": 0, "arms": "down", "eyes": "dizzy", "sign": "swirl", "ms": 1000}, {"eyes": "blink", "ms": 250}]},
"crate": {"for": "high", "steps": [
  {"hide": true, "alt": "out", "items": {"c": ["crate", -1, 0]}, "ms": 0}, {"rise": "floor", "ease": "in", "ms": 700}, {"shake": 1, "puff": [["dust", -6, 7], ["dust", 21, 7]], "ms": 260}, {"ms": 400}, {"shake": 1, "ms": 300}, {"ms": 200},
  {"hide": false, "oy": 2, "items": {"i": ["cratein", -1, -2], "c": ["crate", -1, 0], "l": ["flapL", -7, -4], "r": ["flapR", 17, -4]}, "off": [0, -6], "eyes": "wide", "ms": 200}, {"eyes": "left", "ms": 260}, {"eyes": "right", "ms": 260},
  {"off": [0, -11], "arc": 9, "arms": "high", "eyes": "happy", "burst": 14, "ms": 420}, {"items": {}, "off": [0, 0], "puff": ["poof", -1, -3], "ms": 200}, {"sq": 1, "ms": 90}, {"sq": 0, "ms": 300}]},
"ufo": {"for": "high", "steps": [
  {"hide": true, "alt": 60, "items": {"u": ["ufo", -5, -21]}, "ms": 0}, {"rise": "floor", "ease": "out", "ms": 900},
  {"under": {"b": ["beam", -1, -9]}, "hide": false, "oy": -12, "legs": "tuck", "arms": "out", "eyes": "wide", "ms": 260}, {"off": [0, 0], "ms": 900}, {"drop": "b", "legs": "stand", "eyes": "up", "ms": 250},
  {"arms": "wave2", "eyes": "happy", "move": {"u": [-5, -26]}, "ms": 500}, {"items": {}, "puff": ["flash", 3, -26], "ms": 300}, {"puff": ["twinkle", 6, -26], "ms": 600}]},
"pixels": {"w": 2, "steps": [
  {"gone": 1.0, "eyes": "blink", "ms": 0}, {"to_gone": 0, "ms": 1100}, {"eyes": "open", "ms": 200}, {"eyes": "happy", "hop": 5}]},
"balloon": {"for": "high", "steps": [
  {"alt": "out", "arms": "wave2", "legs": "swingA", "eyes": "happy", "items": {"b": ["balloons", 8, -16]}, "ms": 0}, {"rise": "floor", "gait": "swing", "ms": 3600},
  {"arms": "high", "move": {"b": [10, -30]}, "eyes": "up", "ms": 900}, {"items": {}, "puff": [["splash", 10, -29], ["splash", 17, -31], ["splash", 23, -29]], "eyes": "wide", "sign": "bang", "ms": 600}, {"arms": "down", "eyes": "happy", "ms": 300}]},
"tv": {"steps": [
  {"kx": 0.1, "ky": 0.12, "ms": 0}, {"to_kx": 1.7, "ms": 180}, {"to_ky": 1.15, "to_kx": 0.9, "ms": 160}, {"kx": 1, "ky": 1, "eyes": "wide", "ms": 300}, {"eyes": "happy", "ms": 400}]},
"gift": {"for": "christmas high", "w": 6, "steps": [
  {"hide": true, "alt": "out", "items": {"g": ["giftbox", -1, 1], "t": ["giftlid", -1, -4]}, "ms": 0}, {"rise": "floor", "ease": "in", "ms": 800}, {"shake": 1, "ms": 300}, {"ms": 300}, {"shake": 1, "ms": 300},
  {"hide": false, "hat": "santa", "oy": 2, "move": {"t": [14, -26, 4]}, "off": [0, -11], "arms": "high", "eyes": "happy", "burst": 24, "ms": 460}, {"items": {}, "puff": ["poof", -1, -3], "off": [0, 0], "ms": 200}, {"sq": 1, "ms": 90}, {"sq": 0, "ms": 500}]}
},

// ---- and going: poof! --------------------------------------------------------------------------------------------
"leave": {
"poof": {"w": 3, "steps": [
  {"arms": "wave2", "eyes": "happy", "say": "@bye", "ms": 600}, {"rep": 2, "do": [{"arms": "wave1", "ms": 160}, {"arms": "wave2", "ms": 160}]}, {"ms": 700},
  {"sq": 2, "arms": "down", "eyes": "squint", "ms": 240}, {"sq": -1, "arms": "high", "off": [0, -7], "ms": 130}, {"hide": true, "puff": ["poof", -1, -9], "ms": 480}, {"puff": ["twinkle", 6, -4], "ms": 600}]},
"spin": {"w": 2, "steps": [
  {"eyes": "happy", "arms": "out", "say": "@bye", "ms": 1300}, {"rep": 1, "do": [{"to_kx": -1, "ms": 260}, {"to_kx": 1, "ms": 260}]}, {"rep": 2, "do": [{"to_kx": -1, "ms": 130}, {"to_kx": 1, "ms": 130}]},
  {"to_kx": -0.8, "to_ky": 0.8, "ms": 90}, {"to_kx": 0.65, "to_ky": 0.65, "ms": 90}, {"to_kx": -0.5, "to_ky": 0.5, "ms": 80}, {"to_kx": 0.35, "to_ky": 0.35, "ms": 80}, {"to_kx": -0.2, "to_ky": 0.2, "ms": 70},
  {"hide": true, "puff": [["ring", 4, 1], ["twinkle", 6, 3]], "ms": 700}]},
"rocket": {"for": "high", "w": 2, "steps": [
  {"items": {"r": ["rocketE", 19, -9]}, "puff": ["poof", 17, -5], "eyes": "star", "say": "@rocket", "ms": 1300}, {"off": [18, -6], "arc": 9, "arms": "high", "ms": 460}, {"hide": true, "items": {"r": ["rocket", 19, -9]}, "puff": ["poofS", 23, -6], "ms": 300},
  {"add": {"n": ["three", 26, -17]}, "ms": 480}, {"drop": "n", "add": {"n": ["two", 26, -17]}, "ms": 480}, {"drop": "n", "add": {"n": ["one", 26, -17]}, "ms": 480},
  {"drop": "n", "under": {"f": ["flame", 23, 9]}, "shake": 1, "puff": [["poofS", 14, 4], ["poofS", 31, 4]], "ms": 600}, {"rise": "out", "ms": 1500}]},
"balloons": {"for": "high", "w": 2, "steps": [
  {"items": {"b": ["balloons", 8, -16]}, "arms": "wave2", "eyes": "up", "say": "@bye", "ms": 1100}, {"legs": "swingA", "rise": 5, "ms": 500}, {"eyes": "happy", "gait": "swing", "rise": "out", "ease": "", "far": 18, "ms": 4200}]},
"crate": {"w": 2, "steps": [
  {"items": {"i": ["cratein", 18, -2], "c": ["crate", 18, 0], "l": ["flapL", 12, -4], "r": ["flapR", 36, -4]}, "puff": ["poof", 17, -3], "eyes": "right", "say": "@box", "ms": 1300},
  {"off": [19, -6], "arc": 10, "arms": "high", "ms": 460}, {"clip": 0, "arms": "down", "ms": 200}, {"eyes": "left", "ms": 300}, {"eyes": "happy", "arms": "wave2", "ms": 500}, {"off": [19, 3], "ms": 200},
  {"hide": true, "drop": "l r i", "ms": 350}, {"shake": 1, "ms": 420}, {"ms": 250}, {"drop": "c", "puff": ["poof", 17, -3], "ms": 480}, {"puff": ["twinkle", 25, 2], "ms": 560}]},
"hole": {"w": 2, "steps": [
  {"items": {"h": ["hole", -3, 8]}, "eyes": "down", "say": "@bye", "off": [0, -4], "arms": "high", "ms": 160}, {"eyes": "wide", "legs": "runA", "ms": 220}, {"legs": "runB", "ms": 180}, {"legs": "runA", "ms": 180}, {"legs": "runB", "ms": 180},
  {"clip": 10, "off": [0, 14], "ms": 240}, {"ms": 400}, {"off": [0, 5], "eyes": "happy", "arms": "wave2", "ms": 260}, {"arms": "wave1", "ms": 160}, {"arms": "wave2", "ms": 160}, {"ms": 260}, {"off": [0, 14], "ms": 200},
  {"hide": true, "add": {"l": ["lid", -2, -14]}, "move": {"l": [-2, 7]}, "ms": 220}, {"shake": 1, "puff": [["dust", -6, 7], ["dust", 21, 7]], "ms": 200}, {"ms": 500}, {"items": {}, "puff": ["poofS", 4, 4], "ms": 400}]},
"door": {"w": 2, "steps": [
  {"items": {"w": ["doorway", 20, -7], "l": ["doorleaf", 17, -8]}, "puff": ["poof", 18, -4], "eyes": "right", "say": "@home", "prop": "case", "ms": 1200}, {"off": [19, 0], "gait": "walk", "ms": 1200},
  {"arms": "wave2", "eyes": "happy", "ms": 200}, {"arms": "wave1", "ms": 160}, {"arms": "wave2", "ms": 160}, {"arms": "wave1", "ms": 160}, {"hide": true, "items": {"d": ["door", 20, -7]}, "ms": 700}, {"items": {}, "puff": ["poof", 18, -4], "ms": 480}, {"puff": ["twinkle", 26, 0], "ms": 560}]},
"ufo": {"for": "high", "w": 2, "steps": [
  {"eyes": "up", "puff": ["twinkle", 6, -21], "ms": 700}, {"items": {"u": ["ufo", -5, -21]}, "puff": ["flash", 3, -21], "ms": 260}, {"sign": "huh", "say": "@ufo", "ms": 900}, {"under": {"b": ["beam", -1, -9]}, "eyes": "wide", "arms": "up", "ms": 450},
  {"legs": "swingA", "off": [0, -5], "gait": "swing", "ms": 900}, {"off": [0, -14], "gait": "swing", "ms": 700}, {"hide": true, "drop": "b", "ms": 260}, {"rise": 6, "ms": 200}, {"rise": "out", "far": 40, "ms": 700}]},
"cannon": {"for": "high", "w": 2, "steps": [
  {"items": {"c": ["cannon", 19, -2]}, "puff": ["poof", 17, -4], "eyes": "right", "say": "@cannon", "hat": "pilot", "ms": 1300}, {"off": [23, -9], "arc": 9, "arms": "high", "ms": 480}, {"hide": true, "ms": 400},
  {"shake": 1, "ms": 500}, {"items": {}, "slide": 24, "alt": 10, "ox": 0, "oy": 0, "puff": ["boom", 1, 1], "hide": false, "rot": 1, "arms": "high", "legs": "tuck", "eyes": "squint", "ms": 0}, {"ms": 40}, {"rise": "out", "ease": "", "far": 90, "ms": 700}]},
"tv": {"w": 2, "steps": [
  {"eyes": "happy", "arms": "wave2", "say": "@bye", "ms": 1300}, {"arms": "down", "eyes": "blink", "ms": 200}, {"to_kx": 1.7, "to_ky": 0.12, "ms": 170}, {"to_kx": 0.12, "ms": 200}, {"hide": true, "puff": ["twinkle", 6, 6], "ms": 650}]},
"wind": {"w": 2, "steps": [
  {"eyes": "happy", "arms": "salute", "say": "@bye", "ms": 1500}, {"eyes": "blink", "arms": "out", "ms": 300}, {"to_gone": 1.0, "ms": 1700}, {"hide": true, "ms": 200}]},
"ninja": {"w": 2, "steps": [
  {"hat": "ninja", "wear": "mask", "eyes": "angry", "arms": "hold", "say": "@ninja", "ms": 1400}, {"hop": 7, "arms": "high"}, {"hide": true, "puff": ["poof", -1, -4], "ms": 180}, {"items": {"l": ["log", 3, -3]}, "ms": 700},
  {"shake": 1, "ms": 200}, {"ms": 400}, {"items": {}, "puff": ["poofS", 4, 2], "ms": 400}]},
"plane": {"for": "high", "w": 2, "steps": [
  {"items": {"p": ["plane", -4, 2]}, "off": [0, -5], "eyes": "right", "arms": "hold", "hat": "pilot", "say": "@fly", "puff": ["poofS", 4, 3], "ms": 1300}, {"rise": 4, "ms": 400}, {"arms": "high", "eyes": "happy", "rise": "out", "far": 70, "ms": 1900}]},
"tophat": {"w": 2, "steps": [
  {"prop": "wand", "arms": "wave1", "say": "@magic", "ms": 1200}, {"py": -1, "arms": "wave2", "puff": ["twinkle", 19, -9], "ms": 260}, {"prop": null, "arms": "down", "eyes": "up", "items": {"h": ["bighat", -2, -30]}, "move": {"h": [-2, -2]}, "ms": 380},
  {"hide": true, "shake": 1, "ms": 220}, {"ms": 400}, {"shake": 1, "ms": 240}, {"ms": 260}, {"move": {"h": [-2, -13]}, "ms": 260}, {"puff": ["twinkle", 6, 3], "ms": 600}, {"move": {"h": [-2, -2]}, "ms": 200}, {"items": {}, "puff": ["poof", -1, -5], "ms": 480}]},
"dig": {"w": 2, "steps": [
  {"prop": "shovel", "hat": "hard", "arms": "wave1", "say": "@bye", "ms": 900}, {"items": {"h": ["hole", -3, 8]}, "clip": 10, "ms": 10},
  {"rep": 2, "do": [{"py": 3, "eyes": "squint", "puff": [["dust", -4, 6], ["dust", 18, 6]], "ms": 140}, {"py": 0, "ms": 140}]}, {"off": [0, 4], "ms": 160}, {"rep": 2, "do": [{"py": 3, "puff": [["dust", -4, 6], ["dust", 18, 6]], "ms": 120}, {"py": 0, "ms": 120}]},
  {"off": [0, 9], "ms": 160}, {"puff": [["dust", -4, 6], ["dust", 18, 6]], "ms": 200}, {"off": [0, 15], "ms": 200}, {"hide": true, "items": {"d": ["dirt", 4, 6]}, "ms": 300}, {"add": {"s": ["sprout1", 8, 4]}, "puff": ["twinkle", 7, -1], "ms": 450}, {"drop": "s", "add": {"s": ["bloom", 6, -5]}, "puff": ["twinkle", 14, -8], "ms": 1000}, {"items": {}, "puff": ["poofS", 5, 2], "ms": 400}]},
"bubble": {"for": "high", "w": 2, "steps": [
  {"eyes": "up", "say": "@bubble", "items": {"b": ["bubbleS", 7, -20]}, "move": {"b": [7, -8]}, "ms": 900}, {"items": {"b": ["bubble", -3, -6]}, "eyes": "wide", "arms": "out", "puff": ["ring", 4, 0], "ms": 500}, {"eyes": "happy", "legs": "swingA", "gait": "swing", "rise": 60, "ease": "", "ms": 2600},
  {"eyes": "wide", "ms": 200}, {"items": {}, "puff": [["splash", -2, 4], ["splash", 12, -3], ["splash", 5, 8]], "eyes": "wide", "arms": "high", "ms": 260}, {"hide": true, "puff": ["poof", -1, -3], "ms": 480}, {"puff": ["twinkle", 6, 2], "ms": 560}]},
"hero": {"for": "high", "w": 2, "steps": [
  {"wear": "cape", "arms": "tilt2", "legs": "wide", "eyes": "wink", "say": "@fly", "ms": 1300}, {"sq": 2, "arms": "down", "eyes": "squint", "ms": 260}, {"sq": -1, "arms": "wave2", "legs": "tuck", "eyes": "open", "puff": [["poofS", -7, 4], ["poofS", 16, 4]], "rise": "out", "ms": 900}]},
"cloud": {"for": "high", "w": 2, "steps": [
  {"items": {"c": ["cloudy", 40, 5]}, "move": {"c": [-3, 5]}, "eyes": "right", "say": "@bye", "ms": 900}, {"off": [0, -5], "arc": 6, "arms": "high", "ms": 380}, {"legs": "sit", "arms": "down", "eyes": "happy", "ms": 300}, {"rise": 6, "ms": 500}, {"arms": "wave2", "rise": "out", "far": 60, "ease": "in", "ms": 2400}]},
"beam": {"w": 2, "steps": [
  {"eyes": "happy", "arms": "salute", "say": "@bye", "ms": 1300}, {"under": {"b": ["beam", -1, -8]}, "eyes": "up", "ms": 350}, {"to_wipe": 1, "ms": 900}, {"hide": true, "ms": 160}, {"items": {}, "puff": ["twinkle", 6, -6], "ms": 560}]},
"sleigh": {"for": "christmas high", "w": 7, "steps": [
  {"hat": "santa", "items": {"s": ["sleigh", -2, 1]}, "puff": ["poof", -1, -2], "off": [0, -3], "arms": "wave2", "eyes": "happy", "say": "@xmasbye", "fall": ["flake", 12], "ms": 1700}, {"rise": 5, "ms": 500}, {"rise": "out", "far": 90, "fall": ["flake", 12], "ms": 2400}]}
}
};
