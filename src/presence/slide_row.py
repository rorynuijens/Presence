"""
slide_row.py — One slide in the strip.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk

from .app_utils import png_bytes_to_texture
from .handlers import connect, connect_call, loosely
from .i18n import _, ngettext
from .resources import ui_path
from .slides.script import Timing

if TYPE_CHECKING:                       # imported for the annotations only
    from .sidebar import Sidebar


def _strip_time(seconds: int) -> str:
    """``45s``, ``1m 05s`` — how the strip quotes a time, estimated or rehearsed."""
    if seconds < 60:
        # Translators: a short time on the slide strip, "45s".
        return _("{seconds}s").format(seconds=seconds)
    m, s = divmod(seconds, 60)
    # Translators: a short time on the slide strip, "1m 05s".
    return _("{minutes}m {seconds:02d}s").format(minutes=m, seconds=s)


_css_provider_registered = False


def _ensure_css_provider(display) -> None:
    global _css_provider_registered
    if _css_provider_registered:
        return
    css = Gtk.CssProvider()
    css.load_from_string(
        # A shadow takes no room, so nothing moves under the pointer.
        ".drop-above, .drop-below { border-radius: 0; }"
        ".drop-above { box-shadow: inset 0 3px @accent_color; }"
        ".drop-below { box-shadow: inset 0 -3px @accent_color; }"
        ".slide-mark { background: @popover_bg_color; border-radius: 6px;"
        " padding: 2px 5px; }"
        ".fold-section { min-width: 22px; min-height: 22px; padding: 0; }"
    )
    Gtk.StyleContext.add_provider_for_display(
        display,
        css,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _css_provider_registered = True


@Gtk.Template(resource_path=ui_path("slide-row"))
class SlideRow(Gtk.ListBoxRow):
    """A slide's picture, number, title and timing, with drag-and-drop."""

    __gtype_name__ = "PresenceSlideRow"

    # How far a picture is faded when it is older than the words beside it.
    # Gentle, because the badge is what says so: a slide on a white theme
    # barely reads as dimmed at all, and one on a black theme reads as broken
    # long before this.
    _STALE_OPACITY = 0.6

    # And one of a slide the talk skips.
    _SKIPPED_OPACITY = 0.35
    # How much narrower a slide in a section is: the template's indent.
    _INDENT = 16

    _indent:         Gtk.Box         = Gtk.Template.Child("indent")
    _outer:          Gtk.Box         = Gtk.Template.Child("outer")
    _overlay:        Gtk.Overlay     = Gtk.Template.Child("overlay")
    _picture:        Gtk.Picture     = Gtk.Template.Child("picture")
    _spinner:        Adw.Spinner     = Gtk.Template.Child("spinner")
    _overflow_badge: Gtk.Label       = Gtk.Template.Child("overflow_badge")
    _stale_icon:     Gtk.Image       = Gtk.Template.Child("stale_icon")
    _skipped_badge:  Gtk.Label       = Gtk.Template.Child("skipped_badge")
    _fold_btn:       Gtk.Button      = Gtk.Template.Child("fold_btn")
    _num_label:      Gtk.Label       = Gtk.Template.Child("num_label")
    _title_label:    Gtk.Label       = Gtk.Template.Child("title_label")
    _stats_label:    Gtk.Label       = Gtk.Template.Child("stats_label")
    _context_menu:   Gtk.PopoverMenu = Gtk.Template.Child("context_menu")

    def __init__(self, number: int, sidebar: Sidebar) -> None:
        super().__init__()
        _ensure_css_provider(self.get_display())
        # Not held: the strip holds its rows, so neither would be let go.
        self._sidebar_ref = loosely(sidebar)
        self._png_bytes = None
        #: Whether the row is near enough to the view to hold its picture
        #: ready to draw.  The strip decides (Sidebar._decode_near_view).
        self._near      = False
        self._stale     = False
        self._stats: tuple | None = None    # what set_stats() last wrote
        # Content identity, set by the strip.  What makes a row this slide
        # rather than the slide that happens to sit at its index.
        self.key: str = ""
        #: The slide this one's section starts at, or None, and whether that
        #: is this one and the rest of the section is put away.
        self.section: int | None = None
        self.folded = False
        self._skipped = False
        self._size = (0, 0)                 # as set_display_size() was told
        self._others = 0                    # slides a fold here puts away
        self.set_number(number)

        drag_source = Gtk.DragSource()
        drag_source.set_actions(Gdk.DragAction.MOVE)
        connect(drag_source, "prepare",    self._on_drag_prepare)
        connect(drag_source, "drag-begin", self._on_drag_begin)
        connect(drag_source, "drag-end",   self._on_drag_end)
        self._outer.add_controller(drag_source)

        drop_target = Gtk.DropTarget.new(GObject.TYPE_INT, Gdk.DragAction.MOVE)
        connect(drop_target, "drop",   self._on_drop)
        connect(drop_target, "motion", self._on_drop_motion)
        connect(drop_target, "leave",  self._on_drop_leave)
        # The whole row, so that there is no gap between two of them.
        self.add_controller(drop_target)

        self._connect_menu()

    @property
    def _sidebar(self) -> Sidebar:
        return self._sidebar_ref()

    # ── Context menu ──────────────────────────────────────────────────────────

    def _connect_menu(self) -> None:
        """
        Move, copy or remove the slide: a right click, a long press or a key.

        The keys are in the template, and reach these same actions.
        """
        actions = Gio.SimpleActionGroup()
        self._menu_actions = {}
        for name, signal, *by in (
            ("move-up",   "slide-move", -1),
            ("move-down", "slide-move", 1),
            ("duplicate", "slide-duplicate"),
            ("delete",    "slide-delete"),
            ("skip",         "slide-skip"),
            ("skip-section", "section-skip"),
        ):
            # The two about skipping are on or off, and the text says which.
            action = (Gio.SimpleAction.new_stateful(
                          name, None, GLib.Variant.new_boolean(False))
                      if name.startswith("skip")
                      else Gio.SimpleAction.new(name, None))
            connect_call(action, "activate", self._ask, signal, *by)
            actions.add_action(action)
            self._menu_actions[name] = action
        for name, folded in (("fold", True), ("unfold", False)):
            action = Gio.SimpleAction.new(name, None)
            connect_call(action, "activate", self._fold, folded)
            actions.add_action(action)
            self._menu_actions[name] = action
        connect(self._fold_btn, "clicked", self._on_fold_clicked)
        menu = Gio.SimpleAction.new("menu", None)
        connect(menu, "activate", self._on_menu_key)
        actions.add_action(menu)
        self.insert_action_group("slide", actions)
        self._context_menu.set_parent(self._outer)

        click = Gtk.GestureClick()
        click.set_button(Gdk.BUTTON_SECONDARY)
        connect(click, "pressed", self._on_context_click)
        self._outer.add_controller(click)

        press = Gtk.GestureLongPress(touch_only=True)
        connect(press, "pressed", self._on_long_press)
        self._outer.add_controller(press)

    def _ask(self, signal: str, *by: int) -> None:
        """
        Have the strip ask for this row's slide to be changed.

        A folded section is unfolded before its first slide moves or goes, so
        that the writer sees the others stay.
        """
        if self.folded and signal not in ("slide-skip", "section-skip"):
            self._fold(False)
        self._sidebar.emit(signal, self.index, *by)

    def update_menu(self, count: int) -> None:
        """Enable only what can be done to this row in a deck of *count*."""
        self._menu_actions["move-up"].set_enabled(self.index > 0)
        self._menu_actions["move-down"].set_enabled(self.index < count - 1)
        self._menu_actions["delete"].set_enabled(count > 1)

    def _fold(self, folded: bool) -> None:
        self._sidebar.fold(self.index, folded)

    def _on_fold_clicked(self, _button) -> None:
        self._fold(not self.folded)

    def _on_context_click(self, _gesture, _n, x, y) -> None:
        self._open_menu(x, y)

    def _on_long_press(self, gesture, x, y) -> None:
        # Claimed, so that letting go does not also choose the slide.
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._open_menu(x, y)

    def _on_menu_key(self, _action, _param) -> None:
        self._open_menu(self._outer.get_width() / 2,
                        self._outer.get_height() / 2)

    def _open_menu(self, x: float, y: float) -> None:
        """Select this row and open its menu at *x*, *y*."""
        self._sidebar.select_row_quietly(self)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        self._context_menu.set_pointing_to(rect)
        self._context_menu.popup()

    # ── What the row says ─────────────────────────────────────────────────────

    def set_display_size(self, width: int, height: int) -> None:
        """Draw this row's picture *width* x *height*, scaling what it holds."""
        self._size = width, height
        if width and self._indent.get_visible():
            narrower = width - self._INDENT
            width, height = narrower, round(height * narrower / width)
        self._overlay.set_size_request(width, height)
        self._picture.set_size_request(width, height)

    def set_section(self, start: int | None, size: int) -> None:
        """
        Slide *start* begins the section of *size* slides this one is in.

        The slides after it are indented, and it gets the button to fold them.
        """
        self.section = start
        self._others = size - 1 if start == self.index else 0
        indented = start is not None and start != self.index
        if indented != self._indent.get_visible():
            self._indent.set_visible(indented)
            self.set_display_size(*self._size)
        self._fold_btn.set_visible(self._others > 0)
        in_section = start is not None
        for name in ("fold", "unfold"):
            self._menu_actions[name].set_enabled(in_section and size > 1)
        self._menu_actions["skip-section"].set_enabled(in_section)

    def set_folded(self, folded: bool) -> None:
        """Say whether the rest of the section that starts here is put away."""
        self.folded = folded and self._others > 0
        self._fold_btn.set_icon_name(
            "pan-end-symbolic" if self.folded else "pan-down-symbolic")
        label = (ngettext("Show {count} more slide", "Show {count} more slides",
                          self._others).format(count=self._others)
                 if self.folded else _("Fold section"))
        self._fold_btn.set_tooltip_text(label)
        self._fold_btn.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self._fold_btn.update_state([Gtk.AccessibleState.EXPANDED],
                                    [int(not self.folded)])
        self._describe()

    def set_skipped(self, skipped: bool, own: bool, with_section: bool) -> None:
        """
        Show that the talk leaves this slide out.

        *own* says that the slide asks for it itself, and *with_section* that
        its whole section is skipped.  Then it cannot be put back on its own.
        """
        self._menu_actions["skip"].set_state(GLib.Variant.new_boolean(skipped))
        self._menu_actions["skip"].set_enabled(own or not with_section)
        self._menu_actions["skip-section"].set_state(
            GLib.Variant.new_boolean(with_section))
        if skipped == self._skipped:
            return
        self._skipped = skipped
        self._skipped_badge.set_visible(skipped)
        if skipped:
            self._title_label.add_css_class("dim-label")
        else:
            self._title_label.remove_css_class("dim-label")
        self._describe()
        self._refresh_dimming()

    def set_title(self, title: str) -> None:
        self._title_label.set_label(title)
        self._describe()

    def set_number(self, number: int) -> None:
        self.index = number - 1
        self._num_label.set_label(str(number))
        self._describe()

    def _describe(self) -> None:
        """Tell a screen reader what the row shows now."""
        self.update_property([Gtk.AccessibleProperty.LABEL], [self.spoken()])

    def spoken(self) -> str:
        """Everything the row shows, in words."""
        parts = [_("Slide {number}: {title}").format(
            number=self.index + 1, title=self._title_label.get_label())]
        parts += [mark.get_tooltip_text()
                  for mark in (self._overflow_badge, self._stale_icon)
                  if mark.get_visible()]
        if self._skipped:
            parts.append(self._skipped_badge.get_label())
        if self._stats_label.get_label():
            parts.append(self._stats_label.get_label())
        if self.folded:
            parts.append(ngettext("{count} more slide folded away",
                                  "{count} more slides folded away",
                                  self._others).format(count=self._others))
        return ". ".join(parts)

    def get_thumbnail(self):
        return self._png_bytes

    def set_thumbnail(self, png_bytes) -> None:
        """
        Show *png_bytes* as this slide's picture.

        Returns early when handed the bytes already on screen.  The strip is
        refreshed on every pause in typing and most rows carry their picture
        over unchanged.
        """
        if png_bytes is self._png_bytes:
            return
        self._png_bytes = png_bytes or None
        self._show_picture()
        self._refresh_dimming()

    def set_near(self, near: bool) -> None:
        """
        Hold the picture ready to draw, or only as the PNG it came as.

        Unpacked it takes about 2 MB, and a long deck has a hundred.  The row
        keeps its size either way.
        """
        if near != self._near:
            self._near = near
            self._show_picture()

    def _show_picture(self) -> None:
        self._picture.set_paintable(
            png_bytes_to_texture(self._png_bytes)
            if self._near and self._png_bytes else None)

    def set_overflow(self, overflow: bool) -> None:
        """Show/hide the FULL overflow warning badge."""
        if overflow != self.is_overflow():
            self._overflow_badge.set_visible(overflow)
            self._describe()

    def is_overflow(self) -> bool:
        return self._overflow_badge.get_visible()

    def is_stale(self) -> bool:
        return self._stale

    def set_stale(self, stale: bool) -> None:
        """
        Mark the picture as older than the words beside it.

        Only a row whose own slide has changed since the build is marked, so
        the strip says which slides are out of date instead of shading the
        whole deck on every keystroke.  The header chip is about the deck;
        this is about one slide.
        """
        if stale == self._stale:
            return
        self._stale = stale
        self._stale_icon.set_visible(stale)
        self._describe()
        self._refresh_dimming()

    def _refresh_dimming(self) -> None:
        """A picture is dimmed when it is out of date, or not in the talk."""
        faded = self._stale and self._png_bytes is not None
        self._picture.set_opacity(
            self._SKIPPED_OPACITY if self._skipped else
            self._STALE_OPACITY if faded else 1.0)

    def set_stats(self, timing: Timing, steps: int = 1,
                  rehearsed: float | None = None,
                  has_notes: bool = True) -> None:
        """
        Show how long the slide takes, and the words that estimate counted.

        A slide without speaker notes says so, for whoever is about to go on
        stage.

        The count is named when it comes from the script, because a slide
        holding six words and ninety seconds of talking otherwise reads as
        a mistake in the arithmetic rather than as a long slide.

        *steps* is said whenever there is more than one, because a row that
        looks like every other row will be presented in three presses and
        nothing else on the strip would say so.
        """
        if (timing, steps, rehearsed, has_notes) == self._stats:
            return                      # most rows, at every pause in typing
        self._stats = timing, steps, rehearsed, has_notes
        parts = []
        if timing.words:
            time_str = _strip_time(timing.seconds)
            if timing.from_script:
                parts.append(ngettext("{count} script word · ~{time}",
                                      "{count} script words · ~{time}",
                                      timing.words)
                             .format(count=timing.words, time=time_str))
            else:
                parts.append(ngettext("{count} word · ~{time}",
                                      "{count} words · ~{time}", timing.words)
                             .format(count=timing.words, time=time_str))
        # What the last rehearsal measured, beside the estimate.
        if rehearsed is not None:
            parts.append(_("{time} rehearsed").format(
                time=_strip_time(round(rehearsed))))
        if steps > 1:
            parts.append(ngettext("{count} step", "{count} steps", steps)
                         .format(count=steps))
        if not has_notes:
            parts.append(_("no notes"))
        self._stats_label.set_label(" · ".join(parts))
        self._stats_label.set_visible(bool(parts))
        self._describe()

    def set_converting(self, converting: bool) -> None:
        """Show/hide spinner overlay to indicate thumbnail is being rebuilt."""
        self._spinner.set_visible(converting)

    # ── Drag callbacks ────────────────────────────────────────────────────────

    def _on_drag_prepare(self, _source, _x, _y):
        value = GObject.Value()
        value.init(GObject.TYPE_INT)
        value.set_int(self.index)
        return Gdk.ContentProvider.new_for_value(value)

    def _on_drag_begin(self, _source, drag) -> None:
        # The strip remembers which of its own rows is being dragged, so a
        # drop can tell a drag that began here from any other integer.
        self._sidebar.dragging_from = self.index
        if self._png_bytes:
            texture = png_bytes_to_texture(self._png_bytes)
            if texture is not None:
                Gtk.DragIcon.set_from_paintable(drag, texture, 0, 0)
                return
        Gtk.DragIcon.get_for_drag(drag).set_child(
            Gtk.Label(label=self._title_label.get_label())
        )

    def _on_drag_end(self, _source, drag, delete_data) -> None:
        self._sidebar.dragging_from = None

    def _on_drop(self, _target, value, _x, y) -> bool:
        from_index = int(value)
        self._remove_line()
        # A row offers its index as a plain integer, and any integer is
        # accepted by this target: one dragged from another window's strip
        # would otherwise move a slide here by that window's numbering.
        if self._sidebar.dragging_from != from_index:
            return False
        self._sidebar.drop_on(from_index, self, below=self._is_below(y))
        return True

    def _is_below(self, y: float) -> bool:
        """Whether *y* is in the lower half, so the slide goes after this one."""
        return y > self.get_height() / 2

    def _on_drop_motion(self, _target, _x, y) -> Gdk.DragAction:
        """Draw the line where the slide will land, on the side pointed at."""
        below = self._is_below(y)
        self._remove_line()
        self.add_css_class("drop-below" if below else "drop-above")
        return Gdk.DragAction.MOVE

    def _on_drop_leave(self, _target) -> None:
        self._remove_line()

    def _remove_line(self) -> None:
        self.remove_css_class("drop-above")
        self.remove_css_class("drop-below")
