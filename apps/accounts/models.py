import math

from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from apps.accounts.beginner_buff import (
    is_beginner_buff_active,
    BEGINNER_COOLDOWN_MULTIPLIER,
)
from apps.accounts.growth import MAX_OVERFLOW_EXP, REINCARNATION_EXP_CLAIM_MAX_LEVEL


class UserManager(BaseUserManager):
    """user_idをログインIDとして扱うユーザー管理クラス。"""

    use_in_migrations = True

    def create_user(self, user_id, password=None, **extra_fields):
        if not user_id:
            raise ValueError("user_idは必須です")

        user = self.model(
            user_id=user_id,
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, user_id, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("スーパーユーザーはis_staff=Trueが必要です")

        if extra_fields.get("is_superuser") is not True:
            raise ValueError(
                "スーパーユーザーはis_superuser=Trueが必要です"
            )

        return self.create_user(
            user_id=user_id,
            password=password,
            **extra_fields,
        )


# ===== ユーザー情報 =====


class User(AbstractUser):
    username = None

    last_activity_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        editable=False,
        help_text="プレイヤーの最終活動時刻",
    )

    signup_bonus_pending = models.BooleanField(
        default=True,
        editable=False,
        help_text="初回登録特典300Qの受取権利",
    )

    user_id = models.CharField(
        max_length=20,
        unique=True,
        help_text="ログイン用の固有ID",
    )

    email = models.EmailField(
        unique=True,
    )

    USERNAME_FIELD = "user_id"
    REQUIRED_FIELDS = ["email"]

    objects = UserManager()

    def __str__(self):
        return self.user_id

# ===== ユーザー設定 =====

class UserSettings(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="game_settings",
    )

    # ========================================
    # SNS関連
    # ========================================

    synthesis_sns_prompt_enabled = models.BooleanField(
        default=True,
        help_text=(
            "装備合成の大成功・超大成功・"
            "高強化成功時にSNS投稿確認を表示する"
        ),
    )

    # ========================================
    # 背景設定
    # ========================================

    background_image = models.ImageField(
        upload_to="user_backgrounds/",
        blank=True,
        help_text="ユーザーが設定したゲーム背景画像",
    )

    updated_at = models.DateTimeField(
        auto_now=True,
    )

    def __str__(self):
        return (
            f"{self.user.user_id} の設定"
        )

# ===== キャラクター情報 =====

class Character(models.Model):

    permanent_skills = models.ManyToManyField(
        "battle.Skill", blank=True, related_name="permanent_learners",
        help_text="回帰で永久習得したスキル。現在の職業に関係なく使用可能。",
    )



    # ユーザーとキャラクターを1対1で紐づける
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="character",
    )

    # ゲーム内で表示されるキャラクター名
    name = models.CharField(
        max_length=20,
        unique=True,
    )

    # ===== 種族・職業 =====

    RACE_CHOICES = [
        ("human", "ヒューマン"),
        ("elf", "エルフ"),
        ("dwarf", "ドワーフ"),
        ("dragonia", "ドラゴニア"),
        ("witch", "ウィッチ"),
        ("fairy", "フェアリー"),
        ("demonia", "デモニア"),
    ]

    JOB_CHOICES = [
        ("grappler", "拳闘士"),
        ("warrior", "重戦士"),
        ("hunter", "狩人"),
        ("wizard", "ウィザード"),
        ("priest", "プリースト"),
        ("wanderer", "放浪人"),
        ("assassin", "暗殺者"),
        ("gambler", "ギャンブラー"),
    ]

    race = models.CharField(
        max_length=20,
        choices=RACE_CHOICES,
        default="human",
        help_text="キャラクターの種族",
    )

    job = models.CharField(
        max_length=20,
        choices=JOB_CHOICES,
        default="wanderer",
        help_text="キャラクターの職業",
    )

    # ===== キャラクター画像 =====

    character_image_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="使用するキャラクター画像番号",
    )

    # ===== 成長情報 =====

    level = models.PositiveIntegerField(
        default=1,
        help_text="キャラクターの現在レベル"
    )

    exp = models.PositiveIntegerField(
        default=0,
        help_text="現在保持している経験値"
    )

    pending_reincarnation_exp = models.PositiveSmallIntegerField(
        default=0,
        editable=False,
        help_text="今回の回帰後に受け取れる経験値",
    )

    reincarnation_exp_generation = models.UUIDField(null=True, editable=False)

    reincarnation_count = models.PositiveIntegerField(
        default=0,
        help_text="転生した回数"
    )

    legacy_reincarnation_points = models.PositiveBigIntegerField(
        default=0,
        editable=False,
        help_text="成長Ver.2移行前に取得済みの初期配分差分。以後の回帰でも保持する。",
    )

    # ===== HP・MP =====

    max_hp = models.PositiveIntegerField(
        default=30,
        help_text="キャラクターの最大HP"
    )

    current_hp = models.PositiveIntegerField(
        default=30,
        help_text="キャラクターの現在HP"
    )

    max_mp = models.PositiveIntegerField(
        default=10,
        help_text="キャラクターの最大MP"
    )

    current_mp = models.PositiveIntegerField(
        default=10,
        help_text="キャラクターの現在MP"
    )

    # ===== 基本能力値 =====

    strength = models.PositiveIntegerField(
        default=5,
        help_text="筋力（STR）"
    )

    intelligence = models.PositiveIntegerField(
        default=5,
        help_text="知力（INT）"
    )

    dexterity = models.PositiveIntegerField(
        default=5,
        help_text="器用さ（DEX）"
    )

    agility = models.PositiveIntegerField(
        default=5,
        help_text="素早さ（AGI）"
    )

    vitality = models.PositiveIntegerField(
        default=5,
        help_text="体力（VIT）"
    )

    luck = models.PositiveIntegerField(
        default=5,
        help_text="運（LUK）"
    )

    # ===== 属性 =====

    fire = models.PositiveIntegerField(
        default=0,
        help_text="火属性値"
    )

    water = models.PositiveIntegerField(
        default=0,
        help_text="水属性値"
    )

    grass = models.PositiveIntegerField(
        default=0,
        help_text="草属性値"
    )

    rock = models.PositiveIntegerField(
        default=0,
        help_text="岩属性値"
    )

    light = models.PositiveIntegerField(
        default=0,
        help_text="光属性値"
    )

    dark = models.PositiveIntegerField(
        default=0,
        help_text="闇属性値"
    )

    # 属性成長ウェイト
    # 値が高い属性ほど、
    # レベルアップ時に成長しやすくなる。
    fire_growth_weight = models.PositiveIntegerField(default=1)
    water_growth_weight = models.PositiveIntegerField(default=1)
    grass_growth_weight = models.PositiveIntegerField(default=1)
    rock_growth_weight = models.PositiveIntegerField(default=1)
    light_growth_weight = models.PositiveIntegerField(default=1)
    dark_growth_weight = models.PositiveIntegerField(default=1)

    # ===== 手相占い =====

    palm_unlocked_until = models.DateTimeField(
        null=True,
        blank=True,
        help_text="手相占いを無料で閲覧できる期限",
    )

    # ===== 所持情報 =====

    gold = models.PositiveIntegerField(
        default=0,
        help_text="現在の所持金"
    )

        # ===== 装備合成 =====

    daily_synthesis_count = models.PositiveIntegerField(
        default=0,
        help_text="本日の装備合成回数",
    )

    last_synthesis_date = models.DateField(
        null=True,
        blank=True,
        help_text="最後に装備合成を行った日",
    )

    # ===== スタミナ =====

    max_stamina = models.PositiveIntegerField(
        default=100,
        help_text="キャラクターの最大スタミナ"
    )

    current_stamina = models.PositiveIntegerField(
        default=100,
        help_text="キャラクターの現在スタミナ"
    )

    # ===== 探索クールタイム =====

    last_explored_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="最後に探索した日時"
    )

    exploration_cooldown_until = models.DateTimeField(
        null=True,
        blank=True,
        help_text="現在の探索クールタイム終了日時"
    )

    exploration_cooldown_reduced_until = models.DateTimeField(
        null=True,
        blank=True,
        help_text="探索クールタイム短縮効果の終了日時"
    )

    # ===== 管理者用ボス挑戦チケット =====

    next_exploration_boss_guaranteed = models.BooleanField(
        default=False,
        help_text="次の有効な探索でボスと確定遭遇する",
    )

    # ===== システム情報 =====

    created_at = models.DateTimeField(
        auto_now_add=True,
        help_text="キャラクター作成日時"
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        help_text="キャラクター情報更新日時"
    )

       # ===== 闘技場 =====


    
    # 現在の連勝数
    arena_win_streak = models.PositiveIntegerField(
        default=0,
        help_text="闘技場での現在の連勝数"
    )

    # 直近の闘技場対戦結果
    ARENA_RESULT_CHOICES = [
        ("none", "対戦なし"),
        ("win", "勝利"),
        ("loss", "敗北"),
        ("draw", "引き分け"),
    ]

    arena_last_result = models.CharField(
        max_length=10,
        choices=ARENA_RESULT_CHOICES,
        default="none",
        help_text="直近の闘技場対戦結果"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(pending_reincarnation_exp=0)
                    | models.Q(
                        pending_reincarnation_exp__range=(1, MAX_OVERFLOW_EXP),
                        level__range=(1, REINCARNATION_EXP_CLAIM_MAX_LEVEL),
                    )
                ),
                name="character_pending_reincarnation_exp_valid",
            ),
        ]


    # ===== 探索クールタイム処理 =====

    def is_exploration_cooldown_reduced(self):
        """探索CT短縮効果が現在有効か判定する。"""
        if not self.exploration_cooldown_reduced_until:
            return False

        return (
            self.exploration_cooldown_reduced_until
            > timezone.now()
        )

    def get_exploration_cooldown_seconds(self):
        """現在適用される探索CT秒数を返す。"""

        seconds = 40

        # CT短縮アイテムの効果
        if self.is_exploration_cooldown_reduced():
            seconds = 20

        # ビギナーバフの効果
        if is_beginner_buff_active(self.user):
            seconds = int(
                seconds * BEGINNER_COOLDOWN_MULTIPLIER
            )

        return seconds

    def get_exploration_cooldown_remaining(self):
        """現在の探索CT残り秒数を返す。"""
        if not self.exploration_cooldown_until:
            return 0

        remaining = (
            self.exploration_cooldown_until
            - timezone.now()
        ).total_seconds()

        return max(0, math.ceil(remaining))

    def __str__(self):
        return self.name

    @property
    def character_image_path(self):
        if not self.character_image_id:
            return None

        return (
            f"images/characters/"
            f"{self.character_image_id:03d}.png"
        )

    def get_main_attribute(self):
        """
        キャラクターの得意属性を返す。

        条件:
        ・6属性の中で最高値が1つだけ
        ・その最高値が平均値×1.5を超えている

        条件を満たさない場合は無属性。
        """

        attributes = {
            "fire": self.fire,
            "water": self.water,
            "grass": self.grass,
            "rock": self.rock,
            "light": self.light,
            "dark": self.dark,
        }

        values = list(
            attributes.values()
        )

        average = (
            sum(values)
            / len(values)
        )

        max_value = max(values)

        # 最高値の属性を全部取得
        max_attributes = [
            attribute
            for attribute, value
            in attributes.items()
            if value == max_value
        ]

        # 最高値が複数なら無属性
        if len(max_attributes) != 1:
            return "neutral"

        # 平均値×1.5を超えていなければ無属性
        if max_value <= average * 1.5:
            return "neutral"

        return max_attributes[0]


    def get_main_attribute_display(self):
        """
        得意属性を日本語表示で返す。
        """

        display_names = {
            "fire": "火",
            "water": "水",
            "grass": "草",
            "rock": "岩",
            "light": "光",
            "dark": "闇",
            "neutral": "無",
        }

        return display_names[
            self.get_main_attribute()
        ]
    
    def get_equipment_fusion_multiplier(self):
        """
        装備合成成功率に掛ける
        種族補正を返す。

        ドワーフ:
        成功率 1.5倍
        """

        if self.race == "dwarf":
            return 1.5

        return 1.0
    
    def reset_daily_synthesis_count_if_needed(self):
        """
        日付が変わっていたら、
        本日の合成回数を0に戻す。
        """
        from django.utils import timezone

        today = timezone.localdate()

        if self.last_synthesis_date != today:
            self.daily_synthesis_count = 0
            self.last_synthesis_date = today

            self.save(
                update_fields=[
                    "daily_synthesis_count",
                    "last_synthesis_date",
                ]
            )


    def get_synthesis_cost(self):
        """
        次の装備合成に必要なQを返す。

        1日3回までは無料。
        4回目以降は10Q。
        """
        self.reset_daily_synthesis_count_if_needed()

        if self.daily_synthesis_count < 3:
            return 0

        return 10

    def record_synthesis_attempt(self):
        """
        装備合成を1回行ったことを記録する。
        """
        self.reset_daily_synthesis_count_if_needed()

        self.daily_synthesis_count += 1

        self.save(
            update_fields=[
                "daily_synthesis_count",
            ]
        )

    def record_synthesis_attempt(self):
        """
        装備合成を1回行ったことを記録する。
        """
        self.reset_daily_synthesis_count_if_needed()

        self.daily_synthesis_count += 1

        self.save(
            update_fields=[
                "daily_synthesis_count",
            ]
        )

# ===== 管理者モード許可ユーザー =====

class AdminModeAuthorizedUser(models.Model):

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="admin_mode_authorization",
    )

    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_mode_authorizations_added",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = [
            "user__user_id",
        ]

    def __str__(self):
        return self.user.user_id
        
# ===== 管理者モードアクセス履歴 =====

class AdminModeAccessLog(models.Model):

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_mode_access_logs",
    )

    account_id = models.CharField(
        max_length=20,
        help_text="ADMIN MODEを有効にしたアカウントID",
    )

    character_name = models.CharField(
        max_length=20,
        blank=True,
        help_text="ADMIN MODEを有効にしたキャラクター名",
    )

    activated_at = models.DateTimeField(
        auto_now_add=True,
        help_text="ADMIN MODEを有効にした日時",
    )

    class Meta:
        ordering = [
            "-activated_at",
        ]

    def __str__(self):
        return (
            f"{self.account_id} "
            f"{self.activated_at}"
        )

# ===== 管理者変更履歴 =====

class AdminChangeLog(models.Model):

    ACTION_CHOICES = [
    ("player_update", "プレイヤー情報変更"),
    ("equipment_grant", "装備付与"),
    ("item_grant", "アイテム付与"),
    ("sns_post_delete", "SNS投稿削除"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_change_logs",
    )

    account_id = models.CharField(
        max_length=20,
        help_text="変更を行ったアカウントID",
    )

    character_name = models.CharField(
        max_length=20,
        blank=True,
        help_text="変更を行ったキャラクター名",
    )

    target_character = models.ForeignKey(
        Character,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_change_logs",
    )

    target_character_name = models.CharField(
        max_length=20,
        help_text="変更対象のキャラクター名",
    )

    action_type = models.CharField(
        max_length=30,
        choices=ACTION_CHOICES,
    )

    changes = models.JSONField(
        default=dict,
        blank=True,
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )

    class Meta:
        ordering = [
            "-created_at",
        ]

    def __str__(self):
        return (
            f"{self.account_id} → "
            f"{self.target_character_name} "
            f"{self.created_at}"
        )

        # ===== プレイヤーBAN =====

class PlayerBan(models.Model):

    SOURCE_CHOICES = [
        ("manual", "通常BAN"),
        ("anti_bot", "BOT・マクロ対策"),
    ]

    source = models.CharField(
        max_length=16,
        choices=SOURCE_CHOICES,
        default="manual",
    )

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="player_ban",
    )

    reason = models.TextField(
        help_text="BAN理由",
    )

    banned_at = models.DateTimeField(
        default=timezone.now,
        help_text="BAN開始日時",
    )

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="BAN解除予定日時（未設定は永久BAN）",
    )

    is_active = models.BooleanField(
        default=True,
        help_text="現在BAN中か",
    )

    banned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_player_bans",
        help_text="BANを実行した管理者",
    )

    lifted_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="BANを手動解除した日時",
    )

    def __str__(self):
        return (
            f"{self.user.user_id} "
            f"BAN: {self.is_active}"
        )

    @property
    def is_permanent(self):
        return self.expires_at is None

    def is_currently_banned(self):
        return (
            self.is_active
            and (
                self.expires_at is None
                or self.expires_at > timezone.now()
            )
        )
