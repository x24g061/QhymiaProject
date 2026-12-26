from collections import Counter

from ..dataset_v3 import PROFILES

from .transition_v3 import (
    TransitionStreamingCollector,
)

from .check_autocorrelation_v3 import run_player

from .personal_daily_v3 import (
    extract_daily_history,
)

from .personal_baseline_v3 import (
    context_signature,
    eligible_day,
)

from .personal_features_v3 import (
    evaluate_personal_days,
    extract_personal_features,
)


def main():

    selected = {
        "P01", "P02", "P05",
        "P06", "P14",
        "B01", "B02", "B07", "B16",
    }

    totals = Counter()

    for seed in (127, 939):

        for profile in PROFILES:

            if profile.model_id not in selected:
                continue

            observations, _, elapsed = run_player(
                profile,
                seed,
                TransitionStreamingCollector,
            )

            history = extract_daily_history(
                observations
            )

            evaluated = evaluate_personal_days(
                history
            )

            features, context = (
                extract_personal_features(history)
            )

            print(
                f"\n========== "
                f"{profile.model_id} "
                f"seed={seed} =========="
            )

            signatures = Counter(
                context_signature(day)
                for day in history
                if eligible_day(day)
            )

            for day, result in zip(
                history,
                evaluated,
            ):

                decision = result.decision

                print(
                    f"day={day.day} "
                    f"operations="
                    f"{day.context['personal_daily_operations']} "
                    f"context={context_signature(day)} "
                    f"eligible={eligible_day(day)} "
                    f"references={decision.reference_days} "
                    f"status={decision.status} "
                    f"reason={decision.reason} "
                    f"compared={sum(result.counts.values())}"
                )

                totals[
                    (seed, decision.reason)
                ] += 1

            print(
                f"Eligible context counts: "
                f"{dict(signatures)}"
            )

            print(
                f"Evaluated days: "
                f"{context['personal_evaluated_days']}"
            )

            print(
                f"Valid features: "
                f"{sum(v is not None for v in features.values())}"
                f"/{len(features)}"
            )

            print(f"Simulation runtime: {elapsed:.4f}s")

            del observations

    print("\n========== REASON SUMMARY ==========")

    for (seed, reason), count in sorted(
        totals.items()
    ):

        print(
            f"seed={seed} "
            f"reason={reason} "
            f"days={count}"
        )

    print("\nCOVERAGE DIAGNOSTICS COMPLETED")


if __name__ == "__main__":
    main()
