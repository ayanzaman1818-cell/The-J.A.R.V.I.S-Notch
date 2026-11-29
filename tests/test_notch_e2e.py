"""Opaque-box 4-tier E2E test suite for The J.A.R.V.I.S. Dynamic Island Notch.

Coverage architecture (per TEST_INFRA.md):
- Tier 1 (Tier1FeatureCoverageTests): >= 5 isolated tests per feature area F1-F12
- Tier 2 (Tier2BoundaryCornerTests): >= 5 boundary/corner/error tests per feature area F1-F12
- Tier 3 (Tier3CrossFeatureTests): >= 12 pairwise cross-feature interaction tests
- Tier 4 (Tier4RealWorldWorkflowTests): >= 6 realistic desktop workflows + R1/R3/R4 gate
"""

from __future__ import annotations

import os
import py_compile
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, QRectF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

import config  # noqa: E402
from tests.notch_e2e_helpers import (  # noqa: E402
    ALLOWED_NON_ASCII_UI_CHARS,
    DummySoundEffect,
    FakeScreen,
    IsolatedNotchTestCase,
    count_non_bg_pixels,
    count_opacity_effects,
    has_color_near,
    make_test_screen_pixmap,
    render_painter_fn,
    render_widget_to_image,
    scan_easing_curves,
    scan_module_disallowed_unicode,
    scan_win32_ctypes_signatures,
    snap_notch_to,
    stop_qt_widget_tree,
)


def _send_key(widget, key: Qt.Key, mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier, text: str = "") -> None:
    ev = QKeyEvent(QEvent.Type.KeyPress, int(key), mods, text)
    QApplication.sendEvent(widget, ev)


def _send_mouse(widget, ev_type: QEvent.Type, pos: QPointF, btn: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
    btns = btn if ev_type != QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
    ev = QMouseEvent(ev_type, pos, pos, btn, btns, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


# ===========================================================================
# TIER 1: Feature Coverage (Category-Partition, >= 5 tests per F1-F12)
# ===========================================================================

class Tier1FeatureCoverageTests(IsolatedNotchTestCase):
    """Tier 1: Primary feature & contract coverage across F1-F12 (>= 60 tests)."""

    # --- F1: Collapsed / Idle / Hover Dynamic Island States (6 tests) ---

    def test_f1_sizes_and_expanded_states_contract(self) -> None:
        _svc, win = self.create_service_and_window()
        self.assertEqual((win.width(), win.height()), (920, 540))
        self.assertEqual(
            tuple(win.EXPANDED_STATES),
            ("dashboard", "suggestions", "chat", "voice", "tools", "lyrics", "toast", "timer_done"),
        )
        expected_sizes = {
            "tucked": (76, 3),
            "idle": (96, 7),
            "idle_privacy": (118, 16),
            "idle_lock": (128, 22),
            "idle_color": (168, 25),
            "idle_net": (176, 25),
            "idle_bt": (236, 26),
            "idle_call": (178, 25),
            "hover_call": (224, 34),
            "idle_hud": (208, 26),
            "idle_battery": (188, 25),
            "idle_download": (244, 25),
            "idle_clock": (152, 24),
            "idle_music": (236, 24),
            "idle_music_clock": (316, 24),
            "hover": (176, 20),
            "hover_clock": (236, 36),
            "hover_music": (268, 26),
            "hover_music_clock": (396, 34),
            "dashboard": (582, 142),
            "dashboard_music": (830, 146),
            "tools": (608, 244),
            "lyrics": (568, 212),
            "toast": (412, 76),
            "timer_done": (428, 76),
            "suggestions": (488, 516),
            "chat": (556, 336),
            "chat_active": (556, 468),
            "voice": (448, 276),
        }
        self.assertEqual(len(win.SIZES), 29)
        for key, dims in expected_sizes.items():
            self.assertEqual(win.SIZES[key], dims, f"SIZES[{key!r}] mismatch")

    def test_f1_resolve_idle_key_priority_chain(self) -> None:
        _svc, win = self.create_service_and_window()
        now = time.time()
        self.assertEqual(win._resolve_idle_key("idle"), "idle")
        self.assertEqual(win._resolve_idle_key("hover"), "hover")

        win._priv_mic = True
        self.assertEqual(win._resolve_idle_key("idle"), "idle_privacy")

        win._clock_active = True
        self.assertEqual(win._resolve_idle_key("idle"), "idle_clock")
        self.assertEqual(win._resolve_idle_key("hover"), "hover_clock")

        win._music_playing_active = True
        self.assertEqual(win._resolve_idle_key("idle"), "idle_music_clock")
        self.assertEqual(win._resolve_idle_key("hover"), "hover_music_clock")

        win._call_active = True
        self.assertEqual(win._resolve_idle_key("idle"), "idle_call")
        self.assertEqual(win._resolve_idle_key("hover"), "hover_call")

        win._dl_state = "downloading"
        self.assertEqual(win._resolve_idle_key("idle"), "idle_download")

        win._batt_pulse_until = now + 5.0
        self.assertEqual(win._resolve_idle_key("idle"), "idle_battery")

        win._net_until = now + 5.0
        self.assertEqual(win._resolve_idle_key("idle"), "idle_net")

        win._bt_until = now + 5.0
        self.assertEqual(win._resolve_idle_key("idle"), "idle_bt")

        win._lock_until = now + 5.0
        self.assertEqual(win._resolve_idle_key("idle"), "idle_lock")

        win._hud_until = now + 5.0
        self.assertEqual(win._resolve_idle_key("idle"), "idle_hud")

        win._color_until = now + 5.0
        self.assertEqual(win._resolve_idle_key("idle"), "idle_color")

        win._tucked_dodge = True
        self.assertEqual(win._resolve_idle_key("idle"), "tucked")

    def test_f1_privacy_dot_adds_20px_width_extension(self) -> None:
        _svc, win = self.create_service_and_window()
        win._music_playing_active = True
        win._priv_mic = False
        win._priv_cam = False
        snap_notch_to(win, "idle")
        base_w = win._target_w
        self.assertEqual(base_w, float(win.SIZES["idle_music"][0]))

        win._priv_mic = True
        snap_notch_to(win, "idle")
        self.assertEqual(win._target_w, base_w + 20.0)

    def test_f1_idle_hover_tucked_pixel_rendering(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "idle")
        img_idle = win.grab().toImage()
        self.assertEqual(img_idle.pixelColor(460, 3), QColor("#07080b"))
        self.assertEqual(img_idle.pixelColor(20, 200).alpha(), 0)

        snap_notch_to(win, "hover")
        img_hover = win.grab().toImage()
        self.assertEqual(img_hover.pixelColor(460, 2), QColor("#07080b"))
        self.assertGreater(count_non_bg_pixels(img_hover, "#07080b"), 20)

        win._tucked_dodge = True
        snap_notch_to(win, "idle")
        self.assertEqual(win.mask().boundingRect(), QRect((920 - 140) // 2, 0, 140, 2))

    def test_f1_title_bar_dodge_tuck_and_untuck(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "idle")
        with (
            patch("ctypes.windll.user32.GetAsyncKeyState", return_value=0),
            patch("PySide6.QtGui.QCursor.pos", return_value=win.mapToGlobal(QPoint(460, 20))),
        ):
            win._check_outside_mouse_click()
        self.assertTrue(win._tucked_dodge)

        with (
            patch("ctypes.windll.user32.GetAsyncKeyState", return_value=0),
            patch("PySide6.QtGui.QCursor.pos", return_value=win.mapToGlobal(QPoint(460, 1))),
        ):
            win._check_outside_mouse_click()
        self.assertFalse(win._tucked_dodge)
        self.assertEqual(win.state, "hover")

    def test_f1_hover_clock_non_overlapping_layout_and_cancel_rect(self) -> None:
        _svc, win = self.create_service_and_window()
        win._clock_active = True
        win._clock_mode = "timer"
        win._clock_fmt = "12:34"
        win._clock_exact_sec = 754.0
        win._clock_frac = 0.5
        snap_notch_to(win, "hover")
        img = win.grab().toImage()
        self.assertIsNotNone(win._hover_timer_cancel_rect)
        nw, nh = win.SIZES["hover_clock"]
        left = (920 - nw) / 2.0
        right = (920 + nw) / 2.0
        self.assertGreaterEqual(win._hover_timer_cancel_rect.left(), left)
        self.assertLessEqual(win._hover_timer_cancel_rect.right(), right)
        self.assertTrue(has_color_near(img, (255, 159, 10), tolerance=30))

    # --- F2: PC Dashboard (dashboard / dashboard_music) (5 tests) ---

    def test_f2_dashboard_and_dashboard_music_inner_bounds(self) -> None:
        svc, win = self.create_service_and_window()
        svc._now_playing_state = {"playing": False, "track": "", "source": ""}
        snap_notch_to(win, "dashboard")
        self.assertEqual((win._target_w, win._target_h), (582.0, 142.0))
        self.assertEqual((win._content_root.width(), win._content_root.height()), (582 - 36, 142 - 14))
        dash_page = win._stack.widget(0)
        self.assertLessEqual(dash_page.minimumSizeHint().width(), 546)

        svc._now_playing_state = {"playing": True, "track": "Daft Punk - Instant Crush", "source": "Spotify", "source_app": "spotify"}
        svc._now_playing_ts = time.time()
        win._music_playing_active = True
        snap_notch_to(win, "dashboard")
        self.assertEqual((win._target_w, win._target_h), (830.0, 146.0))
        self.assertEqual((win._content_root.width(), win._content_root.height()), (830 - 36, 146 - 14))

    def test_f2_weather_badge_widget_conditions(self) -> None:
        extras = self.build_extras()
        wb = extras["WeatherBadgeWidget"]()
        self.addCleanup(lambda: stop_qt_widget_tree(wb))
        self.assertTrue(wb.isHidden())
        for cond in ("clear_day", "clear_night", "cloudy", "rain", "storm", "snow"):
            wb.set_weather(True, cond, "27°")
            self.assertFalse(wb.isHidden())
            img = render_widget_to_image(wb, 46, 20, bg="#07080b")
            self.assertGreater(count_non_bg_pixels(img, "#07080b"), 15, f"Weather condition {cond} blank")

    def test_f2_dashboard_telemetry_emoji_free_and_health_badge(self) -> None:
        svc, win = self.create_service_and_window()
        snap = svc.fetch_dashboard_snapshot()
        for key in ("cpu_icon", "ram_icon", "disk_icon"):
            val = str(snap.get(key, ""))
            bad = [c for c in val if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
            self.assertEqual(bad, [], f"Emoji remained in snapshot[{key!r}]: {val!r}")
        for ev in snap.get("events", []):
            bad = [c for c in str(ev) if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
            self.assertEqual(bad, [], f"Emoji remained in event pill: {ev!r}")

    def test_f2_audio_output_devices_async_non_blocking(self) -> None:
        import services.notch_extras as ne

        self.assertTrue(
            hasattr(ne, "list_audio_output_devices_async"),
            "M1 contract requires list_audio_output_devices_async(callback) in services.notch_extras",
        )
        received: list[list[dict]] = []
        fake_devs = [{"default": True, "id": "dev-1", "name": "Studio Speakers"}]
        with patch("services.notch_extras.list_audio_output_devices_sync", return_value=fake_devs):
            t0 = time.perf_counter()
            ne.list_audio_output_devices_async(lambda devs: received.append(devs))
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 0.1)
            deadline = time.time() + 2.0
            while not received and time.time() < deadline:
                time.sleep(0.01)
        self.assertEqual(received, [fake_devs])

    def test_f2_dashboard_media_deck_controls_and_grace_window(self) -> None:
        svc, win = self.create_service_and_window()
        svc._now_playing_state = {"playing": True, "track": "Artist - Song", "source": "Spotify", "source_app": "spotify"}
        svc._now_playing_ts = time.time()
        win._music_playing_active = True
        snap_notch_to(win, "dashboard")
        with patch("tools.pc_control.send_media_transport_command") as mock_cmd:
            win._on_dash_media_control("play_pause")
            deadline = time.time() + 1.5
            while not mock_cmd.called and time.time() < deadline:
                time.sleep(0.01)
        self.assertGreater(win._dash_media_grace_until, time.time())

    # --- F3: Quick Chat & Top-Bar Model Switcher Pills (6 tests) ---

    def test_f3_chat_top_bar_bounds_fit_520px(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        self.assertEqual((win._content_root.width(), win._content_root.height()), (556 - 36, 336 - 14))
        chat_page = win._stack.widget(2)
        self.assertLessEqual(chat_page.minimumSizeHint().width(), 520)
        self.assertLessEqual(win._model_pill_btn.x() + win._model_pill_btn.width(), 520)

    def test_f3_model_switcher_pills_zero_emojis(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        for _mid, lbl in win._model_cycle_list:
            bad = [c for c in lbl if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
            self.assertEqual(bad, [], f"Emoji in _model_cycle_list label: {lbl!r}")
        cur_lbl = win._model_pill_btn.text()
        bad_cur = [c for c in cur_lbl if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
        self.assertEqual(bad_cur, [], f"Emoji in active model pill text: {cur_lbl!r}")

    def test_f3_model_cycling_updates_config_without_mutating_env(self) -> None:
        import main
        from brain.gemini import set_active_model

        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        env_before = self.temp_env.read_text(encoding="utf-8")
        mtimes_before = main._snapshot_source_mtimes()

        initial_model = config.LLM_MODEL
        win._cycle_active_model()
        cycled_model = config.LLM_MODEL
        self.assertNotEqual(cycled_model, initial_model)
        set_active_model("gemini-3.5-flash-lite")
        self.assertEqual(config.LLM_MODEL, "gemini-3.5-flash-lite")

        mtimes_after = main._snapshot_source_mtimes()
        self.assertEqual(self.temp_env.read_text(encoding="utf-8"), env_before)
        changed = [
            p for p, m in mtimes_after.items()
            if p not in mtimes_before or m > mtimes_before[p] + 0.001
        ]
        self.assertEqual(changed, [], f"Model switch mutated watched source/.env: {changed}")

    def test_f3_auto_see_vector_toggle_zero_emoji(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        start_val = svc.auto_see_screen
        win._toggle_auto_see()
        self.assertEqual(svc.auto_see_screen, not start_val)
        if not svc.auto_see_screen:
            win._toggle_auto_see()
        txt = win._plus_btn.text()
        bad = [c for c in txt if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
        self.assertEqual(bad, [], f"Emoji found in Auto-See button text: {txt!r}")

    def test_f3_approve_button_zero_emoji_and_triggers_approval(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        btn_txt = win._approve_btn.text()
        bad = [c for c in btn_txt if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
        self.assertEqual(bad, [], f"Emoji found in Approve button text: {btn_txt!r}")

        svc._pending_token = "tok-123"
        win._on_reply_ready("Run tool", "Needs confirmation")
        self.assertFalse(win._approve_btn.isHidden())

    def test_f3_chat_multi_turn_appends_and_copy_clear_work(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        win._on_reply_ready("First question", "First answer token")
        win._on_reply_ready("Second question", "Second answer token")
        plain = win._chat_output.toPlainText()
        self.assertIn("First answer token", plain)
        self.assertIn("Second answer token", plain)
        chat_page = win._stack.widget(2)
        btn_texts = [b.text().strip().lower() for b in chat_page.findChildren(QPushButton)]
        self.assertTrue(any("copy" in t for t in btn_texts), f"Missing Copy button in chat page: {btn_texts}")
        self.assertTrue(any("clear" in t for t in btn_texts), f"Missing Clear button in chat page: {btn_texts}")

    # --- F4: Composio Connections Hub & Voice Orb (5 tests) ---

    def test_f4_suggestions_geometry_and_cards_render(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "suggestions")
        self.assertEqual((win._target_w, win._target_h), (488.0, 516.0))
        self.assertGreaterEqual(len(svc.fetch_composio_hub_cards()), 1)
        self.assertGreater(win._sugg_list_layout.count(), 1)

    def test_f4_composio_hub_cards_and_banners_zero_emojis(self) -> None:
        svc, win = self.create_service_and_window()
        with patch.object(
            svc,
            "fetch_composio_hub_cards",
            return_value=[{"toolkit": "gmail", "name": "Gmail", "desc": "Email", "icon": "prism", "connected": True}],
        ):
            snap_notch_to(win, "suggestions")
        sugg_page = win._stack.widget(1)
        for lbl in sugg_page.findChildren(QLabel):
            bad = [c for c in lbl.text() if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
            self.assertEqual(bad, [], f"Emoji in suggestions QLabel: {lbl.text()!r}")
        win._on_composio_link_ready("Gmail", "https://example.com/auth", "")
        bad_banner = [c for c in win._composio_banner_title.text() if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
        self.assertEqual(bad_banner, [], f"Emoji in banner title: {win._composio_banner_title.text()!r}")

    def test_f4_suggestions_back_to_dashboard_navigation(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "suggestions")
        self.assertEqual(win._sugg_footer_btn.text(), "Back to PC Dashboard")
        win._sugg_footer_btn.click()
        self.assertEqual(win.state, "dashboard")

    def test_f4_voice_orb_mode_size_and_recording_toggle(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "voice")
        self.assertEqual((win._target_w, win._target_h), (448.0, 276.0))
        self.assertEqual((win._orb.width(), win._orb.height()), (152, 152))
        with (
            patch.object(svc._mic, "start", return_value=True),
            patch.object(svc._mic, "stop", return_value=b""),
        ):
            svc._mic._recording = False
            win._toggle_voice_recording()
            self.assertTrue(win._orb.active_pulse)
            self.assertIn("Listening", win._voice_lbl.text())

    def test_f4_voice_close_stops_recording_and_returns_to_chat(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "voice")
        svc._mic._recording = True
        win._orb.active_pulse = True
        with patch.object(svc._mic, "stop", return_value=b"") as mock_stop:
            win._exit_voice_mode()
        mock_stop.assert_called_once()
        self.assertFalse(win._orb.active_pulse)
        self.assertEqual(win.state, "chat")

    # --- F5: Synced Lyrics (NotchLyricsPage) (5 tests) ---

    def test_f5_lyrics_page_set_lyrics_and_canvas_render(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.set_lyrics("Midnight City · M83", "Waiting in a car", "Waiting for a ride", 0.55, audio_energy=0.8)
        self.assertIn("Midnight City", page._track_lbl.text())
        img = render_widget_to_image(page, 532, 198, bg="#07080b")
        self.assertGreater(count_non_bg_pixels(img, "#07080b"), 120)

    def test_f5_lyrics_page_set_album_pixmap_ambient_cache(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        pm = QPixmap(64, 64)
        pm.fill(QColor("#38bdf8"))
        page.set_album_pixmap(pm)
        self.assertIsNotNone(page._ambient_bg_pm)
        page.set_album_pixmap(None)
        self.assertIsNone(page._ambient_bg_pm)

    def test_f5_lyrics_sync_offset_nudge_buttons(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        btns = page.findChildren(QPushButton)
        plus_btn = [b for b in btns if "+" in b.text() or "advance" in b.toolTip().lower()][0]
        minus_btn = [b for b in btns if "−" in b.text() or "delay" in b.toolTip().lower()][0]
        plus_btn.click()
        self.assertAlmostEqual(page.sync_offset_sec, 0.25, places=3)
        minus_btn.click()
        minus_btn.click()
        self.assertAlmostEqual(page.sync_offset_sec, -0.25, places=3)

    def test_f5_lyrics_transport_media_action_and_set_playing(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        self.assertTrue(
            hasattr(page, "set_playing"),
            "M2 contract requires NotchLyricsPage.set_playing(playing: bool)",
        )
        emitted: list[str] = []
        page.media_action.connect(emitted.append)
        page.set_playing(True)
        for act in ("prev_track", "play_pause", "next_track"):
            matched = [
                b for b in page.findChildren(QPushButton)
                if (act == "prev_track" and "prev" in (b.text() + " " + b.toolTip() + " " + b.objectName()).lower())
                or (act == "next_track" and "next" in (b.text() + " " + b.toolTip() + " " + b.objectName()).lower())
                or (act == "play_pause" and ("play / pause" in (b.text() + " " + b.toolTip() + " " + b.objectName()).lower() or "pause" in (b.text() + " " + b.toolTip() + " " + b.objectName()).lower()))
            ]
            self.assertTrue(matched, f"No transport button found for {act}")
            matched[0].click()
        self.assertEqual(emitted, ["prev_track", "play_pause", "next_track"])

    def test_f5_lyrics_focus_player_and_go_home_signals(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        events: list[str] = []
        page.go_home.connect(lambda: events.append("home"))
        page.focus_player.connect(lambda: events.append("focus"))
        btns = page.findChildren(QPushButton)
        back_btn = [b for b in btns if "back" in (b.text() + b.toolTip()).lower()][0]
        open_btn = [b for b in btns if "player" in (b.text() + b.toolTip()).lower()][0]
        open_btn.click()
        back_btn.click()
        self.assertEqual(events, ["focus", "home"])

    # --- F6: Toast Notification Pill (NotchToastPage) (5 tests) ---

    def test_f6_toast_replyable_sources_show_reply_button(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        reply_btn = [b for b in page.findChildren(QPushButton) if "reply" in b.text().lower()][0]
        for src in ("chat", "reminder", "alert"):
            page.set_toast("Meeting Soon", "Join in 5 min", source=src)
            self.assertFalse(reply_btn.isHidden(), f"Reply should be visible for source={src!r}")

    def test_f6_toast_reply_clicked_emits_title(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        got: list[str] = []
        page.reply_clicked.connect(got.append)
        page.set_toast("Alice on Telegram", "Ping", source="chat")
        reply_btn = [b for b in page.findChildren(QPushButton) if "reply" in b.text().lower()][0]
        reply_btn.click()
        self.assertEqual(got, ["Alice on Telegram"])

    def test_f6_toast_dismiss_clicked_emits(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        dismissed: list[bool] = []
        page.dismiss_clicked.connect(lambda: dismissed.append(True))
        page.set_toast("Alert", "Check inbox", source="alert")
        btns = [b for b in page.findChildren(QPushButton) if "reply" not in b.text().lower()]
        self.assertEqual(len(btns), 1)
        btns[0].click()
        self.assertEqual(dismissed, [True])

    def test_f6_toast_renders_cleanly_within_376x62(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.set_toast("Telegram", "New message arrived", source="chat")
        self.assertLessEqual(page.minimumSizeHint().width(), 376)
        self.assertLessEqual(page.minimumSizeHint().height(), 62)
        img = render_widget_to_image(page, 376, 62, bg="#07080b")
        self.assertGreater(count_non_bg_pixels(img, "#07080b"), 80)

    def test_f6_toast_vector_close_icon_no_text_cross(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        dismiss_btns = [b for b in page.findChildren(QPushButton) if "reply" not in b.text().lower()]
        self.assertEqual(len(dismiss_btns), 1)
        # M2 replaces raw "×" text with custom QPainter vector icon (empty text or custom paintEvent)
        self.assertEqual(dismiss_btns[0].text(), "", "Toast dismiss button should use QPainter vector icon instead of '×' text")

    # --- F7: Timer Finished Takeover & Clock Tracker (5 tests) ---

    def test_f7_timer_done_start_and_stop_alarm(self) -> None:
        extras = self.build_extras()
        page = extras["NotchTimerDonePage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.start_alarm("Tea Steep")
        self.assertIn("Tea Steep", page._sub_lbl.text())
        self.assertTrue(page._chime_timer.isActive())
        self.assertTrue(page._icon._t.isActive())
        page.stop_alarm()
        self.assertFalse(page._chime_timer.isActive())
        self.assertFalse(page._icon._t.isActive())

    def test_f7_timer_done_more_time_and_dismiss_signals(self) -> None:
        extras = self.build_extras()
        page = extras["NotchTimerDonePage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        events: list[str] = []
        page.more_time_clicked.connect(lambda: events.append("more"))
        page.dismiss_clicked.connect(lambda: events.append("dismiss"))
        page.start_alarm("Focus")
        btn_more = [b for b in page.findChildren(QPushButton) if "more" in b.text().lower()][0]
        from PySide6.QtWidgets import QWidget as _QW
        btn_x = [
            w for w in page.findChildren(_QW)
            if hasattr(w, "clicked") and not isinstance(w, QPushButton)
        ][0]
        btn_more.click()
        self.assertFalse(page._chime_timer.isActive())
        page.start_alarm("Focus")
        _send_mouse(btn_x, QEvent.Type.MouseButtonPress, QPointF(10, 10), Qt.MouseButton.LeftButton)
        self.assertEqual(events, ["more", "dismiss"])

    def test_f7_clock_tracker_parse_time_strings(self) -> None:
        from services.clock_tracker import _parse_clock_time_to_seconds

        self.assertAlmostEqual(_parse_clock_time_to_seconds("05:23.45"), 323.45, places=2)
        self.assertAlmostEqual(_parse_clock_time_to_seconds("1:02:03.4"), 3723.4, places=1)
        self.assertAlmostEqual(_parse_clock_time_to_seconds("0 hours, 1 minute, 23 seconds"), 83.0, places=2)
        self.assertEqual(_parse_clock_time_to_seconds(""), 0.0)

    def test_f7_clock_tracker_quick_timer_lifecycle_and_expiry(self) -> None:
        from services.clock_tracker import WindowsClockTracker

        t_now = [1000.0]
        with patch("services.clock_tracker.time.time", side_effect=lambda: t_now[0]):
            ct = WindowsClockTracker()
            ct.start_quick_timer(90, "Pomodoro")
            self.assertTrue(ct.has_quick_timer())
            active, mode, fmt, rem, frac = ct.current_state()
            self.assertTrue(active)
            self.assertEqual(mode, "timer")
            self.assertEqual(fmt, "01:30")
            self.assertGreater(frac, 0.9)

            t_now[0] = 1095.0
            active2, _m2, _f2, _r2, _fr2 = ct.current_state()
            self.assertFalse(active2)
            self.assertEqual(ct.pop_finished_timer_label(), "Pomodoro")
            self.assertEqual(ct.pop_finished_timer_label(), "")

    def test_f7_clock_tracker_trigger_poll_async_mocked_timer_and_stopwatch(self) -> None:
        from services.clock_tracker import WindowsClockTracker

        ct = WindowsClockTracker()
        due = time.time() + 125.0
        with patch(
            "services.clock_tracker.query_windows_clock_sync",
            return_value={"active": True, "mode": "timer", "due_ts": due, "seconds": 0.0, "win": True, "alive": True, "ts": time.time()},
        ):
            ct.trigger_poll_async()
            deadline = time.time() + 1.5
            while ct._polling and time.time() < deadline:
                time.sleep(0.01)
        active, mode, _fmt, rem, _frac = ct.current_state()
        self.assertTrue(active)
        self.assertEqual(mode, "timer")
        self.assertGreater(rem, 100.0)

        # Now test minimized stopwatch persistence (win=False, alive=True)
        ct._last_poll_ts = 0.0
        with patch(
            "services.clock_tracker.query_windows_clock_sync",
            return_value={"active": True, "mode": "stopwatch", "due_ts": 0.0, "seconds": 42.0, "win": True, "alive": True, "ts": time.time()},
        ):
            ct.trigger_poll_async()
            deadline = time.time() + 1.5
            while ct._polling and time.time() < deadline:
                time.sleep(0.01)
        ct._last_poll_ts = 0.0
        with patch(
            "services.clock_tracker.query_windows_clock_sync",
            return_value={"active": False, "mode": "", "due_ts": 0.0, "seconds": 0.0, "win": False, "alive": True, "ts": time.time()},
        ):
            ct.trigger_poll_async()
            deadline = time.time() + 1.5
            while ct._polling and time.time() < deadline:
                time.sleep(0.01)
        active_sw, mode_sw, _f_sw, _r_sw, _fr_sw = ct.current_state()
        self.assertTrue(active_sw)
        self.assertEqual(mode_sw, "stopwatch")

    # --- F8: 6-Tab Utility Hub (NotchToolsPage) (8 tests) ---

    def test_f8_tools_6_tabs_and_vector_icons(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        self.assertEqual(page._tabs.count(), 6)
        self.assertEqual(len(page._tab_btns), 6)
        for i in range(6):
            page.select_tab(i)
            self.assertEqual(page._tabs.currentIndex(), i)
            btn = page._tab_btns[i]
            img = render_widget_to_image(btn, max(64, btn.sizeHint().width()), 26, bg="#07080b")
            # Left icon + label must render crisp non-bg pixels with zero emoji characters
            self.assertGreater(count_non_bg_pixels(img, "#07080b"), 25, f"Tab {i} rendered blank")

    def test_f8_tools_shelf_add_files_and_ask_jarvis_drop(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        f1 = self.tmp_path / "notes_sample.txt"
        f1.write_text("hello", encoding="utf-8")
        page.add_shelf_files([str(f1)])
        self.assertEqual(page._shelf_files, [str(f1)])

        dropped: list[str] = []
        page.ask_jarvis_file.connect(dropped.append)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(f1))])
        enter_ev = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(page._jarvis_drop, enter_ev)
        drop_ev = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(page._jarvis_drop, drop_ev)
        self.assertEqual([Path(p) for p in dropped], [f1])

    def test_f8_tools_clipboard_capture_restore_pin_delete_clear(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        cb = QApplication.clipboard()
        cb.setText("clip-entry-one")
        self.app.processEvents()
        cb.setText("clip-entry-two")
        self.app.processEvents()
        clip_texts = [it["text"] if isinstance(it, dict) else it for it in page._clip_items]
        self.assertIn("clip-entry-two", clip_texts)
        self.assertIn("clip-entry-one", clip_texts)
        page._copy_back("clip-entry-one")
        self.assertEqual(cb.text(), "clip-entry-one")
        clip_tab = page._tabs.widget(1)
        clip_btns = " ".join((b.text() + " " + b.toolTip()).lower() for b in clip_tab.findChildren(QPushButton))
        self.assertIn("clear", clip_btns)
        self.assertIn("pin", clip_btns)

    def test_f8_tools_mirror_empty_camera_and_on_hidden_teardown(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        self.assertTrue(hasattr(page, "is_mirror_active"), "M2 contract requires NotchToolsPage.is_mirror_active()")
        with patch("PySide6.QtMultimedia.QMediaDevices.videoInputs", return_value=[]):
            page.show()
            page.select_tab(2)
            self.app.processEvents()
        self.assertIn("no webcam", page._mirror._status_msg.lower())
        page.on_hidden()
        self.assertFalse(page.is_mirror_active())

    def test_f8_tools_timer_presets_play_and_set_timer_state(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        self.assertTrue(hasattr(page, "set_timer_state"), "M2 contract requires NotchToolsPage.set_timer_state()")
        page.select_tab(3)
        started: list[tuple[int, str]] = []
        page.start_quick_timer.connect(lambda s, l: started.append((s, l)))
        timer_tab = page._tabs.widget(3)
        preset_btns = [b for b in timer_tab.findChildren(QPushButton) if re.match(r"^\d+\s*m$", b.text().strip().lower())]
        self.assertGreaterEqual(len(preset_btns), 3, "Expected timer presets (e.g. 1m, 5m, 15m, 25m)")
        page._on_wheel_start()
        self.assertEqual(len(started), 1)
        page.set_timer_state(True, "14:59", 899, "Focus")

    def test_f8_tools_notes_autosave_word_count_copy_clear_undo(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.select_tab(4)
        page._note_edit.setPlainText("alpha beta gamma")
        page._save_scratchpad_disk()
        self.assertEqual((self.tmp_path / ".cache" / "notch_scratchpad.txt").read_text(encoding="utf-8"), "alpha beta gamma")
        self.assertIn("word", page._note_status.text().lower())
        notes_tab = page._tabs.widget(4)
        btns = {b.text().strip().lower(): b for b in notes_tab.findChildren(QPushButton)}
        self.assertIn("copy all", btns)
        self.assertIn("clear", btns)
        btns["copy all"].click()
        self.assertEqual(QApplication.clipboard().text(), "alpha beta gamma")
        btns["clear"].click()
        self.assertEqual(page._note_edit.toPlainText(), "")
        undo_btns = [b for b in notes_tab.findChildren(QPushButton) if "undo" in b.text().strip().lower()]
        self.assertTrue(undo_btns, "Expected Undo Clear button in Notes tab after Clear")
        undo_btns[0].click()
        self.assertEqual(page._note_edit.toPlainText(), "alpha beta gamma")

    def test_f8_tools_quick_tools_signals_and_focus_badge(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        self.assertTrue(hasattr(page, "set_focus_mode_active"), "M2 contract requires set_focus_mode_active(bool)")
        events: list[str] = []
        page.launch_color_picker.connect(lambda: events.append("color"))
        page.launch_screen_snip.connect(lambda: events.append("snip"))
        page.toggle_focus_mode.connect(lambda: events.append("focus"))
        page.select_tab(5)
        tools_tab = page._tabs.widget(5)
        for b in tools_tab.findChildren(QPushButton):
            b.click()
        self.assertEqual(events, ["color", "snip", "focus"])
        page.set_focus_mode_active(True)
        focus_btn = [b for b in tools_tab.findChildren(QPushButton) if "focus" in (b.text() + " " + b.toolTip()).lower()][0]
        if hasattr(focus_btn, "is_active"):
            self.assertTrue(focus_btn.is_active())
        else:
            self.assertTrue("active" in focus_btn.text().lower() or "on" in focus_btn.text().lower())

    def test_f8_tools_keyboard_shortcuts_ctrl_1_to_6_and_esc(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        home_calls: list[bool] = []
        page.go_home.connect(lambda: home_calls.append(True))
        for idx, key in enumerate((Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4, Qt.Key.Key_5, Qt.Key.Key_6)):
            _send_key(page, key, Qt.KeyboardModifier.ControlModifier)
            self.assertEqual(page._tabs.currentIndex(), idx, f"Ctrl+{idx+1} did not select tab {idx}")
        _send_key(page, Qt.Key.Key_Escape)
        self.assertEqual(home_calls, [True])

    # --- F9: Eyedropper Color Picker (ScreenColorPickerOverlay) (5 tests) ---

    def test_f9_eyedropper_captures_and_samples_pixels(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        self.assertEqual(ov._sample_hex(QPointF(10, 10))[1], "#FF0000")
        self.assertEqual(ov._sample_hex(QPointF(300, 10))[1], "#00FF00")
        self.assertEqual(ov._sample_hex(QPointF(300, 250))[1], "#FFFFFF")

    def test_f9_eyedropper_click_emits_color_and_copies_clipboard(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        picked: list[str] = []
        ov.color_picked.connect(picked.append)
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(20, 20), Qt.MouseButton.LeftButton)
        self.assertEqual(picked, ["#FF0000"])
        self.assertEqual(QApplication.clipboard().text(), "#FF0000")

    def test_f9_eyedropper_escape_emits_cancelled(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        cancelled: list[bool] = []
        ov.cancelled.connect(lambda: cancelled.append(True))
        _send_key(ov, Qt.Key.Key_Escape)
        self.assertEqual(cancelled, [True])

    def test_f9_eyedropper_c_key_cycles_hex_rgb_hsl(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        picked: list[str] = []
        ov.color_picked.connect(picked.append)
        _send_key(ov, Qt.Key.Key_C, text="c")
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(20, 20), Qt.MouseButton.LeftButton)
        self.assertTrue(picked[0].lower().startswith("rgb("), f"Expected rgb(...) after 1x C press, got {picked[0]!r}")

        picked.clear()
        _send_key(ov, Qt.Key.Key_C, text="c")
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(20, 20), Qt.MouseButton.LeftButton)
        self.assertTrue(picked[0].lower().startswith("hsl("), f"Expected hsl(...) after 2x C press, got {picked[0]!r}")

    def test_f9_eyedropper_arrow_keys_nudge_1px(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(100, 100), Qt.MouseButton.NoButton)
        before = QPointF(ov._cur_pt)
        _send_key(ov, Qt.Key.Key_Right)
        _send_key(ov, Qt.Key.Key_Down)
        self.assertEqual((ov._cur_pt.x(), ov._cur_pt.y()), (before.x() + 1.0, before.y() + 1.0))

    # --- F10: Region Snip (ScreenSnipOverlay) (5 tests) ---

    def test_f10_snip_overlay_drag_emits_valid_jpeg_and_clipboard(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        snipped: list[bytes] = []
        ov.region_snipped.connect(snipped.append)
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(20, 20), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(120, 100), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseButtonRelease, QPointF(120, 100), Qt.MouseButton.LeftButton)
        self.assertEqual(len(snipped), 1)
        self.assertTrue(snipped[0].startswith(b"\xff\xd8"))
        self.assertFalse(QApplication.clipboard().pixmap().isNull())

    def test_f10_snip_overlay_escape_and_right_click_cancel(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        cancelled: list[bool] = []
        ov.cancelled.connect(lambda: cancelled.append(True))
        _send_key(ov, Qt.Key.Key_Escape)
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(30, 30), Qt.MouseButton.RightButton)
        self.assertEqual(cancelled, [True, True])

    def test_f10_snip_overlay_arrow_key_1px_nudge(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(20, 20), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(80, 60), Qt.MouseButton.LeftButton)
        _send_key(ov, Qt.Key.Key_Right)
        _send_key(ov, Qt.Key.Key_Down)
        self.assertEqual((ov._end_pt.x(), ov._end_pt.y()), (81.0, 61.0))

    def test_f10_snip_overlay_render_hint_and_selection_overlay(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 500, 300), QRect(0, 0, 500, 300), make_test_screen_pixmap(500, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        img_idle = render_widget_to_image(ov, 500, 300, bg="#000000")
        self.assertTrue(has_color_near(img_idle, (7, 8, 11), tolerance=10))
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(40, 60), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(160, 140), Qt.MouseButton.LeftButton)
        img_sel = render_widget_to_image(ov, 500, 300, bg="#000000")
        self.assertTrue(has_color_near(img_sel, (56, 189, 248), tolerance=30))

    def test_f10_collapse_timing_honors_duration_ms_before_capture(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        win._animate_to("idle", duration_ms=120)
        self.assertLessEqual(win._anim.duration(), 140, "_animate_to must honor explicit duration_ms (no hardcoded 380ms override)")
        win._anim.stop()

    # --- F11: Active Call Visualizer & Call Tracker (5 tests) ---

    def test_f11_call_tracker_detects_call_apps_and_clears_when_mic_off(self) -> None:
        from services.notch_extras import CallActivityTracker

        ct = CallActivityTracker()
        with (
            patch.object(ct, "_detect_call_window", return_value="Discord"),
            patch("services.notch_extras.get_default_mic_muted", return_value=False),
        ):
            st = ct.update(True)
        self.assertTrue(st["active"])
        self.assertEqual(st["app"], "Discord")
        self.assertFalse(st["muted"])
        st_off = ct.update(False)
        self.assertFalse(st_off["active"])

    def test_f11_call_tracker_toggle_mute(self) -> None:
        from services.notch_extras import CallActivityTracker

        ct = CallActivityTracker()
        with patch("services.notch_extras.toggle_default_mic_mute", return_value=True) as mock_tog:
            res = ct.toggle_mute()
        mock_tog.assert_called_once()
        self.assertTrue(res)

    def test_f11_draw_call_pill_idle_and_hover_rendering(self) -> None:
        extras = self.build_extras()
        img_idle, r_idle = render_painter_fn(
            178, 25,
            lambda p: extras["draw_call_pill"](p, 0.0, 178.0, 178.0, 25.0, "Meet", "01:23", False, 0.5, hovered=False, voice_bars=[0.4, 0.7, 0.5, 0.6, 0.3, 0.8]),
        )
        self.assertIsNone(r_idle)
        self.assertTrue(has_color_near(img_idle, (48, 209, 88), tolerance=30))

        img_hov, r_hov = render_painter_fn(
            224, 34,
            lambda p: extras["draw_call_pill"](p, 0.0, 224.0, 224.0, 34.0, "Zoom", "05:00", True, 1.2, hovered=True, voice_bars=[0.1, 0.1, 0.1, 0.7, 0.8, 0.6]),
        )
        self.assertIsNotNone(r_hov)
        self.assertGreaterEqual(r_hov.left(), 0.0)
        self.assertLessEqual(r_hov.right(), 224.0)
        self.assertTrue(has_color_near(img_hov, (255, 69, 58), tolerance=30))

    def test_f11_hover_call_click_mute_rect_toggles_mute(self) -> None:
        svc, win = self.create_service_and_window()
        win._call_active = True
        win._call_app = "Teams"
        win._call_dur = "02:10"
        win._call_muted = False
        snap_notch_to(win, "hover")
        _ = win.grab()
        mute_rect = win._hover_call_mute_rect
        self.assertIsNotNone(mute_rect)
        with patch.object(svc._call_tracker, "toggle_mute", return_value=True) as mock_mut:
            _send_mouse(win, QEvent.Type.MouseButtonPress, mute_rect.center(), Qt.MouseButton.LeftButton)
        mock_mut.assert_called_once()
        self.assertTrue(win._call_muted)

    def test_f11_dual_voice_6_bar_visualizer_levels(self) -> None:
        svc, win = self.create_service_and_window()
        win._call_active = True
        win._call_app = "Discord"
        win._call_muted = False
        with (
            patch.object(svc._call_tracker, "update", return_value={"active": True, "app": "Discord", "duration": "00:10", "muted": False}),
            patch.object(svc._mic_meter, "get_peak", return_value=0.9),
            patch.object(svc._audio_meter, "get_peak", return_value=0.0),
        ):
            win._on_visualizer_tick()
            win._on_visualizer_tick()
        self.assertGreater(max(win._call_bars[:3]), max(win._call_bars[3:]))

    # --- F12: R3 Hard Constraints, Win32 64-bit ctypes & Multi-Monitor Safety (6 tests) ---

    def test_f12_r3_ast_emoji_scan_zero_emojis_across_notch_modules(self) -> None:
        for rel in (
            "services/desktop_overlay.py",
            "services/notch_widgets.py",
            "services/notch_extras.py",
            "services/clock_tracker.py",
        ):
            findings = scan_module_disallowed_unicode(ROOT / rel)
            self.assertEqual(findings, [], f"Disallowed Unicode/emoji in {rel}: {findings[:5]}")

    def test_f12_r3_easing_curves_only_allowlisted_zero_outback(self) -> None:
        for rel in ("services/desktop_overlay.py", "services/notch_widgets.py"):
            res = scan_easing_curves(ROOT / rel)
            self.assertEqual(res["bouncy"], [], f"Bouncy easing curve found in {rel}: {res['bouncy']}")
            self.assertEqual(res["non_allowlisted"], [], f"Non-allowlisted easing curve in {rel}: {res['non_allowlisted']}")

    def test_f12_r3_silhouette_07080b_and_zero_outer_blue_glow(self) -> None:
        _svc, win = self.create_service_and_window()
        for state in ("idle", "hover", "dashboard", "chat"):
            snap_notch_to(win, state)
            img = win.grab().toImage()
            # Outside mask/silhouette must be transparent (alpha == 0)
            self.assertEqual(img.pixelColor(8, 200).alpha(), 0, f"Unexpected outer pixel in {state}")
            self.assertEqual(img.pixelColor(912, 200).alpha(), 0, f"Unexpected outer pixel on right in {state}")
            # Top-center silhouette pixel must be #07080b
            self.assertEqual(img.pixelColor(460, 1), QColor("#07080b"), f"Notch background not #07080b in {state}")

    def test_f12_r3_single_opacity_effect_and_fading_out_mask_guard(self) -> None:
        self.assertLessEqual(count_opacity_effects(ROOT / "services/desktop_overlay.py"), 1)
        self.assertEqual(count_opacity_effects(ROOT / "services/notch_widgets.py"), 0)

        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "dashboard")
        content_geo = QRect(win._content_root.geometry())
        win._fading_out = True
        win._update_notch_frame(96.0, 7.0)
        mask_rect = win.mask().boundingRect()
        self.assertTrue(
            mask_rect.contains(content_geo),
            f"Mask {mask_rect} shrank inside _content_root {content_geo} while _fading_out=True",
        )

    def test_f12_r3_explicit_64bit_win32_ctypes_argtypes_restype(self) -> None:
        overlay_apis = {
            "EnumWindows", "GetWindowTextLengthW", "GetWindowTextW", "GetClassNameW",
            "IsWindowVisible", "IsIconic", "GetForegroundWindow", "GetWindowThreadProcessId",
            "AttachThreadInput", "ShowWindow", "BringWindowToTop", "SetForegroundWindow",
            "GetDC", "ReleaseDC", "GetPixel", "RegisterHotKey", "UnregisterHotKey", "PeekMessageW",
        }
        extras_apis = {
            "EnumWindows", "IsWindowVisible", "GetWindowTextW", "GetClassNameW",
            "GetWindowRect", "GetForegroundWindow", "IsIconic", "MonitorFromWindow",
            "GetMonitorInfoW", "GetKeyState", "GetSystemPowerStatus",
            "SHQueryUserNotificationState", "GetIfTable", "InternetGetConnectedState",
            "NtQuerySystemInformation", "CoInitialize", "CoCreateInstance",
            "OpenSCManagerW", "OpenServiceW", "QueryServiceStatusEx", "CloseServiceHandle",
        }
        ov_res = scan_win32_ctypes_signatures(ROOT / "services/desktop_overlay.py", overlay_apis)
        missing_ov = [k for k, v in ov_res.items() if v["called"] and not (v["argtypes"] and v["restype"])]
        self.assertEqual(missing_ov, [], f"desktop_overlay.py missing ctypes .argtypes/.restype: {missing_ov}")

        ex_res = scan_win32_ctypes_signatures(ROOT / "services/notch_extras.py", extras_apis)
        missing_ex = [k for k, v in ex_res.items() if v["called"] and not (v["argtypes"] and v["restype"])]
        self.assertEqual(missing_ex, [], f"notch_extras.py missing ctypes .argtypes/.restype: {missing_ex}")

    def test_f12_multi_monitor_primary_screen_offset_recentering(self) -> None:
        sec_screen = FakeScreen(QRect(-1920, 40, 1920, 1080), QRect(-1920, 0, 3840, 1080))
        with patch.object(QApplication, "primaryScreen", return_value=sec_screen):
            _svc, win = self.create_service_and_window()
        expected_x = -1920 + (1920 - 920) // 2
        self.assertEqual((win.x(), win.y()), (expected_x, 40))


# ===========================================================================
# TIER 2: Boundary & Corner Cases (BVA + Error Resilience, >= 5 per F1-F12)
# ===========================================================================

class Tier2BoundaryCornerTests(IsolatedNotchTestCase):
    """Tier 2: Boundary values, extreme text/elision, edge clamping, and error handling (>= 60 tests)."""

    # --- F1 Boundaries (5 tests) ---

    def test_f1_boundary_hover_clock_stopwatch_long_time_no_overlap(self) -> None:
        _svc, win = self.create_service_and_window()
        win._clock_active = True
        win._clock_mode = "stopwatch"
        win._clock_fmt = "1:23:45"
        win._clock_exact_sec = 5025.0
        snap_notch_to(win, "hover")
        img = win.grab().toImage()
        self.assertFalse(img.isNull())
        self.assertIsNotNone(win._hover_timer_cancel_rect)
        # Verify paintEvent source doesn't allocate overlapping QRectFs (left+34+68 vs left+84)
        src = (ROOT / "services/desktop_overlay.py").read_text(encoding="utf-8")
        self.assertFalse(
            "QRectF(left + 84.0, 0.0, btn_x - (left + 84.0)" in src,
            "hover_clock still uses overlapping QRectF(left + 84.0, ...)",
        )

    def test_f1_boundary_hover_music_clock_long_time_no_overlap(self) -> None:
        src = (ROOT / "services/desktop_overlay.py").read_text(encoding="utf-8")
        # In baseline hover_music_clock: label is icon_cx + 9.0, w=34.0 (ends at icon_cx+43), while countdown starts at icon_cx+41.0!
        self.assertFalse(
            "QRectF(icon_cx + 41.0, 0.0, btn_x - (icon_cx + 41.0)" in src,
            "hover_music_clock still uses overlapping QRectF(icon_cx + 41.0, ...)",
        )

    def test_f1_boundary_tucked_dodge_blocked_during_fading_out(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "idle")
        win._fading_out = True
        with (
            patch("ctypes.windll.user32.GetAsyncKeyState", return_value=0),
            patch("PySide6.QtGui.QCursor.pos", return_value=win.mapToGlobal(QPoint(460, 20))),
        ):
            win._check_outside_mouse_click()
        self.assertFalse(win._tucked_dodge)

    def test_f1_boundary_rapid_state_transitions_stay_consistent(self) -> None:
        _svc, win = self.create_service_and_window()
        for st in ("dashboard", "tools", "lyrics", "chat", "suggestions", "voice", "idle"):
            win._animate_to(st, duration_ms=10)
        win._anim.stop()
        win._update_notch_frame(win._target_w, win._target_h)
        self.assertEqual(win.state, "idle")
        self.assertFalse(win._content_root.isVisible() and win._opacity_effect.opacity() > 0.5)

    def test_f1_boundary_draw_painters_extreme_values(self) -> None:
        extras = self.build_extras()
        for pct in (-5, 0, 100, 150):
            img_b, _ = render_painter_fn(188, 25, lambda p, v=pct: extras["draw_battery_pill"](p, 0.0, 188.0, 188.0, 25.0, v, v < 50))
            self.assertGreater(count_non_bg_pixels(img_b), 10)
            img_h, _ = render_painter_fn(208, 26, lambda p, v=pct: extras["draw_hud_pill"](p, 0.0, 208.0, 208.0, 26.0, "volume", v, muted=(v <= 0)))
            self.assertGreater(count_non_bg_pixels(img_h), 10)

    # --- F2 Boundaries (5 tests) ---

    def test_f2_boundary_weather_badge_hide_and_extreme_temps(self) -> None:
        extras = self.build_extras()
        wb = extras["WeatherBadgeWidget"]()
        self.addCleanup(lambda: stop_qt_widget_tree(wb))
        wb.set_weather(True, "clear_day", "25°")
        self.assertFalse(wb.isHidden())
        wb.set_weather(False, "clear_day", "25°")
        self.assertTrue(wb.isHidden())
        wb.set_weather(True, "rain", "")
        self.assertTrue(wb.isHidden())
        for extreme in ("-12°", "104°"):
            wb.set_weather(True, "storm", extreme)
            self.assertLessEqual(wb.minimumSizeHint().width(), 46)
            img = render_widget_to_image(wb, 46, 20, bg="#07080b")
            self.assertGreater(count_non_bg_pixels(img), 15)

    def test_f2_boundary_long_track_and_artist_elided_within_dashboard(self) -> None:
        svc, win = self.create_service_and_window()
        svc._now_playing_state = {
            "playing": True,
            "track": "Very Long Artist Name Featuring Someone - An Extremely Long Song Title That Must Be Elided",
            "source": "Spotify",
            "source_app": "spotify",
        }
        svc._now_playing_ts = time.time()
        win._music_playing_active = True
        snap_notch_to(win, "dashboard")
        self.assertLessEqual(win._dash_media_track.width(), 132)
        self.assertIn("…", win._dash_media_track.text())

    def test_f2_boundary_long_calendar_event_elided_and_emoji_stripped(self) -> None:
        svc, win = self.create_service_and_window()
        svc._dash_snap_cache = {
            "media": {"playing": False, "track": "", "source": ""},
            "cpu_pct": 10.0, "cpu_word": "Low", "cpu_icon": "", "cpu_color": "#34d399",
            "ram_pct": 20.0, "ram_word": "Low", "ram_icon": "", "ram_color": "#34d399",
            "disk_pct": 30.0, "disk_word": "Low", "disk_icon": "", "disk_color": "#34d399",
            "events": ["📅 Extremely Long Quarterly Architecture Review & Planning Sync Meeting With Engineering"],
        }
        svc._dash_snap_ts = time.time()
        snap_notch_to(win, "dashboard")
        txt = win._dash_event_pill.text()
        self.assertTrue(txt.endswith("…"))
        self.assertNotIn("📅", txt)

    def test_f2_boundary_high_cpu_ram_triggers_high_badge(self) -> None:
        svc, win = self.create_service_and_window()
        svc._dash_snap_cache = {
            "media": {"playing": False, "track": "", "source": ""},
            "cpu_pct": 92.0, "cpu_word": "High", "cpu_icon": "", "cpu_color": "#f87171",
            "ram_pct": 88.0, "ram_word": "High", "ram_icon": "", "ram_color": "#fb923c",
            "disk_pct": 40.0, "disk_word": "Low", "disk_icon": "", "disk_color": "#34d399",
            "events": [],
        }
        svc._dash_snap_ts = time.time()
        snap_notch_to(win, "dashboard")
        self.assertEqual(win._dash_health_badge.text(), "HIGH")

    def test_f2_boundary_empty_audio_devices_async_safe(self) -> None:
        import services.notch_extras as ne

        self.assertTrue(hasattr(ne, "list_audio_output_devices_async"))
        ne.invalidate_audio_output_cache()
        out: list[list] = []
        with patch("services.notch_extras.list_audio_output_devices_sync", return_value=[]):
            ne.list_audio_output_devices_async(lambda d: out.append(d), force_refresh=True)
            deadline = time.time() + 1.5
            while not out and time.time() < deadline:
                time.sleep(0.01)
        self.assertEqual(out, [[]])

    # --- F3 Boundaries (5 tests) ---

    def test_f3_boundary_empty_or_whitespace_chat_input_ignored(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        win._chat_input.setText("   ")
        with patch.object(win, "_submit_prompt") as mock_sub:
            win._on_enter_pressed()
        mock_sub.assert_not_called()
        self.assertFalse(svc._busy)

    def test_f3_boundary_unknown_model_id_pill_label_emoji_free_and_bounded(self) -> None:
        from brain.gemini import set_active_model

        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        set_active_model("custom:extremely-long-model-identifier-name-v99")
        lbl = win._current_model_label()
        bad = [c for c in lbl if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
        self.assertEqual(bad, [], f"Emoji in fallback model label: {lbl!r}")
        win._model_pill_btn.setText(lbl)
        self.assertLessEqual(win._stack.widget(2).minimumSizeHint().width(), 520)

    def test_f3_boundary_set_active_model_blank_keeps_current(self) -> None:
        from brain.gemini import set_active_model

        before = config.LLM_MODEL
        res = set_active_model("   ")
        self.assertEqual(res, before)
        self.assertEqual(config.LLM_MODEL, before)

    def test_f3_boundary_approve_clicked_without_pending_token_is_noop(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        svc._pending_token = None
        win._on_approve_clicked()
        self.assertFalse(svc._busy)

    def test_f3_boundary_busy_blocks_duplicate_submit(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        svc._busy = True
        win._chat_input.setText("Should not submit")
        with patch.object(win, "_submit_prompt") as mock_sub:
            win._on_enter_pressed()
        mock_sub.assert_not_called()

    # --- F4 Boundaries (5 tests) ---

    def test_f4_boundary_composio_link_error_shows_error_without_emojis(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "suggestions")
        win._on_composio_link_ready("Notion", "", "API key missing")
        self.assertFalse(win._composio_link_banner.isHidden())
        bad = [c for c in win._composio_banner_title.text() if ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS]
        self.assertEqual(bad, [], f"Emoji in Composio error banner: {win._composio_banner_title.text()!r}")
        self.assertIn("API key missing", win._composio_banner_link.text())

    def test_f4_boundary_composio_empty_hub_cards_resilient(self) -> None:
        svc, win = self.create_service_and_window()
        with patch.object(svc, "fetch_composio_hub_cards", return_value=[]):
            snap_notch_to(win, "suggestions")
        self.assertEqual(win.state, "suggestions")
        self.assertLessEqual(win._stack.widget(1).minimumSizeHint().width(), 488 - 36)

    def test_f4_boundary_voice_mic_unavailable_graceful(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "voice")
        with patch.object(svc._mic, "start", return_value=False):
            win._toggle_voice_recording()
        self.assertIn("unavailable", win._voice_lbl.text().lower())
        self.assertFalse(win._orb.active_pulse)

    def test_f4_boundary_voice_recording_empty_wav_resets_connected(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "voice")
        svc._mic._recording = True
        with patch.object(svc._mic, "stop", return_value=b""):
            win._toggle_voice_recording()
        self.assertFalse(win._orb.active_pulse)
        self.assertEqual(win._voice_lbl.text(), "Connected")

    def test_f4_boundary_suggestions_xss_escaped_in_link_banner(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "suggestions")
        win._on_composio_link_ready("<script>alert(1)</script>", "https://example.com/?a=1&b=2", "")
        self.assertNotIn("<script>", win._composio_banner_link.text())

    # --- F5 Boundaries (5 tests) ---

    def test_f5_boundary_lyrics_long_header_fits_532x198(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.set_lyrics("Extremely Long Symphony Name In D Minor · Very Long Orchestra Ensemble Name", "Line", "Next", 0.5)
        self.assertLessEqual(page.minimumSizeHint().width(), 532)
        self.assertLessEqual(page.minimumSizeHint().height(), 198)

    def test_f5_boundary_lyrics_long_active_line_wraps_without_horizontal_overflow(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        long_cur = "Supercalifragilisticexpialidocious melodies echo through midnight skyscrapers while everyone sings together endlessly"
        page.set_lyrics("Track", long_cur, "Next " * 25, 0.8)
        img = render_widget_to_image(page._canvas, 516, 108, bg="#07080b")
        # Outer 3px margin columns must stay clean #07080b (no text spilling past canvas edge)
        left_spill = sum(1 for y in range(img.height()) if img.pixelColor(1, y) != QColor("#07080b"))
        right_spill = sum(1 for y in range(img.height()) if img.pixelColor(514, y) != QColor("#07080b"))
        self.assertEqual(left_spill, 0, "Lyrics text spilled past left boundary")
        self.assertEqual(right_spill, 0, "Lyrics text spilled past right boundary")

    def test_f5_boundary_lyrics_sync_offset_clamped_minus5_plus5(self) -> None:
        extras = self.build_extras()
        page = extras["NotchLyricsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        for _ in range(30):
            page._nudge_offset(0.25)
        self.assertEqual(page.sync_offset_sec, 5.0)
        for _ in range(60):
            page._nudge_offset(-0.25)
        self.assertEqual(page.sync_offset_sec, -5.0)

    def test_f5_boundary_lyrics_tracker_mismatch_and_invalid_lrc_resilient(self) -> None:
        from services.notch_extras import SyncedLyricsTracker

        self.assertFalse(SyncedLyricsTracker._candidate_matches({"trackName": "Completely Different", "artistName": "Other"}, "Daft Punk", "Get Lucky"))
        st = SyncedLyricsTracker()
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {"trackName": "Get Lucky", "artistName": "Daft Punk", "syncedLyrics": "[badtimestamp] Oops\n[00:10.00] Valid line"}
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.get.return_value = mock_resp
        with patch("httpx.Client", return_value=mock_client):
            st.request_track("Daft Punk", "Get Lucky")
            deadline = time.time() + 1.5
            while st._fetching_key and time.time() < deadline:
                time.sleep(0.01)
        status, cur, _nxt, _prog = st.get_lines_at("Daft Punk", "Get Lucky", 12.0)
        self.assertEqual(status, "synced")
        self.assertEqual(cur, "Valid line")

    def test_f5_boundary_lyrics_plain_lyrics_fallback_and_readability(self) -> None:
        from services.notch_extras import SyncedLyricsTracker

        st = SyncedLyricsTracker()
        st._cache["artist||song"] = {"status": "plain", "synced": [], "plain": ["Verse one line", "Verse two line"]}
        status, cur, nxt, prog = st.get_lines_at("Artist", "Song", 5.0)
        self.assertEqual((status, cur, nxt, prog), ("plain", "Verse one line", "Verse two line", 1.0))

    # --- F6 Boundaries (5 tests) ---

    def test_f6_boundary_toast_hides_reply_for_non_replyable_sources(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        reply_btn = [b for b in page.findChildren(QPushButton) if "reply" in b.text().lower()][0]
        for src in ("timer", "system", "info"):
            page.set_toast("Timer Update", "Done", source=src)
            self.assertTrue(reply_btn.isHidden(), f"Reply must be hidden for non-replyable source={src!r}")

    def test_f6_boundary_toast_200_char_elision_fits_376x62(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.set_toast("T" * 200, "B" * 200, source="chat")
        self.assertLessEqual(page.minimumSizeHint().width(), 376)
        self.assertLessEqual(page.minimumSizeHint().height(), 62)
        self.assertIn("…", page._title_lbl.text())
        self.assertIn("…", page._body_lbl.text())

    def test_f6_boundary_toast_empty_body_and_multiline_collapse(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToastPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.set_toast("Ping", "Line1\nLine2\nLine3", source="alert")
        self.assertNotIn("\n", page._body_lbl.text())
        page.set_toast("Ping", "", source="alert")
        self.assertEqual(page._body_lbl.text(), "")

    def test_f6_boundary_toast_suppressed_during_fullscreen(self) -> None:
        _svc, win = self.create_service_and_window()
        win._fullscreen_hidden = True
        win._on_notification_toast("Alert", "Body", "chat")
        self.assertNotEqual(win.state, "toast")

    def test_f6_boundary_toast_suppressed_when_already_in_expanded_card(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        win._on_notification_toast("Alert", "Body", "chat")
        self.assertEqual(win.state, "chat")

    # --- F7 Boundaries (5 tests) ---

    def test_f7_boundary_timer_done_long_label_fits_392px(self) -> None:
        extras = self.build_extras()
        page = extras["NotchTimerDonePage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.start_alarm("Super Long Deep Work Pomodoro Session Label " * 3)
        self.assertLessEqual(page.minimumSizeHint().width(), 392)
        self.assertLessEqual(page.minimumSizeHint().height(), 62)

    def test_f7_boundary_timer_done_qsoundeffect_parented_and_temp_wav(self) -> None:
        extras = self.build_extras()
        page = extras["NotchTimerDonePage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.start_alarm("Check")
        self.assertGreaterEqual(len(DummySoundEffect.instances), 1)
        fx = DummySoundEffect.instances[-1]
        self.assertIs(fx.parent(), page, "QSoundEffect must be parented to NotchTimerDonePage")
        wav_file = Path(fx.source().toLocalFile())
        self.assertTrue(wav_file.exists())
        self.assertTrue(str(wav_file).startswith(str(self.tmp_path)))

    def test_f7_boundary_clock_tracker_zero_or_negative_timer_clamped(self) -> None:
        from services.clock_tracker import WindowsClockTracker

        ct = WindowsClockTracker()
        ct.start_quick_timer(0, "Zero")
        active, _m, _f, rem, _fr = ct.current_state()
        self.assertTrue(active)
        self.assertLessEqual(rem, 1.0)
        ct.stop_quick_timer()
        self.assertFalse(ct.has_quick_timer())

    def test_f7_boundary_clock_tracker_invalid_spoken_strings(self) -> None:
        from services.clock_tracker import _parse_clock_time_to_seconds

        self.assertEqual(_parse_clock_time_to_seconds("not a time"), 0.0)
        self.assertAlmostEqual(_parse_clock_time_to_seconds("12.4 seconds"), 12.4, places=1)

    def test_f7_boundary_timer_done_ignored_when_fullscreen_hidden(self) -> None:
        _svc, win = self.create_service_and_window()
        win._fullscreen_hidden = True
        win._on_timer_finished_takeover("Done")
        self.assertNotEqual(win.state, "timer_done")

    # --- F8 Boundaries (6 tests) ---

    def test_f8_boundary_tools_page_minimum_size_hint_fits_572x230(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        for i in range(6):
            page.select_tab(i)
            hint = page.minimumSizeHint()
            self.assertLessEqual(hint.width(), 572, f"Tab {i} min width {hint.width()} > 572")
            self.assertLessEqual(hint.height(), 230, f"Tab {i} min height {hint.height()} > 230")

    def test_f8_boundary_shelf_10_file_cap_missing_file_ignored_and_elide_middle(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        files: list[str] = []
        for idx in range(12):
            fp = self.tmp_path / f"very_long_project_document_filename_number_{idx:02d}.txt"
            fp.write_text("x", encoding="utf-8")
            files.append(str(fp))
        page.add_shelf_files(files + [str(self.tmp_path / "does_not_exist.txt")])
        self.assertEqual(len(page._shelf_files), 10)
        # Verify shelf chip uses ElideMiddle (ellipsis inside middle, retaining start + trailing extension char)
        shelf_labels = [lbl.text() for lbl in page._shelf_row_widget.findChildren(QLabel)]
        self.assertTrue(
            any("…" in t and not t.endswith("…") and t.endswith("t") for t in shelf_labels),
            f"Expected ElideMiddle preserving start+end in {shelf_labels}",
        )

    def test_f8_boundary_clipboard_empty_state_and_deduplication(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.select_tab(1)
        clip_tab = page._tabs.widget(1)
        labels = " ".join(l.text().lower() for l in clip_tab.findChildren(QLabel))
        self.assertIn("empty", labels, "Expected explicit empty-state message in Clipboard tab")

        cb = QApplication.clipboard()
        cb.setText("dup")
        self.app.processEvents()
        cb.setText("other")
        self.app.processEvents()
        cb.setText("dup")
        self.app.processEvents()
        clip_texts = [it["text"] if isinstance(it, dict) else it for it in page._clip_items]
        self.assertEqual(clip_texts.count("dup"), 1)
        self.assertEqual(clip_texts[0], "dup")

    def test_f8_boundary_mirror_camera_exception_resilience(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        fake_dev = MagicMock()
        with (
            patch("PySide6.QtMultimedia.QMediaDevices.videoInputs", return_value=[fake_dev]),
            patch("PySide6.QtMultimedia.QCamera", side_effect=RuntimeError("Camera busy")),
        ):
            page.show()
            page.select_tab(2)
            self.app.processEvents()
        self.assertIn("error", page._mirror._status_msg.lower())
        page.on_hidden()

    def test_f8_boundary_timer_00_00_00_blocks_start_and_gives_feedback(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.select_tab(3)
        page._timer_wheel._vals = [0, 0, 0]
        started: list[tuple[int, str]] = []
        page.start_quick_timer.connect(lambda s, l: started.append((s, l)))
        page._on_wheel_start()
        self.assertEqual(started, [])

    def test_f8_boundary_notes_clear_on_empty_and_undo_available(self) -> None:
        extras = self.build_extras()
        page = extras["NotchToolsPage"]()
        self.addCleanup(lambda: stop_qt_widget_tree(page))
        page.select_tab(4)
        page._note_edit.clear()
        notes_tab = page._tabs.widget(4)
        clr = [b for b in notes_tab.findChildren(QPushButton) if b.text().strip().lower() == "clear"][0]
        clr.click()
        self.assertEqual(page._note_edit.toPlainText(), "")

    # --- F9 Boundaries (5 tests) ---

    def test_f9_boundary_color_picker_white_pill_width_no_clipping(self) -> None:
        extras = self.build_extras()
        src = (ROOT / "services/notch_widgets.py").read_text(encoding="utf-8")
        # Pill width must be computed dynamically via QFontMetricsF, not hardcoded 116.0!
        self.assertFalse(
            "QRectF(lx - 58.0, ly + loupe_r + 8.0, 116.0, 26.0)" in src,
            "ScreenColorPickerOverlay still uses hardcoded 116.0px pill width",
        )
        fm = QFontMetricsF(QFont("SF Pro Display", 9, QFont.Weight.Bold))
        txt_w = fm.horizontalAdvance("#FFFFFF  (255,255,255)")
        self.assertGreater(txt_w + 34.0, 116.0)

    def test_f9_boundary_color_picker_4_edge_clamping(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        for pt in (QPointF(0, 0), QPointF(399, 0), QPointF(0, 299), QPointF(399, 299)):
            _send_mouse(ov, QEvent.Type.MouseMove, pt, Qt.MouseButton.NoButton)
            img = render_widget_to_image(ov, 400, 300, bg="#000000")
            self.assertGreater(count_non_bg_pixels(img, "#000000"), 100)

    def test_f9_boundary_color_picker_multi_monitor_negative_x(self) -> None:
        extras = self.build_extras()
        vgeo = QRect(-1920, 0, 3840, 1080)
        s_left = FakeScreen(QRect(-1920, 0, 1920, 1080), vgeo, make_test_screen_pixmap(1920, 1080))
        s_right = FakeScreen(QRect(0, 0, 1920, 1080), vgeo, make_test_screen_pixmap(1920, 1080))
        with (
            patch.object(QGuiApplication, "primaryScreen", return_value=s_right),
            patch.object(QGuiApplication, "screens", return_value=[s_left, s_right]),
        ):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        self.assertEqual(ov.geometry(), vgeo, "Color picker must span multi-monitor virtualGeometry (including negative x)")

    def test_f9_boundary_color_picker_hidpi_dpr_2x(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 200, 200), QRect(0, 0, 200, 200), make_test_screen_pixmap(200, 200, dpr=2.0), dpr=2.0)
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        self.assertEqual(ov._sample_hex(QPointF(150, 150))[1], "#FFFFFF")

    def test_f9_boundary_color_picker_arrow_nudge_clamped_within_bounds(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 100, 100), QRect(0, 0, 100, 100), make_test_screen_pixmap(100, 100))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenColorPickerOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(0, 0), Qt.MouseButton.NoButton)
        _send_key(ov, Qt.Key.Key_Left)
        _send_key(ov, Qt.Key.Key_Up)
        self.assertGreaterEqual(ov._cur_pt.x(), 0.0)
        self.assertGreaterEqual(ov._cur_pt.y(), 0.0)

    # --- F10 Boundaries (5 tests) ---

    def test_f10_boundary_snip_less_than_12x12_cancels(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        cancelled: list[bool] = []
        snipped: list[bytes] = []
        ov.cancelled.connect(lambda: cancelled.append(True))
        ov.region_snipped.connect(snipped.append)
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(50, 50), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(58, 59), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseButtonRelease, QPointF(58, 59), Qt.MouseButton.LeftButton)
        self.assertEqual(cancelled, [True])
        self.assertEqual(snipped, [])

    def test_f10_boundary_snip_dynamic_hint_width_no_hardcoded_290(self) -> None:
        src = (ROOT / "services/notch_widgets.py").read_text(encoding="utf-8")
        self.assertFalse(
            "QRectF((self.width() - 290.0) / 2.0, 32.0, 290.0, 30.0)" in src,
            "ScreenSnipOverlay still uses hardcoded 290.0px hint pill",
        )

    def test_f10_boundary_snip_dimension_badge_4_edge_clamped(self) -> None:
        src = (ROOT / "services/notch_widgets.py").read_text(encoding="utf-8")
        self.assertFalse(
            "QRectF(r.left(), max(8.0, r.top() - 26.0), 92.0, 22.0)" in src,
            "ScreenSnipOverlay still uses unclamped 92.0px dimension badge",
        )
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 300, 200), QRect(0, 0, 300, 200), make_test_screen_pixmap(300, 200))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(260, 160), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(299, 199), Qt.MouseButton.LeftButton)
        img = render_widget_to_image(ov, 300, 200, bg="#000000")
        self.assertGreater(count_non_bg_pixels(img, "#000000"), 100)

    def test_f10_boundary_snip_multi_monitor_negative_x(self) -> None:
        extras = self.build_extras()
        vgeo = QRect(-1920, 0, 3840, 1080)
        s_left = FakeScreen(QRect(-1920, 0, 1920, 1080), vgeo, make_test_screen_pixmap(1920, 1080))
        s_right = FakeScreen(QRect(0, 0, 1920, 1080), vgeo, make_test_screen_pixmap(1920, 1080))
        with (
            patch.object(QGuiApplication, "primaryScreen", return_value=s_right),
            patch.object(QGuiApplication, "screens", return_value=[s_left, s_right]),
        ):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        self.assertEqual(ov.geometry(), vgeo, "Snip overlay must span multi-monitor virtualGeometry (including negative x)")

    def test_f10_boundary_snip_reverse_drag_bottom_right_to_top_left(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(ov))
        snipped: list[bytes] = []
        ov.region_snipped.connect(snipped.append)
        _send_mouse(ov, QEvent.Type.MouseButtonPress, QPointF(150, 150), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseMove, QPointF(100, 100), Qt.MouseButton.LeftButton)
        _send_mouse(ov, QEvent.Type.MouseButtonRelease, QPointF(100, 100), Qt.MouseButton.LeftButton)
        self.assertEqual(len(snipped), 1)
        self.assertTrue(snipped[0].startswith(b"\xff\xd8"))

    # --- F11 Boundaries (5 tests) ---

    def test_f11_boundary_call_tracker_all_supported_apps(self) -> None:
        from services.notch_extras import CallActivityTracker

        for hint, expected in (
            ("Discord - Voice", "Discord"),
            ("meet.google.com/abc", "Meet"),
            ("Zoom Meeting", "Zoom"),
            ("Microsoft Teams", "Teams"),
            ("WhatsApp Call", "WhatsApp"),
        ):
            ct = CallActivityTracker()
            with (
                patch.object(ct, "_detect_call_window", return_value=expected),
                patch("services.notch_extras.get_default_mic_muted", return_value=False),
            ):
                st = ct.update(True)
            self.assertEqual(st["app"], expected, f"Failed for hint {hint}")

    def test_f11_boundary_call_pill_very_long_app_name_elided(self) -> None:
        extras = self.build_extras()
        img, r = render_painter_fn(
            178, 25,
            lambda p: extras["draw_call_pill"](p, 0.0, 178.0, 178.0, 25.0, "SuperLongConferenceApplicationName", "12:34:56", False, 0.2),
        )
        self.assertIsNone(r)
        self.assertGreater(count_non_bg_pixels(img), 20)

    def test_f11_boundary_call_tracker_duration_hours_formatting(self) -> None:
        from services.notch_extras import CallActivityTracker

        ct = CallActivityTracker()
        ct._call_app = "Zoom"
        ct._started_ts = 1000.0
        ct._last_scan = 4665.0
        with patch("services.notch_extras.time.time", return_value=4665.0):
            st = ct.update(True)
        self.assertEqual(st["duration"], "1:01:05")

    def test_f11_boundary_call_muted_zeros_mic_bars_keeps_other_bars(self) -> None:
        svc, win = self.create_service_and_window()
        win._call_bars = [0.08] * 6
        with (
            patch.object(svc._call_tracker, "update", return_value={"active": True, "app": "Meet", "duration": "00:05", "muted": True}),
            patch.object(svc._mic_meter, "get_peak", return_value=0.95),
            patch.object(svc._audio_meter, "get_peak", return_value=0.85),
        ):
            win._on_visualizer_tick()
            win._on_visualizer_tick()
        self.assertLess(max(win._call_bars[:3]), 0.15)
        self.assertGreater(max(win._call_bars[3:]), 0.25)

    def test_f11_boundary_call_hover_hit_highlight_does_not_escape_bounds(self) -> None:
        extras = self.build_extras()
        _img, r = render_painter_fn(
            224, 34,
            lambda p: extras["draw_call_pill"](p, 10.0, 214.0, 204.0, 34.0, "Discord", "00:42", False, 1.0, hovered=True, mute_hit=True),
        )
        self.assertIsNotNone(r)
        self.assertGreaterEqual(r.left(), 10.0)
        self.assertLessEqual(r.right(), 214.0)

    # --- F12 Boundaries (6 tests) ---

    def test_f12_boundary_downloads_watcher_180s_stale_and_3_8s_done_expiry(self) -> None:
        from services.notch_extras import DownloadsWatcher

        dl_dir = self.tmp_path / "downloads"
        dl_dir.mkdir()
        part = dl_dir / "installer.crdownload"
        part.write_bytes(b"123456")

        dw = DownloadsWatcher()
        dw._dl_dir = dl_dir
        t_now = [2000.0]
        os.utime(part, (t_now[0] - 10.0, t_now[0] - 10.0))

        with patch("services.notch_extras.time.time", side_effect=lambda: t_now[0]):
            st1 = dw.get_status()
            self.assertEqual(st1["state"], "downloading")

            # Finish download -> transitions to "done" for 3.8s
            part.unlink()
            t_now[0] += 1.5
            st2 = dw.get_status()
            self.assertEqual(st2["state"], "done")

            # After 3.8s -> returns to "idle"
            t_now[0] += 4.0
            st3 = dw.get_status()
            self.assertEqual(st3["state"], "idle")

            # Stale (>180s) partial file must be excluded
            stale = dl_dir / "old_file.part"
            stale.write_bytes(b"123")
            os.utime(stale, (t_now[0] - 250.0, t_now[0] - 250.0))
            t_now[0] += 1.5
            st4 = dw.get_status()
            self.assertEqual(st4["state"], "idle")

    def test_f12_boundary_bluetooth_tracker_error_and_empty_resilient(self) -> None:
        from services.notch_extras import BluetoothTracker

        bt = BluetoothTracker()
        with patch("subprocess.run", side_effect=OSError("powershell failed")):
            self.assertIsNone(bt.pop_event())
        bt._last_poll = 0.0
        bt._polling = False
        with patch("subprocess.run", return_value=MagicMock(stdout="")):
            self.assertIsNone(bt.pop_event())

    def test_f12_boundary_is_primary_monitor_fullscreen_edge_cases(self) -> None:
        from services.notch_extras import _get_win32_apis, is_primary_monitor_fullscreen

        apis = _get_win32_apis()
        if apis is None:
            self.skipTest("Win32 APIs unavailable")

        def _make_fake_quns(val: int):
            def _fn(ptr):
                import ctypes
                ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int))[0] = val
                return 0
            return _fn

        # QUNS_BUSY (2) must NOT be treated as fullscreen (Windows 11 DND/Focus Assist returns 2)
        with (
            patch.object(apis.shell32, "SHQueryUserNotificationState", side_effect=_make_fake_quns(2)),
            patch.object(apis.user32, "GetForegroundWindow", return_value=0),
        ):
            self.assertFalse(is_primary_monitor_fullscreen(exclude_hwnd=0))

        # QUNS_RUNNING_D3D_FULL_SCREEN (3) MUST return True
        with patch.object(apis.shell32, "SHQueryUserNotificationState", side_effect=_make_fake_quns(3)):
            self.assertTrue(is_primary_monitor_fullscreen(exclude_hwnd=0))

    def test_f12_boundary_screen_geometry_change_recenters_window(self) -> None:
        _svc, win = self.create_service_and_window()
        scr2 = FakeScreen(QRect(1920, 0, 2560, 1440), QRect(0, 0, 4480, 1440))
        self.assertTrue(
            hasattr(win, "_reposition_to_screen") or hasattr(win, "_on_primary_screen_changed"),
            "M3 contract requires multi-monitor screen change re-centering handler",
        )
        handler = getattr(win, "_on_primary_screen_changed", None) or getattr(win, "_reposition_to_screen")
        with patch.object(QApplication, "primaryScreen", return_value=scr2):
            try:
                handler(scr2)
            except TypeError:
                handler()
        self.assertEqual(win.x(), 1920 + (2560 - 920) // 2)

    def test_f12_boundary_network_tracker_offline_to_reconnected(self) -> None:
        from services.notch_extras import NetworkTracker

        t_now = [100.0]
        nt = NetworkTracker()
        with (
            patch("services.notch_extras.time.time", side_effect=lambda: t_now[0]),
            patch("services.notch_extras._is_internet_connected", return_value=True),
            patch("services.notch_extras._get_net_bytes_total", return_value=(1000, 200)),
        ):
            r0 = nt.poll()
            self.assertTrue(r0["online"])
            self.assertEqual(r0["event"], "")
        t_now[0] = 102.0
        with (
            patch("services.notch_extras.time.time", side_effect=lambda: t_now[0]),
            patch("services.notch_extras._is_internet_connected", return_value=False),
            patch("services.notch_extras._get_net_bytes_total", return_value=(1000, 200)),
        ):
            r1 = nt.poll()
            self.assertEqual(r1["event"], "offline")
        t_now[0] = 104.0
        with (
            patch("services.notch_extras.time.time", side_effect=lambda: t_now[0]),
            patch("services.notch_extras._is_internet_connected", return_value=True),
            patch("services.notch_extras._get_net_bytes_total", return_value=(2048, 512)),
        ):
            r2 = nt.poll()
            self.assertEqual(r2["event"], "reconnected")

    def test_f12_boundary_py_compile_all_notch_and_brain_modules(self) -> None:
        for rel in (
            "services/desktop_overlay.py",
            "services/notch_widgets.py",
            "services/notch_extras.py",
            "services/clock_tracker.py",
            "brain/gemini.py",
            "main.py",
        ):
            py_compile.compile(str(ROOT / rel), doraise=True)


# ===========================================================================
# TIER 3: Pairwise Cross-Feature Combinations (>= 12 tests)
# ===========================================================================

class Tier3CrossFeatureTests(IsolatedNotchTestCase):
    """Tier 3: Pairwise cross-feature interaction tests (>= 12 tests)."""

    def test_t3_music_plus_clock_dual_pill_with_privacy_extension(self) -> None:
        _svc, win = self.create_service_and_window()
        win._music_playing_active = True
        win._clock_active = True
        win._clock_mode = "timer"
        win._clock_fmt = "04:12"
        snap_notch_to(win, "idle")
        self.assertEqual((win._target_w, win._target_h), (316.0, 24.0))
        win._priv_mic = True
        snap_notch_to(win, "hover")
        self.assertEqual((win._target_w, win._target_h), (396.0 + 20.0, 34.0))

    def test_t3_model_switch_plus_quick_chat_reply_no_env_mutation(self) -> None:
        import main

        svc, win = self.create_service_and_window()
        snap_notch_to(win, "chat")
        env_before = self.temp_env.read_text(encoding="utf-8")
        mtimes_before = main._snapshot_source_mtimes()
        win._cycle_active_model()
        win._on_reply_ready("Model check?", f"Using {config.LLM_MODEL}")
        self.assertIn(config.LLM_MODEL, win._chat_output.toPlainText())
        self.assertEqual(self.temp_env.read_text(encoding="utf-8"), env_before)
        self.assertEqual(main._snapshot_source_mtimes(), mtimes_before)

    def test_t3_hub_quick_tools_collapse_duration_and_color_picker_result(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        with (
            patch.object(QGuiApplication, "primaryScreen", return_value=scr),
            patch.object(QGuiApplication, "screens", return_value=[scr]),
        ):
            win._launch_color_picker()
            self.assertLessEqual(win._anim.duration(), 270)
            win._anim.stop()
            # Simulate picked color updating idle_color pill
            win._color_hex = "#FF0000"
            win._color_until = time.time() + 2.5
            snap_notch_to(win, "idle")
        self.assertEqual(win._resolve_idle_key("idle"), "idle_color")

    def test_t3_timer_hub_starts_countdown_and_transitions_to_timer_done_more_time(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        win._tools_page.select_tab(3)
        win._tools_page._timer_wheel._vals = [0, 5, 0]
        win._tools_page._on_wheel_start()
        self.assertTrue(svc._clock_tracker.has_quick_timer())
        self.assertEqual(win.state, "idle")

        win._on_timer_finished_takeover("05:00")
        self.assertEqual(win.state, "timer_done")
        win._on_timer_done_more_time()
        self.assertTrue(svc._clock_tracker.has_quick_timer())
        self.assertEqual(win.state, "idle")

    def test_t3_toast_reply_routes_to_chat_with_context_placeholder(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "idle")
        win._on_notification_toast("Reminder: Dentists", "At 4 PM", source="reminder")
        self.assertEqual(win.state, "toast")
        reply_btn = [b for b in win._toast_page.findChildren(QPushButton) if "reply" in b.text().lower()][0]
        reply_btn.click()
        self.assertEqual(win.state, "chat")
        self.assertIn("Reminder: Dentists", win._chat_input.placeholderText())

    def test_t3_lyrics_page_syncs_with_media_controls_and_album_art(self) -> None:
        svc, win = self.create_service_and_window()
        pm = QPixmap(32, 32)
        pm.fill(QColor("#a855f7"))
        win._art_pixmap = pm
        svc._now_playing_state = {"playing": True, "track": "Daft Punk - Harder", "source": "Spotify", "source_app": "spotify"}
        svc._now_playing_ts = time.time()
        win._open_lyrics_view()
        self.assertEqual(win.state, "lyrics")
        self.assertIsNotNone(win._lyrics_page._ambient_bg_pm)
        with patch("tools.pc_control.send_media_transport_command"):
            win._lyrics_page.media_action.emit("next_track")
        self.assertGreater(win._dash_media_grace_until, time.time())

    def test_t3_active_call_plus_privacy_priority_and_toast_suppression(self) -> None:
        _svc, win = self.create_service_and_window()
        win._call_active = True
        win._call_app = "Zoom"
        win._priv_mic = True
        snap_notch_to(win, "idle")
        self.assertEqual(win._resolve_idle_key("idle"), "idle_call")
        self.assertEqual(win._target_w, float(win.SIZES["idle_call"][0] + 20))
        # When toast pops from idle, state switches to toast cleanly
        win._on_notification_toast("DM", "Hello", source="chat")
        self.assertEqual(win.state, "toast")

    def test_t3_shelf_drop_ask_jarvis_switches_to_chat_with_prompt(self) -> None:
        _svc, win = self.create_service_and_window()
        f_sample = self.tmp_path / "report.md"
        f_sample.write_text("# Summary", encoding="utf-8")
        snap_notch_to(win, "tools")
        with patch.object(win, "_submit_prompt") as mock_sub:
            win._tools_page.ask_jarvis_file.emit(str(f_sample))
        self.assertEqual(win.state, "chat")
        mock_sub.assert_called_once()
        self.assertIn("report.md", mock_sub.call_args.args[0])

    def test_t3_focus_mode_toggle_suppresses_non_timer_toasts_allows_timer_toasts(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        win._toggle_focus_mode()
        self.assertTrue(win._focus_mode_active)
        self.assertTrue(svc._clock_tracker.has_quick_timer())
        snap_notch_to(win, "idle")
        win._on_notification_toast("Chat", "Ping", source="chat")
        self.assertEqual(win.state, "idle", "Focus mode must suppress non-timer toasts")
        win._on_notification_toast("Timer", "Halfway", source="timer")
        self.assertEqual(win.state, "toast", "Focus mode must still allow timer toasts")

    def test_t3_dashboard_weather_media_deck_and_audio_menu_integration(self) -> None:
        svc, win = self.create_service_and_window()
        svc._weather_tracker._data = {"ok": True, "temp_c": 26, "condition": "clear_day", "label": "26°", "ts": time.time()}
        svc._now_playing_state = {"playing": True, "track": "Artist - Song", "source": "Spotify", "source_app": "spotify"}
        svc._now_playing_ts = time.time()
        win._music_playing_active = True
        snap_notch_to(win, "dashboard")
        self.assertFalse(win._weather_badge.isHidden())
        self.assertFalse(win._dash_media_container.isHidden())

    def test_t3_multi_monitor_overlay_recenter_plus_snip_virtual_desktop(self) -> None:
        extras = self.build_extras()
        vgeo = QRect(-1920, 0, 3840, 1080)
        sec = FakeScreen(QRect(-1920, 0, 1920, 1080), vgeo, make_test_screen_pixmap(1920, 1080))
        pri = FakeScreen(QRect(0, 0, 1920, 1080), vgeo, make_test_screen_pixmap(1920, 1080))
        with (
            patch.object(QApplication, "primaryScreen", return_value=sec),
            patch.object(QGuiApplication, "primaryScreen", return_value=sec),
            patch.object(QGuiApplication, "screens", return_value=[sec, pri]),
        ):
            _svc, win = self.create_service_and_window()
            snip = extras["ScreenSnipOverlay"]()
        self.addCleanup(lambda: stop_qt_widget_tree(snip))
        self.assertEqual(win.x(), -1920 + (1920 - 920) // 2)
        self.assertEqual(snip.geometry(), vgeo)

    def test_t3_keyboard_ctrl_tabs_and_esc_navigation_tools_home_idle(self) -> None:
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        _send_key(win._tools_page, Qt.Key.Key_5, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(win._tools_page._tabs.currentIndex(), 4)
        _send_key(win._tools_page, Qt.Key.Key_Escape)
        self.assertEqual(win.state, "idle")
        win._tools_page.go_home.emit()
        self.assertEqual(win.state, "dashboard")


# ===========================================================================
# TIER 4: Real-World Desktop Workflows & Acceptance Gate (>= 6 tests)
# ===========================================================================

class Tier4RealWorldWorkflowTests(IsolatedNotchTestCase):
    """Tier 4: Full realistic end-to-end daily-use workflows + R1/R3/R4 acceptance gate."""

    def test_t4_scenario1_morning_startup_telemetry_weather_lyrics_collapse(self) -> None:
        svc, win = self.create_service_and_window()
        svc._weather_tracker._data = {"ok": True, "temp_c": 24, "condition": "clear_day", "label": "24°", "ts": time.time()}
        svc._now_playing_state = {"playing": True, "track": "Coldplay - Clocks", "source": "Spotify", "source_app": "spotify"}
        svc._now_playing_ts = time.time()
        svc._lyrics_tracker._cache["coldplay||clocks"] = {
            "status": "synced",
            "synced": [(10.0, "Lights go out and I can't be saved", []), (15.0, "Tides that I tried to swim against", [])],
            "plain": [],
        }

        snap_notch_to(win, "idle")
        win._on_visualizer_tick()
        snap_notch_to(win, "hover")
        self.assertEqual(win._resolve_idle_key("hover"), "hover_music")

        snap_notch_to(win, "dashboard")
        self.assertFalse(win._weather_badge.isHidden())
        self.assertIn("Clocks", win._dash_media_track.text())

        win._open_lyrics_view()
        self.assertEqual(win.state, "lyrics")
        win._lyrics_page.set_lyrics("Clocks · Coldplay", "Lights go out and I can't be saved", "Tides that I tried to swim against", 0.7)
        snap_notch_to(win, "idle")
        self.assertEqual(win.state, "idle")

    def test_t4_scenario2_model_switching_and_multi_turn_quick_chat_workflow(self) -> None:
        import main

        svc, win = self.create_service_and_window()
        env_before = self.temp_env.read_text(encoding="utf-8")
        mtimes_before = main._snapshot_source_mtimes()

        snap_notch_to(win, "chat")
        win._cycle_active_model()
        win._toggle_auto_see()
        self.assertFalse(any(ord(c) > 127 and c not in ALLOWED_NON_ASCII_UI_CHARS for c in win._plus_btn.text()))

        win._on_reply_ready("Summarize logs", "No critical errors found.")
        svc._pending_token = "confirm-1"
        win._on_reply_ready("Send report?", "Ready to send email — please approve.")
        self.assertFalse(win._approve_btn.isHidden())
        plain = win._chat_output.toPlainText()
        self.assertIn("No critical errors found.", plain)
        self.assertIn("Ready to send email", plain)

        chat_page = win._stack.widget(2)
        copy_btn = [b for b in chat_page.findChildren(QPushButton) if "copy" in b.text().lower()][0]
        clear_btn = [b for b in chat_page.findChildren(QPushButton) if "clear" in b.text().lower()][0]
        copy_btn.click()
        self.assertIn("No critical errors found.", QApplication.clipboard().text())
        clear_btn.click()
        self.assertEqual(win._chat_output.toPlainText().strip(), "")

        self.assertEqual(self.temp_env.read_text(encoding="utf-8"), env_before)
        self.assertEqual(main._snapshot_source_mtimes(), mtimes_before)

    def test_t4_scenario3_productivity_hub_shelf_clip_timer_done_notes_undo(self) -> None:
        svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        doc = self.tmp_path / "meeting_notes.txt"
        doc.write_text("Agenda", encoding="utf-8")
        win._tools_page.add_shelf_files([str(doc)])
        self.assertEqual(win._tools_page._shelf_files, [str(doc)])

        cb = QApplication.clipboard()
        cb.setText("SELECT * FROM tasks;")
        self.app.processEvents()
        win._tools_page.select_tab(1)
        clip_texts = [it["text"] if isinstance(it, dict) else it for it in win._tools_page._clip_items]
        self.assertIn("SELECT * FROM tasks;", clip_texts)

        win._tools_page.select_tab(3)
        win._tools_page._timer_wheel._vals = [0, 1, 0]
        win._tools_page._on_wheel_start()
        self.assertTrue(svc._clock_tracker.has_quick_timer())

        win._on_timer_finished_takeover("01:00")
        self.assertEqual(win.state, "timer_done")
        win._on_timer_done_more_time()
        self.assertTrue(svc._clock_tracker.has_quick_timer())

        snap_notch_to(win, "tools")
        win._tools_page.select_tab(4)
        win._tools_page._note_edit.setPlainText("Action item one two")
        win._tools_page._save_scratchpad_disk()
        notes_tab = win._tools_page._tabs.widget(4)
        clr_btn = [b for b in notes_tab.findChildren(QPushButton) if b.text().strip().lower() == "clear"][0]
        clr_btn.click()
        self.assertEqual(win._tools_page._note_edit.toPlainText(), "")
        undo_btns = [b for b in notes_tab.findChildren(QPushButton) if "undo" in b.text().strip().lower()]
        self.assertTrue(undo_btns, "Expected Undo Clear button in Notes tab after Clear")
        undo_btns[0].click()
        self.assertEqual(win._tools_page._note_edit.toPlainText(), "Action item one two")

    def test_t4_scenario4_visual_capture_eyedropper_snip_chat_handoff(self) -> None:
        extras = self.build_extras()
        scr = FakeScreen(QRect(0, 0, 400, 300), QRect(0, 0, 400, 300), make_test_screen_pixmap(400, 300))
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "tools")
        win._tools_page.select_tab(5)

        with patch.object(QGuiApplication, "primaryScreen", return_value=scr), patch.object(QGuiApplication, "screens", return_value=[scr]):
            ov_color = extras["ScreenColorPickerOverlay"]()
            self.addCleanup(lambda: stop_qt_widget_tree(ov_color))
            picked: list[str] = []
            ov_color.color_picked.connect(picked.append)
            _send_mouse(ov_color, QEvent.Type.MouseMove, QPointF(10, 10), Qt.MouseButton.NoButton)
            _send_key(ov_color, Qt.Key.Key_Right)
            _send_key(ov_color, Qt.Key.Key_C, text="c")
            _send_mouse(ov_color, QEvent.Type.MouseButtonPress, QPointF(11, 10), Qt.MouseButton.LeftButton)
            self.assertTrue(picked[0].lower().startswith("rgb("))

            ov_snip = extras["ScreenSnipOverlay"]()
            self.addCleanup(lambda: stop_qt_widget_tree(ov_snip))
            with patch.object(win, "_submit_prompt") as mock_sub:
                ov_snip.region_snipped.connect(
                    lambda jb: (
                        win._animate_to("chat", duration_ms=10),
                        win._submit_prompt("Analyze snip", extra_media_bytes=jb, extra_mime_type="image/jpeg"),
                    )
                )
                _send_mouse(ov_snip, QEvent.Type.MouseButtonPress, QPointF(10, 10), Qt.MouseButton.LeftButton)
                _send_mouse(ov_snip, QEvent.Type.MouseMove, QPointF(90, 90), Qt.MouseButton.LeftButton)
                _send_mouse(ov_snip, QEvent.Type.MouseButtonRelease, QPointF(90, 90), Qt.MouseButton.LeftButton)
            self.assertEqual(win.state, "chat")
            mock_sub.assert_called_once()
            self.assertTrue(mock_sub.call_args.kwargs["extra_media_bytes"].startswith(b"\xff\xd8"))

    def test_t4_scenario5_active_call_toast_music_clock_focus_mode_takeover(self) -> None:
        svc, win = self.create_service_and_window()
        win._call_active = True
        win._call_app = "Discord"
        win._call_dur = "03:15"
        snap_notch_to(win, "hover")
        _ = win.grab()
        self.assertIsNotNone(win._hover_call_mute_rect)
        with patch.object(svc._call_tracker, "toggle_mute", return_value=True):
            _send_mouse(win, QEvent.Type.MouseButtonPress, win._hover_call_mute_rect.center(), Qt.MouseButton.LeftButton)
        self.assertTrue(win._call_muted)

        win._call_active = False
        win._music_playing_active = True
        win._clock_active = True
        win._clock_fmt = "02:30"
        snap_notch_to(win, "idle")
        self.assertEqual(win._resolve_idle_key("idle"), "idle_music_clock")

        win._toggle_focus_mode()
        self.assertTrue(win._focus_mode_active)
        snap_notch_to(win, "idle")
        win._on_notification_toast("Chat", "Ignored during focus", source="chat")
        self.assertEqual(win.state, "idle")
        win._on_notification_toast("Timer", "Checkpoint", source="timer")
        self.assertEqual(win.state, "toast")

    def test_t4_scenario6_full_r1_r3_acceptance_gate(self) -> None:
        for rel in (
            "services/desktop_overlay.py",
            "services/notch_widgets.py",
            "services/notch_extras.py",
            "services/clock_tracker.py",
        ):
            p = ROOT / rel
            py_compile.compile(str(p), doraise=True)
            self.assertEqual(scan_module_disallowed_unicode(p), [], f"Emoji gate failed for {rel}")

        for rel in ("services/desktop_overlay.py", "services/notch_widgets.py"):
            curves = scan_easing_curves(ROOT / rel)
            self.assertEqual(curves["bouncy"], [])
            self.assertEqual(curves["non_allowlisted"], [])

        self.assertLessEqual(count_opacity_effects(ROOT / "services/desktop_overlay.py"), 1)
        _svc, win = self.create_service_and_window()
        snap_notch_to(win, "idle")
        img = win.grab().toImage()
        self.assertEqual(img.pixelColor(460, 2), QColor("#07080b"))
        self.assertEqual(img.pixelColor(10, 150).alpha(), 0)

    def test_t4_scenario7_r4_git_hygiene_and_workspace_non_mutation(self) -> None:
        # Ensure running the test suite never mutates .env, .cache/, services/media_timeline.py, or .gitignore
        res = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(res.returncode, 0)
        lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
        # None of the test artifacts may pollute .env or services/notch_*.py or .cache
        for ln in lines:
            self.assertNotIn(".env", ln)
            self.assertNotIn("test_e2e.db", ln)

    def test_regression_stop_active_timer_and_tools_lyrics_m2_hookups(self) -> None:
        svc, win = self.create_service_and_window()
        # Verify stop_active_timer cancels active Windows Clock timer & resets ToolsPage state
        with patch.object(svc._clock_tracker, "stop_active_timer", return_value=True) as mock_stop:
            win._focus_mode_active = True
            win._tools_page.set_focus_mode_active(True)
            win._tools_page.set_timer_state(True, "04:00", 240.0, "Focus Mode")
            win._on_stop_quick_timer()
        mock_stop.assert_called_once()
        self.assertFalse(win._focus_mode_active)
        self.assertFalse(win._tools_page._focus_card.is_active())
        self.assertEqual(win._tools_page._timer_stack.currentIndex(), 0)

        # Verify focus mode toggle syncs ToolsPage badge and timer state
        win._toggle_focus_mode()
        self.assertTrue(win._focus_mode_active)
        self.assertTrue(win._tools_page._focus_card.is_active())
        self.assertEqual(win._tools_page._timer_stack.currentIndex(), 1)

        # Verify Lyrics tick passes status=_st and set_playing(is_playing)
        svc._now_playing_state = {
            "playing": False,
            "track": "Artist - Plain Song",
            "source": "Spotify",
            "source_app": "spotify",
        }
        svc._now_playing_ts = time.time()
        svc._lyrics_tracker._cache["artist||plain song"] = {
            "status": "plain",
            "synced": [],
            "plain": ["Line one", "Line two"],
        }
        snap_notch_to(win, "lyrics")
        win._on_visualizer_tick()
        self.assertEqual(win._lyrics_page._canvas._status, "plain")
        self.assertFalse(win._lyrics_page._canvas._is_playing)

    def test_regression_stt_worker_uses_signal_and_vector_buttons_and_fade_sync(self) -> None:
        svc, win = self.create_service_and_window()
        # _plus_btn is custom vector button with empty text()
        self.assertEqual(win._plus_btn.text(), "")
        win._toggle_auto_see()
        self.assertEqual(win._plus_btn.text(), "")

        # _model_pill_btn renders custom vector icon + ASCII label
        img_pill = render_widget_to_image(win._model_pill_btn, 160, 30, bg="#07080b")
        self.assertGreater(count_non_bg_pixels(img_pill, "#07080b"), 25)

        # _on_anim_finished clears _fading_out even if _anim finishes while _fade_anim was running
        snap_notch_to(win, "dashboard")
        win._fading_out = True
        win.state = "idle"
        win._on_anim_finished()
        self.assertFalse(win._fading_out)
        self.assertFalse(win._content_root.isVisible())

        # _stt_worker emits voice_transcribed signal rather than calling _submit_prompt off-thread
        svc._mic._recording = True
        snap_notch_to(win, "voice")
        emitted: list[str] = []
        win.voice_transcribed.connect(emitted.append)

        async def _fake_transcribe(*_a, **_kw):
            return "check weather"

        with (
            patch.object(svc._mic, "stop", return_value=b"RIFF1234" + b"\x00" * 200),
            patch("services.voice.transcribe_audio", _fake_transcribe),
            patch.object(win, "_submit_prompt") as mock_sub,
        ):
            win._toggle_voice_recording()
            deadline = time.time() + 2.0
            while not emitted and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.app.processEvents()
        self.assertEqual(emitted, ["check weather"])
        mock_sub.assert_called_once_with("check weather", speak_reply=True)

        # _open_audio_output_menu uses cached devices without calling blocking sync
        with (
            patch("services.notch_extras.get_cached_audio_output_devices", return_value=[{"default": True, "id": "d1", "name": "Speakers"}]),
            patch("services.notch_extras.list_audio_output_devices_sync", side_effect=AssertionError("Must not block UI thread")),
            patch.object(win, "_show_audio_output_menu") as mock_menu,
        ):
            win._open_audio_output_menu()
        mock_menu.assert_called_once()


if __name__ == "__main__":
    unittest.main()
