"""Deterministic brand graphics for desktop executables and Inno Setup wizard.

Renders J-hub's J mark using fast Pillow primitives only (no SVG
or Cairo runtime), including multi-DPI wizard bitmaps for 100%-200% displays.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SMALL_SIZES = ((100, 58), (150, 97), (200, 124))
BANNER_SIZES = ((100, 164, 314), (150, 246, 471), (200, 328, 628))
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def render_brand_icon(size: int = 256, *, dark: bool = False):
    """Rasterize the same 32-unit J and mint bar as frontend/j-hub.svg."""
    from PIL import Image, ImageDraw

    edge = max(256, size * 2)
    scale = edge / 32
    icon = Image.new("RGBA", (edge, edge))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((0, 0, edge - 1, edge - 1), radius=round(9 * scale), fill="#3859ed")
    points = [(17.8, 6.7), (23.3, 6.7), (21.3, 18.4)]

    def curve(p1, p2, p3):
        p0 = points[-1]
        for i in range(1, 33):
            t = i / 32
            points.append(tuple((1-t)**3*a + 3*(1-t)**2*t*b + 3*(1-t)*t*t*c + t**3*d
                                for a, b, c, d in zip(p0, p1, p2, p3)))

    curve((20.5, 23), (17.7, 25.6), (13.2, 25.6))
    curve((10, 25.6), (7.6, 24.2), (6.1, 21.8))
    points.append((10.2, 18.8))
    curve((11, 20.1), (11.9, 20.7), (13.3, 20.7))
    curve((14.8, 20.7), (15.8, 19.8), (16.1, 17.9))
    draw.polygon([(x*scale, y*scale) for x, y in points], fill="white")
    bar = [(9, 6.7), (14.7, 6.7), (13.8, 11.8), (8.1, 11.8)]
    draw.polygon([(x*scale, y*scale) for x, y in bar], fill="#92f4d5")
    return icon.resize((size, size), Image.Resampling.LANCZOS)


def render_wizard_small_bmp(size: int):
    """Render a square RGB header mark on white (#ffffff) for Inno's modern header."""
    from PIL import Image

    base = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    icon_size = max(24, int(round(size * 0.86)))
    icon = render_brand_icon(icon_size, dark=False)
    offset = (size - icon_size) // 2
    base.alpha_composite(icon, (offset, offset))
    return base.convert("RGB")


def render_wizard_banner_bmp(width: int, height: int):
    """Render the vertical Welcome/Finished sidebar artwork for Inno Setup."""
    from PIL import Image, ImageDraw

    ss = 2
    w, h = width * ss, height * ss
    # Smooth ambient backdrop computed on a compact grid and bilinearly upsampled.
    gw, gh = 64, 128
    backdrop = Image.new("RGBA", (gw, gh))
    px = backdrop.load()
    top_bg = (19, 26, 42)
    bot_bg = (10, 13, 22)
    for y in range(gh):
        ny = y / (gh - 1)
        base_c = _lerp_color(top_bg, bot_bg, ny)
        for x in range(gw):
            nx = x / (gw - 1)
            d_cyan = math.hypot(nx - 0.22, (ny - 0.22) * 1.35)
            d_rose = math.hypot(nx - 0.82, (ny - 0.78) * 1.35)
            glow_c = max(0.0, 1.0 - d_cyan / 0.72) ** 2 * 0.16
            glow_r = max(0.0, 1.0 - d_rose / 0.72) ** 2 * 0.14
            px[x, y] = (
                min(255, int(base_c[0] + 37 * glow_c + 115 * glow_r)),
                min(255, int(base_c[1] + 244 * glow_c + 93 * glow_r)),
                min(255, int(base_c[2] + 238 * glow_c + 246 * glow_r)),
                255,
            )
    canvas = backdrop.resize((w, h), Image.Resampling.BILINEAR)

    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    cx, cy = w * 0.5, h * 0.39
    for factor, alpha in ((0.44, 24), (0.60, 16), (0.76, 10)):
        orbit_r = w * factor
        draw.ellipse(
            (cx - orbit_r, cy - orbit_r, cx + orbit_r, cy + orbit_r),
            outline=(255, 255, 255, alpha),
            width=max(2, int(round(w * 0.006))),
        )

    for angle_deg, factor, color in (
        (-56, 0.60, (37, 244, 238, 190)),
        (132, 0.60, (94, 162, 255, 180)),
        (68, 0.76, (115, 93, 246, 185)),
    ):
        ang = math.radians(angle_deg)
        nx = cx + w * factor * math.cos(ang)
        ny = cy + w * factor * math.sin(ang)
        nr = max(4, w * 0.022)
        draw.ellipse((nx - nr * 2.1, ny - nr * 2.1, nx + nr * 2.1, ny + nr * 2.1), fill=(*color[:3], 38))
        draw.ellipse((nx - nr, ny - nr, nx + nr, ny + nr), fill=color)

    bar_y = int(h * 0.855)
    bar_h = max(4, int(round(w * 0.02)))
    total_w = int(w * 0.44)
    start_x = (w - total_w) // 2
    seg_gap = max(4, int(round(w * 0.025)))
    seg_w = (total_w - seg_gap * 2) // 3
    for idx, col in enumerate(((37, 244, 238, 175), (94, 162, 255, 165), (115, 93, 246, 175))):
        x0 = start_x + idx * (seg_w + seg_gap)
        draw.rounded_rectangle((x0, bar_y, x0 + seg_w, bar_y + bar_h), radius=bar_h // 2, fill=col)

    draw.line((w - 1, 0, w - 1, h), fill=(220, 226, 236, 55), width=max(2, ss))
    canvas.alpha_composite(overlay)

    emblem_size = int(round(w * 0.56))
    emblem = render_brand_icon(emblem_size, dark=True)
    canvas.alpha_composite(emblem, ((w - emblem_size) // 2, int(round(cy - emblem_size / 2))))

    return canvas.resize((width, height), Image.Resampling.LANCZOS).convert("RGB")


def write_installer_assets(output_dir: Path) -> dict[str, Path]:
    """Generate .ico and multi-DPI wizard .bmp assets in output_dir."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    ico_path = output_dir / "J-hub.ico"
    render_brand_icon(256, dark=False).save(ico_path, sizes=ICO_SIZES)
    written["icon"] = ico_path

    for dpi, dim in SMALL_SIZES:
        path = output_dir / f"installer-small-{dpi}.bmp"
        render_wizard_small_bmp(dim).save(path, format="BMP")
        written[f"small_{dpi}"] = path

    for dpi, width, height in BANNER_SIZES:
        path = output_dir / f"installer-banner-{dpi}.bmp"
        render_wizard_banner_bmp(width, height).save(path, format="BMP")
        written[f"banner_{dpi}"] = path

    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate J-hub Windows icon and Inno Setup wizard bitmaps.")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build" / "windows")
    args = parser.parse_args(argv)
    paths = write_installer_assets(args.output_dir)
    print(f"Generated {len(paths)} installer brand assets in {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
