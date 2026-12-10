# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The GTK/VTE host starts and stops the shared Python core."""
import signal
import sys
from types import ModuleType, SimpleNamespace

import linux.host as host


class FakeTerminal:
    def __init__(self, *, error=None):
        self.error = error
        self.handlers = {}
        self.spawn = None

    def connect(self, name, callback):
        self.handlers[name] = callback

    def spawn_async(self, *args):
        self.spawn = args
        callback, user_data = args[-2:]
        callback(self, 1234 if self.error is None else -1, self.error, user_data)


class DelayedTerminal(FakeTerminal):
    def spawn_async(self, *args):
        self.spawn = args

    def finish_spawn(self, pid=1234):
        callback, user_data = self.spawn[-2:]
        callback(self, pid, None, user_data)


class FakeScheduler:
    def __init__(self):
        self.callbacks = []

    def call_later(self, delay, callback):
        self.callbacks.append((delay, callback))


def test_source_command_runs_the_checkout_core_without_a_shell(tmp_path):
    assert host.source_command(tmp_path) == [str(tmp_path / ".venv/bin/python"), str(tmp_path / "main.py")]


def test_core_process_spawns_the_given_command_in_a_vte_pty():
    terminal = FakeTerminal()
    exited = []
    core = host.CoreProcess(terminal, ["/usr/lib/agent-frolic/agent-frolic-core", "--selfcheck"],
                            on_exit=exited.append, on_error=lambda error: None)

    core.start()

    assert terminal.spawn[2] == ["/usr/lib/agent-frolic/agent-frolic-core", "--selfcheck"]
    assert terminal.spawn[0] == host.PTY_FLAGS_DEFAULT
    assert core.pid == 1234

    terminal.handlers["child-exited"](terminal, 0)
    assert exited == [0] and core.pid is None


def test_host_shutdown_terminates_core_then_waits_for_child_exit(monkeypatch):
    terminal = FakeTerminal()
    scheduler = FakeScheduler()
    signals = []
    exited = []
    monkeypatch.setattr(host.os, "kill", lambda pid, sig: signals.append((pid, sig)))
    core = host.CoreProcess(terminal, ["core"], on_exit=exited.append, on_error=lambda error: None,
                            schedule=scheduler.call_later)
    core.start()

    core.stop()

    assert signals == [(1234, signal.SIGTERM)]
    assert core.stopping and not exited
    assert scheduler.callbacks[0][0] == host.STOP_WAIT_S
    terminal.handlers["child-exited"](terminal, 0)
    assert exited == [0] and core.pid is None


def test_closing_while_spawn_is_pending_still_terminates_the_child(monkeypatch):
    terminal = DelayedTerminal()
    scheduler = FakeScheduler()
    signals = []
    monkeypatch.setattr(host.os, "kill", lambda pid, sig: signals.append((pid, sig)))
    core = host.CoreProcess(terminal, ["core"], on_exit=lambda status: None, on_error=lambda error: None,
                            schedule=scheduler.call_later)

    core.start()
    assert core.pending
    core.stop()
    terminal.finish_spawn()

    assert not core.pending
    assert signals == [(1234, signal.SIGTERM)]
    assert core.pid == 1234


def test_a_core_that_does_not_exit_is_killed_after_the_grace_period(monkeypatch):
    terminal = FakeTerminal()
    scheduler = FakeScheduler()
    signals = []
    monkeypatch.setattr(host.os, "kill", lambda pid, sig: signals.append((pid, sig)))
    core = host.CoreProcess(terminal, ["core"], on_exit=lambda status: None, on_error=lambda error: None,
                            schedule=scheduler.call_later)
    core.start()

    core.stop()
    scheduler.callbacks[0][1]()

    assert signals == [(1234, signal.SIGTERM), (1234, signal.SIGKILL)]


def test_spawn_failure_is_reported_without_claiming_a_child_started():
    failure = RuntimeError("could not spawn")
    terminal = FakeTerminal(error=failure)
    errors = []
    core = host.CoreProcess(terminal, ["core"], on_exit=lambda status: None, on_error=errors.append)

    core.start()

    assert errors == [failure] and core.pid is None


def test_gui_host_pastes_from_control_v_and_control_shift_v(monkeypatch):
    terminal = FakeTerminal()
    terminal.paste_count = 0
    terminal.set_scrollback_lines = lambda *_args: None
    terminal.set_audible_bell = lambda *_args: None
    terminal.paste_clipboard = lambda: setattr(terminal, "paste_count", terminal.paste_count + 1)

    class Window:
        def __init__(self, **_kwargs):
            pass

        def set_default_size(self, *_args):
            pass

        def add(self, _terminal):
            pass

        def connect(self, *_args):
            pass

        def show_all(self):
            pass

        def destroy(self):
            pass

    control, shift = 4, 1
    gtk = SimpleNamespace(
        init=lambda _args: None,
        Window=Window,
        main=lambda: None,
        main_quit=lambda: None,
        accelerator_get_default_mod_mask=lambda: control | shift,
    )
    gdk = SimpleNamespace(KEY_v=118, KEY_V=86,
                          ModifierType=SimpleNamespace(CONTROL_MASK=control, SHIFT_MASK=shift))
    vte = SimpleNamespace(Terminal=lambda: terminal,
                          PtyFlags=SimpleNamespace(DEFAULT=0))
    glib = SimpleNamespace(idle_add=lambda *_args: None, timeout_add=lambda *_args: None)
    gi = ModuleType("gi")
    required_versions = []
    gi.require_version = lambda *args: required_versions.append(args)
    repository = ModuleType("gi.repository")
    repository.GLib, repository.Gtk, repository.Gdk, repository.Vte = glib, gtk, gdk, vte
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)

    host.run(["core"])

    assert ("Gdk", "3.0") in required_versions
    handler = terminal.handlers.get("key-press-event")
    assert callable(handler)
    assert handler(terminal, SimpleNamespace(keyval=gdk.KEY_v, state=control)) is True
    assert handler(terminal, SimpleNamespace(keyval=gdk.KEY_V, state=control | shift)) is True
    assert handler(terminal, SimpleNamespace(keyval=ord("x"), state=control | shift)) is False
    assert terminal.paste_count == 2
