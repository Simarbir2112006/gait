# Optional. Python 3.14 is here because it can read the sessions Codex compresses.
FROM python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193
RUN apk add --no-cache tzdata
COPY gait.py /gait.py
ENV CLAUDE_CONFIG_DIR=/data CODEX_HOME=/data PYTHONDONTWRITEBYTECODE=1
USER nobody
ENTRYPOINT ["python", "/gait.py"]
