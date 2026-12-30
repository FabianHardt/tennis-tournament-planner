# Dockerfile für Tennis-Doubles Flask-Projekt (optimiert)
FROM python:3.12-slim

# Set common environment variables early to leverage layer caching
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_DEFAULT_TIMEOUT=100

WORKDIR /app

# Bibliotheken für pg_dump und pg_restore
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpq5 liblz4-1 libzstd1 \
 && rm -rf /var/lib/apt/lists/*

# Für den Dienst `sicherung`. Version wie der Server in deploy/docker-compose*.yml.
COPY --from=postgres:16.13-trixie /usr/lib/postgresql/16/bin/pg_dump /usr/lib/postgresql/16/bin/pg_restore /usr/local/bin/

# Copy requirements first to take advantage of Docker cache when dependencies don't change
COPY requirements.txt /app/

# Ohne fertiges Paket soll der Bau abbrechen, denn einen Compiler gibt es im Image nicht.
RUN pip install --upgrade pip \
 && pip install --only-binary=:all: -r requirements.txt gunicorn

# Copy application code
COPY . /app

# Beide Handbücher (Zensical) nach handbuch_build/ bauen, Flask liefert sie unter /handbuch aus
RUN zensical build --strict \
 && zensical build --strict -f mkdocs-spieler.yml

# Copy an entrypoint that will initialize the DB before starting the app
# place it under /usr/local/bin and make it executable
COPY deploy/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# Create a non-root user and give ownership of the app directory and entrypoint
RUN addgroup --system app && adduser --system --ingroup app app \
 && chown -R app:app /app /usr/local/bin/docker-entrypoint.sh \
 && chmod +x /usr/local/bin/docker-entrypoint.sh

# Switch to the non-root user from here on
USER app

# Expose the application port
EXPOSE 5000

# Entrypoint will perform DB initialization and then exec the CMD (gunicorn by default)
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]

# Der Benutzer app hat kein Home, in dem gunicorn seinen Steuer-Socket anlegen könnte.
ENV GUNICORN_CMD_ARGS="--no-control-socket"

# Ohne eigenen SECRET_KEY startet die App so nicht.
ENV FLASK_DEBUG=false

# Zeigt die Fußzeile Admins an. Erst hier, damit eine neue Version den Cache nicht verwirft.
ARG VERSION=entwicklung
ENV APP_VERSION=$VERSION

# Default command: start gunicorn WSGI server
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app:app", "--workers", "3", "--timeout", "120"]
