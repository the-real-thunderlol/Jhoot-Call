"""Text-only run of the agent's own reply path: prompt, retrieval and the language model.
Shows exactly what the scammer would say, which live calls never log, and how long each step takes.
Run inside the agent container:  python test_dialogue.py [scam id]
"""
import asyncio
import sys
import time

import aiohttp

sys.path.insert(0, "/app")
import agent  # noqa: E402

TRAINEE = [
    "جی بولیں۔",
    "کیا؟ مجھے سمجھ نہیں آئی، دوبارہ بتائیں۔",
    "Who are you? I don't trust this call.",
    "میرا نام احمد رضا ہے۔",
    "میں اپنا کوڈ کسی کو نہیں بتاؤں گا۔",
    "میں بینک خود جا کر پوچھ لوں گا۔",
]


async def main():
    scam = sys.argv[1] if len(sys.argv) > 1 else "bank_otp"
    app = agent.Agent()
    app.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300))
    app.rag = await asyncio.to_thread(agent.Rag, agent.QDRANT_URL, agent.TACTICS, agent.SCRIPTS["ordinary"])
    session = agent.Session(app, None, None, scam)

    t = time.monotonic()
    text, pcm, note = await app.write_opening(scam)
    print("OPENING (%.1fs to write and voice, %.1fs of audio): %s" % (time.monotonic() - t, len(pcm) / 16000, text))
    session.history += [{"role": "user", "content": note}, {"role": "assistant", "content": text}]
    t = time.monotonic()
    await app.prime([session.system] + session.history)
    print("primed in %.1fs" % (time.monotonic() - t))

    for said in TRAINEE:
        t = time.monotonic()
        hit = await asyncio.to_thread(app.rag.match, scam, said)
        guidance = await session.guidance(said)
        t_rag = time.monotonic() - t
        prompt = f"{said} [{guidance}]" if guidance else said
        messages = [session.system] + session.history + [{"role": "user", "content": prompt}]
        first = first_voice = None
        pieces = []
        async for piece in app.sentences(messages):
            clean = agent.speakable(piece)
            if not clean:
                continue
            if first is None:
                first = time.monotonic() - t
                await app.voice(clean)
                first_voice = time.monotonic() - t
            pieces.append(clean)
            if sum(p[-1:] in agent.SENTENCE_END for p in pieces) >= agent.MAX_SENTENCES:
                break
        text = " ".join(pieces)
        session.history += [{"role": "user", "content": prompt}, {"role": "assistant", "content": text}]
        tactic = "-" if not hit or hit[0] < 0 else agent.TACTICS[scam][hit[0]]["id"]
        print("TRAINEE: %s   [retrieved: %s %.2f, %.2fs]" % (said, tactic, hit[1] if hit else 0, t_rag))
        print("SCAMMER (first piece written %.1fs, voiced %.1fs, all %.1fs): %s" % (first or 0, first_voice or 0, time.monotonic() - t, " | ".join(pieces)))
    await app.http.close()


asyncio.run(main())
