from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse

from content.models import ArtistProfile, Post, Award, ProfileSection, TeachingPlaces
from portfolio.models import ArtWork, ArtWorkSeries
from .models import EditorialSource, FieldTranslation
from .providers import TranslationError, TranslationResult, SegmentTranslationResult
from .public import localize, localized
from .services import (
    approve_draft, generate_draft, save_draft, set_source_language, source_hash,
    version, withdraw_approval,
)


class EditorialWorkflowTests(TestCase):
    def setUp(self):
        self.art = ArtWork.objects.create(title="آسمان", description="<p>سلام <strong>دنیا</strong></p>", image="artworks/test.jpg")
        self.field = "title"
        self.fingerprint = source_hash("fa", self.art.title)
        self.source = set_source_language(self.art, self.field, "fa", source_hash("", self.art.title))

    def save(self, language="fr", text="Ciel", expected_version=""):
        return save_draft(self.art, self.field, language, text, self.fingerprint, expected_version)

    def approve(self, row):
        return approve_draft(self.art, self.field, row.language, self.fingerprint, version(row))

    def test_persian_titles_have_distinct_valid_stable_slugs(self):
        other = ArtWork.objects.create(title="آسمان", description="x", image="artworks/test.jpg")
        self.assertRegex(self.art.slug, r"^[a-z0-9-]+$")
        self.assertNotEqual(self.art.slug, other.slug)
        before = self.art.slug
        self.art.title = "عنوان جدید"
        self.art.save()
        self.assertEqual(self.art.slug, before)

    def test_draft_private_approval_and_independent_revision(self):
        row = self.save()
        self.assertEqual(localized(self.art, "fr").title, self.art.title)
        row = self.approve(row)
        self.assertEqual(localized(self.art, "fr").title, "Ciel")
        self.assertEqual(localized(self.art, "fa").title, "آسمان")
        self.assertEqual(localized(self.art, "en").title, "Ciel")  # French fallback
        row = self.save(text="Le ciel", expected_version=version(row))
        self.assertEqual(localized(self.art, "fr").title, "Ciel")
        self.assertEqual(row.approved, "Ciel")
        row = self.approve(row)
        self.assertEqual(localized(self.art, "fr").title, "Le ciel")
        withdraw_approval(self.art, self.field, "fr", self.fingerprint, version(row))
        self.assertEqual(localized(self.art, "fr").title, "آسمان")

    def test_english_and_french_independent_and_source_unchanged(self):
        fr = self.approve(self.save())
        en = self.approve(self.save("en", "Sky"))
        self.assertEqual(localized(self.art, "en").title, "Sky")
        self.assertEqual(localized(self.art, "fr").title, "Ciel")
        self.art.refresh_from_db()
        self.assertEqual(self.art.title, "آسمان")
        self.assertEqual(fr.approved_provider, "manual")
        self.assertEqual(en.approved_provider, "manual")

    def test_source_edit_or_language_change_invalidates_approval(self):
        row = self.approve(self.save())
        self.art.title = "دریا"
        self.art.save()
        self.assertEqual(localized(self.art, "fr").title, "دریا")
        with self.assertRaises(TranslationError):
            self.approve(row)
        self.art.title = "آسمان"
        self.art.save()
        set_source_language(self.art, "title", "en", source_hash("", self.art.title))
        self.assertEqual(localized(self.art, "fr").title, "آسمان")

    def test_no_overwrite_without_consent_and_no_stale_version(self):
        existing = self.save()
        provider = Mock()
        provider.translate.return_value = TranslationResult("Ciel bleu", "fake", "fixture")
        with self.assertRaises(TranslationError):
            generate_draft(self.art, "title", "fr", self.fingerprint, version(existing), provider=provider)
        provider.translate.assert_not_called()
        row = generate_draft(self.art, "title", "fr", self.fingerprint, version(existing), overwrite=True, provider=provider)
        self.assertEqual(row.draft, "Ciel bleu")
        with self.assertRaises(TranslationError):
            self.save(text="old browser tab", expected_version=version(existing))

    def test_generation_race_does_not_save_stale_output(self):
        provider = Mock()
        def changed_source(request):
            ArtWork.objects.filter(pk=self.art.pk).update(title="changed")
            return TranslationResult("Ciel", "fake", "fixture")
        provider.translate.side_effect = changed_source
        with self.assertRaises(TranslationError):
            generate_draft(self.art, "title", "fr", self.fingerprint, "", provider=provider)
        self.assertFalse(FieldTranslation.objects.exists())

    def test_rich_html_links_formatting_and_media_preserved_no_script(self):
        self.art.description = '<p style="text-align:center">سلام <strong>دنیا</strong><a href="https://example.org">لینک</a><img src="/media/test.jpg" alt="sample"></p>'
        self.art.save()
        set_source_language(self.art, "description", "fa", source_hash("", self.art.description))
        fingerprint = source_hash("fa", self.art.description)
        provider = Mock()
        provider.translate_segments.return_value = SegmentTranslationResult(("Bonjour", "<script>alert(1)</script>", "Lien"), "fake", "fixture")
        row = generate_draft(self.art, "description", "fr", fingerprint, "", provider=provider)
        self.assertIn('<strong>&lt;script&gt;', row.draft)
        self.assertNotIn("<script>", row.draft)
        self.assertIn('href="https://example.org"', row.draft)
        self.assertIn('src="/media/test.jpg"', row.draft)
        self.assertIn('text-align:center', row.draft)
        approve_draft(self.art, "description", "fr", fingerprint, version(row))
        response = self.client.get(reverse("artwork_detail", args=[self.art.slug]))
        self.assertContains(response, "Bonjour")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_manual_rich_draft_sanitized(self):
        set_source_language(self.art, "description", "fa", source_hash("", self.art.description))
        row = save_draft(self.art, "description", "en", '<img src="javascript:bad" onerror="alert(1)"><p>Safe</p>',
                         source_hash("fa", self.art.description), "")
        self.assertNotIn("onerror", row.draft)
        self.assertNotIn("javascript:", row.draft)
        self.assertIn("Safe", row.draft)

    def test_non_editorial_and_manual_names_cannot_be_sent(self):
        provider = Mock()
        with self.assertRaises(TranslationError):
            set_source_language(self.art, "price", "fa", source_hash("", ""))
        profile = ArtistProfile.objects.create(full_name="اعظم", short_bio="bio")
        set_source_language(profile, "full_name", "fa", source_hash("", profile.full_name))
        with self.assertRaises(TranslationError):
            generate_draft(profile, "full_name", "fr", source_hash("fa", profile.full_name), "", provider=provider)
        provider.translate.assert_not_called()

    def test_delete_cleans_generic_translation_rows(self):
        self.approve(self.save())
        self.art.delete()
        self.assertFalse(EditorialSource.objects.exists())
        self.assertFalse(FieldTranslation.objects.exists())

    def test_public_requested_translation_rendered_no_provider(self):
        self.approve(self.save())
        self.approve(self.save("en", "Sky"))
        self.art.is_featured = True
        self.art.save()
        with patch("translations.services.get_provider") as provider:
            self.assertContains(self.client.get("/"), "Ciel")
            self.assertContains(self.client.get("/en/"), "Sky")
            self.assertContains(self.client.get("/fa/"), "آسمان")
            self.assertContains(self.client.get("/en/artwork/" + self.art.slug + "/"), "Sky")
            provider.assert_not_called()

    def test_workspace_permission_and_editor_flow(self):
        url = reverse("admin:portfolio_artwork_translations", args=[self.art.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        user = get_user_model().objects.create_user("staff", password="local", is_staff=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code, 403)
        admin = get_user_model().objects.create_superuser("editor", password="local")
        self.client.force_login(admin)
        response = self.client.get(url)
        self.assertContains(response, "Generate AI draft")
        self.assertContains(response, "Source language")
        change = self.client.get(reverse("admin:portfolio_artwork_change", args=[self.art.pk]))
        self.assertContains(change, "Manage translations")
        data = {"action": "save", "field": "title", "language": "fr",
                "draft": "Ciel", "fingerprint": self.fingerprint, "version": ""}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        row = FieldTranslation.objects.get(source=self.source, language="fr")
        self.assertEqual(row.approved, "")
        data.update(action="approve", version=version(row))
        self.assertEqual(self.client.post(url, data).status_code, 302)
        row.refresh_from_db()
        self.assertEqual(row.approved, "Ciel")
        with patch("translations.services.get_provider") as provider:
            no_csrf = Client(enforce_csrf_checks=True)
            no_csrf.force_login(admin)
            data.update(action="generate", version=version(row))
            self.assertEqual(no_csrf.post(url, data).status_code, 403)
            provider.assert_not_called()

    def test_workspace_rich_editor_and_readable_sanitized_original(self):
        self.art.description = '<p style="color:#333">Original <strong>text</strong><img src="/media/x.jpg" onerror="alert(1)"></p>'
        self.art.save()
        set_source_language(self.art, "description", "en", source_hash("", self.art.description))
        fingerprint = source_hash("en", self.art.description)
        draft = '<p>Bonjour <strong>monde</strong></p>'
        row = save_draft(self.art, "description", "fr", draft, fingerprint, "")
        admin = get_user_model().objects.create_superuser("rich-editor", password="local")
        self.client.force_login(admin)
        url = reverse("admin:portfolio_artwork_translations", args=[self.art.pk])
        response = self.client.get(url)
        self.assertContains(response, 'class="translation-source translation-rich-preview"')
        self.assertContains(response, 'Original <strong>text</strong>')
        self.assertNotContains(response, 'onerror=')
        self.assertNotContains(response, 'Draft (HTML)')
        self.assertContains(response, 'id="draft-description-fr_iframe"')
        self.assertContains(response, 'id="draft-description-fa_iframe"')
        self.assertNotContains(response, 'id="draft-title-fr_iframe"')
        self.assertContains(response, 'id="draft-title-fr"')
        data = {"action": "approve", "field": "description", "language": "fr",
                "fingerprint": fingerprint, "version": version(row), "draft": "<p>Unsaved edit</p>"}
        self.client.post(url, data)
        row.refresh_from_db()
        self.assertEqual(row.approved, "")
        data["draft"] = row.draft
        self.client.post(url, data)
        row.refresh_from_db()
        self.assertEqual(row.approved, draft)
        self.art.refresh_from_db()
        self.assertIn('Original <strong>text</strong>', self.art.description)

    def test_public_batch_query_count_independent_of_artwork_count(self):
        other = ArtWork.objects.create(title="other", description="other", image="artworks/x.jpg")
        with self.assertNumQueries(2):
            # ContentType is already cached by setUp.
            localize([self.art, other], "fr")

    def test_unknown_legacy_content_is_never_guessed(self):
        post = Post.objects.create(title="Un titre", body="English body", slug="mixed")
        self.assertEqual(localized(post, "fa").body, "English body")
        self.assertFalse(EditorialSource.objects.filter(object_id=post.pk, content_type__model="post").exists())

    def test_admin_generates_two_languages_and_never_auto_approves(self):
        admin = get_user_model().objects.create_superuser("translation-editor", password="local")
        self.client.force_login(admin)
        url = reverse("admin:portfolio_artwork_translations", args=[self.art.pk])
        response = self.client.get(url)
        self.assertContains(response, "Generate all missing AI drafts")
        self.assertContains(response, " data-missing-ai-draft>", count=2)
        with patch("translations.services.get_provider") as factory:
            provider = factory.return_value
            provider.translate.side_effect = [
                TranslationResult("Ciel", "mock", "fixture"),
                TranslationResult("Sky", "mock", "fixture"),
            ]
            for lang in ("fr", "en"):
                data = {"action": "generate", "field": "title", "language": lang,
                        "fingerprint": self.fingerprint, "version": ""}
                self.assertEqual(self.client.post(url, data).status_code, 302)
            self.assertEqual(provider.translate.call_count, 2)
        self.assertEqual(FieldTranslation.objects.count(), 2)
        self.assertFalse(FieldTranslation.objects.exclude(approved="").exists())
        for lang in ("fr", "en"):
            self.assertEqual(localized(self.art, lang).title, "آسمان")
        for lang, title in (("fr", "Ciel"), ("en", "Sky")):
            row = FieldTranslation.objects.get(source=self.source, language=lang)
            self.assertEqual(row.draft, title)
            self.assertEqual(self.client.post(url, {
                "action": "approve", "field": "title", "language": lang,
                "draft": row.draft, "fingerprint": self.fingerprint, "version": version(row),
            }).status_code, 302)
            self.assertEqual(localized(self.art, lang).title, title)

    def test_failed_provider_keeps_existing_approved_translation(self):
        row = self.approve(self.save())
        provider = Mock()
        provider.translate.side_effect = TranslationError("Provider unavailable")
        with self.assertRaises(TranslationError):
            generate_draft(self.art, "title", "fr", self.fingerprint, version(row),
                           overwrite=True, provider=provider)
        row.refresh_from_db()
        self.assertEqual(row.approved, "Ciel")
        self.assertEqual(row.draft, "Ciel")

    def test_inventory_is_read_only_and_reports_unknown_mixed_records(self):
        import json
        from io import StringIO
        from django.core.management import call_command
        Post.objects.create(title="Un titre", body="English text", slug="mixed")
        out = StringIO()
        before = EditorialSource.objects.count()
        call_command("translation_inventory", "--json", stdout=out)
        report = json.loads(out.getvalue())
        self.assertEqual(report["content.post"]["title"]["unconfirmed"], 1)
        self.assertEqual(report["content.post"]["body"]["unconfirmed"], 1)
        self.assertEqual(EditorialSource.objects.count(), before)

    def test_all_content_types_render_approved_translations(self):
        profile = ArtistProfile.objects.create(full_name="Azam", short_bio="زندگی", teaching_statement="آموزش")
        award = Award.objects.create(profile=profile, title="جایزه")
        place = TeachingPlaces.objects.create(profile=profile, inst_name="مدرسه")
        section = ProfileSection.objects.create(profile=profile, title="مسیر", content="هنر")
        event = Post.objects.create(title="کارگاه", body="متن", slug="workshop")
        news = Post.objects.create(title="خبر", body="متن", slug="news", post_type=Post.PostType.NEWS)
        series = ArtWorkSeries.objects.create(title="پرتره")
        self.art.series.add(series)
        fixtures = [
            (profile, "full_name", "Azam Demo Name"), (profile, "short_bio", "English biography"),
            (profile, "teaching_statement", "English teaching"), (award, "title", "English award"),
            (place, "inst_name", "English institution"), (section, "title", "English section"),
            (section, "content", "English section text"), (event, "title", "English workshop"),
            (event, "body", "English event body"), (news, "title", "English news"),
            (news, "body", "English news body"), (series, "title", "English series"),
        ]
        for obj, name, value in fixtures:
            text = getattr(obj, name)
            set_source_language(obj, name, "fa", source_hash("", text))
            fingerprint = source_hash("fa", text)
            row = save_draft(obj, name, "en", value, fingerprint, "")
            approve_draft(obj, name, "en", fingerprint, version(row))
        about = self.client.get("/en/c/about/")
        for text in ["Azam Demo Name", "English biography", "English teaching", "English award",
                     "English institution", "English section", "English section text"]:
            self.assertContains(about, text)
        self.assertContains(self.client.get("/en/c/events/"), "English workshop")
        self.assertContains(self.client.get("/en/c/events/workshop/"), "English event body")
        self.assertContains(self.client.get("/en/c/blog/"), "English news")
        self.assertContains(self.client.get("/en/c/blog/news/"), "English news body")
        self.assertContains(self.client.get("/en/gallery/"), "English series")
        self.assertContains(self.client.get("/en/artwork/" + self.art.slug + "/"), "English series")
