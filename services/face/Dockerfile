# Build context: the repo root (see docker-compose.yml).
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

COPY shared/schema /app/shared/schema
COPY services/face /app/services/face
RUN pip install --no-cache-dir /app/shared/schema /app/services/face

ENTRYPOINT ["python", "-m", "ditto_face"]
CMD ["check"]
