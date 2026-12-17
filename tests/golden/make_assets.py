"""
Draw the pictures the golden decks use.

Run once, by hand, if a picture has to change:
    python tests/golden/make_assets.py
The pictures are committed, so the golden tests never depend on this.
Each one has its own colours and a few shapes, so a picture that is
misplaced, cropped differently or tinted shows up in the slide images.
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "decks" / "assets"

PICTURES = {
    "landscape.png": ((1600, 900), (40, 90, 160), (240, 190, 60)),
    "portrait-a.png": ((600, 900), (150, 40, 60), (250, 230, 200)),
    "portrait-b.png": ((600, 900), (30, 120, 80), (220, 240, 230)),
    "square.png": ((800, 800), (90, 60, 140), (250, 160, 90)),
}


def draw(size, ground, ink) -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, ground)
    d = ImageDraw.Draw(img)
    # A band across the top third, a circle, and a corner block: enough
    # structure that a crop or a flip moves something visible.
    d.rectangle([0, 0, w, h // 3], fill=ink)
    r = min(w, h) // 5
    d.ellipse([w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r], fill=(255, 255, 255))
    d.rectangle([w - w // 6, h - h // 6, w, h], fill=(20, 20, 20))
    return img


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (size, ground, ink) in PICTURES.items():
        draw(size, ground, ink).save(OUT / name, optimize=True)
        print("wrote", OUT / name)
