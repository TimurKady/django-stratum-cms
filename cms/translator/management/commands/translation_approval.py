"""Register accepted translation corrections as approved, or refresh one entry (#49). Dry run by default."""

from __future__ import annotations

import json
from dataclasses import asdict

from django.core.management.base import BaseCommand, CommandError

from cms.translator.approval import approve_group, refresh_entry


class Command(BaseCommand):
    help = (
        "approve: mark accepted manifest groups ({lang, source, new[, cache_pk, cache_hash, cache_old]}) as "
        "approved translations that sync/batch materialization never overwrite. refresh: delete one entry so "
        "the next materialization retranslates it (approved entries need --revoke-approval). "
        "Nothing is written without --apply."
    )

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="action", required=True)
        approve = sub.add_parser("approve")
        approve.add_argument("--manifest", required=True, help="JSON file: a list of groups or {'groups': [...]}")
        approve.add_argument("--scope", choices=("all", "cache", "no-cache"), default="all")
        approve.add_argument("--apply", action="store_true")
        refresh = sub.add_parser("refresh")
        refresh.add_argument("--lang", required=True)
        key = refresh.add_mutually_exclusive_group(required=True)
        key.add_argument("--source")
        key.add_argument("--hash")
        refresh.add_argument("--revoke-approval", action="store_true")
        refresh.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        apply = options["apply"]
        if options["action"] == "refresh":
            outcomes = [refresh_entry(lang=options["lang"], source=options["source"], key_hash=options["hash"],
                                      revoke_approval=options["revoke_approval"], apply=apply)]
        else:
            try:
                with open(options["manifest"], encoding="utf-8") as handle:
                    data = json.load(handle)
            except (OSError, ValueError) as exc:
                raise CommandError(f"Unreadable manifest: {exc}") from exc
            groups = data.get("groups") if isinstance(data, dict) else data
            if not isinstance(groups, list):
                raise CommandError("Manifest must be a list of groups or an object with 'groups'")
            scope = options["scope"]
            selected = [g for g in groups if isinstance(g, dict) and (
                scope == "all" or (scope == "cache") == bool(g.get("cache_pk")))]
            outcomes = [approve_group(group, apply=apply) for group in selected]

        counts: dict[str, int] = {}
        for outcome in outcomes:
            counts[outcome.action] = counts.get(outcome.action, 0) + 1
            if outcome.action == "skip":
                self.stdout.write(json.dumps(asdict(outcome), ensure_ascii=False))
        self.stdout.write(json.dumps({"applied": apply, "counts": counts}, sort_keys=True))
