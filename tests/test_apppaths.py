# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the app keeps its files: next to the code from a checkout, else where the platform says."""
import os
import stat

import pytest

import apppaths
import main
from repos import RepoStore


def test_a_checkout_keeps_its_files_next_to_the_code(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", False)
    monkeypatch.setattr(apppaths, "CODE_DIR", tmp_path)
    assert apppaths.data_dir() == tmp_path and apppaths.log_dir() == tmp_path / "logs"


def test_the_packaged_app_keeps_them_where_the_platform_says(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", True)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert apppaths.data_dir() == tmp_path / "Library" / "Application Support" / "agent-frolic"
    assert apppaths.log_dir() == tmp_path / "Library" / "Logs" / "agent-frolic"


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture
def usual_umask():
    """What most systems have: a folder made without a word is open to every user."""
    before = os.umask(0o022)
    yield
    os.umask(before)


def test_the_folders_the_app_makes_are_for_its_user_alone(tmp_path, monkeypatch, usual_umask):
    """The log and the list of repositories name private ones, and on Linux a home may be open to
    the computer's other users."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("AGENT_FROLIC_REPOS", str(home / ".config" / "agent-frolic" / "repos.json"))
    RepoStore().add("acme/web-console", private=True)
    handler = main.start_log(home / ".local" / "state" / "agent-frolic")
    main.logging.getLogger().removeHandler(handler)
    handler.close()
    made = (".config", ".config/agent-frolic", ".local", ".local/state", ".local/state/agent-frolic")
    assert {name: oct(mode(home / name)) for name in made} == {name: oct(0o700) for name in made}
    assert (home / ".config/agent-frolic/repos.json").is_file() and mode(home) == 0o755     # what was there stays


def test_a_folder_that_is_there_already_stays_as_it_is(tmp_path, usual_umask):
    folder = tmp_path / "mine"
    folder.mkdir(mode=0o750)
    apppaths.make_folder(folder)
    assert mode(folder) == 0o750
