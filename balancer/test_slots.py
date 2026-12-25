"""Checks the slot script against a real Redis: spreading, no double booking, release, dead children."""
import asyncio
import json
import os

import redis.asyncio as redis

import slots


async def add_child(r, name, n):
    await r.hset("agents", name, json.dumps({"addr": f"{name}:9092", "slots": n}))
    await r.set(f"alive:{name}", 1, ex=15)


async def main():
    r = redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await r.flushdb()

    assert await slots.claim(r, "j0") is None, "no children -> no slot"

    await add_child(r, "child-a", 2)
    await add_child(r, "child-b", 2)

    # 50 calls at once for 4 slots: exactly 4 win, and no slot is handed out twice.
    results = await asyncio.gather(*(slots.claim(r, f"job{i}") for i in range(50)))
    won = [x for x in results if x]
    assert len(won) == 4, won
    assert len({key for _, key in won}) == 4, won
    per_child = sorted(sum(1 for addr, _ in won if addr.startswith(c)) for c in ("child-a", "child-b"))
    assert per_child == [2, 2], per_child

    assert await slots.claim(r, "late") is None, "all slots full"

    # Release frees the slot only for the job that holds it.
    addr, key = won[0]
    await slots.release(r, key, "someone-else")
    assert await slots.claim(r, "late") is None
    await slots.release(r, key, await r.get(key))
    assert await slots.claim(r, "late") == (addr, key)

    # Calls go to the child with the most free slots.
    await r.flushdb()
    await add_child(r, "child-a", 2)
    await add_child(r, "child-b", 2)
    first = await slots.claim(r, "x1")
    second = await slots.claim(r, "x2")
    assert first[0] != second[0], (first, second)

    # A child that stopped sending heartbeats gets no calls.
    await r.flushdb()
    await add_child(r, "child-a", 1)
    await r.delete("alive:child-a")
    assert await slots.claim(r, "y1") is None
    assert not await r.hexists("agents", "child-a")

    await r.flushdb()
    print("slots: all checks passed")


asyncio.run(main())
