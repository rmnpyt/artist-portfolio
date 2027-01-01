"""Explicit whitelist: only editorial fields may be sent to translation providers."""
from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSpec:
    rich: bool = False
    manual_only: bool = False


PLAIN = FieldSpec()
RICH = FieldSpec(rich=True)
MANUAL = FieldSpec(manual_only=True)
FIELDS = {
    "portfolio.artwork": {"title": PLAIN, "description": RICH, "medium": PLAIN},
    "portfolio.artworkseries": {"title": PLAIN, "description": RICH},
    "content.artistprofile": {"full_name": MANUAL, "short_bio": RICH, "long_bio": RICH, "teaching_statement": RICH},
    "content.award": {"title": PLAIN, "organization": PLAIN, "description": RICH},
    "content.teachingplaces": {"inst_name": PLAIN, "description": RICH},
    "content.profilesection": {"title": PLAIN, "content": RICH},
    "content.post": {"title": PLAIN, "excerpt": RICH, "body": RICH, "location_name": PLAIN},
}


def fields_for(obj):
    return FIELDS.get(obj._meta.label_lower, {})
