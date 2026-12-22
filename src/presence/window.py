"""
window.py — Main application window.
"""
from __future__ import annotations

import logging
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gio, GLib, Gdk

from .i18n import _, ngettext
from .editor     import Editor
from .sidebar    import Sidebar, sidebar_width
from .theme_panel    import ThemePanel
from .inspector      import Inspector
from .image_panel    import ImagePanel
from .settings_dialog import SettingsDialog
from .app_utils        import make_file_filter, make_filter_store

log = logging.getLogger(__name__)
from .converter  import Converter
from .export_controller import ExportController
from .document_controller import UNTITLED, DocumentController
from .build_coordinator import BuildCoordinator
from .settle_clock import SettleClock
from .presenter  import PresenterWindow
from .welcome import WelcomePage
from .shortcuts  import build_shortcuts_window
from .session    import (load_window_state, save_window_state,
                          load_editor_prefs, save_editor_prefs,
                          load_recent_files)
from .prefs      import PresentationPrefs
from .rehearsals import DeckRehearsals
from .session    import prune_recovery_files
from .model import Deck
from .slides import slide_ops
from .slides.frontmatter import parse_frontmatter, set_frontmatter_string
from .slides.utils import safe_subpath
from .slides.thumbnails_render import rasterizer_available
from .slides.starters import STARTERS, DEFAULT as DEFAULT_STARTER, starter


class _BusyIndicator:
    """
    A header button whose icon becomes a spinner while it is working.

    Present and Export can both start work that does not finish on the click:
    a build has to run first, and an image or handout export then rasterizes
    the whole deck.  Until now the button went insensitive and the only sign
    of life was the build chip at the other end of the header — the control
    the writer pressed looked broken rather than busy.

    Waits are counted rather than flagged, because an export takes one for the
    build and another for the render and the two overlap; the button has to
    stay busy until the last of them lets go.
    """

    def __init__(self, button: Gtk.Widget, icon_name: str) -> None:
        self._button  = button
        self._spinner = Gtk.Spinner()
        self._stack   = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.add_named(Gtk.Image.new_from_icon_name(icon_name), "idle")
        self._stack.add_named(self._spinner, "busy")
        button.set_child(self._stack)
        self._waits = 0

    @property
    def busy(self) -> bool:
        return self._waits > 0

    def __call__(self, busy: bool) -> None:
        """Take or release one wait — usable directly as an on_wait callback."""
        self._waits = max(0, self._waits + (1 if busy else -1))
        if self._waits:
            self._spinner.start()
            self._stack.set_visible_child_name("busy")
        else:
            self._stack.set_visible_child_name("idle")
            self._spinner.stop()
        self._button.set_sensitive(not self._waits)


#: What the strip's add-slide button puts in.
_NEW_SLIDE = "## New slide\n\nYour content here."


class MainWindow(Adw.ApplicationWindow):
    # A draft that was never given a name is offered back once per launch, by
    # whichever of the two paths in `Startup recovery` below gets there first.
    # Per class, not per window, so File > New does not re-ask.
    _untitled_recovery_done: bool = False
    # And the recovery directory is swept once per launch.  Nothing ever
    # swept it before: delete_recovery_file() only unlinks the name the
    # current hashing scheme produces.
    _recovery_swept: bool = False

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        # The same name the header shows before a document has one.  This was
        # the app name, so a fresh window's title bar and its task-switcher
        # entry disagreed with each other until the first save.
        self.set_title(UNTITLED)

        state = load_window_state()
        self.set_default_size(state.get("width", 1400), state.get("height", 860))
        if state.get("maximized"):
            self.maximize()
        self._theme_panel_open: bool = state.get("theme_panel_visible", False)
        self._thumbnail_size:   int  = state.get("thumbnail_size", 320)

        # Where the document is and what the build made of it are owned by
        # the two controllers below, not by this window.
        #
        # Strong reference to any active Gtk.FileDialog to prevent GC collection
        # before the user completes the async operation. Cleared in each callback.
        self._active_file_dialog = None
        # Debounce source for window-size saves (#96)
        self._size_save_source: int | None = None
        # Debounce source for writing the thumbnail size down.  Deferred so
        # dragging the slider stays smooth.  The re-render it also needs is
        # the clock's, not this window's.
        self._thumb_size_source: int | None = None
        # Whether slides can be rasterized at all, so a machine without
        # Poppler or Cairo does not ask on every keystroke.
        self._can_rasterize: bool = rasterizer_available()
        # What the inspector is currently showing, so a keystroke that
        # changes neither does not restart its thumbnail render.
        self._panel_shown_theme: str = ""
        self._panel_shown_ratio: str = ""
        # The logo the panel shows, so a settle that did not move it does
        # not redraw the row.  A sentinel, because None means "no logo".
        self._panel_shown_logo: "Path | None | object" = object()
        # Which line the inspector's image context was opened on, so the
        # panel writes back to the picture it is showing rather than to
        # whichever one the cursor has since wandered onto.
        self._image_line: int = -1

        # Built before the UI, because the header bar wires its chip and its
        # buttons straight to them.
        self.exports   = ExportController(self)
        self.documents = DocumentController(self)
        self.builds    = BuildCoordinator(self)
        # When a keystroke becomes a picture, and which slide is under the
        # cursor.  Built here with the rest; it only stores this window.
        self.clock     = SettleClock(self)

        prefs = load_editor_prefs()

        self.converter = Converter(
            theme=prefs.get("theme", "light"),
            ratio=prefs.get("ratio", "16:9"),
            logo_path=Path(prefs["logo"]) if prefs.get("logo") else None,
            logo_scale=prefs.get("logo_scale", 1.0),
        )
        self.converter.connect("conversion-started",  self.builds.on_started)
        self.converter.connect("conversion-complete", self.builds.on_complete)
        self.converter.connect("conversion-failed",   self.builds.on_failed)

        # The presentation settings belong to the application, so a change
        # made in Settings reaches every window (prefs.py).  A window made
        # without one — none is, outside a test — reads its own copy.
        app = self.get_application()
        self.prefs: PresentationPrefs = (getattr(app, "prefs", None)
                                         or PresentationPrefs.load())
        self._unsubscribe_prefs = self.prefs.subscribe(self._on_prefs_changed)
        # How long each slide took the last time it was rehearsed.
        self.rehearsals = DeckRehearsals()

        self._build_ui()
        self._setup_actions()
        self._setup_recent_actions()
        # Attach ThemePanel now that converter is available (#attach needs it)
        self._theme_panel.attach(self, self.converter)

        # Restore persisted panel visibility — done after _build_ui so the
        # revealer and button already exist.  Starts hidden by default so the
        # panel doesn't inflate the window's minimum width at startup.
        if self._theme_panel_open:
            self._theme_panel_btn.set_active(True)

        self.sidebar.set_speaking_rate(self.prefs.speaking_rate)
        self.sidebar.set_rehearsal_source(self._rehearsed_for)
        # notify=False: this is reading the stored setting, not changing it.
        self.sidebar.set_thumbnail_size(self._thumbnail_size, notify=False)
        self._apply_sidebar_width()

        # Apply persisted editor preferences (#50 + editor tab)
        self.editor.set_font_size(prefs.get("font_size", 13))
        self.editor.set_syntax_highlight(prefs.get("syntax_highlight", True))
        self.editor.set_line_numbers(prefs.get("line_numbers", True))
        self.editor.set_highlight_current_line(prefs.get("highlight_line", True))
        self.editor.set_auto_indent(prefs.get("auto_indent", True))
        self.editor.set_spaces_instead_of_tabs(prefs.get("spaces_tabs", True))
        self.editor.set_line_length(prefs.get("line_length", 64))
        # Focus mode is a mode, not a setting, but it still outlives the
        # window: the app should open the way it was left.
        self._set_focus_mode(prefs.get("focus_mode", False), persist=False)

        self._autosave_source: int | None = GLib.timeout_add_seconds(30, self.documents.autosave)
        # On idle, so application.py has finished deciding what this window
        # holds, and so the window is mapped first: a dialog presented
        # before that can end up unparented on Wayland (#47).
        self._untitled_recovery_source: int | None = GLib.idle_add(
            self._check_untitled_recovery)

        self.clock.start()

        self.connect("notify::default-width",  self._on_size_changed)
        self.connect("notify::default-height", self._on_size_changed)
        self.connect("notify::maximized",      self._on_size_changed)
        self.connect("close-request",          self._on_close_request)
        # Not every folder can be watched, so coming back to the window from
        # another program is also a moment to look at the file.
        self.connect("notify::is-active",
                     lambda win, _p: win.is_active() and self.documents.check_disk())
        self.connect("destroy",                self._on_destroy)

        self.builds.update_chip()

    # ── What application.py reads ─────────────────────────────────────────────
    #
    # application.py asks a window whether it is holding a document before
    # reusing it.  Read-only, because the document controller
    # is the one that moves either of them.

    @property
    def _file_path(self) -> "Path | None":
        return self.documents.file_path

    @property
    def _modified(self) -> bool:
        return self.documents.modified

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        # AdwToolbarView must be the direct content of AdwApplicationWindow so
        # that libadwaita can integrate header bars with the window chrome.
        # Nesting it inside AdwToastOverlay breaks this integration and causes
        # a gtk_box_append critical from libadwaita's internal layout code.
        root = Adw.ToolbarView()
        self.set_content(root)

        root.add_top_bar(self._build_header())

        # Use Adw.Banner only for persistent app-level messages (#20)
        self.banner = Adw.Banner(title="")
        self.banner.set_button_label(_("Close"))   # HIG standard label (#23)
        self.banner.set_revealed(False)
        self.banner.connect("button-clicked", lambda *_: self.banner.set_revealed(False))
        root.add_top_bar(self.banner)

        # Says when another program has changed the open file.  Its words and
        # its button belong to the document controller, which watches the file.
        disk_banner = Adw.Banner(title="")
        disk_banner.set_revealed(False)
        root.add_top_bar(disk_banner)
        self.documents.attach_disk_banner(disk_banner)

        self.sidebar     = Sidebar()
        self.editor      = Editor()
        self._theme_panel = ThemePanel()
        self._image_panel = ImagePanel()
        self._inspector = Inspector(self._theme_panel, self._image_panel)

        self.sidebar.connect("slide-selected",       self._on_slide_selected)
        self.sidebar.connect("slide-insert-after",   self._on_slide_insert_after)
        self.sidebar.connect("slides-reordered",     self._on_slides_reordered)
        self.sidebar.connect("slide-move",           self._on_slide_move)
        self.sidebar.connect("slide-duplicate",      self._on_slide_duplicate)
        self.sidebar.connect("slide-delete",         self._on_slide_delete)
        self.editor.connect("move-slide",            self._on_editor_move_slide)
        self.sidebar.connect("thumbnail-size-changed", self._on_thumbnail_size)
        self.editor.connect_undo_notify(self._on_undo_state_changed)
        self.editor.set_insert_image_callback(self._on_insert_image)
        self.editor.connect("changed",               self.clock.on_editor_changed)
        self.editor.connect("notify-user",           self._on_editor_notify_user)
        self._theme_panel.connect("rebuild-needed",   self._on_theme_panel_rebuild)
        self._theme_panel.connect("theme-changed",    self._on_panel_theme_changed)
        self._theme_panel.connect("ratio-changed",    self._on_panel_ratio_changed)
        self._theme_panel.set_document_logo_handler(self._on_panel_logo)
        self._image_panel.connect("attrs-changed",    self._on_image_attrs_changed)
        self.editor.set_image_context_callback(self._on_image_context)

        # Right sidebar: theme panel shown inline via a Revealer.
        # Using a Revealer (not a nested OverlaySplitView) avoids the overlay
        # clipping issues that arise when OverlaySplitView is used as the
        # *content* of another OverlaySplitView.
        self._theme_sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        self._theme_revealer = Gtk.Revealer()
        self._theme_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self._theme_revealer.set_reveal_child(False)
        # set_visible(False) removes the revealer from layout negotiation entirely,
        # so the ThemePanel's set_size_request(300) doesn't inflate the window's
        # minimum width at startup.  set_reveal_child alone only clips rendering.
        self._theme_revealer.set_visible(False)
        self._theme_revealer.set_hexpand(False)
        self._theme_revealer.connect(
            "notify::child-revealed", self._on_theme_revealer_state_changed
        )
        panel_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        panel_box.append(self._theme_sep)
        panel_box.append(self._inspector)
        self._theme_revealer.set_child(panel_box)

        # The window is the source and the strip beside it.  There was a
        # second pane here showing the slide under the cursor at reading
        # size, which is now what the strip itself does — at whatever size
        # the writer sets — so the editor gets the width back.
        self.editor.set_size_request(360, -1)
        self.editor.set_hexpand(True)
        self.editor.set_vexpand(True)

        editor_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        editor_row.append(self.editor)
        editor_row.append(self._theme_revealer)

        # Left sidebar: thumbnail strip, collapses to drawer on narrow windows.
        self._left_split = Adw.OverlaySplitView()
        self._left_split.set_sidebar_position(Gtk.PackType.START)
        self._left_split.set_sidebar(self.sidebar)
        self._left_split.connect(
            "notify::show-sidebar", self._on_left_split_show_changed
        )

        self._left_split.set_content(editor_row)

        # Wrap main content in ToastOverlay so theme-install toasts work (#2).
        # Placed inside ToolbarView's content area (not wrapping the ToolbarView)
        # so toasts appear over the content but not over header bars.
        # The welcome page and the editor take turns in the window.  A
        # window starts on the editor; application.py asks for the welcome
        # page only when the app is started with no file (show_welcome()).
        self._welcome = WelcomePage(
            on_new=lambda: self._start_new_here(),
            on_open=lambda: self._show_open_dialog(),
            on_open_recent=lambda path: self.open_file(path),
        )
        self._pages = Gtk.Stack()
        self._pages.add_named(self._left_split, "editor")
        self._pages.add_named(self._welcome, "welcome")
        self._pages.set_visible_child_name("editor")

        self._toast_overlay = Adw.ToastOverlay()
        self._toast_overlay.set_child(self._pages)
        root.set_content(self._toast_overlay)

        # Below this there is not enough room for the source and the strip
        # side by side, so the strip becomes a drawer and the chip drops its
        # label.  The threshold follows the chosen thumbnail size, because
        # what matters is the room left for the text rather than the width of
        # the window; _apply_sidebar_width() moves it when the slider does.
        self._narrow_bp = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 1px")
        )
        self._narrow_bp.add_setter(self._left_split, "collapsed", True)
        # Header gets crowded; the chip's icon still carries the state.
        self._narrow_bp.add_setter(self._chip_label, "visible", False)
        self.add_breakpoint(self._narrow_bp)
        self._apply_sidebar_width()

    def _build_header(self) -> Adw.HeaderBar:
        bar = Adw.HeaderBar()

        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("open-menu-symbolic")
        menu_btn.set_tooltip_text(_("Main menu"))
        menu_btn.set_menu_model(self._build_app_menu())
        bar.pack_start(menu_btn)

        self._sidebar_btn = Gtk.ToggleButton()
        self._sidebar_btn.set_icon_name("sidebar-show-symbolic")
        self._sidebar_btn.set_tooltip_text(_("Show slide panel (F9)"))
        self._sidebar_btn.set_active(True)
        self._sidebar_btn.connect("toggled", self._on_sidebar_toggled)
        bar.pack_start(self._sidebar_btn)

        # New, Save, Save as, Undo and Redo used to sit here.  Every one of
        # them has a universal keystroke and a menu entry, and GNOME does not
        # want them in the header; opening a document is the one thing here
        # that a newcomer cannot guess a shortcut for.
        open_btn = Gtk.Button()
        open_btn.set_child(Gtk.Image.new_from_icon_name("document-open-symbolic"))
        open_btn.set_tooltip_text(_("Open… (Ctrl+O)"))
        open_btn.update_property([Gtk.AccessibleProperty.LABEL], [_("Open")])
        open_btn.add_css_class("flat")
        open_btn.connect("clicked", self._on_open)
        bar.pack_start(open_btn)
        self._open_btn = open_btn

        self._title_label = Adw.WindowTitle(title=_("Untitled"), subtitle="")
        bar.set_title_widget(self._title_label)

        self._build_chip = self._build_status_chip()

        # Theme panel toggle — right sidebar visibility (F10)
        self._theme_panel_btn = Gtk.ToggleButton()
        self._theme_panel_btn.set_icon_name("sidebar-show-right-symbolic")
        self._theme_panel_btn.set_tooltip_text(_("Show inspector (F10)"))
        self._theme_panel_btn.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("Show inspector")]
        )
        self._theme_panel_btn.set_active(False)
        self._theme_panel_btn.add_css_class("flat")
        self._theme_panel_btn.connect("toggled", self._on_theme_panel_toggled)
        bar.pack_end(self._theme_panel_btn)

        # Export — one verb, with the format as the choice inside it.  This
        # was "Share / export" over a popover that mixed three formats with
        # opening the working PDF and revealing its folder; those are about
        # the build rather than about handing a deck to someone, and have
        # moved to the menu.
        self._share_btn = Gtk.MenuButton()
        self._share_btn.set_icon_name("document-send-symbolic")
        self._share_btn.set_tooltip_text(_("Export… (Ctrl+P for PDF)"))
        self._share_btn.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("Export")]
        )
        self._share_btn.add_css_class("flat")
        self._share_btn.set_popover(self._build_share_popover())
        # Enabled from the start.  Every format routes through
        # builds.with_current_build(), which builds first when the deck has
        # on, so there is nothing left for a greyed-out button to protect
        # against — only a control that looked broken until a build happened.
        self.export_busy = _BusyIndicator(
            self._share_btn, "document-send-symbolic"
        )
        bar.pack_end(self._share_btn)

        # Present button — converts (if needed) then opens presenter mode.
        self.present_button = Gtk.Button()
        self._present_busy = _BusyIndicator(
            self.present_button, "media-playback-start-symbolic"
        )
        self.present_button.set_tooltip_text(_("Present (F5)"))
        self.present_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_("Present")]
        )
        self.present_button.add_css_class("suggested-action")
        self.present_button.connect("clicked", self._on_present_clicked)
        bar.pack_end(self.present_button)

        # Packed last so it sits leftmost of the end group, beside Present:
        # it describes the state of what Present and Share act on.
        bar.pack_end(self._build_chip)

        return bar

    def _build_status_chip(self) -> Gtk.Button:
        """
        The one place that says whether the build matches the document.

        Replaces a bare spinner plus a toast on every successful build: state
        you can miss and a notification for something routine.  Clicking it
        rebuilds, so the indicator and its remedy are the same control.
        """
        icon    = Gtk.Image.new_from_icon_name("object-select-symbolic")
        spinner = Gtk.Spinner()

        visual = Gtk.Stack()
        visual.add_named(icon, "icon")
        visual.add_named(spinner, "spinner")

        # Kept on the window only because the breakpoint hides it at narrow
        # widths; everything it *says* comes from the coordinator.
        self._chip_label = Gtk.Label(label=_("Up to date"))
        self._chip_label.add_css_class("caption")

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.append(visual)
        box.append(self._chip_label)

        chip = Gtk.Button()
        chip.set_child(box)
        chip.add_css_class("flat")
        chip.connect("clicked", self.builds.trigger)
        self.builds.attach_chip(chip, visual, icon, spinner, self._chip_label)
        return chip

    def _build_share_popover(self) -> Gtk.Popover:
        """
        Build the Export popover: the formats, and nothing else.

        A boxed list of Adw.ActionRows.  These rows were hand-built out of
        flat Gtk.Buttons carrying an icon and two stacked labels, in the
        shape of an ActionRow — under a comment saying that was the HIG
        pattern.  Using the row itself brings the styling, the row height,
        the activation behaviour and the accessible role with it.
        """
        popover = Gtk.Popover()
        popover.set_has_arrow(True)

        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        listbox.set_size_request(260, -1)
        listbox.set_margin_top(6)
        listbox.set_margin_bottom(6)
        listbox.set_margin_start(6)
        listbox.set_margin_end(6)

        def _row(icon: str, label: str, subtitle: str, cb) -> None:
            row = Adw.ActionRow(title=label, subtitle=subtitle)
            row.add_prefix(Gtk.Image.new_from_icon_name(icon))
            row.set_activatable(True)
            row.connect("activated", lambda *_: (popover.popdown(), cb()))
            listbox.append(row)

        _row("document-save-symbolic", _("PDF…"),
             _("The deck as a PDF file"), self.exports.export_pdf)
        _row("text-x-generic-symbolic", _("HTML…"),
             _("A self-contained web page"), self.exports.export_html)
        _row("image-x-generic-symbolic", _("Images…"),
             _("One PNG per slide, into a folder"), self.exports.export_images)
        _row("view-paged-symbolic", _("Handout…"),
             _("Your slides and script, to read or print"), self.exports.export_handout)
        _row("x-office-document-symbolic", _("Script…"),
             _("Your speaker notes, as text"), self.exports.export_script)

        popover.set_child(listbox)
        return popover

    def _build_app_menu(self) -> Gio.Menu:
        """
        The menu now holds everything the header stopped showing.

        Two verbs act on the document — Save writes the Markdown, Export
        writes a deck someone else can open — and the build that sits between
        them is not a concept the menu mentions.
        """
        menu = Gio.Menu()

        s0 = Gio.Menu()
        # A new window starts from one of the starter decks.  Ctrl+N opens
        # the default one without asking.
        new_menu = Gio.Menu()
        for st in STARTERS:
            new_menu.append(st.label, f"win.new-from::{st.key}")
        s0.append_submenu(_("New window"), new_menu)
        s0.append(_("Open…"),       "win.open")
        s0.append(_("Save"),        "win.save")
        s0.append(_("Save as…"),    "win.save-as")
        menu.append_section(None, s0)

        s1 = Gio.Menu()
        s1.append(_("Undo"), "win.undo")
        s1.append(_("Redo"), "win.redo")
        menu.append_section(None, s1)

        # A mode you turn on while writing, not a preference you configure
        # once, so it belongs in the menu rather than in Settings.  The
        # action is stateful, which is what draws this as a check item.
        s1b = Gio.Menu()
        s1b.append(_("Focus mode"), "win.focus-mode")
        menu.append_section(None, s1b)

        export_menu = Gio.Menu()
        export_menu.append(_("PDF…"),    "win.export")
        export_menu.append(_("HTML…"),   "win.export-html")
        export_menu.append(_("Images…"),  "win.export-images")
        export_menu.append(_("Handout…"), "win.export-handout")
        export_menu.append(_("Script…"),  "win.export-script")
        menu.append_submenu(_("Export"), export_menu)

        # Present is the header's button; Rehearse is the same view without
        # the audience, and is asked for less often, so it is a menu item.
        s2 = Gio.Menu()
        s2.append(_("Rehearse"), "win.rehearse")
        menu.append_section(None, s2)

        s3 = Gio.Menu()
        s3.append(_("Open the built PDF"), "win.open-pdf")
        s3.append(_("Show output folder"), "win.show-output")
        s3.append(_("Copy PDF path"),      "win.copy-pdf-path")
        menu.append_section(None, s3)

        self._recent_menu = Gio.Menu()
        self._rebuild_recent_menu()
        menu.append_submenu(_("Recent files"), self._recent_menu)

        s4 = Gio.Menu()
        s4.append(_("Keyboard shortcuts"), "win.shortcuts")
        s4.append(_("Settings…"),          "app.preferences")
        s4.append(_("About Presence"),     "app.about")
        menu.append_section(None, s4)
        return menu

    def _rebuild_recent_menu(self) -> None:
        self._recent_menu.remove_all()
        recents = load_recent_files()
        if not recents:
            return

        # load_recent_files() has already left out every file that is no
        # longer there, so each entry here is one that opens.  A "Missing
        # files" section used to follow, and could never appear.
        for i, p in enumerate(recents[:8]):
            self._recent_menu.append(Path(p).name, f"win.open-recent-{i}")

    # ── Actions ───────────────────────────────────────────────────────────────

    def _setup_actions(self) -> None:
        # Accelerators are lists: a standard key GNOME reserves for a verb
        # goes first, and any older binding this app taught follows it.
        actions = [
            ("new",      self._on_new,            ["<primary>n"]),
            ("open",     self._on_open,            ["<primary>o"]),
            ("save",     self._on_save,            ["<primary>s"]),
            ("save-as",  self._on_save_as,         ["<primary><shift>s"]),
            # Ctrl+Return still triggers a manual rebuild for power users
            ("convert",  self.builds.trigger,      ["<primary>Return"]),
            ("undo",         lambda *_: self.editor.undo(),              ["<primary>z"]),
            ("redo",         lambda *_: self.editor.redo(),              ["<primary><shift>z"]),
            ("find",         lambda *_: self.editor.show_find(),         ["<primary>f"]),
            ("find-replace", lambda *_: self.editor.show_find_replace(), ["<primary>h"]),
            # Ctrl+P is the system's Print, and a deck printed to a file is
            # exactly what Export PDF writes; it used to open the presenter,
            # which left the nearest thing to Print on Ctrl+Shift+E alone.
            # That binding is kept — it is what this app taught.
            ("export",       self.exports.export_pdf,          ["<primary>p", "<primary><shift>e"]),
            ("export-html",   self.exports.export_html,                       None),
            ("export-images", self.exports.export_images,                     None),
            ("export-handout", self.exports.export_handout,                    None),
            ("export-script",  self.exports.export_script,                     None),
            ("open-pdf",      self._on_open_pdf_clicked,                  None),
            ("show-output",   self._on_show_in_file_manager,              None),
            ("copy-pdf-path", self._on_copy_pdf_path,                     None),
            # Through _on_present_clicked, not _on_presenter: the shortcut
            # used to open the presenter against whatever the last build
            # left behind, while the button beside it built first.  F5 is
            # what every other presentation tool starts a slideshow with.
            ("presenter",    self._on_present_clicked,                    ["F5"]),
            # Shift+F5 beside it: the same view, alone, timing every slide.
            ("rehearse",     self._on_rehearse_clicked,          ["<shift>F5"]),
            # Ctrl+? is the HIG's key for this; F1 is Help, and stays bound
            # here only because Presence ships no help manual for it to open.
            ("shortcuts",    self._on_shortcuts,          ["<primary>question", "F1"]),
            ("insert-image",   self._on_insert_image,   None),
            ("insert-comment", self._on_insert_comment, None),
            ("bold",   lambda *_: self.editor.bold(),         ["<primary>b"]),
            ("italic", lambda *_: self.editor.italic(),       ["<primary>i"]),
            ("link",   lambda *_: self.editor.insert_link(),  ["<primary>k"]),
            # Panel toggles: slides F9, themes F10 (#75)
            ("toggle-sidebar",       self._on_toggle_sidebar,       ["F9"]),
            ("toggle-theme-panel",   self._on_toggle_theme_panel,   ["F10"]),
        ]
        for name, cb, accels in actions:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", cb)
            self.add_action(action)
            if accels:
                self.get_application().set_accels_for_action(
                    f"win.{name}", accels
                )

        # app.preferences is the Application's action, but only a window is
        # ever around to bind it; Ctrl+comma is the GNOME-wide key for it.
        self.get_application().set_accels_for_action(
            "app.preferences", ["<primary>comma"]
        )

        # The File › New window submenu names a starter deck by its key.
        new_from = Gio.SimpleAction.new("new-from", GLib.VariantType.new("s"))
        new_from.connect("activate", self._on_new_from)
        self.add_action(new_from)

        # Focus mode carries state so the menu can draw it checked, which
        # the plain actions above cannot do.
        focus = Gio.SimpleAction.new_stateful(
            "focus-mode", None, GLib.Variant.new_boolean(False)
        )
        focus.connect("activate", self._on_focus_mode)
        self.add_action(focus)
        self.get_application().set_accels_for_action(
            "win.focus-mode", ["<primary><shift>f"]
        )

    def _setup_recent_actions(self) -> None:
        recents = load_recent_files()
        for i, p in enumerate(recents[:8]):
            path   = Path(p)
            action = Gio.SimpleAction.new(f"open-recent-{i}", None)
            # Disable the action if the file no longer exists (#55) so the
            # greyed-out menu item is non-interactive, matching HIG guidance.
            action.set_enabled(path.exists())
            action.connect("activate", lambda *_, p=path: self.documents.check_unsaved(lambda: self.open_file(p)))
            self.add_action(action)

    def refresh_recent_actions(self) -> None:
        for i in range(8):
            self.remove_action(f"open-recent-{i}")
        self._setup_recent_actions()
        self._rebuild_recent_menu()

    # ── Unsaved changes ───────────────────────────────────────────────────────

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
        # the "destroy" handler: PyGObject keeps a reference to the window,
        # so GTK does not dispose it, and "destroy" does not fire, until the
        # process ends.
        self._unsubscribe_prefs()
        self.clock.stop()
        for attr in ("_autosave_source", "_size_save_source",
                     "_thumb_size_source", "_untitled_recovery_source"):
            src = getattr(self, attr, None)
            if src is not None:
                GLib.source_remove(src)
                setattr(self, attr, None)
        self.documents.shut_down()
        # The unpacked copy of a .pres.  Only the "destroy" handler removed
        # it, and that does not run while the app does (see above), so every
        # bundle opened left a folder behind in the temp directory.
        self.documents.discard_pres_temp()
        # Delete the files the builds wrote along the way: the draft's PDF
        # and the HTML every build writes to the cache folder.
        self.builds.cleanup_scratch()
        self.converter.discard_html_output()

    # ── File operations ───────────────────────────────────────────────────────

    # Public, and named what application.py calls them, so these two names
    # are fixed; everything else the window used to
    # forward to a controller is now bound straight to the controller.

    def open_file(self, path: Path) -> None:
        self.documents.open_file(path)

    def restore_autosave(self, text: str) -> None:
        self.documents.restore_autosave(text)

    def new_window(self) -> "MainWindow":
        """A presented window of this app.  Declared by DocumentHost."""
        win = MainWindow(application=self.get_application())
        win.present()
        return win

    # ── Startup recovery ──────────────────────────────────────────────────────
    #
    # application.py offers a newer autosave back for exactly one document:
    # the file that was open at the last exit, when the app is launched with
    # no file of its own.  It cannot offer a draft that was never *saved*,
    # because it looks a recovery file up by the path of the document it
    # belongs to and a draft has none — so the autosave timer wrote a file
    # every thirty seconds, toasted "Autosaved", and nothing ever read it
    # back.  The missing half lives here.

    def _sweep_recovery_once(self) -> None:
        """Drop abandoned recovery files, once per launch."""
        if MainWindow._recovery_swept:
            return
        MainWindow._recovery_swept = True
        removed = prune_recovery_files()
        if removed:
            log.info("Removed %d abandoned recovery file(s)", len(removed))

    def _check_untitled_recovery(self) -> bool:
        """Offer back a draft that was never given a name — once, at launch."""
        self._untitled_recovery_source = None
        self._sweep_recovery_once()
        if MainWindow._untitled_recovery_done:
            return GLib.SOURCE_REMOVE       # another window asked already
        MainWindow._untitled_recovery_done = True
        self._offer_untitled_draft()
        return GLib.SOURCE_REMOVE

    def _offer_untitled_draft(self) -> None:
        """Ask about the newest abandoned draft, if there is one."""
        draft = self.documents.pending_untitled_draft()
        if draft is not None:
            self.documents.ask_restore_draft(draft)

    # ── .pres bundle support ──────────────────────────────────────────────────
    #
    # Extracting, re-packing and cleaning up a bundle is all about where the
    # document is, so it lives in DocumentController.  What is left here is
    # the window's own destroy signal.

    def _on_destroy(self, *_) -> None:
        self.documents.discard_pres_temp()

    def _on_prefs_changed(self, prefs: PresentationPrefs, changed: set) -> None:
        # The strip quotes a per-slide time and the header a total, both at
        # the speaking rate, so a new rate re-times them in every window.
        if "speaking_rate" in changed:
            self.sidebar.set_speaking_rate(prefs.speaking_rate)
            self.update_word_count(self.clock.deck)

    # ── Signal handlers ───────────────────────────────────────────────────────

    def sync_panel_to_document(self, deck: Deck) -> None:
        """
        Show the inspector the theme and ratio this document renders at.

        Frontmatter outranks the app's own setting — `_render_context()`
        reads `meta.get("theme", self.theme)` — so a deck carrying
        `theme: berlin` comes out berlin whatever this machine last chose,
        while the panel went on showing this machine's choice.  Which meant
        the panel could name one theme and the slides beside it be another.

        Display only: `select_theme()` and `select_ratio()` set the controls
        without touching the converter or emitting, so nothing here starts a
        build.  Both are skipped when the value has not moved, because
        showing a theme re-renders its preview thumbnail.
        """
        meta = deck.meta
        theme = str(meta.get("theme") or self.converter.theme)
        if theme != self._panel_shown_theme and self._theme_panel.has_theme(theme):
            self._panel_shown_theme = theme
            self._theme_panel.select_theme(theme)

        ratio = str(meta.get("ratio") or self.converter.ratio)
        if ratio != self._panel_shown_ratio:
            self._panel_shown_ratio = ratio
            self._theme_panel.select_ratio(ratio)

        # The logo the document renders with, by the converter's rule: the
        # deck's own when it has a `logo:` key, the app's when it does not.
        logo = (self._document_logo(meta) if "logo" in meta
                else self.converter.logo_path)
        if logo != self._panel_shown_logo:
            self._panel_shown_logo = logo
            self._theme_panel.show_logo(logo)

    def _document_logo(self, meta: dict) -> "Path | None":
        """The picture a deck's `logo:` names, if it is in the deck's folder."""
        base = self.documents.base_dir
        if not meta.get("logo") or base is None:
            return None
        return safe_subpath(base, str(meta["logo"])) or None

    def _on_panel_logo(self, path: "Path | None") -> bool:
        """
        The writer chose a logo in the panel, or removed it (*path* None).

        A deck with a `logo:` key renders that and nothing else, so the
        choice goes into the key, as the theme and ratio do: the picture is
        copied into the deck's `assets/` folder, the only place the key may
        point.  Returns False for a deck without the key, which leaves the
        choice to the panel as the app's own logo.
        """
        meta, _body = parse_frontmatter(self.editor.get_text())
        if "logo" not in meta:
            return False
        if path is None:
            value = ""
        else:
            value = self.editor.copy_into_assets(path)
            if value is None:
                self.show_toast(_("Save the deck first, so its logo has a "
                                "folder to go in"))
                return True
        self._sync_frontmatter_key("logo", value)
        meta, _body = parse_frontmatter(self.editor.get_text())
        self._panel_shown_logo = self._document_logo(meta)
        self._theme_panel.show_logo(self._panel_shown_logo)
        return True

    # ── The live slide ────────────────────────────────────────────────────────

    def _apply_sidebar_width(self) -> None:
        """
        Size the strip to the chosen thumbnail size, and move the breakpoint.

        Both bounds are set to the same number so the strip is exactly that
        wide: OverlaySplitView otherwise sizes its sidebar as a fraction of
        the window and the maximum alone would not widen it.
        """
        width = sidebar_width(self.sidebar.thumbnail_width)
        self._left_split.set_min_sidebar_width(width)
        self._left_split.set_max_sidebar_width(width)
        # Collapse to a drawer once the editor would be left under ~540px.
        self._narrow_bp.set_condition(
            Adw.BreakpointCondition.parse(f"max-width: {width + 540}px")
        )

    def live_render_width(self) -> int | None:
        """
        Width to rasterize the slide under the cursor at, or None for nobody.

        The strip is the only thing that shows it now, so this is its
        thumbnail size in device pixels — and None whenever the strip is put
        away or the machine cannot rasterize, so a writer who has hidden it
        pays nothing for it.
        """
        if not self._can_rasterize or not self._left_split.get_show_sidebar():
            return None
        return self.sidebar.thumbnail_width * max(1, self.get_scale_factor())

    def _on_thumbnail_size(self, _sidebar, width: int) -> None:
        """
        The size slider moved: widen the strip, then catch up behind it.

        The resize itself is immediate — the pictures are already rasterized
        larger than the slider can ask for, so this is a relayout.  The two
        slower consequences are deferred so a drag stays smooth: writing the
        setting down, and re-rendering the slide under the cursor, whose
        picture came from the live path at the old size rather than from the
        build's oversized one.
        """
        self._thumbnail_size = width
        self._apply_sidebar_width()
        self._debounce("_thumb_size_source", 400, self._flush_thumbnail_size)
        self.clock.request_render_soon()

    def _flush_thumbnail_size(self) -> bool:
        self._thumb_size_source = None
        self._save_window_state()
        return GLib.SOURCE_REMOVE

    def _on_undo_state_changed(self, can_undo: bool, can_redo: bool) -> None:
        # The buttons are gone; the menu items grey out via their actions.
        for name, enabled in (("undo", can_undo), ("redo", can_redo)):
            action = self.lookup_action(name)
            if action is not None:
                action.set_enabled(enabled)

    def _on_slide_selected(self, sidebar: Sidebar, index: int) -> None:
        self.editor.scroll_to_slide(index)
        # Re-render now rather than waiting for the cursor poll — a click
        # should land on the slide immediately.
        self.clock.go_to_slide(index)

    def _on_slide_insert_after(self, sidebar: Sidebar, after_index: int) -> None:
        """Put a new slide in after *after_index*, and take the writer to it."""
        edit = slide_ops.insert_slide(self.editor.get_text(), after_index,
                                      _NEW_SLIDE)
        self._apply_slide_edit(edit)

        # Spelled out rather than a lambda returning a tuple: idle_add keeps
        # calling anything that returns a true value.
        def _scroll_to_the_new_slide() -> bool:
            self.editor.scroll_to_slide(edit.slide)
            return GLib.SOURCE_REMOVE
        GLib.idle_add(_scroll_to_the_new_slide)

    def _on_slides_reordered(self, sidebar: Sidebar, from_idx: int, to_idx: int) -> None:
        """A row was dragged: move that slide's text, and only that."""
        self._apply_slide_edit(
            slide_ops.move_slide_to(self.editor.get_text(), from_idx, to_idx))

    # ── One slide, edited in place ────────────────────────────────────────────

    def _apply_slide_edit(self, edit: "slide_ops.SlideEdit | None") -> bool:
        """
        Make *edit* in the buffer as one undo step and tell the rest of the
        window.  Only the edit's own range is rewritten, so every other slide
        keeps its text, its spacing and its marks.
        """
        if edit is None:
            return False
        self.editor.apply_edit(edit.start, edit.end, edit.text, edit.cursor)
        self.mark_modified()
        self.clock.document_replaced(self.editor.get_text(), edit.slide)
        return True

    def _on_slide_move(self, _sidebar, index: int, delta: int) -> None:
        text = self.editor.get_text()
        self._apply_slide_edit(slide_ops.move_slide(text, index, delta))

    def _on_editor_move_slide(self, _editor, delta: int) -> None:
        text = self.editor.get_text()
        cursor = self.editor.get_cursor_offset()
        index = slide_ops.slide_at(text, cursor)
        self._apply_slide_edit(slide_ops.move_slide(text, index, delta, cursor))

    def _on_slide_duplicate(self, _sidebar, index: int) -> None:
        self._apply_slide_edit(
            slide_ops.duplicate_slide(self.editor.get_text(), index))

    def _on_slide_delete(self, _sidebar, index: int) -> None:
        if self._apply_slide_edit(
                slide_ops.delete_slide(self.editor.get_text(), index)):
            self.show_toast(_("Slide deleted"), button=_("Undo"),
                            on_button=self.editor.undo)

    def _on_present_clicked(self, *_) -> None:
        """Build if the deck has moved on, then open presenter mode."""
        self.builds.with_current_build(self._on_presenter,
                                       on_wait=self._present_busy)

    def _on_open_pdf_clicked(self, *_) -> None:
        self.builds.with_current_build(self._open_built_pdf)

    def _open_built_pdf(self) -> None:
        """
        Open the built PDF in the writer's PDF viewer.

        Gtk.FileLauncher asks the desktop to open the file.  Inside Flatpak
        it goes through the OpenURI portal, which hands the viewer the file
        itself, so a PDF in the sandbox's private /tmp opens too.  If no
        viewer answers, the folder holding the PDF is opened instead.

        Nothing here runs a program outside the sandbox, so the app needs no
        permission to do that (test_sandbox_escape.py checks it stays so).
        """
        pdf_path = self.documents.output_path
        if not (pdf_path and pdf_path.exists()):
            return
        launcher = Gtk.FileLauncher.new(Gio.File.new_for_path(str(pdf_path)))
        launcher.launch(self, None, self._on_pdf_launch_finish)

    def _on_pdf_launch_finish(self, launcher, result) -> None:
        try:
            launcher.launch_finish(result)
        except GLib.Error as e:
            log.warning("PDF launch via portal failed (%s): %s", e.domain, e.message)
            launcher.open_containing_folder(self, None, self._on_pdf_folder_finish)

    def _on_pdf_folder_finish(self, launcher, result) -> None:
        try:
            launcher.open_containing_folder_finish(result)
        except GLib.Error as e:
            self.show_error(_("Could not open the PDF: {error}. It is at "
                              "{path}").format(error=e.message,
                                               path=self.documents.output_path))

    def _on_copy_pdf_path(self, *_args) -> None:
        """Copy the output PDF path to the clipboard (#72)."""
        if self.documents.output_path:
            display = Gdk.Display.get_default()
            if display:
                display.get_clipboard().set(str(self.documents.output_path))
            self.show_toast(_("PDF path copied to clipboard"), timeout=2)

    # ── Build status ──────────────────────────────────────────────────────────

    # ── Panel toggles ─────────────────────────────────────────────────────────

    def _on_sidebar_toggled(self, btn: Gtk.ToggleButton) -> None:
        """Show or hide the slide panel (F9)."""
        self._left_split.set_show_sidebar(btn.get_active())

    def _on_toggle_sidebar(self, *_) -> None:
        self._sidebar_btn.set_active(not self._sidebar_btn.get_active())

    def _on_theme_panel_toggled(self, btn: Gtk.ToggleButton) -> None:
        """Show or hide the theme panel right sidebar (F10)."""
        visible = btn.get_active()
        if visible:
            # Make the revealer part of the layout BEFORE starting the animation
            # so the slide-in plays from the correct fully-allocated width.
            self._theme_revealer.set_visible(True)
            self._theme_revealer.set_reveal_child(True)
        else:
            # Start hide animation; _on_theme_revealer_state_changed will call
            # set_visible(False) once child-revealed reaches False (animation done).
            self._theme_revealer.set_reveal_child(False)
        self._save_window_state()

    def _on_theme_revealer_state_changed(self, revealer, _param) -> None:
        """After the hide animation completes, remove the panel from layout."""
        if not revealer.get_child_revealed():
            revealer.set_visible(False)

    def _on_toggle_theme_panel(self, *_) -> None:
        self._theme_panel_btn.set_active(not self._theme_panel_btn.get_active())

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

    def _on_left_split_show_changed(self, split, _param) -> None:
        self._sidebar_btn.set_active(split.get_show_sidebar())

    def _on_panel_theme_changed(self, panel, slug: str) -> None:
        self._panel_shown_theme = slug
        self._sync_frontmatter_key("theme", slug)

    def _on_panel_ratio_changed(self, panel, ratio: str) -> None:
        self._panel_shown_ratio = ratio
        self._sync_frontmatter_key("ratio", ratio)

    def _on_image_context(self, attrs, description: str, line: int) -> None:
        """
        The writer clicked a picture, or clicked off one.

        Clicking a picture opens the inspector on it — the panel is where a
        picture's settings live, so a click that did nothing while the panel
        happened to be closed would leave the writer with no way to find out
        that they exist.  Moving *off* a picture only ever switches an
        already-open panel back to the deck: typing must never make a panel
        appear.
        """
        if attrs is None:
            self._image_line = -1
            if self._theme_panel_btn.get_active():
                self._inspector.show_slide_context()
            return

        self._image_line = line
        if not self._theme_panel_btn.get_active():
            self._theme_panel_btn.set_active(True)
        self._inspector.show_image_context(attrs, description)

    def _on_image_attrs_changed(self, _panel, block: str) -> None:
        """Write what the panel now says onto the picture it was opened on."""
        if self._image_line < 0:
            return
        self.editor.set_image_attrs(self._image_line, block)
        self.mark_modified()

    def _sync_frontmatter_key(self, key: str, value: str) -> None:
        """
        Write *key* into the document's frontmatter when it pins one.

        A document's frontmatter outranks the app's own setting, so a deck
        carrying `theme: light` ignored the panel entirely: the panel moved,
        a build ran, and the output was identical.  The panel is the control
        for the document's settings, so it edits the document — which also
        keeps the choice with the file rather than in this machine's prefs.

        Documents without the key are left alone; there the app setting
        already applies, and adding keys nobody asked for would be worse.
        Only the value changes; every other character stays where it was.
        """
        new_text = set_frontmatter_string(self.editor.get_text(), key, value)
        if new_text is None:
            return

        self.editor.set_text_as_user_action(new_text)
        self.mark_modified()
        self.clock.document_replaced(new_text)

    def _on_theme_panel_rebuild(self, panel) -> None:
        """ThemePanel emitted rebuild-needed — restyle the strip, rebuild the PDF."""
        # Theme files may have been edited in place, so drop the cached CSS
        # rather than relying on the cache key alone.
        self.converter.invalidate_render_cache()
        self.clock.refresh()
        self.builds.trigger()

    # ── Menu action handlers ──────────────────────────────────────────────────

    def _on_new(self, *_) -> None:
        self._open_starter(DEFAULT_STARTER.key)

    def _on_new_from(self, _action, param: GLib.Variant) -> None:
        self._open_starter(param.get_string())

    def _open_starter(self, key: str) -> None:
        """
        Open a new window holding the starter deck called *key*.

        Nothing is asked about this window's document first.  It stays open,
        just as it is, so there is nothing to save or lose.
        """
        text = starter(key).text
        win = self.new_window()
        win.editor.set_text(text)
        # After present(), so the strip has an allocation to scale into.
        win.clock.document_replaced(text)

    def _on_open(self, *_) -> None:
        self.documents.check_unsaved(self._show_open_dialog)

    def _show_open_dialog(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Open file"))
        dialog.set_filters(make_filter_store(
            make_file_filter(_("Presence files"), "*.pres", "*.md"),
            make_file_filter(_("Presence bundle"), "*.pres"),
            make_file_filter(_("Markdown files"), "*.md"),
        ))
        self.hold_file_dialog(dialog)
        dialog.open(self, None, self._on_open_response)

    def _on_open_response(self, dialog, result) -> None:
        self.hold_file_dialog(None)
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        path_str = gfile.get_path()
        if not path_str:
            return
        self.open_file(Path(path_str))

    # These two look like delegates that could be deleted, and cannot be.
    # A Gio.SimpleAction calls its handler with (action, parameter), and
    # save(on_done=None) would take the action object as its continuation and
    # call it once the file landed.  The *_ is the whole point.  Where the
    # controller's own method already absorbs those arguments — trigger(),
    # export_pdf() and the rest are all `(self, *_)` — the action is bound
    # straight to it and there is no method here at all.

    def _on_save(self, *_) -> None:
        self.documents.save()

    def _on_save_as(self, *_) -> None:
        self.documents.save_as_dialog()

    def show_settings(self, *_) -> None:
        # The window used to hold a reference to the open dialog so that
        # theme_manager_ui could reach back through it to refresh the
        # inspector after an uninstall.  That page is no longer in
        # Preferences, and it is handed the panel to refresh directly.
        SettingsDialog(self, self.prefs).present(self)

    def _on_rehearse_clicked(self, *_) -> None:
        """Build if the deck has moved on, then rehearse it."""
        self.builds.with_current_build(lambda: self._on_presenter(rehearse=True),
                                       on_wait=self._present_busy)

    def _on_presenter(self, *_args, rehearse: bool = False) -> None:
        if not self.builds.html_uri or not self.builds.slide_info:
            self.show_error(_("Convert the presentation first to open presenter mode."))
            return
        # The text the presenter shows: the build's, not whatever has been
        # typed since — the times it measures belong to these slides.
        text = self.builds.built_text or self.editor.get_text()
        path = self.documents.display_path
        win = PresenterWindow(
            html_uri=self.builds.html_uri,
            pdf_path=self.documents.output_path,
            slide_info=self.builds.slide_info,
            thumbnails=self.builds.thumbnails,
            parent_window=self,
            prefs=self.prefs,
            rehearse=rehearse,
            rehearsed=self.rehearsals.times_for(path, text),
            on_rehearsed=lambda measured: self._keep_rehearsal(path, text, measured),
            application=self.get_application(),
        )
        win.connect("timer-tick", self._on_presenter_timer_tick)
        win.connect("close-request", self._on_presenter_closed)
        win.present()

    def _rehearsed_for(self, slides: list) -> list:
        """The strip's question: the rehearsed time of each (key, title)."""
        rehearsal = self.rehearsals.current(self.documents.display_path)
        return rehearsal.times_for(slides) if rehearsal else [None] * len(slides)

    def _keep_rehearsal(self, path, text: str, measured: list) -> None:
        """File what a rehearsal measured, and offer to take it back."""
        previous = self.rehearsals.record(path, text, measured)
        self.sidebar.refresh_rehearsal()
        timed = sum(1 for m in measured if m is not None)

        def undo() -> None:
            self.rehearsals.restore(path, previous)
            self.sidebar.refresh_rehearsal()

        self.show_toast(
            ngettext("Rehearsal timings saved for {count} slide",
                     "Rehearsal timings saved for {count} slides", timed)
            .format(count=timed),
            button=_("Undo"), on_button=undo)

    def _on_presenter_timer_tick(self, win, elapsed: int,
                                 target: int) -> None:
        """Update status bar with live presenter timer."""
        m, s = divmod(elapsed, 60)
        h, m = divmod(m, 60)
        if h:
            elapsed_str = f"{h:02d}:{m:02d}:{s:02d}"
        else:
            elapsed_str = f"{m:02d}:{s:02d}"
        if target > 0:
            tm, ts = divmod(target, 60)
            # Translators: elapsed time, then the target, "Speaking: 04:10 / 20:00".
            subtitle = _("Speaking: {elapsed} / {target}").format(
                elapsed=elapsed_str, target=f"{tm:02d}:{ts:02d}")
        else:
            subtitle = _("Speaking: {elapsed}").format(elapsed=elapsed_str)
        self._title_label.set_subtitle(subtitle)

    def _on_presenter_closed(self, win) -> bool:
        """Restore subtitle when presenter window closes."""
        self.update_word_count(self.clock.deck)
        return False   # allow normal close to proceed

    def _on_insert_comment(self, *_) -> None:
        self.editor.insert_comment()

    def _on_editor_notify_user(self, _editor, message: str) -> None:
        """Surface something the editor could only detect, not report."""
        self.show_toast(message, timeout=6)

    def _on_insert_image(self, *_) -> None:
        """
        Ask the editor for an image and insert it at the cursor.

        This used to anchor a popover of layout controls to the toolbar
        button, with a bare file dialog as the fallback when that button was
        unavailable. There are no layout controls now, so both paths were the
        same file dialog and only one is left.
        """
        self.editor.choose_image_to_insert()

    def _on_shortcuts(self, *_) -> None:
        build_shortcuts_window(self).present()

    # ── Export ────────────────────────────────────────────────────────────────
    #
    # The four flows live in ExportController; the window keeps only the names
    # the actions are wired to.

    def _on_show_in_file_manager(self, *_args) -> None:
        """Open the output folder in the system file manager."""
        if self.documents.pres_path:
            folder = Gio.File.new_for_path(str(self.documents.pres_path.parent))
        elif self.documents.output_path and self.documents.output_path.parent.exists():
            folder = Gio.File.new_for_path(str(self.documents.output_path.parent))
        elif self.documents.file_path:
            folder = Gio.File.new_for_path(str(self.documents.file_path.parent))
        else:
            # Transient: user triggered this without a file loaded.
            self.show_toast(_("No output folder to open."))
            return
        launcher = Gtk.FileLauncher.new(folder)
        launcher.launch(self, None, None)

    def _on_size_changed(self, *_) -> None:
        # Debounce: only write session after 500 ms of no resize events (#96)
        self._debounce("_size_save_source", 500, self._flush_window_state)

    def _flush_window_state(self) -> bool:
        self._size_save_source = None
        self._save_window_state()
        return GLib.SOURCE_REMOVE

    def _save_window_state(self) -> None:
        """Write the full window state — every caller saves every key."""
        save_window_state({
            "width":               self.get_width(),
            "height":              self.get_height(),
            "maximized":           self.is_maximized(),
            "theme_panel_visible": self._theme_panel_btn.get_active(),
            "thumbnail_size":      self._thumbnail_size,
        })

    # ── Word count ────────────────────────────────────────────────────────────

    def update_word_count(self, deck: Deck) -> None:
        # Counted the way the strip and the presenter count it: what each
        # slide's script says, or its own text where there is no script.
        # Counting the file's tokens instead made "---", "^^^" and every
        # "#" a word somebody was going to say out loud.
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
        self._title_label.set_subtitle(
            ngettext("{words} word · ~{time}", "{words} words · ~{time}", words)
            .format(words=words, time=time_str))

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _debounce(self, attr: str, delay_ms: int, cb, *args) -> None:
        src = getattr(self, attr, None)
        if src is not None:
            GLib.source_remove(src)
        def _fire():
            setattr(self, attr, None)
            cb(*args)
            return GLib.SOURCE_REMOVE
        setattr(self, attr, GLib.timeout_add(delay_ms, _fire))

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

    # ── Welcome page ──────────────────────────────────────────────────────────

    #: Actions that act on a document, and so have nothing to act on while
    #: the welcome page is up.  New, Open, the recent files and the
    #: shortcuts stay.
    _DOCUMENT_ACTIONS = (
        "save", "save-as", "convert", "undo", "redo", "find", "find-replace",
        "export", "export-html", "export-images", "export-handout",
        "export-script", "open-pdf", "show-output", "copy-pdf-path",
        "presenter", "rehearse", "insert-image", "insert-comment",
        "bold", "italic", "link", "toggle-sidebar", "toggle-theme-panel",
        "focus-mode",
    )

    def _document_controls(self) -> list[Gtk.Widget]:
        """Header controls that act on a document."""
        return [self._sidebar_btn, self._open_btn, self._build_chip,
                self._theme_panel_btn, self._share_btn, self.present_button]

    @property
    def showing_welcome(self) -> bool:
        return self._pages.get_visible_child_name() == "welcome"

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
        for name in self._DOCUMENT_ACTIONS:
            action = self.lookup_action(name)
            if action is not None:
                action.set_enabled(enabled)

    def _start_new_here(self) -> None:
        """Start new, from the welcome page: the starter deck, in this window."""
        text = starter(DEFAULT_STARTER.key).text
        self.editor.set_text(text)
        self.set_document_title(self.documents.display_name)
        self.clock.document_replaced(text, slide=0)

    def mark_modified(self) -> None:
        """Note that the buffer has moved on from disk, and say so in the title."""
        self.documents.modified = True
        self.set_document_title(self.documents.display_name + " •")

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
        self.banner.set_title(message)
        self.banner.set_revealed(True)

    def show_toast(self, message: str, timeout: int = 4,
                   button: str | None = None, on_button=None) -> None:
        """
        Show a short message that goes away by itself.

        With *button*, the toast also offers that one action, and
        *on_button* runs if the writer clicks it.
        """
        toast = Adw.Toast(title=message)
        toast.set_timeout(timeout)
        if button and on_button is not None:
            toast.set_button_label(button)
            toast.connect("button-clicked", lambda *_: on_button())
        self._toast_overlay.add_toast(toast)

    def refresh_themes(self) -> None:
        """Re-read the installed themes into the inspector's theme list."""
        self._theme_panel.refresh_themes()
        self._panel_shown_theme = ""
        self.sync_panel_to_document(self.clock.deck)
