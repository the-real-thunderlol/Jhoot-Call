import asyncio
import audioop
import json
import os

import ctranslate2
import numpy as np
import onnxruntime as ort
from fastapi import FastAPI, Request, Response
from faster_whisper import WhisperModel
from pydantic import BaseModel

CORES = os.cpu_count() or 2
# All cores for one transcription by default. STT_WORKERS > 1 lets calls be transcribed side by side.
STT_THREADS = int(os.environ.get("STT_THREADS", "0")) or CORES
STT_WORKERS = int(os.environ.get("STT_WORKERS", "1"))
# Whisper normally processes a fixed 30 s window, however short the audio. A phone turn is a few
# seconds, so the window is cut to the audio plus some slack. Same model, same text, about 4x faster.
WINDOW_MIN = int(os.environ.get("STT_WINDOW_MIN", "8"))
WINDOW_SLACK = int(os.environ.get("STT_WINDOW_SLACK", "3"))

# Share of "English" (out of English + Urdu) above which a turn is treated as English.
# At 0.9, 60 of 60 real Urdu clips stayed Urdu and 60 of 60 English clips were caught (tests/bench_lang.py).
ENGLISH_CUT = float(os.environ.get("STT_ENGLISH_CUT", "0.9"))


def load(path):
    return WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=STT_THREADS, num_workers=STT_WORKERS)


# Two models: Whisper small tuned for Urdu (far better at Urdu, and at Urdu with English words in it),
# and the stock multilingual Whisper small for turns spoken in English.
urdu_model = load(os.environ.get("STT_URDU", "/models/stt"))
english_model = load(os.environ.get("STT_ENGLISH", "/models/stt-en"))
tokenizer = urdu_model.hf_tokenizer
END_OF_TEXT = tokenizer.token_to_id("<|endoftext|>")
PROMPTS = {
    lang: [tokenizer.token_to_id(t) for t in ("<|startoftranscript|>", f"<|{lang}|>", "<|transcribe|>", "<|notimestamps|>")]
    for lang in ("ur", "en")
}

# Voice: Matcha-TTS trained on Pakistani Urdu speech (male), with the Vocos vocoder. Both run on the CPU.
VOICE_RATE = 22050
VOICE_SCALES = np.array(
    [float(os.environ.get("VOICE_VARIATION", "0.667")), float(os.environ.get("VOICE_SLOWNESS", "1.0"))], dtype=np.float32
)
_ort = ort.SessionOptions()
_ort.intra_op_num_threads = int(os.environ.get("VOICE_THREADS", "2"))  # leave cores for the language model
voice = ort.InferenceSession("/models/voice/matcha_tts.onnx", _ort, providers=["CPUExecutionProvider"])
vocoder = ort.InferenceSession("/models/voice/vocoder.onnx", _ort, providers=["CPUExecutionProvider"])
LETTERS = json.load(open("/models/voice/vocab.json", encoding="utf-8"))
N_FFT, HOP = 1024, 256
WINDOW = np.hanning(N_FFT + 1)[:-1].astype(np.float32)  # periodic Hann, as the vocoder was trained with

app = FastAPI(title="Jhoot Call speech")


class Speak(BaseModel):
    text: str


def transcribe(pcm, rate):
    if rate != 16000:
        pcm, _ = audioop.ratecv(pcm, 2, 1, rate, 16000, None)
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    seconds = len(audio) / 16000
    window = min(30, max(WINDOW_MIN, int(seconds + WINDOW_SLACK + 0.99)))
    features = urdu_model.feature_extractor(audio)  # (mel bins, 100 frames per second)
    frames = window * 100
    if features.shape[1] >= frames:
        features = features[:, :frames]
    else:
        features = np.pad(features, ((0, 0), (0, frames - features.shape[1])))
    features = ctranslate2.StorageView.from_array(np.ascontiguousarray(features[None].astype(np.float32)))

    # Which language is it? Decided between Urdu and English only, from the audio itself.
    # The stock model does the detecting: the Urdu-tuned one hears everything as Urdu.
    model, lang = english_model, "en"
    encoded = english_model.model.encode(features)
    probs = dict(english_model.model.detect_language(encoded)[0])
    english, urdu = probs.get("<|en|>", 0.0), probs.get("<|ur|>", 0.0)
    if english / (english + urdu + 1e-9) < ENGLISH_CUT:
        model, lang = urdu_model, "ur"
        encoded = urdu_model.model.encode(features)

    # Greedy decoding, no timestamps: a call turn is one short sentence.
    result = model.model.generate(
        encoded, [PROMPTS[lang]], beam_size=1, max_length=224, suppress_blank=True,
        return_scores=True, return_no_speech_prob=True,
    )[0]
    if result.no_speech_prob > 0.6 and result.scores[0] < -1.0:
        return "", lang  # noise, not speech
    return tokenizer.decode([t for t in result.sequences_ids[0] if t < END_OF_TEXT]).strip(), lang


def synthesize(text, rate):
    # Letters to ids with a blank between every letter; anything the voice does not know becomes a space.
    ids = [LETTERS.get(ch, LETTERS[" "]) for ch in text.strip()]
    spaced = [0] * (len(ids) * 2 + 1)
    spaced[1::2] = ids
    mel, _ = voice.run(None, {
        "x": np.array([spaced], dtype=np.int64),
        "x_lengths": np.array([len(spaced)], dtype=np.int64),
        "scales": VOICE_SCALES,
    })
    # The vocoder gives a spectrogram; overlap-add (inverse STFT) turns it into sound.
    mag, x, y = vocoder.run(None, {"mels": mel})
    frames = np.fft.irfft((mag * (x + 1j * y))[0].T, n=N_FFT).astype(np.float32) * WINDOW
    audio = np.zeros(N_FFT + HOP * (len(frames) - 1), dtype=np.float32)
    weight = np.zeros_like(audio)
    for i, frame in enumerate(frames):
        audio[i * HOP:i * HOP + N_FFT] += frame
        weight[i * HOP:i * HOP + N_FFT] += WINDOW ** 2
    audio = (audio / np.maximum(weight, 1e-8))[N_FFT // 2:-N_FFT // 2]
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
    if rate != VOICE_RATE:
        pcm, _ = audioop.ratecv(pcm, 2, 1, VOICE_RATE, rate, None)
    return pcm


# Run both models once so the first caller does not wait for them to warm up.
transcribe(synthesize("السلام علیکم", 8000), 8000)


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/stt")
async def stt(request: Request, rate: int = 8000):
    """Body: raw 16-bit mono PCM. Understands Urdu and English."""
    text, lang = await asyncio.to_thread(transcribe, await request.body(), rate)
    return {"text": text, "lang": lang}


@app.post("/tts")
async def tts(body: Speak, rate: int = 8000):
    """Returns raw 16-bit mono PCM."""
    return Response(await asyncio.to_thread(synthesize, body.text, rate), media_type="application/octet-stream")
