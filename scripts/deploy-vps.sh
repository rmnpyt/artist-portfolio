#!/usr/bin/env bash
set -Eeuo pipefail

# Called from GitHub Actions over SSH:
# bash deploy-vps.sh IMAGE_REF VPS_APP_DIR COMPOSE_PROJECT_NAME
if [[ $# -ne 3 ]]; then
  echo "Usage: deploy-vps.sh IMAGE_REF VPS_APP_DIR COMPOSE_PROJECT_NAME" >&2
  exit 2
fi

export IMAGE_REF="$1"
APP_DIR="$2"
PROJECT="$3"
cd "$APP_DIR"

test -f .env || { echo "Missing production .env; deployment stopped" >&2; exit 1; }
test -f nginx.conf || { echo "Missing nginx.conf; deployment stopped" >&2; exit 1; }
test -f docker-compose.deploy.yml || { echo "Missing deployment compose; deployment stopped" >&2; exit 1; }

compose() {
  docker compose -p "$PROJECT" -f docker-compose.deploy.yml "$@"
}

# Refuse to accidentally initialize a second stack or a new database.
DB_ID="$(compose ps -q db)"
if [[ -z "$DB_ID" || "$(docker inspect -f '{{.State.Running}}' "$DB_ID")" != "true" ]]; then
  echo "Existing database container not found/running for Compose project '$PROJECT'; aborting." >&2
  exit 1
fi

# Refuse deployment when expected production data volumes do not already exist.
for volume in postgres_data static_volume media_volume; do
  docker volume inspect "${PROJECT}_${volume}" >/dev/null || {
    echo "Existing Docker volume ${PROJECT}_${volume} missing; aborting." >&2
    exit 1
  }
done

echo "Pulling immutable application image: $IMAGE_REF"
compose pull web

echo "Checking Django application and migration graph..."
compose run --rm --no-deps web python manage.py check
# Check project-owned apps only: django-summernote 0.8.20.0 proposes an upstream
# Attachment.id migration under our BigAutoField setting; it is not ours to write.
# The following `migrate` step still applies all existing migration files.
compose run --rm --no-deps web python manage.py makemigrations --check --dry-run content portfolio marketing

echo "Backing up existing PostgreSQL data before migrations..."
umask 077
mkdir -p backups
BACKUP_FILE="backups/postgres-before-deploy-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
# Pipefail ensures a failed pg_dump or gzip stops deployment.
compose exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "$BACKUP_FILE"
test -s "$BACKUP_FILE" || { echo "Database backup empty; aborting." >&2; exit 1; }
echo "Database backup saved: $APP_DIR/$BACKUP_FILE"

echo "Applying database migrations without recreating PostgreSQL..."
compose run --rm --no-deps web python manage.py migrate --noinput

echo "Collecting static assets into existing shared volume..."
compose run --rm --no-deps web python manage.py collectstatic --noinput

echo "Recreating the web container only; leaving db and nginx untouched..."
compose up -d --no-deps --no-build web

echo "Web container status:"
compose ps web
echo "Deployment command completed. Verify HTTP response and application behavior."
