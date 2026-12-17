# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Linux app's window: GTK around a VTE terminal, with the board (the shared Python core)
running in it. It is the counterpart of macos/Sources, and does what that does: the window's
title is the board's, the window closes when the board is quit, and a board that stopped on its
own says so, where its log is, and how to start it again.

It runs under the system's python3, which GTK's and VTE's bindings are made for, and so imports
nothing of agent-frolic's: the core is another program, in a Python of its own."""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

# The app's one name. Its desktop entry is the file of this name (GNOME and Wayland look for
# it), and says it as its StartupWMClass, which docks on X11 match with the window's class.
APP_ID = "net.djp3.agent-frolic"
NAME = "agent-frolic"
# How long a board that was asked to end may take before it is made to. It closes its tunnel,
# over the network, and then gives its background jobs main.QUIT_GRACE_S. Cut short, it could
# leave the tunnel open at ngrok, which lets an account have one, and the next start would fail.
STOP_WAIT_S = 10.0
# A move of the pointer to the first cell of the screen, with no button held, as a terminal
# tells a program that asked for the pointer's moves.
POINTER_GONE = b"\x1b[<35;1;1M"
# F34 and F35, which no keyboard has, as a terminal sends them: nobody can see the window, and it can
# be seen again (main.OUT_OF_SIGHT, main.IN_SIGHT). The board draws nothing in between.
OUT_OF_SIGHT, IN_SIGHT = b"\x1b[57397u", b"\x1b[57398u"
# How often the window asks to be painted, to find out whether it still is (run, look).
LOOK_S = 5
PTY_FLAGS_DEFAULT = 0


def source_command(root: Path | None = None) -> list[str]:
    root = Path(root) if root is not None else Path(__file__).resolve().parent.parent
    return [str(root / ".venv/bin/python"), str(root / "main.py")]


def _schedule(delay: float, callback) -> None:
    from gi.repository import GLib

    GLib.timeout_add(round(delay * 1000), callback)


class CoreProcess:
    """Own the VTE child lifecycle and report its exit to the window."""

    def __init__(self, terminal, command: list[str], *, on_exit, on_error,
                 schedule=_schedule, pty_flags=PTY_FLAGS_DEFAULT):
        self.terminal = terminal
        self.command = list(command)
        self.on_exit = on_exit
        self.on_error = on_error
        self.schedule = schedule
        self.pty_flags = pty_flags
        self.pid: int | None = None
        self.pending = False
        self.stopping = False
        self._stop_scheduled = False
        self.terminal.connect("child-exited", self._child_exited)

    def start(self) -> None:
        """Start the core, or start it again after it has ended."""
        self.pending, self.stopping, self._stop_scheduled = True, False, False
        self.terminal.spawn_async(
            self.pty_flags, None, self.command, None, 0, None, None, -1, None,
            self._spawned, None,
        )

    def _spawned(self, _terminal, pid: int, error, _data) -> None:
        self.pending = False
        if error is not None:
            self.on_error(error)
            return
        self.pid = pid
        if self.stopping:
            self._terminate()

    def _child_exited(self, _terminal, status: int) -> None:
        self.pid = None
        self.on_exit(status)

    def stop(self) -> None:
        self.stopping = True
        if self.pid is not None:
            self._terminate()

    def _terminate(self) -> None:
        if self.pid is None:
            return
        try:
            os.kill(self.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        if not self._stop_scheduled:
            self._stop_scheduled = True
            asked = self.pid
            self.schedule(STOP_WAIT_S, lambda: self._kill_if_running(asked))

    def _kill_if_running(self, asked: int) -> bool:
        """End the core that was asked to stop and has not: not one started since."""
        if self.pid == asked:
            try:
                os.kill(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return False


def _paste_key(terminal, key: int, state, Gtk, Gdk) -> bool:
    if key not in (Gdk.KEY_v, Gdk.KEY_V):
        return False
    modifiers = state & Gtk.accelerator_get_default_mod_mask()
    control = Gdk.ModifierType.CONTROL_MASK
    shift = Gdk.ModifierType.SHIFT_MASK
    if modifiers not in (control, control | shift):
        return False
    terminal.paste_clipboard()
    return True


def log_path(environ, home: Path, checkout: Path | None) -> Path:
    """Where the core keeps its log, for the line that says it stopped: as apppaths.py has it."""
    if checkout is not None:
        return checkout / "logs" / "agent-frolic.log"
    state = environ.get("XDG_STATE_HOME", "")
    return (Path(state) if os.path.isabs(state) else home / ".local" / "state") / NAME / "agent-frolic.log"


def stopped_text(status: int, log: Path) -> bytes:
    """What the terminal says once the core has ended on its own. `status` is as the system
    gives it: an exit code, or the signal that ended it."""
    code = os.waitstatus_to_exitcode(status)
    how = f"exited with code {code}" if code >= 0 else f"was ended by signal {-code}"
    return (f"\r\n\x1b[31m  agent-frolic-core {how}\x1b[0m\r\n  details: {log}\r\n"
            "  return starts the board again.\r\n").encode()


def _version() -> str:
    for version_file in (Path(__file__).resolve().parent / "VERSION",
                         Path(__file__).resolve().parent.parent / "VERSION"):
        try:
            return version_file.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return "0.0.0"


def _show_error(Gtk, parent, error, then) -> None:
    """Say that the board could not start, and do `then` once that has been read."""
    dialog = Gtk.AlertDialog()
    dialog.set_message("agent-frolic could not start")
    dialog.set_detail(str(error))
    dialog.choose(parent, None, lambda _dialog, _result: then())


def run(command: list[str], log: Path, one_copy: bool = True) -> int:
    """Open the window and stay until it is closed. With `one_copy`, only one of them runs: a
    second start finds the first, has it come forward, and ends. Two would each save the whole
    list of repositories from their own memory, and the one would undo what the other did."""
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Gdk", "4.0")
    gi.require_version("Vte", "3.91")                  # VTE's name for itself with GTK 4; 2.91 is with GTK 3
    from gi.repository import Gio, GLib

    # Before Gtk loads: the window's name is made from the program's, which is otherwise this
    # script's file name, and no dock could tie that to the menu entry.
    GLib.set_prgname(APP_ID)
    from gi.repository import Gdk, Gtk, Vte

    os.environ.setdefault("AGENT_FROLIC_VERSION", _version())
    flags = Gio.ApplicationFlags.DEFAULT_FLAGS if one_copy else Gio.ApplicationFlags.NON_UNIQUE
    app = Gtk.Application(application_id=APP_ID, flags=flags)
    window = terminal = core = None
    closing = again = stopped = False
    painted = None                                     # whether it was since the last look; None before it ever was
    shown = True                                       # and what the last look made of that
    told = True                                        # what the board was last told: it can be seen

    def activate(_app):
        """The app was started: for the first time, or again while it runs."""
        nonlocal again
        if window is None:
            open_window()
        elif closing:
            again = True                               # its board is still ending: it opens again after that
        else:
            window.present()

    def open_window():
        nonlocal window, terminal, core
        Gtk.Window.set_default_icon_name(NAME)
        window = Gtk.ApplicationWindow(application=app, title=NAME)
        window.set_default_size(1100, 720)
        terminal = Vte.Terminal()
        terminal.set_scrollback_lines(10000)
        terminal.set_audible_bell(False)
        window.set_child(terminal)
        core = CoreProcess(terminal, command, on_exit=child_exited, on_error=spawn_failed,
                           pty_flags=Vte.PtyFlags.DEFAULT)
        terminal.connect("window-title-changed", title_changed)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)       # before the terminal has them
        keys.connect("key-pressed", key_pressed)
        terminal.add_controller(keys)
        pointer = Gtk.EventControllerMotion()
        pointer.connect("leave", pointer_left)
        terminal.add_controller(pointer)
        window.connect("close-request", close_window)
        window.connect("notify::suspended", suspended)
        window.present()
        window.get_frame_clock().connect("after-paint", after_paint)
        GLib.idle_add(core.start)
        GLib.timeout_add(LOOK_S * 1000, look)

    def start_again():
        nonlocal told
        terminal.reset(True, True)
        told = True                                    # a new board takes it that it can be seen
        core.start()

    def title_changed(_terminal):
        window.set_title(terminal.get_window_title() or NAME)
        tell_sight()                                   # a board that sets its title is up and listening

    def tell_sight():
        """Tell the board when nobody can see its window, and when it can be seen again. It
        stops drawing in between, which is most of the work it does, and goes on reading
        GitHub. (The Mac's window does so too: tellSight.)"""
        nonlocal told
        seen = shown and not window.is_suspended()
        if seen != told and core.pid is not None:
            told = seen
            terminal.feed_child(IN_SIGHT if seen else OUT_OF_SIGHT)

    def look():
        """GTK says of a window that it is suspended when nobody can see it, but not always. On
        X11 it says so of a minimized one only. On Wayland the desktop says it of any, and GTK
        4.14, which is Ubuntu 24.04's, does not pass that on: it would with the window's next
        frame, and a window out of sight has none. (4.22 does.) That is the other way to tell:
        such a window is not painted (on Wayland; on X11 it depends on the desktop). So it
        asks to be painted, and by the next look it was, or it cannot be seen. What it asked
        for stays asked: it is painted the moment it comes back (after_paint). One that was
        never painted at all says nothing, and is taken to be seen: a board that rests while
        someone looks at it is worse than one that never does."""
        nonlocal painted, shown
        if painted is not None:
            shown, painted = painted, False
        terminal.queue_draw()
        tell_sight()
        return True

    def after_paint(_clock):
        """A frame of the window was painted."""
        nonlocal painted, shown
        painted = True
        if not shown:
            shown = True
            tell_sight()

    def suspended(_window, _property):
        tell_sight()

    def key_pressed(_keys, key, _code, state):
        nonlocal stopped
        if stopped and key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            stopped = False
            start_again()
            return True
        return _paste_key(terminal, key, state, Gtk, Gdk)

    def pointer_left(pointer):
        """The board brings up the history of a pull request the pointer rests on, and hears
        only of moves: one that goes out of the window would rest where it was last seen. It
        is told of one more, to the edge, where it shows none. (The Mac's window does so too:
        PointerLeaving.) Not while a button is held, when the pointer is still the board's."""
        held = Gdk.ModifierType.BUTTON1_MASK | Gdk.ModifierType.BUTTON2_MASK | Gdk.ModifierType.BUTTON3_MASK
        if not pointer.get_current_event_state() & held and core.pid is not None:
            terminal.feed_child(POINTER_GONE)

    def child_exited(status):
        nonlocal closing, again, stopped
        if closing and again:
            closing = again = False
            start_again()
            window.present()
        elif closing or status == 0:                   # the window was closed, or q pressed on the board
            app.quit()
        else:
            stopped = True
            terminal.feed(stopped_text(status, log))

    def spawn_failed(error):
        _show_error(Gtk, window, error, app.quit)

    def close_window(_window):
        nonlocal closing
        closing = True
        if core.pid is None and not core.pending:
            app.quit()
        else:
            window.set_visible(False)                  # at once: the board ends out of sight
            core.stop()
        return True

    app.connect("activate", activate)
    return app.run(None)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args or source_command()
    if not command or not command[0]:
        raise SystemExit("agent-frolic: core command is empty")
    # From a checkout the window is one of its own beside the installed app's, and keeps its
    # files next to the code.
    checkout = None if args else Path(__file__).resolve().parent.parent
    return run(command, log_path(os.environ, Path.home(), checkout), one_copy=checkout is None)


if __name__ == "__main__":
    raise SystemExit(main())
