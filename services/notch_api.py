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
        now = time.time()
        if now - self._media_ts < 2.0:
            return self._media_cache
        self._media_ts = now
        try:
            from tools.spotify import spotify_now_playing_sync

            info = spotify_now_playing_sync()
            if info and info.get("playing"):
                self._media_cache = {
                    "playing": True,
                    "track": str(info.get("track") or ""),
                    "source": str(info.get("source") or "Spotify"),
                }
            else:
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

        # Synced lyrics for active track
        lyr_hdr, lyr_cur, lyr_nxt = "", "", ""
        if playing and track:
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
                "source": str(media.get("source") or ""),
                "pos_sec": round(float(pos_s), 2),
                "dur_sec": round(float(dur_s), 2),
                "palette": [[56, 189, 248], [168, 85, 247], [52, 211, 153]],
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

        # Launch native Rust jarvis-notch.exe
        if os.name == "nt":
            exe = Path(__file__).resolve().parent.parent / "native" / "target" / "release" / "jarvis-notch.exe"
            if exe.is_file():
                try:
                    # Stop any stale instance first
                    subprocess.run(
                        ["taskkill", "/F", "/IM", "jarvis-notch.exe"],
                        capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                except Exception:
                    pass
                try:
                    self._proc = subprocess.Popen(
                        [str(exe)],
                        cwd=str(Path(__file__).resolve().parent.parent),
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    log.info("Launched native Rust jarvis-notch.exe (pid=%s)", self._proc.pid)
                except Exception as exc:
                    log.warning("Failed to launch jarvis-notch.exe: %s", exc)
        return True

    def stop(self) -> None:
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
