"""The licences of what others have made and a build carries, as one text.

Whoever passes the app on has to pass these on with it, and the installer is
there for anyone to download. thebell_clipper.spec packs the text in; the app
shows it under 설정 → 업데이트 → 오픈소스 라이선스.
"""
from __future__ import annotations

import os
import platform
import re
from importlib import metadata
from pathlib import Path
from typing import Iterable

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
SOURCE = "https://github.com/wankyu4356/tallguy_productivity"
NO_TEXT = "(라이선스 글이 함께 오지 않은 프로그램입니다)"

INTRO = f"""\
더벨 News Clipper에 들어 있는, 다른 사람들이 만든 프로그램과 글꼴의 라이선스입니다.
The licences of the programs and fonts by others that are part of 더벨 News Clipper.

이 앱의 소스 코드와 만드는 방법 (its source code, and how to build it):
{SOURCE}

pystray는 GNU LGPL v3에 따라 씁니다. 위의 소스로, 바꾼 pystray를 넣은 앱을 만들 수 있습니다.
pystray is used under the GNU LGPL v3. With the source above, the app can be built with a changed pystray.
"""

# What is in app/static and not a Python package.
OTHERS = (
    ("나눔글꼴 (NanumGothic, NanumBarunGothic)", "OFL-1.1", "https://hangeul.naver.com", STATIC / "fonts" / "OFL-Nanum.txt"),
    ("Galmuri", "OFL-1.1", "https://github.com/quiple/galmuri", STATIC / "fonts" / "galmuri" / "OFL.md"),
    ("Newsreader", "OFL-1.1", "https://github.com/productiontype/Newsreader", STATIC / "fonts" / "serif" / "OFL-Newsreader.txt"),
    ("Sortable 1.15.6", "MIT", "https://github.com/SortableJS/Sortable", STATIC / "js" / "vendor" / "LICENSE-Sortable.txt"),
)

_FILE = re.compile(r"licenses/|(licen[cs]e|copying|notice|copyright|authors)[^/]*$", re.I)


def packages(names: Iterable[str]) -> list[metadata.Distribution]:
    """The installed packages that these modules and files of a build come from."""
    owners = metadata.packages_distributions()
    tops = {re.split(r"[./\\]", name, maxsplit=1)[0] for name in names}
    found = {owner for top in tops for owner in owners.get(top, ())}
    return sorted(map(metadata.distribution, found), key=lambda d: d.metadata["Name"].lower())


def texts(package: metadata.Distribution) -> list[tuple[str, str]]:
    """The licence files a package brings: name and content."""
    out = []
    for file in package.files or []:
        folder, _, name = str(file).replace("\\", "/").partition(".dist-info/")
        if name and "/" not in folder and _FILE.match(name) and Path(file.locate()).is_file():
            out.append((name.removeprefix("licenses/"), _read(Path(file.locate()))))
    return sorted(out)


def terms(package: metadata.Distribution) -> tuple[str, str]:
    """The licence by name, and where the package comes from."""
    about = package.metadata
    named = [c.split("::")[-1].strip() for c in about.get_all("Classifier") or [] if c.startswith("License ::")]
    short = about.get("License") or ""
    licence = about.get("License-Expression") or ", ".join(named) or (short if len(short) < 60 else "")
    links = dict(link.split(", ", 1) for link in about.get_all("Project-URL") or [] if ", " in link)
    links = {label.lower(): url for label, url in links.items()}
    home = next((links[k] for k in ("source", "source code", "repository", "github", "code", "homepage") if k in links),
                about.get("Home-page") or next(iter(links.values()), ""))
    return licence, home


def _python() -> tuple[str, str, str, list[tuple[str, str]]]:
    """Python itself, whose text also covers the libraries inside it."""
    library = Path(os.__file__).parent
    found = [p for p in (library.parent / "LICENSE.txt", library / "LICENSE.txt", library.parent / "LICENSE") if p.is_file()]
    return (f"Python {platform.python_version()}", "PSF-2.0", "https://www.python.org",
            [(p.name, _read(p)) for p in found[:1]])


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").strip("\n")


def collect(names: Iterable[str]) -> str:
    """The whole text, for a build made of these modules and files."""
    parts = [_python()]
    parts += [(f"{p.metadata['Name']} {p.version}", *terms(p), texts(p)) for p in packages(names)]
    parts += [(name, licence, home, [(path.name, _read(path))]) for name, licence, home, path in OTHERS]
    rule, out, seen = "=" * 78, [INTRO], {}
    for name, licence, home, files in parts:
        out.append("\n".join(["", rule, name, " · ".join(x for x in (licence, home) if x), rule, ""]))
        for title, text in files:
            # The long ones come with many packages, word for word.
            if text in seen:
                out.append(f"[{title}] {seen[text]}에 있는 글과 같습니다 (the same text as there)\n")
                continue
            seen[text] = f"{name}의 {title}"
            out.append(f"[{title}]\n\n{text}\n")
        if not files:
            out.append(f"{NO_TEXT}\n")
    return "\n".join(out)
