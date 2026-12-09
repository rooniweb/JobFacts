FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 JOBFACTS_DB=/data/jobfacts.db
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY jobfacts ./jobfacts
COPY scripts ./scripts
COPY results ./results
RUN python scripts/make_dataset.py > /dev/null \
    && useradd --create-home --uid 1000 app && mkdir -p /data && chown -R app /app /data
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "jobfacts.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
