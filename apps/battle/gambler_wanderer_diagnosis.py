import os
from pathlib import Path
from unittest.mock import patch

from django.db import transaction
from django.db.models import F

from apps.battle import gambler_e3_simulation as e3
from apps.battle.gambler_e3_simulation import (
    GamblerE3SimulationTests,
)
from apps.inventory.models import Equipment, OwnedEquipment
from apps.inventory.enhancement import (
    calculate_equipment_battle_power,
)


WANDERER_PROFILES = {
    "W0": (0, 10, 0),
    "W1": (10, 0, 0),
    "W2": (10, 12, 0),
    "W3": (10, 12, 5),
}


class GamblerWandererDiagnosisTests(
    GamblerE3SimulationTests
):

    def equip_profile(
        self, character, rank, level, mode
    ):
        if character.job != "wanderer" or rank is None:
            return super().equip_profile(
                character, rank, level, mode
            )

        OwnedEquipment.objects.filter(
            character=character
        ).delete()

        sw, lw, vw = self.wanderer_weights

        power = calculate_equipment_battle_power(
            rank, level
        )

        selected = []

        for slot, label in Equipment.Slot.choices:

            equipment = (
                Equipment.objects.filter(
                    rank=rank,
                    slot=slot,
                )
                .select_related("item")
                .annotate(
                    score=(
                        F("strength_rate") * sw
                        + F("luck_rate") * lw
                        + F("vitality_rate") * vw
                    )
                )
                .order_by("-score", "id")
                .first()
            )

            self.assertIsNotNone(equipment)

            OwnedEquipment.objects.create(
                character=character,
                equipment=equipment,
                enhancement_level=level,
                battle_power=power,
                is_equipped=True,
                special_effect="",
            )

            selected.append(equipment.item.name)

        self.assertEqual(len(selected), 5)

        key = (rank, level)

        if key not in self.printed_equipment:
            print(
                f"[装備確認] {self.wanderer_plan} "
                f"{rank}+{level}: "
                f"{', '.join(selected)}",
                flush=True,
            )
            self.printed_equipment.add(key)

        return selected

    def test_gambler_simulation(self):

        smoke = os.environ.get(
            "GAMBLER_SMOKE"
        ) == "1"

        suffix = "_smoke" if smoke else ""

        source = Path(
            f"gambler_e3_E2-E{suffix}.csv"
        )

        original = (
            source.read_bytes()
            if source.exists()
            else None
        )

        try:
            for plan, weights in WANDERER_PROFILES.items():

                self.wanderer_plan = plan
                self.wanderer_weights = weights
                self.printed_equipment = set()

                print(
                    f"\n===== {plan} =====",
                    flush=True,
                )

                with transaction.atomic():
                    with patch.object(
                        e3,
                        "HP_PROFILES",
                        {"E2-E": 200},
                    ):
                        super().test_gambler_simulation()

                    transaction.set_rollback(True)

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

        print("\n===== WANDERER COMPLETE =====")
