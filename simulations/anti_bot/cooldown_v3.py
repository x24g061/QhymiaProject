from dataclasses import dataclass

from .simulator import effective_cooldown


DEBUG_BASE_MODES = {
    "debug": "normal",
    "debug_boost": "boost",
    "debug_beginner": "beginner",
    "debug_both": "both",
}

BATTLE_ACTIONS = ("exploration", "arena")


def is_debug_mode(mode):
    return mode in DEBUG_BASE_MODES


def is_beginner_active(mode, day):
    base_mode = DEBUG_BASE_MODES.get(
        mode, mode
    )

    return (
        day < 3
        and base_mode in ("beginner", "both")
    )


def action_cooldown_seconds(mode, day, action):

    if action not in BATTLE_ACTIONS:
        return None

    if (
        action == "exploration"
        and is_debug_mode(mode)
    ):
        return 0

    base_mode = DEBUG_BASE_MODES.get(
        mode, mode
    )

    return effective_cooldown(
        base_mode,
        day,
    )


@dataclass(slots=True)
class SharedCooldownState:

    mode: str
    day: int
    available_at: float = 0.0

    def ready_at(self, action, current):

        if action not in BATTLE_ACTIONS:
            return current

        if (
            action == "exploration"
            and is_debug_mode(self.mode)
        ):
            return current

        return max(
            current,
            self.available_at,
        )

    def complete(
        self,
        action,
        started_at,
        finished_at,
    ):

        cooldown = action_cooldown_seconds(
            self.mode,
            self.day,
            action,
        )

        if cooldown is None:
            return

        anchor = (
            started_at
            if action == "exploration"
            else finished_at
        )

        self.available_at = anchor + cooldown
