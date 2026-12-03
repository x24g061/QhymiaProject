from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import Character
from apps.inventory.models import Item, InventoryItem

from .models import RaidTreasureHistory
from .services import RaidError
from .exchange import TREASURE
from .treasure import roll_treasure
from .material_services import (
    RAID_MATERIAL_NAMES,
    register_material_lot,
)
from .treasure_lot_services import consume_treasure_lot
from .exchange_period import is_exchange_period_open


@transaction.atomic
def open_raid_treasure(
    character,
    request_id,
):

    # リクエストIDの検証

    try:
        request_id = UUID(str(request_id))

    except (ValueError, TypeError, AttributeError):

        raise RaidError(
            "開封リクエストが不正です。"
        )

    # キャラクターのロック

    character = (
        Character.objects
        .select_for_update()
        .get(pk=character.pk)
    )

    # 二重開封の防止

    previous = RaidTreasureHistory.objects.filter(
        character=character,
        request_id=request_id,
    ).first()

    if previous is not None:
        return previous

    # 所持している宝箱を取得

    treasure = (
        InventoryItem.objects
        .select_for_update(of=("self",))
        .filter(
            character=character,
            item__name=TREASURE,
            item__is_usable=True,
            quantity__gte=1,
        )
        .first()
    )

    if treasure is None:

        raise RaidError(
            "使用可能な深淵の宝箱を所持していません。"
        )

    # 報酬アイテムの抽選

    item_name, quantity = roll_treasure()

    item = Item.objects.filter(
        name=item_name,
    ).exclude(
        category=Item.Category.EQUIPMENT,
    ).first()

    if item is None:

        raise RaidError(
            "報酬アイテムが登録されていません。"
        )

    source_session = consume_treasure_lot(character)

    material_expired = (
        item_name in RAID_MATERIAL_NAMES
        and (
            source_session is None
            or not is_exchange_period_open(source_session)
        )
    )

    # 宝箱を1個消費

    if treasure.quantity == 1:

        treasure.delete()

    else:

        treasure.quantity -= 1

        treasure.save(
            update_fields=[
                "quantity",
                "updated_at",
            ],
        )

    if material_expired:
        return RaidTreasureHistory.objects.create(
            character=character,
            request_id=request_id,
            item_name=f"{item_name}（期限切れ・消滅）",
            quantity=quantity,
        )

    if item_name in RAID_MATERIAL_NAMES:
        register_material_lot(
            character=character,
            session=source_session,
            item=item,
            quantity=quantity,
        )

    # 報酬アイテムを付与

    inventory, created = (
        InventoryItem.objects.get_or_create(
            character=character,
            item=item,
            defaults={
                "quantity": quantity,
            },
        )
    )

    if not created:

        InventoryItem.objects.filter(
            pk=inventory.pk,
        ).update(
            quantity=F("quantity") + quantity,
            updated_at=timezone.now(),
        )

    # 開封履歴を保存

    return RaidTreasureHistory.objects.create(
        character=character,
        request_id=request_id,
        item_name=item.name,
        quantity=quantity,
    )
