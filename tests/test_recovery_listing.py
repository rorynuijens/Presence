"""
Listing abandoned drafts while another window deletes one (#24a).

``list_untitled_recoveries()`` used to stat each draft in its loop, inside a
``try``, and then stat them all again to sort them, outside it.  A draft that
another window deleted or saved in between raised ``FileNotFoundError`` out
of the listing, and the startup recovery offer went with it.  Each file is
now read once.
"""
import os

from presence import session


class _Entry:
    """A draft whose file is gone the second time anyone asks about it."""

    def __init__(self, name: str, mtime: float, size: int = 10) -> None:
        self.name = name
        self.suffix = os.path.splitext(name)[1]
        self.stem = os.path.splitext(name)[0]
        self._mtime, self._size, self.asked = mtime, size, 0

    def is_file(self) -> bool:
        return True

    def stat(self):
        self.asked += 1
        if self.asked > 1:
            raise FileNotFoundError(self.name)
        return os.stat_result((0, 0, 0, 0, 0, 0, self._size, 0,
                               int(self._mtime), 0))

    def __repr__(self) -> str:
        return self.name


class _Folder:
    def __init__(self, entries) -> None:
        self._entries = entries

    def iterdir(self):
        return iter(self._entries)


def test_a_draft_deleted_during_the_listing_does_not_raise(monkeypatch):
    old = _Entry(f"{session._UNTITLED_STEM}-aaaa.md", mtime=100)
    new = _Entry(f"{session._UNTITLED_STEM}-bbbb.md", mtime=200)
    monkeypatch.setattr(session, "recovery_dir", lambda: _Folder([old, new]))

    assert session.list_untitled_recoveries() == [new, old]
    assert old.asked == new.asked == 1


def test_empty_drafts_and_other_files_are_still_left_out(monkeypatch):
    empty = _Entry(f"{session._UNTITLED_STEM}-cccc.md", mtime=300, size=0)
    other = _Entry("notes.md", mtime=400)
    kept  = _Entry(f"{session._UNTITLED_STEM}-dddd.md", mtime=50)
    monkeypatch.setattr(session, "recovery_dir",
                        lambda: _Folder([empty, other, kept]))

    assert session.list_untitled_recoveries() == [kept]


def test_real_drafts_come_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(session, "recovery_dir", lambda: tmp_path)
    older = tmp_path / f"{session._UNTITLED_STEM}-1111.md"
    newer = tmp_path / f"{session._UNTITLED_STEM}-2222.md"
    older.write_text("# old")
    newer.write_text("# new")
    os.utime(older, (1000, 1000))
    os.utime(newer, (2000, 2000))

    assert session.list_untitled_recoveries() == [newer, older]
