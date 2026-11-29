"""Shared offscreen Qt harness, isolation fixtures, QImage helpers, and R3 static scanners."""

from __future__ import annotations

import ast
import os
import re
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch

# Must be set before any PySide6 QtWidgets import
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QRegion  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import config  # noqa: E402
from database.repository import DatabaseRepository  # noqa: E402


# UI punctuation/symbol glyphs explicitly allowed in notch UI strings (zero emojis)
ALLOWED_NON_ASCII_UI_CHARS = frozenset("×←→↗−♪°·—…•●↓")


def get_qapp() -> QApplication:
    """Return the singleton QApplication instance configured for offscreen testing."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def make_squircle_path(rect: QRectF, n: float = 4.6, steps: int = 72) -> QPainterPath:
    """Build a continuous-curvature superellipse squircle matching desktop_overlay.py."""
    import math

    cx = rect.center().x()
    cy = rect.center().y()
    rx = rect.width() / 2.0
    ry = rect.height() / 2.0
    exp = 2.0 / n
    path = QPainterPath()
    for i in range(steps):
        t = (2.0 * math.pi * i) / steps
        ct = math.cos(t)
        st = math.sin(t)
        x = cx + rx * math.copysign(abs(ct) ** exp, ct)
        y = cy + ry * math.copysign(abs(st) ** exp, st)
        if i == 0:
            path.moveTo(x, y)
        else:
            path.lineTo(x, y)
    path.closeSubpath()
    return path


class DummySoundEffect:
    """In-memory QSoundEffect stub that tracks parenting and play() calls without audio hardware."""

    instances: list["DummySoundEffect"] = []

    def __init__(self, parent: Any = None) -> None:
        self._parent = parent
        self._source: Any = None
        self._volume: float = 1.0
        self.play_count: int = 0
        DummySoundEffect.instances.append(self)

    def parent(self) -> Any:
        return self._parent

    def setSource(self, source: Any) -> None:
        self._source = source

    def source(self) -> Any:
        return self._source

    def setVolume(self, vol: float) -> None:
        self._volume = float(vol)

    def volume(self) -> float:
        return self._volume

    def play(self) -> None:
        self.play_count += 1

    def stop(self) -> None:
        pass


class FakeScreen:
    """Deterministic offscreen QScreen double supporting single & multi-monitor virtual geometry."""

    def __init__(
        self,
        geo: QRect | None = None,
        virtual_geo: QRect | None = None,
        pixmap: QPixmap | None = None,
        dpr: float = 1.0,
    ) -> None:
        self._geo = geo or QRect(0, 0, 1920, 1080)
        self._vgeo = virtual_geo or self._geo
        self._dpr = float(dpr)
        if pixmap is not None:
            self._pm = pixmap
        else:
            self._pm = make_test_screen_pixmap(
                self._vgeo.width(), self._vgeo.height(), dpr=self._dpr
            )

    def geometry(self) -> QRect:
        return QRect(self._geo)

    def virtualGeometry(self) -> QRect:
        return QRect(self._vgeo)

    def devicePixelRatio(self) -> float:
        return self._dpr

    def grabWindow(
        self,
        _wid: int = 0,
        x: int = 0,
        y: int = 0,
        w: int = -1,
        h: int = -1,
    ) -> QPixmap:
        if w <= 0 or h <= 0:
            return QPixmap(self._pm)
        # Support virtual coordinates offset from virtualGeometry().topLeft()
        vx0 = self._vgeo.x()
        vy0 = self._vgeo.y()
        lx = int(round((x - vx0) * self._dpr))
        ly = int(round((y - vy0) * self._dpr))
        lw = max(1, int(round(w * self._dpr)))
        lh = max(1, int(round(h * self._dpr)))
        sub = self._pm.copy(lx, ly, lw, lh)
        sub.setDevicePixelRatio(self._dpr)
        return sub


def make_test_screen_pixmap(width: int = 1920, height: int = 1080, dpr: float = 1.0) -> QPixmap:
    """Create a synthetic screen pixmap with distinct solid color quadrants."""
    pw = max(2, int(round(width * dpr)))
    ph = max(2, int(round(height * dpr)))
    pm = QPixmap(pw, ph)
    pm.fill(QColor("#123456"))
    p = QPainter(pm)
    p.fillRect(0, 0, pw // 2, ph // 2, QColor("#FF0000"))
    p.fillRect(pw // 2, 0, pw - pw // 2, ph // 2, QColor("#00FF00"))
    p.fillRect(0, ph // 2, pw // 2, ph - ph // 2, QColor("#0000FF"))
    p.fillRect(pw // 2, ph // 2, pw - pw // 2, ph - ph // 2, QColor("#FFFFFF"))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def create_canvas_image(w: int, h: int, bg: str | None = "#07080b") -> QImage:
    """Allocate an ARGB32_Premultiplied QImage filled with bg (or transparent if bg is None)."""
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    if bg is None:
        img.fill(Qt.GlobalColor.transparent)
    else:
        img.fill(QColor(bg))
    return img


def render_painter_fn(
    w: int,
    h: int,
    draw_fn: Callable[[QPainter], Any],
    bg: str = "#07080b",
) -> tuple[QImage, Any]:
    """Execute a QPainter draw helper onto a QImage and return (img, result)."""
    img = create_canvas_image(w, h, bg=bg)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    try:
        res = draw_fn(p)
    finally:
        p.end()
    return img, res


def render_widget_to_image(
    widget: QWidget,
    w: int | None = None,
    h: int | None = None,
    bg: str | None = "#07080b",
) -> QImage:
    """Resize if requested and render a QWidget deterministically onto a QImage."""
    app = get_qapp()
    if w is not None and h is not None:
        widget.resize(w, h)
    app.processEvents()
    tw = max(1, widget.width())
    th = max(1, widget.height())
    img = create_canvas_image(tw, th, bg=bg)
    if bg is not None:
        widget.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    else:
        widget.render(img)
    return img


def count_non_bg_pixels(img: QImage, bg: str = "#07080b", tolerance: int = 4) -> int:
    """Count pixels whose RGB differs from bg by more than tolerance."""
    bg_col = QColor(bg)
    br, bg_g, bb = bg_col.red(), bg_col.green(), bg_col.blue()
    count = 0
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() == 0:
                continue
            if (
                abs(c.red() - br) > tolerance
                or abs(c.green() - bg_g) > tolerance
                or abs(c.blue() - bb) > tolerance
            ):
                count += 1
    return count


def has_color_near(img: QImage, rgb: tuple[int, int, int], tolerance: int = 25) -> bool:
    """Return True if any opaque pixel in img is within tolerance of rgb."""
    tr, tg, tb = rgb
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() < 20:
                continue
            if (
                abs(c.red() - tr) <= tolerance
                and abs(c.green() - tg) <= tolerance
                and abs(c.blue() - tb) <= tolerance
            ):
                return True
    return False


def stop_qt_widget_tree(root: QWidget) -> None:
    """Deterministically stop all QVariantAnimations and QTimers under root and deleteLater."""
    app = get_qapp()
    for anim in root.findChildren(QVariantAnimation):
        anim.stop()
    for timer in root.findChildren(QTimer):
        timer.stop()
    if hasattr(root, "_tools_page"):
        try:
            root._tools_page.on_hidden()  # type: ignore[attr-defined]
        except Exception:
            pass
    if hasattr(root, "_timer_done_page"):
        try:
            root._timer_done_page.stop_alarm()  # type: ignore[attr-defined]
        except Exception:
            pass
    if hasattr(root, "on_hidden"):
        try:
            root.on_hidden()  # type: ignore[attr-defined]
        except Exception:
            pass
    if hasattr(root, "stop_alarm"):
        try:
            root.stop_alarm()  # type: ignore[attr-defined]
        except Exception:
            pass
    root.close()
    root.deleteLater()
    app.processEvents()


def snap_notch_to(win: Any, state_name: str) -> None:
    """Transition _DynamicNotchWindow to state_name and settle geometry/opacity synchronously."""
    app = get_qapp()
    win._animate_to(state_name, duration_ms=10)
    win._anim.stop()
    win._fade_anim.stop()
    win._fading_out = False
    if hasattr(win, "_media_panel_anim"):
        win._media_panel_anim.stop()
    tw = float(getattr(win, "_target_w", win._notch_w))
    th = float(getattr(win, "_target_h", win._notch_h))
    win._update_notch_frame(tw, th)
    if win.state in win.EXPANDED_STATES:
        win._opacity_effect.setOpacity(1.0)
        win._content_root.show()
    else:
        win._opacity_effect.setOpacity(0.0)
        win._content_root.hide()
    app.processEvents()


class IsolatedNotchTestCase(unittest.TestCase):
    """Base TestCase providing isolated temp dir, DB, .cache, clipboard, and zero-leak Qt harness."""

    def setUp(self) -> None:
        super().setUp()
        self.app = get_qapp()
        self._stack = ExitStack()
        self.addCleanup(self._stack.close)

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tmp_path = Path(self.tmp.name)
        (self.tmp_path / "services").mkdir(parents=True, exist_ok=True)
        (self.tmp_path / ".cache").mkdir(parents=True, exist_ok=True)
        self.temp_env = self.tmp_path / ".env"
        self.temp_env.write_text(
            f"LLM_MODEL={config.LLM_MODEL}\n"
            f"LLM_FAST_MODEL={config.LLM_FAST_MODEL}\n"
            f"LLM_DEEP_MODEL={config.LLM_DEEP_MODEL}\n",
            encoding="utf-8",
        )

        # Save & isolate host clipboard
        cb = QApplication.clipboard()
        self._saved_clip_text = cb.text() if cb is not None else ""
        if cb is not None:
            cb.clear()
        self.addCleanup(self._restore_clipboard)

        # Save config LLM settings so model-switch tests never leak across cases
        self._orig_models = (
            config.LLM_MODEL,
            config.LLM_FAST_MODEL,
            config.LLM_DEEP_MODEL,
        )
        self.addCleanup(self._restore_config_models)

        # Isolate DB
        self.db_path = self.tmp_path / "test_e2e.db"
        self.repo = DatabaseRepository(self.db_path)
        self.repo.init()

        DummySoundEffect.instances.clear()

        import services.notch_widgets as nw_mod
        import services.desktop_overlay as do_mod

        self._stack.enter_context(patch.object(config, "BASE_DIR", self.tmp_path))
        self._stack.enter_context(
            patch.object(nw_mod, "__file__", str(self.tmp_path / "services" / "notch_widgets.py"))
        )
        self._stack.enter_context(patch.object(do_mod, "db", self.repo))
        self._stack.enter_context(patch("tools.integrations.db", self.repo))
        self._stack.enter_context(patch("PySide6.QtMultimedia.QSoundEffect", DummySoundEffect))

        # Keep real desktop cursor position from triggering accidental title-bar dodge in offscreen tests
        self._stack.enter_context(
            patch("PySide6.QtGui.QCursor.pos", return_value=QPoint(-9999, -9999))
        )
        # Patch background hardware/network/subprocess pollers so offscreen tests never spawn rogue threads
        self._stack.enter_context(
            patch("services.desktop_overlay.DesktopOverlayService._refresh_dashboard_snapshot_bg")
        )
        self._stack.enter_context(
            patch("services.notch_extras.WeatherTracker.trigger_refresh_async")
        )
        self._stack.enter_context(
            patch(
                "services.desktop_overlay._WindowsAudioPeakMeter.get_master_volume",
                return_value=(0.5, False),
            )
        )
        self._stack.enter_context(
            patch("services.desktop_overlay._WindowsAudioPeakMeter.get_peak", return_value=0.0)
        )
        self._stack.enter_context(
            patch("services.media_timeline.MediaTimelineTracker.trigger_poll_async")
        )
        self._stack.enter_context(
            patch("services.media_timeline.MediaTimelineTracker.notify_track_changed")
        )
        self._stack.enter_context(
            patch("services.notch_extras.BrightnessTracker.pop_changed_brightness", return_value=None)
        )
        self._stack.enter_context(
            patch("services.notch_extras.BluetoothTracker.pop_event", return_value=None)
        )
        self._stack.enter_context(
            patch(
                "services.notch_extras.PrivacyIndicatorTracker.get_status",
                return_value={"mic_active": False, "cam_active": False, "mic_app": "", "cam_app": ""},
            )
        )
        self._stack.enter_context(
            patch(
                "services.notch_extras.get_battery_status",
                return_value={
                    "present": False,
                    "percent": 100,
                    "charging": False,
                    "ac_online": True,
                    "secs_left": -1,
                },
            )
        )
        self._stack.enter_context(
            patch("services.notch_extras.get_lock_key_states", return_value=(False, False))
        )
        self._stack.enter_context(patch("tools.integrations.composio_enabled", return_value=False))

    def _restore_clipboard(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._saved_clip_text)

    def _restore_config_models(self) -> None:
        config.LLM_MODEL, config.LLM_FAST_MODEL, config.LLM_DEEP_MODEL = self._orig_models

    def build_extras(self) -> dict[str, Any]:
        """Build notch_widgets dictionary inside isolated temp .cache directory."""
        from services.notch_widgets import build_notch_extra_widgets

        return build_notch_extra_widgets(make_squircle_path)

    def create_service_and_window(self, show: bool = True) -> tuple[Any, Any]:
        """Instantiate DesktopOverlayService + _DynamicNotchWindow with timers stopped and clean teardown."""
        from services.desktop_overlay import DesktopOverlayService, _create_qt_notch_window

        svc = DesktopOverlayService(owner_id=1)
        # Isolate service-owned pollers on this instance so standalone tracker tests stay unmocked
        self._stack.enter_context(patch.object(svc._clock_tracker, "trigger_poll_async"))
        self._stack.enter_context(
            patch.object(
                svc._network_tracker,
                "poll",
                return_value={
                    "online": True,
                    "event": "",
                    "down_text": "0 B/s",
                    "up_text": "0 B/s",
                    "down_bps": 0.0,
                },
            )
        )
        self._stack.enter_context(
            patch.object(
                svc._call_tracker,
                "update",
                return_value={"active": False, "app": "", "duration": "", "muted": False},
            )
        )
        self._stack.enter_context(
            patch("services.notch_extras.is_primary_monitor_fullscreen", return_value=False)
        )
        win = _create_qt_notch_window(svc)
        # Stop periodic background timers; tests invoke ticks/events deterministically
        for t_attr in ("_vis_timer", "_outside_click_timer", "_dash_timer", "_toast_timer"):
            t = getattr(win, t_attr, None)
            if t is not None:
                t.stop()

        def _cleanup() -> None:
            stop_qt_widget_tree(win)
            svc.stop()
            self.app.processEvents()

        self.addCleanup(_cleanup)
        if show:
            win.show()
            self.app.processEvents()
            win._tucked_dodge = False
            snap_notch_to(win, "idle")
        return svc, win


# ---------------------------------------------------------------------------
# R3 Static AST & Source Scanners
# ---------------------------------------------------------------------------

def _is_emoji_or_disallowed_char(ch: str) -> bool:
    code = ord(ch)
    if code <= 127 or ch in ALLOWED_NON_ASCII_UI_CHARS:
        return False
    # Common Unicode emoji / pictograph / variation selector / ZWJ / symbol ranges
    if (
        0x1F000 <= code <= 0x1FAFF
        or 0x2600 <= code <= 0x27BF
        or 0x2300 <= code <= 0x23FF
        or code in (0xFE0F, 0x200D, 0x200B, 0x20E3)
    ):
        return True
    return True


def _collect_docstring_nodes(tree: ast.AST) -> set[int]:
    doc_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                val = node.body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    doc_ids.add(id(val))
    return doc_ids


def _collect_regex_pattern_nodes(tree: ast.AST) -> set[int]:
    """Exclude regex pattern strings passed to re.sub/re.compile/re.match/re.search (sanitizers)."""
    pat_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name) and node.func.value.id == "re":
                if node.func.attr in {"compile", "sub", "match", "search", "findall", "finditer"}:
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        pat_ids.add(id(node.args[0]))
    return pat_ids


def scan_module_disallowed_unicode(path: Path) -> list[tuple[int, str]]:
    """Return list of (lineno, snippet) for any non-allowlisted Unicode/emoji chars in AST string constants."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    skip_ids = _collect_docstring_nodes(tree) | _collect_regex_pattern_nodes(tree)
    findings: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in skip_ids:
                continue
            bad = [ch for ch in node.value if _is_emoji_or_disallowed_char(ch)]
            if bad:
                findings.append((node.lineno, f"{''.join(bad)} in {node.value[:50]!r}"))
    return findings


def scan_easing_curves(path: Path) -> dict[str, list[tuple[int, str]]]:
    """Scan QEasingCurve(.Type).<Name> references across a module."""
    src = path.read_text(encoding="utf-8")
    allowed = {"OutCubic", "OutQuart", "InOutCubic"}
    disallowed: list[tuple[int, str]] = []
    bouncy: list[tuple[int, str]] = []
    all_found: list[tuple[int, str]] = []
    for lineno, line in enumerate(src.splitlines(), start=1):
        for m in re.finditer(r"QEasingCurve(?:\.Type)?\.(\w+)", line):
            name = m.group(1)
            all_found.append((lineno, name))
            if name in {"OutBack", "InOutBack", "InBack"}:
                bouncy.append((lineno, name))
            if name not in allowed:
                disallowed.append((lineno, name))
    return {"all": all_found, "bouncy": bouncy, "non_allowlisted": disallowed}


def count_opacity_effects(path: Path) -> int:
    """Count non-comment QGraphicsOpacityEffect(...) instantiations in a module."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id == "QGraphicsOpacityEffect":
                count += 1
            elif isinstance(fn, ast.Attribute) and fn.attr == "QGraphicsOpacityEffect":
                count += 1
    return count


def scan_win32_ctypes_signatures(path: Path, api_names: set[str]) -> dict[str, dict[str, bool]]:
    """AST-check whether each Win32 API name in api_names has .argtypes and .restype assigned in path."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    status: dict[str, dict[str, bool]] = {
        name: {"called": False, "argtypes": False, "restype": False} for name in api_names
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Attribute) and tgt.attr in ("argtypes", "restype"):
                    if isinstance(tgt.value, ast.Attribute) and tgt.value.attr in status:
                        status[tgt.value.attr][tgt.attr] = True
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr in status:
                status[fn.attr]["called"] = True
    return status
