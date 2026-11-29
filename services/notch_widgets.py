"""Modular PySide6 custom vector widgets for The J.A.R.V.I.S Notch.

Includes (100% hand-drawn QPainter vector icons, zero Windows emojis, pitch-black borderless aesthetic):
- WeatherBadgeWidget: Hand-drawn weather icon + live temperature pill
- NotchToolsPage: 6-tab Utility Hub (Drag-and-Drop File Shelf + Ask JARVIS, Persistent Clipboard History, Live Squircle Webcam Mirror, Quick Pomodoro Timer & Presets, Persistent Notes Scratchpad, Quick Tools)
- NotchLyricsPage: Synced live lyrics view (lrclib.net) + Focus Player + vector transport controls
- NotchToastPage: Live notification preview pill with smart Reply visibility & Dismiss
- NotchTimerDonePage: Timer Finished takeover banner with animated dial & audio chime
- ScreenColorPickerOverlay / ScreenSnipOverlay: Multi-monitor fullscreen tools with keyboard nudge
- Idle HUD & status painters: Volume/Brightness HUD, Battery/Charging pill, Downloads ring/checkmark, Mic/Cam privacy dots, Bluetooth, Network, Lock Key, Active Call, Color Swatch
"""

from __future__ import annotations

import json
import math
import os
import re
import struct
import time
from pathlib import Path
from typing import Any, Callable, Optional


def build_notch_extra_widgets(make_squircle_fn: Callable[..., Any]) -> dict[str, Any]:
    """Build and return PySide6 widget classes & idle painters sharing the overlay's squircle helper."""
    from PySide6.QtCore import QBuffer, QIODevice, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
    from PySide6.QtGui import (
        QBrush,
        QColor,
        QCursor,
        QDrag,
        QFont,
        QFontMetricsF,
        QGuiApplication,
        QImage,
        QKeySequence,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
        QPixmap,
        QPolygonF,
        QShortcut,
    )
    from PySide6.QtWidgets import (
        QApplication,
        QFrame,
        QHBoxLayout,
        QLabel,
        QPushButton,
        QScrollArea,
        QSizePolicy,
        QStackedWidget,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )

    _DARK_SCROLLBAR_QSS = (
        "QScrollArea { background: transparent; border: none; }"
        "QScrollBar:vertical { background: transparent; width: 6px; margin: 2px 0; }"
        "QScrollBar::handle:vertical { background: rgba(255,255,255,0.18); border-radius: 3px; min-height: 18px; }"
        "QScrollBar::handle:vertical:hover { background: rgba(255,255,255,0.34); }"
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
        "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
        "QScrollBar:horizontal { background: transparent; height: 6px; margin: 0 2px; }"
        "QScrollBar::handle:horizontal { background: rgba(255,255,255,0.18); border-radius: 3px; min-width: 18px; }"
        "QScrollBar::handle:horizontal:hover { background: rgba(255,255,255,0.34); }"
        "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }"
        "QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }"
    )

    def _ui_font(pt: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
        f = QFont()
        f.setFamilies(["SF Pro Display", "Segoe UI Variable", "Segoe UI", "sans-serif"])
        f.setPointSizeF(float(pt))
        f.setWeight(weight)
        return f

    def _parse_color_str(val: str) -> QColor:
        s = (val or "").strip()
        if not s:
            return QColor("#38bdf8")
        c = QColor(s)
        if c.isValid():
            return c
        m_rgb = re.match(
            r"^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*[\d.]+)?\s*\)$",
            s,
            re.IGNORECASE,
        )
        if m_rgb:
            r, g, b = (max(0, min(255, int(m_rgb.group(k)))) for k in (1, 2, 3))
            return QColor(r, g, b)
        m_hsl = re.match(
            r"^hsla?\(\s*([\d.]+)\s*,\s*([\d.]+)%\s*,\s*([\d.]+)%(?:\s*,\s*[\d.]+)?\s*\)$",
            s,
            re.IGNORECASE,
        )
        if m_hsl:
            h = (float(m_hsl.group(1)) % 360.0) / 360.0
            sat = max(0.0, min(1.0, float(m_hsl.group(2)) / 100.0))
            lit = max(0.0, min(1.0, float(m_hsl.group(3)) / 100.0))
            return QColor.fromHslF(h, sat, lit)
        return QColor("#38bdf8")

    def _draw_vector_icon(
        p: QPainter,
        kind: str,
        rect: QRectF,
        color: QColor,
        active: bool = False,
    ) -> None:
        """Render crisp 100% hand-drawn QPainter vector icons across all notch widgets."""
        cx, cy = rect.center().x(), rect.center().y()
        s = max(6.0, min(rect.width(), rect.height()) * 0.5)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(color, max(1.2, s * 0.21), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if kind == "back":
            path = QPainterPath()
            path.moveTo(cx + s * 0.28, cy - s * 0.55)
            path.lineTo(cx - s * 0.30, cy)
            path.lineTo(cx + s * 0.28, cy + s * 0.55)
            p.drawPath(path)
        elif kind == "shelf":
            # Rounded tray/inbox with subtle top lip
            box = QRectF(cx - s * 0.72, cy - s * 0.55, s * 1.44, s * 1.10)
            p.drawRoundedRect(box, s * 0.22, s * 0.22)
            tray = QPainterPath()
            tray.moveTo(cx - s * 0.70, cy + s * 0.05)
            tray.lineTo(cx - s * 0.32, cy + s * 0.05)
            tray.lineTo(cx - s * 0.20, cy + s * 0.24)
            tray.lineTo(cx + s * 0.20, cy + s * 0.24)
            tray.lineTo(cx + s * 0.32, cy + s * 0.05)
            tray.lineTo(cx + s * 0.70, cy + s * 0.05)
            p.drawPath(tray)
        elif kind == "clip":
            board = QRectF(cx - s * 0.56, cy - s * 0.58, s * 1.12, s * 1.28)
            p.drawRoundedRect(board, s * 0.18, s * 0.18)
            clip_r = QRectF(cx - s * 0.28, cy - s * 0.76, s * 0.56, s * 0.32)
            p.setBrush(QColor("#07080b"))
            p.drawRoundedRect(clip_r, s * 0.12, s * 0.12)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(cx - s * 0.28, cy - s * 0.05), QPointF(cx + s * 0.28, cy - s * 0.05))
            p.drawLine(QPointF(cx - s * 0.28, cy + s * 0.26), QPointF(cx + s * 0.20, cy + s * 0.26))
        elif kind == "mirror":
            # Squircle frame + lens ring
            frame = QRectF(cx - s * 0.72, cy - s * 0.56, s * 1.44, s * 1.12)
            p.drawRoundedRect(frame, s * 0.28, s * 0.28)
            p.drawEllipse(QPointF(cx, cy), s * 0.30, s * 0.30)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(cx + s * 0.42, cy - s * 0.30), s * 0.09, s * 0.09)
        elif kind == "timer":
            p.drawEllipse(QPointF(cx, cy + s * 0.08), s * 0.60, s * 0.60)
            p.drawLine(QPointF(cx - s * 0.22, cy - s * 0.70), QPointF(cx + s * 0.22, cy - s * 0.70))
            p.drawLine(QPointF(cx, cy + s * 0.08), QPointF(cx, cy - s * 0.26))
            p.drawLine(QPointF(cx, cy + s * 0.08), QPointF(cx + s * 0.28, cy + s * 0.22))
        elif kind == "notes":
            pg = QRectF(cx - s * 0.56, cy - s * 0.66, s * 1.12, s * 1.32)
            p.drawRoundedRect(pg, s * 0.18, s * 0.18)
            p.drawLine(QPointF(cx - s * 0.28, cy - s * 0.26), QPointF(cx + s * 0.28, cy - s * 0.26))
            p.drawLine(QPointF(cx - s * 0.28, cy + s * 0.04), QPointF(cx + s * 0.28, cy + s * 0.04))
            p.drawLine(QPointF(cx - s * 0.28, cy + s * 0.34), QPointF(cx + s * 0.12, cy + s * 0.34))
        elif kind == "tools":
            # 2x2 rounded vector grid
            gap = s * 0.14
            cell = s * 0.48
            for gx in (-1, 1):
                for gy in (-1, 1):
                    rx = cx + (gap * 0.5 if gx > 0 else -(gap * 0.5 + cell))
                    ry = cy + (gap * 0.5 if gy > 0 else -(gap * 0.5 + cell))
                    p.drawRoundedRect(QRectF(rx, ry, cell, cell), s * 0.12, s * 0.12)
        elif kind == "close":
            d = s * 0.52
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        elif kind == "minus":
            p.drawLine(QPointF(cx - s * 0.48, cy), QPointF(cx + s * 0.48, cy))
        elif kind == "plus":
            p.drawLine(QPointF(cx - s * 0.48, cy), QPointF(cx + s * 0.48, cy))
            p.drawLine(QPointF(cx, cy - s * 0.48), QPointF(cx, cy + s * 0.48))
        elif kind == "pin":
            # Tilted pushpin silhouette
            p.translate(cx, cy)
            p.rotate(35.0)
            if active:
                p.setBrush(color)
            head = QPainterPath()
            head.moveTo(-s * 0.36, -s * 0.56)
            head.lineTo(s * 0.36, -s * 0.56)
            head.lineTo(s * 0.24, -s * 0.12)
            head.lineTo(s * 0.48, s * 0.14)
            head.lineTo(-s * 0.48, s * 0.14)
            head.lineTo(-s * 0.24, -s * 0.12)
            head.closeSubpath()
            p.drawPath(head)
            p.drawLine(QPointF(0.0, s * 0.14), QPointF(0.0, s * 0.68))
        elif kind == "spark":
            star = QPainterPath()
            r_out = s * 0.78
            r_in = s * 0.22
            star.moveTo(cx, cy - r_out)
            star.quadTo(cx + r_in * 0.4, cy - r_in * 0.4, cx + r_out, cy)
            star.quadTo(cx + r_in * 0.4, cy + r_in * 0.4, cx, cy + r_out)
            star.quadTo(cx - r_in * 0.4, cy + r_in * 0.4, cx - r_out, cy)
            star.quadTo(cx - r_in * 0.4, cy - r_in * 0.4, cx, cy - r_out)
            star.closeSubpath()
            p.setBrush(QColor(color.red(), color.green(), color.blue(), 80))
            p.drawPath(star)
        elif kind == "open_player":
            box = QRectF(cx - s * 0.58, cy - s * 0.44, s * 0.96, s * 0.96)
            p.drawRoundedRect(box, s * 0.18, s * 0.18)
            p.drawLine(QPointF(cx - s * 0.05, cy + s * 0.05), QPointF(cx + s * 0.62, cy - s * 0.62))
            p.drawLine(QPointF(cx + s * 0.22, cy - s * 0.62), QPointF(cx + s * 0.62, cy - s * 0.62))
            p.drawLine(QPointF(cx + s * 0.62, cy - s * 0.62), QPointF(cx + s * 0.62, cy - s * 0.22))
        elif kind == "eyedropper":
            p.translate(cx, cy)
            p.rotate(-45.0)
            pip = QPainterPath()
            pip.moveTo(-s * 0.68, 0.0)
            pip.lineTo(-s * 0.34, -s * 0.22)
            pip.lineTo(s * 0.22, -s * 0.22)
            pip.lineTo(s * 0.22, s * 0.22)
            pip.lineTo(-s * 0.34, s * 0.22)
            pip.closeSubpath()
            p.drawPath(pip)
            p.drawLine(QPointF(s * 0.22, -s * 0.34), QPointF(s * 0.22, s * 0.34))
            p.setBrush(color)
            p.drawRoundedRect(QRectF(s * 0.24, -s * 0.22, s * 0.42, s * 0.44), s * 0.16, s * 0.16)
        elif kind == "snip":
            # Dashed crop corners + center reticle
            arm = s * 0.36
            c = s * 0.64
            for sx_sign in (-1, 1):
                for sy_sign in (-1, 1):
                    px = cx + sx_sign * c
                    py = cy + sy_sign * c
                    p.drawLine(QPointF(px, py), QPointF(px - sx_sign * arm, py))
                    p.drawLine(QPointF(px, py), QPointF(px, py - sy_sign * arm))
            p.drawEllipse(QPointF(cx, cy), s * 0.18, s * 0.18)
        elif kind == "focus":
            p.drawEllipse(QPointF(cx, cy), s * 0.66, s * 0.66)
            p.drawEllipse(QPointF(cx, cy), s * 0.32, s * 0.32)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(cx, cy), s * 0.14, s * 0.14)
        elif kind == "chat_bubble":
            bbl = QRectF(cx - s * 0.64, cy - s * 0.52, s * 1.28, s * 0.90)
            p.drawRoundedRect(bbl, s * 0.26, s * 0.26)
            tail = QPainterPath()
            tail.moveTo(cx - s * 0.22, cy + s * 0.38)
            tail.lineTo(cx - s * 0.44, cy + s * 0.66)
            tail.lineTo(cx + s * 0.04, cy + s * 0.38)
            p.drawPath(tail)
        elif kind == "bell":
            bell = QPainterPath()
            bell.moveTo(cx - s * 0.50, cy + s * 0.34)
            bell.cubicTo(cx - s * 0.44, cy - s * 0.52, cx + s * 0.44, cy - s * 0.52, cx + s * 0.50, cy + s * 0.34)
            bell.closeSubpath()
            p.drawPath(bell)
            p.drawLine(QPointF(cx - s * 0.14, cy + s * 0.52), QPointF(cx + s * 0.14, cy + s * 0.52))
        elif kind == "alert":
            tri = QPolygonF([
                QPointF(cx, cy - s * 0.64),
                QPointF(cx - s * 0.64, cy + s * 0.54),
                QPointF(cx + s * 0.64, cy + s * 0.54),
            ])
            p.drawPolygon(tri)
            p.drawLine(QPointF(cx, cy - s * 0.20), QPointF(cx, cy + s * 0.14))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawEllipse(QPointF(cx, cy + s * 0.34), s * 0.09, s * 0.09)
        p.restore()

    class _VectorIconBtn(QPushButton):
        """Compact square custom-painted vector icon button (zero text glyphs/emojis)."""

        def __init__(
            self,
            kind: str,
            size: int = 22,
            fg: str = "#94a3b8",
            fg_hover: str = "#ffffff",
            fg_active: str = "#38bdf8",
            bg: Optional[QColor] = None,
            bg_hover: Optional[QColor] = None,
            parent: Optional[QWidget] = None,
        ) -> None:
            super().__init__("", parent)
            self._kind = kind
            self._hovered = False
            self._active = False
            self._fg = QColor(fg)
            self._fg_hover = QColor(fg_hover)
            self._fg_active = QColor(fg_active)
            self._bg = bg if bg is not None else QColor(255, 255, 255, 18)
            self._bg_hover = bg_hover if bg_hover is not None else QColor(255, 255, 255, 40)
            self.setFixedSize(size, size)
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        def set_active(self, active: bool) -> None:
            self._active = bool(active)
            self.update()

        def enterEvent(self, ev: Any) -> None:
            self._hovered = True
            self.update()
            super().enterEvent(ev)

        def leaveEvent(self, ev: Any) -> None:
            self._hovered = False
            self.update()
            super().leaveEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            r = QRectF(0.5, 0.5, float(self.width()) - 1.0, float(self.height()) - 1.0)
            p.setPen(Qt.PenStyle.NoPen)
            bg_c = self._bg_hover if self._hovered else (
                QColor(self._fg_active.red(), self._fg_active.green(), self._fg_active.blue(), 42)
                if self._active
                else self._bg
            )
            p.setBrush(bg_c)
            p.drawEllipse(r)
            col = self._fg_active if self._active else (self._fg_hover if self._hovered else self._fg)
            pad = max(4.0, r.width() * 0.24)
            _draw_vector_icon(p, self._kind, r.adjusted(pad, pad, -pad, -pad), col, active=self._active)

    class _VectorPillBtn(QPushButton):
        """Custom-painted pill button with crisp QPainter vector icon + label (bounded minimumSizeHint)."""

        def __init__(
            self,
            icon_kind: str,
            label: str,
            height: int = 26,
            accent: str = "#38bdf8",
            fg: str = "#cbd5e1",
            bg: Optional[QColor] = None,
            bg_hover: Optional[QColor] = None,
            bg_active: Optional[QColor] = None,
            parent: Optional[QWidget] = None,
        ) -> None:
            super().__init__(label, parent)
            self._icon_kind = icon_kind
            self._label_txt = label
            self._accent = QColor(accent)
            self._fg = QColor(fg)
            self._bg = bg if bg is not None else QColor(0, 0, 0, 0)
            self._bg_hover = bg_hover if bg_hover is not None else QColor(255, 255, 255, 16)
            self._bg_active = bg_active if bg_active is not None else QColor(255, 255, 255, 36)
            self._hovered = False
            self._active = False
            self.setFixedHeight(height)
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        def set_active(self, active: bool, accent: Optional[str] = None) -> None:
            self._active = bool(active)
            if accent:
                self._accent = QColor(accent)
            self.update()

        def sizeHint(self) -> QSize:
            f = _ui_font(10.5, QFont.Weight.Bold if self._active else QFont.Weight.DemiBold)
            tw = QFontMetricsF(f).horizontalAdvance(self._label_txt)
            # Icon (12px) + gap (5px) + horizontal padding (16px)
            w = int(math.ceil(16.0 + 12.0 + 5.0 + tw))
            return QSize(min(130, max(44, w)), self.height())

        def minimumSizeHint(self) -> QSize:
            return QSize(34, self.height())

        def enterEvent(self, ev: Any) -> None:
            self._hovered = True
            self.update()
            super().enterEvent(ev)

        def leaveEvent(self, ev: Any) -> None:
            self._hovered = False
            self.update()
            super().leaveEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            w, h = float(self.width()), float(self.height())
            r = QRectF(0.0, 0.0, w, h)
            rad = h / 2.0
            p.setPen(Qt.PenStyle.NoPen)
            bg = self._bg_active if self._active else (self._bg_hover if self._hovered else self._bg)
            p.setBrush(bg)
            p.drawRoundedRect(r, rad, rad)

            fg_col = self._accent if self._active else (QColor("#ffffff") if self._hovered else self._fg)
            icon_sz = 11.5
            f = _ui_font(10.2, QFont.Weight.ExtraBold if self._active else QFont.Weight.Bold)
            fm = QFontMetricsF(f)
            txt_w = fm.horizontalAdvance(self._label_txt)
            pad_x = 8.0
            avail_txt_w = max(8.0, w - (pad_x * 2.0 + icon_sz + 4.0))
            if txt_w + icon_sz + 4.0 + pad_x * 2.0 <= w:
                total_content = icon_sz + 4.0 + txt_w
                start_x = (w - total_content) / 2.0
            else:
                start_x = pad_x

            icon_rect = QRectF(start_x, (h - icon_sz) / 2.0, icon_sz, icon_sz)
            _draw_vector_icon(p, self._icon_kind, icon_rect, fg_col, active=self._active)

            p.setFont(f)
            p.setPen(fg_col)
            elided = fm.elidedText(self._label_txt, Qt.TextElideMode.ElideRight, avail_txt_w)
            p.drawText(
                QRectF(start_x + icon_sz + 4.0, 0.0, avail_txt_w, h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided,
            )

    def _capture_virtual_desktop() -> tuple[QRect, QPixmap, float]:
        """Composite all connected monitors onto a single DPR-aware virtual desktop QPixmap."""
        screens = list(QGuiApplication.screens() or [])
        if not screens:
            geo = QRect(0, 0, 1920, 1080)
            pm = QPixmap(geo.size())
            pm.fill(QColor("#07080b"))
            return geo, pm, 1.0

        v_geo = QRect(screens[0].geometry())
        for s in screens[1:]:
            v_geo = v_geo.united(s.geometry())
        if v_geo.width() <= 0 or v_geo.height() <= 0:
            v_geo = QRect(0, 0, 1920, 1080)

        max_dpr = max((float(s.devicePixelRatio() or 1.0) for s in screens), default=1.0)
        cw = max(1, int(round(v_geo.width() * max_dpr)))
        ch = max(1, int(round(v_geo.height() * max_dpr)))
        canvas = QPixmap(cw, ch)
        canvas.setDevicePixelRatio(max_dpr)
        canvas.fill(QColor("#07080b"))

        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for s in screens:
            try:
                sg = s.geometry()
                spm = s.grabWindow(0)
                if spm is not None and not spm.isNull():
                    dst = QRectF(
                        float(sg.x() - v_geo.x()),
                        float(sg.y() - v_geo.y()),
                        float(sg.width()),
                        float(sg.height()),
                    )
                    p.drawPixmap(dst, spm, QRectF(0.0, 0.0, float(spm.width()), float(spm.height())))
            except Exception:
                pass
        p.end()
        return v_geo, canvas, max_dpr

    def _active_monitor_rect(v_geo: QRect, local_pt: QPointF) -> QRectF:
        """Return the local overlay QRectF corresponding to the monitor containing local_pt."""
        screens = list(QGuiApplication.screens() or [])
        if not screens:
            return QRectF(0.0, 0.0, max(1.0, float(v_geo.width())), max(1.0, float(v_geo.height())))
        g_pt = QPoint(v_geo.x() + int(round(local_pt.x())), v_geo.y() + int(round(local_pt.y())))
        for s in screens:
            if s.geometry().contains(g_pt):
                return QRectF(s.geometry().translated(-v_geo.topLeft()))
        # Nearest monitor fallback if cursor is right on an edge
        best_s = min(
            screens,
            key=lambda s: (
                (s.geometry().center().x() - g_pt.x()) ** 2
                + (s.geometry().center().y() - g_pt.y()) ** 2
            ),
        )
        return QRectF(best_s.geometry().translated(-v_geo.topLeft()))

    # ------------------------------------------------------------------
    # 1. Idle Notch Vector Painters (HUD, Battery, Downloads, Privacy)
    # ------------------------------------------------------------------

    def draw_hud_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        kind: str,
        percent: int,
        muted: bool = False,
    ) -> None:
        """Draw sleek live Volume or Brightness HUD inside the idle notch (196x26)."""
        cy = nh / 2.0
        ix = left + 16.0

        # Left custom vector icon (speaker or sun)
        if kind == "brightness":
            col = QColor("#fde047")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(ix, cy), 3.1, 3.1)
            p.setPen(QPen(col, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for k in range(8):
                ang = k * (math.pi / 4.0)
                p.drawLine(
                    QPointF(ix + math.cos(ang) * 4.5, cy + math.sin(ang) * 4.5),
                    QPointF(ix + math.cos(ang) * 6.4, cy + math.sin(ang) * 6.4),
                )
        else:
            col = QColor("#f87171") if muted else QColor("#f8fafc")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            spk = QPainterPath()
            spk.moveTo(ix - 5.0, cy - 2.1)
            spk.lineTo(ix - 2.5, cy - 2.1)
            spk.lineTo(ix + 0.6, cy - 4.7)
            spk.lineTo(ix + 0.6, cy + 4.7)
            spk.lineTo(ix - 2.5, cy + 2.1)
            spk.lineTo(ix - 5.0, cy + 2.1)
            spk.closeSubpath()
            p.drawPath(spk)
            if muted:
                p.setPen(QPen(col, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(ix + 2.2, cy - 2.2), QPointF(ix + 5.6, cy + 2.2))
                p.drawLine(QPointF(ix + 5.6, cy - 2.2), QPointF(ix + 2.2, cy + 2.2))
            else:
                p.setPen(QPen(col, 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                if percent > 0:
                    p.drawArc(QRectF(ix - 0.6, cy - 2.8, 4.2, 5.6), -50 * 16, 100 * 16)
                if percent > 45:
                    p.drawArc(QRectF(ix + 0.7, cy - 4.4, 5.4, 8.8), -50 * 16, 100 * 16)

        f_txt = _ui_font(8.0, QFont.Weight.Bold)
        fm = QFontMetricsF(f_txt)
        txt = "Mute" if muted else f"{percent}%"
        txt_w = max(32.0, min(52.0, max(fm.horizontalAdvance(txt), fm.horizontalAdvance("100%")) + 6.0))

        # Center sleek level bar
        bar_l = left + 30.0
        bar_r = max(bar_l + 24.0, right - txt_w - 13.0)
        bar_w = max(24.0, bar_r - bar_l)
        bar_h = 4.6
        bar_y = cy - bar_h / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 36))
        p.drawRoundedRect(QRectF(bar_l, bar_y, bar_w, bar_h), 2.3, 2.3)

        ratio = 0.0 if muted else max(0.0, min(1.0, percent / 100.0))
        fill_w = bar_w * ratio
        if fill_w > 1.5:
            fg = QLinearGradient(bar_l, bar_y, bar_l + bar_w, bar_y)
            if kind == "brightness":
                fg.setColorAt(0.0, QColor("#fde047"))
                fg.setColorAt(1.0, QColor("#fb923c"))
            else:
                fg.setColorAt(0.0, QColor("#60a5fa"))
                fg.setColorAt(1.0, QColor("#ffffff"))
            p.setBrush(QBrush(fg))
            p.drawRoundedRect(QRectF(bar_l, bar_y, fill_w, bar_h), 2.3, 2.3)

        # Right percentage text
        p.setPen(QColor("#f87171") if muted else QColor("#f1f5f9"))
        p.setFont(f_txt)
        avail_txt_w = max(20.0, right - bar_r - 10.0)
        elided_txt = fm.elidedText(txt, Qt.TextElideMode.ElideRight, avail_txt_w)
        p.drawText(
            QRectF(bar_r + 3.0, 0.0, avail_txt_w, nh),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            elided_txt,
        )

    def draw_battery_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        percent: int,
        charging: bool,
    ) -> None:
        """Draw sleek Charging Pulse or Low-Battery micro-pill in the idle notch."""
        cy = nh / 2.0
        accent = QColor("#30d158") if charging else (QColor("#ff453a") if percent <= 12 else QColor("#ff9f0a"))
        # Left vector battery silhouette
        bx = left + 12.0
        by = cy - 4.5
        bw, bh = 16.0, 9.0
        p.setPen(QPen(accent, 1.3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(bx, by, bw, bh), 2.2, 2.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(bx + bw + 1.0, cy - 2.0, 1.8, 4.0), 0.9, 0.9)
        fill_w = max(1.5, (bw - 3.6) * max(0.0, min(1.0, percent / 100.0)))
        p.drawRoundedRect(QRectF(bx + 1.8, by + 1.8, fill_w, bh - 3.6), 1.0, 1.0)

        # Label & percentage with QFontMetricsF sizing/elision
        f_bat = _ui_font(8.0, QFont.Weight.Bold)
        fm = QFontMetricsF(f_bat)
        p.setPen(accent)
        p.setFont(f_bat)
        pct_txt = f"{percent}%"
        pct_w = max(28.0, min(48.0, fm.horizontalAdvance(pct_txt) + 4.0))
        lbl_x = bx + bw + 8.0
        lbl_w = max(20.0, (right - pct_w - 14.0) - lbl_x)
        label = "Charging" if charging else "Low Battery"
        elided_lbl = fm.elidedText(label, Qt.TextElideMode.ElideRight, lbl_w)
        p.drawText(QRectF(lbl_x, 0.0, lbl_w, nh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_lbl)
        p.drawText(QRectF(right - pct_w - 10.0, 0.0, pct_w, nh), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, pct_txt)

    def draw_download_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        state: str,
        filename: str,
        detail: str,
        spin_phase: float,
    ) -> None:
        """Draw animated 60fps Download Progress Ring or Emerald Checkmark inside the idle notch."""
        cy = nh / 2.0
        ix = left + 15.0
        r = 5.4
        if state == "done":
            col = QColor("#30d158")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(48, 209, 88, 42))
            p.drawEllipse(QPointF(ix, cy), r + 1.2, r + 1.2)
            p.setPen(QPen(col, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            chk = QPainterPath()
            chk.moveTo(ix - 3.0, cy + 0.2)
            chk.lineTo(ix - 0.7, cy + 2.6)
            chk.lineTo(ix + 3.4, cy - 2.3)
            p.drawPath(chk)
        else:
            col = QColor("#38bdf8")
            ring_r = QRectF(ix - r, cy - r, r * 2.0, r * 2.0)
            p.setPen(QPen(QColor(56, 189, 248, 55), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(ring_r)
            start_deg = int((-spin_phase * 220.0) % 360.0)
            p.setPen(QPen(col, 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(ring_r, start_deg * 16, 130 * 16)
            # Down arrow in center
            p.setPen(QPen(col, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(ix, cy - 2.4), QPointF(ix, cy + 2.2))
            p.drawLine(QPointF(ix - 1.9, cy + 0.4), QPointF(ix, cy + 2.3))
            p.drawLine(QPointF(ix + 1.9, cy + 0.4), QPointF(ix, cy + 2.3))

        # Filename & right detail using exact font metrics for each
        f_name = _ui_font(8.0, QFont.Weight.DemiBold)
        fm_name = QFontMetricsF(f_name)
        f_det = _ui_font(7.0, QFont.Weight.Bold)
        fm_det = QFontMetricsF(f_det)

        detail_w = min(nw * 0.42, fm_det.horizontalAdvance(detail) + 10.0)
        name_l = left + 27.0
        name_w = max(24.0, (right - detail_w - 12.0) - name_l)
        elided = fm_name.elidedText(filename, Qt.TextElideMode.ElideMiddle, name_w)
        p.setFont(f_name)
        p.setPen(QColor("#f1f5f9"))
        p.drawText(QRectF(name_l, 0.0, name_w, nh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

        p.setPen(QColor("#30d158") if state == "done" else QColor("#38bdf8"))
        p.setFont(f_det)
        det_elided = fm_det.elidedText(detail, Qt.TextElideMode.ElideRight, detail_w)
        p.drawText(QRectF(right - detail_w - 8.0, 0.0, detail_w, nh), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, det_elided)

    def draw_privacy_dots(
        p: QPainter,
        cx: float,
        cy: float,
        mic_active: bool,
        cam_active: bool,
        with_labels: bool = False,
    ) -> None:
        """Draw crisp iOS/macOS orange (mic) and green (camera) privacy indicator dots (optionally with MIC/CAM labels)."""
        items: list[tuple[QColor, str]] = []
        if mic_active:
            items.append((QColor("#ff9f0a"), "MIC"))
        if cam_active:
            items.append((QColor("#30d158"), "CAM"))
        if not items:
            return
        if with_labels:
            f_lbl = _ui_font(7.0, QFont.Weight.ExtraBold)
            fm = QFontMetricsF(f_lbl)
            p.setFont(f_lbl)
            lbl_ws = [max(24.0, fm.horizontalAdvance(lbl) + 4.0) for _, lbl in items]
            item_ws = [16.0 + lw for lw in lbl_ws]
            total_w = sum(item_ws) + 6.0 * max(0, len(items) - 1)
            bx = cx - total_w / 2.0
            for i, (col, lbl) in enumerate(items):
                dot_x = bx + 6.0
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 95))
                p.drawEllipse(QPointF(dot_x, cy), 4.8, 4.8)
                p.setBrush(col)
                p.drawEllipse(QPointF(dot_x, cy), 2.8, 2.8)
                p.setPen(col)
                p.drawText(QRectF(dot_x + 6.0, cy - 7.0, lbl_ws[i], 14.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, lbl)
                bx += item_ws[i] + 6.0
            return

        spacing = 10.0
        start_x = cx - ((len(items) - 1) * spacing) / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        for i, (col, _lbl) in enumerate(items):
            dx = start_x + i * spacing
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 95))
            p.drawEllipse(QPointF(dx, cy), 4.8, 4.8)
            p.setBrush(col)
            p.drawEllipse(QPointF(dx, cy), 2.9, 2.9)

    def draw_bluetooth_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        device_name: str,
        connected: bool,
        battery_pct: int = -1,
    ) -> None:
        """Draw animated Bluetooth connect/disconnect pill with vector BT rune & optional battery %."""
        cy = nh / 2.0
        ix = left + 15.0
        accent = QColor("#38bdf8") if connected else QColor("#94a3b8")
        p.setPen(QPen(accent, 1.45, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        bt = QPainterPath()
        bt.moveTo(ix - 2.6, cy - 2.4)
        bt.lineTo(ix + 2.6, cy + 2.4)
        bt.lineTo(ix, cy + 4.8)
        bt.lineTo(ix, cy - 4.8)
        bt.lineTo(ix + 2.6, cy - 2.4)
        bt.lineTo(ix - 2.6, cy + 2.4)
        p.drawPath(bt)

        status_txt = f"{battery_pct}%" if (connected and 0 <= battery_pct <= 100) else ("Connected" if connected else "Disconnected")
        f_st = _ui_font(7.0, QFont.Weight.Bold)
        fm_st = QFontMetricsF(f_st)
        st_w = min(nw * 0.45, fm_st.horizontalAdvance(status_txt) + 8.0)

        f_nm = _ui_font(8.0, QFont.Weight.DemiBold)
        p.setFont(f_nm)
        nm_l = left + 26.0
        nm_w = max(24.0, (right - st_w - 12.0) - nm_l)
        elided = QFontMetricsF(f_nm).elidedText(device_name or "Bluetooth", Qt.TextElideMode.ElideRight, nm_w)
        p.setPen(QColor("#f8fafc"))
        p.drawText(QRectF(nm_l, 0.0, nm_w, nh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

        p.setFont(f_st)
        p.setPen(QColor("#30d158") if (connected and battery_pct > 20) else (QColor("#ff9f0a") if connected and 0 <= battery_pct <= 20 else accent))
        st_elided = fm_st.elidedText(status_txt, Qt.TextElideMode.ElideRight, st_w)
        p.drawText(QRectF(right - st_w - 8.0, 0.0, st_w, nh), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, st_elided)

    def draw_network_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        online: bool,
    ) -> None:
        """Draw sleek Wi-Fi / Internet drop (amber) or reconnect (emerald) pill."""
        cy = nh / 2.0
        ix = left + 16.0
        col = QColor("#30d158") if online else QColor("#ff9f0a")
        p.setPen(QPen(col, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(ix - 5.5, cy - 3.6, 11.0, 11.0), 40 * 16, 100 * 16)
        p.drawArc(QRectF(ix - 3.4, cy - 1.5, 6.8, 6.8), 40 * 16, 100 * 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(QPointF(ix, cy + 3.2), 1.3, 1.3)
        if not online:
            p.setPen(QPen(QColor("#ff453a"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(ix - 5.0, cy + 4.2), QPointF(ix + 5.0, cy - 4.2))

        f_net = _ui_font(8.0, QFont.Weight.Bold)
        p.setPen(col)
        p.setFont(f_net)
        txt = "Wi-Fi Reconnected" if online else "No Internet"
        txt_x = left + 28.0
        txt_w = max(24.0, right - txt_x - 10.0)
        elided = QFontMetricsF(f_net).elidedText(txt, Qt.TextElideMode.ElideRight, txt_w)
        p.drawText(QRectF(txt_x, 0.0, txt_w, nh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

    def draw_lockkey_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        key_name: str,
        is_on: bool,
    ) -> None:
        """Draw crisp 1.2s Caps Lock / Num Lock micro-pill."""
        cy = nh / 2.0
        ix = left + 15.0
        col = QColor("#38bdf8") if is_on else QColor("#94a3b8")
        p.setPen(QPen(col, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        up = QPainterPath()
        up.moveTo(ix, cy - 4.2)
        up.lineTo(ix - 4.0, cy + 0.5)
        up.lineTo(ix - 1.7, cy + 0.5)
        up.lineTo(ix - 1.7, cy + 3.8)
        up.lineTo(ix + 1.7, cy + 3.8)
        up.lineTo(ix + 1.7, cy + 0.5)
        up.lineTo(ix + 4.0, cy + 0.5)
        up.closeSubpath()
        if is_on:
            p.setBrush(QColor(56, 189, 248, 70))
        p.drawPath(up)

        f_lk = _ui_font(8.0, QFont.Weight.ExtraBold)
        p.setPen(col)
        p.setFont(f_lk)
        lbl = f"{key_name} {'ON' if is_on else 'OFF'}"
        lbl_x = left + 26.0
        lbl_w = max(24.0, right - lbl_x - 8.0)
        elided = QFontMetricsF(f_lk).elidedText(lbl, Qt.TextElideMode.ElideRight, lbl_w)
        p.drawText(QRectF(lbl_x, 0.0, lbl_w, nh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

    def draw_call_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        app_name: str,
        dur_text: str,
        muted: bool,
        phase: float,
        hovered: bool = False,
        mute_hit: bool = False,
        voice_bars: Optional[list[float]] = None,
    ) -> Optional[QRectF]:
        """Draw iPhone Dynamic Island-style Active Call pill:
        Left: Green phone handset icon + live duration | Right: Pulsing green waveform (+ Mute Mic button on hover).
        """
        cy = nh / 2.0
        col = QColor("#ff453a") if muted else QColor("#30d158")

        # 1. Left: Crisp Apple-style vector phone handset icon
        px = left + 15.0
        p.save()
        p.translate(px, cy)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        handset = QPainterPath()
        handset.moveTo(-4.4, -2.6)
        handset.cubicTo(-4.8, -3.6, -3.6, -4.8, -2.4, -4.4)
        handset.lineTo(-1.1, -3.1)
        handset.cubicTo(-0.7, -2.7, -0.8, -2.0, -1.3, -1.6)
        handset.cubicTo(-0.6, -0.4, 0.4, 0.6, 1.6, 1.3)
        handset.cubicTo(2.0, 0.8, 2.7, 0.7, 3.1, 1.1)
        handset.lineTo(4.4, 2.4)
        handset.cubicTo(4.8, 3.6, 3.6, 4.8, 2.6, 4.4)
        handset.cubicTo(-1.0, 3.3, -3.3, 1.0, -4.4, -2.6)
        handset.closeSubpath()
        p.drawPath(handset)
        p.restore()

        # 2. Compute waveform & hover mute rect first so duration elides cleanly without overlap
        mute_rect: Optional[QRectF] = None
        bars = voice_bars if (voice_bars and len(voice_bars) >= 6) else [0.12] * 6
        bar_w = 2.6
        gap = 2.1
        n_bars = len(bars)
        wave_w = n_bars * bar_w + (n_bars - 1) * gap

        if hovered and nh >= 28:
            btn_sz = 20.0
            btn_x = right - btn_sz - 9.0
            btn_y = (nh - btn_sz) / 2.0
            mute_rect = QRectF(btn_x, btn_y, btn_sz, btn_sz)
            wave_x = btn_x - wave_w - 9.0

            p.setPen(Qt.PenStyle.NoPen)
            bg_c = QColor(255, 69, 58, 165 if mute_hit else 95) if muted else QColor(255, 255, 255, 68 if mute_hit else 30)
            p.setBrush(bg_c)
            p.drawEllipse(mute_rect)
            mcx, mcy = mute_rect.center().x(), mute_rect.center().y()
            fg_m = QColor("#ffffff") if (muted or mute_hit) else QColor("#cbd5e1")
            p.setPen(QPen(fg_m, 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(mcx - 2.0, mcy - 4.4, 4.0, 6.2), 2.0, 2.0)
            p.drawArc(QRectF(mcx - 3.6, mcy - 2.0, 7.2, 6.2), 180 * 16, 180 * 16)
            p.drawLine(QPointF(mcx, mcy + 4.2), QPointF(mcx, mcy + 5.6))
            if muted:
                p.setPen(QPen(QColor("#ffffff"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(mcx - 4.5, mcy + 4.5), QPointF(mcx + 4.5, mcy - 4.5))
        else:
            wave_x = right - wave_w - 10.0

        # 3. Left-center: Live call duration elided safely up to waveform
        f_dur = _ui_font(9.0 if hovered else 8.0, QFont.Weight.Bold)
        p.setFont(f_dur)
        p.setPen(col)
        dur_x = left + 25.0
        dur_w = max(24.0, wave_x - dur_x - 6.0)
        dur_elided = QFontMetricsF(f_dur).elidedText(dur_text or "0:00", Qt.TextElideMode.ElideRight, dur_w)
        p.drawText(
            QRectF(dur_x, 0.0, dur_w, nh),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            dur_elided,
        )

        # 4. Dual-voice unified 6-bar visualizer
        max_bar_h = max(10.0, nh - 6.0)
        my_grad = QLinearGradient(wave_x, cy - max_bar_h / 2.0, wave_x, cy + max_bar_h / 2.0)
        if muted:
            my_grad.setColorAt(0.0, QColor("#ff453a"))
            my_grad.setColorAt(1.0, QColor("#ff6961"))
            my_glow = QColor(255, 69, 58, 70)
        else:
            my_grad.setColorAt(0.0, QColor("#4ade80"))
            my_grad.setColorAt(0.5, QColor("#30d158"))
            my_grad.setColorAt(1.0, QColor("#22c55e"))
            my_glow = QColor(48, 209, 88, 85)

        other_grad = QLinearGradient(wave_x, cy - max_bar_h / 2.0, wave_x, cy + max_bar_h / 2.0)
        other_grad.setColorAt(0.0, QColor("#ffb340"))
        other_grad.setColorAt(0.5, QColor("#ff9f0a"))
        other_grad.setColorAt(1.0, QColor("#f97316"))
        other_glow = QColor(255, 159, 10, 88)

        p.setPen(Qt.PenStyle.NoPen)
        for i, amp in enumerate(bars):
            is_mine = i < 3
            bx = wave_x + i * (bar_w + gap)
            bh = 2.2 if (is_mine and muted) else max(2.2, min(max_bar_h, float(amp) * max_bar_h))
            by = cy - bh / 2.0
            p.setBrush(my_glow if is_mine else other_glow)
            p.drawRoundedRect(QRectF(bx - 1.0, by - 1.0, bar_w + 2.0, bh + 2.0), 1.9, 1.9)
            p.setBrush(QBrush(my_grad if is_mine else other_grad))
            p.drawRoundedRect(QRectF(bx, by, bar_w, bh), 1.3, 1.3)

        return mute_rect

    def draw_color_swatch_pill(
        p: QPainter,
        left: float,
        right: float,
        nw: float,
        nh: float,
        hex_code: str,
    ) -> None:
        """Draw a colored circle swatch + copied color pill (#HEX / rgb / hsl) after using the Eyedropper."""
        cy = nh / 2.0
        sw_col = _parse_color_str(hex_code)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1.0))
        p.setBrush(sw_col)
        p.drawEllipse(QPointF(left + 15.0, cy), 5.6, 5.6)

        f_cop = _ui_font(7.0, QFont.Weight.Bold)
        cop_w = min(nw * 0.36, QFontMetricsF(f_cop).horizontalAdvance("Copied") + 8.0)

        f_hx = _ui_font(8.0, QFont.Weight.Bold)
        raw_s = (hex_code or "#38BDF8").strip()
        disp = raw_s.upper() if raw_s.startswith("#") else raw_s
        hx_l = left + 27.0
        hx_w = max(24.0, (right - cop_w - 12.0) - hx_l)
        elided_hx = QFontMetricsF(f_hx).elidedText(disp, Qt.TextElideMode.ElideRight, hx_w)

        p.setPen(QColor("#ffffff"))
        p.setFont(f_hx)
        p.drawText(QRectF(hx_l, 0.0, hx_w, nh), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_hx)

        p.setPen(QColor("#30d158"))
        p.setFont(f_cop)
        p.drawText(QRectF(right - cop_w - 8.0, 0.0, cop_w, nh), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "Copied")

    # ------------------------------------------------------------------
    # 2. Custom Vector Weather Badge Widget (for Dashboard Calendar)
    # ------------------------------------------------------------------

    class WeatherBadgeWidget(QWidget):
        """Hand-drawn vector weather icon + live temperature (e.g., sun + 27°) — zero emojis."""

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._condition = "clear_day"
            self._label = ""
            self.setFixedSize(56, 22)
            self.hide()

        def set_weather(self, ok: bool, condition: str, label: str) -> None:
            if not ok or not label:
                self.hide()
                return
            self._condition = condition or "clear_day"
            self._label = label
            f = _ui_font(9.5, QFont.Weight.Bold)
            w = max(56, int(math.ceil(25.0 + QFontMetricsF(f).horizontalAdvance(self._label) + 9.0)))
            self.setFixedSize(w, 22)
            self.show()
            self.update()

        def paintEvent(self, _event: Any) -> None:
            if not self._label:
                return
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            w = float(self.width())
            h = float(self.height())
            cy = h / 2.0
            cond = self._condition

            # Sleek condition-tinted translucent Apple pill container
            pill_bg = {
                "clear_day": QColor(251, 191, 36, 30),
                "clear_night": QColor(147, 197, 253, 30),
                "rain": QColor(56, 189, 248, 30),
                "storm": QColor(250, 204, 21, 28),
                "snow": QColor(224, 242, 254, 28),
            }.get(cond, QColor(255, 255, 255, 22))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(pill_bg)
            p.drawRoundedRect(QRectF(0.0, 0.0, w, h), h / 2.0, h / 2.0)

            ix = 13.5
            if cond == "clear_day":
                c = QColor("#fbbf24")
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                p.drawEllipse(QPointF(ix, cy), 3.1, 3.1)
                p.setPen(QPen(c, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for k in range(8):
                    a = k * (math.pi / 4.0)
                    p.drawLine(QPointF(ix + math.cos(a) * 4.5, cy + math.sin(a) * 4.5), QPointF(ix + math.cos(a) * 6.0, cy + math.sin(a) * 6.0))
            elif cond == "clear_night":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#93c5fd"))
                moon = QPainterPath()
                moon.addEllipse(QPointF(ix, cy), 4.6, 4.6)
                cut = QPainterPath()
                cut.addEllipse(QPointF(ix + 2.3, cy - 1.4), 3.9, 3.9)
                p.drawPath(moon.subtracted(cut))
            else:
                # Cloud silhouette
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#e2e8f0") if cond == "snow" else (QColor("#cbd5e1") if cond == "cloudy" else QColor("#94a3b8")))
                p.drawEllipse(QPointF(ix - 2.6, cy + 0.4), 3.1, 2.7)
                p.drawEllipse(QPointF(ix + 1.8, cy + 0.7), 2.8, 2.4)
                p.drawEllipse(QPointF(ix - 0.3, cy - 1.5), 3.4, 3.0)
                if cond == "rain":
                    p.setPen(QPen(QColor("#38bdf8"), 1.25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    for dx in (-2.2, 0.4, 3.0):
                        p.drawLine(QPointF(ix + dx, cy + 4.0), QPointF(ix + dx - 0.9, cy + 6.4))
                elif cond == "snow":
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#e0f2fe"))
                    for dx, dy in ((-2.4, 4.6), (0.3, 5.8), (2.9, 4.5)):
                        p.drawEllipse(QPointF(ix + dx, cy + dy), 1.05, 1.05)
                elif cond == "storm":
                    p.setPen(QPen(QColor("#facc15"), 1.35, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(ix + 0.6, cy + 2.2), QPointF(ix - 1.2, cy + 5.0))
                    p.drawLine(QPointF(ix - 1.2, cy + 5.0), QPointF(ix + 1.0, cy + 5.0))
                    p.drawLine(QPointF(ix + 1.0, cy + 5.0), QPointF(ix - 0.6, cy + 7.4))

            txt_col = {
                "clear_day": QColor("#fde68a"),
                "clear_night": QColor("#dbeafe"),
                "rain": QColor("#bae6fd"),
            }.get(cond, QColor("#e2e8f0"))
            p.setPen(txt_col)
            p.setFont(_ui_font(9.5, QFont.Weight.Bold))
            p.drawText(QRectF(23.0, 0.0, w - 31.0, h), Qt.AlignmentFlag.AlignCenter, self._label)

    # ------------------------------------------------------------------
    # 3. Draggable File Shelf Chip & Drop Boxes
    # ------------------------------------------------------------------

    class _ShelfFileChip(QFrame):
        removed = Signal(str)

        def __init__(self, file_path: str, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.file_path = file_path
            self._drag_start: Optional[QPointF] = None
            self.setFixedSize(124, 44)
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            self.setToolTip(f"Drag out to any app:\n{file_path}")
            self.setStyleSheet(
                "QFrame { background: rgba(255,255,255,0.07); border: none; border-radius: 12px; }"
                "QFrame:hover { background: rgba(255,255,255,0.12); }"
            )
            hl = QHBoxLayout(self)
            hl.setContentsMargins(8, 4, 6, 4)
            hl.setSpacing(6)

            ext = Path(file_path).suffix.upper().lstrip(".")[:4] or "FILE"
            badge = QLabel(ext)
            badge.setFixedSize(28, 28)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(
                "background: rgba(56,189,248,0.20); color: #7dd3fc; border-radius: 8px; "
                "font-size: 8px; font-weight: 800;"
            )
            hl.addWidget(badge)

            raw_name = Path(file_path).name
            f_nm = _ui_font(8.5, QFont.Weight.Bold)
            elided_name = QFontMetricsF(f_nm).elidedText(raw_name, Qt.TextElideMode.ElideMiddle, 52.0)
            name_lbl = QLabel(elided_name)
            name_lbl.setMinimumWidth(0)
            name_lbl.setFont(f_nm)
            name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            name_lbl.setStyleSheet("color: #f1f5f9; font-size: 10px; font-weight: 700; background: transparent;")
            hl.addWidget(name_lbl, stretch=1)

            btn_x = _VectorIconBtn(
                "close",
                size=16,
                fg="#64748b",
                fg_hover="#f87171",
                bg=QColor(0, 0, 0, 0),
                bg_hover=QColor(248, 113, 113, 36),
            )
            btn_x.setToolTip("Remove from shelf")
            btn_x.clicked.connect(lambda: self.removed.emit(self.file_path))
            hl.addWidget(btn_x)

        def mousePressEvent(self, event: Any) -> None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._drag_start = event.position()
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event: Any) -> None:
            if self._drag_start is not None and (event.position() - self._drag_start).manhattanLength() > 8:
                self._drag_start = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(self.file_path)])
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction)
                return
            super().mouseMoveEvent(event)

    class _ShelfDropBox(QFrame):
        """Parked-files shelf box accepting direct file drops with subtle hover highlight."""

        files_dropped = Signal(list)

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.setAcceptDrops(True)
            self.setMinimumWidth(0)
            self._hot = False
            self._update_style()

        def _update_style(self) -> None:
            if self._hot:
                self.setStyleSheet(
                    "QFrame { background: rgba(56,189,248,0.14); border: 1px solid rgba(56,189,248,0.45); border-radius: 16px; }"
                )
            else:
                self.setStyleSheet("QFrame { background: rgba(255,255,255,0.04); border: none; border-radius: 16px; }")

        def dragEnterEvent(self, event: Any) -> None:
            md = event.mimeData()
            if md and md.hasUrls() and any(u.toLocalFile() for u in md.urls()):
                self._hot = True
                self._update_style()
                event.acceptProposedAction()
                return
            event.ignore()

        def dragLeaveEvent(self, _event: Any) -> None:
            self._hot = False
            self._update_style()

        def dropEvent(self, event: Any) -> None:
            self._hot = False
            self._update_style()
            md = event.mimeData()
            urls = md.urls() if md else []
            paths = [os.path.normpath(u.toLocalFile()) for u in urls if u.toLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
                return
            event.ignore()

    class _VectorGlyphWidget(QWidget):
        """Standalone non-interactive QPainter vector icon widget."""

        def __init__(self, kind: str, size: int = 20, color: str = "#38bdf8", parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._kind = kind
            self._color = QColor(color)
            self.setFixedSize(size, size)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            _draw_vector_icon(p, self._kind, QRectF(1.0, 1.0, float(self.width()) - 2.0, float(self.height()) - 2.0), self._color)

    class _AskJarvisDropZone(QFrame):
        file_dropped = Signal(str)

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.setAcceptDrops(True)
            self.setFixedWidth(156)
            self._hot = False
            self._update_style()
            vl = QVBoxLayout(self)
            vl.setContentsMargins(10, 8, 10, 8)
            vl.setSpacing(4)
            vl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            vl.addWidget(_VectorGlyphWidget("spark", 22, "#38bdf8"), alignment=Qt.AlignmentFlag.AlignCenter)

            t = QLabel("Ask JARVIS")
            t.setMinimumWidth(0)
            t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            t.setStyleSheet("color: #38bdf8; font-size: 13px; font-weight: 800; background: transparent;")

            s = QLabel("Drop file or image\nto analyze instantly")
            s.setWordWrap(True)
            s.setMinimumWidth(0)
            s.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            s.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 600; background: transparent;")
            vl.addWidget(t)
            vl.addWidget(s)

        def _update_style(self) -> None:
            if self._hot:
                self.setStyleSheet("QFrame { background: rgba(56,189,248,0.22); border-radius: 16px; border: 1px solid rgba(56,189,248,0.55); }")
            else:
                self.setStyleSheet("QFrame { background: rgba(56,189,248,0.09); border-radius: 16px; border: none; }")

        def dragEnterEvent(self, event: Any) -> None:
            md = event.mimeData()
            if md and md.hasUrls() and any(u.toLocalFile() for u in md.urls()):
                self._hot = True
                self._update_style()
                event.acceptProposedAction()
                return
            event.ignore()

        def dragLeaveEvent(self, _event: Any) -> None:
            self._hot = False
            self._update_style()

        def dropEvent(self, event: Any) -> None:
            self._hot = False
            self._update_style()
            urls = event.mimeData().urls()
            if urls:
                local_p = urls[0].toLocalFile()
                if local_p:
                    self.file_dropped.emit(os.path.normpath(local_p))
                    event.acceptProposedAction()
                    return
            event.ignore()

    # ------------------------------------------------------------------
    # 3b. Clipboard Row & Empty State Widgets
    # ------------------------------------------------------------------

    class _ClipItemRow(QFrame):
        """Single persistent clipboard entry with elided preview, Pin toggle, and Remove button."""

        copy_requested = Signal(str)
        pin_toggled = Signal(str)
        remove_requested = Signal(str)

        def __init__(self, text: str, pinned: bool, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._full_text = text
            self._single_line = " ".join(text.splitlines()).strip() or text
            self._pinned = bool(pinned)
            self.setFixedHeight(28)
            self.setToolTip(text)
            bg = "rgba(56,189,248,0.10)" if self._pinned else "rgba(255,255,255,0.05)"
            self.setStyleSheet(
                f"QFrame {{ background: {bg}; border: none; border-radius: 10px; }}"
                "QFrame:hover { background: rgba(56,189,248,0.16); }"
            )
            hl = QHBoxLayout(self)
            hl.setContentsMargins(8, 2, 6, 2)
            hl.setSpacing(4)

            self._btn_copy = QPushButton("")
            self._btn_copy.setMinimumWidth(0)
            self._btn_copy.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._btn_copy.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self._btn_copy.setToolTip(text)
            self._btn_copy.setStyleSheet(
                "QPushButton { background: transparent; color: #e2e8f0; border: none; "
                "text-align: left; font-size: 11px; font-weight: 600; padding: 0 2px; }"
                "QPushButton:hover { color: #ffffff; }"
            )
            self._btn_copy.clicked.connect(lambda: self.copy_requested.emit(self._full_text))
            hl.addWidget(self._btn_copy, stretch=1)

            btn_pin = _VectorIconBtn(
                "pin",
                size=20,
                fg="#64748b",
                fg_hover="#7dd3fc",
                fg_active="#38bdf8",
                bg=QColor(0, 0, 0, 0),
                bg_hover=QColor(56, 189, 248, 36),
            )
            btn_pin.set_active(self._pinned)
            btn_pin.setToolTip("Unpin item" if self._pinned else "Pin item to top")
            btn_pin.clicked.connect(lambda: self.pin_toggled.emit(self._full_text))
            hl.addWidget(btn_pin)

            btn_del = _VectorIconBtn(
                "close",
                size=20,
                fg="#64748b",
                fg_hover="#f87171",
                bg=QColor(0, 0, 0, 0),
                bg_hover=QColor(248, 113, 113, 36),
            )
            btn_del.setToolTip("Remove from history")
            btn_del.clicked.connect(lambda: self.remove_requested.emit(self._full_text))
            hl.addWidget(btn_del)

            self._apply_elide()

        def _apply_elide(self) -> None:
            avail = max(80.0, float(self._btn_copy.width() or (self.width() - 68) or 360.0))
            fm = QFontMetricsF(_ui_font(9.5, QFont.Weight.DemiBold))
            self._btn_copy.setText(fm.elidedText(self._single_line, Qt.TextElideMode.ElideRight, avail))

        def resizeEvent(self, ev: Any) -> None:
            super().resizeEvent(ev)
            self._apply_elide()

    # ------------------------------------------------------------------
    # 4. Live Squircle Webcam Mirror Widget (PySide6.QtMultimedia)
    # ------------------------------------------------------------------

    class _SquircleMirrorWidget(QWidget):
        """Horizontally-mirrored squircle live webcam preview using native PySide6.QtMultimedia."""

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.setMinimumSize(240, 110)
            self._frame_img: Optional[QImage] = None
            self._status_msg = "Camera idle"
            self._camera: Any = None
            self._session: Any = None
            self._sink: Any = None
            self._active = False

        def start_camera(self) -> None:
            if self._active:
                return
            try:
                from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink

                cams = QMediaDevices.videoInputs()
                if not cams:
                    self._status_msg = "No webcam detected"
                    self.update()
                    return
                self._camera = QCamera(cams[0], self)
                try:
                    self._camera.errorOccurred.connect(self._on_camera_error)
                except Exception:
                    pass
                self._sink = QVideoSink(self)
                self._sink.videoFrameChanged.connect(self._on_frame)
                self._session = QMediaCaptureSession(self)
                self._session.setCamera(self._camera)
                self._session.setVideoSink(self._sink)
                self._camera.start()
                self._active = True
                self._status_msg = "Starting camera..."
                self.update()
            except Exception as exc:
                self._active = False
                self._status_msg = f"Camera error: {exc}"
                self.update()

        def _on_camera_error(self, err: Any, err_str: str = "") -> None:
            detail = (err_str or str(err) or "Unknown error").strip()
            self._status_msg = f"Camera error: {detail}"
            self._active = False
            self.update()

        def stop_camera(self) -> None:
            if self._sink is not None:
                try:
                    self._sink.videoFrameChanged.disconnect(self._on_frame)
                except Exception:
                    pass
            if self._camera is not None:
                try:
                    self._camera.errorOccurred.disconnect(self._on_camera_error)
                except Exception:
                    pass
                try:
                    self._camera.stop()
                except Exception:
                    pass
            if self._session is not None:
                try:
                    self._session.setCamera(None)
                except Exception:
                    pass
                try:
                    self._session.setVideoSink(None)
                except Exception:
                    pass
                try:
                    self._session.deleteLater()
                except Exception:
                    pass
            if self._sink is not None:
                try:
                    self._sink.deleteLater()
                except Exception:
                    pass
            if self._camera is not None:
                try:
                    self._camera.deleteLater()
                except Exception:
                    pass
            self._camera = None
            self._session = None
            self._sink = None
            self._active = False
            self._frame_img = None
            self.update()

        def _on_frame(self, video_frame: Any) -> None:
            if not self._active or not video_frame.isValid():
                return
            img = video_frame.toImage()
            if not img.isNull():
                # Mirror horizontally like a real mirror
                self._frame_img = img.mirrored(True, False)
                self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            rect = QRectF(0.0, 0.0, float(self.width()), float(self.height()))
            clip: QPainterPath
            try:
                cand = make_squircle_fn(rect) if callable(make_squircle_fn) else None
                if isinstance(cand, QPainterPath):
                    clip = cand
                else:
                    clip = QPainterPath()
                    clip.addRoundedRect(rect, 18.0, 18.0)
            except Exception:
                clip = QPainterPath()
                clip.addRoundedRect(rect, 18.0, 18.0)

            p.save()
            p.setClipPath(clip)
            if self._frame_img is not None and not self._frame_img.isNull():
                iw = float(self._frame_img.width())
                ih = float(self._frame_img.height())
                target_ar = rect.width() / max(1.0, rect.height())
                img_ar = iw / max(1.0, ih)
                if img_ar > target_ar:
                    crop_h = ih
                    crop_w = ih * target_ar
                else:
                    crop_w = iw
                    crop_h = iw / target_ar
                sx = (iw - crop_w) / 2.0
                sy = (ih - crop_h) / 2.0
                p.drawImage(rect, self._frame_img, QRectF(sx, sy, crop_w, crop_h))
            else:
                p.fillPath(clip, QColor(255, 255, 255, 12))
                p.setPen(QColor("#94a3b8"))
                p.setFont(_ui_font(10.5, QFont.Weight.DemiBold))
                p.drawText(
                    rect.adjusted(16.0, 8.0, -16.0, -8.0),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    self._status_msg,
                )
            p.restore()

            # Subtle 1px specular rim inside squircle border
            p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(clip)

    # ------------------------------------------------------------------
    # 4b. iPhone-Style 3-Dial 2D Timer Wheel with Mechanical Tick Sound
    # ------------------------------------------------------------------

    def _ensure_ios_tick_wav_file() -> Path:
        """Synthesize a crisp, audible iOS picker wheel tactile click WAV (44.1kHz, 16-bit mono) to .cache if missing."""
        wav_path = Path(__file__).resolve().parent.parent / ".cache" / "ios_wheel_tick_v2.wav"
        try:
            if wav_path.exists() and wav_path.stat().st_size > 44:
                return wav_path
        except Exception:
            pass
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        sr = 44100
        n_samples = int(sr * 0.055)
        pcm = bytearray()
        rng_state = 0x12345678
        for i in range(n_samples):
            t = i / sr
            if t < 0.016:
                rng_state = (1103515245 * rng_state + 12345) & 0x7FFFFFFF
                noise = ((rng_state / 0x3FFFFFFF) - 1.0) * math.exp(-t / 0.0007)
                click = (
                    0.50 * math.sin(2.0 * math.pi * 1750.0 * t) * math.exp(-t / 0.0024)
                    + 0.32 * math.sin(2.0 * math.pi * 680.0 * t) * math.exp(-t / 0.0036)
                    + 0.18 * math.sin(2.0 * math.pi * 3100.0 * t) * math.exp(-t / 0.0011)
                    + 0.25 * noise
                )
                fade_in = min(1.0, t / 0.00025)
                val = max(-32767, min(32767, int(click * fade_in * 24500.0)))
            else:
                val = 0
            pcm.extend(struct.pack("<h", val))
        data_sz = len(pcm)
        hdr = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", 36 + data_sz, b"WAVE",
            b"fmt ", 16, 1, 1, sr, sr * 2, 2, 16,
            b"data", data_sz,
        )
        wav_path.write_bytes(hdr + bytes(pcm))
        return wav_path

    _IOS_TICK_PATH = _ensure_ios_tick_wav_file()

    class _IPhoneTimerWheel(QWidget):
        """iPhone-style 2D 3-dial scroll picker (hours | min | sec) with crisp tick sounds per step."""

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.setFixedSize(416, 114)
            self.setMouseTracking(True)
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
            self._specs = (
                ("hours", 23, False),
                ("min", 59, True),
                ("sec", 59, True),
            )
            self._vals: list[int] = [0, 15, 0]
            self._disp: list[float] = [0.0, 15.0, 0.0]
            self._drag_col: int = -1
            self._drag_last_y: float = 0.0
            self._drag_accum: float = 0.0
            self._drag_moved: bool = False
            self._warn_until: float = 0.0
            self._tick_pool: list[Any] = []
            self._tick_idx: int = 0

            self._anim_timer = QTimer(self)
            self._anim_timer.setInterval(16)
            self._anim_timer.timeout.connect(self._tick_anim)
            QTimer.singleShot(60, self, self._preload_ticks)

        def _preload_ticks(self) -> None:
            if self._tick_pool:
                return
            try:
                from PySide6.QtMultimedia import QSoundEffect

                tick_path = _ensure_ios_tick_wav_file()
                url = QUrl.fromLocalFile(str(tick_path))
                for _ in range(4):
                    fx = QSoundEffect(self)
                    fx.setSource(url)
                    fx.setVolume(0.85)
                    self._tick_pool.append(fx)
            except Exception:
                pass

        def _play_tick(self) -> None:
            try:
                self._preload_ticks()
                if self._tick_pool:
                    fx = self._tick_pool[self._tick_idx % len(self._tick_pool)]
                    self._tick_idx += 1
                    fx.play()
                    return
            except Exception:
                pass
            if os.name == "nt":
                try:
                    import winsound

                    winsound.PlaySound(
                        str(_IOS_TICK_PATH),
                        winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
                    )
                except Exception:
                    pass

        def set_duration(self, hours: int, mins: int, secs: int) -> None:
            self._vals = [
                max(0, min(23, int(hours))),
                max(0, min(59, int(mins))),
                max(0, min(59, int(secs))),
            ]
            self._disp = [float(v) for v in self._vals]
            self.update()

        def flash_zero_warning(self) -> None:
            self._warn_until = time.perf_counter() + 1.1
            if not self._anim_timer.isActive():
                self._anim_timer.start()
            self.update()

        def total_seconds(self) -> int:
            return self._vals[0] * 3600 + self._vals[1] * 60 + self._vals[2]

        def formatted_label(self) -> str:
            h, m, s = self._vals
            parts = []
            if h > 0:
                parts.append(f"{h}h")
            if m > 0:
                parts.append(f"{m}m")
            if s > 0 or not parts:
                parts.append(f"{s}s")
            return " ".join(parts) + " Timer"

        def _col_at_x(self, x: float) -> int:
            w = max(1.0, float(self.width()))
            pill_w = min(w - 16.0, 400.0)
            pad = (w - pill_w) / 2.0
            col_w = pill_w / 3.0
            idx = int((x - pad) / max(1.0, col_w))
            return max(0, min(2, idx))

        def _step_col(self, col: int, delta: int) -> None:
            if delta == 0:
                return
            _lbl, max_v, wrap = self._specs[col]
            old_v = self._vals[col]
            if wrap:
                span = max_v + 1
                new_v = (old_v + delta) % span
                self._disp[col] += (new_v - old_v) - delta
            else:
                new_v = max(0, min(max_v, old_v + delta))
            if new_v != old_v:
                self._vals[col] = new_v
                self._play_tick()
                if not self._anim_timer.isActive():
                    self._anim_timer.start()
                self.update()

        def _tick_anim(self) -> None:
            moving = False
            for i in range(3):
                diff = float(self._vals[i]) - self._disp[i]
                if abs(diff) > 0.004:
                    self._disp[i] += diff * 0.30
                    moving = True
                else:
                    self._disp[i] = float(self._vals[i])
            if time.perf_counter() < self._warn_until:
                moving = True
            self.update()
            if not moving:
                self._anim_timer.stop()

        def wheelEvent(self, ev: Any) -> None:
            dy = ev.angleDelta().y()
            if dy == 0:
                return
            col = self._col_at_x(float(ev.position().x()))
            step = -1 if dy > 0 else 1
            self._step_col(col, step)
            ev.accept()

        def mousePressEvent(self, ev: Any) -> None:
            if ev.button() == Qt.MouseButton.LeftButton:
                self._drag_col = self._col_at_x(float(ev.position().x()))
                self._drag_last_y = float(ev.position().y())
                self._drag_accum = 0.0
                self._drag_moved = False
                self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
                ev.accept()
                return
            super().mousePressEvent(ev)

        def mouseMoveEvent(self, ev: Any) -> None:
            if self._drag_col >= 0:
                y = float(ev.position().y())
                dy = y - self._drag_last_y
                self._drag_last_y = y
                self._drag_accum += dy
                step_px = 22.0
                while self._drag_accum <= -step_px:
                    self._drag_accum += step_px
                    self._drag_moved = True
                    self._step_col(self._drag_col, 1)
                while self._drag_accum >= step_px:
                    self._drag_accum -= step_px
                    self._drag_moved = True
                    self._step_col(self._drag_col, -1)
                ev.accept()
                return
            super().mouseMoveEvent(ev)

        def mouseReleaseEvent(self, ev: Any) -> None:
            if self._drag_col >= 0:
                col = self._drag_col
                was_drag = self._drag_moved
                self._drag_col = -1
                self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
                if not was_drag:
                    cy = self.height() / 2.0
                    y = float(ev.position().y())
                    if y < cy - 15.0:
                        self._step_col(col, -1)
                    elif y > cy + 15.0:
                        self._step_col(col, 1)
                ev.accept()
                return
            super().mouseReleaseEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            w = float(self.width())
            h = float(self.height())
            cy = h / 2.0

            pill_w = min(w - 16.0, 400.0)
            pill_l = (w - pill_w) / 2.0
            pill_h = 30.0
            pill_r = QRectF(pill_l, cy - pill_h / 2.0, pill_w, pill_h)

            warn_rem = self._warn_until - time.perf_counter()
            if warn_rem > 0.0:
                alpha_w = int(round(160.0 * min(1.0, warn_rem)))
                p.setPen(QPen(QColor(255, 69, 58, alpha_w), 1.4))
                p.setBrush(QColor(255, 69, 58, int(round(42.0 * min(1.0, warn_rem)))))
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 26))
            p.drawRoundedRect(pill_r, 11.0, 11.0)

            col_w = pill_w / 3.0
            row_step = 23.0

            for ci, (unit_lbl, max_v, wrap) in enumerate(self._specs):
                col_l = pill_l + ci * col_w
                num_w = 44.0
                num_x = col_l + 14.0
                unit_x = num_x + num_w + 7.0
                unit_w = max(42.0, col_w - (unit_x - col_l) - 6.0)

                disp_v = self._disp[ci]
                center_int = int(round(disp_v))
                span = max_v + 1

                p.save()
                p.setClipRect(QRectF(col_l, 2.0, col_w, h - 4.0))
                for offset in (-2, -1, 0, 1, 2):
                    raw_i = center_int + offset
                    if wrap:
                        val_i = raw_i % span
                    else:
                        if raw_i < 0 or raw_i > max_v:
                            continue
                        val_i = raw_i
                    delta = float(raw_i) - disp_v
                    abs_d = abs(delta)
                    if abs_d > 2.35:
                        continue
                    ny = cy + delta * row_step
                    alpha_f = max(0.0, 1.0 - (abs_d / 2.25) ** 1.35)
                    alpha_i = int(round(255.0 * alpha_f))
                    f_sz = max(10.0, 17.0 - abs_d * 2.5)
                    weight = QFont.Weight.DemiBold if abs_d < 0.45 else QFont.Weight.Medium
                    p.setFont(_ui_font(f_sz, weight))
                    if abs_d < 0.45:
                        p.setPen(QColor(255, 255, 255, alpha_i))
                    else:
                        p.setPen(QColor(186, 196, 212, int(alpha_i * 0.72)))
                    p.drawText(
                        QRectF(num_x, ny - 13.0, num_w, 26.0),
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                        str(val_i),
                    )
                p.restore()

                p.setFont(_ui_font(10.5, QFont.Weight.DemiBold))
                p.setPen(QColor(241, 245, 249, 235))
                p.drawText(
                    QRectF(unit_x, cy - 13.0, unit_w, 26.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    unit_lbl,
                )

    class _CircularTimerActionBtn(QWidget):
        """Hand-drawn circular iOS Play (green) or Cancel/Stop (x) vector button."""

        clicked = Signal()

        def __init__(self, kind: str = "play", size: int = 34, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._kind = kind
            self._hovered = False
            self.setFixedSize(size, size)
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        def enterEvent(self, ev: Any) -> None:
            self._hovered = True
            self.update()
            super().enterEvent(ev)

        def leaveEvent(self, ev: Any) -> None:
            self._hovered = False
            self.update()
            super().leaveEvent(ev)

        def mousePressEvent(self, ev: Any) -> None:
            if ev.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit()
                return
            super().mousePressEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            r = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            cx, cy = r.center().x(), r.center().y()
            p.setPen(Qt.PenStyle.NoPen)
            if self._kind == "play":
                p.setBrush(QColor(48, 209, 88, 92 if self._hovered else 54))
                p.drawEllipse(r)
                p.setBrush(QColor("#ffffff" if self._hovered else "#30d158"))
                tri = QPolygonF([
                    QPointF(cx - 4.0, cy - 6.2),
                    QPointF(cx - 4.0, cy + 6.2),
                    QPointF(cx + 6.8, cy),
                ])
                p.drawPolygon(tri)
            else:
                p.setBrush(QColor(255, 69, 58, 92 if self._hovered else 42))
                p.drawEllipse(r)
                p.setPen(QPen(QColor("#ffffff" if self._hovered else "#ff6961"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(cx - 4.5, cy - 4.5), QPointF(cx + 4.5, cy + 4.5))
                p.drawLine(QPointF(cx + 4.5, cy - 4.5), QPointF(cx - 4.5, cy + 4.5))

    class _QuickToolCard(QPushButton):
        """Custom vector-icon Quick Tool card for Tab 5 (bounded minimumSizeHint + Focus Mode active badge)."""

        def __init__(
            self,
            icon_kind: str,
            title: str,
            subtitle: str,
            fg: str,
            bg: tuple[int, int, int, int],
            bg_hover: tuple[int, int, int, int],
            badge_inactive: str = "",
            badge_active: str = "ACTIVE",
            parent: Optional[QWidget] = None,
        ) -> None:
            super().__init__("", parent)
            self._icon_kind = icon_kind
            self._title = title
            self._subtitle = subtitle
            self._fg = QColor(fg)
            self._bg = QColor(*bg)
            self._bg_hover = QColor(*bg_hover)
            self._badge_inactive = badge_inactive
            self._badge_active = badge_active
            self._hovered = False
            self._active = False
            self.setMinimumWidth(0)
            self.setMinimumHeight(112)
            self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.setToolTip(f"{title} — {subtitle.replace(chr(10), ' ')}")

        def set_active(self, active: bool) -> None:
            self._active = bool(active)
            self.update()

        def is_active(self) -> bool:
            return self._active

        def sizeHint(self) -> QSize:
            return QSize(160, 140)

        def minimumSizeHint(self) -> QSize:
            return QSize(80, 112)

        def enterEvent(self, ev: Any) -> None:
            self._hovered = True
            self.update()
            super().enterEvent(ev)

        def leaveEvent(self, ev: Any) -> None:
            self._hovered = False
            self.update()
            super().leaveEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            w, h = float(self.width()), float(self.height())
            rect = QRectF(1.0, 1.0, max(1.0, w - 2.0), max(1.0, h - 2.0))

            if self._active:
                bg_c = QColor(self._fg.red(), self._fg.green(), self._fg.blue(), 68 if self._hovered else 52)
                p.setPen(QPen(QColor(self._fg.red(), self._fg.green(), self._fg.blue(), 190), 1.4))
            else:
                bg_c = self._bg_hover if self._hovered else self._bg
                p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg_c)
            p.drawRoundedRect(rect, 15.0, 15.0)

            badge_txt = self._badge_active if self._active else self._badge_inactive
            if badge_txt:
                bf = _ui_font(7.0, QFont.Weight.ExtraBold)
                bfm = QFontMetricsF(bf)
                bw = bfm.horizontalAdvance(badge_txt) + 12.0
                bh = 16.0
                br = QRectF(w - bw - 8.0, 8.0, bw, bh)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self._fg if self._active else QColor(255, 255, 255, 26))
                p.drawRoundedRect(br, 8.0, 8.0)
                p.setFont(bf)
                p.setPen(QColor("#07080b") if self._active else QColor("#cbd5e1"))
                p.drawText(br, Qt.AlignmentFlag.AlignCenter, badge_txt)

            icon_col = QColor("#ffffff") if (self._hovered or self._active) else self._fg
            icon_box = QRectF((w - 28.0) / 2.0, max(14.0, h * 0.14), 28.0, 28.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._fg.red(), self._fg.green(), self._fg.blue(), 46 if self._active else 30))
            p.drawEllipse(icon_box)
            _draw_vector_icon(p, self._icon_kind, icon_box.adjusted(5.5, 5.5, -5.5, -5.5), icon_col, active=self._active)

            tf = _ui_font(10.5, QFont.Weight.ExtraBold)
            tfm = QFontMetricsF(tf)
            title_y = icon_box.bottom() + 9.0
            title_w = max(24.0, w - 16.0)
            p.setFont(tf)
            p.setPen(QColor("#ffffff") if (self._hovered or self._active) else self._fg)
            p.drawText(
                QRectF(8.0, title_y, title_w, 18.0),
                Qt.AlignmentFlag.AlignCenter,
                tfm.elidedText(self._title, Qt.TextElideMode.ElideRight, title_w),
            )

            sf = _ui_font(8.5, QFont.Weight.DemiBold)
            p.setFont(sf)
            p.setPen(QColor("#e2e8f0") if (self._hovered or self._active) else QColor("#94a3b8"))
            sub_y = title_y + 20.0
            sub_h = max(16.0, h - sub_y - 8.0)
            p.drawText(
                QRectF(8.0, sub_y, title_w, sub_h),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                self._subtitle,
            )

    # ------------------------------------------------------------------
    # 5. Notch Utility Hub Page (Shelf | Clip | Mirror | Timer | Notes | Tools)
    # ------------------------------------------------------------------

    class NotchToolsPage(QWidget):
        """6-tab pitch-black borderless Utility Hub inside the Notch."""

        go_home = Signal()
        ask_jarvis_file = Signal(str)
        start_quick_timer = Signal(int, str)
        stop_quick_timer = Signal()
        launch_color_picker = Signal()
        launch_screen_snip = Signal()
        toggle_focus_mode = Signal()

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._shelf_files: list[str] = []
            self._clip_items: list[dict[str, Any]] = []
            self._tab_btns: list[_VectorPillBtn] = []
            self._last_cleared_note: Optional[str] = None
            self._restoring_note: bool = False
            self._active_timer_rem: float = 0.0
            self._active_timer_label: str = ""
            self._focus_card: Optional[_QuickToolCard] = None

            self._note_save_timer = QTimer(self)
            self._note_save_timer.setSingleShot(True)
            self._note_save_timer.timeout.connect(self._save_scratchpad_disk)

            self._note_copy_timer = QTimer(self)
            self._note_copy_timer.setSingleShot(True)
            self._note_copy_timer.timeout.connect(self._reset_note_copy_status)

            self._note_undo_timer = QTimer(self)
            self._note_undo_timer.setSingleShot(True)
            self._note_undo_timer.timeout.connect(self._expire_note_undo)

            self._clip_status_timer = QTimer(self)
            self._clip_status_timer.setSingleShot(True)
            self._clip_status_timer.timeout.connect(self._reset_clip_status)

            self._timer_hint_timer = QTimer(self)
            self._timer_hint_timer.setSingleShot(True)
            self._timer_hint_timer.timeout.connect(self._clear_timer_hint)

            root = QVBoxLayout(self)
            root.setContentsMargins(6, 2, 6, 4)
            root.setSpacing(6)

            # Top Tab Pill Bar + Back Button (100% custom vector icons)
            nav = QHBoxLayout()
            nav.setSpacing(4)
            btn_back = _VectorPillBtn(
                "back",
                "Home",
                height=26,
                accent="#ffffff",
                fg="#cbd5e1",
                bg=QColor(255, 255, 255, 18),
                bg_hover=QColor(255, 255, 255, 36),
            )
            btn_back.clicked.connect(self.go_home.emit)
            nav.addWidget(btn_back)
            nav.addStretch(1)

            tab_specs = (
                ("shelf", "Shelf"),
                ("clip", "Clip"),
                ("mirror", "Mirror"),
                ("timer", "Timer"),
                ("notes", "Notes"),
                ("tools", "Tools"),
            )
            for idx, (icon_kind, title) in enumerate(tab_specs):
                b = _VectorPillBtn(
                    icon_kind,
                    title,
                    height=26,
                    accent="#ff9f0a" if idx == 3 else "#38bdf8",
                    fg="#94a3b8",
                )
                b.clicked.connect(lambda _c=False, i=idx: self.select_tab(i))
                nav.addWidget(b)
                self._tab_btns.append(b)
            nav.addStretch(1)
            root.addLayout(nav)

            self._tabs = QStackedWidget()
            self._tabs.addWidget(self._build_shelf_tab())
            self._tabs.addWidget(self._build_clipboard_tab())
            self._tabs.addWidget(self._build_mirror_tab())
            self._tabs.addWidget(self._build_timer_tab())
            self._tabs.addWidget(self._build_notes_tab())
            self._tabs.addWidget(self._build_quick_tools_tab())
            root.addWidget(self._tabs, stretch=1)
            self.select_tab(0)

            # Keyboard shortcuts Ctrl+1..6
            self._tab_shortcuts: list[QShortcut] = []
            for idx in range(6):
                sc = QShortcut(QKeySequence(f"Ctrl+{idx + 1}"), self)
                sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                sc.activated.connect(lambda i=idx: self.select_tab(i))
                self._tab_shortcuts.append(sc)

            # Load persisted clipboard history before reading current clipboard
            self._load_clipboard_disk()

            # Hook live Windows clipboard changes
            cb = QApplication.clipboard()
            if cb is not None:
                cb.dataChanged.connect(self._on_clipboard_changed)
                self._on_clipboard_changed()

        def keyPressEvent(self, ev: Any) -> None:
            mods = ev.modifiers()
            key = ev.key()
            if mods & Qt.KeyboardModifier.ControlModifier:
                if Qt.Key.Key_1 <= key <= Qt.Key.Key_6:
                    self.select_tab(int(key - Qt.Key.Key_1))
                    ev.accept()
                    return
            if key == Qt.Key.Key_Escape:
                self._mirror.stop_camera()
                if self.parent() is None:
                    self.go_home.emit()
                    ev.accept()
                else:
                    # Let NotchOverlayWindow handle Esc-to-idle collapse
                    ev.ignore()
                return
            super().keyPressEvent(ev)

        def is_mirror_active(self) -> bool:
            return bool(getattr(self._mirror, "_active", False))

        def set_focus_mode_active(self, active: bool) -> None:
            if self._focus_card is not None:
                self._focus_card.set_active(bool(active))

        def set_timer_state(
            self,
            active: bool,
            fmt: str = "",
            remaining_sec: float = 0.0,
            label: str = "",
        ) -> None:
            self._active_timer_rem = max(0.0, float(remaining_sec or 0.0))
            self._active_timer_label = (label or "").strip()
            if active:
                self._active_timer_fmt_lbl.setText(fmt or "00:00")
                lbl_txt = self._active_timer_label or "Active Timer"
                fm = QFontMetricsF(_ui_font(10.5, QFont.Weight.Bold))
                avail = max(120.0, float(self._timer_active_page.width() or 460.0) - 40.0)
                self._active_timer_name_lbl.setText(fm.elidedText(lbl_txt, Qt.TextElideMode.ElideRight, avail))
                self._active_timer_name_lbl.setToolTip(lbl_txt)
                self._timer_stack.setCurrentIndex(1)
            else:
                self._timer_stack.setCurrentIndex(0)

        def select_tab(self, idx: int) -> None:
            idx = max(0, min(5, int(idx)))
            prev = self._tabs.currentIndex()
            if prev == 2 and idx != 2:
                self._mirror.stop_camera()
            self._tabs.setCurrentIndex(idx)
            for i, b in enumerate(self._tab_btns):
                b.set_active(i == idx, accent="#ff9f0a" if i == 3 else "#38bdf8")
            if idx == 2 and self.isVisible():
                self._mirror.start_camera()

        def on_hidden(self) -> None:
            """Always turn off webcam immediately when closing or leaving Tools."""
            self._mirror.stop_camera()

        # --- Tab 0: Drag-and-Drop File Shelf + Ask JARVIS ---
        def _build_shelf_tab(self) -> QWidget:
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(10)

            # Left: Parked Files Tray (direct drag & drop support)
            self._shelf_box = _ShelfDropBox()
            self._shelf_box.files_dropped.connect(self.add_shelf_files)
            s_vl = QVBoxLayout(self._shelf_box)
            s_vl.setContentsMargins(10, 8, 10, 8)
            s_vl.setSpacing(6)
            self._shelf_hint = QLabel("Drop files here to park them — drag back out to any app")
            self._shelf_hint.setWordWrap(True)
            self._shelf_hint.setMinimumWidth(0)
            self._shelf_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._shelf_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._shelf_hint.setStyleSheet("color: #64748b; font-size: 11px; font-weight: 600; background: transparent;")
            s_vl.addWidget(self._shelf_hint)

            self._shelf_row_widget = QWidget()
            self._shelf_row_widget.setStyleSheet("background: transparent;")
            self._shelf_row = QHBoxLayout(self._shelf_row_widget)
            self._shelf_row.setContentsMargins(0, 0, 0, 0)
            self._shelf_row.setSpacing(8)
            self._shelf_row.addStretch(1)

            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setMinimumWidth(0)
            sc.setMinimumHeight(0)
            sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            sc.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            sc.setStyleSheet(_DARK_SCROLLBAR_QSS)
            sc.setWidget(self._shelf_row_widget)
            s_vl.addWidget(sc, stretch=1)
            hl.addWidget(self._shelf_box, stretch=1)

            # Right: Ask JARVIS Drop Zone
            self._jarvis_drop = _AskJarvisDropZone()
            self._jarvis_drop.file_dropped.connect(self.ask_jarvis_file.emit)
            hl.addWidget(self._jarvis_drop)
            return w

        def add_shelf_files(self, paths: list[str]) -> None:
            for p in paths:
                if p and os.path.exists(p) and p not in self._shelf_files:
                    self._shelf_files.insert(0, p)
            self._shelf_files = self._shelf_files[:10]
            self._rebuild_shelf_ui()

        def _remove_shelf_file(self, path: str) -> None:
            if path in self._shelf_files:
                self._shelf_files.remove(path)
                self._rebuild_shelf_ui()

        def _rebuild_shelf_ui(self) -> None:
            while self._shelf_row.count():
                item = self._shelf_row.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self._shelf_hint.setVisible(len(self._shelf_files) == 0)
            for p in self._shelf_files:
                chip = _ShelfFileChip(p)
                chip.removed.connect(self._remove_shelf_file)
                self._shelf_row.addWidget(chip)
            self._shelf_row.addStretch(1)

        # --- Tab 1: Persistent Clipboard History (max 15, pinned protected) ---
        def _clipboard_path(self) -> Path:
            p = Path(__file__).resolve().parent.parent / ".cache" / "notch_clipboard.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            return p

        def _load_clipboard_disk(self) -> None:
            try:
                cp = self._clipboard_path()
                if not cp.exists():
                    return
                raw = json.loads(cp.read_text(encoding="utf-8", errors="ignore"))
                if not isinstance(raw, list):
                    return
                items: list[dict[str, Any]] = []
                seen: set[str] = set()
                for entry in raw:
                    if isinstance(entry, dict):
                        txt = str(entry.get("text") or "").strip()
                        pinned = bool(entry.get("pinned", False))
                    elif isinstance(entry, str):
                        txt = entry.strip()
                        pinned = False
                    else:
                        continue
                    if txt and txt not in seen:
                        seen.add(txt)
                        items.append({"text": txt, "pinned": pinned})
                pinned_list = [it for it in items if it["pinned"]]
                unpinned_list = [it for it in items if not it["pinned"]]
                self._clip_items = (pinned_list + unpinned_list)[:15]
                self._rebuild_clipboard_ui()
            except Exception:
                pass

        def _save_clipboard_disk(self) -> None:
            try:
                self._clipboard_path().write_text(
                    json.dumps(self._clip_items, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass

        def _build_clipboard_tab(self) -> QWidget:
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(6)

            hdr = QHBoxLayout()
            hdr.setSpacing(6)
            self._clip_status = QLabel("Click any copied item to restore it to your clipboard")
            self._clip_status.setMinimumWidth(0)
            self._clip_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._clip_status.setStyleSheet("color: #64748b; font-size: 10.5px; font-weight: 600; background: transparent;")
            hdr.addWidget(self._clip_status, stretch=1)

            self._btn_clip_clear = QPushButton("Clear All")
            self._btn_clip_clear.setMinimumWidth(0)
            self._btn_clip_clear.setFixedHeight(22)
            self._btn_clip_clear.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self._btn_clip_clear.setToolTip("Clear unpinned items (click again to clear pinned)")
            self._btn_clip_clear.setStyleSheet(
                "QPushButton { background: rgba(248,113,113,0.14); color: #f87171; border: none; "
                "border-radius: 10px; padding: 0 9px; font-size: 10px; font-weight: 700; }"
                "QPushButton:hover { background: rgba(248,113,113,0.28); color: #ffffff; }"
            )
            self._btn_clip_clear.clicked.connect(self._clear_clipboard_history)
            hdr.addWidget(self._btn_clip_clear)
            vl.addLayout(hdr)

            self._clip_stack = QStackedWidget()

            # Page 0: Empty state with custom vector clipboard glyph
            empty_w = QWidget()
            evl = QVBoxLayout(empty_w)
            evl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            evl.setSpacing(4)
            evl.addWidget(_VectorGlyphWidget("clip", 28, "#475569"), alignment=Qt.AlignmentFlag.AlignCenter)
            e_t = QLabel("Clipboard history is empty")
            e_t.setMinimumWidth(0)
            e_t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            e_t.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 700; background: transparent;")
            e_s = QLabel("Copy text anywhere to capture up to 15 items")
            e_s.setMinimumWidth(0)
            e_s.setWordWrap(True)
            e_s.setAlignment(Qt.AlignmentFlag.AlignCenter)
            e_s.setStyleSheet("color: #64748b; font-size: 10px; font-weight: 600; background: transparent;")
            evl.addWidget(e_t)
            evl.addWidget(e_s)
            self._clip_stack.addWidget(empty_w)

            # Page 1: Scrollable list of clipboard rows
            self._clip_list_widget = QWidget()
            self._clip_list_widget.setStyleSheet("background: transparent;")
            self._clip_list_layout = QVBoxLayout(self._clip_list_widget)
            self._clip_list_layout.setContentsMargins(0, 0, 2, 0)
            self._clip_list_layout.setSpacing(4)
            self._clip_list_layout.addStretch(1)

            sc = QScrollArea()
            sc.setWidgetResizable(True)
            sc.setFrameShape(QFrame.Shape.NoFrame)
            sc.setMinimumWidth(0)
            sc.setMinimumHeight(0)
            sc.setStyleSheet(_DARK_SCROLLBAR_QSS)
            sc.setWidget(self._clip_list_widget)
            self._clip_stack.addWidget(sc)

            vl.addWidget(self._clip_stack, stretch=1)
            self._rebuild_clipboard_ui()
            return w

        def _on_clipboard_changed(self) -> None:
            cb = QApplication.clipboard()
            if cb is None:
                return
            txt = (cb.text() or "").strip()
            if not txt:
                return
            was_pinned = False
            for it in self._clip_items:
                if it["text"] == txt:
                    was_pinned = bool(it["pinned"])
                    self._clip_items.remove(it)
                    break
            pinned_list = [it for it in self._clip_items if it["pinned"]]
            unpinned_list = [it for it in self._clip_items if not it["pinned"]]
            new_entry = {"text": txt, "pinned": was_pinned}
            if was_pinned:
                pinned_list.insert(0, new_entry)
            else:
                unpinned_list.insert(0, new_entry)
            # Keep pinned items protected from FIFO eviction up to 15 total
            max_unpinned = max(0, 15 - len(pinned_list))
            self._clip_items = (pinned_list[:15] + unpinned_list[:max_unpinned])[:15]
            self._save_clipboard_disk()
            self._rebuild_clipboard_ui()

        def _reset_clip_status(self) -> None:
            self._clip_status.setText("Click any copied item to restore it to your clipboard")
            self._clip_status.setStyleSheet("color: #64748b; font-size: 10.5px; font-weight: 600; background: transparent;")

        def _copy_back(self, txt: str) -> None:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(txt)
            self._clip_status.setText("Copied to clipboard!")
            self._clip_status.setStyleSheet("color: #30d158; font-size: 10.5px; font-weight: 700; background: transparent;")
            self._clip_status_timer.start(1400)

        def _toggle_pin_clip(self, txt: str) -> None:
            for it in self._clip_items:
                if it["text"] == txt:
                    it["pinned"] = not bool(it["pinned"])
                    break
            pinned_list = [it for it in self._clip_items if it["pinned"]]
            unpinned_list = [it for it in self._clip_items if not it["pinned"]]
            self._clip_items = (pinned_list + unpinned_list)[:15]
            self._save_clipboard_disk()
            self._rebuild_clipboard_ui()

        def _remove_clip_item(self, txt: str) -> None:
            self._clip_items = [it for it in self._clip_items if it["text"] != txt]
            self._save_clipboard_disk()
            self._rebuild_clipboard_ui()

        def _clear_clipboard_history(self) -> None:
            unpinned = [it for it in self._clip_items if not it["pinned"]]
            if unpinned:
                self._clip_items = [it for it in self._clip_items if it["pinned"]]
                self._clip_status.setText("Cleared unpinned history" if self._clip_items else "Clipboard history cleared")
            else:
                self._clip_items = []
                self._clip_status.setText("Clipboard history cleared")
            self._clip_status.setStyleSheet("color: #94a3b8; font-size: 10.5px; font-weight: 700; background: transparent;")
            self._clip_status_timer.start(1400)
            self._save_clipboard_disk()
            self._rebuild_clipboard_ui()

        def _rebuild_clipboard_ui(self) -> None:
            while self._clip_list_layout.count():
                item = self._clip_list_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            has_items = len(self._clip_items) > 0
            self._clip_stack.setCurrentIndex(1 if has_items else 0)
            self._btn_clip_clear.setEnabled(has_items)
            for it in self._clip_items:
                row = _ClipItemRow(it["text"], bool(it["pinned"]))
                row.copy_requested.connect(self._copy_back)
                row.pin_toggled.connect(self._toggle_pin_clip)
                row.remove_requested.connect(self._remove_clip_item)
                self._clip_list_layout.addWidget(row)
            self._clip_list_layout.addStretch(1)

        # --- Tab 2: Full-Notch Live Webcam Mirror ---
        def _build_mirror_tab(self) -> QWidget:
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(0)

            self._mirror = _SquircleMirrorWidget()
            vl.addWidget(self._mirror, stretch=1)
            return w

        # --- Tab 3: Presets + 3-Dial 2D Timer Wheel + Live Active Countdown ---
        def _build_timer_tab(self) -> QWidget:
            w = QWidget()
            outer = QVBoxLayout(w)
            outer.setContentsMargins(4, 0, 4, 2)
            outer.setSpacing(0)

            self._timer_stack = QStackedWidget()

            # Page 0: Presets + Wheel + Play/Stop
            picker_page = QWidget()
            vl = QVBoxLayout(picker_page)
            vl.setContentsMargins(0, 0, 0, 0)
            vl.setSpacing(4)
            vl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            preset_row = QHBoxLayout()
            preset_row.setSpacing(5)
            preset_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
            for mins in (1, 5, 10, 15, 25, 45):
                pb = QPushButton(f"{mins}m")
                pb.setMinimumWidth(0)
                pb.setFixedHeight(22)
                pb.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
                pb.setToolTip(f"Start {mins}-minute timer")
                pb.setStyleSheet(
                    "QPushButton { background: rgba(255,159,10,0.14); color: #ffb340; border: none; "
                    "border-radius: 11px; padding: 0 10px; font-size: 10px; font-weight: 800; }"
                    "QPushButton:hover { background: rgba(255,159,10,0.32); color: #ffffff; }"
                )
                pb.clicked.connect(lambda _c=False, m=mins: self._on_preset_start(m))
                preset_row.addWidget(pb)
            vl.addLayout(preset_row)

            self._timer_wheel = _IPhoneTimerWheel()
            vl.addWidget(self._timer_wheel, alignment=Qt.AlignmentFlag.AlignCenter)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(12)
            btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_stop = _CircularTimerActionBtn("stop", size=32)
            btn_stop.setToolTip("Cancel active timer")
            btn_stop.clicked.connect(self.stop_quick_timer.emit)
            btn_row.addWidget(btn_stop)

            btn_play = _CircularTimerActionBtn("play", size=34)
            btn_play.setToolTip("Start timer")
            btn_play.clicked.connect(self._on_wheel_start)
            btn_row.addWidget(btn_play)

            self._timer_hint_lbl = QLabel("")
            self._timer_hint_lbl.setMinimumWidth(0)
            self._timer_hint_lbl.setStyleSheet("color: #f87171; font-size: 10px; font-weight: 700; background: transparent;")
            self._timer_hint_lbl.hide()
            btn_row.addWidget(self._timer_hint_lbl)

            vl.addLayout(btn_row)
            self._timer_stack.addWidget(picker_page)

            # Page 1: Live Active Countdown View
            self._timer_active_page = QWidget()
            avl = QVBoxLayout(self._timer_active_page)
            avl.setContentsMargins(16, 6, 16, 6)
            avl.setSpacing(8)
            avl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            self._active_timer_name_lbl = QLabel("Active Timer")
            self._active_timer_name_lbl.setMinimumWidth(0)
            self._active_timer_name_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._active_timer_name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._active_timer_name_lbl.setStyleSheet("color: #ffb340; font-size: 11px; font-weight: 800; background: transparent;")
            avl.addWidget(self._active_timer_name_lbl)

            self._active_timer_fmt_lbl = QLabel("00:00")
            self._active_timer_fmt_lbl.setMinimumWidth(0)
            self._active_timer_fmt_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._active_timer_fmt_lbl.setStyleSheet("color: #ffffff; font-size: 32px; font-weight: 800; background: transparent;")
            avl.addWidget(self._active_timer_fmt_lbl)

            act_row = QHBoxLayout()
            act_row.setSpacing(10)
            act_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

            b_plus1m = QPushButton("+1m")
            b_plus1m.setMinimumWidth(0)
            b_plus1m.setFixedHeight(28)
            b_plus1m.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b_plus1m.setStyleSheet(
                "QPushButton { background: rgba(255,159,10,0.22); color: #ff9f0a; border: none; "
                "border-radius: 14px; padding: 0 14px; font-size: 11px; font-weight: 800; }"
                "QPushButton:hover { background: rgba(255,159,10,0.38); color: #ffffff; }"
            )
            b_plus1m.clicked.connect(self._on_add_one_minute)
            act_row.addWidget(b_plus1m)

            b_stop_act = QPushButton("Stop")
            b_stop_act.setMinimumWidth(0)
            b_stop_act.setFixedHeight(28)
            b_stop_act.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b_stop_act.setStyleSheet(
                "QPushButton { background: rgba(255,69,58,0.22); color: #ff6961; border: none; "
                "border-radius: 14px; padding: 0 14px; font-size: 11px; font-weight: 800; }"
                "QPushButton:hover { background: rgba(255,69,58,0.38); color: #ffffff; }"
            )
            b_stop_act.clicked.connect(self.stop_quick_timer.emit)
            act_row.addWidget(b_stop_act)

            avl.addLayout(act_row)
            self._timer_stack.addWidget(self._timer_active_page)

            outer.addWidget(self._timer_stack)
            return w

        def _on_preset_start(self, mins: int) -> None:
            self._timer_wheel.set_duration(0, mins, 0)
            self._clear_timer_hint()
            self.start_quick_timer.emit(mins * 60, f"{mins}m Timer")

        def _on_add_one_minute(self) -> None:
            new_secs = max(60, int(round(self._active_timer_rem)) + 60)
            self.start_quick_timer.emit(new_secs, self._active_timer_label or "Timer")

        def _clear_timer_hint(self) -> None:
            self._timer_hint_lbl.hide()
            self._timer_hint_lbl.setText("")

        def _on_wheel_start(self) -> None:
            secs = self._timer_wheel.total_seconds()
            if secs <= 0:
                self._timer_wheel.flash_zero_warning()
                self._timer_hint_lbl.setText("Set duration > 0s")
                self._timer_hint_lbl.show()
                self._timer_hint_timer.start(1400)
                return
            self._clear_timer_hint()
            self.start_quick_timer.emit(secs, self._timer_wheel.formatted_label())

        # --- Tab 4: Persistent Quick Sticky Note / Scratchpad ---
        def _scratchpad_path(self) -> Path:
            p = Path(__file__).resolve().parent.parent / ".cache" / "notch_scratchpad.txt"
            p.parent.mkdir(parents=True, exist_ok=True)
            return p

        def _format_note_status(self, state: str = "saved") -> str:
            txt = self._note_edit.toPlainText()
            n_chars = len(txt)
            n_words = len(txt.split()) if txt.strip() else 0
            return f"{n_chars} chars · {n_words} words · {state}"

        def _build_notes_tab(self) -> QWidget:
            w = QWidget()
            vl = QVBoxLayout(w)
            vl.setContentsMargins(2, 0, 2, 0)
            vl.setSpacing(6)

            self._note_edit = QTextEdit()
            self._note_edit.setMinimumWidth(0)
            self._note_edit.setPlaceholderText("Quick scratchpad — jot a link, snippet, or idea (auto-saved)...")
            self._note_edit.setStyleSheet(
                "QTextEdit { background: rgba(255,255,255,0.05); color: #f1f5f9; border: none; "
                "border-radius: 12px; padding: 8px 10px; font-size: 11.5px; }"
                + _DARK_SCROLLBAR_QSS
            )
            try:
                sp = self._scratchpad_path()
                if sp.exists():
                    self._note_edit.setPlainText(sp.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                pass
            self._note_edit.textChanged.connect(self._on_note_changed)
            vl.addWidget(self._note_edit, stretch=1)

            bar = QHBoxLayout()
            bar.setSpacing(6)
            self._note_status = QLabel(self._format_note_status("saved"))
            self._note_status.setMinimumWidth(0)
            self._note_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._note_status.setStyleSheet("color: #64748b; font-size: 10px; font-weight: 600; background: transparent;")
            bar.addWidget(self._note_status, stretch=1)

            b_copy = QPushButton("Copy All")
            b_copy.setMinimumWidth(0)
            b_copy.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b_copy.setFixedHeight(24)
            b_copy.setStyleSheet(
                "QPushButton { background: rgba(56,189,248,0.16); color: #38bdf8; border: none; "
                "border-radius: 10px; padding: 0 10px; font-size: 10px; font-weight: 700; }"
                "QPushButton:hover { background: rgba(56,189,248,0.30); color: #ffffff; }"
            )
            b_copy.clicked.connect(self._copy_scratchpad)
            bar.addWidget(b_copy)

            self._btn_note_clr = QPushButton("Clear")
            self._btn_note_clr.setMinimumWidth(0)
            self._btn_note_clr.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self._btn_note_clr.setFixedHeight(24)
            self._set_clear_btn_mode(undo=False)
            self._btn_note_clr.clicked.connect(self._on_clear_or_undo_note)
            bar.addWidget(self._btn_note_clr)
            vl.addLayout(bar)
            return w

        def _set_clear_btn_mode(self, undo: bool) -> None:
            if undo:
                self._btn_note_clr.setText("Undo Clear")
                self._btn_note_clr.setStyleSheet(
                    "QPushButton { background: rgba(56,189,248,0.22); color: #38bdf8; border: none; "
                    "border-radius: 10px; padding: 0 10px; font-size: 10px; font-weight: 800; }"
                    "QPushButton:hover { background: rgba(56,189,248,0.38); color: #ffffff; }"
                )
            else:
                self._btn_note_clr.setText("Clear")
                self._btn_note_clr.setStyleSheet(
                    "QPushButton { background: rgba(248,113,113,0.14); color: #f87171; border: none; "
                    "border-radius: 10px; padding: 0 10px; font-size: 10px; font-weight: 700; }"
                    "QPushButton:hover { background: rgba(248,113,113,0.28); color: #ffffff; }"
                )

        def _on_clear_or_undo_note(self) -> None:
            if self._last_cleared_note is not None:
                restored = self._last_cleared_note
                self._last_cleared_note = None
                self._note_undo_timer.stop()
                self._restoring_note = True
                try:
                    self._note_edit.setPlainText(restored)
                finally:
                    self._restoring_note = False
                self._set_clear_btn_mode(undo=False)
                self._save_scratchpad_disk()
                return
            txt = self._note_edit.toPlainText()
            if not txt:
                return
            self._last_cleared_note = txt
            self._restoring_note = True
            try:
                self._note_edit.clear()
            finally:
                self._restoring_note = False
            self._set_clear_btn_mode(undo=True)
            self._note_undo_timer.start(6000)
            self._on_note_changed()

        def _expire_note_undo(self) -> None:
            self._last_cleared_note = None
            self._set_clear_btn_mode(undo=False)

        def _on_note_changed(self) -> None:
            if not self._restoring_note and self._last_cleared_note is not None and self._note_edit.toPlainText():
                self._expire_note_undo()
                self._note_undo_timer.stop()
            self._note_status.setText(self._format_note_status("saving..."))
            self._note_status.setStyleSheet("color: #94a3b8; font-size: 10px; font-weight: 600; background: transparent;")
            self._note_save_timer.start(450)

        def _save_scratchpad_disk(self) -> None:
            try:
                txt = self._note_edit.toPlainText()
                self._scratchpad_path().write_text(txt, encoding="utf-8")
                self._note_status.setText(self._format_note_status("saved"))
                self._note_status.setStyleSheet("color: #64748b; font-size: 10px; font-weight: 600; background: transparent;")
            except Exception:
                self._note_status.setText("Save failed")
                self._note_status.setStyleSheet("color: #f87171; font-size: 10px; font-weight: 700; background: transparent;")

        def _reset_note_copy_status(self) -> None:
            self._note_status.setText(self._format_note_status("saved"))
            self._note_status.setStyleSheet("color: #64748b; font-size: 10px; font-weight: 600; background: transparent;")

        def _copy_scratchpad(self) -> None:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(self._note_edit.toPlainText())
                self._note_status.setText("Copied to clipboard!")
                self._note_status.setStyleSheet("color: #30d158; font-size: 10px; font-weight: 700; background: transparent;")
                self._note_copy_timer.start(1500)

        # --- Tab 5: Quick Tools (Color Picker | Region Snip -> Ask JARVIS | Focus Mode) ---
        def _build_quick_tools_tab(self) -> QWidget:
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(4, 4, 4, 4)
            hl.setSpacing(10)

            cards = (
                (
                    "eyedropper",
                    "Color Picker",
                    "Zoomed magnifier loupe\nCopies #HEX / RGB / HSL",
                    "#38bdf8",
                    (56, 189, 248, 33),
                    (56, 189, 248, 66),
                    "",
                    "",
                    self.launch_color_picker.emit,
                    False,
                ),
                (
                    "snip",
                    "Snip → JARVIS",
                    "Drag any screen region\nVision AI analyzes it live",
                    "#a855f7",
                    (168, 85, 247, 36),
                    (168, 85, 247, 72),
                    "",
                    "",
                    self.launch_screen_snip.emit,
                    False,
                ),
                (
                    "focus",
                    "Focus Mode",
                    "25m Pomodoro + Quiet\nMutes notch distractions",
                    "#ff9f0a",
                    (255, 159, 10, 36),
                    (255, 159, 10, 72),
                    "25M",
                    "ACTIVE",
                    self.toggle_focus_mode.emit,
                    True,
                ),
            )
            for icon_kind, title, sub, fg, bg, bg_h, b_inact, b_act, cb, is_focus in cards:
                card = _QuickToolCard(
                    icon_kind=icon_kind,
                    title=title,
                    subtitle=sub,
                    fg=fg,
                    bg=bg,
                    bg_hover=bg_h,
                    badge_inactive=b_inact,
                    badge_active=b_act or "ACTIVE",
                )
                card.clicked.connect(cb)
                if is_focus:
                    self._focus_card = card
                hl.addWidget(card, stretch=1)
            return w

    # ------------------------------------------------------------------
    # 5b. Fullscreen Eyedropper Color Picker & Region Snip Overlays
    # ------------------------------------------------------------------

    class ScreenColorPickerOverlay(QWidget):
        """Multi-monitor fullscreen magnifier loupe with arrow nudge & #HEX / RGB / HSL format cycle."""

        color_picked = Signal(str)
        cancelled = Signal()

        def __init__(self) -> None:
            super().__init__(None)
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setMouseTracking(True)
            self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            self._fmt_modes = ("hex", "rgb", "hsl")
            self._fmt_idx = 0
            self._ignore_move = False
            self._v_geo = QRect(0, 0, 1920, 1080)
            self._screen_pm = QPixmap()
            self._screen_img = QImage()
            self._dpr = 1.0
            self._cur_pt = QPointF(0.0, 0.0)
            self._cur_hex = "#000000"
            self._last_loupe_rect = QRectF()
            self._last_pill_rect = QRectF()
            self._refresh_capture()

        def _refresh_capture(self) -> None:
            self._v_geo, self._screen_pm, self._dpr = _capture_virtual_desktop()
            self._screen_img = self._screen_pm.toImage()
            self.setGeometry(self._v_geo)
            pt = QPointF(self.mapFromGlobal(QCursor.pos()))
            self._cur_pt = QPointF(
                max(0.0, min(max(0.0, float(self.width() - 1)), pt.x())),
                max(0.0, min(max(0.0, float(self.height() - 1)), pt.y())),
            )
            _c, self._cur_hex = self._sample_hex(self._cur_pt)

        def start_capture(self, show: bool = True) -> None:
            self._refresh_capture()
            if show:
                self.show()
                self.raise_()
                self.activateWindow()
                self.setFocus()
            self.update()

        def showEvent(self, ev: Any) -> None:
            super().showEvent(ev)
            self.setFocus()

        def _sample_hex(self, pt: QPointF) -> tuple[QColor, str]:
            if self._screen_img.isNull():
                return QColor("#000000"), "#000000"
            ix = max(0, min(self._screen_img.width() - 1, int(round(pt.x() * self._dpr))))
            iy = max(0, min(self._screen_img.height() - 1, int(round(pt.y() * self._dpr))))
            col = self._screen_img.pixelColor(ix, iy)
            return col, col.name(QColor.NameFormat.HexRgb).upper()

        def _format_color(self, col: QColor) -> tuple[str, str]:
            mode = self._fmt_modes[self._fmt_idx % len(self._fmt_modes)]
            if mode == "rgb":
                txt = f"rgb({col.red()}, {col.green()}, {col.blue()})"
                return txt, f"{txt}  [C]"
            if mode == "hsl":
                h = max(0, col.hslHue())
                s = round(max(0.0, col.hslSaturationF()) * 100.0)
                lit = round(max(0.0, col.lightnessF()) * 100.0)
                txt = f"hsl({h}, {s}%, {lit}%)"
                return txt, f"{txt}  [C]"
            hx = col.name(QColor.NameFormat.HexRgb).upper()
            return hx, f"{hx}  ({col.red()},{col.green()},{col.blue()})"

        def _commit_pick(self, pt: QPointF) -> None:
            col, _hx = self._sample_hex(pt)
            copy_txt, _pill_txt = self._format_color(col)
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(copy_txt)
            self.close()
            self.color_picked.emit(copy_txt)

        def mouseMoveEvent(self, ev: Any) -> None:
            if self._ignore_move:
                self._ignore_move = False
                return
            self._cur_pt = ev.position()
            _c, self._cur_hex = self._sample_hex(self._cur_pt)
            self.update()

        def mousePressEvent(self, ev: Any) -> None:
            if ev.button() == Qt.MouseButton.LeftButton:
                self._commit_pick(ev.position())
                return
            self.close()
            self.cancelled.emit()

        def keyPressEvent(self, ev: Any) -> None:
            key = ev.key()
            if key == Qt.Key.Key_Escape:
                self.close()
                self.cancelled.emit()
                ev.accept()
                return
            if key == Qt.Key.Key_C:
                self._fmt_idx = (self._fmt_idx + 1) % len(self._fmt_modes)
                self.update()
                ev.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._commit_pick(self._cur_pt)
                ev.accept()
                return
            deltas = {
                Qt.Key.Key_Left: (-1.0, 0.0),
                Qt.Key.Key_Right: (1.0, 0.0),
                Qt.Key.Key_Up: (0.0, -1.0),
                Qt.Key.Key_Down: (0.0, 1.0),
            }
            if key in deltas:
                dx, dy = deltas[key]
                step = 10.0 if (ev.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1.0
                nx = max(0.0, min(max(0.0, float(self.width() - 1)), self._cur_pt.x() + dx * step))
                ny = max(0.0, min(max(0.0, float(self.height() - 1)), self._cur_pt.y() + dy * step))
                self._cur_pt = QPointF(nx, ny)
                _c, self._cur_hex = self._sample_hex(self._cur_pt)
                try:
                    self._ignore_move = True
                    QCursor.setPos(self.mapToGlobal(self._cur_pt.toPoint()))
                except Exception:
                    pass
                finally:
                    self._ignore_move = False
                self.update()
                ev.accept()
                return
            super().keyPressEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            if not self._screen_pm.isNull():
                p.drawPixmap(self.rect(), self._screen_pm)

            col, _hx = self._sample_hex(self._cur_pt)
            _copy_txt, pill_txt = self._format_color(col)
            cx = float(self._cur_pt.x())
            cy = float(self._cur_pt.y())
            mb = _active_monitor_rect(self._v_geo, self._cur_pt)
            loupe_r = 46.0

            lx = cx + 62.0 if cx + 130.0 < mb.right() else cx - 62.0
            ly = cy - 62.0 if cy - 120.0 > mb.top() else cy + 62.0
            lx = max(mb.left() + loupe_r + 6.0, min(mb.right() - loupe_r - 6.0, lx))
            ly = max(mb.top() + loupe_r + 6.0, min(mb.bottom() - loupe_r - 6.0, ly))
            self._last_loupe_rect = QRectF(lx - loupe_r, ly - loupe_r, loupe_r * 2.0, loupe_r * 2.0)

            # Draw zoomed 9x9 pixel grid inside circular loupe
            p.save()
            clip = QPainterPath()
            clip.addEllipse(QPointF(lx, ly), loupe_r, loupe_r)
            p.setClipPath(clip)
            cell = (loupe_r * 2.0) / 9.0
            base_ix = int(round(cx * self._dpr))
            base_iy = int(round(cy * self._dpr))
            if not self._screen_img.isNull():
                for dy in range(-4, 5):
                    for dx in range(-4, 5):
                        sx = max(0, min(self._screen_img.width() - 1, base_ix + dx))
                        sy = max(0, min(self._screen_img.height() - 1, base_iy + dy))
                        p.fillRect(
                            QRectF(lx + (dx - 0.5) * cell, ly + (dy - 0.5) * cell, cell + 0.5, cell + 0.5),
                            self._screen_img.pixelColor(sx, sy),
                        )
            p.setPen(QPen(QColor("#ffffff"), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(lx - cell / 2.0, ly - cell / 2.0, cell, cell))
            p.restore()

            p.setPen(QPen(QColor("#07080b"), 3.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(lx, ly), loupe_r, loupe_r)
            p.setPen(QPen(col, 1.8))
            p.drawEllipse(QPointF(lx, ly), loupe_r - 1.4, loupe_r - 1.4)

            # Dynamic QFontMetricsF pill width + 4-edge active-monitor clamping
            pill_font = _ui_font(9.0, QFont.Weight.Bold)
            fm = QFontMetricsF(pill_font)
            pill_w = min(max(120.0, mb.width() - 12.0), max(124.0, 26.0 + fm.horizontalAdvance(pill_txt) + 12.0))
            pill_h = 26.0
            pill_y = ly + loupe_r + 8.0
            if pill_y + pill_h + 6.0 > mb.bottom():
                pill_y = ly - loupe_r - 8.0 - pill_h
            pill_x = max(mb.left() + 6.0, min(mb.right() - pill_w - 6.0, lx - pill_w / 2.0))
            pill_y = max(mb.top() + 6.0, min(mb.bottom() - pill_h - 6.0, pill_y))
            pill_r = QRectF(pill_x, pill_y, pill_w, pill_h)
            self._last_pill_rect = pill_r

            p.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
            p.setBrush(QColor("#07080b"))
            p.drawRoundedRect(pill_r, 11.0, 11.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(pill_r.left() + 14.0, pill_r.center().y()), 5.5, 5.5)
            p.setPen(QColor("#ffffff"))
            p.setFont(pill_font)
            txt_w = max(24.0, pill_r.width() - 34.0)
            p.drawText(
                QRectF(pill_r.left() + 26.0, pill_r.top(), txt_w, pill_r.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                fm.elidedText(pill_txt, Qt.TextElideMode.ElideRight, txt_w),
            )

    class ScreenSnipOverlay(QWidget):
        """Multi-monitor fullscreen drag-to-snip overlay with arrow nudge & Enter confirm."""

        region_snipped = Signal(bytes)
        cancelled = Signal()

        def __init__(self) -> None:
            super().__init__(None)
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
            self._v_geo = QRect(0, 0, 1920, 1080)
            self._screen_pm = QPixmap()
            self._dpr = 1.0
            self._start_pt: Optional[QPointF] = None
            self._end_pt: Optional[QPointF] = None
            self._last_badge_rect = QRectF()
            self._last_hint_rect = QRectF()
            self._refresh_capture()

        def _refresh_capture(self) -> None:
            self._v_geo, self._screen_pm, self._dpr = _capture_virtual_desktop()
            self.setGeometry(self._v_geo)
            self._start_pt = None
            self._end_pt = None

        def start_capture(self, show: bool = True) -> None:
            self._refresh_capture()
            if show:
                self.show()
                self.raise_()
                self.activateWindow()
                self.setFocus()
            self.update()

        def showEvent(self, ev: Any) -> None:
            super().showEvent(ev)
            self.setFocus()

        def _clamp_pt(self, pt: QPointF) -> QPointF:
            return QPointF(
                max(0.0, min(max(0.0, float(self.width() - 1)), pt.x())),
                max(0.0, min(max(0.0, float(self.height() - 1)), pt.y())),
            )

        def _finalize_snip(self) -> None:
            if self._start_pt is None or self._end_pt is None:
                self.close()
                self.cancelled.emit()
                return
            r = QRectF(self._start_pt, self._end_pt).normalized()
            self.close()
            if r.width() < 12 or r.height() < 12:
                self.cancelled.emit()
                return
            pm_w = max(1, self._screen_pm.width())
            pm_h = max(1, self._screen_pm.height())
            cx = max(0, min(pm_w - 1, int(round(r.left() * self._dpr))))
            cy = max(0, min(pm_h - 1, int(round(r.top() * self._dpr))))
            cw = max(1, min(pm_w - cx, int(round(r.width() * self._dpr))))
            ch = max(1, min(pm_h - cy, int(round(r.height() * self._dpr))))
            cropped = self._screen_pm.copy(QRect(cx, cy, cw, ch))
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setPixmap(cropped)
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            cropped.save(buf, "JPG", 88)
            jpg_bytes = bytes(buf.data())
            buf.close()
            self.region_snipped.emit(jpg_bytes)

        def mousePressEvent(self, ev: Any) -> None:
            if ev.button() == Qt.MouseButton.LeftButton:
                self._start_pt = self._clamp_pt(ev.position())
                self._end_pt = self._start_pt
                self.update()
                return
            self.close()
            self.cancelled.emit()

        def mouseMoveEvent(self, ev: Any) -> None:
            if self._start_pt is not None:
                self._end_pt = self._clamp_pt(ev.position())
                self.update()

        def mouseReleaseEvent(self, ev: Any) -> None:
            if self._start_pt is not None and ev.button() == Qt.MouseButton.LeftButton:
                self._end_pt = self._clamp_pt(ev.position())
            self._finalize_snip()

        def keyPressEvent(self, ev: Any) -> None:
            key = ev.key()
            if key == Qt.Key.Key_Escape:
                self.close()
                self.cancelled.emit()
                ev.accept()
                return
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self._start_pt is not None and self._end_pt is not None:
                    self._finalize_snip()
                ev.accept()
                return
            deltas = {
                Qt.Key.Key_Left: (-1.0, 0.0),
                Qt.Key.Key_Right: (1.0, 0.0),
                Qt.Key.Key_Up: (0.0, -1.0),
                Qt.Key.Key_Down: (0.0, 1.0),
            }
            if key in deltas:
                dx, dy = deltas[key]
                mods = ev.modifiers()
                step = 10.0 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
                if self._start_pt is not None and self._end_pt is not None:
                    self._end_pt = self._clamp_pt(QPointF(self._end_pt.x() + dx * step, self._end_pt.y() + dy * step))
                    if mods & Qt.KeyboardModifier.AltModifier:
                        self._start_pt = self._clamp_pt(QPointF(self._start_pt.x() + dx * step, self._start_pt.y() + dy * step))
                    self.update()
                else:
                    try:
                        cur = QCursor.pos()
                        QCursor.setPos(cur.x() + int(dx * step), cur.y() + int(dy * step))
                    except Exception:
                        pass
                ev.accept()
                return
            super().keyPressEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            if not self._screen_pm.isNull():
                p.drawPixmap(self.rect(), self._screen_pm)
            p.fillRect(self.rect(), QColor(5, 7, 11, 130))

            if self._start_pt is not None and self._end_pt is not None:
                r = QRectF(self._start_pt, self._end_pt).normalized()
                if r.width() > 2 and r.height() > 2:
                    src = QRectF(r.left() * self._dpr, r.top() * self._dpr, r.width() * self._dpr, r.height() * self._dpr)
                    if not self._screen_pm.isNull():
                        p.drawPixmap(r, self._screen_pm, src)
                    p.setPen(QPen(QColor("#38bdf8"), 2.0))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(r)

                    dim_txt = f"{int(r.width())} × {int(r.height())}"
                    badge_font = _ui_font(9.0, QFont.Weight.Bold)
                    fm = QFontMetricsF(badge_font)
                    bw = max(72.0, fm.horizontalAdvance(dim_txt) + 18.0)
                    bh = 22.0
                    mb = _active_monitor_rect(self._v_geo, r.center())
                    by = r.top() - bh - 4.0
                    if by < mb.top() + 6.0:
                        by = r.top() + 6.0
                    bx = max(mb.left() + 6.0, min(mb.right() - bw - 6.0, r.left()))
                    by = max(mb.top() + 6.0, min(mb.bottom() - bh - 6.0, by))
                    badge = QRectF(bx, by, bw, bh)
                    self._last_badge_rect = badge

                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor("#07080b"))
                    p.drawRoundedRect(badge, 8.0, 8.0)
                    p.setPen(QColor("#38bdf8"))
                    p.setFont(badge_font)
                    p.drawText(badge, Qt.AlignmentFlag.AlignCenter, dim_txt)
            else:
                hint_txt = "Drag to snip region → Ask J.A.R.V.I.S. (Esc cancels)"
                hint_font = _ui_font(10.0, QFont.Weight.DemiBold)
                fm = QFontMetricsF(hint_font)
                mb = _active_monitor_rect(self._v_geo, QPointF(self.mapFromGlobal(QCursor.pos())))
                hw = min(max(120.0, mb.width() - 24.0), fm.horizontalAdvance(hint_txt) + 28.0)
                hh = 30.0
                hx = mb.left() + (mb.width() - hw) / 2.0
                hy = mb.top() + 32.0
                hint = QRectF(hx, hy, hw, hh)
                self._last_hint_rect = hint

                p.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
                p.setBrush(QColor("#07080b"))
                p.drawRoundedRect(hint, 15.0, 15.0)
                p.setPen(QColor("#f8fafc"))
                p.setFont(hint_font)
                p.drawText(
                    hint.adjusted(10.0, 0.0, -10.0, 0.0),
                    Qt.AlignmentFlag.AlignCenter,
                    fm.elidedText(hint_txt, Qt.TextElideMode.ElideRight, max(40.0, hint.width() - 20.0)),
                )

    # ------------------------------------------------------------------
    # 6. Synced Live Lyrics Card Page (Click Album Cover)
    # ------------------------------------------------------------------

    class _LyricsTransportBtn(QPushButton):
        """Custom-painted QPainter transport control (Prev, Play/Pause, Next)."""

        def __init__(self, kind: str, parent: Optional[QWidget] = None) -> None:
            super().__init__("", parent)
            self._kind = kind
            self._is_playing = True
            self._hovered = False
            self.setFixedHeight(24)
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            tips = {
                "prev_track": "Previous track",
                "play_pause": "Play / Pause",
                "next_track": "Next track",
            }
            self.setToolTip(tips.get(kind, kind))

        def set_playing(self, playing: bool) -> None:
            self._is_playing = bool(playing)
            self.update()

        def sizeHint(self) -> QSize:
            return QSize(46 if self._kind == "play_pause" else 38, 24)

        def minimumSizeHint(self) -> QSize:
            return QSize(32, 24)

        def enterEvent(self, ev: Any) -> None:
            self._hovered = True
            self.update()
            super().enterEvent(ev)

        def leaveEvent(self, ev: Any) -> None:
            self._hovered = False
            self.update()
            super().leaveEvent(ev)

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            w, h = float(self.width()), float(self.height())
            r = QRectF(0.0, 0.0, w, h)
            p.setPen(Qt.PenStyle.NoPen)
            if self._kind == "play_pause":
                p.setBrush(QColor(255, 255, 255, 48 if self._hovered else 28))
            else:
                p.setBrush(QColor(255, 255, 255, 38 if self._hovered else 18))
            p.drawRoundedRect(r, 11.0, 11.0)

            fg = QColor("#ffffff") if self._hovered else QColor("#e2e8f0")
            cx, cy = w / 2.0, h / 2.0
            p.setBrush(fg)
            if self._kind == "prev_track":
                p.drawRoundedRect(QRectF(cx - 5.2, cy - 4.5, 1.8, 9.0), 0.9, 0.9)
                tri = QPolygonF([
                    QPointF(cx + 4.8, cy - 4.6),
                    QPointF(cx + 4.8, cy + 4.6),
                    QPointF(cx - 2.2, cy),
                ])
                p.drawPolygon(tri)
            elif self._kind == "next_track":
                tri = QPolygonF([
                    QPointF(cx - 4.8, cy - 4.6),
                    QPointF(cx - 4.8, cy + 4.6),
                    QPointF(cx + 2.2, cy),
                ])
                p.drawPolygon(tri)
                p.drawRoundedRect(QRectF(cx + 3.4, cy - 4.5, 1.8, 9.0), 0.9, 0.9)
            else:
                if self._is_playing:
                    p.drawRoundedRect(QRectF(cx - 4.2, cy - 4.8, 2.8, 9.6), 1.1, 1.1)
                    p.drawRoundedRect(QRectF(cx + 1.4, cy - 4.8, 2.8, 9.6), 1.1, 1.1)
                else:
                    tri = QPolygonF([
                        QPointF(cx - 3.6, cy - 5.2),
                        QPointF(cx - 3.6, cy + 5.2),
                        QPointF(cx + 5.4, cy),
                    ])
                    p.drawPolygon(tri)

    class _KaraokeLyricsCanvas(QWidget):
        """60fps Apple Music-style word-by-word animated karaoke lyrics canvas with smooth slide-up transitions."""

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.setMinimumHeight(92)
            self._prev_line: str = ""
            self._cur_line: str = "♪"
            self._next_line: str = ""
            self._progress: float = 0.0
            self._audio_energy: float = 0.35
            self._smooth_energy: float = 0.35
            self._slide_t: float = 1.0
            self._slide_start_ts: float = 0.0
            self._status: str = ""
            self._is_playing: bool = True

        def set_playing(self, playing: bool) -> None:
            self._is_playing = bool(playing)
            self.update()

        @staticmethod
        def _phonetic_word_weights(words: list[str]) -> list[float]:
            """Estimate natural sung duration per word using syllable count, vowel sustain, punctuation pauses, and phrase-end hold."""
            weights: list[float] = []
            n = len(words)
            for idx, raw_w in enumerate(words):
                low = raw_w.lower()
                syls = max(1, len(re.findall(r"[aeiouy]+", low)))
                w_dur = float(syls) * 1.15 + min(4, len(low)) * 0.14
                if re.search(r"([aeiou])\1", low) or low.rstrip(".,!?") in ("oh", "ooh", "yeah", "whoa", "hey", "la", "na"):
                    w_dur += 0.95
                if raw_w.endswith((",", ";")):
                    w_dur += 0.55
                elif raw_w.endswith(("...", "—", "-", "!", "?")):
                    w_dur += 0.85
                if idx == n - 1 and n > 1:
                    w_dur += 0.65
                weights.append(max(0.9, w_dur))
            return weights

        def update_lyrics(
            self,
            active_line: str,
            next_line: str,
            progress: float,
            audio_energy: float = 0.35,
            status: str = "",
        ) -> None:
            line = active_line or "♪"
            nxt = next_line or ""
            now = time.perf_counter()
            if line != self._cur_line:
                self._prev_line = self._cur_line
                self._cur_line = line
                self._slide_start_ts = now
                self._slide_t = 0.0
            self._next_line = nxt
            self._status = (status or "").strip().lower()
            self._progress = max(0.0, min(1.0, float(progress)))
            self._audio_energy = max(0.0, min(1.0, float(audio_energy)))
            if self._audio_energy > self._smooth_energy:
                self._smooth_energy = self._smooth_energy * 0.55 + self._audio_energy * 0.45
            else:
                self._smooth_energy = self._smooth_energy * 0.82 + self._audio_energy * 0.18
            if self._slide_t < 1.0:
                u = min(1.0, (now - self._slide_start_ts) / 0.24)
                # OutCubic slide-up easing
                self._slide_t = 1.0 - (1.0 - u) ** 3
            self.update()

        def paintEvent(self, _event: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            w, h = float(self.width()), float(self.height())
            st = self._slide_t

            # 1. Previous line smoothly sliding up & fading out during line transition (elided cleanly)
            if self._prev_line and st < 0.99:
                f_prev = _ui_font(11.5, QFont.Weight.Bold)
                fm_prev = QFontMetricsF(f_prev)
                p.setFont(f_prev)
                alpha_prev = int(round(135.0 * (1.0 - st)))
                if alpha_prev > 2:
                    p.setPen(QColor(255, 255, 255, alpha_prev))
                    py = 12.0 - st * 16.0
                    elided_prev = fm_prev.elidedText(self._prev_line, Qt.TextElideMode.ElideRight, max(40.0, w - 24.0))
                    p.drawText(QRectF(12.0, py, max(40.0, w - 24.0), 22.0), Qt.AlignmentFlag.AlignCenter, elided_prev)

            # 2. Active line
            slide_dy = (1.0 - st) * 18.0
            base_alpha = 0.45 + 0.55 * st
            words = self._cur_line.split()
            is_status_msg = (
                not words
                or self._status in ("loading", "none")
                or self._cur_line.startswith("Searching")
                or self._cur_line.startswith("No synced")
            )
            is_plain = (self._status == "plain") or ("\n" in self._cur_line)

            if is_status_msg:
                p.setFont(_ui_font(13.0, QFont.Weight.Bold))
                p.setPen(QColor(241, 245, 249, int(round(230 * base_alpha))))
                p.drawText(
                    QRectF(14.0, 14.0 + slide_dy, max(40.0, w - 28.0), max(48.0, h - 42.0)),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    self._cur_line,
                )
            elif is_plain:
                p.setFont(_ui_font(13.0, QFont.Weight.Bold))
                p.setPen(QColor(248, 250, 252, int(round(240 * base_alpha))))
                p.drawText(
                    QRectF(14.0, 14.0 + slide_dy, max(40.0, w - 28.0), max(48.0, h - 44.0)),
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    self._cur_line,
                )
                if self._status == "plain":
                    bf = _ui_font(7.0, QFont.Weight.ExtraBold)
                    p.setFont(bf)
                    p.setPen(QColor(148, 163, 184, 150))
                    p.drawText(QRectF(12.0, 2.0, max(40.0, w - 24.0), 14.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "PLAIN LYRICS")
            else:
                max_row_w = max(60.0, w - 24.0)
                chosen_f = _ui_font(15.0, QFont.Weight.ExtraBold)
                chosen_fm = QFontMetricsF(chosen_f)
                chosen_rows: list[list[tuple[int, str, float]]] = [[]]
                chosen_sz = 15.0

                for cand_sz in (15.0, 13.0, 11.5):
                    cf = _ui_font(cand_sz, QFont.Weight.ExtraBold)
                    cfm = QFontMetricsF(cf)
                    sp_w = cfm.horizontalAdvance(" ")
                    rows_try: list[list[tuple[int, str, float]]] = [[]]
                    cur_w = 0.0
                    for i, wd in enumerate(words):
                        ww = cfm.horizontalAdvance(wd)
                        if ww > max_row_w:
                            wd_elided = cfm.elidedText(wd, Qt.TextElideMode.ElideRight, max_row_w)
                            ww = cfm.horizontalAdvance(wd_elided)
                        else:
                            wd_elided = wd
                        add_w = ww if not rows_try[-1] else (sp_w + ww)
                        if rows_try[-1] and (cur_w + add_w > max_row_w):
                            rows_try.append([])
                            cur_w = 0.0
                            add_w = ww
                        rows_try[-1].append((i, wd_elided, ww))
                        cur_w += add_w
                    chosen_f = cf
                    chosen_fm = cfm
                    chosen_rows = rows_try
                    chosen_sz = cand_sz
                    if len(rows_try) <= 3:
                        break

                p.setFont(chosen_f)
                space_w = chosen_fm.horizontalAdvance(" ")
                weights = self._phonetic_word_weights(words)
                total_w = sum(weights) or 1.0
                word_bounds: list[tuple[float, float]] = []
                acc = 0.0
                for wt in weights:
                    s0 = acc / total_w
                    acc += wt
                    s1 = acc / total_w
                    word_bounds.append((s0, s1))

                row_h = min(26.0, chosen_sz + 9.0)
                avail_top = 18.0
                avail_bot = max(avail_top + 28.0, h - 26.0)
                total_block_h = len(chosen_rows) * row_h
                block_top = avail_top + max(0.0, (avail_bot - avail_top - total_block_h) / 2.0) + slide_dy
                inflect = self._smooth_energy if self._is_playing else 0.0

                for r_idx, row_words in enumerate(chosen_rows):
                    rw = sum(x[2] for x in row_words) + space_w * max(0, len(row_words) - 1)
                    x = (w - rw) / 2.0
                    y = block_top + r_idx * row_h
                    for w_idx, wd, ww in row_words:
                        s0, s1 = word_bounds[w_idx]
                        span = max(0.01, s1 - s0)
                        wf = max(0.0, min(1.0, (self._progress - s0) / span))
                        is_active = (0.0 < wf < 1.0) and self._is_playing
                        lift = -(1.1 + 0.9 * inflect) * math.sin(wf * math.pi) if is_active else (-0.5 if wf >= 1.0 else 0.0)

                        p.setPen(QColor(255, 255, 255, int(round(78 * base_alpha))))
                        p.drawText(QRectF(x, y + lift, ww + 2.0, row_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, wd)

                        if wf > 0.0:
                            p.save()
                            p.setClipRect(QRectF(x - 1.0, y + lift - 3.0, (ww + 2.0) * wf + 1.0, row_h + 6.0))
                            p.setPen(QColor(255, 255, 255, int(round(255 * base_alpha))))
                            p.drawText(QRectF(x, y + lift, ww + 2.0, row_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, wd)
                            p.restore()
                        x += ww + space_w

            # 3. Upcoming next line softly fading in below (elided cleanly)
            if self._next_line:
                f_nxt = _ui_font(10.5, QFont.Weight.DemiBold)
                fm_nxt = QFontMetricsF(f_nxt)
                p.setFont(f_nxt)
                nxt_alpha = int(round(105.0 * (0.35 + 0.65 * st)))
                p.setPen(QColor(148, 163, 184, nxt_alpha))
                ny = h - 22.0 + (1.0 - st) * 8.0
                nxt_w = max(40.0, w - 28.0)
                elided_nxt = fm_nxt.elidedText(self._next_line, Qt.TextElideMode.ElideRight, nxt_w)
                p.drawText(QRectF(14.0, ny, nxt_w, 20.0), Qt.AlignmentFlag.AlignCenter, elided_nxt)

    class NotchLyricsPage(QWidget):
        """Sleek 60fps word-by-word karaoke synced lyrics view (lrclib.net) + sync nudge + vector playback controls."""

        go_home = Signal()
        focus_player = Signal()
        media_action = Signal(str)

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.sync_offset_sec: float = 0.0
            self._ambient_bg_pm: Optional[QPixmap] = None
            self._full_header: str = "Live Lyrics"

            root = QVBoxLayout(self)
            root.setContentsMargins(8, 4, 8, 6)
            root.setSpacing(5)

            top = QHBoxLayout()
            top.setSpacing(6)
            btn_back = _VectorPillBtn(
                "back",
                "Back",
                height=24,
                accent="#ffffff",
                fg="#cbd5e1",
                bg=QColor(255, 255, 255, 20),
                bg_hover=QColor(255, 255, 255, 42),
            )
            btn_back.clicked.connect(self.go_home.emit)
            top.addWidget(btn_back)

            self._track_lbl = QLabel("Live Lyrics")
            self._track_lbl.setMinimumWidth(0)
            self._track_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._track_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 700; background: transparent;")
            top.addWidget(self._track_lbl, stretch=1)

            # Fine-tune sync nudge (-0.25s / +0.25s) with vector minus / plus icons
            for delta, kind, tip in ((-0.25, "minus", "Delay lyrics by 0.25s"), (0.25, "plus", "Advance lyrics by 0.25s")):
                nb = _VectorIconBtn(
                    kind,
                    size=22,
                    fg="#94a3b8",
                    fg_hover="#ffffff",
                    bg=QColor(255, 255, 255, 18),
                    bg_hover=QColor(255, 255, 255, 42),
                )
                nb.setToolTip(tip)
                nb.clicked.connect(lambda _c=False, d=delta: self._nudge_offset(d))
                top.addWidget(nb)

            btn_focus = _VectorPillBtn(
                "open_player",
                "Open Player",
                height=24,
                accent="#4ade80",
                fg="#4ade80",
                bg=QColor(29, 185, 84, 46),
                bg_hover=QColor(29, 185, 84, 84),
            )
            btn_focus.clicked.connect(self.focus_player.emit)
            top.addWidget(btn_focus)
            root.addLayout(top)

            self._canvas = _KaraokeLyricsCanvas()
            root.addWidget(self._canvas, stretch=1)

            # Compact built-in Prev / Play-Pause / Next vector transport bar
            ctrl_row = QHBoxLayout()
            ctrl_row.setSpacing(8)
            ctrl_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_prev = _LyricsTransportBtn("prev_track")
            btn_prev.clicked.connect(lambda: self.media_action.emit("prev_track"))
            ctrl_row.addWidget(btn_prev)

            self._play_btn = _LyricsTransportBtn("play_pause")
            self._play_btn.clicked.connect(lambda: self.media_action.emit("play_pause"))
            ctrl_row.addWidget(self._play_btn)

            btn_next = _LyricsTransportBtn("next_track")
            btn_next.clicked.connect(lambda: self.media_action.emit("next_track"))
            ctrl_row.addWidget(btn_next)
            root.addLayout(ctrl_row)

        def set_playing(self, playing: bool) -> None:
            self._play_btn.set_playing(bool(playing))
            self._canvas.set_playing(bool(playing))

        def _nudge_offset(self, delta: float) -> None:
            self.sync_offset_sec = max(-5.0, min(5.0, self.sync_offset_sec + delta))
            self._apply_elided_header()

        def _apply_elided_header(self) -> None:
            raw = self._full_header or "Live Lyrics"
            if abs(self.sync_offset_sec) >= 0.05:
                sign = "+" if self.sync_offset_sec > 0 else ""
                full_txt = f"{raw} ({sign}{self.sync_offset_sec:.2f}s)"
            else:
                full_txt = raw
            avail = max(80.0, float(self._track_lbl.width() or (self.width() - 230) or 260.0))
            fm = QFontMetricsF(_ui_font(9.5, QFont.Weight.Bold))
            self._track_lbl.setText(fm.elidedText(full_txt, Qt.TextElideMode.ElideRight, avail))
            self._track_lbl.setToolTip(full_txt)

        def resizeEvent(self, ev: Any) -> None:
            super().resizeEvent(ev)
            self._apply_elided_header()

        def set_album_pixmap(self, pm: Optional[QPixmap]) -> None:
            """Cache a softly blurred ambient album backdrop (painted edge-to-edge on the outer notch)."""
            if pm is None or pm.isNull():
                self._ambient_bg_pm = None
                return
            try:
                tiny = pm.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
                self._ambient_bg_pm = tiny.scaled(320, 320, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            except Exception:
                self._ambient_bg_pm = None

        def paintEvent(self, ev: Any) -> None:
            super().paintEvent(ev)

        def set_lyrics(
            self,
            header: str,
            active_line: str,
            next_line: str,
            progress: float = 1.0,
            audio_energy: float = 0.35,
            status: str = "",
        ) -> None:
            self._full_header = header or "Live Lyrics"
            self._apply_elided_header()
            self._canvas.update_lyrics(active_line, next_line, progress, audio_energy=audio_energy, status=status)

    # ------------------------------------------------------------------
    # 7. Live Notification Toast Pill Page (Telegram / Reminder / Timer)
    # ------------------------------------------------------------------

    class _ToastSourceBadge(QWidget):
        """Custom-painted QPainter circular source badge with vector glyph."""

        def __init__(self, size: int = 24, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._color = QColor("#38bdf8")
            self._icon_kind = "spark"
            self.setFixedSize(size, size)

        def set_source(self, source: str) -> None:
            src_l = (source or "").strip().lower()
            if any(t in src_l for t in ("timer", "clock", "focus")):
                self._color = QColor("#ff9f0a")
                self._icon_kind = "timer"
            elif any(t in src_l for t in ("telegram", "chat", "message", "whatsapp", "discord", "slack", "sms", "email", "mail")):
                self._color = QColor("#30d158")
                self._icon_kind = "chat_bubble"
            elif "reminder" in src_l:
                self._color = QColor("#a855f7")
                self._icon_kind = "bell"
            elif any(t in src_l for t in ("alert", "warn", "error")):
                self._color = QColor("#ff453a")
                self._icon_kind = "alert"
            else:
                self._color = QColor("#38bdf8")
                self._icon_kind = "spark"
            self.update()

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            r = QRectF(0.5, 0.5, float(self.width()) - 1.0, float(self.height()) - 1.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._color.red(), self._color.green(), self._color.blue(), 44))
            p.drawEllipse(r)
            pad = max(4.5, r.width() * 0.24)
            _draw_vector_icon(p, self._icon_kind, r.adjusted(pad, pad, -pad, -pad), self._color)

    class NotchToastPage(QWidget):
        """Clean 2-line notification preview pill with smart Reply visibility and vector Dismiss."""

        reply_clicked = Signal(str)
        dismiss_clicked = Signal()

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._context_title = ""
            self._full_title = "Notification"
            self._full_body = ""

            hl = QHBoxLayout(self)
            hl.setContentsMargins(8, 4, 8, 4)
            hl.setSpacing(8)

            self._badge = _ToastSourceBadge(24)
            self._dot = self._badge
            hl.addWidget(self._badge, alignment=Qt.AlignmentFlag.AlignVCenter)

            col = QVBoxLayout()
            col.setSpacing(1)
            self._title_lbl = QLabel("Notification")
            self._title_lbl.setMinimumWidth(0)
            self._title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._title_lbl.setStyleSheet("color: #ffffff; font-size: 12px; font-weight: 800; background: transparent;")
            self._body_lbl = QLabel("")
            self._body_lbl.setMinimumWidth(0)
            self._body_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._body_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 600; background: transparent;")
            col.addWidget(self._title_lbl)
            col.addWidget(self._body_lbl)
            hl.addLayout(col, stretch=1)

            self._btn_reply = QPushButton("Reply")
            self._btn_reply.setMinimumWidth(0)
            self._btn_reply.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self._btn_reply.setFixedHeight(26)
            self._btn_reply.setStyleSheet(
                "QPushButton { background: rgba(56,189,248,0.20); color: #38bdf8; border: none; "
                "border-radius: 13px; padding: 0 10px; font-size: 10.5px; font-weight: 800; }"
                "QPushButton:hover { background: rgba(56,189,248,0.35); color: #ffffff; }"
            )
            self._btn_reply.clicked.connect(lambda: self.reply_clicked.emit(self._context_title))
            hl.addWidget(self._btn_reply, alignment=Qt.AlignmentFlag.AlignVCenter)

            btn_dismiss = _VectorIconBtn(
                "close",
                size=24,
                fg="#94a3b8",
                fg_hover="#ffffff",
                bg=QColor(255, 255, 255, 20),
                bg_hover=QColor(255, 255, 255, 44),
            )
            btn_dismiss.setToolTip("Dismiss notification")
            btn_dismiss.clicked.connect(self.dismiss_clicked.emit)
            hl.addWidget(btn_dismiss, alignment=Qt.AlignmentFlag.AlignVCenter)

        def _apply_elided_text(self) -> None:
            chrome_w = 138.0 if not self._btn_reply.isHidden() else 78.0
            avail = max(72.0, float(self.width() or 376) - chrome_w)
            fm_t = QFontMetricsF(_ui_font(10.0, QFont.Weight.ExtraBold))
            fm_b = QFontMetricsF(_ui_font(9.2, QFont.Weight.DemiBold))
            self._title_lbl.setText(fm_t.elidedText(self._full_title, Qt.TextElideMode.ElideRight, avail))
            self._body_lbl.setText(fm_b.elidedText(self._full_body, Qt.TextElideMode.ElideRight, avail))
            self._title_lbl.setToolTip(self._full_title)
            self._body_lbl.setToolTip(self._full_body)

        def resizeEvent(self, ev: Any) -> None:
            super().resizeEvent(ev)
            self._apply_elided_text()

        def set_toast(self, title: str, body: str, source: str = "JARVIS") -> None:
            self._context_title = title
            self._full_title = (title or "").strip() or "Notification"
            self._full_body = " ".join((body or "").splitlines()).strip()
            self._badge.set_source(source)

            src_l = (source or "").strip().lower()
            non_replyable = (
                "timer", "clock", "focus", "system", "info", "status",
                "download", "battery", "bluetooth", "network", "hud", "clipboard", "color",
            )
            replyable = (
                "chat", "telegram", "whatsapp", "discord", "slack", "sms",
                "email", "mail", "message", "reminder", "alert", "jarvis",
            )
            if any(tok in src_l for tok in non_replyable):
                show_reply = False
            elif any(tok in src_l for tok in replyable):
                show_reply = True
            else:
                show_reply = False
            self._btn_reply.setVisible(show_reply)
            self._apply_elided_text()

    # ------------------------------------------------------------------
    # 8. Timer Finished Dynamic Island Takeover Banner (Left: 'Timer finished!', Right: More Time + X)
    # ------------------------------------------------------------------

    def _ensure_timer_chime_wav_file() -> Path:
        """Synthesize a clean, pleasant Apple-style pulsing timer chime WAV to .cache if missing."""
        wav_path = Path(__file__).resolve().parent.parent / ".cache" / "ios_timer_chime.wav"
        try:
            if wav_path.exists() and wav_path.stat().st_size > 44:
                return wav_path
        except Exception:
            pass
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        sr = 44100
        dur = 0.72
        n_samples = int(sr * dur)
        pcm = bytearray()
        notes = ((0.0, 659.25, 0.28), (0.20, 987.77, 0.48))
        for i in range(n_samples):
            t = i / sr
            acc = 0.0
            for t0, freq, decay in notes:
                if t >= t0:
                    dt = t - t0
                    env = min(1.0, dt / 0.008) * math.exp(-dt / (decay * 0.45))
                    acc += (
                        0.72 * math.sin(2.0 * math.pi * freq * dt)
                        + 0.20 * math.sin(2.0 * math.pi * freq * 2.0 * dt)
                    ) * env
            val = max(-32767, min(32767, int(acc * 14500.0)))
            pcm.extend(struct.pack("<h", val))
        data_sz = len(pcm)
        hdr = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF", 36 + data_sz, b"WAVE",
            b"fmt ", 16, 1, 1, sr, sr * 2, 2, 16,
            b"data", data_sz,
        )
        wav_path.write_bytes(hdr + bytes(pcm))
        return wav_path

    _TIMER_CHIME_PATH = _ensure_timer_chime_wav_file()

    class _RingingTimerIcon(QWidget):
        """Animated pulsing orange vector timer bell/dial icon for the Timer Finished takeover."""

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self.setFixedSize(36, 36)
            self._phase = 0.0
            self._t = QTimer(self)
            self._t.setInterval(33)
            self._t.timeout.connect(self._tick)

        def start_ringing(self) -> None:
            self._phase = 0.0
            self._t.start()

        def stop_ringing(self) -> None:
            self._t.stop()

        def _tick(self) -> None:
            self._phase = (self._phase + 0.16) % (math.pi * 2.0)
            self.update()

        def paintEvent(self, _ev: Any) -> None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            cx, cy = self.width() / 2.0, self.height() / 2.0
            pulse = 0.5 + 0.5 * math.sin(self._phase)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 159, 10, int(28 + 38 * pulse)))
            p.drawEllipse(QPointF(cx, cy), 14.0 + 3.0 * pulse, 14.0 + 3.0 * pulse)
            p.setBrush(QColor(255, 159, 10, 56))
            p.drawEllipse(QPointF(cx, cy), 12.5, 12.5)
            p.save()
            p.translate(cx, cy)
            p.rotate(math.sin(self._phase * 2.0) * 8.0)
            orange = QColor("#ff9f0a")
            p.setPen(QPen(orange, 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0.0, 0.8), 7.2, 7.2)
            p.drawLine(QPointF(-2.8, -8.2), QPointF(2.8, -8.2))
            p.drawLine(QPointF(0.0, 0.8), QPointF(0.0, -3.5))
            p.drawLine(QPointF(0.0, 0.8), QPointF(3.2, 2.2))
            p.restore()

    class NotchTimerDonePage(QWidget):
        """Expanded Dynamic Island Timer Finished takeover: Left 'Timer finished!', Right 'More Time' + 'X'."""

        dismiss_clicked = Signal()
        more_time_clicked = Signal()

        def __init__(self, parent: Optional[QWidget] = None) -> None:
            super().__init__(parent)
            self._chime_fx: Any = None
            self._full_sub_text = "00:00"
            self._chime_timer = QTimer(self)
            self._chime_timer.setInterval(2000)
            self._chime_timer.timeout.connect(self._play_chime_once)

            hl = QHBoxLayout(self)
            hl.setContentsMargins(10, 4, 10, 4)
            hl.setSpacing(10)

            self._icon = _RingingTimerIcon()
            hl.addWidget(self._icon, alignment=Qt.AlignmentFlag.AlignVCenter)

            col = QVBoxLayout()
            col.setSpacing(1)
            self._title_lbl = QLabel("Timer finished!")
            self._title_lbl.setMinimumWidth(0)
            self._title_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._title_lbl.setStyleSheet(
                "color: #ffffff; font-size: 13.5px; font-weight: 800; background: transparent;"
            )
            self._sub_lbl = QLabel("00:00")
            self._sub_lbl.setMinimumWidth(0)
            self._sub_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._sub_lbl.setStyleSheet(
                "color: #ff9f0a; font-size: 11px; font-weight: 700; background: transparent;"
            )
            col.addWidget(self._title_lbl)
            col.addWidget(self._sub_lbl)
            hl.addLayout(col, stretch=1)

            btn_more = QPushButton("More Time")
            btn_more.setMinimumWidth(0)
            btn_more.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            btn_more.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn_more.setFixedHeight(32)
            btn_more.setToolTip("Add +1 minute to the timer")
            btn_more.setStyleSheet(
                "QPushButton { background: rgba(255,159,10,0.22); color: #ff9f0a; border: none; "
                "border-radius: 16px; padding: 0 12px; font-size: 11px; font-weight: 800; }"
                "QPushButton:hover { background: rgba(255,159,10,0.38); color: #ffffff; }"
            )
            btn_more.clicked.connect(self._on_more_time)
            hl.addWidget(btn_more, alignment=Qt.AlignmentFlag.AlignVCenter)

            btn_x = _CircularTimerActionBtn("stop", size=32)
            btn_x.setToolTip("Dismiss timer alarm")
            btn_x.clicked.connect(self._on_dismiss)
            hl.addWidget(btn_x, alignment=Qt.AlignmentFlag.AlignVCenter)

        def _apply_elided_sub(self) -> None:
            avail = max(72.0, float(self._sub_lbl.width() or (self.width() - 196) or 176.0))
            fm_t = QFontMetricsF(_ui_font(11.0, QFont.Weight.ExtraBold))
            fm_s = QFontMetricsF(_ui_font(9.2, QFont.Weight.Bold))
            self._title_lbl.setText(fm_t.elidedText("Timer finished!", Qt.TextElideMode.ElideRight, avail))
            self._sub_lbl.setText(fm_s.elidedText(self._full_sub_text, Qt.TextElideMode.ElideRight, avail))
            self._sub_lbl.setToolTip(self._full_sub_text)

        def resizeEvent(self, ev: Any) -> None:
            super().resizeEvent(ev)
            self._apply_elided_sub()

        def _play_chime_once(self) -> None:
            try:
                if self._chime_fx is None:
                    from PySide6.QtMultimedia import QSoundEffect

                    chime_path = _ensure_timer_chime_wav_file()
                    fx = QSoundEffect(self)
                    fx.setSource(QUrl.fromLocalFile(str(chime_path)))
                    fx.setVolume(0.75)
                    self._chime_fx = fx
                self._chime_fx.play()
            except Exception:
                pass

        def start_alarm(self, label: str = "Timer") -> None:
            self._full_sub_text = f"{label} · 00:00" if label else "00:00"
            self._apply_elided_sub()
            self._icon.start_ringing()
            self._play_chime_once()
            self._chime_timer.start()

        def stop_alarm(self) -> None:
            self._chime_timer.stop()
            self._icon.stop_ringing()
            if self._chime_fx is not None:
                try:
                    self._chime_fx.stop()
                except Exception:
                    pass

        def _on_dismiss(self) -> None:
            self.stop_alarm()
            self.dismiss_clicked.emit()

        def _on_more_time(self) -> None:
            self.stop_alarm()
            self.more_time_clicked.emit()

    return {
        "draw_hud_pill": draw_hud_pill,
        "draw_battery_pill": draw_battery_pill,
        "draw_download_pill": draw_download_pill,
        "draw_privacy_dots": draw_privacy_dots,
        "draw_bluetooth_pill": draw_bluetooth_pill,
        "draw_network_pill": draw_network_pill,
        "draw_lockkey_pill": draw_lockkey_pill,
        "draw_call_pill": draw_call_pill,
        "draw_color_swatch_pill": draw_color_swatch_pill,
        "WeatherBadgeWidget": WeatherBadgeWidget,
        "NotchToolsPage": NotchToolsPage,
        "NotchLyricsPage": NotchLyricsPage,
        "NotchToastPage": NotchToastPage,
        "NotchTimerDonePage": NotchTimerDonePage,
        "ScreenColorPickerOverlay": ScreenColorPickerOverlay,
        "ScreenSnipOverlay": ScreenSnipOverlay,
    }
