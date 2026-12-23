project('presence', version: '1.10.2')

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

# One entry per package; tests/test_module_size.py fails on a missing one.
packages = [
  'presence',
  'presence/editor',
  'presence/model',
  'presence/presenter',
  'presence/slides',
  'presence/slides/kinds',
  'presence/theme_editor',
]
foreach package : packages
  py.install_sources(
    run_command('find', 'src' / package, '-maxdepth', '1', '-name', '*.py', check: true).stdout().strip().split('\n'),
    subdir: package
  )
endforeach

# The interface, compiled into the package's own folder, which is where
# resources.py looks however Presence was installed.
ui_names = [
  'callout-row',
  'colour-row',
  'editor',
  'export-popover',
  'find-bar',
  'font-button',
  'font-popover',
  'image-panel',
  'inspector',
  'main-window',
  'overview-slide',
  'palette-button',
  'presenter-window',
  'settings-dialog',
  'shortcuts',
  'sidebar',
  'slide-overview',
  'slide-row',
  'slideshow-window',
  'swatch-card',
  'syntax-reference',
  'syntax-row',
  'table-popover',
  'talk-timer',
  'teleprompter',
  'theme-chooser',
  'theme-editor',
  'theme-panel',
  'theme-preview',
  'theme-row',
  'themes-page',
  'welcome-page',
]
ui_blueprints = []
ui_compiled = []
foreach name : ui_names
  ui_blueprints += files('src/presence/ui' / name + '.blp')
  ui_compiled += name + '.ui'
endforeach
blueprints = custom_target('blueprints',
  input: ui_blueprints,
  output: ui_compiled,
  command: [find_program('blueprint-compiler'), 'batch-compile',
            '@OUTDIR@', '@CURRENT_SOURCE_DIR@/src/presence/ui', '@INPUT@'],
)
import('gnome').compile_resources('presence',
  'src/presence/ui/presence.gresource.xml',
  gresource_bundle: true,
  dependencies: blueprints,
  source_dir: meson.current_build_dir(),
  install: true,
  install_dir: py.get_install_dir(subdir: 'presence'),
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
