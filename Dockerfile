FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    PATCHPILOT_DB_PATH=/app/data/patchpilot.db

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py patch_guard.py dependency_updates.py dependency_scope.py repository_scanner.py ./
COPY core ./core
COPY findings ./findings
COPY alembic ./alembic
COPY alembic.ini ./
COPY static ./static

RUN groupadd --system patchpilot && useradd --system --gid patchpilot --home-dir /app patchpilot \
    && mkdir -p /app/data/github_workspaces \
    && chown -R patchpilot:patchpilot /app/data

USER patchpilot

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=5)"

CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
