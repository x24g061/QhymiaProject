from django.conf import settings
from django.db import models


class RequestObservation(models.Model):
    outcome = models.CharField(max_length=32, default="unknown")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="anti_bot_observations",
    )

    action = models.CharField(max_length=32)

    received_at = models.DateTimeField(
        db_index=True,
    )

    duration_ms = models.PositiveIntegerField()

    http_status = models.PositiveSmallIntegerField()

    class Meta:
        indexes = [
            models.Index(
                fields=["user", "received_at"],
                name="antibot_user_received_idx",
            ),
        ]
