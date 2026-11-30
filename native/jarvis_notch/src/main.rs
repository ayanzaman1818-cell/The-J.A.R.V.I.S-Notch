//! Full Standalone Native Rust Dynamic Island Notch (`jarvis-notch.exe`).
//!
//! Replaces PySide6 completely with ~5-12 MB RAM using Win32 `UpdateLayeredWindow` + `tiny-skia` + `fontdue` (bundled SF Pro).
//! - Solid pitch-black (`#07080b`) borderless silhouette, zero outer blue glow, zero Windows emojis.
//! - Smooth, steady `OutCubic` / `OutQuart` transitions everywhere (zero overshoot/bounce).
//! - Fullscreen auto-hide, smart title-bar dodge, 60fps WASAPI music & dual-voice call visualizers,
//!   Wide PC Dashboard, iPhone 3-dial Timer wheel + Timer Finished takeover, Synced Lyrics, Notes, and Quick Chat.

#![cfg(windows)]
#![windows_subsystem = "windows"]

mod bridge;
mod draw;
mod font;

use std::mem::{size_of, zeroed};
use std::path::PathBuf;
use std::ptr::{null, null_mut};
use std::time::{Duration, Instant};

use jarvis_core::audio::{is_mic_capture_active, CoreAudioEngine};
use jarvis_core::sysinfo::{detect_call_app, play_wav_async, send_media_action, SystemMetrics, SystemMonitor};
use jarvis_core::{
    get_battery_info, get_lock_keys_mask, get_network_info, is_primary_monitor_fullscreen,
    list_connected_bluetooth_devices, trim_process_working_set,
};
use tiny_skia::Pixmap;
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, SIZE, SYSTEMTIME, WPARAM};
use windows_sys::Win32::Graphics::Gdi::{
    CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC, SelectObject,
    AC_SRC_ALPHA, AC_SRC_OVER, BI_RGB, BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, DIB_RGB_COLORS,
    HBITMAP, HDC, HGDIOBJ,
};
use windows_sys::Win32::Media::{timeBeginPeriod, timeEndPeriod};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::System::SystemInformation::GetLocalTime;
use windows_sys::Win32::UI::HiDpi::{
    GetDpiForSystem, SetProcessDpiAwarenessContext, DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2,
};
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, RegisterHotKey, UnregisterHotKey, MOD_CONTROL, VK_BACK, VK_ESCAPE,
    VK_LBUTTON, VK_OEM_2, VK_RETURN,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DispatchMessageW, GetCursorPos, GetMessageW,
    GetSystemMetrics, KillTimer, PostQuitMessage, RegisterClassW, SetForegroundWindow, SetTimer,
    ShowWindow, TranslateMessage, UpdateLayeredWindow, CS_HREDRAW, CS_VREDRAW, MSG, SM_CXSCREEN,
    SW_HIDE, SW_SHOW, SW_SHOWNOACTIVATE, ULW_ALPHA, WM_CHAR, WM_DESTROY, WM_HOTKEY, WM_KEYDOWN,
    WM_LBUTTONUP, WM_MBUTTONUP, WM_MOUSEWHEEL, WM_RBUTTONUP, WM_TIMER, WNDCLASSW, WS_EX_LAYERED,
    WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_POPUP,
};

use crate::bridge::{BridgeState, JarvisBridge};
use crate::draw::{
    clear_transparent, dpi_scale, draw_6bar_visualizer, draw_ambient_glow, draw_calendar_icon,
    draw_cover_art, draw_cpu_icon, draw_disk_icon, draw_line, draw_lyrics_icon, draw_media_glyph,
    draw_notch_silhouette, draw_phone_icon, draw_ram_icon, draw_speaker_icon, draw_system_icon,
    draw_timer_icon, draw_weather_icon, fill_circle, fill_rounded_rect, set_dpi_scale,
};
use crate::font::{Align, FontEngine, Weight};

const CANVAS_W: u32 = 880;
const CANVAS_H: u32 = 400;
const TIMER_ID: usize = 1;
const HOTKEY_DASHBOARD: i32 = 101;

#[derive(Clone, Copy, PartialEq, Eq)]
enum ViewMode {
    Tucked,
    Idle,
    Hover,
    IdleMusic,
    HoverMusic,
    IdleTimer,
    HoverTimer,
    IdleCall,
    HoverCall,
    HudVolume,
    LockKey,
    Battery,
    Network,
    Bluetooth,
    Dashboard,
    DashboardMusic,
    TimerWheel,
    TimerDone,
    Lyrics,
    Notes,
    Chat,
}

impl ViewMode {
    fn is_expanded(self) -> bool {
        matches!(
            self,
            ViewMode::Dashboard
                | ViewMode::DashboardMusic
                | ViewMode::TimerWheel
                | ViewMode::TimerDone
                | ViewMode::Lyrics
                | ViewMode::Notes
                | ViewMode::Chat
        )
    }

    fn size(self) -> (f32, f32) {
        match self {
            ViewMode::Tucked => (76.0, 3.0),
            ViewMode::Idle => (96.0, 7.0),
            ViewMode::Hover => (176.0, 22.0),
            ViewMode::IdleMusic => (236.0, 24.0),
            ViewMode::HoverMusic => (268.0, 26.0),
            ViewMode::IdleTimer => (156.0, 24.0),
            ViewMode::HoverTimer => (236.0, 36.0),
            ViewMode::IdleCall => (182.0, 25.0),
            ViewMode::HoverCall => (226.0, 34.0),
            ViewMode::HudVolume => (208.0, 26.0),
            ViewMode::LockKey => (128.0, 22.0),
            ViewMode::Battery => (188.0, 25.0),
            ViewMode::Network => (176.0, 25.0),
            ViewMode::Bluetooth => (236.0, 26.0),
            ViewMode::Dashboard => (582.0, 142.0),
            ViewMode::DashboardMusic => (796.0, 146.0),
            ViewMode::TimerWheel => (460.0, 222.0),
            ViewMode::TimerDone => (428.0, 76.0),
            ViewMode::Lyrics => (568.0, 206.0),
            ViewMode::Notes => (520.0, 212.0),
            ViewMode::Chat => (556.0, 348.0),
        }
    }
}

#[derive(Clone)]
struct HitZone {
    x: f32,
    y: f32,
    w: f32,
    h: f32,
    action: String,
}

impl HitZone {
    fn contains(&self, px: f32, py: f32) -> bool {
        px >= self.x && px <= self.x + self.w && py >= self.y && py <= self.y + self.h
    }
}

struct NotchApp {
    hwnd: HWND,
    screen_w: i32,
    pixmap: Pixmap,
    fonts: FontEngine,
    audio: CoreAudioEngine,
    sysmon: SystemMonitor,
    metrics: SystemMetrics,
    bridge: JarvisBridge,
    cached_bridge: BridgeState,

    mode: ViewMode,
    cur_w: f32,
    cur_h: f32,
    start_w: f32,
    start_h: f32,
    target_w: f32,
    target_h: f32,
    anim_start: Instant,
    anim_dur_ms: f32,

    hits: Vec<HitZone>,
    mouse_x: f32,
    mouse_y: f32,
    prev_lbtn_down: bool,
    fullscreen_hidden: bool,
    tucked_dodge: bool,

    // Timings
    last_fs_check: Instant,
    last_slow_check: Instant,
    last_bt_check: Instant,
    last_trim_check: Instant,
    last_chime: Instant,

    // Visualizers
    vis_bars: [f32; 6],
    vis_phase: f32,
    call_bars: [f32; 6],
    call_phase: f32,

    // Volume HUD
    last_vol: f32,
    last_muted: bool,
    hud_until: Option<Instant>,

    // Lock keys, Battery, Network, Bluetooth
    prev_lock_mask: Option<u32>,
    lock_label: String,
    lock_on: bool,
    lock_until: Option<Instant>,
    prev_charging: Option<bool>,
    batt_pct: u8,
    batt_charging: bool,
    batt_low: bool,
    batt_until: Option<Instant>,
    prev_online: Option<bool>,
    net_online: bool,
    net_until: Option<Instant>,
    prev_bt: Option<Vec<String>>,
    bt_name: String,
    bt_connected: bool,
    bt_until: Option<Instant>,

    // Call & Privacy
    mic_active: bool,
    call_active: bool,
    call_app: String,
    call_started: Option<Instant>,
    call_muted: bool,

    // Built-in iPhone 3-dial Timer
    wheel_vals: [i32; 3], // [hours, min, sec]
    timer_due: Option<Instant>,
    timer_total_sec: f32,
    timer_label: String,
    focus_mode: bool,

    // Notes & Chat
    notes_text: String,
    chat_input: String,
    chat_last_q: String,
    chat_last_a: String,

    // Decoded HiDPI Squircle Album Cover & Persistent Zero-Alloc GDI Presenter
    cover_seq: u64,
    cover_pixmap: Option<Pixmap>,
    presenter: LayeredPresenter,
    phys_w: u32,
    phys_h: u32,
}

impl NotchApp {
    fn new(hwnd: HWND, screen_w: i32, phys_w: u32, phys_h: u32) -> Self {
        let now = Instant::now();
        let audio = CoreAudioEngine::new();
        let (vol, muted) = audio.master_volume();
        let mut sysmon = SystemMonitor::new();
        let metrics = sysmon.sample();
        let notes_text = std::fs::read_to_string(scratchpad_path()).unwrap_or_default();

        Self {
            hwnd,
            screen_w,
            pixmap: Pixmap::new(phys_w, phys_h).expect("pixmap"),
            fonts: FontEngine::load(),
            audio,
            sysmon,
            metrics,
            bridge: JarvisBridge::start(),
            cached_bridge: BridgeState::default(),
            mode: ViewMode::Idle,
            cur_w: 96.0,
            cur_h: 7.0,
            start_w: 96.0,
            start_h: 7.0,
            target_w: 96.0,
            target_h: 7.0,
            anim_start: now,
            anim_dur_ms: 340.0,
            hits: Vec::with_capacity(32),
            mouse_x: -1.0,
            mouse_y: -1.0,
            prev_lbtn_down: false,
            fullscreen_hidden: false,
            tucked_dodge: false,
            last_fs_check: now,
            last_slow_check: now,
            last_bt_check: now,
            last_trim_check: now,
            last_chime: now,
            vis_bars: [0.15; 6],
            vis_phase: 0.0,
            call_bars: [0.12; 6],
            call_phase: 0.0,
            last_vol: vol,
            last_muted: muted,
            hud_until: None,
            prev_lock_mask: None,
            lock_label: String::new(),
            lock_on: false,
            lock_until: None,
            prev_charging: None,
            batt_pct: 100,
            batt_charging: false,
            batt_low: false,
            batt_until: None,
            prev_online: None,
            net_online: true,
            net_until: None,
            prev_bt: None,
            bt_name: String::new(),
            bt_connected: true,
            bt_until: None,
            mic_active: false,
            call_active: false,
            call_app: String::new(),
            call_started: None,
            call_muted: false,
            wheel_vals: [0, 15, 0],
            timer_due: None,
            timer_total_sec: 900.0,
            timer_label: String::new(),
            focus_mode: false,
            notes_text,
            chat_input: String::new(),
            chat_last_q: String::new(),
            chat_last_a: "Ask J.A.R.V.I.S. anything, Sir.".to_string(),
            cover_seq: 0,
            cover_pixmap: None,
            presenter: LayeredPresenter::new(phys_w, phys_h),
            phys_w,
            phys_h,
        }
    }

    fn set_mode(&mut self, next: ViewMode, dur_ms: f32) {
        if self.mode == next {
            return;
        }
        let was_exp = self.mode.is_expanded();
        self.mode = next;
        let (tw, th) = next.size();
        self.start_w = self.cur_w;
        self.start_h = self.cur_h;
        self.target_w = tw;
        self.target_h = th;
        self.anim_start = Instant::now();
        self.anim_dur_ms = dur_ms;
        if next.is_expanded() && !was_exp {
            unsafe {
                ShowWindow(self.hwnd, SW_SHOW);
                if matches!(next, ViewMode::Chat | ViewMode::Notes) {
                    SetForegroundWindow(self.hwnd);
                }
            }
        }
    }

    fn start_timer(&mut self, secs: u64, label: String) {
        let s = secs.max(1);
        self.timer_total_sec = s as f32;
        self.timer_due = Some(Instant::now() + Duration::from_secs(s));
        self.timer_label = label;
        self.set_mode(ViewMode::IdleTimer, 360.0);
    }

    fn cancel_timer(&mut self) {
        self.timer_due = None;
        self.focus_mode = false;
        self.set_mode(ViewMode::Idle, 340.0);
    }

    fn toggle_dashboard(&mut self) {
        if self.mode.is_expanded() {
            self.set_mode(ViewMode::Idle, 360.0);
        } else {
            let m = if self.cached_bridge.media.playing {
                ViewMode::DashboardMusic
            } else {
                ViewMode::Dashboard
            };
            self.set_mode(m, 380.0);
        }
    }

    fn tick(&mut self) {
        let now = Instant::now();

        // 1. Fullscreen guard every 350ms
        if now.duration_since(self.last_fs_check) >= Duration::from_millis(350) {
            self.last_fs_check = now;
            let is_fs = is_primary_monitor_fullscreen(self.hwnd as isize);
            if is_fs && !self.fullscreen_hidden {
                self.fullscreen_hidden = true;
                self.mode = ViewMode::Idle;
                unsafe { ShowWindow(self.hwnd, SW_HIDE) };
                return;
            } else if !is_fs && self.fullscreen_hidden {
                self.fullscreen_hidden = false;
                unsafe { ShowWindow(self.hwnd, SW_SHOWNOACTIVATE) };
            }
        }
        if self.fullscreen_hidden {
            return;
        }

        // 2. Pull bridge snapshot, decoded squircle album cover, & async chat reply
        self.cached_bridge = self.bridge.snapshot();
        if let Some((seq, png_bytes)) = self.bridge.take_new_cover(self.cover_seq) {
            if let Ok(pm) = Pixmap::decode_png(&png_bytes) {
                self.cover_pixmap = Some(pm);
                self.cover_seq = seq;
            }
        }
        if let Ok(mut rep) = self.bridge.chat_reply.lock() {
            if let Some((q, a)) = rep.take() {
                self.chat_last_q = q;
                self.chat_last_a = a;
            }
        }

        // 3. Volume HUD detection
        let (vol, muted) = self.audio.master_volume();
        if (vol - self.last_vol).abs() > 0.012 || muted != self.last_muted {
            self.last_vol = vol;
            self.last_muted = muted;
            if !self.mode.is_expanded() {
                self.hud_until = Some(now + Duration::from_millis(1800));
            }
        }

        // 4. Lock Keys instant check
        let lmask = get_lock_keys_mask();
        if let Some(prev) = self.prev_lock_mask {
            if lmask != prev {
                let diff = lmask ^ prev;
                if (diff & 1) != 0 {
                    self.lock_label = "CAPS".to_string();
                    self.lock_on = (lmask & 1) != 0;
                } else {
                    self.lock_label = "NUM".to_string();
                    self.lock_on = (lmask & 2) != 0;
                }
                self.lock_until = Some(now + Duration::from_millis(1250));
            }
        }
        self.prev_lock_mask = Some(lmask);

        // 5. Timer expiration -> Timer Finished Takeover + chime!
        if let Some(due) = self.timer_due {
            if now >= due {
                self.timer_due = None;
                self.focus_mode = false;
                self.set_mode(ViewMode::TimerDone, 400.0);
                play_wav_async(&cache_wav("ios_timer_chime.wav"));
                self.last_chime = now;
            }
        }
        if self.mode == ViewMode::TimerDone && now.duration_since(self.last_chime) >= Duration::from_millis(2200) {
            self.last_chime = now;
            play_wav_async(&cache_wav("ios_timer_chime.wav"));
        }

        // 6. Periodic system metrics, battery, network, mic/call (every 1.2s)
        if now.duration_since(self.last_slow_check) >= Duration::from_millis(1200) {
            self.last_slow_check = now;
            self.metrics = self.sysmon.sample();

            let b = get_battery_info();
            if b.present != 0 {
                let chg = b.charging != 0;
                self.batt_pct = b.percent;
                self.batt_charging = chg;
                if let Some(pc) = self.prev_charging {
                    if chg && !pc {
                        self.batt_until = Some(now + Duration::from_millis(3200));
                    }
                }
                self.prev_charging = Some(chg);
                self.batt_low = !chg && b.percent <= 20;
            }

            let n = get_network_info();
            let online = n.online != 0;
            if let Some(po) = self.prev_online {
                if online != po {
                    self.net_online = online;
                    self.net_until = Some(now + Duration::from_millis(if online { 2800 } else { 4000 }));
                }
            }
            self.prev_online = Some(online);

            self.mic_active = is_mic_capture_active();
            if self.mic_active {
                if let Some(app) = detect_call_app() {
                    if !self.call_active {
                        self.call_started = Some(now);
                    }
                    self.call_active = true;
                    self.call_app = app;
                    self.call_muted = self.audio.mic_muted();
                } else {
                    self.call_active = false;
                    self.call_started = None;
                }
            } else {
                self.call_active = false;
                self.call_started = None;
            }
        }

        // 7. Native Bluetooth check every 4.5s (ZERO PowerShell!)
        if now.duration_since(self.last_bt_check) >= Duration::from_millis(4500) {
            self.last_bt_check = now;
            let cur_bt = list_connected_bluetooth_devices();
            if let Some(ref prev) = self.prev_bt {
                if let Some(added) = cur_bt.iter().find(|d| !prev.contains(d)) {
                    self.bt_name = added.clone();
                    self.bt_connected = true;
                    self.bt_until = Some(now + Duration::from_millis(3200));
                } else if let Some(removed) = prev.iter().find(|d| !cur_bt.contains(d)) {
                    self.bt_name = removed.clone();
                    self.bt_connected = false;
                    self.bt_until = Some(now + Duration::from_millis(2600));
                }
            }
            self.prev_bt = Some(cur_bt);
        }

        // 8. Periodic memory trim every 60s when idle
        if !self.mode.is_expanded() && now.duration_since(self.last_trim_check) >= Duration::from_secs(60) {
            self.last_trim_check = now;
            trim_process_working_set();
        }

        // 9. Cursor tracking, Smart Title-Bar Dodge & Click-Outside Collapse (physical px -> logical DIPs)
        let mut pt: POINT = unsafe { zeroed() };
        unsafe { GetCursorPos(&mut pt) };
        let scale = dpi_scale();
        let win_x = (self.screen_w - self.phys_w as i32) / 2;
        self.mouse_x = (pt.x - win_x) as f32 / scale;
        self.mouse_y = pt.y as f32 / scale;

        let lbtn_down = unsafe { (GetAsyncKeyState(VK_LBUTTON as i32) as u16 & 0x8000) != 0 };
        let just_clicked = lbtn_down && !self.prev_lbtn_down;
        self.prev_lbtn_down = lbtn_down;

        let cx = CANVAS_W as f32 * 0.5;
        let dx = (self.mouse_x - cx).abs();
        let inside_notch = dx <= self.cur_w * 0.5 + 16.0 && self.mouse_y >= 0.0 && self.mouse_y <= self.cur_h + 6.0;

        if just_clicked && self.mode.is_expanded() && self.mode != ViewMode::TimerDone && !inside_notch {
            self.set_mode(ViewMode::Idle, 360.0);
        }

        if !self.mode.is_expanded() {
            let in_center = dx <= (self.cur_w * 0.5 + 28.0).max(175.0);
            if in_center && self.mouse_y <= 2.0 {
                self.tucked_dodge = false;
            } else if in_center && (3.0..=56.0).contains(&self.mouse_y) && !inside_notch {
                self.tucked_dodge = true;
            } else if !in_center || self.mouse_y > 58.0 {
                self.tucked_dodge = false;
            }

            let hovered = inside_notch || (in_center && self.mouse_y <= 2.0);
            let desired = if self.hud_until.is_some_and(|u| now < u) {
                ViewMode::HudVolume
            } else if self.lock_until.is_some_and(|u| now < u) {
                ViewMode::LockKey
            } else if self.bt_until.is_some_and(|u| now < u) {
                ViewMode::Bluetooth
            } else if self.net_until.is_some_and(|u| now < u) {
                ViewMode::Network
            } else if self.batt_until.is_some_and(|u| now < u) || self.batt_low {
                ViewMode::Battery
            } else if self.call_active {
                if hovered { ViewMode::HoverCall } else { ViewMode::IdleCall }
            } else if self.timer_due.is_some() {
                if hovered { ViewMode::HoverTimer } else { ViewMode::IdleTimer }
            } else if self.cached_bridge.media.playing {
                if hovered { ViewMode::HoverMusic } else { ViewMode::IdleMusic }
            } else if hovered {
                ViewMode::Hover
            } else if self.tucked_dodge {
                ViewMode::Tucked
            } else {
                ViewMode::Idle
            };

            let dur = if matches!(desired, ViewMode::Hover | ViewMode::HoverMusic | ViewMode::HoverTimer | ViewMode::HoverCall) {
                300.0
            } else {
                360.0
            };
            self.set_mode(desired, dur);
        }

        // 10. 60fps real-dB Music & Dual-Voice Call visualizers
        if self.cached_bridge.media.playing {
            let pk = self.audio.render_peak();
            let lvl = if pk > 1e-4 { ((20.0 * pk.log10() + 42.0) / 42.0).clamp(0.0, 1.0) } else { 0.0 };
            self.vis_phase = (self.vis_phase + 0.12 + lvl * 0.20) % 1000.0;
            let shapes = [0.76f32, 0.94, 1.00, 0.92, 0.82, 0.70];
            let offs = [0.0f32, 1.15, 2.35, 0.75, 1.95, 3.15];
            for i in 0..6 {
                let w = 0.35 + 0.65 * (self.vis_phase * (0.95 + i as f32 * 0.15) + offs[i]).sin().abs();
                let tgt = (lvl * shapes[i] * w).clamp(0.08, 1.0);
                self.vis_bars[i] = if tgt > self.vis_bars[i] {
                    self.vis_bars[i] * 0.38 + tgt * 0.62
                } else {
                    self.vis_bars[i] * 0.72 + tgt * 0.28
                };
            }
        }
        if self.call_active {
            let mpk = if self.call_muted { 0.0 } else { self.audio.capture_peak() };
            let opk = self.audio.render_peak();
            let my_lvl = if mpk > 1e-4 { ((20.0 * mpk.log10() + 42.0) / 42.0).clamp(0.0, 1.0) } else { 0.0 };
            let ot_lvl = if opk > 1e-4 { ((20.0 * opk.log10() + 42.0) / 42.0).clamp(0.0, 1.0) } else { 0.0 };
            self.call_phase = (self.call_phase + 0.12 + my_lvl.max(ot_lvl) * 0.20) % 1000.0;
            let shapes = [0.76f32, 0.96, 1.00, 0.96, 0.88, 0.72];
            let offs = [0.0f32, 1.15, 2.35, 0.75, 1.95, 3.15];
            for i in 0..6 {
                let src = if i < 3 { my_lvl } else { ot_lvl };
                let w = 0.35 + 0.65 * (self.call_phase * (0.95 + i as f32 * 0.15) + offs[i]).sin().abs();
                let tgt = (src * shapes[i] * w).clamp(0.08, 1.0);
                self.call_bars[i] = if tgt > self.call_bars[i] {
                    self.call_bars[i] * 0.38 + tgt * 0.62
                } else {
                    self.call_bars[i] * 0.72 + tgt * 0.28
                };
            }
        }

        // 11. Silky OutCubic morph interpolation (zero overshoot/bounce)
        let elapsed = now.duration_since(self.anim_start).as_secs_f32() * 1000.0;
        let t = (elapsed / self.anim_dur_ms).clamp(0.0, 1.0);
        let ease = 1.0 - (1.0 - t).powi(3);
        self.cur_w = self.start_w + (self.target_w - self.start_w) * ease;
        self.cur_h = self.start_h + (self.target_h - self.start_h) * ease;

        self.render();
    }

    fn add_hit(&mut self, x: f32, y: f32, w: f32, h: f32, action: &str) {
        self.hits.push(HitZone {
            x,
            y,
            w,
            h,
            action: action.to_string(),
        });
    }

    fn on_click(&mut self, px: f32, py: f32) {
        for hz in self.hits.clone() {
            if hz.contains(px, py) {
                match hz.action.as_str() {
                    "media_prev" => send_media_action("prev_track"),
                    "media_play" => send_media_action("play_pause"),
                    "media_next" => send_media_action("next_track"),
                    "call_mute" => self.call_muted = self.audio.toggle_mic_mute(),
                    "timer_cancel" => self.cancel_timer(),
                    "timer_more" => self.start_timer(60, "+1m Extra".to_string()),
                    "timer_start" => {
                        let secs = (self.wheel_vals[0] as u64) * 3600
                            + (self.wheel_vals[1] as u64) * 60
                            + (self.wheel_vals[2] as u64);
                        if secs > 0 {
                            self.start_timer(secs, format!("{}m Timer", (secs / 60).max(1)));
                        }
                    }
                    "open_dash" => {
                        let m = if self.cached_bridge.media.playing {
                            ViewMode::DashboardMusic
                        } else {
                            ViewMode::Dashboard
                        };
                        self.set_mode(m, 380.0);
                    }
                    "open_timer" => self.set_mode(ViewMode::TimerWheel, 360.0),
                    "open_lyrics" => self.set_mode(ViewMode::Lyrics, 360.0),
                    "open_notes" => self.set_mode(ViewMode::Notes, 360.0),
                    "open_chat" => self.set_mode(ViewMode::Chat, 380.0),
                    "snip_ask" => {
                        self.set_mode(ViewMode::Chat, 360.0);
                        self.chat_last_q = "Screen Analysis".to_string();
                        self.chat_last_a = "Inspecting your screen, Sir...".to_string();
                        self.bridge.trigger_snip_ask();
                    }
                    "toggle_focus" => {
                        if self.focus_mode {
                            self.cancel_timer();
                        } else {
                            self.focus_mode = true;
                            self.start_timer(25 * 60, "Focus Mode".to_string());
                        }
                    }
                    "model_cycle" => self.bridge.cycle_model(),
                    "notes_clear" => {
                        self.notes_text.clear();
                        let _ = std::fs::write(scratchpad_path(), "");
                    }
                    "close" => self.set_mode(ViewMode::Idle, 360.0),
                    a if a.starts_with("vol:") => {
                        let frac = ((hz.y + hz.h - py) / hz.h.max(1.0)).clamp(0.0, 1.0);
                        self.audio.set_master_volume(frac);
                    }
                    a if a.starts_with("wheel_up:") => {
                        if let Ok(ci) = a[9..].parse::<usize>() {
                            self.step_wheel(ci, -1);
                        }
                    }
                    a if a.starts_with("wheel_dn:") => {
                        if let Ok(ci) = a[9..].parse::<usize>() {
                            self.step_wheel(ci, 1);
                        }
                    }
                    _ => {}
                }
                return;
            }
        }
        // Clicking anywhere on idle/hover pill opens Dashboard
        if !self.mode.is_expanded() {
            self.toggle_dashboard();
        }
    }

    fn step_wheel(&mut self, col: usize, delta: i32) {
        if col >= 3 {
            return;
        }
        let max_v = if col == 0 { 23 } else { 59 };
        let old = self.wheel_vals[col];
        let next = if col == 0 {
            (old + delta).clamp(0, max_v)
        } else {
            (old + delta).rem_euclid(max_v + 1)
        };
        if next != old {
            self.wheel_vals[col] = next;
            play_wav_async(&cache_wav("ios_wheel_tick_v2.wav"));
        }
    }

    fn on_wheel(&mut self, delta: i16) {
        if self.mode == ViewMode::TimerWheel {
            let cx = CANVAS_W as f32 * 0.5;
            let pill_l = cx - 200.0;
            let col = (((self.mouse_x - pill_l) / (400.0 / 3.0)) as i32).clamp(0, 2) as usize;
            self.step_wheel(col, if delta > 0 { -1 } else { 1 });
            return;
        }
        if !self.mode.is_expanded() || matches!(self.mode, ViewMode::Dashboard | ViewMode::DashboardMusic) {
            let (vol, _) = self.audio.master_volume();
            let step = if delta > 0 { 0.04 } else { -0.04 };
            self.audio.set_master_volume((vol + step).clamp(0.0, 1.0));
        }
    }

    fn on_char(&mut self, ch: char) {
        if ch.is_control() {
            return;
        }
        if self.mode == ViewMode::Chat {
            self.chat_input.push(ch);
        } else if self.mode == ViewMode::Notes {
            self.notes_text.push(ch);
            let _ = std::fs::write(scratchpad_path(), &self.notes_text);
        }
    }

    fn on_keydown(&mut self, vk: u16) {
        if vk == VK_ESCAPE && self.mode.is_expanded() {
            self.set_mode(ViewMode::Idle, 360.0);
            return;
        }
        if self.mode == ViewMode::Chat {
            if vk == VK_BACK {
                self.chat_input.pop();
            } else if vk == VK_RETURN && !self.chat_input.trim().is_empty() {
                let q = self.chat_input.trim().to_string();
                self.chat_input.clear();
                self.chat_last_q = q.clone();
                self.chat_last_a = "Thinking, Sir...".to_string();
                self.bridge.send_chat(q);
            }
        } else if self.mode == ViewMode::Notes {
            if vk == VK_BACK {
                self.notes_text.pop();
                let _ = std::fs::write(scratchpad_path(), &self.notes_text);
            } else if vk == VK_RETURN {
                self.notes_text.push('\n');
                let _ = std::fs::write(scratchpad_path(), &self.notes_text);
            }
        }
    }

    fn render(&mut self) {
        self.hits.clear();
        clear_transparent(&mut self.pixmap);

        let nw = self.cur_w.max(48.0);
        let nh = self.cur_h.max(2.5);
        let cx = CANVAS_W as f32 * 0.5;
        let left = cx - nw * 0.5;
        let right = cx + nw * 0.5;
        let cy = nh * 0.5;

        draw_notch_silhouette(&mut self.pixmap, cx, nw, nh);

        match self.mode {
            ViewMode::Tucked | ViewMode::Idle => {}
            ViewMode::Hover if nh >= 16.0 => {
                self.fonts.draw_text(
                    &mut self.pixmap,
                    "JARVIS",
                    left,
                    0.0,
                    nw,
                    nh,
                    11.0,
                    Weight::Bold,
                    Align::Center,
                    (226, 232, 240, 215),
                );
            }
            ViewMode::HudVolume if nh >= 14.0 => {
                let pct = (self.last_vol * 100.0).round() as i32;
                let col = if self.last_muted { (248, 113, 113, 255) } else { (96, 165, 250, 255) };
                fill_circle(&mut self.pixmap, left + 16.0, cy, 4.2, col);
                let bar_l = left + 28.0;
                let bar_w = (nw - 72.0).max(24.0);
                fill_rounded_rect(&mut self.pixmap, bar_l, cy - 2.3, bar_w, 4.6, 2.3, (255, 255, 255, 36));
                if !self.last_muted {
                    fill_rounded_rect(&mut self.pixmap, bar_l, cy - 2.3, bar_w * self.last_vol, 4.6, 2.3, col);
                }
                let txt = if self.last_muted { "Mute".to_string() } else { format!("{pct}%") };
                self.fonts.draw_text(&mut self.pixmap, &txt, right - 40.0, 0.0, 30.0, nh, 10.5, Weight::Bold, Align::Right, (241, 245, 249, 255));
            }
            ViewMode::LockKey if nh >= 14.0 => {
                let col = if self.lock_on { (56, 189, 248, 255) } else { (148, 163, 184, 255) };
                fill_circle(&mut self.pixmap, left + 15.0, cy, 4.0, col);
                let txt = format!("{} {}", self.lock_label, if self.lock_on { "ON" } else { "OFF" });
                self.fonts.draw_text(&mut self.pixmap, &txt, left + 26.0, 0.0, nw - 34.0, nh, 10.5, Weight::Bold, Align::Left, col);
            }
            ViewMode::Battery if nh >= 14.0 => {
                let col = if self.batt_charging { (48, 209, 88, 255) } else { (255, 159, 10, 255) };
                fill_rounded_rect(&mut self.pixmap, left + 12.0, cy - 4.5, 16.0, 9.0, 2.2, col);
                let lbl = if self.batt_charging { "Charging" } else { "Low Battery" };
                self.fonts.draw_text(&mut self.pixmap, lbl, left + 34.0, 0.0, nw - 76.0, nh, 10.5, Weight::Bold, Align::Left, col);
                self.fonts.draw_text(&mut self.pixmap, &format!("{}%", self.batt_pct), right - 42.0, 0.0, 32.0, nh, 10.5, Weight::Bold, Align::Right, col);
            }
            ViewMode::Network if nh >= 14.0 => {
                let col = if self.net_online { (48, 209, 88, 255) } else { (255, 159, 10, 255) };
                fill_circle(&mut self.pixmap, left + 16.0, cy, 4.2, col);
                let txt = if self.net_online { "Wi-Fi Reconnected" } else { "No Internet" };
                self.fonts.draw_text(&mut self.pixmap, txt, left + 28.0, 0.0, nw - 36.0, nh, 10.5, Weight::Bold, Align::Left, col);
            }
            ViewMode::Bluetooth if nh >= 14.0 => {
                let col = if self.bt_connected { (56, 189, 248, 255) } else { (148, 163, 184, 255) };
                draw_media_glyph(&mut self.pixmap, "bt", left + 15.0, cy, col);
                let nm = self.fonts.elide(&self.bt_name, nw - 95.0, 10.5, Weight::SemiBold);
                self.fonts.draw_text(&mut self.pixmap, &nm, left + 26.0, 0.0, nw - 95.0, nh, 10.5, Weight::SemiBold, Align::Left, (248, 250, 252, 255));
                let st = if self.bt_connected { "Connected" } else { "Disconnected" };
                self.fonts.draw_text(&mut self.pixmap, st, right - 72.0, 0.0, 64.0, nh, 9.5, Weight::Bold, Align::Right, col);
            }
            ViewMode::IdleMusic | ViewMode::HoverMusic if nh >= 14.0 => {
                let pal = &self.cached_bridge.media.palette;
                let c0 = pal.first().copied().unwrap_or([56, 189, 248]);
                let c1 = pal.get(1).copied().unwrap_or([168, 85, 247]);
                let c2 = pal.get(2).copied().unwrap_or([52, 211, 153]);
                // Real HiDPI squircle album cover (or palette accent fallback while loading)
                let art_sz = (nh - 8.0).clamp(14.0, 22.0);
                if let Some(cov) = self.cover_pixmap.as_ref() {
                    draw_cover_art(&mut self.pixmap, cov, left + 9.0, cy - art_sz * 0.5, art_sz);
                } else {
                    fill_rounded_rect(&mut self.pixmap, left + 9.0, cy - art_sz * 0.5, art_sz, art_sz, 4.5, (c0[0], c0[1], c0[2], 230));
                    draw_media_glyph(&mut self.pixmap, "play", left + 9.0 + art_sz * 0.5, cy, (255, 255, 255, 220));
                }
                // Right 6-bar glowing WASAPI visualizer
                let vis_cols = [
                    (c0[0], c0[1], c0[2]),
                    (c0[0], c0[1], c0[2]),
                    (c1[0], c1[1], c1[2]),
                    (c1[0], c1[1], c1[2]),
                    (c2[0], c2[1], c2[2]),
                    (c2[0], c2[1], c2[2]),
                ];
                let vis_x = right - 38.0;
                draw_6bar_visualizer(&mut self.pixmap, vis_x, cy, (nh - 6.0).max(10.0), &self.vis_bars, &vis_cols);

                let mid_l = left + 32.0;
                let mid_w = (vis_x - mid_l - 8.0).max(40.0);
                if self.mode == ViewMode::HoverMusic {
                    let mid_x = mid_l + mid_w * 0.5;
                    for (dx, act, glyph) in [(-24.0, "media_prev", "prev"), (0.0, "media_play", "pause"), (24.0, "media_next", "next")] {
                        let bx = mid_x + dx - 11.0;
                        let by = cy - 9.0;
                        let hov = self.mouse_x >= bx && self.mouse_x <= bx + 22.0 && self.mouse_y >= by && self.mouse_y <= by + 18.0;
                        if hov {
                            fill_rounded_rect(&mut self.pixmap, bx, by, 22.0, 18.0, 6.0, (255, 255, 255, 42));
                        }
                        draw_media_glyph(&mut self.pixmap, glyph, mid_x + dx, cy, if hov { (255, 255, 255, 255) } else { (203, 213, 225, 255) });
                        self.add_hit(bx, by, 22.0, 18.0, act);
                    }
                } else {
                    let title = self.fonts.elide(&self.cached_bridge.media.track, mid_w, 10.5, Weight::SemiBold);
                    self.fonts.draw_text(&mut self.pixmap, &title, mid_l, 0.0, mid_w, nh - 4.0, 10.5, Weight::SemiBold, Align::Center, (241, 245, 249, 240));
                }
                // Progress hairline
                let prog = if self.cached_bridge.media.dur_sec > 0.0 {
                    (self.cached_bridge.media.pos_sec / self.cached_bridge.media.dur_sec).clamp(0.0, 1.0)
                } else {
                    0.0
                };
                fill_rounded_rect(&mut self.pixmap, mid_l, nh - 3.6, mid_w, 1.8, 0.9, (255, 255, 255, 34));
                if prog > 0.01 {
                    fill_rounded_rect(&mut self.pixmap, mid_l, nh - 3.6, mid_w * prog, 1.8, 0.9, (c0[0], c0[1], c0[2], 255));
                }
            }
            ViewMode::IdleTimer | ViewMode::HoverTimer if nh >= 14.0 => {
                let (rem_s, frac) = self.timer_remaining();
                let fmt = fmt_mmss(rem_s);
                if self.mode == ViewMode::HoverTimer && nh >= 29.0 {
                    draw_timer_icon(&mut self.pixmap, left + 20.0, cy, 7.0, frac);
                    self.fonts.draw_text(&mut self.pixmap, "Timer", left + 34.0, 0.0, 56.0, nh, 12.5, Weight::SemiBold, Align::Left, (255, 210, 145, 235));
                    let bx = right - 30.0;
                    let by = cy - 10.0;
                    self.fonts.draw_text(&mut self.pixmap, &fmt, left + 86.0, 0.0, bx - (left + 86.0) - 8.0, nh, 13.5, Weight::Bold, Align::Right, (255, 159, 10, 255));
                    let hov = self.mouse_x >= bx && self.mouse_x <= bx + 20.0 && self.mouse_y >= by && self.mouse_y <= by + 20.0;
                    fill_circle(&mut self.pixmap, bx + 10.0, cy, 10.0, (255, 69, 58, if hov { 155 } else { 62 }));
                    draw_media_glyph(&mut self.pixmap, "x", bx + 10.0, cy, if hov { (255, 255, 255, 255) } else { (255, 105, 97, 255) });
                    self.add_hit(bx, by, 20.0, 20.0, "timer_cancel");
                } else {
                    draw_timer_icon(&mut self.pixmap, left + 16.0, cy, 5.6, frac);
                    self.fonts.draw_text(&mut self.pixmap, &fmt, left + 28.0, 0.0, nw - 38.0, nh, 11.5, Weight::Bold, Align::Right, (255, 159, 10, 255));
                }
            }
            ViewMode::IdleCall | ViewMode::HoverCall if nh >= 14.0 => {
                let col = if self.call_muted { (255, 69, 58, 255) } else { (48, 209, 88, 255) };
                draw_phone_icon(&mut self.pixmap, left + 15.0, cy, col);
                let dur = self.call_started.map(|s| fmt_mmss(s.elapsed().as_secs())).unwrap_or_else(|| "0:00".to_string());
                self.fonts.draw_text(&mut self.pixmap, &dur, left + 25.0, 0.0, 62.0, nh, 11.0, Weight::Bold, Align::Left, col);
                let my_c = if self.call_muted { (255, 69, 58) } else { (48, 209, 88) };
                let ot_c = (255, 159, 10);
                let c_cols = [my_c, my_c, my_c, ot_c, ot_c, ot_c];
                if self.mode == ViewMode::HoverCall && nh >= 28.0 {
                    let bx = right - 29.0;
                    let by = cy - 10.0;
                    draw_6bar_visualizer(&mut self.pixmap, bx - 36.0, cy, (nh - 8.0).max(10.0), &self.call_bars, &c_cols);
                    let hov = self.mouse_x >= bx && self.mouse_x <= bx + 20.0 && self.mouse_y >= by && self.mouse_y <= by + 20.0;
                    fill_circle(&mut self.pixmap, bx + 10.0, cy, 10.0, if self.call_muted { (255, 69, 58, 145) } else { (255, 255, 255, if hov { 65 } else { 32 }) });
                    draw_media_glyph(&mut self.pixmap, if self.call_muted { "x" } else { "pause" }, bx + 10.0, cy, (255, 255, 255, 255));
                    self.add_hit(bx, by, 20.0, 20.0, "call_mute");
                } else {
                    draw_6bar_visualizer(&mut self.pixmap, right - 37.0, cy, (nh - 6.0).max(10.0), &self.call_bars, &c_cols);
                }
            }
            ViewMode::Dashboard | ViewMode::DashboardMusic if nh > 80.0 => {
                self.render_dashboard(left, right, nw, nh);
            }
            ViewMode::TimerWheel if nh > 100.0 => {
                self.render_timer_wheel(left, right, nw, nh);
            }
            ViewMode::TimerDone if nh > 50.0 => {
                self.render_timer_done(left, right, nw, nh);
            }
            ViewMode::Lyrics if nh > 90.0 => {
                self.render_lyrics(left, right, nw, nh);
            }
            ViewMode::Notes if nh > 90.0 => {
                self.render_notes(left, right, nw, nh);
            }
            ViewMode::Chat if nh > 120.0 => {
                self.render_chat(left, right, nw, nh);
            }
            _ => {}
        }

        // Subtle glowing orange Mic Privacy Dot when mic is active (and not already in Call pill)
        if self.mic_active && !self.call_active && nh >= 14.0 {
            fill_circle(&mut self.pixmap, right - 12.0, 10.0, 4.4, (255, 159, 10, 85));
            fill_circle(&mut self.pixmap, right - 12.0, 10.0, 2.7, (255, 159, 10, 255));
        }

        let win_x = (self.screen_w - self.phys_w as i32) / 2;
        self.presenter.present(self.hwnd, &self.pixmap, win_x, 0);
    }

    fn render_dashboard(&mut self, left: f32, right: f32, nw: f32, nh: f32) {
        let mut cal_left = left + 20.0;

        // Section 1: Now Playing (when music active) — 84x84 real squircle album art + ambient glow + transport + progress bar
        if self.mode == ViewMode::DashboardMusic {
            let pal = &self.cached_bridge.media.palette;
            let c0 = pal.first().copied().unwrap_or([56, 189, 248]);
            let c1 = pal.get(1).copied().unwrap_or([168, 85, 247]);

            // Subtle ambient album-color glow inside the left card
            draw_ambient_glow(&mut self.pixmap, left + 62.0, 62.0, 74.0, (c0[0], c0[1], c0[2]), 34);
            draw_ambient_glow(&mut self.pixmap, left + 160.0, 50.0, 64.0, (c1[0], c1[1], c1[2]), 22);

            if let Some(cov) = self.cover_pixmap.as_ref() {
                draw_cover_art(&mut self.pixmap, cov, left + 18.0, 20.0, 84.0);
            } else {
                fill_rounded_rect(&mut self.pixmap, left + 18.0, 20.0, 84.0, 84.0, 18.0, (c0[0], c0[1], c0[2], 195));
                draw_media_glyph(&mut self.pixmap, "play", left + 60.0, 62.0, (255, 255, 255, 225));
            }
            self.add_hit(left + 18.0, 20.0, 84.0, 84.0, "open_lyrics");

            let mx = left + 112.0;
            let mw = 122.0;
            let full_t = self.cached_bridge.media.track.clone();
            let (artist_s, song_s) = if let Some((a, b)) = full_t.split_once(" - ") {
                (a.trim().to_string(), b.trim().to_string())
            } else {
                (self.cached_bridge.media.source.clone(), full_t)
            };
            let title_el = self.fonts.elide(&song_s, mw, 13.0, Weight::Bold);
            let artist_el = self.fonts.elide(&artist_s, mw, 10.5, Weight::Regular);
            self.fonts.draw_text(&mut self.pixmap, &title_el, mx, 18.0, mw, 20.0, 13.0, Weight::Bold, Align::Left, (255, 255, 255, 255));
            self.fonts.draw_text(&mut self.pixmap, &artist_el, mx, 37.0, mw, 16.0, 10.5, Weight::Regular, Align::Left, (148, 163, 184, 235));

            // 4 crisp monochrome transport buttons: Prev | Play/Pause | Next | Lyrics
            for (i, (act, glyph)) in [("media_prev", "prev"), ("media_play", "pause"), ("media_next", "next")].iter().enumerate() {
                let bx = mx + i as f32 * 30.0;
                let hov = self.mouse_x >= bx && self.mouse_x <= bx + 26.0 && self.mouse_y >= 59.0 && self.mouse_y <= 85.0;
                fill_rounded_rect(&mut self.pixmap, bx, 59.0, 26.0, 26.0, 8.0, (255, 255, 255, if hov { 44 } else { 20 }));
                draw_media_glyph(&mut self.pixmap, glyph, bx + 13.0, 72.0, (248, 250, 252, 255));
                self.add_hit(bx, 59.0, 26.0, 26.0, act);
            }
            let lx = mx + 90.0;
            let lhov = self.mouse_x >= lx && self.mouse_x <= lx + 26.0 && self.mouse_y >= 59.0 && self.mouse_y <= 85.0;
            fill_rounded_rect(&mut self.pixmap, lx, 59.0, 26.0, 26.0, 8.0, (255, 255, 255, if lhov { 44 } else { 20 }));
            draw_lyrics_icon(&mut self.pixmap, lx + 13.0, 72.0, (248, 250, 252, 255));
            self.add_hit(lx, 59.0, 26.0, 26.0, "open_lyrics");

            // Live scrub progress bar + m:ss timestamps
            let pos = self.cached_bridge.media.pos_sec.max(0.0);
            let dur = self.cached_bridge.media.dur_sec.max(0.0);
            let prog = if dur > 0.0 { (pos / dur).clamp(0.0, 1.0) } else { 0.0 };
            self.fonts.draw_text(&mut self.pixmap, &fmt_mmss(pos as u64), mx, 92.0, 44.0, 13.0, 9.5, Weight::SemiBold, Align::Left, (148, 163, 184, 220));
            if dur > 0.0 {
                self.fonts.draw_text(&mut self.pixmap, &fmt_mmss(dur as u64), mx + mw - 44.0, 92.0, 44.0, 13.0, 9.5, Weight::SemiBold, Align::Right, (148, 163, 184, 220));
            }
            fill_rounded_rect(&mut self.pixmap, mx, 108.0, mw, 3.6, 1.8, (255, 255, 255, 34));
            if prog > 0.01 {
                fill_rounded_rect(&mut self.pixmap, mx, 108.0, mw * prog, 3.6, 1.8, (c0[0], c0[1], c0[2], 255));
            }

            draw_line(&mut self.pixmap, left + 244.0, 20.0, left + 244.0, nh - 20.0, 1.0, (255, 255, 255, 26));
            cal_left = left + 256.0;
        }

        // Section 2: Month + Sleek Borderless Weather + 12h Clock + 7-day Strip + 4-Pill Quick Bar
        let cal_w = 248.0;
        let mut st: SYSTEMTIME = unsafe { zeroed() };
        unsafe { GetLocalTime(&mut st) };
        let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
        let month_s = months.get((st.wMonth.saturating_sub(1)) as usize).copied().unwrap_or("Jan");
        let hr12 = match st.wHour % 12 {
            0 => 12,
            h => h,
        };
        let ampm = if st.wHour >= 12 { "PM" } else { "AM" };
        let clock_s = format!("{}:{:02} {}", hr12, st.wMinute, ampm);

        self.fonts.draw_text(&mut self.pixmap, month_s, cal_left, 14.0, 56.0, 24.0, 19.0, Weight::Bold, Align::Left, (255, 255, 255, 255));

        if self.cached_bridge.weather.ok && !self.cached_bridge.weather.label.is_empty() {
            let wx = cal_left + 84.0;
            draw_weather_icon(&mut self.pixmap, &self.cached_bridge.weather.condition, wx + 10.0, 26.0);
            self.fonts.draw_text(&mut self.pixmap, &self.cached_bridge.weather.label, wx + 20.0, 15.0, 44.0, 22.0, 13.0, Weight::Bold, Align::Left, (226, 232, 240, 255));
        }

        self.fonts.draw_text(&mut self.pixmap, &clock_s, cal_left + cal_w - 92.0, 14.0, 92.0, 24.0, 15.0, Weight::Bold, Align::Right, (255, 255, 255, 255));

        // 7-day week strip matching screenshot: 3-letter uppercase bold white for today (e.g. SUN), blue date, red Saturday
        let days_short = ["M", "T", "W", "T", "F", "S", "S"];
        let days_3 = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
        let today_wd = if st.wDayOfWeek == 0 { 6i64 } else { (st.wDayOfWeek - 1) as i64 };
        let today_num = st.wDay as i64;
        for i in 0..7 {
            let dx = cal_left + 12.0 + i as f32 * 33.0;
            let is_today = i as i64 == today_wd;
            let dcol = if is_today { (255, 255, 255, 255) } else if i == 5 { (248, 113, 113, 255) } else { (115, 130, 150, 255) };
            let ncol = if is_today { (96, 165, 250, 255) } else if i == 5 { (248, 113, 113, 255) } else { (226, 232, 240, 255) };
            let d_lbl = if is_today { days_3[i] } else { days_short[i] };
            self.fonts.draw_text(&mut self.pixmap, d_lbl, dx - 3.0, 42.0, 32.0, 13.0, 9.5, Weight::Bold, Align::Center, dcol);
            let day_n = (today_num + (i as i64 - today_wd)).clamp(1, 31);
            self.fonts.draw_text(&mut self.pixmap, &day_n.to_string(), dx - 3.0, 56.0, 32.0, 17.0, 13.5, Weight::Bold, Align::Center, ncol);
        }

        // Clean 4-pill quick bar (Timer | Notes | Snip | Focus) with hover brightening
        let qpills = [
            ("Timer", (255, 159, 10, 44), (255, 159, 10, 255), "open_timer"),
            ("Notes", (255, 255, 255, 24), (226, 232, 240, 255), "open_notes"),
            ("Snip", (168, 85, 247, 44), (192, 132, 252, 255), "snip_ask"),
            ("Focus", (48, 209, 88, 40), (48, 209, 88, 255), "toggle_focus"),
        ];
        for (i, (lbl, bg, fg, act)) in qpills.iter().enumerate() {
            let px = cal_left + 12.0 + i as f32 * 57.0;
            let hov = self.mouse_x >= px && self.mouse_x <= px + 51.0 && self.mouse_y >= 80.0 && self.mouse_y <= 103.0;
            let bg_c = (bg.0, bg.1, bg.2, (bg.3 as u8).saturating_add(if hov { 28 } else { 0 }));
            fill_rounded_rect(&mut self.pixmap, px, 80.0, 51.0, 23.0, 9.0, bg_c);
            self.fonts.draw_text(&mut self.pixmap, lbl, px, 80.0, 51.0, 23.0, 10.5, Weight::Bold, Align::Center, *fg);
            self.add_hit(px, 80.0, 51.0, 23.0, act);
        }

        let ev_txt = if self.cached_bridge.event_label.is_empty() {
            "No urgent events today"
        } else {
            &self.cached_bridge.event_label
        };
        draw_calendar_icon(&mut self.pixmap, cal_left + 10.0, 118.0, (147, 197, 253, 220));
        let ev_el = self.fonts.elide(ev_txt, cal_w - 28.0, 10.5, Weight::SemiBold);
        self.fonts.draw_text(&mut self.pixmap, &ev_el, cal_left + 22.0, 109.0, cal_w - 28.0, 18.0, 10.5, Weight::SemiBold, Align::Center, (147, 197, 253, 255));

        // Divider 2
        let sys_x = cal_left + cal_w + 12.0;
        draw_line(&mut self.pixmap, sys_x - 6.0, 20.0, sys_x - 6.0, nh - 20.0, 1.0, (255, 255, 255, 26));

        // Section 3: System Monitor with custom vector icons (System / CPU / RAM / DISK)
        draw_system_icon(&mut self.pixmap, sys_x + 7.0, 24.0, (147, 197, 253, 240));
        self.fonts.draw_text(&mut self.pixmap, "System", sys_x + 20.0, 15.0, 110.0, 18.0, 12.5, Weight::Bold, Align::Left, (241, 245, 249, 255));
        let stats = [
            ("CPU", self.metrics.cpu_pct, (56, 189, 248, 255)),
            ("RAM", self.metrics.ram_pct, (52, 211, 153, 255)),
            ("DISK", self.metrics.disk_pct, (251, 191, 36, 255)),
        ];
        for (i, (nm, pct, col)) in stats.iter().enumerate() {
            let sy = 42.0 + i as f32 * 28.0;
            match i {
                0 => draw_cpu_icon(&mut self.pixmap, sys_x + 7.0, sy + 8.0, *col),
                1 => draw_ram_icon(&mut self.pixmap, sys_x + 7.0, sy + 8.0, *col),
                _ => draw_disk_icon(&mut self.pixmap, sys_x + 7.0, sy + 8.0, *col),
            }
            self.fonts.draw_text(&mut self.pixmap, nm, sys_x + 20.0, sy, 34.0, 16.0, 10.5, Weight::Bold, Align::Left, (226, 232, 240, 245));
            let bx = sys_x + 56.0;
            fill_rounded_rect(&mut self.pixmap, bx, sy + 5.5, 58.0, 5.0, 2.5, (255, 255, 255, 26));
            fill_rounded_rect(&mut self.pixmap, bx, sy + 5.5, 58.0 * (*pct as f32 / 100.0), 5.0, 2.5, *col);
            self.fonts.draw_text(&mut self.pixmap, &format!("{pct}%"), bx + 62.0, sy, 34.0, 16.0, 10.0, Weight::Bold, Align::Right, (203, 213, 225, 245));
        }

        // Section 4: Vertical Volume Slider + Speaker Icon + AI Chat & Close Buttons
        let vx = right - 74.0;
        fill_rounded_rect(&mut self.pixmap, vx, 20.0, 10.0, 78.0, 5.0, (255, 255, 255, 26));
        let vh = 78.0 * self.last_vol;
        fill_rounded_rect(&mut self.pixmap, vx, 20.0 + (78.0 - vh), 10.0, vh, 5.0, if self.last_muted { (248, 113, 113, 255) } else { (96, 165, 250, 255) });
        self.add_hit(vx - 6.0, 18.0, 22.0, 82.0, "vol:set");
        draw_speaker_icon(&mut self.pixmap, vx + 5.0, 112.0, self.last_muted, (203, 213, 225, 240));

        let ax = right - 50.0;
        fill_rounded_rect(&mut self.pixmap, ax, 22.0, 32.0, 32.0, 10.0, (56, 189, 248, 42));
        self.fonts.draw_text(&mut self.pixmap, "AI", ax, 22.0, 32.0, 32.0, 12.0, Weight::Bold, Align::Center, (56, 189, 248, 255));
        self.add_hit(ax, 22.0, 32.0, 32.0, "open_chat");

        fill_rounded_rect(&mut self.pixmap, ax, 62.0, 32.0, 32.0, 10.0, (255, 255, 255, 22));
        draw_media_glyph(&mut self.pixmap, "x", ax + 16.0, 78.0, (203, 213, 225, 255));
        self.add_hit(ax, 62.0, 32.0, 32.0, "close");

        let _ = nw;
    }

    fn render_timer_wheel(&mut self, left: f32, right: f32, nw: f32, nh: f32) {
        let cx = left + nw * 0.5;
        // Top nav
        fill_rounded_rect(&mut self.pixmap, left + 18.0, 12.0, 66.0, 24.0, 12.0, (255, 255, 255, 20));
        self.fonts.draw_text(&mut self.pixmap, "<- Home", left + 18.0, 12.0, 66.0, 24.0, 10.5, Weight::Bold, Align::Center, (203, 213, 225, 255));
        self.add_hit(left + 18.0, 12.0, 66.0, 24.0, "open_dash");
        self.fonts.draw_text(&mut self.pixmap, "Timer", left, 12.0, nw, 24.0, 13.0, Weight::Bold, Align::Center, (255, 159, 10, 255));

        // iPhone 3-dial wheel center selection bar
        let pill_w = 396.0;
        let pill_l = cx - pill_w * 0.5;
        let wy = 104.0;
        fill_rounded_rect(&mut self.pixmap, pill_l, wy - 17.0, pill_w, 34.0, 12.0, (255, 255, 255, 26));

        let specs = [("hours", 23, false), ("min", 59, true), ("sec", 59, true)];
        let col_w = pill_w / 3.0;
        for (ci, &(unit, max_v, wrap)) in specs.iter().enumerate() {
            let cl = pill_l + ci as f32 * col_w;
            let val = self.wheel_vals[ci];
            for off in [-2, -1, 0, 1, 2] {
                let raw = val + off;
                let v = if wrap {
                    raw.rem_euclid(max_v + 1)
                } else if raw < 0 || raw > max_v {
                    continue;
                } else {
                    raw
                };
                let ny = wy + off as f32 * 26.0;
                let alpha = match off.abs() {
                    0 => 255,
                    1 => 115,
                    _ => 42,
                };
                let sz = match off.abs() {
                    0 => 20.0,
                    1 => 15.0,
                    _ => 12.0,
                };
                self.fonts.draw_text(&mut self.pixmap, &v.to_string(), cl + 12.0, ny - 14.0, 44.0, 28.0, sz, Weight::Bold, Align::Right, (255, 255, 255, alpha));
            }
            self.fonts.draw_text(&mut self.pixmap, unit, cl + 64.0, wy - 14.0, 56.0, 28.0, 12.0, Weight::SemiBold, Align::Left, (241, 245, 249, 235));
            self.add_hit(cl, wy - 64.0, col_w, 46.0, &format!("wheel_up:{ci}"));
            self.add_hit(cl, wy + 18.0, col_w, 46.0, &format!("wheel_dn:{ci}"));
        }

        // Bottom Stop (X) & Play (Green) buttons
        let by = nh - 46.0;
        fill_circle(&mut self.pixmap, cx - 26.0, by + 16.0, 17.0, (255, 69, 58, 46));
        draw_media_glyph(&mut self.pixmap, "x", cx - 26.0, by + 16.0, (255, 105, 97, 255));
        self.add_hit(cx - 43.0, by - 1.0, 34.0, 34.0, "timer_cancel");

        fill_circle(&mut self.pixmap, cx + 26.0, by + 16.0, 18.0, (48, 209, 88, 60));
        draw_media_glyph(&mut self.pixmap, "play", cx + 26.0, by + 16.0, (48, 209, 88, 255));
        self.add_hit(cx + 8.0, by - 2.0, 36.0, 36.0, "timer_start");
        let _ = right;
    }

    fn render_timer_done(&mut self, left: f32, right: f32, _nw: f32, nh: f32) {
        let cy = nh * 0.5;
        fill_circle(&mut self.pixmap, left + 34.0, cy, 16.0, (255, 159, 10, 48));
        draw_timer_icon(&mut self.pixmap, left + 34.0, cy, 8.0, 0.0);
        self.fonts.draw_text(&mut self.pixmap, "Timer finished!", left + 58.0, 14.0, 180.0, 24.0, 15.5, Weight::Bold, Align::Left, (255, 255, 255, 255));
        self.fonts.draw_text(&mut self.pixmap, "00:00", left + 58.0, 38.0, 120.0, 18.0, 11.5, Weight::Bold, Align::Left, (255, 159, 10, 255));

        fill_rounded_rect(&mut self.pixmap, right - 140.0, cy - 16.0, 82.0, 32.0, 16.0, (255, 159, 10, 56));
        self.fonts.draw_text(&mut self.pixmap, "More Time", right - 140.0, cy - 16.0, 82.0, 32.0, 11.5, Weight::Bold, Align::Center, (255, 159, 10, 255));
        self.add_hit(right - 140.0, cy - 16.0, 82.0, 32.0, "timer_more");

        fill_circle(&mut self.pixmap, right - 32.0, cy, 16.0, (255, 69, 58, 52));
        draw_media_glyph(&mut self.pixmap, "x", right - 32.0, cy, (255, 105, 97, 255));
        self.add_hit(right - 48.0, cy - 16.0, 32.0, 32.0, "close");
    }

    fn render_lyrics(&mut self, left: f32, _right: f32, nw: f32, nh: f32) {
        fill_rounded_rect(&mut self.pixmap, left + 18.0, 12.0, 62.0, 24.0, 12.0, (255, 255, 255, 20));
        self.fonts.draw_text(&mut self.pixmap, "<- Back", left + 18.0, 12.0, 62.0, 24.0, 10.5, Weight::Bold, Align::Center, (203, 213, 225, 255));
        self.add_hit(left + 18.0, 12.0, 62.0, 24.0, "open_dash");

        let hdr = if self.cached_bridge.lyrics.header.is_empty() {
            &self.cached_bridge.media.track
        } else {
            &self.cached_bridge.lyrics.header
        };
        let hdr_el = self.fonts.elide(hdr, nw - 120.0, 11.5, Weight::Bold);
        self.fonts.draw_text(&mut self.pixmap, &hdr_el, left + 90.0, 12.0, nw - 110.0, 24.0, 11.5, Weight::Bold, Align::Left, (148, 163, 184, 240));

        let cur = if self.cached_bridge.lyrics.active_line.is_empty() {
            "Listening for synced lyrics..."
        } else {
            &self.cached_bridge.lyrics.active_line
        };
        let cur_el = self.fonts.elide(cur, nw - 48.0, 18.0, Weight::Bold);
        self.fonts.draw_text(&mut self.pixmap, &cur_el, left + 24.0, 68.0, nw - 48.0, 32.0, 18.0, Weight::Bold, Align::Center, (255, 255, 255, 255));

        if !self.cached_bridge.lyrics.next_line.is_empty() {
            let nxt_el = self.fonts.elide(&self.cached_bridge.lyrics.next_line, nw - 64.0, 13.5, Weight::SemiBold);
            self.fonts.draw_text(&mut self.pixmap, &nxt_el, left + 32.0, 110.0, nw - 64.0, 24.0, 13.5, Weight::SemiBold, Align::Center, (148, 163, 184, 165));
        }

        let cx = left + nw * 0.5;
        for (dx, act, lbl) in [(-78.0, "media_prev", "Prev"), (0.0, "media_play", "Play / Pause"), (78.0, "media_next", "Next")] {
            let bx = cx + dx - 34.0;
            fill_rounded_rect(&mut self.pixmap, bx, nh - 38.0, 68.0, 24.0, 11.0, (255, 255, 255, 22));
            self.fonts.draw_text(&mut self.pixmap, lbl, bx, nh - 38.0, 68.0, 24.0, 10.5, Weight::Bold, Align::Center, (226, 232, 240, 255));
            self.add_hit(bx, nh - 38.0, 68.0, 24.0, act);
        }
    }

    fn render_notes(&mut self, left: f32, right: f32, nw: f32, nh: f32) {
        fill_rounded_rect(&mut self.pixmap, left + 18.0, 12.0, 66.0, 24.0, 12.0, (255, 255, 255, 20));
        self.fonts.draw_text(&mut self.pixmap, "<- Home", left + 18.0, 12.0, 66.0, 24.0, 10.5, Weight::Bold, Align::Center, (203, 213, 225, 255));
        self.add_hit(left + 18.0, 12.0, 66.0, 24.0, "open_dash");
        self.fonts.draw_text(&mut self.pixmap, "Scratchpad (auto-saved)", left, 12.0, nw, 24.0, 12.0, Weight::Bold, Align::Center, (241, 245, 249, 255));

        fill_rounded_rect(&mut self.pixmap, right - 68.0, 12.0, 50.0, 24.0, 12.0, (248, 113, 113, 38));
        self.fonts.draw_text(&mut self.pixmap, "Clear", right - 68.0, 12.0, 50.0, 24.0, 10.5, Weight::Bold, Align::Center, (248, 113, 113, 255));
        self.add_hit(right - 68.0, 12.0, 50.0, 24.0, "notes_clear");

        fill_rounded_rect(&mut self.pixmap, left + 18.0, 44.0, nw - 36.0, nh - 60.0, 12.0, (255, 255, 255, 14));
        let disp = if self.notes_text.is_empty() {
            "Start typing to jot a quick note...".to_string()
        } else {
            format!("{}|", self.notes_text)
        };
        let col = if self.notes_text.is_empty() { (100, 116, 139, 220) } else { (241, 245, 249, 255) };
        self.fonts.draw_wrapped(&mut self.pixmap, &disp, left + 28.0, 52.0, nw - 56.0, nh - 76.0, 12.5, Weight::Regular, col, 18.0);
    }

    fn render_chat(&mut self, left: f32, right: f32, nw: f32, nh: f32) {
        fill_rounded_rect(&mut self.pixmap, left + 18.0, 12.0, 66.0, 24.0, 12.0, (255, 255, 255, 20));
        self.fonts.draw_text(&mut self.pixmap, "<- Home", left + 18.0, 12.0, 66.0, 24.0, 10.5, Weight::Bold, Align::Center, (203, 213, 225, 255));
        self.add_hit(left + 18.0, 12.0, 66.0, 24.0, "open_dash");

        let mdl = if self.cached_bridge.model_label.is_empty() {
            "JARVIS Qwen 7B (Custom)"
        } else {
            &self.cached_bridge.model_label
        };
        let mdl_w = 196.0;
        let mx = right - mdl_w - 50.0;
        fill_rounded_rect(&mut self.pixmap, mx, 12.0, mdl_w, 24.0, 10.0, (255, 255, 255, 20));
        let mdl_el = self.fonts.elide(mdl, mdl_w - 16.0, 10.5, Weight::Bold);
        self.fonts.draw_text(&mut self.pixmap, &mdl_el, mx, 12.0, mdl_w, 24.0, 10.5, Weight::Bold, Align::Center, (203, 213, 225, 255));
        self.add_hit(mx, 12.0, mdl_w, 24.0, "model_cycle");

        fill_rounded_rect(&mut self.pixmap, right - 42.0, 12.0, 24.0, 24.0, 12.0, (255, 255, 255, 20));
        draw_media_glyph(&mut self.pixmap, "x", right - 30.0, 24.0, (203, 213, 225, 255));
        self.add_hit(right - 42.0, 12.0, 24.0, 24.0, "close");

        // Reply area
        if !self.chat_last_q.is_empty() {
            let q_el = self.fonts.elide(&format!("You: {}", self.chat_last_q), nw - 44.0, 11.5, Weight::SemiBold);
            self.fonts.draw_text(&mut self.pixmap, &q_el, left + 22.0, 48.0, nw - 44.0, 18.0, 11.5, Weight::SemiBold, Align::Left, (148, 163, 184, 230));
        }
        self.fonts.draw_wrapped(
            &mut self.pixmap,
            &self.chat_last_a,
            left + 22.0,
            72.0,
            nw - 44.0,
            nh - 132.0,
            13.0,
            Weight::Regular,
            (241, 245, 249, 255),
            19.0,
        );

        // Borderless message input pill at bottom
        fill_rounded_rect(&mut self.pixmap, left + 18.0, nh - 48.0, nw - 36.0, 34.0, 17.0, (255, 255, 255, 18));
        let in_txt = if self.chat_input.is_empty() {
            "Type a message for J.A.R.V.I.S. and press Enter...".to_string()
        } else {
            format!("{}|", self.chat_input)
        };
        let in_col = if self.chat_input.is_empty() { (100, 116, 139, 220) } else { (255, 255, 255, 255) };
        let in_el = self.fonts.elide(&in_txt, nw - 64.0, 12.5, Weight::Regular);
        self.fonts.draw_text(&mut self.pixmap, &in_el, left + 32.0, nh - 48.0, nw - 64.0, 34.0, 12.5, Weight::Regular, Align::Left, in_col);
    }

    fn timer_remaining(&self) -> (u64, f32) {
        if let Some(due) = self.timer_due {
            let now = Instant::now();
            if due > now {
                let rem = (due - now).as_secs_f32();
                return (rem.ceil() as u64, (rem / self.timer_total_sec.max(1.0)).clamp(0.0, 1.0));
            }
        }
        (0, 0.0)
    }
}

fn fmt_mmss(total_sec: u64) -> String {
    let h = total_sec / 3600;
    let m = (total_sec % 3600) / 60;
    let s = total_sec % 60;
    if h > 0 {
        format!("{h}:{m:02}:{s:02}")
    } else {
        format!("{m:02}:{s:02}")
    }
}

fn cache_wav(name: &str) -> String {
    if let Ok(exe) = std::env::current_exe() {
        for anc in exe.ancestors().take(6) {
            let cand = anc.join(".cache").join(name);
            if cand.is_file() {
                return cand.to_string_lossy().into_owned();
            }
        }
    }
    PathBuf::from(".cache").join(name).to_string_lossy().into_owned()
}

fn scratchpad_path() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        for anc in exe.ancestors().take(6) {
            let c = anc.join(".cache");
            if c.is_dir() {
                return c.join("notch_scratchpad.txt");
            }
        }
    }
    PathBuf::from(".cache").join("notch_scratchpad.txt")
}

/// Persistent zero-allocation GDI layered window presenter for silky 60fps updates.
struct LayeredPresenter {
    mem_dc: HDC,
    hbm: HBITMAP,
    old_obj: HGDIOBJ,
    bits: *mut u8,
    w: u32,
    h: u32,
}

impl LayeredPresenter {
    fn new(w: u32, h: u32) -> Self {
        unsafe {
            let screen_dc = GetDC(null_mut());
            let mem_dc = CreateCompatibleDC(screen_dc);
            let mut bmi: BITMAPINFO = zeroed();
            bmi.bmiHeader.biSize = size_of::<BITMAPINFOHEADER>() as u32;
            bmi.bmiHeader.biWidth = w as i32;
            bmi.bmiHeader.biHeight = -(h as i32);
            bmi.bmiHeader.biPlanes = 1;
            bmi.bmiHeader.biBitCount = 32;
            bmi.bmiHeader.biCompression = BI_RGB;
            let mut bits: *mut core::ffi::c_void = null_mut();
            let hbm = CreateDIBSection(mem_dc, &bmi, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
            let old_obj = if !hbm.is_null() { SelectObject(mem_dc, hbm) } else { null_mut() };
            ReleaseDC(null_mut(), screen_dc);
            Self {
                mem_dc,
                hbm,
                old_obj,
                bits: bits as *mut u8,
                w,
                h,
            }
        }
    }

    fn present(&self, hwnd: HWND, pm: &Pixmap, win_x: i32, win_y: i32) {
        if self.bits.is_null() || self.mem_dc.is_null() {
            return;
        }
        unsafe {
            let src = pm.data();
            let dst = std::slice::from_raw_parts_mut(self.bits, src.len());
            // Fast 32-bit word RGBA -> BGRA swizzle
            let src_u32 = std::slice::from_raw_parts(src.as_ptr() as *const u32, src.len() / 4);
            let dst_u32 = std::slice::from_raw_parts_mut(dst.as_mut_ptr() as *mut u32, dst.len() / 4);
            for (d, &s) in dst_u32.iter_mut().zip(src_u32.iter()) {
                *d = (s & 0xFF00_FF00) | ((s & 0x00FF_0000) >> 16) | ((s & 0x0000_00FF) << 16);
            }
            let screen_dc = GetDC(null_mut());
            let dst_pt = POINT { x: win_x, y: win_y };
            let src_pt = POINT { x: 0, y: 0 };
            let sz = SIZE {
                cx: self.w as i32,
                cy: self.h as i32,
            };
            let blend = BLENDFUNCTION {
                BlendOp: AC_SRC_OVER as u8,
                BlendFlags: 0,
                SourceConstantAlpha: 255,
                AlphaFormat: AC_SRC_ALPHA as u8,
            };
            UpdateLayeredWindow(hwnd, screen_dc, &dst_pt, &sz, self.mem_dc, &src_pt, 0, &blend, ULW_ALPHA);
            ReleaseDC(null_mut(), screen_dc);
        }
    }
}

impl Drop for LayeredPresenter {
    fn drop(&mut self) {
        unsafe {
            if !self.mem_dc.is_null() {
                if !self.old_obj.is_null() {
                    SelectObject(self.mem_dc, self.old_obj);
                }
                if !self.hbm.is_null() {
                    DeleteObject(self.hbm);
                }
                DeleteDC(self.mem_dc);
            }
        }
    }
}

static mut APP_PTR: *mut NotchApp = null_mut();

unsafe extern "system" fn wnd_proc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    match msg {
        WM_TIMER => {
            if !APP_PTR.is_null() {
                (*APP_PTR).tick();
            }
            0
        }
        WM_LBUTTONUP => {
            if !APP_PTR.is_null() {
                let s = dpi_scale();
                let x = (lparam & 0xFFFF) as i16 as f32 / s;
                let y = ((lparam >> 16) & 0xFFFF) as i16 as f32 / s;
                (*APP_PTR).on_click(x, y);
            }
            0
        }
        WM_MBUTTONUP => {
            send_media_action("play_pause");
            0
        }
        WM_RBUTTONUP => {
            send_media_action("next_track");
            0
        }
        WM_MOUSEWHEEL => {
            if !APP_PTR.is_null() {
                let delta = ((wparam >> 16) & 0xFFFF) as i16;
                (*APP_PTR).on_wheel(delta);
            }
            0
        }
        WM_CHAR => {
            if !APP_PTR.is_null() {
                if let Some(ch) = char::from_u32(wparam as u32) {
                    (*APP_PTR).on_char(ch);
                }
            }
            0
        }
        WM_KEYDOWN => {
            if !APP_PTR.is_null() {
                (*APP_PTR).on_keydown(wparam as u16);
            }
            0
        }
        WM_HOTKEY => {
            if !APP_PTR.is_null() && wparam as i32 == HOTKEY_DASHBOARD {
                (*APP_PTR).toggle_dashboard();
            }
            0
        }
        WM_DESTROY => {
            KillTimer(hwnd, TIMER_ID);
            UnregisterHotKey(hwnd, HOTKEY_DASHBOARD);
            PostQuitMessage(0);
            0
        }
        _ => DefWindowProcW(hwnd, msg, wparam, lparam),
    }
}

fn wide_null(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

fn main() {
    unsafe {
        // 1. Unlock native Per-Monitor V2 HiDPI sharpness (no blurry Windows DWM upscaling!)
        SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let sys_dpi = GetDpiForSystem().max(96) as f32;
        let scale = (sys_dpi / 96.0).clamp(1.0, 3.0);
        set_dpi_scale(scale);

        // 2. Request 1ms Windows multimedia timer resolution so SetTimer(15ms) runs at TRUE 60+ FPS instead of 32 FPS!
        timeBeginPeriod(1);

        let phys_w = (CANVAS_W as f32 * scale).round() as u32;
        let phys_h = (CANVAS_H as f32 * scale).round() as u32;

        let hinst = GetModuleHandleW(null());
        let cls_name = wide_null("JarvisFullRustNotchClass");
        let wc = WNDCLASSW {
            style: CS_HREDRAW | CS_VREDRAW,
            lpfnWndProc: Some(wnd_proc),
            hInstance: hinst,
            lpszClassName: cls_name.as_ptr(),
            ..zeroed()
        };
        RegisterClassW(&wc);

        let screen_w = GetSystemMetrics(SM_CXSCREEN);
        let hwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW,
            cls_name.as_ptr(),
            wide_null("JARVIS Notch").as_ptr(),
            WS_POPUP,
            (screen_w - phys_w as i32) / 2,
            0,
            phys_w as i32,
            phys_h as i32,
            null_mut(),
            null_mut(),
            hinst,
            null(),
        );
        if hwnd.is_null() {
            timeEndPeriod(1);
            return;
        }

        // Global Ctrl+/ hotkey toggles the Dashboard
        RegisterHotKey(hwnd, HOTKEY_DASHBOARD, MOD_CONTROL, VK_OEM_2 as u32);

        let mut app = Box::new(NotchApp::new(hwnd, screen_w, phys_w, phys_h));
        app.render();
        APP_PTR = Box::into_raw(app);

        ShowWindow(hwnd, SW_SHOWNOACTIVATE);
        SetTimer(hwnd, TIMER_ID, 15, None);
        trim_process_working_set();

        let mut msg: MSG = zeroed();
        while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }

        if !APP_PTR.is_null() {
            let _ = Box::from_raw(APP_PTR);
            APP_PTR = null_mut();
        }
        timeEndPeriod(1);
    }
}
