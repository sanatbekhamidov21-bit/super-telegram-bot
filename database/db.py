"""SQLite ma'lumotlar bazasi bilan asinxron ishlash moduli."""

import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
from typing import Any
import aiosqlite


class Database:
    """Botning barcha ma'lumotlarini saqlovchi SQLite boshqaruvchisi."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    async def init(
        self,
        default_referral_goal: int = 3,
        default_auto_reply: bool = True,
        default_main_channel_id: int | str = "",
        default_main_channel_url: str = "",
        default_private_channel_id: int | str = "",
        default_ai_provider: str = "gemini",
        default_ai_api_key: str = "",
    ) -> None:
        """Jadvallarni yaratish, migratsiya va boshlang'ich sozlamalarni kiritish."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    referrer_id INTEGER,
                    is_subscribed INTEGER DEFAULT 0,
                    referral_counted INTEGER DEFAULT 0,
                    referrals_count INTEGER DEFAULT 0,
                    reward_claimed INTEGER DEFAULT 0,
                    private_invite_link TEXT,
                    last_test_level TEXT,
                    last_test_score TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    file_id TEXT,
                    caption TEXT,
                    category TEXT DEFAULT 'reward',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS userbot_replies (
                    peer_id INTEGER PRIMARY KEY,
                    last_replied_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS pending_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    caption TEXT NOT NULL,
                    image_path TEXT NOT NULL,
                    rubric TEXT DEFAULT '',
                    style TEXT DEFAULT '',
                    topic TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS required_channels (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id TEXT NOT NULL UNIQUE,
                    title TEXT NOT NULL,
                    invite_url TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS scheduled_posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_chat_id INTEGER DEFAULT 0,
                    message_id INTEGER DEFAULT 0,
                    preview_text TEXT NOT NULL,
                    post_text TEXT,
                    image_path TEXT,
                    publish_at TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS test_questions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    level TEXT NOT NULL,
                    question TEXT NOT NULL,
                    option_a TEXT NOT NULL,
                    option_b TEXT NOT NULL,
                    option_c TEXT NOT NULL,
                    option_d TEXT NOT NULL,
                    correct_option TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS business_connections (
                    connection_id TEXT PRIMARY KEY,
                    owner_user_id INTEGER NOT NULL,
                    can_reply INTEGER DEFAULT 1,
                    is_enabled INTEGER DEFAULT 1,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS business_chats (
                    chat_id INTEGER PRIMARY KEY,
                    connection_id TEXT NOT NULL,
                    username TEXT,
                    full_name TEXT,
                    last_message TEXT,
                    last_direction TEXT DEFAULT 'incoming',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS video_groups (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS video_lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    group_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    file_id TEXT NOT NULL,
                    content_type TEXT DEFAULT 'video',
                    description TEXT DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                """
            )

            # Eski bazalar uchun ustunlarni xavfsiz qo'shish
            async with db.execute("PRAGMA table_info(lessons)") as cur:
                lesson_cols = {row[1] for row in await cur.fetchall()}
            if "category" not in lesson_cols:
                await db.execute("ALTER TABLE lessons ADD COLUMN category TEXT DEFAULT 'reward'")

            async with db.execute("PRAGMA table_info(users)") as cur:
                user_cols = {row[1] for row in await cur.fetchall()}
            if "last_test_level" not in user_cols:
                await db.execute("ALTER TABLE users ADD COLUMN last_test_level TEXT")
            if "last_test_score" not in user_cols:
                await db.execute("ALTER TABLE users ADD COLUMN last_test_score TEXT")
            if "interest_tags" not in user_cols:
                await db.execute("ALTER TABLE users ADD COLUMN interest_tags TEXT DEFAULT ''")
            if "last_active_at" not in user_cols:
                await db.execute("ALTER TABLE users ADD COLUMN last_active_at TEXT")

            async with db.execute("PRAGMA table_info(scheduled_posts)") as cur:
                sched_cols = {row[1] for row in await cur.fetchall()}
            if "post_text" not in sched_cols:
                await db.execute("ALTER TABLE scheduled_posts ADD COLUMN post_text TEXT")
            if "image_path" not in sched_cols:
                await db.execute("ALTER TABLE scheduled_posts ADD COLUMN image_path TEXT")

            async with db.execute("PRAGMA table_info(pending_posts)") as cur:
                pend_cols = {row[1] for row in await cur.fetchall()}
            if "rubric" not in pend_cols:
                await db.execute("ALTER TABLE pending_posts ADD COLUMN rubric TEXT DEFAULT ''")
            if "style" not in pend_cols:
                await db.execute("ALTER TABLE pending_posts ADD COLUMN style TEXT DEFAULT ''")
            if "topic" not in pend_cols:
                await db.execute("ALTER TABLE pending_posts ADD COLUMN topic TEXT DEFAULT ''")

            default_model = "qwen-plus" if default_ai_provider == "dashscope" else (
                "gpt-4o-mini" if default_ai_provider == "openai" else "gemini-2.5-flash"
            )
            defaults = {
                "ai_provider": default_ai_provider or "gemini",
                "ai_api_key": default_ai_api_key or "",
                "ai_model": default_model,
                "business_ai_reply": "0",
                "referral_goal": str(default_referral_goal),
                "auto_reply_enabled": "1" if default_auto_reply else "0",
                "auto_reply_text": (
                    "Assalomu alaykum! Xabaringiz uchun rahmat. "
                    "Hozir bandman, tez orada shaxsan javob beraman. "
                    "Bepul darslar va foydali materiallar uchun asosiy kanalimizga o'tishingiz mumkin."
                ),
                "daily_post_enabled": "1",
                "gift_channel_id": str(default_private_channel_id) if default_private_channel_id else "",
                "gift_channel_link": "",
                "live_lessons_info": (
                    "🎥 <b>Doimiy bepul jonli darslar!</b>\n\n"
                    "Har hafta jonli efirda Speaking, Grammar va Talaffuz bo'yicha "
                    "ochiq darslar o'tkazamiz.\n\n"
                    "Admin paneldan jonli dars havolasi va jadvalini istalgan vaqtda yangilashingiz mumkin."
                ),
                "live_lessons_url": str(default_main_channel_url) if default_main_channel_url else "",
            }
            for key, value in defaults.items():
                await db.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

            # Boshlang'ich majburiy kanalni ko'chirish (faqat bir marta)
            async with db.execute("SELECT value FROM settings WHERE key = 'channels_seeded'") as c:
                seeded = await c.fetchone()
            if not seeded:
                if default_main_channel_id and default_main_channel_url:
                    await db.execute(
                        "INSERT OR IGNORE INTO required_channels (chat_id, title, invite_url) VALUES (?, ?, ?)",
                        (str(default_main_channel_id), "Asosiy kanal", str(default_main_channel_url)),
                    )
                await db.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('channels_seeded', '1')"
                )

            # Har bir daraja (A1-C1) uchun 90 tadan jami 450 ta zaxira grammatika savolini yuklash
            async with db.execute("SELECT value FROM settings WHERE key = 'tests_seeded_v3'") as tc:
                t_seeded = await tc.fetchone()
            if not t_seeded:
                grammar_file = Path(__file__).resolve().parent.parent / "data" / "grammar_questions.json"
                if grammar_file.exists():
                    loaded = json.loads(grammar_file.read_text(encoding="utf-8"))
                    async with db.execute("SELECT UPPER(level), question FROM test_questions") as ep:
                        existing_pairs = {(r[0], r[1]) for r in await ep.fetchall()}

                    rows_to_insert = [
                        (
                            item["level"].upper().strip(),
                            item["question"].strip(),
                            item["option_a"].strip(),
                            item["option_b"].strip(),
                            item["option_c"].strip(),
                            item["option_d"].strip(),
                            item["correct_option"].upper().strip(),
                        )
                        for item in loaded
                        if (item["level"].upper().strip(), item["question"].strip()) not in existing_pairs
                    ]
                    if rows_to_insert:
                        await db.executemany(
                            """
                            INSERT INTO test_questions (level, question, option_a, option_b, option_c, option_d, correct_option)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            rows_to_insert,
                        )
                await db.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES ('tests_seeded_v3', '1')"
                )

            await db.commit()

    async def get_setting(self, key: str, default: str = "") -> str:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
                row = await cursor.fetchone()
                return row[0] if row else default

    async def set_setting(self, key: str, value: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            await db.commit()

    async def register_user(
        self,
        user_id: int,
        username: str | None,
        full_name: str,
        referrer_id: int | None = None,
    ) -> bool:
        """Foydalanuvchini qo'shadi yoki yangilaydi. Yangi bo'lsa True qaytaradi."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT user_id FROM users WHERE user_id = ?", (user_id,)
            ) as cursor:
                exists = await cursor.fetchone() is not None

            if not exists:
                valid_referrer: int | None = None
                if referrer_id and referrer_id != user_id:
                    async with db.execute(
                        "SELECT user_id FROM users WHERE user_id = ?", (referrer_id,)
                    ) as ref_cur:
                        if await ref_cur.fetchone() is not None:
                            valid_referrer = referrer_id

                await db.execute(
                    """
                    INSERT INTO users (user_id, username, full_name, referrer_id)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user_id, username, full_name, valid_referrer),
                )
                await db.commit()
                return True

            await db.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                (username, full_name, user_id),
            )
            await db.commit()
            return False

    async def get_user(self, user_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    # === CRM: qiziqishlarni kuzatish, segmentatsiya va CSV eksport ===
    async def track_user_interest(self, user_id: int, tag: str) -> None:
        clean_tag = tag.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT interest_tags FROM users WHERE user_id = ?", (user_id,)
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return
            existing = [t.strip() for t in (row[0] or "").split(",") if t.strip()]
            if clean_tag and clean_tag not in existing:
                existing.append(clean_tag)
            await db.execute(
                "UPDATE users SET interest_tags = ?, last_active_at = ? WHERE user_id = ?",
                (",".join(existing), now_iso, user_id),
            )
            await db.commit()

    async def get_crm_summary(self) -> dict[str, Any]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT user_id, is_subscribed, reward_claimed, last_test_level, interest_tags FROM users"
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        levels = {"A1": 0, "A2": 0, "B1": 0, "B2": 0, "C1": 0, "NONE": 0}
        interests = {"test": 0, "pronunciation": 0, "live_lessons": 0, "guide": 0, "contest": 0}
        subscribed = 0
        winners = 0

        for r in rows:
            if r["is_subscribed"]:
                subscribed += 1
            if r["reward_claimed"]:
                winners += 1
            lvl = (r.get("last_test_level") or "").upper()
            matched = False
            for code in ("A1", "A2", "B1", "B2", "C1"):
                if lvl.startswith(code):
                    levels[code] += 1
                    matched = True
                    break
            if not matched:
                levels["NONE"] += 1

            tags = {t.strip() for t in (r.get("interest_tags") or "").split(",") if t.strip()}
            for k in interests:
                if k in tags:
                    interests[k] += 1

        return {
            "total": len(rows),
            "subscribed": subscribed,
            "winners": winners,
            "levels": levels,
            "interests": interests,
        }

    async def query_users_by_segment(
        self,
        level_prefix: str | None = None,
        interest_tag: str | None = None,
        subscribed_only: bool = False,
    ) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM users ORDER BY created_at DESC") as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        result: list[dict[str, Any]] = []
        lvl_q = level_prefix.strip().upper() if level_prefix else None
        tag_q = interest_tag.strip().lower() if interest_tag else None

        for r in rows:
            if subscribed_only and not r["is_subscribed"]:
                continue
            if lvl_q:
                user_lvl = (r.get("last_test_level") or "").upper()
                if lvl_q == "NONE":
                    if user_lvl:
                        continue
                elif not user_lvl.startswith(lvl_q):
                    continue
            if tag_q:
                tags = {t.strip().lower() for t in (r.get("interest_tags") or "").split(",") if t.strip()}
                if tag_q not in tags:
                    continue
            result.append(r)
        return result

    async def export_users_csv(self, out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT user_id, username, full_name, is_subscribed, referrals_count,
                       reward_claimed, last_test_level, last_test_score, interest_tags,
                       last_active_at, created_at
                FROM users
                ORDER BY created_at DESC
                """
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        fieldnames = [
            "user_id", "username", "full_name", "is_subscribed", "referrals_count",
            "reward_claimed", "last_test_level", "last_test_score", "interest_tags",
            "last_active_at", "created_at",
        ]
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        return out_path

    # === Videodarslar guruhlari va videodarslar ===
    async def add_video_group(self, name: str) -> int:
        clean = name.strip()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR IGNORE INTO video_groups (name) VALUES (?)",
                (clean,),
            )
            await db.commit()
            async with db.execute(
                "SELECT id FROM video_groups WHERE LOWER(name) = LOWER(?)", (clean,)
            ) as cur:
                row = await cur.fetchone()
                return int(row[0]) if row else 0

    async def get_video_groups_with_counts(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT vg.id, vg.name, COUNT(vl.id) AS video_count
                FROM video_groups vg
                LEFT JOIN video_lessons vl ON vl.group_id = vg.id
                GROUP BY vg.id, vg.name
                ORDER BY vg.id ASC
                """
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_video_group(self, group_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM video_groups WHERE id = ?", (group_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_video_group(self, group_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM video_lessons WHERE group_id = ?", (group_id,))
            cur = await db.execute("DELETE FROM video_groups WHERE id = ?", (group_id,))
            await db.commit()
            return cur.rowcount > 0

    async def add_video_lesson(
        self,
        group_id: int,
        title: str,
        file_id: str,
        content_type: str = "video",
        description: str = "",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO video_lessons (group_id, title, file_id, content_type, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (group_id, title.strip(), file_id, content_type, description.strip()),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_video_lessons(self, group_id: int | None = None) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if group_id is not None:
                async with db.execute(
                    "SELECT * FROM video_lessons WHERE group_id = ? ORDER BY id ASC",
                    (group_id,),
                ) as cur:
                    return [dict(r) for r in await cur.fetchall()]
            async with db.execute(
                """
                SELECT vl.*, vg.name AS group_name
                FROM video_lessons vl
                LEFT JOIN video_groups vg ON vg.id = vl.group_id
                ORDER BY vg.id ASC, vl.id ASC
                """
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_video_lesson(self, lesson_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM video_lessons WHERE id = ?", (lesson_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_video_lesson(self, lesson_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM video_lessons WHERE id = ?", (lesson_id,))
            await db.commit()
            return cur.rowcount > 0

    async def set_subscription_status(self, user_id: int, is_subscribed: bool) -> int | None:
        """
        Obuna holatini yangilaydi.
        Agar foydalanuvchi birinchi marta obuna bo'lsa va referali hisoblanmagan bo'lsa,
        referrer_id ni qaytaradi (aks holda None).
        """
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            await db.execute(
                "UPDATE users SET is_subscribed = ? WHERE user_id = ?",
                (1 if is_subscribed else 0, user_id),
            )

            counted_referrer: int | None = None
            if is_subscribed:
                async with db.execute(
                    "SELECT referrer_id, referral_counted FROM users WHERE user_id = ?",
                    (user_id,),
                ) as cur:
                    row = await cur.fetchone()

                if row and row["referrer_id"] and row["referral_counted"] == 0:
                    referrer_id = int(row["referrer_id"])
                    await db.execute(
                        "UPDATE users SET referral_counted = 1 WHERE user_id = ?",
                        (user_id,),
                    )
                    await db.execute(
                        "UPDATE users SET referrals_count = referrals_count + 1 WHERE user_id = ?",
                        (referrer_id,),
                    )
                    counted_referrer = referrer_id

            await db.commit()
            return counted_referrer

    async def save_reward_link(self, user_id: int, invite_link: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET reward_claimed = 1, private_invite_link = ? WHERE user_id = ?",
                (invite_link, user_id),
            )
            await db.commit()

    async def mark_reward_claimed(self, user_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET reward_claimed = 1 WHERE user_id = ?",
                (user_id,),
            )
            await db.commit()

    async def get_all_user_ids(self) -> list[int]:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT user_id FROM users") as cur:
                rows = await cur.fetchall()
                return [int(r[0]) for r in rows]

    async def get_stats(self) -> dict[str, int]:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT COUNT(*) FROM users") as c1:
                total = (await c1.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM users WHERE is_subscribed = 1") as c2:
                subscribed = (await c2.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM users WHERE reward_claimed = 1") as c3:
                winners = (await c3.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM lessons") as c4:
                lessons = (await c4.fetchone())[0]
            return {
                "total_users": int(total),
                "subscribed_users": int(subscribed),
                "winners": int(winners),
                "lessons": int(lessons),
            }

    async def get_top_referrers(self, limit: int = 10) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT user_id, username, full_name, referrals_count
                FROM users
                WHERE referrals_count > 0
                ORDER BY referrals_count DESC, user_id ASC
                LIMIT ?
                """,
                (limit,),
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    # === Darslar va Materiallar (Sovg'a / Talaffuz / Qo'llanma) ===
    async def add_lesson(
        self,
        title: str,
        content_type: str,
        file_id: str | None,
        caption: str | None,
        category: str = "reward",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO lessons (title, content_type, file_id, caption, category)
                VALUES (?, ?, ?, ?, ?)
                """,
                (title, content_type, file_id, caption, category),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_lessons(self, category: str | None = None) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if category:
                async with db.execute(
                    "SELECT * FROM lessons WHERE category = ? ORDER BY id ASC", (category,)
                ) as cur:
                    return [dict(r) for r in await cur.fetchall()]
            async with db.execute("SELECT * FROM lessons ORDER BY id ASC") as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def delete_lesson(self, lesson_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM lessons WHERE id = ?", (lesson_id,))
            await db.commit()
            return cur.rowcount > 0

    # === Userbot avto-javob cooldown ===
    async def can_auto_reply(self, peer_id: int, cooldown_minutes: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT last_replied_at FROM userbot_replies WHERE peer_id = ?",
                (peer_id,),
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return True
            last_dt = datetime.fromisoformat(row[0])
            now = datetime.now(timezone.utc)
            return now - last_dt >= timedelta(minutes=cooldown_minutes)

    async def record_auto_reply(self, peer_id: int) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO userbot_replies (peer_id, last_replied_at)
                VALUES (?, ?)
                ON CONFLICT(peer_id) DO UPDATE SET last_replied_at = excluded.last_replied_at
                """,
                (peer_id, now_iso),
            )
            await db.commit()

    # === Rejalashtirilgan kutilayotgan postlar ===
    async def save_pending_post(
        self,
        title: str,
        caption: str,
        image_path: str,
        rubric: str = "",
        style: str = "",
        topic: str = "",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO pending_posts (title, caption, image_path, rubric, style, topic)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title, caption, image_path, rubric, style, topic),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_pending_post(self, post_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM pending_posts WHERE id = ?", (post_id,)) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_pending_post(self, post_id: int) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM pending_posts WHERE id = ?", (post_id,))
            await db.commit()

    # === Majburiy kanallar ===
    async def add_required_channel(self, chat_id: str, title: str, invite_url: str) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO required_channels (chat_id, title, invite_url)
                VALUES (?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    invite_url = excluded.invite_url
                """,
                (chat_id.strip(), title.strip(), invite_url.strip()),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_required_channels(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM required_channels ORDER BY id ASC") as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def delete_required_channel(self, channel_row_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM required_channels WHERE id = ?", (channel_row_id,))
            await db.commit()
            return cur.rowcount > 0

    # === Vaqtga rejalashtirilgan kanal postlari ===
    async def add_scheduled_post(
        self,
        from_chat_id: int,
        message_id: int,
        preview_text: str,
        publish_at_iso: str,
        post_text: str | None = None,
        image_path: str | None = None,
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO scheduled_posts (from_chat_id, message_id, preview_text, post_text, image_path, publish_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (from_chat_id, message_id, preview_text, post_text, image_path, publish_at_iso),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_pending_scheduled_posts(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scheduled_posts WHERE status = 'pending' ORDER BY publish_at ASC"
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_due_scheduled_posts(self, now_iso: str) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM scheduled_posts WHERE status = 'pending' AND publish_at <= ? ORDER BY publish_at ASC",
                (now_iso,),
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def set_scheduled_post_status(self, post_id: int, status: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE scheduled_posts SET status = ? WHERE id = ?", (status, post_id)
            )
            await db.commit()

    # === Ingliz tili daraja testi savollari ===
    async def add_test_question(
        self,
        level: str,
        question: str,
        option_a: str,
        option_b: str,
        option_c: str,
        option_d: str,
        correct_option: str,
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO test_questions (level, question, option_a, option_b, option_c, option_d, correct_option)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    level.upper().strip(),
                    question.strip(),
                    option_a.strip(),
                    option_b.strip(),
                    option_c.strip(),
                    option_d.strip(),
                    correct_option.upper().strip(),
                ),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_test_questions(self, level: str | None = None) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if level and level.upper() != "ALL":
                async with db.execute(
                    "SELECT * FROM test_questions WHERE UPPER(level) = ? ORDER BY id ASC",
                    (level.upper().strip(),),
                ) as cur:
                    return [dict(r) for r in await cur.fetchall()]
            async with db.execute("SELECT * FROM test_questions ORDER BY id ASC") as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_random_test_questions(
        self, level: str | None = None, limit: int = 30
    ) -> list[dict[str, Any]]:
        """Zaxira bazadan har safar aralashtirilgan `limit` ta tasodifiy savol oladi."""
        all_rows = await self.get_test_questions(level=level)
        random.shuffle(all_rows)
        return all_rows[:limit]

    async def get_test_question_counts_by_level(self) -> dict[str, int]:
        counts = {"A1": 0, "A2": 0, "B1": 0, "B2": 0, "C1": 0}
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT UPPER(level), COUNT(*) FROM test_questions GROUP BY UPPER(level)"
            ) as cur:
                for lvl, cnt in await cur.fetchall():
                    if lvl in counts:
                        counts[lvl] = int(cnt)
        return counts

    async def delete_test_question(self, question_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM test_questions WHERE id = ?", (question_id,))
            await db.commit()
            return cur.rowcount > 0

    async def save_user_test_result(self, user_id: int, score_text: str, level: str) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE users SET last_test_score = ?, last_test_level = ? WHERE user_id = ?",
                (score_text, level, user_id),
            )
            await db.commit()

    # === Telegram Business ulanishlari va shaxsiy chatlar ===
    async def upsert_business_connection(
        self, connection_id: str, owner_user_id: int, can_reply: bool, is_enabled: bool
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO business_connections (connection_id, owner_user_id, can_reply, is_enabled, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(connection_id) DO UPDATE SET
                    owner_user_id = excluded.owner_user_id,
                    can_reply = excluded.can_reply,
                    is_enabled = excluded.is_enabled,
                    updated_at = excluded.updated_at
                """,
                (connection_id, owner_user_id, 1 if can_reply else 0, 1 if is_enabled else 0, now_iso),
            )
            await db.commit()

    async def get_active_business_connection(self) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM business_connections
                WHERE is_enabled = 1 AND can_reply = 1
                ORDER BY updated_at DESC
                LIMIT 1
                """
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    # === CRM: qiziqishlarni kuzatish, segmentatsiya va CSV eksport ===
    async def track_user_interest(self, user_id: int, tag: str) -> None:
        clean_tag = tag.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT interest_tags FROM users WHERE user_id = ?", (user_id,)
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return
            existing = [t.strip() for t in (row[0] or "").split(",") if t.strip()]
            if clean_tag and clean_tag not in existing:
                existing.append(clean_tag)
            await db.execute(
                "UPDATE users SET interest_tags = ?, last_active_at = ? WHERE user_id = ?",
                (",".join(existing), now_iso, user_id),
            )
            await db.commit()

    async def get_crm_summary(self) -> dict[str, Any]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT user_id, is_subscribed, reward_claimed, last_test_level, interest_tags FROM users"
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        levels = {"A1": 0, "A2": 0, "B1": 0, "B2": 0, "C1": 0, "NONE": 0}
        interests = {"test": 0, "pronunciation": 0, "live_lessons": 0, "guide": 0, "contest": 0}
        subscribed = 0
        winners = 0

        for r in rows:
            if r["is_subscribed"]:
                subscribed += 1
            if r["reward_claimed"]:
                winners += 1
            lvl = (r.get("last_test_level") or "").upper()
            matched = False
            for code in ("A1", "A2", "B1", "B2", "C1"):
                if lvl.startswith(code):
                    levels[code] += 1
                    matched = True
                    break
            if not matched:
                levels["NONE"] += 1

            tags = {t.strip() for t in (r.get("interest_tags") or "").split(",") if t.strip()}
            for k in interests:
                if k in tags:
                    interests[k] += 1

        return {
            "total": len(rows),
            "subscribed": subscribed,
            "winners": winners,
            "levels": levels,
            "interests": interests,
        }

    async def query_users_by_segment(
        self,
        level_prefix: str | None = None,
        interest_tag: str | None = None,
        subscribed_only: bool = False,
    ) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM users ORDER BY created_at DESC") as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        result: list[dict[str, Any]] = []
        lvl_q = level_prefix.strip().upper() if level_prefix else None
        tag_q = interest_tag.strip().lower() if interest_tag else None

        for r in rows:
            if subscribed_only and not r["is_subscribed"]:
                continue
            if lvl_q:
                user_lvl = (r.get("last_test_level") or "").upper()
                if lvl_q == "NONE":
                    if user_lvl:
                        continue
                elif not user_lvl.startswith(lvl_q):
                    continue
            if tag_q:
                tags = {t.strip().lower() for t in (r.get("interest_tags") or "").split(",") if t.strip()}
                if tag_q not in tags:
                    continue
            result.append(r)
        return result

    async def export_users_csv(self, out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT user_id, username, full_name, is_subscribed, referrals_count,
                       reward_claimed, last_test_level, last_test_score, interest_tags,
                       last_active_at, created_at
                FROM users
                ORDER BY created_at DESC
                """
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        fieldnames = [
            "user_id", "username", "full_name", "is_subscribed", "referrals_count",
            "reward_claimed", "last_test_level", "last_test_score", "interest_tags",
            "last_active_at", "created_at",
        ]
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        return out_path

    # === Videodarslar guruhlari va videodarslar ===
    async def add_video_group(self, name: str) -> int:
        clean = name.strip()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR IGNORE INTO video_groups (name) VALUES (?)",
                (clean,),
            )
            await db.commit()
            async with db.execute(
                "SELECT id FROM video_groups WHERE LOWER(name) = LOWER(?)", (clean,)
            ) as cur:
                row = await cur.fetchone()
                return int(row[0]) if row else 0

    async def get_video_groups_with_counts(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT vg.id, vg.name, COUNT(vl.id) AS video_count
                FROM video_groups vg
                LEFT JOIN video_lessons vl ON vl.group_id = vg.id
                GROUP BY vg.id, vg.name
                ORDER BY vg.id ASC
                """
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_video_group(self, group_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM video_groups WHERE id = ?", (group_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_video_group(self, group_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM video_lessons WHERE group_id = ?", (group_id,))
            cur = await db.execute("DELETE FROM video_groups WHERE id = ?", (group_id,))
            await db.commit()
            return cur.rowcount > 0

    async def add_video_lesson(
        self,
        group_id: int,
        title: str,
        file_id: str,
        content_type: str = "video",
        description: str = "",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO video_lessons (group_id, title, file_id, content_type, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (group_id, title.strip(), file_id, content_type, description.strip()),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_video_lessons(self, group_id: int | None = None) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if group_id is not None:
                async with db.execute(
                    "SELECT * FROM video_lessons WHERE group_id = ? ORDER BY id ASC",
                    (group_id,),
                ) as cur:
                    return [dict(r) for r in await cur.fetchall()]
            async with db.execute(
                """
                SELECT vl.*, vg.name AS group_name
                FROM video_lessons vl
                LEFT JOIN video_groups vg ON vg.id = vl.group_id
                ORDER BY vg.id ASC, vl.id ASC
                """
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_video_lesson(self, lesson_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM video_lessons WHERE id = ?", (lesson_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_video_lesson(self, lesson_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM video_lessons WHERE id = ?", (lesson_id,))
            await db.commit()
            return cur.rowcount > 0

    async def upsert_business_chat(
        self,
        chat_id: int,
        connection_id: str,
        username: str | None,
        full_name: str,
        last_message: str,
        last_direction: str = "incoming",
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO business_chats (chat_id, connection_id, username, full_name, last_message, last_direction, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    connection_id = excluded.connection_id,
                    username = COALESCE(excluded.username, business_chats.username),
                    full_name = CASE WHEN excluded.full_name != '' THEN excluded.full_name ELSE business_chats.full_name END,
                    last_message = excluded.last_message,
                    last_direction = excluded.last_direction,
                    updated_at = excluded.updated_at
                """,
                (chat_id, connection_id, username, full_name, last_message[:300], last_direction, now_iso),
            )
            await db.commit()

    async def get_business_chats(self, limit: int = 15) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM business_chats ORDER BY updated_at DESC LIMIT ?", (limit,)
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def find_business_chat(self, query: str) -> dict[str, Any] | None:
        q = query.strip()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if q.lower() in {"oxirgi", "last", "oxirgi mijoz", "oxirgi odam"}:
                async with db.execute(
                    "SELECT * FROM business_chats ORDER BY updated_at DESC LIMIT 1"
                ) as cur:
                    row = await cur.fetchone()
                    return dict(row) if row else None

            if q.lstrip("-").isdigit():
                async with db.execute(
                    "SELECT * FROM business_chats WHERE chat_id = ?", (int(q),)
                ) as cur:
                    row = await cur.fetchone()
                    if row:
                        return dict(row)

            uname = q.lstrip("@").lower()
            async with db.execute(
                "SELECT * FROM business_chats WHERE LOWER(username) = ?", (uname,)
            ) as cur:
                row = await cur.fetchone()
                if row:
                    return dict(row)

            async with db.execute(
                "SELECT * FROM business_chats WHERE LOWER(full_name) LIKE ? ORDER BY updated_at DESC LIMIT 1",
                (f"%{q.lower()}%",),
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    # === CRM: qiziqishlarni kuzatish, segmentatsiya va CSV eksport ===
    async def track_user_interest(self, user_id: int, tag: str) -> None:
        clean_tag = tag.strip().lower()
        now_iso = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT interest_tags FROM users WHERE user_id = ?", (user_id,)
            ) as cur:
                row = await cur.fetchone()
            if not row:
                return
            existing = [t.strip() for t in (row[0] or "").split(",") if t.strip()]
            if clean_tag and clean_tag not in existing:
                existing.append(clean_tag)
            await db.execute(
                "UPDATE users SET interest_tags = ?, last_active_at = ? WHERE user_id = ?",
                (",".join(existing), now_iso, user_id),
            )
            await db.commit()

    async def get_crm_summary(self) -> dict[str, Any]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT user_id, is_subscribed, reward_claimed, last_test_level, interest_tags FROM users"
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        levels = {"A1": 0, "A2": 0, "B1": 0, "B2": 0, "C1": 0, "NONE": 0}
        interests = {"test": 0, "pronunciation": 0, "live_lessons": 0, "guide": 0, "contest": 0}
        subscribed = 0
        winners = 0

        for r in rows:
            if r["is_subscribed"]:
                subscribed += 1
            if r["reward_claimed"]:
                winners += 1
            lvl = (r.get("last_test_level") or "").upper()
            matched = False
            for code in ("A1", "A2", "B1", "B2", "C1"):
                if lvl.startswith(code):
                    levels[code] += 1
                    matched = True
                    break
            if not matched:
                levels["NONE"] += 1

            tags = {t.strip() for t in (r.get("interest_tags") or "").split(",") if t.strip()}
            for k in interests:
                if k in tags:
                    interests[k] += 1

        return {
            "total": len(rows),
            "subscribed": subscribed,
            "winners": winners,
            "levels": levels,
            "interests": interests,
        }

    async def query_users_by_segment(
        self,
        level_prefix: str | None = None,
        interest_tag: str | None = None,
        subscribed_only: bool = False,
    ) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM users ORDER BY created_at DESC") as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        result: list[dict[str, Any]] = []
        lvl_q = level_prefix.strip().upper() if level_prefix else None
        tag_q = interest_tag.strip().lower() if interest_tag else None

        for r in rows:
            if subscribed_only and not r["is_subscribed"]:
                continue
            if lvl_q:
                user_lvl = (r.get("last_test_level") or "").upper()
                if lvl_q == "NONE":
                    if user_lvl:
                        continue
                elif not user_lvl.startswith(lvl_q):
                    continue
            if tag_q:
                tags = {t.strip().lower() for t in (r.get("interest_tags") or "").split(",") if t.strip()}
                if tag_q not in tags:
                    continue
            result.append(r)
        return result

    async def export_users_csv(self, out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT user_id, username, full_name, is_subscribed, referrals_count,
                       reward_claimed, last_test_level, last_test_score, interest_tags,
                       last_active_at, created_at
                FROM users
                ORDER BY created_at DESC
                """
            ) as cur:
                rows = [dict(r) for r in await cur.fetchall()]

        fieldnames = [
            "user_id", "username", "full_name", "is_subscribed", "referrals_count",
            "reward_claimed", "last_test_level", "last_test_score", "interest_tags",
            "last_active_at", "created_at",
        ]
        with out_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        return out_path

    # === Videodarslar guruhlari va videodarslar ===
    async def add_video_group(self, name: str) -> int:
        clean = name.strip()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT OR IGNORE INTO video_groups (name) VALUES (?)",
                (clean,),
            )
            await db.commit()
            async with db.execute(
                "SELECT id FROM video_groups WHERE LOWER(name) = LOWER(?)", (clean,)
            ) as cur:
                row = await cur.fetchone()
                return int(row[0]) if row else 0

    async def get_video_groups_with_counts(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT vg.id, vg.name, COUNT(vl.id) AS video_count
                FROM video_groups vg
                LEFT JOIN video_lessons vl ON vl.group_id = vg.id
                GROUP BY vg.id, vg.name
                ORDER BY vg.id ASC
                """
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_video_group(self, group_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM video_groups WHERE id = ?", (group_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_video_group(self, group_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM video_lessons WHERE group_id = ?", (group_id,))
            cur = await db.execute("DELETE FROM video_groups WHERE id = ?", (group_id,))
            await db.commit()
            return cur.rowcount > 0

    async def add_video_lesson(
        self,
        group_id: int,
        title: str,
        file_id: str,
        content_type: str = "video",
        description: str = "",
    ) -> int:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                """
                INSERT INTO video_lessons (group_id, title, file_id, content_type, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (group_id, title.strip(), file_id, content_type, description.strip()),
            )
            await db.commit()
            return int(cur.lastrowid)

    async def get_video_lessons(self, group_id: int | None = None) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if group_id is not None:
                async with db.execute(
                    "SELECT * FROM video_lessons WHERE group_id = ? ORDER BY id ASC",
                    (group_id,),
                ) as cur:
                    return [dict(r) for r in await cur.fetchall()]
            async with db.execute(
                """
                SELECT vl.*, vg.name AS group_name
                FROM video_lessons vl
                LEFT JOIN video_groups vg ON vg.id = vl.group_id
                ORDER BY vg.id ASC, vl.id ASC
                """
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]

    async def get_video_lesson(self, lesson_id: int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM video_lessons WHERE id = ?", (lesson_id,)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def delete_video_lesson(self, lesson_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM video_lessons WHERE id = ?", (lesson_id,))
            await db.commit()
            return cur.rowcount > 0
