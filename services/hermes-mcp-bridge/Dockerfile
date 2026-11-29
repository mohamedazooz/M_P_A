FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY services/hermes-mcp-bridge/pyproject.toml ./
COPY services/hermes-mcp-bridge/src ./src
RUN python -m pip install --no-cache-dir --retries 10 --timeout 60 --index-url https://pypi.org/simple .

EXPOSE 8092
CMD ["uvicorn", "mpa_hermes_mcp_bridge.server:app", "--host", "0.0.0.0", "--port", "8092"]
