from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_delete
from django.dispatch import receiver
from .registry import FIELDS


@receiver(post_delete)
def remove_editorial_sources(sender, instance, using, **kwargs):
    # Avoid orphan translations and ID reuse after an editorial object is deleted.
    if sender._meta.label_lower in FIELDS:
        from .models import EditorialSource
        content_type = ContentType.objects.db_manager(using).get_for_model(sender)
        EditorialSource.objects.using(using).filter(
            content_type=content_type, object_id=instance.pk
        ).delete()
