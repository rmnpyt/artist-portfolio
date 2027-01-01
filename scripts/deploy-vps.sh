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

DB_ID="$(compose ps -q db)"
if [[ -z "$DB_ID" || "$(docker inspect -f '{{.State.Running}}' "$DB_ID")" != "true" ]]; then
  echo "Existing database container not found/running for Compose project '$PROJECT'; aborting." >&2
  exit 1
fi

for volume in postgres_data static_volume media_volume; do
  docker volume inspect "${PROJECT}_${volume}" >/dev/null || {
    echo "Existing Docker volume ${PROJECT}_${volume} missing; aborting." >&2
    exit 1
  }
done

# Capture the *local image ID*; it remains usable even if the previous release
# was built locally or GHCR tags are later moved. Never remove it during deploy.
OLD_WEB_ID="$(compose ps -q web)"
if [[ -z "$OLD_WEB_ID" || "$(docker inspect -f '{{.State.Running}}' "$OLD_WEB_ID")" != "true" ]]; then
  echo "Existing web container is not running; cannot guarantee rollback." >&2
  exit 1
fi
PREVIOUS_IMAGE_ID="$(docker inspect -f '{{.Image}}' "$OLD_WEB_ID")"
docker image inspect "$PREVIOUS_IMAGE_ID" >/dev/null
echo "Previous web image available for rollback: $PREVIOUS_IMAGE_ID"

ROLLBACK_ARMED=0
rollback_on_failure() {
  local original_status=$?
  trap - EXIT
  if [[ "$original_status" -eq 0 || "$ROLLBACK_ARMED" -ne 1 ]]; then
    exit "$original_status"
  fi

  echo "DEPLOYMENT FAILED: restoring previous web image $PREVIOUS_IMAGE_ID" >&2
  # Code rollback only. The database schema and shared static files are NOT
  # reversed; incompatible database migrations require manual recovery.
  export IMAGE_REF="$PREVIOUS_IMAGE_ID"
  if compose up -d --no-deps --no-build web && compose exec -T nginx nginx -s reload; then
    echo "ROLLBACK: previous web image restored; verify the live site." >&2
  else
    echo "ROLLBACK FAILED: manual intervention needed immediately." >&2
  fi
  exit "$original_status"
}
trap rollback_on_failure EXIT

echo "Pulling immutable application image: $IMAGE_REF"
compose pull web

echo "Checking Django application and migration graph..."
compose run --rm --no-deps web python manage.py check
# Third-party django-summernote currently proposes an upstream Attachment.id
# change when checked globally; only check migrations owned by this project.
compose run --rm --no-deps web python manage.py makemigrations --check --dry-run content portfolio marketing translations

echo "Backing up existing PostgreSQL data before migrations..."
umask 077
mkdir -p backups
BACKUP_FILE="backups/postgres-before-deploy-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
compose exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "$BACKUP_FILE"
test -s "$BACKUP_FILE" || { echo "Database backup empty; aborting." >&2; exit 1; }
echo "Database backup saved: $APP_DIR/$BACKUP_FILE"

echo "Applying committed Django migrations..."
compose run --rm --no-deps web python manage.py migrate --noinput

echo "Collecting static assets into the shared volume..."
compose run --rm --no-deps web python manage.py collectstatic --noinput

echo "Replacing web container only (db and nginx stay running)..."
ROLLBACK_ARMED=1
compose up -d --no-deps --no-build web

echo "Waiting for Django and PostgreSQL readiness..."
ready=0
for attempt in $(seq 1 20); do
  if compose exec -T web python -c 'import urllib.request; request=urllib.request.Request("http://127.0.0.1:8000/healthz/", headers={"Host": "azamkashefikia.com"}); response=urllib.request.urlopen(request, timeout=5); assert response.status == 200' >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 3
done
if [[ "$ready" -ne 1 ]]; then
  echo "Django readiness failed after 20 attempts." >&2
  compose logs --tail=60 web >&2 || true
  exit 1
fi

# Nginx uses a statically resolved 'web' upstream. Reload so it resolves the
# newly created container IP before probing the real reverse-proxy path.
echo "Reloading existing nginx upstream configuration..."
compose exec -T nginx nginx -s reload

echo "Verifying nginx -> Django -> database response..."
proxy_ready=0
for attempt in $(seq 1 10); do
  if compose exec -T nginx wget -q -T 5 -O - --header='Host: azamkashefikia.com' http://127.0.0.1/healthz/ | grep -q '"status": "ok"'; then
    proxy_ready=1
    break
  fi
  sleep 2
done
if [[ "$proxy_ready" -ne 1 ]]; then
  echo "Nginx-to-Django readiness failed." >&2
  exit 1
fi

ROLLBACK_ARMED=0
echo "HEALTH CHECK PASSED: web + database and nginx proxy."
compose ps web
echo "Deployment complete. Database schema and static volume remain shared across releases."
