from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone

from .live_features import LiveDay, extract_window
from .middleware import ACTION_MAP
from .models import RequestObservation
from .outcomes import VALID_OUTCOMES


JST = ZoneInfo("Asia/Tokyo")
WINDOW_DAYS = 14
MAX_REQUESTS = 500_000

VALID_ACTIONS = frozenset(ACTION_MAP.values())
BATTLE_ACTIONS = frozenset({"exploration", "arena"})


@dataclass(frozen=True)
class ObservationProjection:
    status: str
    features: dict | None = None
    requests: int = 0
    accepted_battles: int = 0


def window_bounds(end_date):
    if not isinstance(end_date, date) or isinstance(end_date, datetime):
        raise ValueError("Invalid end date")

    end = datetime.combine(end_date, time.min, tzinfo=JST)
    start = end - timedelta(days=WINDOW_DAYS)
    return start, end


def project_user(
    user,
    end_date,
    expected_counts=None,
    *,
    max_requests=MAX_REQUESTS,
):
    start, end = window_bounds(end_date)

    if timezone.now() < end + timedelta(hours=1):
        return ObservationProjection("WINDOW_NOT_CLOSED")

    if user.date_joined > start:
        return ObservationProjection("NEW_ACCOUNT")

    if expected_counts is None:
        return ObservationProjection("UNVERIFIED_COVERAGE")

    dates = tuple(
        start.date() + timedelta(days=i)
        for i in range(WINDOW_DAYS)
    )

    if set(expected_counts) != set(dates):
        return ObservationProjection("UNVERIFIED_COVERAGE")

    if any(
        type(value) is not int or value < 0
        for value in expected_counts.values()
    ):
        return ObservationProjection("INVALID_COVERAGE")

    if not 1 <= max_requests <= MAX_REQUESTS:
        raise ValueError("Invalid request limit")

    if sum(expected_counts.values()) > max_requests:
        return ObservationProjection("REQUEST_LIMIT")

    days = [LiveDay() for _ in dates]
    actual = {day: 0 for day in dates}
    requests = 0
    battles = 0

    rows = (
        RequestObservation.objects
        .filter(
            user_id=user.pk,
            received_at__gte=start,
            received_at__lt=end,
        )
        .order_by("received_at", "pk")
        .values_list(
            "received_at",
            "action",
            "outcome",
            "http_status",
        )
        .iterator(chunk_size=2000)
    )

    for received_at, action, outcome, status in rows:
        requests += 1

        if requests > max_requests:
            return ObservationProjection("REQUEST_LIMIT")

        if (
            action not in VALID_ACTIONS
            or outcome not in VALID_OUTCOMES
            or outcome in {"unknown", "server_error"}
            or not 100 <= status < 500
        ):
            return ObservationProjection("INVALID_OBSERVATION")

        local = received_at.astimezone(JST)
        day = local.date()
        index = (day - start.date()).days
        actual[day] += 1

        timestamp = (
            local.hour * 3600
            + local.minute * 60
            + local.second
            + local.microsecond / 1_000_000
        )

        accepted = None

        if action in BATTLE_ACTIONS and outcome == "accepted":
            if not 200 <= status < 400:
                return ObservationProjection("INVALID_OBSERVATION")
            accepted = action
            battles += 1

        days[index].add_request(
            timestamp,
            accepted_battle=accepted,
        )

    if actual != expected_counts:
        return ObservationProjection("COVERAGE_MISMATCH")

    if requests == 0:
        return ObservationProjection("NO_ACTIVITY")

    features = extract_window(
        days,
        observation_complete=True,
    )

    if not isinstance(features, dict) or len(features) != 318:
        return ObservationProjection("INVALID_FEATURE_SCHEMA")

    return ObservationProjection(
        status="READY",
        features=features,
        requests=requests,
        accepted_battles=battles,
    )
