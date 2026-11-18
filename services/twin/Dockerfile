# Build context: the repo root (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY shared/schema /app/shared/schema
COPY shared/llm /app/shared/llm
COPY services/twin /app/services/twin
COPY eval /app/eval
RUN pip install --no-cache-dir /app/shared/schema /app/shared/llm /app/services/twin /app/eval

# The embedding model of the memory is downloaded once, here, from Hugging Face.
# After the build the twin needs no network and no key to search its memory.
ENV FASTEMBED_CACHE_PATH=/opt/embeddings
RUN python -c "from ditto_twin.memory import FastEmbedder; FastEmbedder().embed(['ok'])"     && chmod -R a+rX /opt/embeddings

# The twin API is the only Python service that listens on the network: run it unprivileged.
RUN useradd --create-home ditto
# The memory index of each workspace is written here (a volume), never next to the data.
RUN mkdir -p /memory /reports /ledger && chown ditto /memory /reports && chmod 1777 /ledger
USER ditto

EXPOSE 8000
CMD ["uvicorn", "ditto_twin.app:app", "--host", "0.0.0.0", "--port", "8000"]
