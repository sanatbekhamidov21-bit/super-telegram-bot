"""Local SQLite (data/bot.db) dagi barcha yuklangan darslar, testlar va foydalanuvchilarni PostgreSQL ga ko'chirish."""

import asyncio
import sqlite3
import sys

from config import load_config
from database.db import Database


async def main() -> None:
    config = load_config()
    db_url = sys.argv[1].strip() if len(sys.argv) > 1 else config.database_url
    if not db_url:
        print("XATO: DATABASE_URL ko'rsatilmagan (.env ga yozing yoki argument sifatida bering).")
        sys.exit(1)

    if not config.db_path.exists():
        print(f"XATO: Local baza topilmadi: {config.db_path}")
        sys.exit(1)

    pg = Database(config.db_path, database_url=db_url)
    await pg.init(
        default_referral_goal=config.referral_goal,
        default_auto_reply=config.auto_reply_enabled,
        default_main_channel_id=config.main_channel_id,
        default_main_channel_url=config.main_channel_url,
        default_private_channel_id=config.private_channel_id,
        default_ai_provider=config.ai_provider,
        default_ai_api_key=config.ai_api_key,
    )

    sq = sqlite3.connect(config.db_path)
    sq.row_factory = sqlite3.Row

    # 1. Settings
    for row in sq.execute("SELECT key, value FROM settings").fetchall():
        await pg.set_setting(row["key"], row["value"])

    # 2. Required channels
    for row in sq.execute("SELECT chat_id, title, invite_url FROM required_channels").fetchall():
        await pg.add_required_channel(row["chat_id"], row["title"], row["invite_url"])

    # 3. Users
    for row in sq.execute("SELECT * FROM users").fetchall():
        await pg._execute(
            """
            INSERT INTO users (
                user_id, username, full_name, referrer_id, is_subscribed,
                referral_counted, referrals_count, reward_claimed, private_invite_link,
                last_test_level, last_test_score, interest_tags, last_active_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (user_id) DO NOTHING
            """,
            (
                row["user_id"],
                row["username"],
                row["full_name"],
                row["referrer_id"],
                row["is_subscribed"],
                row["referral_counted"],
                row["referrals_count"],
                row["reward_claimed"],
                row["private_invite_link"],
                row["last_test_level"],
                row["last_test_score"],
                row["interest_tags"] or "",
                row["last_active_at"],
                row["created_at"],
            ),
        )

    # 4. Video groups & Video lessons
    group_map: dict[int, int] = {}
    for g in sq.execute("SELECT id, name FROM video_groups ORDER BY id ASC").fetchall():
        new_gid = await pg.add_video_group(g["name"])
        group_map[int(g["id"])] = new_gid

    existing_videos = {
        (v["group_id"], v["title"], v["file_id"])
        for v in await pg.get_video_lessons()
    }
    for v in sq.execute("SELECT * FROM video_lessons ORDER BY id ASC").fetchall():
        target_gid = group_map.get(int(v["group_id"]), int(v["group_id"]))
        if (target_gid, v["title"], v["file_id"]) not in existing_videos:
            await pg.add_video_lesson(
                group_id=target_gid,
                title=v["title"],
                file_id=v["file_id"],
                content_type=v["content_type"] or "video",
                description=v["description"] or "",
            )

    # 5. Lessons (Qo'llanma, Daraja testi, Konkurs sovg'alari)
    existing_lessons = {
        (l["title"], l["content_type"], l["file_id"] or "", l["category"] or "reward")
        for l in await pg.get_lessons()
    }
    for l in sq.execute("SELECT * FROM lessons ORDER BY id ASC").fetchall():
        key = (l["title"], l["content_type"], l["file_id"] or "", l["category"] or "reward")
        if key not in existing_lessons:
            await pg.add_lesson(
                title=l["title"],
                content_type=l["content_type"],
                file_id=l["file_id"],
                caption=l["caption"],
                category=l["category"] or "reward",
            )

    # 6. Qo'shimcha test savollari (agar admin paneldan qo'shilgan bo'lsa)
    existing_q = {
        (q["level"].upper(), q["question"])
        for q in await pg.get_test_questions()
    }
    for q in sq.execute("SELECT * FROM test_questions ORDER BY id ASC").fetchall():
        if (q["level"].upper(), q["question"]) not in existing_q:
            await pg.add_test_question(
                level=q["level"],
                question=q["question"],
                option_a=q["option_a"],
                option_b=q["option_b"],
                option_c=q["option_c"],
                option_d=q["option_d"],
                correct_option=q["correct_option"],
            )

    sq.close()
    stats = await pg.get_stats()
    vgroups = await pg.get_video_groups_with_counts()
    qcounts = await pg.get_test_question_counts_by_level()
    await pg.close()
    print("MIGRATION_OK:", {"stats": stats, "video_groups": vgroups, "test_counts": qcounts})


if __name__ == "__main__":
    asyncio.run(main())
