"""
file_dialogs.py — Asking for a file, a folder, or where to save.

Every chooser in Presence is opened here.  The caller is told what was chosen
as a ``Path``, and hears nothing when the person cancelled.  For a save, the
path has the ending the file needs and can be written.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Sequence
from functools import partial
from pathlib import Path

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk

from .app_utils import is_portal_path
from .document_questions import ask_replace_file
from .i18n import _

log = logging.getLogger(__name__)

Chosen = Callable[[Path], object]

# A Gtk.FileDialog answered through a callback is collected while it is open,
# unless something holds it.
_open: set[Gtk.FileDialog] = set()


def ask_for_file(parent: Gtk.Window, title: str,
                 filters: Sequence[Gtk.FileFilter], on_chosen: Chosen) -> None:
    """Have the person choose a file that exists.  The first filter is on."""
    dialog = _dialog(title, filters)
    # A file on a phone or a server may have no path.  Its name stands for it,
    # so whoever reads it says that it cannot be read.
    dialog.open(parent, None, partial(
        _answered, on_chosen, "open_finish",
        lambda name: on_chosen(Path(name))))


def ask_for_folder(parent: Gtk.Window, title: str, on_chosen: Chosen) -> None:
    """Have the person choose a folder."""
    dialog = _dialog(title)
    dialog.select_folder(parent, None,
                         partial(_answered, on_chosen, "select_folder_finish",
                                 None))


def ask_where_to_save(parent: Gtk.Window, title: str,
                      filters: Sequence[Gtk.FileFilter], suggested: Path | str,
                      endings: Sequence[str], on_chosen: Chosen,
                      on_error: Callable[[str], None]) -> None:
    """
    Have the person choose where a file goes, starting from *suggested*.

    That is a name, or a path to open the chooser at.  For *endings*, and what
    *on_error* is told, see :func:`check_destination`.
    """
    suggested = Path(suggested)
    dialog = _dialog(title, filters)
    dialog.set_initial_name(suggested.name)
    if suggested.is_absolute() and not is_portal_path(suggested):
        dialog.set_initial_folder(Gio.File.new_for_path(str(suggested.parent)))
    check = partial(check_destination, parent, endings=endings,
                    on_chosen=on_chosen, on_error=on_error)
    dialog.save(parent, None, partial(
        _answered, check, "save_finish",
        lambda name: on_error(_(
            "Nothing was saved. “{name}” has to go in a folder on this "
            "computer.").format(name=name))))


def check_destination(parent: Gtk.Window, path: Path, endings: Sequence[str],
                      on_chosen: Chosen, on_error: Callable[[str], None]) -> None:
    """
    Call *on_chosen* with *path*, once it is somewhere a file can go.

    A name with none of the *endings* gets the first.  The chooser has asked
    about replacing the file it was given, and knows nothing of a name that
    is completed here, so that one is asked about.  *on_error* is told why
    a file cannot be written there: before any work is done, not after it.
    """
    whole = with_ending(path, endings)
    if not os.access(path.parent, os.W_OK):
        on_error(_("Cannot write to '{parent}' — permission denied.").format(
            parent=path.parent))
    elif whole != path and is_portal_path(path):
        # Only the name that was chosen reaches the disk from there.  Any
        # other seems to be written, and is not.
        on_error(_("Nothing was saved. In that folder you have to type the "
                   "whole name: “{name}”.").format(name=whole.name))
    elif whole != path and whole.exists():
        ask_replace_file(parent, whole.name, lambda: on_chosen(whole))
    else:
        on_chosen(whole)


def with_ending(path: Path, endings: Sequence[str]) -> Path:
    """
    *path* as it is if it has one of *endings*, else with the first added.

    Added, not put in place of what follows the last dot: "Report v1.2" and
    "Talk 27.12" are whole names.
    """
    if path.suffix.lower() in endings:
        return path
    return path.with_name(path.name + endings[0])


def _dialog(title: str, filters: Sequence[Gtk.FileFilter] = ()) -> Gtk.FileDialog:
    dialog = Gtk.FileDialog()
    dialog.set_title(title)
    if filters:
        store = Gio.ListStore.new(Gtk.FileFilter)
        for each in filters:
            store.append(each)
        dialog.set_filters(store)
    _open.add(dialog)
    return dialog


def _answered(on_chosen: Chosen, finish: str,
              on_nowhere: Callable[[str], object] | None, dialog, result) -> None:
    """*on_nowhere* is given the name of a file that has no path."""
    _open.discard(dialog)
    try:
        chosen = getattr(dialog, finish)(result)
    except GLib.Error as e:
        if e.matches(Gtk.DialogError.quark(), Gtk.DialogError.FAILED):
            log.warning("The file chooser failed: %s", e.message)
        return                          # else it was cancelled
    if path := chosen.get_path():
        on_chosen(Path(path))
    elif on_nowhere is not None:
        on_nowhere(chosen.get_basename() or "")
