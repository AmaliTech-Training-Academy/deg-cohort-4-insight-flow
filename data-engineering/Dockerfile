# ETL worker image: waits for run ids on Redis and loads the warehouse (python -m etl.worker).
# Build context: data-engineering/   e.g.  docker build -t insightflow-etl-worker data-engineering
FROM python:3.14-slim

# No .pyc files, logs straight to the container output, smaller pip layer.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first: this layer is reused until requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

# The code: the ETL package, and the warehouse migrations (alembic upgrade head runs from here).
COPY etl ./etl
COPY quality ./quality
COPY warehouse ./warehouse

# Run as a normal user, not root.
RUN useradd --create-home --uid 1000 appuser && chown -R appuser:appuser /app
USER appuser

CMD ["python", "-m", "etl.worker"]
