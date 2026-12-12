FROM node:22-bookworm-slim AS ui
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ frontend/
COPY app/announcements.json app/
RUN mkdir -p app/web && npm run build:ui

FROM python:3.12-slim-bookworm AS runtime
LABEL org.opencontainers.image.title="J-hub" \
      org.opencontainers.image.description="Personal workspace based on CreatorHub (https://github.com/3441293738/creatorhub). See /opt/jhub/LICENSE."
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/jhub \
    NODE_PATH=/opt/jhub/node_modules PLAYWRIGHT_BROWSERS_PATH=/opt/browsers \
    TZ=Asia/Shanghai DISPLAY=:99
WORKDIR /opt/jhub
COPY requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt && pip check
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-noto-cjk xvfb tzdata \
    && python -m patchright install-deps chromium \
    && rm -rf /var/lib/apt/lists/*
# Use IPv4 for the Playwright CDN on builders without working IPv6 routing.
RUN RES_OPTIONS=no-aaaa PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=120000 \
    python -m patchright install chromium && chmod -R a+rX /opt/browsers
COPY --from=ui /usr/local/bin/node /usr/local/bin/node
COPY --from=ui /src/node_modules/crypto-js/ node_modules/crypto-js/
COPY saas/requirements.txt ./saas/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip pip install -r saas/requirements.txt && pip check
COPY LICENSE config.example.yaml docker/entrypoint.sh ./
COPY saas/ saas/
COPY app/ app/
COPY --from=ui /src/app/web/ app/web/
RUN useradd --create-home --uid 10001 jhub \
    && install -d -o jhub -g jhub /var/lib/jhub /var/lib/jhub-bridge /var/lib/jhub-db /var/lib/jhub-flyway \
    && install -d -m 1777 /tmp/.X11-unix
WORKDIR /var/lib/jhub
USER jhub
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
ENTRYPOINT ["/bin/sh", "/opt/jhub/entrypoint.sh"]
