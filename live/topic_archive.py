"""Shared anonymous topic archive for creator-authored multiplayer questions.

Unlike temporary game room snapshots, the topic archive has no time-based
retention: every successful topic submission is an independent record.
Only validated public prompts/options are retained. No player identifiers,
room codes, private answers, chat, or resume tokens are stored here.

Neon/PostgreSQL: durable across restarts. Without configured PostgreSQL,
memory fallback is explicitly reported to users and ends at restart.
"""
import asyncio
import copy
import json
import secrets
import time

from room_store import store as ROOM_STORE

SUPPORTED = frozenset({"tier", "quiz", "either", "value"})


class TopicArchive:
    def __init__(self):
        self.memory = []
        self.lock = asyncio.Lock()

    @property
    def durable(self):
        return ROOM_STORE.enabled and ROOM_STORE.pool is not None

    async def start(self):
        if not self.durable:
            return
        async with ROOM_STORE.pool.acquire() as conn:
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS nakami_shared_topic_archive (
                    id BIGSERIAL PRIMARY KEY,
                    game TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at DOUBLE PRECISION NOT NULL
                )
            """)
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS nakami_shared_topic_archive_game
                ON nakami_shared_topic_archive(game, id)
            """)

    async def record(self, game, config):
        if game not in SUPPORTED or not isinstance(config, dict):
            raise ValueError("保存できないお題形式です")
        # Always detach incoming mutable room content. Call only after the
        # existing server's game-specific validation has finished.
        payload = json.dumps(config, ensure_ascii=False, separators=(",", ":"))
        if len(payload.encode("utf-8")) > 16000:
            raise ValueError("お題が長すぎるため記録できません")
        now = time.time()
        if self.durable:
            async with ROOM_STORE.pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO nakami_shared_topic_archive(game, payload, created_at)
                    VALUES ($1, $2, $3)
                """, game, payload, now)
        else:
            async with self.lock:
                self.memory.append({"id": len(self.memory)+1, "game": game,
                                    "payload": payload, "created_at": now})

    async def draw(self, game, exclude=None):
        if game not in SUPPORTED:
            raise ValueError("このゲームにはお題帳がありません")
        if self.durable:
            async with ROOM_STORE.pool.acquire() as conn:
                # Prefer a different entry when the user draws again.
                row = await conn.fetchrow("""
                    SELECT id, payload FROM nakami_shared_topic_archive
                    WHERE game=$1 AND ($2::bigint IS NULL OR id<>$2)
                    ORDER BY random() LIMIT 1
                """, game, exclude if isinstance(exclude,int) and exclude>0 else None)
                if row is None:
                    row = await conn.fetchrow("""
                        SELECT id,payload FROM nakami_shared_topic_archive
                        WHERE game=$1 ORDER BY random() LIMIT 1
                    """, game)
                count = await conn.fetchval("""
                    SELECT COUNT(*) FROM nakami_shared_topic_archive WHERE game=$1
                """, game)
        else:
            async with self.lock:
                matching = [row for row in self.memory if row["game"] == game]
                other = [row for row in matching if row["id"] != exclude]
                row = secrets.choice(other or matching) if matching else None
                count = len(matching)
        return {"config": copy.deepcopy(json.loads(row["payload"])) if row else None,
                "archiveId": row["id"] if row else None,
                "count": count, "durable": self.durable}


ARCHIVE = TopicArchive()
