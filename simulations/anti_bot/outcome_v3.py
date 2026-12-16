from dataclasses import dataclass, replace
from collections import Counter
from .reward_policy_v3 import RewardDecision

from .observation_v3 import (
    ActionResult,
    EventType,
    FishingObservation,
    RewardObservation,
)


@dataclass(frozen=True, slots=True)
class OutcomeConfig:
    exploration_win_rate: float = 0.75
    arena_win_rate: float = 0.50
    fishing_success_rate: float = 0.70
    market_success_rate: float = 0.85
    fishing_cancel_rate: float = 0.03
    fishing_timeout_rate: float = 0.02
    drop_rate: float = 0.025

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            value = getattr(self, name)

            if not 0 <= value <= 1:
                raise ValueError(name)

        if (
            self.fishing_cancel_rate
            + self.fishing_timeout_rate > 1
        ):
            raise ValueError("fishing interruption rates")


class OutcomeGenerator:

    def __init__(
        self,
        rng,
        sink,
        config=None,
        beginner=False,
        reward_sink=None,
    ):
        self.rng = rng
        self.sink = sink
        self.config = config or OutcomeConfig()
        self.beginner = beginner
        self.reward_sink = reward_sink

        self.fishing_started = 0
        self.fishing_rejected = 0
        self.fishing_results = Counter()

        self.exp_earned = 0
        self.gold_earned = 0
        self.gold_spent = 0
        self.items_earned = 0

        self.finished_operations = 0

    def consume(self, event):

        if event.action == "fishing":

            if event.event_type == EventType.START:
                self.fishing_started += 1

            if (
                event.event_type == EventType.REQUEST
                and event.result == ActionResult.REJECTED
            ):
                self.fishing_rejected += 1

        if event.event_type != EventType.FINISH:
            self.sink(event)
            return

        config = self.config

        result = ActionResult.FAILURE
        exp = 0
        gold = 0
        items = 0
        base_exp = 0
        dropped = False
        market_price = 0

        multiplier = 2 if self.beginner else 1

        if event.action == "exploration":

            if (
                self.rng.random()
                < config.exploration_win_rate
            ):
                result = ActionResult.SUCCESS

                base_exp = self.rng.randint(10, 15)
                exp = base_exp * multiplier

                if (
                    self.rng.random()
                    < config.drop_rate * multiplier
                ):
                    items = 1
                    dropped = True

        elif event.action == "arena":

            if (
                self.rng.random()
                < config.arena_win_rate
            ):
                result = ActionResult.SUCCESS
                exp = self.rng.randint(8, 13)
            else:
                exp = 8

            base_exp = exp
            exp *= multiplier

        elif event.action == "fishing":

            roll = self.rng.random()

            if roll < config.fishing_cancel_rate:
                result = ActionResult.CANCELLED

            elif roll < (
                config.fishing_cancel_rate
                + config.fishing_timeout_rate
            ):
                result = ActionResult.TIMEOUT

            elif (
                self.rng.random()
                < config.fishing_success_rate
            ):
                result = ActionResult.SUCCESS
                items = 1

            self.fishing_results[result] += 1

        elif event.action == "market":

            if (
                self.rng.random()
                < config.market_success_rate
            ):
                result = ActionResult.SUCCESS

                market_price = self.rng.randint(10, 100)
                gold = -market_price

        else:
            raise ValueError(event.action)

        self.exp_earned += exp
        self.gold_earned += max(0, gold)
        self.gold_spent += max(0, -gold)
        self.items_earned += items
        self.finished_operations += 1

        completed = replace(
            event,
            result=result,
            exp_reward=exp,
            gold_reward=gold,
            item_reward_count=items,
            integrity_valid=None,
        )
        if self.reward_sink is not None:
            self.reward_sink(
                completed,
                RewardDecision(base_exp, dropped, market_price),
            )
        self.sink(completed)

    def fishing_summary(self):

        counts = self.fishing_results

        succeeded = counts[ActionResult.SUCCESS]
        failed = counts[ActionResult.FAILURE]
        cancelled = counts[ActionResult.CANCELLED]
        timed_out = counts[ActionResult.TIMEOUT]

        resolved = (
            succeeded + failed
            + cancelled + timed_out
        )

        return FishingObservation(
            started=self.fishing_started,
            completed=succeeded + failed,
            succeeded=succeeded,
            failed=failed,
            cancelled=cancelled,
            timed_out=timed_out,
            pending=self.fishing_started - resolved,
            rejected_requests=self.fishing_rejected,
        )

    def reward_summary(self):

        return RewardObservation(
            exp_earned=self.exp_earned,
            gold_earned=self.gold_earned,
            gold_spent=self.gold_spent,
            items_earned=self.items_earned,
            verified_operations=0,
            integrity_violations=0,
        )
