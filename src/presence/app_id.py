"""
The application's identity, written once.

Everything that names Presence to the desktop — the D-Bus name, the
Flatpak's app ID, the desktop file, the icon, the metainfo — goes by this
ID, and ``tests/test_app_id.py`` holds the files that cannot import it to the
same string.  No GTK import, so ``presence-cli`` and the tests can read it
anywhere.

Until 1.4.0 the app had another ID.  It survives only in the lines that move
an existing install across; see ``docs/decisions/0000-app-id.md``.
"""

APP_ID = "io.github.rorynuijens.Presence"

# Where the app's own resources go once they are compiled into a GResource.
RESOURCE_BASE = "/io/github/rorynuijens/Presence"
