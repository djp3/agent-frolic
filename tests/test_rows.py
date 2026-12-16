# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts of the board that draw again only the rows that changed: what they show is what
Textual's own Static shows of the same text, and they ask for no more than what changed."""
import main
import pytest
from rich.text import Text
from rows import Rows
from standins import age, drive, settle
from test_board import a_board
from textual.app import App
from textual.geometry import Offset
from textual.selection import Selection
from textual.widgets import Static

CSS = """
Screen { background: #101010; color: #eeeeee; }
.pane { width: 24; height: 7; padding: 1 2; background: #202020;
        text-wrap: nowrap; text-overflow: ellipsis; overflow: hidden; }
.bare { width: 24; height: 4; }
"""


class Pair(App):
    """The same text twice: in a Static, and in Rows."""
    CSS = CSS

    def __init__(self, classes):
        super().__init__()
        self.how = classes

    def compose(self):
        yield Static(id="whole", classes=self.how)
        yield Rows(id="rows", classes=self.how)

    def both(self, text):
        self.query_one("#whole", Static).update(text)
        self.query_one("#rows", Rows).update(text)

    def shown(self, which):
        """What a part of the screen shows, cell by cell, and where in the text each cell says it
        is. The ink of a blank is left out: nobody sees it."""
        box, out = self.query_one(which).region, []
        for strip in self.screen._compositor.render_strips()[box.y:box.bottom]:
            row = []
            for text, style, _ in strip.crop(box.x, box.right):
                at = style.meta.get("offset")
                row += [(ch, style.bgcolor, (style.color, style.bold, style.underline) if ch.strip() else style.underline,
                         at and (at[0] + i, at[1])) for i, ch in enumerate(text)]
            out.append(row)
        return out


def styled(*rows, style=""):
    """Rows of (words, style) pieces, as the board makes them."""
    return Text("\n", style=style).join(Text.assemble(*row) for row in rows)


TEXTS = [
    styled([("one", "red")], [("two ", ""), ("three", "bold #00ff00 on #333333")], [("four", "underline")]),
    styled([("one", "red")], [("two ", ""), ("tree", "bold #00ff00 on #333333")], [("four", "underline")]),
    styled([("one", "red")], [("two ", ""), ("tree", "bold #0000ff on #333333")], [("four", "underline")]),
    styled([("a row that is much longer than its box has room for", "yellow")], [], [("", "")], [("after a blank", "")]),
    styled([("fewer", "")]),
    styled([("日本語 and more", "cyan")], [("🐓 a hen", "")], [("x", "")]),
    styled([("more", "")], *([(f"row {n}", "")] for n in range(9))),
    Text("──────────", style="#0053aa"),
    Text("──────────", style="#aa5300"),                              # the same words, in another style
    Text(""),
    Text("back\n", no_wrap=True),
]


@pytest.mark.parametrize("classes", ["pane", "bare"])
@drive
async def test_what_is_drawn_row_by_row_is_what_the_whole_would_be(classes):
    app = Pair(classes)
    async with app.run_test(size=(40, 20)) as pilot:
        for i, text in enumerate(TEXTS):
            if classes == "bare" and i == 3:
                continue                                         # with no ellipsis a Static wraps it: see below
            app.both(text)
            await pilot.pause()
            assert app.shown("#rows") == app.shown("#whole"), f"text {i}"


@drive
async def test_a_row_too_long_for_its_box_never_pushes_the_next_one_down():
    app = Pair("bare")
    async with app.run_test(size=(40, 20)) as pilot:
        app.both(TEXTS[3])
        await pilot.pause()
        words = ["".join(cell[0] for cell in row).rstrip() for row in app.shown("#rows")]
        assert words[0] and words[0] in TEXTS[3].plain and words[1:] == ["", "", "after a blank"]


@drive
async def test_a_selection_leaves_every_row_where_it_is_however_long_they_are():
    """In a window narrower than the list, its rows are cut off at the edge. With text selected the
    whole is drawn at once, and each long row was wrapped there: those below moved down, and
    a click picked another pull request than the one it was on."""
    app = Pair("bare")
    async with app.run_test(size=(40, 20)) as pilot:
        rows = app.query_one("#rows", Rows)
        rows.update(TEXTS[3])
        await pilot.pause()
        before = [[cell[0] for cell in row] for row in app.shown("#rows")]
        app.screen.selections = {rows: Selection(Offset(2, 0), Offset(5, 0))}
        await pilot.pause()
        shown = app.shown("#rows")
        assert [[cell[0] for cell in row] for row in shown] == before
        assert shown[0][3][1] != shown[0][10][1]                 # and the selection shows
        assert app.screen.get_selected_text() == "row"


@drive
async def test_only_the_rows_that_changed_are_asked_for_and_none_for_the_same_text(monkeypatch):
    app = Pair("pane")
    asked = []
    real = Rows.render_line
    monkeypatch.setattr(Rows, "render_line", lambda self, y: asked.append(y) or real(self, y))
    async with app.run_test(size=(40, 20)) as pilot:
        rows = app.query_one("#rows", Rows)

        async def after(text):
            asked.clear()
            rows.update(text)
            await pilot.pause()
            return asked[:]

        assert await after(TEXTS[0]) == [0, 1, 2]
        assert await after(TEXTS[0].copy()) == []
        assert await after(TEXTS[1]) == [1]                      # other words
        assert await after(TEXTS[2]) == [1]                      # another color
        assert await after(TEXTS[4]) == [0, 1, 2]                # fewer rows: the ones that went are cleared


@drive
async def test_text_selected_with_the_mouse_is_shown_and_can_be_copied():
    app = Pair("pane")
    async with app.run_test(size=(40, 20)) as pilot:
        app.both(TEXTS[0])
        await pilot.pause()
        for which in ("#whole", "#rows"):
            part = app.query_one(which)
            app.screen.selections = {part: Selection(Offset(1, 0), Offset(3, 1))}
            await pilot.pause()
            assert app.screen.get_selected_text() == "ne\ntwo"
            if which == "#whole":
                wanted = app.shown(which)
            else:
                assert app.shown(which) == wanted
        app.both(TEXTS[1])                                       # the text moves on under a selection
        await pilot.pause()
        assert "tree" in "".join(cell[0] for cell in app.shown("#rows")[2])
        app.screen.clear_selection()
        await pilot.pause()
        assert app.shown("#rows") == app.shown("#whole")


@drive
async def test_the_mouse_selects_on_the_board(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        rows = app.board.query_one("#map", Rows)
        y, line = next((y, row.plain) for y, row in enumerate(rows.rows) if "GraphQL client" in row.plain)
        x = line.index("GraphQL client")
        await pilot.mouse_down("#map", offset=(x, y))
        await pilot.hover("#map", offset=(x + 6, y))
        await pilot.mouse_up("#map", offset=(x + 6, y))
        await pilot.pause()
        assert app.screen.get_selected_text() == "GraphQL"


@drive
async def test_a_turn_of_a_wheel_draws_again_only_the_rows_it_is_on(isolated, monkeypatch):
    """The board is drawn eight times a second while an agent works: what stands still is not
    styled and sent again each time."""
    a_board()
    app = main.Frolic(ask_grange=False)
    async with app.run_test(size=(150, 46)) as pilot:
        await settle(app, pilot)
        for part in app.board.query(Rows):
            assert part.rows or part.id == "strip", part.id
        asked = []
        real = Rows.render_line
        monkeypatch.setattr(Rows, "render_line", lambda self, y: asked.append((self.id, y)) or real(self, y))
        layouts = []
        real_layout = type(app.board)._refresh_layout
        monkeypatch.setattr(type(app.board), "_refresh_layout",
                            lambda self, *a, **k: layouts.append(1) or real_layout(self, *a, **k))
        monkeypatch.setattr(app.board, "animate_tick", lambda: None)
        for _ in range(4):
            app.board.draw()
            await pilot.pause()
        assert len(asked) <= 8 and not layouts, asked
        before = len(asked)
        age(app, minutes=1)                                      # a minute gone by: the repositories' timers moved
        app.board.draw()
        await pilot.pause()
        assert before < len(asked) < before + 12
