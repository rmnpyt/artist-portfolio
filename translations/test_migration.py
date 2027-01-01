from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class ExistingDataMigrationTests(TransactionTestCase):
    def test_existing_editorial_rows_survive_additive_migrations(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        old = [("translations", None), ("portfolio", "0004_alter_artwork_availability")]
        try:
            executor.migrate(old)
            old_apps = executor.loader.project_state([
                ("portfolio", "0004_alter_artwork_availability"),
                ("content", "0005_profilesection"),
            ]).apps
            Series = old_apps.get_model("portfolio", "ArtWorkSeries")
            Artwork = old_apps.get_model("portfolio", "ArtWork")
            Post = old_apps.get_model("content", "Post")
            series = Series.objects.create(title="Portrait", slug="portrait-old")
            artwork = Artwork.objects.create(title="Ancien titre", slug="old-artwork",
                                             description="<p>English original</p>", image="artworks/old.jpg")
            artwork.series.add(series)
            post = Post.objects.create(title="Titre", slug="old-news", body="<p>English body</p>")
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            from portfolio.models import ArtWork
            from content.models import Post as CurrentPost
            from translations.models import EditorialSource, FieldTranslation
            saved = ArtWork.objects.get(pk=artwork.pk)
            self.assertEqual(saved.slug, "old-artwork")
            self.assertEqual(saved.title, "Ancien titre")
            self.assertEqual(saved.description, "<p>English original</p>")
            self.assertEqual(saved.image.name, "artworks/old.jpg")
            self.assertEqual(saved.series.get().slug, "portrait-old")
            self.assertEqual(CurrentPost.objects.get(pk=post.pk).body, "<p>English body</p>")
            self.assertFalse(EditorialSource.objects.exists())
            self.assertFalse(FieldTranslation.objects.exists())
        finally:
            MigrationExecutor(connection).migrate(latest)
