//! Native Win32 system monitor (CPU %, RAM %, Disk %), active call window detection,
//! media transport keys, and WAV sound playback.

#![cfg(windows)]

use std::ffi::OsString;
use std::mem::{size_of, zeroed};
use std::os::windows::ffi::OsStringExt;
use std::ptr::null_mut;

use windows_sys::Win32::Foundation::{BOOL, FILETIME, HWND, LPARAM};
use windows_sys::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_FILENAME, SND_NODEFAULT};
use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
use windows_sys::Win32::System::SystemInformation::{GlobalMemoryStatusEx, MEMORYSTATUSEX};
use windows_sys::Win32::System::Threading::GetSystemTimes;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    keybd_event, KEYEVENTF_KEYUP, VK_MEDIA_NEXT_TRACK, VK_MEDIA_PLAY_PAUSE, VK_MEDIA_PREV_TRACK,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{EnumWindows, GetWindowTextW, IsWindowVisible};

#[derive(Debug, Clone, Copy, Default)]
pub struct SystemMetrics {
    pub cpu_pct: u8,
    pub ram_pct: u8,
    pub disk_pct: u8,
}

pub struct SystemMonitor {
    prev_idle: u64,
    prev_kernel: u64,
    prev_user: u64,
    last_cpu: u8,
}

impl SystemMonitor {
    pub fn new() -> Self {
        let mut s = Self {
            prev_idle: 0,
            prev_kernel: 0,
            prev_user: 0,
            last_cpu: 0,
        };
        let _ = s.sample();
        s
    }

    pub fn sample(&mut self) -> SystemMetrics {
        let cpu_pct = self.sample_cpu();
        let ram_pct = sample_ram_pct();
        let disk_pct = sample_disk_pct();
        SystemMetrics {
            cpu_pct,
            ram_pct,
            disk_pct,
        }
    }

    fn sample_cpu(&mut self) -> u8 {
        unsafe {
            let mut idle: FILETIME = zeroed();
            let mut kernel: FILETIME = zeroed();
            let mut user: FILETIME = zeroed();
            if GetSystemTimes(&mut idle, &mut kernel, &mut user) == 0 {
                return self.last_cpu;
            }
            let to_u64 = |ft: FILETIME| ((ft.dwHighDateTime as u64) << 32) | (ft.dwLowDateTime as u64);
            let i = to_u64(idle);
            let k = to_u64(kernel);
            let u = to_u64(user);
            if self.prev_kernel > 0 {
                let di = i.saturating_sub(self.prev_idle);
                let dk = k.saturating_sub(self.prev_kernel);
                let du = u.saturating_sub(self.prev_user);
                let total = dk.saturating_add(du);
                if total > 0 {
                    let busy = total.saturating_sub(di);
                    self.last_cpu = ((busy * 100) / total).min(100) as u8;
                }
            }
            self.prev_idle = i;
            self.prev_kernel = k;
            self.prev_user = u;
            self.last_cpu
        }
    }
}

fn sample_ram_pct() -> u8 {
    unsafe {
        let mut mem: MEMORYSTATUSEX = zeroed();
        mem.dwLength = size_of::<MEMORYSTATUSEX>() as u32;
        if GlobalMemoryStatusEx(&mut mem) != 0 {
            (mem.dwMemoryLoad as u8).min(100)
        } else {
            0
        }
    }
}

fn sample_disk_pct() -> u8 {
    unsafe {
        let root: Vec<u16> = "C:\\\0".encode_utf16().collect();
        let mut free_avail: u64 = 0;
        let mut total: u64 = 0;
        let mut total_free: u64 = 0;
        if GetDiskFreeSpaceExW(root.as_ptr(), &mut free_avail, &mut total, &mut total_free) != 0
            && total > 0
        {
            let used = total.saturating_sub(total_free);
            ((used * 100) / total).min(100) as u8
        } else {
            0
        }
    }
}

/// Send instant OS media key (`play_pause`, `next_track`, `prev_track`).
pub fn send_media_action(action: &str) {
    let vk = match action {
        "play_pause" => VK_MEDIA_PLAY_PAUSE as u8,
        "next_track" => VK_MEDIA_NEXT_TRACK as u8,
        "prev_track" => VK_MEDIA_PREV_TRACK as u8,
        _ => return,
    };
    unsafe {
        keybd_event(vk, 0, 0, 0);
        keybd_event(vk, 0, KEYEVENTF_KEYUP, 0);
    }
}

/// Play a local WAV file asynchronously via Win32 PlaySoundW (used for iPhone timer wheel ticks & alarm chime).
pub fn play_wav_async(path: &str) {
    let wide: Vec<u16> = path.encode_utf16().chain(std::iter::once(0)).collect();
    unsafe {
        PlaySoundW(wide.as_ptr(), null_mut(), SND_FILENAME | SND_ASYNC | SND_NODEFAULT);
    }
}

const CALL_HINTS: &[(&str, &str)] = &[
    ("discord", "Discord"),
    ("meet.google", "Meet"),
    ("google meet", "Meet"),
    ("zoom meeting", "Zoom"),
    ("zoom workplace", "Zoom"),
    ("microsoft teams", "Teams"),
    ("whatsapp", "WhatsApp"),
];

unsafe extern "system" fn enum_call_cb(hwnd: HWND, lparam: LPARAM) -> BOOL {
    if IsWindowVisible(hwnd) == 0 {
        return 1;
    }
    let mut buf = [0u16; 256];
    let len = GetWindowTextW(hwnd, buf.as_mut_ptr(), buf.len() as i32);
    if len > 0 {
        let title = OsString::from_wide(&buf[..len as usize])
            .to_string_lossy()
            .to_lowercase();
        for &(needle, label) in CALL_HINTS {
            if title.contains(needle) {
                let out = &mut *(lparam as *mut String);
                *out = label.to_string();
                return 0;
            }
        }
    }
    1
}

/// Detect whether a Discord / Meet / Zoom / Teams / WhatsApp window is open.
pub fn detect_call_app() -> Option<String> {
    let mut found = String::new();
    unsafe {
        EnumWindows(Some(enum_call_cb), &mut found as *mut String as LPARAM);
    }
    if found.is_empty() {
        None
    } else {
        Some(found)
    }
}
