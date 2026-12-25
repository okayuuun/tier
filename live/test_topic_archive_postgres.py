"""Neon/PostgreSQL persistence regression for the global shared topic bank."""
import asyncio
import json
import os

# This is a dedicated disposable CI service, NEVER the Render production DB.
os.environ["ROOM_DATABASE_URL"]=os.environ["TEST_ROOM_DATABASE_URL"]

from aiohttp.test_utils import TestClient, TestServer
import server
from topic_archive import ARCHIVE, TopicArchive
from room_store import store as ROOM_STORE


async def main():
    server.ROOMS.clear()
    async with TestClient(TestServer(server.app)) as client:
        assert ARCHIVE.durable, "Test needs a real PostgreSQL pool"
        async with ROOM_STORE.pool.acquire() as conn:
            await conn.execute("DELETE FROM nakami_shared_topic_archive")

        example={"title":"将来行きたい場所",
                 "items":["北海道","福岡","東京","沖縄","京都"]}
        extra={"title":"ゲームの好きな部分",
               "items":["世界観","音楽","物語","操作感","登場人物"]}
        # Each separate successful submission must create a record, even if
        # the text repeats across players, games or later sessions.
        await ARCHIVE.record("tier",example)
        await ARCHIVE.record("tier",example)
        await ARCHIVE.record("tier",extra)
        values=await ARCHIVE.draw("tier")
        assert values["count"]==3 and values["durable"]
        assert values["config"] in (example,extra)

        from_next_instance=TopicArchive()
        sample=await from_next_instance.draw("tier")
        assert sample["count"]==3, "Archive must not live only in Python memory"
        assert sample["config"] in (example,extra)
        other=await from_next_instance.draw("tier",exclude=sample["archiveId"])
        assert other["archiveId"] != sample["archiveId"]

        # Stored archives must be independent of a completed/expired room.
        server.ROOMS.clear()
        assert (await from_next_instance.draw("tier"))["count"]==3
        async with ROOM_STORE.pool.acquire() as conn:
            rows=await conn.fetch("""
                SELECT game,payload FROM nakami_shared_topic_archive
                ORDER BY id
            """)
            assert len(rows)==3
            assert [json.loads(r["payload"]) for r in rows]==[example,example,extra]
            assert all(r["game"]=="tier" for r in rows)
            await conn.execute("DELETE FROM nakami_shared_topic_archive")

    print("PASS: Neon archives all topics across users and room expiry without author secrets")


if __name__=="__main__":
    asyncio.run(main())
