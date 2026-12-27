import hashlib
import math

from pathlib import Path

from django.conf import settings
from django.db import transaction

from .live_inference import load_live_model
from .live_observation import project_user
from .models import ShadowAssessment


MODEL_SHA256 = (
    "d16e50f3688baa1e1717d9da5be4cecb98"
    "e90f1ab69214107e6f0c8ca6ff3dd7"
)


def shadow_enabled():
    return (
        getattr(settings, "BOT_MONITOR_ENABLED", False)
        and getattr(settings, "BOT_SHADOW_ENABLED", False)
    )


def load_verified_model():
    path = (
        Path(settings.BASE_DIR)
        / "simulations/anti_bot/datasets/live_monitor_model_v3.json.gz"
    )

    if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
        raise ValueError("Model SHA256 mismatch")

    return load_live_model(path)


def assess_user(user, end_date, counts, evidence, model):
    if not shadow_enabled():
        raise ValueError("Shadow assessment is disabled")

    if not isinstance(evidence, str) or not 1 <= len(evidence.strip()) <= 200:
        raise ValueError("Coverage evidence is required")

    observation = project_user(user, end_date, counts)

    status = observation.status
    score = None

    if status == "READY":
        result = model.evaluate(
            observation.features,
            observation_days=14,
            observation_complete=True,
        )

        if isinstance(result, dict):
            status = result["status"]
            score = result.get("score")
            automatic_ban = result.get("automatic_ban", False)
        else:
            status = result.status
            score = result.score
            automatic_ban = result.automatic_ban

        if automatic_ban:
            raise ValueError("Automatic punishment is forbidden")

        if status not in {"SHADOW_REVIEW", "SHADOW_MONITOR"}:
            score = None

        elif (
            score is None
            or not math.isfinite(score)
            or not 0 <= score <= 1
        ):
            raise ValueError("Invalid shadow score")

    with transaction.atomic():
        user = type(user).objects.select_for_update().get(pk=user.pk)

        previous = ShadowAssessment.objects.filter(user=user).first()

        if previous and previous.window_end > end_date:
            raise ValueError("Cannot overwrite a newer assessment")

        assessment, _ = ShadowAssessment.objects.update_or_create(
            user=user,
            defaults={
                "window_end": end_date,
                "status": status,
                "score": score,
                "requests": observation.requests,
                "accepted_battles": observation.accepted_battles,
                "model_sha256": MODEL_SHA256,
                "coverage_reference": evidence.strip(),
            },
        )

    return assessment
