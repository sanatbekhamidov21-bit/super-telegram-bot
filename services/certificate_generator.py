"""Ingliz tili daraja testi uchun chiroyli PNG sertifikat yaratuvchi modul."""

from datetime import datetime
from pathlib import Path
import re
from PIL import Image, ImageDraw, ImageFont


def _clean_text_for_font(text: str) -> str:
    """TTF shriftda bo'lmagan maxsus emoji belgilarini olib tashlaydi."""
    cleaned = re.sub(r"[^\w\s\.\,\-\'\`\’\:\;\(\)\/\!\?\&\+\@\#]", "", text, flags=re.UNICODE)
    return " ".join(cleaned.split()) or "Student"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/georgiab.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/georgia.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def generate_certificate_png(
    user_id: int,
    full_name: str,
    cefr_level: str,
    score: int,
    total: int,
    out_dir: Path,
) -> Path:
    """1200x850 o'lchamli tantanali PNG sertifikat yaratib saqlaydi."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"cert_{user_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"

    width, height = 1200, 850
    navy_top = (14, 24, 48)
    navy_bottom = (24, 46, 86)
    gold = (229, 184, 75)
    soft_gold = (246, 224, 152)
    white = (255, 255, 255)
    muted = (196, 208, 228)

    img = Image.new("RGB", (width, height), navy_top)
    draw = ImageDraw.Draw(img)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        r = int(navy_top[0] + (navy_bottom[0] - navy_top[0]) * ratio)
        g = int(navy_top[1] + (navy_bottom[1] - navy_top[1]) * ratio)
        b = int(navy_top[2] + (navy_bottom[2] - navy_top[2]) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Qo'shaloq oltin ramka
    draw.rectangle((28, 28, width - 28, height - 28), outline=gold, width=4)
    draw.rectangle((44, 44, width - 44, height - 44), outline=soft_gold, width=2)

    # Burchak bezaklari
    for cx, cy in [(44, 44), (width - 44, 44), (44, height - 44), (width - 44, height - 44)]:
        draw.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=gold)

    f_brand = _load_font(24, bold=True)
    f_title = _load_font(54, bold=True)
    f_sub = _load_font(26, bold=False)
    f_name = _load_font(56, bold=True)
    f_level = _load_font(62, bold=True)
    f_meta = _load_font(24, bold=False)
    f_seal = _load_font(20, bold=True)

    # Markazlashtirilgan matn yordamchisi
    def center_text(y_pos: int, txt: str, font: ImageFont.ImageFont, fill: tuple[int, int, int]) -> None:
        bbox = draw.textbbox((0, 0), txt, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((width - tw) // 2, y_pos), txt, font=font, fill=fill)

    center_text(82, "SAN'ATBEK TEACHER  •  ENGLISH ACADEMY", f_brand, gold)
    center_text(132, "CERTIFICATE OF LEVEL ASSESSMENT", f_title, white)

    # Oltin chiziq
    draw.rounded_rectangle((420, 214, 780, 220), radius=3, fill=gold)

    center_text(252, "This certificate is proudly presented to", f_sub, muted)
    safe_name = _clean_text_for_font(full_name)[:34]
    center_text(306, safe_name, f_name, soft_gold)

    # Ism ostidagi chiziq
    draw.line((280, 386, 920, 386), fill=muted, width=2)

    pct = round((score / max(total, 1)) * 100)
    center_text(416, "for successfully completing the English Proficiency Test with level:", f_sub, muted)

    # Daraja nishoni
    badge_box = (360, 472, 840, 578)
    draw.rounded_rectangle(badge_box, radius=24, fill=(20, 35, 68), outline=gold, width=3)
    center_text(490, cefr_level, f_level, gold)

    center_text(606, f"Result: {score} / {total} correct answers ({pct}%)", f_sub, white)

    # Pastki ma'lumot va muhr
    date_str = datetime.now().strftime("%d.%m.%Y")
    draw.text((100, 720), f"Date: {date_str}", font=f_meta, fill=muted)
    draw.text((100, 754), f"Certificate ID: ST-{user_id}", font=f_meta, fill=muted)

    # Oltin muhr doirasi
    seal_center = (width - 180, 725)
    draw.ellipse((seal_center[0] - 64, seal_center[1] - 64, seal_center[0] + 64, seal_center[1] + 64), outline=gold, width=4)
    draw.ellipse((seal_center[0] - 54, seal_center[1] - 54, seal_center[0] + 54, seal_center[1] + 54), outline=soft_gold, width=1)
    draw.text((seal_center[0] - 42, seal_center[1] - 20), "VERIFIED", font=f_seal, fill=gold)
    draw.text((seal_center[0] - 24, seal_center[1] + 6), "CEFR", font=f_seal, fill=white)

    img.save(out_path, format="PNG", optimize=True)
    return out_path
