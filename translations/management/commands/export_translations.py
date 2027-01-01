import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from translations.providers import TranslationError
from translations.transfer import export_bundle, MAX_BYTES


class Command(BaseCommand):
    help = "Export current approved editorial translations, never original data or drafts."

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True, type=Path)

    def handle(self, *args, **options):
        path = options["output"]
        try:
            bundle, excluded = export_bundle()
            data = json.dumps(bundle, ensure_ascii=False, indent=2).encode("utf-8")
            if len(data) > MAX_BYTES:
                raise TranslationError("Bundle exceeds size limit.")
            # Exclusive creation: never overwrite an existing snapshot.
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "wb") as output:
                    output.write(data)
            except OSError:
                path.unlink(missing_ok=True)
                raise
        except (OSError, TranslationError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        entries = bundle["payload"]["sources"]
        self.stdout.write(json.dumps({
            "path": str(path), "sha256": bundle["sha256"],
            "sources": len(entries), "translations": sum(len(e["targets"]) for e in entries),
            "excluded": dict(excluded),
        }, indent=2))
