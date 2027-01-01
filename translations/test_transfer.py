from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.db import IntegrityError
from django.test import TestCase

from portfolio.models import ArtWork
from translations.models import EditorialSource, FieldTranslation
from translations.providers import TranslationError
from translations.services import set_source_language, save_draft, approve_draft, source_hash, version
from translations.transfer import digest, export_bundle, plan, report, apply_bundle, validate, load_bundle


class TransferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.art = ArtWork.objects.create(title="Original", description="<p>Original text</p>",
                                         slug="art", image="artworks/a.jpg")
        for field, values in [("title", {"fr": "Titre", "fa": "عنوان"}),
                              ("description", {"fr": "<p>Texte</p>", "fa": "<p>متن</p>"})]:
            value = getattr(cls.art, field)
            set_source_language(cls.art, field, "en", source_hash("", value))
            fp = source_hash("en", value)
            for lang, translated in values.items():
                row = save_draft(cls.art, field, lang, translated, fp, "")
                approve_draft(cls.art, field, lang, fp, version(row))

    def bundle(self):
        bundle, _ = export_bundle()
        return bundle

    def clear(self):
        EditorialSource.objects.all().delete()

    def dry(self, bundle):
        return report(bundle, plan(bundle))

    def test_export_approved_snapshot_not_latest_draft(self):
        row = FieldTranslation.objects.get(source__field_name="title", language="fr")
        save_draft(self.art, "title", "fr", "SECRET UNAPPROVED", row.draft_hash, version(row))
        bundle = self.bundle()
        serialized = json.dumps(bundle, ensure_ascii=False)
        self.assertNotIn("SECRET UNAPPROVED", serialized)
        self.assertNotIn("Original text", serialized)
        self.assertIn("Titre", serialized)
        self.assertEqual(self.dry(bundle)["counts"], {"identical": 4})

    def test_dry_run_apply_repeat_and_metadata_preserved(self):
        bundle = self.bundle()
        originals = list(FieldTranslation.objects.order_by("source__field_name", "language").values_list(
            "approved", "approved_hash", "approved_at", "approved_provider", "approved_model_name"))
        self.clear()
        r = self.dry(bundle)
        self.assertEqual(r["counts"], {"create": 4})
        self.assertFalse(EditorialSource.objects.exists())
        self.assertFalse(FieldTranslation.objects.exists())
        apply_bundle(bundle, r["plan_sha256"])
        self.assertEqual(EditorialSource.objects.count(), 2)
        self.assertEqual(list(FieldTranslation.objects.order_by("source__field_name", "language").values_list(
            "approved", "approved_hash", "approved_at", "approved_provider", "approved_model_name")), originals)
        r = self.dry(bundle)
        self.assertEqual(r["counts"], {"identical": 4})
        apply_bundle(bundle, r["plan_sha256"])
        self.assertEqual(FieldTranslation.objects.count(), 4)
        self.art.refresh_from_db()
        self.assertEqual(self.art.title, "Original")

    def test_changed_field_deleted_record_identity_conflict(self):
        bundle = self.bundle()
        self.clear()
        self.art.description = "Changed after backup"
        self.art.save(update_fields=["description"])
        r = self.dry(bundle)
        self.assertEqual(r["counts"], {"create": 2, "source_changed": 2})
        self.art.slug = "different-slug"
        self.art.save(update_fields=["slug"])
        self.assertEqual(self.dry(bundle)["counts"], {"identity_conflict": 4})
        self.art.delete()
        self.assertEqual(self.dry(bundle)["counts"], {"missing_record": 4})

    def test_existing_translation_draft_and_source_language_conflicts(self):
        bundle = self.bundle()
        self.clear()
        source = set_source_language(self.art, "title", "en", source_hash("", self.art.title))
        save_draft(self.art, "title", "fr", "Keep this draft", source_hash("en", self.art.title), "")
        set_source_language(self.art, "description", "fr", source_hash("", self.art.description))
        r = self.dry(bundle)
        self.assertEqual(r["counts"], {"create": 1, "source_language_conflict": 2, "translation_conflict": 1})
        apply_bundle(bundle, r["plan_sha256"])
        self.assertEqual(FieldTranslation.objects.get(source=source, language="fr").draft, "Keep this draft")
        self.assertEqual(FieldTranslation.objects.count(), 2)

    def test_plan_change_rolls_back_and_transaction_failure_rolls_back(self):
        bundle = self.bundle()
        self.clear()
        r = self.dry(bundle)
        self.art.title = "New"
        self.art.save(update_fields=["title"])
        with self.assertRaises(TranslationError):
            apply_bundle(bundle, r["plan_sha256"])
        self.assertEqual(FieldTranslation.objects.count(), 0)
        self.art.title = "Original"
        self.art.save(update_fields=["title"])
        real_create = FieldTranslation.objects.create
        def failure(**kwargs):
            if kwargs["language"] == "fr":
                raise IntegrityError("simulated write error")
            return real_create(**kwargs)
        with patch.object(FieldTranslation.objects, "create", side_effect=failure):
            with self.assertRaises(IntegrityError):
                apply_bundle(bundle, self.dry(bundle)["plan_sha256"])
        self.assertFalse(FieldTranslation.objects.exists())
        self.assertFalse(EditorialSource.objects.exists())

    def test_invalid_checksum_duplicate_unknown_unsafe(self):
        bundle = self.bundle()
        bad = deepcopy(bundle)
        bad["payload"]["sources"][0]["targets"][0]["text"] = "tampered"
        with self.assertRaises(TranslationError):
            validate(bad)
        for change in ("duplicate", "field", "html"):
            bad = deepcopy(bundle)
            e = bad["payload"]["sources"][0]
            if change == "duplicate":
                bad["payload"]["sources"].append(e)
            elif change == "field":
                e["field"] = "price"
            else:
                e["targets"][0]["text"] = '<p onclick="steal()">Unsafe</p>'
            bad["sha256"] = digest(bad["payload"])
            with self.assertRaises(TranslationError):
                validate(bad)

    def test_commands_dry_run_and_apply_require_plan_and_no_overwrite(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "translations-export.json"
            out = StringIO()
            call_command("export_translations", output=path, stdout=out)
            self.assertEqual(json.loads(out.getvalue())["translations"], 4)
            with self.assertRaises(CommandError):
                call_command("export_translations", output=path, stdout=StringIO())
            self.clear()
            out = StringIO()
            call_command("import_translations", path, dry_run=True, stdout=out)
            self.assertEqual(FieldTranslation.objects.count(), 0)
            with self.assertRaises(CommandError):
                call_command("import_translations", path, apply=True, stdout=StringIO())
            sha = json.loads(out.getvalue())["plan_sha256"]
            call_command("import_translations", path, apply=True, expect_plan=sha, stdout=StringIO())
            self.assertEqual(FieldTranslation.objects.count(), 4)
            path.write_text('{"payload":{},"payload":{}}')
            with self.assertRaises(TranslationError):
                load_bundle(path)
