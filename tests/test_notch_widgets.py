"""Comprehensive unit tests for Milestone M2 (`services/notch_widgets.py`)."""

from __future__ import annotations

import json
import py_compile
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage, QKeyEvent, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.notch_widgets import build_notch_extra_widgets


def _get_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _dummy_squircle(rect) -> QPainterPath:
    p = QPainterPath()
    p.addRoundedRect(rect, 18.0, 18.0)
    return p


def _count_non_bg_pixels(img: QImage, bg: QColor = QColor("#07080b")) -> int:
    bg_rgb = bg.rgb()
    cnt = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixel(x, y) != bg_rgb:
                cnt += 1
    return cnt


def _render_widget_to_image(widget: QWidget, w: int, h: int) -> QImage:
    widget.resize(w, h)
    widget.ensurePolished()
    if widget.layout() is not None:
        widget.layout().activate()
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor("#07080b"))
    widget.render(img)
    return img


class _FakeScreen:
    """Mock QScreen for deterministic multi-monitor picker & snip tests."""

    def __init__(self, geo: QRect, dpr: float, fill: QColor) -> None:
        self._geo = geo
        self._dpr = dpr
        self._fill = fill

    def geometry(self) -> QRect:
        return self._geo

    def devicePixelRatio(self) -> float:
        return self._dpr

    def grabWindow(self, _win_id: int = 0) -> QPixmap:
        pm = QPixmap(int(round(self._geo.width() * self._dpr)), int(round(self._geo.height() * self._dpr)))
        pm.setDevicePixelRatio(self._dpr)
        pm.fill(self._fill)
        return pm


class TestNotchWidgetsContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _get_qapp()
        cls.extras = build_notch_extra_widgets(_dummy_squircle)

    def test_factory_returns_exact_16_keys(self) -> None:
        expected = {
            "draw_hud_pill",
            "draw_battery_pill",
            "draw_download_pill",
            "draw_privacy_dots",
            "draw_bluetooth_pill",
            "draw_network_pill",
            "draw_lockkey_pill",
            "draw_call_pill",
            "draw_color_swatch_pill",
            "WeatherBadgeWidget",
            "NotchToolsPage",
            "NotchLyricsPage",
            "NotchToastPage",
            "NotchTimerDonePage",
            "ScreenColorPickerOverlay",
            "ScreenSnipOverlay",
        }
        self.assertEqual(set(self.extras.keys()), expected)

    def test_public_signals_and_methods_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tools_cls = self.extras["NotchToolsPage"]
            with (
                mock.patch.object(tools_cls, "_clipboard_path", return_value=td_path / "clip.json"),
                mock.patch.object(tools_cls, "_scratchpad_path", return_value=td_path / "note.txt"),
            ):
                tools = tools_cls()
                for attr in (
                    "go_home",
                    "ask_jarvis_file",
                    "start_quick_timer",
                    "stop_quick_timer",
                    "launch_color_picker",
                    "launch_screen_snip",
                    "toggle_focus_mode",
                    "select_tab",
                    "add_shelf_files",
                    "on_hidden",
                    "set_timer_state",
                    "set_focus_mode_active",
                    "is_mirror_active",
                ):
                    self.assertTrue(hasattr(tools, attr), f"NotchToolsPage missing {attr}")
                self.assertTrue(hasattr(tools._mirror, "_active"))

        lyrics = self.extras["NotchLyricsPage"]()
        for attr in (
            "go_home",
            "focus_player",
            "media_action",
            "set_album_pixmap",
            "set_lyrics",
            "set_playing",
            "sync_offset_sec",
            "_ambient_bg_pm",
        ):
            self.assertTrue(hasattr(lyrics, attr), f"NotchLyricsPage missing {attr}")

        toast = self.extras["NotchToastPage"]()
        for attr in ("reply_clicked", "dismiss_clicked", "set_toast"):
            self.assertTrue(hasattr(toast, attr), f"NotchToastPage missing {attr}")

        tdone = self.extras["NotchTimerDonePage"]()
        for attr in ("dismiss_clicked", "more_time_clicked", "start_alarm", "stop_alarm"):
            self.assertTrue(hasattr(tdone, attr), f"NotchTimerDonePage missing {attr}")


class TestNotchWidgetBounds(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _get_qapp()
        cls.extras = build_notch_extra_widgets(_dummy_squircle)

    def test_tools_page_bounds_across_all_6_tabs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tools_cls = self.extras["NotchToolsPage"]
            long_file = td_path / ("very_long_document_name_" * 4 + ".pdf")
            long_file.write_text("data", encoding="utf-8")
            with (
                mock.patch.object(tools_cls, "_clipboard_path", return_value=td_path / "clip.json"),
                mock.patch.object(tools_cls, "_scratchpad_path", return_value=td_path / "note.txt"),
            ):
                tools = tools_cls()
                tools.add_shelf_files([str(long_file)])
                QApplication.clipboard().setText("X" * 160)
                tools._on_clipboard_changed()
                tools._note_edit.setPlainText("A long scratchpad line " * 10)
                tools.set_timer_state(True, "24:59", 1499.0, "Long Pomodoro Focus Session Label " * 2)
                for tab_idx in range(6):
                    tools.select_tab(tab_idx)
                    msh = tools.minimumSizeHint()
                    self.assertLessEqual(msh.width(), 572, f"Tab {tab_idx} width {msh.width()} > 572")
                    self.assertLessEqual(msh.height(), 230, f"Tab {tab_idx} height {msh.height()} > 230")
                tools.on_hidden()

    def test_lyrics_page_bounds(self) -> None:
        lyrics = self.extras["NotchLyricsPage"]()
        lyrics.set_lyrics(
            "An Extremely Long Track Title That Would Overflow Without Elision · Artist Name",
            "Supercalifragilisticexpialidocious chorus lyric line that keeps going on and on forever",
            "Another really long upcoming line that must be cleanly elided",
            0.5,
            0.7,
        )
        msh = lyrics.minimumSizeHint()
        self.assertLessEqual(msh.width(), 532)
        self.assertLessEqual(msh.height(), 198)

    def test_toast_page_bounds_with_and_without_reply(self) -> None:
        toast = self.extras["NotchToastPage"]()
        for src in ("telegram", "timer"):
            toast.set_toast(
                "Very Long Notification Title " * 4,
                "Detailed notification body text that goes way beyond 376 pixels " * 3,
                src,
            )
            msh = toast.minimumSizeHint()
            self.assertLessEqual(msh.width(), 376, f"source={src} width={msh.width()} > 376")
            self.assertLessEqual(msh.height(), 62, f"source={src} height={msh.height()} > 62")

    def test_timer_done_page_bounds(self) -> None:
        tdone = self.extras["NotchTimerDonePage"]()
        with mock.patch.object(tdone, "_play_chime_once"):
            tdone.start_alarm("Very Long Deep Work Pomodoro Session Name " * 2)
        msh = tdone.minimumSizeHint()
        tdone.stop_alarm()
        self.assertLessEqual(msh.width(), 392)
        self.assertLessEqual(msh.height(), 62)


class TestVectorPaintersRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _get_qapp()
        cls.extras = build_notch_extra_widgets(_dummy_squircle)

    def _paint_and_check(self, fn) -> QImage:
        img = QImage(260, 40, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor("#07080b"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        res = fn(p)
        p.end()
        self.assertGreater(_count_non_bg_pixels(img), 20)
        return img, res

    def test_all_9_idle_painters_render_non_empty(self) -> None:
        self._paint_and_check(lambda p: self.extras["draw_hud_pill"](p, 0.0, 196.0, 196.0, 26.0, "volume", 100, False))
        self._paint_and_check(lambda p: self.extras["draw_hud_pill"](p, 0.0, 196.0, 196.0, 26.0, "volume", 0, True))
        self._paint_and_check(lambda p: self.extras["draw_hud_pill"](p, 0.0, 196.0, 196.0, 26.0, "brightness", 72, False))
        self._paint_and_check(lambda p: self.extras["draw_battery_pill"](p, 0.0, 180.0, 180.0, 26.0, 100, True))
        self._paint_and_check(lambda p: self.extras["draw_battery_pill"](p, 0.0, 180.0, 180.0, 26.0, 9, False))
        self._paint_and_check(lambda p: self.extras["draw_download_pill"](p, 0.0, 220.0, 220.0, 26.0, "downloading", "installer_v2_final.zip", "48%", 1.2))
        self._paint_and_check(lambda p: self.extras["draw_download_pill"](p, 0.0, 220.0, 220.0, 26.0, "done", "report.pdf", "Done", 0.0))
        self._paint_and_check(lambda p: self.extras["draw_privacy_dots"](p, 100.0, 16.0, True, True, True))
        self._paint_and_check(lambda p: self.extras["draw_privacy_dots"](p, 100.0, 16.0, True, False, False))
        self._paint_and_check(lambda p: self.extras["draw_bluetooth_pill"](p, 0.0, 210.0, 210.0, 26.0, "AirPods Pro 2", True, 85))
        self._paint_and_check(lambda p: self.extras["draw_bluetooth_pill"](p, 0.0, 210.0, 210.0, 26.0, "Keychron K2", False, -1))
        self._paint_and_check(lambda p: self.extras["draw_network_pill"](p, 0.0, 190.0, 190.0, 26.0, True))
        self._paint_and_check(lambda p: self.extras["draw_network_pill"](p, 0.0, 190.0, 190.0, 26.0, False))
        self._paint_and_check(lambda p: self.extras["draw_lockkey_pill"](p, 0.0, 150.0, 150.0, 26.0, "CAPS", True))
        _img_call, mute_r = self._paint_and_check(
            lambda p: self.extras["draw_call_pill"](p, 0.0, 220.0, 220.0, 34.0, "Discord", "12:34", False, 0.5, True, False, [0.4, 0.7, 0.9, 0.5, 0.6, 0.3])
        )
        self.assertIsNotNone(mute_r)

        # Color swatch parsing for #HEX, rgb(), hsl()
        for col_str in ("#FF00AA", "rgb(255, 0, 170)", "hsl(320, 100%, 50%)"):
            img_c, _ = self._paint_and_check(lambda p, cs=col_str: self.extras["draw_color_swatch_pill"](p, 0.0, 168.0, 168.0, 25.0, cs))
            swatch_px = img_c.pixelColor(15, 12)
            self.assertGreater(swatch_px.red(), 180, f"{col_str} did not parse red channel accurately: {swatch_px}")

    def test_weather_badge_all_conditions_and_dynamic_width(self) -> None:
        wb = self.extras["WeatherBadgeWidget"]()
        for cond, lbl in (
            ("clear_day", "27°"),
            ("clear_night", "18°"),
            ("cloudy", "21°"),
            ("rain", "16°"),
            ("snow", "-104°"),
            ("storm", "24°"),
        ):
            wb.set_weather(True, cond, lbl)
            self.assertGreaterEqual(wb.width(), 46)
            img = _render_widget_to_image(wb, wb.width(), wb.height())
            self.assertGreater(_count_non_bg_pixels(img), 15)

    def test_widget_pages_render_without_exceptions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tools_cls = self.extras["NotchToolsPage"]
            with (
                mock.patch.object(tools_cls, "_clipboard_path", return_value=td_path / "clip.json"),
                mock.patch.object(tools_cls, "_scratchpad_path", return_value=td_path / "note.txt"),
            ):
                tools = tools_cls()
                for idx in range(6):
                    tools.select_tab(idx)
                    img = _render_widget_to_image(tools, 572, 230)
                    self.assertGreater(_count_non_bg_pixels(img), 50)
                tools.on_hidden()

        lyrics = self.extras["NotchLyricsPage"]()
        for st, line in (
            ("synced", "One two three four five six seven eight nine ten eleven twelve thirteen"),
            ("plain", "Plain line one\nPlain line two"),
            ("loading", "Searching lyrics..."),
        ):
            lyrics.set_lyrics("Song · Artist", line, "Next line", 0.45, 0.6, status=st)
            img = _render_widget_to_image(lyrics, 532, 198)
            self.assertGreater(_count_non_bg_pixels(img), 50)

        toast = self.extras["NotchToastPage"]()
        toast.set_toast("Telegram", "Ping!", "telegram")
        self.assertGreater(_count_non_bg_pixels(_render_widget_to_image(toast, 376, 62)), 30)

        tdone = self.extras["NotchTimerDonePage"]()
        with mock.patch.object(tdone, "_play_chime_once"):
            tdone.start_alarm("Timer")
        self.assertGreater(_count_non_bg_pixels(_render_widget_to_image(tdone, 392, 62)), 30)
        tdone.stop_alarm()


class TestNotchToolsPageBehavior(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _get_qapp()
        cls.extras = build_notch_extra_widgets(_dummy_squircle)

    def _make_isolated_tools(self, td_path: Path):
        tools_cls = self.extras["NotchToolsPage"]
        with (
            mock.patch.object(tools_cls, "_clipboard_path", return_value=td_path / "clip.json"),
            mock.patch.object(tools_cls, "_scratchpad_path", return_value=td_path / "note.txt"),
        ):
            tools = tools_cls()
        # Keep instance bound to temp paths after __init__ too
        tools._clipboard_path = lambda: td_path / "clip.json"  # type: ignore[method-assign]
        tools._scratchpad_path = lambda: td_path / "note.txt"  # type: ignore[method-assign]
        return tools

    def test_shelf_drag_drop_and_ask_jarvis(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            f1 = td_path / "sample_report_with_long_filename.txt"
            f1.write_text("hello", encoding="utf-8")
            tools = self._make_isolated_tools(td_path)

            md = QMimeData()
            md.setUrls([QUrl.fromLocalFile(str(f1))])
            enter_ev = QDragEnterEvent(QPoint(20, 20), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            tools._shelf_box.dragEnterEvent(enter_ev)
            self.assertTrue(enter_ev.isAccepted())
            drop_ev = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            tools._shelf_box.dropEvent(drop_ev)
            self.assertIn(str(f1), tools._shelf_files)

            asked: list[str] = []
            tools.ask_jarvis_file.connect(asked.append)
            drop_j = QDropEvent(QPointF(20, 20), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            tools._jarvis_drop.dropEvent(drop_j)
            self.assertEqual(asked, [str(f1)])

    def test_clipboard_persistence_pin_remove_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            cb = QApplication.clipboard()
            cb.setText("initial_clip")
            tools = self._make_isolated_tools(td_path)
            tools._toggle_pin_clip("initial_clip")
            for i in range(18):
                cb.setText(f"entry_{i}")
                tools._on_clipboard_changed()

            self.assertLessEqual(len(tools._clip_items), 15)
            # Pinned item stays at index 0 and survives 18-item FIFO eviction
            self.assertEqual(tools._clip_items[0]["text"], "initial_clip")
            self.assertTrue(tools._clip_items[0]["pinned"])

            # Verify JSON persisted to temp file and reloads cleanly
            saved = json.loads((td_path / "clip.json").read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["text"], "initial_clip")

            # Clear All removes unpinned first, keeps pinned
            tools._clear_clipboard_history()
            self.assertEqual([it["text"] for it in tools._clip_items], ["initial_clip"])

            # Remove pinned item -> empty state
            tools._remove_clip_item("initial_clip")
            self.assertEqual(tools._clip_items, [])
            self.assertEqual(tools._clip_stack.currentIndex(), 0)

    def test_mirror_stop_camera_and_is_mirror_active(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tools = self._make_isolated_tools(Path(td))
            fake_cam = mock.MagicMock()
            fake_sess = mock.MagicMock()
            fake_sink = mock.MagicMock()
            tools._mirror._camera = fake_cam
            tools._mirror._session = fake_sess
            tools._mirror._sink = fake_sink
            tools._mirror._active = True
            self.assertTrue(tools.is_mirror_active())

            tools.on_hidden()
            self.assertFalse(tools.is_mirror_active())
            self.assertFalse(tools._mirror._active)
            fake_cam.stop.assert_called_once()
            fake_sess.setCamera.assert_called_with(None)
            fake_sess.setVideoSink.assert_called_with(None)
            fake_cam.deleteLater.assert_called_once()
            fake_sess.deleteLater.assert_called_once()
            fake_sink.deleteLater.assert_called_once()

    def test_timer_presets_live_state_and_zero_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tools = self._make_isolated_tools(Path(td))
            started: list[tuple[int, str]] = []
            stopped: list[bool] = []
            tools.start_quick_timer.connect(lambda s, l: started.append((s, l)))
            tools.stop_quick_timer.connect(lambda: stopped.append(True))

            # Zero-duration guard
            tools._timer_wheel.set_duration(0, 0, 0)
            tools._on_wheel_start()
            self.assertEqual(started, [])
            self.assertFalse(tools._timer_hint_lbl.isHidden())

            # Preset start
            tools._on_preset_start(5)
            self.assertEqual(started[-1], (300, "5m Timer"))

            # Live countdown state +1m & Stop
            tools.set_timer_state(True, "04:50", 290.0, "Focus Sprint")
            self.assertEqual(tools._timer_stack.currentIndex(), 1)
            tools._on_add_one_minute()
            self.assertEqual(started[-1], (350, "Focus Sprint"))
            tools.set_timer_state(False)
            self.assertEqual(tools._timer_stack.currentIndex(), 0)

    def test_notes_word_count_undo_clear_and_copy_reset(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tools = self._make_isolated_tools(Path(td))
            tools._note_edit.setPlainText("Hello JARVIS")
            tools._save_scratchpad_disk()
            self.assertIn("12 chars", tools._note_status.text())
            self.assertIn("2 words", tools._note_status.text())

            tools._on_clear_or_undo_note()
            self.assertEqual(tools._note_edit.toPlainText(), "")
            self.assertEqual(tools._btn_note_clr.text(), "Undo Clear")

            tools._on_clear_or_undo_note()
            self.assertEqual(tools._note_edit.toPlainText(), "Hello JARVIS")
            self.assertEqual(tools._btn_note_clr.text(), "Clear")

            tools._copy_scratchpad()
            self.assertEqual(tools._note_status.text(), "Copied to clipboard!")
            tools._reset_note_copy_status()
            self.assertIn("saved", tools._note_status.text())

    def test_focus_mode_badge_and_keyboard_shortcuts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tools = self._make_isolated_tools(Path(td))
            tools.set_focus_mode_active(True)
            self.assertTrue(tools._focus_card.is_active())
            tools.set_focus_mode_active(False)
            self.assertFalse(tools._focus_card.is_active())

            # Ctrl+4 -> tab index 3 (Timer)
            ev_ctrl4 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_4, Qt.KeyboardModifier.ControlModifier)
            tools.keyPressEvent(ev_ctrl4)
            self.assertEqual(tools._tabs.currentIndex(), 3)

            # Standalone Esc -> emits go_home
            homes: list[bool] = []
            tools.go_home.connect(lambda: homes.append(True))
            ev_esc = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
            tools.keyPressEvent(ev_esc)
            self.assertEqual(homes, [True])

            # Parented Esc -> ignored so NotchOverlayWindow handles Esc-to-idle
            parent_w = QWidget()
            tools.setParent(parent_w)
            ev_esc2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
            tools.keyPressEvent(ev_esc2)
            self.assertFalse(ev_esc2.isAccepted())


class TestLyricsToastTimerDoneAndPickers(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _get_qapp()
        cls.extras = build_notch_extra_widgets(_dummy_squircle)

    def test_lyrics_controls_and_sync_offset(self) -> None:
        lyrics = self.extras["NotchLyricsPage"]()
        actions: list[str] = []
        lyrics.media_action.connect(actions.append)
        lyrics.set_playing(False)
        self.assertFalse(lyrics._play_btn._is_playing)
        lyrics.set_playing(True)
        self.assertTrue(lyrics._play_btn._is_playing)
        lyrics._play_btn.click()
        self.assertEqual(actions, ["play_pause"])

        for _ in range(30):
            lyrics._nudge_offset(0.25)
        self.assertLessEqual(lyrics.sync_offset_sec, 5.0)
        pm = QPixmap(64, 64)
        pm.fill(QColor("#38bdf8"))
        lyrics.set_album_pixmap(pm)
        self.assertIsNotNone(lyrics._ambient_bg_pm)
        lyrics.set_album_pixmap(None)
        self.assertIsNone(lyrics._ambient_bg_pm)

    def test_toast_reply_visibility_by_source(self) -> None:
        toast = self.extras["NotchToastPage"]()
        for src in ("timer", "clock", "focus", "system", "info"):
            toast.set_toast("Title", "Body", src)
            self.assertTrue(toast._btn_reply.isHidden(), f"Reply should be hidden for {src}")
        for src in ("chat", "telegram", "reminder", "alert", "email", "message", "JARVIS"):
            toast.set_toast("Title", "Body", src)
            self.assertFalse(toast._btn_reply.isHidden(), f"Reply should be visible for {src}")

    def test_timer_done_stop_alarm_and_wav_cache_skip(self) -> None:
        tdone = self.extras["NotchTimerDonePage"]()
        fake_fx = mock.MagicMock()
        tdone._chime_fx = fake_fx
        tdone.start_alarm("Tea")
        self.assertTrue(tdone._chime_timer.isActive())
        tdone.stop_alarm()
        self.assertFalse(tdone._chime_timer.isActive())
        fake_fx.stop.assert_called_once()

        # Rebuilding extras should NOT rewrite existing WAV cache files
        tick_wav = ROOT / ".cache" / "ios_wheel_tick_v2.wav"
        chime_wav = ROOT / ".cache" / "ios_timer_chime.wav"
        self.assertTrue(tick_wav.exists())
        self.assertTrue(chime_wav.exists())
        t_tick = tick_wav.stat().st_mtime_ns
        t_chime = chime_wav.stat().st_mtime_ns
        build_notch_extra_widgets(_dummy_squircle)
        self.assertEqual(tick_wav.stat().st_mtime_ns, t_tick)
        self.assertEqual(chime_wav.stat().st_mtime_ns, t_chime)

    def test_color_picker_multimonitor_clamping_nudge_and_format_cycle(self) -> None:
        s1 = _FakeScreen(QRect(-1920, 0, 1920, 1080), 1.0, QColor("#112233"))
        s2 = _FakeScreen(QRect(0, 0, 1920, 1080), 1.5, QColor("#FF00AA"))
        with mock.patch("PySide6.QtGui.QGuiApplication.screens", return_value=[s1, s2]):
            ov = self.extras["ScreenColorPickerOverlay"]()
            self.assertEqual(ov.geometry(), QRect(-1920, 0, 3840, 1080))
            ov.start_capture(show=False)

            # Sample left monitor (#112233) & right monitor (#FF00AA)
            _c1, hx1 = ov._sample_hex(QPointF(200.0, 200.0))
            _c2, hx2 = ov._sample_hex(QPointF(2100.0, 200.0))
            self.assertEqual(hx1, "#112233")
            self.assertEqual(hx2, "#FF00AA")

            # Format cycle C -> rgb -> hsl -> hex & Enter pick
            picked: list[str] = []
            ov.color_picked.connect(picked.append)
            ov._cur_pt = QPointF(2100.0, 200.0)
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.NoModifier))
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier))
            self.assertEqual(ov._cur_pt.x(), 2110.0)
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
            self.assertEqual(picked, ["rgb(255, 0, 170)"])

            # Cycle to HSL
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.NoModifier))
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
            self.assertTrue(picked[-1].startswith("hsl("))

            # 4-edge clamping on monitor 2 (local x in 1920..3840, y in 0..1080)
            for corner in (
                QPointF(1922.0, 2.0),
                QPointF(3838.0, 2.0),
                QPointF(1922.0, 1078.0),
                QPointF(3838.0, 1078.0),
            ):
                ov._cur_pt = corner
                img = QImage(3840, 1080, QImage.Format.Format_ARGB32_Premultiplied)
                # Paint directly to inspect clamped rects without allocating huge screen
                p = QPainter(img)
                p.end()
                ov.resize(3840, 1080)
                ov.render(img, QPoint(), ov.rect())
                m2_local = QRect(1920, 0, 1920, 1080)
                self.assertTrue(m2_local.contains(ov._last_loupe_rect.toRect()), f"Loupe escaped at {corner}: {ov._last_loupe_rect}")
                self.assertTrue(m2_local.contains(ov._last_pill_rect.toRect()), f"Pill escaped at {corner}: {ov._last_pill_rect}")

    def test_snip_overlay_multimonitor_nudge_and_finalize(self) -> None:
        s1 = _FakeScreen(QRect(0, 0, 800, 600), 1.0, QColor("#224466"))
        s2 = _FakeScreen(QRect(800, 0, 800, 600), 1.0, QColor("#884422"))
        with mock.patch("PySide6.QtGui.QGuiApplication.screens", return_value=[s1, s2]):
            ov = self.extras["ScreenSnipOverlay"]()
            self.assertEqual(ov.geometry(), QRect(0, 0, 1600, 600))
            ov._start_pt = QPointF(820.0, 20.0)
            ov._end_pt = QPointF(850.0, 50.0)
            # Nudge +10px right, +1px down
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier))
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
            self.assertEqual(ov._end_pt, QPointF(860.0, 51.0))

            snips: list[bytes] = []
            ov.region_snipped.connect(snips.append)
            ov.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
            self.assertEqual(len(snips), 1)
            self.assertGreater(len(snips[0]), 100)

            # Tiny <12px drag cancels
            cancelled: list[bool] = []
            ov.cancelled.connect(lambda: cancelled.append(True))
            ov._start_pt = QPointF(10.0, 10.0)
            ov._end_pt = QPointF(15.0, 15.0)
            ov._finalize_snip()
            self.assertEqual(cancelled, [True])


class TestNotchWidgetsR3Compliance(unittest.TestCase):
    def test_py_compile_and_r3_static_constraints(self) -> None:
        nw_path = ROOT / "services" / "notch_widgets.py"
        py_compile.compile(str(nw_path), doraise=True)
        src = nw_path.read_text(encoding="utf-8")

        self.assertNotIn("OutBack", src)
        self.assertNotIn("InOutBack", src)
        self.assertNotIn("QGraphicsOpacityEffect", src)
        self.assertNotIn('QFont("SF Pro Display"', src)

        # Zero Unicode emojis (astral blocks + dingbats/misc symbols emojis)
        emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]")
        found = [ch for ch in emoji_re.findall(src) if ch != "♪"]
        self.assertEqual(found, [], f"Unexpected emoji/symbol chars found: {found}")


if __name__ == "__main__":
    unittest.main()
