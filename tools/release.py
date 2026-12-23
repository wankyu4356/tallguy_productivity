#!/usr/bin/env python3
"""Publish the installer in dist/ as the release of the version in
app/version.py, unless that version is out already.

Comes after .github/workflows/windows.yml, which has built the file and tried
it out. Needs the gh command and a token that may write releases.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.utils import updater  # noqa: E402
from app.version import CHANGES, VERSION  # noqa: E402

TAG = f"v{VERSION}"
# Anyone can read the page. It speaks of 뉴스클리핑 and leaves the newspaper out.
TITLE = f"뉴스클리핑 {VERSION}"
SETUP = ROOT / "dist" / f"NewsClipping_Setup_{VERSION}.exe"


def notes(commit: str) -> str:
    """The app shows the lines that begin with a dash (updater._notes), so
    everything else is written without one."""
    return "\n".join([
        *(f"- {line}" for line in CHANGES), "",
        f"**설치**: 아래 `{SETUP.name}`를 받아 더블클릭하세요. 설치할 폴더를 고를 수 있고 관리자 권한은 필요 없어요. "
        "\"Windows의 PC 보호\" 창이 뜨면 **추가 정보 → 실행**을 누르세요.", "",
        "**이미 설치했다면**: 앱의 설정 → 업데이트에서 받을 수 있어요.", "",
        f"빌드한 커밋: {commit}"])


def gh(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True, cwd=ROOT)


def files() -> list[str]:
    """What goes on the page. 1.0.0 and 1.0.1 know the installer by its earlier
    name only, so the first release under the new one has it under both. From
    there they find the rest."""
    if "NewsClipping_Setup_" in gh("api", "repos/{owner}/{repo}/releases", "--jq", ".[].assets[].name").stdout:
        return [str(SETUP)]
    earlier = SETUP.with_name(f"TheBellNewsClipper_Setup_{VERSION}.exe")
    shutil.copyfile(SETUP, earlier)
    return [str(SETUP), f"{earlier}#이미 설치된 1.0.0과 1.0.1이 업데이트할 때 받는 파일"]


def main() -> int:
    assert updater.INSTALLER.fullmatch(SETUP.name), SETUP.name
    there = gh("release", "view", TAG, "--json", "isDraft", "--jq", ".isDraft")
    if there.returncode == 0 and there.stdout.strip() == "false":
        print(f"{TAG} is out already: nothing to publish")
        return 0
    if there.returncode == 0:
        print(f"There is an unpublished draft of {TAG}, perhaps from a run that was cut off. "
              "Publish or delete it on the release page, then run this again.")
        return 1
    if not SETUP.is_file():
        print(f"{SETUP} is missing")
        return 1
    commit = os.environ.get("GITHUB_SHA") or subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    r = gh("release", "create", TAG, *files(), "--title", TITLE, "--notes", notes(commit), "--target", commit)
    print((r.stdout + r.stderr).strip())
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
