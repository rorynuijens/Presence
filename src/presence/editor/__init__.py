"""
editor — The Markdown editor: the text, what is drawn on it, and its tools.

===================== ====================================================
``view``              the widget, and what the rest of the app asks of it
``source_view``       the text view itself, GtkSourceView's when there is one
``buffer_text``       the text read once per edit, and what each edit touched
``colours``           the two colour schemes and the tags' own colours
``markup_tags``       dividers, steps and picture tags, coloured as you type
``slide_blocks``      which slide the cursor is in, washed or focused
``line_overlays``     the slide bands and the fold rules drawn over the text
``formatting``        what the formatting commands write
``actions``           the formatting commands
``find_bar``          find and replace
``table_popover``     the grid a table's size is picked from
``image_files``       copying pictures next to the deck
``pictures``          choosing, dropping and pasting pictures
``picture_cursor``    the picture the cursor is on
``spelling``          spell checking, where libspelling is installed
===================== ====================================================
"""

from .view import Editor

__all__ = ["Editor"]
