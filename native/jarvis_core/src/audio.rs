//! Native Rust Windows CoreAudio COM engine (60fps WASAPI speaker/mic peak meters,
//! master volume read/set/mute, mic mute toggle, and active capture session detection).

#![cfg(windows)]

use std::ffi::c_void;
use std::ptr::{null, null_mut};

use windows_sys::core::GUID;
use windows_sys::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_APARTMENTTHREADED};

const CLSID_MM_DEVICE_ENUMERATOR: GUID = GUID {
    data1: 0xBCDE0395,
    data2: 0xE52F,
    data3: 0x467C,
    data4: [0x8E, 0x3D, 0xC4, 0x57, 0x92, 0x91, 0x69, 0x2E],
};
const IID_IMM_DEVICE_ENUMERATOR: GUID = GUID {
    data1: 0xA95664D2,
    data2: 0x9614,
    data3: 0x4F35,
    data4: [0xA7, 0x46, 0xDE, 0x8D, 0xB6, 0x36, 0x17, 0xE6],
};
const IID_IAUDIO_METER_INFO: GUID = GUID {
    data1: 0xC02216F6,
    data2: 0x8C67,
    data3: 0x4B5B,
    data4: [0x9D, 0x00, 0xD0, 0x08, 0xE7, 0x3E, 0x00, 0x64],
};
const IID_IAUDIO_ENDPOINT_VOLUME: GUID = GUID {
    data1: 0x5CDF2C82,
    data2: 0x841E,
    data3: 0x4546,
    data4: [0x97, 0x22, 0x0C, 0xF7, 0x40, 0x78, 0x22, 0x9A],
};
const IID_IAUDIO_SESSION_MANAGER2: GUID = GUID {
    data1: 0x77AA99A0,
    data2: 0x1BD6,
    data3: 0x484F,
    data4: [0x8B, 0xC7, 0x2C, 0x65, 0x4C, 0x9A, 0x9B, 0x6F],
};

#[inline]
unsafe fn vtable(obj: *mut c_void) -> *const *const c_void {
    *(obj as *const *const *const c_void)
}

#[inline]
unsafe fn com_release(obj: *mut c_void) {
    if !obj.is_null() {
        let vt = vtable(obj);
        let rel: extern "system" fn(*mut c_void) -> u32 = std::mem::transmute(*vt.add(2));
        rel(obj);
    }
}

unsafe fn activate_default_endpoint(data_flow: i32, role: i32, iid: &GUID) -> *mut c_void {
    CoInitializeEx(null(), COINIT_APARTMENTTHREADED as u32);
    let mut enum_p: *mut c_void = null_mut();
    if CoCreateInstance(
        &CLSID_MM_DEVICE_ENUMERATOR,
        null_mut(),
        CLSCTX_ALL,
        &IID_IMM_DEVICE_ENUMERATOR,
        &mut enum_p,
    ) != 0
        || enum_p.is_null()
    {
        return null_mut();
    }

    let evt = vtable(enum_p);
    let get_def: extern "system" fn(*mut c_void, i32, i32, *mut *mut c_void) -> i32 =
        std::mem::transmute(*evt.add(4));
    let mut dev_p: *mut c_void = null_mut();
    let hr = get_def(enum_p, data_flow, role, &mut dev_p);
    com_release(enum_p);
    if hr != 0 || dev_p.is_null() {
        return null_mut();
    }

    let dvt = vtable(dev_p);
    let activate: extern "system" fn(*mut c_void, *const GUID, u32, *mut c_void, *mut *mut c_void) -> i32 =
        std::mem::transmute(*dvt.add(3));
    let mut out_p: *mut c_void = null_mut();
    let hr2 = activate(dev_p, iid, CLSCTX_ALL, null_mut(), &mut out_p);
    com_release(dev_p);
    if hr2 != 0 {
        null_mut()
    } else {
        out_p
    }
}

/// Cached 60fps CoreAudio engine (speaker peak, mic peak, master volume, mic mute).
pub struct CoreAudioEngine {
    render_meter: *mut c_void,
    capture_meter: *mut c_void,
    render_vol: *mut c_void,
    capture_vol: *mut c_void,
}

impl CoreAudioEngine {
    pub fn new() -> Self {
        let mut eng = Self {
            render_meter: null_mut(),
            capture_meter: null_mut(),
            render_vol: null_mut(),
            capture_vol: null_mut(),
        };
        eng.init();
        eng
    }

    fn init(&mut self) {
        unsafe {
            self.render_meter = activate_default_endpoint(0, 0, &IID_IAUDIO_METER_INFO);
            self.capture_meter = activate_default_endpoint(1, 2, &IID_IAUDIO_METER_INFO);
            if self.capture_meter.is_null() {
                self.capture_meter = activate_default_endpoint(1, 0, &IID_IAUDIO_METER_INFO);
            }
            self.render_vol = activate_default_endpoint(0, 0, &IID_IAUDIO_ENDPOINT_VOLUME);
            self.capture_vol = activate_default_endpoint(1, 2, &IID_IAUDIO_ENDPOINT_VOLUME);
            if self.capture_vol.is_null() {
                self.capture_vol = activate_default_endpoint(1, 0, &IID_IAUDIO_ENDPOINT_VOLUME);
            }
        }
    }

    pub fn render_peak(&self) -> f32 {
        unsafe { read_meter_peak(self.render_meter) }
    }

    pub fn capture_peak(&self) -> f32 {
        unsafe { read_meter_peak(self.capture_meter) }
    }

    pub fn master_volume(&self) -> (f32, bool) {
        unsafe {
            if self.render_vol.is_null() {
                return (0.5, false);
            }
            let vt = vtable(self.render_vol);
            let get_scalar: extern "system" fn(*mut c_void, *mut f32) -> i32 =
                std::mem::transmute(*vt.add(9));
            let get_mute: extern "system" fn(*mut c_void, *mut i32) -> i32 =
                std::mem::transmute(*vt.add(15));
            let mut lvl: f32 = 0.5;
            let mut muted: i32 = 0;
            let _ = get_scalar(self.render_vol, &mut lvl);
            let _ = get_mute(self.render_vol, &mut muted);
            (lvl.clamp(0.0, 1.0), muted != 0)
        }
    }

    pub fn set_master_volume(&self, level: f32) {
        unsafe {
            if self.render_vol.is_null() {
                return;
            }
            let vt = vtable(self.render_vol);
            let set_scalar: extern "system" fn(*mut c_void, f32, *const c_void) -> i32 =
                std::mem::transmute(*vt.add(7));
            let _ = set_scalar(self.render_vol, level.clamp(0.0, 1.0), null());
        }
    }

    pub fn mic_muted(&self) -> bool {
        unsafe {
            if self.capture_vol.is_null() {
                return false;
            }
            let vt = vtable(self.capture_vol);
            let get_mute: extern "system" fn(*mut c_void, *mut i32) -> i32 =
                std::mem::transmute(*vt.add(15));
            let mut m: i32 = 0;
            let _ = get_mute(self.capture_vol, &mut m);
            m != 0
        }
    }

    pub fn toggle_mic_mute(&self) -> bool {
        unsafe {
            if self.capture_vol.is_null() {
                return false;
            }
            let cur = self.mic_muted();
            let next = i32::from(!cur);
            let vt = vtable(self.capture_vol);
            let set_mute: extern "system" fn(*mut c_void, i32, *const c_void) -> i32 =
                std::mem::transmute(*vt.add(14));
            if set_mute(self.capture_vol, next, null()) == 0 {
                !cur
            } else {
                cur
            }
        }
    }
}

impl Drop for CoreAudioEngine {
    fn drop(&mut self) {
        unsafe {
            com_release(self.render_meter);
            com_release(self.capture_meter);
            com_release(self.render_vol);
            com_release(self.capture_vol);
        }
    }
}

unsafe fn read_meter_peak(meter: *mut c_void) -> f32 {
    if meter.is_null() {
        return 0.0;
    }
    let vt = vtable(meter);
    let get_peak: extern "system" fn(*mut c_void, *mut f32) -> i32 =
        std::mem::transmute(*vt.add(3));
    let mut pk: f32 = 0.0;
    if get_peak(meter, &mut pk) == 0 {
        pk.clamp(0.0, 1.0)
    } else {
        0.0
    }
}

/// Hardware-level (< 0.5ms) check for ANY active Windows microphone capture session.
pub fn is_mic_capture_active() -> bool {
    unsafe {
        CoInitializeEx(null(), COINIT_APARTMENTTHREADED as u32);
        let mut enum_p: *mut c_void = null_mut();
        if CoCreateInstance(
            &CLSID_MM_DEVICE_ENUMERATOR,
            null_mut(),
            CLSCTX_ALL,
            &IID_IMM_DEVICE_ENUMERATOR,
            &mut enum_p,
        ) != 0
            || enum_p.is_null()
        {
            return false;
        }

        let evt = vtable(enum_p);
        let enum_ep: extern "system" fn(*mut c_void, i32, u32, *mut *mut c_void) -> i32 =
            std::mem::transmute(*evt.add(3));
        let mut col_p: *mut c_void = null_mut();
        if enum_ep(enum_p, 1, 1, &mut col_p) != 0 || col_p.is_null() {
            com_release(enum_p);
            return false;
        }

        let cvt = vtable(col_p);
        let get_cnt: extern "system" fn(*mut c_void, *mut u32) -> i32 =
            std::mem::transmute(*cvt.add(3));
        let get_item: extern "system" fn(*mut c_void, u32, *mut *mut c_void) -> i32 =
            std::mem::transmute(*cvt.add(4));
        let mut cnt: u32 = 0;
        let _ = get_cnt(col_p, &mut cnt);
        let mut active = false;

        for i in 0..cnt {
            let mut dev_p: *mut c_void = null_mut();
            if get_item(col_p, i, &mut dev_p) != 0 || dev_p.is_null() {
                continue;
            }
            let dvt = vtable(dev_p);
            let act: extern "system" fn(*mut c_void, *const GUID, u32, *mut c_void, *mut *mut c_void) -> i32 =
                std::mem::transmute(*dvt.add(3));
            let mut sm_p: *mut c_void = null_mut();
            if act(dev_p, &IID_IAUDIO_SESSION_MANAGER2, CLSCTX_ALL, null_mut(), &mut sm_p) == 0
                && !sm_p.is_null()
            {
                let svt = vtable(sm_p);
                let get_se: extern "system" fn(*mut c_void, *mut *mut c_void) -> i32 =
                    std::mem::transmute(*svt.add(5));
                let mut se_p: *mut c_void = null_mut();
                if get_se(sm_p, &mut se_p) == 0 && !se_p.is_null() {
                    let sevt = vtable(se_p);
                    let scnt_fn: extern "system" fn(*mut c_void, *mut i32) -> i32 =
                        std::mem::transmute(*sevt.add(3));
                    let sget_fn: extern "system" fn(*mut c_void, i32, *mut *mut c_void) -> i32 =
                        std::mem::transmute(*sevt.add(4));
                    let mut sc: i32 = 0;
                    let _ = scnt_fn(se_p, &mut sc);
                    for j in 0..sc {
                        let mut ctrl_p: *mut c_void = null_mut();
                        if sget_fn(se_p, j, &mut ctrl_p) == 0 && !ctrl_p.is_null() {
                            let ctvt = vtable(ctrl_p);
                            let gstate: extern "system" fn(*mut c_void, *mut i32) -> i32 =
                                std::mem::transmute(*ctvt.add(3));
                            let mut st: i32 = 0;
                            if gstate(ctrl_p, &mut st) == 0 && st == 1 {
                                active = true;
                            }
                            com_release(ctrl_p);
                        }
                        if active {
                            break;
                        }
                    }
                    com_release(se_p);
                }
                com_release(sm_p);
            }
            com_release(dev_p);
            if active {
                break;
            }
        }
        com_release(col_p);
        com_release(enum_p);
        active
    }
}
