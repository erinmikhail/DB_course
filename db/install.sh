#!/usr/bin/env bash
set -euo pipefail

for script in /project-db/0[1-7]_*.sql; do
    psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v ON_ERROR_STOP=1 -1 -f "$script"
done
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -1 \
    -v app_user="$APP_DB_USER" -v app_password="$APP_DB_PASSWORD" -f /project-db/08_permissions.sql
