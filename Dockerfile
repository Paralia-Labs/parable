FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# paradigm isn't in this build context (Railway's root directory for this
# service is 06_Code/paralia/parable — paradigm lives in a sibling directory
# that a Docker build can't reach), so install it from its monorepo
# subdirectory instead of the local relative editable path
# (`pip install -e ../paradigm`) used for local dev. [sdf] pulls in the real
# pysdf backend, which builds from source — that's what build-essential/git
# above are for (git, specifically, because pysdf's own [sdf] extra is
# itself installed from a git ref).
RUN pip install --no-cache-dir "paradigm[sdf] @ git+https://github.com/kotegc/Paralia.git@main#subdirectory=06_Code/paralia/paradigm"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONPATH=/app
EXPOSE 8080
CMD ["uvicorn", "parable.io.api:app", "--host", "0.0.0.0", "--port", "8080"]
