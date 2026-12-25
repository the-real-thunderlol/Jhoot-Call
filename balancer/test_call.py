"""Places a call the way the app does and reports what came back.
Run inside the api container:  docker exec -i jhoot-api-1 python - < tests/test_call.py
Optional: URL=ws://host:port/call/1  SECONDS=15
"""
import asyncio
import audioop
import os
import time

import aiohttp

URL = os.environ.get("URL", "ws://127.0.0.1:8000/call/1")
SECONDS = float(os.environ.get("SECONDS", "15"))
SILENCE = b"\0" * 320  # 20 ms of 16-bit 8 kHz mono


async def main():
    got = loud = 0
    start = time.monotonic()
    async with aiohttp.ClientSession() as session, session.ws_connect(URL) as ws:
        async def microphone():
            while True:
                await ws.send_bytes(SILENCE)
                await asyncio.sleep(0.02)

        mic = asyncio.create_task(microphone())
        try:
            while time.monotonic() - start < SECONDS:
                try:
                    msg = await asyncio.wait_for(ws.receive(), 1)
                except asyncio.TimeoutError:
                    continue
                if msg.type != aiohttp.WSMsgType.BINARY:
                    print("server ended the call after %.1fs" % (time.monotonic() - start))
                    break
                got += len(msg.data)
                if audioop.rms(msg.data, 2) > 300:
                    loud += len(msg.data)
        finally:
            mic.cancel()
    print("received %.1fs of audio, %.1fs of it speech or music" % (got / 16000, loud / 16000))
    assert loud > 16000, "expected at least one second of sound"
    print("call test passed")


asyncio.run(main())
