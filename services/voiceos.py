"""Native VoiceOS Engine for J.A.R.V.I.S:
- Global Hold-to-Dictate (Right Alt / Ctrl+Shift+D) with AI filler-word & punctuation polish
- Context-Aware In-Place Rewrite (highlight text in any Windows app -> speak instruction -> replaces in-place)
- Visual Screen-Context Detection for Voice-to-Action Agent Mode
- Zero-dependency Win32 SendInput text injection (works in VS Code, Chrome, Discord, Slack, Terminal, etc.)
"""

from __future__ import annotations

import asyncio
import base64
import ctypes
import io
import json
import logging
import math
import os
import queue
import re
import struct
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("jarvis.voiceos")

_FILLER_RE = re.compile(
    r"\b(um+|uh+|er+|ah+|hmm+|like|you know|i mean|sort of|kind of|actually|wait no|scratch that)\b",
    re.IGNORECASE,
)

_SCREEN_CONTEXT_RE = re.compile(
    r"\b("
    r"on my screen|on the screen|my screen|this screen|looking at|what is this|what's this|"
    r"explain this|summarize this|reply to this|respond to this|fix this|debug this|"
    r"read this|check this|this error|this bug|this code|this page|this email|this message|"
    r"this window|this tab|this image|this chart|this file|right here"
    r")\b",
    re.IGNORECASE,
)

_LOCAL_WHISPER_MODEL: Any = None
_LOCAL_WHISPER_LOCK = threading.Lock()


def needs_screen_context(transcript: str) -> bool:
    """Return True when a spoken Voice-to-Action command references what is currently on screen."""
    return bool(_SCREEN_CONTEXT_RE.search(transcript or ""))


# ---------------------------------------------------------------------------
# Zero-Dependency Windows Mic Recorder (sounddevice if installed -> Win32 winmm MCI)
# ---------------------------------------------------------------------------
class NativeMicRecorder:
    """Thread-safe 16kHz mono 16-bit WAV microphone recorder with zero external dependencies on Windows."""

    def __init__(self, alias: str = "jarvis_mic") -> None:
        self._alias = re.sub(r"[^a-zA-Z0-9_]", "_", alias)
        self._lock = threading.Lock()
        self._recording = False
        self._started_at = 0.0
        # sounddevice backend
        self._sd_stream: Any = None
        self._sd_frames: list[bytes] = []
        # Win32 winmm MCI backend (thread-affine worker)
        self._mci_cmd_q: queue.Queue[tuple[str, queue.Queue[Any]]] | None = None
        self._mci_thread: threading.Thread | None = None

    def _ensure_mci_worker(self) -> queue.Queue[tuple[str, queue.Queue[Any]]]:
        if self._mci_cmd_q is not None and self._mci_thread is not None and self._mci_thread.is_alive():
            return self._mci_cmd_q
        cmd_q: queue.Queue[tuple[str, queue.Queue[Any]]] = queue.Queue()
        alias = self._alias

        def _worker() -> None:
            winmm = ctypes.windll.winmm

            def _mci(cmd: str) -> None:
                err = winmm.mciSendStringW(cmd, None, 0, None)
                if err != 0:
                    buf = ctypes.create_unicode_buffer(256)
                    winmm.mciGetErrorStringW(err, buf, 256)
                    raise RuntimeError(f"MCI {err}: {buf.value}")

            is_open = False
            while True:
                action, reply_q = cmd_q.get()
                try:
                    if action == "start":
                        if is_open:
                            try:
                                _mci(f"close {alias}")
                            except Exception:
                                pass
                            is_open = False
                        _mci(f"open new type waveaudio alias {alias}")
                        is_open = True
                        try:
                            _mci(
                                f"set {alias} time format ms bitspersample 16 "
                                f"channels 1 samplespersec 16000 alignment 2 bytespersec 32000"
                            )
                        except Exception:
                            pass
                        _mci(f"record {alias}")
                        reply_q.put((True, None))
                    elif action == "stop":
                        if not is_open:
                            reply_q.put((True, b""))
                            continue
                        tmp_path = os.path.join(
                            tempfile.gettempdir(), f"{alias}_{time.monotonic_ns()}.wav"
                        )
                        try:
                            _mci(f"stop {alias}")
                            _mci(f'save {alias} "{tmp_path}"')
                            _mci(f"close {alias}")
                            is_open = False
                            raw = b""
                            if os.path.isfile(tmp_path):
                                with open(tmp_path, "rb") as fh:
                                    raw = fh.read()
                            reply_q.put((True, raw))
                        finally:
                            if os.path.exists(tmp_path):
                                try:
                                    os.unlink(tmp_path)
                                except Exception:
                                    pass
                    elif action == "cancel":
                        if is_open:
                            try:
                                _mci(f"stop {alias}")
                            except Exception:
                                pass
                            try:
                                _mci(f"close {alias}")
                            except Exception:
                                pass
                            is_open = False
                        reply_q.put((True, b""))
                except Exception as exc:
                    if is_open:
                        try:
                            _mci(f"close {alias}")
                        except Exception:
                            pass
                        is_open = False
                    reply_q.put((False, exc))

        t = threading.Thread(target=_worker, name=f"jarvis-mci-{alias}", daemon=True)
        t.start()
        self._mci_cmd_q = cmd_q
        self._mci_thread = t
        return cmd_q

    def start(self) -> None:
        with self._lock:
            if self._recording:
                return
            self._started_at = time.monotonic()
            try:
                import sounddevice as sd

                self._sd_frames = []

                def _cb(indata: Any, _frames: int, _t: Any, _status: Any) -> None:
                    if self._recording:
                        self._sd_frames.append(bytes(indata))

                stream = sd.RawInputStream(samplerate=16000, channels=1, dtype="int16", callback=_cb)
                self._recording = True
                self._sd_stream = stream
                stream.start()
                return
            except ImportError:
                pass

            if os.name != "nt":
                raise RuntimeError("No microphone backend available (install sounddevice).")
            q = self._ensure_mci_worker()
            rq: queue.Queue[Any] = queue.Queue()
            q.put(("start", rq))
            ok, payload = rq.get(timeout=5.0)
            if not ok:
                raise payload
            self._recording = True

    def stop(self) -> tuple[bytes, float]:
        """Stop recording and return (wav_bytes, duration_seconds)."""
        with self._lock:
            if not self._recording:
                return b"", 0.0
            self._recording = False
            dur = max(0.0, time.monotonic() - self._started_at)
            if self._sd_stream is not None:
                try:
                    self._sd_stream.stop()
                    self._sd_stream.close()
                except Exception:
                    pass
                self._sd_stream = None
                pcm = b"".join(self._sd_frames)
                self._sd_frames = []
                if not pcm:
                    return b"", dur
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(16000)
                    wf.writeframes(pcm)
                return buf.getvalue(), dur

            if self._mci_cmd_q is not None:
                rq: queue.Queue[Any] = queue.Queue()
                self._mci_cmd_q.put(("stop", rq))
                ok, payload = rq.get(timeout=5.0)
                if not ok:
                    raise payload
                return (payload or b""), dur
            return b"", dur

    def cancel(self) -> None:
        with self._lock:
            self._recording = False
            if self._sd_stream is not None:
                try:
                    self._sd_stream.stop()
                    self._sd_stream.close()
                except Exception:
                    pass
                self._sd_stream = None
                self._sd_frames = []
            elif self._mci_cmd_q is not None:
                try:
                    rq: queue.Queue[Any] = queue.Queue()
                    self._mci_cmd_q.put(("cancel", rq))
                    rq.get(timeout=2.0)
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# Pure Win32 SendInput Keyboard Injection (Zero pyautogui dependency)
# ---------------------------------------------------------------------------
def _send_key_combo(ctrl: bool = False, vk: int = 0) -> None:
    if os.name != "nt" or not vk:
        return

    PUL = ctypes.POINTER(ctypes.c_ulong)

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", PUL),
        ]

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", PUL),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_ushort),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_ulong), ("ii", _INPUT_UNION)]

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_RMENU = 0xA5
    VK_LMENU = 0xA4
    VK_SHIFT = 0x10

    def _ev(code: int, up: bool = False) -> _INPUT:
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ii.ki = _KEYBDINPUT(code, 0, KEYEVENTF_KEYUP if up else 0, 0, None)
        return inp

    events: list[_INPUT] = [
        # Ensure Alt/Shift aren't still logically held from the dictation hotkey
        _ev(VK_RMENU, up=True),
        _ev(VK_LMENU, up=True),
        _ev(VK_MENU, up=True),
        _ev(VK_SHIFT, up=True),
    ]
    if ctrl:
        events.append(_ev(VK_CONTROL, up=False))
    events.append(_ev(vk, up=False))
    events.append(_ev(vk, up=True))
    if ctrl:
        events.append(_ev(VK_CONTROL, up=True))

    arr = (_INPUT * len(events))(*events)
    ctypes.windll.user32.SendInput(len(events), ctypes.byref(arr), ctypes.sizeof(_INPUT))


def _clip_get() -> str:
    try:
        import pyperclip

        return str(pyperclip.paste() or "")
    except Exception:
        return ""


def _clip_set(text: str) -> bool:
    try:
        import pyperclip

        pyperclip.copy(text)
        return True
    except Exception:
        return False


def capture_selected_text() -> str:
    """Silently probe if the user currently has text highlighted in their active Windows app."""
    if os.name != "nt":
        return ""
    prev = _clip_get()
    sentinel = f"__JARVIS_VOICEOS_SEL_{time.monotonic_ns()}__"
    if not _clip_set(sentinel):
        return ""
    try:
        _send_key_combo(ctrl=True, vk=0x43)  # Ctrl+C
        for _ in range(6):
            time.sleep(0.018)
            cur = _clip_get()
            if cur and cur != sentinel:
                selected = cur
                _clip_set(prev)
                return selected if len(selected) <= 12000 else selected[:12000]
        _clip_set(prev)
        return ""
    except Exception:
        _clip_set(prev)
        return ""


def inject_text_at_cursor(text: str) -> bool:
    """Paste polished text directly into the currently focused Windows app & restore previous clipboard."""
    clean = (text or "").strip()
    if not clean or os.name != "nt":
        return False
    prev = _clip_get()
    if not _clip_set(clean):
        return False
    try:
        time.sleep(0.03)
        _send_key_combo(ctrl=True, vk=0x56)  # Ctrl+V

        def _restore() -> None:
            time.sleep(0.45)
            try:
                if _clip_get() == clean:
                    _clip_set(prev)
            except Exception:
                pass

        threading.Thread(target=_restore, name="jarvis-voiceos-clip-restore", daemon=True).start()
        return True
    except Exception:
        log.warning("VoiceOS text injection failed", exc_info=True)
        return False


# ---------------------------------------------------------------------------
# Fast Speech-to-Text (Groq Whisper -> Local faster-whisper -> Gemini)
# ---------------------------------------------------------------------------
def _transcribe_local_whisper_sync(wav_bytes: bytes) -> str:
    global _LOCAL_WHISPER_MODEL
    with _LOCAL_WHISPER_LOCK:
        if _LOCAL_WHISPER_MODEL is None:
            from faster_whisper import WhisperModel

            _LOCAL_WHISPER_MODEL = WhisperModel("base.en", device="cpu", compute_type="int8")
        model = _LOCAL_WHISPER_MODEL

    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav_bytes)
            tmp_path = tf.name
        segments, _info = model.transcribe(tmp_path, beam_size=1, vad_filter=True)
        return " ".join((seg.text or "").strip() for seg in segments).strip()
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _transcribe_windows_sapi_sync(wav_bytes: bytes) -> str:
    """100% free, zero-API-key, offline Windows SAPI speech-to-text with command + dictation grammars."""
    if os.name != "nt" or not wav_bytes:
        return ""
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav_bytes)
            tmp_path = tf.name

        # Build concise command phrase list including top installed apps for high offline accuracy
        base_cmds = [
            "pause music", "pause", "resume", "play music", "next track", "next song", "skip",
            "previous track", "previous song", "mute", "unmute", "volume up", "volume down",
            "louder", "quieter", "brightness up", "brightness down", "brighter", "dimmer",
            "take a screenshot", "screenshot", "lock my pc", "lock computer", "stop timer",
            "cancel timer", "open dashboard", "open notch", "close notch", "open lyrics",
            "open chat", "open voice", "set a timer for 1 minute", "set a timer for 2 minutes",
            "set a timer for 5 minutes", "set a timer for 10 minutes", "set a timer for 15 minutes",
            "set a timer for 25 minutes", "set a timer for 30 minutes",
        ]
        app_names = [
            "spotify", "chrome", "discord", "whatsapp", "notepad", "calculator", "settings",
            "terminal", "explorer", "downloads", "desktop", "youtube", "github", "gmail",
            "chatgpt", "vs code", "steam", "edge", "firefox", "brave", "task manager",
        ]
        for a in app_names:
            base_cmds.append(f"open {a}")
            base_cmds.append(f"close {a}")
            base_cmds.append(f"switch to {a}")
        choices_ps = ",".join("'" + c.replace("'", "''") + "'" for c in base_cmds)
        safe_wav = tmp_path.replace("'", "''")

        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$recs = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers(); "
            "if (-not $recs -or $recs.Count -eq 0) { exit 0 }; "
            "$eng = New-Object System.Speech.Recognition.SpeechRecognitionEngine($recs[0]); "
            "$gb = New-Object System.Speech.Recognition.GrammarBuilder; "
            "$gb.Culture = $recs[0].Culture; "
            f"$gb.Append((New-Object System.Speech.Recognition.Choices(@({choices_ps})))); "
            "$gCmd = New-Object System.Speech.Recognition.Grammar($gb); "
            "$gCmd.Priority = 100; "
            "$eng.LoadGrammar($gCmd); "
            "try { "
            "$gDict = New-Object System.Speech.Recognition.DictationGrammar; "
            "$gDict.Weight = 0.6; $eng.LoadGrammar($gDict) "
            "} catch {}; "
            f"$eng.SetInputToWaveFile('{safe_wav}'); "
            "$parts = @(); "
            "for ($i = 0; $i -lt 8; $i++) { "
            "  try { $r = $eng.Recognize(); if (-not $r) { break }; if ($r.Text) { $parts += $r.Text } } catch { break } "
            "}; "
            "$eng.Dispose(); "
            "Write-Output ($parts -join ' ')"
        )
        enc = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=12.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return (out or "").strip()
    except Exception:
        log.debug("Offline Windows SAPI STT failed", exc_info=True)
        return ""
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


async def transcribe_fast(wav_bytes: bytes) -> str:
    """Ultra-fast speech-to-text: Groq Whisper -> Gemini Audio -> local faster-whisper -> offline Windows SAPI."""
    from services import voice as voice_svc
    import config

    if config.GROQ_API_KEY:
        try:
            text = await voice_svc._transcribe_with_groq(wav_bytes, "dictate.wav")
            if text:
                return text
        except Exception as exc:
            log.debug("Groq dictation STT failed (%s), trying next backend", type(exc).__name__)

    if config.GEMINI_API_KEY:
        try:
            text = await voice_svc._transcribe_with_gemini(wav_bytes, "audio/wav")
            if text:
                return text
        except Exception as exc:
            log.debug("Gemini dictation STT failed (%s), trying local STT", type(exc).__name__)

    try:
        text = await asyncio.to_thread(_transcribe_local_whisper_sync, wav_bytes)
        if text:
            return text
    except Exception as exc:
        log.debug("Local faster-whisper unavailable (%s), using Windows offline SAPI", type(exc).__name__)

    return await asyncio.to_thread(_transcribe_windows_sapi_sync, wav_bytes)


# ---------------------------------------------------------------------------
# AI Dictation Polish & In-Place Selected-Text Rewrite
# ---------------------------------------------------------------------------
async def _quick_llm_transform(system_prompt: str, user_content: str) -> str:
    from brain import gemini

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    res = await asyncio.wait_for(
        gemini.chat(messages, use_tools=False, thinking_budget=0),
        timeout=12.0,
    )
    out = (getattr(res, "text", None) or "").strip()
    # Strip accidental wrapping quotes or markdown fences from smaller local models
    if len(out) >= 2 and out[0] == out[-1] and out[0] in ('"', "'"):
        out = out[1:-1].strip()
    if out.startswith("```") and out.endswith("```"):
        lines = out.splitlines()
        if len(lines) >= 3:
            out = "\n".join(lines[1:-1]).strip()
    return out


_STATE_LOCK = threading.Lock()
_DEFAULT_SETTINGS: dict[str, Any] = {
    "polish_style": "light",  # raw | light | pro | code
    "duck_audio": True,
    "screen_ctx": "auto",  # auto | on | off
    "speak_reply": True,
    "wake_word": True,  # Always-on offline "Hey JARVIS" hands-free commands
    "live_notifs": True,  # Mirror Windows app notifications (Discord, WhatsApp, Mail...) into Notch
}


def _state_file() -> Path:
    p = Path(__file__).resolve().parent.parent / ".cache" / "voiceos_state.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_voiceos_state() -> dict[str, Any]:
    with _STATE_LOCK:
        p = _state_file()
        data: dict[str, Any] = {}
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        settings = dict(_DEFAULT_SETTINGS)
        if isinstance(data.get("settings"), dict):
            for k in _DEFAULT_SETTINGS:
                if k in data["settings"]:
                    settings[k] = data["settings"][k]
        history = data.get("history") if isinstance(data.get("history"), list) else []
        return {"settings": settings, "history": history[:30]}


def _save_voiceos_state(state: dict[str, Any]) -> None:
    try:
        _state_file().write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def update_voiceos_settings(**kwargs: Any) -> dict[str, Any]:
    st = load_voiceos_state()
    with _STATE_LOCK:
        for k, v in kwargs.items():
            if k == "polish_style" and v in ("raw", "light", "pro", "code"):
                st["settings"][k] = v
            elif k == "screen_ctx" and v in ("auto", "on", "off"):
                st["settings"][k] = v
            elif k in ("duck_audio", "speak_reply", "wake_word", "live_notifs"):
                st["settings"][k] = bool(v)
        _save_voiceos_state(st)
        return dict(st["settings"])


def append_voiceos_history(text: str, *, mode: str = "dictate", style: str = "light") -> dict[str, Any] | None:
    clean = (text or "").strip()
    if not clean:
        return None
    st = load_voiceos_state()
    entry = {
        "id": int(time.time() * 1000),
        "ts": time.strftime("%I:%M %p").lstrip("0"),
        "mode": mode,
        "style": style,
        "text": clean[:2000],
    }
    with _STATE_LOCK:
        hist = [h for h in st["history"] if h.get("text") != clean]
        hist.insert(0, entry)
        st["history"] = hist[:30]
        _save_voiceos_state(st)
    return entry


def clear_voiceos_history() -> None:
    st = load_voiceos_state()
    with _STATE_LOCK:
        st["history"] = []
        _save_voiceos_state(st)


def get_last_transcript() -> str:
    st = load_voiceos_state()
    hist = st.get("history") or []
    return str(hist[0].get("text") or "") if hist else ""


async def polish_dictation(raw_text: str, *, style: str = "light") -> str:
    """Clean dictated speech according to VoiceOS polish style: raw | light | pro | code."""
    text = (raw_text or "").strip()
    if not text or style == "raw":
        return text
    words = text.split()
    # Fast-path tiny clean phrases in light mode with zero latency
    if style == "light" and len(words) <= 3 and not _FILLER_RE.search(text):
        return text

    prompts = {
        "light": (
            "You are VoiceOS Dictation Cleaner (Light style). Rewrite dictated speech into crisp, ready-to-paste text.\n"
            "Rules:\n"
            "- Remove filler words (um, uh, like, you know), false starts, and stutters.\n"
            "- Apply self-corrections (e.g. 'at 3, actually 4' -> 'at 4').\n"
            "- Fix grammar, capitalization, and natural punctuation.\n"
            "- Preserve the user's exact casual tone and words.\n"
            "- Output ONLY the cleaned text. No quotes, no preamble."
        ),
        "pro": (
            "You are VoiceOS Dictation Polisher (Pro style). Turn dictated speech into crisp, polished, well-structured writing.\n"
            "Rules:\n"
            "- Remove all filler words, ramblings, and false starts; apply self-corrections.\n"
            "- Make sentences clear, concise, and professional (ideal for Slack, email, or docs).\n"
            "- Output ONLY the polished text. No quotes, no preamble."
        ),
        "code": (
            "You are VoiceOS Developer Dictation (Code style). Clean technical/coding speech for IDE prompts, comments, or terminal input.\n"
            "Rules:\n"
            "- Preserve exact code identifiers, snake_case, camelCase, file paths, flags, and technical terms.\n"
            "- Strip filler words and self-corrections; keep phrasing terse and developer-native.\n"
            "- Output ONLY the final text. No quotes, no markdown fences, no preamble."
        ),
    }
    prompt = prompts.get(style, prompts["light"])
    try:
        cleaned = await _quick_llm_transform(prompt, text)
        return cleaned or text
    except Exception:
        log.debug("Dictation LLM polish failed, using raw transcript", exc_info=True)
        return text


async def rewrite_selected_text(selected_text: str, spoken_instruction: str) -> str:
    """Transform highlighted text in-place according to the user's spoken instruction."""
    sel = (selected_text or "").strip()
    instr = (spoken_instruction or "").strip()
    if not sel or not instr:
        return sel or instr

    prompt = (
        "You are VoiceOS In-Place Editor. Apply the user's spoken instruction to the selected text.\n"
        "Rules:\n"
        "- Output ONLY the final replacement text ready to paste directly over the selection.\n"
        "- No explanations, no preamble, no surrounding quotes or markdown code fences unless the text itself is code."
    )
    payload = f"Instruction: {instr}\n\nSelected text:\n{sel}"
    try:
        rewritten = await _quick_llm_transform(prompt, payload)
        return rewritten or sel
    except Exception:
        log.warning("VoiceOS rewrite failed, falling back to dictation", exc_info=True)
        return await polish_dictation(instr)


# ---------------------------------------------------------------------------
# Hands-Free "Hey JARVIS" Offline Wake-Word Listener (Windows SAPI 8.0)
# ---------------------------------------------------------------------------
_WAKE_PREFIX_RE = re.compile(r"^\s*(?:hey|ok|okay|yo|hi)?\s*j\.?a\.?r\.?v\.?i\.?s\.?[\s,:\-]*", re.IGNORECASE)


def strip_wake_prefix(text: str) -> tuple[bool, str]:
    """Return (had_wake_prefix, remainder) for 'Hey JARVIS, ...' utterances."""
    raw = (text or "").strip()
    m = _WAKE_PREFIX_RE.match(raw)
    if not m:
        return False, raw
    return True, raw[m.end() :].strip()


class WakeWordListener:
    """Zero-cost, 100% offline Windows SAPI wake-word daemon ('Hey JARVIS' / 'OK JARVIS')."""

    def __init__(self, on_wake: Callable[[str], None]) -> None:
        self._on_wake = on_wake
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._proc: subprocess.Popen[str] | None = None
        self._thread: threading.Thread | None = None
        self._last_wake_ts = 0.0

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused.set()
        else:
            self._paused.clear()

    def start(self) -> None:
        if os.name != "nt":
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="jarvis-wake-word", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def _run(self) -> None:
        parent_pid = os.getpid()
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$recs = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers(); "
            "if (-not $recs -or $recs.Count -eq 0) { Write-Output 'NO_SAPI'; exit 1 }; "
            "$eng = New-Object System.Speech.Recognition.SpeechRecognitionEngine($recs[0]); "
            "$gb = New-Object System.Speech.Recognition.GrammarBuilder; "
            "$gb.Culture = $recs[0].Culture; "
            "$choices = New-Object System.Speech.Recognition.Choices(@('jarvis','hey jarvis','ok jarvis','okay jarvis')); "
            "$gb.Append($choices); "
            "$gWake = New-Object System.Speech.Recognition.Grammar($gb); "
            "$gWake.Name = 'wake'; "
            "$gWake.Priority = 127; "
            "$eng.LoadGrammar($gWake); "
            "try { "
            "$gDict = New-Object System.Speech.Recognition.DictationGrammar('grammar:dictation'); "
            "$gDict.Name = 'bg'; $gDict.Weight = 0.25; $eng.LoadGrammar($gDict) "
            "} catch {}; "
            "$eng.BabbleTimeout = [TimeSpan]::FromSeconds(0); "
            "$eng.InitialSilenceTimeout = [TimeSpan]::FromSeconds(0); "
            "$eng.EndSilenceTimeout = [TimeSpan]::FromMilliseconds(260); "
            "$eng.SetInputToDefaultAudioDevice(); "
            "Register-ObjectEvent -InputObject $eng -EventName SpeechRecognized -SourceIdentifier 'JarvisWake' | Out-Null; "
            "$eng.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple); "
            "Write-Output 'WAKE_READY'; [Console]::Out.Flush(); "
            f"$ppid = {parent_pid}; "
            "while ($true) { "
            "  $ev = Wait-Event -SourceIdentifier 'JarvisWake' -Timeout 2; "
            "  if ($ev) { "
            "    $res = $ev.SourceEventArgs.Result; "
            "    Remove-Event -EventIdentifier $ev.EventIdentifier -ErrorAction SilentlyContinue; "
            "    if ($res -and $res.Grammar -and $res.Grammar.Name -eq 'wake') { "
            "      $txt = $res.Text.ToLower(); "
            "      $minConf = if ($txt -eq 'jarvis') { 0.72 } else { 0.60 }; "
            "      if ($res.Confidence -ge $minConf) { "
            "        Write-Output ('WAKE|' + [math]::Round($res.Confidence, 2) + '|' + $res.Text); "
            "        [Console]::Out.Flush(); "
            "      } "
            "    } "
            "  } else { "
            "    if (-not (Get-Process -Id $ppid -ErrorAction SilentlyContinue)) { break } "
            "  } "
            "}"
        )
        enc = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
        while not self._stop.is_set():
            try:
                proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                self._proc = proc
                if proc.stdout is None:
                    break
                for line in proc.stdout:
                    if self._stop.is_set():
                        break
                    s = (line or "").strip()
                    if s == "NO_SAPI":
                        return
                    if s.startswith("WAKE|"):
                        now = time.monotonic()
                        if self._paused.is_set() or (now - self._last_wake_ts) < 2.4:
                            continue
                        self._last_wake_ts = now
                        parts = s.split("|", 2)
                        phrase = parts[2] if len(parts) >= 3 else "hey jarvis"
                        try:
                            self._on_wake(phrase)
                        except Exception:
                            log.debug("Wake callback error", exc_info=True)
                proc.wait(timeout=2)
            except Exception:
                log.debug("WakeWordListener loop error", exc_info=True)
            finally:
                if self._proc is not None:
                    try:
                        self._proc.terminate()
                    except Exception:
                        pass
                    self._proc = None
            if not self._stop.is_set():
                time.sleep(2.0)


# ---------------------------------------------------------------------------
# Pure Win32 Streaming VAD Recorder (Auto-Stops After You Finish Speaking)
# ---------------------------------------------------------------------------
def record_command_with_vad(
    *,
    max_seconds: float = 9.0,
    silence_seconds: float = 1.15,
    initial_wait: float = 4.2,
    stop_event: threading.Event | None = None,
) -> bytes:
    """Record 16kHz mono 16-bit WAV via Win32 winmm waveInOpen, auto-stopping on speech silence."""
    if os.name != "nt":
        return b""

    winmm = ctypes.windll.winmm
    WAVE_FORMAT_PCM = 1
    WAVE_MAPPER = 0xFFFFFFFF
    WHDR_DONE = 0x00000001

    class _WAVEFORMATEX(ctypes.Structure):
        _fields_ = [
            ("wFormatTag", ctypes.c_ushort),
            ("nChannels", ctypes.c_ushort),
            ("nSamplesPerSec", ctypes.c_uint),
            ("nAvgBytesPerSec", ctypes.c_uint),
            ("nBlockAlign", ctypes.c_ushort),
            ("wBitsPerSample", ctypes.c_ushort),
            ("cbSize", ctypes.c_ushort),
        ]

    class _WAVEHDR(ctypes.Structure):
        _fields_ = [
            ("lpData", ctypes.c_void_p),
            ("dwBufferLength", ctypes.c_uint),
            ("dwBytesRecorded", ctypes.c_uint),
            ("dwUser", ctypes.c_void_p),
            ("dwFlags", ctypes.c_uint),
            ("dwLoops", ctypes.c_uint),
            ("lpNext", ctypes.c_void_p),
            ("reserved", ctypes.c_void_p),
        ]

    fmt = _WAVEFORMATEX(WAVE_FORMAT_PCM, 1, 16000, 32000, 2, 16, 0)
    hwi = ctypes.c_void_p()
    if winmm.waveInOpen(ctypes.byref(hwi), WAVE_MAPPER, ctypes.byref(fmt), 0, 0, 0) != 0:
        return b""

    chunk_bytes = 3200  # 100ms at 16kHz int16 mono
    num_bufs = 4
    raw_bufs = [ctypes.create_string_buffer(chunk_bytes) for _ in range(num_bufs)]
    hdrs = [_WAVEHDR() for _ in range(num_bufs)]
    for i in range(num_bufs):
        hdrs[i].lpData = ctypes.addressof(raw_bufs[i])
        hdrs[i].dwBufferLength = chunk_bytes
        winmm.waveInPrepareHeader(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(_WAVEHDR))
        winmm.waveInAddBuffer(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(_WAVEHDR))

    pcm_chunks: list[bytes] = []
    started = time.monotonic()
    heard_speech = False
    last_voice_ts = started
    noise_floor = 260.0

    try:
        winmm.waveInStart(hwi)
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            now = time.monotonic()
            if (now - started) >= max_seconds:
                break
            progressed = False
            for i in range(num_bufs):
                if hdrs[i].dwFlags & WHDR_DONE:
                    n = hdrs[i].dwBytesRecorded
                    if n >= 2:
                        chunk = ctypes.string_at(hdrs[i].lpData, n)
                        pcm_chunks.append(chunk)
                        samples = struct.unpack(f"<{n // 2}h", chunk)
                        rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
                        if not heard_speech and (now - started) < 0.35:
                            noise_floor = max(180.0, min(900.0, noise_floor * 0.7 + rms * 0.3))
                        thresh = max(320.0, noise_floor * 2.15)
                        if rms >= thresh:
                            heard_speech = True
                            last_voice_ts = now
                    hdrs[i].dwBytesRecorded = 0
                    hdrs[i].dwFlags &= ~WHDR_DONE
                    winmm.waveInAddBuffer(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(_WAVEHDR))
                    progressed = True
            now = time.monotonic()
            if heard_speech and (now - last_voice_ts) >= silence_seconds:
                break
            if not heard_speech and (now - started) >= initial_wait:
                break
            if not progressed:
                time.sleep(0.02)
    finally:
        try:
            winmm.waveInStop(hwi)
            winmm.waveInReset(hwi)
            for i in range(num_bufs):
                winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdrs[i]), ctypes.sizeof(_WAVEHDR))
            winmm.waveInClose(hwi)
        except Exception:
            pass

    if not heard_speech or not pcm_chunks:
        return b""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"".join(pcm_chunks))
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Instant Apple-Style Confirmation Chimes (<2ms via Win32 winsound)
# ---------------------------------------------------------------------------
def _ensure_chime_wav(kind: str) -> Path:
    import math
    import struct

    chime_dir = Path(__file__).resolve().parent.parent / ".cache" / "chimes"
    chime_dir.mkdir(parents=True, exist_ok=True)
    path = chime_dir / f"jarvis_{kind}.wav"
    if path.is_file() and path.stat().st_size > 100:
        return path

    sr = 22050
    if kind == "wake":
        # Crisp warm two-tone rising chime (D5 -> A5, ~145ms total)
        tones = [(587.33, 0.0, 0.075, 0.22), (880.0, 0.055, 0.145, 0.20)]
        dur = 0.155
    else:
        # Subtle glass confirmation tick (C6, ~85ms)
        tones = [(1046.5, 0.0, 0.085, 0.17)]
        dur = 0.092

    n_samples = int(sr * dur)
    samples = bytearray()
    for i in range(n_samples):
        t = i / sr
        val = 0.0
        for freq, t0, t1, amp in tones:
            if t0 <= t <= t1:
                lt = t - t0
                span = t1 - t0
                env = min(1.0, lt / 0.006) * math.exp(-lt / (span * 0.42))
                val += amp * env * (0.82 * math.sin(2.0 * math.pi * freq * lt) + 0.18 * math.sin(4.0 * math.pi * freq * lt))
        s16 = max(-32767, min(32767, int(val * 32767.0)))
        samples.extend(struct.pack("<h", s16))

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(samples))
    return path


def play_chime(kind: str = "wake") -> None:
    """Play a crisp low-latency confirmation chime asynchronously (<2ms)."""
    if os.name != "nt":
        return
    try:
        import winsound

        p = _ensure_chime_wav(kind)
        winsound.PlaySound(str(p), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Auto-Indexed Local Windows App Launcher & Window Controller (<30ms, Zero LLM)
# ---------------------------------------------------------------------------
_APP_INDEX_LOCK = threading.Lock()
_APP_INDEX: dict[str, tuple[str, str]] = {}  # lower_name -> (display_name, launch_target)
_APP_INDEX_READY = False

_BUILTIN_SITES: dict[str, tuple[str, str]] = {
    "youtube": ("YouTube", "https://www.youtube.com"),
    "github": ("GitHub", "https://github.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "google": ("Google", "https://www.google.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "claude": ("Claude", "https://claude.ai"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "twitter": ("X", "https://x.com"),
    "x": ("X", "https://x.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "twitch": ("Twitch", "https://www.twitch.tv"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
    "notion": ("Notion", "https://www.notion.so"),
    "figma": ("Figma", "https://www.figma.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
    "drive": ("Google Drive", "https://drive.google.com"),
    "google calendar": ("Google Calendar", "https://calendar.google.com"),
    "calendar": ("Google Calendar", "https://calendar.google.com"),
}

_APP_ALIASES: dict[str, list[str]] = {
    "visual studio code": ["vs code", "vscode", "code"],
    "google chrome": ["chrome"],
    "microsoft edge": ["edge"],
    "file explorer": ["explorer", "files"],
    "windows terminal": ["terminal", "wt"],
    "task manager": ["taskmgr"],
    "command prompt": ["cmd"],
    "control panel": ["control"],
    "settings": ["windows settings", "pc settings"],
    "calculator": ["calc"],
    "notepad": ["notes"],
    "whatsapp": ["whats app", "what's up"],
    "spotify": ["spot if i", "music"],
    "discord": ["this cord"],
}


def _build_app_index() -> dict[str, tuple[str, str]]:
    idx: dict[str, tuple[str, str]] = {}

    # 1. Built-in Windows system commands & user folders
    home = Path.home()
    builtins: list[tuple[str, str, str]] = [
        ("settings", "Settings", "ms-settings:"),
        ("calculator", "Calculator", "calc.exe"),
        ("notepad", "Notepad", "notepad.exe"),
        ("paint", "Paint", "mspaint.exe"),
        ("task manager", "Task Manager", "taskmgr.exe"),
        ("control panel", "Control Panel", "control.exe"),
        ("file explorer", "File Explorer", "explorer.exe"),
        ("explorer", "File Explorer", "explorer.exe"),
        ("terminal", "Terminal", "wt.exe"),
        ("windows terminal", "Windows Terminal", "wt.exe"),
        ("command prompt", "Command Prompt", "cmd.exe"),
        ("powershell", "PowerShell", "powershell.exe"),
        ("recycle bin", "Recycle Bin", "shell:RecycleBinFolder"),
        ("downloads", "Downloads", str(home / "Downloads")),
        ("desktop", "Desktop", str(home / "Desktop")),
        ("documents", "Documents", str(home / "Documents")),
        ("pictures", "Pictures", str(home / "Pictures")),
    ]
    for key, disp, target in builtins:
        idx[key] = (disp, target)

    # 2. Windows Start Menu .lnk shortcuts
    menu_roots = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    for root in menu_roots:
        if not root.is_dir():
            continue
        try:
            for lnk in root.rglob("*.lnk"):
                stem = lnk.stem.strip()
                low = stem.lower()
                if not low or any(skip in low for skip in ("uninstall", "readme", "help", "license", "documentation")):
                    continue
                idx[low] = (stem, str(lnk))
        except Exception:
            pass

    # 3. Microsoft Store / UWP Apps via Get-StartApps
    if os.name == "nt":
        try:
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
                ],
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="ignore",
                timeout=6.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            items = json.loads(out or "[]")
            if isinstance(items, dict):
                items = [items]
            for it in items:
                name = str(it.get("Name") or "").strip()
                appid = str(it.get("AppID") or "").strip()
                low = name.lower()
                if not low or not appid or any(skip in low for skip in ("uninstall", "readme", "help")):
                    continue
                if low not in idx:
                    idx[low] = (name, f"shell:AppsFolder\\{appid}")
        except Exception:
            pass

    # 4. Wire spoken aliases onto matched apps
    for canonical, aliases in _APP_ALIASES.items():
        target_entry = idx.get(canonical)
        if target_entry is None:
            for k, v in idx.items():
                if canonical in k:
                    target_entry = v
                    break
        if target_entry is not None:
            for al in aliases:
                idx.setdefault(al, target_entry)

    return idx


def warm_app_index_async() -> None:
    """Warm the local Windows app index in the background so 'open <app>' is instant (<30ms)."""
    def _worker() -> None:
        global _APP_INDEX, _APP_INDEX_READY
        built = _build_app_index()
        with _APP_INDEX_LOCK:
            _APP_INDEX = built
            _APP_INDEX_READY = True

    threading.Thread(target=_worker, name="jarvis-app-index", daemon=True).start()


def _get_app_index() -> dict[str, tuple[str, str]]:
    global _APP_INDEX, _APP_INDEX_READY
    with _APP_INDEX_LOCK:
        if _APP_INDEX_READY:
            return _APP_INDEX
    built = _build_app_index()
    with _APP_INDEX_LOCK:
        _APP_INDEX = built
        _APP_INDEX_READY = True
        return _APP_INDEX


def launch_app_fast(query: str) -> tuple[bool, str]:
    """Launch an installed app, folder, or website in <30ms with fuzzy matching."""
    import difflib
    import webbrowser

    q = re.sub(r"^(?:the\s+|my\s+)", "", (query or "").strip().lower())
    q = re.sub(r"\s+app$", "", q).strip()
    if not q:
        return False, ""

    # 1. Explicit URL / domain (e.g. "github.com")
    if re.match(r"^[a-z0-9-]+(\.[a-z]{2,})(/.*)?$", q):
        webbrowser.open(f"https://{q}")
        return True, f"Opened {q}"

    # 2. Installed apps & folders (exact -> substring -> fuzzy)
    idx = _get_app_index()
    match: tuple[str, str] | None = idx.get(q)
    if match is None:
        # Substring match (prefer shortest matching app name)
        subs = [(len(k), v) for k, v in idx.items() if q in k]
        if subs:
            subs.sort(key=lambda x: x[0])
            match = subs[0][1]
    if match is None and q in _BUILTIN_SITES:
        disp, url = _BUILTIN_SITES[q]
        webbrowser.open(url)
        return True, f"Opened {disp}"
    if match is None:
        close = difflib.get_close_matches(q, list(idx.keys()), n=1, cutoff=0.64)
        if close:
            match = idx[close[0]]
    if match is None:
        close_site = difflib.get_close_matches(q, list(_BUILTIN_SITES.keys()), n=1, cutoff=0.72)
        if close_site:
            disp, url = _BUILTIN_SITES[close_site[0]]
            webbrowser.open(url)
            return True, f"Opened {disp}"

    if match is None:
        return False, ""

    disp, target = match
    try:
        if target.startswith("http://") or target.startswith("https://"):
            webbrowser.open(target)
        elif target.startswith("shell:"):
            subprocess.Popen(
                ["explorer.exe", target],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            os.startfile(target)  # type: ignore[attr-defined]
        return True, f"Opened {disp}"
    except Exception:
        return False, ""


def _find_windows_matching(query: str) -> list[tuple[int, str]]:
    """Return list of (hwnd, title) for visible top-level windows matching query."""
    if os.name != "nt":
        return []
    q = (query or "").strip().lower()
    if not q:
        return []
    user32 = ctypes.windll.user32
    results: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _cb(hwnd: int, _lp: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title and q in title.lower():
            results.append((hwnd, title))
        return True

    user32.EnumWindows(_cb, 0)
    return results


def focus_app_fast(query: str) -> tuple[bool, str]:
    """Bring a running app window to the foreground in <20ms."""
    wins = _find_windows_matching(query)
    if not wins:
        return False, ""
    hwnd, title = wins[0]
    try:
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True, f"Switched to {title[:28]}"
    except Exception:
        return False, ""


def close_app_fast(query: str) -> tuple[bool, str]:
    """Gracefully close matching app window(s) via WM_CLOSE in <20ms."""
    wins = _find_windows_matching(query)
    if not wins:
        return False, ""
    try:
        user32 = ctypes.windll.user32
        WM_CLOSE = 0x0010
        for hwnd, _title in wins[:3]:
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True, f"Closed {query.strip().title()}"
    except Exception:
        return False, ""


def open_web_search_fast(query: str, *, engine: str = "google") -> tuple[bool, str]:
    import urllib.parse
    import webbrowser

    q = (query or "").strip()
    if not q:
        return False, ""
    enc = urllib.parse.quote_plus(q)
    if engine == "youtube":
        webbrowser.open(f"https://www.youtube.com/results?search_query={enc}")
        return True, f"YouTube: {q[:28]}"
    webbrowser.open(f"https://www.google.com/search?q={enc}")
    return True, f"Searched: {q[:28]}"


def set_brightness_fast(pct: int | None = None, *, delta: int = 0) -> tuple[bool, str]:
    if os.name != "nt":
        return False, ""
    try:
        if pct is not None:
            val = max(5, min(100, int(pct)))
            cmd = f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {val})"
            lbl = f"Brightness {val}%"
        else:
            cmd = (
                "$cur = (Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness; "
                f"$nxt = [math]::Max(5, [math]::Min(100, $cur + ({int(delta)}))); "
                "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, $nxt)"
            )
            lbl = "Brightness up" if delta > 0 else "Brightness down"
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True, lbl
    except Exception:
        return False, ""


def take_screenshot_fast() -> tuple[bool, str]:
    """Trigger Windows Snipping Tool overlay (Win+Shift+S) in <10ms."""
    if os.name != "nt":
        return False, ""
    try:
        user32 = ctypes.windll.user32
        VK_LWIN, VK_SHIFT, VK_S = 0x5B, 0x10, 0x53
        KEYEVENTF_KEYUP = 0x0002
        for vk in (VK_LWIN, VK_SHIFT, VK_S):
            user32.keybd_event(vk, 0, 0, 0)
        for vk in (VK_S, VK_SHIFT, VK_LWIN):
            user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return True, "Snipping Tool"
    except Exception:
        return False, ""


# ---------------------------------------------------------------------------
# Instant Local Fast-Path Voice Command Parser (<50ms, Zero LLM Wait)
# ---------------------------------------------------------------------------
def parse_fast_command(text: str) -> dict[str, Any] | None:
    """Parse common instant PC/Notch voice commands. Returns action dict or None to fall back to JARVIS AI."""
    clean = re.sub(r"[.!?]+$", "", (text or "").strip())
    low = clean.lower()
    if not low:
        return None

    # Media controls
    if re.search(r"\b(pause|stop)\s+(the\s+)?(music|song|track|spotify|playback|audio)\b|^pause$|^resume$|^play\s+(the\s+)?music$", low):
        return {"action": "media", "media": "play_pause", "label": "Toggled playback"}
    if re.search(r"\b(next|skip)\s+(the\s+)?(song|track)\b|^next$|^skip$", low):
        return {"action": "media", "media": "next_track", "label": "Next track"}
    if re.search(r"\b(previous|prev|last)\s+(the\s+)?(song|track)\b|^previous$", low):
        return {"action": "media", "media": "prev_track", "label": "Previous track"}

    # Timer controls
    if re.search(r"\b(stop|cancel|clear|reset)\s+(the\s+)?timer\b", low):
        return {"action": "timer_stop", "label": "Timer cancelled"}
    if re.search(r"\btimer\b", low):
        total = 0
        for num_s, unit in re.findall(r"(\d+)\s*(hours?|hrs?|minutes?|mins?|seconds?|secs?)\b", low):
            n = int(num_s)
            if unit.startswith("h"):
                total += n * 3600
            elif unit.startswith("m"):
                total += n * 60
            else:
                total += n
        if total > 0:
            lbl = "Focus Timer" if "focus" in low else "Voice Timer"
            disp = f"{total // 60}m" if total >= 60 else f"{total}s"
            return {"action": "timer_start", "seconds": total, "label": f"Timer set ({disp})", "timer_label": lbl}

    # Quick Task add
    m_task = re.match(r"^(?:add\s+(?:a\s+)?task(?:\s+to)?|remind\s+me\s+to)\s+(.+)$", clean, re.IGNORECASE)
    if m_task:
        title = m_task.group(1).strip()[:120]
        if title:
            return {"action": "task_add", "title": title, "label": f"Added: {title[:32]}"}

    # Volume controls
    if re.search(r"\b(mute|unmute)\s*(the\s+)?(volume|audio|sound|pc)?$", low):
        return {"action": "volume_mute", "label": "Toggled mute"}
    m_vol = re.search(r"\b(?:set\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*%?", low)
    if m_vol:
        pct = max(0, min(100, int(m_vol.group(1))))
        return {"action": "volume_set", "val": pct / 100.0, "label": f"Volume {pct}%"}
    if re.search(r"\b(volume\s+up|turn\s+(?:the\s+)?volume\s+up|louder)\b", low):
        return {"action": "volume_delta", "delta": 0.12, "label": "Volume up"}
    if re.search(r"\b(volume\s+down|turn\s+(?:the\s+)?volume\s+down|quieter)\b", low):
        return {"action": "volume_delta", "delta": -0.12, "label": "Volume down"}

    # Brightness controls
    m_bri = re.search(r"\b(?:set\s+)?brightness\s+(?:to\s+)?(\d{1,3})\s*%?", low)
    if m_bri:
        pct = max(5, min(100, int(m_bri.group(1))))
        return {"action": "brightness_set", "val": pct, "label": f"Brightness {pct}%"}
    if re.search(r"\b(brightness\s+up|turn\s+(?:the\s+)?brightness\s+up|brighter)\b", low):
        return {"action": "brightness_delta", "delta": 15, "label": "Brightness up"}
    if re.search(r"\b(brightness\s+down|turn\s+(?:the\s+)?brightness\s+down|dimmer)\b", low):
        return {"action": "brightness_delta", "delta": -15, "label": "Brightness down"}

    # Screenshot / Snip
    if re.search(r"\b(take\s+a\s+screenshot|screenshot|snip\s+screen|take\s+a\s+snip)\b", low):
        return {"action": "screenshot", "label": "Snipping Tool"}

    # Lock PC
    if re.search(r"\block\s+(?:my\s+)?(?:pc|computer|screen)\b", low):
        return {"action": "pc_lock", "label": "Locking PC"}

    # Notch navigation (check BEFORE generic app open/close!)
    if re.search(r"\bopen\s+(?:the\s+)?(?:dashboard|notch)\b", low):
        return {"action": "nav", "page": "dashboard", "label": "Opened Dashboard"}
    if re.search(r"\bopen\s+(?:the\s+)?(?:lyrics|karaoke)\b", low):
        return {"action": "nav", "page": "lyrics", "label": "Opened Lyrics"}
    if re.search(r"\bopen\s+(?:the\s+)?chat\b", low):
        return {"action": "nav", "page": "chat", "label": "Opened Chat"}
    if re.search(r"\bopen\s+(?:the\s+)?voice(?:\s+studio)?\b", low):
        return {"action": "nav", "page": "voice", "label": "Opened VoiceOS"}
    if re.search(r"\b(?:close|hide)\s+(?:the\s+)?notch\b", low):
        return {"action": "nav", "page": "idle", "label": "Closed Notch"}

    # Instant Web / YouTube Search
    m_yt = re.match(r"^(?:search\s+youtube\s+(?:for\s+)?|youtube\s+search\s+(?:for\s+)?)(.+)$", clean, re.IGNORECASE)
    if m_yt:
        q = m_yt.group(1).strip()
        if q:
            return {"action": "web_search", "engine": "youtube", "query": q, "label": f"YouTube: {q[:26]}"}
    m_web = re.match(r"^(?:google|search\s+(?:google\s+)?(?:for\s+)?)(.+)$", clean, re.IGNORECASE)
    if m_web:
        q = m_web.group(1).strip()
        if q:
            return {"action": "web_search", "engine": "google", "query": q, "label": f"Google: {q[:26]}"}

    # Instant Switch / Focus running window
    m_focus = re.match(r"^(?:switch\s+to|focus|show)\s+(.+)$", clean, re.IGNORECASE)
    if m_focus:
        target = m_focus.group(1).strip()
        if target and len(target.split()) <= 4:
            return {"action": "app_focus", "query": target, "label": f"Focus {target[:28]}"}

    # Instant Close running app
    m_close = re.match(r"^(?:close|quit|exit)\s+(.+)$", clean, re.IGNORECASE)
    if m_close:
        target = m_close.group(1).strip()
        if target and len(target.split()) <= 4:
            return {"action": "app_close", "query": target, "label": f"Closed {target[:28]}"}

    # Instant Open / Launch app, folder, or website
    m_open = re.match(r"^(?:open|launch|start|run)\s+(.+)$", clean, re.IGNORECASE)
    if m_open:
        target = m_open.group(1).strip()
        # Keep multi-step/complex sentences (e.g. "open spotify and play jazz") for the AI agent
        if target and len(target.split()) <= 4 and " and " not in target.lower():
            return {"action": "app_open", "query": target, "label": f"Opened {target[:28]}"}

    return None
