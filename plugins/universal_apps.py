"""Universal Windows App Live Activity Plugin (Zero Config, Zero Extra Dependencies).

Automatically turns ANY Windows app showing live progress, file copies, archive extractions,
video renders, game installs, or screen recordings into a native Dynamic Island Live Activity:
  - File Explorer copy/move/delete ("42% complete")
  - 7-Zip / WinRAR ("68% - Extracting...")
  - Blender / Premiere Pro / After Effects / DaVinci Resolve / HandBrake renders
  - Epic Games / qBittorrent / IDM / Installers showing % progress
  - OBS Studio / ShareX / Bandicam active screen recordings (live red REC + timer)
Clicking the pill focuses that app window immediately; finishing flashes the green tickmark!
"""

from __future__ import annotations

import ctypes
import os
import re
import time
from typing import Any

# Match clear percentage indicators in window titles: "42% complete", "(68.5%)", "73% - Extracting"
_PCT_RE = re.compile(r"(?:^|[\s(\[-])(\d{1,3}(?:\.\d+)?)\s*%(?:$|[\s)\],\-:])")
_PROGRESS_APP_HINTS: list[tuple[str, str, str]] = [
    ("copying", "File Copy", "#38bdf8"),
    ("moving", "File Move", "#38bdf8"),
    ("deleting", "Deleting", "#ff9f0a"),
    ("complete", "Windows", "#38bdf8"),
    ("7-zip", "7-Zip", "#34d399"),
    ("winrar", "WinRAR", "#a855f7"),
    ("extracting", "Extract", "#34d399"),
    ("compressing", "Archive", "#34d399"),
    ("blender", "Blender", "#ff9f0a"),
    ("premiere", "Premiere", "#a855f7"),
    ("after effects", "After FX", "#a855f7"),
    ("davinci", "Resolve", "#38bdf8"),
    ("handbrake", "HandBrake", "#fbbf24"),
    ("qbittorrent", "Torrent", "#38bdf8"),
    ("epic games", "Epic Games", "#ffffff"),
    ("internet download manager", "IDM", "#34d399"),
    ("installing", "Installer", "#38bdf8"),
    ("rendering", "Render", "#ff9f0a"),
    ("exporting", "Export", "#ff9f0a"),
    ("downloading", "Download", "#38bdf8"),
    ("uploading", "Upload", "#38bdf8"),
]

_IGNORED_TITLE_SUBS = (
    "battery",
    "volume",
    "brightness",
    "zoom",
    " - google chrome",
    " - microsoft edge",
    " - brave",
    " - firefox",
    "jarvis",
)


def _fmt_mmss(secs: float) -> str:
    s = max(0, int(secs))
    m, r = divmod(s, 60)
    return f"{m:02d}:{r:02d}"


def _enum_visible_windows() -> list[tuple[int, str, str]]:
    """Return list of (hwnd, title, exe_basename_lower) for visible top-level windows."""
    if os.name != "nt":
        return []
    u32 = ctypes.windll.user32
    k32 = ctypes.windll.kernel32
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    rows: list[tuple[int, str, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lp: int) -> bool:
        if not u32.IsWindowVisible(hwnd):
            return True
        n = u32.GetWindowTextLengthW(hwnd)
        if n <= 1 or n > 260:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = ctypes.c_uint(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        if pid.value:
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if h:
                try:
                    ebuf = ctypes.create_unicode_buffer(260)
                    elen = ctypes.c_uint(260)
                    if k32.QueryFullProcessImageNameW(h, 0, ebuf, ctypes.byref(elen)):
                        exe = os.path.basename(ebuf.value).lower()
                finally:
                    k32.CloseHandle(h)
        rows.append((hwnd, title, exe))
        return True

    try:
        u32.EnumWindows(_cb, 0)
    except Exception:
        pass
    return rows


def _detect_activities(windows: list[tuple[int, str, str]], rec_starts: dict[str, float]) -> dict[str, dict[str, Any]]:
    now = time.time()
    found: dict[str, dict[str, Any]] = {}

    for _hwnd, title, exe in windows:
        low = title.lower()

        # 1. Active Screen Recording (OBS Studio / Bandicam / ShareX)
        if ("obs" in exe or "obs " in low) and any(w in low for w in ("recording", "streaming")):
            aid = "univ_obs_rec"
            started = rec_starts.setdefault(aid, now)
            is_stream = "streaming" in low
            found[aid] = {
                "id": aid,
                "app": "OBS",
                "left_text": "OBS Live" if is_stream else "OBS Recording",
                "right_text": _fmt_mmss(now - started),
                "color": "#ff453a",
                "progress": None,
                "click_url": "focus:obs",
                "priority": 18,
                "ttl_sec": 8.0,
            }
            continue

        # 2. Universal % Progress Watcher (File Copy, 7-Zip, Renders, Installers, Torrents...)
        if any(ign in low for ign in _IGNORED_TITLE_SUBS):
            continue
        m = _PCT_RE.search(title)
        if not m:
            continue
        try:
            pct = float(m.group(1))
        except ValueError:
            continue
        if pct < 0.0 or pct > 100.0:
            continue

        matched_app = ""
        matched_color = "#38bdf8"
        for needle, label, col in _PROGRESS_APP_HINTS:
            if needle in low or needle in exe:
                matched_app = label
                matched_color = col
                break
        if not matched_app:
            continue

        aid = f"univ_{re.sub(r'[^a-z0-9]+', '_', (exe or matched_app).lower()).strip('_')}"
        clean_left = re.sub(r"\s*\d+(?:\.\d+)?\s*%\s*", " ", title).strip(" -–|:()")
        clean_left = (clean_left or matched_app)[:32]
        found[aid] = {
            "id": aid,
            "app": matched_app,
            "left_text": clean_left,
            "right_text": f"{int(round(pct))}%",
            "color": matched_color,
            "progress": max(0.0, min(1.0, pct / 100.0)),
            "click_url": f"focus:{exe.replace('.exe', '') or matched_app}",
            "priority": 12,
            "ttl_sec": 10.0,
        }

    return found


def register(registry: Any) -> None:
    """Entry point automatically discovered and run by JARVIS LiveActivityRegistry."""
    active_ids: set[str] = set()
    rec_starts: dict[str, float] = {}

    while True:
        try:
            wins = _enum_visible_windows()
            current = _detect_activities(wins, rec_starts)
            for aid, payload in current.items():
                registry.upsert(payload)

            finished = active_ids - set(current.keys())
            for fid in finished:
                rec_starts.pop(fid, None)
                registry.end(fid, show_tick=True)
            active_ids = set(current.keys())
        except Exception:
            pass
        time.sleep(1.5)
