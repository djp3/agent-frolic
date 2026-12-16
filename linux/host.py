# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK/VTE window for the shared Textual application core."""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

STOP_WAIT_S = 2.0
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

    def start(self) -> None:
        self.pending = True
        self.terminal.connect("child-exited", self._child_exited)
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
            self.schedule(STOP_WAIT_S, self._kill_if_running)

    def _kill_if_running(self) -> bool:
        if self.pid is not None:
            try:
                os.kill(self.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return False


def _paste_key(terminal, event, Gtk, Gdk) -> bool:
    if event.keyval not in (Gdk.KEY_v, Gdk.KEY_V):
        return False
    modifiers = event.state & Gtk.accelerator_get_default_mod_mask()
    control = Gdk.ModifierType.CONTROL_MASK
    shift = Gdk.ModifierType.SHIFT_MASK
    if modifiers not in (control, control | shift):
        return False
    terminal.paste_clipboard()
    return True


def _version() -> str:
    for version_file in (Path(__file__).resolve().parent / "VERSION",
                         Path(__file__).resolve().parent.parent / "VERSION"):
        try:
            return version_file.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return "0.0.0"


def _show_error(Gtk, parent, error) -> None:
    dialog = Gtk.MessageDialog(
        transient_for=parent,
        flags=Gtk.DialogFlags.MODAL,
        message_type=Gtk.MessageType.ERROR,
        buttons=Gtk.ButtonsType.CLOSE,
        text="Agent Frolic could not start",
    )
    dialog.format_secondary_text(str(error))
    dialog.run()
    dialog.destroy()


def run(command: list[str]) -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Vte", "2.91")
    from gi.repository import GLib, Gdk, Gtk, Vte

    Gtk.init(None)
    window = Gtk.Window(title="Agent Frolic")
    window.set_default_size(1100, 720)
    terminal = Vte.Terminal()
    terminal.connect("key-press-event", lambda term, event: _paste_key(term, event, Gtk, Gdk))
    terminal.set_scrollback_lines(10000)
    terminal.set_audible_bell(False)
    window.add(terminal)
    closing = False

    def child_exited(_status):
        if not closing:
            window.destroy()
        Gtk.main_quit()

    def spawn_failed(error):
        _show_error(Gtk, window, error)
        Gtk.main_quit()

    core = CoreProcess(terminal, command, on_exit=child_exited, on_error=spawn_failed,
                       pty_flags=Vte.PtyFlags.DEFAULT)

    def close_window(_window, _event):
        nonlocal closing
        closing = True
        if core.pid is None and not core.pending:
            Gtk.main_quit()
        else:
            core.stop()
        return True

    window.connect("delete-event", close_window)
    window.show_all()
    os.environ.setdefault("AGENT_FROLIC_VERSION", _version())
    GLib.idle_add(core.start)
    Gtk.main()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    command = args or source_command()
    if not command or not command[0]:
        raise SystemExit("agent-frolic: core command is empty")
    return run(command)


if __name__ == "__main__":
    raise SystemExit(main())
