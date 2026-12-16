# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Linux's side of desktop.py. These run on any system: the programs and the store for secrets
are stood in for. The real ones are tried on a desktop (DEVELOPMENT.md, "Linux")."""
import subprocess
import sys
from types import ModuleType

import pytest

import desktop
import linux_desktop
import main
from linux_desktop import LinuxDesktop
from standins import drive, screen, settle


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(desktop, "current", LinuxDesktop)
    for name in ("WAYLAND_DISPLAY", "DISPLAY", "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
        monkeypatch.delenv(name, raising=False)


# ---- files -------------------------------------------------------------------------------

def test_files_go_to_the_xdg_folders(linux, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    here = LinuxDesktop()
    assert here.app_data_dir("agent-frolic") == tmp_path / ".config" / "agent-frolic"
    assert here.app_log_dir("agent-frolic") == tmp_path / ".local" / "state" / "agent-frolic"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", "state")                    # not absolute: the rules say to ignore it
    assert here.app_data_dir("agent-frolic") == tmp_path / "config" / "agent-frolic"
    assert here.app_log_dir("agent-frolic") == tmp_path / ".local" / "state" / "agent-frolic"


# ---- secrets -----------------------------------------------------------------------------

def test_secrets_go_to_the_secret_service_named_outright(monkeypatch):
    import keyring
    from keyring.backends import SecretService
    chosen = object()
    monkeypatch.setitem(sys.modules, "secretstorage", ModuleType("secretstorage"))
    monkeypatch.setattr(SecretService, "Keyring", lambda: chosen)
    monkeypatch.setattr(keyring, "get_keyring", lambda: 1 / 0)       # never the library's own search
    assert LinuxDesktop().secrets() is chosen


def test_without_the_library_behind_it_the_store_is_refused_at_once(monkeypatch):
    """keyring loads its backend without secretstorage, and the first read would fail: a packaged
    copy that lacks it is to fail its self-check instead."""
    monkeypatch.setitem(sys.modules, "secretstorage", None)
    with pytest.raises(ImportError):
        LinuxDesktop().secrets()


# ---- the browser and the clipboard -------------------------------------------------------

def test_a_page_is_opened_by_xdg_open_by_its_path_and_not_through_a_shell(monkeypatch):
    started = []

    class Opener:
        code = 0

        def __init__(self, argv, **how):
            started.append((argv, how))

        def wait(self, timeout):
            return Opener.code

    monkeypatch.setattr(desktop.subprocess, "Popen", Opener)
    LinuxDesktop().open_page("https://github.com/acme/web-console/pull/143")
    (argv, how), = started
    assert argv == ["/usr/bin/xdg-open", "https://github.com/acme/web-console/pull/143"] and "shell" not in how
    assert how["stdout"] == how["stderr"] == subprocess.DEVNULL
    Opener.code = 3                                                  # xdg-open: no program for it was found
    with pytest.raises(subprocess.CalledProcessError):
        LinuxDesktop().open_page("https://github.com/acme/web-console/pull/143")


@pytest.mark.parametrize("session, installed, used", [
    ({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, ("wl-copy", "xclip"), ["/usr/bin/wl-copy"]),
    ({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}, ("xclip",), ["/usr/bin/xclip", "-selection", "clipboard"]),
    ({"DISPLAY": ":0"}, ("wl-copy", "xclip"), ["/usr/bin/xclip", "-selection", "clipboard"]),
    ({"DISPLAY": ":0"}, ("wl-copy",), ["/usr/bin/wl-copy"]),
])
def test_a_line_is_copied_with_the_sessions_own_tool_or_the_one_there_is(linux, monkeypatch, session, installed, used):
    for name, value in session.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(linux_desktop.os, "access", lambda path, mode: path.rpartition("/")[2] in installed)
    ran = []
    monkeypatch.setattr(desktop.subprocess, "run", lambda *argv, **how: ran.append((argv, how)))
    LinuxDesktop().copy("acme-web-pr-98")
    (argv, how), = ran
    assert argv == (used,) and how["input"] == b"acme-web-pr-98" and "shell" not in how
    assert how["check"] is True and how["timeout"] == desktop.COPY_WAIT_S


def test_with_no_clipboard_tool_the_copy_fails_plainly(linux, monkeypatch):
    monkeypatch.setattr(linux_desktop.os, "access", lambda path, mode: False)
    monkeypatch.setattr(desktop.subprocess, "run", lambda *argv, **how: pytest.fail("nothing is to be run"))
    with pytest.raises(OSError, match="wl-clipboard or xclip"):
        LinuxDesktop().copy("acme-web-pr-98")


@pytest.mark.parametrize("frozen, before, given", [
    (True, None, None), (True, "/opt/lib", "/opt/lib"), (False, None, "/usr/lib/agent-frolic/core/_internal")])
def test_the_systems_programs_are_not_handed_the_libraries_the_app_carries(monkeypatch, frozen, before, given):
    """The packaged app has LD_LIBRARY_PATH name its own folder of libraries, with what it was
    before in LD_LIBRARY_PATH_ORIG. A browser started with that would look there first."""
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/usr/lib/agent-frolic/core/_internal")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    if before is not None:
        monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", before)
    env = linux_desktop.outside()
    assert env.get("LD_LIBRARY_PATH") == given and "LD_LIBRARY_PATH_ORIG" not in env
    handed = []
    monkeypatch.setattr(desktop, "start", lambda command, env: handed.append(env))
    monkeypatch.setattr(desktop, "hand_over", lambda command, text, env: handed.append(env))
    monkeypatch.setattr(linux_desktop.os, "access", lambda path, mode: True)
    LinuxDesktop().open_page("https://github.com/acme/web-console/pull/143")
    LinuxDesktop().copy("acme-web-pr-98")
    assert [got.get("LD_LIBRARY_PATH") for got in handed] == [given, given]      # both are


# ---- the words ---------------------------------------------------------------------------

@drive
async def test_nothing_on_the_setup_screen_or_in_its_dialogs_speaks_of_a_mac_or_its_keychain(linux, isolated):
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        seen = screen(app)
        for key in ("t", "w"):
            await pilot.press(key)
            await pilot.pause()
            seen += screen(app)
            await pilot.press("escape")
            await pilot.pause()
    assert "kept in your keyring and nowhere else" in seen and "ngrok gives this computer one" in seen
    assert "Mac" not in seen and "Keychain" not in seen and "pbcopy" not in seen
    assert "gh auth token" in seen and "it prints the token, for you to copy" in seen
