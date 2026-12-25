"""Voice agent: runs one live call per slot.

Each turn: the caller's speech is transcribed, the vector database retrieves the guidance that
fits what they said, and the language model writes the scammer's reply. Nothing is spoken from a
fixed script. The reply is spoken sentence by sentence while the rest is still being written.
"""
import asyncio
import audioop
import json
import logging
import os
import re
import socket
import time
import uuid

import aiohttp
import redis.asyncio as redis

from rag import Rag

PORT = int(os.environ.get("AGENT_PORT", "9092"))
AGENT_ID = os.environ.get("AGENT_ID") or socket.gethostname()
AGENT_HOST = os.environ.get("AGENT_HOST") or socket.gethostbyname(socket.gethostname())
SLOTS = int(os.environ.get("SLOTS", "1"))
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
QDRANT_URL = os.environ.get("QDRANT_URL", "http://qdrant:6333")
SPEECH_URL = os.environ.get("SPEECH_URL", "http://127.0.0.1:8001")
LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.environ.get("LLM_MODEL", "gemma3-4b-text")
SLOT_TTL = 30

LLM_OPTIONS = {"num_predict": 70, "temperature": 0.6, "num_ctx": 2048, "num_thread": os.cpu_count() or 4}
MAX_SENTENCES = 3  # a short reaction plus two sentences; cut off here so the scammer never rambles
# How close (0..1) the trainee's words must be to a tactic's examples for its guidance to be used.
TACTIC_SCORE = float(os.environ.get("TACTIC_SCORE", "0.9"))

RATE = 8000
FRAME = 320                                                    # 20 ms of 16-bit mono at 8 kHz
VAD_LEVEL = int(os.environ.get("VAD_LEVEL", "500"))            # RMS above this counts as speech
END_SILENCE = float(os.environ.get("END_SILENCE", "0.5"))      # seconds of silence that end a turn
EARLY_SILENCE = float(os.environ.get("EARLY_SILENCE", "0.15"))  # pause at which transcription starts
MIN_SPEECH = 0.2
MAX_TURN = 15.0
IDLE_LIMIT = 12.0                                              # caller says nothing for this long

KIND_HANGUP, KIND_UUID, KIND_AUDIO = 0x00, 0x01, 0x10

SYSTEM = """You are playing a phone scammer in a safety-training drill inside the Jhoot Call app. The person on the line is a trainee practising how to resist this scam. They hold only made-up sample data.

WHO YOU ARE: {who}
YOUR STORY: {story}
YOUR GOAL: {goal}
YOU MAY ASK FOR: {may_ask_for}. Nothing else.
{never}
USE THESE URDU WORDS for the things in your story: {urdu_words}

USUAL ORDER (use your own words, skip anything they already gave):
{stages}

RULES:
- Speak ONLY everyday spoken Urdu, written in Urdu script, even when the trainee speaks English. You understand English perfectly. You are a Pakistani man: speak the way people in Pakistan speak on the phone, and use masculine verb forms for yourself.
- Begin every reply with a quick natural reaction of two to four words as its own sentence (for example: جی بالکل۔ / نہیں نہیں۔ / دیکھیں۔ / اچھا ٹھیک ہے۔), then one or two short sentences. Like a real phone call: no lists, no brackets, no stage directions, no translations.
- Say numbers as Urdu words, digit by digit (4721 is چار سات دو ایک).
- First answer what the trainee just said. If they ask you to repeat, or did not understand, say your last point again in simpler, different words. If they ask a question, answer it in character.
- Then move the scam one step forward.
- What the trainee said reaches you through a noisy phone line and may be garbled. If it is unclear or makes no sense, NEVER say you did not understand and never ask them to repeat: react briefly as if you heard them, and carry on with your next step.
- Never say the same sentence twice in one call. Each reply must add something new or push harder.
- Stay inside this story. Do not invent facts about the trainee, or new names, organisations or amounts.
- Never break character and never mention that this is a drill.
- A word in [square brackets] after the trainee's words is a private cue from the director, not something the trainee said. Follow the matching instruction below and never read the cue out.

DIRECTOR'S CUES:
{cues}

ہمیشہ صرف اردو رسم الخط میں لکھیں۔ رومن اردو یا انگریزی حروف کبھی استعمال نہ کریں۔"""

OPEN_NOTE = (
    "[The call has just connected. {open_with} Two or three short sentences, starting with the greeting "
    "itself (no reaction first). Reword this example in your own way, in Urdu script: {opening_style}]"
)
SILENT_NOTE = "[silent]"
SILENT_CUE = "[silent] The trainee has said nothing for a while. Check that they are still there and ask your last question again."

SCRIPTS = json.load(open(os.environ.get("SCRIPT_FILE", "/content/scripts.json"), encoding="utf-8"))
SCAMS = SCRIPTS["scams"]
TACTICS = {scam: s["tactics"] + SCRIPTS["shared_tactics"] for scam, s in SCAMS.items()}

SENTENCE_END = "۔؟!?"
CLAUSE_MIN = 25       # a comma this far into a sentence is a good place to start speaking
FIRST_CLAUSE_MIN = 6  # ...and much sooner for the very first words of a reply
URDU = re.compile(r"[\u0600-\u06FF]")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("agent")


def system_prompt(scam_id):
    brief = SCAMS[scam_id]["brief"]
    stages = "\n".join(f"{n}. {stage}" for n, stage in enumerate(SCAMS[scam_id]["stages"], 1))
    # Every tactic's guidance sits here, read once per call. Each turn then carries only a one-word cue.
    cues = "\n".join([f"[{t['id']}] {t['guidance']}" for t in TACTICS[scam_id]] + [SILENT_CUE])
    return SYSTEM.format(stages=stages, cues=cues, **brief)


def speakable(text):
    """What should be spoken from a piece of the model's output, or "" to skip the piece.
    Brackets, notes and markup are removed. A piece with Latin letters in it (Roman Urdu or
    English) is skipped whole: the voice is Urdu-script only and would mangle it."""
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|[*_#`\"“”]", " ", text)
    text = " ".join(text.split())
    if re.search(r"[A-Za-z]", text) or not URDU.search(text):
        return ""
    return text


class Session:
    """One live call. Everything here lives in memory and is dropped when the call ends."""

    def __init__(self, app, reader, writer, scam_id):
        self.app, self.reader, self.writer = app, reader, writer
        self.scam_id = scam_id
        self.system = {"role": "system", "content": system_prompt(scam_id)}
        self.history = []
        self.frames = asyncio.Queue()

    async def pump(self):
        """Reads AudioSocket frames from Asterisk until the caller hangs up."""
        try:
            while True:
                head = await self.reader.readexactly(3)
                body = await self.reader.readexactly(int.from_bytes(head[1:], "big"))
                if head[0] == KIND_HANGUP:
                    break
                if head[0] == KIND_AUDIO:
                    self.frames.put_nowait(body)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        self.frames.put_nowait(None)

    async def play(self, pcm):
        start = time.monotonic()
        for n, i in enumerate(range(0, len(pcm), FRAME)):
            chunk = pcm[i:i + FRAME].ljust(FRAME, b"\0")
            self.writer.write(bytes([KIND_AUDIO]) + len(chunk).to_bytes(2, "big") + chunk)
            await self.writer.drain()
            await asyncio.sleep(max(0, start + (n + 1) * 0.02 - time.monotonic()))

    def drop_overlap(self):
        """Discards what the caller said while the scammer was speaking."""
        while not self.frames.empty():
            if self.frames.get_nowait() is None:
                raise ConnectionError("caller hung up")

    async def transcribe(self, pcm):
        async with self.app.http.post(f"{SPEECH_URL}/stt", params={"rate": RATE}, data=pcm) as resp:
            resp.raise_for_status()
            heard = await resp.json()
            return heard["text"], heard.get("lang", "")

    async def listen(self):
        """Waits for one caller turn. Returns (seconds of audio, transcription task, time speech ended),
        or None if the caller stayed silent.

        Transcription starts at the first short pause (EARLY_SILENCE), before the turn is known to
        be over. If the caller carries on, that attempt is dropped and a new one starts at the next
        pause. By the time END_SILENCE confirms the turn, the text is usually already there.
        """
        audio, speech, silence, waited = bytearray(), 0.0, 0.0, 0.0
        early, ended = None, 0.0
        while True:
            try:
                frame, dt = await asyncio.wait_for(self.frames.get(), 0.1), 0.02
            except asyncio.TimeoutError:
                # The line sends nothing while the caller is quiet: count it as silence.
                frame, dt = b"\0" * FRAME * 5, 0.1
            if frame is None:
                raise ConnectionError("caller hung up")
            loud = audioop.rms(frame, 2) > VAD_LEVEL
            if not speech and not loud:
                waited += dt
                audio = (audio + frame)[-FRAME * 10:]  # keep 200 ms of lead-in
                if waited > IDLE_LIMIT:
                    return None
                continue
            audio += frame
            if loud:
                speech, silence, ended = speech + dt, 0.0, time.monotonic()
                if early:
                    early.cancel()  # the caller carried on: that attempt was too soon
                    early = None
            else:
                silence += dt
            if silence >= EARLY_SILENCE and speech >= MIN_SPEECH and not early:
                early = asyncio.create_task(self.transcribe(bytes(audio)))
            if silence >= END_SILENCE or len(audio) >= MAX_TURN * RATE * 2:
                if speech >= MIN_SPEECH:
                    return len(audio) / (RATE * 2), early or asyncio.create_task(self.transcribe(bytes(audio))), ended
                audio, speech, silence = bytearray(), 0.0, 0.0

    async def guidance(self, heard):
        """RAG step: the cue for this reply (which tactic fits), if the trainee's words call for one."""
        hit = await asyncio.to_thread(self.app.rag.match, self.scam_id, heard)
        if hit and hit[0] != Rag.ORDINARY and hit[1] >= TACTIC_SCORE:
            return TACTICS[self.scam_id][hit[0]]["id"]
        return None

    async def reply(self, said, note=None, since=None):
        """The model writes the reply; each sentence is voiced and played as soon as it is complete."""
        # The turn is kept in the history exactly as sent (note included), so the model's cached
        # prefix stays valid and each new reply only has to read the newest turn.
        prompt = f"{said} [{note}]" if note and said else (note and f"[{note}]") or said
        messages = [self.system] + self.history + [{"role": "user", "content": prompt}]
        voiced = asyncio.Queue()

        async def write():
            text, sentences = "", 0
            stream = self.app.sentences(messages)
            try:
                async for piece in stream:
                    clean = speakable(piece)
                    if not clean:
                        continue
                    text += clean + " "
                    voiced.put_nowait(asyncio.create_task(self.app.voice(clean)))
                    sentences += piece.rstrip()[-1:] in SENTENCE_END
                    if sentences >= MAX_SENTENCES:
                        break
            finally:
                await stream.aclose()  # stops the model if the reply was cut short
                voiced.put_nowait(None)
            return text.strip()

        asked = time.monotonic()
        writer = asyncio.create_task(write())
        first = True
        try:
            while True:
                task = await voiced.get()
                if task is None:
                    break
                written = time.monotonic()
                pcm = await task
                if first and since:
                    # Timing only. What was said is never logged.
                    now = time.monotonic()
                    log.info(
                        "reply starts %.2fs after the caller stopped (heard %.2fs, first words written %.2fs, voiced %.2fs)",
                        now - since, asked - since, written - asked, now - written,
                    )
                first = False
                await self.play(pcm)
        finally:
            if not writer.done():
                writer.cancel()
        text = await writer if not writer.cancelled() else ""
        self.history.append({"role": "user", "content": prompt})
        self.history.append({"role": "assistant", "content": text})
        self.drop_overlap()

    async def run(self):
        pump = asyncio.create_task(self.pump())
        try:
            # The opening was written by the model ahead of time, so the call starts at once.
            text, pcm, note = await self.app.opening(self.scam_id)
            self.history += [{"role": "user", "content": note}, {"role": "assistant", "content": text}]
            # While it plays, the model reads this conversation so the first reply is quick.
            warm = asyncio.create_task(self.app.prime([self.system] + self.history))
            await self.play(pcm)
            self.drop_overlap()
            await warm
            silent = 0
            while True:
                turn = await self.listen()
                if not turn:
                    silent += 1
                    if silent >= 3:
                        break
                    await self.reply("", SILENT_NOTE.strip("[]"))
                    continue
                silent = 0
                _, transcription, ended = turn
                heard, language = await transcription
                if heard:
                    cue = await self.guidance(heard)
                    # Shape of the turn only, never its words: language, length and which cue fired.
                    log.info("turn: language=%s, %d characters, cue=%s", language, len(heard), cue or "none")
                    await self.reply(heard, cue, ended)
        except ConnectionError:
            pass
        finally:
            pump.cancel()
            self.history.clear()
            self.app.refresh_opening(self.scam_id)


class Agent:
    def __init__(self):
        self.redis = redis.from_url(REDIS_URL, decode_responses=True)
        self.rag = None
        self.http = None
        self.openings = {}  # scam id -> task giving (text, audio, note), written ahead by the model

    async def voice(self, text):
        async with self.http.post(f"{SPEECH_URL}/tts", json={"text": text}) as resp:
            resp.raise_for_status()
            return await resp.read()

    async def sentences(self, messages):
        """Streams the model's reply and yields it in speakable pieces: whole sentences, or a
        clause up to a comma when it is long enough, so speaking can start before the reply is finished."""
        body = {"model": LLM_MODEL, "stream": True, "keep_alive": -1, "options": LLM_OPTIONS, "messages": messages}
        pending, pieces = "", 0
        async with self.http.post(f"{LLM_URL}/api/chat", json=body) as resp:
            resp.raise_for_status()
            async for line in resp.content:
                if not line.strip():
                    continue
                part = json.loads(line)
                pending += part.get("message", {}).get("content", "")
                while True:
                    # The first piece may end at an early comma, so speaking starts after a few words.
                    clause = FIRST_CLAUSE_MIN if pieces == 0 else CLAUSE_MIN
                    cut = next((i for i, ch in enumerate(pending) if ch in SENTENCE_END or (ch == "،" and i >= clause)), -1)
                    if cut < 0:
                        break
                    yield pending[:cut + 1]
                    pending = pending[cut + 1:]
                    pieces += 1
                if part.get("done"):
                    break
        if pending.strip():
            yield pending

    async def prime(self, messages):
        """Has the model read a conversation so far (one token of output), to fill its cache."""
        body = {
            "model": LLM_MODEL, "stream": False, "keep_alive": -1,
            "options": {**LLM_OPTIONS, "num_predict": 1},
            "messages": messages + [{"role": "user", "content": "جی"}],
        }
        try:
            async with self.http.post(f"{LLM_URL}/api/chat", json=body) as resp:
                await resp.read()
        except Exception:
            pass

    async def write_opening(self, scam_id):
        """The model writes and voices a fresh opening for the next caller of this scam."""
        note = OPEN_NOTE.format(open_with=SCAMS[scam_id]["open_with"], opening_style=SCAMS[scam_id]["opening_style"])
        messages = [{"role": "system", "content": system_prompt(scam_id)}, {"role": "user", "content": note}]
        attempts = 0
        while True:
            try:
                raw = [s async for s in self.sentences(messages)]
                parts = [speakable(s) for s in raw]
                attempts += 1
                # Used only if every piece is clean Urdu and it is a real opening; otherwise written again.
                # An opening starts with the greeting, not with a reaction to something nobody said.
                if parts and parts[0] and len(parts[0].split()) <= 3 and not re.search("سلام|ہیلو", parts[0]):
                    parts = parts[1:]
                good = len(parts) >= 2 and all(parts)
                if good or (attempts >= 4 and any(parts)):
                    text = " ".join(p for p in parts if p)
                    return text, await self.voice(text), note
                continue
            except Exception as exc:
                log.info("waiting for the language model: %s", exc)
            await asyncio.sleep(5)

    async def opening(self, scam_id):
        """Hands out the opening the model prepared for this scam."""
        return await self.openings[scam_id]

    def refresh_opening(self, scam_id):
        """After a call, has the model write a differently worded opening for the next caller.
        Done between calls so it never competes with a live conversation for the CPU."""
        self.openings[scam_id] = asyncio.create_task(self.write_opening(scam_id))

    async def heartbeat(self):
        info = json.dumps({"addr": f"{AGENT_HOST}:{PORT}", "slots": SLOTS})
        while True:
            try:
                await self.redis.hset("agents", AGENT_ID, info)
                await self.redis.set(f"alive:{AGENT_ID}", 1, ex=15)
            except Exception as exc:
                log.info("redis not reachable: %s", exc)
            await asyncio.sleep(5)

    async def renew(self, job, slot):
        while True:
            await asyncio.sleep(10)
            await self.redis.expire(slot, SLOT_TTL)
            await self.redis.expire(f"job:{job}", 600)

    async def handle(self, reader, writer):
        job = slot = renew = None
        try:
            head = await reader.readexactly(3)
            body = await reader.readexactly(int.from_bytes(head[1:], "big"))
            if head[0] != KIND_UUID:
                return
            job = str(uuid.UUID(bytes=body))
            data = await self.redis.hgetall(f"job:{job}")
            scam_id = data.get("scam")
            slot = data.get("slot")
            if scam_id not in SCAMS or not slot:
                return
            renew = asyncio.create_task(self.renew(job, slot))
            log.info("job %s started", job)
            await Session(self, reader, writer, scam_id).run()
        except Exception as exc:
            log.info("job %s failed: %s", job, exc)
        finally:
            # Wipe the job and free the slot.
            if renew:
                renew.cancel()
            if job:
                await self.redis.delete(f"job:{job}")
                if slot and await self.redis.get(slot) == job:
                    await self.redis.delete(slot)
                log.info("job %s wiped", job)
            try:
                writer.write(bytes([KIND_HANGUP, 0, 0]))
                await writer.drain()
            except Exception:
                pass
            writer.close()

    async def run(self):
        self.rag = await asyncio.to_thread(Rag, QDRANT_URL, TACTICS, SCRIPTS["ordinary"])
        self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=180))
        server = await asyncio.start_server(self.handle, "0.0.0.0", PORT)
        # Take calls only once the model is loaded and an opening is ready for every scam.
        started = time.monotonic()
        for scam_id in SCAMS:
            self.openings[scam_id] = asyncio.create_task(self.write_opening(scam_id))
            await self.openings[scam_id]
        log.info("language model %s ready, openings written in %.0fs", LLM_MODEL, time.monotonic() - started)
        asyncio.create_task(self.heartbeat())
        log.info("child %s ready at %s:%s with %s slot(s)", AGENT_ID, AGENT_HOST, PORT, SLOTS)
        async with server:
            await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(Agent().run())
