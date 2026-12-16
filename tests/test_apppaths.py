# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the app keeps its files: next to the code from a checkout, else where the platform says."""
import apppaths


def test_a_checkout_keeps_its_files_next_to_the_code(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", False)
    monkeypatch.setattr(apppaths, "CODE_DIR", tmp_path)
    assert apppaths.data_dir() == tmp_path and apppaths.log_dir() == tmp_path / "logs"


def test_the_packaged_app_keeps_them_where_the_platform_says(tmp_path, monkeypatch):
    monkeypatch.setattr(apppaths, "FROZEN", True)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert apppaths.data_dir() == tmp_path / "Library" / "Application Support" / "agent-frolic"
    assert apppaths.log_dir() == tmp_path / "Library" / "Logs" / "agent-frolic"
