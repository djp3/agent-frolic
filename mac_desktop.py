# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Mac's side of desktop.py: the Keychain, ~/Library, `open` and `pbcopy`."""
from __future__ import annotations

from pathlib import Path

import desktop


class MacDesktop(desktop.Desktop):
    computer = "Mac"
    secret_store = "Keychain"
    network_note = ("macOS may be keeping agent-frolic off your network: System Settings ▸ Privacy & Security ▸ "
                    "Local Network")
    token_command = "gh auth token | pbcopy"
    token_command_does = "copies the token"

    def app_log_dir(self, app: str) -> Path:
        return Path.home() / "Library" / "Logs" / app

    def app_data_dir(self, app: str) -> Path:
        return Path.home() / "Library" / "Application Support" / app

    def secrets(self):
        """The login Keychain, through the Security framework (see keychain.py for why)."""
        from keyring.backends import macOS
        return macOS.Keyring()

    def open_page(self, url: str) -> None:
        desktop.start(["/usr/bin/open", url])

    def copy(self, text: str) -> None:
        desktop.hand_over(["/usr/bin/pbcopy"], text)
