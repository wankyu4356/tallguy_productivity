/* 더벨 News Clipper — shared page behaviour.
 *
 * Templates call the plain functions below (selectAll, switchTab, WaitUX …),
 * so their names and signatures stay as they are. Everything decorative is
 * switched off with prefers-reduced-motion and never blocks the user.
 */

function showStatus(elementId, message, type = 'info') {
    const el = document.getElementById(elementId);
    if (!el) return;
    el.style.display = 'flex';
    const textEl = el.querySelector('p') || el;
    textEl.textContent = message;
    if (type === 'error') textEl.classList.add('log-error');
}

function appendLog(containerId, message, type = 'info') {
    const container = document.getElementById(containerId);
    if (!container) return;
    const p = document.createElement('p');
    p.textContent = `[${new Date().toLocaleTimeString()}] ${message}`;
    p.classList.add(`log-${type}`);
    container.appendChild(p);
    container.scrollTop = container.scrollHeight;
}

function selectAll(checked) {
    document.querySelectorAll('.article-checkbox').forEach(cb => { cb.checked = checked; });
    updateSelectionCount();
}

function updateSelectionCount() {
    // Articles appear in both tabs (recommend + manual), so count by value.
    const all = document.querySelectorAll('.article-checkbox');
    const uniqueIds = new Set();
    const checkedIds = new Set();
    all.forEach(cb => {
        uniqueIds.add(cb.value);
        if (cb.checked) checkedIds.add(cb.value);
        const row = cb.closest('.article-item');
        if (row) row.classList.toggle('is-checked', cb.checked);
    });
    const countEl = document.getElementById('selection-count');
    if (countEl) countEl.textContent = `${checkedIds.size} / ${uniqueIds.size} 선택됨`;
    const railEl = document.getElementById('rail-sel');
    if (railEl) railEl.textContent = checkedIds.size;
    return checkedIds.size;
}

function switchTab(tabName) {
    document.querySelectorAll('.tab').forEach(t => {
        const on = t.dataset.tab === tabName;
        t.classList.toggle('active', on);
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.tabIndex = on ? 0 : -1;
    });
    document.querySelectorAll('.tab-content').forEach(c => { c.style.display = 'none'; });
    const panel = document.getElementById(`tab-${tabName}`);
    if (panel) panel.style.display = 'block';
}

const STATUS_LABELS = {
    idle: '대기 중', crawling: '기사 수집 중', crawl_done: '수집 완료',
    recommending: 'AI 추천 중', recommend_done: '추천 완료', selected: '기사 선택됨',
    generating: 'PDF 생성 중', review_ready: '목차 검수 대기', finalizing: '마무리 중',
    done: '완료', error: '오류',
};
function statusLabel(v) { return STATUS_LABELS[v] || v; }

function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str == null ? '' : String(str);
    return div.innerHTML;
}

function clawdSay(kind, data) {
    if (window.Clawd) window.Clawd.emit(kind, data || {});
}


/* ==========================================================================
   UI — toasts and pixel dialogs (instead of the browser's grey alert boxes)
   ========================================================================== */
const UI = (() => {
    function toast(text, kind = 'info', ms = 3600) {
        const host = document.getElementById('toasts');
        if (!host) return;
        const t = document.createElement('div');
        t.className = `toast${kind === 'ok' ? ' is-ok' : kind === 'error' ? ' is-err' : ''}`;
        t.textContent = text;
        host.appendChild(t);
        setTimeout(() => {
            t.classList.add('is-out');
            setTimeout(() => t.remove(), 260);
        }, ms);
    }

    const MOODS = {
        think: { eyes: 'up' },
        warn: { eyes: 'wide' },
        sad: { eyes: 'sad' },
        happy: { eyes: 'happy', cheeks: true, arms: 'up' },
    };

    function dialog(text, opts = {}) {
        const okText = opts.ok || '확인';
        const cancelText = opts.cancel === undefined ? '취소' : opts.cancel;
        if (typeof HTMLDialogElement === 'undefined') {
            return Promise.resolve(cancelText ? window.confirm(text) : (window.alert(text), true));
        }
        return new Promise((resolve) => {
            const d = document.createElement('dialog');
            d.className = 'px-dialog';
            d.setAttribute('aria-label', opts.title || '확인');
            d.innerHTML = `
                <div class="px-dialog-body">
                    <canvas width="24" height="21" aria-hidden="true"></canvas>
                    <div class="px-dialog-text"></div>
                </div>
                <div class="px-dialog-actions">
                    ${cancelText ? `<button type="button" class="btn" data-v="0">${escapeHtml(cancelText)}</button>` : ''}
                    <button type="button" class="btn ${opts.danger ? 'btn-danger' : 'btn-primary'}" data-v="1">${escapeHtml(okText)}</button>
                </div>`;
            d.querySelector('.px-dialog-text').textContent = text;
            if (window.Clawd) window.Clawd.paint(d.querySelector('canvas'), MOODS[opts.mood || (opts.danger ? 'warn' : 'think')]);
            document.body.appendChild(d);
            let answered = false;
            const close = (v) => {
                if (answered) return;
                answered = true;
                try { d.close(); } catch (_) { /* already closed */ }
                d.remove();
                resolve(v);
            };
            d.addEventListener('click', (e) => {
                const b = e.target.closest('button[data-v]');
                if (b) close(b.dataset.v === '1');
            });
            d.addEventListener('cancel', (e) => { e.preventDefault(); close(false); });
            d.showModal();
            // Destructive questions start on "취소"; everything else on the answer.
            const first = d.querySelector(opts.danger && cancelText ? 'button[data-v="0"]' : 'button[data-v="1"]');
            if (first) first.focus();
        });
    }

    return {
        toast,
        confirm: (text, opts = {}) => dialog(text, opts),
        alert: (text, opts = {}) => dialog(text, Object.assign({ cancel: null }, opts)),
    };
})();


/* ==========================================================================
   WaitUX — shared waiting experience
   Long waits (crawling ~3분, 본문 수집 ~5분+) are the worst part of this tool.
   A real progress bar driven by the server's own counts, a remaining-time
   estimate, tab-title progress, a notification when it finishes — and Clawd
   doing what the current step is about (reading, choosing, packing...).
   ========================================================================== */
const WaitUX = (() => {
    let active = false;
    let phase = null;
    let phaseStart = 0;
    let baseTitle = document.title;
    let tipTimer = null;
    let tickTimer = null;
    let lastState = null;

    const TIPS = {
        browser: ['브라우저를 띄우는 중이에요.'],
        login:   ['더벨에 로그인하는 중이에요.',
                  '로그인 창이 뜨면 그대로 두세요. 자동으로 진행됩니다.'],
        crawl:   ['섹션별로 기사 목록을 훑는 중이에요.',
                  '보통 2~3분 정도 걸려요.',
                  '다른 창에서 일하셔도 됩니다. 끝나면 알려 드릴게요.'],
        detail:  ['기사 날짜와 요약을 채우는 중이에요.'],
        recommend: ['AI가 유암코 업무에 맞는 기사를 고르는 중이에요.',
                    '기사가 많으면 묶음으로 나눠서 분석해요.',
                    '조금만 기다려 주세요. 거의 다 왔어요.'],
        fetch:   ['기사 본문을 열어 PDF로 저장하는 중이에요.',
                  '기사 수가 많으면 시간이 걸려요. 창을 닫지 마세요.',
                  '다른 창에서 일하셔도 됩니다. 끝나면 알려 드릴게요.'],
        classify:['AI가 기사를 유암코 목차 7개로 나누는 중이에요.',
                  '인수·회수 거래와 피투자회사 기사를 먼저 챙기고 있어요.'],
        finalize:['PDF를 하나로 합치고 목차를 만드는 중이에요.',
                  '거의 다 됐어요.'],
    };
    // What Clawd is busy with, and what he says, at each step.
    const STAGES = { browser: 'start', login: 'login', crawl: 'crawl', detail: 'crawl',
                     recommend: 'recommend', fetch: 'fetch', classify: 'classify', finalize: 'build' };
    const LINES = {
        browser: '브라우저를 깨우는 중이에요!', login: '더벨에 로그인할게요.',
        crawl: '기사 모으러 출발!', detail: '날짜랑 요약을 채워요.',
        recommend: '좋은 기사를 골라 볼게요.', fetch: '기사 본문을 가져올게요!',
        classify: '목차를 짜는 중이에요.', finalize: '거의 다 됐어요! 포장 중.',
    };

    function fmtDuration(ms) {
        if (!isFinite(ms) || ms < 0) return '';
        const s = Math.round(ms / 1000);
        if (s < 60) return `${s}초`;
        const m = Math.floor(s / 60);
        const r = s % 60;
        return r ? `${m}분 ${r}초` : `${m}분`;
    }

    function mount(container) {
        if (!container) return null;
        container.innerHTML = `
            <div class="wait" id="wait-panel">
                <div class="wait-head">
                    <span class="wait-label" id="wait-label">준비 중</span>
                    <span class="wait-pct" id="wait-pct"></span>
                </div>
                <div class="wait-bar" id="wait-bar" role="progressbar" aria-label="진행률" aria-valuemin="0" aria-valuemax="100">
                    <div class="wait-bar-fill" id="wait-fill"></div>
                </div>
                <div class="wait-meta">
                    <span class="wait-detail" id="wait-detail"></span>
                    <span class="wait-time" id="wait-time"></span>
                </div>
                <div class="wait-tip" id="wait-tip"></div>
            </div>`;
        return container;
    }

    function el(id) { return document.getElementById(id); }

    function track(fraction) {
        document.querySelectorAll('[data-clawd="track"]').forEach((h) => {
            if (h._clawd) h._clawd.trackTo(fraction);
        });
    }

    function rotateTips() {
        const tips = TIPS[phase] || [];
        if (!tips.length) { const t = el('wait-tip'); if (t) t.textContent = ''; return; }
        let i = 0;
        const show = () => {
            const t = el('wait-tip');
            if (!t) return;
            t.style.opacity = '0';
            setTimeout(() => { t.textContent = tips[i % tips.length]; t.style.opacity = '1'; i += 1; }, 180);
        };
        show();
        clearInterval(tipTimer);
        if (tips.length > 1) tipTimer = setInterval(show, 7000);
    }

    function tick() {
        if (!active || !lastState) return;
        const { current, total } = lastState;
        const elapsed = Date.now() - phaseStart;
        const timeEl = el('wait-time');
        if (!timeEl) return;
        let text = `${fmtDuration(elapsed)} 경과`;
        if (total > 0 && current > 0 && current < total && elapsed > 4000) {
            const remaining = (elapsed / current) * (total - current);
            // Don't count down the last few seconds — "약 0초 남음" reads broken.
            text += remaining < 5000 ? ' · 거의 다 됐어요' : ` · 약 ${fmtDuration(remaining)} 남음`;
        }
        timeEl.textContent = text;
    }

    function guard(e) {
        if (!active) return undefined;
        e.preventDefault();
        e.returnValue = '';
        return '';
    }

    function start(label) {
        active = true;
        baseTitle = baseTitle || document.title;
        const panel = el('wait-panel');
        if (panel) { panel.classList.add('is-on'); panel.classList.remove('is-error'); }
        if (label) { const l = el('wait-label'); if (l) l.textContent = label; }
        phaseStart = Date.now();
        clearInterval(tickTimer);
        tickTimer = setInterval(tick, 1000);
        window.addEventListener('beforeunload', guard);
        clawdSay('work', { stage: 'start', text: label || '시작할게요!' });
    }

    function onState(state) {
        if (!state) return;
        if (state.phase && state.phase !== phase) {
            phase = state.phase;
            phaseStart = Date.now();
            rotateTips();
            clawdSay('work', { stage: STAGES[phase] || 'crawl', text: LINES[phase],
                               detail: state.detail, percent: state.percent });
        }
        clawdSay('progress', { detail: state.detail, percent: state.percent });
        lastState = state;

        const label = el('wait-label');
        const pct = el('wait-pct');
        const fill = el('wait-fill');
        const bar = el('wait-bar');
        const detail = el('wait-detail');
        if (label && state.label) label.textContent = state.label;
        if (detail) detail.textContent = state.detail || '';

        const hasTotal = state.total > 0;
        if (fill) {
            fill.classList.toggle('is-indeterminate', !hasTotal);
            fill.style.width = hasTotal ? `${state.percent}%` : '';
        }
        if (bar) {
            if (hasTotal) bar.setAttribute('aria-valuenow', String(state.percent));
            else bar.removeAttribute('aria-valuenow');
        }
        if (pct) pct.textContent = hasTotal ? `${state.current} / ${state.total}` : '';
        if (hasTotal) track(state.percent / 100);

        document.title = hasTotal
            ? `(${state.percent}%) ${state.label || ''} · ${baseTitle}`
            : `${state.label || ''} · ${baseTitle}`;
        tick();
    }

    function finish(ok, message) {
        active = false;
        clearInterval(tipTimer);
        clearInterval(tickTimer);
        window.removeEventListener('beforeunload', guard);
        document.title = baseTitle;

        const fill = el('wait-fill');
        if (fill) { fill.classList.remove('is-indeterminate'); fill.style.width = '100%'; }
        const label = el('wait-label');
        if (label && message) label.textContent = message;
        const tip = el('wait-tip');
        if (tip) tip.textContent = '';
        const panel = el('wait-panel');
        if (panel) panel.classList.toggle('is-error', !ok);
        if (ok) track(1);

        clawdSay('rest');
        clawdSay(ok ? 'cheer' : 'dizzy', { text: ok ? (message || '다 됐어요!') : '앗, 문제가 생겼어요…' });
        if (document.hidden) notify(ok ? '작업이 끝났어요' : '문제가 생겼어요', message || '');
    }

    function askNotifyPermission() {
        try {
            if ('Notification' in window && Notification.permission === 'default') {
                Notification.requestPermission();
            }
        } catch (_) { /* not available — the tab title still shows progress */ }
    }

    function notify(title, body) {
        try {
            if ('Notification' in window && Notification.permission === 'granted') {
                new Notification(title, { body, icon: '/static/img/thebell-logo.png' });
            }
        } catch (_) { /* ignore */ }
    }

    return { mount, start, onState, finish, askNotifyPermission, notify,
             get active() { return active; } };
})();


/* ==========================================================================
   Motion layer — pixel edition
   Typewriter headline, stepped entrances, a scroll bar and the blinds on
   outbound navigation. All of it is decoration:
     - prefers-reduced-motion switches the whole thing off before anything runs
     - nothing is ever left hidden: every reveal has a path to visible
     - navigation is never blocked on an animation finishing
   ========================================================================== */
(function () {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const raf = window.requestAnimationFrame.bind(window);
    const ready = (fn) => (document.readyState === 'loading'
        ? document.addEventListener('DOMContentLoaded', fn) : fn());

    function scrollBar() {
        const bar = document.createElement('div');
        bar.className = 'sx';
        document.body.appendChild(bar);
        let queued = false;
        const paint = () => {
            queued = false;
            const max = document.documentElement.scrollHeight - window.innerHeight;
            const p = max > 0 ? Math.min(1, window.scrollY / max) : 0;
            // whole 3px steps, like everything else here
            bar.style.transform = `scaleX(${Math.round(p * window.innerWidth / 3) * 3 / window.innerWidth})`;
        };
        addEventListener('scroll', () => {
            if (queued) return;
            queued = true;
            raf(paint);
        }, { passive: true });
        paint();
    }

    /* The page headline types itself out, RPG style. */
    function typeHeadline() {
        const h1 = document.querySelector('.container h1');
        // Only plain text and <br> can be split safely.
        if (!h1 || h1.dataset.split) return;
        const ok = Array.from(h1.childNodes).every(
            n => n.nodeType === 3 || (n.nodeType === 1 && n.tagName === 'BR'));
        if (!ok) return;

        const lines = h1.innerHTML.split(/<br\s*\/?>/i);
        h1.dataset.split = '1';
        h1.setAttribute('aria-label', h1.textContent.replace(/\s+/g, ' ').trim());
        h1.innerHTML = '';
        let i = 0;
        lines.forEach((line) => {
            const wrap = document.createElement('span');
            wrap.className = 'hl-line';
            wrap.setAttribute('aria-hidden', 'true');
            const probe = document.createElement('textarea');
            probe.innerHTML = line;               // text + entities only, never parsed as HTML
            Array.from(probe.value.trim()).forEach((ch) => {
                const c = document.createElement('span');
                c.className = 'hl-char';
                c.textContent = ch;
                c.style.setProperty('--d', `${0.1 + i * 0.04}s`);
                wrap.appendChild(c);
                i += 1;
            });
            h1.appendChild(wrap);
        });
        const go = () => raf(() => raf(() => h1.classList.add('hl-ready')));
        const boot = document.getElementById('boot');
        if (boot && !document.documentElement.classList.contains('boot-skip') && !boot.classList.contains('is-gone')) {
            let started = false;
            const once = () => { if (!started) { started = true; go(); } };
            document.addEventListener('pl:done', once, { once: true });
            setTimeout(once, 3000);
        } else {
            go();
        }
    }

    function stagger() {
        const groups = document.querySelectorAll('.chips, .list, .steps, .stepper, .progress-steps');
        if (!groups.length || !('IntersectionObserver' in window)) return;
        const io = new IntersectionObserver((entries) => {
            entries.forEach((e) => {
                if (!e.isIntersecting) return;
                e.target.classList.add('is-in');
                io.unobserve(e.target);
            });
        }, { rootMargin: '0px 0px -6% 0px', threshold: 0.05 });
        groups.forEach((g) => {
            const kids = Array.from(g.children);
            if (!kids.length || kids.length > 40) return;
            // A group inside a hidden subtree must not have its children
            // pre-hidden — if the observer never fires they'd stay invisible.
            if (g.offsetParent === null && getComputedStyle(g).position !== 'fixed') return;
            g.setAttribute('data-stagger', '');
            kids.forEach((k, i) => k.style.setProperty('--d', `${i * 0.06}s`));
            io.observe(g);
        });
    }

    function reveal() {
        if (!('IntersectionObserver' in window)) return;
        const targets = document.querySelectorAll('.card, .ri-category, .category-group, .step-card');
        const io = new IntersectionObserver((entries) => {
            entries.forEach((e) => {
                if (!e.isIntersecting) return;
                e.target.classList.add('is-in');
                io.unobserve(e.target);
            });
        }, { rootMargin: '0px 0px -8% 0px', threshold: 0.02 });
        targets.forEach((t, i) => {
            if (t.getBoundingClientRect().top < window.innerHeight * 0.9) return;   // already on screen
            t.classList.add('reveal');
            t.style.transitionDelay = `${Math.min(i, 4) * 60}ms`;
            io.observe(t);
        });
    }

    function pageWipe() {
        const wipe = document.createElement('div');
        wipe.className = 'wipe';
        wipe.setAttribute('aria-hidden', 'true');
        wipe.innerHTML = '<i></i><i></i><i></i><i></i><i></i><i></i>';
        document.body.appendChild(wipe);
        const lift = () => wipe.classList.remove('is-on', 'is-closing');

        document.addEventListener('click', (ev) => {
            if (ev.defaultPrevented) return;               // an inline handler took it
            const a = ev.target.closest && ev.target.closest('a[href]');
            if (!a) return;
            const href = a.getAttribute('href');
            if (!href || href.startsWith('#') || href.startsWith('mailto:')) return;
            if (a.target === '_blank' || a.hasAttribute('download')) return;
            if (ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey || ev.button !== 0) return;
            let url;
            try { url = new URL(a.href, location.href); } catch (_) { return; }
            if (url.origin !== location.origin) return;
            if (url.pathname === location.pathname && url.search === location.search) return;
            // /api/* serves downloads: the page never unloads, so a curtain
            // dropped over it would never lift again.
            if (url.pathname.startsWith('/api/')) return;

            ev.preventDefault();
            wipe.classList.add('is-on');
            raf(() => wipe.classList.add('is-closing'));
            // Navigate on a timer, never on animationend.
            setTimeout(() => { location.href = url.href; }, 300);
            setTimeout(() => { if (!document.hidden) lift(); }, 3000);
        });
        addEventListener('pageshow', (e) => { if (e.persisted) lift(); });
    }

    ready(() => {
        scrollBar();
        typeHeadline();
        stagger();
        reveal();
        pageWipe();
    });
})();


/* ==========================================================================
   Boot splash — Clawd hops in while ten blocks fill. Once per browser
   session, skippable with a click or any key, gone within 2.4 s regardless.
   ========================================================================== */
(function () {
    const boot = document.getElementById('boot');
    if (!boot) return;
    if (document.documentElement.classList.contains('boot-skip')) {
        boot.classList.add('is-gone');
        return;
    }
    const canvas = document.getElementById('boot-clawd');
    let walk = null;
    if (canvas && window.Clawd) {
        let n = 0;
        const draw = () => {
            window.Clawd.paint(canvas, n % 2
                ? { legs: 'walkA', arms: 'up', eyes: 'happy', cheeks: true }
                : { legs: 'walkB', arms: 'down', eyes: 'open' });
            n += 1;
        };
        draw();
        walk = setInterval(draw, 140);
    }
    const blocks = Array.from(boot.querySelectorAll('.boot-bar i'));
    let done = false;
    function finish() {
        if (done) return;
        done = true;
        clearInterval(walk);
        try { sessionStorage.setItem('pl-seen', '1'); } catch (_) { /* private mode */ }
        blocks.forEach(b => b.classList.add('on'));
        boot.classList.add('is-done');
        document.dispatchEvent(new CustomEvent('pl:done'));
        setTimeout(() => boot.classList.add('is-gone'), 440);
    }
    blocks.forEach((b, i) => setTimeout(() => b.classList.add('on'), 60 + i * 85));
    setTimeout(finish, 60 + blocks.length * 85 + 180);
    boot.addEventListener('click', finish);
    window.addEventListener('keydown', finish, { once: true });
    setTimeout(finish, 2400);
})();
