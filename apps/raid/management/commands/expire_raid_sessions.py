from django.core.management.base import BaseCommand

from apps.raid.timeout_services import expire_raid_sessions


class Command(BaseCommand):

    help = "制限時間を超過した正式レイドを討伐失敗にする"

    def handle(self, *args, **options):

        count = expire_raid_sessions()

        self.stdout.write(
            self.style.SUCCESS(
                f"時間切れによる討伐失敗: {count}件"
            )
        )
