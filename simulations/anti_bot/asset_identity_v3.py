from dataclasses import dataclass
from enum import Enum


class AssetType(str, Enum):
    EXP = "exp"
    GOLD = "gold"
    ITEM = "item"


@dataclass(frozen=True, slots=True)
class OperationIdentity:
    player_id: str
    origin_day: int
    action: str
    operation_id: int

    def __post_init__(self):
        if not isinstance(self.player_id, str) or not self.player_id.strip():
            raise ValueError("Invalid player ID")

        if type(self.origin_day) is not int or self.origin_day < 0:
            raise ValueError("Invalid origin day")

        if self.action not in (
            "exploration", "arena", "fishing", "market"
        ):
            raise ValueError("Invalid action")

        if type(self.operation_id) is not int or self.operation_id <= 0:
            raise ValueError("Invalid operation ID")


@dataclass(frozen=True, slots=True)
class TransactionIdentity:
    operation: OperationIdentity
    transaction_index: int

    def __post_init__(self):
        if not isinstance(self.operation, OperationIdentity):
            raise ValueError("Invalid operation identity")

        if (
            type(self.transaction_index) is not int
            or self.transaction_index < 0
        ):
            raise ValueError("Invalid transaction index")


@dataclass(frozen=True, slots=True)
class AssetIdentity:
    owner_id: str
    asset_type: AssetType
    asset_id: str | None = None

    def __post_init__(self):
        if not isinstance(self.owner_id, str) or not self.owner_id.strip():
            raise ValueError("Invalid owner ID")

        if not isinstance(self.asset_type, AssetType):
            raise ValueError("Invalid asset type")

        if self.asset_type == AssetType.ITEM:
            if not isinstance(self.asset_id, str) or not self.asset_id.strip():
                raise ValueError("Item ID required")

        elif self.asset_id is not None:
            raise ValueError("Unexpected asset ID")
