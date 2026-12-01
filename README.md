# The J.A.R.V.I.S Notch

> [!IMPORTANT]
> **MAJOR RELEASE (`v2.0`) — THE ENTIRE NOTCH HAS BEEN REBUILT 100% IN NATIVE RUST!**
>
> We completely removed the old Python + PySide6 notch (**13,800+ lines deleted**) and **rebuilt the entire Dynamic Island desktop notch from the ground up in Rust** — powered by **Tauri Core (`tao` + `wry` GPU WebView2)** + our native **`jarvis_core` Rust Win32 / CoreAudio / WASAPI Loopback DSP engine**.
>
> | Metric | Old Python + PySide6 Notch | New `v2.0` Rust GPU Notch |
> | :--- | :--- | :--- |
> | **Rust Host Private RAM** | ~280–360 MB (PySide6 + Qt) | **5.05 MB** *(15.47 MB Working Set)* |
> | **Standalone Binary** | ~180 MB Qt / PySide6 runtime | **654.5 KB** (`jarvis-notch.exe`) + **235.5 KB** (`jarvis_native.dll`) |
> | **Rendering & Typography** | CPU `QPainter` | **60/120fps GPU DirectComposition** + DirectWrite ClearType **SF Pro Display** |
> | **Audio Analysis** | Scalar peak polling | **Live Rust WASAPI Loopback 3-Band DSP** (`Bass` / `Vocals` / `Treble`) |
> | **Hot-Reload** | Python `.py` only | **Python + Lock-Free Shadow-Copy Rust Binary Hot-Reload** |

A Dynamic Island–inspired **Windows 11 Desktop Notch & AI Command Hub**, powered by our own custom fine-tuned **[JARVIS-Qwen-7B (`AyanZaman19/jarvis-qwen-7b-gguf`)](https://huggingface.co/AyanZaman19/jarvis-qwen-7b-gguf)** local model via LM Studio + **Google Gemini / Gemma** cloud fallback, with full Telegram, PC control, and Composio integrations.

Designed around pure pitch-black (`#07080b`) borderless concave Dynamic Island geometry (zero outer halo), bundled Apple **SF Pro Display** typography, 100% custom vector SVG icons (zero Windows emojis), silky zero-bounce quintic morphing, and automatic per-pixel click-through around the notch.

---

## Custom Fine-Tuned Model: JARVIS-Qwen-7B

We trained and fine-tuned our own dedicated local LLM specifically for **The J.A.R.V.I.S Notch** using QLoRA + Unsloth and published both the model and dataset openly under **Apache 2.0**:

- **Model (4-bit `Q4_K_M` GGUF for LM Studio):** [`AyanZaman19/jarvis-qwen-7b-gguf`](https://huggingface.co/AyanZaman19/jarvis-qwen-7b-gguf)
- **Custom Dataset:** [`AyanZaman19/jarvis-notch-dataset`](https://huggingface.co/datasets/AyanZaman19/jarvis-notch-dataset)
- **Built-In & Speed-Optimized:** Default 1-click preset (**`JARVIS Qwen 7B (Custom)`**) in both the **Notch Chat Model Dropdown** and the **Telegram `/model` menu**, featuring:
  - **100% Static KV-Prefix Cache System Prompt** (instant prompt cache reuse in LM Studio)
  - **Zero-Tool Chat Fastpath** (skips ~400–800 tool-schema tokens on normal conversation)
  - **Persistent HTTP Connection Pooling** & configurable `LOCAL_LLM_MAX_TOKENS`
  - **Automatic Gemini Vision Bridge** when asking about your screen or dropped images

---

## What's New & Full Feature Set (28 Dynamic Island States)

### Real-Time Rust WASAPI Loopback 3-Band Audio Engine
- Captures live system PCM audio natively in Rust (`AUDCLNT_STREAMFLAGS_LOOPBACK`) and runs a pink-noise-calibrated perceptual dB crossover filterbank (`Bass 20–190 Hz`, `Vocals/Mids 190–2400 Hz`, `Treble/Air 2.4 kHz+`) at **60fps** with near-zero CPU.
- **Living Moving Album-Cover Mesh Gradient**: Extracts a vibrant 3-color palette from the playing song's lossless cover art and animates 3 slow, liquid radial orbs strictly clipped inside the `#07080b` notch silhouette — swelling and flowing smoothly with kicks, vocals, and treble shimmer (especially lush on the **Lyrics** screen).
- **True 3-Band 6-Bar Spectrum Visualizer**: Bars 1–2 react to Bass/Kicks, Bars 3–4 to Vocals/Mids, and Bars 5–6 to Treble/Hi-Hats, tinted with the album cover palette.

### All 19 Idle & Hover Micro-Pill States
- **Idle / Hover Music Pill**: Lossless Windows GSMTC superellipse squircle album art, **song-title-only marquee** with soft edge fade masks, album-tinted progress hairline, live 6-bar spectrum visualizer, hover Prev / Play-Pause / Next controls, scroll-to-adjust volume, middle-click Play/Pause, and right-click Next Track.
- **Combined Music + Timer Pill**: Seamlessly expands to show both active music and a live orange countdown timer side-by-side (with 1-click `×` cancel on hover).
- **Dual-Voice Active Call HUD**: Detects Discord, Google Meet, Zoom, Teams, and WhatsApp calls natively via Win32 + CoreAudio, displaying live Green (your mic) + Orange (remote caller) bars, call duration, and a 1-click hardware **Mute Mic** button on hover.
- **Live System Pop-Outs**: OS Volume & Display Brightness HUDs, Caps/Num Lock pills, native Win32 **Color Picker (`#HEX`)** copied swatch pill, Charging / Low Battery pulse, Wi-Fi reconnect / offline status, zero-PowerShell native Win32 Bluetooth connect/disconnect pills, live **Downloads** progress ring (with emerald completion flash), and glowing orange Mic / green Camera privacy dots.
- **Smart Fullscreen Auto-Hide & 3px Title-Bar Dodge**: Automatically hides during fullscreen games/videos and tucks into a 3px micro-strip when your cursor approaches browser tabs underneath.

### All 8 Expanded GPU Pages
1. **Wide DockBar PC Dashboard (`Ctrl + /` or Click Notch)**:
   - **Now Playing Card** (with 20s pause-grace retraction): `86×86` lossless squircle album cover + player badge (Spotify, Apple Music, YouTube Music, YouTube, SoundCloud), click cover for **Live Lyrics**, right-click to focus the music app (even from system tray), monochrome transport controls, and interactive GSMTC scrub/seek bar.
   - **Calendar, 12h Clock, Live Weather & Quick Bar**: Month header, crisp vector Weather badge (Open-Meteo), 12-hour clock, 7-day strip (3-letter bold today + blue date + red Saturday), 4 tinted quick pills (**Timer**, **Mirror**, **Snip**, **Focus**), and upcoming task/reminder row.
   - **Native System Monitor**: Real-time Rust Win32 `CPU`, `RAM`, and `DISK` bars with custom vector icons.
   - **Borderless iOS Control Center Volume Capsule & Audio Switcher**: Smooth vertical frosted glass volume lever with live hover `%` readout + clickable speaker button opening an inline **1-Click Windows Audio Output Device Switcher** (Headphones / Speakers / Bluetooth).
   - **Action Rail**: Quick Chat, Utility Hub, Connections Hub, and **Pin Notch** lock toggle.
2. **Apple Music–Style Vertical Scrolling Lyrics Reel**:
   - Full-song vertical scrolling lyric reel (`lrclib.net`) that glides smoothly upward (`620ms` quintic ease) to center the active sung line in pure white with an album-tinted vocal glow, soft top/bottom fade masks, click-any-line to seek, `-0.5s / +0.5s` sync offset controls, and inline seek/transport controls over the moving 3-orb album mesh gradient.
3. **Apple-Grade Borderless Quick Chat**:
   - Interactive frosted **Model Selector Dropdown** (`JARVIS Qwen 7B`, `LM Studio Auto`, `Gemma 4 26B`, `Gemini 3.5 Lite`, `Gemini 3.8`).
   - Centered hero empty state with **4 vector-icon 1-click starter chips** (`Inspect screen`, `Daily briefing`, `PC health`, `Tech news`).
   - Rich formatted Markdown bubbles (**bold**, *italic*, inline `` `code` ``, code blocks), hover **Copy** button, animated 3-dot thinking indicator, and a unified glass composer bar with inline **Screen-See** toggle, **Voice Orb** shortcut, and glowing Send arrow.
4. **4-Tab Utility Hub**:
   - **File Shelf**: Real Windows OS drag-and-drop onto the notch (auto-expands), open/remove file chips, and 1-click **Ask AI** (Gemini Vision / file analysis).
   - **Clipboard History**: Tracks your last 8 copied snippets with 1-click Copy and Ask AI.
   - **Quick Webcam Mirror**: Live horizontally-mirrored squircle `<video>` preview with Ring Light toggle — automatically stops camera tracks the instant you close or switch tabs.
   - **iPhone 3-Dial Timer & Quick Tools**: Interactive `H:M:S` wheel with `.wav` tick audio, `5m/10m/15m/25m/45m` presets, native Win32 **Color Picker (`#HEX` Eyedropper)**, Voice Orb shortcut, and auto-saved **Scratchpad Notes**.
5. **Voice Cloud Orb (`Ctrl + Alt + Space`)**: Animated 60fps GPU audio orb with live mic recording, Whisper transcription, and spoken replies.
6. **Suggestions & Composio Connections Hub**: Live contextual AI suggestion cards + 1-click OAuth for Gmail, Google Calendar, Google Drive, GitHub, Notion, Slack, and more.
7. **Live Notification Toasts**: Source badge, title/body, and 1-click Reply / Dismiss.
8. **Timer Finished Takeover**: Animated ringing bell icon, looping chime, `+1 min` snooze, and Dismiss.

---

## Requirements

- **Windows 10 / 11** (Edge WebView2 Runtime — pre-installed on Windows 11, plus WASAPI & GSMTC)
- **Python 3.12+** (JARVIS AI brain, Telegram bot, and local bridge)
- **Rust MSVC toolchain** (`stable-x86_64-pc-windows-msvc` + Visual Studio C++ Build Tools, only needed to compile `jarvis-notch.exe`)
- **Optional**: [LM Studio](https://lmstudio.ai/) running locally (`http://127.0.0.1:1234/v1`) with `JARVIS-Qwen-7B` and/or a **Google Gemini API key**
- **Optional**: Telegram Bot token (for mobile companion control)

---

## Quick Start

### 1. Clone the repository

```powershell
git clone https://github.com/ayanzaman1818-cell/The-J.A.R.V.I.S-Notch.git
cd The-J.A.R.V.I.S-Notch
```

### 2. Build the Native Rust GPU Notch & Core Engine

```powershell
cargo +stable-x86_64-pc-windows-msvc build --release --manifest-path native\Cargo.toml -p jarvis_notch
```

This builds `native\target\release\jarvis-notch.exe` (~655 KB) with the entire embedded GPU UI and WASAPI Loopback DSP engine.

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
# Enable the Native Rust GPU Dynamic Island Notch
DESKTOP_OVERLAY_ENABLED=true

# Primary LLM (Custom JARVIS-Qwen-7B via LM Studio or Google Gemini)
LLM_MODEL=lmstudio:jarvis-qwen-7b
LLM_FALLBACK_MODEL=gemini-3.5-flash-lite
LOCAL_LLM_BASE_URL=http://127.0.0.1:1234/v1
LOCAL_LLM_MAX_TOKENS=384

# Google Gemini (Cloud / Fallback + Automatic Vision Bridge)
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

`main.py` starts the JARVIS brain, launches the local HTTP state bridge (`127.0.0.1:18765`), and spawns `jarvis-notch.exe` via a lock-free shadow copy (`.cache/jarvis-notch-live.exe`) — so both Python edits AND `cargo build --release` rebuilds **hot-reload live automatically**!

To launch silently in the background on Windows login, use [start_jarvis_hidden.vbs](start_jarvis_hidden.vbs).

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Ctrl + /` | Toggle the Rust PC Dashboard Notch |
| `Ctrl + Alt + Space` | Open / Close Voice Cloud Orb |
| `Esc` | Collapse the Notch back to Idle |

---

## Project Structure

- `native/jarvis_notch/` — Standalone Rust Tauri Core (`tao` + `wry`) GPU Dynamic Island host (`src/main.rs`) + embedded Apple-grade UI (`ui/index.html`, `ui/style.css`, `ui/app.js`) → `jarvis-notch.exe`
- `native/jarvis_core/` & `native/jarvis_ffi/` — Native Rust WASAPI Loopback 3-band DSP (`audio.rs`), CoreAudio volume/mic, Win32 system monitor (`sysinfo.rs`), Bluetooth, battery, and memory trimmer → `jarvis_native.dll`
- `services/notch_api.py` — Lightweight HTTP state bridge (`127.0.0.1:18765`), GSMTC cover art & palette pipeline, and lock-free shadow-copy Rust binary hot-reload watchdog
- `services/notch_extras.py` & `services/clock_tracker.py` — Synced LRC lyrics reel, Weather, Privacy (Mic/Cam), Downloads watcher, Brightness HUD, Audio Output Switcher, and Windows Clock tracker
- `services/media_timeline.py` — Zero-dependency Windows GSMTC live media timeline & seek bridge
- `brain/gemini.py` — Hybrid Local LM Studio (`JARVIS-Qwen-7B`) + Google Gemini / Gemma router with static KV-prefix caching, zero-tool chat fastpath & Vision Bridge
- `main.py` — Entrypoint, Telegram bot runner, scheduler, and Live Hot-Reload file watcher
- `tools/` — PC control, media transport, web search, memory, reminders, tasks, and Composio tools
- `assets/fonts/` — Bundled `SF Pro Display` and `SF Pro Text` fonts

---

*Coded using Google Gemini as a partner.*
