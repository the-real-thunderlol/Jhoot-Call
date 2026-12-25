"""Speech-to-text benchmark on real Urdu speech (FLEURS ur_pk test set), made to sound like a phone line.

For each model and window policy it reports word and character error rates and the time per clip.
Lower is better for all of them. Used to choose the model and window the speech service runs with.

  python bench_stt.py /bench/fleurs  small  Khubaib01/whisper-small-urdu-int8-ct2  /bench/ct2/some-model
"""
import audioop
import csv
import os
import re
import sys
import time

import ctranslate2
import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

CLIPS = int(os.environ.get("CLIPS", "60"))
THREADS = int(os.environ.get("THREADS", "4"))


def load_clips(folder):
    rows = list(csv.reader(open(os.path.join(folder, "test.tsv"), encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
    clips = []
    for row in rows:
        path = os.path.join(folder, "test", row[1])
        if not os.path.exists(path):
            continue
        pcm = (np.clip(decode_audio(path, sampling_rate=16000), -1, 1) * 32767).astype(np.int16).tobytes()
        # Phone line: down to 8 kHz, then back up to the 16 kHz the model expects.
        pcm, _ = audioop.ratecv(pcm, 2, 1, 16000, 8000, None)
        pcm, _ = audioop.ratecv(pcm, 2, 1, 8000, 16000, None)
        clips.append((row[2], np.frombuffer(pcm, np.int16).astype(np.float32) / 32768))
    clips.sort(key=lambda c: len(c[1]))
    return clips[:CLIPS]


def normalise(text):
    text = re.sub(r"[\u064B-\u0652\u0670\u200c\u200d]", "", text)
    text = text.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک").replace("ه", "ہ").replace("ۃ", "ہ").replace("أ", "ا").replace("ؤ", "و")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def distance(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


class Stt:
    def __init__(self, name):
        self.m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=THREADS, download_root="/bench/models")
        tok = self.m.hf_tokenizer
        self.tok = tok
        self.prompt = [tok.token_to_id(t) for t in ("<|startoftranscript|>", "<|ur|>", "<|transcribe|>", "<|notimestamps|>")]
        self.eot = tok.token_to_id("<|endoftext|>")

    def run(self, audio, window):
        """window: seconds of audio the encoder processes (the model's own default is 30)."""
        feats = self.m.feature_extractor(audio)
        frames = int(window * 100)
        feats = feats[:, :frames] if feats.shape[1] >= frames else np.pad(feats, ((0, 0), (0, frames - feats.shape[1])))
        enc = self.m.model.encode(ctranslate2.StorageView.from_array(np.ascontiguousarray(feats[None].astype(np.float32))))
        out = self.m.model.generate(enc, [self.prompt], beam_size=1, max_length=224, suppress_blank=True)[0]
        return self.tok.decode([i for i in out.sequences_ids[0] if i < self.eot])


POLICIES = {
    "30s (default)": lambda dur: 30,
    "fit+3s, min 8": lambda dur: min(30, max(8, int(dur + 3.99))),
    "fit+2s, min 6": lambda dur: min(30, max(6, int(dur + 2.99))),
}


def main():
    clips = load_clips(sys.argv[1])
    durs = [len(a) / 16000 for _, a in clips]
    print("clips: %d, %.1f-%.1fs long, mean %.1fs" % (len(clips), min(durs), max(durs), sum(durs) / len(durs)))
    short = [(r, a[: 16000 * 3]) for r, a in clips[:12]]  # 3-second cuts: what a phone turn costs
    print("%-46s %-15s %6s %6s %8s %9s" % ("model", "window", "WER%", "CER%", "s/clip", "s/3s-turn"))
    for name in sys.argv[2:]:
        try:
            stt = Stt(name)
        except Exception as exc:
            print("%-46s LOAD FAILED: %s" % (name, str(exc)[:120]))
            continue
        stt.run(clips[0][1], 30)
        for label, policy in POLICIES.items():
            werr = wtot = cerr = ctot = 0
            start = time.monotonic()
            sample = ""
            for ref, audio in clips:
                hyp = normalise(stt.run(audio, policy(len(audio) / 16000)))
                ref = normalise(ref)
                werr += distance(ref.split(), hyp.split())
                wtot += len(ref.split())
                cerr += distance(ref, hyp)
                ctot += len(ref)
                sample = sample or hyp
            per_clip = (time.monotonic() - start) / len(clips)
            start = time.monotonic()
            for _, audio in short:
                stt.run(audio, policy(3))
            per_turn = (time.monotonic() - start) / len(short)
            print("%-46s %-15s %6.1f %6.1f %8.2f %9.2f" % (name[-46:], label, 100 * werr / wtot, 100 * cerr / ctot, per_clip, per_turn))
        print("   e.g. " + sample[:110])
        del stt


if __name__ == "__main__":
    main()
