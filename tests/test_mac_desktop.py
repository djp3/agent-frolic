# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mac's side of desktop.py. (How `open` is used, and what may reach it, is in test_app.py.)"""
import subprocess

import desktop
from mac_desktop import MacDesktop


def test_secrets_go_to_the_login_keychain_named_outright(monkeypatch):
    import keyring
    from keyring.backends import macOS
    chosen = object()
    monkeypatch.setattr(macOS, "Keyring", lambda: chosen)
    monkeypatch.setattr(keyring, "get_keyring", lambda: 1 / 0)       # never the library's own search
    assert MacDesktop().secrets() is chosen


def test_what_is_copied_is_handed_to_pbcopy_by_its_path_and_not_through_a_shell(monkeypatch):
    ran = []
    monkeypatch.setattr(desktop.subprocess, "run", lambda *argv, **how: ran.append((argv, how)))
    MacDesktop().copy("acme-web-pr-98")
    (argv, how), = ran
    assert argv == (["/usr/bin/pbcopy"],)                     # the program by its full path, and no argument
    assert how["input"] == b"acme-web-pr-98" and "shell" not in how           # the text is its input, never a command
    assert how["check"] is True and how["timeout"] == desktop.COPY_WAIT_S     # one that fails or hangs is an error
    assert how["stdout"] == how["stderr"] == subprocess.DEVNULL
