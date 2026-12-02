FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY services/control-plane/pyproject.toml ./pyproject.toml
COPY services/control-plane/src ./src

RUN python -m pip install --no-cache-dir --retries 20 --timeout 300 --index-url https://pypi.org/simple .

EXPOSE 8080

CMD ["uvicorn", "mpa_control_plane.main:app", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8080"]
