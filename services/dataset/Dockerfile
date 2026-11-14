# Build context: the repo root (see docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1     PYTHONUNBUFFERED=1

WORKDIR /app
COPY shared/schema /app/shared/schema
COPY services/dataset /app/services/dataset
RUN pip install --no-cache-dir /app/shared/schema /app/services/dataset

ENTRYPOINT ["python", "-m", "ditto_dataset"]
CMD ["check"]
