FROM python:3.13-slim AS packages
RUN pip install --no-cache-dir uv
WORKDIR /srv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Runs the tests. Only this image has a browser.
FROM packages AS runner
ENV PLAYWRIGHT_BROWSERS_PATH=/browsers
COPY requirements-runner.txt ./
# Playwright brings its own Node.js, which needs libatomic1 before it can install the rest.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && uv pip install --no-cache -r requirements-runner.txt \
    && playwright install-deps chromium \
    && rm -rf /var/lib/apt/lists/*
RUN playwright install --only-shell chromium
COPY . .
RUN useradd --create-home qamind && mkdir /models && chown qamind /models
USER qamind
CMD ["dramatiq", "app.runner", "--queues", "runs", "--processes", "1", "--threads", "1"]

# The API and the worker.
FROM packages
COPY . .
RUN useradd --create-home qamind && mkdir /models && chown qamind /models
USER qamind
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
