from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import RaidMaterialLot
from .exchange_period import get_exchange_deadline
from .exchange import SHARD, FRAGMENT, CORE

from .services import RaidError


RAID_MATERIAL_NAMES = (
    SHARD,
    FRAGMENT,
    CORE,
)


@transaction.atomic
def register_material_lot(
    character,
    session,
    item,
    quantity,
):
    if item.name not in RAID_MATERIAL_NAMES:
        return None

    if quantity <= 0:
        raise RaidError("素材の数量が不正です。")

    deadline = get_exchange_deadline(session)

    if deadline is None or timezone.now() >= deadline:
        raise RaidError("素材の受取期限が終了しています。")

    lot, created = RaidMaterialLot.objects.get_or_create(
        character=character,
        session=session,
        item=item,
        defaults={
            "quantity": quantity,
            "expires_at": deadline,
        },
    )

    if not created:
        RaidMaterialLot.objects.filter(pk=lot.pk).update(
            quantity=F("quantity") + quantity,
        )
        lot.refresh_from_db()

    return lot


@transaction.atomic
def expire_raid_materials(character, now=None):
    """期限切れのレイド素材を所持品から削除する。"""

    from apps.accounts.models import Character
    from apps.inventory.models import InventoryItem

    character = Character.objects.select_for_update().get(
        pk=character.pk
    )

    now = timezone.now() if now is None else now

    lots = list(
        RaidMaterialLot.objects
        .select_for_update()
        .filter(
            character=character,
            expires_at__lte=now,
        )
        .order_by("pk")
    )

    expired_count = 0

    for lot in lots:
        inventory = (
            InventoryItem.objects
            .select_for_update()
            .filter(
                character=character,
                item_id=lot.item_id,
            )
            .first()
        )

        if inventory is not None:
            if inventory.quantity <= lot.quantity:
                inventory.delete()
            else:
                inventory.quantity -= lot.quantity
                inventory.save(
                    update_fields=["quantity", "updated_at"]
                )

        expired_count += lot.quantity
        lot.delete()

    return expired_count


def get_valid_material_quantities(character, now=None):
    """期限内のレイド素材の所持数を取得する。"""

    from django.db.models import Sum

    now = timezone.now() if now is None else now

    quantities = dict.fromkeys(RAID_MATERIAL_NAMES, 0)

    rows = (
        RaidMaterialLot.objects
        .filter(
            character=character,
            expires_at__gt=now,
            item__name__in=RAID_MATERIAL_NAMES,
        )
        .values("item__name")
        .annotate(total=Sum("quantity"))
        .order_by()
    )

    for row in rows:
        quantities[row["item__name"]] = row["total"]

    return quantities


@transaction.atomic
def consume_material_lots(character, item_name, quantity, now=None):
    """期限が近い素材から優先的に消費する。"""

    from apps.accounts.models import Character

    if item_name not in RAID_MATERIAL_NAMES or quantity <= 0:
        raise RaidError("素材の指定が不正です。")

    character = Character.objects.select_for_update().get(
        pk=character.pk
    )

    now = timezone.now() if now is None else now

    lots = list(
        RaidMaterialLot.objects
        .select_for_update(of=("self",))
        .filter(
            character=character,
            item__name=item_name,
            expires_at__gt=now,
        )
        .order_by("expires_at", "pk")
    )

    if sum(lot.quantity for lot in lots) < quantity:
        raise RaidError(
            f"有効期限内の{item_name}が不足しています。"
        )

    source_session = lots[0].session

    remaining = quantity

    for lot in lots:
        if remaining == 0:
            break

        consumed = min(lot.quantity, remaining)

        if consumed == lot.quantity:
            lot.delete()
        else:
            lot.quantity -= consumed
            lot.save(update_fields=["quantity"])

        remaining -= consumed

    return source_session


def can_access_raid_exchange(character, now=None):
    """災厄の交易所を利用できるか判定する。"""

    from .exchange_period import get_open_exchange_sessions

    if character is None:
        return False

    now = timezone.now() if now is None else now

    if not get_open_exchange_sessions(now=now).exists():
        return False

    quantities = get_valid_material_quantities(
        character, now=now
    )

    return any(quantity > 0 for quantity in quantities.values())
