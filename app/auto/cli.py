"""Command line for the unattended run. Reached through the launcher:

    TheBellNewsClipper.exe --auto                 run now
    TheBellNewsClipper.exe --auto --scheduled     run if it is time to (the scheduled task does this)
    TheBellNewsClipper.exe --auto --dry-run       build everything, deliver/notify nothing
    TheBellNewsClipper.exe --auto --force         run on a holiday / redo today
    TheBellNewsClipper.exe --auto-check           alert if today's run has not finished
    TheBellNewsClipper.exe --auto-check --scheduled   and start it if nothing did (the second task)
    TheBellNewsClipper.exe --auto-preflight       only the pre-run checks
    TheBellNewsClipper.exe --auto-status          print the last run's outcome
    TheBellNewsClipper.exe --notify-test          send a test notification
    TheBellNewsClipper.exe --install-schedule [--time 10:10]
    TheBellNewsClipper.exe --uninstall-schedule
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime
from zoneinfo import ZoneInfo

FLAGS = ("--auto", "--auto-check", "--auto-preflight", "--auto-status", "--notify-test",
         "--install-schedule", "--uninstall-schedule", "--auto-probe")
KST = ZoneInfo("Asia/Seoul")


def wants_cli(argv: list[str]) -> bool:
    return any(a in FLAGS for a in argv)


def _parse(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="TheBellNewsClipper", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in FLAGS:
        ap.add_argument(flag, action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--scheduled", action="store_true")
    ap.add_argument("--token", default="", help=argparse.SUPPRESS)
    ap.add_argument("--mode", choices=["full", "approve"])
    ap.add_argument("--from", dest="date_from", help="YYYY-MM-DDTHH:MM")
    ap.add_argument("--to", dest="date_to", help="YYYY-MM-DDTHH:MM")
    ap.add_argument("--time", help="--install-schedule 실행 시각 HH:MM")
    return ap.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse(argv)

    if args.auto_probe:
        from app.auto import schedule
        schedule.answer_probe(args.token)
        return 0

    if args.install_schedule or args.uninstall_schedule:
        return _switch_schedule(args)

    if args.auto_status:
        from app.auto import state
        print(json.dumps(state.read_status() or {"status": "기록 없음"}, ensure_ascii=False, indent=1))
        return 0

    if args.auto_preflight:
        from app.auto import preflight
        gates = preflight.run()
        for g in gates:
            mark = "통과" if g.ok else ("중단" if g.blocking else "주의")
            print(f"[{mark}] {g.name}: {g.detail}")
        return 0 if not any(not g.ok and g.blocking for g in gates) else 1

    if args.notify_test:
        from app.auto import notify
        if not notify.configured():
            print("설정된 알림 채널이 없습니다 (.env의 NOTIFY_WEBHOOK_URL 또는 SMTP_HOST + MAIL_TO).")
            return 1
        res = notify.send("[더벨 클리핑] 알림 테스트",
                          f"{datetime.now(KST):%Y-%m-%d %H:%M} 알림이 정상적으로 도착했습니다.")
        for ch, r in res.items():
            print(f"{ch}: {r}")
        return 0 if notify.any_ok(res) else 1

    from app.auto import runner
    if args.auto_check and args.scheduled:
        from app.auto import daily
        code, acted = daily.make_sure()
        if acted:
            _show_in_tray()
        return code
    if args.auto_check:
        ok, msg = runner.check()
        print(msg)
        return 0 if ok else 1

    opts = runner.RunOptions(force=args.force, dry_run=args.dry_run, scheduled=args.scheduled,
                             resume=not args.no_resume, mode=args.mode)
    if args.date_from and args.date_to:
        opts.date_from = datetime.fromisoformat(args.date_from).replace(tzinfo=KST)
        opts.date_to = datetime.fromisoformat(args.date_to).replace(tzinfo=KST)
    him = _clawd()
    result = asyncio.run(runner.run(opts))
    if him:
        him.finish()
    print(f"\n결과: {result.status}" + (f" — {' / '.join(result.reasons)}" if result.reasons else ""))
    for w in result.warnings:
        print(f"  주의: {w}")
    if args.scheduled and result.status != "skipped":
        _show_in_tray()
    return result.exit_code


def _switch_schedule(args: argparse.Namespace) -> int:
    from app.auto import schedule
    if not schedule.available():
        print("작업 스케줄러 등록은 Windows에서만 할 수 있습니다.")
        return 1
    if args.uninstall_schedule:
        schedule.turn_off()
        print("매일 자동 실행을 껐습니다.")
        return 0
    if args.time:
        try:
            at = datetime.strptime(args.time.strip(), "%H:%M").strftime("%H:%M")
        except ValueError:
            print(f"시각은 24시간 HH:MM 형식이어야 합니다 (예: 10:10) — 받은 값: {args.time}")
            return 1
        from app.routers import setup
        setup.save_values({"AUTO_RUN_TIME": at})
    st = schedule.turn_on()
    print(f"등록: 평일 {st['time']}에 자동으로 클리핑합니다.")
    if st["error"]:
        print(f"[주의] 작업 스케줄러를 쓸 수 없습니다: {st['error']}")
        print("       대신 앱이 트레이에서 직접 시각을 지킵니다. Windows를 시작할 때 앱도 함께 켜지게 했습니다.")
    return 0


def _clawd():
    """Clawd on the desktop while it runs. The tray app sees to that when it
    is open; otherwise this run does. Never worth a failed run."""
    try:
        from app.clawd import companion
        from app.utils import instance
        if companion.possible() and not instance.running_url():
            return companion.begin()
    except Exception as e:
        print(f"Clawd는 이번에 쉬어요: {e}")
    return None


def _show_in_tray() -> None:
    """After a run nobody was watching: have the tray app there to tell how it
    went, and to try again if it failed. Does nothing when it is running."""
    import sys

    from app.utils import instance, procs
    if sys.platform != "win32" or instance.running_url():
        return
    try:
        procs.start(procs.self_command("--background"))
    except OSError as e:
        print(f"트레이 앱을 켜지 못했습니다: {e}")
