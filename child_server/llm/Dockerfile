FROM ollama/ollama:latest
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY entrypoint.sh /entrypoint.sh
COPY Modelfile.gemma /Modelfile.gemma
RUN chmod +x /entrypoint.sh
ENV OLLAMA_HOST=0.0.0.0:11434
EXPOSE 11434
ENTRYPOINT ["/entrypoint.sh"]
