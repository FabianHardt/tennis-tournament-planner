#!/bin/sh
# docker-entrypoint.sh: initialize the DB and then exec the provided CMD
set -e

# If DATABASE_URL points to PostgreSQL, attempt a bootstrap step:
# - connect to server using superuser creds (PG_SUPERUSER/PG_SUPERPASS) when necessary
# - create the target database if it doesn't exist
# - create the app role and grant privileges when appropriate
if [ -n "${DATABASE_URL:-}" ] && echo "${DATABASE_URL}" | grep -qE '^postgresql(\+|:|$)'; then
  echo "[entrypoint] Detected PostgreSQL DATABASE_URL -> attempting bootstrap (create DB/role if missing)"
  python - <<'PY'
import os, time, traceback
try:
  from sqlalchemy.engine import make_url
  import psycopg

  raw = os.environ.get('DATABASE_URL') or os.environ.get('SQLALCHEMY_DATABASE_URI')
  url = make_url(raw)
  pg_host = url.host or os.environ.get('PG_HOST', 'localhost')
  pg_port = url.port or int(os.environ.get('PG_PORT', 5432))
  target_db = url.database
  app_user = url.username
  app_pass = url.password

  super_user = os.environ.get('PG_SUPERUSER') or (url.username if url.username == 'postgres' else None)
  super_pass = os.environ.get('PG_SUPERPASS') or (url.password if url.username == 'postgres' else None)

  if not target_db:
    print('[entrypoint] No database name found in DATABASE_URL; skipping Postgres bootstrap')
  else:
    # Try connecting to the target DB to see if it's already available
    try:
      conn = psycopg.connect(host=pg_host, port=pg_port, user=app_user, password=app_pass, dbname=target_db)
      conn.close()
      print(f'[entrypoint] Target database "{target_db}" already accessible')
    except Exception:
      print(f'[entrypoint] Target DB "{target_db}" not accessible - will try to create using superuser creds')
      if not super_user or not super_pass:
        print('[entrypoint] No superuser credentials (PG_SUPERUSER/PG_SUPERPASS) available; cannot create DB automatically')
      else:
        # Connect to postgres maintenance DB with retries
        max_tries = 12
        sup_conn = None
        for i in range(max_tries):
          try:
            sup_conn = psycopg.connect(host=pg_host, port=pg_port, user=super_user, password=super_pass, dbname='postgres')
            sup_conn.autocommit = True
            print(f'[entrypoint] Connected to postgres server as {super_user}')
            break
          except Exception:
            print(f'[entrypoint] waiting for postgres at {pg_host}:{pg_port} ({i+1}/{max_tries})...')
            time.sleep(2)

        if not sup_conn:
          print('[entrypoint] Could not connect to postgres server as superuser; aborting create')
        else:
          try:
            cur = sup_conn.cursor()
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            if cur.fetchone():
              print(f'[entrypoint] Database "{target_db}" already exists')
            else:
              cur.execute(f"CREATE DATABASE \"{target_db}\" WITH ENCODING 'UTF8'")
              print(f'[entrypoint] Created database "{target_db}"')

            if app_user and app_user != super_user:
              cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (app_user,))
              if not cur.fetchone():
                cur.execute(f"CREATE ROLE \"{app_user}\" WITH LOGIN PASSWORD %s", (app_pass,))
                print(f'[entrypoint] Created role "{app_user}"')
              cur.execute(f"GRANT ALL PRIVILEGES ON DATABASE \"{target_db}\" TO \"{app_user}\"")
              print(f'[entrypoint] Granted privileges on "{target_db}" to "{app_user}"')
          except Exception:
            print('[entrypoint] Exception while creating DB/role:')
            traceback.print_exc()
          finally:
            try:
              cur.close()
            except Exception:
              pass
            try:
              sup_conn.close()
            except Exception:
              pass
except Exception:
  print('[entrypoint] Unexpected error in Postgres bootstrap:')
  traceback.print_exc()
PY
fi

# if environment variable SKIP_DB_INIT is set to '1', skip DB initialization
if [ "${SKIP_DB_INIT:-0}" != "1" ]; then
  echo "[entrypoint] Applying database migrations..."
  flask --app app db upgrade
  echo "[entrypoint] Migrations applied"
else
  echo "[entrypoint] SKIP_DB_INIT=${SKIP_DB_INIT} -> skipping DB initialization"
fi

# Optionally create an admin user from environment variables
# Provide ADMIN_USERNAME and ADMIN_PASSWORD to create the admin account.
# If ADMIN_FORCE=1, an existing user with same username will be made admin, unlocked and password overwritten.
if [ -n "${ADMIN_USERNAME:-}" ] && [ -n "${ADMIN_PASSWORD:-}" ]; then
  echo "[entrypoint] ADMIN_USERNAME provided -> attempting to create/update admin user '${ADMIN_USERNAME}'"
  python - <<'PY'
from app import app, db
from tennis.models import User
import os

USERNAME = os.environ.get('ADMIN_USERNAME')
PASSWORD = os.environ.get('ADMIN_PASSWORD')
FORCE = os.environ.get('ADMIN_FORCE', '0') == '1'

with app.app_context():
    existing = User.query.filter(User.username == USERNAME).first()
    if existing:
        if not FORCE:
            print(f"[entrypoint] User '{USERNAME}' already exists; no changes made.")
        elif existing.rolle == 'admin' and existing.is_active and existing.check_password(PASSWORD):
            # Ein neuer Hash würde bei jedem Neustart alle Anmeldungen beenden.
            print(f"[entrypoint] User '{USERNAME}' already has this password; no changes made.")
        else:
            existing.rolle = 'admin'
            existing.gesperrt_am = None
            existing.set_password(PASSWORD)
            db.session.add(existing)
            db.session.commit()
            print(f"[entrypoint] User '{USERNAME}' updated and set as admin.")
    else:
        u = User(username=USERNAME, rolle='admin')
        u.set_password(PASSWORD)
        db.session.add(u)
        db.session.commit()
        print(f"[entrypoint] Admin user '{USERNAME}' created.")
PY
else
  echo "[entrypoint] No ADMIN_USERNAME/ADMIN_PASSWORD provided -> skipping admin creation"
fi

# exec the container CMD (e.g. gunicorn ...)
exec "$@"
