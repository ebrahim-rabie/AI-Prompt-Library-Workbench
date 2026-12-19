FROM python:3.12-slim

# Production by default: the app refuses to start without a strong SECRET_KEY instead of
# silently running in debug mode with a different random key in every gunicorn worker.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    FLASK_APP=src/wsgi.py \
    FLASK_CONFIG=production

WORKDIR /app

# Install Python dependencies first so Docker caches this layer across code edits.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source, database migrations and deployment scripts.
COPY src ./src
COPY migrations ./migrations
COPY deployment ./deployment

RUN sed -i 's/\r$//' /app/deployment/docker-entrypoint.sh \
    && chmod +x /app/deployment/docker-entrypoint.sh \
    && adduser --disabled-password --gecos "" appuser \
    && mkdir -p /app/instance \
    && chown -R appuser:appuser /app/instance

USER appuser

# The default SQLite database lives here; mount a volume so it survives the container.
VOLUME ["/app/instance"]

EXPOSE 5000

# The header stands in for the HTTPS proxy, so production answers the page instead of redirecting.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import http.client, sys; c = http.client.HTTPConnection('127.0.0.1', 5000, timeout=3); c.request('GET', '/faq', headers={'X-Forwarded-Proto': 'https'}); r = c.getresponse(); sys.exit(0 if r.status == 200 else 1)"

ENTRYPOINT ["/app/deployment/docker-entrypoint.sh"]
CMD ["gunicorn", "--chdir", "src", "--bind", "0.0.0.0:5000", "--workers", "4", "--threads", "2", "wsgi:app"]
