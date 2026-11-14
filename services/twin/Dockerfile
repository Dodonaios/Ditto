# Build context: the repo root (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY shared/schema /app/shared/schema
COPY services/twin /app/services/twin
RUN pip install --no-cache-dir /app/shared/schema /app/services/twin

# The twin API is the only Python service that listens on the network: run it unprivileged.
RUN useradd --create-home ditto
USER ditto

EXPOSE 8000
CMD ["uvicorn", "ditto_twin.app:app", "--host", "0.0.0.0", "--port", "8000"]
