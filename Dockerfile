# Build context for this Dockerfile is 06_Code/paralia (the parent of both
# parable/ and paralia_sdk/), NOT parable/ alone — see the COPY paths below
# and the Railway service settings note at the bottom of this file.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    && rm -rf /var/lib/apt/lists/*

# parable no longer needs paradigm's source at all — it talks to paradigm's
# batch API over HTTP (paralia_sdk.ParadigmClient) instead of importing
# paradigm in-process. paralia_sdk itself isn't published to PyPI yet, so
# it's still installed from this local sibling checkout, same reasoning
# paradigm used to be installed this way (see prior git history on this
# file if that reasoning is ever needed again): once paralia_sdk is
# published, this COPY goes away too.
COPY paralia_sdk /paralia_sdk-src
RUN pip install --no-cache-dir /paralia_sdk-src && rm -rf /paralia_sdk-src

COPY parable/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY parable/ .

ENV PYTHONPATH=/app
EXPOSE 8080
CMD ["uvicorn", "parable.io.api:app", "--host", "0.0.0.0", "--port", "8080"]

# ── Railway service settings for this Dockerfile ────────────────────────────
# Root Directory:   06_Code/paralia          (NOT 06_Code/paralia/parable —
#                                              must include the paralia_sdk/
#                                              sibling for the COPY above)
# Dockerfile Path:  parable/Dockerfile        (this file, relative to the
#                                              root directory above)
# Env:              PARADIGM_BATCH_API_URL must point at wherever
#                    paradigm.io.batch_api is deployed — parable calls it
#                    over the network now, it is no longer bundled into this
#                    image.
