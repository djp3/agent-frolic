# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""A board nobody can see draws nothing. Its window says when that is (macos/Sources, linux/host.py)
with two keys that no keyboard has."""
import importlib.util
import re
import time
from pathlib import Path

from textual import events
from textual._xterm_parser import XTermParser
from textual.drivers.headless_driver import HeadlessDriver

import main
from standins import FakePulls, age, drive, screen, settle, to_setup
from test_board import a_board, approved, ask, line
from test_pulls import node

ROOT = Path(__file__).resolve().parent.parent


def says(app, sent: str) -> None:
    """The window sends the board some bytes, as its terminal would."""
    for event in XTermParser().feed(sent):
        app.post_message(event)


GONE, BACK = "\x1b[57397u", "\x1b[57398u"


def counted(monkeypatch, screen_) -> list:
    """Every time a screen is drawn from now on."""
    draws, real = [], screen_.draw
    monkeypatch.setattr(screen_, "draw", lambda: draws.append(time.monotonic()) or real())
    return draws


def test_both_windows_send_the_keys_the_board_listens_for():
    spec = importlib.util.spec_from_file_location("sight_host", ROOT / "linux" / "host.py")
    host = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(host)
    assert (host.OUT_OF_SIGHT.decode(), host.IN_SIGHT.decode()) == (GONE, BACK)
    mac = (ROOT / "macos" / "Sources" / "AgentFrolic" / "AppDelegate.swift").read_text()
    seen, gone = re.search(r'inSight \? "(.+?)" : "(.+?)"\)\.utf8', mac).groups()
    assert (gone.replace("\\u{1b}", "\x1b"), seen.replace("\\u{1b}", "\x1b")) == (GONE, BACK)
    assert [e.key for e in XTermParser().feed(GONE + BACK)] == [main.OUT_OF_SIGHT, main.IN_SIGHT]


@drive
async def test_out_of_sight_nothing_is_drawn_and_back_in_sight_it_is_drawn_at_once(isolated, monkeypatch):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        draws = counted(monkeypatch, app.board)
        app.board.moving = True                                   # an agent is at work: a wheel turns
        await pilot.pause(0.6)
        assert len(draws) >= 3
        says(app, GONE)
        await pilot.pause()
        draws.clear()
        await pilot.pause(1.2)                                    # past a tick of the clock too
        assert draws == [] and not app.in_sight
        says(app, BACK)
        await pilot.pause()
        assert len(draws) >= 1 and app.in_sight


@drive
async def test_out_of_sight_github_is_read_as_ever_and_the_board_comes_back_with_what_came(isolated, monkeypatch):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        says(app, GONE)
        await pilot.pause()
        draws = counted(monkeypatch, app.board)
        nodes = FakePulls.open_["djp3/agent-frolic"]                          # bob approves 12
        nodes[0] = dict(nodes[0], reviewRequests={"nodes": []}, reviewDecision="APPROVED",
                        latestOpinionatedReviews=approved("bob"))
        nodes.append(node(20, "late", author={"login": "mira"}, title="Came meanwhile", reviewRequests=ask("djp3")))
        FakePulls.asked.clear()
        age(app)
        app.tick()
        await settle(app, pilot)
        app.tick()
        assert "djp3/agent-frolic" in FakePulls.asked and draws == []
        assert "✓ bob" not in line(app, "#12 GraphQL")
        noticed = dict(app.board.entered)
        assert ("djp3/agent-frolic", 20) in noticed               # what joined the list was noticed then,
        says(app, BACK)
        await pilot.pause()
        assert "✓ bob" in line(app, "#12 GraphQL") and "Came meanwhile" in screen(app)
        assert app.board.entered == noticed                       # not as the window came back


@drive
async def test_the_title_is_kept_up_out_of_sight(isolated, monkeypatch):
    """The Dock and the window lists show it whether or not the window can be seen."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        says(app, GONE)
        await pilot.pause()
        written = []
        monkeypatch.setattr(HeadlessDriver, "write", lambda self, data: written.append(data))
        app.store.show("djp3/quiet-one", False)
        app.tick()
        assert main.title_sequence(main.window_title(2)) in written


@drive
async def test_the_setup_rests_too(isolated, monkeypatch):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        says(app, GONE)
        await pilot.pause()
        draws = counted(monkeypatch, app.setup)
        app.say("something happened meanwhile")
        app.tick()
        assert draws == []
        says(app, BACK)
        await pilot.pause()
        assert draws and "something happened meanwhile" in screen(app)


@drive
async def test_whoever_types_or_clicks_sees_the_board_whatever_the_window_said(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        for act in (lambda: pilot.press("down"), lambda: pilot.click("#map", offset=(60, 4))):
            says(app, GONE)
            await pilot.pause()
            assert not app.in_sight
            await act()
            assert app.in_sight


@drive
async def test_the_windows_word_is_not_taken_for_the_user_typing(isolated):
    """Textual takes any key for a sign that the app is in front, where a pointer at rest brings
    up a pull request's history. And no screen, and no dialog's box, hears of these two."""
    a_board()
    app = main.Frolic()
    heard = []
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        app.post_message(events.AppBlur())
        await pilot.pause()
        assert not app.app_focus
        app.board.on_key = heard.append
        says(app, GONE)
        says(app, BACK)
        await pilot.pause()
        assert app.in_sight and not app.app_focus and heard == []
