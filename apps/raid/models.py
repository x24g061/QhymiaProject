from django.conf import settings
from django.db import models
from django.db.models import Q, F


class RaidBoss(models.Model):
    """レイドボスのマスターデータ"""

    code = models.SlugField(
        max_length=50,
        unique=True,
    )

    name = models.CharField(max_length=100)
    epithet = models.CharField(max_length=100, blank=True)

    description = models.TextField(blank=True)

    level = models.PositiveIntegerField(default=9999)

    max_hp = models.PositiveBigIntegerField(
        default=10_000_000_000,
    )


    auto_hp_enabled = models.BooleanField(
        default=True,
        help_text="正式召喚時のHP自動計算",
    )

    hp_per_active_player = models.PositiveBigIntegerField(
        default=250_000_000,
    )

    auto_hp_min = models.PositiveBigIntegerField(
        default=1_000_000_000,
    )

    auto_hp_max = models.PositiveBigIntegerField(
        default=1_000_000_000_000,
    )

    max_mp = models.PositiveBigIntegerField(
        default=10000000,
    )

    strength = models.PositiveBigIntegerField(default=100000)
    intelligence = models.PositiveBigIntegerField(default=100000)
    dexterity = models.PositiveBigIntegerField(default=50000)
    agility = models.PositiveBigIntegerField(default=30000)
    vitality = models.PositiveBigIntegerField(default=100000)
    luck = models.PositiveBigIntegerField(default=9999)

    attribute = models.CharField(
        max_length=20,
        default="none",
    )

    image_path = models.CharField(
        max_length=255,
        blank=True,
    )

    is_enabled = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class RaidSession(models.Model):

    @property
    def deadline(self):
        from .timeout_services import get_raid_deadline

        return get_raid_deadline(self)

    @property
    def remaining_seconds(self):
        from .timeout_services import get_raid_remaining_seconds

        return get_raid_remaining_seconds(self)

    """召喚されたレイドボスの状態"""

    class Status(models.TextChoices):
        ACTIVE = "active", "召喚中"
        DEFEATED = "defeated", "討伐済み"
        CANCELLED = "cancelled", "強制消滅"
        EXPIRED = "expired", "討伐失敗"

    boss = models.ForeignKey(
        RaidBoss,
        on_delete=models.PROTECT,
        related_name="sessions",
    )

    max_hp = models.PositiveBigIntegerField()

    current_hp = models.PositiveBigIntegerField()

    # 召喚時のHP計算情報
    hp_calculation_source = models.CharField(
        max_length=20,
        default="legacy",
        choices=[
            ("legacy", "旧召喚データ"),
            ("automatic", "人数による自動計算"),
            ("manual", "マスターHP"),
            ("fallback", "集計データなし"),
            ("test", "テスト召喚"),
        ],
    )

    peak_active_player_count = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    peak_activity_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    applied_hp_per_player = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    applied_hp_min = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    applied_hp_max = models.PositiveBigIntegerField(
        null=True,
        blank=True,
    )

    # 召喚時点のボス基礎能力値
    max_mp = models.PositiveBigIntegerField()
    strength = models.PositiveBigIntegerField()
    intelligence = models.PositiveBigIntegerField()
    dexterity = models.PositiveBigIntegerField()
    agility = models.PositiveBigIntegerField()
    vitality = models.PositiveBigIntegerField()
    luck = models.PositiveBigIntegerField()

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    summoned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    is_beta = models.BooleanField(
        default=True,
        verbose_name="ベータ版イベント",
    )

    is_test = models.BooleanField(
        default=False,
        verbose_name="テスト召喚",
    )

    summoned_at = models.DateTimeField(auto_now_add=True)

    ended_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-summoned_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["status"],
                condition=Q(status="active"),
                name="raid_single_active_session",
            ),
            models.CheckConstraint(
                condition=Q(current_hp__lte=F("max_hp")),
                name="raid_hp_not_above_max",
            ),
            models.CheckConstraint(
                condition=Q(max_hp__gt=0),
                name="raid_positive_max_hp",
            ),
        ]

    @property
    def hp_percent(self):
        return self.current_hp / self.max_hp * 100

    def __str__(self):
        return f"{self.boss.name} / {self.get_status_display()}"


class RaidParticipant(models.Model):
    """レイド参加者の累計記録"""

    session = models.ForeignKey(
        RaidSession,
        on_delete=models.CASCADE,
        related_name="participants",
    )

    character = models.ForeignKey(
        "accounts.Character",
        on_delete=models.CASCADE,
        related_name="raid_participations",
    )

    total_damage = models.PositiveBigIntegerField(default=0)

    attempt_count = models.PositiveBigIntegerField(default=0)

    last_attempt_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-total_damage", "joined_at", "pk"]

        constraints = [
            models.UniqueConstraint(
                fields=["session", "character"],
                name="raid_unique_participant",
            ),
        ]

    def __str__(self):
        return f"{self.character} / {self.total_damage}"


class RaidBattleHistory(models.Model):
    """レイド戦闘の個別記録"""

    participant = models.ForeignKey(
        RaidParticipant,
        on_delete=models.CASCADE,
        related_name="battle_histories",
    )

    damage = models.PositiveBigIntegerField(default=0)

    boss_hp_before = models.PositiveBigIntegerField()
    boss_hp_after = models.PositiveBigIntegerField()

    result = models.CharField(max_length=30)

    request_id = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
    )

    result_data = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class RaidBossPart(models.Model):
    """レイドボスの部位マスター"""

    boss = models.ForeignKey(
        RaidBoss,
        on_delete=models.CASCADE,
        related_name="parts",
    )

    code = models.SlugField(max_length=50)
    name = models.CharField(max_length=100)

    hp_ratio = models.PositiveSmallIntegerField()

    description = models.TextField(blank=True)

    requires_other_parts = models.BooleanField(
        default=False,
    )

    display_order = models.PositiveIntegerField(
        default=0,
    )

    class Meta:
        ordering = ["display_order", "pk"]

        constraints = [
            models.UniqueConstraint(
                fields=["boss", "code"],
                name="raid_unique_boss_part",
            ),
            models.CheckConstraint(
                condition=Q(
                    hp_ratio__gte=1,
                    hp_ratio__lte=100,
                ),
                name="raid_valid_part_hp_ratio",
            ),
        ]

    def __str__(self):
        return f"{self.boss.name} / {self.name}"


class RaidSessionPart(models.Model):
    """召喚中のレイドボスの部位状態"""

    session = models.ForeignKey(
        RaidSession,
        on_delete=models.CASCADE,
        related_name="parts",
    )

    part = models.ForeignKey(
        RaidBossPart,
        on_delete=models.PROTECT,
    )

    max_hp = models.PositiveBigIntegerField()
    current_hp = models.PositiveBigIntegerField()

    broken_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["part__display_order", "pk"]

        constraints = [
            models.UniqueConstraint(
                fields=["session", "part"],
                name="raid_unique_session_part",
            ),
            models.CheckConstraint(
                condition=Q(
                    current_hp__lte=F("max_hp"),
                ),
                name="raid_part_hp_not_above_max",
            ),
            models.CheckConstraint(
                condition=Q(max_hp__gt=0),
                name="raid_part_positive_max_hp",
            ),
        ]

    @property
    def is_broken(self):
        return self.current_hp == 0

    @property
    def hp_percent(self):
        return self.current_hp / self.max_hp * 100

    def __str__(self):
        return f"{self.part.name} / {self.current_hp}"


class RaidPartContribution(models.Model):
    """プレイヤー別の部位破壊貢献度"""

    participant = models.ForeignKey(
        RaidParticipant,
        on_delete=models.CASCADE,
        related_name="part_contributions",
    )

    session_part = models.ForeignKey(
        RaidSessionPart,
        on_delete=models.CASCADE,
        related_name="contributions",
    )

    total_damage = models.PositiveBigIntegerField(
        default=0,
    )

    attack_count = models.PositiveBigIntegerField(
        default=0,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["participant", "session_part"],
                name="raid_unique_part_contribution",
            ),
        ]


class RaidReward(models.Model):
    """レイド討伐報酬の確定・受取記録"""

    participant = models.OneToOneField(
        RaidParticipant,
        on_delete=models.CASCADE,
        related_name="reward",
    )

    ranking = models.PositiveIntegerField(
        null=True,
        blank=True,
    )

    damage_at_defeat = models.PositiveBigIntegerField(
        default=0,
    )

    shard_count = models.PositiveIntegerField(
        default=0,
    )

    fragment_count = models.PositiveIntegerField(
        default=0,
    )

    treasure_count = models.PositiveIntegerField(
        default=0,
    )

    core_count = models.PositiveIntegerField(
        default=0,
    )

    broken_part_count = models.PositiveSmallIntegerField(
        default=0,
    )

    is_last_attack = models.BooleanField(
        default=False,
    )

    is_full_part_contributor = models.BooleanField(
        default=False,
    )

    title_codes = models.JSONField(
        default=list,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    claimed_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["ranking", "pk"]

    @property
    def is_claimed(self):
        return self.claimed_at is not None

    def __str__(self):
        return f"{self.participant} / レイド報酬"


class RaidExchangeHistory(models.Model):
    """レイド素材の交換履歴"""

    character = models.ForeignKey(
        "accounts.Character",
        on_delete=models.CASCADE,
        related_name="raid_exchange_histories",
    )

    request_id = models.UUIDField(
        editable=False,
    )

    recipe_code = models.CharField(
        max_length=50,
    )

    item_name = models.CharField(
        max_length=100,
    )

    quantity = models.PositiveIntegerField()

    consumed_materials = models.JSONField(
        default=dict,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        ordering = ["-created_at", "-pk"]

        constraints = [

            models.UniqueConstraint(
                fields=["character", "request_id"],
                name="raid_unique_exchange_request",
            ),

            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="raid_exchange_positive_quantity",
            ),

        ]


class RaidTreasureHistory(models.Model):
    """深淵の宝箱の開封履歴"""

    character = models.ForeignKey(
        "accounts.Character",
        on_delete=models.CASCADE,
        related_name="raid_treasure_histories",
    )

    request_id = models.UUIDField(
        editable=False,
    )

    item_name = models.CharField(
        max_length=100,
    )

    quantity = models.PositiveIntegerField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:

        ordering = ["-created_at", "-pk"]

        constraints = [

            models.UniqueConstraint(
                fields=["character", "request_id"],
                name="raid_unique_treasure_request",
            ),

            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="raid_treasure_positive_quantity",
            ),

        ]


class RaidMaterialLot(models.Model):
    """討伐セッション単位の期限付きレイド素材。"""

    session = models.ForeignKey(
        RaidSession,
        on_delete=models.PROTECT,
        related_name="material_lots",
    )

    character = models.ForeignKey(
        "accounts.Character",
        on_delete=models.CASCADE,
        related_name="raid_material_lots",
    )

    item = models.ForeignKey(
        "inventory.Item",
        on_delete=models.PROTECT,
    )

    quantity = models.PositiveIntegerField()

    expires_at = models.DateTimeField(db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "character", "item"],
                name="raid_unique_material_lot",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="raid_material_lot_positive_qty",
            ),
        ]


class RaidTreasureLot(models.Model):
    """宝箱の獲得元となる討伐セッションを管理する。"""

    session = models.ForeignKey(
        RaidSession,
        on_delete=models.PROTECT,
        related_name="treasure_lots",
    )

    character = models.ForeignKey(
        "accounts.Character",
        on_delete=models.CASCADE,
        related_name="raid_treasure_lots",
    )

    quantity = models.PositiveIntegerField()

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["session", "character"],
                name="raid_unique_treasure_lot",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="raid_treasure_lot_positive_qty",
            ),
        ]


class RaidActivitySnapshot(models.Model):
    """レイドHP計算用の活動人数記録"""

    recorded_at = models.DateTimeField(
        unique=True,
        help_text="5分単位の集計時刻",
    )

    active_player_count = models.PositiveIntegerField(
        default=0,
        help_text="活動中のプレイヤー人数",
    )

    class Meta:
        ordering = ["-recorded_at"]

    def __str__(self):
        return (
            f"{self.recorded_at}: "
            f"{self.active_player_count}人"
        )
