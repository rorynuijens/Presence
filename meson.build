project('presence', version: '1.10.1')

install_data('io.github.rorynuijens.Presence.svg',
  install_dir: join_paths(get_option('datadir'), 'icons/hicolor/scalable/apps')
)

install_data('data/io.github.rorynuijens.Presence.desktop',
  install_dir: join_paths(get_option('datadir'), 'applications')
)

install_data('data/io.github.rorynuijens.Presence.metainfo.xml',
  install_dir: join_paths(get_option('datadir'), 'metainfo')
)

python = import('python')
py = python.find_installation()

py.install_sources(
  run_command('find', 'src/presence', '-maxdepth', '1', '-name', '*.py', check: true).stdout().strip().split('\n'),
  subdir: 'presence'
)
py.install_sources(
  run_command('find', 'src/presence/slides', '-name', '*.py', check: true).stdout().strip().split('\n'),
  subdir: 'presence/slides'
)
py.install_sources(
  run_command('find', 'src/presence/model', '-name', '*.py', check: true).stdout().strip().split('\n'),
  subdir: 'presence/model'
)

# The window's translations: po/LINGUAS names the languages, and
# build-aux/update-translations.sh is what refreshes po/presence.pot.
subdir('po')

# Both halves of the editor's colour scheme, plus the frozen original they
# replaced, which stays installed as the last fallback before Adwaita's own.
install_data(
  [
    'src/presence/presence-markdown.xml',
    'src/presence/presence-markdown-light.xml',
    'src/presence/presence-markdown-dark.xml',
  ],
  install_dir: join_paths(get_option('datadir'), 'gtksourceview-5/styles')
)
