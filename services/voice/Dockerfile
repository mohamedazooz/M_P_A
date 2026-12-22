FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models/hf \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app
COPY services/voice/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY services/voice/app.py ./
COPY services/voice/hakim.py ./

RUN mkdir -p /models

EXPOSE 8093
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8093", "--workers", "1"]
