from pathlib import Path
from unittest.mock import patch

from apps.battle import (
    gambler_wanderer_diagnosis as diagnosis,
)
from apps.battle.gambler_wanderer_diagnosis import (
    GamblerWandererDiagnosisTests,
)


TACTICS = {
    "T0": [
        ("principle_of_freedom", 1),
        ("strike_core", 10),
        ("short_rest", 2),
    ],
    "T1": [
        ("principle_of_freedom", 1),
        ("strike_core", 14),
    ],
    "T2": [
        ("principle_of_freedom", 1),
        ("walker", 2),
        ("strike_core", 12),
    ],
    "T3": [
        ("strike_core", 15),
    ],
}


class GamblerWandererTacticsTests(
    GamblerWandererDiagnosisTests
):

    def set_tactics(self, character, tactics):

        if character.job == "wanderer":
            tactics = TACTICS[self.tactics_plan]

        return super().set_tactics(
            character, tactics
        )

    def test_gambler_simulation(self):

        import os

        smoke = (
            os.environ.get("GAMBLER_SMOKE") == "1"
        )

        suffix = "_smoke" if smoke else ""

        source = Path(
            f"gambler_wanderer_W2{suffix}.csv"
        )

        original = (
            source.read_bytes()
            if source.exists()
            else None
        )

        try:
            for plan in TACTICS:

                self.tactics_plan = plan

                print(
                    f"\n===== 戦術 {plan} =====",
                    flush=True,
                )

                with patch.object(
                    diagnosis,
                    "WANDERER_PROFILES",
                    {"W2": (10, 12, 0)},
                ):
                    super().test_gambler_simulation()

                target = Path(
                    f"gambler_wanderer_"
                    f"{plan}{suffix}.csv"
                )

                target.write_bytes(
                    source.read_bytes()
                )

                print(
                    f"保存完了: {target}",
                    flush=True,
                )

        finally:
            if original is not None:
                source.write_bytes(original)
            elif source.exists():
                source.unlink()

        print("\n===== TACTICS COMPLETE =====")
