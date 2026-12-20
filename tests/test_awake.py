"""Settings › Screen lock: the power request that keeps the screen on while the app is open."""
from __future__ import annotations

import os

import pytest

from blunderprint import awake


def test_hold_sets_display_and_system_until_released(power):
    r = awake.request()
    assert r.hold() and r.held and r.error is None
    assert power.kinds == {awake.DISPLAY, awake.SYSTEM}
    assert power.reason == "Blunderprint is open"
    assert r.hold() and power.created == 1  # held already: no second request
    r.release()
    assert not r.held and power.kinds == set() and power.open == set()
    r.release()  # nothing held: nothing happens


def test_follow_the_box(power):
    r = awake.request()
    assert r.follow(True) and power.kinds
    assert not r.follow(False) and not power.kinds and not power.open
    assert r.follow(True) and power.created == 2


@pytest.mark.parametrize("refuse", ["create", "set"])
def test_refused_request_keeps_the_error_and_holds_nothing(power, refuse: str):
    power.refuse = refuse
    r = awake.request()
    assert not r.hold() and not r.held
    assert r.error == 5
    assert power.kinds == set() and power.open == set()  # a half-set request is taken back
    power.refuse = None
    assert r.hold() and r.error is None  # ticking the box again tries again
    r.follow(False)
    assert r.error is None


def test_nothing_is_held_on_other_systems(power, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(awake, "supported", lambda: False)
    r = awake.request()
    assert not r.hold() and r.error is None and power.created == 0


@pytest.mark.skipif(os.name != "nt", reason="power requests are Windows only")
def test_windows_power_request_round_trip():
    r = awake.KeepAwake()  # the real kernel32 calls, held for a moment
    assert r.hold(), f"Windows error {r.error}"
    r.release()
    assert not r.held
