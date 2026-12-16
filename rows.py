# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""A part of the board that draws again only the rows that changed.

The board is drawn from scratch several times a second: that keeps it simple, and a wheel
turns. Most of what comes out is what is there already. Textual's own Static takes each
update as a wholly new content: it styles every row of it, lays the screen out again and
sends every row to the terminal, which paints them all. For a wheel of one cell that was
well over half the work the app did, and all the terminal's."""
from __future__ import annotations

from itertools import zip_longest

from rich.text import Text
from textual.geometry import Region
from textual.strip import Strip
from textual.visual import Visual, visualize
from textual.widget import Widget


def same(was: Text | None, now: Text | None) -> bool:
    """Whether two rows look the same. (Rich compares the words and the styles laid on them,
    not the style the whole has.)"""
    if was is None or now is None:
        return was is now
    return was == now and was.style == now.style


class Rows(Widget, inherit_bindings=False):
    """Rows of text, set whole with `update`. Its size is the style sheet's to say, never the
    text's: an update asks for no layout. And a row is one row of the screen, however long: one
    that has no room is cut off, or those below it would move. It takes both rules: a row that
    is not wrapped is still folded onto the next, unless it is clipped."""
    DEFAULT_CSS = "Rows { text-wrap: nowrap; text-overflow: clip; }"

    def __init__(self, *, id: str | None = None, classes: str | None = None) -> None:
        super().__init__(id=id, classes=classes)
        self.text = Text()
        self.rows: list[Text] = []

    def update(self, text: Text) -> None:
        before, self.text, self.rows = self.rows, text, list(text.split("\n", allow_blank=True))
        changed = [y for y, (was, now) in enumerate(zip_longest(before, self.rows)) if not same(was, now)]
        if changed:
            self.refresh(*(Region(0, y, max(1, self.size.width), 1) for y in changed))

    def render(self) -> Text:
        """The whole, for Textual: it copies a selection from it, and draws one over it."""
        return self.text

    def render_line(self, y: int) -> Strip:
        """One row, as Textual would have drawn it in the whole. It asks for the rows that
        `update` said had changed, and keeps the others."""
        if self.text_selection is not None:
            return super().render_line(y)                  # a selection runs through the rows: the whole is drawn
        width, style = self.size.width, self.visual_style
        if y >= len(self.rows):
            return Strip.blank(width, style.rich_style)
        drawn = Visual.to_strips(self, visualize(self, self.rows[y]), width, 1, style)
        # Each cell says where in the text it is, which is how a press of the mouse finds where
        # a selection starts. Drawn alone, every row would say it is the first.
        return drawn[0].apply_offsets(0, y) if drawn else Strip.blank(width, style.rich_style)
