import os
import sys

# Ensure tools/ directory is importable when run as a script
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pathlib import Path
from PIL import Image, ImageDraw

import common

SCRIPT_DIR = Path(__file__).parent

# --- Argument parsing ---
parser = common.build_common_argparser(description="Generate Instagram post image")
args = parser.parse_args()

episode_path = Path(args.episode).resolve()

# Resolve output filename
if args.output:
    output = args.output
else:
    output = f"instagram_{episode_path.name}.jpg"

# Resolve template
if args.template:
    template_path = args.template
else:
    suffix = "_light" if args.theme == "light" else ""
    template_path = str(SCRIPT_DIR / "templates" / f"post_instagram_back{suffix}.jpeg")

# --- Metadata resolution ---
meta = common.resolve_episode(episode_path)
author_name = meta["author_name"]
photo_url = meta["photo_url"]
title = meta["title"]
year = meta["year"]
month = meta["month"]
subtitle = meta["subtitle"]

# Download author photo
photo_img = common.download_image(photo_url)

# --- Image generation (1600x1600 JPEG, unchanged rendering logic) ---

# Open template and paint yellow bar
img = Image.open(template_path).convert("RGBA")
draw = ImageDraw.Draw(img)
draw.rectangle([0, 1253, 1600, 1600], fill=common.YELLOW)

# Composite author photo as circle with gold border
cx, cy = 806, 672
inner_r, outer_r = 443, 458
draw = common.paste_circle_photo(img, photo_img, cx, cy, inner_r, outer_r,
                                  border_color=common.GOLD, border_width=15)

# Auto-fit title in yellow bar
title_upper = title.upper()
font, bbox = common.fit_text_font(draw, title_upper, max_width=1440, start_size=130, min_size=10, step=5)
tx = (1600 - (bbox[2] - bbox[0])) // 2
title_y = 1280
draw.text((tx, title_y), title_upper, fill=common.RED, font=font)

# Subtitle line for book chapters
info_y = 1460
if subtitle:
    title_bottom = title_y + (bbox[3] - bbox[1])
    sub_font, sub_bbox = common.fit_text_font(draw, subtitle.upper(), max_width=1440, start_size=55, min_size=10, step=5)
    sx = (1600 - (sub_bbox[2] - sub_bbox[0])) // 2
    draw.text((sx, title_bottom + 5), subtitle.upper(), fill=common.RED, font=sub_font)
    info_y = title_bottom + 5 + (sub_bbox[3] - sub_bbox[1]) + 15

# Author name (left) and year-month (right)
info_font = common.load_font(50)
draw.text((80, info_y), author_name, fill=common.DARK, font=info_font)
year_month = f"{year} - {month}" if month else year
ym_bbox = draw.textbbox((0, 0), year_month, font=info_font)
draw.text((1520 - (ym_bbox[2] - ym_bbox[0]), info_y), year_month, fill=common.DARK, font=info_font)

# Save
img.convert("RGB").save(output, "JPEG", quality=95)
print(f"✅ {output}")
