import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError
from translations.providers import TranslationError
from translations.transfer import load_bundle, plan, report, apply_bundle, HEX


class Command(BaseCommand):
    help = "Dry-run or apply validated approved-only translations without overwriting any existing row."

    def add_arguments(self, parser):
        parser.add_argument("bundle", type=Path)
        modes = parser.add_mutually_exclusive_group(required=True)
        modes.add_argument("--dry-run", action="store_true")
        modes.add_argument("--apply", action="store_true")
        parser.add_argument("--expect-plan", help="Plan SHA-256 printed by the reviewed dry run.")

    def handle(self, *args, **options):
        expected = options["expect_plan"]
        if options["apply"] and (not expected or not HEX.fullmatch(expected)):
            raise CommandError("--apply requires --expect-plan with the reviewed dry-run SHA-256.")
        if options["dry_run"] and expected:
            raise CommandError("--expect-plan is only valid with --apply.")
        try:
            bundle = load_bundle(options["bundle"])
            if options["apply"]:
                result = apply_bundle(bundle, expected)
            else:
                result = report(bundle, plan(bundle))
        except (TranslationError, IntegrityError, ValueError, UnicodeError) as exc:
            raise CommandError(str(exc)) from exc
        result["mode"] = "applied" if options["apply"] else "dry-run"
        self.stdout.write(json.dumps(result, indent=2))
