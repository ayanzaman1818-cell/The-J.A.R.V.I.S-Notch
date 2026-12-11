//! The J.A.R.V.I.S Notch v2.0 — Native Rust Host (`tao` + `wry` Tauri Core GPU WebView2) + `jarvis_core`.
//!
//! - True GPU-accelerated 60/120fps WebView2 DirectComposition transparent frameless Dynamic Island
//! - Bundled Apple SF Pro Display / SF Pro Text via DirectWrite ClearType (`jarvis://localhost/fonts/...`)
//! - Native 60fps Rust CoreAudio WASAPI speaker/mic metering, volume/mute, mic mute, CPU/RAM/Disk,
//!   battery, network, Bluetooth, lock keys, call detection, fullscreen auto-hide, and WAV chimes
//! - Dynamic per-pixel click-through around the active Dynamic Island silhouette
//! - Native OS drag-and-drop file parking into the File Shelf + Win32 `#HEX` screen eyedropper
//! - Global hotkeys: `Ctrl + /` (PC Dashboard) and `Ctrl + Alt + Space` (Voice Cloud Orb)

#![cfg(windows)]
#![windows_subsystem = "windows"]

use std::mem::zeroed;
use std::path::PathBuf;
use std::ptr::null_mut;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use std::thread;
use std::time::{Duration, Instant};

use jarvis_core::audio::{is_mic_capture_active, CoreAudioEngine, LoopbackSpectrum};
use jarvis_core::sysinfo::{
    detect_call_app, play_wav_async, send_media_action, SystemMetrics, SystemMonitor,
};
use jarvis_core::{
    get_battery_info, get_lock_keys_mask, get_network_info, is_primary_monitor_fullscreen,
    list_connected_bluetooth_devices, trim_process_working_set,
};
use serde::Deserialize;
use tao::dpi::{LogicalPosition, LogicalSize};
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::platform::windows::WindowBuilderExtWindows;
use tao::window::WindowBuilder;
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, WPARAM};
use windows_sys::Win32::Graphics::Dwm::{
    DwmSetWindowAttribute, DWMSBT_NONE, DWMWCP_DONOTROUND, DWMWA_BORDER_COLOR,
    DWMWA_COLOR_NONE, DWMWA_EXCLUDED_FROM_PEEK, DWMWA_SYSTEMBACKDROP_TYPE,
    DWMWA_TRANSITIONS_FORCEDISABLED, DWMWA_WINDOW_CORNER_PREFERENCE,
};
use windows_sys::Win32::Graphics::Gdi::{GetDC, GetPixel, ReleaseDC};
use windows_sys::Win32::Media::{timeBeginPeriod, timeEndPeriod};
use windows_sys::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress};
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, VK_CONTROL, VK_D, VK_ESCAPE, VK_LBUTTON, VK_MENU, VK_OEM_2, VK_RMENU,
    VK_SHIFT, VK_SPACE, VK_Z,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    CallWindowProcW, GetCursorPos, GetForegroundWindow, GetWindowLongPtrW, SetForegroundWindow,
    SetWindowDisplayAffinity, SetWindowLongPtrW, SetWindowPos, ShowWindow, GWL_EXSTYLE, GWL_STYLE,
    GWLP_WNDPROC, HWND_TOPMOST, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SW_HIDE,
    SW_SHOWNOACTIVATE, WDA_NONE, WM_ERASEBKGND, WM_NCACTIVATE, WM_NCCALCSIZE, WM_NCPAINT,
    WNDPROC, WS_CLIPCHILDREN, WS_CLIPSIBLINGS, WS_EX_LAYERED, WS_EX_NOACTIVATE,
    WS_EX_NOREDIRECTIONBITMAP, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_EX_TRANSPARENT, WS_POPUP,
    WS_VISIBLE,
};
use wry::http::{header::CONTENT_TYPE, Response};
use wry::{DragDropEvent, WebContext, WebViewBuilder};

const CANVAS_W: f64 = 920.0;
const CANVAS_H: f64 = 540.0;

const INDEX_HTML: &str = include_str!("../ui/index.html");
const STYLE_CSS: &str = include_str!("../ui/style.css");
const APP_JS: &str = include_str!("../ui/app.js");

#[derive(Clone, Copy)]
struct NotchBounds {
    w: f64,
    h: f64,
    expanded: bool,
    pinned: bool,
}

impl Default for NotchBounds {
    fn default() -> Self {
        Self {
            w: 64.0,
            h: 0.0,
            expanded: false,
            pinned: false,
        }
    }
}

const VK_LWIN_CODE: u16 = 0x5B;
const VK_RWIN_CODE: u16 = 0x5C;
const VK_OEM_COMMA_CODE: u16 = 0xBC;
const VK_U_CODE: u16 = 0x55;
const VK_M_CODE: u16 = 0x4D;
const VK_V_CODE: u16 = 0x56;

#[derive(Clone, Copy, Deserialize)]
struct HotkeySpec {
    #[serde(default)]
    ctrl: bool,
    #[serde(default)]
    alt: bool,
    #[serde(default)]
    shift: bool,
    #[serde(default)]
    win: bool,
    #[serde(default)]
    vk: u16,
    #[serde(default)]
    enabled: bool,
}

impl HotkeySpec {
    const fn new(ctrl: bool, alt: bool, shift: bool, win: bool, vk: u16) -> Self {
        Self {
            ctrl,
            alt,
            shift,
            win,
            vk,
            enabled: true,
        }
    }

    fn matches(&self, ctrl: bool, alt: bool, shift: bool, win: bool) -> bool {
        if !self.enabled || self.vk == 0 {
            return false;
        }
        ctrl == self.ctrl
            && alt == self.alt
            && shift == self.shift
            && win == self.win
            && key_down(self.vk)
    }
}

#[derive(Clone, Copy, Deserialize)]
struct RuntimeConfig {
    #[serde(default = "default_true")]
    fullscreen_hide: bool,
    #[serde(default)]
    x_offset: f64,
    #[serde(default = "default_dict_hold_vk")]
    dict_hold_vk: u16,
    #[serde(default = "default_hk_dash")]
    dashboard: HotkeySpec,
    #[serde(default = "default_hk_voice")]
    voice: HotkeySpec,
    #[serde(default = "default_hk_spot")]
    spotlight: HotkeySpec,
    #[serde(default = "default_hk_dict")]
    dictate_toggle: HotkeySpec,
    #[serde(default = "default_hk_repaste")]
    repaste: HotkeySpec,
    #[serde(default = "default_hk_settings")]
    settings: HotkeySpec,
    #[serde(default = "default_hk_dropzone")]
    dropzone: HotkeySpec,
    #[serde(default = "default_hk_memo")]
    quick_memo: HotkeySpec,
    #[serde(default = "default_hk_mute")]
    mute_voice: HotkeySpec,
}

fn default_true() -> bool {
    true
}
fn default_dict_hold_vk() -> u16 {
    VK_RMENU
}
fn default_hk_dash() -> HotkeySpec {
    HotkeySpec::new(true, false, false, false, VK_OEM_2)
}
fn default_hk_voice() -> HotkeySpec {
    HotkeySpec::new(true, true, false, false, VK_SPACE)
}
fn default_hk_spot() -> HotkeySpec {
    HotkeySpec::new(false, true, false, false, VK_SPACE)
}
fn default_hk_dict() -> HotkeySpec {
    HotkeySpec::new(true, false, true, false, VK_D)
}
fn default_hk_repaste() -> HotkeySpec {
    HotkeySpec::new(false, true, true, false, VK_Z)
}
fn default_hk_settings() -> HotkeySpec {
    HotkeySpec::new(true, false, false, false, VK_OEM_COMMA_CODE)
}
fn default_hk_dropzone() -> HotkeySpec {
    HotkeySpec::new(true, false, true, false, VK_U_CODE)
}
fn default_hk_memo() -> HotkeySpec {
    HotkeySpec::new(true, false, true, false, VK_M_CODE)
}
fn default_hk_mute() -> HotkeySpec {
    HotkeySpec::new(true, false, true, false, VK_V_CODE)
}

impl Default for RuntimeConfig {
    fn default() -> Self {
        Self {
            fullscreen_hide: true,
            x_offset: 0.0,
            dict_hold_vk: default_dict_hold_vk(),
            dashboard: default_hk_dash(),
            voice: default_hk_voice(),
            spotlight: default_hk_spot(),
            dictate_toggle: default_hk_dict(),
            repaste: default_hk_repaste(),
            settings: default_hk_settings(),
            dropzone: default_hk_dropzone(),
            quick_memo: default_hk_memo(),
            mute_voice: default_hk_mute(),
        }
    }
}

#[derive(Deserialize)]
#[serde(tag = "cmd", rename_all = "snake_case")]
enum IpcMsg {
    Bounds { w: f64, h: f64, expanded: bool, pinned: bool },
    Media { action: String },
    SetVolume { val: f32 },
    ToggleMute,
    ToggleMicMute,
    PlayWav { name: String },
    PickColor,
    FocusWindow,
    SetConfig { config: RuntimeConfig },
}

enum UserEvent {
    Tick {
        js_payload: String,
        want_ignore_cursor: bool,
        fullscreen_hide: Option<bool>,
        raise_topmost: bool,
    },
    EvalJs(String),
    FocusWindow,
    SetIgnoreCursor(bool),
    SetXOffset(f64),
}

fn find_repo_root() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        for anc in exe.ancestors().take(6) {
            if anc.join("assets").join("fonts").is_dir() {
                return anc.to_path_buf();
            }
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

fn cache_wav(name: &str) -> String {
    let root = find_repo_root();
    let p = root.join(".cache").join(name);
    if p.is_file() {
        return p.to_string_lossy().to_string();
    }
    PathBuf::from(".cache").join(name).to_string_lossy().to_string()
}

fn key_down(vk: u16) -> bool {
    unsafe { (GetAsyncKeyState(vk as i32) as u16 & 0x8000) != 0 }
}

/// Enforces a pure borderless Win32 tool-overlay style directly via Win32 APIs,
/// bypassing `tao`'s `set_window_flags` (which otherwise overwrites `GWL_STYLE` back to
/// `WS_CAPTION | WS_THICKFRAME` and drops `WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` on every
/// hover/unhover or visibility change, causing WacOS / DWM to frame the notch as an app window).
fn apply_overlay_styles(hwnd: HWND, ignore_cursor: bool) {
    unsafe {
        let cur_style = GetWindowLongPtrW(hwnd, GWL_STYLE);
        let vis_bit = cur_style & (WS_VISIBLE as isize);
        let desired_style: isize =
            ((WS_POPUP | WS_CLIPSIBLINGS | WS_CLIPCHILDREN) as isize) | vis_bit;
        let cur_ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
        let preserve_noredir = (cur_ex as u32) & WS_EX_NOREDIRECTIONBITMAP;
        let desired_ex: isize = ((WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST)
            | preserve_noredir
            | if ignore_cursor {
                WS_EX_TRANSPARENT | WS_EX_LAYERED
            } else {
                0
            }) as isize;

        let style_changed = cur_style != desired_style;
        if style_changed {
            SetWindowLongPtrW(hwnd, GWL_STYLE, desired_style);
        }
        if cur_ex != desired_ex {
            SetWindowLongPtrW(hwnd, GWL_EXSTYLE, desired_ex);
        }
        if style_changed {
            SetWindowPos(
                hwnd,
                HWND_TOPMOST,
                0,
                0,
                0,
                0,
                SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            );
        }
    }
}

static ORIG_WNDPROC: std::sync::atomic::AtomicIsize = std::sync::atomic::AtomicIsize::new(0);

/// Subclass WndProc that permanently blocks DefWindowProcW from painting a 31px white Win32
/// non-client caption bar across the 920px transparent overlay when focus/activation changes.
unsafe extern "system" fn notch_wndproc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    match msg {
        WM_NCCALCSIZE if wparam != 0 => return 0,
        WM_NCPAINT => return 0,
        WM_ERASEBKGND => return 1,
        WM_NCACTIVATE => return 1,
        _ => {}
    }
    let prev = ORIG_WNDPROC.load(Ordering::Relaxed);
    if prev != 0 {
        let orig: WNDPROC = Some(std::mem::transmute(prev));
        CallWindowProcW(orig, hwnd, msg, wparam, lparam)
    } else {
        0
    }
}

/// Immediately clears any Acrylic/BlurBehind AccentPolicy or DWM backdrop/shadow injected by WacOSWindow.dll.
fn clear_wacos_backdrop(hwnd: HWND) {
    #[repr(C)]
    struct AccentPolicy {
        accent_state: u32,
        accent_flags: u32,
        gradient_color: u32,
        animation_id: u32,
    }
    #[repr(C)]
    struct WindowCompositionAttribData {
        attrib: u32,
        pv_data: *mut core::ffi::c_void,
        cb_data: usize,
    }
    unsafe {
        let no_backdrop = DWMSBT_NONE as u32;
        let no_trans: i32 = 1;
        let _ = DwmSetWindowAttribute(
            hwnd,
            DWMWA_SYSTEMBACKDROP_TYPE as u32,
            &no_backdrop as *const _ as *const _,
            std::mem::size_of::<u32>() as u32,
        );
        let _ = DwmSetWindowAttribute(
            hwnd,
            DWMWA_TRANSITIONS_FORCEDISABLED as u32,
            &no_trans as *const _ as *const _,
            std::mem::size_of::<i32>() as u32,
        );
        // SetWindowCompositionAttribute(WCA_ACCENT_POLICY=19, ACCENT_DISABLED=0)
        let u32_name: Vec<u16> = "user32.dll\0".encode_utf16().collect();
        let hmod = GetModuleHandleW(u32_name.as_ptr());
        if !hmod.is_null() {
            if let Some(proc_fn) = GetProcAddress(hmod, b"SetWindowCompositionAttribute\0".as_ptr()) {
                let set_wca: extern "system" fn(HWND, *mut WindowCompositionAttribData) -> i32 =
                    std::mem::transmute(proc_fn);
                let mut policy = AccentPolicy {
                    accent_state: 0, // ACCENT_DISABLED
                    accent_flags: 0,
                    gradient_color: 0,
                    animation_id: 0,
                };
                let mut data = WindowCompositionAttribData {
                    attrib: 19, // WCA_ACCENT_POLICY
                    pv_data: &mut policy as *mut _ as *mut core::ffi::c_void,
                    cb_data: std::mem::size_of::<AccentPolicy>(),
                };
                let _ = set_wca(hwnd, &mut data);
            }
        }
    }
}

fn main() {
    unsafe { timeBeginPeriod(1) };

    let repo_root = find_repo_root();
    let fonts_dir = repo_root.join("assets").join("fonts");
    let webview_data_dir = repo_root.join(".cache").join("webview2_notch");
    let _ = std::fs::create_dir_all(&webview_data_dir);

    let event_loop = EventLoopBuilder::<UserEvent>::with_user_event().build();
    let proxy = event_loop.create_proxy();

    // Primary monitor metrics in logical DIPs
    let (mon_x, mon_y, mon_w, scale_factor) = event_loop
        .primary_monitor()
        .or_else(|| event_loop.available_monitors().next())
        .map(|m| {
            let sf = m.scale_factor();
            let pos = m.position().to_logical::<f64>(sf);
            let sz = m.size().to_logical::<f64>(sf);
            (pos.x, pos.y, sz.width, sf)
        })
        .unwrap_or((0.0, 0.0, 1920.0, 1.0));

    let virtual_x = mon_x + (mon_w - CANVAS_W) * 0.5;
    let win_y = mon_y;

    // Create initially as an untitled 1x1 hidden HWND so shell hooks (e.g. WacOSWindow.dll)
    // never attach a title bar during tao's CreateWindowExW before we strip WS_CAPTION.
    let window = WindowBuilder::new()
        .with_title("")
        .with_inner_size(LogicalSize::new(1.0, 1.0))
        .with_position(LogicalPosition::new(virtual_x, win_y))
        .with_decorations(false)
        .with_undecorated_shadow(false)
        .with_transparent(true)
        .with_always_on_top(true)
        .with_resizable(false)
        .with_skip_taskbar(true)
        .with_visible(false)
        .build(&event_loop)
        .expect("Failed to create JARVIS Notch window");

    // Extract raw HWND for fullscreen-exclude check & opt out of DWM/Wacos backdrop/borders
    #[cfg(windows)]
    let raw_hwnd: isize = {
        use tao::platform::windows::WindowExtWindows;
        let h = window.hwnd();
        unsafe {
            let hwnd = h as HWND;
            let no_round = DWMWCP_DONOTROUND as u32;
            let no_border = DWMWA_COLOR_NONE;
            let no_backdrop = DWMSBT_NONE as u32;
            let excl_peek: i32 = 1;
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_WINDOW_CORNER_PREFERENCE as u32,
                &no_round as *const _ as *const _,
                std::mem::size_of::<u32>() as u32,
            );
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_BORDER_COLOR as u32,
                &no_border as *const _ as *const _,
                std::mem::size_of::<u32>() as u32,
            );
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_SYSTEMBACKDROP_TYPE as u32,
                &no_backdrop as *const _ as *const _,
                std::mem::size_of::<u32>() as u32,
            );
            let _ = DwmSetWindowAttribute(
                hwnd,
                DWMWA_EXCLUDED_FROM_PEEK as u32,
                &excl_peek as *const _ as *const _,
                std::mem::size_of::<i32>() as u32,
            );
            // Strip tao's WS_CAPTION/WS_THICKFRAME/WS_SYSMENU & WS_EX_APPWINDOW into a pure
            // borderless WS_POPUP + WS_EX_TOOLWINDOW overlay FIRST, then size once to 920x540!
            apply_overlay_styles(hwnd, true);
            // Explicitly allow all screen-sharing & capture tools (Discord, Meet, Zoom, OBS) to see the notch.
            let _ = SetWindowDisplayAffinity(hwnd, WDA_NONE);
            SetWindowPos(
                hwnd,
                HWND_TOPMOST,
                (virtual_x * scale_factor).round() as i32,
                (win_y * scale_factor).round() as i32,
                (CANVAS_W * scale_factor).round() as i32,
                (CANVAS_H * scale_factor).round() as i32,
                SWP_NOACTIVATE | SWP_FRAMECHANGED,
            );
            clear_wacos_backdrop(hwnd);
            // Install WndProc subclass LAST so DefWindowProcW can never paint a white caption strip on focus/blur
            let prev_proc = SetWindowLongPtrW(hwnd, GWLP_WNDPROC, notch_wndproc as *const () as isize);
            ORIG_WNDPROC.store(prev_proc, Ordering::Relaxed);
        }
        h
    };

    let bounds = Arc::new(Mutex::new(NotchBounds::default()));
    let runtime_cfg = Arc::new(Mutex::new(RuntimeConfig::default()));
    let picking_color = Arc::new(AtomicBool::new(false));

    // Shared CoreAudio actions triggered via IPC
    let (audio_tx, audio_rx) = std::sync::mpsc::channel::<IpcMsg>();

    let bounds_ipc = Arc::clone(&bounds);
    let cfg_ipc = Arc::clone(&runtime_cfg);
    let proxy_ipc = proxy.clone();
    let pick_ipc = Arc::clone(&picking_color);

    let mut web_context = WebContext::new(Some(webview_data_dir));
    let fonts_proto = fonts_dir.clone();
    let proxy_dnd = proxy.clone();

    let webview = WebViewBuilder::with_web_context(&mut web_context)
        .with_transparent(true)
        .with_background_color((0, 0, 0, 0))
        .with_devtools(false)
        .with_custom_protocol("jarvis".into(), move |_id, request| {
            let path = request.uri().path();
            if path == "/" || path == "/index.html" {
                return Response::builder()
                    .header(CONTENT_TYPE, "text/html; charset=utf-8")
                    .body(INDEX_HTML.as_bytes().to_vec().into())
                    .unwrap();
            }
            if path == "/style.css" {
                return Response::builder()
                    .header(CONTENT_TYPE, "text/css; charset=utf-8")
                    .body(STYLE_CSS.as_bytes().to_vec().into())
                    .unwrap();
            }
            if path == "/app.js" {
                return Response::builder()
                    .header(CONTENT_TYPE, "application/javascript; charset=utf-8")
                    .body(APP_JS.as_bytes().to_vec().into())
                    .unwrap();
            }
            if let Some(fname) = path.strip_prefix("/fonts/") {
                let safe = fname.replace("..", "").replace('/', "").replace('\\', "");
                let fpath = fonts_proto.join(&safe);
                if let Ok(bytes) = std::fs::read(&fpath) {
                    return Response::builder()
                        .header(CONTENT_TYPE, "font/otf")
                        .header("Access-Control-Allow-Origin", "*")
                        .body(bytes.into())
                        .unwrap();
                }
            }
            Response::builder()
                .status(404)
                .body(b"Not found".to_vec().into())
                .unwrap()
        })
        .with_ipc_handler(move |req| {
            let body = req.body();
            if let Ok(msg) = serde_json::from_str::<IpcMsg>(body) {
                match msg {
                    IpcMsg::Bounds { w, h, expanded, pinned } => {
                        if let Ok(mut b) = bounds_ipc.lock() {
                            b.w = w;
                            b.h = h;
                            b.expanded = expanded;
                            b.pinned = pinned;
                        }
                    }
                    IpcMsg::Media { action } => {
                        send_media_action(&action);
                    }
                    IpcMsg::PlayWav { name } => {
                        play_wav_async(&cache_wav(&name));
                    }
                    IpcMsg::FocusWindow => {
                        let _ = proxy_ipc.send_event(UserEvent::FocusWindow);
                    }
                    IpcMsg::SetConfig { config } => {
                        let mut clamped = config;
                        clamped.x_offset = clamped.x_offset.clamp(-300.0, 300.0);
                        let mut offset_changed = false;
                        if let Ok(mut c) = cfg_ipc.lock() {
                            if (c.x_offset - clamped.x_offset).abs() > 0.5 {
                                offset_changed = true;
                            }
                            *c = clamped;
                        }
                        if offset_changed {
                            let _ = proxy_ipc.send_event(UserEvent::SetXOffset(clamped.x_offset));
                        }
                    }
                    IpcMsg::PickColor => {
                        if !pick_ipc.swap(true, Ordering::SeqCst) {
                            let p_col = proxy_ipc.clone();
                            let flag = Arc::clone(&pick_ipc);
                            thread::spawn(move || {
                                let _ = p_col.send_event(UserEvent::SetIgnoreCursor(true));
                                // Wait for mouse release first, then next left-click anywhere on screen
                                while key_down(VK_LBUTTON) {
                                    thread::sleep(Duration::from_millis(15));
                                }
                                let start = Instant::now();
                                let mut picked: Option<String> = None;
                                while start.elapsed() < Duration::from_secs(12) {
                                    if key_down(VK_ESCAPE) {
                                        break;
                                    }
                                    if key_down(VK_LBUTTON) {
                                        unsafe {
                                            let mut pt: POINT = zeroed();
                                            GetCursorPos(&mut pt);
                                            let dc = GetDC(null_mut());
                                            let cref = GetPixel(dc, pt.x, pt.y);
                                            ReleaseDC(null_mut(), dc);
                                            let r = (cref & 0xFF) as u8;
                                            let g = ((cref >> 8) & 0xFF) as u8;
                                            let b = ((cref >> 16) & 0xFF) as u8;
                                            picked = Some(format!("#{r:02X}{g:02X}{b:02X}"));
                                        }
                                        break;
                                    }
                                    thread::sleep(Duration::from_millis(12));
                                }
                                flag.store(false, Ordering::SeqCst);
                                if let Some(hex) = picked {
                                    let js = format!("window.__jarvisColorPicked && window.__jarvisColorPicked({:?});", hex);
                                    let _ = p_col.send_event(UserEvent::EvalJs(js));
                                }
                            });
                        }
                    }
                    other => {
                        let _ = audio_tx.send(other);
                    }
                }
            }
        })
        .with_drag_drop_handler(move |ev| {
            match ev {
                DragDropEvent::Enter { .. } => {
                    let _ = proxy_dnd.send_event(UserEvent::EvalJs(
                        "window.__jarvisDragEnter && window.__jarvisDragEnter();".to_string(),
                    ));
                }
                DragDropEvent::Leave => {
                    let _ = proxy_dnd.send_event(UserEvent::EvalJs(
                        "window.__jarvisDragLeave && window.__jarvisDragLeave();".to_string(),
                    ));
                }
                DragDropEvent::Drop { paths, .. } => {
                    let list: Vec<String> = paths
                        .into_iter()
                        .map(|p| p.to_string_lossy().to_string())
                        .collect();
                    if let Ok(js_arr) = serde_json::to_string(&list) {
                        let _ = proxy_dnd.send_event(UserEvent::EvalJs(format!(
                            "window.__jarvisFilesDropped && window.__jarvisFilesDropped({js_arr});"
                        )));
                    }
                }
                _ => {}
            }
            true
        })
        .with_url("jarvis://localhost/index.html")
        .build(&window)
        .expect("Failed to create JARVIS WebView2");

    // Show via Win32 SW_SHOWNOACTIVATE + direct styles (NEVER call tao's set_visible or
    // set_ignore_cursor_events, because tao resets GWL_STYLE back to WS_CAPTION | WS_THICKFRAME!)
    unsafe {
        apply_overlay_styles(raw_hwnd as HWND, true);
        ShowWindow(raw_hwnd as HWND, SW_SHOWNOACTIVATE);
        apply_overlay_styles(raw_hwnd as HWND, true);
        clear_wacos_backdrop(raw_hwnd as HWND);
    }
    trim_process_working_set();

    // -------------------------------------------------------------------------
    // Dedicated 60fps Rust Hardware & Cursor Telemetry Thread
    // -------------------------------------------------------------------------
    let bounds_bg = Arc::clone(&bounds);
    let cfg_bg = Arc::clone(&runtime_cfg);
    let pick_bg = Arc::clone(&picking_color);
    let proxy_bg = proxy.clone();

    thread::spawn(move || {
        let audio = CoreAudioEngine::new();
        let spectrum = LoopbackSpectrum::start();
        let mut sysmon = SystemMonitor::new();
        let mut metrics: SystemMetrics = sysmon.sample();
        let mut last_fs_check = Instant::now();
        let mut last_slow_check = Instant::now();
        let mut last_bt_check = Instant::now();
        let mut last_trim_check = Instant::now();

        let mut fs_hidden = false;
        let mut fs_consec: u8 = 0;
        let mut prev_fg: isize = 0;
        let mut prev_lbtn = false;
        let mut prev_hk_dash = false;
        let mut prev_hk_voice = false;
        let mut prev_hk_spot = false;
        let mut prev_hk_dict = false;
        let mut prev_hk_repaste = false;
        let mut prev_hk_settings = false;
        let mut prev_hk_dropzone = false;
        let mut prev_hk_memo = false;
        let mut prev_hk_mute = false;
        let mut prev_esc = false;
        let mut hold_down_since: Option<Instant> = None;
        let mut dict_hold_active = false;
        let mut prev_lock_mask: Option<u32> = None;
        let mut prev_charging: Option<bool> = None;
        let mut prev_online: Option<bool> = None;
        let mut prev_bt: Option<Vec<String>> = None;

        let mut call_active = false;
        let mut call_app = String::new();
        let mut call_muted = false;
        let mut batt_pct: u8 = 100;
        let mut batt_charging = false;

        loop {
            let frame_start = Instant::now();
            let cfg = cfg_bg.lock().map(|g| *g).unwrap_or_default();

            // Drain any pending IPC CoreAudio commands on the COM-initialized audio thread
            while let Ok(cmd) = audio_rx.try_recv() {
                match cmd {
                    IpcMsg::SetVolume { val } => audio.set_master_volume(val),
                    IpcMsg::ToggleMute => {
                        let (cur_v, cur_m) = audio.master_volume();
                        audio.set_master_volume(if cur_m || cur_v < 0.01 { 0.35 } else { 0.0 });
                    }
                    IpcMsg::ToggleMicMute => {
                        call_muted = audio.toggle_mic_mute();
                    }
                    _ => {}
                }
            }

            let now = Instant::now();

            // Fullscreen check every 280ms with 2-sample (~560ms) hide debounce (respects user fullscreen_hide setting)
            let mut fs_change: Option<bool> = None;
            if !cfg.fullscreen_hide {
                fs_consec = 0;
                if fs_hidden {
                    fs_hidden = false;
                    fs_change = Some(false);
                }
            } else if now.duration_since(last_fs_check) >= Duration::from_millis(280) {
                last_fs_check = now;
                let is_fs = is_primary_monitor_fullscreen(raw_hwnd);
                if is_fs {
                    fs_consec = fs_consec.saturating_add(1);
                    if !fs_hidden && fs_consec >= 2 {
                        fs_hidden = true;
                        fs_change = Some(true);
                    }
                } else {
                    fs_consec = 0;
                    if fs_hidden {
                        fs_hidden = false;
                        fs_change = Some(false);
                    }
                }
            }

            if fs_hidden {
                if let Some(h) = fs_change {
                    let _ = proxy_bg.send_event(UserEvent::Tick {
                        js_payload: String::new(),
                        want_ignore_cursor: true,
                        fullscreen_hide: Some(h),
                        raise_topmost: false,
                    });
                }
                thread::sleep(Duration::from_millis(120));
                continue;
            }

            // Re-assert HWND_TOPMOST once whenever foreground window changes (e.g. WacOS minimize/switch)
            let cur_fg = unsafe { GetForegroundWindow() as isize };
            let raise_topmost = cur_fg != prev_fg;
            if raise_topmost {
                prev_fg = cur_fg;
            }

            // Dynamic Global Hotkeys (fully rebindable from Settings -> Keybinds!)
            let ctrl = key_down(VK_CONTROL);
            let alt = key_down(VK_MENU);
            let shift = key_down(VK_SHIFT);
            let win = key_down(VK_LWIN_CODE) || key_down(VK_RWIN_CODE);
            let hk_dash = cfg.dashboard.matches(ctrl, alt, shift, win);
            let hk_voice = cfg.voice.matches(ctrl, alt, shift, win);
            let hk_spot = cfg.spotlight.matches(ctrl, alt, shift, win);
            let hk_dict = cfg.dictate_toggle.matches(ctrl, alt, shift, win);
            let hk_repaste = cfg.repaste.matches(ctrl, alt, shift, win);
            let hk_settings = cfg.settings.matches(ctrl, alt, shift, win);
            let hk_dropzone = cfg.dropzone.matches(ctrl, alt, shift, win);
            let hk_memo = cfg.quick_memo.matches(ctrl, alt, shift, win);
            let hk_mute = cfg.mute_voice.matches(ctrl, alt, shift, win);
            let esc = key_down(VK_ESCAPE);

            let trigger_dash = hk_dash && !prev_hk_dash;
            let trigger_voice = hk_voice && !prev_hk_voice;
            let trigger_spot = hk_spot && !prev_hk_spot;
            let trigger_dict = hk_dict && !prev_hk_dict;
            let trigger_repaste = hk_repaste && !prev_hk_repaste;
            let trigger_settings = hk_settings && !prev_hk_settings;
            let trigger_dropzone = hk_dropzone && !prev_hk_dropzone;
            let trigger_memo = hk_memo && !prev_hk_memo;
            let trigger_mute = hk_mute && !prev_hk_mute;
            let trigger_esc = esc && !prev_esc;

            prev_hk_dash = hk_dash;
            prev_hk_voice = hk_voice;
            prev_hk_spot = hk_spot;
            prev_hk_dict = hk_dict;
            prev_hk_repaste = hk_repaste;
            prev_hk_settings = hk_settings;
            prev_hk_dropzone = hk_dropzone;
            prev_hk_memo = hk_memo;
            prev_hk_mute = hk_mute;
            prev_esc = esc;

            // Configurable Hold-to-Dictate key (>=135ms)
            let hold_key_active = if cfg.dict_hold_vk == 0 {
                false
            } else if cfg.dict_hold_vk == VK_RMENU {
                key_down(VK_RMENU) && !ctrl && !shift
            } else {
                key_down(cfg.dict_hold_vk) && !alt && !shift
            };
            if hold_key_active {
                let started = *hold_down_since.get_or_insert(now);
                if now.duration_since(started) >= Duration::from_millis(135) {
                    dict_hold_active = true;
                }
            } else {
                hold_down_since = None;
                dict_hold_active = false;
            }

            // Real-time 60fps WASAPI peaks, 3-band loopback spectrum (Bass / Mid / Treble), & volume
            let spk_peak = audio.render_peak();
            let mic_peak = audio.capture_peak();
            let (bass, mid, treble) = spectrum.bands();
            let (vol, muted) = audio.master_volume();

            // Instant Lock Keys edge detection
            let lmask = get_lock_keys_mask();
            let mut lock_ev: Option<(&'static str, bool)> = None;
            if let Some(prev) = prev_lock_mask {
                if lmask != prev {
                    let diff = lmask ^ prev;
                    if (diff & 1) != 0 {
                        lock_ev = Some(("CAPS", (lmask & 1) != 0));
                    } else if (diff & 2) != 0 {
                        lock_ev = Some(("NUM", (lmask & 2) != 0));
                    }
                }
            }
            prev_lock_mask = Some(lmask);

            // Slow 1.1s telemetry: CPU/RAM/Disk, Battery, Network, Active Call
            let mut batt_ev: Option<(u8, bool)> = None;
            let mut net_ev: Option<bool> = None;
            if now.duration_since(last_slow_check) >= Duration::from_millis(1100) {
                last_slow_check = now;
                metrics = sysmon.sample();

                let b = get_battery_info();
                if b.present != 0 {
                    let chg = b.charging != 0;
                    batt_pct = b.percent;
                    batt_charging = chg;
                    if let Some(pc) = prev_charging {
                        if chg != pc && chg {
                            batt_ev = Some((b.percent, true));
                        }
                    }
                    if !chg && b.percent <= 20 && b.percent > 0 {
                        batt_ev = Some((b.percent, false));
                    }
                    prev_charging = Some(chg);
                }

                let net = get_network_info();
                let is_online = net.online != 0;
                if let Some(po) = prev_online {
                    if is_online != po {
                        net_ev = Some(is_online);
                    }
                }
                prev_online = Some(is_online);

                let mic_hw = is_mic_capture_active();
                let app = detect_call_app().unwrap_or_default();
                call_active = mic_hw && !app.is_empty();
                call_app = app;
                if call_active {
                    call_muted = audio.mic_muted();
                }
            }

            // Bluetooth scan every 4.2s
            let mut bt_ev: Option<(String, bool)> = None;
            if now.duration_since(last_bt_check) >= Duration::from_millis(4200) {
                last_bt_check = now;
                let cur_bt = list_connected_bluetooth_devices();
                if let Some(prev) = &prev_bt {
                    if let Some(added) = cur_bt.iter().find(|n| !prev.contains(n)) {
                        bt_ev = Some((added.clone(), true));
                    } else if let Some(rem) = prev.iter().find(|n| !cur_bt.contains(n)) {
                        bt_ev = Some((rem.clone(), false));
                    }
                }
                prev_bt = Some(cur_bt);
            }

            // Cursor position in logical DIPs relative to the virtual 920x540 center coordinate space (including x_offset)
            let mut pt: POINT = unsafe { zeroed() };
            unsafe { GetCursorPos(&mut pt) };
            let mx = (pt.x as f64 / scale_factor) - (virtual_x + cfg.x_offset);
            let my = (pt.y as f64 / scale_factor) - win_y;
            let lbtn = key_down(VK_LBUTTON);
            let just_clicked = lbtn && !prev_lbtn;
            prev_lbtn = lbtn;

            let b = bounds_bg.lock().map(|g| *g).unwrap_or_default();
            let cx = CANVAS_W * 0.5;
            let ear = if b.h > 30.0 { 20.0 } else { 12.0 };
            // When tucked (h <= 6px) for Chrome tab-bar dodge, ONLY top 2px accepts cursor so tabs below are 100% click-through!
            let inside_notch = if b.h <= 6.0 && !b.expanded {
                (mx - cx).abs() <= 140.0 && my >= -2.0 && my <= 2.0
            } else {
                (mx - cx).abs() <= (b.w * 0.5 + ear) && my >= -2.0 && my <= (b.h + 4.0)
            };
            let top_strip_hover = (mx - cx).abs() <= (b.w * 0.5 + 34.0).max(165.0) && my <= 2.0 && my >= -2.0;
            let dragging_near_top = lbtn && (mx - cx).abs() <= 210.0 && my >= 0.0 && my <= 68.0;
            let want_ignore = pick_bg.load(Ordering::Relaxed)
                || !(inside_notch || top_strip_hover || dragging_near_top);

            let click_outside = just_clicked && b.expanded && !b.pinned && !inside_notch;

            // Periodic Working Set trim every 60s when idle
            if !b.expanded && now.duration_since(last_trim_check) >= Duration::from_secs(60) {
                last_trim_check = now;
                trim_process_working_set();
            }

            // Build ultra-compact JSON frame for WebView2 60fps loop
            let payload = serde_json::json!({
                "spk": (spk_peak * 1000.0).round() / 1000.0,
                "mic": (mic_peak * 1000.0).round() / 1000.0,
                "bass": (bass * 1000.0).round() / 1000.0,
                "mid": (mid * 1000.0).round() / 1000.0,
                "treble": (treble * 1000.0).round() / 1000.0,
                "vol": (vol * 1000.0).round() / 1000.0,
                "muted": muted,
                "mx": mx.round(),
                "my": my.round(),
                "lbtn": lbtn,
                "inside": inside_notch,
                "topStrip": top_strip_hover,
                "clickOut": click_outside,
                "hkDash": trigger_dash,
                "hkVoice": trigger_voice,
                "hkSpotlight": trigger_spot,
                "hkDictToggle": trigger_dict,
                "hkRepaste": trigger_repaste,
                "hkSettings": trigger_settings,
                "hkDropzone": trigger_dropzone,
                "hkQuickMemo": trigger_memo,
                "hkMuteVoice": trigger_mute,
                "dictHold": dict_hold_active,
                "hkEsc": trigger_esc,
                "cpu": metrics.cpu_pct,
                "ram": metrics.ram_pct,
                "disk": metrics.disk_pct,
                "battPct": batt_pct,
                "battChg": batt_charging,
                "callActive": call_active,
                "callApp": call_app,
                "callMuted": call_muted,
                "lockEv": lock_ev,
                "battEv": batt_ev,
                "netEv": net_ev,
                "btEv": bt_ev,
            })
            .to_string();

            let _ = proxy_bg.send_event(UserEvent::Tick {
                js_payload: payload,
                want_ignore_cursor: want_ignore,
                fullscreen_hide: fs_change,
                raise_topmost,
            });

            let elapsed = frame_start.elapsed();
            if elapsed < Duration::from_millis(16) {
                thread::sleep(Duration::from_millis(16) - elapsed);
            }
        }
    });

    let mut last_ignore = true;

    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        match event {
            Event::UserEvent(UserEvent::Tick {
                js_payload,
                want_ignore_cursor,
                fullscreen_hide,
                raise_topmost,
            }) => {
                if let Some(hide) = fullscreen_hide {
                    unsafe {
                        ShowWindow(
                            raw_hwnd as HWND,
                            if hide { SW_HIDE } else { SW_SHOWNOACTIVATE },
                        );
                    }
                    apply_overlay_styles(raw_hwnd as HWND, want_ignore_cursor);
                } else if raise_topmost {
                    unsafe {
                        SetWindowPos(
                            raw_hwnd as HWND,
                            HWND_TOPMOST,
                            0,
                            0,
                            0,
                            0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                        );
                    }
                }
                if want_ignore_cursor != last_ignore {
                    last_ignore = want_ignore_cursor;
                    apply_overlay_styles(raw_hwnd as HWND, want_ignore_cursor);
                }
                if !js_payload.is_empty() {
                    let script = format!("window.__jarvisTick && window.__jarvisTick({js_payload});");
                    let _ = webview.evaluate_script(&script);
                }
            }
            Event::UserEvent(UserEvent::EvalJs(script)) => {
                let _ = webview.evaluate_script(&script);
            }
            Event::UserEvent(UserEvent::FocusWindow) => {
                last_ignore = false;
                apply_overlay_styles(raw_hwnd as HWND, false);
                unsafe {
                    SetForegroundWindow(raw_hwnd as HWND);
                }
            }
            Event::UserEvent(UserEvent::SetIgnoreCursor(ign)) => {
                last_ignore = ign;
                apply_overlay_styles(raw_hwnd as HWND, ign);
            }
            Event::UserEvent(UserEvent::SetXOffset(x_off)) => {
                unsafe {
                    SetWindowPos(
                        raw_hwnd as HWND,
                        HWND_TOPMOST,
                        ((virtual_x + x_off) * scale_factor).round() as i32,
                        (win_y * scale_factor).round() as i32,
                        0,
                        0,
                        SWP_NOSIZE | SWP_NOACTIVATE,
                    );
                }
            }
            Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } => {
                unsafe { timeEndPeriod(1) };
                *control_flow = ControlFlow::Exit;
            }
            _ => {}
        }
    });
}
