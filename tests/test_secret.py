"""Secret storage: DPAPI on Windows, the system keyring elsewhere."""
from __future__ import annotations

import os
import sys
import types

import pytest

from blunderprint import secret


@pytest.mark.skipif(os.name != "nt", reason="DPAPI is Windows only")
def test_dpapi_round_trip():
    token = secret.protect("sk-test-123")
    assert "sk-test-123" not in token
    assert secret.unprotect(token) == "sk-test-123"


class FakeKeyring(types.ModuleType):
    def __init__(self):
        super().__init__("keyring")
        self.store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, name: str, value: str) -> None:
        self.store[(service, name)] = value

    def get_password(self, service: str, name: str) -> str | None:
        return self.store.get((service, name))


@pytest.fixture
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> FakeKeyring:
    kr = FakeKeyring()
    monkeypatch.setitem(sys.modules, "keyring", kr)
    monkeypatch.setattr(secret.os, "name", "posix")
    return kr


def test_keyring_round_trip(fake_keyring: FakeKeyring):
    token = secret.protect("lip_token")
    assert token.startswith("keyring:") and "lip_token" not in token
    assert list(fake_keyring.store.values()) == ["lip_token"]
    assert secret.unprotect(token) == "lip_token"


def test_keyring_entry_removed_outside_the_app(fake_keyring: FakeKeyring):
    token = secret.protect("x")
    fake_keyring.store.clear()
    with pytest.raises(RuntimeError, match="no longer"):
        secret.unprotect(token)


def test_windows_secret_on_another_system(fake_keyring: FakeKeyring):
    with pytest.raises(RuntimeError, match="Windows"):
        secret.unprotect("AQAAANCMnd8BFdERjHoAwE/Cl+sBAAAA")
