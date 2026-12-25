"""Holds a whole spoken conversation with the fake scammer over the real call path.
The trainee's lines are synthesised (or read from a file), sent as call audio, and the scammer's
spoken replies are recorded. After the call they are transcribed so the exchange can be read.
Nothing is transcribed during the call, so the test does not slow the replies it is timing.
Run inside the agent container:
  python test_conversation.py            (URL=ws://46.62.175.121/call/1)
"""
import asyncio
import audioop
import os
import time

import aiohttp

URL = os.environ.get("URL", "ws://controller:8090/call/1")
SPEECH = os.environ.get("SPEECH_URL", "http://127.0.0.1:8001")
TRAINEE = [
    "جی بولیں۔",
    "کیا؟ مجھے سمجھ نہیں آئی، دوبارہ بتائیں۔",
    "@/tmp/english1.pcm|Who are you? I don't trust this call.",  # English, from a recorded file
    "میرا نام احمد رضا ہے۔",
    "میں اپنا کوڈ کسی کو نہیں بتاؤں گا۔",
    "میں بینک خود جا کر پوچھ لوں گا۔",
]
SILENCE = b"\0" * 320


async def main():
    async with aiohttp.ClientSession() as s:
        async def tts(text):
            async with s.post(f"{SPEECH}/tts", json={"text": text}) as r:
                return await r.read()

        async def stt(pcm):
            async with s.post(f"{SPEECH}/stt", params={"rate": 8000}, data=pcm) as r:
                return (await r.json())["text"]

        clips = []
        for line in TRAINEE:
            if line.startswith("@"):  # ready-made 8 kHz 16-bit audio, e.g. English speech
                clips.append(open(line[1:].split("|")[0], "rb").read())
            else:
                clips.append(await tts(line))
        outgoing = asyncio.Queue()
        heard = bytearray()
        state = {"last_loud": time.monotonic(), "first_loud": None, "ended": False}

        async with s.ws_connect(URL) as ws:
            async def microphone():
                while True:
                    chunk = outgoing.get_nowait() if not outgoing.empty() else SILENCE
                    await ws.send_bytes(chunk)
                    await asyncio.sleep(0.02)

            async def speaker():
                async for msg in ws:
                    if msg.type != aiohttp.WSMsgType.BINARY:
                        break
                    heard.extend(msg.data)
                    if audioop.rms(msg.data, 2) > 300:
                        state["last_loud"] = time.monotonic()
                        state["first_loud"] = state["first_loud"] or time.monotonic()
                state["ended"] = True

            async def scammer_turn(limit=60):
                """Waits until the scammer has spoken and then been quiet for 2.5 s. Returns the audio."""
                del heard[:]
                state["first_loud"] = None
                start = time.monotonic()
                while time.monotonic() - start < limit and not state["ended"]:
                    await asyncio.sleep(0.05)
                    if state["first_loud"] and time.monotonic() - state["last_loud"] > 2.5:
                        break
                return bytes(heard), state["first_loud"]

            mic = asyncio.create_task(microphone())
            spk = asyncio.create_task(speaker())
            turns = [("(call connects)", 0, await scammer_turn())]
            for line, clip in zip(TRAINEE, clips):
                if state["ended"]:
                    break
                for i in range(0, len(clip), 320):
                    outgoing.put_nowait(clip[i:i + 320].ljust(320, b"\0"))
                stopped = time.monotonic() + len(clip) / 16000
                turns.append((line.split("|")[-1], stopped, await scammer_turn()))
            mic.cancel()
            spk.cancel()

        waits = []
        for line, stopped, (audio, first) in turns:
            print("TRAINEE:", line)
            if not first:
                print("SCAMMER: (nothing)")
                continue
            wait = first - stopped if stopped else None
            if wait is not None:
                waits.append(wait)
            print("SCAMMER (%s%.0fs of audio): %s" % ("spoke %.1fs after the trainee stopped, " % wait if wait is not None else "", len(audio) / 16000, await stt(audio)))
        if waits:
            print("REPLY WAIT heard by the caller: min %.1fs, average %.1fs, max %.1fs" % (min(waits), sum(waits) / len(waits), max(waits)))


asyncio.run(main())
