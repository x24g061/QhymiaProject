from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from .battle_services import (
    get_raid_cooldown_remaining,
)
from .views import is_raid_debug_mode


class RaidDebugCooldownTests(SimpleTestCase):

    def test_normal_cooldown(self):
        participant = SimpleNamespace(
            last_attempt_at=timezone.now()
        )
        self.assertEqual(
            get_raid_cooldown_remaining(participant),
            40,
        )

    def test_debug_cooldown(self):
        participant = SimpleNamespace(
            last_attempt_at=timezone.now()
        )
        self.assertEqual(
            get_raid_cooldown_remaining(
                participant,
                debug_mode=True,
            ),
            0,
        )

    def test_cooldown_expires(self):
        participant = SimpleNamespace(
            last_attempt_at=timezone.now()
            - timedelta(seconds=41)
        )
        self.assertEqual(
            get_raid_cooldown_remaining(participant),
            0,
        )

    def test_debug_permission(self):
        for authorized in (True, False):
            for enabled in (True, False):
                with self.subTest(
                    authorized=authorized,
                    enabled=enabled,
                ):
                    request = SimpleNamespace(
                        user=object(),
                        session={"debug_mode": enabled},
                    )

                    with patch(
                        "config.views.is_admin_authorized",
                        return_value=authorized,
                    ):
                        self.assertEqual(
                            is_raid_debug_mode(request),
                            authorized and enabled,
                        )
