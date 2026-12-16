from dataclasses import dataclass, field

from .cooldown_v3 import (
    BATTLE_ACTIONS,
    is_debug_mode,
    action_cooldown_seconds,
)
from .observation_v3 import (
    ActionResult,
    EventType,
)


@dataclass(frozen=True, slots=True)
class RequestJudgment:

    allowed: bool
    reason: str | None = None
    cooldown_ready_at: float | None = None

    @property
    def rejected(self):
        return not self.allowed


@dataclass
class NetworkJudgmentState:

    mode: str
    day: int = 0

    cooldown_ready_at: float | None = None

    active_operations: dict = field(
        default_factory=dict
    )

    def judge(
        self,
        event,
        *,
        same_operation=False,
    ):

        if event.event_type != EventType.REQUEST:
            raise ValueError("Expected REQUEST event")

        # 同一操作の再送はCTに関係なく重複扱い
        if same_operation or event.is_retry:

            return RequestJudgment(
                allowed=False,
                reason="duplicate_request",
            )

        if event.action not in BATTLE_ACTIONS:

            # 釣り・フリマ固有の判定は別途実装
            return RequestJudgment(allowed=True)

        # 探索・闘技場間の処理競合
        if any(
            action in BATTLE_ACTIONS
            for action in self.active_operations.values()
        ):

            return RequestJudgment(
                allowed=False,
                reason="operation_conflict",
            )

        # デバッグ探索のみCT免除
        if (
            event.action == "exploration"
            and is_debug_mode(self.mode)
        ):

            return RequestJudgment(allowed=True)

        if (
            self.cooldown_ready_at is not None
            and event.timestamp < self.cooldown_ready_at
        ):

            return RequestJudgment(
                allowed=False,
                reason="cooldown",
                cooldown_ready_at=self.cooldown_ready_at,
            )

        return RequestJudgment(allowed=True)

    def observe(self, event):

        if event.result == ActionResult.REJECTED:
            return

        if event.event_type == EventType.START:

            self.active_operations[
                event.operation_id
            ] = event.action

            # 探索は開始時点でCTを設定
            if event.action == "exploration":

                cooldown = action_cooldown_seconds(
                    self.mode,
                    self.day,
                    event.action,
                )

                self.cooldown_ready_at = (
                    event.timestamp + cooldown
                )

        elif event.event_type == EventType.FINISH:

            action = self.active_operations.pop(
                event.operation_id,
                None,
            )

            # 対応するSTARTがない場合は状態を変更しない
            if action is None:
                return

            # 闘技場は終了時点でCTを設定
            if action == "arena":

                cooldown = action_cooldown_seconds(
                    self.mode,
                    self.day,
                    action,
                )

                self.cooldown_ready_at = (
                    event.timestamp + cooldown
                )
