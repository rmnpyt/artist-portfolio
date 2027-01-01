"""Read-only coverage and explicitly confirmed, version-checked bulk approval."""
from dataclasses import dataclass, field
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.contrib.contenttypes.models import ContentType
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.html import format_html

from .models import EditorialSource
from .providers import LANGUAGES, TranslationError
from .registry import fields_for
from .richtext import sanitize
from .services import approve_draft, source_hash, version

LANG_CODES = ("fr", "en", "fa")
BATCH_SALT = "translations.admin.bulk-review.v1"
MAX_BATCH_RECORDS = 250


@dataclass
class Coverage:
    fields: int = 0
    approved: int = 0
    missing: int = 0
    review: int = 0
    stale: int = 0
    unconfirmed: int = 0
    languages: dict = field(default_factory=lambda: dict.fromkeys(LANG_CODES, 0))

    @property
    def required(self):
        return self.fields * 2

    @property
    def complete(self):
        return self.required > 0 and self.approved == self.required

    @property
    def empty(self):
        return self.fields == 0


def _target_state(t, fingerprint):
    draft_current = bool(t and t.draft.strip() and t.draft_hash == fingerprint)
    approved_current = bool(t and t.approved.strip() and t.approved_hash == fingerprint and t.approved_at)
    stale = bool(t and ((t.draft and not draft_current) or (t.approved and not approved_current)))
    review = bool(draft_current and (not approved_current or t.approved != t.draft))
    return draft_current, approved_current, stale, review


def coverage_for(objects):
    """Two batched relation queries; no N+1 lookup per displayed object."""
    objects = list(objects)
    if not objects:
        return {}
    ct = ContentType.objects.get_for_model(objects[0])
    sources = {
        (s.object_id, s.field_name): s
        for s in EditorialSource.objects.filter(
            content_type=ct, object_id__in=[o.pk for o in objects]
        ).prefetch_related("translations")
    }
    result = {}
    for obj in objects:
        status = Coverage()
        for name in fields_for(obj):
            text = getattr(obj, name) or ""
            if not text.strip():
                continue
            status.fields += 1
            src = sources.get((obj.pk, name))
            if not src or src.language not in LANG_CODES:
                status.unconfirmed += 1
                status.missing += 2
                continue
            status.languages[src.language] += 1
            fingerprint = source_hash(src.language, text)
            targets = {t.language: t for t in src.translations.all()}
            for lang in LANG_CODES:
                if lang == src.language:
                    continue
                draft, approved, stale, review = _target_state(targets.get(lang), fingerprint)
                status.approved += int(approved)
                status.languages[lang] += int(approved)
                status.review += int(review)
                status.stale += int(stale)
                status.missing += int(not draft and not approved and not stale)
        result[obj.pk] = status
    return result


class TranslationStatusFilter(admin.SimpleListFilter):
    title = "translation status"
    parameter_name = "translation_status"

    def lookups(self, request, model_admin):
        return (
            ("complete", "All targets approved"),
            ("review", "Drafts to review"),
            ("missing", "Missing translations / source"),
            ("stale", "Outdated translations"),
            ("empty", "No translatable content"),
        )

    def queryset(self, request, queryset):
        if self.value() not in {"complete", "review", "missing", "stale", "empty"}:
            return queryset
        statuses = coverage_for(queryset)
        return queryset.filter(pk__in=[pk for pk, s in statuses.items() if getattr(s, self.value())])


def review_candidates(objects):
    """Return a signed-plan-ready list and sanitized, human-readable previews."""
    objects = list(objects)
    if not objects:
        return [], []
    ct = ContentType.objects.get_for_model(objects[0])
    sources = {
        (s.object_id, s.field_name): s
        for s in EditorialSource.objects.filter(
            content_type=ct, object_id__in=[o.pk for o in objects]
        ).prefetch_related("translations")
    }
    plan, groups = [], []
    for obj in objects:
        previews = []
        for name, spec in fields_for(obj).items():
            value = getattr(obj, name) or ""
            src = sources.get((obj.pk, name))
            if not value.strip() or not src:
                continue
            fp = source_hash(src.language, value)
            for t in sorted(src.translations.all(), key=lambda row: row.language):
                if t.language not in LANG_CODES or t.language == src.language:
                    continue
                _, _, _, needs_review = _target_state(t, fp)
                if not needs_review:
                    continue
                plan.append([obj.pk, name, t.language, fp, version(t)])
                previews.append({
                    "field": obj._meta.get_field(name).verbose_name,
                    "source_language": src.language.upper(),
                    "language": t.language,
                    "label": LANGUAGES[t.language],
                    "rich": spec.rich,
                    "original": sanitize(value) if spec.rich else value,
                    "draft": sanitize(t.draft) if spec.rich else t.draft,
                    "replaces_approved": bool(t.approved),
                })
        if previews:
            groups.append({"object": obj, "previews": previews, "count": len(previews)})
    return plan, groups


class TranslationStatusAdminMixin:
    actions = ("review_translation_drafts",)

    def get_list_display(self, request):
        return (*super().get_list_display(request), "translation_coverage")

    def get_list_filter(self, request):
        return (*super().get_list_filter(request), TranslationStatusFilter)

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        context = getattr(response, "context_data", None) or {}
        cl = context.get("cl")
        if cl is not None:
            objects = list(cl.result_list)
            statuses = coverage_for(objects)
            for obj in objects:
                obj._translation_status = statuses[obj.pk]
        return response

    @admin.display(description="Translations")
    def translation_coverage(self, obj):
        status = getattr(obj, "_translation_status", None) or coverage_for([obj])[obj.pk]
        url = reverse(f"{self.admin_site.name}:{self._translation_url_name()}", args=[obj.pk])
        if status.empty:
            return format_html('<a href="{}">No content</a>', url)
        details = " · ".join(
            f"{count} {label}" for count, label in (
                (status.review, "to review"), (status.missing, "missing"), (status.stale, "outdated")
            ) if count
        ) or ("Complete" if status.complete else "Incomplete")
        language_status = " · ".join(f"{lang.upper()} {status.languages[lang]}/{status.fields}" for lang in LANG_CODES)
        return format_html(
            '<a href="{}"><strong>{}/{} approved</strong></a><br><small>{}</small><br><small>{}</small>',
            url, status.approved, status.required, language_status, details,
        )

    @admin.action(description="Review and approve saved translation drafts", permissions=["change"])
    def review_translation_drafts(self, request, queryset):
        if request.POST.get("translation_batch_token"):
            try:
                if request.POST.get("confirm_translation_batch") != "yes":
                    raise TranslationError("Confirm that you reviewed the saved drafts.")
                payload = signing.loads(request.POST["translation_batch_token"], salt=BATCH_SALT, max_age=1800)
                if payload["user"] != request.user.pk or payload["model"] != self.model._meta.label_lower:
                    raise TranslationError("This approval review belongs to another session or model.")
                plan = payload["plan"]
                pks = {row[0] for row in plan}
                with transaction.atomic():
                    objects = {o.pk: o for o in queryset.filter(pk__in=pks).order_by("pk")}
                    if set(objects) != pks:
                        raise TranslationError("The selection has changed. Review the batch again.")
                    for obj in objects.values():
                        if not self.has_change_permission(request, obj):
                            raise PermissionDenied
                    for pk, name, lang, fp, row_version in plan:
                        approve_draft(objects[pk], name, lang, fp, row_version)
                self.message_user(request, f"Approved {len(plan)} saved translation drafts.", messages.SUCCESS)
            except (signing.BadSignature, TranslationError, self.model.DoesNotExist):
                self.message_user(request, "No drafts approved. The review expired or content changed; reopen the review.", messages.ERROR)
            return None

        objects = list(queryset.order_by("pk")[:MAX_BATCH_RECORDS + 1])
        if len(objects) > MAX_BATCH_RECORDS:
            self.message_user(request, f"Select at most {MAX_BATCH_RECORDS} records at a time.", messages.WARNING)
            return None
        for obj in objects:
            if not self.has_change_permission(request, obj):
                raise PermissionDenied
        plan, groups = review_candidates(objects)
        if not plan:
            self.message_user(request, "No current unapproved or revised saved drafts in the selection.", messages.INFO)
            return None
        token = signing.dumps({"user": request.user.pk, "model": self.model._meta.label_lower, "plan": plan},
                              salt=BATCH_SALT, compress=True)
        return TemplateResponse(request, "admin/translations/bulk_review.html", {
            **self.admin_site.each_context(request),
            "title": "Review saved translation drafts",
            "opts": self.model._meta,
            "groups": groups,
            "draft_count": len(plan),
            "record_count": len(groups),
            "token": token,
            "selected": sorted({row[0] for row in plan}),
            "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
            "changelist_url": reverse(f"{self.admin_site.name}:{self.model._meta.app_label}_{self.model._meta.model_name}_changelist"),
        })

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if getattr(obj, "is_published", False):
            status = coverage_for([obj])[obj.pk]
            if status.required and not status.complete:
                self.message_user(request, f"Published with {status.approved}/{status.required} approved translation targets. Missing languages use the current fallback; open Manage translations to complete them.", messages.WARNING)
