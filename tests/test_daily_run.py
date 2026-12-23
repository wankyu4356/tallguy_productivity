"""The daily run's clock: when it starts, retries and gives up, what the pages
say about it, and what is written into the Windows Task Scheduler."""
import json
import os
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.auto import daily, runner, schedule, state
from app.config import settings
from app.utils import autostart, procs

KST = ZoneInfo("Asia/Seoul")


def at(hour, minute=0, day=17):
    return datetime(2026, 12, day, hour, minute, tzinfo=KST)       # the 17th is a Thursday


@pytest.fixture(autouse=True)
def pc(monkeypatch, tmp_path):
    """A PC with everything filled in, nothing run yet, and the switch on since the day before."""
    for name in ("STATE_DIR", "ARCHIVE_DIR", "LOG_DIR"):
        monkeypatch.setattr(settings, name, tmp_path / name.lower())
    for name, value in (("AUTO_RUN_TIME", "10:10"), ("ANTHROPIC_API_KEY", "sk-ant-test"),
                        ("THEBELL_ID", "someone"), ("THEBELL_PW", "pw"), ("DELIVERY_DIR", ""),
                        ("EXTRA_HOLIDAYS", ""), ("EXTRA_WORKDAYS", "")):
        monkeypatch.setattr(settings, name, value)
    monkeypatch.setattr(daily, "_child", None)
    monkeypatch.setattr(daily, "_child_facts", {})
    monkeypatch.setattr(schedule, "available", lambda: True)
    schedule._save(enabled=True, armed_at=at(9, 0, day=16).isoformat(), error="")
    started = []

    class Child:
        pid, gone = 4321, False

        def poll(self):
            return 0 if self.gone else None

    def start(command, cwd=None, **env):
        started.append(command)
        return Child()
    monkeypatch.setattr(procs, "start", start)
    return SimpleNamespace(tmp=tmp_path, started=started, Child=Child)


def ended(status, when, **more):
    state.write_status({"status": status, "run_date": when.date().isoformat(),
                        "finished": when.isoformat(), "reasons": [], "warnings": [],
                        "counts": {"fetched": 32}, "retry": False, **more})


# --- is it time? --------------------------------------------------------------------------
@pytest.mark.parametrize("now, why", [
    (at(9, 59), "waiting"), (at(10, 11), "waiting"), (at(10, 12), "due"), (at(18, 9), "due"),
    (at(18, 11), "late"), (at(10, 30, day=19), "holiday"), (at(10, 30, day=25), "holiday")])
def test_the_clock(now, why):
    assert daily.decide(now) == daily.Decision(why == "due", why)


def test_off_means_off():
    schedule._save(enabled=False)
    assert daily.decide(at(11)).why == "off" and daily.next_run(at(11)) is None


def test_turned_on_after_todays_time_starts_tomorrow():
    schedule._save(armed_at=at(15).isoformat())
    assert daily.decide(at(15, 1)).why == "armed"
    assert daily.next_run(at(15, 1)) == at(10, 10, day=18)
    assert daily.decide(at(10, 12, day=18)).start


def test_a_declared_working_day_counts(monkeypatch):
    monkeypatch.setattr(settings, "EXTRA_WORKDAYS", "2026-12-19")
    assert daily.decide(at(10, 30, day=19)).start
    ended("skipped", at(10, 10, day=19))             # skipped before the day was declared
    assert daily.decide(at(10, 30, day=19)).start


def test_waits_for_the_clipping_someone_is_making_by_hand():
    assert daily.decide(at(11), busy=True) == daily.Decision(False, "busy")


def test_not_while_one_is_running():
    lock = state.RunLock()
    assert lock.acquire()
    try:
        assert daily.decide(at(11)).why == "running"
    finally:
        lock.release()
    assert daily.decide(at(11)).start


def test_once_a_day():
    state.save_state(last_success_date="2026-12-17")
    assert daily.decide(at(11)).why == "done"
    assert daily.next_run(at(9)) == at(10, 10, day=18)   # made by hand before the set time
    assert daily.decide(at(11, day=18)).start


def test_a_draft_waiting_for_review_is_not_run_over():
    ended("held", at(10, 25))
    assert daily.decide(at(11)).why == "done"
    assert daily.next_run(at(11)) == at(10, 10, day=18)


def test_a_passing_failure_is_tried_again_and_then_given_up(pc):
    ended("failed", at(10, 13), retry=True)
    assert daily.decide(at(10, 20)).why == "tried"
    assert daily.retry_at(at(10, 20)) == at(10, 28)
    now = at(10, 28)
    for n in range(daily.MAX_STARTS):
        assert daily.tick(now).start, n
        ended("failed", now + timedelta(minutes=2), retry=True)
        now += timedelta(minutes=17)
    assert len(pc.started) == daily.MAX_STARTS
    assert daily.decide(now).why == "failed" and daily.retry_at(now) is None
    assert daily.decide(at(10, 12, day=18)).start        # a new day


def test_a_failure_that_needs_a_person_is_not_repeated():
    ended("failed", at(10, 13), retry=False)
    assert daily.decide(at(11)).why == "failed" and daily.retry_at(at(11)) is None


def test_yesterdays_failure_does_not_matter():
    ended("failed", at(10, 13, day=16), retry=False)
    assert daily.decide(at(10, 12)).start


def test_one_start_even_when_it_dies_at_once(pc):
    assert daily.tick(at(10, 12)).start
    pc.Child.gone = True
    assert daily.tick(at(10, 13)).why == "tried"
    assert pc.started == [procs.self_command("--auto", "--scheduled")]


def test_next_run_skips_holidays():
    assert daily.next_run(at(9)) == at(10, 10)
    assert daily.next_run(at(11, day=24)) == at(10, 10, day=28)      # Christmas is a Friday
    new_year = daily.next_run(at(11, day=31))
    assert (new_year.year, new_year.month, new_year.day) == (2027, 1, 4)


# --- the second task, 50 minutes later ------------------------------------------------------
@pytest.fixture
def runs(monkeypatch):
    calls = SimpleNamespace(ran=[], checked=[])

    async def run(opts):
        calls.ran.append(opts)
        return runner.RunResult("delivered")
    monkeypatch.setattr(runner, "run", run)
    monkeypatch.setattr(runner, "check", lambda now=None: (calls.checked.append(now), (False, "실패"))[1])
    return calls


def test_the_check_starts_a_run_that_never_came(runs):
    assert daily.make_sure(at(11)) == (0, True)
    assert runs.ran[0].scheduled and not runs.checked


def test_the_check_is_quiet_when_all_is_well(runs):
    ended("delivered", at(10, 25))
    state.save_state(last_success_date="2026-12-17")
    assert daily.make_sure(at(11)) == (0, False)
    assert not runs.ran and not runs.checked


def test_the_check_speaks_up_after_a_final_failure(runs):
    ended("failed", at(10, 13), retry=False)
    assert daily.make_sure(at(11)) == (1, True)
    assert runs.checked and not runs.ran


def test_the_check_leaves_a_fresh_run_alone_but_reports_a_stuck_one(runs, monkeypatch):
    holder = {"pid": os.getpid(), "started": at(13).timestamp()}
    monkeypatch.setattr(state.RunLock, "holder", lambda self: holder)
    assert daily.make_sure(at(13, 1)) == (0, False)      # both tasks made up for after a late sign-in
    assert daily.make_sure(at(13, 50)) == (1, True)


# --- how the pages put it ---------------------------------------------------------------------
def card(now):
    return daily.overview(now)["card"]


def acts(c):
    return [a.get("do") or a["href"] for a in c["acts"]]


def test_card_off_and_on():
    assert "오늘 10:10" in card(at(9))["title"] and acts(card(at(9))) == ["run"]
    schedule._save(enabled=False)
    assert "꺼져" in card(at(9))["title"] and acts(card(at(9))) == ["/setup#step-6"]


def test_card_after_a_delivery(pc):
    folder = pc.tmp / "archive" / "2026-12-17"
    folder.mkdir(parents=True)
    (folder / "클리핑.pdf").write_bytes(b"%PDF")
    ended("delivered", at(10, 25), archive=str(folder), files=["클리핑.pdf", "없는 파일.zip"])
    c = card(at(11))
    assert c["tone"] == "ok" and "32건" in c["text"] and "내일(금) 10:10" in c["text"]
    assert acts(c) == ["pdf", "folder", "run"] and "이미 끝났어요" in c["acts"][-1]["ask"]
    next_morning = card(at(9, day=18))
    assert "오늘 10:10" in next_morning["title"] and "어제 10:25" in next_morning["text"]
    assert acts(next_morning) == ["pdf", "run"]


def test_card_after_failures():
    ended("failed", at(10, 13), retry=True, reasons=["더벨 접속: 끊김"])
    c = card(at(10, 14))
    assert c["tone"] == "err" and c["text"] == "더벨 접속: 끊김 — 10:28쯤 다시 해볼게요." and acts(c) == ["run"]
    ended("failed", at(10, 13), retry=False, reasons=["더벨 로그인 실패 — 비밀번호"])
    assert "다시 해볼게요" not in card(at(10, 14))["text"]


def test_card_names_what_is_missing(monkeypatch):
    monkeypatch.setattr(settings, "THEBELL_ID", "")
    c = card(at(9))
    assert c["tone"] == "warn" and "아이디와 비밀번호" in c["text"] and acts(c) == ["/setup#step-2"]
    ended("failed", at(10, 11), reasons=["더벨 계정: …"])
    assert card(at(11))["tone"] == "err" and acts(card(at(11))) == ["/setup#step-2"]
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    assert acts(card(at(9))) == ["/setup#step-1"]


def test_card_for_a_missed_day_a_holiday_and_a_running_one(pc):
    assert "놓쳤어요" in card(at(19))["title"] and "내일(금)" in card(at(19))["text"]
    assert "쉬는 날" in card(at(11, day=19))["title"] and "12월 21일(월) 10:10" in card(at(11, day=19))["text"]
    daily.start_run("--force", "--dry-run")
    c = card(at(9))
    assert c["tone"] == "busy" and "시험" in c["title"] and c["percent"] == 0 and acts(c) == []


def test_no_card_where_there_is_no_scheduler_and_no_run(monkeypatch):
    monkeypatch.setattr(schedule, "available", lambda: False)
    assert card(at(9)) is None


# --- the endpoints -------------------------------------------------------------------------------
@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


def test_run_now_says_why_not(client, pc, monkeypatch):
    monkeypatch.setattr(settings, "THEBELL_PW", "")
    r = client.post("/api/auto/run", json={})
    assert r.status_code == 400 and "비밀번호" in r.json()["message"] and pc.started == []


def test_run_now_starts_a_process_of_its_own(client, pc, monkeypatch):
    from app.routers import auto
    monkeypatch.setattr(auto, "START_WAIT", 0)
    r = client.post("/api/auto/run", json={"trial": True})
    assert r.status_code == 200 and r.json()["running"]["trial"]
    assert pc.started[0][-3:] == ["--auto", "--force", "--dry-run"]
    assert client.post("/api/auto/run", json={}).status_code == 409


def test_result_files_only_from_the_last_run(client, pc):
    folder = pc.tmp / "a"
    folder.mkdir()
    (folder / "클리핑 2026.12.17.pdf").write_bytes(b"%PDF-1.4")
    ended("delivered", at(10, 25), archive=str(folder), files=["클리핑 2026.12.17.pdf"])
    r = client.get("/api/auto/file/pdf")
    assert r.content == b"%PDF-1.4" and r.headers["content-disposition"].startswith("inline")
    assert client.get("/api/auto/file/docx").status_code == 404
    assert client.get("/api/auto/file/pdf?trial=true").status_code == 404


# --- the Task Scheduler ---------------------------------------------------------------------------
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


def test_the_task_overrides_what_makes_windows_skip_it(monkeypatch):
    monkeypatch.setattr(procs, "self_command",
                        lambda *f: [r"C:\Users\김 대리\R&D\TheBellNewsClipper.exe", *f])
    root = ET.fromstring(schedule.task_xml("10:10", ("--auto", "--scheduled"), "설명 <1>", at(9))
                         .replace('encoding="UTF-16"', ""))
    get = lambda path: root.find(path.replace("/", "/t:").replace("t:", "t:", 1), NS).text  # noqa: E731
    assert get("t:Settings/DisallowStartIfOnBatteries") == "false"
    assert get("t:Settings/StopIfGoingOnBatteries") == "false"
    assert get("t:Settings/StartWhenAvailable") == "true" and get("t:Settings/WakeToRun") == "true"
    assert get("t:Actions/Exec/Command") == r"C:\Users\김 대리\R&D\TheBellNewsClipper.exe"
    assert get("t:Actions/Exec/Arguments") == "--auto --scheduled"
    assert get("t:Triggers/CalendarTrigger/StartBoundary") == "2026-12-17T10:10:00"
    days = root.find("t:Triggers/t:CalendarTrigger/t:ScheduleByWeek/t:DaysOfWeek", NS)
    assert [d.tag.split("}")[1] for d in days] == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def test_a_start_time_is_never_already_missed(monkeypatch):
    assert "<StartBoundary>2026-12-18T10:10:00<" in schedule.task_xml("10:10", ("--auto",), "", at(10, 10))
    monkeypatch.setattr(settings, "EXTRA_WORKDAYS", "2026-12-19")
    assert "<Saturday/>" in schedule.task_xml("10:10", ("--auto",), "", at(9))


def test_the_second_task_stays_on_the_same_day():
    assert [t for _, t, *_ in schedule.plan("10:10")] == ["10:10", "11:00"]
    assert [t for _, t, *_ in schedule.plan("23:30")] == ["23:30", "23:55"]


class Scheduler:
    """schtasks, as far as schedule.py uses it (answers as seen on Windows Server 2025)."""

    def __init__(self, monkeypatch):
        self.tasks, self.deny, self.answers_probe, self.code = {}, "", True, 0
        self.log = []
        monkeypatch.setattr(schedule, "_schtasks", self)
        monkeypatch.setattr(schedule, "PROBE_SECONDS", 1)

    def __call__(self, verb, *args):
        opts = dict(zip(args, args[1:]))
        name = opts.get("/TN")
        self.log.append((verb, name))
        if verb == "/Create":
            if self.deny:
                return False, self.deny
            self.tasks[name] = Path(opts["/XML"]).read_bytes().decode("utf-16")
            return True, "SUCCESS"
        if name not in self.tasks:
            return False, "ERROR: The system cannot find the file specified."
        if verb == "/Query" and "/XML" in args:
            return True, self.tasks[name]
        if verb == "/Query":
            return True, f'"PC","\\{name}","N/A","준비","대화형 작업만","2026-12-17","{self.code}","PC\\me"'
        if verb == "/Delete":
            del self.tasks[name]
        if verb == "/Run" and self.answers_probe:
            token = self.tasks[name].split("--token=")[1].split("<")[0]
            schedule.answer_probe(token)
        return True, "SUCCESS"


@pytest.fixture
def tasks(monkeypatch):
    calls = []
    monkeypatch.setattr(autostart, "set_enabled", lambda on: calls.append(on) or True)
    s = Scheduler(monkeypatch)
    s.autostart = calls
    return s


def test_turning_on_registers_and_tries_it(tasks):
    schedule._save(enabled=False)
    st = schedule.turn_on()
    assert st["enabled"] and st["registered"] and not st["error"] and tasks.autostart == []
    assert set(tasks.tasks) == {schedule.TASK_RUN, schedule.TASK_CHECK}      # the trial task is gone
    assert ("/Run", schedule.TASK_PROBE) in tasks.log
    tasks.log.clear()
    schedule.turn_on("09:30")                       # a new time: no need to try it again
    assert ("/Run", schedule.TASK_PROBE) not in tasks.log
    assert "T09:30:00" in tasks.tasks[schedule.TASK_RUN]
    schedule.turn_off()
    assert tasks.tasks == {} and not schedule.enabled()


def test_where_the_scheduler_is_locked_down_the_app_keeps_the_time(tasks):
    schedule._save(enabled=False)
    tasks.deny = "오류: 액세스가 거부되었습니다."
    st = schedule.turn_on()
    assert st["enabled"] and "보안 정책" in st["error"] and tasks.autostart == [True]
    assert daily.overview(at(9))["by_app"] and daily.decide(at(10, 12)).why in ("due", "armed")


def test_a_task_that_registers_but_never_starts_the_app_counts_as_locked_down(tasks):
    schedule._save(enabled=False)
    tasks.answers_probe, tasks.code = False, -2147024894
    assert schedule.turn_on()["error"] == "실행 파일을 찾지 못했어요" and tasks.autostart == [True]
    assert schedule.TASK_PROBE not in tasks.tasks and not (settings.STATE_DIR / "probe.json").exists()


def test_start_of_the_app_repairs_the_tasks(tasks, monkeypatch):
    schedule.turn_on()
    tasks.log.clear()
    schedule.sync()
    assert all(verb == "/Query" for verb, _ in tasks.log)            # nothing to do
    monkeypatch.setattr(settings, "AUTO_RUN_TIME", "08:20")
    schedule.sync()
    assert "T08:20:00" in tasks.tasks[schedule.TASK_RUN]
    tasks.tasks.clear()                                              # someone deleted them
    schedule.sync()
    assert schedule.TASK_RUN in tasks.tasks
    monkeypatch.setattr(procs, "self_command", lambda *f: [r"D:\새 폴더\TheBellNewsClipper.exe", *f])
    schedule.sync()                                                  # the app moved
    assert "새 폴더" in tasks.tasks[schedule.TASK_RUN]


def test_a_korean_folder_on_a_windows_that_is_not_korean(tasks, monkeypatch):
    monkeypatch.setattr(procs, "self_command", lambda *f: [r"D:\새 폴더\TheBellNewsClipper.exe", *f])
    monkeypatch.setattr(schedule, "_as_printed", lambda text: text.encode("cp437", "replace").decode("cp437"))
    schedule.turn_on()
    tasks.tasks = {name: schedule._as_printed(xml) for name, xml in tasks.tasks.items()}
    assert "? ??" in tasks.tasks[schedule.TASK_RUN]
    tasks.log.clear()
    schedule.sync()
    assert all(verb == "/Query" for verb, _ in tasks.log)            # knows its own task all the same
    assert schedule._registered_target() == schedule.this_copy()


def test_a_schedule_from_before_this_version_is_taken_over(tasks, tmp_path):
    exe = procs.self_command()
    old = "<Command>{}</Command><Arguments>{} --auto</Arguments>"
    (settings.STATE_DIR / "schedule.json").unlink()
    tasks.tasks[schedule.TASK_RUN] = old.format(exe[0], f'"{exe[1]}"')
    schedule.sync()
    assert schedule.enabled() and "StartWhenAvailable>true" in tasks.tasks[schedule.TASK_RUN]

    other = tmp_path / "other" / "launcher.py"          # another copy that is still there keeps its own
    other.parent.mkdir()
    other.write_text("")
    (settings.STATE_DIR / "schedule.json").unlink()
    tasks.tasks[schedule.TASK_RUN] = before = old.format(exe[0], f'"{other}"')
    schedule.sync()
    assert not schedule.enabled() and tasks.tasks[schedule.TASK_RUN] == before


def test_last_result_reads_windows_signed_codes(tasks):
    schedule.turn_on()
    tasks.code = -2147024894
    assert schedule.last_result() == 0x80070002
    assert schedule.status()["problem"] == "실행 파일을 찾지 못했어요"
    tasks.code = 267011
    assert schedule.status()["problem"] == ""            # simply has not run yet


def test_schedule_endpoint(client, tasks, monkeypatch, tmp_path):
    from app.routers import setup as setup_router
    env = tmp_path / ".env"
    env.write_text(f"ANTHROPIC_API_KEY=sk-ant-test\nTHEBELL_ID=a\nTHEBELL_PW=b\nSTATE_DIR={settings.STATE_DIR}\n",
                   encoding="utf-8")
    monkeypatch.setattr(setup_router, "env_file", lambda: env)
    monkeypatch.setattr(setup_router, "reload_settings",
                        lambda path: monkeypatch.setattr(settings, "AUTO_RUN_TIME",
                                                         setup_router._read_env()["AUTO_RUN_TIME"]))
    assert client.post("/api/setup/schedule", json={"enabled": True, "time": "25:00"}).status_code == 400
    s = client.post("/api/setup/schedule", json={"enabled": True, "time": "09:40"}).json()
    assert s["ok"] and s["enabled"] and s["time"] == "09:40" and s["next"] and s["registered"]
    assert "AUTO_RUN_TIME=09:40" in env.read_text(encoding="utf-8")
    # Saving the form with another time moves a run that is on.
    client.post("/api/setup", json={"AUTO_RUN_TIME": "09:50"})
    assert "T09:50:00" in tasks.tasks[schedule.TASK_RUN]
    tasks.tasks.clear()
    assert client.get("/api/setup/schedule").json()["registered"]       # put back when looked at
    assert not client.post("/api/setup/schedule", json={"enabled": False}).json()["enabled"]


# --- starting programs -----------------------------------------------------------------------------
def test_command_lines_survive_the_round_trip():
    line = procs.quoted([r"C:\Program Files\Python\pythonw.exe", r"D:\앱 폴더\launcher.py", "--background"])
    assert line == '"C:\\Program Files\\Python\\pythonw.exe" "D:\\앱 폴더\\launcher.py" --background'
    assert str(procs.target_of(line)) == r"D:\앱 폴더\launcher.py"
    assert str(procs.target_of(r'"C:\앱\TheBellNewsClipper.exe" --auto')) == r"C:\앱\TheBellNewsClipper.exe"
    assert str(procs.target_of(r"C:\앱\TheBellNewsClipper.exe --auto")) == r"C:\앱\TheBellNewsClipper.exe"
    assert procs.target_of("") is None


def test_a_started_copy_decides_its_own_port(monkeypatch, tmp_path):
    monkeypatch.undo()                               # the real procs.start
    import sys
    monkeypatch.setenv("PORT", "8123")
    monkeypatch.setenv("CLIPPER_OPEN_BROWSER", "0")
    out = tmp_path / "env.json"
    code = f"import json,os; json.dump(dict(os.environ), open({str(out)!r}, 'w'))"
    procs.start([sys.executable, "-c", code], cwd=tmp_path, EXTRA="1").wait(30)
    env = json.loads(out.read_text())
    assert "PORT" not in env and "CLIPPER_OPEN_BROWSER" not in env and env["EXTRA"] == "1"


# --- the run's own notes -----------------------------------------------------------------------------
def test_progress_dies_with_its_run():
    assert state.progress() is None
    lock = state.RunLock()
    lock.acquire()
    state.write_progress({"pid": os.getpid(), "label": "기사 목록을 모으는 중", "percent": 12})
    assert state.progress()["percent"] == 12
    state.write_progress({"pid": 1, "label": "지난 실행", "percent": 90})      # left by another run
    assert state.progress()["percent"] == 0
    lock.release()
    assert state.progress() is None


def test_only_one_gets_the_lock_and_a_dead_ones_is_taken_over():
    first, second = state.RunLock(), state.RunLock()
    assert first.acquire() and not second.acquire()
    first.path.write_text(json.dumps({"pid": 999_999_999, "started": time.time()}))
    assert second.acquire()
    second.release()
    first.path.write_text("")                        # half-written: someone is just taking it
    assert not first.acquire()
    os.utime(first.path, (time.time() - 60,) * 2)
    assert first.acquire()
    first.release()


@pytest.mark.skipif(os.name != "nt", reason="process times are read on Windows only")
def test_a_lock_from_before_a_restart_is_not_held_by_a_reused_number():
    lock = state.RunLock()
    lock.path.write_text(json.dumps({"pid": os.getpid(), "started": time.time() - 3000}))
    assert lock.holder() is None
    lock.path.write_text(json.dumps({"pid": os.getpid(), "started": time.time()}))
    assert lock.holder()
