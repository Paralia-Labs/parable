# Build context is this repo's own root — no sibling directories needed.
# paralia_sdk is a public repo now (github.com/Paralia-Labs/paralia_sdk), so pip
# can clone and install it directly during the build; the local-sibling-COPY
# workaround this file used to need (when its dependencies lived in a
# private monorepo) no longer applies.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install from pyproject.toml's `platform` extra rather than a separate
# requirements.txt. There used to be two dependency lists that had to be kept
# in step by hand; now the extra is the single source of truth, and installing
# the package proper (rather than relying on PYTHONPATH alone) also means the
# viewer's package-data static assets resolve the same way they do anywhere else.
COPY . .
RUN pip install --no-cache-dir ".[platform]"

EXPOSE 8080
CMD ["uvicorn", "parable.io.api:app", "--host", "0.0.0.0", "--port", "8080"]

# ── Railway service settings for this Dockerfile ────────────────────────────
# Root Directory:   . (this repo's own root)
# Dockerfile Path:  Dockerfile
# Env:              PARADIGM_BATCH_API_URL must point at wherever
#                    paradigm.io.batch_api is deployed — parable calls it
#                    over the network, it is not bundled into this image.
#                    API_INTERNAL_SECRET and ALLOWED_ORIGINS are also
#                    required (see parable/io/api.py).
