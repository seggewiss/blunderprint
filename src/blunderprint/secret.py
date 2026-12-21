"""Keep secrets (the Anthropic API key, the Lichess token) out of the database in plain text.

Windows: encrypted with DPAPI, so only this Windows user on this PC can read them back; the database stores the
ciphertext. Other systems: the secret goes into the system keyring (Keychain, Secret Service, KWallet) through the
optional `keyring` package, and the database stores only a reference to it. The phone passes its Android keystore
to `use_store`, and the secrets go there.
"""
from __future__ import annotations

import base64
import ctypes
import os
import uuid
from typing import Any

# Unchanged since the app was called Chess Trainer: secrets saved by earlier versions must still decrypt.
_ENTROPY = b"ChessTrainer AI coach"
_UI_FORBIDDEN = 0x1
_KEYRING_SERVICE = "Blunderprint"
_KEYRING_PREFIX = "keyring:"
_store: Any = None  # the phone's keystore, once use_store was called


def _api():
    import ctypes.wintypes as wt

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.c_void_p)]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    sig = [ctypes.POINTER(_Blob), wt.LPCWSTR, ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, wt.DWORD,
           ctypes.POINTER(_Blob)]
    crypt32.CryptProtectData.argtypes = sig
    crypt32.CryptProtectData.restype = wt.BOOL
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p] + sig[2:]
    crypt32.CryptUnprotectData.restype = wt.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32, _Blob


def _run(func_name: str, data: bytes, description: str | None) -> bytes:
    crypt32, kernel32, blob = _api()
    src = ctypes.create_string_buffer(data, len(data))
    ent = ctypes.create_string_buffer(_ENTROPY, len(_ENTROPY))
    blob_in = blob(len(data), ctypes.cast(src, ctypes.c_void_p))
    blob_ent = blob(len(_ENTROPY), ctypes.cast(ent, ctypes.c_void_p))
    blob_out = blob()
    func = getattr(crypt32, func_name)
    ok = func(ctypes.byref(blob_in), description, ctypes.byref(blob_ent), None, None, _UI_FORBIDDEN,
              ctypes.byref(blob_out))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())  # type: ignore[attr-defined]
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _keyring():
    try:
        import keyring
    except ImportError as e:
        raise RuntimeError("Saving secrets needs the 'keyring' package on this system: pip install keyring") from e
    return keyring


def use_store(store: Any) -> None:
    """Secrets go to `store` from now on: an object with keyring's set_password(service, name, text) and
    get_password(service, name). The phone passes its Android keystore."""
    global _store
    _store = store


def protect(text: str) -> str:
    if _store is not None:
        ref = uuid.uuid4().hex
        _store.set_password(_KEYRING_SERVICE, ref, text)
        return _KEYRING_PREFIX + ref
    if os.name == "nt":
        return base64.b64encode(_run("CryptProtectData", text.encode("utf-8"), "Blunderprint")).decode("ascii")
    ref = uuid.uuid4().hex
    _keyring().set_password(_KEYRING_SERVICE, ref, text)
    return _KEYRING_PREFIX + ref


def unprotect(token: str) -> str:
    if token.startswith(_KEYRING_PREFIX):
        store = _store if _store is not None else _keyring()
        value = store.get_password(_KEYRING_SERVICE, token[len(_KEYRING_PREFIX):])
        if value is None:
            raise RuntimeError("The secret is no longer in the system keyring.")
        return value
    if os.name != "nt":
        raise RuntimeError("This secret was encrypted on Windows and can't be read on this system.")
    return _run("CryptUnprotectData", base64.b64decode(token), None).decode("utf-8")
