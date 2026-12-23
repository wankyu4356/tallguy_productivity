/* New versions, in the settings: what is installed, what is out, and the whole
 * way through an update: the download, the app closing, its return.
 *
 * While the installer works nobody answers here, so this page asks
 * /api/ping until a new copy of the app does, and then loads again.
 */
const Updates = (() => {
    const RETURN_MS = 5 * 60 * 1000;
    const el = (id) => document.getElementById(id);
    const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
    let view = null, waiting = false, pid = null;

    const post = async (url, body = {}) => {
        const res = await fetch(url, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        let data = {};
        try { data = await res.json(); } catch (_) { /* not JSON */ }
        if (!res.ok || data.ok === false) throw new Error(data.message || `요청이 실패했어요 (${res.status})`);
        return data;
    };
    const ping = async () => (await fetch('/api/ping', { cache: 'no-store' })).json();

    /* ---- what the card says ------------------------------------------------- */
    function words(v) {
        const { latest, job } = v;
        if (job && job.stage === 'download') {
            return ['', `${job.version} 버전을 받고 있어요`, '받는 동안에도 앱을 계속 쓸 수 있어요.'];
        }
        if (job && job.stage === 'install') {
            return ['', `${job.version} 버전을 설치하고 있어요`, '앱이 잠깐 꺼졌다가 다시 켜져요. 이 창은 그대로 두세요. 1분쯤 걸려요.'];
        }
        if (job && job.stage === 'handed') {
            return ['', '설치 창이 떴어요', '그 창에서 설치할 폴더를 고르고 계속해 주세요. 지금 쓰는 설정은 설치한 뒤 첫 화면에서 가져올 수 있어요.'];
        }
        if (job && job.stage === 'error') return ['err', '업데이트하지 못했어요', job.error];
        if (v.available) {
            const failed = v.last && !v.last.ok && v.last.to === latest.version;
            return [failed ? 'warn' : 'new', `새 버전 ${latest.version}이 나왔어요`,
                failed ? '지난번에는 설치를 끝내지 못해 전 버전으로 돌려놨어요. 다시 해 보고, 또 안 되면 설치 파일을 직접 받아 주세요.'
                    : v.kind === 'installed' ? '설정과 기록은 그대로 남아요. 설치할 때 앱이 잠깐 꺼졌다가 다시 켜져요.'
                        : v.kind === 'portable' ? '설치 파일을 받아서 설치 창을 열어요. 설치할 폴더를 고를 수 있어요.'
                            : '소스로 실행 중이에요. 실행.bat이 켤 때마다 최신 코드를 받아요.'];
        }
        if (v.error) return ['warn', '새 버전을 확인하지 못했어요', v.error];
        if (v.kind === 'source' && !v.checked) {
            return ['', '소스로 실행 중이에요', '실행.bat이 켤 때마다 최신 코드를 받아요. 설치해서 쓰려면 설치 파일을 받아 주세요.'];
        }
        return v.checked ? ['ok', '최신 버전이에요', `${v.checked}에 확인했어요.`]
            : ['', '아직 확인하지 않았어요', '새 버전이 있는지 지금 확인해 보세요.'];
    }

    const ICONS = { ok: 'check', new: 'sparkle', warn: 'warn', err: 'cross' };

    function render(v) {
        view = v;
        const [tone, title, text] = words(v);
        const box = el('update-state');
        const stage = v.job ? v.job.stage : '';
        const going = stage === 'download' || stage === 'install';
        box.className = `note${{ ok: ' note--ok', new: ' note--ok', warn: ' note--warn', err: ' note--err' }[tone] || ''}`;
        box.innerHTML = `<span data-pxi="${ICONS[tone] || (going ? 'refresh' : 'info')}"></span><div><p><strong></strong></p><p></p></div>`;
        box.querySelector('strong').textContent = title;
        box.querySelectorAll('p')[1].textContent = text;

        const notes = el('update-notes');
        notes.hidden = !v.available || !v.latest.notes.length || going;
        notes.innerHTML = '';
        if (!notes.hidden) v.latest.notes.forEach((line) => {
            const li = document.createElement('li');
            li.textContent = line;
            notes.appendChild(li);
        });

        const bar = el('update-bar'), fill = bar.querySelector('.wait-bar-fill');
        bar.hidden = !going;
        fill.classList.toggle('is-indeterminate', stage === 'install');
        fill.style.width = stage === 'install' ? '' : `${Math.max(2, (v.job && v.job.percent) || 0)}%`;
        bar.setAttribute('aria-valuenow', String((v.job && v.job.percent) || 0));

        const go = el('btn-update'), look = el('btn-look');
        go.hidden = !v.available || v.kind === 'source' || going || stage === 'handed';
        go.disabled = !!v.busy;
        go.querySelector('span:last-child').textContent = stage === 'error' ? '다시 시도'
            : v.kind === 'portable' ? '설치 파일 받아서 열기' : '지금 업데이트';
        look.hidden = going || stage === 'handed';
        el('update-busy').textContent = !go.hidden && v.busy ? `${v.busy}이 끝나면 업데이트할 수 있어요.` : '';
        el('update-page').hidden = going;
        el('update-auto').checked = v.auto;
        if (window.PixelIcons) PixelIcons.render(box);
    }

    /* ---- following it --------------------------------------------------------- */
    async function ask() {
        const res = await fetch('/api/update/status', { cache: 'no-store' });
        const data = await res.json();
        render(data);
        return data;
    }

    async function follow() {
        if (waiting) return;
        waiting = true;
        const target = view.job.version;
        try {
            for (;;) {
                await sleep(600);
                let v = null;
                try { v = await ask(); } catch (_) { break; }       // it has closed: the installer is at work
                if (!v.job || v.job.stage === 'error' || v.job.stage === 'handed') {
                    clawdSay(v.job && v.job.stage === 'handed' ? 'hop' : 'sad');
                    return;
                }
            }
            render({ ...view, job: { stage: 'install', percent: 100, version: target } });
            await comeBack(target);
        } finally { waiting = false; }
    }

    async function comeBack(target) {
        const until = Date.now() + RETURN_MS;
        while (Date.now() < until) {
            await sleep(1200);
            let now = null;
            try { now = await ping(); } catch (_) { continue; }
            if (now.version === target || now.pid !== pid) {
                window.location.replace(`/setup?updated=${now.version === target ? 1 : 0}#update`);
                return;
            }
        }
        const box = el('update-state');
        box.className = 'note note--warn';
        box.innerHTML = '<span data-pxi="warn"></span><div><p><strong>앱이 아직 다시 켜지지 않았어요</strong></p><p>시작 메뉴에서 "더벨 News Clipper"를 켜 주세요. 안 켜지면 설치 파일을 직접 받아 다시 설치하면 돼요. 설정과 기록은 그대로예요.</p></div>';
        el('update-bar').hidden = true;
        el('update-page').hidden = false;
        if (window.PixelIcons) PixelIcons.render(box);
    }

    async function during(btn, work) {
        btn.disabled = true;
        btn.classList.add('is-busy');
        try { return await work(); } catch (err) {
            UI.toast(err.message, 'error', 6000);
            clawdSay('sad');
            return null;
        } finally {
            btn.classList.remove('is-busy');
            btn.disabled = btn === el('btn-update') && !!(view && view.busy);
        }
    }

    const look = () => during(el('btn-look'), async () => {
        const v = await post('/api/update/check');
        render(v);
        clawdSay(v.error ? 'sad' : 'hop', { text: v.available ? '새 버전이 있어요!' : '' });
    });

    async function mount() {
        const query = new URLSearchParams(window.location.search);
        const updated = query.get('updated');
        el('btn-look').addEventListener('click', look);
        el('btn-update').addEventListener('click', () => during(el('btn-update'), async () => {
            render(await post('/api/update/install', { version: view.latest.version }));
            clawdSay('hop', { text: '새 버전 받으러 가요!' });
            follow();
        }));
        el('update-auto').addEventListener('change', async (e) => {
            try { render(await post('/api/update/auto', { enabled: e.target.checked })); }
            catch (err) { e.target.checked = !e.target.checked; UI.toast(err.message, 'error'); }
        });
        try {
            pid = (await ping()).pid;
            const v = await ask();
            if (v.job && (v.job.stage === 'download' || v.job.stage === 'install')) follow();
        } catch (_) { return; }
        if (updated !== null) {
            if (updated === '1') {
                UI.toast(`${view.version} 버전으로 업데이트했어요.`, 'ok', 6000);
                clawdSay('cheer', { big: true, text: '새 옷 입었어요!' });
            } else {
                UI.toast('업데이트하지 못해서 전 버전으로 돌려놨어요.', 'error', 8000);
            }
        }
        if (query.get('look') && !waiting) look();
        if (query.has('look') || updated !== null) {        // not again when the page is reloaded
            window.history.replaceState(null, '', `${window.location.pathname}${window.location.hash}`);
        }
    }

    return { mount };
})();
