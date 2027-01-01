"""Create a disposable demonstration in the isolated Docker development database."""
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from PIL import Image, ImageDraw

from content.models import ArtistProfile, Post, ProfileSection
from portfolio.models import ArtWork, ArtWorkSeries
from translations.services import approve_draft, save_draft, set_source_language, source_hash, version


def translate_fixture(obj, field, source, fr, en):
    original = getattr(obj, field)
    set_source_language(obj, field, source, source_hash("", original))
    fingerprint = source_hash(source, original)
    for lang, value in (("fr", fr), ("en", en)):
        if value is not None and lang != source:
            row = save_draft(obj, field, lang, value, fingerprint, "")
            approve_draft(obj, field, lang, fingerprint, version(row))


def demo_image(color):
    image = Image.new("RGB", (640, 480), "#eee4d4")
    draw = ImageDraw.Draw(image)
    draw.rectangle((60,60,580,420), fill=color)
    draw.ellipse((150,100,490,380), fill="#e8d7b8")
    draw.rectangle((270,125,370,355), fill=color)
    stream = BytesIO()
    image.save(stream, format="JPEG")
    return ContentFile(stream.getvalue())


class Command(BaseCommand):
    help = "Populate only an empty, isolated development DB with explicitly synthetic editorial examples."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG or not getattr(settings, "TRANSLATION_DEMO_ALLOWED", False):
            raise CommandError("Demo data is allowed only by the isolated Docker development settings.")
        if ArtWork.objects.exists() or ArtWorkSeries.objects.exists() or ArtistProfile.objects.exists() or Post.objects.exists():
            self.stdout.write("Editorial data already exists; demo skipped without modifying anything.")
            return
        profile = ArtistProfile.objects.create(
            full_name="Azam — demo", short_bio="<p>این یک متن آزمایشی برای بررسی ترجمه است.</p>",
            is_published=True,
        )
        translate_fixture(profile, "short_bio", "fa",
                          "<p>Ceci est une biographie de démonstration pour tester la traduction.</p>",
                          "<p>This is a demo biography for testing translation.</p>")
        section = ProfileSection.objects.create(profile=profile, title="مسیر هنری", content="<p>محتوای آزمایشی.</p>")
        translate_fixture(section, "title", "fa", "Parcours artistique — démo", "Artistic path — demo")
        translate_fixture(section, "content", "fa", "<p>Contenu de démonstration.</p>", "<p>Demo content.</p>")

        for idx, (title, fr, en, color) in enumerate([
            ("پرتره", "Portrait — démo", "Portrait — demo", "#617c79"),
            ("منظره", "Paysage — démo", "Landscape — demo", "#9c704c"),
        ], 1):
            series = ArtWorkSeries.objects.create(title=title, slug=f"demo-series-{idx}")
            translate_fixture(series, "title", "fa", fr, en)
            artwork = ArtWork.objects.create(
                title=f"اثر آزمایشی {idx}", slug=f"demo-artwork-{idx}",
                description="<p>این تصویر فقط برای بررسی محیط آزمایشی است.</p>",
                is_featured=True, is_published=True, year_created=2026,
            )
            artwork.image.save(f"demo-i18n-{idx}.jpg", demo_image(color), save=True)
            artwork.series.add(series)
            translate_fixture(artwork, "title", "fa", f"Œuvre de démonstration {idx}", f"Demo artwork {idx}")
            translate_fixture(artwork, "description", "fa", "<p>Image de démonstration uniquement.</p>",
                              "<p>Image for demonstration only.</p>")

        event = Post.objects.create(title="کارگاه آزمایشی", slug="demo-workshop",
                                    body="<p>این یک رویداد آزمایشی است.</p>", post_type=Post.PostType.WORKSHOP)
        event.cover_image.save("demo-workshop.jpg", demo_image("#617c79"), save=True)
        translate_fixture(event, "title", "fa", "Atelier de démonstration", "Demo workshop")
        translate_fixture(event, "body", "fa", "<p>Événement de démonstration.</p>", "<p>Demo event.</p>")
        news = Post.objects.create(title="Actualité de démonstration", slug="demo-news",
                                   body="<p>Original mixed-language demo content.</p>", post_type=Post.PostType.NEWS)
        news.cover_image.save("demo-news.jpg", demo_image("#9c704c"), save=True)
        # Mixed-language record: confirm only the actual original language per field.
        set_source_language(news, "title", "fr", source_hash("", news.title))
        set_source_language(news, "body", "en", source_hash("", news.body))
        self.stdout.write(self.style.SUCCESS("Synthetic multilingual demo created; no AI provider was contacted."))
