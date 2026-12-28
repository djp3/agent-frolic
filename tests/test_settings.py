# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings load tolerantly and save where they are told to."""
import json
import logging
import os

import pytest

from repos import RepoStore
from settings import Settings, grange_named, key_file_of


def test_settings_path_uses_its_environment_override(tmp_path, monkeypatch):
    path = tmp_path / "other-settings.json"
    monkeypatch.setenv("AGENT_FROLIC_SETTINGS", str(path))
    assert Settings.path() == path


def test_defaults_when_there_is_no_file():
    s = Settings.load()
    assert (s.webhooks, s.ngrok_domain, s.poll_minutes) == (False, "", 5)


def test_saved_settings_come_back(tmp_path):
    s = Settings(webhooks=True, ngrok_domain="frolic.ngrok-free.dev", poll_minutes=3)
    s.save()
    assert Settings.load() == s
    assert json.loads((tmp_path / "settings.json").read_text())["ngrok_domain"] == "frolic.ngrok-free.dev"


def test_wrong_types_and_unknown_keys_are_ignored(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps(
        {"webhooks": "yes", "poll_minutes": True, "ngrok_domain": "ok.ngrok-free.dev", "surprise": 1}))
    s = Settings.load()
    assert (s.webhooks, s.poll_minutes, s.ngrok_domain) == (False, 5, "ok.ngrok-free.dev")


def test_the_poll_stays_between_a_minute_and_a_day(tmp_path):
    """0 or less would poll every second and use up GitHub's hourly allowance in minutes."""
    for written, kept in ((0, 1), (-5, 1), (1, 1), (30, 30), (100_000, 24 * 60)):
        (tmp_path / "settings.json").write_text(json.dumps({"poll_minutes": written}))
        assert Settings.load().poll_minutes == kept, written


def test_the_grange_is_the_one_on_this_computer_until_another_is_named():
    s = Settings.load()
    assert (s.grange_host, s.grange_port, s.grange_key_file) == ("127.0.0.1", 7788, "")
    there = Settings(grange_host="fd7a::5", grange_port=17981, grange_key_file="~/keys/mira-frolic-private.pem")
    assert there.save() and Settings.load() == there


@pytest.mark.parametrize("written, kept", [
    ({"grange_host": "Grange.Local."}, ("grange.local", 7788, "")),
    ({"grange_host": "[fd7a::5]"}, ("fd7a::5", 7788, "")),
    ({"grange_host": "192.168.1", "grange_port": 7790}, ("127.0.0.1", 7790, "")),
    ({"grange_host": "a host\nand more"}, ("127.0.0.1", 7788, "")),
    ({"grange_host": ""}, ("127.0.0.1", 7788, "")),
    ({"grange_host": 7, "grange_port": 0}, ("127.0.0.1", 7788, "")),
    ({"grange_port": 65536}, ("127.0.0.1", 7788, "")),
    ({"grange_key_file": "  ~/k.pem "}, ("127.0.0.1", 7788, "~/k.pem")),
    ({"grange_key_file": "k\0.pem"}, ("127.0.0.1", 7788, "")),
    ({"grange_key_file": ["k.pem"]}, ("127.0.0.1", 7788, ""))])
def test_what_names_no_grange_in_the_file_is_passed_over(tmp_path, written, kept):
    (tmp_path / "settings.json").write_text(json.dumps(written))
    s = Settings.load()
    assert (s.grange_host, s.grange_port, s.grange_key_file) == kept


def test_a_key_files_name_is_one_line_and_not_without_end():
    assert key_file_of(" ~/a key/mira-frolic-private.pem\n") == "~/a key/mira-frolic-private.pem"
    assert key_file_of("") == key_file_of("   ") == "" and key_file_of("k" * Settings.KEY_FILE_MOST)
    for wrong in ("k" * (Settings.KEY_FILE_MOST + 1), "k\0.pem", "k\n.pem", "k\x7f.pem"):
        assert key_file_of(wrong) is None


@pytest.mark.parametrize("text, named", [
    ("", (None, None)), ("  ", (None, None)), ("192.168.1.20", ("192.168.1.20", None)),
    ("192.168.1.20:17981", ("192.168.1.20", 17981)), (":17981", (None, 17981)), ("[fd7a::5]:7788", ("fd7a::5", 7788)),
    ("grange.local", ("grange.local", None))])
def test_the_environment_names_a_grange_for_one_run(text, named):
    assert grange_named({"AGENT_FROLIC_GRANGE": text}) == named and grange_named({}) == (None, None)


@pytest.mark.parametrize("text", ["192.168.1", "grange:", "grange:0", "http://grange:7788", "a b", "grange:7788:1"])
def test_an_environment_that_names_no_grange_is_passed_over_and_the_log_does_not_repeat_it(caplog, text):
    with caplog.at_level(logging.WARNING):
        assert grange_named({"AGENT_FROLIC_GRANGE": text}) == (None, None)
    said, = caplog.messages
    assert "AGENT_FROLIC_GRANGE does not name a grange" in said and text not in said


def test_a_broken_file_gives_defaults(tmp_path):
    (tmp_path / "settings.json").write_text("{not json")
    assert Settings.load() == Settings()


def files(folder):
    return {p.name: p.read_text() for p in folder.iterdir()}


def test_a_save_leaves_the_file_and_nothing_beside_it(tmp_path):
    Settings(poll_minutes=7).save()
    RepoStore().add("acme/web", admin=True)
    assert sorted(files(tmp_path)) == ["repos.json", "settings.json"]
    assert files(tmp_path)["settings.json"].endswith("}\n")


def test_a_save_that_cannot_finish_keeps_the_last_file_whole_and_leaves_nothing_behind(tmp_path, monkeypatch,
                                                                                        caplog):
    settings, store = Settings(poll_minutes=7), RepoStore()
    settings.save()
    store.add("acme/web", admin=True)
    before = files(tmp_path)

    def refuse(src, dst):                                       # a read-only folder, a full disk
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(os, "replace", refuse)
    settings.poll_minutes = 9
    settings.save()
    store.add("acme/api")
    assert files(tmp_path) == before                            # the same two files, as they were
    assert caplog.text.count("could not write") == 2
    assert store.get("acme/api") is not None and settings.poll_minutes == 9   # the app goes on with them
