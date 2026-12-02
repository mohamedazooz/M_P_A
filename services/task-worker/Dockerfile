FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Debian mirrors can briefly fail DNS/TLS during image builds. Retry both
# package index refresh and installation; fail the build after bounded attempts.
RUN set -eux; \
    for attempt in 1 2 3 4 5; do \
      if apt-get -o Acquire::Retries=3 update \
        && apt-get -o Acquire::Retries=3 install -y --no-install-recommends git ca-certificates; then \
        break; \
      fi; \
      if [ "$attempt" -eq 5 ]; then exit 1; fi; \
      sleep $((attempt * 5)); \
    done; \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY services/task-worker/pyproject.toml ./
COPY services/task-worker/src ./src
RUN python -m pip install --no-cache-dir --retries 20 --timeout 300 --index-url https://pypi.org/simple .

EXPOSE 8091
CMD ["uvicorn", "mpa_task_worker.service:app", "--host", "0.0.0.0", "--port", "8091"]
