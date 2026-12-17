"""
Presence: Markdown to slides, as a GTK 4 / Libadwaita application.

The package itself imports nothing from GTK.  ``presence-cli`` and the whole
``presence.slides`` library run where PyGObject is not installed, and
importing ``presence.slides`` imports this file first, so the window is only
loaded when somebody asks for it.
"""

__all__ = ["Application", "main"]


def __getattr__(name: str):
    if name in __all__:
        from . import application
        return getattr(application, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
