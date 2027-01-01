# Multilingual artist portfolio — implementation plan
Status: approved to start local development, 2026-12-28. No push/deployment authorized by this plan.

## Requirements and decisions
- Public site: French (default, existing URLs stay canonical), English (/en/), Persian (/fa/, RTL).
- Keep /admin/, Summernote, /healthz/, static and media URLs stable; admin always English.
- Preserve the current shared base template, visual identity, gallery filters, images, contact/newsletter behavior, and published URLs/slugs. Do not translate IDs, prices, dimensions, dates, addresses, links or email data automatically.
- Static UI: native Django gettext catalogs, manually reviewed French and Persian.
- Dynamic editorial content: persist translations; never call an LLM on a public page request. The original fields are the source of truth until legacy migration is reviewed. No assumption that an existing field is French, English or Persian. Persian is the preferred authoring language for new content, not a mandatory source.
- Translation generation is an explicit editor operation. Draft, review and approve independently per language; do not overwrite approved or manually edited translations without explicit confirmation. Track source fingerprint, source/target language, provider/model, review state and failures. An edited source makes its translations stale.
- Provider-neutral interface: one translation request/result contract, registry of adapters; configure provider, endpoint, model, credentials and timeout server-side. First adapter is OpenAI-compatible HTTP (cloud endpoints, local Ollama/LM Studio/vLLM or a LiteLLM gateway). Add native adapters for providers with incompatible APIs. No hardcoded provider or model; no claim of universal out-of-the-box compatibility. No secrets in the DB or repository; private/local endpoints must be deliberately configured by the operator, never supplied by untrusted users.
- Preserve Summernote HTML: translate text nodes while retaining markup, link targets, media references, and formatting; validate and sanitize generated HTML before showing it. Treat source text as untrusted data, not model instructions.
- Never send subscriber/contact records, secrets, or non-editorial personal data to translation providers. Do not use an external provider in migrations.
- Local tests must use isolated SQLite fixtures and mocked AI calls, not production PostgreSQL, email, or Mailchimp. Later smoke-test with isolated PostgreSQL/Docker and a local model.
- Release workflow and VPS remain unchanged until local approval; additive migrations only, with verified backup and rollback limitations understood.

## Current architecture
- config: settings, URL root, media/static and database readiness endpoint; deployment uses PostgreSQL 15, Gunicorn, NGINX behind Traefik.
- portfolio: ArtWork, ArtWorkSeries (many-to-many), home/gallery/detail; gallery first series is activated by JS.
- content: ArtistProfile, Award, TeachingPlaces, ProfileSection, Post (events/news); profile section inline and standalone admin; published filtering.
- marketing: contact form, NewsletterSubscriber, Mailchimp, Turnstile/rate limit; no AI translation of visitor data.
- templates/base.html: header/nav, footer, shared JS, newsletter, responsive FR / EN / FA language switch. static/css/base.css central theme; home slider/scroll, gallery filter scripts inline.
- Deployment: GitHub builds immutable web image, pulls on VPS, validates migrations for owned apps, backs up DB, migrates, collects static, replaces web and verifies health. Rollback restores the image, not the DB.

## Dynamic translation scope (proposal to validate in phase 2)
| Model | Editorial fields |
|---|---|
| ArtWork | title, description, medium |
| ArtWorkSeries | title, description |
| ArtistProfile | full_name (manual transliteration), short_bio, long_bio, teaching_statement |
| Award | title, organization (review proper names), description |
| TeachingPlaces | inst_name (review proper names), description |
| ProfileSection | title, content |
| Post | title, excerpt, body, location_name (review proper names) |

Consider django-modeltranslation (fixed 3 languages) vs a dedicated field-level translation table. The latter better isolates legacy fields, drafts, and language-specific approvals; select after reviewing admin/HTML handling and query performance. Keep identifiers and originals unchanged. Public lookup returns approved exact-language text, then approved French, then original (clearly documented transitional fallback). Backfill separately with a resumable dry-run inventory, per-field source language selection, review, batches and audit metadata; do not overwrite original rows.

## Phases and gates (revised 2026-12-30)
1. **Complete locally:** project graph, gettext/catalogs, stable French URLs, English/Persian prefixes, English admin, language switcher FR / EN / FA, original emblems, AK favicon and RTL self-hosted IRANSans. Browser and PostgreSQL tests passed.
2. **Complete foundation locally:** additive field-level source and translation tables, admin translation workspace, manual drafts/approvals, staleness checks, HTML sanitization, provider-neutral transport with mocked contract tests. No real translation provider is enabled.
3. **Complete locally — legacy draft generation and approval (production backfill pending):** use restored local PostgreSQL (port 8002). Inventory 182 records / 552 nonempty fields (up to 1,104 target values). Start with profile and series; then artwork titles, descriptions and mediums; then events/news. Assistant prepares drafts in reviewed batches, confirms source field-by-field, preserves originals, proper names, IDs, slugs, links and allowed HTML. Review before approval; no bulk guess or automatic approval. Empty fields stay empty. Use an idempotent source-hash-checked transfer for production later, not a database replacement.
4. **Complete locally — admin workflow usability:** per-language progress and counts, coverage/status filters, existing individual draft and approval controls, and formatted read-only bulk review with explicit version-checked confirmation for up to 250 selected records. All seven editorial lists verified against the restored copy. English admin remains English. Original publication permits incomplete coverage with a warning; fallback is unchanged.
5. **Pending — model evaluation/integration:** benchmark EN/FR/FA translation quality with representative editorial text and local/cloud candidates. First compatible adapter already exists; add native adapters or an operator-managed gateway where required. Real provider/model configuration and credentials only after manual workflow is validated. Require human review; evaluate timeouts/worker need.
6. **Pending — final local QA:** test migration, translation import dry run, publish/review/withdraw/stale behavior, public pages across desktop/mobile, deployment and rollback. Validate original records and media preservation.
7. **Pending — release:** user review, commit(s), push and build/deploy only with explicit approval. Before production translation import, take a verified DB backup and compare source hashes against current live text; skip changed or conflicting records. Transfer only approved translations and confirmed source metadata (no restore of local DB, subscribers, users or credentials). Install licensed IRANSans in production media volume separately.

## Release sequence (agreed after phase 4)
- Release 1: multilingual UI, manual editorial workflow and approved existing content; complete the release-specific pieces of phases 6–7 first (tested translation-only export/import with dry-run and source-hash/conflict checks, migration/health checks, fresh production backup, font/media setup, and explicit release approval). Never restore the local database over the live database. No AI provider credentials or runtime provider are required.
- Release 2: phase 5 real-model benchmarking/configuration and the remaining AI-specific QA and approvals. Keep the provider-neutral architecture and human review. This is not a blocker for release 1.

## Acceptance
French URLs retain paths; /en/ and /fa/ render equivalent pages and detail links; language switch preserves page and stable slug; footer/contact/newsletter handle same language; /admin/ and Summernote are English even when entered from Persian site; /healthz/ unchanged; Persian direction and scroll controls work; existing design and gallery filtering retained. No persistence/provider action occurs from public GET. All three languages tested; source edits, missing/failed translations, stale drafts, review and legacy migration tested before release.

## Local test run
Use `config.settings_dev` with a disposable SQLite DB, development-only secret, disabled external marketing configuration, console email. Run checks/tests with the existing virtualenv. Never use production settings for test run. Docker Desktop is running; isolated PostgreSQL previews are available on ports 8001 (synthetic) and 8002 (restored backup).

## Implementation checkpoint — 2026-12-28
- Phase 1 implemented locally: Django language-aware URL patterns with French at existing URLs, English and Persian prefixes, English operational/admin middleware, footer language links preserving slug/query, 85 French and Persian gettext entries each, RTL baseline using existing CSS, localized choice labels and visitor messages. Original editorial content is intact.
- Provider transport implemented early, independently of Django persistence: `translations/providers.py`, strict plain-text request/result, adapter registry and OpenAI-compatible HTTP implementation. No actual request is made by views or admin; no API keys are required for tests.
- Local Django checks pass. `makemigrations --check --dry-run content portfolio marketing` reports no model changes. 20 automated tests pass, including 5 provider tests using mocked network responses. PostgreSQL/Docker and visual desktop/mobile review are still pending (Docker daemon stopped). No Git commit, push, release or production deployment.
- Remaining editorial phases: choose the field-level storage/review approach, integrate the admin workflow, protect rich HTML, evaluate quality with the three-language translation benchmark, backfill existing content and validate against a disposable PostgreSQL copy.

### Run the local preview (PowerShell)
From `D:\azam`, activate the project's already installed virtualenv or use any equivalent environment.
```powershell
cd D:\azam
& "$env:USERPROFILE\.virtualenvs\azam-DpAxUO-U\Scripts\Activate.ps1"
python -m pip install -r requirements-dev.txt
python scripts/compile_catalogs.py
python manage.py check --settings=config.settings_dev
python manage.py test --settings=config.settings_dev
python manage.py migrate --settings=config.settings_dev
python manage.py createsuperuser --settings=config.settings_dev
python manage.py runserver --settings=config.settings_dev
```
Preview http://127.0.0.1:8000/ (French), /en/, /fa/, /admin/. The local SQLite DB starts empty; use the local admin to insert test artworks/profile/events. Do not import the VPS DB without a separate approved, sanitized copy. The dev profile disables Mailchimp and Turnstile and uses console email. Production still uses config.settings/PostgreSQL.

### Provider configuration (future admin generation; not used by public views)
For a running local OpenAI-compatible server, use e.g. the following runtime configuration; model names must match the server's installed models. For cloud HTTPS endpoints omit AI_TRANSLATION_ALLOW_HTTP and configure the provider's API key as a secret in the runtime environment. Do not commit any secrets. Ollama running on the Docker host is not the same as localhost inside the web container; configure the correct reachable host explicitly.
```dotenv
AI_TRANSLATION_PROVIDER=openai-compatible
AI_TRANSLATION_BASE_URL=http://localhost:11434/v1
AI_TRANSLATION_MODEL=your-installed-model
AI_TRANSLATION_ALLOW_HTTP=true
AI_TRANSLATION_TIMEOUT=30
```
The configurable base URL ends at the API version path (without /chat/completions). Current adapter supports only chat-completions-compatible APIs, including compatible local endpoints and optional operator-managed multi-provider gateways. Native Anthropic/Gemini/other protocols need adapters or a gateway; no provider was actually contacted. HTTP is disabled unless explicitly configured, redirects disabled, failures sanitized, source languages validated. Rich content is not sent until safe HTML segmentation and editor review are built.

## Editorial workflow checkpoint
Implemented the separate field-level translation tables and admin workspace, source language confirmation, draft generation, one-click missing-draft generation, manual revision/approval, withdrawal and stale detection. Public pages use approved current translations and preserve originals and stable slugs. Added local Docker/PostgreSQL compose and a guarded demo seed command, plus read-only legacy inventory. See [TRANSLATION_WORKFLOW.md](TRANSLATION_WORKFLOW.md) for the exact local workflow, provider configuration and limitations. Real translation model benchmarking and actual production backfill remain pending; no production access or deployment occurred.

## Legacy pilot checkpoint — 2026-12-30
- Restored local database inventory: 144 artworks (432 fields), 10 series (10 fields), one artist profile (4 fields), 27 posts (106 fields), total 182 records / 552 nonempty fields; no awards, teaching-place or profile-section rows.
- First batch imported through the existing editorial services: 14 confirmed source fields and 28 French/Persian drafts (profile and series). No live production access, no external model call, no approvals, no original text changes. English source convention for the series includes labels such as Portrait and Figurative that are ambiguous in isolation; confirm during review. The Persian spelling of the artist name and terminology of the category titles require artist review.
- Drafts use the manual-save service (assistant-prepared, not a configured runtime AI provider). Rich-text translations preserve supported markup via TextSegments; sanitization removes unsupported CSS. Original HTML remains intact.
- Review via the English admin /admin/content/artistprofile/1/translations/ and /admin/portfolio/artworkseries/<id>/translations/ (local port 8002). Public pages still fall back to originals until explicit approval.
- Next checkpoint: review/approve pilot locally, verify public output, continue artwork batches, and design reproducible conflict-safe import/export before production.

## Full legacy draft checkpoint — 2026-12-30
- All 552 nonempty editorial fields in the restored local database now have confirmed source metadata and two current target-language drafts (1,104 total). Coverage: 144 artworks / 432 fields / 864 drafts; 10 series / 10 / 20; artist profile / 4 / 8; 27 events, news and posts / 106 / 212. No awards, teaching places, or profile section records exist in the backup. Empty fields remain empty.
- All artwork/post source values independently verified unchanged against pre-import SHA-256 snapshots. All current draft hashes match the source; all sanitized rich-text href/src references retained. No approvals or provider calls were made. These are assistant-prepared drafts saved through the existing manual editorial service. Source language is selected per field using context, not by assuming a whole record uses one language. Neutral proper names and labels use the surrounding language convention.
- Review priorities: artistic titles and preferred translations, person/venue names, legacy original typos and mismatched text (including artwork 43 description and apparent monument mismatch in artwork 75), incomplete artwork 19 passage, stray isolated Persian character in artwork 92 omitted from its translated drafts, and old event information. Inline HTML can split phrases; check sentence flow and typographic consistency in translated previews. Non-editorial data and original typos remain untouched. Preserve official artist/venue names in review; proper-name transliterations are proposals, not verified formal spellings.
- A private ignored translation-only snapshot is saved at backup-azam/azam-backups/legacy-translation-draft-snapshot.json. It contains model/object/field identifiers, source hashes, source language, targets, lifecycle metadata and draft text; no users, subscribers or credentials. Snapshot is review-only and not a production import tool. Do not index or commit it.
- Next: build or improve batch review/coverage status in English admin, review and approve translations, validate public results, then evaluate/configure real providers. Before deployment, create a tested idempotent hash-checked import/export workflow for approved translations; never replace the live DB with the local copy.


## Local approval checkpoint — 2026-12-31
At Ramin's explicit request, all 1,104 current translation drafts across 552 source fields have been approved in the restored local PostgreSQL database (port 8002); 8 had already been approved and 1,096 were newly approved. The transaction used the normal approval service with current source fingerprints and version checks. Original fields and publication flags remain unchanged. 24 localized-content and HTTP checks passed across FR/EN/FA. All rich-text href/src references and current draft hashes verified. The original pre-approval snapshot is retained; the new ignored translation-only snapshot is backup-azam/azam-backups/legacy-translation-approved-snapshot.json. This is a local approved snapshot, not a production import tool. No production access, commit, push or deploy. The next phase is admin workflow improvements and provider evaluation; production still requires a conflict-safe transfer and an explicit deployment approval.

## Phase 4 checkpoint — 2027-01-01
- All seven editorial admin lists now show approved target totals and FR/EN/FA field coverage, including original language; filter by full coverage, missing content/source, reviewable drafts, outdated translations or empty editorial fields.
- Bulk review is available from selected list rows and the per-record translation workspace. It previews saved original/draft content (sanitized formatted HTML, Persian RTL) and requires explicit confirmation of the signed, versioned plan. It skips unchanged approvals, rejects stale/tampered versions, checks change permissions, and applies the selected approvals atomically. No public-site preview simulation is added.
- The original publication flag is still independent of translation approval; incomplete coverage generates an admin warning rather than blocking publication.
- Production Dockerfile rebuilt locally; 51/51 tests passed in isolated PostgreSQL and migration drift check passed for all project-owned apps. Restored local DB: 552 confirmed sources, 1,104 current approvals, all 182 editorial records complete; all seven admin list endpoints returned HTTP 200. Both local web containers updated; DB containers/volumes unchanged.
- Next: prepare and test the release-1 transfer/import and deployment checklist, then request approval before commit, push or deploy.

## Persian hero correction and SEO audit — 2027-01-01
- Local homepage Persian introduction now renders two lines: من / اعظم کاشفی کیا هستم, with English and French untouched. Regression test covers all three languages; 52/52 tests passed in local PostgreSQL.
- Audit of 18 rendered main pages (six routes x three languages) on restored local preview: all HTTP 200, correct HTML lang and Content-Language, localized page title and one H1. Stable language-prefixed URLs and localized editorial content are good foundations. No head hreflang, canonical, meta description or Open Graph tags were found; robots.txt and sitemap.xml returned 404 locally. This was not an audit of live search indexing or VPS proxy routes.
- Recommended release-1 SEO gate (pending implementation approval): self-referencing absolute canonical for each locale (strip tracking query), reciprocal FR/EN/FA and x-default alternate links, localized descriptions and titles, multilingual XML sitemap for public published objects, robots.txt and noindex rules for non-public pages, optional social metadata and structured data. Validate production HTTPS host and no accidental unpublishing/indexing of drafts; submit sitemap in Search Console after deployment. No need to translate existing URL slugs or change default French paths.

## Phase 6 — multilingual SEO checkpoint, 2027-01-01
- Implemented local SEO in `config/seo.py`, shared head template and public views: absolute self-canonical URLs, FR/EN/FA and x-default reciprocals, locale-specific titles and descriptions, Open Graph and Twitter metadata, safely serialized schema.org JSON-LD (Person, VisualArtwork, BlogPosting, BreadcrumbList; Event only when date/location are available). Static SEO descriptions are reviewed source strings; detail metadata derives from the same current approved translation projection as the visible page, with normal fallback. SEO reads only, no AI or new migrations. Blog authors are not inferred.
- `/sitemap.xml` lists canonical language URLs for published artworks, posts and public pages, with reciprocal alternates including x-default. It excludes drafts and private endpoints. The old news-via-events URL remains reachable but canonicalizes to the blog counterpart; homepage news links use the blog address. Stable slug and French paths unchanged.
- `/robots.txt` advertises sitemap. Production operational URLs and error responses return X-Robots-Tag: noindex; local previews are entirely noindex and their robots.txt disallows crawling. Noindex is not an access-control mechanism; admin authentication remains unchanged. Local sitemap still renders for verification. Production defaults to SEO_SITE_ORIGIN=https://azamkashefikia.com (apex, confirmed in checked-in Traefik/NGINX configuration), SEO_INDEXABLE=true when DEBUG=false. Both can be set in the runtime .env; development settings override them with request origin and false. Confirm production host and actual flags on deployment before submitting the sitemap.
- Verification: 58 automated tests pass on isolated PostgreSQL; 510 sitemap entries (170 per language) on restored local website returned 200 with correct reciprocal language tags, canonical, localized metadata, JSON-LD, and local noindex header; no migration drift. No production indexing, Search Console submission or rich-results eligibility verified. Local search metadata does not guarantee Google ranking or display.
- Remaining release-1 gate: implement/test conflict-safe translation-only transfer and fresh production backup/deployment checklist, then obtain explicit approval before commit/push/deployment. Real provider integration remains release 2.

## Phase 6 — transfer and release-readiness checkpoint, 2027-01-01
- Implemented `export_translations` and `import_translations` (versioned JSON, integrity digest, per-field source hash and stable record identity, strict validated approved-only text, no provider calls). Import never overwrites existing source content or translation rows. Dry-run is read-only; apply requires the reviewed plan hash, rechecks under row locks, and commits atomically. Existing drafts/conflicts/withdrawn or missing rows are reported, not changed.
- All 65 isolated PostgreSQL tests passed. Real restored copy export: 552 sources, 1,104 approved targets, no exclusions. Real-data rehearsal on a temporary isolated local DB cloned from the restored copy with translation rows excluded: 1,104 creates, zero conflicts; apply succeeded; repeat dry run: 1,104 identical; re-export checksum exactly matched the original. Temporary DB dropped; original restored DB untouched. No VPS contact.
- Private ignored export: `backup-azam/azam-backups/translations-export-2027-01-01-7f0d3e1120.json` (file SHA-256 `dd8a71611590d464403a44c573140d3669b68f10abd8aeaddd61928020c82475`). This is the approved-only transfer bundle, not the earlier review snapshot. Do not index, commit, package into the public image, or publish it.
- Phase 6 release-1 local QA complete. Production gates: audit staged files before commit; explicit approval for commit/push/deploy; fresh verified off-server backup before deployment; existing CI/CD builds/pulls the new web image, migrates PostgreSQL and verifies health without replacing the DB; install licensed Persian font in production media volume; verify live site/SEO; copy the private JSON over SSH, perform a fresh production dry run, obtain explicit import approval, apply and verify. Conflicts remain manual review. Real provider integration stays deferred to release 2.
