# PartGram web app for the local stack (compose.yaml, started by scripts/run-local.sh).
FROM python:3.13-slim AS claude
ARG CLAUDE_CODE_VERSION=2.1.351
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
 && curl -fsSL https://claude.ai/install.sh -o /tmp/install.sh \
 && bash /tmp/install.sh "$CLAUDE_CODE_VERSION" \
 && cp -L /root/.local/bin/claude /claude

FROM python:3.13-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates fontconfig fonts-liberation espeak-ng \
 && rm -rf /var/lib/apt/lists/*
COPY --from=claude /claude /usr/local/bin/claude
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Same absolute path as the repo on the host: saved sessions can contain file:// URLs.
ARG APP_ROOT
RUN test -n "$APP_ROOT" && useradd --create-home --uid 1000 app \
 && mkdir -p "$APP_ROOT/uploads" "$APP_ROOT/data" /cache && chown -R app:app "$APP_ROOT" /cache
ENV APP_ROOT=$APP_ROOT HF_HOME=/cache/huggingface PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR $APP_ROOT
COPY app ./app
COPY scripts ./scripts
COPY docker/entrypoint.sh /usr/local/bin/partgram-entrypoint
USER app
EXPOSE 8000
ENTRYPOINT ["sh", "/usr/local/bin/partgram-entrypoint"]
