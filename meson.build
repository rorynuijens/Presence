project('presence',
  # The version is written in pyproject.toml only.
  version: run_command('python3', 'build-aux/version.py', check: true).stdout().strip(),
)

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

# Every module by name, so that a file somebody left in the folder is never
# installed.  tests/test_meson.py fails when this and src/ disagree.
sources = {
  'presence': [
    '__init__.py',
    '__main__.py',
    'accelerators.py',
    'app_id.py',
    'app_logging.py',
    'app_utils.py',
    'application.py',
    'build_coordinator.py',
    'build_file.py',
    'built_pdf.py',
    'bundle_packer.py',
    'busy_indicator.py',
    'carried_theme.py',
    'converter.py',
    'disk_watch.py',
    'document_controller.py',
    'document_questions.py',
    'draft_recovery.py',
    'export_controller.py',
    'export_popover.py',
    'file_dialogs.py',
    'handlers.py',
    'i18n.py',
    'image_panel.py',
    'inspector.py',
    'layout_controller.py',
    'memory.py',
    'motion.py',
    'open_controller.py',
    'outside_edits.py',
    'panel_controller.py',
    'prefs.py',
    'pres_folder.py',
    'problem_list.py',
    'rehearsals.py',
    'resources.py',
    'save_as.py',
    'scratch.py',
    'session.py',
    'settings_dialog.py',
    'settle_clock.py',
    'shortcuts.py',
    'sidebar.py',
    'slide_controller.py',
    'slide_row.py',
    'strip_facts.py',
    'syntax_reference.py',
    'talk_clock.py',
    'talk_controller.py',
    'theme_chooser.py',
    'theme_manager_ui.py',
    'theme_panel.py',
    'unfinished.py',
    'web_pictures.py',
    'welcome.py',
    'window.py',
  ],
  'presence/editor': [
    '__init__.py',
    'actions.py',
    'buffer_text.py',
    'colours.py',
    'find_bar.py',
    'formatting.py',
    'image_files.py',
    'line_overlays.py',
    'markup_tags.py',
    'picture_cursor.py',
    'pictures.py',
    'slide_blocks.py',
    'source_view.py',
    'spelling.py',
    'table_popover.py',
    'view.py',
  ],
  'presence/model': [
    '__init__.py',
    'deck.py',
  ],
  'presence/presenter': [
    '__init__.py',
    'awake.py',
    'drawn_pages.py',
    'monitors.py',
    'overview.py',
    'presenter_window.py',
    'progress.py',
    'slideshow_window.py',
    'stage_style.py',
    'stops.py',
    'teleprompter.py',
    'timer.py',
  ],
  'presence/slides': [
    '__init__.py',
    '__main__.py',
    'agenda.py',
    'archive.py',
    'build.py',
    'bundle.py',
    'cli.py',
    'colours.py',
    'convert.py',
    'css.py',
    'css_pictures.py',
    'css_pinned.py',
    'css_text.py',
    'diagnostics.py',
    'files.py',
    'frontmatter.py',
    'guide.py',
    'handout.py',
    'html.py',
    'image_attrs.py',
    'image_effects.py',
    'layout.py',
    'limits.py',
    'live.py',
    'pagination.py',
    'rehearsal.py',
    'render_context.py',
    'renderer.py',
    'reveal.py',
    'script.py',
    'script_export.py',
    'self_contained.py',
    'slide_ops.py',
    'sources.py',
    'spellscope.py',
    'splitter.py',
    'stamps.py',
    'starters.py',
    'syntax.py',
    'theme_install.py',
    'theme_loader.py',
    'theme_sample.py',
    'themes.py',
    'thumbnails.py',
    'thumbnails_render.py',
    'utils.py',
    'version.py',
    'web.py',
    'worker.py',
  ],
  'presence/slides/kinds': [
    '__init__.py',
    'content.py',
    'gallery.py',
    'image.py',
    'text.py',
    'title.py',
    'two_image.py',
  ],
  'presence/theme_editor': [
    '__init__.py',
    'bundled_fonts.py',
    'css_view.py',
    'dialog.py',
    'font_popover.py',
    'form.py',
    'preview.py',
    'rows.py',
  ],
}
foreach package, modules : sources
  paths = []
  foreach module : modules
    paths += 'src' / package / module
  endforeach
  py.install_sources(paths, subdir: package)
endforeach

# The deck that opens the first time Presence runs (slides/guide.py).
py.install_sources('src/presence/guide/guide.md', subdir: 'presence/guide')
guide_pictures = [
  'boats.jpg',
  'harbour.jpg',
  'hills.jpg',
  'lighthouse.jpg',
]
foreach name : guide_pictures
  py.install_sources('src/presence/guide/assets' / name,
                     subdir: 'presence/guide/assets')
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
  'problems-dialog',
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
