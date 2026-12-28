"""
test_pictures.py — Release 1.15: pictures.

*  #40: a small file cannot unpack into more memory than a picture may take.
*  #41: a deck cannot give itself permission to go online, and nobody can give
   it permission to look around this computer's own network.
*  #42: a photo taken with the phone on its side is measured, and treated, the
   way up it is shown.
*  I10 to I12: problems as a list, treatments at the size of the slide, and one
   way in for a picture.

The web tests talk to a real server on this computer.  That is exactly what a
deck may not do, so ``public`` says which of its addresses count as public.
"""

import base64
import importlib
import io
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from presence.model import parse_deck
from presence.slides import image_effects, limits, utils, web
from presence.slides.html import deck_to_html
from presence.slides.sources import INSIDE, SourcePolicy
from tests.in_process import InProcess

# The module, not the function of the same name that slides/__init__ exports.
convert_mod = importlib.import_module("presence.slides.convert")


@pytest.fixture(autouse=True)
def in_process(monkeypatch):
    """The site names below are made up in this process."""
    monkeypatch.setattr(convert_mod, "Worker", InProcess)


def _png(size=(8, 8), colour="red") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


def _turned_photo(path: Path, size=(400, 300)) -> None:
    """A photo stored lying down, top half blue, that is shown standing up."""
    photo = Image.new("RGB", size, "red")
    photo.paste("blue", (0, 0, size[0], size[1] // 2))
    exif = Image.Exif()
    exif[0x0112] = 6                    # turn a quarter clockwise to show it
    photo.save(path, exif=exif, quality=95)


def _baked(uri: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))


def _build(folder: Path, text: str, caplog, **kwargs) -> str:
    """Build *text* the way the command line does; what it had to say."""
    deck = folder / "talk.md"
    deck.write_text(text, encoding="utf-8")
    caplog.clear()
    convert_mod.convert(deck, folder / "talk.pdf", None, None, None, False, **kwargs)
    assert (folder / "talk.pdf").exists()
    return " ".join(r.getMessage() for r in caplog.records
                    if r.name == convert_mod.__name__)


# ── #40: how much a picture may unpack to ─────────────────────────────────────

@pytest.fixture
def bomb(tmp_path) -> Path:
    """A file of 20 KB with 169 million pixels, below Pillow's own limit."""
    path = tmp_path / "bomb.png"
    Image.new("1", (13_000, 13_000)).save(path)
    assert path.stat().st_size < 30_000
    return path


def test_a_picture_with_too_many_pixels_is_left_out_and_named(bomb, caplog):
    said = _build(bomb.parent, "# T\n\nWords.\n\n![a](bomb.png){sepia}\n", caplog)
    assert "too large" in said and "bomb.png (slide 1)" in said


def test_weasyprint_is_held_to_the_same_limit(bomb):
    """A theme's stylesheet names its pictures out of reach of the check."""
    SourcePolicy(bomb.parent).fetcher()
    with pytest.raises(Image.DecompressionBombError):
        Image.open(bomb)


def test_one_written_into_the_text_is_named_too(bomb, caplog):
    inline = base64.b64encode(bomb.read_bytes()).decode()
    said = _build(bomb.parent, f"# T\n\n![a](data:image/png;base64,{inline})\n",
                  caplog)
    assert "too large" in said and inline[:40] not in said


def test_a_logo_is_held_to_it(bomb):
    assert utils.encode_logo(bomb) is None


def test_the_largest_cameras_in_use_are_fine(tmp_path):
    path = tmp_path / "photo.png"
    Image.new("1", (9_504, 6_336)).save(path)           # 61 million
    assert not utils.picture_too_large(path, path.stat())


# ── #41: who lets a deck go online ────────────────────────────────────────────

@pytest.fixture
def server():
    """A web server; ``.asked`` is what came in, ``.answers`` what it says."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            httpd.asked.append(self.path)
            status, headers, body = httpd.answers.get(
                self.path, (404, {}, b""))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.asked, httpd.answers = [], {}
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def names(monkeypatch):
    """Site names, and the address each leads to."""
    known = {}
    real = web.socket.getaddrinfo

    def look_up(host, port, *args, **kwargs):
        # A name is not a number, so this answers only a real look-up.
        if host in known and not kwargs.get("flags"):
            host = known[host]
        return real(host, port, *args, **kwargs)
    monkeypatch.setattr(web.socket, "getaddrinfo", look_up)
    return known


@pytest.fixture
def public(monkeypatch):
    """Addresses to take for public ones."""
    found = set()
    real = web._is_public
    monkeypatch.setattr(web, "_is_public", lambda ip: ip in found or real(ip))
    return found


ASKS = "---\nremote_images: true\n---\n# T\n\nWords.\n\n![a]({})\n"


def test_a_deck_that_asks_fetches_nothing_by_itself(tmp_path, server, names,
                                                    public, caplog):
    names["pictures.example"] = "127.0.0.1"
    public.add("127.0.0.1")
    url = f"http://pictures.example:{server.server_port}/a.png"
    server.answers["/a.png"] = (200, {"Content-Type": "image/png"}, _png())

    said = _build(tmp_path, ASKS.format(url), caplog)
    assert server.asked == []
    assert "not allowed" in said and "--remote-images" in said

    assert _build(tmp_path, ASKS.format(url), caplog, remote_images=True) == ""
    assert server.asked == ["/a.png"]


def test_the_option_is_no_use_to_a_deck_that_does_not_ask(tmp_path, server, caplog):
    url = f"http://127.0.0.1:{server.server_port}/a.png"
    said = _build(tmp_path, f"# T\n\n![a]({url})\n", caplog, remote_images=True)
    assert server.asked == [] and "remote_images: true" in said


@pytest.mark.parametrize("host", [
    "127.0.0.1", "localhost", "LOCALHOST", "localhost.", "printer.local",
    "2130706433", "0x7f.1", "127.1", "0.0.0.0",             # other spellings
    "10.0.0.1", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1",
    "[::1]", "[::]", "[fe80::1]", "[fd00::1]", "[ff02::1]",
    "[::ffff:192.168.1.1]", "[64:ff9b::c0a8:101]", "[2002:7f00:1::]",
])
def test_an_address_nearby_is_refused_even_when_allowed(tmp_path, host):
    policy = SourcePolicy(tmp_path, deck_asks=True, sites=web.EVERY_SITE)
    assert policy.check(f"http://{host}/a.png")[0] == INSIDE
    # And nobody is asked about it, since the answer would make no difference.
    assert web.named_sites([f"http://{host}/a.png"]) == []


def test_public_addresses_are_not_mistaken_for_it():
    for host in ("example.com", "93.184.215.14", "2606:2800:21f:cb07::1"):
        assert not web.is_inside(host)


def test_a_public_name_cannot_lead_inside(tmp_path, server, names, caplog):
    """The name looks fine; only looking it up shows where it goes."""
    names["pictures.example"] = "127.0.0.1"
    url = f"http://pictures.example:{server.server_port}/a.png"
    said = _build(tmp_path, ASKS.format(url), caplog, remote_images=True)
    assert server.asked == []
    assert "its own network is never used" in said


def test_a_redirect_cannot_lead_inside(tmp_path, server, names, public, caplog):
    names["pictures.example"] = "127.0.0.1"
    names["inside.example"] = "127.0.0.2"           # the same server, not public
    public.add("127.0.0.1")
    port = server.server_port
    for where in (f"http://inside.example:{port}/b.png", "http://127.0.0.2/b.png",
                  (tmp_path / "x.png").as_uri()):
        server.asked.clear()
        server.answers["/a.png"] = (302, {"Location": where}, b"")
        said = _build(tmp_path, ASKS.format(
            f"http://pictures.example:{port}/a.png"), caplog, remote_images=True)
        assert server.asked == ["/a.png"], where
        assert "a.png (slide 1)" in said


def test_a_redirect_to_another_public_site_is_followed(tmp_path, server, names,
                                                       public, caplog):
    names["pictures.example"] = names["cdn.example"] = "127.0.0.1"
    public.add("127.0.0.1")
    port = server.server_port
    server.answers["/a.png"] = (
        302, {"Location": f"http://cdn.example:{port}/b.png"}, b"")
    server.answers["/b.png"] = (200, {"Content-Type": "image/png"}, _png())
    policy = SourcePolicy(tmp_path, deck_asks=True, sites={"pictures.example"})
    fetcher = policy.fetcher()
    assert fetcher.fetch(f"http://pictures.example:{port}/a.png").read() == _png()
    # Only because the first one sent us there.
    with pytest.raises(ValueError):
        fetcher.fetch(f"http://cdn.example:{port}/b.png")


def test_a_proxy_is_not_used(tmp_path, monkeypatch):
    """It would look the name up itself, out of sight of the check."""
    from urllib.request import FTPHandler, ProxyHandler
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    handlers = SourcePolicy(tmp_path).fetcher().handlers
    assert not any(isinstance(h, (ProxyHandler, FTPHandler)) for h in handlers)


def test_a_picture_a_site_does_not_send_is_named(tmp_path, server, names, public,
                                                 caplog):
    names["pictures.example"] = "127.0.0.1"
    public.add("127.0.0.1")
    url = f"http://pictures.example:{server.server_port}/gone.png"
    said = _build(tmp_path, ASKS.format(url), caplog, remote_images=True)
    assert "could not be loaded" in said and "gone.png" in said


def test_a_site_cannot_send_without_end(tmp_path, server, names, public,
                                        monkeypatch, caplog):
    names["pictures.example"] = "127.0.0.1"
    public.add("127.0.0.1")
    monkeypatch.setattr(limits, "WEB_PICTURE_BYTES", 1000)
    server.answers["/a.png"] = (200, {"Content-Type": "image/png"},
                                _png() + b"x" * 2000)
    url = f"http://pictures.example:{server.server_port}/a.png"
    assert "too large" in _build(tmp_path, ASKS.format(url), caplog,
                                 remote_images=True)


def test_an_address_keeps_its_own_question_mark(tmp_path, server, names, public,
                                                caplog):
    names["pictures.example"] = "127.0.0.1"
    public.add("127.0.0.1")
    asked = "/a%20b.png?w=3&h=2"
    server.answers[asked] = (200, {"Content-Type": "image/png"}, _png())
    url = f"http://pictures.example:{server.server_port}{asked}"
    assert _build(tmp_path, ASKS.format(url), caplog, remote_images=True) == ""
    assert server.asked == [asked]


def test_an_address_nobody_can_read_does_not_stop_the_build(tmp_path, caplog):
    said = _build(tmp_path, "# T\n\n![a](http://[x/a.png)\n", caplog)
    assert "could not be loaded" in said


def test_the_sites_a_stylesheet_names_are_asked_about_too():
    css = ("/* see https://license.example/ */ a{background:"
           "url('https://fonts.example/x.woff2')}")
    assert web.named_sites(["https://a.example/1.png", "HTTPS://A.example/2.png",
                            "assets/b.png"], css) == ["a.example", "fonts.example"]


# ── #41 in the window ─────────────────────────────────────────────────────────

@pytest.fixture
def asked(monkeypatch):
    """The questions put to the writer, to answer with True or False."""
    questions = []

    class Question:
        def force_close(self):
            self.closed = True

    def ask(_parent, name, sites, on_answer):
        question = Question()
        question.name, question.sites, question.answer = name, sites, on_answer
        questions.append(question)
        return question
    monkeypatch.setattr("presence.web_pictures.ask_web_pictures", ask)
    return questions


@pytest.fixture
def window(app_factory, monkeypatch):
    from presence.converter import Converter
    from presence.window import MainWindow
    built = []
    monkeypatch.setattr(Converter, "_start",
                        lambda self, request: built.append(request.sites))
    monkeypatch.setattr(Converter, "render_slide_async", lambda *_args: None)

    def make():
        win = MainWindow(application=app_factory())
        win.built = built
        return win
    return make


WEB_DECK = ("---\nremote_images: true\n---\n# T\n\n![a](https://a.example/1.png)\n\n"
            "---\n\n![b](https://b.example/2.png)\n\n![c](http://192.168.1.1/x)\n")


def _open(win, path: Path, text: str = WEB_DECK) -> None:
    path.write_text(text, encoding="utf-8")
    win.documents.load_into_editor(path)
    win.builds.trigger()


def test_the_build_waits_for_the_answer(window, asked, tmp_path):
    win = window()
    _open(win, tmp_path / "talk.md")
    win.builds.trigger()                            # asking again asks nothing
    assert [q.sites for q in asked] == [["a.example", "b.example"]]
    assert asked[0].name == "talk.md" and win.built == []

    asked[0].answer(True)
    assert win.built == [frozenset({"a.example", "b.example"})]


def test_yes_is_remembered_with_the_deck(window, asked, tmp_path):
    first = window()
    _open(first, tmp_path / "talk.md")
    asked[0].answer(True)

    second = window()
    _open(second, tmp_path / "talk.md")
    assert len(asked) == 1
    assert second.converter.allowed_sites == {"a.example", "b.example"}
    # Another deck is another question.
    _open(second, tmp_path / "other.md")
    assert second.converter.allowed_sites == frozenset()
    assert len(asked) == 2


def test_no_lasts_until_the_deck_is_opened_again(window, asked, tmp_path):
    win = window()
    _open(win, tmp_path / "talk.md")
    asked[0].answer(False)
    assert win.built == [frozenset()]
    win.builds.trigger()
    assert len(asked) == 1 and win.built == [frozenset()] * 2
    _open(win, tmp_path / "talk.md")
    assert len(asked) == 2


def test_a_site_that_was_never_named_is_asked_about(window, asked, tmp_path):
    win = window()
    _open(win, tmp_path / "talk.md")
    asked[0].answer(True)
    win.editor.set_text(WEB_DECK + "\n![d](https://c.example/3.png)\n")
    win.builds.trigger()
    assert asked[1].sites == ["c.example"]


def test_an_answer_about_another_deck_changes_nothing(window, asked, tmp_path):
    win = window()
    _open(win, tmp_path / "talk.md")
    _open(win, tmp_path / "plain.md", "# Plain\n")
    assert asked[0].closed
    asked[0].answer(True)
    assert win.converter.allowed_sites == frozenset()


def test_the_answer_moves_along_with_save_as(window, asked, tmp_path):
    from presence.session import load_allowed_sites
    win = window()
    _open(win, tmp_path / "talk.md")
    asked[0].answer(True)
    win.documents.move_to(tmp_path / "new.md", None, None, win.documents.stored)
    assert load_allowed_sites(tmp_path / "new.md") == {"a.example", "b.example"}


def test_a_deck_that_asks_for_nothing_asks_nobody(window, asked, tmp_path):
    win = window()
    _open(win, tmp_path / "talk.md", "# T\n\n![a](https://a.example/1.png)\n")
    assert asked == [] and win.built == [frozenset()]


def test_a_damaged_answer_is_no_answer(tmp_path):
    from presence import session
    path = tmp_path / "talk.md"
    for bad in ([], {str(path.resolve()): "a.example"}, {str(path.resolve()): [1]}):
        session._update({"web_sites": bad})
        assert session.load_allowed_sites(path) == frozenset()


# ── #42: the way up a photo is shown ──────────────────────────────────────────

def test_a_photo_is_measured_the_way_it_is_shown(tmp_path):
    _turned_photo(tmp_path / "phone.jpg")
    assert utils.image_aspect("phone.jpg", str(tmp_path)) == 300 / 400


def test_a_portrait_photo_is_placed_as_one(tmp_path):
    _turned_photo(tmp_path / "phone.jpg", (1600, 900))
    Image.new("RGB", (900, 1600)).save(tmp_path / "same.jpg")
    pages = [deck_to_html(parse_deck(f"## T\n\nSome words here.\n\n![a]({name})\n"),
                          "", None, base_url=str(tmp_path))[0].replace(name, "")
             for name in ("phone.jpg", "same.jpg")]
    assert pages[0] == pages[1]


@pytest.mark.parametrize("box", [None, (60, 40)])
def test_a_filter_keeps_a_photo_upright(tmp_path, box):
    _turned_photo(tmp_path / "phone.jpg")
    baked = _baked(image_effects.apply_img_effects(
        "phone.jpg", str(tmp_path), {"filter": "darken"}, box))
    assert baked.height > baked.width
    # What was the top is on the right once it stands up.
    left, right = (baked.getpixel((x, baked.height // 2))
                   for x in (baked.width // 8, baked.width * 7 // 8))
    assert left[0] > left[2] and right[2] > right[0]


# ── I11: treated at the size of the slide ─────────────────────────────────────

def test_a_large_photo_is_made_as_small_as_the_slide_can_use(tmp_path):
    Image.new("RGB", (4000, 3000), "red").save(tmp_path / "photo.jpg")
    page = deck_to_html(parse_deck("## T\n\nWords.\n\n![a](photo.jpg){sepia}\n"),
                        "", None, base_url=str(tmp_path))[0]
    uri = page[page.index("data:image"):].split('"')[0]
    assert _baked(uri).size == (2560, 1920)             # covers twice 1280 × 720


def test_a_small_picture_is_not_made_larger(tmp_path):
    Image.new("RGB", (100, 80), "red").save(tmp_path / "s.png")
    uri = image_effects.apply_img_effects("s.png", str(tmp_path),
                                          {"filter": "sepia"}, (2560, 1440))
    assert _baked(uri).size == (100, 80)


def test_a_blur_looks_the_same_at_either_size(tmp_path):
    """Its strength is in the photo's own pixels, so it shrinks along."""
    photo = Image.new("L", (1600, 900), 0)
    photo.paste(255, (800, 0, 1600, 900))
    photo.save(tmp_path / "edge.png")
    layout = {"filter": "blur", "blur": 20}
    full = _baked(image_effects.apply_img_effects(
        "edge.png", str(tmp_path), layout)).resize((400, 225))
    small = _baked(image_effects.apply_img_effects(
        "edge.png", str(tmp_path), layout, (400, 225)))
    for x in range(180, 220, 5):
        assert abs(full.getpixel((x, 100))[0] - small.getpixel((x, 100))[0]) < 12


def test_what_is_kept_is_limited_by_its_size():
    kept = image_effects._Kept(100)
    for key in "abc":
        kept.get((key,), lambda: "x" * 40)
    assert kept.size == 80
    assert kept.get(("c",), lambda: "again") == "x" * 40
    assert kept.get(("a",), lambda: "again") == "again"
    kept.get(("huge",), lambda: "x" * 500)
    assert kept.size == 0


# ── I12: one way in ───────────────────────────────────────────────────────────

@pytest.fixture
def way_in(tmp_path):
    from presence.editor.image_files import DeckFolder
    from presence.editor.pictures import Pictures
    said = []
    deck = tmp_path / "deck"
    deck.mkdir()
    (deck / "talk.md").write_text("# T\n")
    made = Pictures(None, None, DeckFolder(deck / "talk.md"), lambda _t: None,
                    said.append)
    return made, said


def test_every_kind_a_slide_shows_can_be_the_logo(tmp_path):
    for name in ("a.webp", "b.gif", "c.bmp", "d.tiff", "e.PNG"):
        Image.new("RGB", (8, 4), "red").save(tmp_path / name)
        assert utils.encode_logo(tmp_path / name), name


def test_a_file_that_is_no_picture_is_refused_with_a_reason(way_in, tmp_path):
    pictures, said = way_in
    for name in ("notes.pdf", "photo.heic", "ok.png"):
        (tmp_path / name).write_bytes(_png())
    came_in = pictures.bring_in([tmp_path / n for n in
                                 ("notes.pdf", "photo.heic", "ok.png", "gone.png")])
    assert [address for _src, address in came_in] == ["assets/ok.png"]
    assert len(said) == 2                           # one for each reason
    assert "notes.pdf, photo.heic" in said[0] and "WebP" in said[0]
    assert "Could not read gone.png" in said[1]


def test_a_picture_that_could_not_be_shown_is_refused_at_the_door(way_in, bomb):
    pictures, said = way_in
    assert pictures.bring_in([bomb]) == []
    assert "bomb.png" in said[0] and "75 million" in said[0]


def test_dropping_only_other_files_says_so(gtk, tmp_path):
    from gi.repository import Gdk, Gio
    from presence.editor import Editor
    editor, said = Editor(), []
    editor.connect("notify-user", lambda _e, message: said.append(message))
    (tmp_path / "notes.pdf").write_bytes(b"x")
    files = Gdk.FileList.new_from_list(
        [Gio.File.new_for_path(str(tmp_path / "notes.pdf"))])
    assert editor.pictures._on_drop(None, files, 0, 0) is False
    assert "notes.pdf" in said[0] and editor.get_text() == ""


# ── I10: the list ─────────────────────────────────────────────────────────────

class Banner:
    def __init__(self):
        self.title = self.button = None
        self.revealed = False

    def connect(self, _signal, handler): self.click = handler
    def set_title(self, title): self.title = title
    def set_button_label(self, label): self.button = label
    def set_revealed(self, on): self.revealed = on


@pytest.fixture
def messages(gtk, monkeypatch):
    from presence import problem_list
    shown, went = [], []
    monkeypatch.setattr(problem_list.ProblemsDialog, "present",
                        lambda self, _parent: shown.append(self))
    banner = Banner()
    made = problem_list.MessageBanner(banner, None, went.append)
    return made, banner, shown, went


def test_the_banner_counts_and_a_row_goes_to_its_slide(messages):
    from presence.slides.diagnostics import Problem
    said, banner, shown, went = messages
    said.list_problems([Problem("The theme is gone."), Problem("A & B <c>", 4)])
    assert banner.revealed and "2 problems" in banner.title

    banner.click()
    general, on_slide = shown[0].rows
    assert not general.get_activatable()
    assert on_slide.get_title() == "A & B <c>" and not on_slide.get_use_markup()
    on_slide.emit("activated")
    assert went == [4] and banner.revealed         # the next one is a click away

    shown[0]._dismiss_btn.emit("clicked")
    assert not banner.revealed


def test_one_problem_is_said_outright(messages):
    from presence.slides.diagnostics import Problem
    said, banner, shown, _went = messages
    said.list_problems([Problem("Slide 2 has more text than fits.", 1)])
    assert banner.title == "Slide 2 has more text than fits."
    said.list_problems([])
    assert not banner.revealed


def test_an_error_after_a_list_is_closed_not_listed(messages):
    from presence.slides.diagnostics import Problem
    said, banner, shown, _went = messages
    said.list_problems([Problem("a"), Problem("b")])
    said.say("Could not save.")
    assert banner.button == "Close"
    banner.click()
    assert shown == [] and not banner.revealed
