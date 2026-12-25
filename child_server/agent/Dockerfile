FROM python:3.11-slim
WORKDIR /app
COPY agent/requirements.txt .
RUN pip install --no-cache-dir --default-timeout=300 --retries 10 -r requirements.txt
ENV EMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 EMBED_CACHE=/models/embed
RUN python -c "import os; from fastembed import TextEmbedding; TextEmbedding(os.environ['EMBED_MODEL'], cache_dir=os.environ['EMBED_CACHE'])"
COPY content /content
COPY agent/rag.py agent/agent.py ./
EXPOSE 9092
CMD ["python", "-u", "agent.py"]
