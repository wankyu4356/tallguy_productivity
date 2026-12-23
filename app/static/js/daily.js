/* The daily unattended run, on the home page and in the settings.
 *
 * The run is a process of its own; /api/auto/status says how it stands, and
 * this asks for it — often while it runs, now and then otherwise, never while
 * the tab is hidden.
 */
const Daily = (() => {
    const BUSY_MS = 2000, IDLE_MS = 20000;
    let view = null, timer = null;
    const listeners = [];

    function set(next) {
        const before = view;
        view = next;
        listeners.forEach((fn) => fn(view, before));
        plan();
    }

    function plan() {
        clearTimeout(timer);
        if (document.hidden || !listeners.length) return;
        const soon = view && (view.running || view.today === 'due');
        timer = setTimeout(ask, soon ? BUSY_MS : IDLE_MS);
    }

    async function ask() {
        try {
            const res = await fetch('/api/auto/status', { cache: 'no-store' });
            const data = await res.json();
            if (data.ok) { set(data); return; }
        } catch (_) { /* the app may be restarting: ask again later */ }
        plan();
    }

    document.addEventListener('visibilitychange', () => { if (!document.hidden && listeners.length) ask(); });

    async function post(url, body) {
        const res = await fetch(url, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        let data = {};
        try { data = await res.json(); } catch (_) { /* not JSON */ }
        if (!res.ok || data.ok === false) throw new Error(data.message || `요청이 실패했어요 (${res.status})`);
        return data;
    }

    /* Start it now. False when the person thought better of it. */
    async function run({ trial = false, question = '' } = {}) {
        if (question && !await UI.confirm(question, { ok: trial ? '시험하기' : '시작하기' })) return false;
        set(await post('/api/auto/run', { trial }));
        return true;
    }

    function openPdf(trial) {
        window.open(`/api/auto/file/pdf${trial ? '?trial=true' : ''}`, '_blank', 'noopener');
    }
    const openFolder = (trial) => post('/api/auto/open-folder', { trial: !!trial });

    /* A progress bar like the one on the waiting pages. */
    function bar(host) {
        host.innerHTML = `
            <div class="wait-bar" role="progressbar" aria-label="진행률" aria-valuemin="0" aria-valuemax="100">
                <div class="wait-bar-fill"></div>
            </div>
            <div class="wait-meta"><span class="wait-detail"></span><span class="wait-time"></span></div>`;
        return ({ percent, detail, minutes }) => {
            host.querySelector('.wait-bar').setAttribute('aria-valuenow', String(percent));
            host.querySelector('.wait-bar-fill').style.width = `${Math.max(percent, 2)}%`;
            host.querySelector('.wait-detail').textContent = detail || '';
            host.querySelector('.wait-time').textContent = `${percent}% · ${minutes ? `${minutes}분째` : '방금 시작'}`;
        };
    }

    /* ---- the home page's card -------------------------------------------- */
    const ICONS = { busy: 'robot', ok: 'check', warn: 'warn', err: 'cross', idle: 'clock' };

    function mountCard(host, first) {
        let shape = '', paint = null;

        function act(a, primary) {
            const el = document.createElement(a.href ? 'a' : 'button');
            el.className = `btn btn-sm${primary ? ' btn-primary' : ''}`;
            el.textContent = a.label;
            if (a.href) { el.href = a.href; return el; }
            el.type = 'button';
            el.addEventListener('click', async () => {
                el.disabled = true;
                el.classList.add('is-busy');
                try {
                    if (a.do === 'pdf') openPdf(false);
                    else if (a.do === 'folder') await openFolder(false);
                    else if (await run({ question: a.ask })) clawdSay('hop', { text: '다녀올게요!' });
                } catch (err) {
                    UI.toast(err.message, 'error', 6000);
                    clawdSay('sad');
                } finally {
                    el.disabled = false;
                    el.classList.remove('is-busy');
                }
            });
            return el;
        }

        function render(v, before) {
            const c = v.card;
            host.hidden = !c;
            if (!c) return;
            const now = JSON.stringify([c.tone, c.title, c.acts]);
            if (now !== shape) {            // leave buttons alone while someone may be on them
                shape = now;
                host.dataset.tone = c.tone;
                host.innerHTML = `
                    <span class="daily-icon" data-pxi="${ICONS[c.tone] || 'clock'}" data-s="3"></span>
                    <div class="daily-main">
                        <h2 class="daily-title" role="status"></h2>
                        <p class="daily-text"></p>
                        <div class="daily-bar" hidden></div>
                    </div>
                    <div class="daily-acts"></div>`;
                host.querySelector('.daily-title').textContent = c.title;
                const acts = host.querySelector('.daily-acts');
                c.acts.forEach((a, i) => acts.appendChild(act(a, i === 0 && c.tone !== 'idle')));
                paint = null;
                if (c.percent !== undefined) {
                    const box = host.querySelector('.daily-bar');
                    box.hidden = false;
                    paint = bar(box);
                }
                if (window.PixelIcons) PixelIcons.render(host);
            }
            host.querySelector('.daily-text').textContent = c.text;
            if (paint) paint(c);
            if (before && before.running && !v.running) finished(v);
        }

        function finished(v) {
            if (v.today === 'held' && !WaitUX.active) { window.location.reload(); return; }   // the draft has a banner
            clawdSay(v.today === 'done' ? 'cheer' : 'sad', { text: v.today === 'done' ? '자동 클리핑 끝!' : '' });
        }

        listeners.push(render);
        if (first) set(first); else ask();
    }

    return { mountCard, bar, run, openPdf, openFolder, post, set,
             watch(fn) { listeners.push(fn); if (view) fn(view, null); else ask(); },
             get view() { return view; } };
})();
