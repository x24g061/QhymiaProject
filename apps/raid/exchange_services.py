from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import Character

from apps.inventory.models import (
    Item,
    InventoryItem,
)

from .models import RaidExchangeHistory

from .services import RaidError

from .exchange import RAID_EXCHANGE_MAP


@transaction.atomic
def exchange_raid_materials(
    character,
    recipe_code,
    request_id,
):

    # ========================================
    # リクエストの検証
    # ========================================

    try:

        request_id = UUID(str(request_id))

    except (ValueError, TypeError, AttributeError):

        raise RaidError(
            "交換リクエストが不正です。"
        )

    recipe = RAID_EXCHANGE_MAP.get(
        recipe_code
    )

    if recipe is None:

        raise RaidError(
            "指定された交換商品は存在しません。"
        )

    # ========================================
    # キャラクターのロック
    # ========================================

    character = (
        Character.objects
        .select_for_update()
        .get(pk=character.pk)
    )

    # ========================================
    # 二重交換の防止
    # ========================================

    previous = RaidExchangeHistory.objects.filter(
        character=character,
        request_id=request_id,
    ).first()

    if previous is not None:

        if previous.recipe_code != recipe_code:

            raise RaidError(
                "使用済みの交換リクエストです。"
            )

        return previous

    # ========================================
    # 交換商品の確認
    # ========================================

    item = Item.objects.filter(
        name=recipe.item_name,
    ).first()

    if item is None:

        raise RaidError(
            "交換先のアイテムが登録されていません。"
        )

    if item.category == Item.Category.EQUIPMENT:

        raise RaidError(
            "装備品は交換対象外です。"
        )

    # ========================================
    # 必要素材の取得・ロック
    # ========================================

    materials = list(
        InventoryItem.objects
        .select_for_update(of=("self",))
        .select_related("item")
        .filter(
            character=character,
            item__name__in=recipe.costs,
        )
        .order_by("pk")
    )

    material_map = {
        inventory.item.name: inventory
        for inventory in materials
    }

    # ========================================
    # 所持数の確認
    # ========================================

    for name, required in recipe.costs.items():

        inventory = material_map.get(name)

        if (
            inventory is None
            or inventory.quantity < required
        ):

            raise RaidError(
                f"{name}が不足しています。"
            )

    # ========================================
    # 必要素材の消費
    # ========================================

    for name, required in recipe.costs.items():

        inventory = material_map[name]

        if inventory.quantity == required:

            inventory.delete()

        else:

            inventory.quantity -= required

            inventory.save(
                update_fields=[
                    "quantity",
                    "updated_at",
                ],
            )

    # ========================================
    # 交換商品の付与
    # ========================================

    inventory, created = (
        InventoryItem.objects.get_or_create(
            character=character,
            item=item,
            defaults={
                "quantity": recipe.quantity,
            },
        )
    )

    if not created:

        InventoryItem.objects.filter(
            pk=inventory.pk,
        ).update(
            quantity=(
                F("quantity") + recipe.quantity
            ),
            updated_at=timezone.now(),
        )

    # ========================================
    # 交換履歴の保存
    # ========================================

    return RaidExchangeHistory.objects.create(
        character=character,
        request_id=request_id,
        recipe_code=recipe.code,
        item_name=item.name,
        quantity=recipe.quantity,
        consumed_materials=recipe.costs,
    )
