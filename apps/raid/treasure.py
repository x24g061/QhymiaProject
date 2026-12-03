from dataclasses import dataclass
from secrets import randbelow, choice

from .exchange import SHARD, FRAGMENT


SEED_NAMES = (
    "火の種",
    "水の種",
    "草の種",
    "岩の種",
    "光の種",
    "闇の種",
)


@dataclass(frozen=True)
class TreasureDrop:

    item_name: str
    quantity: int
    weight: int


TREASURE_DROPS = (

    TreasureDrop(SHARD, 10, 35),

    TreasureDrop(SHARD, 25, 25),

    TreasureDrop(FRAGMENT, 1, 15),

    TreasureDrop("random_seed", 1, 10),

    TreasureDrop("CT短縮時計（1日）", 1, 10),

    TreasureDrop("CT短縮時計（7日）", 1, 4),

    TreasureDrop("CT短縮時計（30日）", 1, 1),

)


def roll_treasure():

    roll = randbelow(100)

    for drop in TREASURE_DROPS:

        if roll < drop.weight:

            name = drop.item_name

            if name == "random_seed":
                name = choice(SEED_NAMES)

            return name, drop.quantity

        roll -= drop.weight

    raise RuntimeError(
        "宝箱の抽選テーブルが不正です。"
    )
