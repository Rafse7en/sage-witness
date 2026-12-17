#!/usr/bin/env python3
"""Render the split-screen animated GIF (demo_split.gif) comparing
Standard Agent Memory vs Sage Witness on the nexus-01 -> nexus-02 scenario.

Requires Pillow (PIL) + DejaVu fonts (bundled with matplotlib or system).
Run: python demo/render_split_gif.py
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT_GIF = ROOT / "demo_split.gif"

W, H = 1200, 740
BG = (10, 13, 16)
PANE_BG = (16, 21, 26)
BORDER = (46, 55, 66)
TEAL = (43, 179, 163)
TEAL_BG = (16, 44, 42)
RED = (232, 93, 93)
RED_BG = (52, 20, 24)
AMBER = (234, 179, 64)
AMBER_BG = (48, 37, 16)
WHITE = (238, 242, 246)
MUTED = (138, 150, 164)
DIM = (92, 104, 118)


def _find_font(candidates: List[str], size: int) -> ImageFont.FreeTypeFont:
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    try:
        import matplotlib.font_manager as fm
        for name in ("DejaVu Sans Mono", "DejaVu Sans"):
            found = fm.findfont(name)
            if Path(found).exists():
                return ImageFont.truetype(found, size)
    except Exception:
        pass
    return ImageFont.load_default()


def _load_fonts():
    import matplotlib.font_manager as fm
    sans = fm.findfont("DejaVu Sans")
    sans_b = fm.findfont("DejaVu Sans:bold")
    mono = fm.findfont("DejaVu Sans Mono")
    mono_b = fm.findfont("DejaVu Sans Mono:bold")
    return {
        "eyebrow": ImageFont.truetype(sans_b, 18),
        "title": ImageFont.truetype(sans_b, 26),
        "sub": ImageFont.truetype(sans, 16),
        "pane_hdr": ImageFont.truetype(sans_b, 19),
        "badge": ImageFont.truetype(sans_b, 14),
        "mono": ImageFont.truetype(mono, 15),
        "mono_b": ImageFont.truetype(mono_b, 15),
        "banner": ImageFont.truetype(sans_b, 17),
        "footer": ImageFont.truetype(sans_b, 16),
    }


def _rounded_box(draw: ImageDraw.ImageDraw, xy: Tuple[int, int, int, int],
                 fill, outline=None, radius: int = 12, width: int = 1) -> None:
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline,
                           width=width)


def _draw_lines(draw: ImageDraw.ImageDraw, x: int, y: int,
                lines: List[Tuple[str, Tuple[int, int, int], bool]],
                fonts, line_h: int = 21) -> int:
    cy = y
    for text, color, bold in lines:
        if not text:
            cy += 10
            continue
        font = fonts["mono_b"] if bold else fonts["mono"]
        draw.text((x, cy), text, font=font, fill=color)
        cy += line_h
    return cy


def render_frame(
    fonts,
    *,
    phase_label: str,
    left_lines: List[Tuple[str, Tuple[int, int, int], bool]],
    right_lines: List[Tuple[str, Tuple[int, int, int], bool]],
    banner_text: Optional[str] = None,
    left_alert: Optional[Tuple[str, str]] = None,
    right_alert: Optional[Tuple[str, str]] = None,
    highlight_footer: bool = False,
) -> Image.Image:
    im = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(im)

    # Header
    draw.text((40, 24), "SAGE WITNESS", font=fonts["eyebrow"], fill=TEAL)
    # Phase pill on top right
    pbb = fonts["badge"].getbbox(phase_label)
    pw = (pbb[2] - pbb[0]) + 28
    _rounded_box(draw, (W - 40 - pw, 22, W - 40, 50), fill=PANE_BG,
                 outline=BORDER, radius=14)
    draw.text((W - 40 - pw + 14, 28), phase_label, font=fonts["badge"],
              fill=AMBER)

    draw.text((40, 52),
              "Memory that carries its own doubt does not confidently lie to you.",
              font=fonts["title"], fill=WHITE)

    # Two terminal panes
    pane_top = 104
    pane_bottom = 656
    gap = 24
    pane_w = (W - 80 - gap) // 2
    left_x0, left_x1 = 40, 40 + pane_w
    right_x0, right_x1 = left_x1 + gap, W - 40

    # Left pane (Standard Agent Memory)
    _rounded_box(draw, (left_x0, pane_top, left_x1, pane_bottom),
                 fill=PANE_BG, outline=BORDER, radius=14)
    draw.line([(left_x0 + 1, pane_top + 48), (left_x1 - 1, pane_top + 48)],
              fill=BORDER, width=1)
    draw.ellipse((left_x0 + 18, pane_top + 18, left_x0 + 30, pane_top + 30),
                 fill=RED)
    draw.text((left_x0 + 40, pane_top + 13), "Standard Agent Memory",
              font=fonts["pane_hdr"], fill=WHITE)
    draw.text((left_x1 - 122, pane_top + 16), "no receipts",
              font=fonts["badge"], fill=DIM)

    # Right pane (Sage Witness)
    _rounded_box(draw, (right_x0, pane_top, right_x1, pane_bottom),
                 fill=PANE_BG, outline=TEAL, radius=14, width=2)
    draw.line([(right_x0 + 1, pane_top + 48), (right_x1 - 1, pane_top + 48)],
              fill=BORDER, width=1)
    draw.ellipse((right_x0 + 18, pane_top + 18, right_x0 + 30, pane_top + 30),
                 fill=TEAL)
    draw.text((right_x0 + 40, pane_top + 13), "Sage Witness",
              font=fonts["pane_hdr"], fill=TEAL)
    draw.text((right_x1 - 144, pane_top + 16), "verified + decay",
              font=fonts["badge"], fill=TEAL)

    content_y = pane_top + 66
    _draw_lines(draw, left_x0 + 20, content_y, left_lines, fonts)
    _draw_lines(draw, right_x0 + 20, content_y, right_lines, fonts)

    # Outcome banners inside panes
    if left_alert is not None:
        title, detail = left_alert
        box = (left_x0 + 18, pane_bottom - 88, left_x1 - 18, pane_bottom - 18)
        _rounded_box(draw, box, fill=RED_BG, outline=RED, radius=10, width=2)
        draw.text((box[0] + 16, box[1] + 12), title, font=fonts["pane_hdr"],
                  fill=RED)
        draw.text((box[0] + 16, box[1] + 40), detail, font=fonts["mono"],
                  fill=WHITE)

    if right_alert is not None:
        title, detail = right_alert
        box = (right_x0 + 18, pane_bottom - 88, right_x1 - 18, pane_bottom - 18)
        _rounded_box(draw, box, fill=TEAL_BG, outline=TEAL, radius=10, width=2)
        draw.text((box[0] + 16, box[1] + 12), title, font=fonts["pane_hdr"],
                  fill=TEAL)
        draw.text((box[0] + 16, box[1] + 40), detail, font=fonts["mono"],
                  fill=WHITE)

    # Optional centered time-jump banner
    if banner_text:
        bbb = fonts["banner"].getbbox(banner_text)
        bw = (bbb[2] - bbb[0]) + 48
        bx0 = (W - bw) // 2
        by0 = pane_top + 236
        _rounded_box(draw, (bx0, by0, bx0 + bw, by0 + 48),
                     fill=AMBER_BG, outline=AMBER, radius=10, width=2)
        draw.text((bx0 + 24, by0 + 13), banner_text, font=fonts["banner"],
                  fill=AMBER)

    # Footer bar
    footer_y = 674
    f_fill = TEAL_BG if highlight_footer else PANE_BG
    f_out = TEAL if highlight_footer else BORDER
    _rounded_box(draw, (40, footer_y, W - 40, H - 20),
                 fill=f_fill, outline=f_out, radius=10)
    footer_txt = (
        "0 embeddings  ·  0 vector DBs  ·  Python stdlib only  ·  "
        "71.8% fewer tokens  ·  uvx sage-witness-mcp"
    )
    fbb = fonts["footer"].getbbox(footer_txt)
    fw = fbb[2] - fbb[0]
    draw.text(((W - fw) // 2, footer_y + 12), footer_txt,
              font=fonts["footer"], fill=WHITE if highlight_footer else MUTED)

    return im


def build_gif() -> List[Tuple[Image.Image, int]]:
    fonts = _load_fonts()

    s1_left = [
        ("# Session 1: agent learns deploy target", DIM, False),
        ('> store("The deploy target is nexus-01")', WHITE, False),
        ("  saved: \"The deploy target is nexus-01\"", MUTED, False),
    ]
    s1_right = [
        ("# Session 1: stamped with source & confidence", DIM, False),
        ('> remember("The deploy target is nexus-01",', WHITE, False),
        ('           source="runbook v1", conf=0.90)', WHITE, False),
        ("  id: 18f530d6  status: ACTIVE  conf: 0.90", TEAL, True),
    ]

    s2_left = s1_left + [
        ("", DIM, False),
        ("# 45 days later: runbook v2 migrates prod", DIM, False),
        ("  old chunk stays in store with no conflict", MUTED, False),
        ("  no age decay · no contradiction link", MUTED, False),
    ]
    s2_right = s1_right + [
        ("", DIM, False),
        ("# 45 days later: runbook v2 arrives", DIM, False),
        ('> contradict("Deploy target is nexus-02",', WHITE, False),
        ('             source="runbook v2", conf=0.95)', WHITE, False),
        ("  old 18f530d6 -> CONTRADICTED (kept!)", AMBER, True),
        ("  new 9a4c21e0 -> ACTIVE (linked 2-way)", TEAL, True),
    ]

    s3_left = s2_left + [
        ("", DIM, False),
        ("# Session 2 (cold start): deploy to prod", DIM, False),
        ('> recall("deploy target")', WHITE, True),
        ('  -> "The deploy target is nexus-01"', RED, True),
    ]
    s3_right = s2_right + [
        ("", DIM, False),
        ("# Session 2 (cold start): verify before acting", DIM, False),
        ('> verify("18f530d6")', WHITE, True),
        ("  status: CONTRADICTED  is_still_true: False", AMBER, True),
        ("  conf:   0.90 -> 0.3182  (45d decay)", AMBER, False),
        ('  new:    "Deploy target is nexus-02" [v2]', TEAL, True),
    ]

    s4_left = s3_left + [
        ("", DIM, False),
        ("$ deploy --target nexus-01", RED, True),
    ]
    s4_right = s3_right + [
        ("", DIM, False),
        ("$ deploy --target nexus-02", TEAL, True),
    ]

    frames: List[Tuple[Image.Image, int]] = [
        (render_frame(fonts, phase_label="SESSION 1 · NOV 1",
                      left_lines=s1_left, right_lines=s1_right), 2200),
        (render_frame(fonts, phase_label="45 DAYS LATER · DEC 16",
                      left_lines=s1_left, right_lines=s1_right,
                      banner_text="45 DAYS PASS  ·  INFRA MIGRATES PROD TO nexus-02"), 1800),
        (render_frame(fonts, phase_label="WORLD CHANGES · DEC 16",
                      left_lines=s2_left, right_lines=s2_right), 2400),
        (render_frame(fonts, phase_label="SESSION 2 · COLD START",
                      left_lines=s3_left, right_lines=s3_right), 2600),
        (render_frame(
            fonts, phase_label="DEPLOYMENT OUTCOME",
            left_lines=s4_left, right_lines=s4_right,
            left_alert=("PROD INCIDENT", "Confidently deployed to dead server nexus-01"),
            right_alert=("SAFE DEPLOY", "Verified nexus-02 with runbook v2 receipts"),
            highlight_footer=True,
        ), 4200),
    ]
    return frames


def main() -> int:
    frames = build_gif()
    imgs = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
            for f, _ in frames]
    durations = [d for _, d in frames]
    imgs[0].save(
        OUT_GIF,
        save_all=True,
        append_images=imgs[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    print("Wrote {} ({:,} bytes, {} frames)".format(
        OUT_GIF, OUT_GIF.stat().st_size, len(frames)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
