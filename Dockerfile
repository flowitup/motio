# Motio engine (JSON API + followed sources + connector for Claude + French dub) for a Linux server.
#   docker build -t motio-engine .
#   docker run -e MOTIO_TOKEN=... -p 8765:8765 -v motio-data:/data motio-engine
# The server stack (engine + optional Postiz + HTTPS) lives in deploy/, see docs/DEPLOY.md.
# The dub listens with tinyasr: motio-asr (asr/) is built here at the commit pinned in motio/asr.py
FROM rust:1-slim-bookworm AS asr
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY asr/Cargo.toml asr/Cargo.lock ./asr/
COPY asr/src ./asr/src
COPY tools/build_asr.py ./tools/
COPY motio/asr.py ./motio/
RUN python3 tools/build_asr.py /out

FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    MOTIO_DATA=/data \
    HF_HOME=/data/cache/huggingface

# ffmpeg for yt-dlp and the dub, DejaVu for the dub's captions (config.font_candidates), tzdata so TZ applies to the
# scheduled checks
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
# yt-dlp solves YouTube's JavaScript challenges with Deno (+ the yt-dlp-ejs package from uv.lock)
COPY --from=denoland/deno:bin-2.9.7 /deno /usr/local/bin/deno

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY motio ./motio
COPY --from=asr /out/motio-asr /usr/local/bin/motio-asr

RUN useradd --create-home --uid 1000 motio && mkdir -p /data && chown motio:motio /data
USER motio
VOLUME /data
EXPOSE 8765

# Token comes from MOTIO_TOKEN; the engine refuses to listen on 0.0.0.0 without one.
CMD ["python", "-m", "motio", "engine", "--host", "0.0.0.0", "--port", "8765", "--headless"]
