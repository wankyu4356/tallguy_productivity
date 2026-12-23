"""Checks made before the browser opens. Cheap, and they turn the commonest
ways a morning run dies into a clear message instead of a timeout."""
from __future__ import annotations

import hashlib
import shutil
import time
from pathlib import Path

from app.auto import deliver, notify, state
from app.auto.gates import Gate
from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

MIN_FREE_MB = 500
NETWORK_WAIT = 300.0


def _key_fingerprint(key: str) -> str:
    """Enough to notice the device key changed, without storing the key."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def run() -> list[Gate]:
    from app.services import crawler

    gates = [
        Gate("Claude API 키", bool(settings.ANTHROPIC_API_KEY),
             "설정됨" if settings.ANTHROPIC_API_KEY else "ANTHROPIC_API_KEY가 비어 있습니다"),
        Gate("더벨 계정", settings.has_thebell_credentials,
             "설정됨" if settings.has_thebell_credentials
             else "무인 실행에는 THEBELL_ID / THEBELL_PW가 필요합니다"),
    ]

    free_mb = shutil.disk_usage(Path(settings.ARCHIVE_DIR).anchor or ".").free // (1024 * 1024)
    gates.append(Gate("디스크 여유", free_mb >= MIN_FREE_MB, f"{free_mb:,} MB"))

    if settings.DELIVERY_DIR:
        ok = deliver.writable(settings.DELIVERY_DIR)
        gates.append(Gate("전달 폴더", ok, settings.DELIVERY_DIR if ok
                          else f"쓸 수 없습니다: {settings.DELIVERY_DIR} (결과는 보관 폴더에 남습니다)",
                          blocking=False))
    gates.append(Gate("알림 채널", bool(notify.configured()),
                      ", ".join(notify.configured()) or "설정 없음 — 결과는 트레이와 앱 첫 화면에서만 알려 드립니다",
                      blocking=False))

    # The device check. A key file uploaded on the setup page answers it by
    # itself; otherwise the security program and this PC's key. An account
    # exempt from the check logs in without either, so these only warn.
    if settings.has_device_key:
        from app.services import device_key
        desc = device_key.describe(settings.THEBELL_DEVICE_KEY)
        fp, old = _key_fingerprint(settings.THEBELL_DEVICE_KEY.strip()), state.load_state().get("cert_key_fp")
        state.save_state(cert_key_fp=fp)
        gates.append(Gate("기기 인증키", True,
                          "설정 화면에서 등록한 파일 사용"
                          + (f" (발급 {desc['issued']})" if desc["issued"] else "")
                          + ("" if not old or old == fp else " — 지난 실행과 다른 키입니다"),
                          blocking=False))
    else:
        running = crawler.cert_agent_running()
        gates.append(Gate("더벨 보안프로그램", running,
                          "실행 중" if running else
                          f"응답 없음 ({crawler.CERT_AGENT_BASE}) — 설정 화면에서 기기 인증 파일"
                          f"(ejqpffhrmdls.tbl)을 등록하거나 Windows 서비스 "
                          f"'{crawler.CERT_AGENT_SERVICE}'를 확인해 주세요", blocking=False))
        if running:
            key = crawler.cert_agent_key()
            if not key or key == crawler.CERT_AGENT_NO_KEY:
                gates.append(Gate("기기 인증키", False,
                                  "이 PC는 아직 더벨에 등록되지 않았습니다 — 설정 화면에서 기기 인증 "
                                  "파일을 등록하거나 Edge에서 한 번 직접 로그인해 주세요",
                                  blocking=False))
            else:
                fp, old = _key_fingerprint(key), state.load_state().get("cert_key_fp")
                state.save_state(cert_key_fp=fp)
                gates.append(Gate("기기 인증키", not old or old == fp,
                                  "변동 없음" if not old or old == fp else
                                  "기기 인증키가 지난 실행과 다릅니다 — 보안프로그램 재설치 여부를 확인해 주세요",
                                  blocking=False))

    # Has thebell changed the login page this app drives?
    try:
        missing = crawler.check_login_contract()
        gates.append(Gate("더벨 로그인 화면", not missing,
                          "변동 없음" if not missing else
                          "로그인 화면 구성이 바뀌었습니다 (없어진 항목: " + ", ".join(missing) + ")",
                          blocking=False))
    except Exception as e:
        gates.append(Gate("더벨 접속", False, f"로그인 페이지에 접속하지 못했습니다: {e}", passing=True))
    return gates


def wait_for_network(limit: float = NETWORK_WAIT, pause: float = 15.0) -> bool:
    """Just after waking up or signing in, the PC is often not online yet.
    Give it a few minutes instead of failing the day's run on that."""
    from app.services import crawler

    deadline = time.time() + limit
    while True:
        try:
            crawler.check_login_contract()
            return True
        except Exception as e:
            if time.time() + pause > deadline:
                return False                    # run() says what is wrong
            logger.info(f"[자동] 더벨에 아직 닿지 않아 {pause:.0f}초 뒤 다시 확인합니다 | {str(e)[:100]}")
            time.sleep(pause)
