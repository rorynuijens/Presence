"""
sidebar.py — The slide strip: a picture of every slide, in order.
"""

from __future__ import annotations

from collections import Counter

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, GObject, Gtk

from .handlers import connect, connect_call
from .model import Deck, parse_deck
from .resources import ui_path
from .slide_row import SlideRow
from .slides.thumbnails_render import png_ratio
from .strip_facts import RowState, carry_over, slide_facts


# How wide a thumbnail may be drawn, and where the slider starts.
#
# There is no separate slide canvas: the strip is where a slide is
# looked at, so how much room that deserves is the writer's call and not a
# constant.  Below MIN a slide is a colour swatch; above MAX the strip is
# eating the text it exists to describe.
THUMBNAIL_MIN     = 160
THUMBNAIL_MAX     = 480
THUMBNAIL_DEFAULT = 320


def thumbnail_height(width: int, ratio: float = 16 / 9) -> int:
    """How high a picture *width* wide is, in a deck with this *ratio*."""
    return round(width / ratio)


def clamp_thumbnail_width(width: int) -> int:
    """Hold a requested thumbnail width inside what the slider offers."""
    return max(THUMBNAIL_MIN, min(THUMBNAIL_MAX, int(width)))


def sidebar_width(thumbnail_width: int) -> int:
    """The strip's own width: a thumbnail plus the row margins either side."""
    return thumbnail_width + 20


@Gtk.Template(resource_path=ui_path("sidebar"))
class Sidebar(Gtk.Box):
    """
    Vertical panel showing slide thumbnails with drag-to-reorder.

    Signals:
        slide-selected   (index: int)
        slides-reordered (from_index: int, to_index: int)
    """

    __gtype_name__ = "PresenceSidebar"

    __gsignals__ = {
        "slide-selected":      (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "slides-reordered":    (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        # Emitted when the user requests a new slide after *index*
        "slide-insert-after":  (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # From a row's context menu: move it one place (index, -1 or +1),
        # copy it in after itself, or take it out of the deck.
        "slide-move":          (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "slide-duplicate":     (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "slide-delete":        (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Skip the slide, or the section it is in, or no longer.
        "slide-skip":          (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "section-skip":        (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        # Emitted while the size slider moves, with the new thumbnail width
        "thumbnail-size-changed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    _add_btn:     Gtk.Button  = Gtk.Template.Child("add_btn")
    _size_slider: Gtk.Scale   = Gtk.Template.Child("size_slider")
    _stack:       Gtk.Stack   = Gtk.Template.Child("stack")
    _list:        Gtk.ListBox = Gtk.Template.Child("list")
    _scroller:    Gtk.ScrolledWindow = Gtk.Template.Child("scroller")

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[SlideRow] = []
        #: The slide the cursor is in, as last told to scroll_to_index().
        self._followed: int = -1
        self._converting: bool = False   # tracks thumbnail-load state
        # The document the rows were last read from, so a settings change can
        # re-time them without the window handing the text over again.
        self._deck: Deck = parse_deck("")
        self._thumb_w: int = THUMBNAIL_DEFAULT
        # The deck's width over its height, read off its pictures.
        self._ratio: float = 16 / 9
        # Speaking rate the per-slide timings are quoted at.  Held here so a
        # text update can time a slide without the window handing it over on
        # every keystroke; Settings pushes changes in via set_speaking_rate().
        self._wpm: int = 110
        #: The index of the row being dragged out of this strip, or None.
        self.dragging_from: int | None = None
        # Asked for the rehearsed time of each slide, as (key, title) pairs;
        # the window owns the rehearsal and sets this (set_rehearsal_source).
        self._rehearsed_for = lambda slides: [None] * len(slides)

        self.set_size_request(sidebar_width(THUMBNAIL_DEFAULT), -1)
        self._size_slider.set_range(THUMBNAIL_MIN, THUMBNAIL_MAX)
        self._size_slider.set_value(THUMBNAIL_DEFAULT)

        connect(self._add_btn, "clicked", self._on_add_slide_clicked)
        connect(self._size_slider, "value-changed", self._on_size_slider)
        connect(self._list, "row-activated", self._on_row_activated)

        #: The rows that hold their picture ready to draw.
        self._near: set[SlideRow] = set()
        self._near_source: int | None = None
        # "changed" is the list or the window getting another height.
        view = self._scroller.get_vadjustment()
        connect_call(view, "value-changed", self._decode_near_view)
        connect_call(view, "changed", self._decode_near_view_soon)

    # ── Which pictures are ready to draw ──────────────────────────────────────

    def _decode_near_view(self) -> bool:
        """
        Unpack the pictures in view and a page to either side, and no others.

        Not waited for while scrolling: a row gets its picture before it is
        drawn, and the page beside the view keeps that to a row or two a step.
        """
        if self._near_source is not None:
            GLib.source_remove(self._near_source)
            self._near_source = None
        view = self._scroller.get_vadjustment()
        top, page = view.get_value(), view.get_page_size()
        near: set[SlideRow] = set()
        if page > 0 and self._rows:
            first = self._list.get_row_at_y(max(0, int(top - page)))
            last  = self._list.get_row_at_y(int(top + 2 * page))
            near  = set(self._rows[
                first.get_index() if first else 0:
                last.get_index() + 1 if last else len(self._rows)])
        near = {row for row in near if row.get_visible()}   # not in a fold
        for row in self._near - near:
            row.set_near(False)
        for row in near:
            row.set_near(True)
        self._near = near
        return GLib.SOURCE_REMOVE

    def _decode_near_view_soon(self) -> None:
        """The same, once rows that came, went or moved have their places."""
        if self._near_source is None:
            self._near_source = GLib.idle_add(self._on_places_known)

    def _on_places_known(self) -> bool:
        self._near_source = None
        return self._decode_near_view()

    # ── The size of the pictures ──────────────────────────────────────────────

    @property
    def thumbnail_width(self) -> int:
        """How wide a thumbnail is currently drawn."""
        return self._thumb_w

    def set_thumbnail_size(self, width: int, notify: bool = True) -> None:
        """
        Draw thumbnails *width* pixels across, and size the strip to match.

        No re-rendering happens here.  Pictures are rasterized once at the
        largest size the slider can ask for and scaled down by GtkPicture, so
        dragging the slider is a relayout rather than a rebuild of the deck —
        which is the whole reason the size can be a slider at all.

        *notify* is False when applying a stored setting, which is reading
        the preference rather than changing it.
        """
        width = clamp_thumbnail_width(width)
        if width == self._thumb_w:
            return
        self._thumb_w = width
        self._size_rows()
        self.set_size_request(sidebar_width(width), -1)
        if self._size_slider.get_value() != width:
            self._size_slider.set_value(width)
        if notify:
            self.emit("thumbnail-size-changed", width)

    def _size_rows(self) -> None:
        height = thumbnail_height(self._thumb_w, self._ratio)
        for row in self._rows:
            row.set_display_size(self._thumb_w, height)

    def _follow_ratio(self, png: bytes | None) -> None:
        """Give every row the shape of *png*, a picture of one of the slides."""
        ratio = png_ratio(png)
        if ratio is not None and abs(ratio - self._ratio) > 0.01:
            self._ratio = ratio
            self._size_rows()

    def _on_size_slider(self, scale: Gtk.Scale) -> None:
        self.set_thumbnail_size(int(scale.get_value()))

    # ── Timings ───────────────────────────────────────────────────────────────

    def set_speaking_rate(self, wpm: int) -> None:
        """Re-time every slide at a new words-per-minute setting."""
        if wpm == self._wpm:
            return
        self._wpm = wpm
        self._restate()

    def set_rehearsal_source(self, rehearsed_for) -> None:
        """Where the rehearsed times come from: (key, title) pairs in, seconds out."""
        self._rehearsed_for = rehearsed_for
        self._restate()

    def refresh_rehearsal(self) -> None:
        """A rehearsal has been recorded or undone; quote its times."""
        self._restate()

    def _restate(self) -> None:
        """
        Re-say every row's timing line from the document already read.

        Each row gets its reveal count and rehearsed time as well as its
        timing, so a new speaking rate does not drop them.
        """
        facts = slide_facts(self._deck, self._wpm)
        rehearsed = self._rehearsed_times(facts)
        for row, f, secs in zip(self._rows, facts, rehearsed):
            row.set_stats(f.timing, f.steps, secs)

    def _rehearsed_times(self, facts: list) -> list:
        times = self._rehearsed_for([(f.rkey, f.title) for f in facts])
        return list(times) + [None] * (len(facts) - len(times))

    # ── What the strip shows ──────────────────────────────────────────────────

    def set_converting(self, converting: bool) -> None:
        """
        Spin the rows a build is actually going to change.

        A slide that has not moved since the last build is not waiting for
        anything, and its picture is already right, so only the rows that
        will change say a build is coming.
        """
        self._converting = converting
        for row in self._rows:
            row.set_converting(converting and row.is_stale())

    def update_from_deck(self, deck: Deck) -> None:
        """
        Show what the document says now, keeping the pictures.

        Called on every pause in typing.  Titles, timings and the script
        indicator come straight out of the text, so they are never behind;
        the pictures are carried across from the rows already on screen by
        :func:`carry_over`, which matches on slide content rather than on
        position.
        """
        self._deck = deck
        facts   = slide_facts(deck, self._wpm)
        carried = carry_over(self._row_states(), [f.key for f in facts])
        self._apply(facts,
                    [c.thumbnail for c in carried],
                    [c.stale     for c in carried],
                    [c.overflow  for c in carried],
                    [c.folded    for c in carried])

    def update_from_conversion(self, slide_info: list[dict], thumbnails: list,
                               deck: Deck, wpm: int = 110) -> int:
        """
        Show the deck a build just made, and return how many slides overflow.

        *deck* is the document the build was made from rather than
        the one being typed now, so every picture lands beside the words it
        was rendered from.  The window follows this with the live text when
        the two have drifted apart.
        """
        self._wpm  = wpm
        self._deck = deck
        facts = slide_facts(deck, wpm)

        # Overflow is measured from the laid-out page rather than guessed:
        # every build reports the line where each slide runs out of room,
        # and None when it fits.  `clipped` as well as the fold: a slide
        # that breaks cleanly at the page edge has nothing crossing its own
        # first page, so the fold alone would leave the one slide that
        # actually lost content unbadged.
        overflows = [info.get("fold_line") is not None or bool(info.get("clipped"))
                     for info in slide_info]

        self._follow_ratio(next((png for png in thumbnails if png), None))

        # Everything here came out of one build, so nothing on screen is
        # older than the text beside it.  Only what is folded is the writer's.
        carried = carry_over(self._row_states(), [f.key for f in facts])
        return self._apply(facts, thumbnails,
                           [False] * len(facts), overflows,
                           [c.folded for c in carried])

    def set_live_slide(self, index: int, png: bytes, fold_line) -> None:
        """
        Replace one row's picture with a fresh render of the slide being edited.

        The live render has already laid this slide out with the engine that
        makes the deck, so the strip shows that result directly: the row the
        writer is working on stops waiting for a build, and its overflow badge
        is measured rather than remembered.
        """
        if not (0 <= index < len(self._rows)):
            return
        self._follow_ratio(png)
        row = self._rows[index]
        row.set_thumbnail(png)
        row.set_overflow(fold_line is not None)
        row.set_stale(False)
        row.set_converting(False)

    def _update_stack(self) -> None:
        """Switch between empty state and list depending on row count."""
        self._stack.set_visible_child_name("list" if self._rows else "empty")

    def _row_states(self) -> list:
        """The rows on screen, as :func:`carry_over` needs to see them."""
        return [
            RowState(key=row.key, thumbnail=row.get_thumbnail(),
                     stale=row.is_stale(), overflow=row.is_overflow(),
                     folded=row.folded)
            for row in self._rows
        ]

    def _make_rows(self, count: int) -> None:
        """
        Grow or shrink the strip to *count* rows, reusing the ones that fit.

        Rows are widgets with a selection and a scroll position attached, and
        the strip is refreshed on every pause in typing; tearing all of them
        down each time would drop the selection and jump the list.
        """
        while len(self._rows) > count:
            self._list.remove(self._rows.pop())
        while len(self._rows) < count:
            row = SlideRow(len(self._rows) + 1, self)
            row.set_display_size(
                self._thumb_w, thumbnail_height(self._thumb_w, self._ratio))
            self._list.append(row)
            self._rows.append(row)

    def _apply(self, facts: list, thumbnails: list,
               stale: list, overflows: list, folded: list) -> int:
        """Put *facts* on screen and return how many slides overflow."""
        self._make_rows(len(facts))
        sizes = Counter(f.section for f in facts)
        rehearsed = self._rehearsed_times(facts)

        for i, f in enumerate(facts):
            row = self._rows[i]
            row.key = f.key
            row.set_number(i + 1)
            row.set_title(f.title)
            row.set_stats(f.timing, f.steps, rehearsed[i], f.has_notes)
            row.set_thumbnail(thumbnails[i] if i < len(thumbnails) else None)
            row.set_overflow(bool(overflows[i]) if i < len(overflows) else False)
            is_stale = bool(stale[i]) if i < len(stale) else False
            row.set_stale(is_stale)
            row.set_converting(self._converting and is_stale)
            row.set_section(f.section, sizes[f.section])
            row.set_folded(folded[i])
            row.set_skipped(f.skipped, f.asks_skip, f.section_skipped)
            row.update_menu(len(facts))
        self._show_unfolded()

        # A build of an older text can take the selected row away for a moment.
        if self._list.get_selected_row() is None and 0 <= self._followed < len(facts):
            self.select_row_quietly(self._row_showing(self._followed))

        self._update_stack()
        self._decode_near_view_soon()
        return sum(1 for o in overflows[:len(facts)] if o)

    # ── Folding a section ─────────────────────────────────────────────────────

    def fold(self, index: int, folded: bool) -> None:
        """Fold the section slide *index* is in, or show all of it."""
        start = self._rows[index].section
        if start is None or self._rows[start].folded == folded:
            return
        self._rows[start].set_folded(folded)
        focused = self._list.get_focus_child()
        self._show_unfolded()
        # What was selected or had the keyboard may have gone into the fold.
        selected = self._list.get_selected_row()
        if selected is not None and not selected.get_visible():
            self.select_row_quietly(self._rows[start])
        if focused is not None and not focused.get_visible():
            self._rows[start].grab_focus()
        self._decode_near_view_soon()

    def _show_unfolded(self) -> None:
        """Show every row that is not inside a folded section."""
        for index, row in enumerate(self._rows):
            row.set_visible(self._row_showing(index) is row)

    def _row_showing(self, index: int) -> SlideRow:
        """The row of slide *index*, or of the folded section it is in."""
        row = self._rows[index]
        if row.section is None or row.section >= len(self._rows):
            return row
        start = self._rows[row.section]
        return start if start.folded else row

    def _last_of(self, index: int) -> int:
        """The last slide row *index* stands for: more than one if it is folded."""
        if not self._rows[index].folded:
            return index
        return max(i for i, row in enumerate(self._rows) if row.section == index)

    # ── Selection ─────────────────────────────────────────────────────────────

    def scroll_to_index(self, index: int) -> None:
        """
        Scroll the list so the row at *index* is visible, and select it,
        without emitting slide-selected (cursor sync must not cause re-entry).
        Called by the settle clock when the cursor has moved.
        """
        self._followed = index
        if not (0 <= index < len(self._rows)):
            return
        row = self._row_showing(index)
        # Block the row-activated signal so scrolling programmatically does
        # not trigger _on_row_activated and cause an editor scroll loop.
        self._list.handler_block_by_func(self._on_row_activated)
        try:
            self._list.select_row(row)
        finally:
            self._list.handler_unblock_by_func(self._on_row_activated)
        # On idle, when a row that was only just added has its place.
        GLib.idle_add(self._scroll_row_into_view, row)

    def _scroll_row_into_view(self, row: Gtk.ListBoxRow) -> bool:
        """Scroll *row* into the visible viewport of the list."""
        placed, bounds = row.compute_bounds(self._list)
        if not placed or bounds.get_height() == 0:
            return GLib.SOURCE_REMOVE
        adj = self._scroller.get_vadjustment()
        row_top    = bounds.get_y()
        row_bottom = row_top + bounds.get_height()
        view_top    = adj.get_value()
        view_bottom = view_top + adj.get_page_size()
        if row_top < view_top:
            adj.set_value(row_top)
        elif row_bottom > view_bottom:
            adj.set_value(row_bottom - adj.get_page_size())
        return GLib.SOURCE_REMOVE

    def select_row_quietly(self, row) -> None:
        """Mark *row* selected without telling the window to scroll to it."""
        self._list.select_row(row)

    def focus_slide(self, index: int) -> None:
        """
        Give the keyboard to the slide at *index*.

        A row stays where it is and shows another slide, so the focus has to
        follow a slide that moved for the next key to act on the same one.
        """
        if 0 <= index < len(self._rows):
            if self._row_showing(index).index != index:
                self.fold(index, False)
            self.scroll_to_index(index)
            self._rows[index].grab_focus()

    def selected_index(self) -> int:
        """Return the 0-based index of the selected slide, or -1."""
        row = self._list.get_selected_row()
        if isinstance(row, SlideRow):
            return row.index
        return len(self._rows) - 1   # default: after last slide

    def _on_add_slide_clicked(self, *_args) -> None:
        """Ask for a new slide after the selected one, or its folded section."""
        after = self.selected_index()
        if after >= 0:
            after = self._last_of(after)
            self.fold(after, False)     # or the new slide would not be seen
        self.emit("slide-insert-after", after)

    def _on_row_activated(self, _list, row) -> None:
        if isinstance(row, SlideRow):
            self.emit("slide-selected", row.index)

    # ── Dragging ──────────────────────────────────────────────────────────────

    def drop_on(self, from_index: int, target: SlideRow, below: bool) -> None:
        """
        The row at *from_index* was dropped on *target*'s upper or lower half.

        The target's place is looked up in the live list, because its own
        index can be behind if a reorder had not finished renumbering when
        another drag began.
        """
        to_index = (self._rows.index(target) if target in self._rows
                    else target.index)
        if below:
            to_index = self._last_of(to_index) + 1
        # What is dropped into a fold, or dragged out of the top of one, has
        # to be seen to arrive.
        self.fold(from_index, False)
        self.fold(self._rows.index(target) if target in self._rows
                  else to_index, False)
        # That is a place between the rows as they are now.  Taking the row
        # out first moves everything after it up by one.
        if to_index > from_index:
            to_index -= 1
        self._reorder(from_index, to_index)

    def _reorder(self, from_index: int, to_index: int) -> None:
        """
        Move the row at *from_index* to *to_index* in both the data list
        and the Gtk.ListBox widget.

        Uses a full rebuild of the ListBox order rather than partial removes
        to ensure the widget order always matches self._rows.
        """
        if from_index == to_index:
            return
        if not (0 <= from_index < len(self._rows)):
            return
        if not (0 <= to_index < len(self._rows)):
            return

        # Update data list
        row = self._rows.pop(from_index)
        self._rows.insert(to_index, row)

        # Rebuild ListBox order by removing all rows then re-appending in
        # the correct sequence.  This is O(n) but n is always small and
        # provably correct regardless of direction.
        for r in self._rows:
            self._list.remove(r)
        for r in self._rows:
            self._list.append(r)

        # Renumber
        for i, r in enumerate(self._rows):
            r.set_number(i + 1)
            r.update_menu(len(self._rows))

        self._decode_near_view_soon()
        self.emit("slides-reordered", from_index, to_index)
