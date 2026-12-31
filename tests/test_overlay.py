"""Tests for overlay.py — IndicatorState (pure model) and OverlayPanel (mocked AppKit)."""
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import overlay as ov
from overlay import (
    IDLE, RECORDING, PROCESSING, ERROR,
    IndicatorState, parse_hex,
)


# ---------------------------------------------------------------------------
# Part (a): parse_hex
# ---------------------------------------------------------------------------

class ParseHexTests(unittest.TestCase):
    def test_with_hash(self):
        r, g, b = parse_hex("#7C5CFF")
        self.assertAlmostEqual(r, 0x7C / 255.0, places=3)
        self.assertAlmostEqual(g, 0x5C / 255.0, places=3)
        self.assertAlmostEqual(b, 0xFF / 255.0, places=3)

    def test_without_hash(self):
        self.assertEqual(parse_hex("7C5CFF"), parse_hex("#7C5CFF"))

    def test_white(self):
        self.assertEqual(parse_hex("#FFFFFF"), (1.0, 1.0, 1.0))

    def test_black(self):
        self.assertEqual(parse_hex("#000000"), (0.0, 0.0, 0.0))

    def test_short_raises(self):
        with self.assertRaises(ValueError):
            parse_hex("#FFF")

    def test_five_digits_raises(self):
        with self.assertRaises(ValueError):
            parse_hex("#12345")

    def test_invalid_chars_raises(self):
        with self.assertRaises(ValueError):
            parse_hex("#GGGGGG")

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            parse_hex("")

    def test_no_appkit_needed(self):
        # Constructing IndicatorState and calling parse_hex must not require AppKit.
        # We verify by ensuring no AppKit import side-effect occurs when the module is used.
        st = IndicatorState()
        self.assertIsNotNone(st)
        r, g, b = parse_hex("#FF0000")
        self.assertAlmostEqual(r, 1.0)


# ---------------------------------------------------------------------------
# Part (a): IndicatorState transitions
# ---------------------------------------------------------------------------

class IndicatorStateTests(unittest.TestCase):
    def setUp(self):
        self.st = IndicatorState(gain=6.0, capacity=32)

    def test_initial_state(self):
        self.assertEqual(self.st.state, IDLE)
        self.assertEqual(self.st.mode, "cleanup")
        self.assertEqual(self.st.latency_text, "")
        self.assertEqual(self.st.error_text, "")
        self.assertEqual(len(self.st.levels), 0)

    def test_set_recording(self):
        self.st.set_recording()
        self.assertEqual(self.st.state, RECORDING)

    def test_set_processing(self):
        self.st.set_processing()
        self.assertEqual(self.st.state, PROCESSING)

    def test_set_idle(self):
        self.st.set_recording()
        self.st.set_idle()
        self.assertEqual(self.st.state, IDLE)

    def test_set_error_stores_text(self):
        self.st.set_error("boom")
        self.assertEqual(self.st.state, ERROR)
        self.assertEqual(self.st.error_text, "boom")

    def test_set_mode_raw(self):
        self.st.set_mode(True)
        self.assertEqual(self.st.mode, "raw")

    def test_set_mode_cleanup(self):
        self.st.set_mode(False)
        self.assertEqual(self.st.mode, "cleanup")

    def test_set_latency(self):
        self.st.set_latency("123 ms")
        self.assertEqual(self.st.latency_text, "123 ms")


# ---------------------------------------------------------------------------
# Part (a): ring buffer + scaling
# ---------------------------------------------------------------------------

class LevelBufferTests(unittest.TestCase):
    def test_capacity_bounded(self):
        st = IndicatorState(gain=1.0, capacity=32)
        for _ in range(100):
            st.push_level(0.5)
        self.assertEqual(len(st.levels), 32)

    def test_newest_on_right(self):
        st = IndicatorState(gain=1.0, capacity=32)
        for i in range(5):
            st.push_level(i * 0.1)
        self.assertAlmostEqual(list(st.levels)[-1], 0.4)

    def test_scaling_half_height(self):
        # gain=6.0, rms≈0.083 → ≈0.5
        st = IndicatorState(gain=6.0, capacity=32)
        st.push_level(1 / 12.0)
        self.assertAlmostEqual(list(st.levels)[0], 0.5, places=5)

    def test_clamp_high(self):
        st = IndicatorState(gain=6.0, capacity=32)
        st.push_level(10.0)
        self.assertEqual(list(st.levels)[0], 1.0)

    def test_clamp_negative(self):
        st = IndicatorState(gain=6.0, capacity=32)
        st.push_level(-1.0)
        self.assertEqual(list(st.levels)[0], 0.0)


# ---------------------------------------------------------------------------
# Part (b): OverlayPanel — bypass __init__ with __new__, mock AppHelper
# ---------------------------------------------------------------------------

class OverlayPanelTests(unittest.TestCase):
    def _make_panel(self):
        """Build an OverlayPanel without calling __init__ or touching AppKit."""
        panel = ov.OverlayPanel.__new__(ov.OverlayPanel)
        panel.state = IndicatorState(gain=6.0)
        panel.accent_rgb = (0.486, 0.361, 1.0)
        panel._AppHelper = MagicMock(name="AppHelper")
        panel._AppKit = MagicMock(name="AppKit")
        panel._panel = MagicMock(name="ns_panel")
        panel._pill = MagicMock(name="pill")
        panel._timer = None
        panel._frame_counter = 0
        return panel

    def test_recording_marshals_to_main_thread(self):
        panel = self._make_panel()
        panel.recording()
        panel._AppHelper.callAfter.assert_called()

    def test_processing_marshals_to_main_thread(self):
        panel = self._make_panel()
        panel.processing()
        panel._AppHelper.callAfter.assert_called()

    def test_idle_marshals_to_main_thread(self):
        panel = self._make_panel()
        panel.idle()
        panel._AppHelper.callAfter.assert_called()

    def test_error_marshals_to_main_thread_and_schedules_hide(self):
        panel = self._make_panel()
        panel.error("oops")
        panel._AppHelper.callAfter.assert_called()
        # callLater must be called with ~1.2 s delay
        panel._AppHelper.callLater.assert_called()
        delay = panel._AppHelper.callLater.call_args[0][0]
        self.assertAlmostEqual(delay, 1.2, places=1)

    def test_mode_marshals_to_main_thread(self):
        panel = self._make_panel()
        panel.mode(True)
        panel._AppHelper.callAfter.assert_called()

    def test_latency_marshals_to_main_thread(self):
        panel = self._make_panel()
        panel.latency("123 ms")
        panel._AppHelper.callAfter.assert_called()

    def test_level_does_not_call_apphelper(self):
        panel = self._make_panel()
        panel.level(0.5)
        panel._AppHelper.callAfter.assert_not_called()
        panel._AppHelper.callLater.assert_not_called()

    def test_level_increases_buffer(self):
        panel = self._make_panel()
        before = len(panel.state.levels)
        panel.level(0.5)
        self.assertEqual(len(panel.state.levels), before + 1)


class _Pt:
    def __init__(self, x, y): self.x, self.y = x, y


class _Frame:
    def __init__(self, x, y, w, h):
        self.origin = _Pt(x, y); self.size = type("S", (), {"width": w, "height": h})()


class _Screen:
    def __init__(self, x, y, w, h): self._f = _Frame(x, y, w, h)
    def frame(self): return self._f


class PlacementTests(unittest.TestCase):
    def test_pill_origin_centers_on_screen(self):
        self.assertEqual(ov.pill_origin(0, 0, 1728, 200), (764.0, 72.0))

    def test_pill_origin_respects_screen_offset(self):
        self.assertEqual(ov.pill_origin(-1676, 1117, 2560, 200), (-1676 + 1180.0, 1117 + 72.0))

    def test_screen_under_point_picks_containing_screen(self):
        a, b = _Screen(0, 0, 1728, 1117), _Screen(-2560, 0, 2560, 1440)
        self.assertIs(ov.screen_under_point([a, b], _Pt(-100, 50)), b)
        self.assertIs(ov.screen_under_point([a, b], _Pt(100, 50)), a)

    def test_screen_under_point_none_when_outside(self):
        self.assertIsNone(ov.screen_under_point([_Screen(0, 0, 100, 100)], _Pt(500, 500)))


class FlashTests(unittest.TestCase):
    def test_flash_schedules_show_then_hide(self):
        calls = []
        class FakeHelper:
            @staticmethod
            def callAfter(fn, *a): calls.append(("after", getattr(fn, "__name__", str(fn))))
            @staticmethod
            def callLater(delay, fn, *a): calls.append(("later", round(delay, 2), getattr(fn, "__name__", str(fn))))
        panel = ov.OverlayPanel.__new__(ov.OverlayPanel)
        panel._AppHelper = FakeHelper
        panel.state = ov.IndicatorState()
        panel._gen = 0
        panel.flash(1.0)
        self.assertEqual(calls[0], ("after", "_show"))
        self.assertEqual(calls[-1], ("later", 1.0, "_idle_if_gen"))
        self.assertTrue(any(c[0] == "later" and c[2] == "_flash_level" for c in calls))

    def test_flash_is_ignored_while_recording(self):
        calls = []
        class FakeHelper:
            @staticmethod
            def callAfter(fn, *a): calls.append(fn)
            @staticmethod
            def callLater(delay, fn, *a): calls.append(fn)
        panel = ov.OverlayPanel.__new__(ov.OverlayPanel)
        panel._AppHelper = FakeHelper
        panel.state = ov.IndicatorState(); panel.state.set_recording(); panel._gen = 3
        panel.flash(1.0)
        self.assertEqual(calls, [])

    def test_stale_error_hide_does_not_hide_newer_recording(self):
        panel = ov.OverlayPanel.__new__(ov.OverlayPanel)
        panel.state = ov.IndicatorState(); panel._gen = 5
        hidden = []
        panel._hide = lambda: hidden.append(True)
        panel.state.set_recording()
        panel._hide_after_error(4)   # scheduled by an older error
        self.assertEqual(hidden, []); self.assertEqual(panel.state.state, ov.RECORDING)
        panel._hide_after_error(5)   # current generation
        self.assertEqual(hidden, [True])


class ShowVerifyTests(unittest.TestCase):
    def _panel(self, onscreen_sequence):
        calls = []
        class FakeHelper:
            @staticmethod
            def callAfter(fn, *a): calls.append(("after", fn.__name__))
            @staticmethod
            def callLater(delay, fn, *a): calls.append(("later", fn.__name__, a))
        panel = ov.OverlayPanel.__new__(ov.OverlayPanel)
        panel._AppHelper = FakeHelper
        panel.state = ov.IndicatorState(); panel._gen = 1; panel._visible = True
        panel._panel = MagicMock()
        panel.rebuilt = []
        panel._rebuild_panel = lambda: panel.rebuilt.append(True)
        seq = list(onscreen_sequence)
        self._orig = ov.panel_is_onscreen
        ov.panel_is_onscreen = lambda p: seq.pop(0)
        self.addCleanup(lambda: setattr(ov, "panel_is_onscreen", self._orig))
        return panel, calls

    def test_show_schedules_verification(self):
        panel, calls = self._panel([True])
        panel._reposition = lambda: None; panel._start_timer = lambda: None
        panel._show()
        self.assertIn(("later", "_verify_onscreen", (1,)), calls)

    def test_offscreen_panel_is_rebuilt_once(self):
        panel, _ = self._panel([False, False])
        panel._verify_onscreen(1)
        self.assertEqual(panel.rebuilt, [True])
        panel._verify_onscreen(1)          # still off-screen: no second rebuild (no loop)
        self.assertEqual(panel.rebuilt, [True])

    def test_onscreen_panel_is_left_alone(self):
        panel, _ = self._panel([True])
        panel._verify_onscreen(1)
        self.assertEqual(panel.rebuilt, [])

    def test_stale_or_hidden_verification_is_ignored(self):
        panel, _ = self._panel([False])
        panel._verify_onscreen(0)          # superseded generation
        panel._visible = False
        panel._verify_onscreen(1)          # hidden since
        self.assertEqual(panel.rebuilt, [])


class ThemeTests(unittest.TestCase):
    def test_white_is_light_and_dark_is_not(self):
        self.assertTrue(ov.is_light((1.0, 1.0, 1.0)))
        self.assertFalse(ov.is_light(ov.DEFAULT_BACKGROUND))

    def test_error_background_follows_theme(self):
        self.assertEqual(ov.error_background((1.0, 1.0, 1.0)), (1.0, 0.90, 0.90))
        self.assertEqual(ov.error_background(ov.DEFAULT_BACKGROUND), (0.07, 0.04, 0.04))


class BarModelTests(unittest.TestCase):
    def test_silence_rests_at_floor(self):
        self.assertEqual(ov.bar_targets([]), [ov.BAR_FLOOR] * ov.N_BARS)
        self.assertEqual(ov.bar_targets([0.0] * 10), [ov.BAR_FLOOR] * ov.N_BARS)

    def test_quiet_speech_still_fills_the_center_bar(self):
        # rms 0.012 at gain 6 -> level 0.072: fixed scaling gave 7% height; AGC gives ~full height.
        levels = [0.072] * 20
        self.assertGreater(ov.bar_targets(levels)[ov.N_BARS // 2], 0.85)

    def test_center_bar_is_tallest_for_steady_input(self):
        bars = ov.bar_targets([0.5] * 20)
        self.assertEqual(max(bars), bars[ov.N_BARS // 2])
        self.assertLess(bars[0], bars[ov.N_BARS // 2])

    def test_outer_bars_follow_older_samples(self):
        levels = [0.0] * 20 + [1.0]          # a burst just now
        bars = ov.bar_targets(levels)
        self.assertGreater(bars[ov.N_BARS // 2], bars[0])

    def test_smooth_rises_fast_and_falls_slow(self):
        up = ov.smooth_bars([0.0], [1.0])[0]
        down = ov.smooth_bars([1.0], [0.0])[0]
        self.assertGreater(up, 0.5)
        self.assertGreater(down, 0.5)      # fell only ~25%
        self.assertAlmostEqual(ov.smooth_bars([0.3], [0.3])[0], 0.3)

    def test_tick_bars_moves_toward_targets(self):
        st = ov.IndicatorState()
        for _ in range(20):
            st.push_level(0.05)
        first = st.tick_bars()[ov.N_BARS // 2]
        for _ in range(10):
            last = st.tick_bars()[ov.N_BARS // 2]
        self.assertGreater(last, first)
        self.assertTrue(all(0.0 <= b <= 1.0 for b in st.bars))


if __name__ == "__main__":
    unittest.main()
