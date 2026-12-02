"""Native VoiceOS Engine for J.A.R.V.I.S:
- Global Hold-to-Dictate (Right Alt / Ctrl+Shift+D) with AI filler-word & punctuation polish
- Context-Aware In-Place Rewrite (highlight text in any Windows app -> speak instruction -> replaces in-place)
- Visual Screen-Context Detection for Voice-to-Action Agent Mode
- Zero-dependency Win32 SendInput text injection (works in VS Code, Chrome, Discord, Slack, Terminal, etc.)
"""

from __future__ import annotations

import asyncio
import ctypes
import io
import json
import logging
import os
import queue
import re
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any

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


async def transcribe_fast(wav_bytes: bytes) -> str:
    """Ultra-fast speech-to-text for VoiceOS dictation: Groq Whisper Turbo -> local faster-whisper -> Gemini."""
    from services import voice as voice_svc
    import config

    if config.GROQ_API_KEY:
        try:
            text = await voice_svc._transcribe_with_groq(wav_bytes, "dictate.wav")
            if text:
                return text
        except Exception as exc:
            log.debug("Groq dictation STT failed (%s), trying local faster-whisper", type(exc).__name__)

    try:
        text = await asyncio.to_thread(_transcribe_local_whisper_sync, wav_bytes)
        if text:
            return text
    except Exception as exc:
        log.debug("Local faster-whisper failed (%s), falling back to Gemini", type(exc).__name__)

    return await voice_svc.transcribe_audio(wav_bytes, filename="dictate.wav", mime_type="audio/wav")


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
            elif k in ("duck_audio", "speak_reply"):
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
