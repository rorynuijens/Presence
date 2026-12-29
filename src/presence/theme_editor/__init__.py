"""
theme_editor — One editor for creating and editing themes.

Opens from the theme chooser (inspector → Theme → Change… → Manage) through
"New theme", a theme's "Edit" or a built-in theme's "Make a copy".  It
produces a theme package directory (theme.json, an optional theme.css,
optional fonts/) and either installs it or exports it as a .zip.

================ ========================================================
``form``         what a theme's fields start as, are checked against and
                 are written out as; no widgets
``rows``         the colour, callout, preset and font widgets of the form
``font_popover`` the list of the system's fonts
``css_view``     the custom stylesheet's text view
``preview``      the live preview and the contrast check under it
``dialog``       ``ThemeEditor``, which holds the theme and joins them up
================ ========================================================
"""

from .dialog import ThemeEditor, ThemeEditorHost
from .form import CONTRAST_AA, copy_of

__all__ = ["CONTRAST_AA", "ThemeEditor", "ThemeEditorHost", "copy_of"]
