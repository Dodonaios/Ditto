# Build context: the repo root (see docker-compose.yml).
# The first layers are the same as the face image's, so Docker builds them once for both.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DITTO_FACE_MODELS=/opt/face-models \
    OPENCV_LOG_LEVEL=ERROR \
    GLOG_minloglevel=2

# MediaPipe loads EGL/GLES even on CPU.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libegl1 libgles2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY services/face/requirements-face.txt /app/requirements-face.txt
RUN pip install --no-cache-dir -r /app/requirements-face.txt \
    && pip uninstall -y opencv-contrib-python opencv-python \
    && pip install --no-cache-dir --force-reinstall --no-deps \
       "$(grep '^opencv-contrib-python-headless' /app/requirements-face.txt)"

# The three models are downloaded once, here, and checked by hash.
COPY services/face/fetch_models.py /app/fetch_models.py
RUN python /app/fetch_models.py /opt/face-models

# bsdtar (libarchive-tools) unpacks .rar uploads. After the layers shared with the face image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libarchive-tools \
    && rm -rf /var/lib/apt/lists/*

# Every pipeline step the page can start, as the same packages the command line uses.
COPY shared/schema /app/shared/schema
COPY shared/llm /app/shared/llm
COPY services/ingest /app/services/ingest
COPY services/dataset /app/services/dataset
COPY services/analyze /app/services/analyze
COPY services/face /app/services/face
COPY services/builder /app/services/builder
RUN pip install --no-cache-dir /app/shared/schema /app/shared/llm /app/services/ingest \
    /app/services/dataset /app/services/analyze /app/services/face /app/services/builder

# Reachable only inside the compose network: the web server forwards /api/build here.
EXPOSE 8100
RUN mkdir -p /ledger && chmod 1777 /ledger
CMD ["uvicorn", "ditto_builder.app:app", "--host", "0.0.0.0", "--port", "8100"]
