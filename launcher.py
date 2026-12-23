"""Entry point for 더벨 News Clipper — the packaged executable and 실행.bat.

Started normally, the app runs in the background: a local web server in a
thread and Clawd in the system tray. The browser opens on it; closing the
browser leaves the app running, and the tray menu's 종료 ends it. Starting
it again while it runs just opens the browser on the running copy.

    --background   start in the tray without opening the browser (sign-in)
    --console      the old way: server in this console window, no tray
    --update       look for a newer version and install it (Start menu)
    --clawd        Clawd on the desktop, by himself (the app starts him: app/clawd/)
    --quit         close the running copy (the installer does this)
    --uninstall    take away what lies outside the app's folder (the uninstaller does this)

With --auto (and the other flags in app/auto/cli.py) it runs the unattended
clipping instead, with no web server. Everything the app writes (.env,
output/, logs/, browser_profile/) lands next to the executable.
"""
from __future__ import annotations

import multiprocessing
import os
import socket
import sys
import threading
import time
import traceback
import webbrowser

BANNER = r"""
  ┌──────────────────────────────────────────────┐
  │   더벨 News Clipper                          │
  │   Daily News Clipping · Gateway to Capital   │
  └──────────────────────────────────────────────┘
"""


def find_free_port(preferred: int = 8000, attempts: int = 60, patience: float = 0.0) -> int:
    """Return a bindable localhost port, starting from `preferred`. With
    `patience`, wait that many seconds for exactly that one first."""
    # On Windows SO_REUSEADDR means "even if another program is using it", so a
    # taken port would look free. Exclusive is what asks the right question.
    option = getattr(socket, "SO_EXCLUSIVEADDRUSE", socket.SO_REUSEADDR)

    def free(port: int) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, option, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return True
            except OSError:
                return False

    deadline = time.time() + patience
    while patience and not free(preferred) and time.time() < deadline:
        time.sleep(0.3)
    for port in range(preferred, preferred + attempts):
        if free(port):
            return port
    # Nothing in the range was free — let the OS assign one.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _pause_on_exit(message: str = "") -> None:
    """Keep a console window open so the user can read the error; without a
    console, show it in a message box instead."""
    from app.utils.console import message_box

    if not sys.stdin or not sys.stdin.isatty():
        if message:
            message_box(message + "\n\n자세한 내용은 앱 폴더의 logs 폴더를 확인하세요.")
        return
    if message:
        print(message)
    try:
        input("\n종료하려면 Enter 키를 누르세요...")
    except (EOFError, KeyboardInterrupt):
        pass


def _run_cli(argv: list[str]) -> int | None:
    """Unattended commands (--auto, --auto-check, …) never start the server.
    Returns None when argv is not one of them."""
    from app.utils import console
    console.borrow_caller_console()       # a windowed build has no console
    try:
        from app.auto import cli
    except Exception:
        traceback.print_exc()
        return 1
    if not (cli.wants_cli(argv) or "--help" in argv or "-h" in argv):
        return None
    try:
        return cli.main(argv)
    except SystemExit as e:
        return int(e.code or 0)
    except Exception:
        traceback.print_exc()
        return 1


def _update() -> int:
    """--update. On the running app's own page if there is one; otherwise in
    message boxes, so that a version that can't start can still be replaced."""
    from app.utils import instance, updater
    from app.utils.console import message_box

    def running_page() -> str | None:
        try:
            return instance.running_url()
        except Exception:           # its settings can't be read
            return None

    url = running_page()
    if url:
        webbrowser.open(f"{url}/setup?look=1#update")
        return 0
    state = updater.check()
    if state["error"]:
        message_box(f"{state['error']}\n\n직접 받으려면: {updater.PAGE}")
        return 1
    if not state["available"]:
        message_box(f"최신 버전이에요 ({state['version']}).", error=False)
        return 0
    latest = state["latest"]
    if not message_box(f"새 버전 {latest['version']}이 나왔어요 (지금 {state['version']}).\n"
                       f"내려받아 설치할까요? 설정과 기록은 그대로 남아요.\n\n"
                       f"{latest['size'] // 1_000_000}MB를 받은 뒤 설치 창이 떠요.", ask=True):
        return 0
    try:
        updater.hand_over(updater.fetch(latest), latest, show=True)
        return 0
    except (updater.UpdateError, OSError) as e:
        message_box(f"업데이트하지 못했어요.\n{e}\n\n직접 받으려면: {updater.PAGE}")
        return 1


def _send_clawd_home() -> None:
    """He runs from the same files, which are about to be replaced or removed."""
    try:
        from app.clawd import companion
        companion.Companion().close()
    except Exception:
        traceback.print_exc()


def main() -> int:
    argv = sys.argv[1:]
    if "--update" in argv:
        return _update()
    if "--clawd" in argv:
        from app.clawd import desktop
        return desktop.main()
    if "--quit" in argv:
        from app.utils import instance
        left = instance.close_running()
        if not left:
            _send_clawd_home()
        return {"": 0, "busy": 2}.get(left, 1)
    if "--uninstall" in argv:
        # The uninstaller waits for this to end: nothing may keep it waiting.
        limit = threading.Timer(60, os._exit, (1,))
        limit.daemon = True
        limit.start()
        _send_clawd_home()
        try:
            from app.utils import farewell
            farewell.leave(purge="--purge" in argv)
            return 0
        except Exception:
            traceback.print_exc()
            return 1
    background = "--background" in argv
    console_mode = "--console" in argv
    argv = [a for a in argv if a not in ("--background", "--console", "--updated")]

    if any(a.startswith("--") for a in argv):
        code = _run_cli(argv)
        if code is not None:
            return code

    from app.utils import console
    from app.utils.paths import app_dir
    if not console.has_console():
        console.send_to_log(app_dir() / "logs")

    # One copy at a time: a second start opens the running one.
    try:
        from app.utils import instance
        lock = instance.acquire()
    except Exception:
        traceback.print_exc()
        lock, instance = None, None
    if instance is not None and lock is None:
        url = instance.running_url(wait=20)
        if url:
            if not background:
                webbrowser.open(url)
            return 0
        _pause_on_exit("[오류] 이미 실행 중인 클리퍼가 응답하지 않습니다.\n"
                       "트레이(작업 표시줄 오른쪽 아래)의 Clawd 아이콘에서 종료한 뒤 다시 실행하거나, "
                       "작업 관리자에서 TheBellNewsClipper를 끝내 주세요.")
        return 1

    # The first start after an update: the page that asked for it is waiting
    # for the app on the port it knows.
    updated = None
    try:
        from app.utils import updater
        updated = updater.finish()
    except Exception:
        traceback.print_exc()

    # Resolve the port before importing the app: Settings reads PORT at import
    # time and the lifespan hook uses it to open the browser.
    preferred = int(os.environ.get("PORT", "8000") or 8000)
    if updated and updated["port"]:
        preferred = updated["port"]
    port = find_free_port(preferred, patience=15 if updated else 0)
    if updated:
        background = not updated["show"] and port == preferred
    os.environ["PORT"] = str(port)
    if background:
        os.environ["CLIPPER_OPEN_BROWSER"] = "0"

    try:
        import uvicorn

        from app import tray
        from app.main import app
        from app.utils.paths import is_frozen
    except Exception:
        traceback.print_exc()
        _pause_on_exit("[오류] 프로그램을 불러오지 못했습니다.")
        return 1

    config = uvicorn.Config(
        app, host="127.0.0.1", port=port,
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
        access_log=False,
        log_config=None,          # our own logging (console + daily file)
        timeout_graceful_shutdown=5,        # an open page keeps its progress stream open
    )
    server = uvicorn.Server(config)
    url = f"http://localhost:{port}"
    use_tray = not console_mode and tray.available()

    if instance is not None:
        instance.on_quit(lambda: setattr(server, "should_exit", True))

    if not use_tray:
        print(BANNER)
        if port != preferred:
            print(f"  포트 {preferred}번이 사용 중이라 {port}번으로 시작합니다.")
        print(f"  작업 폴더 : {app_dir()}")
        print(f"  주소      : {url}")
        print(f"  실행 방식 : {'실행 파일' if is_frozen() else '소스'}")
        print("\n  브라우저가 자동으로 열립니다. 종료하려면 이 창을 닫거나 Ctrl+C 를 누르세요.\n")
        if instance is not None:
            instance.publish(port)
        try:
            server.run()
        except KeyboardInterrupt:
            print("\n종료합니다.")
        except Exception:
            traceback.print_exc()
            _pause_on_exit("\n[오류] 서버 실행 중 문제가 발생했습니다.")
            return 1
        finally:
            if lock is not None:
                lock.release()
        return 0

    # Background: the server in a thread, the tray on this (main) thread.
    failure: list[BaseException] = []

    def serve() -> None:
        try:
            server.run()
        except BaseException as e:     # noqa: BLE001 - reported below
            failure.append(e)
            traceback.print_exc()

    thread = threading.Thread(target=serve, name="web-server", daemon=True)
    thread.start()
    deadline = time.time() + 60
    while not server.started and thread.is_alive() and time.time() < deadline:
        time.sleep(0.1)
    if not server.started:
        server.should_exit = True
        _pause_on_exit("[오류] 클리퍼를 시작하지 못했습니다."
                       + (f"\n{type(failure[0]).__name__}: {failure[0]}" if failure else ""))
        if lock is not None:
            lock.release()
        return 1
    if instance is not None:
        instance.publish(port)

    hint = None
    if updated:
        hint = (f"{updated['to']} 버전으로 업데이트했어요." if updated["ok"] else
                f"{updated['to']} 버전으로 업데이트하지 못했어요. 지금 버전은 그대로 쓸 수 있어요.")
    elif not background and tray.first_time("tray_hint"):
        hint = "트레이에서 실행 중이에요. Clawd 아이콘을 누르면 다시 열려요."
    try:
        icon = tray.Tray(url, on_quit=lambda: setattr(server, "should_exit", True))
        if instance is not None:
            instance.on_quit(icon.stop)
        icon.run(hint=hint)
    except Exception:
        # No tray after all: keep serving until the process is ended.
        traceback.print_exc()
        thread.join()
    finally:
        server.should_exit = True
        thread.join(timeout=20)
        if lock is not None:
            lock.release()
    return 0


if __name__ == "__main__":
    # Required so PyInstaller-built binaries don't re-run main() in subprocesses.
    multiprocessing.freeze_support()
    sys.exit(main())
