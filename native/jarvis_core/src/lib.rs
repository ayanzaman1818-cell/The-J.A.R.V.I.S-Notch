//! Pure Rust native Windows core engine for The J.A.R.V.I.S Notch.
//!
//! Shared by both:
//! - Phase 1: `jarvis_ffi` (`jarvis_native.dll`) called from Python via ctypes (eliminates PowerShell spawns & reduces RAM)
//! - Phase 2: Standalone native Rust Dynamic Island UI binary (`jarvis-notch.exe`)

#![cfg(windows)]

pub mod audio;
pub mod sysinfo;

use std::ffi::OsString;
use std::mem::{size_of, zeroed};
use std::os::windows::ffi::OsStringExt;
use std::ptr::null_mut;

use windows_sys::Win32::Devices::Bluetooth::{
    BluetoothFindDeviceClose, BluetoothFindFirstDevice, BluetoothFindNextDevice,
    BLUETOOTH_DEVICE_INFO, BLUETOOTH_DEVICE_SEARCH_PARAMS,
};
use windows_sys::Win32::Foundation::{HWND, RECT};
use windows_sys::Win32::Graphics::Gdi::{
    GetMonitorInfoW, MonitorFromWindow, MONITORINFO, MONITOR_DEFAULTTONEAREST,
};
use windows_sys::Win32::NetworkManagement::IpHelper::{GetIfTable, MIB_IFROW, MIB_IFTABLE};
use windows_sys::Win32::Networking::WinInet::InternetGetConnectedState;
use windows_sys::Win32::System::Power::{GetSystemPowerStatus, SYSTEM_POWER_STATUS};
use windows_sys::Win32::System::ProcessStatus::K32EmptyWorkingSet;
use windows_sys::Win32::System::Threading::GetCurrentProcess;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{GetKeyState, VK_CAPITAL, VK_NUMLOCK};
use windows_sys::Win32::UI::Shell::{
    SHQueryUserNotificationState, QUNS_RUNNING_D3D_FULL_SCREEN,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    GetClassNameW, GetForegroundWindow, GetWindowLongPtrW, GetWindowRect, IsIconic,
    IsWindowVisible, GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT,
};

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct BatteryInfo {
    pub present: u8,
    pub percent: u8,
    pub charging: u8,
    pub ac_online: u8,
    pub secs_left: i32,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct NetworkInfo {
    pub online: u8,
    pub rx_bytes: u64,
    pub tx_bytes: u64,
}

/// Read Windows battery level & charging status in < 0.05ms.
pub fn get_battery_info() -> BatteryInfo {
    unsafe {
        let mut sps: SYSTEM_POWER_STATUS = zeroed();
        if GetSystemPowerStatus(&mut sps) == 0 {
            return BatteryInfo {
                present: 0,
                percent: 100,
                charging: 0,
                ac_online: 1,
                secs_left: -1,
            };
        }
        let no_batt = (sps.BatteryFlag & 128) != 0 || sps.BatteryLifePercent == 255;
        let ac_online = sps.ACLineStatus == 1;
        let charging =
            (sps.BatteryFlag & 8) != 0 || (ac_online && !no_batt && sps.BatteryLifePercent < 100);
        let pct = if no_batt {
            100
        } else {
            sps.BatteryLifePercent.min(100)
        };
        let secs = if sps.BatteryLifeTime == u32::MAX {
            -1
        } else {
            sps.BatteryLifeTime as i32
        };
        BatteryInfo {
            present: u8::from(!no_batt),
            percent: pct,
            charging: u8::from(charging),
            ac_online: u8::from(ac_online),
            secs_left: secs,
        }
    }
}

/// Read Caps Lock and Num Lock toggle states in < 0.01ms.
/// Bit 0 = Caps Lock, Bit 1 = Num Lock.
pub fn get_lock_keys_mask() -> u32 {
    unsafe {
        let caps = (GetKeyState(VK_CAPITAL as i32) & 0x0001) != 0;
        let num = (GetKeyState(VK_NUMLOCK as i32) & 0x0001) != 0;
        (u32::from(caps)) | (u32::from(num) << 1)
    }
}

/// Return true if a fullscreen video, presentation, or game covers the primary monitor.
/// Deliberately ignores QUNS_BUSY (Focus Assist / DND) to avoid false positives on Windows 11.
pub fn is_primary_monitor_fullscreen(exclude_hwnd: isize) -> bool {
    unsafe {
        let mut quns: i32 = 0;
        // Only hide for true exclusive D3D fullscreen games/videos — NOT QUNS_PRESENTATION_MODE,
        // which triggers during screen sharing in Teams/Zoom/Meet and would hide the notch from viewers!
        if SHQueryUserNotificationState(&mut quns) == 0 && quns == QUNS_RUNNING_D3D_FULL_SCREEN {
            return true;
        }

        let fg: HWND = GetForegroundWindow();
        if fg.is_null() || (fg as isize) == exclude_hwnd {
            return false;
        }
        if IsWindowVisible(fg) == 0 || IsIconic(fg) != 0 {
            return false;
        }

        // Tool/overlay/click-through windows (e.g. desktop shells, Genie minimize animators, HUDs)
        // are never fullscreen games or videos.
        let fg_ex = GetWindowLongPtrW(fg, GWL_EXSTYLE) as u32;
        if (fg_ex & (WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)) != 0 {
            return false;
        }

        let mut cls_buf = [0u16; 128];
        let cls_len = GetClassNameW(fg, cls_buf.as_mut_ptr(), cls_buf.len() as i32);
        if cls_len > 0 {
            let cls = OsString::from_wide(&cls_buf[..cls_len as usize])
                .to_string_lossy()
                .into_owned();
            if matches!(
                cls.as_str(),
                "Progman" | "WorkerW" | "NotifyIconOverflowWindow"
            ) || cls.starts_with("Shell")
                || cls.starts_with("Sequoia")
                || cls.starts_with("WacOS")
                || cls.starts_with("MacJanela")
            {
                return false;
            }
        }

        let mut wr: RECT = zeroed();
        if GetWindowRect(fg, &mut wr) == 0 {
            return false;
        }

        let mon = MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST);
        if mon.is_null() {
            return false;
        }

        let mut mi: MONITORINFO = zeroed();
        mi.cbSize = size_of::<MONITORINFO>() as u32;
        if GetMonitorInfoW(mon, &mut mi) == 0 {
            return false;
        }
        // MONITORINFOF_PRIMARY == 1
        if (mi.dwFlags & 1) == 0 {
            return false;
        }

        let mr = mi.rcMonitor;
        wr.left <= mr.left + 1
            && wr.top <= mr.top + 1
            && wr.right >= mr.right - 1
            && wr.bottom >= mr.bottom - 1
    }
}

/// Read internet connectivity and summed non-loopback RX/TX byte counters (< 0.2ms).
pub fn get_network_info() -> NetworkInfo {
    unsafe {
        let mut flags: u32 = 0;
        let online = InternetGetConnectedState(&mut flags, 0) != 0;

        let mut size: u32 = 0;
        GetIfTable(null_mut(), &mut size, 0);
        if size == 0 || size > 2_000_000 {
            return NetworkInfo {
                online: u8::from(online),
                rx_bytes: 0,
                tx_bytes: 0,
            };
        }

        let mut buf = vec![0u8; size as usize];
        if GetIfTable(buf.as_mut_ptr() as *mut MIB_IFTABLE, &mut size, 0) != 0 {
            return NetworkInfo {
                online: u8::from(online),
                rx_bytes: 0,
                tx_bytes: 0,
            };
        }

        let table = &*(buf.as_ptr() as *const MIB_IFTABLE);
        let count = (table.dwNumEntries as usize).min(64);
        let rows_ptr = table.table.as_ptr();
        let mut rx: u64 = 0;
        let mut tx: u64 = 0;
        for i in 0..count {
            let row: &MIB_IFROW = &*rows_ptr.add(i);
            if row.dwType == 24 {
                // MIB_IF_TYPE_LOOPBACK
                continue;
            }
            if row.dwOperStatus >= 4 {
                rx = rx.saturating_add(row.dwInOctets as u64);
                tx = tx.saturating_add(row.dwOutOctets as u64);
            }
        }

        NetworkInfo {
            online: u8::from(online),
            rx_bytes: rx,
            tx_bytes: tx,
        }
    }
}

/// Enumerate currently connected Bluetooth devices natively via Win32 BluetoothAPIs (< 1ms, ZERO PowerShell!).
pub fn list_connected_bluetooth_devices() -> Vec<String> {
    let mut devices = Vec::new();
    unsafe {
        let mut params: BLUETOOTH_DEVICE_SEARCH_PARAMS = zeroed();
        params.dwSize = size_of::<BLUETOOTH_DEVICE_SEARCH_PARAMS>() as u32;
        params.fReturnAuthenticated = 1;
        params.fReturnRemembered = 1;
        params.fReturnConnected = 1;
        params.fReturnUnknown = 0;
        params.fIssueInquiry = 0;
        params.cTimeoutMultiplier = 0;
        params.hRadio = null_mut();

        let mut info: BLUETOOTH_DEVICE_INFO = zeroed();
        info.dwSize = size_of::<BLUETOOTH_DEVICE_INFO>() as u32;

        let handle = BluetoothFindFirstDevice(&params, &mut info);
        if handle.is_null() {
            return devices;
        }

        loop {
            if info.fConnected != 0 {
                let end = info
                    .szName
                    .iter()
                    .position(|&c| c == 0)
                    .unwrap_or(info.szName.len());
                if end > 0 {
                    let name = OsString::from_wide(&info.szName[..end])
                        .to_string_lossy()
                        .trim()
                        .to_string();
                    if !name.is_empty() && !devices.contains(&name) {
                        devices.push(name);
                    }
                }
            }
            if BluetoothFindNextDevice(handle, &mut info) == 0 {
                break;
            }
        }
        BluetoothFindDeviceClose(handle);
    }
    devices
}

/// Trim unused cold pages from the current process working set.
pub fn trim_process_working_set() -> bool {
    unsafe {
        let h = GetCurrentProcess();
        K32EmptyWorkingSet(h) != 0
    }
}
