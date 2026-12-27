from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.anti_bot.models import RequestObservation, ShadowAssessment


class Command(BaseCommand):
    help = "Delete BOT observation records older than 21 days"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
        )

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=21)

        queryset = RequestObservation.objects.filter(
            received_at__lt=cutoff,
        )

        assessments = ShadowAssessment.objects.filter(
            assessed_at__lt=cutoff,
        )

        if options["dry_run"]:
            self.stdout.write(
                f"Assessment deletion candidates: {assessments.count()}"
            )
            self.stdout.write(
                f"Deletion candidates: {queryset.count()}"
            )
            return

        deleted = 0

        while True:
            ids = list(
                queryset.order_by("pk")
                .values_list("pk", flat=True)[:5000]
            )

            if not ids:
                break

            count, _ = RequestObservation.objects.filter(
                pk__in=ids,
                received_at__lt=cutoff,
            ).delete()

            deleted += count

        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted observations: {deleted}"
            )
        )

        assessment_count = 0

        while True:
            ids = list(
                assessments.order_by("pk")
                .values_list("pk", flat=True)[:5000]
            )

            if not ids:
                break

            count, _ = ShadowAssessment.objects.filter(
                pk__in=ids,
                assessed_at__lt=cutoff,
            ).delete()

            assessment_count += count

        self.stdout.write(
            f"Deleted assessments: {assessment_count}"
        )
