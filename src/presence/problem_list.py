"""
problem_list.py — The message above the document, and the list behind it.

There is one banner for what needs dealing with, and two kinds of thing to
say in it.  An error is a sentence, and the button closes it.  What a build
found is a list, because a deck can have ten things to put right and a banner
holds one line: it says how many there are, and the button opens them, one row
each.  A row goes to its slide.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .handlers import connect
from .i18n import _, ngettext, said
from .resources import ui_path
from .slides.diagnostics import Problem


@Gtk.Template(resource_path=ui_path("problems-dialog"))
class ProblemsDialog(Adw.Dialog):
    """Every problem a build found."""

    __gtype_name__ = "PresenceProblemsDialog"

    _group:       Adw.PreferencesGroup = Gtk.Template.Child("group")
    _dismiss_btn: Gtk.Button           = Gtk.Template.Child("dismiss_btn")

    def __init__(self, problems: Sequence[Problem],
                 go_to_slide: Callable[[int], None],
                 dismiss: Callable[[], None]) -> None:
        super().__init__()
        self._go_to_slide = go_to_slide
        self.rows = [self._row(problem) for problem in problems]
        for row in self.rows:
            self._group.add(row)
        self._dismiss = dismiss
        connect(self._dismiss_btn, "clicked", self._on_dismiss)

    def _row(self, problem: Problem) -> Adw.ActionRow:
        # Not markup: a file's name may have an & in it.
        row = Adw.ActionRow(use_markup=False, title=said(problem.text))
        if problem.slide is not None:
            row.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
            row.set_activatable(True)
            row.set_tooltip_text(_("Go to slide {number}").format(
                number=problem.slide + 1))
            connect(row, "activated", self._on_activated, problem.slide)
        return row

    def _on_dismiss(self, *_args) -> None:
        self._dismiss()
        self.close()

    def _on_activated(self, _row, slide: int) -> None:
        self.close()
        self._go_to_slide(slide)


class MessageBanner:
    """What the window's banner says, and what its button does about it."""

    def __init__(self, banner: Adw.Banner, window: Gtk.Window,
                 go_to_slide: Callable[[int], None]) -> None:
        self._banner = banner
        self._window = window
        self._go_to_slide = go_to_slide
        self._problems: list[Problem] = []
        connect(banner, "button-clicked", self._on_button)

    def say(self, message: str) -> None:
        """Show an error, until it is closed."""
        self._show(message, _("Close"), [])

    def list_problems(self, problems: Sequence[Problem]) -> None:
        """Say what a build found, or nothing if that is nothing."""
        if not problems:
            self.hide()
            return
        count = len(problems)
        summary = said(problems[0].text) if count == 1 else ngettext(
            "{count} problem in this presentation",
            "{count} problems in this presentation", count).format(count=count)
        self._show(summary, _("Show…"), problems)

    def hide(self) -> None:
        self._banner.set_revealed(False)

    def _show(self, message: str, button: str,
              problems: Sequence[Problem]) -> None:
        self._problems = list(problems)
        self._banner.set_title(message)
        self._banner.set_button_label(button)
        self._banner.set_revealed(True)

    def _on_button(self, *_args) -> None:
        if not self._problems:
            self.hide()
            return
        # The banner stays, so the next problem is one click away as well.
        self.open_list(self._problems)

    def open_list(self, problems: Sequence[Problem]) -> None:
        """Show *problems*, one row each, and let a row go to its slide."""
        ProblemsDialog(problems, self._go_to_slide,
                       self._dismiss).present(self._window)

    def _dismiss(self) -> None:
        # The list can also come from an export, with an error in the banner.
        if self._problems:
            self.hide()
