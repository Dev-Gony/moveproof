#!/usr/bin/env python3
"""Generate the synthetic demo walkthrough videos.

These are clearly labelled illustrations ("SYNTHETIC DEMO FOOTAGE") that stand
in for two phone walkthrough recordings of the fictional demo unit. Each shot
lasts 6 seconds and carries the room, item and evidence timestamp, so frame
sampling and the offline demo pipeline can be exercised without real footage.

Usage: python3 scripts/make_sample_media.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "sample_data" / "demo_case.json"
OUT_DIR = ROOT / "sample_data" / "videos"

W, H = 1280, 720
SHOT_SEC = 6
FPS = 12

FONT_REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

INK = (22, 35, 58)
PAPER = (247, 243, 236)
AMBER = (201, 122, 31)

STATE_COLORS = {
    "good": (46, 125, 50),
    "minor_wear": (74, 93, 143),
    "defect": (14, 124, 134),
    "damaged": (180, 67, 46),
    "missing": (107, 114, 128),
}


def font(size: int, bold: bool = False):
    try:
        return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)
    except OSError:
        return ImageFont.load_default()


def rounded(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


# --------------------------------------------------------------------------
# item illustrations
# --------------------------------------------------------------------------
def draw_floor(d, obs):
    d.rectangle([90, 300, 1190, 590], fill=(200, 155, 99), outline=(120, 86, 48), width=4)
    for i in range(1, 8):
        y = 300 + i * 36
        d.line([90, y, 1190, y], fill=(176, 132, 80), width=3)
    for i in range(0, 12):
        x = 90 + i * 100 + (0 if i % 2 == 0 else 40)
        d.line([x, 300, x, 590], fill=(182, 138, 86), width=2)
    if obs["state"] == "minor_wear":
        for off in (0, 26, 55):
            d.line([380 + off, 470 + off // 2, 470 + off, 478 + off // 2], fill=(236, 214, 188), width=4)
    if obs["state"] == "damaged":
        for off in (0, 26, 55):
            d.line([380 + off, 470 + off // 2, 470 + off, 478 + off // 2], fill=(236, 214, 188), width=4)
        d.line([640, 500, 900, 520], fill=(72, 44, 20), width=16)
        d.line([690, 512, 760, 500], fill=(60, 36, 14), width=8)
        d.line([820, 522, 870, 530], fill=(60, 36, 14), width=8)
        d.text((640, 540), "new gouge (~40 cm)", fill=(90, 24, 12), font=font(24, True))


def draw_wall(d, obs):
    d.rectangle([90, 150, 1190, 590], fill=(232, 220, 200), outline=(170, 156, 132), width=4)
    d.rectangle([90, 560, 1190, 590], fill=(150, 128, 100))
    if obs["state"] == "defect":
        d.ellipse([250, 330, 520, 560], fill=(150, 112, 78), outline=(104, 74, 48), width=5)
        for cx, cy, r in ((300, 380, 18), (360, 340, 14), (430, 390, 20), (470, 460, 15), (330, 480, 12)):
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(112, 80, 52), outline=(80, 54, 30), width=3)
        d.text((560, 400), "damp patch (~30 cm) · bubbling paint", fill=(70, 44, 24), font=font(24, True))
    else:
        d.text((560, 400), "wall surface clean", fill=(90, 100, 110), font=font(24))


def draw_countertop(d, obs):
    d.rectangle([120, 220, 1160, 590], fill=(214, 206, 192), outline=(140, 130, 116), width=4)
    for x in (120, 480, 830):
        d.line([x, 340, x, 590], fill=(150, 140, 126), width=4)
    d.rectangle([100, 280, 1180, 342], fill=(170, 142, 108), outline=(110, 86, 60), width=4)
    d.rectangle([820, 286, 1080, 336], fill=(120, 140, 150), outline=(70, 86, 96), width=4)
    d.line([940, 286, 940, 250, 990, 250], fill=(60, 72, 80), width=8)
    if obs["state"] == "defect":
        d.polygon([(560, 342), (610, 342), (600, 370), (570, 362)], fill=(60, 50, 42))
        d.text((470, 380), "chip (~12 cm) on front edge", fill=(90, 44, 20), font=font(24, True))


def draw_oven(d, obs):
    d.rectangle([390, 160, 890, 590], fill=(58, 60, 66), outline=(28, 30, 34), width=5)
    d.rectangle([430, 210, 850, 250], fill=(180, 184, 190))
    d.rectangle([450, 290, 830, 540], fill=(96, 106, 116), outline=(200, 204, 210), width=5)
    d.ellipse([560, 350, 720, 480], fill=(128, 142, 156))
    if obs["state"] == "minor_wear":
        d.line([520, 330, 690, 380], fill=(226, 232, 240), width=4)
        d.text((900, 380), "fine scratch on glass", fill=(230, 232, 236), font=font(22, True))


def draw_ceiling(d, obs):
    d.rectangle([90, 140, 1190, 400], fill=(222, 228, 226), outline=(150, 158, 156), width=4)
    d.rectangle([90, 400, 1190, 590], fill=(196, 218, 216), outline=(140, 160, 158), width=4)
    for x in range(150, 1190, 90):
        d.line([x, 400, x, 590], fill=(214, 232, 230), width=3)
    d.line([760, 200, 760, 330], fill=(110, 116, 120), width=10)
    d.ellipse([720, 330, 800, 360], fill=(150, 158, 162))
    if obs["state"] == "defect":
        for cx, cy, r in ((470, 230, 46), (540, 250, 36), (420, 268, 30), (510, 210, 26)):
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(78, 82, 50), outline=(52, 56, 34), width=4)
        d.text((600, 280), "mold patch (~20 cm)", fill=(58, 54, 30), font=font(24, True))


def draw_bathtub(d, obs):
    d.rectangle([90, 150, 1190, 590], fill=(214, 228, 226), outline=(150, 168, 166), width=4)
    rounded(d, [230, 330, 1050, 590], 60, fill=(246, 245, 240), outline=(150, 156, 160), width=5)
    rounded(d, [300, 370, 980, 540], 40, fill=(220, 232, 238), outline=(170, 178, 184), width=3)
    d.rectangle([1010, 200, 1040, 330], fill=(160, 168, 174))
    d.line([1025, 200, 1025, 180, 1090, 180], fill=(120, 128, 134), width=10)
    if obs["state"] == "defect":
        d.ellipse([560, 322, 620, 350], fill=(96, 92, 86))
        d.text((650, 300), "small enamel chip on rim", fill=(90, 44, 20), font=font(24, True))


def draw_closet(d, obs):
    d.rectangle([160, 130, 1120, 590], fill=(214, 196, 168), outline=(130, 112, 86), width=5)
    d.rectangle([180, 150, 636, 580], fill=(201, 177, 142), outline=(120, 98, 70), width=4)
    d.rectangle([644, 150, 1100, 580], fill=(196, 172, 138), outline=(120, 98, 70), width=4)
    d.rectangle([160, 112, 1120, 132], fill=(96, 98, 104))
    for x in (420, 850):
        d.ellipse([x, 119, x + 16, 135], fill=(60, 62, 68))
    d.rectangle([606, 340, 622, 420], fill=(110, 92, 66))
    d.rectangle([658, 340, 674, 420], fill=(110, 92, 66))
    if obs["state"] == "minor_wear":
        for i in range(3):
            d.arc([420 - 40 - i * 22, 90 - i * 14, 420 + 40, 140 + i * 14], 250, 290, fill=AMBER, width=5)
        d.text((700, 420), "roller squeak", fill=(120, 80, 24), font=font(24, True))
    if obs.get("severity", 0) >= 2:
        d.ellipse([840, 108, 876, 140], fill=None, outline=(180, 67, 46), width=5)
        d.text((700, 470), "loose track screw", fill=(150, 46, 30), font=font(24, True))


def draw_trim(d, obs):
    d.rectangle([90, 150, 1190, 590], fill=(236, 230, 218), outline=(170, 160, 146), width=4)
    d.rectangle([470, 150, 560, 590], fill=(228, 222, 208), outline=(150, 140, 124), width=4)
    d.rectangle([560, 150, 820, 590], fill=(146, 120, 92), outline=(100, 80, 58), width=4)
    d.ellipse([850, 420, 880, 446], fill=(200, 204, 210))
    if obs["state"] == "defect":
        d.polygon([(470, 430), (500, 444), (470, 458)], fill=(96, 72, 48))
        d.text((560, 480), "dent on left trim", fill=(90, 44, 20), font=font(24, True))


def draw_mirror(d, obs):
    d.rectangle([90, 150, 1190, 590], fill=(214, 228, 228), outline=(150, 168, 168), width=4)
    rounded(d, [380, 150, 900, 500], 22, fill=(196, 214, 226), outline=(110, 120, 132), width=8)
    d.line([420, 200, 560, 200], fill=(240, 248, 252), width=10)
    d.line([440, 232, 520, 232], fill=(240, 248, 252), width=6)
    rounded(d, [360, 470, 920, 590], 18, fill=(240, 238, 232), outline=(150, 156, 160), width=4)
    if obs["state"] == "damaged":
        base = (820, 470)
        for ang, ln in ((200, 190), (230, 150), (255, 180), (170, 120)):
            ex = base[0] + ln * math.cos(math.radians(ang))
            ey = base[1] + ln * math.sin(math.radians(ang))
            d.line([base[0], base[1], ex, ey], fill=(44, 52, 62), width=6)
            mx, my = (base[0] + ex) / 2, (base[1] + ey) / 2
            d.line([mx, my, mx + 24, my - 26], fill=(44, 52, 62), width=4)
        d.text((470, 510), "crack from lower-right corner", fill=(150, 46, 30), font=font(24, True))
    else:
        d.text((520, 510), "mirror intact", fill=(46, 110, 70), font=font(24, True))


def draw_sill(d, obs):
    d.rectangle([90, 150, 1190, 590], fill=(228, 222, 210), outline=(160, 150, 136), width=4)
    d.rectangle([260, 170, 1020, 440], fill=(178, 210, 234), outline=(240, 240, 236), width=14)
    d.line([640, 170, 640, 440], fill=(240, 240, 236), width=12)
    d.rectangle([220, 440, 1060, 500], fill=(232, 226, 214), outline=(150, 140, 124), width=4)
    d.rectangle([90, 500, 1190, 590], fill=(214, 198, 172))
    if obs["state"] == "defect":
        pts = [(520, 448), (546, 462), (566, 452), (590, 474), (620, 466)]
        d.line(pts, fill=(70, 60, 50), width=4)
        d.text((640, 520), "hairline crack in sill grout", fill=(90, 44, 20), font=font(24, True))


DRAWERS = [
    ("floor", draw_floor),
    ("ceiling", draw_ceiling),
    ("countertop", draw_countertop),
    ("oven", draw_oven),
    ("bathtub", draw_bathtub),
    ("closet", draw_closet),
    ("trim", draw_trim),
    ("frame", draw_trim),
    ("mirror", draw_mirror),
    ("sill", draw_sill),
    ("window", draw_sill),
    ("wall", draw_wall),
]


def pick_drawer(item: str):
    low = item.lower()
    for key, fn in DRAWERS:
        if key in low:
            return fn
    return draw_wall


def render_shot(obs: dict, phase: str, address: str, date_str: str) -> Image.Image:
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)

    # top band
    band = (26, 76, 60) if phase == "move_in" else (122, 52, 36)
    d.rectangle([0, 0, W, 64], fill=band)
    title = f"{'MOVE-IN' if phase == 'move_in' else 'MOVE-OUT'} WALKTHROUGH  ·  {address}  ·  {date_str}"
    d.text((24, 18), title, fill=(246, 246, 240), font=font(22, True))
    d.text((1060, 18), "SYNTHETIC DEMO", fill=(255, 214, 120), font=font(20, True))

    # illustration area
    pick_drawer(obs["item"])(d, obs)

    # bottom band
    d.rectangle([0, 604, W, H], fill=INK)
    area_item = f"{obs['area'].upper()}  —  {obs['item'].upper()}"
    d.text((24, 618), area_item, fill=(246, 243, 234), font=font(28, True))
    state = obs["state"]
    pill = f"{state.upper()}  ·  severity {obs['severity']}"
    sc = STATE_COLORS.get(state, (107, 114, 128))
    tw = d.textlength(pill, font=font(20, True))
    rounded(d, [24, 660, 24 + tw + 28, 696], 16, fill=sc)
    d.text((38, 666), pill, fill=(255, 255, 255), font=font(20, True))
    ts = float(obs["target_ts"])
    ts_label = f"t={int(ts // 60):02d}:{ts - 60 * int(ts // 60):04.1f}"
    d.text((W - 250, 640), ts_label, fill=(255, 214, 120), font=font(30, True))
    d.text((W - 250, 678), "evidence frame", fill=(190, 198, 210), font=font(18))
    return img


def make_video(phase: str, fx: dict, out_path: Path) -> None:
    obs_list = fx["mock_observations"][phase]
    date_str = fx["dates"][phase]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    vw = cv2.VideoWriter(str(out_path), fourcc, FPS, (W, H))
    if not vw.isOpened():
        raise SystemExit("cv2.VideoWriter could not open the output file")
    frames_per_shot = SHOT_SEC * FPS
    for obs in obs_list:
        img = render_shot(obs, phase, fx["address"], date_str)
        arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
        for _ in range(frames_per_shot):
            vw.write(arr)
    vw.release()


def main() -> None:
    fx = json.loads(FIXTURE.read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for phase in ("move_in", "move_out"):
        name = fx["videos"][phase]
        out = OUT_DIR / name
        make_video(phase, fx, out)
        cap = cv2.VideoCapture(str(out))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        cap.release()
        print(f"{out.name}: {out.stat().st_size:,} bytes · {n} frames @ {fps:.0f} fps = {n / fps:.1f}s")


if __name__ == "__main__":
    main()
