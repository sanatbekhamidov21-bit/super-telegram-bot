"""Kunlik post matni va rasm (AI DashScope Qwen-Image yoki Pillow) yaratuvchi modul."""

from dataclasses import dataclass
from datetime import datetime
from html import escape
import json
import logging
from pathlib import Path
import random
import textwrap
from typing import TYPE_CHECKING
import aiohttp
from PIL import Image, ImageDraw, ImageFont

from config import Config

if TYPE_CHECKING:
    from database.db import Database

logger = logging.getLogger(__name__)

DASHSCOPE_CHAT_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions"
DASHSCOPE_IMAGE_URL = "https://dashscope-intl.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"


@dataclass(frozen=True)
class GeneratedPost:
    title: str
    caption: str
    image_path: Path


PALETTES = [
    ((18, 28, 58), (38, 84, 156), (255, 196, 61)),
    ((22, 44, 42), (32, 110, 96), (110, 231, 183)),
    ((45, 22, 58), (118, 42, 140), (249, 168, 212)),
    ((34, 34, 46), (76, 65, 130), (147, 197, 253)),
]


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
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


def _draw_gradient(
    width: int, height: int, top_rgb: tuple[int, int, int], bottom_rgb: tuple[int, int, int]
) -> Image.Image:
    base = Image.new("RGB", (width, height), top_rgb)
    draw = ImageDraw.Draw(base)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * ratio)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * ratio)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    return base


def render_post_card(tag: str, title: str, subtitle: str, out_path: Path) -> Path:
    """1080x1080 o'lchamli chiroyli post rasmini chizib saqlaydi."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1080, 1080
    top_rgb, bottom_rgb, accent_rgb = random.choice(PALETTES)

    img = _draw_gradient(width, height, top_rgb, bottom_rgb)
    draw = ImageDraw.Draw(img)

    draw.ellipse((740, -120, 1220, 360), outline=accent_rgb, width=4)
    draw.ellipse((-150, 760, 310, 1220), outline=accent_rgb, width=3)

    card_box = (72, 96, width - 72, height - 96)
    draw.rounded_rectangle(card_box, radius=36, outline=(255, 255, 255), width=2)

    tag_font = _load_font(28, bold=True)
    title_font = _load_font(58, bold=True)
    body_font = _load_font(34, bold=False)
    footer_font = _load_font(26, bold=True)

    tag_text = f"  {tag.upper()}  "
    tag_bbox = draw.textbbox((0, 0), tag_text, font=tag_font)
    tag_w = tag_bbox[2] - tag_bbox[0] + 36
    tag_h = tag_bbox[3] - tag_bbox[1] + 24
    draw.rounded_rectangle((120, 156, 120 + tag_w, 156 + tag_h), radius=18, fill=accent_rgb)
    draw.text((138, 166), tag_text, font=tag_font, fill=(18, 24, 38))

    wrapped_title = textwrap.wrap(title, width=26)[:4]
    y_cursor = 270
    for line in wrapped_title:
        draw.text((120, y_cursor), line, font=title_font, fill=(255, 255, 255))
        y_cursor += 76

    y_cursor += 24
    draw.rounded_rectangle((120, y_cursor, 280, y_cursor + 8), radius=4, fill=accent_rgb)
    y_cursor += 48

    first_para = subtitle.split("\n\n")[0]
    wrapped_body = textwrap.wrap(first_para, width=44)[:5]
    for line in wrapped_body:
        draw.text((120, y_cursor), line, font=body_font, fill=(226, 232, 240))
        y_cursor += 48

    date_label = datetime.now().strftime("%d.%m.%Y")
    draw.text((120, height - 165), f"KUNLIK TAVSIYA  •  {date_label}", font=footer_font, fill=accent_rgb)

    img.save(out_path, format="PNG", optimize=True)
    return out_path


def create_branded_image(tag: str, title: str, subtitle: str, generated_dir: Path) -> Path:
    """Berilgan matn asosida yangi brendlangan 1080x1080 PNG rasm yaratadi."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    img_path = generated_dir / f"post_{timestamp}.png"
    return render_post_card(tag=tag, title=title, subtitle=subtitle, out_path=img_path)


async def generate_ai_image_dashscope(prompt: str, api_key: str, out_path: Path) -> Path | None:
    """Alibaba Cloud DashScope (qwen-image-2.0) orqali AI rasm yaratadi."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": "qwen-image-2.0",
        "input": {"messages": [{"role": "user", "content": [{"text": prompt}]}]},
        "parameters": {"size": "1024*1024"},
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(DASHSCOPE_IMAGE_URL, json=payload, headers=headers, timeout=60) as r:
                if r.status != 200:
                    logger.warning("DashScope rasm yaratish xatosi (%s): %s", r.status, await r.text())
                    return None
                data = await r.json()
                img_url = data["output"]["choices"][0]["message"]["content"][0]["image"]
            async with session.get(img_url, timeout=45) as img_resp:
                if img_resp.status == 200:
                    out_path.write_bytes(await img_resp.read())
                    return out_path
    except Exception as exc:
        logger.warning("DashScope AI rasm yuklashda xatolik: %s", exc)
    return None


async def generate_smart_image(
    tag: str,
    title: str,
    subtitle: str,
    generated_dir: Path,
    ai_provider: str = "",
    ai_api_key: str = "",
    ai_prompt: str = "",
) -> Path:
    """Agar DashScope kaliti faol bo'lsa AI rasm, aks holda Pillow kartochka yaratadi."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    img_path = generated_dir / f"post_{timestamp}.png"
    if ai_provider == "dashscope" and ai_api_key:
        prompt = ai_prompt or (
            f"Clean, modern minimalist educational social media illustration about '{title}'. "
            "Warm studio lighting, English learning atmosphere, no messy text, crisp vector-editorial style."
        )
        ai_file = await generate_ai_image_dashscope(prompt, ai_api_key, img_path)
        if ai_file:
            return ai_file
    return render_post_card(tag=tag, title=title, subtitle=subtitle, out_path=img_path)


async def _generate_ai_post_text_dashscope(
    api_key: str,
    model: str = "qwen-plus",
    rubric: str = "",
    style: str = "",
    topic: str = "",
) -> dict[str, str] | None:
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    rubric_line = f"- Rubrika: {rubric}\n" if rubric else ""
    style_line = f"- Yozish uslubi (Style): {style}\n" if style else ""
    topic_line = f"- Aniq mavzu: {topic}\n" if topic else ""

    prompt = (
        "Sen ingliz tili o'qituvchisi (C1/IELTS/Speaking/Talaffuz) Telegram kanali uchun kuchli marketolog va kopiraytersan. "
        "Quyidagi talablarga qat'iy amal qilib, o'zbek tilida bitta qiziqarli va foydali Telegram posti yoz:\n"
        f"{rubric_line}{style_line}{topic_line}"
        "- Agar rubrika/stil/mavzu berilmagan bo'lsa, o'zing dolzarb ingliz tili mavzusini tanla.\n"
        "- Post o'quvchini jalb qilsin, amaliy misollar (inglizcha so'z/ibora + o'zbekcha izoh) va oxirida chaqiriq (CTA) bo'lsin.\n"
        "Faqat quyidagi JSON formatda javob qaytar (boshqa matn yozma):\n"
        '{"tag": "QISQA TEG", "title": "Jalb qiluvchi sarlavha", "body": "Asosiy post matni (xatboshilar bilan)", "cta": "Harakatga chaqiriq", "image_prompt": "Detailed English prompt for a clean modern editorial illustration matching this post"}'
    )
    payload = {
        "model": model or "qwen-plus",
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(DASHSCOPE_CHAT_URL, json=payload, headers=headers, timeout=30) as r:
                if r.status != 200:
                    logger.warning("DashScope post matni xatosi (%s): %s", r.status, await r.text())
                    return None
                data = await r.json()
                raw_content = data["choices"][0]["message"]["content"]
                return json.loads(raw_content)
    except Exception as exc:
        logger.warning("DashScope post matni generatsiyasida xato: %s", exc)
        return None


def load_templates(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return [
            {
                "tag": "KUNLIK POST",
                "title": "Bugungi foydali maslahat",
                "body": "Har kuni kichik qadamlar bilan oldinga intiling. Natija albatta keladi!",
                "cta": "Kanalimizga obuna bo'lishni unutmang!",
            }
        ]
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


async def generate_custom_post(
    config: Config,
    db: "Database | None" = None,
    rubric: str = "",
    style: str = "",
    topic: str = "",
    with_image: bool = True,
) -> GeneratedPost:
    """
    Rubrika, stil va mavzu asosida AI post (va xohlasa rasm) tayyorlaydi.
    """
    ai_provider = config.ai_provider
    ai_api_key = config.ai_api_key
    ai_model = "qwen-plus"
    if db is not None:
        ai_provider = (await db.get_setting("ai_provider", ai_provider)).strip().lower()
        ai_api_key = (await db.get_setting("ai_api_key", ai_api_key)).strip()
        ai_model = (await db.get_setting("ai_model", ai_model)).strip()

    chosen: dict[str, str] | None = None
    if ai_provider == "dashscope" and ai_api_key:
        chosen = await _generate_ai_post_text_dashscope(
            ai_api_key, ai_model, rubric=rubric, style=style, topic=topic
        )

    if not chosen:
        templates = load_templates(config.templates_path)
        day_index = datetime.now().timetuple().tm_yday
        chosen = templates[(day_index + random.randint(0, max(len(templates) - 1, 0))) % len(templates)]

    tag = rubric or chosen.get("tag", "KUNLIK POST")
    title = topic or chosen.get("title", "Foydali maslahat")
    body = chosen.get("body", "")
    cta = chosen.get("cta", "")
    img_prompt = chosen.get("image_prompt", "")

    if with_image:
        img_path = await generate_smart_image(
            tag=tag,
            title=title,
            subtitle=body,
            generated_dir=config.generated_dir,
            ai_provider=ai_provider,
            ai_api_key=ai_api_key,
            ai_prompt=img_prompt,
        )
    else:
        img_path = Path("")

    rubric_badge = f"🏷 <i>#{escape(rubric.replace(' ', '_'))}</i>\n" if rubric else ""
    caption = (
        f"{rubric_badge}"
        f"📌 <b>{escape(title)}</b>\n\n"
        f"{escape(body)}\n\n"
        f"👉 <i>{escape(cta)}</i>"
    ).strip()

    return GeneratedPost(title=title, caption=caption, image_path=img_path)


async def generate_daily_post(config: Config, db: "Database | None" = None) -> GeneratedPost:
    """Kunlik rejalashtirilgan post matni va rasmini tayyorlaydi."""
    return await generate_custom_post(config=config, db=db, with_image=True)
