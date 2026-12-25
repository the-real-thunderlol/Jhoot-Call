"""Job and slot controller, and the door the app's calls come in through.

The app opens a WebSocket (through the API, port 80) and streams its microphone.
For each one the controller asks Asterisk to open an AudioSocket channel back to
it, and pipes audio between the two. Asterisk then runs the call: it answers,
this controller submits the job and checks for a slot, and the call is
redirected to a child's live session or played the "slots not available" recording.
"""
import asyncio
import json
import logging
import os
import uuid

import aiohttp
from aiohttp import web
import redis.asyncio as redis

import slots

ARI_URL = os.environ.get("ARI_URL", "http://127.0.0.1:8088")
ARI_USER = os.environ.get("ARI_USER", "jhoot")
ARI_PASSWORD = os.environ["ARI_PASSWORD"]
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
CALL_PORT = int(os.environ.get("CALL_PORT", "8090"))
LINE_PORT = int(os.environ.get("LINE_PORT", "9093"))
# Where Asterisk reaches this controller's AudioSocket listener.
BRIDGE_ADDR = os.environ.get("BRIDGE_ADDR", f"controller:{LINE_PORT}")
APP = "jhoot"
RECORDING = "sound:slots-not-available"
KIND_HANGUP, KIND_UUID, KIND_AUDIO = 0x00, 0x01, 0x10

CONTENT = json.load(open(os.environ.get("CONTENT_FILE", "/content/scams.json"), encoding="utf-8"))
CODES = {s["code"]: s["id"] for s in CONTENT["scams"]}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("controller")


class Controller:
    def __init__(self):
        self.http = None
        self.redis = redis.from_url(REDIS_URL, decode_responses=True)
        self.playbacks = {}  # playback id -> future
        self.tasks = set()
        self.calls = {}      # call id -> (app websocket, its handler task)
        self.lines = {}      # call id -> stream writer towards Asterisk

    async def ari(self, method, path, **params):
        async with self.http.request(method, f"{ARI_URL}/ari{path}", params=params) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"ARI {method} {path} -> {resp.status}")
            return await resp.json() if resp.content_type == "application/json" else None

    # ---------- App side: WebSocket in, AudioSocket to Asterisk ----------

    async def app_call(self, request):
        """One app call. Binary messages are 20 ms of 16-bit 8 kHz mono audio, both ways."""
        code = request.match_info["code"]
        # compress=False: audio does not compress, so deflate would only add delay and CPU.
        ws = web.WebSocketResponse(heartbeat=20, max_msg_size=65536, compress=False)
        await ws.prepare(request)
        if code not in CODES:
            await ws.close()
            return ws
        call_id = str(uuid.uuid4())
        self.calls[call_id] = (ws, asyncio.current_task())
        try:
            # Asterisk opens an AudioSocket channel back to line() below and starts the call.
            # formats=slin pins the line to 16-bit 8 kHz; left alone, Asterisk may pick a higher rate.
            await self.ari(
                "POST", "/channels",
                endpoint=f"AudioSocket/{BRIDGE_ADDR}/{call_id}", app=APP, appArgs=code, formats="slin",
            )
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.BINARY:
                    continue
                line = self.lines.get(call_id)
                if line:
                    line.write(bytes([KIND_AUDIO]) + len(msg.data).to_bytes(2, "big") + msg.data)
                    await line.drain()
        except asyncio.CancelledError:
            pass  # Asterisk ended the call
        except Exception as exc:
            log.info("app call ended: %s", exc)
        finally:
            self.calls.pop(call_id, None)
            line = self.lines.pop(call_id, None)
            if line:
                try:
                    line.write(bytes([KIND_HANGUP, 0, 0]))
                    line.close()
                except Exception:
                    pass
            await ws.close()
        return ws

    async def line(self, reader, writer):
        """Asterisk's AudioSocket connection for one app call."""
        call_id = None
        try:
            head = await reader.readexactly(3)
            body = await reader.readexactly(int.from_bytes(head[1:], "big"))
            if head[0] != KIND_UUID:
                return
            call_id = str(uuid.UUID(bytes=body))
            if call_id not in self.calls:
                return
            ws = self.calls[call_id][0]
            self.lines[call_id] = writer
            while True:
                head = await reader.readexactly(3)
                body = await reader.readexactly(int.from_bytes(head[1:], "big"))
                if head[0] == KIND_HANGUP:
                    break
                if head[0] == KIND_AUDIO and not ws.closed:
                    await ws.send_bytes(body)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.lines.pop(call_id, None)
            writer.close()
            call = self.calls.get(call_id)
            if call:
                call[1].cancel()  # hang up on the app

    # ---------- Asterisk side: job, slot, redirect ----------

    async def handle_call(self, channel, code):
        job = slot = None
        redirected = False
        try:
            await self.ari("POST", f"/channels/{channel}/answer")
            scam = CODES.get(code)
            if not scam:
                await self.ari("DELETE", f"/channels/{channel}")
                return

            # Submit the call as a job and check for a slot while the caller waits on the line.
            # (No hold music: Asterisk sends it in a burst that overflows the app's audio line.)
            job = str(uuid.uuid4())
            await self.redis.hset(f"job:{job}", mapping={"scam": scam})
            await self.redis.expire(f"job:{job}", slots.JOB_TTL)
            slot = await slots.claim(self.redis, job)

            if slot:
                addr, key = slot
                await self.redis.hset(f"job:{job}", "slot", key)
                await self.ari("POST", f"/channels/{channel}/variable", variable="JOB_ID", value=job)
                await self.ari("POST", f"/channels/{channel}/variable", variable="AGENT_ADDR", value=addr)
                await self.ari("POST", f"/channels/{channel}/continue", context="live", extension="s", priority="1")
                redirected = True
                log.info("job %s scam %s -> %s", job, scam, addr)
            else:
                log.info("job %s scam %s -> no slot", job, scam)
                playback = str(uuid.uuid4())
                done = self.playbacks[playback] = asyncio.get_running_loop().create_future()
                await self.ari("POST", f"/channels/{channel}/play/{playback}", media=RECORDING)
                try:
                    await asyncio.wait_for(done, 60)
                finally:
                    self.playbacks.pop(playback, None)
                await self.ari("DELETE", f"/channels/{channel}")
        except Exception as exc:  # caller hung up or Asterisk refused a request
            log.info("call ended early: %s", exc)
        finally:
            if job and not redirected:
                if slot:
                    await slots.release(self.redis, slot[1], job)
                await self.redis.delete(f"job:{job}")

    def on_event(self, event):
        kind = event.get("type")
        if kind == "StasisStart":
            code = (event.get("args") or [""])[0]
            task = asyncio.create_task(self.handle_call(event["channel"]["id"], code))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        elif kind == "PlaybackFinished":
            done = self.playbacks.get(event["playback"]["id"])
            if done and not done.done():
                done.set_result(True)

    async def run(self):
        site = web.Application()
        site.router.add_get("/call/{code}", self.app_call)
        runner = web.AppRunner(site)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", CALL_PORT).start()
        await asyncio.start_server(self.line, "0.0.0.0", LINE_PORT)

        async with aiohttp.ClientSession(auth=aiohttp.BasicAuth(ARI_USER, ARI_PASSWORD)) as self.http:
            while True:
                try:
                    async with self.http.ws_connect(
                        f"{ARI_URL}/ari/events", params={"app": APP}, heartbeat=20
                    ) as ws:
                        log.info("connected to Asterisk")
                        async for msg in ws:
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                self.on_event(json.loads(msg.data))
                except Exception as exc:
                    log.info("Asterisk not reachable: %s", exc)
                await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(Controller().run())
