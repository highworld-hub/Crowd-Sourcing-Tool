FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
# ExifTool reads photo and video metadata (app/photometa.py); FFmpeg converts videos (app/video.py).
RUN apt-get update && apt-get install -y --no-install-recommends libimage-exiftool-perl ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY app ./app
RUN pip install .

COPY alembic.ini ./
COPY alembic ./alembic

RUN useradd --system --uid 10001 kweli && mkdir -p /data/uploads /data/models && chown kweli /data/uploads /data/models
USER kweli

EXPOSE 8000
# Only the reverse proxy reaches this container, so forwarded client addresses are trusted.
ENV FORWARDED_ALLOW_IPS="*"
CMD ["sh", "-c", "alembic upgrade head && exec gunicorn app.main:app -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 -w ${WEB_CONCURRENCY:-2} --forwarded-allow-ips='*' --access-logfile -"]
