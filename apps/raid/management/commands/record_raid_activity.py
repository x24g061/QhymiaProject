from django.core.management.base import BaseCommand

from apps.raid.activity_services import (
    record_activity_snapshot,
    prune_activity_snapshots,
)


class Command(BaseCommand):

    help = "レイドHP計算用の活動人数を記録し、古い記録を削除する"

    def handle(self, *args, **options):

        snapshot, created = record_activity_snapshot()

        status = "新規記録" if created else "記録済み"

        self.stdout.write(
            self.style.SUCCESS(
                f"{status}: "
                f"{snapshot.recorded_at} / "
                f"{snapshot.active_player_count}人"
            )
        )

        deleted = prune_activity_snapshots()

        self.stdout.write(
            f"保存期間超過の活動記録: {deleted}件削除"
        )
