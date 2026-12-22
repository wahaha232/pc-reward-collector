import threading
import time
import unittest

from reward_collector.control import Control, RunStopped


class ControlTest(unittest.TestCase):
    def test_checkpoint_without_pause_does_nothing(self):
        control = Control(enabled=False)
        control.checkpoint()

    def test_pause_blocks_until_resume(self):
        control = Control(enabled=False)
        control.pause()
        done = threading.Event()

        def worker():
            control.checkpoint()
            done.set()

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        time.sleep(0.2)
        self.assertFalse(done.is_set())
        control.resume()
        thread.join(timeout=1)
        self.assertTrue(done.is_set())

    def test_stop_raises_at_checkpoint(self):
        control = Control(enabled=False)
        control.pause()
        control.stop()
        with self.assertRaises(RunStopped):
            control.checkpoint()

    def test_stop_while_paused_releases_checkpoint(self):
        control = Control(enabled=False)
        control.pause()
        result = []

        def worker():
            try:
                control.checkpoint()
            except RunStopped:
                result.append("stopped")

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        time.sleep(0.1)
        control.stop()
        thread.join(timeout=1)
        self.assertEqual(result, ["stopped"])


    def test_no_controls_stop_file_ends_touch_pause(self):
        # 2026-12-22: --no-controls run auto-paused by a touch ignored control/STOP.
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            control = Control(enabled=False, control_dir=Path(tmp))
            try:
                (Path(tmp) / "PAUSE").write_text("")
                time.sleep(0.7)
                self.assertFalse(control.paused)  # PAUSE file stays off in this mode
                control.pause("touch")
                (Path(tmp) / "STOP").write_text("")
                with self.assertRaises(RunStopped):
                    control.checkpoint()
            finally:
                control.close()


if __name__ == "__main__":
    unittest.main()
