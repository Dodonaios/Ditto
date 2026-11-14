# Build context: the repo root (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1

WORKDIR /app
COPY shared/schema /app/shared/schema
COPY services/train /app/services/train
RUN pip install --no-cache-dir /app/shared/schema /app/services/train

ENTRYPOINT ["python", "-m", "ditto_train"]
CMD ["check"]
