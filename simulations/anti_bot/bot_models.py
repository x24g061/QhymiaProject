from dataclasses import replace

from .player_models import BehaviorProfile, PLAYER_PROFILES


BOT_PROFILES = (
    BehaviorProfile(
        "B01", "単純マクロ型",
        (2, 24), (0.05, 2), (0, 0.15),
        (0, 0.08), (0, 0.05),
        ("normal", "boost"),
        (90, 10, 0, 0),
    ),
    BehaviorProfile(
        "B02", "不規則操作型",
        (2, 24), (0.3, 15), (0.2, 10),
        (0, 0.08), (0, 0.05),
        ("normal", "boost"),
        (60, 30, 5, 5),
    ),
    BehaviorProfile(
        "B03", "長時間稼働型",
        (12, 24), (0.1, 5), (0.1, 3),
        (0, 0.1), (0, 0.05),
        ("normal", "boost"),
        (65, 25, 5, 5),
    ),
    BehaviorProfile(
        "B04", "大量通信型",
        (0.5, 12), (0, 1), (0, 1),
        (0.25, 0.95), (0.1, 0.9),
        ("normal", "boost"),
        (50, 30, 10, 10),
    ),
    BehaviorProfile(
        "B05", "釣り自動化型",
        (2, 24), (0.1, 5), (0.05, 3),
        (0, 0.1), (0, 0.05),
        ("normal",),
        (5, 0, 90, 5),
    ),
    BehaviorProfile(
        "B06", "複数操作型",
        (2, 20), (0.1, 5), (0.1, 3),
        (0.01, 0.2), (0.15, 0.8),
        ("normal", "boost"),
        (25, 25, 25, 25),
    ),

    # 正常ユーザーP02と同一分布の比較用モデル
    replace(
        PLAYER_PROFILES[1],
        model_id="B07",
        name="人間模倣型",
    ),

    BehaviorProfile(
        "B08", "複合型",
        (4, 24), (0.1, 8), (0.1, 5),
        (0.02, 0.5), (0.05, 0.5),
        ("normal", "boost", "beginner", "both"),
        (40, 25, 25, 10),
    ),
)
