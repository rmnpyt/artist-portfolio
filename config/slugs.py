"""Stable ASCII URL slugs, including content initially written in Persian."""
from uuid import uuid4
from django.utils.text import slugify


def editorial_slug(instance, title):
    limit = instance._meta.get_field("slug").max_length
    base = slugify(title)[:limit].strip("-")
    manager = type(instance)._default_manager
    if base and not manager.filter(slug=base).exclude(pk=instance.pk).exists():
        return base
    suffix = uuid4().hex[:12]
    prefix = (base or instance._meta.model_name)[:limit-len(suffix)-1].rstrip("-")
    return f"{prefix}-{suffix}"
