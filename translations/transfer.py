"""Portable, versioned, approved-only editorial translation bundles."""
from collections import Counter
from datetime import datetime
import hashlib
import json
import re

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.utils import timezone

from .models import EditorialSource, FieldTranslation
from .registry import FIELDS
from .providers import LANGUAGES, TranslationError
from .services import source_hash, _validated_draft

FORMAT = "azam-approved-translations-v1"
MAX_BYTES = 64 * 1024 * 1024
MAX_SOURCES = 100000
HEX = re.compile(r"[0-9a-f]{64}")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def identity(obj):
    """Hash stable identity, not original text. Children without creation dates
    also bind all allowlisted fields and their parent's immutable identity."""
    label = obj._meta.label_lower
    data = {"model": label, "id": obj.pk}
    if hasattr(obj, "slug"):
        data["slug"] = obj.slug
    if hasattr(obj, "created_at"):
        data["created_at"] = obj.created_at.isoformat()
    else:
        data["profile_id"] = obj.profile_id
        data["profile_created_at"] = obj.profile.created_at.isoformat()
        data["fields"] = {f: getattr(obj, f) for f in FIELDS[label]}
    return digest(data)


def export_bundle():
    entries = []
    excluded = Counter()
    for label, allowed in sorted(FIELDS.items()):
        model = apps.get_model(label)
        ct = ContentType.objects.get(app_label=model._meta.app_label, model=model._meta.model_name)
        sources = list(EditorialSource.objects.filter(content_type=ct).order_by("object_id", "field_name").prefetch_related("translations"))
        objects = model._default_manager.in_bulk({s.object_id for s in sources})
        for s in sources:
            obj = objects.get(s.object_id)
            if not obj or s.field_name not in allowed or s.language not in LANGUAGES:
                excluded["invalid_source"] += 1
                continue
            text = getattr(obj, s.field_name) or ""
            if not text.strip():
                excluded["empty_source"] += 1
                continue
            fp = source_hash(s.language, text)
            targets = []
            for t in sorted(s.translations.all(), key=lambda t: t.language):
                if (t.language not in LANGUAGES or t.language == s.language or
                        not t.approved.strip() or not t.approved_at or t.approved_hash != fp):
                    excluded["unapproved_or_stale_target"] += 1
                    continue
                # Reject unsafe/noncanonical approved text instead of altering it silently.
                if _validated_draft(allowed[s.field_name], t.approved) != t.approved:
                    raise TranslationError(f"Unsafe approved value: {label} {obj.pk} {s.field_name}/{t.language}")
                targets.append({"language": t.language, "text": t.approved,
                                "approved_at": t.approved_at.isoformat(),
                                "provider": t.approved_provider, "model": t.approved_model_name})
            if targets:
                entries.append({"model": label, "id": obj.pk, "identity": identity(obj),
                                "field": s.field_name, "source_language": s.language,
                                "source_hash": fp, "targets": targets})
    payload = {"format": FORMAT, "sources": entries}
    bundle = {"payload": payload, "sha256": digest(payload)}
    validate(bundle)
    return bundle, excluded


def _keys(value, names):
    if not isinstance(value, dict) or set(value) != set(names.split()):
        raise TranslationError("Invalid bundle structure or unexpected fields.")


def _string(value, max_len, nonempty=False):
    if not isinstance(value, str) or len(value) > max_len or (nonempty and not value.strip()):
        raise TranslationError("Invalid text or metadata length.")


def _hash(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise TranslationError("Invalid SHA-256 fingerprint.")


def _date(value):
    _string(value, 64, True)
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        raise TranslationError("Invalid approval timestamp.") from None
    if timezone.is_naive(dt):
        raise TranslationError("Approval timestamp must include a timezone.")
    return dt


def validate(bundle):
    _keys(bundle, "payload sha256")
    _hash(bundle["sha256"])
    payload = bundle["payload"]
    _keys(payload, "format sources")
    entries = payload["sources"]
    if payload["format"] != FORMAT or not isinstance(entries, list) or len(entries) > MAX_SOURCES:
        raise TranslationError("Unsupported format or source count.")
    if digest(payload) != bundle["sha256"]:
        raise TranslationError("Bundle checksum mismatch.")
    seen = set()
    for entry in entries:
        _keys(entry, "model id identity field source_language source_hash targets")
        label, pk, name, source_lang = (entry[k] for k in ("model", "id", "field", "source_language"))
        if (not isinstance(label, str) or label not in FIELDS or type(pk) is not int or
                not 0 < pk < 2**63 or not isinstance(name, str) or name not in FIELDS[label] or
                not isinstance(source_lang, str) or source_lang not in LANGUAGES):
            raise TranslationError("Invalid or non-editorial source identifier.")
        _hash(entry["identity"])
        _hash(entry["source_hash"])
        key = (label, pk, name)
        if key in seen:
            raise TranslationError("Duplicate source identifier.")
        seen.add(key)
        targets = entry["targets"]
        if not isinstance(targets, list) or not 1 <= len(targets) <= len(LANGUAGES)-1:
            raise TranslationError("Invalid target count.")
        langs = set()
        for t in targets:
            _keys(t, "language text approved_at provider model")
            lang = t["language"]
            if not isinstance(lang, str) or lang not in LANGUAGES or lang == source_lang or lang in langs:
                raise TranslationError("Invalid or duplicate target language.")
            langs.add(lang)
            _string(t["text"], 60000, True)
            _string(t["provider"], 80)
            _string(t["model"], 200)
            _date(t["approved_at"])
            if _validated_draft(FIELDS[label][name], t["text"]) != t["text"]:
                raise TranslationError("Bundle contains unsafe or noncanonical approved text.")
    return sorted(entries, key=lambda x: (x["model"], x["id"], x["field"]))


def load_bundle(path):
    def unique(pairs):
        result = {}
        for k,v in pairs:
            if k in result:
                raise TranslationError("Duplicate JSON key.")
            result[k] = v
        return result
    try:
        with open(path, "rb") as file:
            raw = file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise TranslationError("Bundle exceeds size limit.")
        bundle = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                            parse_constant=lambda x: (_ for _ in ()).throw(TranslationError("Invalid JSON constant.")))
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        raise TranslationError("Unreadable or invalid JSON bundle.") from exc
    validate(bundle)
    return bundle


def plan(bundle, lock=False):
    """Read only. Apply calls this under locks on original and translation rows."""
    entries = validate(bundle)
    actions = []
    for entry in entries:
        label, pk, name, lang = (entry[k] for k in ("model", "id", "field", "source_language"))
        model = apps.get_model(label)
        qs = model._default_manager
        if lock:
            qs = qs.select_for_update()
        obj = qs.filter(pk=pk).first()
        reason = None
        source = None
        ct = ContentType.objects.get(app_label=model._meta.app_label, model=model._meta.model_name)
        if not obj:
            reason = "missing_record"
        elif identity(obj) != entry["identity"]:
            reason = "identity_conflict"
        elif source_hash(lang, getattr(obj, name) or "") != entry["source_hash"]:
            reason = "source_changed"
        else:
            qs = EditorialSource.objects.filter(content_type=ct, object_id=pk, field_name=name)
            if lock:
                qs = qs.select_for_update()
            source = qs.first()
            if source and source.language != lang:
                reason = "source_language_conflict"
        existing = {}
        if source and not reason:
            qs = FieldTranslation.objects.filter(source=source)
            if lock:
                qs = qs.select_for_update()
            existing = {t.language: t for t in qs}
        for t in sorted(entry["targets"], key=lambda x: x["language"]):
            status = reason
            old = existing.get(t["language"])
            if not status:
                if not old:
                    status = "create"
                elif old.approved_at and old.approved_hash == entry["source_hash"] and old.approved == t["text"]:
                    status = "identical"
                else:
                    # Includes drafts, withdrawals, stale approvals and different text.
                    status = "translation_conflict"
            actions.append((entry, t, status, ct.pk, source))
    return actions


def report(bundle, actions):
    items = [{"model": e["model"], "id": e["id"], "field": e["field"],
              "language": t["language"], "status": status} for e,t,status,_,_ in actions]
    return {"bundle_sha256": bundle["sha256"], "plan_sha256": digest([bundle["sha256"], items]),
            "counts": dict(sorted(Counter(item["status"] for item in items).items())),
            "conflicts": [x for x in items if x["status"] not in ("create", "identical")]}


@transaction.atomic
def apply_bundle(bundle, expected_plan):
    actions = plan(bundle, lock=True)
    result = report(bundle, actions)
    if result["plan_sha256"] != expected_plan:
        raise TranslationError("Import plan changed; run dry-run again before applying.")
    sources = {}
    for entry, t, status, ct_id, source in actions:
        if status != "create":
            continue
        key = (ct_id, entry["id"], entry["field"])
        if source is None:
            if key not in sources:
                sources[key] = EditorialSource.objects.create(
                    content_type_id=ct_id, object_id=entry["id"], field_name=entry["field"],
                    language=entry["source_language"])
            source = sources[key]
        fp = entry["source_hash"]
        FieldTranslation.objects.create(
            source=source, language=t["language"], draft=t["text"], draft_hash=fp,
            provider=t["provider"], model_name=t["model"], approved=t["text"],
            approved_hash=fp, approved_at=_date(t["approved_at"]),
            approved_provider=t["provider"], approved_model_name=t["model"])
    return result
