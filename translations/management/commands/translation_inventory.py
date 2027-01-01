"""Read-only audit of legacy editorial coverage. No source text or provider calls."""
from collections import Counter
import json

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from translations.models import EditorialSource
from translations.registry import FIELDS
from translations.providers import LANGUAGES
from translations.services import source_hash


class Command(BaseCommand):
    help = "Count editor-confirmed source languages, approvals and stale drafts (no writes)."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true", help="Emit counts as JSON.")

    def handle(self, *args, **options):
        report = {}
        for label, fields in FIELDS.items():
            model = apps.get_model(label)
            ct = ContentType.objects.get_for_model(model)
            # A single read of each model's editorial rows; no text leaves the process.
            sources = {(s.object_id, s.field_name): s for s in
                       EditorialSource.objects.filter(content_type=ct).prefetch_related("translations")}
            counts = {name: Counter() for name in fields}
            for obj in model._default_manager.all().iterator():
                for name in fields:
                    c = counts[name]
                    value = getattr(obj, name) or ""
                    if not value.strip():
                        c["empty"] += 1
                        continue
                    c["nonempty"] += 1
                    source = sources.get((obj.pk, name))
                    if source is None:
                        c["unconfirmed"] += 1
                        continue
                    c["source_" + source.language] += 1
                    fingerprint = source_hash(source.language, value)
                    translations = {t.language: t for t in source.translations.all()}
                    for lang in LANGUAGES:
                        if lang == source.language:
                            continue
                        t = translations.get(lang)
                        if t and t.approved and t.approved_hash == fingerprint:
                            c["approved_" + lang] += 1
                        else:
                            c["needs_" + lang] += 1
                        if t and t.draft and t.draft_hash != fingerprint:
                            c["stale_draft_" + lang] += 1
            report[label] = {name: dict(c) for name, c in counts.items()}
        if options["json"]:
            self.stdout.write(json.dumps(report, indent=2))
        else:
            for model, fields in report.items():
                self.stdout.write(model)
                for name, counts in fields.items():
                    self.stdout.write("  " + name + ": " + ", ".join(f"{k}={v}" for k,v in sorted(counts.items())))
