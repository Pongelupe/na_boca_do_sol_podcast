import os
import sys

# Ensure tools/ directory is importable when run as a script
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw

import common
import subtitles

SCRIPT_DIR = Path(__file__).parent

# --- Argument parsing ---
parser = common.build_common_argparser(description="Generate YouTube video (static image + audio)")
parser.add_argument("--burn", action="store_true", default=False,
                    help="Hardcode subtitles into the video frames instead of a soft track")
args = parser.parse_args()

episode_path = Path(args.episode).resolve()

# --- Metadata resolution ---
meta = common.resolve_episode(episode_path)
author_name = meta["author_name"]
photo_url = meta["photo_url"]
title = meta["title"]
year = meta["year"]
month = meta["month"]
subtitle = meta["subtitle"]
is_book = meta["is_book"]
author_slug = meta["author_slug"]
book_slug = meta["book_slug"]
author_dir = meta["author_dir"]

# S3 MP3 URL construction
S3_BASE = "https://nbds-podcast.s3.us-east-2.amazonaws.com"
if is_book:
    ts_files = list(episode_path.glob("*_timestamps.json"))
    if ts_files:
        ep_name = ts_files[0].name.replace("_timestamps.json", "")
    else:
        ep_name = episode_path.name.split("_", 1)[1] if "_" in episode_path.name else episode_path.name
    mp3_url = f"{S3_BASE}/{author_slug}/{book_slug}/{episode_path.name}/{ep_name}.mp3"
else:
    ts_files = list(episode_path.glob("*_timestamps.json"))
    ep_name = ts_files[0].name.replace("_timestamps.json", "") if ts_files else episode_path.name
    mp3_url = f"{S3_BASE}/{author_slug}/{episode_path.name}/{ep_name}.mp3"

# Resolve output filename
if args.output:
    output = args.output
else:
    output = f"youtube_{episode_path.name}.mp4"

# Resolve template
if args.template:
    template_path = args.template
else:
    suffix = "_light" if args.theme == "light" else ""
    template_path = str(SCRIPT_DIR / "templates" / f"yt_back{suffix}.jpeg")

# Download author photo
photo_img = common.download_image(photo_url)

# --- Image generation (1920x1080) ---

W, H = 1920, 1080
BOTTOM_BAR_Y = 850

# Open template and paint yellow bar
img = Image.open(template_path).convert("RGBA")
draw = ImageDraw.Draw(img)
draw.rectangle([0, BOTTOM_BAR_Y, W, H], fill=common.YELLOW)

# Composite author photo as circle with gold border
cx, cy = 960, 430
inner_r, outer_r = 280, 290
draw = common.paste_circle_photo(img, photo_img, cx, cy, inner_r, outer_r,
                                  border_color=common.GOLD, border_width=12)

# Auto-fit title in yellow bar
title_upper = title.upper()
font, bbox = common.fit_text_font(draw, title_upper, max_width=1760, start_size=100, min_size=10, step=5)
tx = (W - (bbox[2] - bbox[0])) // 2
title_y = 860
draw.text((tx, title_y), title_upper, fill=common.RED, font=font)

# Subtitle for book chapters
info_y = 1000
if subtitle:
    title_bottom = title_y + (bbox[3] - bbox[1])
    sub_font, sub_bbox = common.fit_text_font(draw, subtitle.upper(), max_width=1760, start_size=45, min_size=10, step=5)
    sx = (W - (sub_bbox[2] - sub_bbox[0])) // 2
    draw.text((sx, title_bottom + 5), subtitle.upper(), fill=common.RED, font=sub_font)
    info_y = title_bottom + 5 + (sub_bbox[3] - sub_bbox[1]) + 15

# Author name (left) and year-month (right)
info_font = common.load_font(40)
draw.text((80, info_y), author_name, fill=common.DARK, font=info_font)
year_month = f"{year} - {month}" if month else year
ym_bbox = draw.textbbox((0, 0), year_month, font=info_font)
draw.text((1840 - (ym_bbox[2] - ym_bbox[0]), info_y), year_month, fill=common.DARK, font=info_font)

# Save image to temp file
tmp_img = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
img.convert("RGB").save(tmp_img.name, "JPEG", quality=95)
tmp_img.close()

# Download MP3 from S3
tmp_mp3 = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
encoded_url = urllib.parse.quote(mp3_url, safe=":/?=&")
req = urllib.request.Request(encoded_url, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req) as resp:
    shutil.copyfileobj(resp, tmp_mp3)
tmp_mp3.close()

# --- Subtitle generation ---
ts_path = ts_files[0] if ts_files else None
segments = subtitles.load_segments(ts_path) if ts_path else []
srt_content = subtitles.timestamps_to_srt(segments) if segments else ""

# Write sidecar .srt file if we have subtitles
srt_path = None
if srt_content:
    srt_path = str(Path(output).with_suffix(".srt"))
    Path(srt_path).write_text(srt_content, encoding="utf-8")
    print(f"📝 {srt_path}")

# Combine with ffmpeg
try:
    if srt_path and args.burn:
        # Burn subtitles into video frames (no -tune stillimage, add -r 10)
        # Escape path for subtitles filter (colons and backslashes)
        escaped_srt = srt_path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
        vf_filter = (
            f"subtitles='{escaped_srt}':force_style='"
            "FontName=Arial,FontSize=20,PrimaryColour=&H00FFFFFF&,"
            "OutlineColour=&H80000000&,BorderStyle=3,Alignment=2,MarginV=60'"
        )
        subprocess.run([
            "ffmpeg", "-y",
            "-loop", "1", "-i", tmp_img.name,
            "-i", tmp_mp3.name,
            "-vf", vf_filter,
            "-r", "10",
            "-c:v", "libx264",
            "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-shortest",
            output,
        ], check=True)
    elif srt_path and not args.burn:
        # Soft subtitle track (default when subtitles exist)
        subprocess.run([
            "ffmpeg", "-y",
            "-loop", "1", "-i", tmp_img.name,
            "-i", tmp_mp3.name,
            "-i", srt_path,
            "-c:v", "libx264", "-tune", "stillimage",
            "-c:a", "aac", "-b:a", "192k",
            "-c:s", "mov_text", "-metadata:s:s:0", "language=por",
            "-pix_fmt", "yuv420p",
            "-shortest",
            output,
        ], check=True)
    else:
        # No subtitles — original behavior
        subprocess.run([
            "ffmpeg", "-y",
            "-loop", "1", "-i", tmp_img.name,
            "-i", tmp_mp3.name,
            "-c:v", "libx264", "-tune", "stillimage",
            "-c:a", "aac", "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-shortest",
            output,
        ], check=True)

    print(f"✅ {output}")
finally:
    # Cleanup
    Path(tmp_img.name).unlink(missing_ok=True)
    Path(tmp_mp3.name).unlink(missing_ok=True)
