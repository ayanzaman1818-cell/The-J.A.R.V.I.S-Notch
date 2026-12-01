"""Local HTTP bridge (`127.0.0.1:18765`) & lifecycle manager for the standalone native Rust
Dynamic Island Notch (`native/target/release/jarvis-notch.exe`).

Zero PySide6 / Qt6 overhead — Python handles only AI chat (`brain.agent.respond`), GSMTC media
metadata, live synced lyrics, weather, and reminders, while Rust renders the 60fps notch UI
and native Win32/CoreAudio hardware trackers in ~3-8 MB RAM.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import config
from tools.base import ToolContext

log = logging.getLogger("jarvis.notch_api")

_MODEL_CYCLE: list[tuple[str, str]] = [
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

        from services.media_timeline import MediaTimelineTracker
        from services.notch_extras import SyncedLyricsTracker, WeatherTracker

        self._timeline = MediaTimelineTracker()
        self._weather = WeatherTracker(getattr(config, "LOCATION", "Dhaka"))
        self._lyrics = SyncedLyricsTracker()
        self._toast_title = ""
        self._toast_body = ""
        self._toast_seq = 0
        self._media_cache: dict[str, Any] = {"playing": False, "track": "", "source": ""}
        self._media_ts = 0.0
        self._cover_track = ""
        self._cover_png: bytes = b""
        self._cover_seq = 0
        self._cover_palette: list[list[int]] = [[56, 189, 248], [168, 85, 247], [52, 211, 153]]
        self._cover_inflight: set[str] = set()
        self._cover_cache: dict[str, tuple[bytes, list[list[int]]]] = {}
        self._gsmtc_meta: dict[str, str] = {"track": "", "source": ""}
        self._gsmtc_meta_ts = 0.0
        self._gsmtc_meta_inflight = False

    def _poll_gsmtc_meta_async(self) -> None:
        """Read Title, Artist, SourceApp, and Thumbnail straight from Windows GSMTC (works for ALL players & background tabs)."""
        now = time.time()
        if self._gsmtc_meta_inflight or (now - self._gsmtc_meta_ts) < 2.5:
            return
        self._gsmtc_meta_inflight = True
        self._gsmtc_meta_ts = now

        def _worker() -> None:
            try:
                import base64 as _b64

                ps_script = (
                    "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
                    "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
                    "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
                    "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
                    "function Await($t, $r) { $m = $asTaskGeneric.MakeGenericMethod($r); $nt = $m.Invoke($null, @($t)); "
                    "$nt.Wait(-1) | Out-Null; $nt.Result }; "
                    "[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null; "
                    "[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null; "
                    "[Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null; "
                    "$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) "
                    "([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]); "
                    "$s = $mgr.GetCurrentSession(); "
                    "if (-not $s) { $all = $mgr.GetSessions(); if ($all -and $all.Count -gt 0) { $s = $all[0] } }; "
                    "if ($s) { "
                    "$mp = Await ($s.TryGetMediaPropertiesAsync()) "
                    "([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]); "
                    "$b64 = ''; "
                    "if ($mp -and $mp.Thumbnail) { "
                    "$st = Await ($mp.Thumbnail.OpenReadAsync()) "
                    "([Windows.Storage.Streams.IRandomAccessStreamWithContentType]); "
                    "$asStream = ([System.IO.WindowsRuntimeStreamExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsStreamForRead' -and $_.GetParameters().Count -eq 1 })[0]; "
                    "$net = $asStream.Invoke($null, @($st)); "
                    "$ms = New-Object System.IO.MemoryStream; $net.CopyTo($ms); "
                    "$b64 = [Convert]::ToBase64String($ms.ToArray()) "
                    "}; "
                    "$obj = @{ title = [string]$mp.Title; artist = [string]$mp.Artist; app = [string]$s.SourceAppUserModelId; thumb = $b64 }; "
                    "Write-Output ($obj | ConvertTo-Json -Compress) "
                    "}"
                )
                enc = _b64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                out = (res.stdout or "").strip()
                if out.startswith("{"):
                    data = json.loads(out)
                    title = str(data.get("title") or "").strip()
                    artist = str(data.get("artist") or "").strip()
                    app = str(data.get("app") or "").strip()
                    track = f"{artist} - {title}" if (artist and title and artist.lower() not in title.lower()) else (title or artist)
                    app_l = app.lower()
                    if "spotify" in app_l:
                        src = "Spotify"
                    elif "apple" in app_l or "itunes" in app_l:
                        src = "Apple Music"
                    elif "chrome" in app_l:
                        src = "Chrome"
                    elif "edge" in app_l:
                        src = "Edge"
                    elif "brave" in app_l:
                        src = "Brave"
                    elif "firefox" in app_l:
                        src = "Firefox"
                    else:
                        src = app.split("!")[0].split(".")[-1] if app else "Media"
                    if track:
                        self._gsmtc_meta = {"track": track, "source": src}
                    thumb_b64 = str(data.get("thumb") or "").strip()
                    if len(thumb_b64) > 200 and (track != self._cover_track or not self._cover_png):
                        raw = _b64.b64decode(thumb_b64)
                        png_b, pal = self._build_squircle_png_and_palette(raw)
                        if track:
                            self._cover_cache[track] = (png_b, pal)
                            self._cover_track = track
                        self._cover_png = png_b
                        self._cover_palette = pal
                        self._cover_seq += 1
            except Exception:
                pass
            finally:
                self._gsmtc_meta_inflight = False

        threading.Thread(target=_worker, name="jarvis-gsmtc-meta", daemon=True).start()

    @staticmethod
    def _fetch_gsmtc_thumbnail_bytes() -> bytes:
        """Read exact lossless album cover directly from Windows GSMTC (Spotify/Apple Music/Chrome)."""
        if os.name != "nt":
            return b""
        try:
            import base64 as _b64

            ps_script = (
                "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
                "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
                "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
                "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
                "function Await($t, $r) { $m = $asTaskGeneric.MakeGenericMethod($r); $nt = $m.Invoke($null, @($t)); "
                "$nt.Wait(-1) | Out-Null; $nt.Result }; "
                "[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null; "
                "[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties,Windows.Media.Control,ContentType=WindowsRuntime] | Out-Null; "
                "[Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime] | Out-Null; "
                "$mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) "
                "([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]); "
                "$s = $mgr.GetCurrentSession(); "
                "if (-not $s) { $all = $mgr.GetSessions(); if ($all -and $all.Count -gt 0) { $s = $all[0] } }; "
                "if ($s) { "
                "$mp = Await ($s.TryGetMediaPropertiesAsync()) "
                "([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]); "
                "if ($mp -and $mp.Thumbnail) { "
                "$st = Await ($mp.Thumbnail.OpenReadAsync()) "
                "([Windows.Storage.Streams.IRandomAccessStreamWithContentType]); "
                "$asStream = ([System.IO.WindowsRuntimeStreamExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsStreamForRead' -and $_.GetParameters().Count -eq 1 })[0]; "
                "$net = $asStream.Invoke($null, @($st)); "
                "$ms = New-Object System.IO.MemoryStream; $net.CopyTo($ms); "
                "Write-Output ([Convert]::ToBase64String($ms.ToArray())) "
                "} }"
            )
            enc = _b64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
            res = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
                capture_output=True,
                text=True,
                timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            b64_out = (res.stdout or "").strip()
            if len(b64_out) > 200:
                return _b64.b64decode(b64_out)
        except Exception:
            pass
        return b""

    @staticmethod
    def _build_squircle_png_and_palette(raw_bytes: bytes) -> tuple[bytes, list[list[int]]]:
        """Crop to centered square, Lanczos-resize to 168x168, apply continuous superellipse squircle mask, and extract 3 vibrant colors."""
        import io
        from PIL import Image, ImageEnhance, ImageFilter

        palette: list[list[int]] = [[56, 189, 248], [168, 85, 247], [52, 211, 153]]
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
        # Extract vibrant 3-color palette
        try:
            rgb = img.convert("RGB").resize((24, 24)).filter(ImageFilter.GaussianBlur(radius=3))
            rgb = ImageEnhance.Color(rgb).enhance(1.65)
            rgb = ImageEnhance.Brightness(rgb).enhance(1.18)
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

        # Center-crop square and supersample-resize
        w, h = img.size
        side = min(w, h)
        left = (w - side) // 2
        top = (h - side) // 2
        sq = img.crop((left, top, left + side, top + side)).resize((168, 168), Image.Resampling.LANCZOS)

        # Continuous-curvature iOS superellipse squircle mask (|x|^4.6 + |y|^4.6 <= 1) with 2x AA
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
                    a = int(max(0.0, min(1.0, (1.03 - d) / 0.09)) * 255.0)
                    mpix[x, y] = a
        sq.putalpha(mask)
        buf = io.BytesIO()
        sq.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), palette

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
            import re as _re
            from urllib.parse import quote
            import httpx

            raw = b""
            try:
                raw = self._fetch_gsmtc_thumbnail_bytes()
                if not raw:
                    q = _re.sub(r"\([^)]*\)|\[[^\]]*\]", "", clean).replace(" - ", " ").strip()
                    with httpx.Client(timeout=4.0) as client:
                        r_dz = client.get(f"https://api.deezer.com/search?q={quote(q)}&limit=1")
                        if r_dz.status_code == 200:
                            dz = (r_dz.json() or {}).get("data") or []
                            if dz:
                                alb = dz[0].get("album") or {}
                                url = str(alb.get("cover_big") or alb.get("cover_medium") or alb.get("cover") or "")
                                if url:
                                    ar = client.get(url)
                                    if ar.status_code == 200:
                                        raw = ar.content
                        if not raw:
                            r_it = client.get(f"https://itunes.apple.com/search?term={quote(q)}&media=music&limit=1")
                            if r_it.status_code == 200:
                                res = (r_it.json() or {}).get("results") or []
                                if res:
                                    url = str(res[0].get("artworkUrl100") or "").replace("100x100bb", "600x600bb")
                                    if url:
                                        ar = client.get(url)
                                        if ar.status_code == 200:
                                            raw = ar.content
                if raw:
                    png_b, pal = self._build_squircle_png_and_palette(raw)
                    if len(self._cover_cache) >= 24:
                        self._cover_cache.pop(next(iter(self._cover_cache)))
                    self._cover_cache[clean] = (png_b, pal)
                    self._cover_track = clean
                    self._cover_png = png_b
                    self._cover_palette = pal
                    self._cover_seq += 1
            except Exception:
                pass
            finally:
                self._cover_inflight.discard(clean)

        threading.Thread(target=_worker, name="jarvis-cover-art", daemon=True).start()

    def _current_model_label(self) -> str:
        cur = (config.LLM_MODEL or "").strip()
        for mid, lbl in _MODEL_CYCLE:
            if mid.lower() == cur.lower():
                return lbl
        return cur or "JARVIS Qwen 7B (Custom)"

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

    def _query_now_playing_fast(self) -> dict[str, Any]:
        """Fast Win32 EnumWindows check for Spotify / Apple Music / Browser media (zero PowerShell spawn)."""
        now = time.time()
        if now - self._media_ts < 1.2:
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
            browser_items: list[tuple[str, str]] = []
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
                        or " - youtube" in t_low
                        or "soundcloud" in t_low
                        or "apple music" in t_low
                    ):
                        if "apple music" in t_low:
                            lbl = "Apple Music"
                        elif "youtube music" in t_low:
                            lbl = "YouTube Music"
                        elif "soundcloud" in t_low:
                            lbl = "SoundCloud"
                        else:
                            lbl = "YouTube"
                        cleaned = (
                            title.replace(" - YouTube Music", "")
                            .replace(" - YouTube", "")
                            .replace(" - Apple Music", "")
                            .replace(" - SoundCloud", "")
                            .replace(" - Google Chrome", "")
                            .replace(" - Microsoft Edge", "")
                            .strip()
                        )
                        browser_items.append((cleaned, lbl))
                return True

            user32.EnumWindows(WNDENUMPROC(_cb), 0)

            for st in spotify_titles:
                if st != "PAUSED":
                    self._media_cache = {"playing": True, "track": st, "source": "Spotify"}
                    return self._media_cache
            if apple_titles:
                self._media_cache = {"playing": True, "track": apple_titles[0], "source": "Apple Music"}
                return self._media_cache
            if browser_items:
                bt, bl = browser_items[0]
                self._media_cache = {"playing": True, "track": bt, "source": bl}
                return self._media_cache
            self._media_cache = {"playing": False, "track": "", "source": ""}
        except Exception:
            pass
        return self._media_cache

    def build_state_payload(self) -> dict[str, Any]:
        self._timeline.trigger_poll_async(force=False)
        pos_s, dur_s, tl_playing = self._timeline.current_position()
        media = self._query_now_playing_fast()
        playing = bool(media.get("playing")) or bool(tl_playing)
        track = str(media.get("track") or "")
        source = str(media.get("source") or "")
        if playing:
            if not track or not self._cover_png:
                self._poll_gsmtc_meta_async()
            if not track and self._gsmtc_meta.get("track"):
                track = self._gsmtc_meta["track"]
                source = source or self._gsmtc_meta.get("source", "")

        # Synced lyrics for active track
        lyr_hdr, lyr_cur, lyr_nxt = "", "", ""
        if playing and track:
            self._ensure_cover_async(track)
            if " - " in track:
                art, song = (x.strip() for x in track.split(" - ", 1))
            else:
                art, song = "", track
            _st, cur_ln, nxt_ln, _prog = self._lyrics.get_lines_at(art, song, pos_s, duration_sec=dur_s)
            lyr_hdr = f"{song} · {art}" if art else song
            lyr_cur = cur_ln or ""
            lyr_nxt = nxt_ln or ""

        w = self._weather.get_weather()
        self._weather.trigger_refresh_async()
        return {
            "media": {
                "playing": playing,
                "track": track,
                "source": source,
                "pos_sec": round(float(pos_s), 2),
                "dur_sec": round(float(dur_s), 2),
                "palette": self._cover_palette,
                "cover_seq": self._cover_seq,
            },
            "weather": {
                "ok": bool(w.get("ok")),
                "condition": str(w.get("condition") or "clear_day"),
                "label": str(w.get("label") or ""),
            },
            "event_label": "",
            "model_label": self._current_model_label(),
            "lyrics": {
                "header": lyr_hdr,
                "active_line": lyr_cur,
                "next_line": lyr_nxt,
            },
            "toast_title": self._toast_title,
            "toast_body": self._toast_body,
            "toast_seq": self._toast_seq,
        }

    async def run_chat_async(self, query: str, *, with_screen: bool = False) -> str:
        from brain.agent import respond as brain_respond

        media_bytes: bytes | None = None
        mime_type: str | None = None
        if with_screen:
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
        return str(await brain_respond(ctx, query, media_bytes=media_bytes, mime_type=mime_type) or "")

    def run_chat_sync(self, query: str, *, with_screen: bool = False) -> str:
        coro = self.run_chat_async(query, with_screen=with_screen)
        if self._loop and self._loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
            return str(fut.result(timeout=90.0) or "")
        return str(asyncio.run(coro) or "")

    def notify(self, title: str, body: str, _source: str = "JARVIS") -> None:
        self._toast_title = title
        self._toast_body = body
        self._toast_seq += 1

    def start(self) -> bool:
        runtime = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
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
                elif self.path.startswith("/cover.png"):
                    png_b = runtime._cover_png
                    if png_b:
                        self.send_response(200)
                        self.send_header("Content-Type", "image/png")
                        self.send_header("Content-Length", str(len(png_b)))
                        self.end_headers()
                        self.wfile.write(png_b)
                    else:
                        self.send_response(204)
                        self.end_headers()
                else:
                    self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                if self.path == "/chat":
                    data = self._read_json()
                    q = str(data.get("query") or "").strip()
                    try:
                        reply = runtime.run_chat_sync(q, with_screen=False)
                        self._send_json(200, {"reply": reply})
                    except Exception as exc:
                        self._send_json(500, {"reply": f"Error: {exc}"})
                elif self.path == "/screen-ask":
                    try:
                        reply = runtime.run_chat_sync("Briefly describe what is on my screen right now, Sir.", with_screen=True)
                        self._send_json(200, {"reply": reply})
                    except Exception as exc:
                        self._send_json(500, {"reply": f"Error: {exc}"})
                elif self.path == "/model-cycle":
                    lbl = runtime._cycle_model()
                    self._send_json(200, {"model_label": lbl})
                elif self.path == "/seek":
                    data = self._read_json()
                    try:
                        runtime._timeline.seek_async(float(data.get("seconds", 0.0)))
                    except Exception:
                        pass
                    self._send_json(200, {"ok": True})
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
        return True

    def _rust_exe_path(self) -> Path:
        return Path(__file__).resolve().parent.parent / "native" / "target" / "release" / "jarvis-notch.exe"

    def _spawn_rust_exe(self, *, kill_stale: bool = False) -> None:
        exe = self._rust_exe_path()
        if not exe.is_file():
            return
        if kill_stale:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/IM", "jarvis-notch.exe"],
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                pass
        try:
            self._exe_mtime = exe.stat().st_mtime
            self._proc = subprocess.Popen(
                [str(exe)],
                cwd=str(Path(__file__).resolve().parent.parent),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            log.info("Launched native Rust jarvis-notch.exe (pid=%s)", self._proc.pid)
        except Exception as exc:
            log.warning("Failed to launch jarvis-notch.exe: %s", exc)

    def _watchdog_loop(self) -> None:
        """Auto-respawn jarvis-notch.exe if it exits or gets rebuilt by `cargo build --release`."""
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
                    self._spawn_rust_exe(kill_stale=False)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()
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
