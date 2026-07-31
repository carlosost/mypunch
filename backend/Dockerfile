# Shared image for `api` and `worker` services (ADR-004).
FROM python:3.12-slim

# ffmpeg is required by the worker's FfmpegTranscoderProvider (ADR-001).
# It ships unused in the api container — accepted cost, see ADR-004.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY src ./src
# Tests ship in the image so `docker compose run --rm api python -m pytest tests -q`
# works — the deterministic tier runs in the SAME environment as production
# (playbook §4.3 environment parity). Cost: a few KB in a dev image.
COPY tests ./tests

# Non-root runtime user; writable dirs owned by it (least privilege, §4.2).
# /app is chowned so pytest can write its cache without permission warnings.
RUN useradd --create-home appuser \
    && mkdir -p /data/hls /data/inbox \
    && chown -R appuser:appuser /data /app
USER appuser

EXPOSE 8000
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
