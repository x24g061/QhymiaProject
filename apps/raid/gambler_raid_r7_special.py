"""神々への賭博・検証専用モジュール。"""

import random

from contextlib import contextmanager
from unittest.mock import patch

from . import buffs as raid_buffs
from . import engine as raid_engine


SPECIAL_BUFF = "divine_gamble"

LOSE_THRESHOLD = 122 / 300
WIN_THRESHOLD = 253 / 300

CANDIDATES = {
    "A": (3, 100),
    "B": (5, 100),
    "C": (10, 100),
    "D": (3, 150),
    "E": (5, 150),
    "F": (10, 150),
    "G": (3, 200),
    "H": (5, 200),
    "I": (10, 200),
}


@contextmanager
def special_buff_candidate(win, jackpot):

    original_validate = raid_buffs.validate_raid_buffs
    original_skill = raid_engine.RaidBattleEngine.skill_all_in

    def validate(codes):

        if isinstance(codes, (list, tuple)):
            if tuple(codes) == (SPECIAL_BUFF,):
                return tuple(codes)

        return original_validate(codes)

    def skill_all_in(self):

        if tuple(self.buff_codes) != (SPECIAL_BUFF,):
            return original_skill(self)

        if getattr(self, "gambler_all_in_used", False):
            self.logs.append(
                "オールインはこの戦闘で使用済み！"
            )
            return 0

        self.gambler_all_in_used = True
        roll = random.random()

        if roll < LOSE_THRESHOLD:

            self.logs.append(
                "神々への賭博！ 敗北！"
            )

            self.gambler_all_in_fatal = True
            self.resurrection_active = False

            combatant = getattr(
                self, "player_combatant", None
            )

            if combatant is not None:
                combatant.resurrection_active = False

            self.player_hp = 0
            return 0

        if roll < WIN_THRESHOLD:

            self.logs.append(
                f"神々への賭博！ 勝利！ {win}倍攻撃！"
            )
            multiplier = win

        else:

            self.logs.append(
                f"ALL IN - JACKPOT！！！ {jackpot}倍攻撃！！！"
            )
            multiplier = jackpot

        return self.gambler_damage(
            multiplier,
            "オールイン",
        )

    with (
        patch.object(
            raid_buffs,
            "validate_raid_buffs",
            validate,
        ),
        patch.object(
            raid_engine,
            "validate_raid_buffs",
            validate,
        ),
        patch.object(
            raid_engine.RaidBattleEngine,
            "skill_all_in",
            skill_all_in,
        ),
    ):
        yield
