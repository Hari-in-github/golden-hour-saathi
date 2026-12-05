# Stage 1: Build React PWA
FROM node:24-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Python 3.13 + FastAPI + ADK + Gemini Live backend
FROM python:3.13-slim AS runtime
WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.8.17 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
COPY eval/ ./eval/
COPY --from=frontend-build /app/frontend/dist ./frontend/dist

RUN uv sync --frozen --no-dev

ENV PORT=8080 \
    AI_MODE=auto \
    PYTHONUNBUFFERED=1

EXPOSE 8080

CMD ["uv", "run", "python", "-m", "uvicorn", "golden_hour_saathi.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
