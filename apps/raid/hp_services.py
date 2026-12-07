from .activity_services import get_peak_activity_snapshot


MAX_ALLOWED_HP = 10**15


def calculate_raid_hp(boss, *, now=None):

    if not boss.auto_hp_enabled:
        return {
            "hp": boss.max_hp,
            "player_count": None,
            "peak_at": None,
            "source": "manual",
        }

    if not (
        1 <= boss.auto_hp_min
        <= boss.auto_hp_max
        <= MAX_ALLOWED_HP
    ):
        raise ValueError("自動HPの上下限設定が不正です。")

    if not (
        1 <= boss.hp_per_active_player
        <= MAX_ALLOWED_HP
    ):
        raise ValueError("人数あたりのHP設定が不正です。")

    snapshot = get_peak_activity_snapshot(now=now)

    if snapshot is None:
        return {
            "hp": boss.max_hp,
            "player_count": None,
            "peak_at": None,
            "source": "fallback",
        }

    raw_hp = (
        snapshot.active_player_count
        * boss.hp_per_active_player
    )

    hp = min(
        boss.auto_hp_max,
        max(boss.auto_hp_min, raw_hp),
    )

    return {
        "hp": hp,
        "player_count": snapshot.active_player_count,
        "peak_at": snapshot.recorded_at,
        "source": "automatic",
    }
