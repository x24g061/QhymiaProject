"""最終バフ調整Gの比較測定専用エンジン。"""

from .engine import RaidBattleEngine


MODES = {
    "G0": (100, 0, 100),
    "G1": (200, 0, 125),
    "G2": (100, 15, 125),
    "G3": (100, 25, 150),
}


class RaidBuffGEngine(RaidBattleEngine):

    MODE = "G0"

    def get_player_base_stat(self, stat_name):

        value = super().get_player_base_stat(
            stat_name
        )

        if (
            stat_name == "dexterity"
            and "godspeed" in self.buff_codes
        ):

            dex_percent, _, _ = MODES[self.MODE]

            value *= dex_percent / 100

        return value

    def adjust_target_hit_rate(self, hit_rate):

        rate = super().adjust_target_hit_rate(
            hit_rate
        )

        if "godspeed" in self.buff_codes:

            _, hit_bonus, _ = MODES[self.MODE]

            rate = min(
                99,
                rate + hit_bonus,
            )

        return rate

    def calculate_critical_multiplier(self, luck):

        multiplier = (
            super().calculate_critical_multiplier(
                luck
            )
        )

        if "fortune" in self.buff_codes:

            _, _, critical_percent = MODES[self.MODE]

            multiplier *= critical_percent / 100

        return multiplier
