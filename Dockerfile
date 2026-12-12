FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./
COPY data/ ./data/

RUN useradd --system --no-create-home bot \
    && mkdir -p /app/state && chown bot /app/state
USER bot

CMD ["python", "main.py"]
