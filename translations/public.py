"""Read-only rendering projection. Batch-fetch translations, no AI or writes."""
from collections import defaultdict

from django.contrib.contenttypes.models import ContentType
from django.utils.translation import get_language
from .models import EditorialSource
from .registry import fields_for
from .services import source_hash


class LocalizedObject:
    def __init__(self, original, values):
        self.original = original
        self.values = values

    def __getattr__(self, name):
        if name in self.values:
            return self.values[name]
        return getattr(self.original, name)

    def __str__(self):
        return str(self.original)


def localize(objects, language=None):
    objects = list(objects)
    if not objects:
        return []
    language = language or get_language() or "fr"
    grouped = defaultdict(list)
    for obj in objects:
        if fields_for(obj):
            grouped[type(obj)].append(obj.pk)
    lookup = {}
    for model, ids in grouped.items():
        ct = ContentType.objects.get_for_model(model)
        sources = EditorialSource.objects.filter(content_type=ct, object_id__in=ids).prefetch_related("translations")
        for source in sources:
            lookup[(model, source.object_id, source.field_name)] = source
    result = []
    for obj in objects:
        values = {}
        for field in fields_for(obj):
            original = getattr(obj, field) or ""
            source = lookup.get((type(obj), obj.pk, field))
            if not source or not original or source.language == language:
                continue
            fingerprint = source_hash(source.language, original)
            approved = {t.language: t.approved for t in source.translations.all()
                        if t.approved and t.approved_hash == fingerprint}
            if language in approved:
                values[field] = approved[language]
            elif source.language != "fr" and "fr" in approved:
                values[field] = approved["fr"]
        result.append(LocalizedObject(obj, values))
    return result


def localized(obj, language=None):
    return localize([obj], language)[0]
