FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

COPY . .
RUN pip install --no-cache-dir ".[platform]"

EXPOSE 8080
CMD ["uvicorn", "parable.io.api:app", "--host", "0.0.0.0", "--port", "8080"]
