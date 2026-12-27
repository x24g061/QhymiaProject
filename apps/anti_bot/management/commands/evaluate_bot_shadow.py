import json

from datetime import date, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.anti_bot.live_observation import JST, window_bounds
from apps.anti_bot.shadow_service import (
    assess_user,
    load_verified_model,
    shadow_enabled,
)


class Command(BaseCommand):
    help = (
        "Evaluate BOT shadow scores using independently "
        "reconciled per-account observation counts."
    )

    def add_arguments(self, parser):
        parser.add_argument("--manifest", required=True)
        parser.add_argument(
            "--confirm-coverage",
            action="store_true",
        )

    def handle(self, *args, **options):
        if not shadow_enabled():
            raise CommandError("Shadow assessment is disabled")

        if not options["confirm_coverage"]:
            raise CommandError(
                "Independent coverage confirmation is required"
            )

        try:
            path = Path(options["manifest"])

            if path.stat().st_size > 1_000_000:
                raise ValueError("Manifest too large")

            manifest = json.loads(path.read_text(encoding="utf-8"))

            end_date = date.fromisoformat(manifest["window_end"])
            evidence = manifest["evidence"]
            accounts = manifest["accounts"]

            if (
                not isinstance(evidence, str)
                or not 1 <= len(evidence.strip()) <= 200
            ):
                raise ValueError("Missing independent evidence reference")

            if not isinstance(accounts, dict) or not 1 <= len(accounts) <= 100:
                raise ValueError("Expected 1 to 100 accounts")

            start, end = window_bounds(end_date)

            if timezone.now() < end + timedelta(hours=1):
                raise ValueError("Observation window is not closed")

            if timezone.now().astimezone(JST).date() - end_date > timedelta(days=1):
                raise ValueError("Observation window is too old")

            required_days = {
                start.date() + timedelta(days=i)
                for i in range(14)
            }

            parsed = {}
            total_requests = 0

            for key, daily in accounts.items():
                user_id = int(key)

                if user_id <= 0 or user_id in parsed:
                    raise ValueError("Invalid or repeated account")

                if not isinstance(daily, dict) or len(daily) != 14:
                    raise ValueError("Expected 14 daily counts")

                counts = {
                    date.fromisoformat(day): count
                    for day, count in daily.items()
                }

                if set(counts) != required_days:
                    raise ValueError("Incomplete observation window")

                if any(type(n) is not int or n < 0 for n in counts.values()):
                    raise ValueError("Invalid request count")

                total_requests += sum(counts.values())
                parsed[user_id] = counts

            if total_requests > 2_000_000:
                raise ValueError("Batch request limit exceeded")

            users = get_user_model().objects.in_bulk(parsed)

            if set(users) != set(parsed):
                raise ValueError("Unknown account in manifest")

            model = load_verified_model()

        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from exc

        for user_id, counts in parsed.items():
            try:
                assessment = assess_user(
                    users[user_id],
                    end_date,
                    counts,
                    evidence,
                    model,
                )
            except ValueError as exc:
                raise CommandError(str(exc)) from exc

            self.stdout.write(
                f"account={user_id} status={assessment.status}"
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Shadow assessments: {len(parsed)}; automatic BAN: OFF"
            )
        )
