FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    FLASK_APP=src/wsgi.py

WORKDIR /app

# Install Python dependencies first so Docker caches this layer across code edits.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt gunicorn

# Copy application source, database migrations, deployment scripts, and test config.
COPY src ./src
COPY migrations ./migrations
COPY deployment ./deployment
COPY pytest.ini ./

RUN sed -i 's/\r$//' /app/deployment/docker-entrypoint.sh \
    && chmod +x /app/deployment/docker-entrypoint.sh \
    && adduser --disabled-password --gecos "" appuser \
    && mkdir -p /app/instance \
    && chown -R appuser:appuser /app/instance

USER appuser

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import http.client, sys; c = http.client.HTTPConnection('127.0.0.1', 5000, timeout=3); c.request('GET', '/faq'); r = c.getresponse(); sys.exit(0 if r.status < 400 else 1)"

ENTRYPOINT ["/app/deployment/docker-entrypoint.sh"]
CMD ["gunicorn", "--chdir", "src", "--bind", "0.0.0.0:5000", "--workers", "4", "--threads", "2", "wsgi:app"]
