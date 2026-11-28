FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY services/task-worker/pyproject.toml ./
COPY services/task-worker/src ./src
RUN pip install --no-cache-dir .

EXPOSE 8091
CMD ["uvicorn", "mpa_task_worker.service:app", "--host", "0.0.0.0", "--port", "8091"]
