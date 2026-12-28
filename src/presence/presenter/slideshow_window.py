"""
slideshow_window.py — What the room sees.
"""

from __future__ import annotations

import logging
import threading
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
from .monitors import AudiencePlacement

if TYPE_CHECKING:                       # imported for the annotations only
    from .presenter_window import PresenterWindow

log = logging.getLogger(__name__)

# How long the audience screen takes to fade from one stop to the next,
# when the fade is on.  Long enough to read as a fade, short enough that a
# speaker clicking through a build never waits for it.
CROSSFADE_MS = 250


def _texture(surface) -> Gdk.Texture:
    """A drawn page as it goes on screen: cairo's own pixels, with no PNG between."""
    surface.flush()
    return Gdk.MemoryTexture.new(
        surface.get_width(), surface.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
        GLib.Bytes.new(bytes(surface.get_data())), surface.get_stride())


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
        # The page on screen and the one the next press will want; None for
        # one that could not be drawn.  At 4K each is 33 MB, whatever is on it.
        self._pages: dict[int, Gdk.Texture | None] = {}
        self._drawing = False     # whether a thread is drawing one
        # Which page of the built PDF each stop is on.  Normally the stop's
        # own index, but a build whose trim failed keeps its continuation
        # pages (slides/pagination.slide_pages_pdf), so it is passed in.
        self._step_pages: list = (
            list(step_pages) if step_pages
            else list(range(max(0, n_steps)))
        )
        self._render_w: int = 1920
        self._blanked: bool = False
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
        # still ends it.
        if self._windowed and keyval == Gdk.KEY_F11:
            self.toggle_fullscreen()
            return True
        if self._windowed and keyval == Gdk.KEY_Escape and self.is_fullscreen():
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

        self._render_w = self._slideshow_width()

        self._show_page(self._pending)
        self._draw_ahead()

    def _slideshow_width(self) -> int:
        """Pixel width to rasterize pages at: the monitor's, within reason."""
        try:
            monitor = self.get_display().get_monitor_at_surface(self.get_surface())
            width = monitor.get_geometry().width * monitor.get_scale_factor()
        except Exception:
            width = 1920
        return int(min(3840, max(1280, width)))

    def _draw_ahead(self) -> None:
        """
        Draw the next stop off the main thread, and let go of the others.

        Drawing a page takes a tenth of a second at 4K, so a jump elsewhere
        draws its own.
        """
        ahead = self._pending + 1
        self._pages = {stop: page for stop, page in self._pages.items()
                       if stop in (self._pending, ahead)}
        if (self._drawing or self._pdf is None or ahead in self._pages
                or ahead >= self._n_steps):
            return
        self._drawing = True
        threading.Thread(target=self._draw, daemon=True,
                         args=(self._pdf, ahead)).start()

    def _draw(self, pdf: PdfPages, stop: int) -> None:
        page = pdf.render(self._page_for(stop), self._render_w, _texture)
        # Pages this big stay with the process after they are let go.
        release_unused()
        GLib.idle_add(self._store_page, stop, page)

    def _store_page(self, stop: int, page: Gdk.Texture | None) -> bool:
        """Keep the page the thread drew, unless the talk has moved on."""
        self._drawing = False
        if not self._closing:
            self._pages.setdefault(stop, page)
            self._draw_ahead()
        return GLib.SOURCE_REMOVE

    def show_step(self, index: int) -> None:
        """
        Show stop *index*, rendering it on the spot if the prefetch has not.

        A stop, not a slide: a slide revealed in three steps is three of
        these, and the presenter counts them so this window does not have to.
        """
        index = max(0, min(index, self._n_steps - 1))
        self._pending = index
        self._blanked = False
        self._apply_surround("#000000")
        self._show_page(index)
        self._draw_ahead()

    def _show_page(self, index: int) -> None:
        if self._closing or not 0 <= index < self._n_steps:
            return
        page = self._pages.get(index)
        if page is None and self._pdf is not None:
            # The speaker jumped, or was quicker than the thread.
            page = self._pages[index] = self._pdf.render(
                self._page_for(index), self._render_w, _texture)
        if page is None:
            return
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

    def _page_for(self, index: int) -> int:
        """The PDF page holding stop *index*."""
        if 0 <= index < len(self._step_pages):
            return self._step_pages[index]
        return index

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
        self._pages = {}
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
