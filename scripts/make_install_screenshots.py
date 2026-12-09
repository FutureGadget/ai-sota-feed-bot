"""Draw the install dialog screenshots the web app manifests list.

Chrome on Android shows a manifest's ``screenshots`` in its install dialog. Each
language gets one image per ``MANIFEST_SCREENSHOTS`` row in
``pipeline/render_home.py``, written to ``web/install/<stem>-<code>.png``:

- ``home``: the LLM Digest icon on a drawn Home Screen
- ``push``: the front-page notification on a drawn notification list

Both are generic drawings, not captures: no clock, carrier, other apps or real
headline. The headline each image draws is the manifest ``label`` of that
screenshot. Chrome shows them about 150dp wide, so the shapes are large.

    python scripts/make_install_screenshots.py
    python3 pipeline/render_home.py   # the manifests' ?v= and sizes follow the files

Run by hand after the copy or the design changes, like
``scripts/make_og_assets.py``. Requires Pillow, the vendored Geist and Nanum
fonts, and a Traditional Chinese font (``ZH_BOLD_FONTS`` in
``pipeline/og_cards.py``) for zh-tw.
"""

from __future__ import annotations

import re
import sys
from itertools import combinations
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipeline"))
from pipeline import locales, og_cards, render_home  # noqa: E402
from pipeline.og_cards import INK, MUTED, PAPER, RULE, brand_mark, rule_mark, wrap  # noqa: E402

W, H = 1080, 1920
MARGIN = 88
BRAND = "LLM Digest"  # the manifest short_name, never translated
WASH = (244, 244, 245)  # --feed-wash in web/site-chrome.css

BRAND_Y = 104
RULE_Y = 208
PANEL_TOP = 800
PANEL_RADIUS = 72
HEADLINE_SIZES = (104, 92, 80)
HEADLINE_LINES = 3

ICON = 168
ICON_RADIUS = ICON // 4  # rule_mark's own corner, so every tile matches
GRID_COLS = 4
GRID_PAD = 40
ROW_PITCH = 300
APP_ROW, APP_COL = 1, 2  # second row, third column


def mix(color: tuple[int, int, int], alpha: float, under: tuple[int, int, int] = WASH) -> tuple[int, int, int]:
    return tuple(round(c * alpha + u * (1 - alpha)) for c, u in zip(color, under))


def font(kind: str, size: int, text: str):
    """``og_cards.face`` that refuses to draw boxes: a missing font or glyph is an error."""
    loaded = og_cards.face(kind, size, text)
    # og_cards falls back to Pillow's built-in face, which is not loaded from a file.
    if not isinstance(loaded, ImageFont.FreeTypeFont) or not isinstance(loaded.path, str):
        raise SystemExit(f"no font for {text!r} ({kind}); see the font lists in pipeline/og_cards.py")
    notdef = loaded.getmask("\U0010fffd")
    missing = sorted(
        {
            ch
            for ch in text
            if not ch.isspace()
            and (loaded.getmask(ch).getbbox() is None or bytes(loaded.getmask(ch)) == bytes(notdef))
        }
    )
    if missing:
        raise SystemExit(f"{Path(loaded.path).name} has no glyph for {''.join(missing)!r} in {text!r}")
    return loaded


# A word of one or two letters ("a", "на", "새") stays on the line of the word after it.
_GLUE = re.compile(r"(?<!\S)(\w{1,2}) (?=\S)")
# A line may also end after a full-width comma, with no space to drop.
_CJK_PAUSE = re.compile(r"(?<=[，、])")
_PAUSES = ",，、;:"


def _units(text: str) -> list[str]:
    """The pieces a line break may fall between, each ending in its own joiner
    (a space, or nothing after a full-width comma)."""
    words = _GLUE.sub("\\1\0", text).split(" ")
    pieces = [part for i, word in enumerate(words) for part in _CJK_PAUSE.split(word + ("" if i == len(words) - 1 else " ")) if part]
    return [piece.replace("\0", " ") for piece in pieces]


def lines(d: ImageDraw.ImageDraw, text: str, face, max_w: int, max_lines: int) -> list[str] | None:
    """The text in the fewest lines that fit ``max_w``, or None past ``max_lines``.

    Of the breaks that keep that line count, the one with the most even lines
    wins, and a break after a comma counts in its favour, so no word is left
    alone and a clause stays whole. Text with nowhere to break but between
    characters (Chinese with no comma) keeps ``og_cards.wrap``'s greedy break."""
    units = _units(text)

    def width(row: list[str]) -> float:
        return d.textlength("".join(row).rstrip(), font=face)

    if max(width([unit]) for unit in units) > max_w:
        rows = wrap(d, text, face, max_w, 99)
        return rows if len(rows) <= max_lines else None
    for count in range(1, max_lines + 1):
        best = None
        for cuts in combinations(range(1, len(units)), count - 1):
            bounds = (0, *cuts, len(units))
            rows = [units[i:j] for i, j in zip(bounds, bounds[1:])]
            widths = [width(row) for row in rows]
            if max(widths) > max_w:
                continue
            cost = sum((max(widths) - w) ** 2 for w in widths)
            cost -= sum((max_w / 2) ** 2 for row in rows[:-1] if row[-1].rstrip()[-1] in _PAUSES)
            if best is None or cost < best[0]:
                best = (cost, rows)
        if best:
            return ["".join(row).rstrip() for row in best[1]]
    return None


def headline_size(code: str) -> int:
    """The largest size at which every headline of the language fits."""
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    strings = locales.ui(code)
    for size in HEADLINE_SIZES:
        if all(
            lines(d, strings[key], font("display", size, strings[key]), W - 2 * MARGIN, HEADLINE_LINES)
            for _, key in render_home.MANIFEST_SCREENSHOTS
        ):
            return size
    raise SystemExit(f"a {code} headline needs more than {HEADLINE_LINES} lines at {HEADLINE_SIZES[-1]}px")


def tile(img: Image.Image, x: int, y: int, size: int, radius: int, fill) -> None:
    ImageDraw.Draw(img).rounded_rectangle([x, y, x + size - 1, y + size - 1], radius=radius, fill=fill)


def shadow(img: Image.Image, box: tuple[int, int, int, int], radius: int, *, offset: int, blur: int, alpha: int) -> None:
    layer = Image.new("L", img.size, 0)
    x0, y0, x1, y1 = box
    ImageDraw.Draw(layer).rounded_rectangle([x0, y0 + offset, x1, y1 + offset], radius=radius, fill=alpha)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste(Image.new("RGB", img.size, (0, 0, 0)), mask=layer)


def frame(code: str, headline: str, size: int) -> Image.Image:
    """Paper, the brand row, the headline, and the screen panel cropped by the bottom edge."""
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    brand_mark(d, MARGIN, BRAND_Y, 60)
    d.text((MARGIN + 84, BRAND_Y + 30), BRAND, font=font("display", 52, BRAND), fill=INK, anchor="lm")
    d.line((MARGIN, RULE_Y, W - MARGIN, RULE_Y), fill=RULE, width=3)

    face = font("display", size, headline)
    rows = lines(d, headline, face, W - 2 * MARGIN, HEADLINE_LINES)
    line_h = round(size * 1.14)
    ascent, descent = face.getmetrics()
    block = line_h * (len(rows) - 1) + ascent + descent
    y = RULE_Y + (PANEL_TOP - RULE_Y - block) // 2
    for line in rows:
        d.text((MARGIN, y), line, font=face, fill=INK)
        y += line_h

    d.rounded_rectangle(
        [MARGIN, PANEL_TOP, W - MARGIN, H + PANEL_RADIUS * 2], radius=PANEL_RADIUS, fill=WASH, outline=RULE, width=3
    )
    return img


def home(code: str, size: int) -> Image.Image:
    img = frame(code, locales.ui(code)["install.cardLead"], size)
    d = ImageDraw.Draw(img)
    pitch = (W - 2 * MARGIN - 2 * GRID_PAD) // GRID_COLS
    label_face = font("display", 38, BRAND)
    row = 0
    while (top := PANEL_TOP + 76 + row * ROW_PITCH) < H:
        for col in range(GRID_COLS):
            cx = MARGIN + GRID_PAD + col * pitch + pitch // 2
            x = cx - ICON // 2
            label_y = top + ICON + 40
            if (row, col) == (APP_ROW, APP_COL):
                shadow(img, (x, top, x + ICON, top + ICON), ICON_RADIUS, offset=10, blur=16, alpha=46)
                mark = rule_mark(ICON, rounded=True)
                img.paste(mark, (x, top), mark)
                d.text((cx, label_y), BRAND, font=label_face, fill=INK, anchor="mm")
            else:
                tile(img, x, top, ICON, ICON_RADIUS, mix(INK, 0.11))
                d.rounded_rectangle([cx - 44, label_y - 9, cx + 44, label_y + 9], radius=9, fill=mix(INK, 0.14))
        row += 1
    return img


BANNER_X0, BANNER_X1 = MARGIN + 36, W - MARGIN - 36
BANNER_PAD = 40
BANNER_ICON = 136
BANNER_RADIUS = 52
BANNER_GAP = 28
BANNER_LINE = 56
SKELETON_ALPHAS = (0.75, 0.5, 0.3)  # each blank banner fainter than the one above


def push(code: str, size: int) -> Image.Image:
    """The front-page notification as Android draws one: the app name and the
    time, the title, two lines of the story, then blank older notifications."""
    strings = locales.ui(code)
    img = frame(code, strings["install.shotPush"], size)
    d = ImageDraw.Draw(img)
    text_x = BANNER_X0 + BANNER_PAD + BANNER_ICON + 36
    text_w = BANNER_X1 - BANNER_PAD - text_x

    # Each part in its own face, so the brand stays Geist beside a Hangul or Han time.
    head = [(part, font("text", 34, part)) for part in (BRAND, " \u00b7 ", strings["install.previewNow"])]
    title, body = strings["push.noteFront"], strings["install.previewHeadline"]
    body_face = font("text", 42, body)
    title_face = next(
        face
        for face in (font("display", px, title) for px in (48, 44, 40, 36))
        if d.textlength(title, font=face) <= text_w or face.size == 36
    )
    body_rows = lines(d, body, body_face, text_w, 2) or wrap(d, body, body_face, text_w, 2)
    top = PANEL_TOP + 48
    height = 2 * BANNER_PAD + BANNER_LINE * (2 + len(body_rows))
    box = (BANNER_X0, top, BANNER_X1, top + height)
    shadow(img, box, BANNER_RADIUS, offset=14, blur=22, alpha=40)
    d.rounded_rectangle(box, radius=BANNER_RADIUS, fill=PAPER, outline=RULE, width=3)
    mark = rule_mark(BANNER_ICON, rounded=True)
    img.paste(mark, (BANNER_X0 + BANNER_PAD, top + (height - BANNER_ICON) // 2), mark)
    y = top + BANNER_PAD + BANNER_LINE // 2
    x = text_x
    for part, face in head:
        d.text((x, y), part, font=face, fill=MUTED, anchor="lm")
        x += d.textlength(part, font=face)
    for text, face in [(title, title_face), *((row, body_face) for row in body_rows)]:
        y += BANNER_LINE
        d.text((text_x, y), text, font=face, fill=INK, anchor="lm")

    for i, alpha in enumerate(SKELETON_ALPHAS):
        y0 = top + (i + 1) * (height + BANNER_GAP)
        fill, ink = mix(PAPER, alpha), mix(INK, 0.1 * alpha)
        d.rounded_rectangle((BANNER_X0, y0, BANNER_X1, y0 + height), radius=BANNER_RADIUS, fill=fill, outline=mix(RULE, alpha, fill), width=3)
        tile(img, BANNER_X0 + BANNER_PAD, y0 + (height - BANNER_ICON) // 2, BANNER_ICON, BANNER_ICON // 4, ink)
        for row, width in enumerate((0.36, 0.6, 0.92, 0.7)[: 2 + len(body_rows)]):
            cy = y0 + BANNER_PAD + BANNER_LINE // 2 + row * BANNER_LINE
            d.rounded_rectangle([text_x, cy - 11, text_x + int(text_w * width), cy + 11], radius=11, fill=ink)
    return img


SCENES = {"home": home, "push": push}


def draw(stem: str, code: str) -> Image.Image:
    return SCENES[stem](code, headline_size(code))


def main() -> None:
    if not og_cards.fonts_available():
        raise SystemExit("Pillow and assets/fonts/geist/*.ttf are required")
    render_home.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    for code in locales.LOCALES:
        for stem, _ in render_home.MANIFEST_SCREENSHOTS:
            path = render_home.screenshot_path(stem, code)
            draw(stem, code).save(path, optimize=True)
            print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size} bytes)")
    print("now run python3 pipeline/render_home.py so the manifests list the new files")


if __name__ == "__main__":
    main()
