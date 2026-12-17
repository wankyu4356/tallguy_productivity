"""Command line for the unattended run. Reached through the launcher:

    TheBellNewsClipper.exe --auto                 run now (the scheduled task does this)
    TheBellNewsClipper.exe --auto --dry-run       build everything, deliver/notify nothing
    TheBellNewsClipper.exe --auto --force         run on a holiday / redo today
    TheBellNewsClipper.exe --auto-check           alert if today's run has not finished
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
         "--install-schedule", "--uninstall-schedule")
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
    ap.add_argument("--mode", choices=["full", "approve"])
    ap.add_argument("--from", dest="date_from", help="YYYY-MM-DDTHH:MM")
    ap.add_argument("--to", dest="date_to", help="YYYY-MM-DDTHH:MM")
    ap.add_argument("--time", help="--install-schedule 실행 시각 HH:MM")
    return ap.parse_args(argv)


def main(argv: list[str]) -> int:
    args = _parse(argv)

    if args.install_schedule or args.uninstall_schedule:
        from app.auto import schedule
        lines = schedule.install(args.time) if args.install_schedule else schedule.uninstall()
        print("\n".join(lines))
        return 0 if all(not l.startswith("실패") for l in lines) else 1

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
    if args.auto_check:
        ok, msg = runner.check()
        print(msg)
        return 0 if ok else 1

    opts = runner.RunOptions(force=args.force, dry_run=args.dry_run,
                             resume=not args.no_resume, mode=args.mode)
    if args.date_from and args.date_to:
        opts.date_from = datetime.fromisoformat(args.date_from).replace(tzinfo=KST)
        opts.date_to = datetime.fromisoformat(args.date_to).replace(tzinfo=KST)
    result = asyncio.run(runner.run(opts))
    print(f"\n결과: {result.status}" + (f" — {' / '.join(result.reasons)}" if result.reasons else ""))
    for w in result.warnings:
        print(f"  주의: {w}")
    return result.exit_code
