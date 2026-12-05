#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
📱 홈 화면 아이콘(PWA) 만들기 — app/src/main/assets/www/icons/*.png

    python3 tools/make_icons.py

아이패드·아이폰 홈 화면과 크롬 설치 배너가 쓰는 아이콘을 앱 안의 글꼴(주아체)로 그린다.
  icon-180.png           아이패드·아이폰 apple-touch-icon
  icon-192.png           안드로이드·크롬 192
  icon-512.png           크롬 설치·스플래시 512
  icon-512-maskable.png  가장자리를 잘라도 되는 maskable 판(안쪽 80% 안전 영역)
"""
import pathlib

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
WWW = ROOT / "app" / "src" / "main" / "assets" / "www"
OUT = WWW / "icons"
FONT = WWW / "fonts" / "BMJUA_ttf.ttf"

PAPER = (251, 246, 236, 255)      # --paper  #FBF6EC
CARD = (255, 253, 248, 255)       # --card   #FFFDF8
INK = (47, 42, 35, 255)           # --ink    #2F2A23
ACCENT = (185, 107, 69, 255)      # --accent #B96B45
LINE = (228, 217, 196, 255)       # --line   #E4D9C4


def draw_icon(size, maskable=False):
    """종이 다이어리 한 장 — 왼쪽 철(스프링)과 '누' 한 글자."""
    ss = 4                                    # 4배로 그려 줄여서 가장자리를 부드럽게
    W = size * ss
    im = Image.new("RGBA", (W, W), PAPER)
    d = ImageDraw.Draw(im)

    pad = int(W * (0.19 if maskable else 0.10))     # maskable 은 잘리는 가장자리를 피해 안쪽에
    card = [pad, pad, W - pad, W - pad]
    r = int((card[2] - card[0]) * 0.14)
    d.rounded_rectangle(card, radius=r, fill=CARD, outline=LINE, width=max(2, int(W * 0.009)))

    # 왼쪽 철 — 세로선 두 줄
    x1 = card[0] + int((card[2] - card[0]) * 0.13)
    x2 = x1 + int(W * 0.022)
    top = card[1] + int((card[3] - card[1]) * 0.12)
    bot = card[3] - int((card[3] - card[1]) * 0.12)
    d.line([(x1, top), (x1, bot)], fill=ACCENT, width=max(3, int(W * 0.013)))
    d.line([(x2, top), (x2, bot)], fill=LINE, width=max(2, int(W * 0.008)))

    # '누' — 카드 가운데(철 오른쪽)
    fs = int((card[3] - card[1]) * 0.56)
    try:
        font = ImageFont.truetype(str(FONT), fs)
    except Exception:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), "누", font=font)
    cw, ch = box[2] - box[0], box[3] - box[1]
    cx = (x2 + card[2]) / 2 - cw / 2 - box[0]
    cy = (card[1] + card[3]) / 2 - ch / 2 - box[1]
    d.text((cx, cy), "누", font=font, fill=INK)

    # 작은 점 세 개 — 하루 기록 줄
    dot_r = max(2, int(W * 0.016))
    dy = card[3] - int((card[3] - card[1]) * 0.16)
    dx0 = x2 + int((card[2] - x2) * 0.30)
    for i in range(3):
        dx = dx0 + i * int(W * 0.085)
        d.ellipse([dx - dot_r, dy - dot_r, dx + dot_r, dy + dot_r], fill=ACCENT if i == 0 else LINE)

    return im.resize((size, size), Image.LANCZOS).convert("RGB")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    for size, maskable in [(180, False), (192, False), (512, False), (512, True)]:
        name = "icon-%d%s.png" % (size, "-maskable" if maskable else "")
        path = OUT / name
        draw_icon(size, maskable).save(path, "PNG", optimize=True)
        made.append((name, path.stat().st_size))
    for name, sz in made:
        print("  ✓ icons/%s (%.1f KB)" % (name, sz / 1024))
    print("아이콘 %d개 → %s" % (len(made), OUT))


if __name__ == "__main__":
    main()
