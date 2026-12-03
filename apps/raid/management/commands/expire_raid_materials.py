from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import Character
from apps.raid.models import RaidMaterialLot
from apps.raid.material_services import expire_raid_materials


class Command(BaseCommand):
    help = "有効期限切れのレイド素材を削除する"

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="削除対象の確認のみ行う",
        )

    def handle(self, *args, **options):
        now = timezone.now()

        lots = RaidMaterialLot.objects.filter(
            expires_at__lte=now,
        )

        character_ids = list(
            lots.order_by()
            .values_list("character_id", flat=True)
            .distinct()
        )

        self.stdout.write(
            f"対象キャラクター: {len(character_ids)}人"
        )

        if options["dry_run"]:
            self.stdout.write(
                f"期限切れ管理データ: {lots.count()}件"
            )
            self.stdout.write("確認のみ：削除なし")
            return

        total = 0

        for character in Character.objects.filter(
            pk__in=character_ids
        ).iterator():
            total += expire_raid_materials(
                character, now=now
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"期限切れ素材: {total}個削除"
            )
        )
