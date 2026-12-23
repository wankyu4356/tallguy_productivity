#!/usr/bin/env python3
"""Build 더벨 News Clipper for Windows. The result lands in dist/.

    python build_exe.py              the installer, TheBellNewsClipper_Setup_<version>.exe
    python build_exe.py --portable   TheBellNewsClipper.exe, a single file that needs no installing
    python build_exe.py --clean      without what an earlier build left in build/

People also run the app straight from dist/, and then its settings, records
and reports are beside it. So the file that was built is the only thing ever
replaced there; all the work happens in build/.

The installer is made with Inno Setup (installer/clipper.iss). Its compiler is
fetched once, from nuget.org, in the version and with the checksum given here.

Fonts: the report uses Anthropic Serif when it can be found on this computer
(see app/services/brand_fonts.py). It is then packed in; the repository and
the published installer never carry it.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from app.version import VERSION  # noqa: E402

DIST = ROOT / "dist"
BUILD = ROOT / "build"
NAME = "TheBellNewsClipper"
EXE = NAME + (".exe" if sys.platform == "win32" else "")

INNO_VERSION = "6.7.3"
INNO_URL = f"https://api.nuget.org/v3-flatcontainer/tools.innosetup/{INNO_VERSION}/tools.innosetup.{INNO_VERSION}.nupkg"
INNO_SHA256 = "f780898e402ff80612cc8d9fcb8c6e02932bd1cb4c900ffdaa31f9341cfb49f4"


class BuildError(Exception):
    pass


# --- before the build ------------------------------------------------------------
def check_requirements() -> None:
    """Fail early with a clear message rather than mid-build."""
    missing = []
    for mod, pkg in [
        ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("jinja2", "jinja2"),
        ("pydantic_settings", "pydantic-settings"), ("selenium", "selenium"),
        ("anthropic", "anthropic"), ("pypdf", "pypdf"), ("reportlab", "reportlab"),
        ("docx", "python-docx"), ("fontTools", "fonttools"), ("pystray", "pystray"),
    ]:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
        except Exception:
            pass                    # installed, only not usable here (pystray without a desktop)
    if missing:
        raise BuildError(f"다음 패키지가 없습니다: {', '.join(missing)}\n"
                         "먼저 실행하세요:  pip install -r requirements.txt")


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller가 없어 설치합니다...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller>=6.0"])


def bundle_brand_fonts() -> None:
    """Anthropic Serif into app/static/fonts/brand/, when this computer has it.
    Never stops the build."""
    from app.services import brand_fonts
    try:
        brand_fonts.convert(brand_fonts.bundled(), lambda text: print(f"  [글꼴] {text}"))
        has_it = brand_fonts._complete(brand_fonts.bundled())
    except Exception as e:
        print(f"  [글꼴] 건너뜁니다: {type(e).__name__}: {e}")
        has_it = False
    print("보고서 글꼴:", "Anthropic Serif (함께 넣습니다)" if has_it else "Newsreader (이 PC에 Anthropic Serif가 없습니다)")


# --- the app ------------------------------------------------------------------------
def build_app(folder: bool) -> Path:
    """Run PyInstaller. Returns the executable, or the folder it is in."""
    out = BUILD / ("folder" if folder else "file")
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm",
               "--distpath", str(out), "--workpath", str(BUILD / "pyinstaller" / out.name),
               str(ROOT / "thebell_clipper.spec"), *(["--", "--folder"] if folder else [])]
    print("\n프로그램을 묶는 중... (몇 분 걸립니다)\n", flush=True)
    if subprocess.run(command, cwd=ROOT).returncode != 0:
        raise BuildError("프로그램을 묶지 못했습니다. 바로 위의 메시지를 확인하세요.")
    return out / (NAME if folder else EXE)


# --- the installer -------------------------------------------------------------------
def _fetch_inno(target: Path) -> None:
    print(f"설치 파일을 만드는 도구(Inno Setup {INNO_VERSION})를 받는 중...", flush=True)
    with urllib.request.urlopen(INNO_URL, timeout=60) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != INNO_SHA256:
        raise BuildError("받은 Inno Setup이 원래 파일과 다릅니다.")
    part = target.with_name(target.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(part, [n for n in z.namelist() if n.startswith("tools/")])
    (part / "tools").rename(target)
    shutil.rmtree(part, ignore_errors=True)


def find_inno() -> Path:
    """The installer compiler: the one named above, else one installed here."""
    ours = BUILD / "tools" / f"innosetup-{INNO_VERSION}"
    try:
        if not (ours / "ISCC.exe").is_file():
            ours.parent.mkdir(parents=True, exist_ok=True)
            _fetch_inno(ours)
        return ours / "ISCC.exe"
    except (OSError, BuildError, zipfile.BadZipFile) as e:
        why = e
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        for name in ("Inno Setup 7", "Inno Setup 6"):
            root = Path(os.environ.get(base, "")) / ("Programs" if base == "LOCALAPPDATA" else "")
            if (root / name / "ISCC.exe").is_file():
                return root / name / "ISCC.exe"
    raise BuildError(f"Inno Setup을 받지 못했습니다 ({why}).")


def build_installer(app: Path) -> Path:
    compiler = find_inno()
    print("\n설치 파일을 만드는 중... (1~2분 걸립니다)", flush=True)
    out = BUILD / "installer"
    command = [str(compiler), "/Qp", f"/DAppVersion={VERSION}", f"/DAppFolder={app}", f"/O{out}",
               str(ROOT / "installer" / "clipper.iss")]
    if subprocess.run(command, cwd=ROOT).returncode != 0:
        raise BuildError("설치 파일을 만들지 못했습니다. 바로 위의 메시지를 확인하세요.")
    return out / f"{NAME}_Setup_{VERSION}.exe"


# --- the result ------------------------------------------------------------------------
def deliver(built: Path) -> Path:
    """Move the built file into dist/, over an earlier one of the same name."""
    DIST.mkdir(exist_ok=True)
    target = DIST / built.name
    for wait in (0.5, 2, None):             # a virus scanner lets go after a moment
        try:
            os.replace(built, target)
            return target
        except PermissionError:
            if wait is None:
                raise BuildError(
                    f"{target.name} 이(가) 실행 중이라 새 파일로 바꾸지 못했습니다.\n"
                    "트레이(작업 표시줄 오른쪽 아래)의 Clawd 아이콘을 오른쪽 클릭해 종료한 뒤 다시 빌드하세요.\n"
                    f"새 파일은 여기에 있습니다: {built}")
            time.sleep(wait)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):       # a console in another code page
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--portable", action="store_true", help="설치 파일 대신 실행 파일 하나로")
    ap.add_argument("--clean", action="store_true", help="예전 빌드의 중간 파일을 지우고 처음부터")
    # Accepted and ignored: older copies of 빌드.bat still pass these.
    for old in ("--obfuscate", "--allow-trial", "--onedir"):
        ap.add_argument(old, action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    try:
        check_requirements()
        ensure_pyinstaller()
        bundle_brand_fonts()
        if args.clean:
            for path in (BUILD / "pyinstaller", BUILD / "folder", BUILD / "file", BUILD / "installer"):
                shutil.rmtree(path, ignore_errors=True)
        if args.portable or sys.platform != "win32":
            result = deliver(build_app(folder=False))
        else:
            app = build_app(folder=True)
            try:
                result = deliver(build_installer(app))
            except BuildError as e:
                print(f"\n[주의] {e}\n설치 파일 대신 실행 파일 하나로 만듭니다.")
                result = deliver(build_app(folder=False))
    except BuildError as e:
        print(f"\n[문제] {e}")
        return 1
    _report(result)
    return 0


def _report(result: Path) -> None:
    print("\n" + "=" * 60)
    print(f"  빌드 완료: 더벨 News Clipper {VERSION}")
    print(f"  결과: {result}  ({result.stat().st_size / 1_000_000:.0f}MB)")
    print("=" * 60)
    if "_Setup_" in result.name:
        print("\n이 파일 하나만 나눠 주면 됩니다. 더블클릭하면 설치할 폴더를 고르고,")
        print("쓰던 설정이 있으면 처음 열리는 화면에서 가져올 수 있습니다.")
        print("다음부터는 앱의 설정 화면 [업데이트]에서 새 버전을 받습니다.")
    else:
        print("\n실행하면 트레이(작업 표시줄 오른쪽 아래)에 Clawd 아이콘이 생기고 브라우저가 열립니다.")
        print("설정과 기록은 실행 파일과 같은 폴더에 저장됩니다.")


if __name__ == "__main__":
    raise SystemExit(main())
