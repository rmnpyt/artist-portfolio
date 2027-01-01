# Editorial translations — local workflow

## Architecture
The original editorial columns remain authoritative. The new `translations` app stores a confirmed source language per object and field (`EditorialSource`), and a separate draft and approved snapshot per target language (`FieldTranslation`). The allowlist in `registry.py` includes portfolio artworks/series, bios, awards, teaching places, profile sections, news and events. It excludes prices, dimensions, IDs, dates, slugs, addresses, contacts, subscriber emails and links; the artist name is manual-only. Proper names and factual claims need editorial review.

Public views batch-fetch approved text, with no provider call or write. Lookup priority: original if the requested language is the confirmed source; current approved requested-language text; current approved French; original. Unknown legacy fields remain original. Hashes bind each draft/approval to the original text and confirmed language; edited sources or changed language invalidate prior translations. Stale text is retained for review but not publicly used. Editing a draft does not replace the approved snapshot. Original publication flags still control visibility. Delete an editorial object and its translation rows are deleted; no legacy records are rewritten by migrations.

## Azam's workflow
1. In the English admin, add/edit an artwork, series, profile, award, teaching place, profile section, or post. Write originals in Persian, English or French. New admin editorial records default to unpublished; deliberately publish the original after review. For inline profile sections, save the parent, then open the standalone Profile Sections admin.
2. Save the original. Open **Manage translations** on its change form.
3. Confirm the source language of each nonempty field. This is important because older records mix French and English, sometimes within one record. Do not guess a language for ambiguous content.
4. Click **Generate all missing AI drafts** (JavaScript makes sequential protected requests), or generate individually for a field/language. Only confirmed fields are sent, existing drafts are skipped by the bulk action, and names marked manual-only are never sent. Generation is not publication.
5. Review, edit and Save draft. Rich fields use the same Summernote visual editor as the original content, with a compact formatting toolbar, right-to-left Persian writing, and a readable sanitized original preview. Plain fields use normal text inputs. HTML is stored internally, never exposed as raw markup in the translation workspace. Supported links, formatting and media URLs are retained. AI only receives text segments, not markup or URL attributes. Unsupported or unsafe HTML/style/embeds may be stripped from translated drafts; the original is unchanged. Review before approving.
6. Click **Approve saved draft** separately for each target. Visitors see approved current translations. Withdraw approval to hide a translation without deleting its draft. Explicitly check Replace existing draft before regenerating an existing draft. If source or draft changed in another tab, reload instead of overwriting.
7. Publish the underlying original record when ready. The workflow does not force all translations to be approved before an original can be published, preserving the existing site behavior.

The synchronous per-target API request is bounded; bulk generation is sequential in the browser. Long source text may need splitting. Slow local models or hosted endpoints may require tuned Gunicorn/NGINX timeouts or a future background worker before production use. A failed or incompatible provider leaves current approved content untouched.

## Local Docker preview
Run from `D:\azam` using Docker Desktop:

```powershell
docker compose -p azam-i18n-local -f docker-compose.local.yml up -d db
docker compose -p azam-i18n-local -f docker-compose.local.yml build web
docker compose -p azam-i18n-local -f docker-compose.local.yml run --rm web python manage.py migrate --noinput
docker compose -p azam-i18n-local -f docker-compose.local.yml run --rm web python manage.py test
docker compose -p azam-i18n-local -f docker-compose.local.yml run --rm web python manage.py seed_translation_demo
docker compose -p azam-i18n-local -f docker-compose.local.yml up -d web
docker compose -p azam-i18n-local -f docker-compose.local.yml exec web python manage.py createsuperuser
```

Preview http://127.0.0.1:8001/, /en/, /fa/, /admin/. This uses PostgreSQL 15 with fresh named volumes, a loopback web port, no database host port, disabled Mailchimp/Turnstile and console email. The demo command only seeds an empty isolated local DB and skips existing editorial records. Its records are synthetic, with manually approved fixture translations, not real AI results. Do not use these settings or dummy database credentials in production.

To stop the preview without deleting data:
`docker compose -p azam-i18n-local -f docker-compose.local.yml stop`

## Provider setup (optional; no keys are needed to run tests)
Create an ignored file `D:\azam\.env.translation-local` for the local Compose web container. Example for a local server running on the Windows host:

```dotenv
AI_TRANSLATION_PROVIDER=openai-compatible
AI_TRANSLATION_BASE_URL=http://host.docker.internal:11434/v1
AI_TRANSLATION_MODEL=your-installed-model
AI_TRANSLATION_ALLOW_HTTP=true
AI_TRANSLATION_TIMEOUT=30
```

Use the actual endpoint and model for your host. For a compatible HTTPS cloud provider or gateway, set its API base URL (ending at /v1 or equivalent), model, and `AI_TRANSLATION_API_KEY` in the same local ignored file. Do not enable HTTP for remote cloud APIs. Recreate only the local web container with `docker compose -p azam-i18n-local -f docker-compose.local.yml up -d --force-recreate web` after config changes. A provider registry permits further native adapters; a compatible multi-provider gateway can expose many vendors through the existing adapter. Not all vendors natively use the same API, and no real model or provider credentials were configured during this implementation.

## Existing production content
The deployment migrations create the two translation tables and allow blank slugs at creation of new artworks/series; existing IDs, records, slug strings, image references and relationships remain intact. No AI calls in migrations. Start with a verified backup and a sanitized/restored staging copy, then inventory current source language coverage with:

```bash
python manage.py translation_inventory --json
```

This is a read-only editorial coverage report (counts only, not content). Confirm source languages field-by-field, generate missing drafts, review and approve. Never bulk-relabel unknown text or overwrite the source fields. Real-model quality evaluation, provider selection, and production backfill remain separate gates. Do not publish a release or trigger deployment without approval.

## Verified local results
- 41/41 automated tests passed in isolated SQLite and in the local Docker PostgreSQL 15 stack. Includes a historical-migration upgrade test with existing original records/slug/image/series relationships, all editorial content types, admin permissions and CSRF, draft/approval/staleness, HTML safety, provider failures and structured-output validation, and a real HTTP exchange with a deterministic loopback fake provider.
- Docker image built from the production Dockerfile, project-owned migration-drift check passed, local DB migrations ran and the synthetic demo seeded successfully.
- Seven headless Edge checks passed: desktop French/English/Persian galleries, mobile Persian home/gallery/artwork detail and English About. Tested locale attributes, expected text, gallery first-category behavior, language links and lack of horizontal overflow. Inspected Persian mobile screenshots. No actual production data or real AI model was contacted.
- Preview remains running at http://127.0.0.1:8001/. A local admin user must be created with the command above. No commit/push/deployment performed.

## Navbar, favicon and self-hosted Persian font
- The language switcher lives in the responsive navbar in FR / EN / FA order, retaining the current page and query string. Active emblems: Canadian maple leaf traced from the supplied flag (red), Quebec fleur-de-lis vectorized from the supplied PNG (solid blue, without an outline), and the supplied Kaviani flag (WebP). The orange active segment follows the site palette. The original AK favicon is provided as SVG and ICO.
- IRANSans is commercial: obtain a licensed webfont from https://fontiran.com/fonts/iransans. Put licensed files under MEDIA_ROOT/fonts/iransans/ (not in Git or the public Docker image). Supported filenames are IRANSans-Variable.woff2 (or .woff), or IRANSans-Regular.woff2 and IRANSans-Bold.woff2 (or .woff). Use the corresponding media volume for each local stack and production. The site detects these files automatically and loads only available files for Persian pages; Tahoma/Arial are the fallback until the files are provided. No Persian font is fetched from an external service.
- 44 tests passed on SQLite and local Docker PostgreSQL. Thirteen browser checks passed at widths 320 to 1440, across the synthetic and restored-backup previews. Both local web containers were rebuilt without replacing DB containers or volumes. No commit, push, or deployment.

## Current legacy translation batch — 2026-12-30
Use the restored backup preview at http://127.0.0.1:8002/admin/. The English-language admin has one active local staff account. Open Artist profiles > the profile > Manage translations; review 8 draft translations of the 4 fields, then Artwork series > Manage translations for 20 title drafts. Confirm the artist name and ambiguous category labels. Save revisions before approving each target language. The 28 drafts are assistant-prepared via the manual-save service; no real runtime provider was called. Original fields, publication flags, images and slugs remain untouched; drafts are not visible on public pages before approval. Do not copy this local database to production. Further legacy batches and a guarded source-hash-checked translation transfer are pending.

### Translation editor usability checkpoint
The rich-text editor uses the existing local django-summernote iframe, with code view and new media uploads omitted from its toolbar. The original and last-approved previews use a light readable surface rather than legacy dark-on-dark styles. The saved draft is synchronized before Save or Approve; unchanged browser HTML normalization does not alter the persisted draft. All validation, source hashes, independent review and approval remain server-side.

## Complete legacy draft inventory
All 1,104 target drafts are now present for 552 original nonempty fields on the local restored preview (port 8002); every draft fingerprint is current. Existing original artwork/post values and rich-text link/media references were verified unchanged. No approvals have been made. Public pages still use the established fallback. Review/approve through the workspace; a bulk review UX is a separate improvement, not permission to publish all translations without editorial review. A local-only review snapshot is under backup-azam/azam-backups/legacy-translation-draft-snapshot.json; never commit or import it directly to production.


## Local approval checkpoint — 2026-12-31
At Ramin's explicit request, all 1,104 current translation drafts across 552 source fields have been approved in the restored local PostgreSQL database (port 8002); 8 had already been approved and 1,096 were newly approved. The transaction used the normal approval service with current source fingerprints and version checks. Original fields and publication flags remain unchanged. 24 localized-content and HTTP checks passed across FR/EN/FA. All rich-text href/src references and current draft hashes verified. The original pre-approval snapshot is retained; the new ignored translation-only snapshot is backup-azam/azam-backups/legacy-translation-approved-snapshot.json. This is a local approved snapshot, not a production import tool. No production access, commit, push or deploy. The next phase is admin workflow improvements and provider evaluation; production still requires a conflict-safe transfer and an explicit deployment approval.

## Phase 4: coverage, batch review and publication — 2027-01-01
- Each editorial list has a Translation coverage column (approved targets / required targets) and FR/EN/FA field counts, including the confirmed original language. Empty original fields require no translations. The Translation status filter selects fully approved, drafts to review, missing translations/source, outdated translations, or no translatable content. Review/stale statuses can overlap with coverage (e.g. a newer draft beside an existing approval).
- To review several records, select up to 250 rows, choose **Review and approve saved translation drafts**, and click Go. The workspace also offers the action for just that record. Expand the records to review the original and saved draft previews; rich text is rendered read-only, with Persian RTL. This is a formatted editorial preview, not a simulation of the public page. Unsaved editor changes are not included.
- Only current saved drafts needing review appear. Existing unchanged approvals are skipped. Confirm the reviewed plan explicitly; it expires after 30 minutes. If a source, draft, approval or permission changes in the meantime, reload and review again. The operation is CSRF-protected, signed, version-checked and transactional; no partial approval on failure.
- Approving translations does not publish the original. Publishing an original with incomplete translation coverage warns the editor, but permits the established fallback policy. An unpublished original remains unpublished.
- Latest verification: 51 automated tests pass in isolated local PostgreSQL; project-owned migration drift check passes. Restored preview (port 8002) still contains all 552 confirmed sources and all 1,104 approved translations, with full coverage for all 182 editorial records. All seven editorial admin lists return HTTP 200. No real AI provider is configured, no production access, and no commit/push/deploy.
- Release 1 requires a tested translation-only export/import with dry-run and conflict checks, a fresh verified live DB backup, production font setup, deployment verification and explicit user approval. Real provider evaluation/configuration is deferred to release 2.

## Approved translation transfer (release 1)
Use the versioned, approved-only export/import commands in the deployed Django image, not a database restore. Export from the intended reviewed staging database, e.g. on the restored local web container:

```powershell
docker exec azam-i18n-backup-web-1 python manage.py export_translations --output /tmp/translations-export.json
docker cp azam-i18n-backup-web-1:/tmp/translations-export.json D:/azam/backup-azam/azam-backups/translations-export.json
docker exec azam-i18n-backup-web-1 rm /tmp/translations-export.json
````
The export creates a new file exclusively, rejects unsafe approved content, includes only current approved snapshots, source languages, SHA-256 fingerprints and approval provenance. It never includes unapproved drafts, original text, private user/contact/subscriber records, credentials or media. Stable record identity includes model/PK, slug (when present), creation timestamp; child models without creation timestamps also bind parent identity and all allowlisted editorial fields, conservatively skipping changed child records. Bundle checksum detects accidental corruption, not malicious replacement; transfer privately over authenticated SSH, verify the file SHA-256 separately. The local bundle and backups are ignored by Git and Docker.

After authorized deployment and backup, upload the bundle outside web-accessible directories (chmod 600). Select the existing web container by the exact production Compose project/service labels. Use the same authorized Docker user (or sudo where required), not an alternate database or volume. Example, from a Bash shell:

```bash
PROJECT=your_existing_compose_project
BUNDLE=/absolute/private/path/translations-export.json
sha256sum "$BUNDLE"
mapfile -t WEB_IDS < <(docker ps -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=web")
[[ ${#WEB_IDS[@]} -eq 1 ]] || { echo "Expected exactly one running web container"; exit 1; }
WEB_ID="${WEB_IDS[0]}"
docker cp "$BUNDLE" "$WEB_ID:/tmp/translations-export.json"
docker exec "$WEB_ID" python manage.py import_translations /tmp/translations-export.json --dry-run
```
Review the counts and conflict identifiers (no text in the report). Only after explicit approval copy the printed production plan SHA-256 and apply:

```bash
docker exec "$WEB_ID" python manage.py import_translations /tmp/translations-export.json --apply --expect-plan REVIEWED_PRODUCTION_PLAN_SHA256
docker exec "$WEB_ID" python manage.py import_translations /tmp/translations-export.json --dry-run
docker exec "$WEB_ID" rm /tmp/translations-export.json
```
Never use a local rehearsal plan hash in production. Apply rechecks the plan under PostgreSQL row locks and uses one atomic transaction. New targets are inserted with the approved text also serving as the initial draft; original approval timestamps/provenance are preserved. Identical approvals are no-ops; conflicting existing translations (including unapproved drafts and withdrawn/stale rows), source languages, missing records, changed originals or identity mismatches are skipped without overwriting. An unexpected write failure rolls back all inserts. If the reviewed plan changes, rerun dry-run and review. Keep the approved bundle and verified pre-deploy dump privately. After apply, expected new rows become identical; resolve skipped conflicts by editorial review, not automatic overwrite. No production operation is authorized by this documentation alone.
