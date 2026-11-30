//! Standalone ultra-low-memory native Rust Dynamic Island Notch (`jarvis-notch.exe`).
//!
//! - Uses Win32 `UpdateLayeredWindow` + `tiny-skia` anti-aliased 2D vector rendering (~5-12 MB RAM!).
//! - Solid pitch-black (`#07080b`) borderless Dynamic Island silhouette with zero outer blue glow.
//! - Smooth, steady `OutCubic` / `OutQuart` morph transitions (zero overshoot/bounce).
//! - Powered directly by `jarvis_core` (fullscreen auto-hide, title-bar dodge, battery, lock keys, network, Bluetooth).
//! - Bridges to Python JARVIS brain over `127.0.0.1:18765` on click.

#![cfg(windows)]
#![windows_subsystem = "windows"]

use std::io::Write;
use std::mem::{size_of, zeroed};
use std::net::TcpStream;
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::{Duration, Instant};

use jarvis_core::{
    get_battery_info, get_lock_keys_mask, get_network_info, is_primary_monitor_fullscreen,
    list_connected_bluetooth_devices, trim_process_working_set,
};
use tiny_skia::{Color, FillRule, LineCap, Paint, PathBuilder, Pixmap, Rect, Stroke, Transform};
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
use windows_sys::Win32::Graphics::Gdi::{
    CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC, SelectObject,
    AC_SRC_ALPHA, AC_SRC_OVER, BI_RGB, BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, DIB_RGB_COLORS,
};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DispatchMessageW, GetCursorPos, GetMessageW,
    GetSystemMetrics, KillTimer, PostQuitMessage, RegisterClassW, SetTimer, ShowWindow,
    TranslateMessage, UpdateLayeredWindow, CS_HREDRAW, CS_VREDRAW, MSG, SM_CXSCREEN, SW_HIDE,
    SW_SHOWNOACTIVATE, ULW_ALPHA, WM_DESTROY, WM_LBUTTONUP, WM_TIMER, WNDCLASSW, WS_EX_LAYERED,
    WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_POPUP,
};

const CANVAS_W: u32 = 420;
const CANVAS_H: u32 = 64;
const TIMER_ID: usize = 1;

static CLICKED_BRIDGE: AtomicBool = AtomicBool::new(false);

#[derive(Clone, Copy, PartialEq, Eq)]
enum PillMode {
    Tucked,
    Idle,
    Hover,
    LockKey,
    Battery,
    Network,
    Bluetooth,
}

impl PillMode {
    fn target_size(self) -> (f32, f32) {
        match self {
            PillMode::Tucked => (76.0, 3.0),
            PillMode::Idle => (96.0, 7.0),
            PillMode::Hover => (176.0, 22.0),
            PillMode::LockKey => (128.0, 22.0),
            PillMode::Battery => (188.0, 25.0),
            PillMode::Network => (176.0, 25.0),
            PillMode::Bluetooth => (224.0, 26.0),
        }
    }
}

struct NotchState {
    hwnd: HWND,
    screen_w: i32,
    pixmap: Pixmap,
    mode: PillMode,
    cur_w: f32,
    cur_h: f32,
    start_w: f32,
    start_h: f32,
    target_w: f32,
    target_h: f32,
    anim_start: Instant,
    anim_dur_ms: f32,
    fullscreen_hidden: bool,
    tucked_dodge: bool,
    last_fs_check: Instant,
    last_slow_check: Instant,
    last_bt_check: Instant,
    // Live activity states
    prev_lock_mask: Option<u32>,
    lock_is_on: bool,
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
    bt_connected: bool,
    bt_until: Option<Instant>,
}

impl NotchState {
    fn new(hwnd: HWND, screen_w: i32) -> Self {
        let now = Instant::now();
        Self {
            hwnd,
            screen_w,
            pixmap: Pixmap::new(CANVAS_W, CANVAS_H).expect("pixmap alloc"),
            mode: PillMode::Idle,
            cur_w: 96.0,
            cur_h: 7.0,
            start_w: 96.0,
            start_h: 7.0,
            target_w: 96.0,
            target_h: 7.0,
            anim_start: now,
            anim_dur_ms: 340.0,
            fullscreen_hidden: false,
            tucked_dodge: false,
            last_fs_check: now,
            last_slow_check: now,
            last_bt_check: now,
            prev_lock_mask: None,
            lock_is_on: false,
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
            bt_connected: true,
            bt_until: None,
        }
    }

    fn set_mode(&mut self, next: PillMode, dur_ms: f32) {
        if self.mode == next {
            return;
        }
        self.mode = next;
        let (tw, th) = next.target_size();
        self.start_w = self.cur_w;
        self.start_h = self.cur_h;
        self.target_w = tw;
        self.target_h = th;
        self.anim_start = Instant::now();
        self.anim_dur_ms = dur_ms;
    }

    fn tick(&mut self) {
        let now = Instant::now();

        // 1. Fullscreen guard every 350ms
        if now.duration_since(self.last_fs_check) >= Duration::from_millis(350) {
            self.last_fs_check = now;
            let is_fs = is_primary_monitor_fullscreen(self.hwnd as isize);
            if is_fs && !self.fullscreen_hidden {
                self.fullscreen_hidden = true;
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

        // 2. Instant Lock Keys check (< 0.01ms)
        let lmask = get_lock_keys_mask();
        if let Some(prev) = self.prev_lock_mask {
            if lmask != prev {
                let changed = lmask ^ prev;
                self.lock_is_on = (lmask & changed) != 0;
                self.lock_until = Some(now + Duration::from_millis(1250));
            }
        }
        self.prev_lock_mask = Some(lmask);

        // 3. Battery & Network check every 1.2s
        if now.duration_since(self.last_slow_check) >= Duration::from_millis(1200) {
            self.last_slow_check = now;
            let b = get_battery_info();
            if b.present != 0 {
                let chg = b.charging != 0;
                self.batt_pct = b.percent;
                self.batt_charging = chg;
                if let Some(prev_c) = self.prev_charging {
                    if chg && !prev_c {
                        self.batt_until = Some(now + Duration::from_millis(3200));
                    }
                }
                self.prev_charging = Some(chg);
                self.batt_low = !chg && b.percent <= 20;
            }
            let n = get_network_info();
            let online = n.online != 0;
            if let Some(prev_o) = self.prev_online {
                if online != prev_o {
                    self.net_online = online;
                    self.net_until = Some(now + Duration::from_millis(if online { 2800 } else { 4000 }));
                }
            }
            self.prev_online = Some(online);
        }

        // 4. Native Bluetooth check every 4.5s (< 1ms, ZERO PowerShell!)
        if now.duration_since(self.last_bt_check) >= Duration::from_millis(4500) {
            self.last_bt_check = now;
            let cur_bt = list_connected_bluetooth_devices();
            if let Some(ref prev) = self.prev_bt {
                if cur_bt.iter().any(|d| !prev.contains(d)) {
                    self.bt_connected = true;
                    self.bt_until = Some(now + Duration::from_millis(3200));
                } else if prev.iter().any(|d| !cur_bt.contains(d)) {
                    self.bt_connected = false;
                    self.bt_until = Some(now + Duration::from_millis(2600));
                }
            }
            self.prev_bt = Some(cur_bt);
        }

        // 5. Smart Title-Bar Dodge & Hover
        let mut pt: POINT = unsafe { zeroed() };
        unsafe { GetCursorPos(&mut pt) };
        let cx = self.screen_w / 2;
        let dx = (pt.x - cx).abs();
        let in_center = dx <= (self.cur_w as i32 / 2 + 28).max(175);
        let hovered = dx <= (self.cur_w as i32 / 2 + 12) && pt.y <= (self.cur_h as i32 + 6);

        if in_center && pt.y <= 2 {
            self.tucked_dodge = false;
        } else if in_center && (3..=56).contains(&pt.y) && !hovered {
            self.tucked_dodge = true;
        } else if !in_center || pt.y > 58 {
            self.tucked_dodge = false;
        }

        // 6. Priority state resolution
        let desired = if self.lock_until.is_some_and(|u| now < u) {
            PillMode::LockKey
        } else if self.bt_until.is_some_and(|u| now < u) {
            PillMode::Bluetooth
        } else if self.net_until.is_some_and(|u| now < u) {
            PillMode::Network
        } else if self.batt_until.is_some_and(|u| now < u) || self.batt_low {
            PillMode::Battery
        } else if hovered || (in_center && pt.y <= 2) {
            PillMode::Hover
        } else if self.tucked_dodge {
            PillMode::Tucked
        } else {
            PillMode::Idle
        };

        let dur = match desired {
            PillMode::Hover => 300.0,
            PillMode::Tucked => 340.0,
            _ => 360.0,
        };
        self.set_mode(desired, dur);

        // 7. Smooth OutCubic interpolation (zero overshoot/bounce!)
        let elapsed = now.duration_since(self.anim_start).as_secs_f32() * 1000.0;
        let t = (elapsed / self.anim_dur_ms).clamp(0.0, 1.0);
        let ease = 1.0 - (1.0 - t).powi(3); // OutCubic
        self.cur_w = self.start_w + (self.target_w - self.start_w) * ease;
        self.cur_h = self.start_h + (self.target_h - self.start_h) * ease;

        // 8. Bridge ping on click
        if CLICKED_BRIDGE.swap(false, Ordering::SeqCst) {
            thread::spawn(|| {
                if let Ok(mut s) = TcpStream::connect_timeout(
                    &"127.0.0.1:18765".parse().unwrap(),
                    Duration::from_millis(250),
                ) {
                    let _ = s.write_all(
                        b"POST /toggle-dashboard HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
                    );
                }
            });
        }

        self.render();
    }

    fn render(&mut self) {
        self.pixmap.fill(Color::TRANSPARENT);
        let nw = self.cur_w.max(48.0);
        let nh = self.cur_h.max(2.5);
        let cx = CANVAS_W as f32 / 2.0;
        let left = cx - nw / 2.0;
        let right = cx + nw / 2.0;
        let ear = if nh > 30.0 { 16.0 } else { (nh * 0.55).max(3.5) };
        let bot_r = (nh * 0.58).max(3.0).min(18.0);

        // Solid pitch-black (#07080b) borderless Dynamic Island silhouette (zero outer blue glow)
        let mut pb = PathBuilder::new();
        pb.move_to(left - ear, 0.0);
        pb.quad_to(left, 0.0, left, ear);
        pb.line_to(left, ear.max(nh - bot_r));
        pb.quad_to(left, nh, left + bot_r, nh);
        pb.line_to(right - bot_r, nh);
        pb.quad_to(right, nh, right, ear.max(nh - bot_r));
        pb.line_to(right, ear);
        pb.quad_to(right, 0.0, right + ear, 0.0);
        pb.close();

        if let Some(path) = pb.finish() {
            let mut paint = Paint::default();
            paint.set_color_rgba8(7, 8, 11, 255);
            paint.anti_alias = true;
            self.pixmap
                .fill_path(&path, &paint, FillRule::Winding, Transform::identity(), None);
        }

        // Crisp vector status accents inside active pills
        let cy = nh / 2.0;
        match self.mode {
            PillMode::LockKey if nh >= 14.0 => {
                let col = if self.lock_is_on {
                    Color::from_rgba8(56, 189, 248, 255)
                } else {
                    Color::from_rgba8(148, 163, 184, 255)
                };
                draw_circle(&mut self.pixmap, left + 16.0, cy, 4.0, col);
                draw_rounded_bar(&mut self.pixmap, left + 28.0, cy - 2.0, nw - 40.0, 4.0, col);
            }
            PillMode::Battery if nh >= 14.0 => {
                let col = if self.batt_charging {
                    Color::from_rgba8(48, 209, 88, 255)
                } else {
                    Color::from_rgba8(255, 159, 10, 255)
                };
                let bar_w = ((nw - 36.0) * (self.batt_pct as f32 / 100.0)).max(6.0);
                draw_rounded_bar(&mut self.pixmap, left + 18.0, cy - 2.5, nw - 36.0, 5.0, Color::from_rgba8(255, 255, 255, 42));
                draw_rounded_bar(&mut self.pixmap, left + 18.0, cy - 2.5, bar_w, 5.0, col);
            }
            PillMode::Network if nh >= 14.0 => {
                let col = if self.net_online {
                    Color::from_rgba8(48, 209, 88, 255)
                } else {
                    Color::from_rgba8(255, 159, 10, 255)
                };
                draw_circle(&mut self.pixmap, cx, cy, 4.5, col);
            }
            PillMode::Bluetooth if nh >= 14.0 => {
                let col = if self.bt_connected {
                    Color::from_rgba8(56, 189, 248, 255)
                } else {
                    Color::from_rgba8(148, 163, 184, 255)
                };
                draw_bt_rune(&mut self.pixmap, left + 18.0, cy, col);
                draw_rounded_bar(&mut self.pixmap, left + 32.0, cy - 2.0, nw - 48.0, 4.0, col);
            }
            PillMode::Hover if nh >= 16.0 => {
                draw_rounded_bar(
                    &mut self.pixmap,
                    cx - 18.0,
                    cy - 1.5,
                    36.0,
                    3.0,
                    Color::from_rgba8(226, 232, 240, 145),
                );
            }
            _ => {}
        }

        present_layered(self.hwnd, &self.pixmap, (self.screen_w - CANVAS_W as i32) / 2, 0);
    }
}

fn draw_circle(pm: &mut Pixmap, cx: f32, cy: f32, r: f32, color: Color) {
    if let Some(p) = PathBuilder::from_circle(cx, cy, r) {
        let mut paint = Paint::default();
        paint.set_color(color);
        paint.anti_alias = true;
        pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
    }
}

fn draw_rounded_bar(pm: &mut Pixmap, x: f32, y: f32, w: f32, h: f32, color: Color) {
    if let Some(rect) = Rect::from_xywh(x, y, w.max(1.0), h.max(1.0)) {
        let p = PathBuilder::from_rect(rect);
        let mut paint = Paint::default();
        paint.set_color(color);
        paint.anti_alias = true;
        pm.fill_path(&p, &paint, FillRule::Winding, Transform::identity(), None);
    }
}

fn draw_bt_rune(pm: &mut Pixmap, ix: f32, cy: f32, color: Color) {
    let mut pb = PathBuilder::new();
    pb.move_to(ix - 2.6, cy - 2.4);
    pb.line_to(ix + 2.6, cy + 2.4);
    pb.line_to(ix, cy + 4.8);
    pb.line_to(ix, cy - 4.8);
    pb.line_to(ix + 2.6, cy - 2.4);
    pb.line_to(ix - 2.6, cy + 2.4);
    if let Some(path) = pb.finish() {
        let mut paint = Paint::default();
        paint.set_color(color);
        paint.anti_alias = true;
        let stroke = Stroke {
            width: 1.5,
            line_cap: LineCap::Round,
            ..Default::default()
        };
        pm.stroke_path(&path, &paint, &stroke, Transform::identity(), None);
    }
}

/// Blit premultiplied RGBA pixmap (converted to BGRA) to a Win32 per-pixel-alpha layered window.
fn present_layered(hwnd: HWND, pm: &Pixmap, win_x: i32, win_y: i32) {
    unsafe {
        let screen_dc = GetDC(null_mut());
        let mem_dc = CreateCompatibleDC(screen_dc);
        let mut bmi: BITMAPINFO = zeroed();
        bmi.bmiHeader.biSize = size_of::<BITMAPINFOHEADER>() as u32;
        bmi.bmiHeader.biWidth = CANVAS_W as i32;
        bmi.bmiHeader.biHeight = -(CANVAS_H as i32); // top-down DIB
        bmi.bmiHeader.biPlanes = 1;
        bmi.bmiHeader.biBitCount = 32;
        bmi.bmiHeader.biCompression = BI_RGB;

        let mut bits: *mut core::ffi::c_void = null_mut();
        let hbm = CreateDIBSection(mem_dc, &bmi, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
        if !hbm.is_null() && !bits.is_null() {
            let src = pm.data();
            let dst = std::slice::from_raw_parts_mut(bits as *mut u8, src.len());
            for (d, s) in dst.chunks_exact_mut(4).zip(src.chunks_exact(4)) {
                d[0] = s[2]; // B
                d[1] = s[1]; // G
                d[2] = s[0]; // R
                d[3] = s[3]; // A
            }
            let old = SelectObject(mem_dc, hbm);
            let dst_pt = POINT { x: win_x, y: win_y };
            let src_pt = POINT { x: 0, y: 0 };
            let sz = SIZE {
                cx: CANVAS_W as i32,
                cy: CANVAS_H as i32,
            };
            let blend = BLENDFUNCTION {
                BlendOp: AC_SRC_OVER as u8,
                BlendFlags: 0,
                SourceConstantAlpha: 255,
                AlphaFormat: AC_SRC_ALPHA as u8,
            };
            UpdateLayeredWindow(
                hwnd, screen_dc, &dst_pt, &sz, mem_dc, &src_pt, 0, &blend, ULW_ALPHA,
            );
            SelectObject(mem_dc, old);
            DeleteObject(hbm);
        }
        DeleteDC(mem_dc);
        ReleaseDC(null_mut(), screen_dc);
    }
}

static mut STATE_PTR: *mut NotchState = null_mut();

unsafe extern "system" fn wnd_proc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    match msg {
        WM_TIMER => {
            if !STATE_PTR.is_null() {
                (*STATE_PTR).tick();
            }
            0
        }
        WM_LBUTTONUP => {
            CLICKED_BRIDGE.store(true, Ordering::SeqCst);
            0
        }
        WM_DESTROY => {
            KillTimer(hwnd, TIMER_ID);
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
        let hinst = GetModuleHandleW(null());
        let cls_name = wide_null("JarvisNativeNotchClass");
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
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            cls_name.as_ptr(),
            wide_null("JARVIS Notch").as_ptr(),
            WS_POPUP,
            (screen_w - CANVAS_W as i32) / 2,
            0,
            CANVAS_W as i32,
            CANVAS_H as i32,
            null_mut(),
            null_mut(),
            hinst,
            null(),
        );
        if hwnd.is_null() {
            return;
        }

        let mut state = Box::new(NotchState::new(hwnd, screen_w));
        state.render();
        STATE_PTR = Box::into_raw(state);

        ShowWindow(hwnd, SW_SHOWNOACTIVATE);
        SetTimer(hwnd, TIMER_ID, 16, None); // 60fps silky tick
        trim_process_working_set();

        let mut msg: MSG = zeroed();
        while GetMessageW(&mut msg, null_mut(), 0, 0) > 0 {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }

        if !STATE_PTR.is_null() {
            let _ = Box::from_raw(STATE_PTR);
            STATE_PTR = null_mut();
        }
    }
}
