# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Where agent-frolic keeps its own files.

Run from a checkout (`python main.py`) everything stays next to the code: logs/,
settings.json and repos.json, all of them ignored by git. Run as the packaged app (PyInstaller
sets sys.frozen) the code is read-only, so the platform says where they go (desktop.py): on the
Mac ~/Library/Logs/agent-frolic and ~/Library/Application Support/agent-frolic, on Linux the
XDG state and config folders.

Secrets are in neither place: they live in the system's own store for them (see keychain.py).
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

import desktop

log = logging.getLogger("agent_frolic.files")

APP_NAME = "agent-frolic"
FROZEN = bool(getattr(sys, "frozen", False))
CODE_DIR = Path(__file__).resolve().parent


def log_dir() -> Path:
    if FROZEN:
        return desktop.current().app_log_dir(APP_NAME)
    return CODE_DIR / "logs"


def data_dir() -> Path:
    if FROZEN:
        return desktop.current().app_data_dir(APP_NAME)
    return CODE_DIR


def make_folder(folder: Path) -> None:
    """Make a folder the app keeps its files in, and any above it that are missing, for their
    user alone: what is kept there names private repositories. The XDG rules ask for as much
    of their folders on Linux, where a home may be open to the computer's other users; on the
    Mac ~/Library is closed to them already. A folder that is there stays as it is."""
    for missing in reversed([path for path in (folder, *folder.parents) if not path.exists()]):
        missing.mkdir(mode=0o700, exist_ok=True)


def write_json(path: Path, data: object) -> bool:
    """Save `data` to `path` as JSON, whole or not at all: it is written to a file beside
    it, made sure of on disk, then put in its place in one step, so a crash or a full disk
    leaves the last good file. Trouble is logged, never raised: the app goes on with what it
    has in memory. Returns whether it was saved."""
    tmp = path.with_suffix(".tmp")
    try:
        make_folder(path.parent)
        with open(tmp, "w") as f:
            f.write(json.dumps(data, indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except Exception as e:
        log.warning("could not write %s: %r", path, e)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def app_version() -> str:
    """The release number without a leading v, or "" if unknown. The window around the
    board passes its own in AGENT_FROLIC_VERSION; a run from a checkout reads VERSION."""
    v = os.environ.get("AGENT_FROLIC_VERSION", "").strip()
    if not v:
        try:
            v = (CODE_DIR / "VERSION").read_text().strip()
        except OSError:
            v = ""
    return v.removeprefix("v")
