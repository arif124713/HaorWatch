FROM python:3.11-slim-bookworm

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt requirements-ml.txt ./
# CPU-only torch: the U-Net inference path needs it, CUDA wheels are not
# wanted in the (CPU) production image.
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.6,<3.0"

COPY . .

EXPOSE 8000
# Railway/Render inject PORT; fall back to 8000 for local Docker use.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
