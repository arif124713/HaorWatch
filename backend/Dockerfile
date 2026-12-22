FROM python:3.11-slim-bookworm

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# rasterio's wheel needs the system expat library, absent from slim images.
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-ml.txt ./
# CPU-only torch: the U-Net inference path needs it, CUDA wheels are not
# wanted in the (CPU) production image.
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.6,<3.0"

COPY . .

EXPOSE 8000
# Render/Railway inject PORT; fall back to 8000 for local Docker use.
# Migrations + idempotent pilot-area/AOI seeding run before the API starts.
CMD ["sh", "-c", "alembic upgrade head && python -m scripts.seed_demo && (python -m scripts.set_aoi --file deploy/seed/hakaluki_aoi.geojson || echo 'WARNING: AOI seed skipped') && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
