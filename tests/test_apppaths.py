# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
import apppaths


def test_source_paths_stay_next_to_the_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", False)
    monkeypatch.setattr(apppaths, "CODE_DIR", tmp_path)
    monkeypatch.setattr(apppaths.sys, "platform", "linux")

    assert apppaths.data_dir() == tmp_path
    assert apppaths.log_dir() == tmp_path / "logs"


def test_frozen_linux_paths_use_xdg_directories(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", True)
    monkeypatch.setattr(apppaths.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))

    assert apppaths.data_dir() == tmp_path / "config" / "agent-frolic"
    assert apppaths.log_dir() == tmp_path / "state" / "agent-frolic"


def test_frozen_linux_paths_use_xdg_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", True)
    monkeypatch.setattr(apppaths.sys, "platform", "linux")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)

    assert apppaths.data_dir() == tmp_path / ".config" / "agent-frolic"
    assert apppaths.log_dir() == tmp_path / ".local" / "state" / "agent-frolic"


def test_frozen_macos_paths_keep_library_locations(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", True)
    monkeypatch.setattr(apppaths.sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path))

    assert apppaths.data_dir() == tmp_path / "Library" / "Application Support" / "agent-frolic"
    assert apppaths.log_dir() == tmp_path / "Library" / "Logs" / "agent-frolic"
