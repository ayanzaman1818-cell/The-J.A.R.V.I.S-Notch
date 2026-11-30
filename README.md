# The J.A.R.V.I.S Notch

> [!IMPORTANT]
> **MAJOR RELEASE — 100% NATIVE RUST NOTCH REWRITE (`v2.0`)**
>
> We completely ripped out the old Python + PySide6 notch (**13,800+ lines deleted**) and **rebuilt the entire Dynamic Island desktop notch from scratch in pure native Rust** (`jarvis-notch.exe` + `jarvis_native.dll`)!
>
> | Metric | Old Python + PySide6 Notch | New 100% Rust Notch |
> | :--- | :--- | :--- |
> | **Private RAM** | ~280–360 MB | **10.85 MB** *(~96% reduction)* |
> | **Working Set RAM** | ~280–360 MB | **13.54 MB** |
> | **Binary Size** | ~180 MB Qt / PySide6 runtime | **760.5 KB** standalone `.exe` |
> | **Renderer** | Python + PySide6 `QPainter` | Native Win32 `UpdateLayeredWindow` + `tiny-skia` + `ab_glyph` (60fps) |
> | **Audio & Telemetry** | Python `ctypes` + PowerShell spawns | Native Rust COM WASAPI (`CoreAudioEngine`) + Win32 `SystemMonitor` |

A Dynamic Island–inspired **Windows Desktop Notch & AI Command Hub**, powered by our own custom fine-tuned **[JARVIS-Qwen-7B (`AyanZaman19/jarvis-qwen-7b-gguf`)](https://huggingface.co/AyanZaman19/jarvis-qwen-7b-gguf)** local model via LM Studio + **Google Gemini / Gemma** cloud fallback, with full Telegram, PC control, and Composio integrations.

Featuring solid pitch-black (`#07080b`) borderless aesthetics with curved concave Dynamic Island ears, bundled Apple **SF Pro Display** typography, custom hand-drawn `tiny-skia` vector graphics (zero Windows emojis), and silky zero-bounce `OutCubic` morphing animations.

---

## Custom Fine-Tuned Model: JARVIS-Qwen-7B

We trained and fine-tuned our own dedicated local LLM specifically for **The J.A.R.V.I.S Notch** using QLoRA + Unsloth and published both the model and dataset openly under **Apache 2.0**:

- **Model (4-bit `Q4_K_M` GGUF for LM Studio):** [`AyanZaman19/jarvis-qwen-7b-gguf`](https://huggingface.co/AyanZaman19/jarvis-qwen-7b-gguf)
- **Custom Dataset:** [`AyanZaman19/jarvis-notch-dataset`](https://huggingface.co/datasets/AyanZaman19/jarvis-notch-dataset)
- **Built-In Everywhere:** Available as the default 1-click preset (**`JARVIS Qwen 7B (Custom)`**) in both the **Notch Top-Bar Model Switcher** and the **Telegram `/model` menu**, with native tool calling, automatic Gemini Vision Bridge for screen inspection, KV-prefix caching, and dry British J.A.R.V.I.S. wit.

---

## Highlights

### Native Rust Dynamic Island Idle Notch & Live Pop-Outs (`jarvis-notch.exe`)
- **Pure Rust 60fps Renderer**: Borderless `#07080b` Win32 `UpdateLayeredWindow` canvas powered by `tiny-skia` vector paths and lazy `ab_glyph` Apple SF Pro Display rasterization — running at **~11 MB Private RAM**.
- **Live Music Island & Hover Controls**: Displays the active song title with real-time 60fps WASAPI 6-bar glowing visualizer driven directly by Rust CoreAudio (`IAudioMeterInformation`), hover mini-controls (Previous / Play-Pause / Next), and mouse-wheel volume adjustment.
- **Dual-Voice Active Call HUD**: Detects Discord, Google Meet, Zoom, Teams, and WhatsApp calls natively via Win32 `EnumWindows` + active CoreAudio capture sessions, rendering live dual Green/Orange voice bars with 1-click hardware **Mute Mic** toggle.
- **Live Orange Timer & iPhone 3-Dial Wheel**: Anti-clockwise 1:1 synced orange timer dial in idle/hover (with 1-click `×` cancel), interactive iPhone-style 3-wheel picker (`H / M / S`) with subtle wheel ticks, and a full Timer Finished takeover with chime.
- **Live Volume HUD, Lock Keys, Battery, Network & Bluetooth**: Instant native pop-outs for OS volume changes, Caps/Num Lock, battery/charging state, network status, and zero-PowerShell native Win32 Bluetooth device discovery (`jarvis_native.dll`).
- **Smart Fullscreen Auto-Hide & Title-Bar Dodge**: Automatically hides during fullscreen apps/games and tucks away when your mouse approaches browser tabs underneath.

### Wide DockBar PC Dashboard (`Ctrl + /` or Click Notch)
- **Now Playing & Synced Live Lyrics**: Track info, custom monochrome vector transport controls, and 1-click **Synced Live Lyrics (`lrclib.net`)**.
- **Calendar, 12h Clock & Live Weather**: Live 12-hour clock, 7-day calendar strip, and custom vector live weather badge (Open-Meteo).
- **Native System Monitor & Volume Slider**: Real-time Rust Win32 CPU, RAM, and Disk usage bars plus a 1:1 CoreAudio master volume slider.
- **Quick Bar & Persistent Scratchpad Notes**: 1-click **Timer**, **Lyrics**, **Notes** (auto-saved to `.cache/notch_scratchpad.txt`), and **Quick Chat** with Model Switcher.

### Hybrid AI Brain & Automation
- **Local + Cloud Hybrid Router (`brain/gemini.py`)**: Instant switching between `JARVIS-Qwen-7B` (LM Studio), `Gemma 4 26B`, and `Gemini` models, with static KV-cacheable prompts, zero-tool chat fastpath, and Automatic Gemini Vision Bridge when asking about your screen.
- **Composio Universal Connections Hub**: Connect Gmail, Google Calendar, Google Drive, and more.
- **Live Hot-Reload**: `main.py` watches `.py` and `.env` files, syntax-checks changes with `py_compile`, and hot-restarts JARVIS in place automatically.

---

## Requirements

- **Windows 10 / 11** (for Win32 `UpdateLayeredWindow`, CoreAudio WASAPI, and GSMTC media timeline)
- **Python 3.12+** (for the JARVIS AI brain, Telegram bot, and local notch bridge)
- **Rust toolchain (`cargo`)** (only needed to compile `native/jarvis_notch` & `native/jarvis_ffi`)
- **Optional**: [LM Studio](https://lmstudio.ai/) running locally (`http://127.0.0.1:1234/v1`) and/or a **Google Gemini API key**
- **Optional**: Telegram Bot token (for mobile companion control)

---

## Quick Start

### 1. Clone the repository

```powershell
git clone https://github.com/ayanzaman1818-cell/The-J.A.R.V.I.S-Notch.git
cd The-J.A.R.V.I.S-Notch
```

### 2. Build the Native Rust Notch & Core DLL

```powershell
cargo build --release --manifest-path native\Cargo.toml
```

This compiles both `native\target\release\jarvis-notch.exe` (~760 KB) and `native\target\release\jarvis_native.dll` (~235 KB).

### 3. Create a virtual environment & install Python dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure `.env`

```powershell
Copy-Item .env.example .env
```

Edit `.env` with your preferred provider and optional integrations (never commit `.env`):

```dotenv
# Enable the Native Rust Dynamic Island Notch
DESKTOP_OVERLAY_ENABLED=true

# Primary LLM (Custom JARVIS-Qwen-7B via LM Studio or Google Gemini)
LLM_MODEL=lmstudio:jarvis-qwen-7b
LLM_FALLBACK_MODEL=gemini-3.5-flash-lite
LOCAL_LLM_BASE_URL=http://127.0.0.1:1234/v1
LOCAL_LLM_MAX_TOKENS=384

# Google Gemini (Cloud / Fallback + Vision Bridge)
GEMINI_API_KEY=

# Telegram Companion Bot (Optional)
TELEGRAM_BOT_TOKEN=
OWNER_ID=

# Assistant Identity & Locale
USER_NAME=Sir
LOCATION=Dhaka
TIMEZONE=Asia/Dhaka

# Voice (Silent text replies by default)
VOICE_CHAT_DEFAULT=false
TTS_VOICE=en-GB-RyanNeural

# Optional Integrations
GROQ_API_KEY=
COMPOSIO_API_KEY=
```

### 5. Run JARVIS

```powershell
py main.py
```

`main.py` starts the JARVIS brain, launches the local HTTP state bridge (`127.0.0.1:18765`), and automatically spawns `jarvis-notch.exe`. To launch silently in the background on Windows login, use [start_jarvis_hidden.vbs](start_jarvis_hidden.vbs).

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + /` | Toggle the Rust PC Dashboard Notch |
| `Esc` | Collapse the Notch back to Idle |

---

## Project Structure

- `native/jarvis_notch/` — Standalone 100% Rust Dynamic Island UI (`main.rs`, `draw.rs`, `font.rs`, `bridge.rs`) → `jarvis-notch.exe`
- `native/jarvis_core/` & `native/jarvis_ffi/` — Native Rust CoreAudio WASAPI, Win32 system monitor, Bluetooth, battery, and memory trimmer → `jarvis_native.dll`
- `services/notch_api.py` — Lightweight stdlib HTTP bridge (`127.0.0.1:18765`) connecting the Python AI brain to `jarvis-notch.exe`
- `services/native_bridge.py` — `ctypes` bindings into `jarvis_native.dll`
- `services/media_timeline.py` — Zero-dependency Windows GSMTC live media timeline & seek bridge
- `brain/gemini.py` — Hybrid Local LM Studio (`JARVIS-Qwen-7B`) + Google Gemini / Gemma router with KV-cache optimization & Vision Bridge
- `main.py` — Entrypoint, Telegram bot runner, scheduler, and Live Hot-Reload file watcher
- `tools/` — PC control, media transport, web search, memory, reminders, tasks, and Composio tools
- `assets/fonts/` — Bundled `SF Pro Display` and `SF Pro Text` fonts

---

*Coded using Google Gemini as a partner.*
