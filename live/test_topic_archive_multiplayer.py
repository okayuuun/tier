"""Full multiplayer WebSocket tests for the shared topic archive mode.

Every accepted player-authored topic is archived separately. The historic
entries can later be drawn to make a new/editable question set; no creator's
identity, private answer, or room code is stored in the archive.
"""
import asyncio
import json
from aiohttp.test_utils import TestClient, TestServer
import server
from topic_archive import ARCHIVE


async def receive(ws, expected):
    for _ in range(20):
        msg=await asyncio.wait_for(ws.receive_json(), 6)
        if msg.get("type")=="error":
            raise AssertionError(str(msg))
        if msg.get("type")==expected:
            return msg
    raise AssertionError("Did not receive "+expected)


def tier(title):
    return {"title":title,"items":["春","夏","秋","冬","夜"]}


async def main():
    server.ROOMS.clear()
    ARCHIVE.memory.clear()
    # Legacy examples still work when no one has contributed a saved topic.
    empty = await ARCHIVE.draw("tier")
    assert empty["config"] is None and empty["count"] == 0
    assert not empty["durable"]
    async with TestClient(TestServer(server.app)) as client:
        first=await client.ws_connect("/ws")
        await first.send_json({"type":"create","name":"主催者",
                               "sid":"shared_archive_owner_123"})
        created=await receive(first,"state")
        code=created["room"]["code"]
        second=await client.ws_connect("/ws")
        await second.send_json({"type":"join","code":code,
                                "name":"友人","sid":"shared_archive_guest_456"})
        await receive(second,"state")
        await receive(first,"state")
        await first.send_json({"type":"configure","game":"tier",
                               "tierMode":"archive"})
        lobby=await receive(first,"state")
        assert lobby["room"]["tierMode"]=="archive"
        await receive(second,"state")
        await first.send_json({"type":"start"})
        start=await receive(first,"state")
        assert start["room"]["phase"]=="compose"
        assert start["room"]["tierMode"]=="archive"
        await receive(second,"state")

        # A newly created site has no archive; give a bundled example.
        await first.send_json({"type":"archive_example"})
        example=await receive(first,"example")
        assert example["source"]=="built-in"
        assert example["archiveCount"]==0
        assert len(example["config"]["items"])==5

        await first.send_json({"type":"topic","config":tier("友達と行きたい場所")})
        state1=await receive(first,"state")
        assert state1["room"]["topicCount"]==1
        await receive(second,"state")
        recorded=await ARCHIVE.draw("tier")
        assert recorded["count"]==1
        assert recorded["config"]==tier("友達と行きたい場所")
        assert "主催者" not in json.dumps(recorded,ensure_ascii=False)
        assert "sid" not in json.dumps(recorded)
        assert "truth" not in json.dumps(recorded)

        # The same participant cannot overwrite their accepted topic.
        await first.send_json({"type":"topic","config":tier("上書きできない")})
        failed=await first.receive_json()
        assert failed["type"]=="error"
        assert "提出済み" in failed["message"]
        assert (await ARCHIVE.draw("tier"))["count"]==1

        await second.send_json({"type":"archive_example"})
        historical=await receive(second,"example")
        assert historical["source"]=="archive"
        assert historical["config"]["title"]=="友達と行きたい場所"
        assert historical["archiveCount"]==1

        await second.send_json({"type":"topic","config":tier("好きなゲームをランク付け")})
        done=await receive(first,"state")
        assert done["room"]["phase"]=="answer"
        await receive(second,"state")
        archive=await ARCHIVE.draw("tier", exclude=historical["archiveId"])
        assert archive["count"]==2
        assert archive["config"]["title"]=="好きなゲームをランク付け"

        # Other compose games share the same archive backend, but their
        # questions and choices are never mixed with Tier content.
        for game, size in (("either",2),("value",3),("quiz",4)):
            qs=[{"q":"Q"+str(i),"options":["選択肢"+str(j)
                      for j in range(size)]} for i in range(5)]
            payload=server.valid_config(game,{"qs":qs})
            await ARCHIVE.record(game,payload)
            result=await ARCHIVE.draw(game)
            assert result["count"]==1 and result["config"]["qs"]==qs
            assert (await ARCHIVE.draw("tier"))["count"]==2

        await first.close()
        await second.close()
    server.ROOMS.clear()
    ARCHIVE.memory.clear()
    print("PASS: all submitted topics archived; ranked creator data excluded; historical prompts redrawn")


if __name__=="__main__":
    asyncio.run(main())
