# Build context for this Dockerfile is 06_Code/paralia (the parent of both
# parable/ and paradigm/), NOT parable/ alone — see the COPY paths below and
# the Railway service settings note at the bottom of this file.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# paradigm isn't a pip-installable package from PyPI, and re-fetching it via
# `pip install git+https://github.com/kotegc/Paralia.git#subdirectory=...`
# fails in this build: kotegc/Paralia is a *private* repo, and pip's git
# clone has no credentials of its own inside the Docker build (`fatal:
# could not read Username for 'https://github.com'`). Railway already
# checked this repo out once with its own authenticated GitHub integration
# — install paradigm from that local checkout instead of asking pip to
# redo the same clone without auth. Needs the build context expanded to
# 06_Code/paralia (see bottom of file) so paradigm/ is visible to COPY.
COPY paradigm /paradigm-src
RUN pip install --no-cache-dir "/paradigm-src[sdf]" && rm -rf /paradigm-src

COPY parable/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY parable/ .

ENV PYTHONPATH=/app
EXPOSE 8080
CMD ["uvicorn", "parable.io.api:app", "--host", "0.0.0.0", "--port", "8080"]

# ── Railway service settings for this Dockerfile ────────────────────────────
# Root Directory:   06_Code/paralia          (NOT 06_Code/paralia/parable —
#                                              must include the paradigm/
#                                              sibling for the COPY above)
# Dockerfile Path:  parable/Dockerfile        (this file, relative to the
#                                              root directory above)
