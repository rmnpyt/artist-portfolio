# Production CI/CD deployment

Publishing a GitHub Release automatically builds **and deploys** the image.
For manual runs, open **Actions → Deploy production → Run workflow** on the
`main` branch and choose an action:
- **build-only** (default): build and publish an image to GHCR; never contact the VPS.
- **build-and-deploy**: build/publish and then deploy to the VPS.

Ordinary commits do not deploy. GitHub Actions builds the image and publishes
it to GitHub Container Registry (GHCR). The VPS only pulls the image.

The deployment preflight checks migrations for project-owned apps (`content`,
`portfolio`, `marketing`, `translations`). The pinned `django-summernote==0.8.20.0` currently
proposes an `Attachment.id` migration when `makemigrations` is run globally;
that third-party migration is not generated or applied automatically. The
normal `migrate` command still applies all committed migrations across apps.

## Before the first deployment

1. **Back up production off-server.** Take a verified PostgreSQL dump and
   preserve the existing VPS `.env`, `nginx.conf`, media volume, and Docker
   Compose project information. Verify that the database is compatible with
   the migrations in this repository, especially `content.0002`–`0005`.
2. Find the *existing* Compose project name with:
   `docker inspect <existing-db-container> --format '{{ index .Config.Labels "com.docker.compose.project" }}'`.
   The `VPS_COMPOSE_PROJECT` secret MUST be this exact project name.
   Check that the current volumes are named
   `<project>_postgres_data`, `<project>_static_volume`, and
   `<project>_media_volume`. If they are not, adjust the production Compose
   file first and do not run the deployment.
3. Set `VPS_APP_DIR` to the **existing project directory** containing the
   production `.env` and `nginx.conf`. Do not create a new directory
   with a new Compose project/volumes. The pipeline uploads two deployment
   files there; it does not replace production `.env`.
4. Configure the VPS's Docker client to pull from GHCR. For a private package,
   create a read-only GitHub package token and run this once on the VPS as
   the **same Linux account used by the workflow**:
   `echo "$GHCR_READ_TOKEN" | docker login ghcr.io -u YOUR_GITHUB_USERNAME --password-stdin`.
   Never store the token in the repository or Actions logs.
5. Create a dedicated SSH deploy user with access to Docker and the existing
   deployment directory. Treat Docker access as root-equivalent. Install its
   SSH public key under `~/.ssh/authorized_keys`. Verify the server SSH host
   key through a trusted channel before saving it in a GitHub secret.
6. In GitHub repository **Settings → Environments**, create the `production`
   environment. Optionally require reviewer approval for deployments. In
   **Settings → Secrets and variables → Actions**, set:
   - `VPS_HOST`: server hostname or IP.
   - `VPS_USER`: deploy SSH username.
   - `VPS_SSH_PRIVATE_KEY`: full SSH private key, including delimiters.
   - `VPS_SSH_KNOWN_HOSTS`: verified known_hosts entry for the VPS.
   - `VPS_APP_DIR`: absolute path to existing app directory on VPS.
   - `VPS_COMPOSE_PROJECT`: exact current Compose project name.
   - optional Actions variable `VPS_SSH_PORT` (default `22`).
7. Ensure `docker compose`, `gzip`, and `bash` are installed on the VPS,
   the external Docker network `proxy` exists, and the database container
   is already running. Confirm the production image can use the running DB.
8. Make and push a commit containing the workflow and deployment files.
   The pipeline does **not** start until that commit is on GitHub.
   Verify the first deployment in a maintenance window; do not publish the
   first release before migration and backup verification.

## What deploy does

- Build the Docker image on a GitHub-hosted runner, push it to GHCR, and deploy
  the immutable image **digest** (not a moving `latest` tag).
- Upload only `docker-compose.deploy.yml` and `scripts/deploy-vps.sh`.
- Verify the existing database container and named data volumes.
- Pull the image; run `check` and `makemigrations --check --dry-run`.
- Create a timestamped compressed PostgreSQL dump in `<appdir>/backups/`.
  **Also ship and test backups off-server**; local backups alone are not enough.
- Run Django `migrate`, then `collectstatic`, then
  `docker compose up -d --no-deps --no-build web`.
  The Compose operation does not recreate the DB or NGINX containers.
- Save the existing running web container's image ID before updating. After
  replacing web, poll Django's `/healthz/` readiness endpoint (including a
  `SELECT 1` against PostgreSQL), reload NGINX to refresh its `web` upstream
  DNS resolution, and check the endpoint through the NGINX reverse proxy.
- If web replacement or readiness checks fail, automatically attempt to
  restore the previous web *image*, reload NGINX, and fail the Actions run.
  Logs clearly report if the rollback attempt itself fails.

## Health checks and limitations

- `GET /healthz/` returns HTTP 200 only when Django can query its primary
  database; otherwise it returns 503. It is a lightweight readiness probe,
  not a substitute for testing page rendering, newsletter, media, or TLS.
- On a failed readiness check the old web image is restored *in place*;
  PostgreSQL and NGINX containers are not recreated. A short interruption
  during web replacement or rollback is possible.
- **Rollback does not reverse schema migrations, database writes, or collected
  static assets.** A backward-incompatible migration can make the restored
  code fail. Plan additive/backward-compatible migrations and maintain tested
  off-server backups for recovery. Failures before web replacement (for
  example during migrations) abort without attempting an image rollback.
- Health checks use the project's current production domain
  `azamkashefikia.com` for the HTTP Host header. Update the probe in
  `scripts/deploy-vps.sh` if the domain changes.
- The reverse-proxy probe checks NGINX locally, not public TLS or external
  DNS. Verify the public HTTPS site after deployment; a future independent
  external smoke test would cover that additional path.

## Important notes

- The deployment Compose file deliberately does **not** mount `.:/app`:
  that old bind mount would shadow the application inside the image.
- This is an in-place, brief-restart deployment, not zero downtime.
- Schema migrations **change the database schema** even though the database
  container and volume are preserved. A code/image rollback does **not**
  automatically reverse schema migrations.
- The deployed release may need extra environment variables such as
  `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY` in the production `.env`.
- The current Django tests are **not** run by this workflow. Add tests later
  as a separate pre-deploy job. Do not assume a successful build implies
  application functionality.
- GitHub Release or manual deployment can affect live users. Protect the
  `main` branch and production environment, and keep SSH credentials limited.

## Multilingual SEO verification (release 1)
The web app serves `/robots.txt` and `/sitemap.xml` through the existing NGINX catch-all proxy. `SEO_SITE_ORIGIN` is an optional web runtime environment setting (default `https://azamkashefikia.com`); use the actual canonical HTTPS origin without path/query. `SEO_INDEXABLE` defaults to true when DEBUG=false; explicitly verify it for production. Neither value is a secret. Local developer settings always disable search indexing.
After an authorized deployment, inspect public HTTP responses and confirm the sitemap does not contain localhost, www duplicates, unpublished records, or non-canonical news-via-events aliases:

```bash
curl -fsS https://azamkashefikia.com/robots.txt
curl -fsS https://azamkashefikia.com/sitemap.xml
curl -fsS https://azamkashefikia.com/fa/ | grep -E 'rel="(canonical|alternate)"|name="description"'
curl -sSI https://azamkashefikia.com/fa/ | grep -iE 'HTTP/|Content-Language|X-Robots-Tag'
curl -sSI https://azamkashefikia.com/admin/login/ | grep -i 'X-Robots-Tag'
```
Confirm public pages are not noindex, operational pages are noindex, the canonical URLs use the intended HTTPS host, and all language variants are accessible; then submit the sitemap in Google Search Console if the property is verified. This does not modify the CI/CD trigger or deployment script. No Search Console action is performed by local testing.

## Approved translations (first multilingual deployment)
After backing up production, run the existing manual build-and-deploy workflow to replace the web image and apply additive migrations. The image contains import/export code, **not** the private translation bundle. Do not recreate PostgreSQL or restore the local database over production. Verify the new web and media (including licensed Persian font), and follow the reviewed dry-run/apply procedure in [docs/TRANSLATION_WORKFLOW.md](docs/TRANSLATION_WORKFLOW.md). Take a fresh backup before importing if the earlier deployment backup is no longer current. The apply command requires the plan checksum from the live dry run; skip and review conflicts. The image rollback does not reverse imported rows or schema changes. Keep the private export and pre-deploy backup off-server; remove the temporary copy from the web container after verification.
