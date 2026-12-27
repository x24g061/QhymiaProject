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


class ShadowAssessment(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="bot_shadow_assessment",
    )
    window_end = models.DateField(db_index=True)
    status = models.CharField(max_length=40)
    score = models.FloatField(null=True, blank=True)
    requests = models.PositiveIntegerField(default=0)
    accepted_battles = models.PositiveIntegerField(default=0)
    model_sha256 = models.CharField(max_length=64)
    coverage_reference = models.CharField(max_length=200)
    assessed_at = models.DateTimeField(auto_now=True)
