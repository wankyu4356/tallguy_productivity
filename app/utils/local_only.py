"""Only this app's own pages may tell it what to do.

The app is a web server on this PC, so any website open in the browser can
address it too. A page elsewhere cannot read the answers, but it can make the
browser send a form: a file upload that replaces the device key, or a run
that costs money. Two checks close that:

* a request that changes something must come from a page of this app. Browsers
  name the sending page in Origin, and it has to be the address the request
  went to. Programs on this PC (the tray, scripts) send no Origin and pass.
* the app answers only to its own name: localhost or a bare IP address. A
  website can point a domain it owns at 127.0.0.1 (DNS rebinding), and its
  page would then count as "the same address".
"""
from __future__ import annotations

import ipaddress
import json

from app.utils.logging import get_logger

logger = get_logger(__name__)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOCAL_NAMES = {"localhost"}
MESSAGE = "다른 웹사이트에서 보낸 요청이라 막았어요. 이 앱의 화면에서 다시 해 주세요."


def host_name(host: str) -> str:
    """'localhost:8000' → 'localhost', '[::1]:8000' → '::1'."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[1:].partition("]")[0]
    return host.rpartition(":")[0] if host.count(":") == 1 else host


def is_own_name(host: str) -> bool:
    name = host_name(host)
    if name in LOCAL_NAMES:
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def comes_from(origin: str, host: str) -> bool:
    """Whether `origin` is a page served at `host`. "null" (a sandboxed frame,
    a local file) never is."""
    scheme, sep, rest = origin.strip().lower().partition("://")
    return bool(sep) and scheme in ("http", "https") and rest == host.strip().lower()


class LocalOnly:
    """ASGI middleware applying both checks before any route sees the request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        values: dict[bytes, list[str]] = {b"host": [], b"origin": []}
        for name, value in scope["headers"]:
            if name in values:
                values[name].append(value.decode("latin-1"))
        host = values[b"host"][0] if values[b"host"] else ""
        method = scope.get("method", "GET")
        changes = scope["type"] == "websocket" or method not in SAFE_METHODS

        # No Host at all is an HTTP/1.0 program on this PC, not a browser.
        if host and not is_own_name(host):
            return await self._refuse(scope, receive, send, f"Host {host[:80]}")
        if changes and any(not comes_from(o, host) for o in values[b"origin"]):
            return await self._refuse(scope, receive, send, f"Origin {values[b'origin'][0][:80]}")
        return await self.app(scope, receive, send)

    async def _refuse(self, scope, receive, send, why: str) -> None:
        logger.warning(f"다른 웹사이트의 요청을 막음 | {scope.get('method', '')} {scope['path']} | {why}")
        if scope["type"] == "websocket":
            await receive()
            await send({"type": "websocket.close", "code": 1008})
            return
        body = json.dumps({"ok": False, "status": "error", "message": MESSAGE},
                          ensure_ascii=False).encode("utf-8")
        await send({"type": "http.response.start", "status": 403, "headers": [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode("ascii"))]})
        await send({"type": "http.response.body", "body": body})
