"""Can the speech service tell English from Urdu, and how well is English transcribed?
Uses real speech from FLEURS (ur_pk and en_us test sets), made to sound like a phone line.

  python bench_lang.py /bench/fleurs /bench/fleurs_en /bench/ct2/khawajaaliarshad_whisper-small-urdu small
                        urdu clips    english clips    Urdu-tuned model                              stock model
"""
import os
import sys
import time

import ctranslate2
import numpy as np
from faster_whisper import WhisperModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bench_stt import distance, load_clips, normalise  # noqa: E402

THREADS = int(os.environ.get("THREADS", "4"))


def window_for(audio):
    return min(30, max(8, int(len(audio) / 16000 + 3.99)))


def encode(model, audio):
    feats = model.feature_extractor(audio)
    frames = window_for(audio) * 100
    feats = feats[:, :frames] if feats.shape[1] >= frames else np.pad(feats, ((0, 0), (0, frames - feats.shape[1])))
    return model.model.encode(ctranslate2.StorageView.from_array(np.ascontiguousarray(feats[None].astype(np.float32))))


def english_share(model, encoded):
    """Probability of English out of English + Urdu."""
    probs = dict(model.model.detect_language(encoded)[0])
    en, ur = probs.get("<|en|>", 0.0), probs.get("<|ur|>", 0.0)
    return en / (en + ur + 1e-9)


def decode(model, encoded, lang):
    tok = model.hf_tokenizer
    prompt = [tok.token_to_id(t) for t in ("<|startoftranscript|>", f"<|{lang}|>", "<|transcribe|>", "<|notimestamps|>")]
    out = model.model.generate(encoded, [prompt], beam_size=1, max_length=224, suppress_blank=True)[0]
    return tok.decode([i for i in out.sequences_ids[0] if i < tok.token_to_id("<|endoftext|>")])


def main():
    urdu = load_clips(sys.argv[1])
    english = load_clips(sys.argv[2])
    tuned = WhisperModel(sys.argv[3], device="cpu", compute_type="int8", cpu_threads=THREADS, download_root="/bench/models")
    stock = WhisperModel(sys.argv[4], device="cpu", compute_type="int8", cpu_threads=THREADS, download_root="/bench/models")
    print("clips: %d Urdu, %d English" % (len(urdu), len(english)))

    for name, model in (("Urdu-tuned encoder", tuned), ("stock encoder", stock)):
        ur = [english_share(model, encode(model, a)) for _, a in urdu]
        en = [english_share(model, encode(model, a)) for _, a in english]
        for cut in (0.5, 0.7, 0.9):
            print("%-20s cut %.1f: Urdu kept as Urdu %d/%d, English caught %d/%d" % (
                name, cut, sum(p < cut for p in ur), len(ur), sum(p >= cut for p in en), len(en)))
        print("   Urdu clips english-share: max %.3f mean %.3f | English clips: min %.3f mean %.3f" % (
            max(ur), sum(ur) / len(ur), min(en), sum(en) / len(en)))

    werr = wtot = 0
    start = time.monotonic()
    sample = ""
    for ref, audio in english:
        hyp = normalise(decode(stock, encode(stock, audio), "en").lower())
        ref = normalise(ref.lower())
        werr += distance(ref.split(), hyp.split())
        wtot += len(ref.split())
        sample = sample or hyp
    print("English with the stock model: WER %.1f%%, %.2fs per clip" % (100 * werr / wtot, (time.monotonic() - start) / len(english)))
    print("   e.g. " + sample[:120])


main()
