# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Naming the grange that is asked and the key its calls are signed with: the setup's g, the
environment, and what the setup and the board say of both."""
import json
import os
import threading

import pytest
from textual.widgets import Input

import desktop
import grange
import grange_tls
import keychain
import linux_desktop
import mac_desktop
import main
import signing
import signkey
from grange import GrangeError, turned_away, unsigned
from repos import RepoStore
from settings import Settings
from signing import Signing
from standins import TOKEN, FakeGrange, FakePulls, drive, fill, screen, settle, team, to_setup, until
from test_signkey import PASSPHRASE, a_folder, an_entry

SIZE = (170, 50)
THE_TEAM = (("djp3", "o-app-pr-98 fix tests", "busy"), ("mira", "o-app-pr-7 docs", "idle"))
REMOVED = turned_away({"error": "no", "refusal_reason": "key_removed"},
                      Signing("ready", agent="mira-reader", group="default", key_serial=1))


def a_board(**settings) -> None:
    keychain.put(keychain.GITHUB_TOKEN, TOKEN)
    RepoStore().add("o/app", admin=True)
    FakePulls.open_ = {"o/app": []}
    if settings:
        Settings(**settings).save()


def places() -> list[tuple[str, int]]:
    """Each grange that was set to be asked, in order."""
    return [(there.host, there.port) for there in FakeGrange.made]


def saved(tmp_path) -> dict:
    return json.loads((tmp_path / "settings.json").read_text())


async def ask_for(app, pilot, **typed) -> None:
    """Press g, and answer its dialog: a field that is not named keeps what it has."""
    await pilot.press("g")
    await pilot.pause()
    values = {name: app.screen.query_one(f"#{name}", Input).value for name in ("place", "key", "passphrase")}
    await fill(app, pilot, **{**values, **typed})


# ---- the address ---------------------------------------------------------------------------

@drive
async def test_g_names_a_grange_on_another_computer_and_it_is_asked_from_then_on(isolated, tmp_path):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        await to_setup(app, pilot)
        await pilot.press("g")
        await pilot.pause()
        drawn = screen(app)
        assert "Name the grange" in drawn and "127.0.0.1:7788" in drawn
        assert "connection is encrypted. The first time, press k to compare the" in drawn
        assert "AGENT_FROLIC_GRANGE" not in drawn                # which names none in this run
        await fill(app, pilot, place="Grange.local:17981", key="", passphrase="")
        await until(pilot, lambda: len(FakeGrange.asked) >= 2 and FakeGrange.asked[-1] == (17981, None))
        assert places() == [("127.0.0.1", 7788), ("grange.local", 17981)] and FakeGrange.made[0].closed.is_set()
        assert (saved(tmp_path)["grange_host"], saved(tmp_path)["grange_port"]) == ("grange.local", 17981)
        assert app.reported == () and app.grange_reading is None  # the other grange's agents are gone from the board
        assert "asking the agent-grange at grange.local:17981…" in screen(app)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.1)
        assert "✓ answers on grange.local:17981 as djp3 · you confirmed its fingerprint: k shows it" in screen(app)


@drive
async def test_the_grange_the_settings_name_is_asked_at_the_next_start(isolated):
    a_board(grange_host="fd7a::5", grange_port=17981)
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        assert places() == [("fd7a::5", 17981)]
        await to_setup(app, pilot)
        assert "asking the agent-grange at [fd7a::5]:17981…" in screen(app)
        await ask_for(app, pilot, place="")                      # emptied: the one on this computer again
        await until(pilot, lambda: FakeGrange.asked[-1] == (7788, None))
        assert places()[-1] == ("127.0.0.1", 7788) and "asking the agent-grange on this Mac (port 7788)…" in screen(app)


@pytest.mark.parametrize("place, asked", [
    ("192.168.1.20", ("192.168.1.20", 7788)), (":7790", ("127.0.0.1", 7790)), ("[fd7a::5]:7790", ("fd7a::5", 7790)),
    ("localhost:7790", ("localhost", 7790))])
@drive
async def test_an_address_alone_or_a_port_alone_leaves_the_other_as_it_usually_is(isolated, place, asked):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, place=place)
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert places()[-1] == asked == app.grange_at


@pytest.mark.parametrize("typed, says", [
    ({"place": "192.168.1"}, "That names no grange: the address is not an IP address or a host's name."),
    ({"place": "grange.local:0"}, "That names no grange: the port is not a number from 1 to 65535."),
    ({"key": "k" * 1025}, "That is not the name of a file"),
    ({"passphrase": "hay"}, "Name the key file too: a passphrase is some file's.")])
@drive
async def test_what_names_no_grange_is_refused_and_nothing_changes(isolated, tmp_path, typed, says):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, **typed)
        assert says in screen(app) and "Name the grange" in screen(app)
        await pilot.press("escape")
        await pilot.pause()
        assert places() == [("127.0.0.1", 7788)] and not (tmp_path / "settings.json").exists()
        assert "Name the grange" not in screen(app)


@drive
async def test_the_environment_names_the_grange_for_one_run_and_the_file_keeps_its_own(isolated, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_FROLIC_GRANGE", "192.168.1.20")
    a_board(grange_host="grange.local", grange_port=17981)
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        assert places() == [("192.168.1.20", 17981)] and saved(tmp_path)["grange_host"] == "grange.local"
        await to_setup(app, pilot)
        await pilot.press("g")
        await pilot.pause()
        assert "AGENT_FROLIC_GRANGE names 192.168.1.20:17981 for this run." in screen(app)
        assert app.screen.query_one("#place", Input).value == "grange.local:17981"           # what would be saved
        await fill(app, pilot, place="grange.local:17981", key="", passphrase="")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert places()[-1] == ("grange.local", 17981)           # what is typed is the newest word
        await pilot.press("g")
        await pilot.pause()
        assert "AGENT_FROLIC_GRANGE" not in screen(app)


@drive
async def test_news_from_a_grange_that_is_asked_no_more_is_dropped(isolated):
    """Its thread may have an answer in hand as another grange is named: drawn then, it would
    be one team's agents under another's name."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        before = app.watch
        await to_setup(app, pilot)
        await ask_for(app, pilot, place="192.168.1.20")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        for late in (lambda: before.on_reading(team(*THE_TEAM)), lambda: before.on_error(GrangeError("down", "gone")),
                     lambda: before.on_lost()):
            thread = threading.Thread(target=late, daemon=True)       # as the watch would, from a thread of its own
            thread.start()
            await until(pilot, lambda: not thread.is_alive())
        assert app.reported == () and app.grange_state == "asking" and app.grange_wrong is None
        assert "gone" not in [said for _, said, _ in app.lines]


@drive
async def test_a_grange_that_cannot_be_saved_is_asked_all_the_same_and_said(isolated, monkeypatch):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        monkeypatch.setattr(Settings, "save", lambda self: False)
        await ask_for(app, pilot, place="192.168.1.20")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert "the grange was not saved: the settings file could not be written, and the log says why" in [
            said for _, said, _ in app.lines]


# ---- the key -------------------------------------------------------------------------------

@drive
async def test_g_names_the_key_file_and_takes_its_passphrase_once(isolated, tmp_path):
    a_board()
    path = a_folder(tmp_path, an_entry(group="staging"))
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        assert "key       " not in screen(app)                   # nothing is said of a key that nobody named
        await ask_for(app, pilot, key=f"  {path} ", passphrase=PASSPHRASE)
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        there = FakeGrange.made[-1]
        assert there.signer is app.signer and there.signer.headers("GET", "/v1/agents")["Grange-Signer-Id"] == "mira-reader"
        await pilot.pause(0.1)
        said = "signs as mira-reader, a read-only agent of the group staging"
        assert f"key       ✓ {said}" in screen(app)
        assert "calls to the agent-grange are signed as mira-reader, a read-only agent of the group staging" in [
            line for _, line, _ in app.lines]
        assert saved(tmp_path)["grange_key_file"] == str(path) and PASSPHRASE not in (tmp_path / "settings.json").read_text()
        assert isolated.items[("agent-frolic", signing.secret_name(path))] == PASSPHRASE
        assert PASSPHRASE not in "\n".join(line for _, line, _ in app.lines)
    again = main.Frolic()                                        # the app, started again: nothing is asked of the user
    async with again.run_test(size=SIZE) as pilot:
        await settle(again, pilot)
        await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert again.signer.status.state == "ready"
        await to_setup(again, pilot)
        await pilot.press("g")
        await pilot.pause()
        assert "its passphrase (leave empty to use the one in your Keychain)" in screen(again)
        assert again.screen.query_one("#passphrase", Input).value == ""


@drive
async def test_a_key_named_without_its_folder_is_found_when_the_app_starts_in_another(isolated, tmp_path, monkeypatch):
    keys, elsewhere = tmp_path / "keys", tmp_path / "elsewhere"
    keys.mkdir(), elsewhere.mkdir()
    path = a_folder(keys, an_entry())
    a_board()
    monkeypatch.chdir(keys)
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, key=path.name, passphrase=PASSPHRASE)
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert app.signer.status.state == "ready"
        kept = saved(tmp_path)["grange_key_file"]
        assert os.path.isabs(kept) and os.path.samefile(kept, path)
    monkeypatch.chdir(elsewhere)
    again = main.Frolic()
    async with again.run_test(size=SIZE) as pilot:
        await settle(again, pilot)
        await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert again.signer.status.state == "ready"


@drive
async def test_a_key_file_whose_name_is_too_long_with_its_folder_is_refused(isolated, tmp_path, monkeypatch):
    """It would be saved, and then dropped as no name of a file at the next start."""
    monkeypatch.chdir(tmp_path)
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, key="k" * Settings.KEY_FILE_MOST)
        assert "That is not the name of a file: it is too long" in screen(app)
        assert places() == [("127.0.0.1", 7788)] and not (tmp_path / "settings.json").exists()


@drive
async def test_a_passphrase_is_taken_to_the_letter(isolated, tmp_path, monkeypatch):
    taken = []
    monkeypatch.setattr(signkey, "load", lambda path, passphrase="": taken.append(passphrase) or
                        (_ for _ in ()).throw(signkey.KeyProblem("wrong passphrase", "that is not its passphrase")))
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, key="k.pem", passphrase="  hay ")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert taken == ["  hay "]


@drive
async def test_a_key_that_wants_its_passphrase_says_so_and_nothing_can_be_signed_until_it_has_it(isolated, tmp_path):
    """The grange is reached meanwhile, so that its fingerprint can be seen to."""
    path = a_folder(tmp_path, an_entry())
    a_board(grange_key_file=str(path))
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        assert app.signer.status.state == "locked" and FakeGrange.made[-1].signer.headers("GET", "/v1/agents") == {}
        await to_setup(app, pilot)
        assert "key       ✗ mira-reader-private.pem: it needs its passphrase   press g to type it" in screen(app)
        FakeGrange.answers.put(unsigned(app.signer.status))
        await until(pilot, lambda: app.grange_state == "unsigned")
        await pilot.pause(0.1)
        assert app.agents_amiss() == "agent-grange needs your key: no agents shown · s to fix"
        assert "✗ answers signed calls only, and the key here is not open: nothing is sent to it" in screen(app)
        assert "to fix    press g to type its passphrase" in screen(app)
        await ask_for(app, pilot, passphrase="not it")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        await pilot.pause(0.1)
        assert "✗ mira-reader-private.pem: that is not its passphrase   press g to type it" in screen(app)
        await ask_for(app, pilot, passphrase=PASSPHRASE)
        await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert app.signer.status.state == "ready"


@drive
async def test_a_key_that_can_put_agents_on_a_board_is_turned_away(isolated, tmp_path):
    path = a_folder(tmp_path, an_entry(kind="lead_agent", agent="mira-web"))
    a_board(grange_key_file=str(path))
    app = main.Frolic()
    async with app.run_test(size=(240, 50)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, passphrase=PASSPHRASE)
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        await pilot.pause(0.1)
        assert app.signer.status.state == "problem" and "press g to name another" in screen(app)
        assert not [name for _, name in isolated.items if name.startswith("grange-key/")]


@drive
async def test_why_a_key_is_refused_is_read_whole_in_the_log_after_other_refusals(isolated, tmp_path):
    """The key's own line is cut to one row, so the log is where the reason is read."""
    lead = a_folder(tmp_path, an_entry(kind="lead_agent", agent="mira-web"))
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        for made, phrase in enumerate((PASSPHRASE, PASSPHRASE, PASSPHRASE, "not it"), 2):
            await ask_for(app, pilot, key=str(lead), passphrase=phrase)
            await until(pilot, lambda: len(FakeGrange.made) == made)
        app.setup.draw()                                         # as the clock does each second
        await pilot.pause()
        said = " ".join(screen(app).split("p shows the pull requests")[1].split())
        assert "that is not its passphrase" in said


@drive
async def test_a_key_the_store_did_not_take_stays_open_when_only_the_address_changes(isolated, tmp_path, monkeypatch):
    path = a_folder(tmp_path, an_entry())
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        monkeypatch.setattr(isolated, "set_password", lambda *a: 1 / 0)
        await ask_for(app, pilot, key=str(path), passphrase=PASSPHRASE)
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert app.signer.status.state == "ready" and not app.signer.status.kept
        await ask_for(app, pilot, place="192.168.1.20")
        await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert app.signer.status.state == "ready" and FakeGrange.made[-1].signer.headers("GET", "/v1/agents")


@drive
async def test_a_key_stays_open_when_the_address_changes_and_the_store_does_not_answer(isolated, tmp_path, monkeypatch):
    path = a_folder(tmp_path, an_entry())
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, key=str(path), passphrase=PASSPHRASE)
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert app.signer.status.kept
        with monkeypatch.context() as locked:
            locked.setattr(isolated, "get_password", lambda *a: 1 / 0)
            await ask_for(app, pilot, place="192.168.1.20")
            await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert app.signer.status.state == "ready" and FakeGrange.made[-1].signer.headers("GET", "/v1/agents")
        assert "did not give up its passphrase again" in app.lines[-1][1]
        await ask_for(app, pilot, place="192.168.1.21")          # the store answers again: it is asked
        await until(pilot, lambda: len(FakeGrange.made) == 4)
        assert app.signer.status.state == "ready" and app.signer.status.words == ""


@drive
async def test_a_key_opened_for_a_grange_that_is_no_longer_named_starts_nothing(isolated, tmp_path, monkeypatch):
    """The store may keep the key waiting on its user, who names another grange meanwhile."""
    path, go = a_folder(tmp_path, an_entry()), threading.Event()
    real = signing.Signer.open
    monkeypatch.setattr(signing.Signer, "open", lambda self, passphrase="": (go.wait(10), real(self, passphrase))[1])
    a_board(grange_key_file=str(path))
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await pilot.pause(0.1)
        await to_setup(app, pilot)
        assert "key       opening mira-reader-private.pem…" in screen(app) and FakeGrange.made == []
        await pilot.press("g")
        await pilot.pause()
        for name, value in (("place", "192.168.1.20"), ("key", ""), ("passphrase", "")):
            box = app.screen.query_one(f"#{name}", Input)
            box.focus()
            box.value = value
            await pilot.press("enter")
        await until(pilot, lambda: FakeGrange.asked)
        go.set()
        await settle(app, pilot)
        assert places() == [("192.168.1.20", 7788)] and app.signer.status.state == "none"


def passphrases(store) -> set[str]:
    return {name for _, name in store.items if name.startswith(keychain.GRANGE_KEY)}


@drive
async def test_a_passphrase_is_forgotten_when_the_key_field_is_emptied_and_only_then(isolated, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir(), second.mkdir()
    first, second = a_folder(first, an_entry()), a_folder(second, an_entry())
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, key=str(first), passphrase=PASSPHRASE)
        await ask_for(app, pilot, key=str(second), passphrase=PASSPHRASE)
        await ask_for(app, pilot, place="192.168.1.20")
        both = {signing.secret_name(first), signing.secret_name(second)}
        assert passphrases(isolated) == both                      # another key, or another address: nothing is lost
        await ask_for(app, pilot, key=str(first))
        assert app.signer.status.state == "ready"                 # gone back to without its passphrase being typed
        await ask_for(app, pilot, key="")
        assert passphrases(isolated) == {signing.secret_name(second)} and app.signer.status.state == "none"
        assert ("agent-frolic", keychain.GITHUB_TOKEN) in isolated.items
        said = "the Keychain keeps no passphrase for mira-reader-private.pem any more"
        assert [line for _, line, _ in app.lines].count(said) == 1
        await ask_for(app, pilot, place="192.168.1.21")           # no key was named, and none is: nothing to forget
        assert [line for _, line, _ in app.lines].count(said) == 1


@drive
async def test_a_passphrase_the_store_does_not_let_go_of_is_said(isolated, tmp_path, monkeypatch):
    path = a_folder(tmp_path, an_entry())
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, key=str(path), passphrase=PASSPHRASE)
        monkeypatch.setattr(isolated, "delete_password", lambda *a: 1 / 0)
        await ask_for(app, pilot, key="")
        assert app.signer.status.state == "none" and passphrases(isolated)
        said = [(line, style) for _, line, style in app.lines if "could not forget the passphrase" in line]
        assert len(said) == 1 and "mira-reader-private.pem: the Keychain did not delete" in said[0][0]
        assert said[0][1] == main.INK and "could not forget the passphrase" in screen(app)


@drive
async def test_a_passphrase_that_is_kept_after_the_key_field_was_emptied_is_forgotten_too(isolated, tmp_path, monkeypatch):
    """The key may still be opening then, and what opens it keeps its passphrase at the end."""
    path, go = a_folder(tmp_path, an_entry()), threading.Event()
    real = signing.Signer.open
    monkeypatch.setattr(signing.Signer, "open", lambda self, passphrase="": (go.wait(10), real(self, passphrase))[1])
    a_board()
    app = main.Frolic()

    async def name(key, passphrase):                              # ask_for waits for the workers, and one is held here
        await pilot.press("g")
        await pilot.pause()
        for field, value in (("place", ""), ("key", key), ("passphrase", passphrase)):
            box = app.screen.query_one(f"#{field}", Input)
            box.focus()
            box.value = value
            await pilot.press("enter")

    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await name(str(path), PASSPHRASE)
        await name("", "")
        await until(pilot, lambda: any("keeps no passphrase" in line for _, line, _ in app.lines))
        assert not passphrases(isolated)
        go.set()
        await settle(app, pilot)
        assert not passphrases(isolated) and app.signer.status.state == "none"


# ---- what is amiss -------------------------------------------------------------------------

@drive
async def test_a_grange_that_turns_the_app_away_is_said_on_the_board_and_the_setup_says_why(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        FakeGrange.failing = GrangeError("refused", REMOVED.said, 0.01, REMOVED.why, REMOVED.fix)
        await until(pilot, lambda: len(FakeGrange.asked) >= 3)
        await pilot.pause(0.3)
        assert app.grange_state == "refused" and app.agents_amiss() == app.GRANGE_REFUSED
        assert "✗ agent-grange turns this app away: no agents shown · s to fix" in screen(app)
        assert [said for _, said, _ in app.lines].count(REMOVED.said) == 1
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "grange    ✗ turns this app away: the key of mira-reader was removed" in drawn
        assert "to fix    a new key from your group's super user: press g to name its file" in drawn


@drive
async def test_agents_already_shown_are_not_said_to_be_missing_when_a_key_is_turned_away(isolated, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(grange, "now", lambda: clock[0])
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        FakeGrange.failing = GrangeError("refused", REMOVED.said, 0.01, REMOVED.why, REMOVED.fix)
        await until(pilot, lambda: app.grange_state == "refused")
        assert app.agents_amiss() == "agent-grange turns this app away · s to fix" and app.reported
        clock[0] += grange.GRACE + 1                             # its minute is over
        await until(pilot, lambda: app.reported == ())
        assert app.agents_amiss() == app.GRANGE_REFUSED


@pytest.mark.parametrize("settings", [{"grange_host": "192.168.1.20"}, {"grange_key_file": "nowhere-private.pem"}])
@drive
async def test_a_grange_that_was_named_and_never_answers_is_amiss(isolated, settings):
    """Unlike none at all on a Mac where nobody named one."""
    a_board(**settings)
    said = "The agent-grange at 192.168.1.20:7788 cannot be reached: nothing answered in 5 seconds."
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        FakeGrange.failing = GrangeError("down", said, 0.01)
        await until(pilot, lambda: app.grange_state == "down")
        await pilot.pause(0.3)
        assert "✗ no agent-grange answers: no agents shown · s to fix" in screen(app)
        assert [style for _, line, style in app.lines if line == said] == [main.INK]
        await to_setup(app, pilot)
        drawn = screen(app)
        assert f"grange    ✗ {said}" in drawn
        assert "to fix    see that it is running and its port is open to you, or press g to name another" in drawn


@drive
async def test_with_no_grange_named_the_setup_says_how_one_elsewhere_is(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        FakeGrange.failing = GrangeError("down", "No agent-grange is running on this Mac (port 7788).", 0.01)
        await until(pilot, lambda: app.grange_state == "down")
        await to_setup(app, pilot)
        assert ("none is running on this Mac (port 7788)   agent-grange brings your team's agents onto the board · "
                "press g for one elsewhere") in screen(app)
        assert app.notice_now() == ""


@drive
async def test_in_a_window_lower_than_the_dialog_the_field_being_typed_in_is_on_screen(isolated, monkeypatch):
    monkeypatch.setenv("AGENT_FROLIC_GRANGE", "192.168.1.20")   # the dialog at its tallest
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(100, 20)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await pilot.press("g")
        await pilot.pause()
        for typed in ("192.168.1.21", "~/keys/mira-frolic-private.pem"):
            app.screen.focused.value = typed
            await pilot.pause(0.3)
            assert typed in screen(app)
            await pilot.press("enter")
        await pilot.pause(0.3)
        assert app.screen.focused.id == "passphrase" and "its passphrase" in screen(app)
        await pilot.press("x")
        await pilot.pause(0.1)
        assert "•" in screen(app)


@pytest.mark.parametrize("platform", [mac_desktop.MacDesktop, linux_desktop.LinuxDesktop])
def test_no_line_of_the_dialogs_help_is_wider_than_its_box(monkeypatch, platform):
    monkeypatch.setattr(desktop, "current", platform)
    assert max(len(line) for line in main.grange_help("192.168.100.200:17981")) <= 72


def test_a_copy_that_cannot_connect_to_a_grange_fails_its_self_check(isolated, monkeypatch, capsys):
    monkeypatch.setattr(grange_tls, "EXCHANGE", "one it does not have")
    assert main.selfcheck() == 1
    said = capsys.readouterr()
    assert "this copy cannot reach a grange: its key exchange is not the post-quantum one" in said.out + said.err


def test_a_copy_that_cannot_sign_fails_its_self_check(isolated, monkeypatch, capsys):
    monkeypatch.setattr(signkey, "cannot_sign", lambda: "the cryptography library here has no ML-DSA-44")
    assert main.selfcheck() == 1
    said = capsys.readouterr()
    assert "the cryptography library here has no ML-DSA-44" in said.out + said.err
