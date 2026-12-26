from __future__ import annotations

import numpy as np

from . import specialist_battle_v3 as battle

from .specialist_score_v2 import (
    reference_score_v2,
    contextual_reference_score_v2,
)


def check_score_v2():
    values = np.concatenate([
        np.linspace(0, 100, 500),
        [110, 120, 150, 200, 500, np.nan],
    ])

    reference = np.zeros(
        len(values),
        dtype=bool,
    )

    reference[:500] = True

    scores = reference_score_v2(
        values,
        reference,
    )

    assert np.all(
        np.diff(scores[500:505]) > 0
    ), "Tail distance ordering failed"

    print("[PASS] Tail distance ordering")

    assert np.isnan(scores[-1])

    print("[PASS] Missing values")

    finite = scores[np.isfinite(scores)]

    assert np.all(
        (finite >= 0) & (finite <= 100)
    )

    print("[PASS] Score range")

    high = reference_score_v2(
        values,
        reference,
        direction="high",
    )

    low = reference_score_v2(
        values,
        reference,
        direction="low",
    )

    assert high[0] == 0
    assert low[0] > 0
    assert high[504] > 0
    assert low[504] == 0

    print("[PASS] Directional scoring")

    modified = values.copy()
    modified[504] = 1000000

    changed = reference_score_v2(
        modified,
        reference,
    )

    assert np.array_equal(
        scores[:500],
        changed[:500],
    )

    print("[PASS] Reference isolation")

    constant = np.array(
        [0.] * 200 + [0., 1., 10.]
    )

    mask = np.zeros(
        len(constant),
        dtype=bool,
    )

    mask[:200] = True

    constant_scores = reference_score_v2(
        constant,
        mask,
    )

    assert np.isfinite(
        constant_scores
    ).all()

    assert constant_scores[200] == 0

    assert (
        constant_scores[202]
        > constant_scores[201]
        > 0
    )

    print("[PASS] Constant distribution")

    repeated = np.repeat(
        np.linspace(0, 100, 500),
        2,
    )

    first = np.concatenate([
        values[:500],
        [150.],
    ])

    second = np.concatenate([
        repeated,
        [150.],
    ])

    ref1 = np.arange(len(first)) < 500
    ref2 = np.arange(len(second)) < 1000

    s1 = reference_score_v2(first, ref1)[-1]
    s2 = reference_score_v2(second, ref2)[-1]

    assert abs(s1 - s2) < 1

    print("[PASS] Reference size stability")

    contexts = np.array(
        ["large"] * 400
        + ["small"] * 100
        + ["small"] * 6
    )

    context_reference = reference.copy()
    context_reference[450:] = False

    contextual, fallback = (
        contextual_reference_score_v2(
            values,
            context_reference,
            contexts,
        )
    )

    pooled = reference_score_v2(
        values,
        context_reference,
    )

    assert fallback == 105

    assert np.allclose(
        contextual[400:],
        pooled[400:],
        equal_nan=True,
    )

    print("[PASS] Context fallback")

    insufficient = reference_score_v2(
        values,
        np.arange(len(values)) < 50,
    )

    assert np.isnan(insufficient).all()

    print("[PASS] Insufficient reference")

    print("ALL SCORE V2 CHECKS PASSED")


if __name__ == "__main__":
    check_score_v2()

    battle.reference_score = reference_score_v2

    battle.contextual_reference_score = (
        contextual_reference_score_v2
    )

    battle.main()
