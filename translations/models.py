from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

LANGUAGES = [("fr", "French"), ("en", "English"), ("fa", "Persian")]


class EditorialSource(models.Model):
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    original = GenericForeignKey("content_type", "object_id")
    field_name = models.CharField(max_length=64)
    language = models.CharField(max_length=2, choices=LANGUAGES)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["content_type", "object_id", "field_name"], name="unique_editorial_source"),
            models.CheckConstraint(condition=models.Q(language__in=["fr", "en", "fa"]), name="editorial_source_valid_language"),
        ]

    def __str__(self):
        return f"{self.content_type}: {self.object_id} / {self.field_name} ({self.language})"


class FieldTranslation(models.Model):
    source = models.ForeignKey(EditorialSource, on_delete=models.CASCADE, related_name="translations")
    language = models.CharField(max_length=2, choices=LANGUAGES)
    draft = models.TextField(blank=True)
    draft_hash = models.CharField(max_length=64, blank=True)
    provider = models.CharField(max_length=80, blank=True)
    model_name = models.CharField(max_length=200, blank=True)
    approved = models.TextField(blank=True)
    approved_hash = models.CharField(max_length=64, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_provider = models.CharField(max_length=80, blank=True)
    approved_model_name = models.CharField(max_length=200, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "language"], name="unique_editorial_translation"),
            models.CheckConstraint(condition=models.Q(language__in=["fr", "en", "fa"]), name="editorial_translation_valid_language"),
        ]

    def __str__(self):
        return f"{self.source} -> {self.language}"
