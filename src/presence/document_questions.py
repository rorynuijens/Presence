"""
document_questions.py — The questions asked about a document.

What to do with unsaved changes, with a file that is open twice or was
changed elsewhere, and with an autosave left behind; and the same for a theme.
Each takes what to do for each answer; the caller decides when to ask.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from .i18n import _, ngettext

Answer = Callable[[], object]


def _ask(parent: Gtk.Widget, heading: str, body: str,
         buttons: list[tuple[str, str]], answers: dict[str, Answer],
         suggested: str = "", destructive: str = "",
         default: str | None = None, closed: str | None = None
         ) -> Adw.AlertDialog:
    """
    Show a question with *buttons*, each an (id, label).

    The first button is the one that changes nothing.  Closing the question
    means that, or *closed*, and it has the keyboard unless *default* names
    another.
    """
    dialog = Adw.AlertDialog(heading=heading, body=body)
    for answer, label in buttons:
        dialog.add_response(answer, label)
    if suggested:
        dialog.set_response_appearance(suggested,
                                       Adw.ResponseAppearance.SUGGESTED)
    if destructive:
        dialog.set_response_appearance(destructive,
                                       Adw.ResponseAppearance.DESTRUCTIVE)
    safe = buttons[0][0]
    dialog.set_default_response(default or safe)
    dialog.set_close_response(closed or safe)
    dialog.connect("response",
                   lambda _dialog, answer: answers.get(answer, lambda: None)())
    dialog.present(parent)
    return dialog


def say_failed(parent: Gtk.Widget, heading: str, body: str) -> None:
    """
    Something did not work, said over a dialog that hides the banner.

    *heading* names what failed; "Error" would say only what this is.
    """
    _ask(parent, heading, body, [("ok", _("OK"))], {})


def ask_save_changes(parent: Gtk.Widget, name: str, on_save: Answer,
                     on_discard: Answer) -> None:
    """A document, or a theme, has changes and something would lose them."""
    _ask(parent,
         _('Save changes to "{display_name}"?').format(display_name=name),
         _("Your changes will be lost if you don't save them."),
         [("cancel",  _("Cancel")),
          ("discard", _("Discard")),
          ("save",    _("Save"))],
         {"save": on_save, "discard": on_discard},
         suggested="save", destructive="discard")


def ask_already_open(parent: Gtk.Window, name: str, on_open: Answer,
                     on_show: Answer) -> Adw.AlertDialog:
    """Another window already holds this file."""
    return _ask(parent,
                _("“{name}” is already open").format(name=name),
                _("It is open in another window. If you open it here too, "
                  "saving in one window can undo what you saved in the other."),
                [("cancel", _("Cancel")),
                 ("open",   _("Open anyway")),
                 ("show",   _("Go to window"))],
                {"open": on_open, "show": on_show},
                suggested="show", default="show")


def ask_overwrite(parent: Gtk.Window, name: str, on_save: Answer,
                  on_reload: Answer) -> None:
    """A save would write over changes another program made."""
    _ask(parent,
         _("Replace the changes to “{display_name}”?").format(display_name=name),
         _("Another program changed this file after you opened it. "
           "Saving will replace its changes with yours."),
         [("cancel", _("Cancel")),
          ("reload", _("Reload")),
          ("save",   _("Save anyway"))],
         {"save": on_save, "reload": on_reload},
         destructive="save")


def ask_replace_file(parent: Gtk.Window, name: str, on_replace: Answer) -> None:
    """Saving under a name the writer did not type in full, and it is taken."""
    _ask(parent,
         _("Replace “{name}”?").format(name=name),
         _("A file with this name already exists. Saving will replace it."),
         [("cancel",  _("Cancel")),
          ("replace", _("Replace"))],
         {"replace": on_replace},
         destructive="replace")


def ask_replace_theme(parent: Gtk.Widget, name: str, on_replace: Answer) -> None:
    """A theme is being installed over one with the same identifier."""
    _ask(parent,
         _("Replace “{name}”?").format(name=name),
         _("A theme with the same name is already installed. "
           "Replacing it changes every deck that uses it."),
         [("cancel",  _("Cancel")),
          ("replace", _("Replace"))],
         {"replace": on_replace},
         destructive="replace")


def ask_uninstall_theme(parent: Gtk.Widget, name: str, on_remove: Answer) -> None:
    """A theme is about to be deleted."""
    _ask(parent,
         _("Uninstall theme?"),
         _("'{display_name}' will be removed from your themes folder.").format(
             display_name=name),
         [("cancel", _("Cancel")),
          ("remove", _("Uninstall"))],
         {"remove": on_remove},
         destructive="remove")


def ask_close_anyway(parent: Gtk.Window, name: str, on_close: Answer,
                     on_stay: Answer) -> Adw.AlertDialog:
    """The window is closing while *name* is still being exported."""
    return _ask(parent,
                _("Still exporting “{name}”").format(name=name),
                _("The window closes by itself when the export is done. If you "
                  "close it now, the export will not be complete."),
                [("stay",  _("Keep open")),
                 ("close", _("Close anyway"))],
                {"stay": on_stay, "close": on_close},
                destructive="close")


def ask_replace_images(parent: Gtk.Window, count: int, folder: str,
                       on_replace: Answer, on_cancel: Answer) -> None:
    """The folder chosen for a deck's pictures holds files of the same names."""
    _ask(parent,
         ngettext("Replace {count} image?", "Replace {count} images?",
                  count).format(count=count),
         _("“{folder}” already has images with the names this presentation "
           "uses. Exporting will replace them.").format(folder=folder),
         [("cancel",  _("Cancel")),
          ("replace", _("Replace"))],
         {"replace": on_replace, "cancel": on_cancel},
         destructive="replace")


def ask_restore_autosave(parent: Gtk.Window, name: str,
                         on_restore: Answer, on_discard: Answer) -> None:
    """
    An autosave is newer than the file that was just opened.

    Closing the question answers nothing, so it is asked again next time.
    """
    _ask(parent,
         _("Restore autosaved version?"),
         _("An autosave of '{name}' is newer than the saved file. "
           "Keeping the saved version deletes the autosave.").format(name=name),
         [("keep",    _("Keep saved version")),
          ("restore", _("Restore autosave"))],
         {"restore": on_restore, "keep": on_discard},
         suggested="restore", default="restore", closed="later")


def ask_restore_draft(parent: Gtk.Window, when: datetime, on_restore: Answer,
                      on_discard: Answer, on_later: Answer) -> None:
    """
    A draft that was never saved was left behind.

    Three answers rather than two, because a draft with no name has no
    document to compare itself against: the writer cannot check it later by
    opening the file it belongs to.  So "Not now" leaves it for the next
    launch, and discarding is a thing that has to be chosen.
    """
    _ask(parent,
         _("Restore unsaved draft?"),
         # Translators: {day} {month} is a date, "22 December"; {time}
         # is the time of day, "14:05".
         _("A draft that was never saved was left behind on {day} "
           "{month} at {time}. Restore it, or discard it for good?"
           ).format(day=when.day, month=f"{when:%B}", time=f"{when:%H:%M}"),
         [("later",   _("Not now")),
          ("discard", _("Discard draft")),
          ("restore", _("Restore"))],
         {"restore": on_restore, "discard": on_discard, "later": on_later},
         suggested="restore", destructive="discard", default="restore")


def ask_web_pictures(parent: Gtk.Window, name: str, sites: list[str],
                     on_answer: Callable[[bool], object]) -> Adw.AlertDialog:
    """
    The deck wants pictures from *sites*, and nobody has said it may.

    Closing the question means no.  Neither answer is suggested: only the
    person who knows where the deck came from can tell.
    """
    return _ask(parent,
                _("Load pictures from the web?"),
                _("“{name}” wants to load pictures from:\n\n{sites}\n\n"
                  "Those sites will be able to see that you opened it. If you "
                  "did not write it yourself, load the pictures only if you "
                  "trust whoever did.").format(name=name, sites="\n".join(sites)),
                [("refuse", _("Don't load")),
                 ("allow",  _("Load pictures"))],
                {"refuse": lambda: on_answer(False),
                 "allow":  lambda: on_answer(True)})
