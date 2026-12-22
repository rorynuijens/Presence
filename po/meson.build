i18n = import('i18n')

# Installs <prefix>/share/locale/<lang>/LC_MESSAGES/presence.mo for every
# language in LINGUAS, and adds the presence-pot and presence-update-po
# targets.  The Flatpak installs with pip and compiles the same files with
# build-aux/compile-translations.sh instead.
i18n.gettext('presence',
  preset: 'glib',
  args: ['--keyword=ngettext:1,2', '--add-comments=Translators',
         '--from-code=UTF-8', '--language=Python'],
)
