# Build context: the repo root (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1

WORKDIR /app
COPY shared/schema /app/shared/schema
COPY shared/llm /app/shared/llm
COPY services/analyze /app/services/analyze
RUN pip install --no-cache-dir /app/shared/schema /app/shared/llm /app/services/analyze

ENTRYPOINT ["python", "-m", "ditto_analyze"]
CMD ["check"]
