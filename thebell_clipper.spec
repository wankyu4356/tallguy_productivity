# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for 더벨 News Clipper. build_exe.py runs it, in one of two forms:

    pyinstaller thebell_clipper.spec                a single file, TheBellNewsClipper.exe
    pyinstaller thebell_clipper.spec -- --folder    the same as a folder, which the installer packs
                                                    (it starts faster: nothing to unpack each time)

The app's own code goes in as bytecode only, compiled with -OO (no docstrings,
no asserts), inside the packed archive: no .py file of ours is in the result.
That stops "open the exe and read the code". It does NOT make the program
un-reverse-engineerable — nothing pure-Python can.
"""
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)
WINDOWS = sys.platform == "win32"
FOLDER = "--folder" in sys.argv
NAME = "TheBellNewsClipper"

sys.path.insert(0, str(ROOT))
from app.version import VERSION  # noqa: E402
from tools import licenses  # noqa: E402

# --- Bundled assets (these are meant to be readable: HTML, CSS, fonts) -----
datas = [
    (str(ROOT / "app" / "templates"), "app/templates"),
    (str(ROOT / "app" / "static"), "app/static"),
]
for pkg in ("selenium", "reportlab", "docx", "openpyxl"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

# --- Imports PyInstaller can't see through dynamic dispatch ----------------
# Every module of ours, so that a new one can never be missing from a build.
hiddenimports = [".".join(p.relative_to(ROOT).with_suffix("").parts)
                 for p in sorted((ROOT / "app").rglob("*.py")) if p.name != "__init__.py"]
hiddenimports += [
    "uvicorn.logging",
    "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan", "uvicorn.lifespan.on",
    "anyio._backends._asyncio",
    "openpyxl", "et_xmlfile",
    "pystray", "pystray._win32", "PIL.Image", "PIL.IcoImagePlugin", "PIL.PngImagePlugin",
    # Makes Anthropic Serif usable in the PDF, where the computer has it.
    "fontTools.pens.cu2quPen", "fontTools.pens.ttGlyphPen",
    # selenium >= 4.28 resolves webdriver.Edge lazily through importlib, so
    # these never show up in the import graph. Named explicitly so a failure
    # of collect_submodules below can't silently drop the browser.
    "selenium.webdriver.edge.webdriver",
    "selenium.webdriver.edge.options",
    "selenium.webdriver.edge.service",
    "selenium.webdriver.chromium.webdriver",
    "selenium.webdriver.chromium.options",
    "selenium.webdriver.chromium.service",
    "selenium.webdriver.remote.webdriver",
    "selenium.webdriver.common.keys",
    "selenium.webdriver.common.by",
    "selenium.webdriver.support.ui",
    "selenium.webdriver.support.expected_conditions",
]
for pkg in ("pydantic", "pydantic_settings", "anthropic", "selenium", "pypdf", "docx",
            "openpyxl", "fontTools.ttLib"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception as exc:  # keep building, but say what was skipped
        print(f"[spec] WARNING: collect_submodules({pkg!r}) failed: {exc}")


def version_info():
    """What Explorer shows under 속성 > 자세히, and what the installer reads."""
    if not WINDOWS:
        return None
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    numbers = tuple(int(n) for n in VERSION.split(".")) + (0,)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("041204B0", [           # Korean, Unicode
            StringStruct("FileDescription", "더벨 News Clipper"),
            StringStruct("ProductName", "더벨 News Clipper"),
            StringStruct("FileVersion", VERSION),
            StringStruct("ProductVersion", VERSION),
            StringStruct("InternalName", NAME),
            StringStruct("OriginalFilename", f"{NAME}.exe")])]),
            VarFileInfo([VarStruct("Translation", [0x0412, 1200])])])


a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "numpy", "pytest", "IPython", "test", "tests",
              "pystray._xorg", "pystray._gtk", "pystray._appindicator", "pystray._darwin"],
    noarchive=False,       # keep modules inside the packed archive
    optimize=2,            # -OO: strip docstrings + asserts from bytecode
)
# selenium brings its helper program for every system, each in a folder of its
# own ("windows", "macos", "linux-x86_64", ...); one is enough. Only here,
# because PyInstaller adds selenium's files by itself as well.
MINE = "windows" if WINDOWS else "macos" if sys.platform == "darwin" else "linux"
a.datas = [entry for entry in a.datas
           if not Path(entry[0]).name.startswith("selenium-manager")
           or Path(entry[0]).parent.name == "common" or Path(entry[0]).parent.name.startswith(MINE)]
# The licences of everything others made that is in here (설정 > 업데이트 shows them).
notice = Path(workpath) / "licenses.txt"
notice.write_text(licenses.collect(entry[0] for entry in [*a.pure, *a.binaries, *a.datas]), encoding="utf-8")
a.datas.append(("licenses.txt", str(notice), "DATA"))
pyz = PYZ(a.pure)

icon = ROOT / "app" / "static" / "img" / "thebell.ico"
look = dict(
    name=NAME,
    strip=not WINDOWS,      # Windows libraries don't survive it
    upx=False,              # a packed exe is what virus scanners distrust
    # Windowed: the app lives in the system tray. Command-line flags
    # (--auto-status, ...) borrow the caller's console (app/utils/console.py).
    console=False,
    disable_windowed_traceback=True,   # don't dump tracebacks/paths to viewers
    icon=str(icon) if icon.exists() else None,
    version=version_info(),
)
if FOLDER:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **look)
    COLLECT(exe, a.binaries, a.datas, name=NAME, strip=look["strip"], upx=False)
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], **look)
