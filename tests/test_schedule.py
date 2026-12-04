"""schedule add/remove/list build schtasks calls and per-task .cmd files."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reward_collector import schedule


class ScheduleTest(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(schedule.parse_time("8:05"), (8, 5))
        self.assertEqual(schedule.parse_time("23:59"), (23, 59))
        for bad in ("24:00", "8", "08:60", "a:b"):
            with self.assertRaises(ValueError):
                schedule.parse_time(bad)

    def test_add_list_remove(self):
        calls = []
        runner = lambda args, **kwargs: calls.append(args)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = schedule.add("08:30", "bitwalk,linewalk", telegram=True, root=root, runner=runner)
            self.assertEqual(name, "PcRewardCollector_0830")
            script = root / "schedules" / "PcRewardCollector_0830.cmd"
            text = script.read_text("utf-8")
            self.assertIn("run --apps bitwalk,linewalk --no-window --no-notify --telegram", text)
            self.assertIn("RC_NO_PAUSE=1", text)
            self.assertEqual(calls[0][:6], ["schtasks", "/create", "/tn", name, "/sc", "daily"])
            self.assertIn("08:30", calls[0])
            entries = schedule.list_entries(root)
            self.assertEqual(entries[0][0], name)
            schedule.remove("8:30", root=root, runner=runner)
            self.assertEqual(calls[1], ["schtasks", "/delete", "/tn", name, "/f"])
            self.assertFalse(script.exists())

    def test_apps_are_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                schedule.add("08:30", "bitwalk & del *", root=Path(tmp), runner=lambda *a, **k: None)


if __name__ == "__main__":
    unittest.main()
