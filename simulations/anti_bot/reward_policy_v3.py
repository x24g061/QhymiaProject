from dataclasses import dataclass

from .asset_identity_v3 import AssetIdentity, AssetType, TransactionIdentity
from .asset_ledger_v3 import AssetMutation
from .observation_v3 import ActionResult


@dataclass(frozen=True, slots=True)
class RewardDecision:
    base_exp: int = 0
    dropped: bool = False
    market_price: int = 0


def build_mutations(operation, day, rows):
    return tuple(
        AssetMutation(
            TransactionIdentity(operation, index),
            asset, day, delta,
        )
        for index, (asset, delta) in enumerate(
            (row for row in rows if row[1] != 0)
        )
    )


def expected_rewards(operation, day, result, decision, beginner, seller):
    player = operation.player_id
    exp = AssetIdentity(player, AssetType.EXP)
    gold = AssetIdentity(player, AssetType.GOLD)
    multiplier = 2 if beginner else 1

    rows = []
    action = operation.action

    if action == "exploration" and result == ActionResult.SUCCESS:
        if not 10 <= decision.base_exp <= 15:
            raise ValueError("Invalid exploration roll")
        rows.append((exp, decision.base_exp * multiplier))
        if decision.dropped:
            rows.append((AssetIdentity(player, AssetType.ITEM, "exploration_drop"), 1))

    elif action == "arena":
        if result == ActionResult.SUCCESS:
            if not 8 <= decision.base_exp <= 13:
                raise ValueError("Invalid arena roll")
            rows.append((exp, decision.base_exp * multiplier))
        elif result == ActionResult.FAILURE:
            rows.append((exp, 8 * multiplier))

    elif action == "fishing" and result == ActionResult.SUCCESS:
        rows.append((AssetIdentity(player, AssetType.ITEM, "fish"), 1))

    elif action == "market" and result == ActionResult.SUCCESS:
        price = decision.market_price
        if not 10 <= price <= 100:
            raise ValueError("Invalid market price")
        rows.extend((
            (gold, -price),
            (AssetIdentity(seller, AssetType.GOLD), price),
            (AssetIdentity(seller, AssetType.ITEM, "market_item"), -1),
            (AssetIdentity(player, AssetType.ITEM, "market_item"), 1),
        ))

    return build_mutations(operation, day, rows)


def actual_rewards(operation, day, event, seller):
    player = operation.player_id
    gold = event.gold_reward or 0
    item_id = {
        "exploration": "exploration_drop",
        "arena": "arena_drop",
        "fishing": "fish",
        "market": "market_item",
    }[operation.action]

    rows = [
        (AssetIdentity(player, AssetType.EXP), event.exp_reward or 0),
        (AssetIdentity(player, AssetType.GOLD), gold),
        (AssetIdentity(player, AssetType.ITEM, item_id), event.item_reward_count or 0),
    ]

    if operation.action == "market" and event.result == ActionResult.SUCCESS:
        # 既存V3には買い手の支出額しかないため、仮想の売り手を追加。
        rows.extend((
            (AssetIdentity(seller, AssetType.GOLD), -gold),
            (AssetIdentity(seller, AssetType.ITEM, "market_item"), -1),
            (AssetIdentity(player, AssetType.ITEM, "market_item"), 1),
        ))

    return build_mutations(operation, day, rows)
