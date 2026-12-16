# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux's side of desktop.py: the Secret Service, the XDG folders, `xdg-open`, and `wl-copy`
or `xclip`.

Programs are run by their full path, as on the Mac. A desktop's PATH may begin with a folder
the user's other programs can write to (Ubuntu puts ~/.local/bin first)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import desktop

XDG_OPEN = "/usr/bin/xdg-open"
WL_COPY = ["/usr/bin/wl-copy"]                                    # Wayland's clipboard (package wl-clipboard)
XCLIP = ["/usr/bin/xclip", "-selection", "clipboard"]             # X11's (package xclip)


def xdg_folder(name: str, otherwise: str) -> Path:
    """A folder the XDG rules name by a variable. They say a path that is not absolute is to be
    ignored, as one that is not set."""
    value = os.environ.get(name, "")
    return Path(value) if os.path.isabs(value) else Path.home() / otherwise


def outside() -> dict[str, str]:
    """The environment for a program of the system's. In the packaged app LD_LIBRARY_PATH names
    the libraries the app carries, so that the app finds them first, and what it was before is
    kept beside it (PyInstaller does this as the app starts). A browser or a clipboard tool
    started with that could load the app's libraries in place of its own, and fail."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        before = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if before is not None:
            env["LD_LIBRARY_PATH"] = before
    return env


class LinuxDesktop(desktop.Desktop):
    computer = "computer"
    secret_store = "keyring"
    secret_store_note = "The keyring (GNOME Keyring, say) has to be unlocked."
    token_command = "gh auth token"
    token_command_does = "prints the token, for you to copy"

    def app_log_dir(self, app: str) -> Path:
        return xdg_folder("XDG_STATE_HOME", ".local/state") / app

    def app_data_dir(self, app: str) -> Path:
        return xdg_folder("XDG_CONFIG_HOME", ".config") / app

    def secrets(self):
        """The Secret Service, which GNOME Keyring and KWallet provide. With none running, every
        read and write fails and says so: a secret is never put in a file instead."""
        import secretstorage                       # noqa: F401  the backend loads without it, and then cannot read
        from keyring.backends import SecretService
        return SecretService.Keyring()

    def open_page(self, url: str) -> None:
        desktop.start([XDG_OPEN, url], outside())

    def copy(self, text: str) -> None:
        """With the session's own tool, and with the other when only that is installed."""
        tools = [WL_COPY, XCLIP] if os.environ.get("WAYLAND_DISPLAY") else [XCLIP, WL_COPY]
        for tool in tools:
            if os.access(tool[0], os.X_OK):
                return desktop.hand_over(tool, text, outside())
        raise OSError("no clipboard tool is installed (wl-clipboard or xclip)")
