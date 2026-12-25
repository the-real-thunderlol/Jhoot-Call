# --- Stage 1: fetch the speech-to-text model and convert it to the fast CTranslate2 format ---
FROM python:3.11-slim AS stt
RUN pip install --no-cache-dir --default-timeout=300 --retries 10 torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir --default-timeout=300 --retries 10 "transformers<5" ctranslate2 huggingface_hub
# Whisper small fine-tuned for Urdu (Apache-2.0). On real phone-band Urdu speech it makes about a
# third fewer word errors than stock Whisper small at the same speed (see tests/bench_stt.py).
ARG STT_MODEL=khawajaaliarshad/whisper-small-urdu
RUN ct2-transformers-converter --model "$STT_MODEL" --output_dir /stt --quantization int8 \
 && python -c "from huggingface_hub import hf_hub_download as d; import shutil; shutil.copy(d('openai/whisper-small', 'tokenizer.json'), '/stt/tokenizer.json')"
# Stock multilingual Whisper small, used for turns spoken in English.
RUN python -c "from huggingface_hub import snapshot_download as d; d('Systran/faster-whisper-small', local_dir='/stt-en')"

# --- Stage 2: the speech service ---
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries 10 -r requirements.txt

# Voice: Matcha-TTS, male, trained on Pakistani Urdu speech (Apache-2.0), and the Vocos vocoder that
# turns its output into sound (Apache-2.0). VOICE can be switched to AhsanTalal/urdu-matcha-tts-female.
ARG VOICE=AhsanTalal/urdu-matcha-tts
ADD https://huggingface.co/${VOICE}/resolve/main/matcha_tts.onnx /models/voice/matcha_tts.onnx
ADD https://huggingface.co/${VOICE}/resolve/main/vocab.json /models/voice/vocab.json
ADD https://huggingface.co/BSC-LT/vocos-mel-22khz/resolve/main/mel_spec_22khz_univ.onnx /models/voice/vocoder.onnx
COPY --from=stt /stt /models/stt
COPY --from=stt /stt-en /models/stt-en

COPY main.py .
EXPOSE 8001
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
