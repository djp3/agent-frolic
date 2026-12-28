# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""A person sees to a grange's fingerprint: the setup's k, what it asks, and what the setup and
the board say until it is done."""
import json

import pytest

import grange
import main
from board import fit_hints
from grange import GrangeError, not_held
from settings import Settings
from standins import FakeGrange, drive, screen, settle, team, to_setup, until
from test_grange import PICTURE, answering, serve      # noqa: F401 (serve: a fixture)
from test_grange_setup import SIZE, THE_TEAM, a_board, ask_for
from test_signkey import PASSPHRASE, a_folder, an_entry
from tls_standins import HELD, TlsKey

NEW, OLD = "sha256:" + "5be1" * 16, "sha256:" + "0a9f" * 16
HERE, THERE = "127.0.0.1:7788", "192.168.1.20:7788"


def kept(tmp_path) -> dict:
    return json.loads((tmp_path / "settings.json").read_text()).get("grange_tls_keys")


def soon(wrong: GrangeError) -> GrangeError:
    wrong.retry = 0.01
    return wrong


async def shows(app, pilot, wrong: GrangeError) -> None:
    """The grange that is asked now shows that fingerprint, and the setup has it."""
    FakeGrange.answers.put(wrong)
    await until(pilot, lambda: app.grange_wrong is wrong)
    await pilot.pause(0.1)


async def press_k(app, pilot) -> str:
    await pilot.press("k")
    await pilot.pause(0.1)
    return screen(app)


@drive
async def test_the_first_time_nothing_is_shown_until_the_fingerprint_is_confirmed_and_then_at_once(isolated, tmp_path):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        assert FakeGrange.made[0].held == ""
        await shows(app, pilot, not_held(NEW))
        assert app.agents_amiss() == app.GRANGE_UNCONFIRMED
        assert "✗ agent-grange is to be confirmed: no agents shown · s to fix" in screen(app)
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "grange    ? shows a fingerprint that nobody has confirmed yet: nothing is sent to it" in drawn
        assert "to fix    press k to compare it with the one its user has, and confirm it" in drawn
        drawn = await press_k(app, pilot)
        assert "Is this the grange's fingerprint?" in drawn and "y they are the same: confirm it · n not now" in drawn
        assert NEW in drawn, "whole, on a line of its own"
        assert "the TLS key that make up prints in agent-grange on this Mac" in " ".join(drawn.replace("│", " ").split())
        await pilot.press("n")
        await pilot.pause(0.1)
        assert app.grange_held() == "" and len(FakeGrange.made) == 1
        await press_k(app, pilot)
        await pilot.press("y")
        await until(pilot, lambda: len(FakeGrange.made) == 2 and FakeGrange.asked[-1] == (7788, None))
        assert FakeGrange.made[1].held == NEW and kept(tmp_path) == {HERE: NEW}
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.1)
        assert "✓ answers on 127.0.0.1:7788 as djp3 · you confirmed its fingerprint: k shows it" in screen(app)
        assert app.agents_amiss() == ""
        assert f"the fingerprint of the agent-grange on this Mac was confirmed: {NEW}" in [line for _, line, _ in app.lines]


def test_the_key_is_among_the_setups_hints_and_the_first_to_go_in_a_narrower_window():
    """The setup's own lines name it whenever there is a fingerprint to see to."""
    assert "k Fingerprint" in fit_hints(main.SETUP_HINTS, main.SETUP_LEFT_OUT_FIRST, 182).plain
    narrower = fit_hints(main.SETUP_HINTS, main.SETUP_LEFT_OUT_FIRST, 181).plain
    assert "Fingerprint" not in narrower and "g Grange" in narrower and "W " in narrower


@drive
async def test_a_grange_on_another_computer_is_compared_with_what_its_user_sent(isolated):
    a_board(grange_host="192.168.1.20")
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await shows(app, pilot, not_held(NEW))
        drawn = " ".join((await press_k(app, pilot)).replace("│", " ").split())
        assert ("Compare it with the one its user sent you, by a way nobody on the network can change: in person, by "
                "voice, or in a message you both trust.") in drawn and "make up" not in drawn


@drive
async def test_another_fingerprint_than_the_confirmed_one_shows_both_and_the_old_one_goes_first(isolated, tmp_path):
    """Forgetting the old one confirms nothing: the new one is asked about as the first was."""
    a_board(grange_host="192.168.1.20", grange_tls_keys={THERE: OLD, HERE: OLD})
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        assert FakeGrange.made[0].held == OLD
        await shows(app, pilot, not_held(NEW, OLD))
        assert app.agents_amiss() == app.GRANGE_CHANGED
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "grange    ✗ shows another fingerprint than the one you confirmed: nothing is sent to it" in drawn
        assert "to fix    press k to see both, and what to do" in drawn
        drawn = await press_k(app, pilot)
        assert OLD in drawn and NEW in drawn and "The grange shows another fingerprint" in drawn
        assert "Forget the old one only if the grange's user says that the key is new." in " ".join(
            drawn.replace("│", " ").split())
        await pilot.press("y")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert FakeGrange.made[1].held == "" and kept(tmp_path) == {HERE: OLD}, "only this grange's"
        await shows(app, pilot, not_held(NEW))
        assert "Is this the grange's fingerprint?" in await press_k(app, pilot)
        await pilot.press("y")
        await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert FakeGrange.made[2].held == NEW and kept(tmp_path) == {HERE: OLD, THERE: NEW}


@drive
async def test_when_the_confirmed_grange_is_back_it_goes_on_by_itself(isolated, tmp_path):
    a_board(grange_tls_keys={HERE: OLD})
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        FakeGrange.failing = soon(not_held(NEW, OLD))
        await until(pilot, lambda: app.grange_state == "changed")
        assert app.reported and app.agents_amiss() == "agent-grange shows another fingerprint · s to fix"
        FakeGrange.failing = None
        FakeGrange.answers.put(team(*THE_TEAM, cursor=2))
        await until(pilot, lambda: app.grange_state == "ok")
        assert app.agents_amiss() == "" and len(FakeGrange.made) == 1 and kept(tmp_path) == {HERE: OLD}
        assert [line for _, line, _ in app.lines].count(not_held(NEW, OLD).said) == 1


@drive
async def test_a_fingerprint_confirmed_by_mistake_can_be_forgotten_and_the_agents_go_with_it(isolated, tmp_path):
    a_board(grange_tls_keys={HERE: OLD})
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        await to_setup(app, pilot)
        drawn = await press_k(app, pilot)
        assert "Forget the grange's fingerprint?" in drawn and OLD in drawn
        await pilot.press("escape")
        await pilot.pause(0.1)
        assert app.reported and kept(tmp_path) == {HERE: OLD}
        await press_k(app, pilot)
        await pilot.press("y")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert FakeGrange.made[0].closed.is_set() and FakeGrange.made[1].held == ""
        assert app.reported == () and kept(tmp_path) == {}


@pytest.mark.parametrize("meanwhile", ["another is shown", "the confirmed one is back"])
@drive
async def test_only_the_fingerprint_that_was_on_the_screen_is_acted_on(isolated, tmp_path, meanwhile):
    before = {HERE: OLD}
    a_board(grange_tls_keys=dict(before))
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await shows(app, pilot, soon(not_held(NEW, OLD)))
        await press_k(app, pilot)
        if meanwhile == "another is shown":
            await shows(app, pilot, soon(not_held(HELD, OLD)))
        else:
            FakeGrange.answers.put(team(*THE_TEAM))
            await until(pilot, lambda: app.reported)
        await pilot.press("y")
        await pilot.pause(0.2)
        assert kept(tmp_path) == before and len(FakeGrange.made) == 1
        assert any("nothing was changed: the grange no longer shows what was on the screen" in line
                   for _, line, _ in app.lines)


@drive
async def test_the_fingerprint_to_confirm_is_the_one_the_grange_shows_now(isolated):
    """Its key is made anew, or it is stopped, before anybody has confirmed the first."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await shows(app, pilot, soon(not_held(OLD)))
        assert OLD in await press_k(app, pilot)
        await pilot.press("n")
        await shows(app, pilot, soon(not_held(NEW)))
        drawn = await press_k(app, pilot)
        assert NEW in drawn and OLD not in drawn
        await pilot.press("n")
        await shows(app, pilot, soon(GrangeError("down", "No agent-grange is running on this Mac (port 7788).")))
        assert app.agents_amiss() == "" and "nobody has confirmed" not in screen(app).split("log")[0]
        await press_k(app, pilot)
        assert not app.in_dialog() and app.grange_held() == "" and len(FakeGrange.made) == 1


@pytest.mark.parametrize("meanwhile", ["another is shown", "it does not answer"])
@drive
async def test_the_fingerprint_that_was_compared_is_the_one_confirmed(isolated, tmp_path, meanwhile):
    """Comparing takes a while. Whatever the grange does by the end of it, what a person said is
    right is what was on the screen, and the grange is held to that."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await shows(app, pilot, soon(not_held(NEW)))
        assert NEW in await press_k(app, pilot)
        await shows(app, pilot, soon(not_held(OLD) if meanwhile == "another is shown" else
                                     GrangeError("trouble", "The agent-grange on this Mac did not answer.")))
        await pilot.press("y")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert FakeGrange.made[1].held == NEW and kept(tmp_path) == {HERE: NEW}


@drive
async def test_k_says_so_when_there_is_no_fingerprint_yet(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await press_k(app, pilot)
        assert not app.in_dialog()
        assert "the agent-grange on this Mac has shown no fingerprint to confirm" in [line for _, line, _ in app.lines]


@drive
async def test_each_grange_is_held_to_its_own_and_one_confirmed_stays_so(isolated, tmp_path, monkeypatch):
    a_board(grange_tls_keys={HERE: OLD})
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, place="https://192.168.1.20")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert (FakeGrange.made[1].host, FakeGrange.made[1].held) == ("192.168.1.20", "")
        await ask_for(app, pilot, place="")
        await until(pilot, lambda: len(FakeGrange.made) == 3)
        assert FakeGrange.made[2].held == OLD and kept(tmp_path) == {HERE: OLD}


@drive
async def test_an_address_that_is_not_encrypted_is_refused_with_the_one_to_give(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, place="http://192.168.1.20:7788")
        assert ("That names no grange: http:// is not encrypted, and no grange is asked without that: give it as "
                "https://") in " ".join(screen(app).replace("│", " ").split())
        assert [there.host for there in FakeGrange.made] == ["127.0.0.1"]


@drive
async def test_a_fingerprint_that_cannot_be_saved_holds_for_the_run_and_that_is_said(isolated, monkeypatch):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await shows(app, pilot, not_held(NEW))
        monkeypatch.setattr(Settings, "save", lambda self: False)
        await press_k(app, pilot)
        await pilot.press("y")
        await until(pilot, lambda: len(FakeGrange.made) == 2)
        assert FakeGrange.made[1].held == NEW
        assert any("that was not saved, and holds for this run alone" in line for _, line, _ in app.lines)


@pytest.mark.parametrize("size", [(80, 24), (100, 30)])
@drive
async def test_a_fingerprint_is_never_cut_in_a_small_window(isolated, size):
    """It is what a person compares: 71 characters, every one of them on the screen."""
    a_board(grange_tls_keys={HERE: OLD})
    app = main.Frolic()
    async with app.run_test(size=size) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await shows(app, pilot, not_held(NEW, OLD))
        drawn = await press_k(app, pilot)
        assert OLD in drawn and NEW in drawn and "y forget the old one · n leave it" in drawn


@drive
async def test_from_the_first_fingerprint_to_the_agents_with_an_encrypted_grange(
        isolated, tmp_path, monkeypatch, serve):                                                   # noqa: F811
    """The app's own client and a key's file, against a grange's port: nothing arrives there until
    the fingerprint is confirmed, and what does then is signed. Then the grange has another key."""
    monkeypatch.setattr(main, "Grange", grange.Grange)
    monkeypatch.setattr(grange, "RETRY_SOON", 0.05)
    stand_in = serve(lambda path: (stand_in.hold.wait(20) if "after" in path else None, answering(PICTURE)(path))[1])
    a_board(grange_port=stand_in.port, grange_key_file=str(a_folder(tmp_path, an_entry())))
    app = main.Frolic()
    async with app.run_test(size=SIZE) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        await ask_for(app, pilot, passphrase=PASSPHRASE)
        await until(pilot, lambda: app.signer.status.state == "ready" and app.grange_state == "unconfirmed")
        assert HELD in await press_k(app, pilot) and stand_in.asked == []
        await pilot.press("y")
        await until(pilot, lambda: app.reported)
        assert stand_in.asked[0] == "/v1/agents" and stand_in.came_with[0]["Grange-Signer-Id"] == "mira-reader"
        await until(pilot, lambda: len(stand_in.asked) == 2)
        stand_in.server.key = other = TlsKey()
        stand_in.hold.set()                                      # the held question is answered, and the next is not asked
        await until(pilot, lambda: app.grange_state == "changed")
        asked = len(stand_in.asked)
        await pilot.pause(0.3)
        assert app.grange_wrong.shown == other.hash and len(stand_in.asked) == asked
