import unittest
from unittest.mock import patch

from reward_collector.adb import AdbError
from reward_collector.cli import main, notify_no_rewards, parse_app_choice


class MenuChoiceTest(unittest.TestCase):
    # S30: CASHZINE is the first app, so every number moved up by one.
    def setUp(self):
        patcher = patch("reward_collector.custom_apps.load", return_value=(set(), []))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_single_number(self):
        self.assertEqual(parse_app_choice("1"), ["cashzine"])
        self.assertEqual(parse_app_choice("2"), ["hahago"])
        self.assertEqual(parse_app_choice("5"), ["walkearn"])

    def test_multiple_numbers(self):
        self.assertEqual(parse_app_choice("2,4"), ["hahago", "ahealth"])

    def test_all_and_quit(self):
        self.assertEqual(parse_app_choice("6"), ["linewalk"])
        self.assertEqual(parse_app_choice("7"), ["linelottery"])
        self.assertEqual(len(parse_app_choice("8")), 6)  # number after the last app = all (no 抽抽樂)
        self.assertNotIn("linelottery", parse_app_choice("all"))
        self.assertEqual(len(parse_app_choice("all")), 6)
        self.assertEqual(parse_app_choice("q"), [])

    def test_invalid_choice(self):
        with self.assertRaises(ValueError):
            parse_app_choice("9")


class MainMenuErrorTest(unittest.TestCase):
    @patch("reward_collector.cli.interactive_menu", side_effect=AdbError("no online device"))
    def test_menu_device_error_is_friendly(self, _mock_menu):
        self.assertEqual(main([]), 1)


class NoRewardNotifyTest(unittest.TestCase):
    @patch("reward_collector.cli.notify")
    def test_all_empty_sends_one_summary(self, mock_notify):
        results = [{"app": "hahago", "tapped": [], "errors": []}, {"app": "ahealth", "tapped": [], "errors": []}]
        notify_no_rewards(results, dry_run=False, no_notify=False)
        mock_notify.assert_called_once()
        self.assertIn("都沒有可收取獎勵", mock_notify.call_args.args[1])

    @patch("reward_collector.cli.notify")
    def test_some_empty_names_the_empty_apps(self, mock_notify):
        results = [{"app": "hahago", "tapped": ["補領"], "errors": []}, {"app": "ahealth", "tapped": [], "errors": []}]
        notify_no_rewards(results, dry_run=False, no_notify=False)
        mock_notify.assert_called_once()
        self.assertIn("ahealth", mock_notify.call_args.args[1])

    @patch("reward_collector.cli.notify")
    def test_dry_run_and_no_notify_suppress(self, mock_notify):
        results = [{"app": "hahago", "tapped": [], "errors": []}]
        notify_no_rewards(results, dry_run=True, no_notify=False)
        notify_no_rewards(results, dry_run=False, no_notify=True)
        mock_notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
