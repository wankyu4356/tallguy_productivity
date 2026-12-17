"""Secrets in the Windows Credential Manager instead of a plain-text .env.

An unattended PC keeps the thebell password and API key on disk around the
clock; the credential store ties them to the Windows account. On other
systems (and whenever the store fails) everything falls back to .env, so
nothing here can lose a value: `store()` reports success only after reading
the value back.
"""
from __future__ import annotations

import sys

TARGET_PREFIX = "TheBellNewsClipper/"
_CRED_TYPE_GENERIC = 1
_CRED_PERSIST_LOCAL_MACHINE = 2


def available() -> bool:
    return sys.platform == "win32"


if available():
    import ctypes
    from ctypes import wintypes

    class _CREDENTIAL(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
        ]

    _advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    _advapi.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  ctypes.POINTER(ctypes.POINTER(_CREDENTIAL))]
    _advapi.CredReadW.restype = wintypes.BOOL
    _advapi.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIAL), wintypes.DWORD]
    _advapi.CredWriteW.restype = wintypes.BOOL
    _advapi.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    _advapi.CredDeleteW.restype = wintypes.BOOL
    _advapi.CredFree.argtypes = [ctypes.c_void_p]


def get(name: str) -> str:
    """The stored value, or "" when there is none (or no store)."""
    if not available():
        return ""
    try:
        ptr = ctypes.POINTER(_CREDENTIAL)()
        if not _advapi.CredReadW(TARGET_PREFIX + name, _CRED_TYPE_GENERIC, 0, ctypes.byref(ptr)):
            return ""
        try:
            cred = ptr.contents
            raw = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
            return raw.decode("utf-16-le")
        finally:
            _advapi.CredFree(ptr)
    except Exception:
        return ""


def store(name: str, value: str) -> bool:
    """Save and verify. True only if the value reads back identical."""
    if not available() or not value:
        return False
    try:
        blob = value.encode("utf-16-le")
        buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        cred = _CREDENTIAL()
        cred.Type = _CRED_TYPE_GENERIC
        cred.TargetName = TARGET_PREFIX + name
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte))
        cred.Persist = _CRED_PERSIST_LOCAL_MACHINE
        cred.UserName = "TheBellNewsClipper"
        if not _advapi.CredWriteW(ctypes.byref(cred), 0):
            return False
        return get(name) == value
    except Exception:
        return False


def delete(name: str) -> bool:
    if not available():
        return False
    try:
        return bool(_advapi.CredDeleteW(TARGET_PREFIX + name, _CRED_TYPE_GENERIC, 0))
    except Exception:
        return False
