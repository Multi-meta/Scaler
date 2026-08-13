FROM python:3.11-slim

# Tesseract must come from apt — this is the whole reason we use Docker on Render.
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-hin \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt requirements-api.txt ./
RUN pip install --no-cache-dir -r requirements-api.txt

# Bake the model into the image at BUILD time, never download at runtime.
ARG SPACY_MODEL=en_core_web_sm
RUN python -m spacy download ${SPACY_MODEL}

COPY src/ ./src/
COPY api/ ./api/

# Carry the ARG into the runtime env, otherwise a --build-arg override downloads
# one model and the app then loads a different one.
ENV PYTHONUNBUFFERED=1 \
    SPACY_MODEL=${SPACY_MODEL}

# Render injects $PORT; shell form is required for variable expansion.
CMD uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1
