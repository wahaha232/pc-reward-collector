"""Custom apps and hiding built-in apps (S27)."""
from __future__ import annotations

import argparse
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from reward_collector import apps as apps_mod
from reward_collector import custom_apps
from reward_collector.apps.base import BaseApp
from reward_collector.cli import cmd_apps
from reward_collector.custom_apps import GENERIC_AVOID, CustomApp, load, make_class, save, split_terms


class StoreTest(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom_apps.json"
            original = [CustomApp(1, "測試 App", "com.test", ["領取", "看廣告"], ["購物"])]
            save({"walkearn"}, original, path)
            hidden, loaded = load(path)
            self.assertEqual(hidden, {"walkearn"})
            self.assertEqual(loaded, original)
            self.assertIn("測試 App", path.read_text(encoding="utf-8"))

    def test_missing_and_broken(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom_apps.json"
            self.assertEqual(load(path), (set(), []))
            path.write_text("{broken", encoding="utf-8")
            self.assertEqual(load(path), (set(), []))
            self.assertTrue((Path(tmp) / "custom_apps.json.bad").exists())

    def test_invalid_items_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom_apps.json"
            data = {"apps": [
                {"id": 1, "name": "無套件", "package": "", "reward_terms": ["領取"]},
                {"id": 2, "name": "無獎勵詞", "package": "com.b", "reward_terms": []},
                {"id": 3, "name": "好", "package": "com.c", "reward_terms": ["領取"]},
            ]}
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            _, loaded = load(path)
            self.assertEqual([app.id for app in loaded], [3])

    def test_split_terms(self):
        self.assertEqual(split_terms("領取, 看廣告，簽到、領取"), ["領取", "看廣告", "簽到"])

    def test_make_class(self):
        cls = make_class(CustomApp(7, "測試", "com.test", ["領取"], ["購物"]))
        self.assertTrue(issubclass(cls, BaseApp))
        self.assertEqual(cls.key, "custom_7")
        self.assertEqual(cls.package, "com.test")
        self.assertEqual(cls.avoid_terms[0], "購物")
        self.assertTrue(set(GENERIC_AVOID) <= set(cls.avoid_terms))
        self.assertEqual(cls.max_rewards, 30)


class RegistryTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(
            custom_apps, "load", return_value=({"walkearn"}, [CustomApp(1, "測試", "com.test", ["領取"])])
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_all_apps(self):
        keys = [cls.key for cls in apps_mod.all_apps()]
        self.assertNotIn("walkearn", keys)
        self.assertIn("custom_1", keys)

    def test_resolve(self):
        self.assertEqual(apps_mod.resolve_apps("custom_1")[0].key, "custom_1")
        self.assertEqual(apps_mod.resolve_apps("測試")[0].key, "custom_1")
        with self.assertRaises(ValueError):
            apps_mod.resolve_apps("walkearn")


class CliTest(unittest.TestCase):
    def test_add_duplicate_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom_apps.json"
            args = argparse.Namespace(apps_command="add", name="A", package="com.test", reward=None, avoid=None)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cmd_apps(args, path), 0)
                self.assertEqual(cmd_apps(args, path), 2)
                builtin = argparse.Namespace(
                    apps_command="add", name="B", package="jp.paddleinc.walk", reward=None, avoid=None
                )
                self.assertEqual(cmd_apps(builtin, path), 2)
            _, loaded = load(path)
            self.assertEqual(loaded[0].reward_terms, list(custom_apps.DEFAULT_REWARD))

    def test_hide_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "custom_apps.json"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cmd_apps(argparse.Namespace(apps_command="hide", key="walkearn"), path), 0)
                self.assertEqual(cmd_apps(argparse.Namespace(apps_command="hide", key="custom_9"), path), 2)
                self.assertEqual(cmd_apps(argparse.Namespace(apps_command="remove", id=9), path), 2)
                self.assertEqual(cmd_apps(argparse.Namespace(apps_command="show", key="walkearn"), path), 0)
            self.assertEqual(load(path)[0], set())


if __name__ == "__main__":
    unittest.main()
