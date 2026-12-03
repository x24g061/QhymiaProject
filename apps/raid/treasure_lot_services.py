from django.db import transaction
from django.db.models import F

from .models import RaidTreasureLot
from .services import RaidError
from .exchange_period import get_exchange_deadline


@transaction.atomic
def register_treasure_lot(character, session, quantity):
    """宝箱の獲得元を記録する。"""

    if quantity <= 0:
        raise RaidError("宝箱の数量が不正です。")

    if get_exchange_deadline(session) is None:
        raise RaidError("宝箱の獲得元が不正です。")

    lot, created = RaidTreasureLot.objects.get_or_create(
        character=character,
        session=session,
        defaults={"quantity": quantity},
    )

    if not created:
        RaidTreasureLot.objects.filter(pk=lot.pk).update(
            quantity=F("quantity") + quantity,
        )


@transaction.atomic
def consume_treasure_lot(character):
    """古い討伐回の宝箱から優先して消費する。"""

    lot = (
        RaidTreasureLot.objects
        .select_for_update(of=("self",))
        .select_related("session", "session__boss")
        .filter(character=character)
        .order_by("session__ended_at", "pk")
        .first()
    )

    if lot is None:
        return None

    session = lot.session

    if lot.quantity == 1:
        lot.delete()
    else:
        lot.quantity -= 1
        lot.save(update_fields=["quantity"])

    return session
