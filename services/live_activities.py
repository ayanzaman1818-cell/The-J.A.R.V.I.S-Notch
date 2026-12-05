"""Open Live Activities Platform + Built-In Steam Downloads, 2FA/OTP Extractor & Incoming Call Takeover.

Provides:
1. LiveActivityRegistry: Universal ActivityKit-style registry for third-party apps, scripts, and drop-in `plugins/*.py`.
2. SteamDownloadWatcher: Zero-API-key watcher reading Steam's local `appmanifest_*.acf` files for live download progress.
3. extract_otp_code(title, body): High-precision 4-8 digit 2FA/OTP code detector on incoming Windows notifications.
4. detect_incoming_call(title, body, source, raw_xml): Detects incoming Discord/WhatsApp/Telegram/Teams/Zoom/Phone Link calls.
5. handle_call_action(action, app): Focuses the calling app and dispatches Answer/Decline controls cleanly.
"""

from __future__ import annotations

import ctypes
import importlib.util
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import config

log = logging.getLogger("jarvis.live_activities")


# ===========================================================================
# 1. OPEN LIVE ACTIVITY REGISTRY + DROP-IN `plugins/` LOADER
# ===========================================================================
class LiveActivityRegistry:
    """Thread-safe registry for simultaneous third-party & built-in Live Activities."""

    def __init__(self, *, on_finish_tick: Callable[[], None] | None = None) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, dict[str, Any]] = {}
        self._on_finish_tick = on_finish_tick

    def upsert(self, payload: dict[str, Any]) -> dict[str, Any]:
        aid = str(payload.get("id") or "").strip()[:64]
        if not aid:
            aid = f"act_{int(time.time() * 1000)}"
        now = time.time()
        ttl = float(payload.get("ttl_sec") or 120.0)
        ttl = max(5.0, min(ttl, 86400.0))

        prog_raw = payload.get("progress")
        progress: float | None = None
        if prog_raw is not None:
            try:
                progress = max(0.0, min(1.0, float(prog_raw)))
            except (TypeError, ValueError):
                progress = None

        item = {
            "id": aid,
            "app": str(payload.get("app") or "Live").strip()[:28],
            "left_text": str(payload.get("left_text") or payload.get("title") or "").strip()[:48],
            "right_text": str(payload.get("right_text") or payload.get("subtitle") or "").strip()[:28],
            "color": str(payload.get("color") or "#38bdf8").strip()[:24],
            "progress": progress,
            "click_url": str(payload.get("click_url") or "").strip()[:300],
            "priority": int(payload.get("priority") or 0),
            "updated_at": now,
            "expires_at": now + ttl,
        }
        with self._lock:
            self._items[aid] = item
        return item

    def end(self, aid: str, *, show_tick: bool = False) -> bool:
        key = str(aid or "").strip()
        with self._lock:
            existed = self._items.pop(key, None) is not None
        if existed and show_tick and self._on_finish_tick:
            try:
                self._on_finish_tick()
            except Exception:
                pass
        return existed

    def list_active(self) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            expired = [k for k, v in self._items.items() if float(v.get("expires_at", 0)) < now]
            for k in expired:
                self._items.pop(k, None)
            items = list(self._items.values())
        items.sort(key=lambda x: (-int(x.get("priority", 0)), -float(x.get("updated_at", 0))))
        return [
            {
                "id": it["id"],
                "app": it["app"],
                "left_text": it["left_text"],
                "right_text": it["right_text"],
                "color": it["color"],
                "progress": it["progress"],
                "click_url": it["click_url"],
            }
            for it in items[:8]
        ]

    def load_dropin_plugins(self) -> int:
        """Load optional user `.py` plugins from `<repo>/plugins/` exposing `register(registry)`."""
        pdir = config.BASE_DIR / "plugins"
        if not pdir.is_dir():
            return 0
        loaded = 0
        for fp in sorted(pdir.glob("*.py")):
            if fp.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{fp.stem}", str(fp))
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    reg_fn = getattr(mod, "register", None)
                    if callable(reg_fn):
                        threading.Thread(
                            target=reg_fn,
                            args=(self,),
                            name=f"jarvis-plugin-{fp.stem}",
                            daemon=True,
                        ).start()
                        loaded += 1
                        log.info("Loaded Notch Live Activity plugin: %s", fp.name)
            except Exception:
                log.warning("Failed loading plugin %s", fp.name, exc_info=True)
        return loaded


# ===========================================================================
# 2. BUILT-IN LIVE ACTIVITY: STEAM GAME DOWNLOAD TRACKER (Zero API Key)
# ===========================================================================
_ACF_KV_RE = re.compile(r'"([^"]+)"\s+"([^"]*)"')


def _find_steam_library_dirs() -> list[Path]:
    """Locate Steam `steamapps` folders across registry and standard drives."""
    dirs: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        sa = p / "steamapps" if (p / "steamapps").is_dir() else p
        if sa.is_dir():
            key = str(sa.resolve()).lower()
            if key not in seen:
                seen.add(key)
                dirs.append(sa)

    if os.name == "nt":
        try:
            import winreg

            for hive, sub in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
            ):
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        val, _ = winreg.QueryValueEx(k, "SteamPath")
                        if val:
                            _add(Path(str(val)))
                except OSError:
                    pass
        except Exception:
            pass

    for drive in ("C:", "D:", "E:", "F:", "G:"):
        for rel in (
            "Program Files (x86)/Steam",
            "Program Files/Steam",
            "SteamLibrary",
            "Games/SteamLibrary",
            "Steam",
        ):
            p = Path(f"{drive}/{rel}")
            if p.is_dir():
                _add(p)

    # Parse libraryfolders.vdf from discovered Steam roots
    for sa in list(dirs):
        vdf = sa / "libraryfolders.vdf"
        if vdf.is_file():
            try:
                txt = vdf.read_text(encoding="utf-8", errors="ignore")
                for m in re.finditer(r'"path"\s+"([^"]+)"', txt, re.IGNORECASE):
                    raw_p = m.group(1).replace("\\\\", "\\")
                    _add(Path(raw_p))
            except Exception:
                pass
    return dirs


class SteamDownloadWatcher:
    """Watches Steam's local `appmanifest_*.acf` manifests and pushes live game download progress."""

    def __init__(self, registry: LiveActivityRegistry) -> None:
        self._reg = registry
        self._stop = threading.Event()
        self._active_ids: set[str] = set()
        self._lib_dirs: list[Path] = []
        self._last_scan = 0.0

    def start(self) -> None:
        if os.name != "nt":
            return
        self._stop.clear()
        threading.Thread(target=self._loop, name="jarvis-steam-watcher", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        self._lib_dirs = _find_steam_library_dirs()
        while not self._stop.wait(2.5):
            now = time.time()
            if not self._lib_dirs or (now - self._last_scan) > 120.0:
                self._lib_dirs = _find_steam_library_dirs()
                self._last_scan = now

            seen_now: set[str] = set()
            for sa in self._lib_dirs:
                try:
                    for acf in sa.glob("appmanifest_*.acf"):
                        try:
                            text = acf.read_text(encoding="utf-8", errors="ignore")
                        except OSError:
                            continue
                        kv = dict(_ACF_KV_RE.findall(text))
                        state_flags = int(kv.get("StateFlags") or "0")
                        # Bit 1024 = Downloading, Bit 2 = Update Required, Bit 256 = Preallocating, Bit 2048 = Staging
                        is_dl = bool(state_flags & (1024 | 2048 | 256))
                        bytes_to_dl = int(kv.get("BytesToDownload") or "0")
                        bytes_dled = int(kv.get("BytesDownloaded") or "0")
                        bytes_to_stage = int(kv.get("BytesToStage") or "0")
                        bytes_staged = int(kv.get("BytesStaged") or "0")
                        if not is_dl and (bytes_to_dl <= 0 or bytes_dled >= bytes_to_dl):
                            continue
                        if bytes_to_dl > 0:
                            frac = max(0.0, min(1.0, bytes_dled / bytes_to_dl))
                        elif bytes_to_stage > 0:
                            frac = max(0.0, min(1.0, bytes_staged / bytes_to_stage))
                        else:
                            frac = 0.0
                        if frac >= 0.999 and not (state_flags & 1024):
                            continue

                        appid = kv.get("appid") or acf.stem
                        name = (kv.get("name") or f"Steam App {appid}").strip()
                        aid = f"steam_{appid}"
                        seen_now.add(aid)
                        pct = int(round(frac * 100))
                        self._reg.upsert(
                            {
                                "id": aid,
                                "app": "Steam",
                                "left_text": name[:34],
                                "right_text": f"{pct}%",
                                "color": "#38bdf8",
                                "progress": frac,
                                "click_url": "steam://open/downloads",
                                "priority": 10,
                                "ttl_sec": 15.0,
                            }
                        )
                except Exception:
                    pass

            # End finished downloads with green tickmark!
            finished = self._active_ids - seen_now
            for fid in finished:
                self._reg.end(fid, show_tick=True)
            self._active_ids = seen_now


# ===========================================================================
# 3. 1-CLICK OTP / 2FA CODE EXTRACTOR (Zero API Key)
# ===========================================================================
_OTP_CONTEXT_RE = re.compile(
    r"\b(?:otp|code|verification|verify|passcode|pin|2fa|two[- ]factor|login|sign[- ]in|security|confirm|auth|one[- ]time)\b",
    re.IGNORECASE,
)
_OTP_CODE_RE = re.compile(r"(?<![A-Za-z0-9#\$])(\d{3}[\s-]?\d{3}|\d{4,8})(?![A-Za-z0-9])")


def extract_otp_code(title: str, body: str) -> str | None:
    """Extract a 4-8 digit 2FA/OTP verification code when notification text looks like a login/auth prompt."""
    combined = f"{title or ''} {body or ''}".strip()
    if not combined or not _OTP_CONTEXT_RE.search(combined):
        return None
    for m in _OTP_CODE_RE.finditer(combined):
        raw = re.sub(r"[\s-]+", "", m.group(1))
        # Skip common years (e.g. 2024..2030) if length 4
        if len(raw) == 4 and 1990 <= int(raw) <= 2035:
            continue
        if 4 <= len(raw) <= 8:
            return raw
    return None


# ===========================================================================
# 4. INCOMING CALL DETECTOR & ANSWER/DECLINE HANDLER (iPhone Dynamic Island Style)
# ===========================================================================
_CALL_APPS = ("discord", "whatsapp", "telegram", "messenger", "teams", "zoom", "skype", "phone link", "your phone", "slack", "viber")
_INCOMING_CALL_RE = re.compile(
    r"\b(incoming\s+(?:voice\s+|video\s+|audio\s+)?call|is\s+calling(?:\s+you)?|calling\s+you|voice\s+call\s+from|video\s+call\s+from)\b",
    re.IGNORECASE,
)


def detect_incoming_call(title: str, body: str, source: str, raw_xml: str = "") -> dict[str, Any] | None:
    """Return incoming call dict {caller, app, subtitle} if a toast looks like a live incoming call."""
    src_low = (source or "").lower()
    xml_low = (raw_xml or "").lower()
    combined = f"{title or ''} {body or ''}".strip()

    is_scenario_call = 'scenario="incomingcall"' in xml_low or "scenario='incomingcall'" in xml_low
    is_phrase_call = bool(_INCOMING_CALL_RE.search(combined))
    if not (is_scenario_call or is_phrase_call):
        return None

    # Ignore missed/ended call notifications!
    if re.search(r"\b(missed\s+call|call\s+ended|ended\s+the\s+call|declined)\b", combined, re.IGNORECASE):
        return None

    # Extract clean caller name
    caller = (title or "").strip()
    if _INCOMING_CALL_RE.search(caller) or caller.lower() in _CALL_APPS:
        m_is = re.match(r"^(.+?)\s+is\s+calling", (body or "").strip(), re.IGNORECASE) or re.match(
            r"^(.+?)\s+is\s+calling", caller, re.IGNORECASE
        )
        m_from = re.search(r"call\s+from\s+(.+?)(?:\s*[-—]|$)", combined, re.IGNORECASE)
        if m_is:
            caller = m_is.group(1).strip()
        elif m_from:
            caller = m_from.group(1).strip()
        elif body and not _INCOMING_CALL_RE.search(body):
            caller = body.strip()
    caller = re.sub(r"\s+is\s+calling.*$", "", caller, flags=re.IGNORECASE).strip()
    caller = (caller or source or "Unknown")[:36]

    return {
        "caller": caller,
        "app": source or "Call",
        "subtitle": "incoming call",
        "started_at": time.time(),
        "expires_at": time.time() + 35.0,
    }


def _send_vk_combo(vk: int, *, ctrl: bool = False, shift: bool = False, alt: bool = False) -> None:
    if os.name != "nt":
        return
    try:
        u32 = ctypes.windll.user32
        KEYEVENTF_KEYUP = 0x0002
        mods = []
        if ctrl:
            mods.append(0x11)
        if shift:
            mods.append(0x10)
        if alt:
            mods.append(0x12)
        for m in mods:
            u32.keybd_event(m, 0, 0, 0)
        u32.keybd_event(vk, 0, 0, 0)
        u32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        for m in reversed(mods):
            u32.keybd_event(m, 0, KEYEVENTF_KEYUP, 0)
    except Exception:
        pass


def handle_incoming_call_action(action: str, app: str) -> tuple[bool, str]:
    """Focus the calling app window and dispatch Answer or Decline shortcut cleanly."""
    from services import voiceos as voiceos_svc

    act = (action or "").strip().lower()
    app_low = (app or "").strip().lower()

    if app:
        voiceos_svc.focus_app_fast(app)
        time.sleep(0.12)

    VK_RETURN = 0x0D
    VK_ESCAPE = 0x1B
    if act == "answer":
        if "discord" in app_low:
            # Discord official shortcut: Ctrl + Enter answers incoming call
            _send_vk_combo(VK_RETURN, ctrl=True)
        elif "teams" in app_low:
            # Microsoft Teams: Ctrl + Shift + A accepts audio call
            _send_vk_combo(0x41, ctrl=True, shift=True)
        else:
            _send_vk_combo(VK_RETURN)
        return True, f"Answered {app}"
    else:
        if "teams" in app_low:
            _send_vk_combo(0x44, ctrl=True, shift=True)
        else:
            _send_vk_combo(VK_ESCAPE)
        return True, f"Declined {app}"
