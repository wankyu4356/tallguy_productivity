#!/usr/bin/env python3
"""Publish the installer in dist/ as the release of the version in
app/version.py, unless that version is out already.

Comes after .github/workflows/windows.yml, which has built the file and tried
it out. Needs the gh command and a token that may write releases.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.utils import updater  # noqa: E402
from app.version import CHANGES, VERSION  # noqa: E402

TAG = f"v{VERSION}"
SETUP = ROOT / "dist" / f"TheBellNewsClipper_Setup_{VERSION}.exe"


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
    create = ["release", "create", TAG, str(SETUP), "--title", f"더벨 News Clipper {VERSION}", "--notes", notes(commit)]
    r = gh(*create, "--target", commit)
    if r.returncode != 0:
        # The token of a workflow may not put a tag on a commit whose workflow
        # files differ from the default branch's. The tag then goes there, and
        # the notes say what was built.
        print(f"not on the commit itself: {r.stderr.strip()}")
        r = gh(*create)
    print((r.stdout + r.stderr).strip())
    return r.returncode


if __name__ == "__main__":
    raise SystemExit(main())
