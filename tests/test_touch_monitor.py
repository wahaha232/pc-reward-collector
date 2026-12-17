import unittest

from reward_collector.touch_monitor import find_touch_device, is_touch_down


class FindTouchDeviceTest(unittest.TestCase):
    def test_first_device_without_touch_event_is_skipped(self):
        output = """add device 0: /dev/input/event1
  name:     "Mouse"
  events:   0001 0002 0003 0004 0005 0006 0007 0008 0009 000a

add device 1: /dev/input/event3
  name:     "AT24K0 Touch Screen"
  events:   ABS_MT_POSITION_X ABS_MT_POSITION_Y ABS_MT_TRACKING_ID BTN_TOUCH
"""
        self.assertEqual(find_touch_device(output), "/dev/input/event3")

    def test_first_device_with_touch_event_is_returned(self):
        output = """add device 0: /dev/input/event2
  name:     "Touch Screen"
  events:   ABS_MT_POSITION_X BTN_TOUCH

add device 1: /dev/input/event4
  name:     "Keyboard"
  events:   KEY_0 KEY_1
"""
        self.assertEqual(find_touch_device(output), "/dev/input/event2")

    def test_no_touch_device_returns_none(self):
        output = """add device 0: /dev/input/event1
  name:     "Mouse"
  events:   0001 0002 0003
"""
        self.assertIsNone(find_touch_device(output))

    def test_empty_output_returns_none(self):
        self.assertIsNone(find_touch_device(""))


class IsTouchDownTest(unittest.TestCase):
    def test_btn_touch_down_line(self):
        self.assertTrue(is_touch_down("/dev/input/event3  BTN_TOUCH  DOWN"))

    def test_btn_touch_up_is_false(self):
        self.assertFalse(is_touch_down("/dev/input/event3  BTN_TOUCH  UP"))

    def test_tracking_id_present(self):
        self.assertTrue(is_touch_down("/dev/input/event3  ABS_MT_TRACKING_ID  1"))

    def test_tracking_id_ffffffff_is_false(self):
        self.assertFalse(is_touch_down("/dev/input/event3  ABS_MT_TRACKING_ID  FFFFFFFF"))

    def test_empty_line_is_false(self):
        self.assertFalse(is_touch_down(""))

    def test_short_line_is_false(self):
        self.assertFalse(is_touch_down("only"))


if __name__ == "__main__":
    unittest.main()
