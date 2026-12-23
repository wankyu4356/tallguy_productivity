# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for 더벨 News Clipper.

Hardened so the shipped binary does not carry readable Python source:

* optimize=2   — bytecode is compiled with -OO; docstrings and asserts are
                 stripped out of every module.
* our package is stored pyc-only (module_collection_mode below), so no .py
  files for the app's own code ever land in the bundle.
* noarchive stays False, so modules live inside the packed archive rather than
  as loose files next to the executable.
* strip=True removes symbols from the bundled shared libraries.

This stops "open the exe and read the code". It does NOT make the program
un-reverse-engineerable — nothing pure-Python can.

Build with:  python build_exe.py       (or: pyinstaller thebell_clipper.spec)
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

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
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops", "uvicorn.loops.auto", "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets", "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan", "uvicorn.lifespan.on",
    "anyio._backends._asyncio",
    "app.routers.health", "app.routers.clipper", "app.routers.setup",
    # Unattended run — imported inside launcher.main(), named here so a build
    # can never ship without it.
    "app.auto.cli", "app.auto.runner", "app.auto.state", "app.auto.gates",
    "app.auto.notify", "app.auto.deliver", "app.auto.preflight", "app.auto.schedule",
    "app.auto.daily", "app.routers.auto", "app.utils.local_only", "app.utils.procs",
    "app.utils.secrets", "app.services.outputs", "app.services.learned",
    "app.services.eval_store", "app.services.llm_usage", "app.services.prompts",
    # Tray app (background run, first-run setup).
    "app.tray", "app.utils.console", "app.utils.instance", "app.utils.autostart",
    "app.services.device_key",
    # UAMCO table of contents and the team's search-query workbook.
    "app.services.taxonomy", "app.services.watchlist", "app.services.sections",
    "openpyxl", "et_xmlfile",
    # Report look (cover, fonts) and the pages added for settings and support.
    "app.services.report_cover", "app.services.report_fonts", "app.services.cost_estimate",
    "app.services.checkup", "app.services.folder_picker", "app.services.bug_report",
    "app.services.watchlist_template", "app.routers.report",
    "app.services.claude_models", "app.services.model_trial",
    "pystray", "pystray._win32", "PIL.Image", "PIL.IcoImagePlugin", "PIL.PngImagePlugin",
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
            "openpyxl"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception as exc:  # keep building, but say what was skipped
        print(f"[spec] WARNING: collect_submodules({pkg!r}) failed: {exc}")

icon_path = ROOT / "app" / "static" / "img" / "thebell.ico"

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pytest", "IPython", "test", "tests",
              "pystray._xorg", "pystray._gtk", "pystray._appindicator", "pystray._darwin"],
    noarchive=False,       # keep modules inside the packed archive
    optimize=2,            # -OO: strip docstrings + asserts from bytecode
)

# Ship the app's own code as bytecode only — never source.
a.module_collection_mode = {"app": "pyz", "launcher": "pyz"}

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="TheBellNewsClipper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,             # strip symbols from bundled libs
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    # Windowed: the app lives in the system tray. Command-line flags
    # (--auto-status, ...) borrow the caller's console (app/utils/console.py).
    console=False,
    disable_windowed_traceback=True,   # don't dump tracebacks/paths to viewers
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_path) if icon_path.exists() else None,
)
