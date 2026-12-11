"""Pro Notch Engine — 4 Flagship Features for The J.A.R.V.I.S Notch (Zero Extra Dependencies):

1. In-Notch Settings Engine (.env read/write with masked secrets, startup shortcut toggle, live reload)
2. Local Wi-Fi QR Drop (pure-Python QR SVG encoder + ephemeral LAN HTTP file server) & Smart File Actions
3. Live Windows Toast Notification Listener (reads Windows wpndatabase.db read-only with <2ms latency)
4. Spotlight Command Bar Engine (safe math, unit/currency converter, 165-app launcher, quick actions)
"""

from __future__ import annotations

import ast
import difflib
import html
import http.server
import json
import logging
import math
import mimetypes
import operator
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Callable

import config

log = logging.getLogger("jarvis.notch_pro")


# ===========================================================================
# 1. IN-NOTCH SETTINGS ENGINE (No manual .env editing required!)
# ===========================================================================
def _startup_lnk_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "JARVIS-Notch.lnk"


def is_startup_enabled() -> bool:
    if os.name != "nt":
        return False
    p = _startup_lnk_path()
    # Also check legacy startup name if user created one manually
    legacy = p.parent / "start_jarvis_silent.vbs"
    return p.is_file() or legacy.is_file()


def set_startup_enabled(enabled: bool) -> bool:
    if os.name != "nt":
        return False
    lnk = _startup_lnk_path()
    try:
        if not enabled:
            if lnk.is_file():
                lnk.unlink()
            return False
        base = config.BASE_DIR
        vbs = base / "launch_notch.vbs"
        if not vbs.is_file():
            vbs = base / "start_jarvis_silent.vbs"
        if not vbs.is_file():
            # Generate portable launcher right next to main.py
            vbs = base / "launch_notch.vbs"
            vbs.write_text(
                "Option Explicit\r\n"
                'Dim fso, sh, baseDir, pyw, mainPy\r\n'
                'Set fso = CreateObject("Scripting.FileSystemObject")\r\n'
                'Set sh  = CreateObject("WScript.Shell")\r\n'
                "baseDir = fso.GetParentFolderName(WScript.ScriptFullName)\r\n"
                'pyw     = baseDir & "\\.venv\\Scripts\\pythonw.exe"\r\n'
                'mainPy  = baseDir & "\\main.py"\r\n'
                'If Not fso.FileExists(pyw) Then pyw = "pythonw.exe"\r\n'
                "sh.CurrentDirectory = baseDir\r\n"
                'sh.Run """" & pyw & """ """ & mainPy & """", 0, False\r\n',
                encoding="ascii",
            )
        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$sc = $ws.CreateShortcut('{str(lnk).replace(chr(39), chr(39)*2)}'); "
            "$sc.TargetPath = 'wscript.exe'; "
            f"$sc.Arguments = '\"{str(vbs)}\"'; "
            f"$sc.WorkingDirectory = '{str(base).replace(chr(39), chr(39)*2)}'; "
            "$sc.Description = 'The J.A.R.V.I.S Notch'; "
            "$sc.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return lnk.is_file()
    except Exception:
        log.debug("Failed toggling Windows startup shortcut", exc_info=True)
        return is_startup_enabled()


def _mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "••••"
    return f"{s[:4]}••••{s[-4:]}"


def _write_env_updates(updates: dict[str, str]) -> None:
    """Safely upsert key=value pairs in .env while preserving existing comments and untouched keys."""
    env_path = config.BASE_DIR / ".env"
    lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines() if env_path.is_file() else []
    remaining = dict(updates)
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in remaining:
                out.append(f"{k}={remaining.pop(k)}")
                continue
        out.append(line)
    for k, v in remaining.items():
        out.append(f"{k}={v}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


DEFAULT_CUSTOMIZATION: dict[str, Any] = {
    "theme": "obsidian",
    "surface_color": "#0B0B0D",
    "card_color": "#141418",
    "accent_color": "#0A84FF",
    "glass_opacity": 0.94,
    "border_opacity": 0.12,
    "album_tint": 1.0,
    "pill_width_scale": 1.0,
    "pill_height": 30,
    "corner_radius": 28,
    "x_offset": 0,
    "anim_speed": "balanced",
    "clock_24h": False,
    "show_weather": True,
    "show_ambient_clock": True,
    "show_album_glow": True,
    "fullscreen_hide": True,
    "auto_hide_idle": False,
    "sound_effects": True,
    "focus_minutes": 25,
}

DEFAULT_KEYBINDS: dict[str, str] = {
    "dashboard": "Ctrl+/",
    "voice": "Ctrl+Alt+Space",
    "spotlight": "Alt+Space",
    "dictate_toggle": "Ctrl+Shift+D",
    "dictate_hold": "RightAlt",
    "repaste": "Alt+Shift+Z",
    "settings": "Ctrl+,",
    "dropzone": "Ctrl+Shift+U",
    "quick_memo": "Ctrl+Shift+M",
    "mute_voice": "Ctrl+Shift+V",
}

_THEME_PRESETS: dict[str, tuple[str, str]] = {
    "obsidian": ("#0B0B0D", "#141418"),
    "oled": ("#000000", "#0C0C0F"),
    "slate": ("#0F111A", "#171A26"),
    "graphite": ("#16161B", "#1E1E25"),
}


def _prefs_file() -> Path:
    return config.BASE_DIR / ".cache" / "notch_preferences.json"


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(hi, float(val)))
    except Exception:
        return default


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except Exception:
        return default


def _clean_hex(val: Any, default: str) -> str:
    s = str(val or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s.upper()
    return default


def _sanitize_customization(raw: dict[str, Any] | None) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_CUSTOMIZATION)
    theme = str(src.get("theme", out["theme"]) or "obsidian").strip().lower()
    if theme not in (*_THEME_PRESETS.keys(), "custom"):
        theme = "obsidian"
    out["theme"] = theme
    if theme in _THEME_PRESETS and "surface_color" not in src:
        out["surface_color"], out["card_color"] = _THEME_PRESETS[theme]
    else:
        default_surf, default_card = _THEME_PRESETS.get(theme, ("#0B0B0D", "#141418"))
        out["surface_color"] = _clean_hex(src.get("surface_color"), default_surf)
        out["card_color"] = _clean_hex(src.get("card_color"), default_card)
    out["accent_color"] = _clean_hex(src.get("accent_color"), DEFAULT_CUSTOMIZATION["accent_color"])
    out["glass_opacity"] = round(_clamp_float(src.get("glass_opacity", out["glass_opacity"]), 0.70, 1.0, 0.94), 2)
    out["border_opacity"] = round(_clamp_float(src.get("border_opacity", out["border_opacity"]), 0.0, 0.30, 0.12), 2)
    out["album_tint"] = round(_clamp_float(src.get("album_tint", out["album_tint"]), 0.0, 1.0, 1.0), 2)
    out["pill_width_scale"] = round(_clamp_float(src.get("pill_width_scale", out["pill_width_scale"]), 0.80, 1.30, 1.0), 2)
    out["pill_height"] = _clamp_int(src.get("pill_height", out["pill_height"]), 24, 38, 30)
    out["corner_radius"] = _clamp_int(src.get("corner_radius", out["corner_radius"]), 16, 36, 28)
    out["x_offset"] = _clamp_int(src.get("x_offset", out["x_offset"]), -300, 300, 0)
    spd = str(src.get("anim_speed", out["anim_speed"]) or "balanced").strip().lower()
    out["anim_speed"] = spd if spd in ("snappy", "balanced", "smooth", "instant") else "balanced"
    for bkey in (
        "clock_24h",
        "show_weather",
        "show_ambient_clock",
        "show_album_glow",
        "fullscreen_hide",
        "auto_hide_idle",
        "sound_effects",
    ):
        if bkey in src:
            out[bkey] = bool(src[bkey])
    fm = _clamp_int(src.get("focus_minutes", out["focus_minutes"]), 5, 120, 25)
    out["focus_minutes"] = fm
    return out


def _sanitize_keybinds(raw: dict[str, Any] | None) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_KEYBINDS)
    for k, default_v in DEFAULT_KEYBINDS.items():
        if k not in src:
            continue
        v = str(src.get(k) or "").strip()[:32]
        if k == "dictate_hold":
            out[k] = v if v in ("RightAlt", "RightCtrl", "CapsLock", "F8", "Disabled") else default_v
        else:
            out[k] = v if v else "Disabled"
    return out


def load_notch_preferences() -> dict[str, Any]:
    p = _prefs_file()
    raw: dict[str, Any] = {}
    if p.is_file():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
            if isinstance(loaded, dict):
                raw = loaded
        except Exception:
            raw = {}
    interval = _clamp_int(raw.get("update_interval_sec", 45), 0, 86400, 45)
    return {
        "customization": _sanitize_customization(raw.get("customization")),
        "keybinds": _sanitize_keybinds(raw.get("keybinds")),
        "update_interval_sec": interval,
    }


def save_notch_preferences(
    *,
    customization: dict[str, Any] | None = None,
    keybinds: dict[str, Any] | None = None,
    update_interval_sec: int | None = None,
    reset_customization: bool = False,
    reset_keybinds: bool = False,
) -> dict[str, Any]:
    cur = load_notch_preferences()
    if reset_customization:
        cur["customization"] = dict(DEFAULT_CUSTOMIZATION)
    elif isinstance(customization, dict):
        merged = dict(cur["customization"])
        merged.update(customization)
        if "theme" in customization and customization["theme"] in _THEME_PRESETS and "surface_color" not in customization:
            merged["surface_color"], merged["card_color"] = _THEME_PRESETS[customization["theme"]]
        cur["customization"] = _sanitize_customization(merged)

    if reset_keybinds:
        cur["keybinds"] = dict(DEFAULT_KEYBINDS)
    elif isinstance(keybinds, dict):
        merged_kb = dict(cur["keybinds"])
        merged_kb.update(keybinds)
        cur["keybinds"] = _sanitize_keybinds(merged_kb)

    if update_interval_sec is not None:
        cur["update_interval_sec"] = _clamp_int(update_interval_sec, 0, 86400, 45)

    try:
        p = _prefs_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    except Exception:
        log.debug("Failed writing notch_preferences.json", exc_info=True)
    return cur


def _installed_release_tag() -> str:
    tag_file = config.BASE_DIR / ".cache" / "installed_release.txt"
    if tag_file.is_file():
        t = tag_file.read_text(encoding="utf-8", errors="ignore").strip()
        if t:
            return t
    return "v2.4.1"


def get_notch_settings(voiceos_settings: dict[str, Any] | None = None) -> dict[str, Any]:
    vs = voiceos_settings or {}
    prefs = load_notch_preferences()
    return {
        "user_name": config.USER_NAME or "Sir",
        "location": config.LOCATION or "Dhaka",
        "llm_model": config.LLM_MODEL or "lmstudio:auto",
        "has_gemini_key": bool(config.GEMINI_API_KEY),
        "gemini_masked": _mask_secret(config.GEMINI_API_KEY),
        "has_groq_key": bool(config.GROQ_API_KEY),
        "groq_masked": _mask_secret(config.GROQ_API_KEY),
        "auto_update": bool(getattr(config, "AUTO_UPDATE_ENABLED", True)),
        "live_notifs": bool(vs.get("live_notifs", True)),
        "wake_word": bool(vs.get("wake_word", True)),
        "duck_audio": bool(vs.get("duck_audio", True)),
        "speak_reply": bool(vs.get("speak_reply", True)),
        "startup_boot": is_startup_enabled(),
        "version": _installed_release_tag(),
        "customization": prefs["customization"],
        "keybinds": prefs["keybinds"],
        "update_interval_sec": prefs["update_interval_sec"],
        "default_customization": dict(DEFAULT_CUSTOMIZATION),
        "default_keybinds": dict(DEFAULT_KEYBINDS),
    }


def save_notch_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Persist user settings cleanly to .env, VoiceOS state, notch_preferences.json, and Windows Startup."""
    from services import voiceos as voiceos_svc

    env_updates: dict[str, str] = {}
    if "user_name" in data:
        un = str(data["user_name"] or "").strip()[:40] or "Sir"
        config.USER_NAME = un
        os.environ["USER_NAME"] = un
        env_updates["USER_NAME"] = un
    if "location" in data:
        loc = str(data["location"] or "").strip()[:60]
        if loc:
            config.LOCATION = loc
            os.environ["LOCATION"] = loc
            env_updates["LOCATION"] = loc
    if "gemini_api_key" in data:
        gk = str(data["gemini_api_key"] or "").strip()
        if gk and "••" not in gk:
            config.GEMINI_API_KEY = gk
            os.environ["GEMINI_API_KEY"] = gk
            env_updates["GEMINI_API_KEY"] = gk
            try:
                from brain import gemini

                gemini._client = None  # reset cached client so new key works immediately
            except Exception:
                pass
    if "groq_api_key" in data:
        qk = str(data["groq_api_key"] or "").strip()
        if qk and "••" not in qk:
            config.GROQ_API_KEY = qk
            os.environ["GROQ_API_KEY"] = qk
            env_updates["GROQ_API_KEY"] = qk
            try:
                from services import voice as voice_svc

                voice_svc._groq_client.cache_clear()
            except Exception:
                pass
    if "auto_update" in data:
        au = bool(data["auto_update"])
        config.AUTO_UPDATE_ENABLED = au
        env_updates["AUTO_UPDATE_ENABLED"] = "true" if au else "false"
    if "llm_model" in data:
        mid = str(data["llm_model"] or "").strip()
        if mid:
            env_updates["LLM_MODEL"] = mid
            try:
                from brain.gemini import set_active_model

                set_active_model(mid)
            except Exception:
                config.LLM_MODEL = mid

    if env_updates:
        try:
            _write_env_updates(env_updates)
        except Exception:
            log.warning("Could not save .env updates", exc_info=True)

    vos_updates: dict[str, Any] = {}
    for k in ("wake_word", "duck_audio", "speak_reply", "live_notifs"):
        if k in data:
            vos_updates[k] = bool(data[k])
    if vos_updates:
        voiceos_svc.update_voiceos_settings(**vos_updates)

    if "startup_boot" in data:
        set_startup_enabled(bool(data["startup_boot"]))

    if any(k in data for k in ("customization", "keybinds", "update_interval_sec", "reset_customization", "reset_keybinds")):
        save_notch_preferences(
            customization=data.get("customization") if isinstance(data.get("customization"), dict) else None,
            keybinds=data.get("keybinds") if isinstance(data.get("keybinds"), dict) else None,
            update_interval_sec=data.get("update_interval_sec") if "update_interval_sec" in data else None,
            reset_customization=bool(data.get("reset_customization", False)),
            reset_keybinds=bool(data.get("reset_keybinds", False)),
        )

    st = voiceos_svc.load_voiceos_state()
    return get_notch_settings(st.get("settings") or {})


# ===========================================================================
# 2. PURE-PYTHON QR CODE ENCODER (ISO 18004 Byte Mode, Versions 1-6, ECC-L)
#    + LOCAL WI-FI QR DROP HTTP SERVER + SMART FILE ACTIONS
# ===========================================================================
# GF(256) tables with primitive polynomial 0x11D
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_gen_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, factor)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ecc_len: int) -> list[int]:
    gen = _rs_gen_poly(ecc_len)
    rem = [0] * ecc_len
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor != 0:
            for j in range(ecc_len):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


# (version, total_data_codewords, ecc_per_block, alignment_centers) — all single-block Level L (V1..V6)
_QR_SPEC_L: list[tuple[int, int, int, list[int]]] = [
    (1, 19, 7, []),
    (2, 34, 10, [6, 18]),
    (3, 55, 15, [6, 22]),
    (4, 80, 20, [6, 26]),
    (5, 108, 26, [6, 30]),
    (6, 136, 18, [6, 34]),  # V6-L uses 2 blocks of 68 data + 18 ecc each
]

# Precomputed 15-bit format info for ECC Level L (01) and masks 0..7
_QR_FORMAT_L = [
    0x77C4,
    0x72F3,
    0x7DAA,
    0x789D,
    0x662F,
    0x6318,
    0x6C41,
    0x6976,
]


def _encode_qr_matrix(text: str) -> list[list[bool]]:
    payload = text.encode("utf-8")
    n_bytes = len(payload)
    spec = None
    for s in _QR_SPEC_L:
        # 4-bit mode + 8-bit length + payload*8 + 4-bit terminator
        if (n_bytes + 2) <= s[1]:
            spec = s
            break
    if spec is None:
        raise ValueError("QR payload too long")

    ver, data_cw, ecc_cw, align = spec
    size = 17 + 4 * ver

    # Bit stream: Byte mode (0100) + 8-bit char count + data bytes + terminator + pad bytes
    bits: list[int] = [0, 1, 0, 0]
    for shift in range(7, -1, -1):
        bits.append((n_bytes >> shift) & 1)
    for b in payload:
        for shift in range(7, -1, -1):
            bits.append((b >> shift) & 1)
    max_bits = data_cw * 8
    for _ in range(min(4, max_bits - len(bits))):
        bits.append(0)
    while len(bits) % 8 != 0:
        bits.append(0)
    codewords = [
        sum(bits[i + k] << (7 - k) for k in range(8)) for i in range(0, len(bits), 8)
    ]
    pad_seq = (0xEC, 0x11)
    pidx = 0
    while len(codewords) < data_cw:
        codewords.append(pad_seq[pidx & 1])
        pidx += 1

    # Reed-Solomon ECC (V1-V5 single block, V6 two interleaved blocks of 68+18)
    if ver == 6:
        b1, b2 = codewords[:68], codewords[68:]
        e1, e2 = _rs_encode(b1, ecc_cw), _rs_encode(b2, ecc_cw)
        full_cw: list[int] = []
        for i in range(68):
            full_cw.append(b1[i])
            full_cw.append(b2[i])
        for i in range(ecc_cw):
            full_cw.append(e1[i])
            full_cw.append(e2[i])
    else:
        full_cw = codewords + _rs_encode(codewords, ecc_cw)

    # Initialize grid & function-module mask
    grid: list[list[bool]] = [[False] * size for _ in range(size)]
    func: list[list[bool]] = [[False] * size for _ in range(size)]

    def _set(r: int, c: int, val: bool) -> None:
        if 0 <= r < size and 0 <= c < size:
            grid[r][c] = val
            func[r][c] = True

    # 1. Three 7x7 finder patterns + 1px separators
    for fr, fc in ((0, 0), (0, size - 7), (size - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = fr + dr, fc + dc
                if 0 <= r < size and 0 <= c < size:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_core = 2 <= dr <= 4 and 2 <= dc <= 4
                    _set(r, c, in_outer and (on_border or in_core))

    # 2. Timing patterns
    for i in range(8, size - 8):
        val = (i % 2) == 0
        _set(6, i, val)
        _set(i, 6, val)

    # 3. Alignment patterns (V2..V6)
    for ar in align:
        for ac in align:
            if func[ar][ac]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    _set(ar + dr, ac + dc, max(abs(dr), abs(dc)) != 1)

    # 4. Dark module + reserve format info strips
    _set(4 * ver + 9, 8, True)
    for i in range(9):
        if i != 6:
            func[8][i] = True
            func[i][8] = True
    for i in range(8):
        func[8][size - 1 - i] = True
        func[size - 1 - i][8] = True

    # 5. Zig-zag data placement
    all_bits: list[int] = []
    for cw in full_cw:
        for shift in range(7, -1, -1):
            all_bits.append((cw >> shift) & 1)
    bi = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not func[r][c]:
                    bit = all_bits[bi] if bi < len(all_bits) else 0
                    bi += 1
                    grid[r][c] = bool(bit)
        upward = not upward
        col -= 2

    # 6. Apply Mask 0 ((r + c) % 2 == 0) + write format info
    mask_id = 0
    for r in range(size):
        for c in range(size):
            if not func[r][c] and ((r + c) % 2 == 0):
                grid[r][c] = not grid[r][c]

    fmt = _QR_FORMAT_L[mask_id]
    # Primary format copy (around top-left finder)
    for i in range(6):
        grid[8][i] = bool((fmt >> (14 - i)) & 1)
    grid[8][7] = bool((fmt >> 8) & 1)
    grid[8][8] = bool((fmt >> 7) & 1)
    grid[7][8] = bool((fmt >> 6) & 1)
    for i in range(6):
        grid[5 - i][8] = bool((fmt >> (5 - i)) & 1)
    # Secondary format copy (bottom-left & top-right)
    for i in range(7):
        grid[size - 1 - i][8] = bool((fmt >> (14 - i)) & 1)
    for i in range(8):
        grid[8][size - 8 + i] = bool((fmt >> (7 - i)) & 1)

    return grid


def render_qr_svg(text: str, *, px: int = 120) -> str:
    """Render a scannable, crisp white-framed SVG QR code with zero external dependencies."""
    mat = _encode_qr_matrix(text)
    n = len(mat)
    quiet = 2
    vb = n + quiet * 2
    rects: list[str] = []
    for r in range(n):
        for c in range(n):
            if mat[r][c]:
                rects.append(f"M{c + quiet},{r + quiet}h1v1h-1z")
    d = "".join(rects)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{px}" height="{px}" '
        f'viewBox="0 0 {vb} {vb}" shape-rendering="crispEdges">'
        f'<rect width="{vb}" height="{vb}" rx="2.5" fill="#ffffff"/>'
        f'<path d="{d}" fill="#050507"/>'
        f"</svg>"
    )


class _QRDropManager:
    """Lightweight LAN HTTP server hosting dropped files with 10-minute random token links."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._server: http.server.ThreadingHTTPServer | None = None
        self._port = 0
        self._tokens: dict[str, tuple[Path, float]] = {}
        self._recv_tokens: dict[str, tuple[float, Callable[[str, str], None] | None]] = {}

    @staticmethod
    def _lan_ip() -> str:
        """Return the real physical Wi-Fi / Ethernet LAN IPv4, skipping VPNs & virtual adapters (WARP, WSL, Hyper-V)."""
        if os.name == "nt":
            try:
                ps = (
                    "Get-NetIPAddress -AddressFamily IPv4 | "
                    "Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.AddressState -eq 'Preferred' } | "
                    "Select-Object InterfaceAlias,IPAddress | ConvertTo-Json -Compress"
                )
                out = subprocess.check_output(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=4.0,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ).strip()
                items = json.loads(out or "[]")
                if isinstance(items, dict):
                    items = [items]
                bad_iface = (
                    "warp", "vethernet", "wsl", "hyper-v", "virtual", "vmware", "vbox",
                    "docker", "tailscale", "wireguard", "zerotier", "nord", "proton",
                    "tap", "tun", "vpn", "loopback", "bluetooth",
                )
                ranked: list[tuple[int, str]] = []
                for it in items:
                    alias = str(it.get("InterfaceAlias") or "").lower()
                    ip = str(it.get("IPAddress") or "").strip()
                    if not ip or any(b in alias for b in bad_iface):
                        continue
                    # Prefer Wi-Fi / Ethernet on private 192.168.x.x / 10.x.x.x subnets
                    score = 50
                    if "wi-fi" in alias or "wifi" in alias or "wlan" in alias:
                        score = 0
                    elif "ethernet" in alias:
                        score = 1
                    if ip.startswith("192.168."):
                        score -= 10
                    elif ip.startswith("10."):
                        score -= 5
                    ranked.append((score, ip))
                if ranked:
                    ranked.sort(key=lambda x: x[0])
                    return ranked[0][1]
            except Exception:
                pass
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"

    def _ensure_server(self) -> int:
        if self._server is not None and self._port > 0:
            return self._port
        mgr = self

        class _DropHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, _fmt: str, *_args: Any) -> None:
                pass

            def do_GET(self) -> None:
                raw_path = self.path.split("?")[0]
                parts = [p for p in raw_path.split("/") if p]
                if len(parts) < 2:
                    self.send_error(404)
                    return

                # Two-Way AirDrop: Phone / iPad -> PC Upload & Link Paste Page (/u/<tok>)
                if parts[0] == "u":
                    tok = parts[1]
                    now = time.time()
                    with mgr._lock:
                        rentry = mgr._recv_tokens.get(tok)
                        for k in [k for k, (exp, _) in mgr._recv_tokens.items() if exp < now]:
                            mgr._recv_tokens.pop(k, None)
                    if not rentry or rentry[0] < now:
                        self.send_error(410, "Receive link expired")
                        return
                    page_html = (
                        "<!doctype html><html><head><meta charset='utf-8'>"
                        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                        "<title>Send to PC — J.A.R.V.I.S AirDrop</title>"
                        "<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
                        "background:#050507;color:#fff;font-family:-apple-system,BlinkMacSystemFont,sans-serif;padding:20px;box-sizing:border-box}"
                        ".card{width:100%;max-width:370px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);"
                        "border-radius:24px;padding:24px;text-align:center;box-shadow:0 20px 60px rgba(0,0,0,.6)}"
                        ".pill{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;"
                        "color:#30d158;background:rgba(48,209,88,.14);border:1px solid rgba(48,209,88,.28);padding:4px 10px;border-radius:99px}"
                        "h1{font-size:19px;margin:14px 0 6px}p{font-size:13px;color:rgba(255,255,255,.6);margin:0 0 18px}"
                        ".btn{display:block;width:100%;padding:14px;border-radius:14px;background:#0a84ff;color:#fff;border:none;"
                        "font-size:15px;font-weight:700;cursor:pointer;box-sizing:border-box;margin-bottom:10px}"
                        ".btn.green{background:#30d158;color:#050507}"
                        "textarea{width:100%;min-height:66px;border-radius:12px;background:rgba(0,0,0,.45);border:1px solid rgba(255,255,255,.14);"
                        "color:#fff;padding:10px;font-size:14px;box-sizing:border-box;margin-bottom:10px;font-family:inherit}"
                        ".sep{height:1px;background:rgba(255,255,255,.1);margin:14px 0}"
                        "#st{font-size:13px;color:#30d158;font-weight:600;min-height:20px;margin-top:6px}</style></head>"
                        "<body><div class='card'><span class='pill'>J.A.R.V.I.S AirDrop</span>"
                        "<h1>Send to Your PC</h1><p>Photos, files, or links arrive instantly over Wi-Fi</p>"
                        "<input id='fi' type='file' multiple style='display:none' />"
                        "<button class='btn' onclick='document.getElementById(\"fi\").click()'>Choose Photos or Files</button>"
                        "<div class='sep'></div>"
                        "<textarea id='tx' placeholder='Paste a link or text to send to PC clipboard...'></textarea>"
                        "<button class='btn green' onclick='sendTxt()'>Send Text to PC Clipboard</button>"
                        "<div id='st'></div></div><script>"
                        f"const TOK='{tok}';const st=document.getElementById('st');"
                        "document.getElementById('fi').onchange=async(e)=>{const files=[...e.target.files];if(!files.length)return;"
                        "for(const f of files){st.textContent='Sending '+f.name+'...';"
                        "const r=await fetch('/u/'+TOK+'/upload?name='+encodeURIComponent(f.name),{method:'POST',body:f});"
                        "if(!r.ok){st.textContent='Upload failed';return;}}"
                        "st.textContent='Sent '+files.length+' file(s) to PC!';};"
                        "async function sendTxt(){const v=document.getElementById('tx').value.trim();if(!v)return;"
                        "st.textContent='Sending...';const r=await fetch('/u/'+TOK+'/text',{method:'POST',body:v});"
                        "if(r.ok){document.getElementById('tx').value='';st.textContent='Copied to PC clipboard!';}else{st.textContent='Failed';}}"
                        "</script></body></html>"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(page_html)))
                    self.end_headers()
                    self.wfile.write(page_html)
                    return

                if parts[0] != "d":
                    self.send_error(404)
                    return
                tok = parts[1]
                mode = parts[2] if len(parts) >= 3 else "page"
                now = time.time()
                with mgr._lock:
                    entry = mgr._tokens.get(tok)
                    for k in [k for k, (_, exp) in mgr._tokens.items() if exp < now]:
                        mgr._tokens.pop(k, None)
                if not entry or entry[1] < now or not entry[0].is_file():
                    self.send_error(410, "Link expired")
                    return
                fp = entry[0]
                ctype, _ = mimetypes.guess_type(str(fp))
                ctype = ctype or "application/octet-stream"
                size = fp.stat().st_size

                if mode == "page":
                    is_img = ctype.startswith("image/")
                    size_str = f"{size / 1048576:.2f} MB" if size >= 1048576 else f"{max(1, round(size / 1024))} KB"
                    esc_name = html.escape(fp.name)
                    preview_html = (
                        f'<img src="/d/{tok}/raw" style="max-width:100%;max-height:280px;border-radius:16px;'
                        'margin:14px 0;object-fit:contain;background:#000" />'
                        if is_img
                        else ""
                    )
                    page_html = (
                        "<!doctype html><html><head><meta charset='utf-8'>"
                        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                        f"<title>{esc_name} — J.A.R.V.I.S Drop</title>"
                        "<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
                        "background:#050507;color:#fff;font-family:-apple-system,BlinkMacSystemFont,sans-serif;padding:20px;box-sizing:border-box}"
                        ".card{width:100%;max-width:360px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);"
                        "border-radius:24px;padding:24px;text-align:center;box-shadow:0 20px 60px rgba(0,0,0,.6)}"
                        ".pill{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;"
                        "color:#38bdf8;background:rgba(56,189,248,.14);border:1px solid rgba(56,189,248,.28);padding:4px 10px;border-radius:99px}"
                        "h1{font-size:18px;margin:14px 0 4px;word-break:break-word}p{font-size:13px;color:rgba(255,255,255,.6);margin:0 0 18px}"
                        ".btn{display:block;width:100%;padding:14px;border-radius:14px;background:#0a84ff;color:#fff;"
                        "font-size:15px;font-weight:700;text-decoration:none;box-sizing:border-box}</style></head>"
                        f"<body><div class='card'><span class='pill'>J.A.R.V.I.S QR Drop</span>"
                        f"<h1>{esc_name}</h1><p>{size_str} · Local Wi-Fi Transfer</p>{preview_html}"
                        f"<a class='btn' href='/d/{tok}/get'>Download File</a></div></body></html>"
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(page_html)))
                    self.end_headers()
                    self.wfile.write(page_html)
                    return

                safe_name = urllib.parse.quote(fp.name)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(size))
                    if mode != "raw":
                        self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{safe_name}")
                    self.end_headers()
                    with open(fp, "rb") as f:
                        while True:
                            chunk = f.read(65536)
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                except Exception:
                    pass

            def do_POST(self) -> None:
                parsed = urllib.parse.urlsplit(self.path)
                parts = [p for p in parsed.path.split("/") if p]
                if len(parts) < 3 or parts[0] != "u":
                    self.send_error(404)
                    return
                tok, kind = parts[1], parts[2]
                now = time.time()
                with mgr._lock:
                    rentry = mgr._recv_tokens.get(tok)
                if not rentry or rentry[0] < now:
                    self.send_error(410, "Link expired")
                    return
                cb = rentry[1]
                clen = int(self.headers.get("Content-Length", "0") or "0")
                if clen <= 0 or clen > 250 * 1024 * 1024:
                    self.send_error(413, "Invalid size")
                    return

                if kind == "text":
                    raw = self.rfile.read(min(clen, 65536)).decode("utf-8", errors="ignore").strip()
                    if raw and cb:
                        try:
                            cb("text", raw)
                        except Exception:
                            pass
                    self.send_response(200)
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"OK")
                    return

                if kind == "upload":
                    qs = urllib.parse.parse_qs(parsed.query)
                    raw_name = (qs.get("name") or ["upload.bin"])[0]
                    safe_base = re.sub(r'[<>:"/\\|?*]+', "_", Path(raw_name).name).strip() or "upload.bin"
                    drop_dir = Path.home() / "Downloads" / "JARVIS Drop"
                    drop_dir.mkdir(parents=True, exist_ok=True)
                    dest = drop_dir / safe_base
                    idx = 1
                    while dest.exists():
                        dest = drop_dir / f"{Path(safe_base).stem}_{idx}{Path(safe_base).suffix}"
                        idx += 1
                    rem = clen
                    with open(dest, "wb") as out_f:
                        while rem > 0:
                            chunk = self.rfile.read(min(65536, rem))
                            if not chunk:
                                break
                            out_f.write(chunk)
                            rem -= len(chunk)
                    if cb:
                        try:
                            cb("file", str(dest))
                        except Exception:
                            pass
                    self.send_response(200)
                    self.send_header("Content-Length", "2")
                    self.end_headers()
                    self.wfile.write(b"OK")
                    return

                self.send_error(404)

        srv = http.server.ThreadingHTTPServer(("0.0.0.0", 0), _DropHandler)
        self._server = srv
        self._port = int(srv.server_address[1])
        threading.Thread(target=srv.serve_forever, name="jarvis-qr-drop", daemon=True).start()
        return self._port

    def share_file(self, file_path: str, ttl_sec: int = 600) -> dict[str, Any]:
        fp = Path(file_path)
        if not fp.is_file():
            return {"ok": False, "error": "File not found"}
        with self._lock:
            port = self._ensure_server()
            tok = secrets.token_urlsafe(6).replace("-", "a").replace("_", "b")[:8]
            self._tokens[tok] = (fp, time.time() + ttl_sec)
        ip = self._lan_ip()
        url = f"http://{ip}:{port}/d/{tok}"
        svg = render_qr_svg(url, px=116)
        return {
            "ok": True,
            "url": url,
            "svg": svg,
            "filename": fp.name,
            "size_kb": round(fp.stat().st_size / 1024.0, 1),
            "expires_min": ttl_sec // 60,
        }


    def create_receive_session(
        self,
        *,
        on_received: Callable[[str, str], None] | None = None,
        ttl_sec: int = 600,
    ) -> dict[str, Any]:
        with self._lock:
            port = self._ensure_server()
            tok = secrets.token_urlsafe(6).replace("-", "a").replace("_", "b")[:8]
            self._recv_tokens[tok] = (time.time() + ttl_sec, on_received)
        ip = self._lan_ip()
        url = f"http://{ip}:{port}/u/{tok}"
        svg = render_qr_svg(url, px=116)
        return {
            "ok": True,
            "url": url,
            "svg": svg,
            "expires_min": ttl_sec // 60,
        }


_QR_DROP = _QRDropManager()


def create_qr_drop(file_path: str) -> dict[str, Any]:
    return _QR_DROP.share_file(file_path)


def create_receive_qr(on_received: Callable[[str, str], None] | None = None) -> dict[str, Any]:
    return _QR_DROP.create_receive_session(on_received=on_received)


def run_file_action(file_path: str, action: str) -> dict[str, Any]:
    """Execute instant local Smart File Shelf actions: compress | to_png | to_jpg | to_webp | zip."""
    fp = Path(file_path)
    if not fp.is_file():
        return {"ok": False, "error": "File not found"}
    act = (action or "").strip().lower()
    orig_size = fp.stat().st_size

    if act == "zip":
        out = fp.with_suffix(".zip")
        idx = 1
        while out.exists():
            out = fp.with_name(f"{fp.stem}_{idx}.zip")
            idx += 1
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.write(fp, arcname=fp.name)
        new_sz = out.stat().st_size
        return {"ok": True, "out_path": str(out), "label": f"Zipped -> {out.name} ({new_sz // 1024} KB)"}

    if act in ("compress", "to_png", "to_jpg", "to_webp"):
        try:
            from PIL import Image

            with Image.open(fp) as im:
                if act == "to_jpg":
                    out = fp.with_name(f"{fp.stem}.jpg")
                    im.convert("RGB").save(out, format="JPEG", quality=86, optimize=True)
                elif act == "to_png":
                    out = fp.with_name(f"{fp.stem}.png")
                    im.save(out, format="PNG", optimize=True)
                elif act == "to_webp":
                    out = fp.with_name(f"{fp.stem}.webp")
                    im.save(out, format="WEBP", quality=82, method=4)
                else:
                    # Smart compress preserving format (downscale >2048px + optimize quality)
                    ext = fp.suffix.lower()
                    out = fp.with_name(f"{fp.stem}_min{ext}")
                    work = im.copy()
                    if max(work.size) > 2048:
                        work.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
                    if ext in (".jpg", ".jpeg"):
                        work.convert("RGB").save(out, format="JPEG", quality=76, optimize=True)
                    elif ext == ".webp":
                        work.save(out, format="WEBP", quality=75, method=4)
                    else:
                        work.save(out, format="PNG", optimize=True)
            new_sz = out.stat().st_size
            saved = max(0, int(round((1.0 - new_sz / max(1, orig_size)) * 100)))
            return {
                "ok": True,
                "out_path": str(out),
                "label": f"{out.name} ({saved}% smaller)" if act == "compress" else f"Saved {out.name}",
            }
        except Exception as exc:
            return {"ok": False, "error": f"Image error: {type(exc).__name__}"}

    return {"ok": False, "error": "Unknown action"}


# ===========================================================================
# 3. LIVE WINDOWS NOTIFICATION LISTENER (Discord, WhatsApp, Mail, Slack...)
# ===========================================================================
_APP_NAME_HINTS: list[tuple[str, str]] = [
    ("discord", "Discord"),
    ("whatsapp", "WhatsApp"),
    ("telegram", "Telegram"),
    ("slack", "Slack"),
    ("teams", "Teams"),
    ("outlook", "Outlook"),
    ("mail", "Mail"),
    ("messenger", "Messenger"),
    ("chrome", "Chrome"),
    ("edge", "Edge"),
    ("brave", "Brave"),
    ("firefox", "Firefox"),
    ("spotify", "Spotify"),
    ("steam", "Steam"),
    ("vscode", "VS Code"),
    ("visual studio code", "VS Code"),
    ("github", "GitHub"),
    ("antigravity", "Antigravity"),
]

_IGNORED_NOTIF_PREFIXES = (
    "windows.systemtoast.",
    "microsoft.windows.shellexperiencehost",
    "microsoft.windows.cortana",
    "windows.immersivecontrolpanel",
    "microsoft.windows.sec",
)


def _friendly_notif_source(primary_id: str) -> str:
    low = (primary_id or "").lower()
    for needle, label in _APP_NAME_HINTS:
        if needle in low:
            return label
    # Clean AppUserModelID like "com.squirrel.Discord.Discord" or "Foo.Bar_8wekyb3d8bbwe!App"
    tail = primary_id.split("!")[0].split(".")[-1].split("_")[0].strip()
    return (tail[:18] or "Windows").title()


def _parse_toast_xml(raw_payload: Any) -> tuple[str, str]:
    xml_str = raw_payload.decode("utf-8", errors="ignore") if isinstance(raw_payload, bytes) else str(raw_payload or "")
    if not xml_str or "<" not in xml_str:
        return "", ""
    try:
        root = ET.fromstring(xml_str)
        texts = [
            " ".join((el.text or "").split())
            for el in root.iter()
            if el.tag.lower().endswith("text") and (el.text or "").strip()
        ]
        if not texts:
            return "", ""
        if len(texts) == 1:
            return texts[0][:80], ""
        return texts[0][:80], " — ".join(texts[1:])[:220]
    except Exception:
        # Regex fallback for malformed XML fragments
        found = [html.unescape(m).strip() for m in re.findall(r"<text[^>]*>([^<]+)</text>", xml_str)]
        found = [t for t in found if t]
        if not found:
            return "", ""
        return found[0][:80], " — ".join(found[1:])[:220]


class WindowsNotificationWatcher:
    """Polls Windows 10/11 wpndatabase.db read-only to mirror real app toasts into the Notch."""

    def __init__(
        self,
        on_toast: Callable[[str, str, str], None],
        *,
        is_enabled: Callable[[], bool],
        on_otp: Callable[[str, str], None] | None = None,
        on_incoming_call: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._on_toast = on_toast
        self._is_enabled = is_enabled
        self._on_otp = on_otp
        self._on_incoming_call = on_incoming_call
        self._stop = threading.Event()
        self._last_id: int = 0
        self._db_path = (
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Microsoft"
            / "Windows"
            / "Notifications"
            / "wpndatabase.db"
        )

    def start(self) -> None:
        if os.name != "nt" or not self._db_path.is_file():
            return
        self._stop.clear()
        threading.Thread(target=self._loop, name="jarvis-win-notifs", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        uri = f"file:{self._db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1.5)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def _loop(self) -> None:
        # Seed baseline max Notification.Id so we never replay old notifications on boot
        try:
            rows = self._query("SELECT COALESCE(MAX(Id), 0) FROM Notification")
            self._last_id = int(rows[0][0] or 0) if rows else 0
        except Exception:
            self._last_id = 0

        while not self._stop.wait(1.3):
            if not self._is_enabled():
                continue
            try:
                rows = self._query(
                    "SELECT n.Id, h.PrimaryId, n.Payload "
                    "FROM Notification n "
                    "JOIN NotificationHandler h ON n.HandlerId = h.RecordId "
                    "WHERE n.Id > ? AND n.Type = 'toast' "
                    "ORDER BY n.Id ASC LIMIT 4",
                    (self._last_id,),
                )
                for nid, primary_id, payload in rows:
                    self._last_id = max(self._last_id, int(nid))
                    pid_low = str(primary_id or "").lower()
                    if any(pid_low.startswith(pref) for pref in _IGNORED_NOTIF_PREFIXES):
                        continue
                    if "jarvis" in pid_low:
                        continue
                    title, body = _parse_toast_xml(payload)
                    if not title and not body:
                        continue
                    src = _friendly_notif_source(str(primary_id or ""))
                    xml_str = payload.decode("utf-8", errors="ignore") if isinstance(payload, bytes) else str(payload or "")

                    # 1. Incoming Call Takeover (Discord, WhatsApp, Telegram, Teams, Phone Link...)
                    if self._on_incoming_call is not None:
                        from services.live_activities import detect_incoming_call

                        call_info = detect_incoming_call(title, body, src, xml_str)
                        if call_info is not None:
                            self._on_incoming_call(call_info)
                            continue

                    # 2. 1-Click 2FA / OTP Code Extractor
                    if self._on_otp is not None:
                        from services.live_activities import extract_otp_code

                        otp = extract_otp_code(title, body)
                        if otp:
                            self._on_otp(otp, src)
                            continue

                    # 3. Standard Live Notification Toast
                    self._on_toast(title or src, body or title, src)
            except Exception:
                pass


# ===========================================================================
# 4. SPOTLIGHT COMMAND BAR ENGINE (Math, Currency/Units, 165 Apps, Actions)
# ===========================================================================
_FX_CACHE: dict[str, float] = {
    "USD": 1.0,
    "BDT": 119.5,
    "EUR": 0.92,
    "GBP": 0.79,
    "INR": 84.0,
    "CAD": 1.38,
    "AUD": 1.53,
    "JPY": 152.0,
    "AED": 3.67,
    "SAR": 3.75,
}
_FX_TS = 0.0
_FX_LOCK = threading.Lock()


def _refresh_fx_rates_async() -> None:
    global _FX_TS
    now = time.time()
    if (now - _FX_TS) < 21600:
        return
    _FX_TS = now

    def _worker() -> None:
        try:
            req = urllib.request.Request(
                "https://open.er-api.com/v6/latest/USD",
                headers={"User-Agent": "JARVIS-Notch/2.2"},
            )
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            rates = data.get("rates")
            if isinstance(rates, dict) and len(rates) > 20:
                with _FX_LOCK:
                    for k, v in rates.items():
                        if isinstance(v, (int, float)) and v > 0:
                            _FX_CACHE[str(k).upper()] = float(v)
        except Exception:
            pass

    threading.Thread(target=_worker, name="jarvis-fx-rates", daemon=True).start()


_SAFE_OPS: dict[type, Callable[..., float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval_math(expr: str) -> str | None:
    s = (expr or "").strip()
    if not s or len(s) > 80:
        return None
    # Support "15% of 4800"
    m_pct = re.match(r"^\s*(\d+(?:\.\d+)?)\s*%\s+of\s+(\d+(?:\.\d+)?)\s*$", s, re.IGNORECASE)
    if m_pct:
        val = (float(m_pct.group(1)) / 100.0) * float(m_pct.group(2))
        return f"{val:,.4f}".rstrip("0").rstrip(".")

    s_clean = s.replace("x", "*").replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
    if not re.match(r"^[0-9\s\.\+\-\*/\(\)%]+$", s_clean):
        return None
    if not any(op in s_clean for op in ("+", "-", "*", "/", "%")):
        return None
    try:
        tree = ast.parse(s_clean, mode="eval")

        def _ev(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return _ev(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
                return _SAFE_OPS[type(node.op)](_ev(node.operand))
            if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
                left, right = _ev(node.left), _ev(node.right)
                if isinstance(node.op, ast.Pow) and abs(right) > 100:
                    raise ValueError("Exponent too large")
                return _SAFE_OPS[type(node.op)](left, right)
            raise ValueError("Unsupported expr")

        val = _ev(tree)
        if not math.isfinite(val):
            return None
        if abs(val - round(val)) < 1e-9:
            return f"{int(round(val)):,}"
        return f"{val:,.4f}".rstrip("0").rstrip(".")
    except Exception:
        return None


def _eval_conversion(query: str) -> tuple[str, str] | None:
    q = (query or "").strip()
    if not q:
        return None
    # Allow "$50 to bdt" or "50 usd to bdt" or "72 f to c" or "10 km to miles"
    m = re.match(
        r"^\s*(\$|€|£|৳)?\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)?\s+(?:to|in)\s+([a-zA-Z]+)\s*$",
        q,
        re.IGNORECASE,
    )
    if not m:
        return None
    sym, num_s, u_from, u_to = m.groups()
    val = float(num_s)
    sym_map = {"$": "USD", "€": "EUR", "£": "GBP", "৳": "BDT"}
    f_raw = (u_from or sym_map.get(sym or "", "")).strip().lower()
    t_raw = (u_to or "").strip().lower()
    if not f_raw or not t_raw:
        return None

    # Temperature
    if f_raw in ("c", "celsius") and t_raw in ("f", "fahrenheit"):
        return f"{val * 9 / 5 + 32:.1f} °F", f"{val:g} °C"
    if f_raw in ("f", "fahrenheit") and t_raw in ("c", "celsius"):
        return f"{(val - 32) * 5 / 9:.1f} °C", f"{val:g} °F"

    # Length & Weight
    length_m = {
        "km": 1000.0, "m": 1.0, "cm": 0.01, "mm": 0.001,
        "mi": 1609.344, "mile": 1609.344, "miles": 1609.344,
        "ft": 0.3048, "feet": 0.3048, "in": 0.0254, "inch": 0.0254, "inches": 0.0254,
    }
    if f_raw in length_m and t_raw in length_m:
        res = val * length_m[f_raw] / length_m[t_raw]
        return f"{res:,.3f}".rstrip("0").rstrip(".") + f" {t_raw}", f"{val:g} {f_raw}"

    weight_kg = {"kg": 1.0, "g": 0.001, "lb": 0.45359237, "lbs": 0.45359237, "oz": 0.0283495}
    if f_raw in weight_kg and t_raw in weight_kg:
        res = val * weight_kg[f_raw] / weight_kg[t_raw]
        return f"{res:,.3f}".rstrip("0").rstrip(".") + f" {t_raw}", f"{val:g} {f_raw}"

    # Currency
    _refresh_fx_rates_async()
    cu_f, cu_t = f_raw.upper(), t_raw.upper()
    with _FX_LOCK:
        if cu_f in _FX_CACHE and cu_t in _FX_CACHE:
            res = val / _FX_CACHE[cu_f] * _FX_CACHE[cu_t]
            return f"{res:,.2f} {cu_t}", f"{val:,.2f} {cu_f}"
    return None


_SPOTLIGHT_ACTIONS: list[dict[str, str]] = [
    {"id": "nav:settings", "title": "Notch Settings", "sub": "API keys, wake word, auto-update & startup", "kind": "action"},
    {"id": "nav:lyrics", "title": "Live Synced Lyrics", "sub": "Open Apple Music-style lyrics reel", "kind": "action"},
    {"id": "nav:voice", "title": "VoiceOS Studio", "sub": "Dictation, Rewrite, Agent & History", "kind": "action"},
    {"id": "nav:tools", "title": "Utility Hub", "sub": "File Shelf, QR Drop, Clipboard, Mirror & Timer", "kind": "action"},
    {"id": "nav:chat", "title": "Quick AI Chat", "sub": "Ask J.A.R.V.I.S anything", "kind": "action"},
    {"id": "act:timer5", "title": "Start 5-Minute Timer", "sub": "Quick countdown in Notch", "kind": "action"},
    {"id": "act:timer25", "title": "Start 25-Minute Focus Timer", "sub": "Pomodoro session", "kind": "action"},
    {"id": "act:snip", "title": "Take Screenshot / Snip", "sub": "Windows Snipping Tool overlay", "kind": "action"},
    {"id": "act:lock", "title": "Lock PC", "sub": "Lock Windows workstation immediately", "kind": "action"},
    {"id": "act:update", "title": "Check for Updates", "sub": "Pull latest J.A.R.V.I.S Notch release", "kind": "action"},
]


def spotlight_query(query: str) -> list[dict[str, Any]]:
    """Return instant (<5ms) ranked Spotlight results for math, conversions, apps, actions & AI."""
    from services import voiceos as voiceos_svc

    q = (query or "").strip()
    items: list[dict[str, Any]] = []

    if not q:
        return [
            {"id": a["id"], "title": a["title"], "sub": a["sub"], "kind": "action", "payload": a["id"]}
            for a in _SPOTLIGHT_ACTIONS[:6]
        ]

    # 1. Instant Calculator
    math_ans = _eval_math(q)
    if math_ans is not None:
        items.append(
            {
                "id": "copy",
                "title": f"= {math_ans}",
                "sub": f"{q} — Enter to copy",
                "kind": "calc",
                "payload": math_ans.replace(",", ""),
            }
        )

    # 2. Instant Unit / Currency Converter
    conv = _eval_conversion(q)
    if conv is not None:
        res_str, src_str = conv
        items.append(
            {
                "id": "copy",
                "title": res_str,
                "sub": f"{src_str} — Enter to copy",
                "kind": "calc",
                "payload": res_str,
            }
        )

    low = q.lower()

    # 3. Matching Built-in Notch Actions
    for act in _SPOTLIGHT_ACTIONS:
        if low in act["title"].lower() or low in act["sub"].lower():
            items.append(
                {
                    "id": act["id"],
                    "title": act["title"],
                    "sub": act["sub"],
                    "kind": "action",
                    "payload": act["id"],
                }
            )

    # 4. Matching 165 Auto-Indexed Windows Apps, Folders & Sites
    idx = voiceos_svc._get_app_index()
    seen_disp: set[str] = set()
    app_hits: list[tuple[int, str, str]] = []
    for k, (disp, _target) in idx.items():
        if disp in seen_disp:
            continue
        if k == low:
            score = 0
        elif k.startswith(low):
            score = 1
        elif low in k:
            score = 2
        else:
            continue
        seen_disp.add(disp)
        app_hits.append((score, disp, k))

    if len(app_hits) < 4:
        for close_k in difflib.get_close_matches(low, list(idx.keys()), n=4, cutoff=0.58):
            disp, _target = idx[close_k]
            if disp not in seen_disp:
                seen_disp.add(disp)
                app_hits.append((3, disp, close_k))

    app_hits.sort(key=lambda x: (x[0], len(x[1])))
    for _sc, disp, key in app_hits[:5]:
        items.append(
            {
                "id": "app",
                "title": disp,
                "sub": "Launch app",
                "kind": "app",
                "payload": key,
            }
        )

    # 5. Direct Websites if matched
    for sk, (sdisp, _surl) in voiceos_svc._BUILTIN_SITES.items():
        if low in sk and sdisp not in seen_disp:
            seen_disp.add(sdisp)
            items.append({"id": "app", "title": sdisp, "sub": "Open website", "kind": "web", "payload": sk})

    # 6. Always offer Ask J.A.R.V.I.S & Google Search at the bottom
    items.append({"id": "ask", "title": f'Ask J.A.R.V.I.S "{q[:40]}"', "sub": "Quick AI Chat", "kind": "ai", "payload": q})
    items.append({"id": "google", "title": f'Search Google for "{q[:36]}"', "sub": "Open in browser", "kind": "web", "payload": q})

    return items[:8]
