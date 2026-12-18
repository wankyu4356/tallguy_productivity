"""thebell's device key file (ejqpffhrmdls.tbl), as uploaded on the setup page.

thebell's security program keeps this PC's registration in that file and hands
its contents to the login page (see the notes above CERT_AGENT_BASE in
app/services/crawler.py). The file holds a single token — the program mints
"YYYYMMDDhhnnss" + 7 random digits + "C" — so anything bigger, binary or
oddly shaped is almost certainly the wrong file and is refused here rather
than discovered at the next login.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

FILE_NAME = "ejqpffhrmdls.tbl"
MAX_BYTES = 1024

_MINTED = re.compile(r"^(\d{14})\d{7}C$")
_PLAUSIBLE = re.compile(r"^[0-9A-Za-z]{8,64}$")


@dataclass
class DeviceKey:
    key: str
    issued: datetime | None      # from the key itself, when it has the usual shape
    usual_shape: bool


def parse(data: bytes) -> DeviceKey:
    """The key in an uploaded file. Raises ValueError with a message for people."""
    if not data or not data.strip():
        raise ValueError("빈 파일이에요. 더벨 보안프로그램 폴더의 " + FILE_NAME + " 파일을 올려 주세요.")
    if len(data) > MAX_BYTES:
        raise ValueError("기기 인증 파일이 아니에요 (파일이 너무 커요). " + FILE_NAME + " 파일을 올려 주세요.")
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("기기 인증 파일이 아니에요 (글자가 아닌 내용이 들어 있어요).") from None
    key = text.strip()
    if not _PLAUSIBLE.match(key):
        raise ValueError("기기 인증 파일 형식이 아니에요. 영문·숫자로 된 인증키 한 줄이어야 해요.")
    issued = None
    m = _MINTED.match(key)
    if m:
        try:
            issued = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
        except ValueError:
            issued = None
    return DeviceKey(key=key, issued=issued, usual_shape=bool(m))


def describe(key: str) -> dict:
    """What the setup page may show about a stored key — never the key itself."""
    key = (key or "").strip()
    if not key:
        return {"set": False, "masked": "", "issued": None, "usual_shape": False}
    try:
        info = parse(key.encode("ascii", "replace"))
    except ValueError:
        info = DeviceKey(key=key, issued=None, usual_shape=False)
    return {
        "set": True,
        "masked": mask(key),
        "issued": info.issued.strftime("%Y-%m-%d") if info.issued else None,
        "usual_shape": info.usual_shape,
    }


def mask(key: str) -> str:
    key = (key or "").strip()
    if len(key) <= 6:
        return "•" * len(key)
    return key[:4] + "•" * (len(key) - 6) + key[-2:]
