"""
test_strangers_decks.py — A deck cannot keep Presence busy for ever.

Three ways it could: by being endless to draw (#68), by naming a site that
sends a byte a second (#69), and by naming any number of large pictures (#70).
The builds here are the command line's, which are the window's too.
"""

import base64
import importlib
import io
import socketserver
import threading
import time

import pytest

pytest.importorskip("weasyprint")

from PIL import Image

from presence.slides import limits, web, worker
from presence.slides.build import TooSlowToDraw
from presence.slides.sources import SourcePolicy

convert_mod = importlib.import_module("presence.slides.convert")

FINE = "# One\n\nFine.\n\n---\n\n"
#: A place to break the line after every letter, which takes the square of it.
LONG_WORD = "a-" * 16_384


def _copies_of_copies(levels=9, copies=10) -> str:
    groups = "".join(
        f'<g id="a{level}">' + f'<use xlink:href="#a{level - 1}"/>' * copies + "</g>"
        for level in range(1, levels + 1))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" '
            'xmlns:xlink="http://www.w3.org/1999/xlink"><defs>'
            f'<rect id="a0" width="1" height="1"/>{groups}</defs>'
            f'<use xlink:href="#a{levels}"/></svg>')


def _build(folder, text, **how):
    deck = folder / "talk.md"
    deck.write_text(text, encoding="utf-8")
    convert_mod.convert(deck, folder / "talk.pdf", None, None, None, False, **how)


# ── #68: endless to draw ──────────────────────────────────────────────────────

@pytest.fixture
def impatient(monkeypatch):
    monkeypatch.setattr(limits, "STALL_SECONDS", 3.0)
    monkeypatch.setattr(limits, "ONE_SLIDE_SECONDS", 2.0)


@pytest.mark.parametrize("slide", ["![a](a.svg)", LONG_WORD])
def test_a_slide_that_takes_for_ever_is_named(tmp_path, impatient, slide):
    (tmp_path / "a.svg").write_text(_copies_of_copies())
    began = time.monotonic()
    with pytest.raises(TooSlowToDraw, match="^Slide 2 takes too long") as caught:
        _build(tmp_path, f"{FINE}# Two\n\n{slide}\n\n---\n\n# Three\n")
    assert caught.value.slide == 1
    assert time.monotonic() - began < 20
    assert not (tmp_path / "talk.pdf").exists()


def test_a_slide_that_spills_over_does_not_get_the_blame(tmp_path, impatient):
    """It makes the pages run ahead of the slides, so the count is off."""
    spilling = "# Two\n\n" + "Words.\n\n" * 60 + "---\n\n"
    with pytest.raises(TooSlowToDraw, match="^Slide 3 "):
        _build(tmp_path, f"{FINE}{spilling}{LONG_WORD}\n\n---\n\n# Four\n"
                         "\n---\n\n# Five\n")


def test_the_live_picture_gives_up_too_and_the_next_one_comes(tmp_path, monkeypatch):
    pytest.importorskip("gi")
    from presence.converter import Converter
    from presence.slides.thumbnails_render import rasterizer_available
    if not rasterizer_available():
        pytest.skip("needs Poppler and Cairo")
    monkeypatch.setattr(limits, "LIVE_SECONDS", 3.0)
    converter = Converter()
    text = f"{FINE}{LONG_WORD}\n"
    with pytest.raises(worker.TookTooLong):
        converter._render_frame(text, tmp_path, 1, 320)
    assert converter._render_frame(text, tmp_path, 0, 320).png
    converter.shut_down()


def test_a_handout_of_endless_notes_gives_up(monkeypatch, impatient):
    from presence.slides import handout
    monkeypatch.setattr(limits, "STALL_SECONDS", 1.0)
    monkeypatch.setattr(handout, "build_handout_html",
                        lambda *_: '<img src="data:image/svg+xml;base64,'
                        + base64.b64encode(_copies_of_copies().encode()).decode()
                        + '">')
    with pytest.raises(ValueError, match="speaker notes take too long"):
        handout.build_handout([], [], {})


# ── #69 and #70: a site that is slow, and too much of it ──────────────────────

def _png(noise: int = 0) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(out, "PNG")
    return out.getvalue() + b"\0" * noise


@pytest.fixture
def site(monkeypatch):
    """
    ``site(answer)`` is the address of a server that lets *answer* write.

    ``site.asked`` counts what came in.
    """
    servers = []

    def serve(answer) -> str:
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                self.request.recv(4096)
                serve.asked += 1
                try:
                    answer(self.request.sendall)
                except OSError:
                    pass

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            block_on_close = False

        server = Server(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return f"http://pictures.example:{server.server_address[1]}"

    serve.asked = 0
    real = web.socket.getaddrinfo
    monkeypatch.setattr(web.socket, "getaddrinfo", lambda host, *args, **how: real(
        "127.0.0.1" if host == "pictures.example" and not how.get("flags") else host,
        *args, **how))
    monkeypatch.setattr(web, "_is_public", lambda _ip: True)
    yield serve
    for server in servers:
        server.shutdown()
        server.server_close()


def _dripping(first: bytes):
    def answer(send):
        send(first)
        while True:
            time.sleep(0.05)
            send(b"x")
    return answer


def _policy() -> SourcePolicy:
    return SourcePolicy(None, deck_asks=True, sites={"pictures.example"})


HEAD = b"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\n"


@pytest.mark.parametrize("sent_at_once", [
    HEAD + b"Content-Length: 100000\r\n\r\n",         # slow with the picture
    b"HTTP/1.1 200 OK\r\nX-Slow: ",                     # with its headers
    HEAD + b"\r\n",                                     # without saying how much
])
def test_a_site_that_drips_is_given_up_on(site, monkeypatch, sent_at_once):
    monkeypatch.setattr(limits, "WEB_PICTURE_SECONDS", 0.6)
    url, policy = site(_dripping(sent_at_once)) + "/a.png", _policy()
    began = time.monotonic()
    with pytest.raises(OSError):
        policy.fetcher().fetch(url)
    assert time.monotonic() - began < 5
    assert policy.noted == {url: "slow_images"}


def test_slow_pictures_have_a_limit_together(site, monkeypatch):
    monkeypatch.setattr(limits, "WEB_PICTURE_SECONDS", 0.4)
    monkeypatch.setattr(limits, "WEB_ALL_SECONDS", 0.7)
    base, policy = site(_dripping(HEAD + b"\r\n")), _policy()
    fetcher = policy.fetcher()
    for number in range(6):
        with pytest.raises(OSError):
            fetcher.fetch(f"{base}/{number}.png")
    assert site.asked == 2
    assert list(policy.noted.values()) == ["slow_images"] * 2 + ["excess_images"] * 4


def test_pictures_have_a_size_limit_together(site, monkeypatch):
    picture = _png(noise=1000)
    monkeypatch.setattr(limits, "WEB_ALL_BYTES", int(len(picture) * 2.5))
    base = site(lambda send: send(
        HEAD + b"Content-Length: %d\r\n\r\n" % len(picture) + picture))
    policy = _policy()
    fetcher = policy.fetcher()
    loaded = []
    for number in range(5):
        try:
            loaded.append(fetcher.fetch(f"{base}/{number}.png").read())
        except OSError:
            pass
    assert loaded == [picture] * 2
    assert site.asked == 3              # the one that was too much, and no more
    assert list(policy.noted.values()) == ["excess_images"] * 3


def test_the_build_says_so(tmp_path, site, monkeypatch, caplog):
    from tests.in_process import InProcess
    monkeypatch.setattr(convert_mod, "Worker", InProcess)
    monkeypatch.setattr(limits, "WEB_PICTURE_SECONDS", 0.4)
    url = site(_dripping(HEAD + b"\r\n")) + "/a.png"
    _build(tmp_path, f"---\nremote_images: true\n---\n# T\n\n![a]({url})\n",
           remote_images=True)
    assert "its site is too slow" in caplog.text and "(slide 1)" in caplog.text
    assert (tmp_path / "talk.pdf").exists()


def test_the_wait_for_a_site_is_reported(site, monkeypatch):
    said = []
    monkeypatch.setattr(worker, "_tell", lambda *what: said.append(what))
    picture = _png()
    url = site(lambda send: send(
        HEAD + b"Content-Length: %d\r\n\r\n" % len(picture) + picture))
    _policy().fetcher().fetch(url + "/a.png")
    assert said == [("web", "pictures.example")]
