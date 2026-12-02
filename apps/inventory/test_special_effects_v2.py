from collections import Counter
from math import nextafter
from random import Random
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.inventory.models import OwnedEquipment
from apps.inventory.services import determine_special_effect


class SpecialEffectV2Tests(SimpleTestCase):
    def test_roll_boundaries_use_disjoint_branches(self):
        materials = [SimpleNamespace(special_effect=effect) for effect in ("poison", "dex_down", "poison")]
        all_effects = OwnedEquipment.SpecialEffect.values
        cases = (
            (materials, 5, nextafter(0.50, 0), ["dex_down", "poison"]),
            (materials, 5, 0.50, all_effects),
            (materials, 5, nextafter(0.65, 0), all_effects),
            (materials, 5, 0.65, None),
            ([], 6, nextafter(0.15, 0), all_effects),
            ([], 6, 0.15, None),
        )
        for source, level, roll, pool in cases:
            with self.subTest(roll=roll, level=level):
                with (
                    patch("apps.inventory.services.random.random", return_value=roll),
                    patch("apps.inventory.services.random.choice", return_value="poison") as choice,
                ):
                    result = determine_special_effect(source, level)
                if pool is None:
                    choice.assert_not_called()
                    self.assertEqual(result, "")
                else:
                    choice.assert_called_once_with(pool)
                    self.assertEqual(result, "poison")

    def test_new_draw_can_select_every_effect_including_the_material_effect(self):
        materials = [SimpleNamespace(special_effect="physical_damage")]
        all_effects = OwnedEquipment.SpecialEffect.values
        self.assertEqual(len(all_effects), 10)
        for effect in all_effects:
            with self.subTest(effect=effect):
                with (
                    patch("apps.inventory.services.random.random", return_value=0.5),
                    patch("apps.inventory.services.random.choice", return_value=effect) as choice,
                ):
                    self.assertEqual(determine_special_effect(materials, 6), effect)
                choice.assert_called_once_with(all_effects)

    def test_seeded_distributions(self):
        trials = 100_000
        materials = [SimpleNamespace(special_effect="physical_damage")]
        for source, level, no_effect, physical_damage, other in (
            (materials, 5, 0.35, 0.515, 0.015),
            ([], 6, 0.85, 0.015, 0.015),
            ([], 5, 1.00, 0.000, 0.000),
        ):
            with self.subTest(level=level, material_count=len(source)):
                with patch("apps.inventory.services.random", Random(20261202)):
                    outcomes = Counter(determine_special_effect(source, level) for _ in range(trials))
                self.assertAlmostEqual(outcomes[""] / trials, no_effect, delta=0.005)
                self.assertAlmostEqual(outcomes["physical_damage"] / trials, physical_damage, delta=0.005)
                for effect in set(OwnedEquipment.SpecialEffect.values) - {"physical_damage"}:
                    self.assertAlmostEqual(outcomes[effect] / trials, other, delta=0.002)
