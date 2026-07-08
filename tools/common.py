"""
common.py — Shared helpers for Na Boca do Sol podcast image/video generators.

Provides metadata resolution, image manipulation, font handling, and color
constants used by both generate_instagram.py and generate_youtube.py.
"""

import argparse
import json
import re
import tempfile
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Color constants
# ---------------------------------------------------------------------------
YELLOW = (244, 191, 0)
RED = (200, 30, 15)
DARK = (40, 20, 5)
GOLD = (245, 192, 0)

# ---------------------------------------------------------------------------
# Font helpers
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).parent
FONT_PATH = str(SCRIPT_DIR / "fonts" / "BebasNeue-Regular.ttf")


def load_font(size):
    """Load BebasNeue-Regular at the given pixel size."""
    return ImageFont.truetype(FONT_PATH, size)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
def build_common_argparser(description="Generate podcast media"):
    """Return an ArgumentParser with the 4 common arguments (--episode, --output, --theme, --template).

    Callers can add extra arguments to the returned parser before calling parse_args().
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--episode", required=True, help="Path to episode folder")
    parser.add_argument("--output", default=None)
    parser.add_argument("--theme", choices=["dark", "light"], default="dark", help="Template theme")
    parser.add_argument("--template", default=None)
    return parser


# ---------------------------------------------------------------------------
# Metadata resolution
# ---------------------------------------------------------------------------
def resolve_episode(episode_path):
    """Resolve episode metadata from the filesystem structure.

    Reads author.json, README.md table, and (if applicable) book.json to
    determine title, author, year, subtitle, etc.

    Args:
        episode_path: Path object pointing to the episode folder (resolved).

    Returns:
        dict with keys: author_dir, is_book, author_name, photo_url, title,
        year, month, subtitle, episode_folder, folder_to_match, author_slug,
        book_slug (None if not a book).
    """
    parent_path = episode_path.parent

    # Determine author dir: if parent has book.json, it's a book chapter
    is_book = (parent_path / "book.json").exists()
    author_dir = parent_path.parent if is_book else parent_path

    # Read author.json
    with open(author_dir / "author.json") as f:
        author_data = json.load(f)
    author_name = author_data["name"]
    photo_url = author_data["image"]

    # Read README.md table to get year/month
    readme = (author_dir / "README.md").read_text()
    folder_to_match = parent_path.name if is_book else episode_path.name
    year, month = "", ""
    title_from_readme = ""
    for line in readme.splitlines():
        if not line.strip().startswith("|") or "---" in line:
            continue
        if f"]({folder_to_match}/)" not in line:
            continue
        cols = [c.strip() for c in line.split("|")]
        # cols[0] is empty (before first |), cols[1]=Obra, cols[2]=Ano, cols[3]=Repo, cols[4]=MIA
        title_from_readme = cols[1]
        year_raw = cols[2]
        if " - " in year_raw:
            parts = year_raw.split(" - ", 1)
            year, month = parts[0].strip(), parts[1].strip()
        else:
            year, month = year_raw.strip(), ""
        break

    # For book chapters, use book title + chapter subtitle
    subtitle = ""
    book_slug = None
    if is_book:
        with open(parent_path / "book.json") as f:
            book_data = json.load(f)
        title = book_data["title"]
        book_slug = parent_path.name
        # Extract chapter number and name from folder prefix (e.g. 001_Chapter_Name)
        m = re.match(r"^(\d+)_(.*)", episode_path.name)
        if m:
            chapter_name = book_data["chapters"].get(m.group(2), m.group(2).replace("_", " "))
            subtitle = f"Cap. {int(m.group(1))} - {chapter_name}"
    else:
        title = title_from_readme

    return {
        "author_dir": author_dir,
        "is_book": is_book,
        "author_name": author_name,
        "photo_url": photo_url,
        "title": title,
        "year": year,
        "month": month,
        "subtitle": subtitle,
        "episode_folder": episode_path.name,
        "folder_to_match": folder_to_match,
        "author_slug": author_dir.name,
        "book_slug": book_slug,
    }


# ---------------------------------------------------------------------------
# Image download
# ---------------------------------------------------------------------------
def download_image(url, timeout=15):
    """Download an image from URL and return it as a PIL Image (RGBA).

    Args:
        url: HTTP(S) URL of the image.
        timeout: Request timeout in seconds.

    Returns:
        PIL.Image in RGBA mode.
    """
    tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        tmp.write(resp.read())
    tmp.close()
    img = Image.open(tmp.name).convert("RGBA")
    Path(tmp.name).unlink(missing_ok=True)
    return img


# ---------------------------------------------------------------------------
# Circular photo with gold border
# ---------------------------------------------------------------------------
def make_circle_photo(photo_img, inner_r, outer_r, border_color=GOLD, border_width=15):
    """Create a circular-cropped photo with a gold ring border.

    Args:
        photo_img: PIL Image (will be resized to fit inner_r).
        inner_r: Radius of the photo circle in pixels.
        outer_r: Radius of the outer border circle in pixels.
        border_color: Tuple RGB for the ring color.
        border_width: Stroke width for the ring.

    Returns:
        Tuple (photo_resized, mask, border_params) where:
        - photo_resized: PIL Image resized to (inner_r*2, inner_r*2)
        - mask: PIL Image "L" mode circular mask
        - border_params: dict with outer_r, border_color, border_width for drawing
    """
    photo_resized = photo_img.resize((inner_r * 2, inner_r * 2), Image.LANCZOS)
    mask = Image.new("L", (inner_r * 2, inner_r * 2), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, inner_r * 2 - 1, inner_r * 2 - 1], fill=255)
    border_params = {
        "outer_r": outer_r,
        "border_color": border_color,
        "border_width": border_width,
    }
    return photo_resized, mask, border_params


def paste_circle_photo(img, photo_img, cx, cy, inner_r, outer_r, border_color=GOLD, border_width=15):
    """Paste a circular photo with gold border onto an image.

    Args:
        img: Target PIL Image (RGBA) to paste onto (modified in place).
        photo_img: Source PIL Image for the photo.
        cx, cy: Center coordinates on the target image.
        inner_r: Radius of the inner photo circle.
        outer_r: Radius of the outer border ring.
        border_color: RGB tuple for ring color.
        border_width: Ring stroke width.

    Returns:
        ImageDraw.Draw object for the target image (for subsequent drawing).
    """
    photo_resized, mask, _ = make_circle_photo(photo_img, inner_r, outer_r, border_color, border_width)
    img.paste(photo_resized, (cx - inner_r, cy - inner_r), mask)
    draw = ImageDraw.Draw(img)
    draw.ellipse(
        [cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r],
        outline=border_color, width=border_width,
    )
    return draw


# ---------------------------------------------------------------------------
# Title auto-fit font loop
# ---------------------------------------------------------------------------
def fit_text_font(draw, text, max_width, start_size=130, min_size=10, step=5):
    """Find the largest font size where text fits within max_width.

    Shrinks from start_size by step until the text width <= max_width or
    min_size is reached.

    Args:
        draw: PIL ImageDraw object (used for textbbox measurement).
        text: The text string to measure.
        max_width: Maximum allowed pixel width.
        start_size: Initial font size to try.
        min_size: Minimum font size before giving up.
        step: Decrement per iteration.

    Returns:
        Tuple (font, bbox) where font is the ImageFont and bbox is the
        textbbox result at (0,0).
    """
    font_size = start_size
    while font_size > min_size:
        font = ImageFont.truetype(FONT_PATH, font_size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_width:
            return font, bbox
        font_size -= step
    # Return at min_size if nothing fit
    font = ImageFont.truetype(FONT_PATH, font_size)
    bbox = draw.textbbox((0, 0), text, font=font)
    return font, bbox
