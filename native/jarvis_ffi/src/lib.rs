//! C-ABI dynamic library (`jarvis_native.dll`) exposing `jarvis_core` to Python via `ctypes`.
//! Zero Python version lock-in (works cleanly on Python 3.12, 3.13, 3.14, 3.15+).

#![cfg(windows)]

use jarvis_core::{
    get_battery_info, get_lock_keys_mask, get_network_info, is_primary_monitor_fullscreen,
    list_connected_bluetooth_devices, trim_process_working_set, BatteryInfo, NetworkInfo,
};

#[no_mangle]
pub extern "C" fn jarvis_get_battery(out: *mut BatteryInfo) -> i32 {
    if out.is_null() {
        return 0;
    }
    unsafe {
        *out = get_battery_info();
    }
    1
}

#[no_mangle]
pub extern "C" fn jarvis_get_lock_keys() -> u32 {
    get_lock_keys_mask()
}

#[no_mangle]
pub extern "C" fn jarvis_is_primary_fullscreen(exclude_hwnd: isize) -> i32 {
    i32::from(is_primary_monitor_fullscreen(exclude_hwnd))
}

#[no_mangle]
pub extern "C" fn jarvis_get_network(out: *mut NetworkInfo) -> i32 {
    if out.is_null() {
        return 0;
    }
    unsafe {
        *out = get_network_info();
    }
    1
}

/// Write newline-separated connected Bluetooth device names into a caller-provided UTF-8 buffer.
/// Returns number of bytes written (excluding null terminator), or -1 on error.
#[no_mangle]
pub extern "C" fn jarvis_list_connected_bt(buf: *mut u8, buf_len: usize) -> i32 {
    if buf.is_null() || buf_len == 0 {
        return -1;
    }
    let joined = list_connected_bluetooth_devices().join("\n");
    let bytes = joined.as_bytes();
    let n = bytes.len().min(buf_len - 1);
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), buf, n);
        *buf.add(n) = 0;
    }
    n as i32
}

#[no_mangle]
pub extern "C" fn jarvis_trim_working_set() -> i32 {
    i32::from(trim_process_working_set())
}
