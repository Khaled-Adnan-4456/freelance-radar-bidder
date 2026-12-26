"""
توليد أيقونات الهوية البصرية لتطبيق "الراصد والمُقدِّم الذكي" (PWA & Favicon & Open Graph).
ينتج أيقونات عالية الدقة بتصميم رادار حديث متناسق مع ألوان الهوية (#0f172a -> #0f766e).
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw


BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
ICONS_DIR = STATIC_DIR / "icons"


def _draw_radar_icon(size: int, maskable: bool = False) -> Image.Image:
    """رسم أيقونة رادار عالية الجودة باستخدام supersampling 4x لحواف ناعمة تماماً."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 1. خلفية بتدرج عمودي/قطري أنيق (#0f172a -> #0f766e)
    grad = Image.new("RGBA", (s, s))
    px = grad.load()
    c1 = (15, 23, 42)     # #0f172a
    c2 = (15, 118, 110)   # #0f766e
    for y in range(s):
        t_y = y / max(1, s - 1)
        for x in range(s):
            t = 0.55 * t_y + 0.45 * (x / max(1, s - 1))
            r = int(c1[0] + (c2[0] - c1[0]) * t)
            g = int(c1[1] + (c2[1] - c1[1]) * t)
            b = int(c1[2] + (c2[2] - c1[2]) * t)
            px[x, y] = (r, g, b, 255)

    if maskable:
        img.paste(grad, (0, 0))
    else:
        mask = Image.new("L", (s, s), 0)
        mdraw = ImageDraw.Draw(mask)
        radius = int(s * 0.22)
        mdraw.rounded_rectangle([(0, 0), (s - 1, s - 1)], radius=radius, fill=255)
        img.paste(grad, (0, 0), mask)

    draw = ImageDraw.Draw(img)
    cx, cy = s / 2.0, s / 2.0
    max_r = s * (0.33 if maskable else 0.37)

    # 2. شعاع مسح الرادار (قطاع دائري شفاف)
    sweep_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(sweep_layer)
    bbox_outer = [cx - max_r, cy - max_r, cx + max_r, cy + max_r]
    sdraw.pieslice(bbox_outer, start=-65, end=-5, fill=(45, 212, 191, 95))
    img = Image.alpha_composite(img, sweep_layer)
    draw = ImageDraw.Draw(img)

    # 3. حلقات الرادار الثلاث
    ring_w = max(2, int(s * 0.018))
    for frac, alpha in ((1.0, 235), (0.68, 190), (0.36, 165)):
        r = max_r * frac
        draw.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            outline=(204, 251, 241, alpha),
            width=ring_w,
        )

    # 4. محاور متقاطعة خفيفة
    axis_w = max(2, int(s * 0.01))
    draw.line([(cx - max_r, cy), (cx + max_r, cy)], fill=(204, 251, 241, 90), width=axis_w)
    draw.line([(cx, cy - max_r), (cx, cy + max_r)], fill=(204, 251, 241, 90), width=axis_w)

    # 5. خط المؤشر الساطع + نقطة الفرصة المضيئة (الهدف الذهبي/الزمردي)
    angle_rad = math.radians(-35)
    ex = cx + max_r * math.cos(angle_rad)
    ey = cy + max_r * math.sin(angle_rad)
    draw.line([(cx, cy), (ex, ey)], fill=(94, 234, 212, 255), width=max(3, int(s * 0.022)))

    # نقطة الهدف على الحلقة الوسطى
    tx = cx + (max_r * 0.68) * math.cos(math.radians(-42))
    ty = cy + (max_r * 0.68) * math.sin(math.radians(-42))
    glow_r = s * 0.075
    dot_r = s * 0.042
    glow_layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer)
    gdraw.ellipse([tx - glow_r, ty - glow_r, tx + glow_r, ty + glow_r], fill=(250, 204, 21, 110))
    img = Image.alpha_composite(img, glow_layer)
    draw = ImageDraw.Draw(img)
    draw.ellipse([tx - dot_r, ty - dot_r, tx + dot_r, ty + dot_r], fill=(250, 204, 21, 255))

    # نقطة المركز
    cr = s * 0.055
    draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=(255, 255, 255, 255))
    cr_in = s * 0.028
    draw.ellipse([cx - cr_in, cy - cr_in, cx + cr_in, cy + cr_in], fill=(15, 118, 110, 255))

    return img.resize((size, size), Image.Resampling.LANCZOS)


def _draw_og_card(width: int = 1200, height: int = 630) -> Image.Image:
    """توليد صورة Open Graph للمشاركة الاجتماعية (1200x630)."""
    img = Image.new("RGBA", (width, height))
    px = img.load()
    c1 = (15, 23, 42)
    c2 = (15, 118, 110)
    for y in range(height):
        for x in range(width):
            t = 0.6 * (x / width) + 0.4 * (y / height)
            px[x, y] = (
                int(c1[0] + (c2[0] - c1[0]) * t),
                int(c1[1] + (c2[1] - c1[1]) * t),
                int(c1[2] + (c2[2] - c1[2]) * t),
                255,
            )

    # وضع الأيقونة في المنتصف بأناقة
    icon = _draw_radar_icon(300, maskable=False)
    img.alpha_composite(icon, (width // 2 - 150, height // 2 - 150))

    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(
        [(36, 36), (width - 36, height - 36)],
        radius=28,
        outline=(94, 234, 212, 120),
        width=3,
    )
    return img.convert("RGB")


def generate_all() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)

    icon_512 = _draw_radar_icon(512, maskable=False)
    icon_512.save(ICONS_DIR / "icon-512.png", format="PNG", optimize=True)

    icon_192 = icon_512.resize((192, 192), Image.Resampling.LANCZOS)
    icon_192.save(ICONS_DIR / "icon-192.png", format="PNG", optimize=True)

    icon_maskable = _draw_radar_icon(512, maskable=True)
    icon_maskable.save(ICONS_DIR / "icon-maskable-512.png", format="PNG", optimize=True)

    apple_180 = icon_512.resize((180, 180), Image.Resampling.LANCZOS)
    apple_180.save(STATIC_DIR / "apple-touch-icon.png", format="PNG", optimize=True)
    apple_180.save(ICONS_DIR / "apple-touch-icon.png", format="PNG", optimize=True)

    # Favicon متعدد المقاسات (16, 32, 48, 64)
    icon_512.save(
        STATIC_DIR / "favicon.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64)],
    )

    og_img = _draw_og_card()
    og_img.save(ICONS_DIR / "og-card.png", format="PNG", optimize=True)

    print("Generated all PWA icons, favicon.ico, apple-touch-icon.png, and og-card.png!")


if __name__ == "__main__":
    generate_all()
