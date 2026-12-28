# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""
What agent-frolic needs from the computer it runs on, behind one interface.

The board is the same everywhere: it reads GitHub and the agent-grange, and draws. What
differs from one system to another is here: where the packaged app keeps its files, where
secrets are kept, how a page is opened and a line copied, and what to call these in the
window. Each system has one implementation:

  mac_desktop      the Keychain, ~/Library, `open` and `pbcopy`
  linux_desktop    the Secret Service (GNOME Keyring, say), the XDG folders, `xdg-open`, and
                   `wl-copy` or `xclip`

Shared code asks current() and never looks at sys.platform itself (tests/test_desktop.py
holds every module to that). A platform module imports nothing of agent-frolic's but this
one. Another system, Windows say, is a third module beside the two, named in current():
DEVELOPMENT.md lists what else it brings.
"""
from __future__ import annotations

import subprocess
import sys
from abc import ABC, abstractmethod
from pathlib import Path

OPEN_WAIT_S = 10.0             # how long a program that opens a page is waited on to say whether it could
COPY_WAIT_S = 5.0              # how long one that fills the clipboard is given to take what it is handed


class Desktop(ABC):
    """The computer agent-frolic runs on. Stateless: current() makes a new one whenever asked."""

    computer: str = ""          # what to call it: "this Mac", "your Mac", "the Mac was asleep"
    secret_store: str = ""      # what to call the place secrets are kept in: "kept in your Keychain"
    secret_store_note: str = "" # a line for the dialogs that ask for a secret, when that place needs one
    network_note: str = ""      # what to look at when the system may be keeping the app off the network
    token_command: str = ""     # what a user can run for the token GitHub's command line signs in with,
    token_command_does: str = ""    # and what that does: "copies the token"

    @abstractmethod
    def app_log_dir(self, app: str) -> Path:
        """Where the packaged app keeps its logs (a checkout keeps them next to the code)."""

    @abstractmethod
    def app_data_dir(self, app: str) -> Path:
        """Where the packaged app keeps its settings and its list of repositories."""

    @abstractmethod
    def secrets(self):
        """The system's own store for secrets, as the `keyring` library's backend for it. It is
        named outright, never found by the library's own search: a packaged copy does not carry
        what that search reads, and it could settle for a store that is a plain file."""

    @abstractmethod
    def open_page(self, url: str) -> None:
        """Show this address, already checked (main.open_page), in the user's browser. OSError or
        subprocess.SubprocessError says it could not be started."""

    @abstractmethod
    def copy(self, text: str) -> None:
        """Put a line of plain ASCII on the clipboard. OSError or subprocess.SubprocessError
        says it could not be done."""


def start(command: list[str], env: dict[str, str] | None = None) -> None:
    """Run a program that opens something, named by its full path and handed its arguments one
    by one: nothing goes through a shell. One that says it failed is CalledProcessError.

    It runs in a session of its own, away from the terminal the board is drawn on. When the
    board ends, that terminal hangs up on every program in the board's session, and a browser
    that was started from here would close with it."""
    opener = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        code = opener.wait(timeout=OPEN_WAIT_S)
    except subprocess.TimeoutExpired:
        return                 # still at it: a browser slow to start has not failed, so the program is
                               # left to finish, not stopped and reported as a browser that would not start
    if code:
        raise subprocess.CalledProcessError(code, command[0])


def hand_over(command: list[str], text: str, env: dict[str, str] | None = None) -> None:
    """Run a program that puts its input on the clipboard, and give it this text. As `start`,
    nothing goes through a shell. What is copied here is a repository's name and a number, with
    a command before them or not: plain ASCII, which is read alike whatever the app's locale is.
    On Linux the program leaves a part of itself running, which has the text until something else
    is copied: so it too has a session of its own, and what was copied outlives the board."""
    subprocess.run(command, input=text.encode("ascii"), env=env, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=COPY_WAIT_S, check=True, start_new_session=True)


def current() -> Desktop:
    """This computer's Desktop. The platform modules are imported here, when first asked for,
    since each imports this one. A system without one is said so, not taken for another."""
    if sys.platform == "darwin":
        from mac_desktop import MacDesktop
        return MacDesktop()
    if sys.platform == "linux":
        from linux_desktop import LinuxDesktop
        return LinuxDesktop()
    raise RuntimeError(f"agent-frolic has no Desktop for {sys.platform!r} (desktop.py says how to add one)")


def here() -> str:
    """This computer, as a sentence says it: "this Mac"."""
    return f"this {current().computer}"
