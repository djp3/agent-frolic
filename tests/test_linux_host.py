# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The GTK/VTE host starts and stops the shared Python core."""
import signal
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

import linux.host as host
import main
from board import Board
from linux_desktop import LinuxDesktop

ROOT = Path(__file__).resolve().parent.parent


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


def test_a_core_started_since_is_not_the_one_that_is_killed(monkeypatch):
    """The wait for the one before may still be running when the app was opened again."""
    terminal, scheduler, signals = FakeTerminal(), FakeScheduler(), []
    monkeypatch.setattr(host.os, "kill", lambda pid, sig: signals.append((pid, sig)))
    core = host.CoreProcess(terminal, ["core"], on_exit=lambda status: None, on_error=lambda error: None,
                            schedule=scheduler.call_later)
    core.start()
    core.stop()
    terminal.handlers["child-exited"](terminal, 0)
    core.start()
    core.pid = 5678                                            # the new one
    scheduler.callbacks[0][1]()
    assert signals == [(1234, signal.SIGTERM)] and not core.stopping
    core.stop()
    assert signals[1:] == [(5678, signal.SIGTERM)] and len(scheduler.callbacks) == 2


def test_spawn_failure_is_reported_without_claiming_a_child_started():
    failure = RuntimeError("could not spawn")
    terminal = FakeTerminal(error=failure)
    errors = []
    core = host.CoreProcess(terminal, ["core"], on_exit=lambda status: None, on_error=errors.append)

    core.start()

    assert errors == [failure] and core.pid is None


# ---- the window, with GTK stood in for (test_linux_window.py opens a real one) -----------

class Window:
    icon = None

    def __init__(self, application, title):
        self.title, self.handlers, self.presented, self.on_screen = title, {}, 0, False
        self.suspended = False                                 # what GTK says of it: nobody can see it

    def set_title(self, title):
        self.title = title

    def connect(self, name, callback):
        self.handlers[name] = callback

    def present(self):
        self.presented += 1
        self.on_screen = True

    def is_suspended(self):
        return self.suspended

    def get_frame_clock(self):
        assert self.on_screen                                  # a window that was never shown has none
        return SimpleNamespace(connect=self.connect)

    def set_visible(self, visible):
        self.on_screen = visible

    set_default_size = set_child = lambda self, *args: None

    @staticmethod
    def set_default_icon_name(name):
        Window.icon = name


class Controller:
    """Hears the keys, or the pointer, for the terminal it was added to."""

    def __init__(self):
        self.handlers, self.phase, self.state = {}, None, 0

    def connect(self, name, callback):
        self.handlers[name] = callback

    def set_propagation_phase(self, phase):
        self.phase = phase

    def get_current_event_state(self):
        return self.state


CONTROL, SHIFT, RETURN, BUTTON = 4, 1, 0xff0d, 256


@pytest.fixture
def opened(monkeypatch):
    """The window as host.run() opens it, up to the point where GTK takes over."""
    terminal = FakeTerminal()
    terminal.pasted, terminal.said, terminal.resets, terminal.name = 0, b"", 0, ""
    terminal.set_scrollback_lines = terminal.set_audible_bell = lambda *args: None
    terminal.paste_clipboard = lambda: setattr(terminal, "pasted", terminal.pasted + 1)
    terminal.feed = lambda data: setattr(terminal, "said", terminal.said + data)
    terminal.reset = lambda *args: setattr(terminal, "resets", terminal.resets + 1)
    terminal.get_window_title = lambda: terminal.name
    terminal.told = []
    terminal.feed_child = terminal.told.append
    terminal.asked = 0                                         # how often it asked to be painted
    terminal.queue_draw = lambda: setattr(terminal, "asked", terminal.asked + 1)
    keys, pointer = Controller(), Controller()
    heard = []
    terminal.add_controller = heard.append
    windows, order, quits, starts, timers = [], [], [], [], []

    def window(application, title):
        windows.append(Window(application, title))
        return windows[-1]

    class Application:
        def __init__(self, application_id, flags):
            order.append(("app", application_id, flags))

        def connect(self, name, callback):
            assert name == "activate"
            starts.append(lambda: callback(self))

        def run(self, args):
            starts[0]()
            return 0

        def quit(self):
            quits.append(True)

    gtk = SimpleNamespace(Application=Application, ApplicationWindow=window, Window=Window,
                          EventControllerKey=lambda: keys, EventControllerMotion=lambda: pointer,
                          PropagationPhase=SimpleNamespace(CAPTURE="before the terminal"),
                          accelerator_get_default_mod_mask=lambda: CONTROL | SHIFT)
    gio = SimpleNamespace(ApplicationFlags=SimpleNamespace(DEFAULT_FLAGS="one copy", NON_UNIQUE="any number"))
    gdk = SimpleNamespace(KEY_v=118, KEY_V=86, KEY_Return=RETURN, KEY_KP_Enter=0xff8d,
                          ModifierType=SimpleNamespace(CONTROL_MASK=CONTROL, SHIFT_MASK=SHIFT, BUTTON1_MASK=BUTTON,
                                                       BUTTON2_MASK=2 * BUTTON, BUTTON3_MASK=4 * BUTTON))
    vte = SimpleNamespace(Terminal=lambda: terminal, PtyFlags=SimpleNamespace(DEFAULT=0))
    glib = SimpleNamespace(idle_add=lambda callback: callback(), timeout_add=lambda wait, callback: timers.append((wait, callback)),
                           set_prgname=lambda name: order.append(("program", name)))
    gi, repository = ModuleType("gi"), ModuleType("gi.repository")
    gi.require_version = lambda *args: None
    repository.Gio, repository.GLib, repository.Gtk, repository.Gdk, repository.Vte = gio, glib, gtk, gdk, vte
    monkeypatch.setitem(sys.modules, "gi", gi)
    monkeypatch.setitem(sys.modules, "gi.repository", repository)
    monkeypatch.setenv("AGENT_FROLIC_VERSION", "9.9.9")
    assert host.run(["core"], Path("/logs/agent-frolic.log")) == 0
    signals = []
    monkeypatch.setattr(host.os, "kill", lambda pid, sig: signals.append(sig))
    (wait, look), = timers
    assert wait == host.LOOK_S * 1000
    assert heard == [keys, pointer] and keys.phase == "before the terminal"

    def suspend(now):
        windows[0].suspended = now
        windows[0].handlers["notify::suspended"](windows[0], None)

    def leave(held=0):
        pointer.state = held
        pointer.handlers["leave"](pointer)

    return SimpleNamespace(terminal=terminal, window=windows[0], windows=windows, order=order, quits=quits,
                           signals=signals, start=starts[0], look=look,
                           paints=lambda: windows[0].handlers["after-paint"](None),
                           suspend=suspend, leave=leave,
                           close=lambda: windows[0].handlers["close-request"](windows[0]),
                           press=lambda key, state=0: keys.handlers["key-pressed"](keys, key, 0, state),
                           ends=lambda status: terminal.handlers["child-exited"](terminal, status))


def test_control_v_and_control_shift_v_paste(opened):
    assert opened.press(118, CONTROL) is True and opened.press(86, CONTROL | SHIFT) is True
    assert opened.press(ord("x"), CONTROL | SHIFT) is False and opened.press(RETURN) is False
    assert opened.terminal.pasted == 2


def test_the_window_and_its_menu_entry_share_one_name(opened):
    """A dock ties a running window to its menu entry by the entry's file name (GNOME, Wayland)
    or its StartupWMClass (X11). The window's is made from the program's name, which must be
    set before GTK starts: it was this script's, host.py."""
    assert opened.order == [("program", host.APP_ID), ("app", host.APP_ID, "one copy")]
    entry, = (ROOT / "linux").glob("*.desktop")
    assert entry.name == f"{host.APP_ID}.desktop"
    fields = dict(line.split("=", 1) for line in entry.read_text().splitlines() if "=" in line)
    assert fields["StartupWMClass"] == host.APP_ID and fields["Icon"] == host.NAME == Window.icon


def test_the_board_is_told_when_the_pointer_leaves_the_window(opened):
    """It heard only of moves: the history of the pull request the pointer was last seen on came
    up over the board two seconds after the pointer had gone."""
    opened.leave(held=BUTTON)                                  # the pointer is still the board's
    assert opened.terminal.told == []
    opened.leave()
    assert opened.terminal.told == [host.POINTER_GONE]
    opened.ends(1 << 8)                                        # no board: nothing to tell
    opened.leave()
    assert len(opened.terminal.told) == 1


def test_the_board_is_told_when_gtk_says_nobody_can_see_its_window_and_when_it_is_back(opened):
    told = opened.terminal.told
    opened.suspend(True)
    assert told == [host.OUT_OF_SIGHT]
    opened.suspend(True)                                       # said once
    opened.suspend(False)
    assert told == [host.OUT_OF_SIGHT, host.IN_SIGHT]


def test_a_window_the_desktop_no_longer_paints_cannot_be_seen(opened):
    """Wholly behind others, or on another workspace: GTK does not always say so, so the window
    asks to be painted every few seconds, and was not."""
    told = opened.terminal.told
    for _ in range(3):
        assert opened.look() is True                           # it goes on looking
        opened.paints()
    assert told == [] and opened.terminal.asked == 3
    opened.look()                                              # this one asks, and nothing is painted
    assert told == []
    opened.look()
    opened.look()
    assert told == [host.OUT_OF_SIGHT]
    opened.paints()                                            # painted as it comes back: told at once,
    assert told == [host.OUT_OF_SIGHT, host.IN_SIGHT]          # not at the next look
    opened.look()
    assert len(told) == 2


def test_a_window_that_never_hears_of_being_painted_is_taken_to_be_seen(opened):
    for _ in range(4):
        opened.look()
    assert opened.terminal.told == []


def test_a_window_gtk_calls_suspended_cannot_be_seen_though_it_is_painted(opened):
    """Mint's window manager goes on having a minimized one painted."""
    opened.suspend(True)
    opened.look()
    opened.paints()
    opened.look()
    assert opened.terminal.told == [host.OUT_OF_SIGHT]


def test_a_board_started_out_of_sight_is_told_once_it_listens(opened):
    """It stopped while the window was minimized, and was started again: the new one was told
    nothing. It sets its title when it is up."""
    opened.suspend(True)
    opened.ends(1 << 8)
    opened.press(RETURN)
    opened.terminal.told.clear()
    opened.terminal.handlers["window-title-changed"](opened.terminal)
    assert opened.terminal.told == [host.OUT_OF_SIGHT]


def test_what_the_board_is_told_then_is_a_move_to_a_cell_where_it_shows_no_history():
    """As Textual reads it, and as the board takes a pointer there."""
    from textual import events
    from textual._xterm_parser import XTermParser
    move, = XTermParser().feed(host.POINTER_GONE.decode())
    assert isinstance(move, events.MouseMove) and (move.x, move.y, move.button) == (0, 0, 0)
    assert Board.under(SimpleNamespace(), 0, 0) is None


def test_the_windows_title_is_the_boards_as_on_the_mac(opened):
    assert opened.window.title == "agent-frolic"
    opened.terminal.name = "🐓 agent-frolic v9.9.9 🔨"
    opened.terminal.handlers["window-title-changed"](opened.terminal)
    assert opened.window.title == "🐓 agent-frolic v9.9.9 🔨"
    opened.terminal.name = ""                                  # handed back, as the board ends
    opened.terminal.handlers["window-title-changed"](opened.terminal)
    assert opened.window.title == "agent-frolic"


def test_the_window_closes_when_the_board_is_quit(opened):
    opened.ends(0)
    assert opened.quits == [True] and opened.terminal.said == b""


@pytest.mark.parametrize("status, how", [(1 << 8, "exited with code 1"), (signal.SIGSEGV, "was ended by signal 11")])
def test_a_board_that_stopped_on_its_own_says_so_and_return_starts_it_again(opened, status, how):
    """The window closed with it, and nothing said why."""
    opened.terminal.spawn = None
    opened.ends(status)
    said = opened.terminal.said.decode()
    assert how in said and "details: /logs/agent-frolic.log" in said and "return starts the board again" in said
    assert opened.quits == [] and opened.terminal.spawn is None
    assert opened.press(RETURN) is True
    assert opened.terminal.spawn[2] == ["core"] and opened.terminal.resets == 1         # started, on a clean screen
    assert opened.press(RETURN) is False                                                # the board's own key again
    opened.ends(0)
    assert opened.quits == [True]


def test_a_window_with_a_stopped_board_can_be_closed(opened):
    opened.ends(1 << 8)
    opened.close()
    assert opened.quits == [True]


def test_the_window_goes_as_it_is_closed_and_the_board_has_the_time_it_takes_to_end(opened):
    """It had two seconds, and gives its background jobs three alone, after its tunnel is closed:
    made to end before that, it could leave the tunnel open."""
    assert opened.window.on_screen
    opened.close()
    assert not opened.window.on_screen and opened.signals == [signal.SIGTERM] and opened.quits == []
    opened.ends(0)
    assert opened.quits == [True]
    assert host.STOP_WAIT_S >= main.QUIT_GRACE_S + 5


def test_starting_the_app_again_brings_its_window_forward(opened):
    """A second copy ran beside the first, and each saved the list of repositories whole from its
    own memory: one undid what the other had done."""
    opened.terminal.spawn = None
    opened.start()
    assert len(opened.windows) == 1 and opened.terminal.spawn is None
    assert opened.window.presented == 2                        # once as it opened, and again now


def test_the_app_started_while_its_window_is_closing_opens_again_once_the_board_has_ended(opened):
    """The start finds the copy that is ending. It would end with it, and nothing would open."""
    opened.close()
    opened.terminal.spawn = None
    opened.start()
    assert opened.signals == [signal.SIGTERM] and opened.terminal.spawn is None and opened.quits == []
    opened.ends(0)
    assert opened.quits == [] and opened.terminal.spawn[2] == ["core"] and opened.window.on_screen
    opened.close()                                             # and that one closes as any other
    opened.ends(0)
    assert opened.signals == [signal.SIGTERM] * 2 and opened.quits == [True]


def test_a_window_from_a_checkout_is_one_of_its_own(monkeypatch):
    """Trying a change would bring the installed app forward instead."""
    ran = []
    monkeypatch.setattr(host, "run", lambda command, log, one_copy: ran.append((command, log, one_copy)) or 0)
    assert host.main([]) == 0 and host.main(["/usr/lib/agent-frolic/core"]) == 0
    assert [(command, one_copy) for command, _, one_copy in ran] == [
        (host.source_command(), False), (["/usr/lib/agent-frolic/core"], True)]
    assert ran[0][1] == ROOT / "logs" / "agent-frolic.log"


def test_the_log_it_names_is_the_one_the_core_keeps(tmp_path, monkeypatch):
    """The window runs under another Python and cannot ask the core's modules."""
    monkeypatch.setenv("HOME", str(tmp_path))
    for state in (None, str(tmp_path / "state"), "not/absolute"):
        environ = {} if state is None else {"XDG_STATE_HOME": state}
        monkeypatch.delenv("XDG_STATE_HOME", raising=False)
        for name, value in environ.items():
            monkeypatch.setenv(name, value)
        assert host.log_path(environ, tmp_path, None) == LinuxDesktop().app_log_dir("agent-frolic") / "agent-frolic.log"
    assert host.log_path({}, tmp_path, tmp_path / "checkout") == tmp_path / "checkout" / "logs" / "agent-frolic.log"
