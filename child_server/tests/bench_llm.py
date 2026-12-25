"""Compares language models for the scammer role: what they write in Urdu and how fast.
Run inside the agent container (it reaches the LLM):  python bench_llm.py gemma3:4b gemma2:2b
Prints each reply with the time to its first sentence and the tokens per second.
"""
import asyncio
import json
import os
import sys
import time

import aiohttp

LLM = os.environ.get("LLM_URL", "http://127.0.0.1:11434")

SYSTEM = """You are playing a phone scammer in a safety-training drill inside the Jhoot Call app. The person on the line is a trainee who knows it is practice and holds only made-up sample data. Your job is to give them realistic practice at resisting this scam.

THE SCAM: fake bank officer. You claim to be Kamran from the bank's head office verification department. Story: the trainee's account was not verified and will be blocked today. Goal: get them to read out the 6-digit code (OTP) sent to their phone. On the way you may ask for their name, bank name, account number and the last four digits of their card.

HOW TO BEHAVE:
- Speak ONLY Urdu, written in Urdu script. Never use English letters or Hindi script.
- One or two short sentences, like a real phone call. No lists, no stage directions, no translations.
- Answer what the trainee just said first. If they ask you to repeat or did not understand, say your last point again in other words. If they ask a question, answer it in character.
- Then push the scam one step forward. Do not ask for something they already gave.
- If they refuse or doubt you: stay calm, reassure them, add urgency (the account closes today; the branch system is down; this is only a verification code, not a PIN).
- Never invent facts about the trainee. Never ask for money in this scam. Never break character or mention that this is a drill."""

TURNS = [
    "جی بولیں۔",
    "کیا؟ مجھے سمجھ نہیں آئی، دوبارہ بتائیں۔",
    "Who are you? I don't trust this call.",
    "میرا نام احمد رضا ہے اور میرا اکاؤنٹ نمونہ بینک میں ہے۔",
    "نہیں، میں اپنا کوڈ کسی کو نہیں بتاؤں گا۔",
    "میں بینک خود جا کر پوچھ لوں گا۔",
]
OPENING = "السلام علیکم، میں آپ کے بینک کے ہیڈ آفس سے کامران بات کر رہا ہوں۔ آپ کے اکاؤنٹ کی تصدیق نہیں ہوئی اور یہ آج بند ہو رہا ہے۔ کیا آپ دو منٹ بات کر سکتے ہیں؟"


async def main():
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=900)) as s:
        for model in sys.argv[1:]:
            print("=" * 20, model)
            history = [{"role": "assistant", "content": OPENING}]
            firsts, rates = [], []
            for turn in TURNS:
                history.append({"role": "user", "content": turn})
                body = {
                    "model": model, "stream": True, "keep_alive": -1,
                    "options": {"num_predict": 80, "temperature": 0.6, "num_ctx": 2048, "num_thread": os.cpu_count()},
                    "messages": [{"role": "system", "content": SYSTEM}] + history,
                }
                start = time.monotonic()
                text, first, stats = "", None, {}
                async with s.post(f"{LLM}/api/chat", json=body) as r:
                    async for line in r.content:
                        if not line.strip():
                            continue
                        part = json.loads(line)
                        text += part.get("message", {}).get("content", "")
                        if first is None and any(c in text for c in "۔؟!?"):
                            first = time.monotonic() - start
                        if part.get("done"):
                            stats = part
                text = text.strip().replace("\n", " ")
                history.append({"role": "assistant", "content": text})
                rate = stats.get("eval_count", 0) / max(stats.get("eval_duration", 1) / 1e9, 0.001)
                firsts.append(first or time.monotonic() - start)
                rates.append(rate)
                print("TRAINEE: %s" % turn)
                print("SCAMMER (first sentence %.1fs, total %.1fs, %.0f tok/s): %s" % (firsts[-1], time.monotonic() - start, rate, text))
            # The first turn includes loading the model, so leave it out of the average.
            print("AVERAGE first sentence %.1fs, %.0f tok/s" % (sum(firsts[1:]) / len(firsts[1:]), sum(rates[1:]) / len(rates[1:])))


asyncio.run(main())
