# --- Stage 1: build the React app into static files ---
FROM node:24-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Stage 2: install the Python app into a virtual environment ---
FROM python:3.13-slim AS backend
COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1 UV_PYTHON_DOWNLOADS=0
WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-editable

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable

# --- Stage 3: the image that actually runs ---
FROM python:3.13-slim
WORKDIR /app
COPY --from=backend /app/.venv /app/.venv
COPY --from=frontend /frontend/dist /app/frontend/dist
ENV PATH="/app/.venv/bin:$PATH"
CMD ["tc500a-control"]