# One image: the API plus the built web client it serves.
# Build for linux/amd64 (pycolmap/moderngl wheels; Docker on Apple silicon cannot use Metal anyway):
#   docker build --platform linux/amd64 -f ops/docker/Dockerfile -t drone-locator .

FROM node:22-slim AS client
WORKDIR /src
COPY package.json package-lock.json ./
COPY apps/client/package.json apps/client/
COPY tests/e2e/package.json tests/e2e/
RUN npm ci --workspace apps/client --include-workspace-root
COPY apps/client apps/client
COPY packages packages
RUN npm run build -w apps/client

FROM python:3.12-slim AS server
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    LOCATOR_GL_BACKEND=egl \
    LOCATOR_DATA_DIR=/data \
    LOCATOR_CLIENT_DIST=/app/client \
    LOCATOR_LOG_JSON=1 \
    TORCH_HOME=/opt/torch \
    PATH="/app/server/.venv/bin:$PATH"
# Headless OpenGL: libegl-mesa0 is Mesa's EGL driver (only "recommended" by libegl1, so it must be named)
# and libopengl0 the GL library the renderer loads with it (see EGL_LIBRARIES in gl_scene_renderer.py).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libimage-exiftool-perl libegl1 libegl-mesa0 libopengl0 libgl1-mesa-dri libgles2 ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app/server
COPY apps/server/pyproject.toml apps/server/uv.lock apps/server/README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/server/src src
COPY apps/server/data data
COPY apps/server/scripts scripts
RUN uv sync --frozen --no-dev
# Pre-fetch the matcher weights so the first job does not wait on a download. TORCH_HOME is outside
# /root, so the non-root user below can read them.
RUN python -c "import kornia.feature as KF; KF.ALIKED.from_pretrained('aliked-n16'); KF.LightGlueMatcher('aliked'); KF.LoFTR(pretrained='outdoor')"
COPY --from=client /src/apps/client/dist /app/client
# yt-dlp needs a JavaScript runtime for YouTube's challenge: Node.js 22 from the build stage (same Debian).
COPY --from=client /usr/local/bin/node /usr/local/bin/node
RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')"
# The environment is already synced: start it directly (uv run would try to write to the root-owned .venv).
CMD ["uvicorn", "locator.root.main:app", "--host", "0.0.0.0", "--port", "8000"]
