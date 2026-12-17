import logging
import sys


class CompactFormatter(logging.Formatter):
    """One-line format optimized for copy-paste troubleshooting."""

    def format(self, record):
        import traceback as _tb

        # Short level: I/W/E/D
        level_short = {"INFO": "I", "WARNING": "W", "ERROR": "E", "DEBUG": "D"}.get(
            record.levelname, record.levelname[0]
        )

        # Short module name: app.services.crawler → crawler
        name = record.name.rsplit(".", 1)[-1]

        # Timestamp: HH:MM:SS.mmm
        from datetime import datetime as _dt
        ts = _dt.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3]

        msg = record.getMessage()

        line = f"[{level_short}] {ts} {name}: {msg}"

        if record.exc_info and record.exc_info[1]:
            err_type = type(record.exc_info[1]).__name__
            # Include first meaningful line of traceback for E/W levels
            if level_short in ("E", "W"):
                tb_lines = _tb.format_exception(*record.exc_info)
                # Get the last frame before the exception line (most useful)
                frames = _tb.extract_tb(record.exc_info[2])
                if frames:
                    last = frames[-1]
                    loc = f"{last.filename.rsplit('/', 1)[-1]}:{last.lineno} in {last.name}"
                    line += f" | {err_type}: {record.exc_info[1]} @ {loc}"
                else:
                    line += f" | {err_type}: {record.exc_info[1]}"
            else:
                line += f" | {err_type}: {record.exc_info[1]}"

        return line


class _DatedFormatter(CompactFormatter):
    """Same line, with the date in front — a log file outlives the day."""

    def format(self, record):
        from datetime import datetime as _dt
        return f"{_dt.fromtimestamp(record.created):%Y-%m-%d} {super().format(record)}"


def _file_handler(log_dir, keep_days: int, name: str):
    """One file per day (<name>_YYYY-MM-DD.log); files older than keep_days go."""
    import time as _time
    from datetime import datetime as _dt
    from pathlib import Path

    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    cutoff = _time.time() - max(1, keep_days) * 86400
    for old in log_dir.glob("*.log"):
        try:
            if old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
    handler = logging.FileHandler(log_dir / f"{name}_{_dt.now():%Y-%m-%d}.log", encoding="utf-8")
    handler.setFormatter(_DatedFormatter())
    return handler


def setup_logging(level: str = "INFO", log_dir=None, keep_days: int = 30, name: str = "clipper"):
    """Console logging, plus a daily file under `log_dir` when given.

    The console was the only record: closing the window — or running from the
    task scheduler with no window at all — left nothing to look at afterwards.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(CompactFormatter())
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()
    root.addHandler(handler)
    if log_dir is not None:
        try:
            root.addHandler(_file_handler(log_dir, keep_days, name))
        except OSError as e:
            root.warning(f"로그 파일을 만들지 못했습니다 ({log_dir}): {e}")

    # Suppress noisy third-party loggers
    for noisy in ["selenium", "urllib3", "asyncio", "httpcore", "httpx"]:
        logging.getLogger(noisy).setLevel(logging.WARNING)

    return root


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
