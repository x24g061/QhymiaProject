from django.contrib.auth import get_user_model
from django.db import transaction

from .models import (
    BotEnforcementEvent,
    BotWarningReceipt,
)


class WarningError(ValueError):
    pass


def latest_warning_event(user_id):
    event = (
        BotEnforcementEvent.objects
        .filter(user_id=user_id)
        .select_related("warning_receipt")
        .order_by("-pk")
        .first()
    )

    if event is None or event.level != 3:
        return None

    return event


def get_pending_warning(user_id):
    event = latest_warning_event(user_id)

    if event is None:
        return None

    if getattr(event, "warning_receipt", None) is not None:
        return None

    return event


@transaction.atomic
def acknowledge_warning(user, event_id):
    get_user_model().objects.select_for_update().get(
        pk=user.pk
    )

    event = latest_warning_event(user.pk)

    if (
        event is None
        or type(event_id) is not int
        or event.pk != event_id
    ):
        raise WarningError("Invalid or outdated warning")

    receipt, _ = BotWarningReceipt.objects.get_or_create(
        event=event,
    )

    return receipt
