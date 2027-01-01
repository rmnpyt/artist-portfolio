"""Editorial workflow: source is authoritative; never overwrite it."""
from dataclasses import dataclass
import hashlib
import json

from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from .models import EditorialSource, FieldTranslation
from .providers import LANGUAGES, TranslationError, TranslationRequest, get_provider
from .registry import fields_for
from .richtext import TextSegments, sanitize


def source_hash(language, text):
    return hashlib.sha256(json.dumps([language, text], ensure_ascii=False).encode("utf-8")).hexdigest()


def _spec(obj, field):
    spec = fields_for(obj).get(field)
    if spec is None:
        raise TranslationError("Field is not eligible for editorial translation.")
    return spec


def _fresh(obj, lock=False):
    qs = type(obj)._default_manager
    if lock:
        qs = qs.select_for_update()
    return qs.get(pk=obj.pk)


def _source(obj, field, lock=False):
    _spec(obj, field)
    ct = ContentType.objects.get_for_model(obj)
    qs = EditorialSource.objects
    if lock:
        qs = qs.select_for_update()
    return qs.filter(content_type=ct, object_id=obj.pk, field_name=field).first()


def _target(source, language, lock=False):
    if language not in LANGUAGES or language == source.language:
        raise TranslationError("Select a target language different from the source.")
    qs = FieldTranslation.objects
    if lock:
        qs = qs.select_for_update()
    return qs.filter(source=source, language=language).first()


def version(row):
    return row.updated_at.isoformat() if row else ""


@dataclass
class Snapshot:
    obj: object
    source: EditorialSource
    target: FieldTranslation | None
    text: str
    fingerprint: str


def _snapshot(obj, field, language, lock=False):
    obj = _fresh(obj, lock)
    source = _source(obj, field, lock)
    if source is None:
        raise TranslationError("Confirm the source language first.")
    text = getattr(obj, field) or ""
    if not text.strip():
        raise TranslationError("The source field is empty.")
    return Snapshot(obj, source, _target(source, language, lock), text, source_hash(source.language, text))


def _verify(snap, fingerprint, expected_version):
    if snap.fingerprint != fingerprint or version(snap.target) != expected_version:
        raise TranslationError("Source or draft changed. Reload the page before continuing.")


@transaction.atomic
def set_source_language(obj, field, language, expected_text_hash):
    obj = _fresh(obj, True)
    _spec(obj, field)
    if language not in LANGUAGES:
        raise TranslationError("Choose French, English or Persian.")
    value = getattr(obj, field) or ""
    if not value.strip() or source_hash("", value) != expected_text_hash:
        raise TranslationError("Source text is empty or changed. Reload first.")
    ct = ContentType.objects.get_for_model(obj)
    source, _ = EditorialSource.objects.update_or_create(
        content_type=ct, object_id=obj.pk, field_name=field,
        defaults={"language": language}
    )
    return source


def _validated_draft(spec, value):
    if not isinstance(value, str) or not value.strip() or len(value) > 60000:
        raise TranslationError("Draft must contain 1–60,000 characters.")
    value = sanitize(value) if spec.rich else value.strip()
    if not value.strip():
        raise TranslationError("Draft is empty after sanitizing.")
    return value


@transaction.atomic
def save_draft(obj, field, language, value, fingerprint, expected_version):
    snap = _snapshot(obj, field, language, True)
    _verify(snap, fingerprint, expected_version)
    return _write_draft(snap, language, _validated_draft(_spec(obj, field), value), "manual", "")


def _write_draft(snap, language, value, provider, model):
    row = snap.target or FieldTranslation(source=snap.source, language=language)
    row.draft = value
    row.draft_hash = snap.fingerprint
    row.provider = provider[:80]
    row.model_name = model[:200]
    row.save()
    return row


def generate_draft(obj, field, language, fingerprint, expected_version, overwrite=False, provider=None):
    spec = _spec(obj, field)
    if spec.manual_only:
        raise TranslationError("This name requires manual transliteration.")
    snap = _snapshot(obj, field, language)
    _verify(snap, fingerprint, expected_version)
    if snap.target and snap.target.draft and not overwrite:
        raise TranslationError("A draft already exists. Explicitly allow replacement or edit it manually.")
    provider = provider or get_provider()
    if spec.rich:
        parser = TextSegments(snap.text)
        if not parser.segments:
            raise TranslationError("No translatable text in this HTML field.")
        if len(parser.segments) == 1:
            result = provider.translate(TranslationRequest(parser.segments[0], snap.source.language, language))
            value, provider_name, model = parser.render([result.text]), result.provider, result.model
        else:
            result = provider.translate_segments(parser.segments, snap.source.language, language)
            value, provider_name, model = parser.render(result.segments), result.provider, result.model
    else:
        result = provider.translate(TranslationRequest(snap.text, snap.source.language, language))
        value, provider_name, model = result.text, result.provider, result.model
    value = _validated_draft(spec, value)
    # Never hold database locks while the remote provider is running.
    with transaction.atomic():
        current = _snapshot(obj, field, language, True)
        _verify(current, fingerprint, expected_version)
        return _write_draft(current, language, value, provider_name, model)


@transaction.atomic
def approve_draft(obj, field, language, fingerprint, expected_version):
    snap = _snapshot(obj, field, language, True)
    _verify(snap, fingerprint, expected_version)
    row = snap.target
    if row is None or not row.draft or row.draft_hash != snap.fingerprint:
        raise TranslationError("Save or generate a current draft before approval.")
    row.approved = _validated_draft(_spec(obj, field), row.draft)
    row.approved_hash = snap.fingerprint
    row.approved_at = timezone.now()
    row.approved_provider = row.provider
    row.approved_model_name = row.model_name
    row.save()
    return row


@transaction.atomic
def withdraw_approval(obj, field, language, fingerprint, expected_version):
    snap = _snapshot(obj, field, language, True)
    _verify(snap, fingerprint, expected_version)
    row = snap.target
    if row is not None:
        row.approved = row.approved_hash = row.approved_provider = row.approved_model_name = ""
        row.approved_at = None
        row.save()


def editor_rows(obj):
    """Read-only admin view model; no DB changes when the page is loaded."""
    ct = ContentType.objects.get_for_model(obj)
    sources = {s.field_name: s for s in EditorialSource.objects.filter(
        content_type=ct, object_id=obj.pk
    ).prefetch_related("translations")}
    rows = []
    for field, spec in fields_for(obj).items():
        text = getattr(obj, field) or ""
        source = sources.get(field)
        fingerprint = source_hash(source.language, text) if source else ""
        targets = []
        if source:
            existing = {t.language: t for t in source.translations.all()}
            for lang, label in LANGUAGES.items():
                if lang == source.language:
                    continue
                t = existing.get(lang)
                targets.append({
                    "language": lang, "label": label, "row": t, "version": version(t),
                    "draft_current": bool(t and t.draft and t.draft_hash == fingerprint),
                    "approved_current": bool(t and t.approved and t.approved_hash == fingerprint),
                    "draft_preview": sanitize(t.draft) if t and spec.rich and t.draft else "",
                    "approved_preview": sanitize(t.approved) if t and spec.rich and t.approved else "",
                })
        rows.append({"field": field, "label": obj._meta.get_field(field).verbose_name,
                     "text": text, "text_hash": source_hash("", text), "source": source,
                     "fingerprint": fingerprint, "targets": targets, "manual_only": spec.manual_only,
                     "rich": spec.rich})
    return rows
