FROM mcr.microsoft.com/playwright/python:v1.65.0-noble
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY . .
ENV DATABASE_URL=sqlite:////data/sift.db
EXPOSE 8000
CMD ["uv", "run", "--no-dev", "uvicorn", "sift.main:app", "--host", "0.0.0.0", "--port", "8000"]
