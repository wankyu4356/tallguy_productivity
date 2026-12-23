"""Installing, closing and removing the app: the parts the installer relies on,
and that building never touches what lies in dist/."""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from fnmatch import fnmatch
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI

import launcher
from app.auto import schedule
from app.config import SECRET_FIELDS, settings
from app.routers import update as update_router
from app.services import brand_fonts
from app.utils import autostart, farewell, instance, procs, secrets, updater
from app.version import CHANGES, VERSION

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = (ROOT / "installer" / "clipper.iss").read_text(encoding="utf-8-sig")


# --- the port the open pages know -----------------------------------------------------
def test_an_updated_app_waits_for_the_port_of_the_old_one():
    old = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    old.bind(("127.0.0.1", 0))
    old.listen()
    port = old.getsockname()[1]
    assert launcher.find_free_port(port) != port                # taken, and no reason to wait
    threading.Timer(0.6, old.close).start()
    assert launcher.find_free_port(port, patience=10) == port


# --- closing the running copy -----------------------------------------------------------
@pytest.fixture
def running(monkeypatch, tmp_path):
    """A copy of the app that really listens, in a thread of this process."""
    monkeypatch.setattr(settings, "STATE_DIR", tmp_path)
    monkeypatch.setattr(instance, "_MUTEX_NAME", f"Local\\TheBellNewsClipper.test{os.getpid()}")
    monkeypatch.setattr(instance, "_quit", None)
    monkeypatch.setattr(update_router, "busy", lambda: "")
    app = FastAPI()
    app.include_router(update_router.router)
    app.get("/api/ping")(lambda: {"app": instance.APP_ID, "pid": os.getpid()})
    lock = instance.acquire()
    port = launcher.find_free_port(18750)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))

    def serve():
        server.run()
        lock.release()
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    instance.publish(port)
    instance.on_quit(lambda: setattr(server, "should_exit", True))
    yield thread
    server.should_exit = True
    thread.join(10)


def test_the_running_copy_closes_when_asked(running):
    assert instance.close_running() == ""
    running.join(5)
    assert not running.is_alive()
    assert instance.close_running() == ""                       # nobody there is fine too


def test_a_clipping_is_not_cut_off(running, monkeypatch):
    monkeypatch.setattr(update_router, "busy", lambda: "자동 클리핑")
    assert instance.close_running() == "busy" and running.is_alive()


def test_a_copy_that_does_not_answer_is_reported(running, monkeypatch):
    monkeypatch.setattr(instance, "running_url", lambda wait=0: None)
    assert instance.close_running() == "stuck"


@pytest.mark.parametrize("answer, code", [("", 0), ("busy", 2), ("stuck", 1)])
def test_quit_tells_the_installer_how_it_went(answer, code, monkeypatch):
    monkeypatch.setattr(instance, "close_running", lambda: answer)
    monkeypatch.setattr(sys, "argv", ["app", "--quit"])
    assert launcher.main() == code


# --- uninstalling -------------------------------------------------------------------------
@pytest.fixture
def computer(monkeypatch, tmp_path):
    """Windows with this copy installed; `target`: whose task and entry it is."""
    mine, other = tmp_path / "app" / "TheBellNewsClipper.exe", tmp_path / "old" / "TheBellNewsClipper.exe"
    for path in (mine, other):
        path.parent.mkdir()
        path.write_bytes(b"MZ")
    pc = {"target": mine, "other": other, "done": []}
    monkeypatch.setattr(procs, "self_command", lambda *flags: [str(mine), *flags])
    monkeypatch.setattr(schedule, "_registered_target", lambda name=None: pc["target"])
    monkeypatch.setattr(schedule, "unregister", lambda: pc["done"].append("tasks"))
    monkeypatch.setattr(autostart, "registered", lambda: f'"{pc["target"]}" --background' if pc["target"] else "")
    monkeypatch.setattr(autostart, "set_enabled", lambda on: pc["done"].append(("signin", on)))
    monkeypatch.setattr(secrets, "delete", lambda name: pc["done"].append(name))
    return pc


def test_uninstalling_takes_its_own_tasks_and_start_entry_away(computer, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["app", "--uninstall"])
    assert launcher.main() == 0
    assert computer["done"] == ["tasks", ("signin", False)]         # the keys stay


def test_uninstalling_leaves_another_copy_alone(computer):
    computer["target"] = computer["other"]
    farewell.leave()
    computer["target"] = None
    farewell.leave()
    assert computer["done"] == []


def test_the_saved_keys_go_only_when_asked_to(computer, monkeypatch):
    computer["target"] = None
    monkeypatch.setattr(sys, "argv", ["app", "--uninstall", "--purge"])
    launcher.main()
    assert computer["done"] == list(SECRET_FIELDS)


def test_the_uninstaller_is_never_kept_waiting(monkeypatch):
    """It waits for `--uninstall` to end, whatever goes wrong in there."""
    def fails(purge=False):
        raise OSError("the scheduler is broken")
    monkeypatch.setattr(farewell, "leave", fails)
    monkeypatch.setattr(sys, "argv", ["app", "--uninstall"])
    assert launcher.main() == 1


# --- the installer script says the same as the app ----------------------------------------------
def test_the_installer_and_the_app_agree():
    def defined(name):
        return re.search(rf'^#define {name} "(.+)"$', SCRIPT, re.M).group(1)

    assert defined("Mutex") == instance._MUTEX_NAME
    assert defined("Page") + "/releases" == updater.PAGE
    assert f'ValueName: "{autostart.VALUE_NAME}"' in SCRIPT
    base = re.search(r"^OutputBaseFilename=(.+)$", SCRIPT, re.M).group(1).replace("{#AppVersion}", VERSION)
    assert updater.INSTALLER.fullmatch(f"{base}.exe").group(1) == VERSION
    # The batch files find an installed copy by this number.
    for name in ("자동실행_등록.bat", "자동실행_시험.bat", "자동실행_해제.bat"):
        assert "{" + defined("Id") + "}_is1" in (ROOT / name).read_text(encoding="utf-8"), name


def test_the_installer_script_is_one_the_compiler_reads_as_korean():
    assert (ROOT / "installer" / "clipper.iss").read_bytes().startswith(b"\xef\xbb\xbf")


def test_deleting_the_data_names_everything_the_app_writes_except_reports():
    from app.config import Settings
    fields = Settings.model_fields
    folders = {Path(str(fields[name].default)).name for name in
               ("STATE_DIR", "LOG_DIR", "BROWSER_PROFILE_DIR", "AUTO_PROFILE_DIR")}
    whole = set(re.findall(r"DelTree\(Root \+ '\\(\w+)'", SCRIPT))
    # Names that a folder picked for the app may have had before: only our files go.
    ours = dict(re.findall(r"Clear\(Root \+ '\\(\w+)', '([^']+)'\)", SCRIPT))
    assert whole | set(ours) == folders | {"eval", "fonts"}
    assert ours["logs"] == "*.log"
    assert all(fnmatch(name, ours["fonts"]) for name in brand_fonts.WANTED.values())
    kept = {Path(str(fields[name].default)).name for name in ("OUTPUT_DIR", "ARCHIVE_DIR")}
    assert kept == set(re.findall(r"RemoveDir\(Root \+ '\\(\w+)'\)", SCRIPT))    # only when empty


# --- building ---------------------------------------------------------------------------------------
@pytest.fixture
def build(monkeypatch, tmp_path):
    """build_exe.py in a project folder whose dist/ somebody uses the app from."""
    import build_exe
    monkeypatch.setattr(build_exe, "DIST", tmp_path / "dist")
    monkeypatch.setattr(build_exe, "BUILD", tmp_path / "build")
    monkeypatch.setattr(build_exe, "bundle_brand_fonts", lambda: None)
    monkeypatch.setattr(build_exe, "check_requirements", lambda: None)
    monkeypatch.setattr(build_exe, "ensure_pyinstaller", lambda: None)
    for name in ("dist/.env", "dist/state/ledger.json", "dist/browser_profile/Default/Cookies", "dist/archive/a.pdf",
                 "dist/TheBellNewsClipper.exe", "build/pyinstaller/old", "build/tools/innosetup/ISCC.exe"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("mine")

    def build_app(folder):
        out = tmp_path / "build" / ("folder" if folder else "file") / "TheBellNewsClipper.exe"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("new")
        return out.parent if folder else out

    def build_installer(app):
        out = tmp_path / "build" / "installer" / f"NewsClipping_Setup_{VERSION}.exe"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("setup")
        return out
    monkeypatch.setattr(build_exe, "build_app", build_app)
    monkeypatch.setattr(build_exe, "build_installer", build_installer)
    monkeypatch.setattr(build_exe.sys, "platform", "win32")

    def files():
        return {str(p.relative_to(tmp_path / "dist")).replace("\\", "/"): p.read_text()
                for p in (tmp_path / "dist").rglob("*") if p.is_file()}
    return build_exe, files, tmp_path


def _run(build_exe, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["build_exe.py", *args])
    return build_exe.main()


def test_a_build_leaves_the_settings_and_records_in_dist_alone(build, monkeypatch):
    build_exe, files, tmp_path = build
    before = files()
    assert _run(build_exe, monkeypatch, "--clean") == 0
    assert files() == {**before, f"NewsClipping_Setup_{VERSION}.exe": "setup"}
    assert not (tmp_path / "build" / "pyinstaller").exists()            # --clean cleans here
    assert (tmp_path / "build" / "tools" / "innosetup" / "ISCC.exe").exists()


def test_the_single_file_replaces_only_itself(build, monkeypatch):
    build_exe, files, _ = build
    before = files()
    assert _run(build_exe, monkeypatch, "--clean", "--portable") == 0
    assert files() == {**before, "TheBellNewsClipper.exe": "new"}


def test_without_the_installer_compiler_there_is_still_a_program(build, monkeypatch, capsys):
    build_exe, files, _ = build

    def no_compiler(app):
        raise build_exe.BuildError("Inno Setup을 받지 못했습니다")
    monkeypatch.setattr(build_exe, "build_installer", no_compiler)
    assert _run(build_exe, monkeypatch) == 0
    assert files()["TheBellNewsClipper.exe"] == "new" and "실행 파일 하나로" in capsys.readouterr().out


def test_a_program_in_use_is_named(build, monkeypatch, capsys):
    build_exe, files, _ = build
    monkeypatch.setattr(build_exe.time, "sleep", lambda s: None)

    def locked(a, b):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(build_exe.os, "replace", locked)
    assert _run(build_exe, monkeypatch, "--portable") == 1
    out = capsys.readouterr().out
    assert "실행 중이라" in out and "Clawd" in out and files()["TheBellNewsClipper.exe"] == "mine"


def test_another_compiler_than_the_expected_one_is_refused(monkeypatch, tmp_path):
    import io

    import build_exe
    monkeypatch.setattr(build_exe, "BUILD", tmp_path)
    monkeypatch.setattr(build_exe.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(b"something else"))
    for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "none"))
    with pytest.raises(build_exe.BuildError, match="원래 파일과 다릅니다"):
        build_exe.find_inno()
    assert not list(tmp_path.rglob("ISCC.exe"))


def test_the_version_is_one_windows_and_the_updater_understand():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION) and updater.number(VERSION)


# --- the release page ---------------------------------------------------------------------------
@pytest.fixture
def release(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    import release
    return release


def test_the_app_shows_what_the_release_says_is_new(release):
    assert CHANGES and updater._notes(release.notes("0123abc")) == list(CHANGES)


def test_the_release_page_leaves_the_newspaper_out(release):
    """Anyone can read it, and what CHANGES says is on it as well."""
    page = "\n".join([release.TITLE, release.SETUP.name, release.notes("0123abc")])
    assert release.TITLE == f"뉴스클리핑 {VERSION}" and not re.search(r"더\s?벨|the\s?bell", page, re.I), page


def test_copies_that_know_the_earlier_name_are_brought_along(release, monkeypatch, tmp_path):
    there = ["TheBellNewsClipper_Setup_1.0.1.exe"]
    monkeypatch.setattr(release, "gh", lambda *args: subprocess.CompletedProcess(args, 0, "\n".join(there), ""))
    monkeypatch.setattr(release, "SETUP", tmp_path / f"NewsClipping_Setup_{VERSION}.exe")
    release.SETUP.write_bytes(b"MZ")
    new, earlier = release.files()
    path, _, shown = earlier.partition("#")
    # What 1.0.0 and 1.0.1 look for, word for word.
    assert re.fullmatch(r"TheBellNewsClipper_Setup_(\d+\.\d+\.\d+)\.exe", Path(path).name).group(1) == VERSION
    assert new == str(release.SETUP) and Path(path).read_bytes() == b"MZ"
    assert shown and not re.search(r"더\s?벨|the\s?bell", shown, re.I)

    there.append("NewsClipping_Setup_1.0.2.exe")            # the next release: they are past it
    assert release.files() == [str(release.SETUP)]
