"""
test_host_protocols.py — The seam between the window and its controllers.

Every controller the window has (`SEAMS` below) declares a Protocol saying
exactly what it needs from the window it belongs to — `BuildHost`,
`DocumentHost` and so on.  This file is what makes those declarations true,
in both directions:

*  Everything a Host promises, `MainWindow` provides.  A rename on the window
   that a controller still calls is a control that silently does nothing,
   because GTK swallows an AttributeError raised inside a signal handler.
*  Everything a controller reaches for, its Host declares.  This is the half
   that stops the seam growing back: the three controllers once reached for
   forty-seven private attributes of the window, one at a time, each addition
   perfectly reasonable on its own.

**Why a test and not a type checker.**  `MainWindow` inherits from
`Adw.ApplicationWindow`, and PyGObject ships no type stubs, so a checker sees
the base class as `Any` — which makes `MainWindow` satisfy *every* Protocol
vacuously.  Adding a bogus member to `BuildHost` and running mypy over
`window.py` produces no error at all.  So the Protocols are the statement of
the contract and this file is its enforcement.

Nothing here builds a widget: the check is the source of `window.py` against
the Protocols' own members, which is enough to catch a rename.
"""

import ast
import inspect
import pathlib

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from presence.build_coordinator import BuildCoordinator, BuildHost      # noqa: E402
from presence.built_pdf import BuiltPdf, PdfHost                         # noqa: E402
from presence.document_controller import (DocumentController,           # noqa: E402
                                          DocumentHost)
from presence.draft_recovery import DraftRecovery                    # noqa: E402
from presence.save_as import SaveAs                                  # noqa: E402
from presence.export_controller import ExportController, ExportHost     # noqa: E402
from presence.web_pictures import WebHost, WebPictures                # noqa: E402
from presence.layout_controller import LayoutController, LayoutHost      # noqa: E402
from presence.open_controller import OpenController, OpenHost            # noqa: E402
from presence.panel_controller import PanelController, PanelHost         # noqa: E402
from presence.settle_clock import SettleClock, ClockHost                # noqa: E402
from presence.settings_dialog import SettingsDialog, SettingsHost      # noqa: E402
from presence.slide_controller import SlideController, SlideHost         # noqa: E402
from presence.talk_controller import TalkController, TalkHost            # noqa: E402
from presence.presenter import PresenterHost, PresenterWindow          # noqa: E402
from presence.presenter.monitors import AudiencePlacement              # noqa: E402
from presence.theme_editor import ThemeEditor, ThemeEditorHost         # noqa: E402

# Each controller, and the Protocol it takes its window as.
SEAMS = {
    "BuildCoordinator":   (BuildCoordinator,   BuildHost),
    "DocumentController": (DocumentController, DocumentHost),
    "DraftRecovery":      (DraftRecovery,      DocumentHost),
    "SaveAs":             (SaveAs,             DocumentHost),
    "WebPictures":        (WebPictures,        WebHost),
    "ExportController":   (ExportController,   ExportHost),
    "SettleClock":        (SettleClock,        ClockHost),
    "SlideController":    (SlideController,    SlideHost),
    "PanelController":    (PanelController,    PanelHost),
    "TalkController":     (TalkController,     TalkHost),
    "OpenController":     (OpenController,     OpenHost),
    "LayoutController":   (LayoutController,   LayoutHost),
    "BuiltPdf":           (BuiltPdf,           PdfHost),
}

# The dialogs and the presenter, which hold the window under other names.
# They reached for its private fields too (#14): the four presentation
# settings, and the toast overlay.  Same two directions, smaller seams.
DIALOGS = {
    "SettingsDialog":  (SettingsDialog,  SettingsHost,    ("parent",), ("_parent",)),
    "PresenterWindow": (PresenterWindow, PresenterHost,   ("parent_window",), ("_parent_window",)),
    "AudiencePlacement": (AudiencePlacement, PresenterHost, ("main_window",), ("_parent_window",)),
    "ThemeEditor":     (ThemeEditor,     ThemeEditorHost, ("parent_window",), ("_parent_window",)),
}


def _protocol_members(protocol) -> set:
    """Every name a Host promises: its annotated attributes and its methods."""
    names = set(getattr(protocol, "__annotations__", {}))
    names |= {name for name, value in vars(protocol).items()
              if callable(value) and not name.startswith("_")}
    return names


def _self_assigned_names(cls) -> set:
    """Attribute names the class assigns to self anywhere in its body.

    Instance attributes never reach the class object, so hasattr() alone
    would report every one of them as missing.
    """
    tree = ast.parse(inspect.getsource(cls))
    names = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "self"
                and isinstance(node.ctx, ast.Store)):
            names.add(node.attr)
    return names


def _window_class():
    from presence.window import MainWindow
    return MainWindow


def _window_members() -> set:
    cls = _window_class()
    return set(dir(cls)) | _self_assigned_names(cls)


def _window_reaches(cls, locals_=("win",), fields=("_win",)) -> list:
    """Every ``win.<name>`` / ``self._win.<name>`` the controller mentions."""
    tree = ast.parse(inspect.getsource(cls))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        owner = node.value
        is_local = isinstance(owner, ast.Name) and owner.id in locals_
        is_field = (isinstance(owner, ast.Attribute)
                    and isinstance(owner.value, ast.Name)
                    and owner.value.id == "self"
                    and owner.attr in fields)
        if is_local or is_field:
            found.append((node.attr, node.lineno))
    return found


# ── The window keeps every promise a Host makes ───────────────────────────────

def test_every_seam_declares_something():
    """Guards the parsers: empty sets would make every test below pass."""
    for name, (_cls, protocol) in SEAMS.items():
        assert len(_protocol_members(protocol)) >= 2, name
    assert len(_window_members()) > 50


@pytest.mark.parametrize(
    "seam,member",
    [(seam, member)
     for seam, (_cls, protocol) in SEAMS.items()
     for member in sorted(_protocol_members(protocol))],
)
def test_the_window_provides_what_a_host_promises(seam, member):
    assert member in _window_members(), (
        f"{seam}'s Host protocol promises MainWindow.{member}, and the window "
        f"has no such member.  GTK would swallow this as a control that "
        f"silently does nothing."
    )


# ── A controller reaches for nothing its Host has not declared ────────────────

@pytest.mark.parametrize(
    "seam,attr,lineno",
    [(seam, attr, lineno)
     for seam, (cls, _protocol) in SEAMS.items()
     for attr, lineno in _window_reaches(cls)],
    ids=lambda v: str(v),
)
def test_every_reach_into_the_window_is_declared(seam, attr, lineno):
    cls, protocol = SEAMS[seam]
    module = pathlib.Path(inspect.getfile(cls)).name
    assert attr in _protocol_members(protocol), (
        f"{module}:{lineno} uses window.{attr}, which {protocol.__name__} does "
        f"not declare.  Either add it to the Protocol — deliberately, because "
        f"the seam is now one name wider — or find what already owns it."
    )


def test_no_controller_reaches_for_a_private_attribute():
    """The forty-seven that started this.  Zero, and it stays zero."""
    private = {
        f"{seam}.{attr} (line {lineno})"
        for seam, (cls, _protocol) in SEAMS.items()
        for attr, lineno in _window_reaches(cls)
        if attr.startswith("_")
    }
    assert not private, sorted(private)


# ── The dialogs and the presenter (#14) ───────────────────────────────────────

def _dialog_reaches(name):
    cls, _protocol, locals_, fields = DIALOGS[name]
    return _window_reaches(cls, locals_, fields)


@pytest.mark.parametrize(
    "dialog,member",
    [(dialog, member)
     for dialog, (_cls, protocol, _l, _f) in DIALOGS.items()
     for member in sorted(_protocol_members(protocol))],
)
def test_the_window_provides_what_a_dialog_asks_for(dialog, member):
    assert member in _window_members(), f"{dialog} needs MainWindow.{member}"


@pytest.mark.parametrize(
    "dialog,attr,lineno",
    [(dialog, attr, lineno)
     for dialog in DIALOGS
     for attr, lineno in _dialog_reaches(dialog)],
    ids=lambda v: str(v),
)
def test_every_reach_from_a_dialog_is_declared(dialog, attr, lineno):
    _cls, protocol, _l, _f = DIALOGS[dialog]
    assert attr in _protocol_members(protocol), (
        f"{dialog} line {lineno} uses window.{attr}, which "
        f"{protocol.__name__} does not declare."
    )


def test_no_dialog_reaches_for_a_private_attribute():
    private = {f"{dialog}.{attr} (line {lineno})"
               for dialog in DIALOGS
               for attr, lineno in _dialog_reaches(dialog)
               if attr.startswith("_")}
    assert not private, sorted(private)


def test_the_dialog_parsers_find_something():
    """Guards the parser: a seam that finds no reaches proves nothing."""
    assert len(_dialog_reaches("SettingsDialog")) >= 5
    assert _dialog_reaches("AudiencePlacement")
