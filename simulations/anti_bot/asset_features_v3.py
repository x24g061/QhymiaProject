"""Observable-only asset audit features for future detection algorithms.

Input: daily observations for a single subject, with asset_statistics.
Output: a flat numeric/None dictionary. Coverage and cross-day metrics
are context, not evidence of abuse. No fault labels or absolute balances.
"""
from collections import Counter
from .asset_identity_v3 import AssetIdentity, AssetType

ASSET_REASON_CODES = tuple(f"R{i:02d}" for i in range(1, 12))
ASSET_TYPES = tuple(AssetType)


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid asset audit count")
    return value


def extract_asset_features(observations):
    seen = set()
    count = Counter()
    reasons = Counter()
    expected_volume = Counter()
    actual_volume = Counter()
    excess = Counter()
    shortfall = Counter()

    for observation in observations:
        day = observation.day
        if type(day) is not int or day < 0 or day in seen:
            raise ValueError("Invalid or duplicate observation day")
        seen.add(day)
        stats = observation.asset_statistics
        if stats is None:
            continue

        if not stats.conservation_valid:
            raise ValueError("Invalid audit conservation")
        n = _count(stats.verified_operations)
        v = _count(stats.integrity_violations)
        a = _count(stats.applied_batches)
        r = _count(stats.rejected_batches)
        c = _count(stats.cross_day_operations)
        if n != a + r or not (r <= v <= n and c <= n):
            raise ValueError("Invalid audit operation counts")

        day_reasons = {}
        for reason, value in stats.reason_counts.items():
            value = _count(value)
            if reason not in ASSET_REASON_CODES or value > v:
                raise ValueError("Invalid audit reason")
            day_reasons[reason] = value
        if sum(day_reasons.values()) < v:
            raise ValueError("Missing audit reason")

        day_actions = [_count(value) for value in stats.action_counts.values()]
        if sum(day_actions) != n:
            raise ValueError("Invalid audit action counts")

        count["audited_days"] += 1
        count["active_days"] += int(n > 0)
        count["violating_days"] += int(v > 0)
        count["verified"] += n
        count["violations"] += v
        count["applied"] += a
        count["rejected"] += r
        count["cross_day"] += c
        reasons.update(day_reasons)

        expected = stats.expected_changes
        actual = stats.actual_changes
        day_has_gap = False
        # Compare by asset identity and day before summing by asset type.
        # This prevents opposing changes from cancelling across owners,
        # asset IDs or days. Intra-day net changes can still cancel;
        # transaction-level reason counts retain that evidence.
        for asset in expected.keys() | actual.keys():
            if not isinstance(asset, AssetIdentity):
                raise ValueError("Invalid audit asset identity")
            e = expected.get(asset, 0)
            t = actual.get(asset, 0)
            if type(e) is not int or type(t) is not int:
                raise ValueError("Invalid audit asset delta")
            if (e or t) and n == 0:
                raise ValueError("Asset changes without observed operation")
            kind = asset.asset_type
            expected_volume[kind] += abs(e)
            actual_volume[kind] += abs(t)
            excess[kind] += max(t - e, 0)
            shortfall[kind] += max(e - t, 0)
            day_has_gap |= e != t
        count["gap_days"] += int(day_has_gap)

    days = len(seen)
    audited = count["audited_days"]
    active = count["active_days"]
    n = count["verified"]
    v = count["violations"]
    result = {
        # Coverage/activity context. No audit is not proof of normality.
        "asset_observation_days": days,
        "asset_audited_days": audited,
        "asset_missing_days": days - audited,
        "asset_audit_coverage": _ratio(audited, days),
        "asset_active_audit_days": active,
        "asset_has_observed_operations": int(n > 0),
        "asset_verified_operations": n,
        "asset_applied_batches": count["applied"],
        "asset_cross_day_operations": count["cross_day"],
        "asset_cross_day_rate": _ratio(count["cross_day"], n),
        # Integrity signals. Reason categories may overlap.
        "asset_integrity_violations": v,
        "asset_integrity_violation_rate": _ratio(v, n),
        "asset_rejected_batches": count["rejected"],
        "asset_rejected_batch_rate": _ratio(count["rejected"], n),
        "asset_violating_days": count["violating_days"],
        "asset_violating_day_rate": _ratio(count["violating_days"], active),
        "asset_delta_gap_days": count["gap_days"],
        "asset_delta_gap_day_rate": _ratio(count["gap_days"], active),
    }

    for reason in ASSET_REASON_CODES:
        result[f"asset_{reason.lower()}_count"] = reasons[reason]
        result[f"asset_{reason.lower()}_rate"] = _ratio(reasons[reason], n)

    for kind in ASSET_TYPES:
        prefix = f"asset_{kind.value}"
        e, t = expected_volume[kind], actual_volume[kind]
        positive, negative = excess[kind], shortfall[kind]
        gap = positive + negative
        # Signed net deviations are separated; units are never mixed.
        # The normalization is bounded by one even if expected is zero.
        result[f"{prefix}_expected_net_abs"] = e
        result[f"{prefix}_actual_net_abs"] = t
        result[f"{prefix}_positive_gap"] = positive
        result[f"{prefix}_negative_gap"] = negative
        result[f"{prefix}_absolute_gap"] = gap
        result[f"{prefix}_normalized_gap"] = _ratio(gap, e + t)

    return result
