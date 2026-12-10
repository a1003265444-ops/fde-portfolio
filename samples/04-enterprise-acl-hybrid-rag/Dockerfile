FROM python:3.11-slim

WORKDIR /app
COPY rag_engine.py server.py index.html ./

ENV HOST=0.0.0.0 \
    PORT=8787 \
    VAULTRAG_DB=/app/data/vaultrag.db \
    MODEL_BACKEND=local_extractive

RUN mkdir -p /app/data && useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8787
CMD ["python3", "server.py"]
