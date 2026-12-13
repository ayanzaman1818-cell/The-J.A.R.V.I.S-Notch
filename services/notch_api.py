"""Local HTTP bridge (`127.0.0.1:18765`) & lifecycle manager for the standalone native Rust
Tauri/wry GPU Dynamic Island Notch (`native/target/release/jarvis-notch.exe`).

Exposes every single backend capability of JARVIS with 100% feature parity:
- Windows GSMTC Now Playing (Track, Artist, SourceApp, Lossless Squircle Cover Art, 3-color Vibrant Palette, Seek, Focus Player)
- Synced Karaoke Lyrics (lrclib.net + sync offset)
- Windows Clock App + Built-in Notch Quick Timer / Pomodoro + Timer Finished takeover
- Privacy Indicators (CoreAudio Mic + FrameServer Camera)
- Downloads Watcher (live progress + emerald completion flash)
- Display Brightness HUD & Audio Output Device Switcher (1-click Headphones/Speakers/Bluetooth)
- Weather Tracker (Open-Meteo) + Calendar / Reminders upcoming event
- Clipboard History (last 8 snippets) + Persistent Scratchpad Notes + File Shelf Ask-JARVIS / Open
- Full Multi-Turn AI Quick Chat + Model Switcher + Screen-See / Snip & Ask
- Voice Cloud Orb recording & transcription (services/voice.py)
- Live AI Suggestions + Composio Universal Connections Hub
- Live Notification Toasts + Rust binary auto-respawn & hot-reload watchdog
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import config
from database.repository import db
from tools.base import ToolContext

log = logging.getLogger("jarvis.notch_api")

_MODEL_CYCLE: list[tuple[str, str]] = [
    ("lmstudio:jarvis-qwen3-4b", "JARVIS Qwen3 4B (Custom)"),
    ("lmstudio:jarvis-qwen-7b", "JARVIS Qwen 7B (Custom)"),
    ("lmstudio:auto", "LM Studio (Active Model)"),
    ("gemma-4-26b-a4b-it", "Gemma 4 26B"),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Lite"),
    ("gemini-3.8-flash", "Gemini 3.8"),
]


class _RustNotchRuntime:
    def __init__(
        self,
        *,
        owner_id: int = 0,
        bot: Any = None,
        job_queue: Any = None,
        async_loop: asyncio.AbstractEventLoop | None = None,
        host: str = "127.0.0.1",
        port: int = 18765,
    ) -> None:
        self.owner_id = owner_id or config.OWNER_ID
        self.bot = bot
        self.job_queue = job_queue
        self._loop = async_loop
        self._host = host
        self._port = port
        self._server: ThreadingHTTPServer | None = None
        self._proc: subprocess.Popen[Any] | None = None
        self._stop_event = threading.Event()
        self._exe_mtime: float = 0.0

        from services.clock_tracker import WindowsClockTracker
        from services.media_timeline import MediaTimelineTracker
        from services.notch_extras import (
            BrightnessTracker,
            DownloadsWatcher,
            NetworkTracker,
            PrivacyIndicatorTracker,
            SyncedLyricsTracker,
            WeatherTracker,
            warm_audio_output_devices_async,
        )

        self._timeline = MediaTimelineTracker()
        self._clock = WindowsClockTracker()
        self._privacy = PrivacyIndicatorTracker()
        self._downloads = DownloadsWatcher()
        self._network = NetworkTracker()
        self._brightness = BrightnessTracker()
        self._weather = WeatherTracker(getattr(config, "LOCATION", "Dhaka"))
        self._lyrics = SyncedLyricsTracker()
        self._lyrics_offset_sec: float = 0.0
        try:
            warm_audio_output_devices_async()
        except Exception:
            pass

        # Toasts
        self._toast_title = ""
        self._toast_body = ""
        self._toast_source = "JARVIS"
        self._toast_seq = 0

        # Media & Cover Art
        self._media_cache: dict[str, Any] = {"playing": False, "track": "", "source": "", "source_app": ""}
        self._media_ts = 0.0
        self._last_playing_ts = 0.0
        self._cover_track = ""
        self._cover_png: bytes = b""
        self._cover_seq = 0
        self._cover_palette: list[list[int]] = [[56, 189, 248], [168, 85, 247], [52, 211, 153]]
        self._cover_inflight: set[str] = set()
        self._cover_cache: dict[str, tuple[bytes, list[list[int]]]] = {}
        self._gsmtc_meta: dict[str, str] = {"track": "", "source": "", "source_app": ""}
        self._gsmtc_meta_ts = 0.0
        self._gsmtc_meta_inflight = False
        self._gsmtc_ignored = False
        self._gsmtc_playing = False
        self._prev_tl_playing = False
        self._youtube_tab_open = False
        self._gsmtc_lock = threading.Lock()
        self._gsmtc_proc: subprocess.Popen[str] | None = None
        self._cover_http: Any = None
        threading.Thread(target=self._warm_gsmtc_proc, name="jarvis-gsmtc-warm", daemon=True).start()

        # Clipboard history (last 8 unique snippets)
        self._clipboard_items: list[str] = []
        self._clipboard_last = ""
        self._clipboard_ts = 0.0

        # Suggestions & Event Cache
        self._done_suggestions: set[str] = set()
        self._event_label: str = ""
        self._event_ts: float = 0.0

        # Voice Orb Recording State
        from services.voiceos import NativeMicRecorder

        self._voice_recording = False
        self._voice_status = "Ready"
        self._voice_last_text = ""
        self._voice_rec = NativeMicRecorder("jarvis_orb")

        # Native VoiceOS Global Dictation, In-Place Rewrite & Hands-Free "JARVIS" Wake Word
        from services.voiceos import WakeWordListener, load_voiceos_state, warm_app_index_async

        warm_app_index_async()

        self._dictate_recording = False
        self._dictate_phase = "idle"  # idle | listening | polishing | done | error
        self._dictate_mode = "dictate"  # dictate | rewrite | command
        self._dictate_preview = ""
        self._dictate_done_until = 0.0
        self._dictate_selected = ""
        self._dictate_rec = NativeMicRecorder("jarvis_dictate")
        self._voiceos_cache: dict[str, Any] = load_voiceos_state()
        self._wake_busy = False
        self._wake_cancel = threading.Event()
        self._wake_listener = WakeWordListener(self._on_wake_word)
        self._ui_cmd: dict[str, Any] = {}
        self._ui_cmd_seq = 0

        # Open Live Activities, Steam Downloads, OTP/2FA Extractor, Incoming Call Takeover & Two-Way AirDrop
        from services.live_activities import LiveActivityRegistry, SteamDownloadWatcher
        from services.notch_pro import WindowsNotificationWatcher

        self._live_activities = LiveActivityRegistry(on_finish_tick=self._flash_done_tick)
        self._steam_watcher = SteamDownloadWatcher(self._live_activities)
        self._otp_code = ""
        self._otp_source = ""
        self._otp_until = 0.0
        self._otp_seq = 0
        self._incoming_call: dict[str, Any] | None = None
        self._incoming_call_seq = 0
        self._airdrop_files: list[str] = []
        self._airdrop_seq = 0
        self._permission_req: dict[str, Any] | None = None
        self._permission_seq = 0
        self._permission_seen_db_token = ""
        self._permission_dismissed_tokens: set[str] = set()
        from services.notch_pro import load_notch_preferences

        self._prefs_cache: dict[str, Any] = load_notch_preferences()

        self._notif_watcher = WindowsNotificationWatcher(
            lambda title, body, src: self.notify(title, body, source=src),
            is_enabled=lambda: bool(((self._voiceos_cache or {}).get("settings") or {}).get("live_notifs", True)),
            on_otp=self._on_otp_detected,
            on_incoming_call=self._on_incoming_call,
        )

    def _flash_done_tick(self) -> None:
        try:
            from services import voiceos as voiceos_svc

            voiceos_svc.play_chime("done")
        except Exception:
            pass
        self._dictate_mode = "command"
        self._dictate_phase = "done"
        self._dictate_preview = ""
        self._dictate_done_until = time.time() + 1.05

    def _on_otp_detected(self, code: str, source: str) -> None:
        self._otp_code = str(code or "").strip()[:12]
        self._otp_source = str(source or "Auth").strip()[:24]
        self._otp_until = time.time() + 20.0
        self._otp_seq += 1

    def _on_incoming_call(self, info: dict[str, Any]) -> None:
        self._incoming_call = dict(info)
        self._incoming_call_seq += 1

    def _on_airdrop_received(self, kind: str, value: str) -> None:
        if kind == "text":
            self.copy_clipboard(value)
            self._flash_done_tick()
        elif kind == "file":
            self._airdrop_files.insert(0, value)
            self._airdrop_files = self._airdrop_files[:8]
            self._airdrop_seq += 1
            self._flash_done_tick()

    # ------------------------------------------------------------------
    # Permission Gate, Quick Memo & AI Dropzone Telegram Delivery
    # ------------------------------------------------------------------
    def request_permission(
        self,
        title: str,
        summary: str,
        *,
        kind: str = "action",
        token: str = "",
        source: str = "Jarvis Agent",
        ttl_sec: float = 90.0,
    ) -> dict[str, Any]:
        """Surface a pending approval prompt in the Notch Permission Gate overlay."""
        tok = (token or f"perm_{int(time.time() * 1000)}").strip()[:64]
        ttl = max(10.0, min(float(ttl_sec or 90.0), 600.0))
        self._permission_dismissed_tokens.discard(tok)
        self._permission_seq += 1
        self._permission_req = {
            "token": tok,
            "kind": str(kind or "action").strip()[:32],
            "title": str(title or "Approval Required").strip()[:64],
            "summary": str(summary or "Confirm pending action").strip()[:220],
            "source": str(source or "Jarvis Agent").strip()[:32],
            "expires_at": time.time() + ttl,
            "seq": self._permission_seq,
            "origin": "memory",
        }
        return self._current_permission_state()

    def _current_permission_state(self) -> dict[str, Any]:
        """Return active in-memory or database pending_action for the Permission Gate UI."""
        now = time.time()
        req = self._permission_req
        if req is not None:
            if now < float(req.get("expires_at") or 0):
                rem = max(0, int(round(float(req["expires_at"]) - now)))
                return {
                    "active": True,
                    "token": str(req.get("token") or ""),
                    "kind": str(req.get("kind") or "action"),
                    "title": str(req.get("title") or "Approval Required"),
                    "summary": str(req.get("summary") or ""),
                    "source": str(req.get("source") or "Jarvis Agent"),
                    "expires_in": rem,
                    "seq": int(req.get("seq") or self._permission_seq),
                }
            self._permission_req = None

        if self.owner_id:
            try:
                pending = db.get_latest_pending_action(self.owner_id)
                if pending and pending.token not in self._permission_dismissed_tokens:
                    if pending.token != self._permission_seen_db_token:
                        self._permission_seen_db_token = pending.token
                        self._permission_seq += 1
                    rem = max(0, int(round(float(pending.expires_at) - now)))
                    kind_lbl = str(pending.kind or "action").replace("_", " ").title()
                    return {
                        "active": True,
                        "token": str(pending.token),
                        "kind": str(pending.kind or "action"),
                        "title": f"Approve {kind_lbl}",
                        "summary": str(pending.summary or "Confirm pending action")[:220],
                        "source": "Jarvis Agent",
                        "expires_in": rem,
                        "seq": self._permission_seq,
                    }
            except Exception:
                pass

        return {
            "active": False,
            "token": "",
            "kind": "",
            "title": "",
            "summary": "",
            "source": "",
            "expires_in": 0,
            "seq": self._permission_seq,
        }

    def respond_permission(self, token: str, *, approved: bool) -> dict[str, Any]:
        """Approve or cancel a pending permission gate request (DB-backed or in-memory)."""
        tok = (token or "").strip()
        req = self._permission_req
        if req and (not tok or tok == req.get("token")):
            self._permission_req = None
            if approved:
                self._flash_done_tick()
                return {"ok": True, "approved": True, "msg": "Approved"}
            return {"ok": True, "approved": False, "msg": "Cancelled"}

        if tok:
            self._permission_dismissed_tokens.add(tok)
            if len(self._permission_dismissed_tokens) > 64:
                self._permission_dismissed_tokens.clear()

        if not approved:
            try:
                if tok and self.owner_id:
                    db.pop_pending_action(self.owner_id, tok)
                elif self.owner_id:
                    db.clear_pending_actions(self.owner_id)
            except Exception:
                pass
            return {"ok": True, "approved": False, "msg": "Cancelled"}

        # Execute confirmed DB pending_action asynchronously (mirrors Telegram act_ok flow)
        def _exec_confirm() -> None:
            try:
                from tools.integrations import confirm_action

                ctx = ToolContext(
                    bot=self.bot,
                    chat_id=self.owner_id,
                    job_queue=self.job_queue,
                    user_id=self.owner_id,
                )
                coro = confirm_action(ctx, token=tok)
                if self._loop and self._loop.is_running():
                    res = str(asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=45.0) or "")
                else:
                    res = str(asyncio.run(coro) or "")
                self._flash_done_tick()
                if res:
                    self.notify("Action Approved", res[:180], source="JARVIS")
            except Exception as exc:
                self.notify("Approval Error", str(exc)[:180], source="JARVIS")

        if tok:
            threading.Thread(target=_exec_confirm, name="jarvis-perm-approve", daemon=True).start()
            return {"ok": True, "approved": True, "msg": "Executing approved action..."}
        self._flash_done_tick()
        return {"ok": True, "approved": True, "msg": "Approved"}

    def append_quick_memo(self, text: str) -> dict[str, Any]:
        """Append a timestamped quick memo line to the persistent Notch scratchpad."""
        clean = (text or "").strip()[:400]
        if not clean:
            return {"ok": False, "error": "Empty memo"}
        existing = self.read_notes().rstrip()
        stamp = datetime.now().strftime("%H:%M")
        entry = f"[{stamp}] {clean}"
        combined = f"{existing}\n{entry}" if existing else entry
        self.save_notes(combined)
        self._flash_done_tick()
        return {"ok": True, "entry": entry, "text": combined}

    def send_file_to_telegram(self, file_path: str, caption: str = "") -> dict[str, Any]:
        """Send a dropped file directly to the owner's Telegram chat via the active bot."""
        fp = Path(str(file_path or "").strip())
        if not fp.is_file():
            return {"ok": False, "error": "File not found"}
        if not self.bot or not self.owner_id:
            return {"ok": False, "error": "Telegram bot not connected"}

        async def _send() -> None:
            ext = fp.suffix.lower()
            cap = (caption or f"Sent from J.A.R.V.I.S Dropzone: {fp.name}")[:1000]
            with fp.open("rb") as fh:
                if ext in (".png", ".jpg", ".jpeg", ".webp"):
                    await self.bot.send_photo(chat_id=self.owner_id, photo=fh, caption=cap)
                else:
                    await self.bot.send_document(chat_id=self.owner_id, document=fh, filename=fp.name, caption=cap)

        try:
            if self._loop and self._loop.is_running():
                asyncio.run_coroutine_threadsafe(_send(), self._loop).result(timeout=30.0)
            else:
                asyncio.run(_send())
            self._flash_done_tick()
            return {"ok": True, "label": f"Sent {fp.name} to Telegram"}
        except Exception as exc:
            return {"ok": False, "error": f"Telegram send failed: {exc}"[:140]}

    # ------------------------------------------------------------------
    # Model Switcher
    # ------------------------------------------------------------------
    def _current_model_label(self) -> str:
        cur = (config.LLM_MODEL or "").strip()
        for mid, lbl in _MODEL_CYCLE:
            if mid.lower() == cur.lower():
                return lbl
        return cur or "JARVIS Qwen 7B (Custom)"

    def _set_model(self, model_id: str) -> str:
        from brain.gemini import set_active_model

        set_active_model(model_id)
        return self._current_model_label()

    def _cycle_model(self) -> str:
        from brain.gemini import set_active_model

        cur = (config.LLM_MODEL or "").strip().lower()
        idx = 0
        for i, (mid, _lbl) in enumerate(_MODEL_CYCLE):
            if mid.lower() == cur:
                idx = (i + 1) % len(_MODEL_CYCLE)
                break
        new_id, new_lbl = _MODEL_CYCLE[idx]
        set_active_model(new_id)
        return new_lbl

    # ------------------------------------------------------------------
    # GSMTC Now Playing, Lossless Squircle Cover & Vibrant Palette
    # ------------------------------------------------------------------
    @staticmethod
    def _classify_app(app_str: str) -> tuple[str, str]:
        al = (app_str or "").lower()
        if "spotify" in al:
            return "Spotify", "spotify"
        if "apple" in al or "itunes" in al:
            return "Apple Music", "apple_music"
        if "youtube music" in al:
            return "YouTube Music", "youtube_music"
        if "soundcloud" in al:
            return "SoundCloud", "soundcloud"
        if "youtube" in al:
            return "YouTube", "youtube"
        if "chrome" in al:
            return "Chrome", "youtube"
        if "edge" in al:
            return "Edge", "youtube"
        if "brave" in al:
            return "Brave", "youtube"
        if "firefox" in al:
            return "Firefox", "youtube"
        name = app_str.split("!")[0].split(".")[-1] if app_str else "Media"
        return (name or "Media"), "spotify"

    @staticmethod
    def _is_ignored_video_session(
        app_str: str,
        title: str,
        album: str,
        playback_type: str,
        *,
        has_music_tab: bool,
        has_youtube_tab: bool,
    ) -> bool:
        """Return True for YouTube videos, YouTube Shorts, and non-music browser videos."""
        al = (app_str or "").lower()
        tl = (title or "").lower()
        pt = (playback_type or "").lower()

        # Dedicated music apps are always allowed
        if any(
            m in al
            for m in (
                "spotify",
                "applemusic",
                "apple music",
                "itunes",
                "youtube music",
                "music.youtube",
                "soundcloud",
                "tidal",
                "deezer",
                "amazon music",
                "musicbee",
                "foobar",
                "aimp",
                "winamp",
            )
        ):
            return False

        # Dedicated YouTube app / PWA (not YouTube Music) is video, not music
        if "youtube" in al and "music" not in al:
            return True

        # Browser sessions (Chrome, Edge, Brave, Firefox, Opera, Vivaldi, Arc)
        is_browser = any(b in al for b in ("chrome", "msedge", "edge", "brave", "firefox", "opera", "vivaldi", "arc"))
        if is_browser:
            if has_music_tab:
                return False
            if pt == "video" or has_youtube_tab or "#shorts" in tl or " - youtube" in tl:
                return True
            # Regular YouTube / web videos lack a music AlbumTitle (unlike YouTube Music / Spotify Web)
            if not (album or "").strip():
                return True
        return pt == "video"

    def _warm_gsmtc_proc(self) -> subprocess.Popen[str] | None:
        """Keep one tiny warm hidden PowerShell WinRT session alive for ~15-25ms local GSMTC queries & cover art."""
        if os.name != "nt" or self._stop_event.is_set():
            return None
        with self._gsmtc_lock:
            if self._gsmtc_proc is not None and self._gsmtc_proc.poll() is None:
                return self._gsmtc_proc
            try:
                import base64 as _b64

                ps_script = (
                    "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
                    "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
                    "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
                    "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
                    "$asStream = ([System.IO.WindowsRuntimeStreamExtensions].GetMethods() | Where-Object { "
                    "$_.Name -eq 'AsStreamForRead' -and $_.GetParameters().Count -eq 1 })[0]; "
                    "function Await($t, $r) { $m = $asTaskGeneric.MakeGenericMethod($r); $nt = $m.Invoke($null, @($t)); "
                    "$nt.Wait(-1) | Out-Null; $nt.Result }; "
                    "[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null; "
                    "[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null; "
                    "[Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null; "
                    "$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) "
                    "([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]); "
                    "Write-Output 'READY'; [Console]::Out.Flush(); "
                    "while ($null -ne ($line = [Console]::In.ReadLine())) { "
                    "try { "
                    "$s = $null; $all = $mgr.GetSessions(); "
                    "if ($all) { foreach ($cand in $all) { "
                    "$pi = $cand.GetPlaybackInfo(); $aid = ([string]$cand.SourceAppUserModelId).ToLower(); "
                    "if ($pi -and ([string]$pi.PlaybackStatus -eq 'Playing') -and ($aid -match 'spotify|apple|itunes|music|tidal|deezer|foobar|aimp')) { $s = $cand; break } "
                    "} }; "
                    "if (-not $s) { $s = $mgr.GetCurrentSession() }; "
                    "if (-not $s -and $all -and $all.Count -gt 0) { $s = $all[0] }; "
                    "if ($s) { "
                    "$pi = $s.GetPlaybackInfo(); "
                    "$mp = Await ($s.TryGetMediaPropertiesAsync()) "
                    "([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]); "
                    "$b64 = ''; "
                    "if ($mp -and $mp.Thumbnail) { "
                    "$st = Await ($mp.Thumbnail.OpenReadAsync()) "
                    "([Windows.Storage.Streams.IRandomAccessStreamWithContentType]); "
                    "$net = $asStream.Invoke($null, @($st)); "
                    "$ms = New-Object System.IO.MemoryStream; $net.CopyTo($ms); "
                    "$b64 = [Convert]::ToBase64String($ms.ToArray()); "
                    "$ms.Dispose(); $net.Dispose(); "
                    "}; "
                    "$obj = @{ title = [string]$mp.Title; artist = [string]$mp.Artist; album = [string]$mp.AlbumTitle; "
                    "ptype = [string]$mp.PlaybackType; playing = ([string]$pi.PlaybackStatus -eq 'Playing'); "
                    "app = [string]$s.SourceAppUserModelId; thumb = $b64 }; "
                    "Write-Output ($obj | ConvertTo-Json -Compress); "
                    "} else { Write-Output '{}' } "
                    "} catch { Write-Output '{}' }; "
                    "[Console]::Out.Flush() "
                    "}"
                )
                enc = _b64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
                proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                ready = proc.stdout.readline().strip() if proc.stdout else ""
                if ready == "READY":
                    self._gsmtc_proc = proc
                    return proc
                try:
                    proc.terminate()
                except Exception:
                    pass
            except Exception:
                pass
            return None

    def _query_gsmtc_warm(self) -> dict[str, Any] | None:
        """Query the warm persistent WinRT GSMTC helper in ~15-25ms (returns title, artist, album, app, thumb)."""
        proc = self._warm_gsmtc_proc()
        if proc is None or proc.stdin is None or proc.stdout is None:
            return None
        with self._gsmtc_lock:
            if proc.poll() is not None:
                self._gsmtc_proc = None
                return None
            try:
                proc.stdin.write("Q\n")
                proc.stdin.flush()
                out = (proc.stdout.readline() or "").strip()
                if out.startswith("{"):
                    data = json.loads(out)
                    return data if isinstance(data, dict) else None
            except Exception:
                try:
                    proc.terminate()
                except Exception:
                    pass
                self._gsmtc_proc = None
        return None

    def _poll_gsmtc_meta_async(self, *, force: bool = False) -> None:
        """Read Title, Artist, Album, PlaybackType, SourceApp, and Thumbnail from Windows GSMTC."""
        now = time.time()
        if self._gsmtc_meta_inflight or (not force and (now - self._gsmtc_meta_ts) < 1.5):
            return
        self._gsmtc_meta_inflight = True
        self._gsmtc_meta_ts = now

        def _worker() -> None:
            try:
                import base64 as _b64

                data = self._query_gsmtc_warm()
                if data:
                    title = str(data.get("title") or "").strip()
                    artist = str(data.get("artist") or "").strip()
                    album = str(data.get("album") or "").strip()
                    ptype = str(data.get("ptype") or "").strip()
                    is_playing = bool(data.get("playing"))
                    app = str(data.get("app") or "").strip()
                    has_music_tab = bool(
                        self._media_cache.get("playing")
                        and self._media_cache.get("source_app") in ("youtube_music", "soundcloud", "apple_music", "spotify")
                    )
                    ignored = self._is_ignored_video_session(
                        app,
                        title,
                        album,
                        ptype,
                        has_music_tab=has_music_tab,
                        has_youtube_tab=self._youtube_tab_open,
                    )
                    self._gsmtc_ignored = ignored
                    self._gsmtc_playing = is_playing and not ignored
                    if ignored:
                        return
                    track = (
                        f"{artist} - {title}"
                        if (artist and title and artist.lower() not in title.lower())
                        else (title or artist)
                    )
                    src, src_app = self._classify_app(app)
                    if track:
                        self._gsmtc_meta = {"track": track, "source": src, "source_app": src_app}
                    thumb_b64 = str(data.get("thumb") or "").strip()
                    if len(thumb_b64) > 200 and (track != self._cover_track or not self._cover_png):
                        raw = _b64.b64decode(thumb_b64)
                        self._apply_cover_bytes(track, raw)
            except Exception:
                pass
            finally:
                self._gsmtc_meta_inflight = False

        threading.Thread(target=_worker, name="jarvis-gsmtc-meta", daemon=True).start()

    _SQUIRCLE_MASK: Any = None

    @classmethod
    def _get_squircle_mask(cls) -> Any:
        if cls._SQUIRCLE_MASK is not None:
            return cls._SQUIRCLE_MASK
        from PIL import Image

        sz = 168
        half = (sz - 1) * 0.5
        mask = Image.new("L", (sz, sz), 0)
        mpix = mask.load()
        for y in range(sz):
            ny = abs((y - half) / half)
            ny46 = ny ** 4.6
            for x in range(sz):
                nx = abs((x - half) / half)
                d = nx ** 4.6 + ny46
                if d <= 0.94:
                    mpix[x, y] = 255
                elif d < 1.03:
                    mpix[x, y] = int(max(0.0, min(1.0, (1.03 - d) / 0.09)) * 255.0)
        cls._SQUIRCLE_MASK = mask
        return mask

    @classmethod
    def _build_squircle_png_and_palette(cls, raw_bytes: bytes) -> tuple[bytes, list[list[int]]]:
        """Crop to centered square, Lanczos-resize to 168x168, apply cached squircle mask, extract 3 vibrant colors (<4ms)."""
        import io
        from PIL import Image, ImageEnhance, ImageFilter

        palette: list[list[int]] = [[56, 189, 248], [168, 85, 247], [52, 211, 153]]
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
        try:
            rgb = img.convert("RGB").resize((24, 24), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=3))
            rgb = ImageEnhance.Color(rgb).enhance(1.65)
            rgb = ImageEnhance.Brightness(rgb).enhance(1.20)
            pts = [(6, 8), (12, 12), (18, 16)]
            ext: list[list[int]] = []
            for sx, sy in pts:
                r, g, b = rgb.getpixel((sx, sy))
                if max(r, g, b) < 110:
                    r = min(255, int(r * 1.6 + 55))
                    g = min(255, int(g * 1.6 + 55))
                    b = min(255, int(b * 1.6 + 55))
                ext.append([int(r), int(g), int(b)])
            if len(ext) == 3:
                palette = ext
        except Exception:
            pass

        w, h = img.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        sq = img.crop((left, top, left + side, top + side)).resize((168, 168), Image.Resampling.LANCZOS)
        sq.putalpha(cls._get_squircle_mask())
        buf = io.BytesIO()
        sq.save(buf, format="PNG", compress_level=1)
        return buf.getvalue(), palette

    def _apply_cover_bytes(self, track: str, raw: bytes) -> None:
        png_b, pal = self._build_squircle_png_and_palette(raw)
        if track:
            if len(self._cover_cache) >= 64:
                self._cover_cache.pop(next(iter(self._cover_cache)))
            self._cover_cache[track] = (png_b, pal)
            self._cover_track = track
        self._cover_png = png_b
        self._cover_palette = pal
        self._cover_seq += 1

    def _ensure_cover_async(self, track: str) -> None:
        clean = (track or "").strip()
        if not clean or clean == self._cover_track:
            return
        if clean in self._cover_cache:
            png_b, pal = self._cover_cache[clean]
            self._cover_track = clean
            self._cover_png = png_b
            self._cover_palette = pal
            self._cover_seq += 1
            return
        if clean in self._cover_inflight:
            return
        self._cover_inflight.add(clean)

        def _worker() -> None:
            import base64 as _b64
            import re as _re
            from urllib.parse import quote
            import httpx

            raw = b""
            try:
                # 1. FAST PATH (~15-25ms): Grab exact local album cover straight from Windows GSMTC memory!
                want_song = (clean.split(" - ", 1)[1] if " - " in clean else clean).strip().lower()
                for delay in (0.0, 0.11, 0.18):
                    if delay > 0:
                        time.sleep(delay)
                    data = self._query_gsmtc_warm()
                    if not data:
                        break
                    g_title = str(data.get("title") or "").strip().lower()
                    thumb_b64 = str(data.get("thumb") or "").strip()
                    if len(thumb_b64) > 200 and g_title and (
                        g_title in want_song or want_song in g_title or g_title[:14] == want_song[:14]
                    ):
                        raw = _b64.b64decode(thumb_b64)
                        break

                # 2. FALLBACK: Persistent keep-alive HTTP client (Deezer -> iTunes) if GSMTC had no thumbnail
                if not raw:
                    if self._cover_http is None:
                        self._cover_http = httpx.Client(timeout=3.5)
                    client = self._cover_http
                    q = _re.sub(r"\([^)]*\)|\[[^\]]*\]", "", clean).replace(" - ", " ").strip()
                    r_dz = client.get(f"https://api.deezer.com/search?q={quote(q)}&limit=1")
                    if r_dz.status_code == 200:
                        dz = (r_dz.json() or {}).get("data") or []
                        if dz:
                            alb = dz[0].get("album") or {}
                            url = str(alb.get("cover_medium") or alb.get("cover_big") or alb.get("cover") or "")
                            if url:
                                ar = client.get(url)
                                if ar.status_code == 200:
                                    raw = ar.content
                    if not raw:
                        r_it = client.get(f"https://itunes.apple.com/search?term={quote(q)}&media=music&limit=1")
                        if r_it.status_code == 200:
                            res = (r_it.json() or {}).get("results") or []
                            if res:
                                url = str(res[0].get("artworkUrl100") or "").replace("100x100bb", "300x300bb")
                                if url:
                                    ar = client.get(url)
                                    if ar.status_code == 200:
                                        raw = ar.content
                if raw and clean != self._cover_track:
                    self._apply_cover_bytes(clean, raw)
            except Exception:
                pass
            finally:
                self._cover_inflight.discard(clean)

        threading.Thread(target=_worker, name="jarvis-cover-art", daemon=True).start()

    def _query_now_playing_fast(self) -> dict[str, Any]:
        """Fast Win32 EnumWindows check for Spotify / Apple Music / Browser media."""
        now = time.time()
        if now - self._media_ts < 0.22:
            return self._media_cache
        self._media_ts = now
        if os.name != "nt":
            return self._media_cache
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
            user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            user32.GetWindowTextLengthW.restype = ctypes.c_int
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextW.restype = ctypes.c_int
            user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetClassNameW.restype = ctypes.c_int
            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsWindowVisible.restype = wintypes.BOOL

            spotify_titles: list[str] = []
            apple_titles: list[str] = []
            browser_items: list[tuple[str, str, str]] = []
            youtube_video_open = [False]
            cls_buf = ctypes.create_unicode_buffer(128)

            def _cb(hwnd: int, _lp: int) -> bool:
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                user32.GetClassNameW(hwnd, cls_buf, 128)
                cname = cls_buf.value
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if not title:
                    return True
                t_low = title.lower()

                if cname in ("iTunes", "ApplicationFrameWindow", "WinUIDesktopWin32WindowClass") and (
                    "apple music" in t_low or "itunes" in t_low
                ):
                    if " - " in title:
                        cleaned = title.replace(" - Apple Music", "").replace(" - iTunes", "").strip()
                        if cleaned:
                            apple_titles.append(cleaned)
                    return True

                if not cname.startswith("Chrome_WidgetWin"):
                    return True
                if t_low in ("spotify", "spotify free", "spotify premium"):
                    spotify_titles.append("PAUSED")
                elif " - " in title:
                    if not any(
                        b in t_low
                        for b in (
                            "google chrome",
                            "microsoft edge",
                            "mozilla firefox",
                            "visual studio code",
                            "antigravity",
                            "discord",
                            "lm studio",
                            "telegram",
                        )
                    ):
                        spotify_titles.insert(0, title)
                    elif user32.IsWindowVisible(hwnd) and (
                        "youtube music" in t_low
                        or "soundcloud" in t_low
                        or "apple music" in t_low
                    ):
                        if "apple music" in t_low:
                            lbl, aid = "Apple Music", "apple_music"
                        elif "youtube music" in t_low:
                            lbl, aid = "YouTube Music", "youtube_music"
                        else:
                            lbl, aid = "SoundCloud", "soundcloud"
                        cleaned = (
                            title.replace(" - YouTube Music", "")
                            .replace(" - Apple Music", "")
                            .replace(" - SoundCloud", "")
                            .replace(" - Google Chrome", "")
                            .replace(" - Microsoft Edge", "")
                            .strip()
                        )
                        browser_items.append((cleaned, lbl, aid))
                    elif user32.IsWindowVisible(hwnd) and " - youtube" in t_low and "youtube music" not in t_low:
                        youtube_video_open[0] = True
                return True

            user32.EnumWindows(WNDENUMPROC(_cb), 0)
            self._youtube_tab_open = youtube_video_open[0]

            for st in spotify_titles:
                if st != "PAUSED":
                    self._media_cache = {"playing": True, "track": st, "source": "Spotify", "source_app": "spotify"}
                    return self._media_cache
            if apple_titles:
                self._media_cache = {
                    "playing": True,
                    "track": apple_titles[0],
                    "source": "Apple Music",
                    "source_app": "apple_music",
                }
                return self._media_cache
            if browser_items:
                bt, bl, ba = browser_items[0]
                self._media_cache = {"playing": True, "track": bt, "source": bl, "source_app": ba}
                return self._media_cache
            self._media_cache = {"playing": False, "track": "", "source": "", "source_app": ""}
        except Exception:
            pass
        return self._media_cache

    def _focus_active_media_player(self) -> bool:
        """Bring Spotify / Apple Music / browser media player to the foreground (even from system tray)."""
        if os.name != "nt":
            return False
        src_app = str(self._media_cache.get("source_app") or self._gsmtc_meta.get("source_app") or "spotify").lower()
        try:
            import ctypes
            from ctypes import wintypes

            u32 = ctypes.WinDLL("user32", use_last_error=True)
            WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            u32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
            u32.EnumWindows.restype = wintypes.BOOL
            u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            u32.GetWindowTextLengthW.restype = ctypes.c_int
            u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u32.GetWindowTextW.restype = ctypes.c_int
            u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            u32.GetClassNameW.restype = ctypes.c_int
            u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            u32.SetForegroundWindow.argtypes = [wintypes.HWND]

            found = [0]
            cls_buf = ctypes.create_unicode_buffer(128)

            def _cb(hwnd: int, _lp: int) -> bool:
                ln = u32.GetWindowTextLengthW(hwnd)
                if ln <= 0:
                    return True
                u32.GetClassNameW(hwnd, cls_buf, 128)
                cname = cls_buf.value
                b = ctypes.create_unicode_buffer(ln + 1)
                u32.GetWindowTextW(hwnd, b, ln + 1)
                tl = b.value.lower()
                if src_app == "spotify" and cname.startswith("Chrome_WidgetWin") and (
                    "spotify" in tl or (" - " in b.value and not any(x in tl for x in ("chrome", "edge", "code", "discord")))
                ):
                    found[0] = hwnd
                    return False
                if src_app == "apple_music" and ("apple music" in tl or "itunes" in tl):
                    found[0] = hwnd
                    return False
                if src_app in ("youtube_music", "youtube", "soundcloud") and any(
                    k in tl for k in ("youtube", "soundcloud")
                ):
                    found[0] = hwnd
                    return False
                return True

            u32.EnumWindows(WNDENUMPROC(_cb), 0)
            if found[0]:
                u32.ShowWindow(found[0], 9)  # SW_RESTORE
                u32.SetForegroundWindow(found[0])
                return True
        except Exception:
            pass
        return False

    # ------------------------------------------------------------------
    # Clipboard History, Calendar Event, Suggestions, Composio Hub
    # ------------------------------------------------------------------
    def _poll_clipboard_fast(self) -> None:
        now = time.time()
        if os.name != "nt" or (now - self._clipboard_ts) < 1.8:
            return
        self._clipboard_ts = now
        try:
            import ctypes

            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            u32.OpenClipboard.argtypes = [ctypes.c_void_p]
            u32.OpenClipboard.restype = ctypes.c_bool
            u32.GetClipboardData.argtypes = [ctypes.c_uint]
            u32.GetClipboardData.restype = ctypes.c_void_p
            u32.CloseClipboard.restype = ctypes.c_bool
            k32.GlobalLock.argtypes = [ctypes.c_void_p]
            k32.GlobalLock.restype = ctypes.c_void_p
            k32.GlobalUnlock.argtypes = [ctypes.c_void_p]

            if not u32.OpenClipboard(None):
                return
            try:
                h = u32.GetClipboardData(13)  # CF_UNICODETEXT
                if h:
                    ptr = k32.GlobalLock(h)
                    if ptr:
                        try:
                            text = ctypes.wstring_at(ptr).strip()
                            if text and len(text) <= 4000 and text != self._clipboard_last:
                                self._clipboard_last = text
                                self._clipboard_items = [x for x in self._clipboard_items if x != text]
                                self._clipboard_items.insert(0, text)
                                self._clipboard_items = self._clipboard_items[:8]
                        finally:
                            k32.GlobalUnlock(h)
            finally:
                u32.CloseClipboard()
        except Exception:
            pass

    @staticmethod
    def _set_clipboard_text(text: str) -> bool:
        if os.name != "nt":
            return False
        try:
            import ctypes

            u32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            u32.OpenClipboard.argtypes = [ctypes.c_void_p]
            u32.OpenClipboard.restype = ctypes.c_bool
            u32.EmptyClipboard.restype = ctypes.c_bool
            u32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
            u32.SetClipboardData.restype = ctypes.c_void_p
            u32.CloseClipboard.restype = ctypes.c_bool
            k32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
            k32.GlobalAlloc.restype = ctypes.c_void_p
            k32.GlobalLock.argtypes = [ctypes.c_void_p]
            k32.GlobalLock.restype = ctypes.c_void_p
            k32.GlobalUnlock.argtypes = [ctypes.c_void_p]

            data = (text + "\0").encode("utf-16le")
            hmem = k32.GlobalAlloc(0x0042, len(data))
            if not hmem:
                return False
            ptr = k32.GlobalLock(hmem)
            if not ptr:
                return False
            ctypes.memmove(ptr, data, len(data))
            k32.GlobalUnlock(hmem)
            if not u32.OpenClipboard(None):
                return False
            try:
                u32.EmptyClipboard()
                u32.SetClipboardData(13, hmem)
                return True
            finally:
                u32.CloseClipboard()
        except Exception:
            return False

    def _refresh_event_label(self) -> str:
        now = time.time()
        if now - self._event_ts < 30.0:
            return self._event_label
        self._event_ts = now
        try:
            tasks = db.list_tasks(status="open", user_id=self.owner_id)
            if tasks:
                self._event_label = f"Task: {str(tasks[0].get('title') or '')[:42]}"
                return self._event_label
        except Exception:
            pass
        try:
            rems = db.upcoming_reminders(user_id=self.owner_id)
            if rems:
                self._event_label = f"Reminder: {str(rems[0].get('text') or '')[:38]}"
                return self._event_label
        except Exception:
            pass
        self._event_label = "No urgent events today"
        return self._event_label

    def fetch_live_suggestions(self) -> list[dict[str, str]]:
        now_time = datetime.now(config.get_zoneinfo()).strftime("today %H:%M")
        cards: list[dict[str, str]] = [
            {
                "id": "screen_analyze",
                "title": "Analyze what's on your screen",
                "meta": f"Your screen · {now_time}",
                "body": "Inspect your active window, debug errors, or summarize content.",
                "btn": "Tell me more",
                "prompt": "Look at my screen right now, tell me what I'm working on, and offer helpful suggestions.",
                "auto_see": "true",
            },
            {
                "id": "daily_brief",
                "title": "Quick Daily Briefing",
                "meta": f"Schedule & tasks · {now_time}",
                "body": "Summarize your pending tasks, reminders, and today's weather.",
                "btn": "Brief me",
                "prompt": "Give me a concise briefing of my tasks, reminders, and weather today, Sir.",
                "auto_see": "false",
            },
            {
                "id": "pc_health",
                "title": "PC Health & Performance Audit",
                "meta": "System diagnostics",
                "body": "Check top memory/CPU consumers and system health.",
                "btn": "Inspect PC",
                "prompt": "Run a quick PC health check and tell me if anything is using too much CPU or RAM.",
                "auto_see": "false",
            },
            {
                "id": "tech_digest",
                "title": "Latest AI & Tech Highlights",
                "meta": "Live web news",
                "body": "Pull today's top developer and AI news in 3 quick bullets.",
                "btn": "Fetch news",
                "prompt": "Give me today's top 3 AI and tech headlines concisely.",
                "auto_see": "false",
            },
        ]
        return [c for c in cards if c["id"] not in self._done_suggestions]

    def fetch_composio_hub_cards(self) -> list[dict[str, Any]]:
        try:
            from tools import integrations as integ

            if integ.composio_enabled() and (time.time() - integ._CACHE_TS > 45.0):
                threading.Thread(target=integ.get_connected_toolkits_sync, args=(True,), daemon=True).start()
            active = dict(integ._CONNECTED_ACCOUNTS_CACHE)
            if config.COMPOSIO_GMAIL_ACCOUNT:
                active.setdefault("gmail", config.COMPOSIO_GMAIL_ACCOUNT)
            if config.COMPOSIO_GOOGLEDRIVE_ACCOUNT:
                active.setdefault("googledrive", config.COMPOSIO_GOOGLEDRIVE_ACCOUNT)
            if config.COMPOSIO_GOOGLECALENDAR_ACCOUNT:
                active.setdefault("googlecalendar", config.COMPOSIO_GOOGLECALENDAR_ACCOUNT)
            cards: list[dict[str, Any]] = []
            for app in integ.POPULAR_COMPOSIO_APPS:
                tk = app["toolkit"]
                cards.append(
                    {
                        "toolkit": tk,
                        "name": app["name"],
                        "desc": app.get("desc", ""),
                        "connected": bool(active.get(tk)),
                    }
                )
            cards.sort(key=lambda c: (c["connected"], c["name"]))
            return cards[:10]
        except Exception:
            return []

    # ------------------------------------------------------------------
    # Notes Scratchpad
    # ------------------------------------------------------------------
    @staticmethod
    def _notes_path() -> Path:
        p = Path(__file__).resolve().parent.parent / ".cache" / "notch_scratchpad.txt"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def read_notes(self) -> str:
        try:
            return self._notes_path().read_text(encoding="utf-8")
        except Exception:
            return ""

    def save_notes(self, text: str) -> None:
        try:
            self._notes_path().write_text(text, encoding="utf-8")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Full State Snapshot (`GET /state`)
    # ------------------------------------------------------------------
    def build_state_payload(self) -> dict[str, Any]:
        self._timeline.trigger_poll_async(force=False)
        pos_s, dur_s, tl_playing = self._timeline.current_position()
        media = self._query_now_playing_fast()
        fast_playing = bool(media.get("playing"))
        tl_just_started = bool(tl_playing) and not self._prev_tl_playing
        self._prev_tl_playing = bool(tl_playing)

        # If only GSMTC reports playback (no Spotify/Apple/YTM/SoundCloud window matched),
        # verify via GSMTC metadata first so YouTube videos & Shorts never trigger the music notch.
        if tl_playing and not fast_playing:
            self._poll_gsmtc_meta_async(force=tl_just_started)
        elif not tl_playing and not fast_playing:
            self._gsmtc_playing = False

        playing = fast_playing or (bool(tl_playing) and self._gsmtc_playing and not self._gsmtc_ignored)
        track = str(media.get("track") or "")
        source = str(media.get("source") or "")
        source_app = str(media.get("source_app") or "")

        if playing:
            self._last_playing_ts = time.time()
            if not track or not self._cover_png:
                self._poll_gsmtc_meta_async()
            if not track and self._gsmtc_meta.get("track"):
                track = self._gsmtc_meta["track"]
                source = source or self._gsmtc_meta.get("source", "")
                source_app = source_app or self._gsmtc_meta.get("source_app", "")
        paused_grace = (
            (not playing)
            and (not self._gsmtc_ignored)
            and (time.time() - self._last_playing_ts < 20.0)
            and bool(track or self._gsmtc_meta.get("track"))
        )
        if paused_grace and not track:
            track = self._gsmtc_meta.get("track", "")
            source = self._gsmtc_meta.get("source", "")
            source_app = self._gsmtc_meta.get("source_app", "")

        if " - " in track:
            artist, song = (x.strip() for x in track.split(" - ", 1))
        else:
            artist, song = source, track

        # Synced Karaoke Lyrics Reel
        lyr_hdr, lyr_cur, lyr_nxt, lyr_status, lyr_idx = "", "", "", "idle", -1
        lyr_reel: list[dict[str, Any]] = []
        if (playing or paused_grace) and track:
            self._ensure_cover_async(track)
            lyr_status, lyr_idx, lyr_reel = self._lyrics.get_synced_reel_at(
                artist, song, pos_s, duration_sec=dur_s, offset_sec=self._lyrics_offset_sec
            )
            if 0 <= lyr_idx < len(lyr_reel):
                lyr_cur = lyr_reel[lyr_idx]["text"]
            if 0 <= lyr_idx + 1 < len(lyr_reel):
                lyr_nxt = lyr_reel[lyr_idx + 1]["text"]
            lyr_hdr = f"{song} · {artist}" if artist else song

        # Windows Clock App + Built-in Quick Timer
        self._clock.trigger_poll_async(force=False)
        clk_active, clk_mode, clk_fmt, clk_sec, clk_frac = self._clock.current_state()
        clk_finished = self._clock.pop_finished_timer_label()

        # Privacy (Mic / Camera), Downloads, Brightness, Weather, Clipboard, Audio Devices
        priv = self._privacy.get_status()
        dl = self._downloads.get_status()
        bright = self._brightness.pop_changed_brightness()
        w = self._weather.get_weather()
        self._weather.trigger_refresh_async()
        self._poll_clipboard_fast()

        from services.notch_extras import get_cached_audio_output_devices

        audio_devs = get_cached_audio_output_devices() or []
        net_info = self._network.poll()
        try:
            raw_tasks = db.list_tasks(status="open", user_id=self.owner_id) or []
            pending_tasks = [
                {"id": int(t.get("id", 0)), "title": str(t.get("title") or "")[:60]}
                for t in raw_tasks[:4]
                if t.get("title")
            ]
        except Exception:
            pending_tasks = []

        return {
            "media": {
                "playing": playing,
                "paused_grace": paused_grace,
                "track": track,
                "song": song,
                "artist": artist,
                "source": source,
                "source_app": source_app,
                "pos_sec": round(float(pos_s), 2),
                "dur_sec": round(float(dur_s), 2),
                "palette": self._cover_palette,
                "cover_seq": self._cover_seq,
            },
            "clock": {
                "active": bool(clk_active),
                "mode": str(clk_mode or "timer"),
                "formatted": str(clk_fmt or ""),
                "seconds": round(float(clk_sec), 1),
                "frac": round(float(clk_frac), 4),
                "label": str(self._clock.active_label or ""),
                "finished_label": str(clk_finished or ""),
            },
            "privacy": {
                "mic": bool(priv.get("mic_active")),
                "cam": bool(priv.get("cam_active")),
                "mic_app": str(priv.get("mic_app") or ""),
                "cam_app": str(priv.get("cam_app") or ""),
            },
            "download": dl,
            "brightness": bright,
            "weather": {
                "ok": bool(w.get("ok")),
                "condition": str(w.get("condition") or "clear_day"),
                "label": str(w.get("label") or ""),
            },
            "event_label": self._refresh_event_label(),
            "model_label": self._current_model_label(),
            "model_id": (config.LLM_MODEL or "").strip(),
            "model_presets": [{"id": mid, "label": lbl} for mid, lbl in _MODEL_CYCLE],
            "lyrics": {
                "header": lyr_hdr,
                "active_line": lyr_cur,
                "next_line": lyr_nxt,
                "active_idx": lyr_idx,
                "reel": lyr_reel,
                "offset_sec": round(self._lyrics_offset_sec, 1),
                "status": str(lyr_status or "idle"),
            },
            "audio_devices": audio_devs,
            "tasks": pending_tasks,
            "network": {
                "online": bool(net_info.get("online", True)),
                "down": str(net_info.get("down_label") or "0 B/s"),
                "up": str(net_info.get("up_label") or "0 B/s"),
            },
            "clipboard": self._clipboard_items,
            "suggestions": self.fetch_live_suggestions(),
            "composio": self.fetch_composio_hub_cards(),
            "voice": {
                "recording": self._voice_recording,
                "status": self._voice_status,
                "last_text": self._voice_last_text,
            },
            "dictate": {
                "active": bool(
                    self._dictate_phase in ("listening", "polishing")
                    or (self._dictate_phase in ("done", "error") and time.time() < self._dictate_done_until)
                ),
                "phase": (
                    self._dictate_phase
                    if (
                        self._dictate_phase in ("listening", "polishing")
                        or time.time() < self._dictate_done_until
                    )
                    else "idle"
                ),
                "mode": self._dictate_mode,
                "preview": self._dictate_preview,
            },
            "voiceos": {
                "settings": self._voiceos_cache.get("settings") or {},
                "history": (self._voiceos_cache.get("history") or [])[:20],
            },
            "toast_title": self._toast_title,
            "toast_body": self._toast_body,
            "toast_source": self._toast_source,
            "toast_seq": self._toast_seq,
            "ui_cmd": self._ui_cmd,
            "ui_cmd_seq": self._ui_cmd_seq,
            "live_activities": self._live_activities.list_active(),
            "otp": {
                "active": bool(self._otp_code and time.time() < self._otp_until),
                "code": self._otp_code,
                "source": self._otp_source,
                "seq": self._otp_seq,
            },
            "incoming_call": (
                {
                    "active": True,
                    "caller": str(self._incoming_call.get("caller") or "Unknown"),
                    "app": str(self._incoming_call.get("app") or "Call"),
                    "subtitle": str(self._incoming_call.get("subtitle") or "incoming call"),
                    "seq": self._incoming_call_seq,
                }
                if (self._incoming_call and time.time() < float(self._incoming_call.get("expires_at") or 0))
                else {"active": False, "caller": "", "app": "", "subtitle": "incoming call", "seq": self._incoming_call_seq}
            ),
            "airdrop_files": list(self._airdrop_files),
            "airdrop_seq": self._airdrop_seq,
            "permission": self._current_permission_state(),
            "preferences": self._prefs_cache,
        }

    # ------------------------------------------------------------------
    # AI Chat, Screen-See, File-Ask & Voice Orb
    # ------------------------------------------------------------------
    async def run_chat_async(
        self,
        query: str,
        *,
        with_screen: bool = False,
        file_path: str = "",
        speak_reply: bool = False,
        fast_voice: bool = False,
        force_cloud: bool = False,
    ) -> str:
        from brain.agent import respond as brain_respond

        media_bytes: bytes | None = None
        mime_type: str | None = None
        if file_path and Path(file_path).is_file():
            p = Path(file_path)
            ext = p.suffix.lower()
            if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                media_bytes = p.read_bytes()
                mime_type = "image/png" if ext == ".png" else "image/jpeg"
            else:
                try:
                    snippet = p.read_text(encoding="utf-8", errors="ignore")[:3000]
                    query = f"{query}\n\n[Attached file `{p.name}`]:\n{snippet}"
                except Exception:
                    query = f"{query} (File path: {file_path})"
        elif with_screen:
            try:
                from tools.desktop import capture_screen_jpeg

                media_bytes, _meta = capture_screen_jpeg(target="monitor", max_width=1600, quality=80)
                mime_type = "image/jpeg"
            except Exception:
                pass

        ctx = ToolContext(
            bot=self.bot,
            chat_id=self.owner_id,
            job_queue=self.job_queue,
            user_id=self.owner_id,
        )
        reply = str(
            await brain_respond(
                ctx,
                query,
                media_bytes=media_bytes,
                mime_type=mime_type,
                fast_voice=fast_voice,
                force_cloud=force_cloud,
            )
            or ""
        )
        if speak_reply and reply:
            try:
                from services import voice as voice_svc

                await voice_svc.speak_text_local(reply[:500])
            except Exception:
                pass
        return reply

    def run_chat_sync(
        self,
        query: str,
        *,
        with_screen: bool = False,
        file_path: str = "",
        speak_reply: bool = False,
        fast_voice: bool = False,
        force_cloud: bool = False,
    ) -> str:
        coro = self.run_chat_async(
            query,
            with_screen=with_screen,
            file_path=file_path,
            speak_reply=speak_reply,
            fast_voice=fast_voice,
            force_cloud=force_cloud,
        )
        if self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
            return str(fut.result(timeout=90.0) or "")
        return str(asyncio.run(coro) or "")

    def toggle_voice_recording(self) -> dict[str, Any]:
        """Toggle microphone capture for Voice Cloud Orb; transcribes & asks JARVIS on stop."""
        if not self._voice_recording:
            try:
                self._wake_listener.set_paused(True)
                self._voice_rec.start()
                self._voice_recording = True
                self._voice_status = "Listening..."
                return {"recording": True, "status": "Listening..."}
            except Exception as exc:
                self._wake_listener.set_paused(False)
                self._voice_recording = False
                self._voice_status = f"Mic error: {exc}"
                return {"recording": False, "status": self._voice_status}
        else:
            self._voice_recording = False
            self._voice_status = "Thinking..."
            try:
                wav_bytes, _dur = self._voice_rec.stop()
            except Exception as exc:
                self._wake_listener.set_paused(False)
                self._voice_status = f"Mic error: {exc}"
                return {"recording": False, "status": self._voice_status}

            def _process() -> None:
                try:
                    from services import voiceos as voiceos_svc

                    if not wav_bytes:
                        self._voice_status = "Didn't catch that, Sir."
                        return
                    coro = voiceos_svc.transcribe_fast(wav_bytes)
                    if self._loop and self._loop.is_running():
                        text = asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=25.0)
                    else:
                        text = asyncio.run(coro)
                    text = (text or "").strip()
                    if not text:
                        self._voice_status = "Didn't catch that, Sir."
                        return
                    st = (self._voiceos_cache or {}).get("settings") or {}
                    sc_mode = str(st.get("screen_ctx") or "auto")
                    use_screen = (
                        True
                        if sc_mode == "on"
                        else (False if sc_mode == "off" else voiceos_svc.needs_screen_context(text))
                    )
                    speak_out = bool(st.get("speak_reply", True))
                    self._voice_status = (
                        f"Screen + Heard: {text[:36]}" if use_screen else f"Heard: {text[:45]}"
                    )
                    reply = self.run_chat_sync(
                        text,
                        with_screen=use_screen,
                        speak_reply=speak_out,
                        fast_voice=True,
                        force_cloud=True,
                    )
                    self._voice_last_text = reply
                    self._voice_status = "Ready"
                    voiceos_svc.append_voiceos_history(text, mode="agent", style="agent")
                    self._voiceos_cache = voiceos_svc.load_voiceos_state()
                except Exception as exc:
                    self._voice_status = f"Voice error: {exc}"
                finally:
                    self._wake_listener.set_paused(False)

            threading.Thread(target=_process, name="jarvis-voice-orb", daemon=True).start()
            return {"recording": False, "status": "Thinking..."}

    # ------------------------------------------------------------------
    # Native VoiceOS Global Dictation & In-Place Rewrite
    # ------------------------------------------------------------------
    def start_dictation(self) -> dict[str, Any]:
        """Start global VoiceOS hold-to-dictate / in-place selected-text rewrite."""
        if self._dictate_recording:
            return {"active": True, "phase": self._dictate_phase, "mode": self._dictate_mode}
        try:
            from services import voiceos as voiceos_svc

            # Silently probe if user has highlighted text to rewrite in-place
            selected = voiceos_svc.capture_selected_text()
            self._dictate_selected = selected
            self._dictate_mode = "rewrite" if selected else "dictate"
            self._wake_listener.set_paused(True)
            self._dictate_rec.start()
            self._dictate_recording = True
            self._dictate_phase = "listening"
            self._dictate_preview = "Rewrite selection..." if selected else "Listening..."
            return {"active": True, "phase": "listening", "mode": self._dictate_mode}
        except Exception as exc:
            self._wake_listener.set_paused(False)
            self._dictate_recording = False
            self._dictate_phase = "error"
            self._dictate_preview = f"Mic error: {exc}"[:42]
            self._dictate_done_until = time.time() + 2.0
            return {"active": False, "phase": "error", "error": str(exc)}

    def _push_ui_cmd(self, payload: dict[str, Any]) -> None:
        self._ui_cmd = dict(payload)
        self._ui_cmd_seq += 1

    def _execute_voice_command(self, cmd_text: str) -> None:
        """Execute a hands-free voice command via instant local fast-path (<50ms) or full JARVIS AI Agent."""
        from services import voiceos as voiceos_svc

        clean = (cmd_text or "").strip()
        if not clean:
            self._dictate_phase = "idle"
            self._dictate_preview = ""
            return

        fast = voiceos_svc.parse_fast_command(clean)
        if fast is not None:
            act = fast.get("action")
            label = str(fast.get("label") or "Done")
            handled = True
            if act == "media":
                self._push_ui_cmd({"cmd": "media", "action": fast["media"]})
            elif act == "volume_mute":
                self._push_ui_cmd({"cmd": "toggle_mute"})
            elif act == "volume_set":
                self._push_ui_cmd({"cmd": "set_volume", "val": float(fast["val"])})
            elif act == "volume_delta":
                self._push_ui_cmd({"cmd": "volume_delta", "delta": float(fast["delta"])})
            elif act == "brightness_set":
                handled, lbl = voiceos_svc.set_brightness_fast(int(fast["val"]))
                if lbl:
                    label = lbl
            elif act == "brightness_delta":
                handled, lbl = voiceos_svc.set_brightness_fast(None, delta=int(fast["delta"]))
                if lbl:
                    label = lbl
            elif act == "screenshot":
                handled, lbl = voiceos_svc.take_screenshot_fast()
                if lbl:
                    label = lbl
            elif act == "timer_start":
                self._clock.start_quick_timer(int(fast["seconds"]), label=str(fast.get("timer_label") or "Voice Timer"))
            elif act == "timer_stop":
                self._clock.stop_active_timer()
            elif act == "task_add":
                try:
                    db.add_task(title=str(fast["title"]), user_id=self.owner_id)
                    self._event_ts = 0.0
                except Exception:
                    pass
            elif act == "pc_lock":
                try:
                    import ctypes

                    ctypes.windll.user32.LockWorkStation()
                except Exception:
                    pass
            elif act == "nav":
                self._push_ui_cmd({"cmd": "nav", "page": str(fast["page"])})
            elif act == "web_search":
                handled, lbl = voiceos_svc.open_web_search_fast(
                    str(fast["query"]), engine=str(fast.get("engine") or "google")
                )
                if lbl:
                    label = lbl
            elif act == "app_open":
                handled, lbl = voiceos_svc.launch_app_fast(str(fast["query"]))
                if lbl:
                    label = lbl
            elif act == "app_close":
                handled, lbl = voiceos_svc.close_app_fast(str(fast["query"]))
                if lbl:
                    label = lbl
            elif act == "app_focus":
                handled, lbl = voiceos_svc.focus_app_fast(str(fast["query"]))
                if lbl:
                    label = lbl

            if handled:
                voiceos_svc.play_chime("done")
                voiceos_svc.append_voiceos_history(clean, mode="command", style="instant")
                self._voiceos_cache = voiceos_svc.load_voiceos_state()
                self._dictate_mode = "command"
                self._dictate_phase = "done"
                self._dictate_preview = label[:44]
                self._dictate_done_until = time.time() + 1.05
                return

        # Complex Voice Command -> Fast Cloud Router (bypasses slow local iGPU!)
        self._dictate_mode = "command"
        self._dictate_phase = "polishing"
        self._dictate_preview = f"Ask: {clean[:34]}"
        st = (self._voiceos_cache or {}).get("settings") or {}
        sc_mode = str(st.get("screen_ctx") or "auto")
        use_screen = (
            True
            if sc_mode == "on"
            else (False if sc_mode == "off" else voiceos_svc.needs_screen_context(clean))
        )
        speak_out = bool(st.get("speak_reply", True))
        try:
            reply = self.run_chat_sync(
                clean,
                with_screen=use_screen,
                speak_reply=speak_out,
                fast_voice=True,
                force_cloud=True,
            )
        except Exception:
            self._dictate_phase = "error"
            self._dictate_preview = "Add Gemini key or open LM Studio"
            self._dictate_done_until = time.time() + 2.4
            return
        self._voice_last_text = reply
        self._voice_status = "Ready"
        voiceos_svc.append_voiceos_history(clean, mode="command", style="agent")
        self._voiceos_cache = voiceos_svc.load_voiceos_state()
        voiceos_svc.play_chime("done")
        self._dictate_mode = "command"
        self._dictate_phase = "done"
        self._dictate_preview = ""
        self._dictate_done_until = time.time() + 1.05

    def _on_wake_word(self, _phrase: str) -> None:
        """Triggered offline when Windows SAPI hears 'Hey JARVIS' / 'OK JARVIS'."""
        if self._wake_busy or self._dictate_recording or self._voice_recording:
            return
        st = (self._voiceos_cache or {}).get("settings") or {}
        if not st.get("wake_word", True):
            return
        self._wake_busy = True
        self._wake_cancel.clear()
        self._wake_listener.set_paused(True)

        def _worker() -> None:
            try:
                from services import voiceos as voiceos_svc

                self._dictate_mode = "command"
                self._dictate_phase = "listening"
                self._dictate_preview = "JARVIS — Listening..."
                voiceos_svc.play_chime("wake")
                time.sleep(0.11)

                wav_bytes = voiceos_svc.record_command_with_vad(
                    max_seconds=9.0,
                    silence_seconds=1.15,
                    initial_wait=4.2,
                    stop_event=self._wake_cancel,
                )
                if self._wake_cancel.is_set() or len(wav_bytes) < 3600:
                    self._dictate_phase = "idle"
                    self._dictate_preview = ""
                    return

                self._dictate_phase = "polishing"
                self._dictate_preview = "Understanding..."
                coro = voiceos_svc.transcribe_fast(wav_bytes)
                if self._loop and self._loop.is_running():
                    raw_text = str(asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=20.0) or "").strip()
                else:
                    raw_text = str(asyncio.run(coro) or "").strip()
                _had, cmd = voiceos_svc.strip_wake_prefix(raw_text)
                if not cmd:
                    self._dictate_phase = "idle"
                    self._dictate_preview = ""
                    return
                self._execute_voice_command(cmd)
            except Exception as exc:
                self._dictate_phase = "error"
                self._dictate_preview = f"Voice error: {type(exc).__name__}"
                self._dictate_done_until = time.time() + 1.8
            finally:
                self._wake_busy = False
                self._wake_listener.set_paused(False)

        threading.Thread(target=_worker, name="jarvis-handsfree-cmd", daemon=True).start()

    def cancel_dictation(self) -> dict[str, Any]:
        """Abort active dictation or hands-free wake command cleanly without pasting."""
        self._dictate_recording = False
        self._wake_cancel.set()
        self._dictate_phase = "idle"
        self._dictate_preview = ""
        self._dictate_selected = ""
        self._dictate_rec.cancel()
        self._wake_listener.set_paused(False)
        return {"active": False, "phase": "idle"}

    def stop_dictation(self) -> dict[str, Any]:
        """Stop dictation, transcribe + AI polish/rewrite, and paste directly at active cursor."""
        if not self._dictate_recording:
            return {"active": False, "phase": self._dictate_phase}
        self._dictate_recording = False
        selected = self._dictate_selected
        mode = self._dictate_mode
        self._dictate_selected = ""
        try:
            wav_bytes, dur = self._dictate_rec.stop()
        except Exception as exc:
            self._wake_listener.set_paused(False)
            self._dictate_phase = "error"
            self._dictate_preview = f"Mic error: {type(exc).__name__}"
            self._dictate_done_until = time.time() + 1.8
            return {"active": False, "phase": "error"}

        # Ignore ultra-short accidental key taps (< 0.2s)
        if dur < 0.20 or len(wav_bytes) < 4000:
            self._wake_listener.set_paused(False)
            self._dictate_phase = "idle"
            self._dictate_preview = ""
            return {"active": False, "phase": "idle"}

        self._dictate_phase = "polishing"
        self._dictate_preview = "Rewriting..." if mode == "rewrite" else "Polishing..."

        def _process() -> None:
            try:
                from services import voiceos as voiceos_svc

                def _run_coro(coro: Any, timeout: float = 20.0) -> Any:
                    if self._loop and self._loop.is_running():
                        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout=timeout)
                    return asyncio.run(coro)

                raw_text = str(_run_coro(voiceos_svc.transcribe_fast(wav_bytes), 20.0) or "").strip()
                if not raw_text:
                    self._dictate_phase = "idle"
                    self._dictate_preview = ""
                    return

                # Smart Command Routing: if dictation starts with "Hey JARVIS, ..." execute as a command!
                if mode == "dictate":
                    had_wake, wake_cmd = voiceos_svc.strip_wake_prefix(raw_text)
                    if had_wake and wake_cmd:
                        self._execute_voice_command(wake_cmd)
                        return

                style = str(((self._voiceos_cache or {}).get("settings") or {}).get("polish_style") or "light")
                if mode == "rewrite" and selected:
                    final_text = str(
                        _run_coro(voiceos_svc.rewrite_selected_text(selected, raw_text), 15.0) or ""
                    ).strip()
                else:
                    final_text = str(
                        _run_coro(voiceos_svc.polish_dictation(raw_text, style=style), 15.0) or ""
                    ).strip()

                if final_text:
                    voiceos_svc.inject_text_at_cursor(final_text)
                    voiceos_svc.append_voiceos_history(final_text, mode=mode, style=style)
                    self._voiceos_cache = voiceos_svc.load_voiceos_state()
                    self._dictate_phase = "done"
                    self._dictate_preview = final_text.replace("\n", " ")[:44]
                    self._dictate_done_until = time.time() + 1.05
                else:
                    self._dictate_phase = "idle"
                    self._dictate_preview = ""
            except Exception as exc:
                self._dictate_phase = "error"
                self._dictate_preview = f"Error: {type(exc).__name__}"
                self._dictate_done_until = time.time() + 1.8
            finally:
                self._wake_listener.set_paused(False)

        threading.Thread(target=_process, name="jarvis-voiceos-dictate", daemon=True).start()
        return {"active": True, "phase": "polishing", "mode": mode}

    def notify(self, title: str, body: str, source: str = "JARVIS") -> None:
        self._toast_title = title
        self._toast_body = body
        self._toast_source = source or "JARVIS"
        self._toast_seq += 1

    # ------------------------------------------------------------------
    # HTTP Server + Rust Binary Lifecycle & Hot-Reload Watchdog
    # ------------------------------------------------------------------
    def start(self) -> bool:
        runtime = self

        class _Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:
                return

            def _cors(self) -> None:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")

            def do_OPTIONS(self) -> None:
                self.send_response(204)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self) -> dict[str, Any]:
                n = int(self.headers.get("Content-Length", "0") or "0")
                if n <= 0:
                    return {}
                try:
                    return json.loads(self.rfile.read(n).decode("utf-8", errors="ignore"))
                except Exception:
                    return {}

            def do_GET(self) -> None:
                if self.path == "/health":
                    self._send_json(200, {"ok": True})
                elif self.path == "/state":
                    self._send_json(200, runtime.build_state_payload())
                elif self.path == "/notes":
                    self._send_json(200, {"text": runtime.read_notes()})
                elif self.path == "/settings":
                    from services.notch_pro import get_notch_settings

                    vs = (runtime._voiceos_cache or {}).get("settings") or {}
                    self._send_json(200, get_notch_settings(vs))
                elif self.path == "/update-info" or self.path.startswith("/update-info?"):
                    from services.updater import get_update_status

                    refresh = "refresh=1" in self.path or "refresh=true" in self.path
                    self._send_json(200, get_update_status(force_refresh=refresh))
                elif self.path.startswith("/cover.png"):
                    png_b = runtime._cover_png
                    if png_b:
                        self.send_response(200)
                        self._cors()
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("Content-Length", str(len(png_b)))
                        self.end_headers()
                        self.wfile.write(png_b)
                    else:
                        self.send_response(204)
                        self._cors()
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                else:
                    self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                data = self._read_json()
                if self.path == "/chat":
                    q = str(data.get("query") or "").strip()
                    ws = bool(data.get("with_screen", False))
                    fp = str(data.get("file_path") or "").strip()
                    try:
                        reply = runtime.run_chat_sync(q, with_screen=ws, file_path=fp)
                        self._send_json(200, {"reply": reply})
                    except Exception as exc:
                        self._send_json(500, {"reply": f"Error: {exc}"})
                elif self.path == "/screen-ask":
                    try:
                        reply = runtime.run_chat_sync(
                            "Briefly describe what is on my screen right now, Sir.", with_screen=True
                        )
                        self._send_json(200, {"reply": reply})
                    except Exception as exc:
                        self._send_json(500, {"reply": f"Error: {exc}"})
                elif self.path == "/model-cycle":
                    lbl = runtime._cycle_model()
                    self._send_json(200, {"model_label": lbl})
                elif self.path == "/model-set":
                    mid = str(data.get("model_id") or "")
                    lbl = runtime._set_model(mid)
                    self._send_json(200, {"model_label": lbl})
                elif self.path == "/seek":
                    try:
                        runtime._timeline.seek_async(float(data.get("seconds", 0.0)))
                    except Exception:
                        pass
                    self._send_json(200, {"ok": True})
                elif self.path == "/focus-player":
                    ok = runtime._focus_active_media_player()
                    self._send_json(200, {"ok": ok})
                elif self.path == "/timer-start":
                    sec = max(1, int(data.get("seconds", 300)))
                    lbl = str(data.get("label") or "Focus Timer")
                    runtime._clock.start_quick_timer(sec, label=lbl)
                    self._send_json(200, {"ok": True})
                elif self.path == "/timer-stop":
                    runtime._clock.stop_active_timer()
                    self._send_json(200, {"ok": True})
                elif self.path == "/audio-device":
                    from services.notch_extras import invalidate_audio_output_cache, set_default_audio_output_sync

                    did = str(data.get("device_id") or "")
                    ok = set_default_audio_output_sync(did) if did else False
                    invalidate_audio_output_cache()
                    self._send_json(200, {"ok": ok})
                elif self.path == "/lyrics-offset":
                    delta = float(data.get("delta", 0.0))
                    runtime._lyrics_offset_sec = round(max(-5.0, min(5.0, runtime._lyrics_offset_sec + delta)), 1)
                    self._send_json(200, {"offset_sec": runtime._lyrics_offset_sec})
                elif self.path == "/clipboard-copy":
                    ok = runtime._set_clipboard_text(str(data.get("text") or ""))
                    self._send_json(200, {"ok": ok})
                elif self.path == "/notes-save":
                    runtime.save_notes(str(data.get("text") or ""))
                    self._send_json(200, {"ok": True})
                elif self.path == "/open-file":
                    fp = str(data.get("path") or "").strip()
                    if fp:
                        try:
                            if fp.startswith("focus:"):
                                from services import voiceos as voiceos_svc

                                voiceos_svc.focus_app_fast(fp[6:].strip())
                            elif fp.startswith(("http://", "https://")):
                                import webbrowser

                                webbrowser.open(fp)
                            elif fp.startswith(("steam://", "ms-settings:")) or os.path.exists(fp):
                                os.startfile(fp)
                        except Exception:
                            pass
                    self._send_json(200, {"ok": True})
                elif self.path == "/suggestion-done":
                    sid = str(data.get("id") or "")
                    if sid:
                        runtime._done_suggestions.add(sid)
                    self._send_json(200, {"ok": True})
                elif self.path == "/composio-connect":
                    tk = str(data.get("toolkit") or "").strip()

                    def _conn() -> None:
                        try:
                            from tools.integrations import composio_connect_app

                            ctx = ToolContext(bot=runtime.bot, chat_id=runtime.owner_id, user_id=runtime.owner_id)
                            coro = composio_connect_app(ctx, toolkit=tk, open_browser=True)
                            if runtime._loop and runtime._loop.is_running():
                                asyncio.run_coroutine_threadsafe(coro, runtime._loop)
                            else:
                                asyncio.run(coro)
                        except Exception:
                            pass

                    if tk:
                        threading.Thread(target=_conn, daemon=True).start()
                    self._send_json(200, {"ok": True})
                elif self.path == "/voice-toggle":
                    res = runtime.toggle_voice_recording()
                    self._send_json(200, res)
                elif self.path == "/dictate-start":
                    res = runtime.start_dictation()
                    self._send_json(200, res)
                elif self.path == "/dictate-stop":
                    res = runtime.stop_dictation()
                    self._send_json(200, res)
                elif self.path == "/dictate-cancel":
                    res = runtime.cancel_dictation()
                    self._send_json(200, res)
                elif self.path == "/voiceos-settings":
                    from services import voiceos as voiceos_svc

                    updated = voiceos_svc.update_voiceos_settings(**data)
                    runtime._voiceos_cache = voiceos_svc.load_voiceos_state()
                    if "wake_word" in data:
                        if updated.get("wake_word", True):
                            runtime._wake_listener.start()
                        else:
                            runtime._wake_listener.stop()
                    self._send_json(200, {"settings": updated})
                elif self.path == "/voiceos-paste-last":
                    from services import voiceos as voiceos_svc

                    txt = str(data.get("text") or "").strip() or voiceos_svc.get_last_transcript()
                    ok = False
                    if txt:
                        ok = voiceos_svc.inject_text_at_cursor(txt)
                        if ok:
                            runtime._dictate_mode = "dictate"
                            runtime._dictate_phase = "done"
                            runtime._dictate_preview = txt.replace("\n", " ")[:44]
                            runtime._dictate_done_until = time.time() + 1.5
                    self._send_json(200, {"ok": ok, "text": txt})
                elif self.path == "/voiceos-clear-history":
                    from services import voiceos as voiceos_svc

                    voiceos_svc.clear_voiceos_history()
                    runtime._voiceos_cache = voiceos_svc.load_voiceos_state()
                    self._send_json(200, {"ok": True})
                elif self.path == "/notify":
                    title = str(data.get("title") or "J.A.R.V.I.S").strip()[:80]
                    body = str(data.get("body") or "").strip()[:300]
                    src = str(data.get("source") or "VoiceOS").strip()[:32]
                    runtime.notify(title, body, source=src)
                    self._send_json(200, {"ok": True})
                elif self.path == "/task-done":
                    tid = int(data.get("id", 0) or 0)
                    ok = False
                    if tid > 0:
                        try:
                            ok = bool(db.complete_task(tid, user_id=runtime.owner_id))
                            runtime._event_ts = 0.0
                        except Exception:
                            ok = False
                    self._send_json(200, {"ok": ok})
                elif self.path == "/task-add":
                    title = str(data.get("title") or "").strip()[:120]
                    ok = False
                    if title:
                        try:
                            db.add_task(title=title, user_id=runtime.owner_id)
                            runtime._event_ts = 0.0
                            ok = True
                        except Exception:
                            ok = False
                    self._send_json(200, {"ok": ok})
                elif self.path == "/pc-lock":
                    if os.name == "nt":
                        try:
                            import ctypes

                            ctypes.WinDLL("user32", use_last_error=True).LockWorkStation()
                        except Exception:
                            pass
                    self._send_json(200, {"ok": True})
                elif self.path == "/settings":
                    from services import voiceos as voiceos_svc
                    from services.notch_pro import load_notch_preferences, save_notch_settings

                    saved = save_notch_settings(data)
                    runtime._voiceos_cache = voiceos_svc.load_voiceos_state()
                    runtime._prefs_cache = load_notch_preferences()
                    if "wake_word" in data:
                        if saved.get("wake_word"):
                            runtime._wake_listener.start()
                        else:
                            runtime._wake_listener.stop()
                    self._send_json(200, {"ok": True, "settings": saved})
                elif self.path == "/check-updates":
                    from services.notch_pro import _installed_release_tag
                    from services.updater import check_and_apply_updates_once, get_update_status

                    force = bool(data.get("force", False))
                    res = check_and_apply_updates_once(force=force)
                    info = get_update_status(force_refresh=True)
                    self._send_json(200, {"ok": True, **res, "version": _installed_release_tag(), "info": info})
                elif self.path == "/open-url":
                    import webbrowser

                    url = str(data.get("url") or "").strip()
                    ok = False
                    if url.startswith("https://github.com/ayanzaman1818-cell/The-J.A.R.V.I.S-Notch"):
                        try:
                            webbrowser.open(url)
                            ok = True
                        except Exception:
                            ok = False
                    self._send_json(200, {"ok": ok})
                elif self.path == "/file-qr":
                    from services.notch_pro import create_qr_drop

                    fp = str(data.get("path") or "").strip()
                    self._send_json(200, create_qr_drop(fp))
                elif self.path == "/file-receive-qr":
                    from services.notch_pro import create_receive_qr

                    self._send_json(200, create_receive_qr(on_received=runtime._on_airdrop_received))
                elif self.path == "/live-activity/update":
                    item = runtime._live_activities.upsert(data)
                    self._send_json(200, {"ok": True, "item": item})
                elif self.path == "/live-activity/end":
                    aid = str(data.get("id") or "").strip()
                    show_tick = bool(data.get("show_tick", False))
                    ok = runtime._live_activities.end(aid, show_tick=show_tick)
                    self._send_json(200, {"ok": ok})
                elif self.path == "/incoming-call":
                    if data.get("clear"):
                        runtime._incoming_call = None
                        self._send_json(200, {"ok": True, "active": False})
                    else:
                        caller = str(data.get("caller") or data.get("name") or "Unknown").strip()[:36]
                        app_name = str(data.get("app") or "Call").strip()[:24]
                        ttl = max(5.0, min(float(data.get("ttl_sec") or 35.0), 120.0))
                        runtime._on_incoming_call(
                            {
                                "caller": caller,
                                "app": app_name,
                                "subtitle": str(data.get("subtitle") or "incoming call")[:28],
                                "started_at": time.time(),
                                "expires_at": time.time() + ttl,
                            }
                        )
                        self._send_json(200, {"ok": True, "active": True})
                elif self.path == "/incoming-call-action":
                    from services.live_activities import handle_incoming_call_action

                    act = str(data.get("action") or "decline").strip().lower()
                    cur = runtime._incoming_call or {}
                    app_name = str(data.get("app") or cur.get("app") or "")
                    runtime._incoming_call = None
                    ok, msg = handle_incoming_call_action(act, app_name)
                    self._send_json(200, {"ok": ok, "msg": msg})
                elif self.path == "/otp-copy":
                    code = str(data.get("code") or runtime._otp_code or "").strip()
                    if code:
                        runtime.copy_clipboard(code)
                        runtime._otp_until = 0.0
                        runtime._flash_done_tick()
                    self._send_json(200, {"ok": bool(code)})
                elif self.path == "/otp-dismiss":
                    runtime._otp_until = 0.0
                    self._send_json(200, {"ok": True})
                elif self.path == "/file-action":
                    from services.notch_pro import run_file_action

                    fp = str(data.get("path") or "").strip()
                    act = str(data.get("action") or "").strip()
                    self._send_json(200, run_file_action(fp, act))
                elif self.path == "/spotlight":
                    from services.notch_pro import spotlight_query

                    q = str(data.get("query") or "")
                    self._send_json(200, {"items": spotlight_query(q)})
                elif self.path == "/spotlight-run":
                    from services import voiceos as voiceos_svc

                    kind = str(data.get("id") or "")
                    payload = str(data.get("payload") or "")
                    ok = True
                    msg = ""
                    if kind == "app":
                        ok, msg = voiceos_svc.launch_app_fast(payload)
                    elif kind == "google":
                        ok, msg = voiceos_svc.open_web_search_fast(payload, engine="google")
                    elif kind == "copy":
                        runtime.copy_clipboard(payload)
                        msg = f"Copied {payload}"
                    elif payload == "act:timer5":
                        runtime._clock.start_quick_timer(300, label="Quick Timer")
                        msg = "5m Timer Started"
                    elif payload == "act:timer25":
                        runtime._clock.start_quick_timer(1500, label="Focus Timer")
                        msg = "25m Focus Started"
                    elif payload == "act:snip":
                        ok, msg = voiceos_svc.take_screenshot_fast()
                    elif payload == "act:lock":
                        if os.name == "nt":
                            try:
                                import ctypes

                                ctypes.WinDLL("user32", use_last_error=True).LockWorkStation()
                            except Exception:
                                pass
                        msg = "Locking PC"
                    elif payload == "act:update":
                        from services.updater import check_and_apply_updates_once

                        res = check_and_apply_updates_once()
                        msg = "Updated!" if (res.get("binary") or res.get("source")) else "Up to date"
                    self._send_json(200, {"ok": ok, "msg": msg})
                elif self.path == "/permission-request":
                    perm = runtime.request_permission(
                        title=str(data.get("title") or "Approval Required"),
                        summary=str(data.get("summary") or data.get("body") or "Confirm pending action"),
                        kind=str(data.get("kind") or "action"),
                        token=str(data.get("token") or ""),
                        source=str(data.get("source") or "Jarvis Agent"),
                        ttl_sec=float(data.get("ttl_sec") or 90.0),
                    )
                    self._send_json(200, {"ok": True, "permission": perm})
                elif self.path == "/permission-respond":
                    tok = str(data.get("token") or "")
                    approved = bool(data.get("approved", False))
                    res = runtime.respond_permission(tok, approved=approved)
                    self._send_json(200, res)
                elif self.path == "/quick-memo":
                    res = runtime.append_quick_memo(str(data.get("text") or ""))
                    self._send_json(200, res)
                elif self.path == "/file-send-telegram":
                    fp = str(data.get("path") or "").strip()
                    cap = str(data.get("caption") or "").strip()
                    self._send_json(200, runtime.send_file_to_telegram(fp, caption=cap))
                else:
                    self._send_json(404, {"error": "not_found"})

        try:
            self._server = ThreadingHTTPServer((self._host, self._port), _Handler)
            threading.Thread(
                target=self._server.serve_forever,
                name="jarvis-rust-notch-api",
                daemon=True,
            ).start()
            log.info("Rust Notch API bridge listening on http://%s:%d", self._host, self._port)
        except Exception as exc:
            log.warning("Could not bind Rust Notch API bridge: %s", exc)

        # Launch native Rust jarvis-notch.exe + auto-respawn / binary hot-reload watchdog
        if os.name == "nt":
            self._stop_event.clear()
            self._spawn_rust_exe(kill_stale=True)
            threading.Thread(
                target=self._watchdog_loop,
                name="jarvis-rust-notch-watchdog",
                daemon=True,
            ).start()
            if (self._voiceos_cache.get("settings") or {}).get("wake_word", True):
                self._wake_listener.start()
            self._notif_watcher.start()
            self._steam_watcher.start()
            self._live_activities.load_dropin_plugins()
        return True

    def _rust_exe_path(self) -> Path:
        return Path(__file__).resolve().parent.parent / "native" / "target" / "release" / "jarvis-notch.exe"

    def _live_exe_path(self) -> Path:
        p = Path(__file__).resolve().parent.parent / ".cache" / "jarvis-notch-live.exe"
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def _spawn_rust_exe(self, *, kill_stale: bool = False) -> None:
        import shutil

        exe = self._rust_exe_path()
        if not exe.is_file():
            return
        live = self._live_exe_path()
        if kill_stale:
            for img in ("jarvis-notch.exe", "jarvis-notch-live.exe"):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", img],
                        capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except Exception:
                    pass
        try:
            self._exe_mtime = exe.stat().st_mtime
            shutil.copy2(exe, live)
            self._proc = subprocess.Popen(
                [str(live)],
                cwd=str(Path(__file__).resolve().parent.parent),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            log.info("Launched native Rust jarvis-notch-live.exe (pid=%s)", self._proc.pid)
        except Exception as exc:
            log.warning("Failed to launch jarvis-notch-live.exe: %s", exc)

    def _watchdog_loop(self) -> None:
        """Auto-respawn jarvis-notch-live.exe from a shadow copy so `cargo build --release` never hits file locks."""
        exe = self._rust_exe_path()
        while not self._stop_event.wait(1.5):
            try:
                if not exe.is_file():
                    continue
                cur_mtime = exe.stat().st_mtime
                dead = self._proc is None or (self._proc.poll() is not None)
                rebuilt = self._exe_mtime > 0.0 and cur_mtime > self._exe_mtime + 0.2
                if dead or rebuilt:
                    if rebuilt and self._proc is not None and self._proc.poll() is None:
                        log.info("Detected rebuilt jarvis-notch.exe — hot-reloading Rust notch!")
                        try:
                            self._proc.terminate()
                            self._proc.wait(timeout=2)
                        except Exception:
                            try:
                                self._proc.kill()
                            except Exception:
                                pass
                    self._spawn_rust_exe(kill_stale=rebuilt)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        self.cancel_dictation()
        self._wake_listener.stop()
        self._notif_watcher.stop()
        self._steam_watcher.stop()
        if self._gsmtc_proc is not None:
            try:
                self._gsmtc_proc.terminate()
            except Exception:
                pass
            self._gsmtc_proc = None
        if self._cover_http is not None:
            try:
                self._cover_http.close()
            except Exception:
                pass
            self._cover_http = None
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None


_RUNTIME: _RustNotchRuntime | None = None


def start_rust_notch(
    *,
    owner_id: int = 0,
    bot: Any = None,
    job_queue: Any = None,
    async_loop: asyncio.AbstractEventLoop | None = None,
) -> _RustNotchRuntime:
    global _RUNTIME
    if _RUNTIME is not None:
        _RUNTIME.stop()
    _RUNTIME = _RustNotchRuntime(
        owner_id=owner_id,
        bot=bot,
        job_queue=job_queue,
        async_loop=async_loop,
    )
    _RUNTIME.start()
    return _RUNTIME


def stop_rust_notch() -> None:
    global _RUNTIME
    if _RUNTIME is not None:
        _RUNTIME.stop()
        _RUNTIME = None


def notify_rust_notch(title: str, body: str, source: str = "JARVIS") -> None:
    if _RUNTIME is not None:
        _RUNTIME.notify(title, body, source)


def request_rust_notch_permission(
    title: str,
    summary: str,
    *,
    kind: str = "action",
    token: str = "",
    source: str = "Jarvis Agent",
    ttl_sec: float = 90.0,
) -> dict[str, Any] | None:
    if _RUNTIME is not None:
        return _RUNTIME.request_permission(
            title,
            summary,
            kind=kind,
            token=token,
            source=source,
            ttl_sec=ttl_sec,
        )
    return None
