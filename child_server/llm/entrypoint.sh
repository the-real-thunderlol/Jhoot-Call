#!/bin/sh
# Starts Ollama and makes sure the language model is there (downloaded once, kept on the node's disk).
#   LLM_MODEL     the name the agent asks for
#   LLM_GGUF_URL  optional: a GGUF file to build that model from, instead of pulling it from Ollama's library
: "${LLM_MODEL:?}"
ollama serve &
pid=$!
until ollama list >/dev/null 2>&1; do sleep 1; done

if ! ollama show "$LLM_MODEL" >/dev/null 2>&1; then
  if [ -n "$LLM_GGUF_URL" ]; then
    mkdir -p /root/.ollama/gguf
    file="/root/.ollama/gguf/$(basename "$LLM_GGUF_URL")"
    [ -f "$file" ] || curl -fL --retry 5 -o "$file.part" "$LLM_GGUF_URL" && mv -f "$file.part" "$file" 2>/dev/null
    { echo "FROM $file"; cat /Modelfile.gemma; } > /tmp/Modelfile
    ollama create "$LLM_MODEL" -f /tmp/Modelfile
  else
    ollama pull "$LLM_MODEL"
  fi
fi
wait $pid
