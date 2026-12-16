# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""What differs between the Mac and Linux sits behind desktop.py: one Desktop for each, picked
by current(), and no other module looks at the platform itself."""
import ast
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import desktop
import linux_desktop
import mac_desktop
from desktop import current                        # the real one: conftest.py pins the one the app asks

ROOT = Path(__file__).resolve().parent.parent
PLATFORM_MODULES = {"desktop.py", "mac_desktop.py", "linux_desktop.py"}


@pytest.mark.parametrize("platform, kind, words", [
    ("darwin", mac_desktop.MacDesktop, ("Mac", "Keychain")),
    ("linux", linux_desktop.LinuxDesktop, ("computer", "keyring"))])
def test_current_is_this_platforms_desktop_and_each_is_complete(monkeypatch, platform, kind, words):
    """Each implements the whole interface (one with a method left out could not be made), and
    says every word the window shows."""
    monkeypatch.setattr(sys, "platform", platform)
    here = current()
    assert type(here) is kind and (here.computer, here.secret_store) == words
    assert here.token_command and here.token_command_does
    monkeypatch.setattr(desktop, "current", current)
    assert desktop.here() == f"this {words[0]}"


def test_a_platform_without_a_desktop_is_said_so_and_not_taken_for_another(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(RuntimeError, match="no Desktop for 'win32'"):
        current()


def test_no_module_but_the_platform_ones_looks_at_the_platform():
    """A check anywhere else is a difference the interface does not cover yet: it belongs in
    Desktop, with the Mac's answer and Linux's in their modules."""
    found = []
    for path in sorted(ROOT.glob("*.py")):
        if path.name in PLATFORM_MODULES:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
            if isinstance(node, ast.Attribute) and ast.unparse(node) in ("sys.platform", "os.name", "os.uname",
                                                                         "platform.system"):
                found.append(f"{path.name}:{node.lineno}")
    assert found == []


def test_the_platform_modules_import_nothing_of_agent_frolics_but_the_interface():
    ours = {path.stem for path in ROOT.glob("*.py")}
    for name in PLATFORM_MODULES:
        nodes = list(ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8"))))
        imported = {alias.name.split(".")[0] for node in nodes if isinstance(node, ast.Import) for alias in node.names}
        imported |= {node.module.split(".")[0] for node in nodes if isinstance(node, ast.ImportFrom) and node.module}
        assert imported & ours <= {"desktop", "mac_desktop", "linux_desktop"}, name


@pytest.mark.parametrize("platform, logs, data", [
    ("darwin", "Library/Logs/agent-frolic", "Library/Application Support/agent-frolic"),
    ("linux", ".local/state/agent-frolic", ".config/agent-frolic")])
def test_the_packaged_app_loads_and_keeps_its_files_where_the_platform_says(tmp_path, platform, logs, data):
    """The settings and the list of repositories ask where they go while they are being loaded,
    and only in the packaged app (sys.frozen), which no other test runs as: a process of its own
    pretends to be one, on each platform in turn. What looks at the platform as it is loaded, to
    use a part of Python only that system has, is loaded before."""
    code = ("import asyncio, subprocess, textual, textual.app, urllib.request, sys\n"
            f"sys.platform = {platform!r}; sys.frozen = True\n"
            "import apppaths, settings, repos, main\n"
            "print(apppaths.log_dir()); print(settings.Settings.path().parent); print(repos.RepoStore().path.parent)\n")
    env = {"HOME": str(tmp_path), "PATH": os.defpath}
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, env=env, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [str(tmp_path / logs), str(tmp_path / data), str(tmp_path / data)]


BOARD = """
import fcntl, sys, termios
fcntl.ioctl(0, termios.TIOCSCTTY, 0)         # it leads a session, and this is the session's terminal
sys.path.insert(0, {root!r})
import desktop
desktop.{call}
"""


@pytest.mark.parametrize("call", ["start([{program!r}])", "hand_over([{program!r}], 'acme-web-pr-98')"])
def test_what_the_board_started_outlives_it(tmp_path, call):
    """For real: a board on a terminal of its own, as in the app's window, starts a program that
    leaves another running (a browser, the part of a clipboard tool that has the text), and
    ends. The terminal hung up on that one too: quitting the app closed the browser."""
    import pty
    left = tmp_path / "left"
    program = tmp_path / "program"
    program.write_text(f'#!/bin/sh\nsleep 30 >/dev/null 2>&1 &\necho $! > "{left}"\n')
    program.chmod(0o755)
    code = BOARD.format(root=str(ROOT), call=call.format(program=str(program)))
    ours, its = pty.openpty()
    try:
        board = subprocess.run([sys.executable, "-c", code], stdin=its, stdout=its, stderr=subprocess.PIPE, text=True,
                               start_new_session=True, timeout=30)
    finally:
        os.close(its)
        os.close(ours)
    assert board.returncode == 0, board.stderr
    time.sleep(0.3)                                            # for a hang-up to arrive
    running = int(left.read_text())
    os.kill(running, 0)                                        # raises when it is not there any more
    os.kill(running, signal.SIGTERM)
