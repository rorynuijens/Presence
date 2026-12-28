"""
window.py — Main application window.

The window holds the widgets, the actions, its title, its messages and the
welcome page.  Everything
that acts on the deck is a controller's, and an action is bound straight to
the controller's own method.

========================= ================================================
``document_controller``   the document as a file
``open_controller``       new decks, the file chooser, recent files
``build_coordinator``     the build, and the header chip
``settle_clock``          when a keystroke becomes a picture
``slide_controller``      moving, adding and deleting slides
``panel_controller``      between the inspector and the document
``talk_controller``       presenting and rehearsing
``export_controller``     the five exports
``layout_controller``     the strip, the inspector and the window's size
``built_pdf``             the menu's items about the built PDF
========================= ================================================
"""
from __future__ import annotations

import logging
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk

from .accelerators import ACCELERATORS, DOCUMENT_ACTIONS, with_key
from .build_coordinator import BuildCoordinator
from .built_pdf import BuiltPdf
from .busy_indicator import BusyIndicator
from .converter import Converter
from .document_controller import UNTITLED, DocumentController
from .editor import Editor
from .export_controller import ExportController
from .export_popover import ExportPopover
from .handlers import Weakly, connect, connect_call
from .i18n import _, ngettext
from .inspector import Inspector
from .layout_controller import LayoutController
from .model import Deck
from .memory import release_unused
from .open_controller import OpenController
from .panel_controller import PanelController
from .prefs import PresentationPrefs
from .problem_list import MessageBanner
from .resources import ui_path
from .session import (load_editor_prefs, load_recent_files, load_window_state,
                      save_editor_prefs)
from .settings_dialog import SettingsDialog
from .settle_clock import SettleClock
from .shortcuts import build_shortcuts_dialog
from .sidebar import Sidebar
from .slide_controller import SlideController
from .talk_controller import TalkController
from .welcome import WelcomePage

log = logging.getLogger(__name__)


@Gtk.Template(resource_path=ui_path("main-window"))
class MainWindow(Adw.ApplicationWindow):
    """One document's window."""

    __gtype_name__ = "PresenceMainWindow"

    editor:         Editor     = Gtk.Template.Child("editor")
    sidebar:        Sidebar    = Gtk.Template.Child("sidebar")
    present_button: Gtk.Button = Gtk.Template.Child("present_button")

    _menu_btn:        Gtk.MenuButton   = Gtk.Template.Child("menu_btn")
    _sidebar_btn:     Gtk.ToggleButton = Gtk.Template.Child("sidebar_btn")
    _open_btn:        Gtk.Button       = Gtk.Template.Child("open_btn")
    _title_label:     Adw.WindowTitle  = Gtk.Template.Child("title_label")
    _theme_panel_btn: Gtk.ToggleButton = Gtk.Template.Child("theme_panel_btn")
    _share_btn:       Gtk.MenuButton   = Gtk.Template.Child("share_btn")
    _share_stack:     Gtk.Stack        = Gtk.Template.Child("share_stack")
    _share_spinner:   Gtk.Spinner      = Gtk.Template.Child("share_spinner")
    _export_popover:  ExportPopover    = Gtk.Template.Child("export_popover")
    _present_stack:   Gtk.Stack        = Gtk.Template.Child("present_stack")
    _present_spinner: Gtk.Spinner      = Gtk.Template.Child("present_spinner")
    _build_chip:      Gtk.Button       = Gtk.Template.Child("build_chip")
    _chip_stack:      Gtk.Stack        = Gtk.Template.Child("chip_stack")
    _chip_icon:       Gtk.Image        = Gtk.Template.Child("chip_icon")
    _chip_spinner:    Gtk.Spinner      = Gtk.Template.Child("chip_spinner")
    _chip_label:      Gtk.Label        = Gtk.Template.Child("chip_label")
    _starters_menu:   Gio.Menu         = Gtk.Template.Child("starters_menu")
    _recent_menu:     Gio.Menu         = Gtk.Template.Child("recent_menu")

    _banner:        Adw.Banner           = Gtk.Template.Child("banner")
    _disk_banner:   Adw.Banner           = Gtk.Template.Child("disk_banner")
    _toast_overlay: Adw.ToastOverlay     = Gtk.Template.Child("toast_overlay")
    _pages:         Gtk.Stack            = Gtk.Template.Child("pages")
    _welcome:       WelcomePage          = Gtk.Template.Child("welcome")
    _left_split:    Adw.OverlaySplitView = Gtk.Template.Child("left_split")
    _inspector:     Inspector            = Gtk.Template.Child("inspector")
    _inspector_revealer: Gtk.Revealer    = Gtk.Template.Child("inspector_revealer")
    _narrow_bp:     Adw.Breakpoint       = Gtk.Template.Child("narrow_breakpoint")

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        # The same name the header shows before a document has one.
        self.set_title(UNTITLED)

        state = load_window_state()
        self.set_default_size(state.get("width", 1400), state.get("height", 860))
        if state.get("maximized"):
            self.maximize()

        # Strong reference to any active Gtk.FileDialog to prevent GC collection
        # before the user completes the async operation. Cleared in each callback.
        self._active_file_dialog = None

        prefs = load_editor_prefs()
        self.converter = Converter(
            theme=prefs.get("theme", "light"),
            ratio=prefs.get("ratio", "16:9"),
            logo_path=Path(prefs["logo"]) if prefs.get("logo") else None,
            logo_scale=prefs.get("logo_scale", 1.0),
        )
        # The presentation settings belong to the application, so a change
        # made in Settings reaches every window (prefs.py).  A window made
        # without one — none is, outside a test — reads its own copy.
        app = self.get_application()
        self.prefs: PresentationPrefs = (getattr(app, "prefs", None)
                                         or PresentationPrefs.load())

        self.messages  = MessageBanner(self._banner, self, self._go_to_slide)
        self.exports   = ExportController(self)
        self.documents = DocumentController(self)
        self.opening   = OpenController(self)
        self.builds    = BuildCoordinator(self)
        self.clock     = SettleClock(self)
        self.slides    = SlideController(self)
        self.panels    = PanelController(self)
        self.talks     = TalkController(self)
        self.pdf       = BuiltPdf(self)
        self.layout    = LayoutController(self)
        self.export_busy  = BusyIndicator(
            self._share_btn, self._share_stack, self._share_spinner)
        self.present_busy = BusyIndicator(
            self.present_button, self._present_stack, self._present_spinner)

        # Saved values first, signals second.
        self._restore_editor_prefs(prefs)
        self.sidebar.set_speaking_rate(self.prefs.speaking_rate)
        self.sidebar.set_rehearsal_source(Weakly(self.talks.rehearsed_for))

        self._connect_controllers()
        self._connect_widgets()
        self._setup_actions()
        self._inspector.theme_panel.attach(self, self.converter)
        # Focus mode is a mode, not a setting, but it still outlives the
        # window: the app should open the way it was left.
        self._set_focus_mode(prefs.get("focus_mode", False), persist=False)
        self.layout.restore(state)

        self._autosave_source: int | None = GLib.timeout_add_seconds(
            30, self.documents.recovery.autosave)
        self.opening.start_recovery()
        self.clock.start()
        self._connect_window()
        self.builds.update_chip()

    # ── Setting up ────────────────────────────────────────────────────────────

    def _restore_editor_prefs(self, prefs: dict) -> None:
        self.editor.set_font_size(prefs.get("font_size", 13))
        self.editor.set_syntax_highlight(prefs.get("syntax_highlight", True))
        self.editor.set_line_numbers(prefs.get("line_numbers", True))
        self.editor.set_highlight_current_line(prefs.get("highlight_line", True))
        self.editor.set_auto_indent(prefs.get("auto_indent", True))
        self.editor.set_spaces_instead_of_tabs(prefs.get("spaces_tabs", True))
        self.editor.set_line_length(prefs.get("line_length", 64))

    def _connect_controllers(self) -> None:
        """Give each controller the widgets and signals that are its own."""
        connect(self.converter, "conversion-started",  self.builds.on_started)
        connect(self.converter, "conversion-complete", self.builds.on_complete)
        connect(self.converter, "conversion-failed",   self.builds.on_failed)
        connect(self.converter, "conversion-stopped",  self.builds.on_stopped)
        self.builds.attach_chip(self._build_chip, self._chip_stack,
                                self._chip_icon, self._chip_spinner,
                                self._chip_label)
        self.documents.outside.attach_banner(self._disk_banner)
        self.opening.attach_menus(self._starters_menu, self._recent_menu)
        self.slides.attach(self.sidebar, self.editor)
        self.layout.attach(self._left_split, self._narrow_bp, self._sidebar_btn,
                           self._inspector_revealer, self._theme_panel_btn)
        self.panels.attach(self._inspector, self._theme_panel_btn)
        self._export_popover.start(self.exports)
        self._unsubscribe_prefs = self.prefs.subscribe(self._on_prefs_changed)

    def _connect_widgets(self) -> None:
        connect(self._open_btn, "clicked", self.opening.ask)
        connect(self.present_button, "clicked", self.talks.present)
        connect(self._build_chip, "clicked", self.builds.chip_clicked)

        connect(self.sidebar, "slide-selected", self._on_slide_selected)
        self.editor.connect_undo_notify(Weakly(self._on_undo_state_changed))
        connect(self.editor, "changed", self.clock.on_editor_changed)
        connect(self.editor, "cursor-moved", self.clock.on_cursor_moved)
        connect(self.editor, "notify-user", self._on_editor_notify_user)
        self._welcome.start(
            on_new=self.opening.start_here,
            on_open=self.opening.show_chooser,
            on_guide=self.opening.guide,
            on_open_recent=self.open_file,
        )

    def _connect_window(self) -> None:
        self.layout.follow_size()
        connect(self, "close-request",          self._on_close_request)
        connect(self, "notify::is-active", self._on_active_changed)
        connect(self, "destroy",                self._on_destroy)

    def _on_active_changed(self, *_args) -> None:
        """
        Look at the disk when the writer comes back from another program.

        Not every folder can be watched, so this is a moment to look at the
        file, and a picture may have been worked on.
        """
        if not self.is_active():
            return
        self.documents.outside.check()
        self.builds.update_chip()
        if self.builds.state() == "stale":
            self.clock.refresh()

    # ── What application.py reads ─────────────────────────────────────────────
    #
    # application.py asks a window whether it is holding a document before
    # reusing it.  Read-only, because the document controller
    # is the one that moves either of them.

    @property
    def _file_path(self) -> Path | None:
        return self.documents.file_path

    @property
    def _modified(self) -> bool:
        return self.documents.modified

    # ── Actions ───────────────────────────────────────────────────────────────

    def _setup_actions(self) -> None:
        actions = {
            "new":            self.opening.new,
            "open":           self.opening.ask,
            "save":           self._on_save,
            "save-as":        self._on_save_as,
            "convert":        self.builds.trigger,
            "export":         self.exports.export_pdf,
            "export-html":    self.exports.export_html,
            "export-images":  self.exports.export_images,
            "export-handout": self.exports.export_handout,
            "export-script":  self.exports.export_script,
            "open-pdf":       self.pdf.open,
            "show-output":    self.pdf.show_folder,
            "copy-pdf-path":  self.pdf.copy_path,
            "presenter":      self.talks.present,
            "rehearse":       self.talks.rehearse,
            "guide":          self.opening.guide,
            "shortcuts":      self._on_shortcuts,
            "insert-image":   self._on_insert_image,
            "toggle-sidebar":     self.layout.toggle_strip,
            "toggle-theme-panel": self.layout.toggle_inspector,
        }
        for name, callback in actions.items():
            action = Gio.SimpleAction.new(name, None)
            connect(action, "activate", callback)
            self.add_action(action)
        for name, act in {
            "undo":           self.editor.undo,
            "redo":           self.editor.redo,
            "find":           self.editor.show_find,
            "find-replace":   self.editor.show_find_replace,
            "insert-comment": self.editor.insert_comment,
            "bold":           self.editor.bold,
            "italic":         self.editor.italic,
            "link":           self.editor.insert_link,
        }.items():
            action = Gio.SimpleAction.new(name, None)
            connect_call(action, "activate", act)
            self.add_action(action)

        # The File › New window submenu names a starter deck by its key.
        new_from = Gio.SimpleAction.new("new-from", GLib.VariantType.new("s"))
        connect(new_from, "activate", self.opening.new_from)
        self.add_action(new_from)

        # Focus mode carries state so the menu can draw it checked, which
        # the plain actions above cannot do.
        focus = Gio.SimpleAction.new_stateful(
            "focus-mode", None, GLib.Variant.new_boolean(False)
        )
        connect(focus, "activate", self._on_focus_mode)
        self.add_action(focus)

        for name, keys in ACCELERATORS.items():
            self.get_application().set_accels_for_action(name, keys)
        for button, name in ((self._sidebar_btn,     "win.toggle-sidebar"),
                             (self._open_btn,        "win.open"),
                             (self._theme_panel_btn, "win.toggle-theme-panel"),
                             (self._share_btn,       "win.export"),
                             (self.present_button,   "win.presenter")):
            button.set_tooltip_text(
                with_key(button.get_tooltip_text() or "", name))

    # A Gio.SimpleAction calls its handler with (action, parameter), and
    # save(on_done=None) would take the action object as its continuation and
    # call it once the file landed.  So these two absorb the arguments; where
    # a controller's own method already does, the action is bound to that.

    def _on_save(self, *_) -> None:
        self.documents.save()

    def _on_save_as(self, *_) -> None:
        self.documents.save_as_dialog()

    # ── Closing ───────────────────────────────────────────────────────────────

    def _on_close_request(self, win) -> bool:
        if not self.documents.modified:
            self._shut_down()
            return False

        # Torn down only once the window is really going: cancelling the
        # question — or cancelling the Save As chooser behind it — leaves a
        # window the writer keeps typing in, and it must keep autosaving.
        self.documents.show_unsaved_dialog(
            on_save=self._close_now,
            on_discard=self._close_now,
        )
        return True

    def close_for_quit(self, on_closed) -> None:
        """
        Close as the close button would, and call *on_closed* once gone.

        *on_closed* is not called if the writer keeps the window: the quit
        that asked is over, and nothing is left waiting to resume it.
        """
        def close() -> None:
            self._close_now()
            on_closed()

        if not self.documents.modified:
            close()
            return
        self.documents.show_unsaved_dialog(on_save=close, on_discard=close)

    def _close_now(self) -> None:
        """Stop the window's timers and close it for good."""
        self._shut_down()
        self.destroy()

    def _shut_down(self) -> None:
        """Release everything that outlives a closed window."""
        # The prefs belong to the app and outlive this window.  Not done in
        # the "destroy" handler, which only runs once nothing holds the
        # window any more.
        self._unsubscribe_prefs()
        self.clock.stop()
        if self._autosave_source is not None:
            GLib.source_remove(self._autosave_source)
            self._autosave_source = None
        self.layout.stop()
        self.panels.stop()
        self.opening.stop()
        self.documents.shut_down()
        # The unpacked copy of a .pres.
        self.documents.discard_pres_temp()
        # End the builds, and delete the files they wrote to the cache.
        self.converter.shut_down()
        # Once it is gone, give its memory back.
        GLib.idle_add(release_unused, priority=GLib.PRIORITY_LOW)

    def _on_destroy(self, *_args) -> None:
        self.documents.discard_pres_temp()

    # ── Opening documents ─────────────────────────────────────────────────────

    # Public, and named what application.py calls them, so these names are
    # fixed.  Everything else is bound straight to the controller.

    def open_file(self, path: Path) -> None:
        self.documents.open_file(path)

    def show_guide(self) -> None:
        self.opening.guide()

    def restore_autosave(self, text: str) -> None:
        self.documents.restore_autosave(text)

    def new_window(self) -> MainWindow:
        """A presented window of this app.  Declared by DocumentHost."""
        win = MainWindow(application=self.get_application())
        win.present()
        return win

    # ── Other actions ─────────────────────────────────────────────────────────

    def _on_slide_selected(self, sidebar: Sidebar, index: int) -> None:
        self._go_to_slide(index)

    def _go_to_slide(self, index: int) -> None:
        self.editor.scroll_to_slide(index)
        # Re-render now rather than waiting for the cursor poll — a click
        # should land on the slide immediately.
        self.clock.go_to_slide(index)

    def _on_focus_mode(self, action, _param) -> None:
        self._set_focus_mode(not action.get_state().get_boolean())

    def _set_focus_mode(self, enabled: bool, persist: bool = True) -> None:
        """
        Turn focus mode on or off, and remember it for next time.

        *persist* is False when restoring at startup, which is reading the
        preference rather than setting it — writing it straight back would
        touch session.json on every launch for nothing.
        """
        enabled = bool(enabled)
        self.editor.set_focus_mode(enabled)
        action = self.lookup_action("focus-mode")
        if action is not None:
            action.set_state(GLib.Variant.new_boolean(enabled))
        if persist:
            save_editor_prefs({"focus_mode": enabled})

    def _on_undo_state_changed(self, can_undo: bool, can_redo: bool) -> None:
        # The buttons are gone; the menu items grey out via their actions.
        for name, enabled in (("undo", can_undo), ("redo", can_redo)):
            action = self.lookup_action(name)
            if action is not None:
                action.set_enabled(enabled)

    def _on_prefs_changed(self, prefs: PresentationPrefs, changed: set) -> None:
        # The strip quotes a per-slide time and the header a total, both at
        # the speaking rate, so a new rate re-times them in every window.
        if "speaking_rate" in changed:
            self.sidebar.set_speaking_rate(prefs.speaking_rate)
            self.update_word_count(self.clock.deck)

    def show_settings(self, *_args) -> None:
        # The window keeps no reference to the dialog: the theme manager,
        # which refreshes the inspector after an uninstall, is handed the
        # panel directly.
        SettingsDialog(self, self.prefs).present(self)

    def _on_shortcuts(self, *_args) -> None:
        build_shortcuts_dialog().present(self)

    def _on_insert_image(self, *_args) -> None:
        """
        Ask the editor for an image and insert it at the cursor.

        There is nothing to choose about layout on the way in, so this is
        the file chooser and nothing else.
        """
        self.editor.choose_image_to_insert()

    def _on_editor_notify_user(self, _editor, message: str) -> None:
        """Surface something the editor could only detect, not report."""
        self.show_toast(message, timeout=6)

    # ── The title ─────────────────────────────────────────────────────────────

    def set_document_title(self, name: str) -> None:
        # The document's name, and only that.  A window title carrying the
        # app name as well says it twice: the shell already knows which
        # application the window belongs to and shows it alongside.
        #
        # Every way a document arrives in the window names it here, so this
        # is also where the welcome page gives way to the editor.
        self._leave_welcome()
        self.set_title(name)
        self._title_label.set_title(name)

    def mark_modified(self) -> None:
        """Note that the buffer has moved on from disk, and say so in the title."""
        self.documents.modified = True
        self.set_document_title(self.documents.display_name + " •")

    def set_subtitle(self, text: str) -> None:
        """What the header says under the document's name."""
        self._title_label.set_subtitle(text)

    def update_word_count(self, deck: Deck) -> None:
        # Counted the way the strip and the presenter count it: what each
        # slide's script says, or its own text where there is no script.
        #
        # Speaking rate is user-configurable (default 110 WPM)
        timing  = deck.timing(self.prefs.speaking_rate)
        words   = timing.words
        minutes = max(1, round(timing.seconds / 60))
        if minutes < 60:
            # Translators: "~5 min to present", after the word count.
            time_str = _("{minutes} min to present").format(minutes=minutes)
        else:
            # Translators: hours and minutes, "1h 20m".
            time_str = _("{hours}h {minutes}m").format(
                hours=minutes // 60, minutes=minutes % 60)
        self.set_subtitle(
            ngettext("{words} word · ~{time}", "{words} words · ~{time}", words)
            .format(words=words, time=time_str))

    # ── Welcome page ──────────────────────────────────────────────────────────

    def _document_controls(self) -> list[Gtk.Widget]:
        """Header controls that act on a document."""
        return [self._sidebar_btn, self._open_btn, self._build_chip,
                self._theme_panel_btn, self._share_btn, self.present_button]

    @property
    def showing_welcome(self) -> bool:
        return self._pages.get_visible_child_name() == "welcome"

    def is_showing_welcome(self) -> bool:
        """The same, for a controller.  Declared by OpenHost."""
        return self.showing_welcome

    def show_welcome(self) -> None:
        """Show the welcome page.  Public: application.py calls it at launch."""
        self._welcome.show_recent(load_recent_files())
        self._pages.set_visible_child_name("welcome")
        self._set_document_controls(False)
        self.set_title(_("Presence"))
        self._title_label.set_title("")
        self._welcome.new_button.grab_focus()

    def _leave_welcome(self) -> None:
        if not self.showing_welcome:
            return
        self._pages.set_visible_child_name("editor")
        self._set_document_controls(True)
        self.editor.grab_focus()

    def _set_document_controls(self, enabled: bool) -> None:
        for widget in self._document_controls():
            widget.set_visible(enabled)
        for name in DOCUMENT_ACTIONS:
            action = self.lookup_action(name)
            if action is not None:
                action.set_enabled(enabled)

    # ── Messages ──────────────────────────────────────────────────────────────

    def hold_file_dialog(self, dialog) -> None:
        """
        Keep a strong reference to an open Gtk.FileDialog, or let one go.

        A dialog answered through an async callback is collected out from
        under that callback otherwise.  One door, so every flow that opens
        one releases it the same way.
        """
        self._active_file_dialog = dialog

    def show_error(self, message: str) -> None:
        """Show a persistent error in the banner (stays until dismissed)."""
        self.messages.say(message)

    def show_toast(self, message: str, timeout: int = 4,
                   button: str | None = None, on_button=None) -> None:
        """
        Show a short message that goes away by itself.

        With *button*, the toast also offers that one action, and
        *on_button* runs if the writer clicks it.
        """
        # Not markup: a message often names a file, which may have an & in it.
        toast = Adw.Toast(title=message, use_markup=False)
        toast.set_timeout(timeout)
        if button and on_button is not None:
            toast.set_button_label(button)
            toast.connect("button-clicked", lambda *_: on_button())
        self._toast_overlay.add_toast(toast)
