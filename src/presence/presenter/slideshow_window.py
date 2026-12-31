"""
slideshow_window.py — What the room sees.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from ..handlers import connect, connect_call
from ..memory import release_unused
from ..motion import reduces_motion
from ..resources import ui_path
from ..slides.thumbnails_render import PdfPages
from .drawn_pages import DrawnPages, texture_of
from .monitors import AudiencePlacement
from .pointing import Part, Place, SlideMarks

if TYPE_CHECKING:                       # imported for the annotations only
    from .presenter_window import PresenterWindow

log = logging.getLogger(__name__)

# How long the audience screen takes to fade from one stop to the next,
# when the fade is on.  Long enough to read as a fade, short enough that a
# speaker clicking through a build never waits for it.
CROSSFADE_MS = 250


class PresenterHost(Protocol):
    """
    What both windows of a talk need from the main window behind them.

    The settings come separately, as a ``PresentationPrefs``.
    ``test_host_protocols.py`` holds both windows to this list.
    """

    def get_surface(self): ...
    def get_application(self): ...


class NoAudience:
    """
    The audience screen a rehearsal does not have.

    The presenter tells its audience screen to show a step, blank, move or
    close; rehearsing alone, there is nobody to show anything to, and these
    verbs do nothing.
    """

    def present(self) -> None: pass
    def load(self) -> None: pass
    def show_step(self, _index: int) -> None: pass
    def set_blank(self, _colour) -> None: pass
    def point(self, _place) -> None: pass
    def show_part(self, _part) -> None: pass
    def move_to_other_monitor(self) -> None: pass
    def close_by_presenter(self) -> None: pass


@Gtk.Template(resource_path=ui_path("slideshow-window"))
class SlideshowWindow(Adw.Window):
    """
    Shows one page of the built PDF at a time, on the room's screen.

    The audience sees a picture of the very page the PDF holds, so the room
    and the handout cannot disagree.  Fullscreen there is nothing but the
    slide; as a window beside the presenter, on a single screen, it has a
    header bar to drag and close it by.

    Not transient for the presenter: some compositors keep a transient window
    on its parent's output, which is the one place this must not go.
    """

    __gtype_name__ = "PresenceSlideshowWindow"

    _chrome:   Adw.ToolbarView = Gtk.Template.Child("chrome")
    _surround: Gtk.Box         = Gtk.Template.Child("surround")
    _stack:    Gtk.Stack       = Gtk.Template.Child("stack")
    _marks:    SlideMarks      = Gtk.Template.Child("marks")
    _fullscreen_btn: Gtk.Button = Gtk.Template.Child("fullscreen_btn")

    def __init__(self, pdf_path, n_steps: int,
                 presenter_window: PresenterWindow | None,
                 parent_window: PresenterHost | None, step_pages=None,
                 pdf: PdfPages | None = None,
                 crossfade: bool = False, **kwargs) -> None:
        super().__init__(**kwargs)
        self._pdf_path = Path(pdf_path) if pdf_path else None
        # The presenter's copy of the built PDF, parsed once for the whole
        # talk; read from pdf_path only when this window is made on its own.
        self._pdf: PdfPages | None = pdf
        # Stops, not slides: a slide that reveals in steps has one of these
        # per step, and this window shows one page for each of them.
        self._n_steps   = n_steps
        self._presenter = presenter_window
        self._pending   = 0
        self._hidden    = False   # closed by hand; the talk goes on
        self._closing   = False   # True when close_by_presenter() called
        # The page on screen and the one the next press will want.  At 4K each
        # is 33 MB, whatever is on it, and that much stays with the process
        # after it is let go, unless it is given back.
        #
        # Which page of the built PDF each stop is on is normally the stop's
        # own index, but a build whose trim failed keeps its continuation
        # pages (slides/pagination.slide_pages_pdf), so it is passed in.
        self._pages = DrawnPages(step_pages or range(max(0, n_steps)), 1920,
                                 after_drawing=release_unused)
        self._blanked: bool = False
        # The part of the slide on screen, or None for all of it.
        self._part: Part | None = None
        # Whether a new stop fades in over the last one (see _fades()).
        self._crossfade: bool = crossfade
        # The stop on screen, so showing it again is never a transition.
        self._shown: int | None = None
        # Whether this is a window beside the presenter, on a single screen.
        self._windowed = False
        # The picture on screen.
        self._picture = self._stack.get_visible_child()

        self._stack.set_transition_duration(CROSSFADE_MS)
        # Black, because a slide narrower than the screen should fall away
        # into the dark.
        self._surround_css = Gtk.CssProvider()
        self._apply_surround("#000000")
        self._surround.get_style_context().add_provider(
            self._surround_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        connect_call(self._fullscreen_btn, "clicked", self.toggle_fullscreen)
        connect(self, "notify::fullscreened", self._on_fullscreened)
        connect_call(self, "realize", self._watch_screen)
        self.placement = AudiencePlacement(self, parent_window)
        # Before it is shown: at its usual size it nearly fills a small
        # screen, and the desktop then maximises it by itself.
        if self.placement.n_monitors == 1:
            self.open_beside()

        # The keys work here too.  A click on the audience screen gives it
        # the keyboard, and a presentation clicker *is* a keyboard, sending
        # Page Down to whichever window has focus.  Every key goes to the
        # presenter, which owns where the talk is; this window only shows it.
        keys = Gtk.EventControllerKey()
        connect(keys, "key-pressed", self._on_key)
        self.add_controller(keys)

    def _on_key(self, _ctrl, keyval, _keycode, state) -> bool:
        if self._closing or self._presenter is None:
            return False
        # This window's own two keys, when it is a window of its own: F11
        # fills the screen, and Escape gives the screen back rather than
        # ending the talk — the presenter is underneath, and Escape there
        # still ends it.  Zoomed in, it shows the whole slide first.
        if self._windowed and keyval == Gdk.KEY_F11:
            self.toggle_fullscreen()
            return True
        if (self._windowed and keyval == Gdk.KEY_Escape and self._part is None
                and self.is_fullscreen()):
            self.unfullscreen()
            return True
        return self._presenter.handle_key(keyval, state)

    # ── One screen ────────────────────────────────────────────────────────────

    def open_beside(self) -> None:
        """
        Open as a window the size of half the screen, not over the presenter.

        With one screen, fullscreen put the audience view on top of the
        presenter — the view the speaker needs — with no way back to it but
        ending the talk.  Wayland lets a client size a window but not place
        it, so this asks for half the screen at the deck's shape and leaves
        the rest to the compositor (Super+Left and Super+Right tile it).
        """
        self._windowed = True
        self._chrome.set_reveal_top_bars(True)
        monitor = self.placement.only_monitor()
        if monitor is not None:
            geometry = monitor.get_geometry()
            width = max(480, geometry.width // 2)
            self.set_default_size(width, int(width * self._aspect()) + 47)

    def _aspect(self) -> float:
        """The deck's height over its width, from the PDF when it is loaded."""
        pdf = self._pdf
        doc = getattr(pdf, "_doc", None) if pdf is not None else None
        if doc is not None and pdf.n_pages:
            try:
                w, h = doc.get_page(0).get_size()
                return h / w if w else 9 / 16
            except Exception:
                pass
        return 9 / 16

    def toggle_fullscreen(self) -> None:
        if self.is_fullscreen():
            self.unfullscreen()
        else:
            self.fullscreen()

    def _on_fullscreened(self, *_args) -> None:
        self._chrome.set_reveal_top_bars(not self.is_fullscreen())

    def move_to_other_monitor(self) -> None:
        """
        Move to the next monitor, or fill the only one there is.

        Closed by accident, it comes back where it was instead.
        """
        if self._hidden:
            self._hidden = False
            self.present()
            if self._presenter is not None:
                self._presenter.audience_hidden(False)
            return
        self.placement.move_to_other_monitor()

    # ── Load / slide control ──────────────────────────────────────────────────

    def load(self) -> None:
        """
        Read the built PDF and get the first slide on screen.

        Slide one is rasterized synchronously so the audience never sees an
        empty window; the one after it follows on a background thread, so that
        stepping forward finds its page already waiting.
        """
        if self._closing:
            return
        if self._pdf is None:
            if self._pdf_path is None:
                return
            self._pdf = PdfPages.from_path(self._pdf_path)
        if not self._pdf.n_pages:
            log.error("The built PDF could not be read for the slideshow")
            return

        self._pages.pdf = self._pdf
        self._pages.width = self._slideshow_width()

        self._show_page(self._pending)
        self._pages.move_to(self._pending)

    def _slideshow_width(self) -> int:
        """Pixel width to rasterize pages at: the monitor's, within reason."""
        try:
            monitor = self.get_display().get_monitor_at_surface(self.get_surface())
            width = round(monitor.get_geometry().width * monitor.get_scale())
        except Exception:
            width = 1920
        return int(min(3840, max(1280, width)))

    def _watch_screen(self) -> None:
        """
        Hear which screen the window is on, now that it has a surface.

        It opens before the desktop has put it on one, and may move later.
        """
        surface = self.get_surface()
        for signal in ("enter-monitor", "leave-monitor", "notify::scale"):
            connect_call(surface, signal, self._fit_screen)

    def _fit_screen(self) -> None:
        """Draw the pages again if this screen wants them at another width."""
        if self._closing or self._pages.pdf is None:
            return
        width = self._slideshow_width()
        if width == self._pages.width:
            return
        self._pages.redraw(width)
        if not self._blanked:
            self._show_page(self._pending)
        self._pages.move_to(self._pending)

    def show_step(self, index: int) -> None:
        """
        Show stop *index*, rendering it on the spot if the prefetch has not.

        A stop, not a slide: a slide revealed in three steps is three of
        these, and the presenter counts them so this window does not have to.
        """
        index = max(0, min(index, self._n_steps - 1))
        self._pending = index
        self._part = None
        self._blanked = False
        self._apply_surround("#000000")
        self._show_page(index)
        self._pages.move_to(index)

    def _show_page(self, index: int) -> None:
        if self._closing or not 0 <= index < self._n_steps:
            return
        page = self._drawn_part(index) or self._pages.picture(index)
        if page is None:
            return
        self._marks.ratio = page.get_intrinsic_aspect_ratio()
        # Only a move to another stop fades.  The same stop shown again (the
        # screen coming back from blank) is replaced where it stands.
        moving = self._shown is not None and index != self._shown
        self._shown = index
        if moving and self._fades():
            hidden = next(child for child in self._pictures()
                          if child is not self._picture)
            hidden.set_paintable(page)
            self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
            self._stack.set_visible_child(hidden)
            self._picture = hidden
        else:
            self._stack.set_transition_type(Gtk.StackTransitionType.NONE)
            self._picture.set_paintable(page)

    def _drawn_part(self, index: int) -> Gdk.Texture | None:
        """The part being shown, drawn from the PDF so that it is sharp."""
        page = self._pages.page_of(index)
        if self._part is None or page is None or self._pdf is None:
            return None
        return self._pdf.render(page, self._pages.width, texture_of, self._part)

    def show_part(self, part: Part | None) -> None:
        """Fill the screen with *part* of the slide, or show all of it."""
        self._part = part
        if self._closing or self._blanked:
            return                      # it shows when the slide comes back
        self._show_page(self._pending)
        # The last part drawn is as large as a page, and is not needed now.
        GLib.idle_add(release_unused, priority=GLib.PRIORITY_LOW)

    def point(self, place: Place | None) -> None:
        """Show the dot at *place* on the screen, or take it away."""
        self._marks.show(place)

    def _pictures(self) -> list:
        child, found = self._stack.get_first_child(), []
        while child is not None:
            found.append(child)
            child = child.get_next_sibling()
        return found

    def _fades(self) -> bool:
        """
        Whether moving to a new stop fades, rather than cuts: only when the
        writer turned the fade on and the system has not asked for less
        motion (see motion.py).  Read at each move, so a change to either
        mid-talk takes effect at the next slide.
        """
        return self._crossfade and not reduces_motion()

    def set_blank(self, colour: str | None) -> None:
        """
        Blank the audience screen to *colour*, or restore the slide.

        Passing None puts the current slide back.  There is no page here,
        just a picture to take down and a background to leave showing.
        """
        if self._closing:
            return
        if colour is None:
            self._blanked = False
            self._apply_surround("#000000")
            self._show_page(self._pending)
            return
        self._blanked = True
        self._apply_surround(colour)
        self._picture.set_paintable(None)

    def _apply_surround(self, colour: str) -> None:
        """Set the colour behind (and, when blanked, instead of) the slide."""
        style = f"box {{ background-color: {colour}; }}"
        self._surround_css.load_from_string(style)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def close_by_presenter(self) -> None:
        """
        Tear down this window.  Must be called by PresenterWindow.
        Sets _closing=True FIRST so all pending timeout callbacks
        return immediately when they fire.
        """
        self._closing = True          # guards all pending callbacks
        self._presenter = None        # break reference cycle
        self.placement.stop()
        # Drop the drawn pages, the ones on screen too: they are the most of
        # what this window holds.
        for picture in self._pictures():
            picture.set_paintable(None)
        self._pages.close()
        self._pdf = None
        self.destroy()

    def do_close_request(self) -> bool:
        if self._closing:
            return False   # presenter is driving the close — allow destroy
        # User closed via taskbar: hide instead of destroying so the
        # presenter can still drive the slideshow, and bring it back.
        self._hidden = True
        self.set_visible(False)
        if self._presenter is not None:
            self._presenter.audience_hidden(True)
        return True
