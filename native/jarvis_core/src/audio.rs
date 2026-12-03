//! Native Rust Windows CoreAudio COM engine (60fps WASAPI speaker/mic peak meters,
//! master volume read/set/mute, mic mute toggle, and active capture session detection).

#![cfg(windows)]

use std::ffi::c_void;
use std::ptr::{null, null_mut};

use windows_sys::core::GUID;
use windows_sys::Win32::Foundation::CloseHandle;
use windows_sys::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_APARTMENTTHREADED};
use windows_sys::Win32::System::Threading::{
    OpenProcess, QueryFullProcessImageNameW, PROCESS_QUERY_LIMITED_INFORMATION,
};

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
const IID_IAUDIO_SESSION_CONTROL2: GUID = GUID {
    data1: 0xBFB7FF88,
    data2: 0x7239,
    data3: 0x4FC9,
    data4: [0x8F, 0xA2, 0x07, 0xC9, 0x50, 0xBE, 0x9C, 0x6D],
};

unsafe fn is_ignored_mic_process(pid: u32) -> bool {
    if pid == 0 {
        return false;
    }
    let h = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
    if h.is_null() {
        return false;
    }
    let mut buf = [0u16; 260];
    let mut len: u32 = buf.len() as u32;
    let ok = QueryFullProcessImageNameW(h, 0, buf.as_mut_ptr(), &mut len);
    CloseHandle(h);
    if ok == 0 || len == 0 {
        return false;
    }
    let full = String::from_utf16_lossy(&buf[..len as usize]).to_ascii_lowercase();
    let base = full.rsplit(['\\', '/']).next().unwrap_or(&full);
    matches!(
        base,
        "powershell.exe"
            | "pwsh.exe"
            | "python.exe"
            | "pythonw.exe"
            | "jarvis-notch.exe"
            | "jarvis-notch-live.exe"
    )
}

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
                            let qi: extern "system" fn(*mut c_void, *const GUID, *mut *mut c_void) -> i32 =
                                std::mem::transmute(*ctvt.add(0));
                            let gstate: extern "system" fn(*mut c_void, *mut i32) -> i32 =
                                std::mem::transmute(*ctvt.add(3));
                            let mut st: i32 = 0;
                            if gstate(ctrl_p, &mut st) == 0 && st == 1 {
                                let mut ignored = false;
                                let mut ctrl2_p: *mut c_void = null_mut();
                                if qi(ctrl_p, &IID_IAUDIO_SESSION_CONTROL2, &mut ctrl2_p) == 0
                                    && !ctrl2_p.is_null()
                                {
                                    let c2vt = vtable(ctrl2_p);
                                    let get_pid: extern "system" fn(*mut c_void, *mut u32) -> i32 =
                                        std::mem::transmute(*c2vt.add(14));
                                    let mut pid: u32 = 0;
                                    if get_pid(ctrl2_p, &mut pid) == 0 && is_ignored_mic_process(pid) {
                                        ignored = true;
                                    }
                                    com_release(ctrl2_p);
                                }
                                if !ignored {
                                    active = true;
                                }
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

// ---------------------------------------------------------------------------
// Real-Time WASAPI Loopback 3-Band Audio Spectrum (Bass / Mids / Treble)
// ---------------------------------------------------------------------------

const IID_IAUDIO_CLIENT: GUID = GUID {
    data1: 0x1CB9AD4C,
    data2: 0xDBFA,
    data3: 0x4C32,
    data4: [0xB1, 0x78, 0xC2, 0xF5, 0x68, 0xA7, 0x03, 0xB2],
};

const IID_IAUDIO_CAPTURE_CLIENT: GUID = GUID {
    data1: 0xC8ADBD64,
    data2: 0xE71E,
    data3: 0x48A0,
    data4: [0xA4, 0xDE, 0x18, 0x5C, 0x39, 0x5C, 0xD3, 0x17],
};

#[repr(C)]
struct WaveFormatEx {
    w_format_tag: u16,
    n_channels: u16,
    n_samples_per_sec: u32,
    n_avg_bytes_per_sec: u32,
    n_block_align: u16,
    w_bits_per_sample: u16,
    cb_size: u16,
}

/// Lock-free real-time 3-band WASAPI Loopback analyzer (Bass 20-190Hz, Mids 190-2400Hz, Treble 2.4kHz+).
pub struct LoopbackSpectrum {
    bass: std::sync::Arc<std::sync::atomic::AtomicU32>,
    mid: std::sync::Arc<std::sync::atomic::AtomicU32>,
    treble: std::sync::Arc<std::sync::atomic::AtomicU32>,
}

impl LoopbackSpectrum {
    pub fn start() -> Self {
        use std::sync::atomic::{AtomicU32, Ordering};
        use std::sync::Arc;
        let bass = Arc::new(AtomicU32::new(0));
        let mid = Arc::new(AtomicU32::new(0));
        let treble = Arc::new(AtomicU32::new(0));

        let b_bg = Arc::clone(&bass);
        let m_bg = Arc::clone(&mid);
        let t_bg = Arc::clone(&treble);

        std::thread::spawn(move || unsafe {
            let _ = CoInitializeEx(null_mut(), 0); // COINIT_MULTITHREADED
            let client = activate_default_endpoint(0, 0, &IID_IAUDIO_CLIENT);
            if client.is_null() {
                return;
            }
            let cvt = vtable(client);
            let get_mix: extern "system" fn(*mut c_void, *mut *mut WaveFormatEx) -> i32 =
                std::mem::transmute(*cvt.add(8));
            let init_fn: extern "system" fn(
                *mut c_void,
                u32,
                u32,
                i64,
                i64,
                *const WaveFormatEx,
                *const GUID,
            ) -> i32 = std::mem::transmute(*cvt.add(3));
            let start_fn: extern "system" fn(*mut c_void) -> i32 = std::mem::transmute(*cvt.add(10));
            let get_svc: extern "system" fn(*mut c_void, *const GUID, *mut *mut c_void) -> i32 =
                std::mem::transmute(*cvt.add(14));

            let mut wfx: *mut WaveFormatEx = null_mut();
            if get_mix(client, &mut wfx) != 0 || wfx.is_null() {
                com_release(client);
                return;
            }
            let fmt_tag = (*wfx).w_format_tag;
            let channels = ((*wfx).n_channels as usize).max(1);
            let sr = ((*wfx).n_samples_per_sec as f32).max(8000.0);
            let bits = (*wfx).w_bits_per_sample;
            let is_f32 = bits == 32 && (fmt_tag == 3 || fmt_tag == 0xFFFE);

            // AUDCLNT_SHAREMODE_SHARED = 0, AUDCLNT_STREAMFLAGS_LOOPBACK = 0x0002_0000
            if !is_f32 || init_fn(client, 0, 0x0002_0000, 300_000, 0, wfx, null()) != 0 {
                windows_sys::Win32::System::Com::CoTaskMemFree(wfx as *const c_void);
                com_release(client);
                return;
            }
            windows_sys::Win32::System::Com::CoTaskMemFree(wfx as *const c_void);

            let mut cap: *mut c_void = null_mut();
            if get_svc(client, &IID_IAUDIO_CAPTURE_CLIENT, &mut cap) != 0 || cap.is_null() {
                com_release(client);
                return;
            }
            if start_fn(client) != 0 {
                com_release(cap);
                com_release(client);
                return;
            }

            let cap_vt = vtable(cap);
            let get_buf: extern "system" fn(
                *mut c_void,
                *mut *mut u8,
                *mut u32,
                *mut u32,
                *mut u64,
                *mut u64,
            ) -> i32 = std::mem::transmute(*cap_vt.add(3));
            let rel_buf: extern "system" fn(*mut c_void, u32) -> i32 =
                std::mem::transmute(*cap_vt.add(4));
            let next_pkt: extern "system" fn(*mut c_void, *mut u32) -> i32 =
                std::mem::transmute(*cap_vt.add(5));

            // 1-pole IIR crossover coefficients (~190Hz bass, ~2400Hz mid/treble split)
            let a_bass = 1.0 - (-2.0 * std::f32::consts::PI * 190.0 / sr).exp();
            let a_mid = 1.0 - (-2.0 * std::f32::consts::PI * 2400.0 / sr).exp();
            let mut lp_bass = 0.0f32;
            let mut lp_mid = 0.0f32;
            let mut sm_b = 0.0f32;
            let mut sm_m = 0.0f32;
            let mut sm_t = 0.0f32;

            loop {
                let mut pkt_frames: u32 = 0;
                let mut had_audio = false;
                while next_pkt(cap, &mut pkt_frames) == 0 && pkt_frames > 0 {
                    let mut data_ptr: *mut u8 = null_mut();
                    let mut num_frames: u32 = 0;
                    let mut flags: u32 = 0;
                    let mut dev_pos: u64 = 0;
                    let mut qpc_pos: u64 = 0;
                    if get_buf(
                        cap,
                        &mut data_ptr,
                        &mut num_frames,
                        &mut flags,
                        &mut dev_pos,
                        &mut qpc_pos,
                    ) != 0
                    {
                        break;
                    }
                    if num_frames > 0 && !data_ptr.is_null() && (flags & 2) == 0 {
                        let samples = std::slice::from_raw_parts(
                            data_ptr as *const f32,
                            (num_frames as usize) * channels,
                        );
                        let mut sum_b = 0.0f32;
                        let mut sum_m = 0.0f32;
                        let mut sum_t = 0.0f32;
                        let inv_ch = 1.0 / (channels as f32);
                        for frame in samples.chunks_exact(channels) {
                            let mut x = 0.0f32;
                            for &s in frame {
                                x += s;
                            }
                            x *= inv_ch;
                            lp_bass += a_bass * (x - lp_bass);
                            lp_mid += a_mid * (x - lp_mid);
                            let b = lp_bass;
                            let m = lp_mid - lp_bass;
                            let t = x - lp_mid;
                            sum_b += b * b;
                            sum_m += m * m;
                            sum_t += t * t;
                        }
                        let inv_n = 1.0 / (num_frames as f32);
                        let rms_b = (sum_b * inv_n).sqrt();
                        let rms_m = (sum_m * inv_n).sqrt();
                        let rms_t = (sum_t * inv_n).sqrt();
                        // Perceptual logarithmic dB scaling compensated for music's -3dB/oct pink-noise tilt:
                        // Bass (-42..-6 dB), Vocals/Mids (-50..-12 dB), Treble/Air (-60..-18 dB)
                        let db_norm = |rms: f32, floor_db: f32, ceil_db: f32| -> f32 {
                            if rms <= 1e-6 {
                                0.0
                            } else {
                                let db = 20.0 * rms.log10();
                                ((db - floor_db) / (ceil_db - floor_db)).clamp(0.0, 1.0)
                            }
                        };
                        let rb = db_norm(rms_b, -42.0, -6.0);
                        let rm = db_norm(rms_m, -50.0, -12.0);
                        let rt = db_norm(rms_t, -60.0, -18.0);
                        sm_b += (rb - sm_b) * if rb > sm_b { 0.55 } else { 0.18 };
                        sm_m += (rm - sm_m) * if rm > sm_m { 0.55 } else { 0.18 };
                        sm_t += (rt - sm_t) * if rt > sm_t { 0.62 } else { 0.22 };
                        had_audio = true;
                    }
                    let _ = rel_buf(cap, num_frames);
                }

                if !had_audio {
                    sm_b *= 0.84;
                    sm_m *= 0.84;
                    sm_t *= 0.80;
                }
                b_bg.store(sm_b.to_bits(), Ordering::Relaxed);
                m_bg.store(sm_m.to_bits(), Ordering::Relaxed);
                t_bg.store(sm_t.to_bits(), Ordering::Relaxed);
                std::thread::sleep(std::time::Duration::from_millis(12));
            }
        });

        Self { bass, mid, treble }
    }

    pub fn bands(&self) -> (f32, f32, f32) {
        use std::sync::atomic::Ordering;
        (
            f32::from_bits(self.bass.load(Ordering::Relaxed)),
            f32::from_bits(self.mid.load(Ordering::Relaxed)),
            f32::from_bits(self.treble.load(Ordering::Relaxed)),
        )
    }
}
