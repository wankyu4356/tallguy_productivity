#!/usr/bin/env python3
"""Build the standalone 더벨 News Clipper executable.

Usage:
    python build_exe.py            # one-file executable (easiest to hand out)
    python build_exe.py --onedir   # folder build (starts faster)
    python build_exe.py --clean    # wipe build caches first

The result lands in dist/. Ship it together with nothing else — the .env file,
output/ and browser_profile/ are created next to the executable on first run.

Fonts: the report uses Anthropic Serif when it can be found on this computer
(fonts_local/, or an Anthropic-Serif*.zip in the project or Downloads folder).
It is converted into app/static/fonts/brand/ and packed into the exe; the
repository never carries it. Without it the bundled Newsreader is used.
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
EXE_NAME = "TheBellNewsClipper" + (".exe" if sys.platform == "win32" else "")


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
        return
    except ImportError:
        pass
    print("PyInstaller가 없어 설치합니다...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller>=6.0"])


def bundle_brand_fonts() -> None:
    """Convert Anthropic Serif into app/static/fonts/brand/ when it is on this
    computer (tools/brand_fonts.py). Never stops the build."""
    print("보고서 글꼴 확인 중...")
    try:
        import fontTools  # noqa: F401
    except ImportError:
        print("  [폰트] 글꼴 변환 도구(fonttools)를 설치합니다...")
        if subprocess.call([sys.executable, "-m", "pip", "install", "-q", "fonttools>=4.40"]) != 0:
            print("  [폰트] 설치하지 못해 건너뜁니다. 보고서 제목은 Newsreader로 나옵니다.")
            return
    try:
        spec = importlib.util.spec_from_file_location("brand_fonts", ROOT / "tools" / "brand_fonts.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.prepare()
    except Exception as e:     # fonts are a nicety; the exe still works without them
        print(f"  [폰트] 건너뜁니다: {type(e).__name__}: {e}")


def _serif_in_build() -> str:
    brand = ROOT / "app" / "static" / "fonts" / "brand" / "AnthropicSerif-Display-Regular.ttf"
    return "Anthropic Serif (exe에 포함)" if brand.exists() else "Newsreader (Anthropic Serif 없음)"


def check_requirements() -> None:
    """Fail early with a clear message rather than mid-build."""
    missing = []
    for mod, pkg in [
        ("fastapi", "fastapi"), ("uvicorn", "uvicorn"), ("jinja2", "jinja2"),
        ("pydantic_settings", "pydantic-settings"), ("selenium", "selenium"),
        ("anthropic", "anthropic"), ("pypdf", "pypdf"), ("reportlab", "reportlab"),
        ("docx", "python-docx"),
    ]:
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        print("다음 패키지가 없습니다:", ", ".join(missing))
        print("먼저 실행하세요:  pip install -r requirements.txt")
        raise SystemExit(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--onedir", action="store_true",
                    help="폴더 형태로 빌드 (실행이 빠름, 배포는 폴더 통째로)")
    ap.add_argument("--clean", action="store_true", help="빌드 캐시 삭제 후 진행")
    # Accepted and ignored: older copies of 빌드.bat still pass these.
    ap.add_argument("--obfuscate", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--allow-trial", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    check_requirements()
    ensure_pyinstaller()
    bundle_brand_fonts()

    if args.clean:
        for path in (BUILD, DIST):
            if path.exists():
                shutil.rmtree(path, ignore_errors=True)
                print(f"삭제: {path}")

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           str(ROOT / "thebell_clipper.spec")]
    if args.onedir:
        # The spec builds one-file; --onedir needs the distpath split instead.
        cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
               "--name", "TheBellNewsClipper",
               "--specpath", str(BUILD), "--workpath", str(BUILD / "pyi"),
               "--icon", str(ROOT / "app" / "static" / "img" / "thebell.ico"),
               "--add-data", f"{ROOT / 'app' / 'templates'}{';' if sys.platform == 'win32' else ':'}app/templates",
               "--add-data", f"{ROOT / 'app' / 'static'}{';' if sys.platform == 'win32' else ':'}app/static",
               "--collect-data", "selenium", "--collect-data", "reportlab", "--collect-data", "docx",
               "--collect-submodules", "selenium",
               "--collect-submodules", "anthropic",
               "--collect-submodules", "pydantic",
               "--collect-submodules", "pydantic_settings",
               "--hidden-import", "uvicorn.loops.auto",
               "--hidden-import", "uvicorn.protocols.http.auto",
               "--hidden-import", "uvicorn.lifespan.on",
               "--hidden-import", "app.routers.setup",
               "--collect-submodules", "app.auto",
               "--hidden-import", "app.utils.secrets",
               "--hidden-import", "app.tray", "--hidden-import", "pystray._win32",
               "--windowed",
               str(ROOT / "launcher.py")]

    print("빌드 시작... (몇 분 걸립니다)\n")
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print("\n빌드 실패.")
        return result.returncode

    target = DIST / ("TheBellNewsClipper" if args.onedir else EXE_NAME)
    _report(target)
    return 0


def _report(target: Path) -> None:
    print("\n" + "=" * 56)
    print("  빌드 완료!")
    print(f"  결과: {target}")
    if target.exists() and target.is_file():
        print(f"  크기: {target.stat().st_size / 1_000_000:.0f} MB")
    print("  보호: 소스(.py) 미포함 · 바이트코드 -OO 컴파일 · 심볼 제거")
    print(f"  보고서 글꼴: {_serif_in_build()}")
    print("=" * 56)
    print("\n실행하면 트레이(작업 표시줄 오른쪽 아래)에 Clawd 아이콘이 생기고 브라우저가 열립니다.")
    print("처음 실행하면 설정 화면에서 API 키·더벨 계정·기기 인증 파일을 차례로 입력합니다.")


if __name__ == "__main__":
    raise SystemExit(main())
