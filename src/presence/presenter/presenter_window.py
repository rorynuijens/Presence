"""
presenter_window.py — What the speaker sees, and where the talk is.

The clock, the script, the overview and the progress dots are widgets of
their own.  This window moves the talk through its stops and tells each of
them, and the audience screen, where it has got to.
"""

from __future__ import annotations

import logging

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from ..app_utils import Connections, png_bytes_to_texture
from ..i18n import _, ngettext
from ..prefs import PresentationPrefs
from ..resources import ui_path
from ..slides.thumbnails_render import PdfPages
from .overview import SlideOverview, slide_ratio
from .progress import ProgressDots
from .slideshow_window import NoAudience, PresenterHost, SlideshowWindow
from .stage_style import StageStyle
from .stops import slide_title, stops_from
from .teleprompter import Teleprompter
from .timer import TalkTimer, time_of_day

log = logging.getLogger(__name__)

#: Held down, these make a key a shortcut of something else.
_SHORTCUT_KEYS = int(Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK
                     | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK)
#: The keys that go somewhere in the talk, or end it, and what each calls.
#: Down and Up move by slide, past whatever it is still revealing: the way out
#: when the room has read ahead of the build anyway.
_MOVES = {
    Gdk.KEY_Right: "_next", Gdk.KEY_Page_Down: "_next", Gdk.KEY_space: "_next",
    Gdk.KEY_Left: "_prev", Gdk.KEY_Page_Up: "_prev", Gdk.KEY_BackSpace: "_prev",
    Gdk.KEY_Down: "_next_slide", Gdk.KEY_Up: "_prev_slide",
    # The presenter is maximized, not fullscreen, so Escape always closes it.
    Gdk.KEY_Escape: "close",
}


@Gtk.Template(resource_path=ui_path("presenter-window"))
class PresenterWindow(Adw.Window):
    """
    The speaker's view of a talk, or of a rehearsal.

    A rehearsal is this window on its own: timed slide by slide, with no
    audience screen to fill, and handing the times back when it closes.
    """

    __gtype_name__ = "PresencePresenterWindow"

    __gsignals__ = {
        # Every second, with (elapsed_secs, target_secs), so the main window
        # can show the time under its title.
        "timer-tick": (
            GObject.SignalFlags.RUN_FIRST, None, (int, int)
        ),
    }

    _prev_btn:          Gtk.Button = Gtk.Template.Child("prev_btn")
    _next_btn:          Gtk.Button = Gtk.Template.Child("next_btn")
    _counter_label:     Gtk.Label  = Gtk.Template.Child("counter_label")
    _monitor_icon:      Gtk.Image  = Gtk.Template.Child("monitor_icon")
    _overview_btn:      Gtk.Button = Gtk.Template.Child("overview_btn")
    _time_of_day_label: Gtk.Label  = Gtk.Template.Child("time_of_day_label")
    _rehearsal_label:   Gtk.Label  = Gtk.Template.Child("rehearsal_label")
    _timer:             TalkTimer  = Gtk.Template.Child("timer")
    _blank_btn:         Gtk.Button = Gtk.Template.Child("blank_btn")
    _swap_btn:          Gtk.Button = Gtk.Template.Child("swap_btn")
    _reset_btn:         Gtk.Button = Gtk.Template.Child("reset_btn")
    _pause_btn:         Gtk.Button = Gtk.Template.Child("pause_btn")
    _font_up_btn:       Gtk.Button = Gtk.Template.Child("font_up_btn")
    _font_down_btn:     Gtk.Button = Gtk.Template.Child("font_down_btn")
    _end_btn:           Gtk.Button = Gtk.Template.Child("end_btn")

    _progress:          ProgressDots  = Gtk.Template.Child("progress")
    _body_stack:        Gtk.Stack     = Gtk.Template.Child("body_stack")
    _body:              Gtk.Paned     = Gtk.Template.Child("body")
    _current_picture:   Gtk.Picture   = Gtk.Template.Child("current_picture")
    _slide_time_label:  Gtk.Label     = Gtk.Template.Child("slide_time_label")
    _next_label:        Gtk.Label     = Gtk.Template.Child("next_label")
    _next_picture:      Gtk.Picture   = Gtk.Template.Child("next_picture")
    _current_frame:     Gtk.AspectFrame = Gtk.Template.Child("current_frame")
    _next_frame:        Gtk.AspectFrame = Gtk.Template.Child("next_frame")
    _slide_title_label: Gtk.Label     = Gtk.Template.Child("slide_title_label")
    _script:            Teleprompter  = Gtk.Template.Child("script")
    _overview:          SlideOverview = Gtk.Template.Child("overview")

    # The slides' share of the presenter's width; the script has the rest.
    SLIDE_SHARE = 0.42

    def __init__(self, html_uri: str, slide_info: list[dict],
                 thumbnails: list, parent_window: PresenterHost, pdf_path=None,
                 prefs: PresentationPrefs | None = None,
                 rehearse: bool = False,
                 rehearsed: list[float | None] | None = None,
                 on_rehearsed=None,
                 **kwargs) -> None:
        super().__init__(**kwargs)
        self._rehearsing = rehearse
        self._on_rehearsed = on_rehearsed
        self.set_transient_for(parent_window)

        self._slide_info  = slide_info
        self._thumbnails  = thumbnails
        self._current     = 0
        self._n_slides    = len(slide_info)
        # Where the advance key stops, and which of them belongs to which
        # slide.  One stop per slide until a slide reveals in steps.
        self._stops, self._step_pages = stops_from(slide_info)
        self._pos         = 0
        self._first_stop  = [self._stops.index((index, 0))
                             if (index, 0) in self._stops else index
                             for index in range(len(slide_info))]
        # Step pictures are rendered from the built PDF the first time they
        # are wanted; the per-slide thumbnails cannot answer for a step.
        self._step_pngs: dict[int, bytes | None] = {}
        # The built PDF, parsed once for the whole talk and shared with the
        # audience screen, so no picture parses the deck again.
        self._pdf: PdfPages | None = (PdfPages.from_path(pdf_path)
                                      if pdf_path else None)
        self._blank_color: str = ""   # "" = not blanked, "black" or "white"
        # Set when the window starts to close, so a callback that was queued
        # before that and runs after it leaves the window alone.
        self._closing = False
        self._connections = Connections()
        # The app's presentation settings (prefs.py), handed in.
        self._prefs = prefs if prefs is not None else PresentationPrefs()
        self._notes_font_size: int = self._prefs.presenter_notes_font
        self._parent_window = parent_window
        self._body_share_width = 0
        self._share_source: int | None = None
        self._audience_hidden = False     # closed, and can be asked back

        if rehearse:
            self.set_title(_("Rehearsal"))
            self._rehearsal_label.set_visible(True)
        self._style = StageStyle()
        self._timer.load(slide_info, self._prefs.speaking_rate,
                         self._prefs.timer_minutes * 60, rehearsed)
        self._script.set_font_size(self._notes_font_size)
        self._script.show_script(slide_info)
        self._progress.show_slide(0, self._n_slides)
        for frame in (self._current_frame, self._next_frame):
            frame.set_ratio(slide_ratio(thumbnails))
        self._show_pause_state()
        self._connect_widgets()
        GLib.idle_add(self._update_monitor_indicator)

        self._slideshow = (NoAudience() if rehearse else SlideshowWindow(
            pdf_path=pdf_path,
            step_pages=self._step_pages,
            pdf=self._pdf,
            n_steps=len(self._stops),
            presenter_window=self,
            parent_window=parent_window,
            crossfade=self._prefs.crossfade,
        ))
        self._slideshow.present()
        self._slideshow.load()

        self._hold_the_session_awake()

        # Defer initial slide and timer until after the first layout pass
        # so all Picture widgets have been allocated before we try to
        # paint thumbnails into them (prevents GtkGizmo snapshot warning).
        GLib.idle_add(self._enter_fullscreen)
        GLib.idle_add(self._deferred_start)

    def _connect_widgets(self) -> None:
        connect = self._connections.connect
        for button, act in (
            (self._prev_btn,      self._prev),
            (self._next_btn,      self._next),
            (self._overview_btn,  self._toggle_overview),
            (self._blank_btn,     lambda: self._toggle_blank("black")),
            (self._swap_btn,      self._swap_screens),
            (self._reset_btn,     self._timer.reset),
            (self._pause_btn,     self._toggle_pause),
            (self._font_up_btn,   self._on_font_increase),
            (self._font_down_btn, self._on_font_decrease),
            (self._end_btn,       self.close),
        ):
            connect(button, "clicked", lambda _button, act=act: act())
        connect(self._timer, "shown", lambda *_args:
                            self._time_of_day_label.set_text(time_of_day()))
        connect(self._timer, "second", lambda timer, elapsed:
                            self.emit("timer-tick", elapsed, timer.target_secs))
        connect(self._overview, "child-activated", lambda _grid, child:
                self._pick_from_overview(child.get_index()))
        connect(self._body, "notify::max-position", self._on_body_resized)

        # In the capture phase, before the script view would take the key.
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        connect(keys, "key-pressed", self._on_key)
        self.add_controller(keys)

        connect(Gdk.Display.get_default().get_monitors(),
                "items-changed", self._on_monitors_changed)

    # ── The window ────────────────────────────────────────────────────────────

    def _hold_the_session_awake(self) -> None:
        """
        Ask the session not to blank or lock while the talk is running.

        A speaker is talking, not typing, and GNOME blanks the screen after
        five minutes of no input: a slide discussed for longer than that would
        take the audience screen down with it.

        The cookie is the release token; 0 means the session manager refused
        or is not there, and there is nothing to release.
        """
        self._inhibit_cookie = 0
        get_app = getattr(self._parent_window, "get_application", None)
        app: Gtk.Application | None = get_app() if callable(get_app) else None
        if app is None:
            return
        try:
            self._inhibit_cookie = app.inhibit(
                self, Gtk.ApplicationInhibitFlags.IDLE, _("Presenting a slideshow")
            )
        except Exception as e:                       # no session manager
            log.debug("could not inhibit idle: %s", e)

    def _let_the_session_sleep(self) -> None:
        """Give the idle inhibit back, with the window that took it."""
        cookie = getattr(self, "_inhibit_cookie", 0)
        if not cookie:
            return
        self._inhibit_cookie = 0
        get_app = getattr(self._parent_window, "get_application", None)
        app: Gtk.Application | None = get_app() if callable(get_app) else None
        if app is None:
            return
        try:
            app.uninhibit(cookie)
        except Exception as e:
            log.debug("could not release idle inhibit: %s", e)

    def _enter_fullscreen(self) -> bool:
        # Maximize the presenter window rather than fullscreening —
        # fullscreen hides the window from the taskbar making it
        # impossible to restore after minimizing.  The presenter
        # window needs to remain accessible at all times.
        #
        # Except on one screen with an audience view to share it: there the
        # two take half each (SlideshowWindow.open_beside), because a
        # maximised presenter is exactly what the audience view would
        # otherwise have to sit on top of.  A rehearsal has no audience view.
        geometry = self._single_screen()
        if geometry is not None and not self._rehearsing:
            self.set_default_size(max(640, geometry.width // 2), geometry.height)
            return GLib.SOURCE_REMOVE
        self.maximize()
        return GLib.SOURCE_REMOVE

    def _on_body_resized(self, *_args) -> None:
        # Not at once: GTK is in the middle of laying the window out.
        if self._share_source is None:
            self._share_source = GLib.idle_add(self._keep_body_share)

    def _keep_body_share(self) -> bool:
        """Put the divider at SLIDE_SHARE whenever the window's width changes."""
        self._share_source = None
        width = self._body.get_width()
        if width > 0 and width != self._body_share_width:
            self._body_share_width = width
            self._body.set_position(int(width * self.SLIDE_SHARE))
        return GLib.SOURCE_REMOVE

    def _single_screen(self):
        """The one monitor's geometry, or None when there are more (or none)."""
        display = Gdk.Display.get_default()
        monitors = display.get_monitors() if display is not None else None
        if monitors is None or monitors.get_n_items() != 1:
            return None
        return monitors.get_item(0).get_geometry()

    def _deferred_start(self) -> bool:
        """Populate the first slide and start the timer after allocation."""
        self._go_to(0)
        self._timer.start()
        return GLib.SOURCE_REMOVE

    def _on_monitors_changed(self, *_args) -> None:
        """Update the monitor indicator when display topology changes."""
        if self._closing:
            return
        GLib.idle_add(self._update_monitor_indicator)

    def _update_monitor_indicator(self) -> bool:
        if self._closing:               # queued before the window began to close
            return GLib.SOURCE_REMOVE
        display  = Gdk.Display.get_default()
        monitors = display.get_monitors()
        n        = monitors.get_n_items()
        if self._audience_hidden:
            self._monitor_icon.set_from_icon_name("dialog-warning-symbolic")
            self._monitor_icon.set_tooltip_text(_("The slideshow is closed"))
        elif n >= 2:
            self._monitor_icon.set_from_icon_name("video-display-symbolic")
            self._monitor_icon.set_tooltip_text(
                ngettext("Slideshow on second monitor ({count} screen detected)",
                         "Slideshow on second monitor ({count} screens detected)", n)
                .format(count=n)
            )
        else:
            self._monitor_icon.set_from_icon_name("dialog-warning-symbolic")
            self._monitor_icon.set_tooltip_text(
                _("No second monitor detected — slideshow window is on the same screen")
            )
        return GLib.SOURCE_REMOVE

    # ── Where the talk is ─────────────────────────────────────────────────────

    def _go_to(self, index: int) -> None:
        """Go to the beginning of slide *index*, whatever it reveals."""
        if not self._slide_info:
            return
        index = max(0, min(index, self._n_slides - 1))
        self._go_to_stop(self._first_stop[index])

    def _go_to_stop(self, pos: int) -> None:
        if not self._stops:
            return
        pos = max(0, min(pos, len(self._stops) - 1))
        self._pos = pos
        index, step = self._stops[pos]
        self._current = index

        self._slideshow.show_step(pos)

        # What is on the screen now, and what the next press will put there.
        # Not "the next slide" when this one is still arriving: what the
        # speaker needs to see is what comes next, whatever it is part of.
        self._set_thumbnail(self._current_picture, self._picture_for(pos))
        self._set_thumbnail(self._next_picture, self._picture_for(pos + 1))
        coming = (self._stops[pos + 1][0] if pos + 1 < len(self._stops)
                  else None)
        self._next_label.set_label(_("Next step") if coming == index
                                   else _("Next slide"))

        # Slide title above the script — the section heading says the same
        # thing, but it scrolls away and this does not.
        self._slide_title_label.set_label(
            slide_title(self._slide_info[index], index))

        self._script.focus_slide(index)
        self._timer.move_to(index)
        self._slide_time_label.set_text(self._timer.slide_time())

        # The deck is counted in slides; the steps of one are said beside it,
        # because "4 / 20" jumping nowhere on three presses reads as broken.
        steps = self._steps_of(index)
        counter = f"{index + 1} / {self._n_slides}"
        if steps > 1:
            counter += " · " + _("{position} of {count}").format(
                position=step + 1, count=steps)
        self._counter_label.set_text(counter)
        self._progress.show_slide(index, self._n_slides)

    def _steps_of(self, index: int) -> int:
        """How many stops slide *index* takes."""
        return sum(1 for slide, _step in self._stops if slide == index)

    def _picture_for(self, pos: int) -> bytes | None:
        """
        The picture of stop *pos*, or None when there is nothing after the end.

        A slide that does not reveal is its build thumbnail, which is already
        rasterized.  A step has no thumbnail of its own — the strip shows
        slides — so it is rendered off the built PDF the first time it is
        asked for and kept.
        """
        if not 0 <= pos < len(self._stops):
            return None
        index, _step = self._stops[pos]
        if self._steps_of(index) == 1:
            return (self._thumbnails[index]
                    if index < len(self._thumbnails) else None)

        if pos not in self._step_pngs:
            png = None
            if self._pdf is not None and pos < len(self._step_pages):
                png = self._pdf.render(self._step_pages[pos], 432)
            self._step_pngs[pos] = png
        return self._step_pngs[pos]

    def _set_thumbnail(self, picture: Gtk.Picture, png_bytes: bytes | None) -> None:
        """Load *png_bytes* into *picture*, clearing on failure or on None."""
        texture = png_bytes_to_texture(png_bytes) if png_bytes else None
        picture.set_paintable(texture)  # None clears the picture on failure

    def _next(self) -> None:
        """The next thing to show: the rest of this slide, or the next one."""
        self._go_to_stop(self._pos + 1)

    def _prev(self) -> None:
        self._go_to_stop(self._pos - 1)

    def _next_slide(self) -> None:
        """Skip whatever this slide is still holding back."""
        self._go_to(self._current + 1)

    def _prev_slide(self) -> None:
        """
        Back to the top of this slide, or to the one before it.

        Where Left walks back through the reveals, Up leaves them: a speaker
        going back a slide wants the slide, not its last step.
        """
        self._go_to(self._current - 1 if self._pos == self._first_stop[self._current]
                    else self._current)

    def _toggle_blank(self, color: str) -> None:
        """Toggle a solid black or white screen on the slideshow.

        Pressing B blanks to black, W to white; pressing the same key again
        restores the slide.  The slideshow window shows the blank; the
        presenter view keeps showing the slide content.
        """
        if self._blank_color == color:
            # Un-blank: restore current slide
            self._blank_color = ""
            self._slideshow.set_blank(None)
        else:
            self._blank_color = color
            # A lookup rather than interpolation, so the colour reaching the
            # stylesheet can only ever be one of these two.
            self._slideshow.set_blank(
                "#000000" if color == "black" else "#ffffff"
            )

    def _swap_screens(self) -> None:
        """Move the slideshow to the other monitor, or bring it back."""
        self._slideshow.move_to_other_monitor()

    def audience_hidden(self, hidden: bool) -> None:
        """
        The audience view was closed, or is back.

        The talk goes on without it, so the screen button says that it brings
        it back and the icon beside the counter warns that nobody sees a slide.
        """
        self._audience_hidden = hidden
        label = (_("Show slideshow again") if hidden
                 else _("Move slideshow to other screen"))
        self._swap_btn.set_tooltip_text(label)
        self._swap_btn.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self._update_monitor_indicator()

    # ── The clock ─────────────────────────────────────────────────────────────

    def _toggle_pause(self) -> None:
        """Stop the clock for a question, and start it again after."""
        self._timer.toggle_pause()
        self._show_pause_state()

    def _show_pause_state(self) -> None:
        icon, label = (("media-playback-start-symbolic", _("Resume timer"))
                       if self._timer.paused else
                       ("media-playback-pause-symbolic", _("Pause timer")))
        self._pause_btn.set_icon_name(icon)
        self._pause_btn.set_tooltip_text(_("{label} (P)").format(label=label))
        self._pause_btn.update_property([Gtk.AccessibleProperty.LABEL], [label])

    # ── Every slide at once ───────────────────────────────────────────────────

    @property
    def overview_open(self) -> bool:
        return self._body_stack.get_visible_child_name() == "overview"

    def _toggle_overview(self) -> None:
        if self.overview_open:
            self._close_overview()
        else:
            self._open_overview()

    def _open_overview(self) -> None:
        """Show every slide, the current one picked, and wait for a choice."""
        self._overview.fill(self._slide_info, self._thumbnails)
        self._body_stack.set_visible_child_name("overview")
        self._overview.pick(self._current)

    def _close_overview(self) -> None:
        self._body_stack.set_visible_child_name("talk")

    def _pick_from_overview(self, index: int) -> None:
        """Take the room to slide *index*, from its first step."""
        self._close_overview()
        self._go_to(index)

    # ── The size of the script ────────────────────────────────────────────────

    def _on_font_increase(self) -> None:
        self._notes_font_size = min(self._notes_font_size + 2, 40)
        self._persist_notes_font()
        self._rerender_notes()

    def _on_font_decrease(self) -> None:
        self._notes_font_size = max(self._notes_font_size - 2, 14)
        self._persist_notes_font()
        self._rerender_notes()

    def _rerender_notes(self) -> None:
        """
        Resize the script pane, keeping the reader's place.

        Only the CSS changes — the buffer is the same text at a different
        size — but the section that was at the top has moved, so scroll
        back to it rather than leaving the speaker to find their line.
        """
        self._script.set_font_size(self._notes_font_size)
        self._script.focus_slide(self._current)

    def _persist_notes_font(self) -> None:
        """Keep the notes size for the next talk, in every window."""
        try:
            self._prefs.update(presenter_notes_font=self._notes_font_size)
        except OSError as exc:
            log.warning("Could not save the notes size: %s", exc)

    # ── The keys ──────────────────────────────────────────────────────────────

    def _on_key(self, _ctrl, keyval, _keycode, state) -> bool:
        return self.handle_key(keyval, state)

    def handle_key(self, keyval: int, state=0) -> bool:
        """
        Act on a key pressed in either window of the talk.

        The audience screen forwards its keys here, so a clicker works
        whichever of the two has focus.  A key the talk does not know, Shift
        on its own included, does nothing, and neither does a shortcut of the
        desktop or the app: Ctrl+W is not W.
        """
        if int(state) & _SHORTCUT_KEYS:
            return False
        # The grid of slides takes the keys it needs to be moved around in
        # and picked from; G or Escape puts the talk back as it was.
        if self.overview_open:
            if keyval in (Gdk.KEY_g, Gdk.KEY_G, Gdk.KEY_Escape):
                self._close_overview()
                return True
            return False
        if keyval in (Gdk.KEY_g, Gdk.KEY_G):
            self._open_overview()
            return True
        if keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self._toggle_pause()
            return True
        # Blank screen toggle: B = black, W = white
        if keyval in (Gdk.KEY_b, Gdk.KEY_B):
            self._toggle_blank("black")
            return True
        if keyval in (Gdk.KEY_w, Gdk.KEY_W):
            self._toggle_blank("white")
            return True
        move = _MOVES.get(keyval)
        if move is None:
            return False
        if self._blank_color:           # the first one only brings it back
            self._toggle_blank(self._blank_color)
        else:
            getattr(self, move)()
        return True

    # ── Closing ───────────────────────────────────────────────────────────────

    def do_close_request(self) -> bool:
        self._closing = True
        # A rehearsal hands back what it measured, once, on the way out.
        if self._rehearsing and self._on_rehearsed is not None:
            measured = self._timer.rehearsal_times()
            report, self._on_rehearsed = self._on_rehearsed, None
            if any(m is not None for m in measured):
                report(measured)
        self._timer.stop()
        if self._share_source is not None:
            GLib.source_remove(self._share_source)
            self._share_source = None
        # The talk is over, so the session may blank and lock again.
        self._let_the_session_sleep()
        # Before any surface goes, so that no monitor change reaches a window
        # that is no longer there.
        self._connections.drop()
        self._style.remove()
        self._slideshow.close_by_presenter()
        if self._pdf is not None:
            self._pdf.close()
        return False
