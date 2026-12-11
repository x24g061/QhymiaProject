from dataclasses import dataclass


SHARD = "アケロディアの欠片"
FRAGMENT = "アケロディアの破片"
CORE = "アケロディアの心核"
TREASURE = "深淵の宝箱"


@dataclass(frozen=True)
class RaidExchangeRecipe:

    code: str
    item_name: str

    quantity: int = 1

    shard: int = 0
    fragment: int = 0
    core: int = 0

    @property
    def costs(self):

        return {
            name: quantity
            for name, quantity in (
                (SHARD, self.shard),
                (FRAGMENT, self.fragment),
                (CORE, self.core),
            )
            if quantity > 0
        }


RAID_EXCHANGE_RECIPES = [

    RaidExchangeRecipe(
        "cooldown_clock_1",
        "CT短縮時計（1日）",
        shard=20,
    ),

    RaidExchangeRecipe(
        "cooldown_clock_7",
        "CT短縮時計（7日）",
        shard=80,
        fragment=2,
    ),

    RaidExchangeRecipe(
        "cooldown_clock_30",
        "CT短縮時計（30日）",
        shard=300,
        fragment=5,
    ),

    RaidExchangeRecipe(
        "treasure",
        TREASURE,
        shard=100,
        fragment=5,
    ),

    RaidExchangeRecipe(
        "treasure_bundle",
        TREASURE,
        quantity=5,
        core=1,
    ),
]


# ========================================
# 属性成長の種
# ========================================

for code, name in [
    ("fire", "火"),
    ("water", "水"),
    ("grass", "草"),
    ("rock", "岩"),
    ("light", "光"),
    ("dark", "闇"),
]:

    RAID_EXCHANGE_RECIPES.append(
        RaidExchangeRecipe(
            f"seed_{code}",
            f"{name}の種",
            shard=20,
        )
    )


# ========================================
# 種族変更証
# ========================================

for code, name in [
    ("human", "ヒューマン"),
    ("elf", "エルフ"),
    ("dwarf", "ドワーフ"),
    ("dragonia", "ドラゴニア"),
    ("witch", "ウィッチ"),
    ("fairy", "フェアリー"),
    ("demonia", "デモニア"),
]:

    RAID_EXCHANGE_RECIPES.append(
        RaidExchangeRecipe(
            f"race_{code}",
            f"{name}の種族変更証",
            shard=30,
        )
    )


# ========================================
# 職業変更証
# ========================================

for code, name in [
    ("grappler", "拳闘士"),
    ("warrior", "重戦士"),
    ("hunter", "狩人"),
    ("wizard", "ウィザード"),
    ("priest", "プリースト"),
    ("wanderer", "放浪人"),
    ("assassin", "暗殺者"),
    ("gambler", "ギャンブラー"),
]:

    RAID_EXCHANGE_RECIPES.append(
        RaidExchangeRecipe(
            f"job_{code}",
            f"{name}の職業変更証",
            shard=30,
        )
    )


RAID_EXCHANGE_MAP = {
    recipe.code: recipe
    for recipe in RAID_EXCHANGE_RECIPES
}
