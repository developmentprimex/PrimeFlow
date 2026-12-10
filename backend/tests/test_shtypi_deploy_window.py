from datetime import datetime
import unittest
from unittest.mock import patch

from scripts import wait_for_shtypi_deploy


class ShtypiDeployWindowTests(unittest.TestCase):
    def test_defers_backend_restart_during_both_capture_windows(self):
        cases = (
            ("2026-11-30T14:49:59+00:00", None),
            ("2026-11-30T14:50:00+00:00", "2026-11-30T16:03:00+01:00"),
            ("2026-11-30T14:59:59+00:00", "2026-11-30T16:03:00+01:00"),
            ("2026-11-30T15:03:00+00:00", None),
            ("2026-11-30T15:19:59+00:00", None),
            ("2026-11-30T15:20:00+00:00", "2026-11-30T16:33:00+01:00"),
            ("2026-11-30T15:29:59+00:00", "2026-11-30T16:33:00+01:00"),
            ("2026-11-30T15:30:50+00:00", "2026-11-30T16:33:00+01:00"),
            ("2026-11-30T15:33:00+00:00", None),
            ("2026-11-30T16:00:00+00:00", None),
        )
        for timestamp, expected in cases:
            with self.subTest(timestamp=timestamp):
                until = wait_for_shtypi_deploy.protected_until(datetime.fromisoformat(timestamp))
                self.assertEqual(until.isoformat() if until else None, expected)

    def test_today_freezes_on_weekends_but_tomorrow_captures_only_on_weekdays(self):
        self.assertIsNotNone(wait_for_shtypi_deploy.protected_until(datetime.fromisoformat("2026-11-28T16:00:00+01:00")))
        self.assertIsNone(wait_for_shtypi_deploy.protected_until(datetime.fromisoformat("2026-11-28T16:30:00+01:00")))

    def test_friday_tomorrow_and_summer_time_are_protected(self):
        until = wait_for_shtypi_deploy.protected_until(datetime.fromisoformat("2026-07-03T14:29:59+00:00"))
        self.assertIsNotNone(until)
        self.assertEqual(until.isoformat(), "2026-07-03T16:33:00+02:00")

    def test_friday_today_freeze_is_protected_from_1540(self):
        # 2026-11-27 is a Friday: the Today freeze is at 15:50 local time.
        self.assertIsNone(wait_for_shtypi_deploy.protected_until(datetime.fromisoformat("2026-11-27T15:39:59+01:00")))
        until = wait_for_shtypi_deploy.protected_until(datetime.fromisoformat("2026-11-27T15:40:00+01:00"))
        self.assertEqual(until.isoformat(), "2026-11-27T15:53:00+01:00")

    def test_initial_check_leaves_extra_time_for_stopping_other_services(self):
        earlier = datetime.fromisoformat("2026-11-30T16:15:00+01:00")
        self.assertIsNone(wait_for_shtypi_deploy.protected_until(earlier))
        until = wait_for_shtypi_deploy.protected_until(earlier, lead_minutes=15)
        self.assertIsNotNone(until)
        self.assertEqual(until.isoformat(), "2026-11-30T16:33:00+01:00")

    def test_wait_rechecks_the_clock_until_the_window_ends(self):
        local_times = [datetime.fromisoformat(f"2026-11-30T{clock}+01:00") for clock in (
            "16:32:15", "16:32:45", "16:33:00",
        )]
        with patch.object(wait_for_shtypi_deploy, "datetime", wraps=datetime) as clock, \
             patch.object(wait_for_shtypi_deploy, "sleep") as sleep, patch("builtins.print"):
            clock.now.side_effect = local_times
            wait_for_shtypi_deploy.main()
        self.assertEqual([call.args for call in sleep.call_args_list], [(30,), (15,)])
