import threading

import pytest

from dgutbot.agent import hotkey


class FakeHotkey:
    def __init__(self, available: bool = True) -> None:
        self.available = available
        self.trigger = threading.Event()
        self.calls: list[tuple[str, int]] = []

    def register(self) -> bool:
        self.calls.append(("register", threading.get_ident()))
        return self.available

    def pressed(self) -> bool:
        return self.trigger.is_set()

    def unregister(self) -> None:
        self.calls.append(("unregister", threading.get_ident()))


def test_exit_hotkey_triggers_stop_and_unregisters_on_owner_thread(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHotkey()
    monkeypatch.setattr(hotkey, "_create_hotkey", lambda: fake)
    stop = threading.Event()
    with hotkey.exit_hotkey(stop) as registered:
        assert registered
        fake.trigger.set()
        assert stop.wait(2)
    assert [name for name, _ in fake.calls] == ["register", "unregister"]
    assert fake.calls[0][1] == fake.calls[1][1] != threading.get_ident()


def test_exit_hotkey_unregisters_on_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHotkey()
    monkeypatch.setattr(hotkey, "_create_hotkey", lambda: fake)
    stop = threading.Event()
    with pytest.raises(ValueError):
        with hotkey.exit_hotkey(stop) as registered:
            assert registered
            raise ValueError("test")
    assert not stop.is_set()
    assert [name for name, _ in fake.calls] == ["register", "unregister"]


def test_exit_hotkey_conflict_and_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHotkey(available=False)
    monkeypatch.setattr(hotkey, "_create_hotkey", lambda: fake)
    stop = threading.Event()
    with hotkey.exit_hotkey(stop) as registered:
        assert not registered
    assert [name for name, _ in fake.calls] == ["register"]
    monkeypatch.setattr(hotkey, "_create_hotkey", lambda: None)
    with hotkey.exit_hotkey(stop) as registered:
        assert not registered
    assert not stop.is_set()


def test_exit_hotkey_unavailable_api(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable() -> None:
        raise OSError("unavailable")

    monkeypatch.setattr(hotkey, "_create_hotkey", unavailable)
    with hotkey.exit_hotkey(threading.Event()) as registered:
        assert not registered
