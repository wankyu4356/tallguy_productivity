"""thebell's device key file (ejqpffhrmdls.tbl), as uploaded on the setup page.

thebell's security program keeps this PC's registration in that file and hands
its contents to the login page (see the notes above CERT_AGENT_BASE in
app/services/crawler.py). The program mints "YYYYMMDDhhnnss" + 7 random
digits + "C" and saves it as Chr(1) + key with no line break (Write(F, #1 +
key) in thebellCert.exe); /GETCERTKEY then streams the file back byte for
byte, so the login page receives that leading Chr(1) too.

So the key is checked without the mark, but what gets stored and replayed is
the file as the program would serve it. Anything bigger, binary or oddly
shaped is almost certainly the wrong file and is refused here rather than
discovered at the next login.

Stored form: the served text percent-encoded ("%01" + key for a file the
program wrote), which keeps .env and the credential store printable. A plain
key — the only form older versions stored — reads back unchanged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote, unquote

FILE_NAME = "ejqpffhrmdls.tbl"
MAX_BYTES = 1024
MARK = "\x01"          # what thebellCert.exe writes before the key

_MINTED = re.compile(r"^(\d{14})\d{7}C$")
_PLAUSIBLE = re.compile(r"^[0-9A-Za-z]{8,64}$")


@dataclass
class DeviceKey:
    key: str
    issued: datetime | None      # from the key itself, when it has the usual shape
    usual_shape: bool
    served: str = ""             # the file as the program serves it (key with its mark)
    marked: bool = False         # starts with the program's Chr(1)

    @property
    def stored(self) -> str:
        """What goes into THEBELL_DEVICE_KEY."""
        return quote(self.served or self.key, safe="")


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
    marked = text.startswith(MARK)
    key = (text[len(MARK):] if marked else text).strip()
    if not _PLAUSIBLE.match(key):
        raise ValueError("기기 인증 파일 형식이 아니에요. 영문·숫자로 된 인증키 한 줄이어야 해요.")
    issued = None
    m = _MINTED.match(key)
    if m:
        try:
            issued = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
        except ValueError:
            issued = None
    return DeviceKey(key=key, issued=issued, usual_shape=bool(m), served=text, marked=marked)


def served(stored: str) -> str:
    """The reply the security program would give /GETCERTKEY for this key's file."""
    return unquote((stored or "").strip())


def key_of(stored: str) -> str:
    """The bare key in a stored value (no mark, no whitespace)."""
    text = served(stored)
    return (text[len(MARK):] if text.startswith(MARK) else text).strip()


def describe(stored: str) -> dict:
    """What the setup page may show about a stored key — never the key itself."""
    key = key_of(stored)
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
