"""Modular native Windows backend services for The J.A.R.V.I.S Notch extras.

Provides zero-UI-blocking trackers for:
- Battery & AC charging state (Win32 GetSystemPowerStatus)
- Live Mic & Camera privacy indicators (Win32 CapabilityAccessManager registry)
- Active Downloads watcher (.crdownload / .part / .tmp + completion checkmark flash)
- Live Weather (Open-Meteo, 30-min cache, zero API key)
- Synced Live Lyrics (lrclib.net, free, zero API key)
- Audio Output Device listing & 1-click default switching (CoreAudio COM + PowerShell fallback)
- Display Brightness reading (WMI / laptop display)
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("jarvis.notch_extras")


# ---------------------------------------------------------------------------
# Win32 ABI Structures & Private WinDLL Registry (64-bit safe, isolated)
# ---------------------------------------------------------------------------

class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", wt.BYTE),
        ("BatteryFlag", wt.BYTE),
        ("BatteryLifePercent", wt.BYTE),
        ("SystemStatusFlag", wt.BYTE),
        ("BatteryLifeTime", wt.DWORD),
        ("BatteryFullLifeTime", wt.DWORD),
    ]


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> "_GUID":
        import uuid

        u = uuid.UUID(s)
        return cls(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


class _SERVICE_STATUS_PROCESS(ctypes.Structure):
    _fields_ = [
        ("dwServiceType", wt.DWORD),
        ("dwCurrentState", wt.DWORD),
        ("dwControlsAccepted", wt.DWORD),
        ("dwWin32ExitCode", wt.DWORD),
        ("dwServiceSpecificExitCode", wt.DWORD),
        ("dwCheckPoint", wt.DWORD),
        ("dwWaitHint", wt.DWORD),
        ("dwProcessId", wt.DWORD),
        ("dwServiceFlags", wt.DWORD),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    ]


class _MIB_IF_ROW2(ctypes.Structure):
    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64),
        ("InterfaceIndex", wt.ULONG),
        ("InterfaceGuid", ctypes.c_ubyte * 16),
        ("Alias", ctypes.c_wchar * 257),
        ("Description", ctypes.c_wchar * 257),
        ("PhysicalAddressLength", wt.ULONG),
        ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32),
        ("Mtu", wt.ULONG),
        ("Type", wt.ULONG),
        ("TunnelType", ctypes.c_int),
        ("MediaType", ctypes.c_int),
        ("PhysicalMediaType", ctypes.c_int),
        ("AccessType", ctypes.c_int),
        ("DirectionType", ctypes.c_int),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte),
        ("OperStatus", ctypes.c_int),
        ("AdminStatus", ctypes.c_int),
        ("MediaConnectState", ctypes.c_int),
        ("NetworkGuid", ctypes.c_ubyte * 16),
        ("ConnectionType", ctypes.c_int),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("InOctets", ctypes.c_uint64),
        ("InUcastPkts", ctypes.c_uint64),
        ("InNUcastPkts", ctypes.c_uint64),
        ("InDiscards", ctypes.c_uint64),
        ("InErrors", ctypes.c_uint64),
        ("InUnknownProtos", ctypes.c_uint64),
        ("InUcastOctets", ctypes.c_uint64),
        ("InMulticastOctets", ctypes.c_uint64),
        ("InBroadcastOctets", ctypes.c_uint64),
        ("OutOctets", ctypes.c_uint64),
        ("OutUcastPkts", ctypes.c_uint64),
        ("OutNUcastPkts", ctypes.c_uint64),
        ("OutDiscards", ctypes.c_uint64),
        ("OutErrors", ctypes.c_uint64),
        ("OutUcastOctets", ctypes.c_uint64),
        ("OutMulticastOctets", ctypes.c_uint64),
        ("OutBroadcastOctets", ctypes.c_uint64),
        ("OutQLen", ctypes.c_uint64),
    ]


class _MIB_IF_TABLE2(ctypes.Structure):
    _fields_ = [
        ("NumEntries", wt.ULONG),
        ("Table", _MIB_IF_ROW2 * 1),
    ]


_ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class _Win32Registry:
    """Private module-level WinDLL handles with explicit 64-bit .argtypes/.restype.

    Never mutates global ctypes.windll.* so external callers remain isolated.
    """

    def __init__(self) -> None:
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.ole32 = ctypes.WinDLL("ole32", use_last_error=True)
        self.advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        self.ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
        self.shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.wininet = ctypes.WinDLL("wininet", use_last_error=True)
        self.iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)

        # kernel32
        self.kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYSTEM_POWER_STATUS)]
        self.kernel32.GetSystemPowerStatus.restype = wt.BOOL

        # ole32
        self.ole32.CoInitialize.argtypes = [ctypes.c_void_p]
        self.ole32.CoInitialize.restype = ctypes.HRESULT
        self.ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID),
            ctypes.c_void_p,
            wt.DWORD,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        self.ole32.CoCreateInstance.restype = ctypes.HRESULT

        # advapi32
        self.advapi32.OpenSCManagerW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.DWORD]
        self.advapi32.OpenSCManagerW.restype = wt.HANDLE
        self.advapi32.OpenServiceW.argtypes = [wt.HANDLE, wt.LPCWSTR, wt.DWORD]
        self.advapi32.OpenServiceW.restype = wt.HANDLE
        self.advapi32.QueryServiceStatusEx.argtypes = [
            wt.HANDLE,
            wt.DWORD,
            ctypes.c_void_p,
            wt.DWORD,
            ctypes.POINTER(wt.DWORD),
        ]
        self.advapi32.QueryServiceStatusEx.restype = wt.BOOL
        self.advapi32.CloseServiceHandle.argtypes = [wt.HANDLE]
        self.advapi32.CloseServiceHandle.restype = wt.BOOL

        # ntdll
        self.ntdll.NtQuerySystemInformation.argtypes = [
            ctypes.c_int,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.POINTER(wt.ULONG),
        ]
        self.ntdll.NtQuerySystemInformation.restype = ctypes.c_long

        # shell32
        self.shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
        self.shell32.SHQueryUserNotificationState.restype = ctypes.HRESULT

        # user32
        self.user32.GetForegroundWindow.argtypes = []
        self.user32.GetForegroundWindow.restype = wt.HWND
        self.user32.IsWindowVisible.argtypes = [wt.HWND]
        self.user32.IsWindowVisible.restype = wt.BOOL
        self.user32.IsIconic.argtypes = [wt.HWND]
        self.user32.IsIconic.restype = wt.BOOL
        self.user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.restype = ctypes.c_int
        self.user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
        self.user32.GetWindowRect.restype = wt.BOOL
        self.user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
        self.user32.MonitorFromWindow.restype = wt.HMONITOR
        self.user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        self.user32.GetMonitorInfoW.restype = wt.BOOL
        self.user32.GetKeyState.argtypes = [ctypes.c_int]
        self.user32.GetKeyState.restype = ctypes.c_short
        self.user32.EnumWindows.argtypes = [_ENUM_WINDOWS_PROC, wt.LPARAM]
        self.user32.EnumWindows.restype = wt.BOOL
        self.user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
        self.user32.GetWindowTextW.restype = ctypes.c_int

        # wininet
        self.wininet.InternetGetConnectedState.argtypes = [ctypes.POINTER(wt.DWORD), wt.DWORD]
        self.wininet.InternetGetConnectedState.restype = wt.BOOL

        # iphlpapi
        if hasattr(self.iphlpapi, "GetIfTable2"):
            self.iphlpapi.GetIfTable2.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
            self.iphlpapi.GetIfTable2.restype = wt.DWORD
        if hasattr(self.iphlpapi, "FreeMibTable"):
            self.iphlpapi.FreeMibTable.argtypes = [ctypes.c_void_p]
            self.iphlpapi.FreeMibTable.restype = None
        self.iphlpapi.GetIfTable.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(wt.ULONG),
            wt.BOOL,
        ]
        self.iphlpapi.GetIfTable.restype = wt.DWORD


_WIN32_LOCK = threading.Lock()
_WIN32_APIS: _Win32Registry | None = None


def _get_win32_apis() -> _Win32Registry | None:
    """Return the singleton private Win32 WinDLL registry (initialized once under a lock)."""
    global _WIN32_APIS
    if os.name != "nt":
        return None
    if _WIN32_APIS is not None:
        return _WIN32_APIS
    with _WIN32_LOCK:
        if _WIN32_APIS is None:
            _WIN32_APIS = _Win32Registry()
    return _WIN32_APIS


if os.name == "nt":
    _get_win32_apis()


# ---------------------------------------------------------------------------
# 1. Battery & Charging Status (Win32 GetSystemPowerStatus — < 0.1ms)
# ---------------------------------------------------------------------------


def get_battery_status() -> dict[str, Any]:
    """Read Windows battery level & charging state in <0.1ms via Win32 GetSystemPowerStatus."""
    apis = _get_win32_apis()
    if apis is None:
        return {"present": False, "percent": 100, "charging": False, "ac_online": True, "secs_left": -1}
    try:
        sps = _SYSTEM_POWER_STATUS()
        if apis.kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            # BatteryFlag 128 = no system battery (desktop PC)
            no_batt = bool(sps.BatteryFlag & 128) or (sps.BatteryLifePercent == 255)
            ac_online = sps.ACLineStatus == 1
            charging = bool(sps.BatteryFlag & 8) or (ac_online and not no_batt and sps.BatteryLifePercent < 100)
            pct = 100 if no_batt else max(0, min(100, int(sps.BatteryLifePercent)))
            secs = -1 if sps.BatteryLifeTime == 0xFFFFFFFF else int(sps.BatteryLifeTime)
            return {
                "present": not no_batt,
                "percent": pct,
                "charging": charging,
                "ac_online": ac_online,
                "secs_left": secs,
            }
    except Exception:
        pass
    return {"present": False, "percent": 100, "charging": False, "ac_online": True, "secs_left": -1}


# ---------------------------------------------------------------------------
# 2. Live Mic & Camera Privacy Indicators (Hardware CoreAudio + Win32 FrameServer + ConsentStore)
# ---------------------------------------------------------------------------


_IGNORED_MIC_PROCS = frozenset(
    {
        "powershell",
        "powershell.exe",
        "pwsh",
        "pwsh.exe",
        "python",
        "python.exe",
        "pythonw",
        "pythonw.exe",
        "jarvis-notch",
        "jarvis-notch.exe",
        "jarvis-notch-live",
        "jarvis-notch-live.exe",
    }
)


def _is_ignored_mic_pid(pid: int) -> bool:
    if not pid or os.name != "nt":
        return False
    try:
        k32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return False
        try:
            buf = ctypes.create_unicode_buffer(260)
            size = ctypes.c_uint(260)
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                base = os.path.basename(buf.value).lower()
                return base in _IGNORED_MIC_PROCS
        finally:
            k32.CloseHandle(h)
    except Exception:
        pass
    return False


def _is_coreaudio_mic_active() -> bool:
    """Hardware-level (<0.5ms) CoreAudio eCapture IAudioSessionManager2 check for ANY active microphone stream."""
    apis = _get_win32_apis()
    if apis is None:
        return False
    try:
        from ctypes import POINTER, byref, c_int, c_uint, c_void_p, HRESULT

        ole32 = apis.ole32
        ole32.CoInitialize(None)
        clsid = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
        iid_enum = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
        iid_sm2 = _GUID.from_str("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")

        enum_p = c_void_p()
        if ole32.CoCreateInstance(byref(clsid), None, 23, byref(iid_enum), byref(enum_p)) != 0 or not enum_p:
            return False
        vt = ctypes.cast(ctypes.cast(enum_p, POINTER(c_void_p))[0], POINTER(c_void_p))
        enum_ep = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_int, c_uint, POINTER(c_void_p))(vt[3])
        release_enum = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vt[2])

        col_p = c_void_p()
        if enum_ep(enum_p, 1, 1, byref(col_p)) != 0 or not col_p:  # eCapture=1, DEVICE_STATE_ACTIVE=1
            release_enum(enum_p)
            return False

        cvt = ctypes.cast(ctypes.cast(col_p, POINTER(c_void_p))[0], POINTER(c_void_p))
        get_cnt = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_uint))(cvt[3])
        get_item = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_uint, POINTER(c_void_p))(cvt[4])
        release_col = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(cvt[2])

        cnt = c_uint(0)
        get_cnt(col_p, byref(cnt))
        found_active = False

        for i in range(cnt.value):
            dev_p = c_void_p()
            if get_item(col_p, i, byref(dev_p)) != 0 or not dev_p:
                continue
            dvt = ctypes.cast(ctypes.cast(dev_p, POINTER(c_void_p))[0], POINTER(c_void_p))
            act = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(_GUID), c_uint, c_void_p, POINTER(c_void_p))(dvt[3])
            rel_dev = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(dvt[2])

            sm_p = c_void_p()
            if act(dev_p, byref(iid_sm2), 23, None, byref(sm_p)) == 0 and sm_p:
                svt = ctypes.cast(ctypes.cast(sm_p, POINTER(c_void_p))[0], POINTER(c_void_p))
                get_se = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_void_p))(svt[5])
                rel_sm = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(svt[2])

                se_p = c_void_p()
                if get_se(sm_p, byref(se_p)) == 0 and se_p:
                    sevt = ctypes.cast(ctypes.cast(se_p, POINTER(c_void_p))[0], POINTER(c_void_p))
                    scnt_fn = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_int))(sevt[3])
                    sget_fn = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_int, POINTER(c_void_p))(sevt[4])
                    rel_se = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(sevt[2])

                    sc = c_int(0)
                    scnt_fn(se_p, byref(sc))
                    for j in range(sc.value):
                        ctrl_p = c_void_p()
                        if sget_fn(se_p, j, byref(ctrl_p)) == 0 and ctrl_p:
                            ctvt = ctypes.cast(ctypes.cast(ctrl_p, POINTER(c_void_p))[0], POINTER(c_void_p))
                            qi = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(_GUID), POINTER(c_void_p))(ctvt[0])
                            gstate = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_int))(ctvt[3])
                            rel_c = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(ctvt[2])
                            st = c_int(0)
                            if gstate(ctrl_p, byref(st)) == 0 and st.value == 1:  # AudioSessionStateActive == 1
                                ignored = False
                                iid_c2 = _guid_from_str("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
                                c2_p = c_void_p()
                                if qi(ctrl_p, byref(iid_c2), byref(c2_p)) == 0 and c2_p:
                                    c2vt = ctypes.cast(ctypes.cast(c2_p, POINTER(c_void_p))[0], POINTER(c_void_p))
                                    get_pid = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_uint))(c2vt[14])
                                    rel_c2 = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(c2vt[2])
                                    pid = c_uint(0)
                                    if get_pid(c2_p, byref(pid)) == 0 and _is_ignored_mic_pid(pid.value):
                                        ignored = True
                                    rel_c2(c2_p)
                                if not ignored:
                                    found_active = True
                            rel_c(ctrl_p)
                        if found_active:
                            break
                    rel_se(se_p)
                rel_sm(sm_p)
            rel_dev(dev_p)
            if found_active:
                break

        release_col(col_p)
        release_enum(enum_p)
        return found_active
    except Exception:
        return False


def _get_frameserver_state_and_pid() -> tuple[bool, int]:
    """Hardware-level (<0.1ms) Win32 SCM query returning (is_running, pid) for Windows Camera FrameServer."""
    apis = _get_win32_apis()
    if apis is None:
        return False, 0
    try:
        adv = apis.advapi32
        scm = adv.OpenSCManagerW(None, None, 0x0001)  # SC_MANAGER_CONNECT
        if not scm:
            return False, 0
        try:
            svc = adv.OpenServiceW(scm, "FrameServer", 0x0004)  # SERVICE_QUERY_STATUS
            if not svc:
                return False, 0
            try:
                ssp = _SERVICE_STATUS_PROCESS()
                needed = wt.DWORD(0)
                if adv.QueryServiceStatusEx(svc, 0, ctypes.byref(ssp), ctypes.sizeof(ssp), ctypes.byref(needed)):
                    return int(ssp.dwCurrentState) == 4, int(ssp.dwProcessId)
            finally:
                adv.CloseServiceHandle(svc)
        finally:
            adv.CloseServiceHandle(scm)
    except Exception:
        pass
    return False, 0


def _get_process_cpu_ticks_nt(target_pid: int) -> int:
    """Read KernelTime + UserTime (100ns ticks) for ANY PID (including LocalService) via NtQuerySystemInformation (<0.4ms)."""
    apis = _get_win32_apis()
    if apis is None or target_pid <= 0:
        return -1
    try:
        import struct

        ntdll = apis.ntdll
        buf_size = 512 * 1024
        for _ in range(4):
            buf = ctypes.create_string_buffer(buf_size)
            ret_len = wt.ULONG(0)
            st = ntdll.NtQuerySystemInformation(5, buf, buf_size, ctypes.byref(ret_len))
            if st == 0:
                raw = buf.raw
                off = 0
                while True:
                    next_off = struct.unpack_from("<I", raw, off)[0]
                    pid = struct.unpack_from("<Q", raw, off + 80)[0]
                    if pid == target_pid:
                        kt, ut = struct.unpack_from("<qq", raw, off + 40)
                        return int(kt + ut)
                    if next_off == 0:
                        break
                    off += next_off
                return -1
            buf_size = max(buf_size * 2, ret_len.value + 65536)
    except Exception:
        pass
    return -1


def _is_frameserver_webcam_active() -> bool:
    running, _pid = _get_frameserver_state_and_pid()
    return running


def _scan_consent_store(device_name: str) -> tuple[bool, str]:
    """Fallback ConsentStore scan for UWP apps when Windows privacy activity logging is enabled."""
    if os.name != "nt":
        return False, ""
    try:
        import winreg

        base = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\{device_name}"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as root:
            def _check_subkey(parent_key: Any, sub_name: str) -> tuple[bool, str]:
                try:
                    with winreg.OpenKey(parent_key, sub_name, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as sk:
                        try:
                            start_val, _ = winreg.QueryValueEx(sk, "LastUsedTimeStart")
                            stop_val, _ = winreg.QueryValueEx(sk, "LastUsedTimeStop")
                            if int(start_val) > 0 and int(stop_val) == 0:
                                clean = sub_name.split("#")[-1].replace(".exe", "").strip()
                                if "_" in clean:
                                    clean = clean.split("_")[0]
                                if device_name == "microphone" and clean.lower() in _IGNORED_MIC_PROCS:
                                    return False, ""
                                return True, clean or "App"
                        except FileNotFoundError:
                            pass
                except OSError:
                    pass
                return False, ""

            idx = 0
            while True:
                try:
                    name = winreg.EnumKey(root, idx)
                    idx += 1
                except OSError:
                    break
                if name == "NonPackaged":
                    try:
                        with winreg.OpenKey(root, "NonPackaged", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as np_key:
                            n_idx = 0
                            while True:
                                try:
                                    np_name = winreg.EnumKey(np_key, n_idx)
                                    n_idx += 1
                                except OSError:
                                    break
                                active, app = _check_subkey(np_key, np_name)
                                if active:
                                    return True, app
                    except OSError:
                        pass
                else:
                    active, app = _check_subkey(root, name)
                    if active:
                        return True, app
    except Exception:
        pass
    return False, ""


class PrivacyIndicatorTracker:
    """Instant (<0.25s) hardware CoreAudio mic + FrameServer live-stream CPU-delta webcam tracker."""

    def __init__(self) -> None:
        self._last_ts: float = 0.0
        self._fs_prev_pid: int = 0
        self._fs_prev_ticks: int = -1
        self._fs_idle_strikes: int = 0
        self._state: dict[str, Any] = {
            "mic_active": False,
            "cam_active": False,
            "mic_app": "",
            "cam_app": "",
        }

    def get_status(self) -> dict[str, Any]:
        now = time.time()
        if now - self._last_ts >= 0.25:
            self._last_ts = now
            mic_cs, mic_app = _scan_consent_store("microphone")
            cam_cs, cam_app = _scan_consent_store("webcam")
            mic_hw = _is_coreaudio_mic_active()

            # Check if FrameServer is running AND actively streaming frames (turns off in ~0.5s when camera closes!)
            fs_running, fs_pid = _get_frameserver_state_and_pid()
            cam_hw = False
            if fs_running and fs_pid > 0:
                ticks = _get_process_cpu_ticks_nt(fs_pid)
                if fs_pid != self._fs_prev_pid or self._fs_prev_ticks < 0:
                    # Brand-new FrameServer process just spawned -> camera just turned on!
                    self._fs_prev_pid = fs_pid
                    self._fs_prev_ticks = ticks
                    self._fs_idle_strikes = 0
                    cam_hw = True
                elif ticks > self._fs_prev_ticks:
                    # FrameServer actively burning CPU copying live video frames!
                    self._fs_prev_ticks = ticks
                    self._fs_idle_strikes = 0
                    cam_hw = True
                else:
                    # FrameServer is idle/lingering after camera closed -> turn off indicator after 2 idle ticks (~0.5s)!
                    self._fs_idle_strikes += 1
                    cam_hw = self._fs_idle_strikes < 2
            else:
                self._fs_prev_pid = 0
                self._fs_prev_ticks = -1
                self._fs_idle_strikes = 0

            self._state = {
                "mic_active": bool(mic_hw or mic_cs),
                "cam_active": bool(cam_hw or cam_cs),
                "mic_app": mic_app or ("Microphone" if mic_hw else ""),
                "cam_app": cam_app or ("Webcam" if cam_hw else ""),
            }
        return self._state


# ---------------------------------------------------------------------------
# 3. Live Downloads Watcher (~/Downloads active .crdownload / .part / .tmp)
# ---------------------------------------------------------------------------

class DownloadsWatcher:
    """Watches ~/Downloads for active browser downloads and flashes completion for 3.8s."""

    _PARTIAL_EXTS = (".crdownload", ".part", ".opdownload", ".tmp", ".download")

    def __init__(self) -> None:
        self._dl_dir = Path.home() / "Downloads"
        self._last_scan: float = 0.0
        self._active_file: str = ""
        self._prev_size: int = 0
        self._prev_ts: float = 0.0
        self._speed_bps: float = 0.0
        self._size_bytes: int = 0
        self._completed_name: str = ""
        self._completed_until: float = 0.0

    def get_status(self) -> dict[str, Any]:
        now = time.time()
        if now - self._last_scan >= 1.0:
            self._last_scan = now
            self._scan(now)

        if self._active_file:
            mb = self._size_bytes / (1024.0 * 1024.0)
            spd_mb = self._speed_bps / (1024.0 * 1024.0)
            detail = f"{mb:.1f} MB" if spd_mb < 0.05 else f"{mb:.1f} MB · {spd_mb:.1f}/s"
            return {
                "state": "downloading",
                "name": self._active_file,
                "detail": detail,
                "bytes": self._size_bytes,
            }
        if now < self._completed_until and self._completed_name:
            return {
                "state": "done",
                "name": self._completed_name,
                "detail": "Downloaded",
                "bytes": 0,
            }
        return {"state": "idle", "name": "", "detail": "", "bytes": 0}

    def _scan(self, now: float) -> None:
        if not self._dl_dir.exists():
            return
        try:
            newest_path: Path | None = None
            newest_mtime = 0.0
            for entry in os.scandir(self._dl_dir):
                if not entry.is_file():
                    continue
                low = entry.name.lower()
                if any(low.endswith(ext) for ext in self._PARTIAL_EXTS):
                    st = entry.stat()
                    # Ignore stale abandoned partial files older than 3 minutes
                    if now - st.st_mtime <= 180.0 and st.st_mtime > newest_mtime:
                        newest_mtime = st.st_mtime
                        newest_path = Path(entry.path)

            if newest_path is not None:
                st = newest_path.stat()
                clean_name = newest_path.name
                for ext in self._PARTIAL_EXTS:
                    if clean_name.lower().endswith(ext):
                        clean_name = clean_name[: -len(ext)]
                        break
                if clean_name == self._active_file and self._prev_ts > 0:
                    dt = max(0.1, now - self._prev_ts)
                    delta = max(0, st.st_size - self._prev_size)
                    self._speed_bps = self._speed_bps * 0.4 + (delta / dt) * 0.6
                else:
                    self._speed_bps = 0.0
                self._active_file = clean_name or "Downloading…"
                self._size_bytes = st.st_size
                self._prev_size = st.st_size
                self._prev_ts = now
            else:
                if self._active_file:
                    # Previously active download just disappeared -> finished!
                    self._completed_name = self._active_file
                    self._completed_until = now + 3.8
                self._active_file = ""
                self._size_bytes = 0
                self._speed_bps = 0.0
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 4. Live Weather Tracker (Open-Meteo, 30-min cache, zero API key)
# ---------------------------------------------------------------------------

class WeatherTracker:
    """Fetches current temperature & weather condition for config.LOCATION in the background."""

    def __init__(self, location: str = "Dhaka") -> None:
        self._location = (location or "Dhaka").strip()
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {"ok": False, "temp_c": 0, "condition": "clear", "label": ""}
        self._last_ts: float = 0.0
        self._fetching: bool = False
        self.trigger_refresh_async()

    def get_weather(self) -> dict[str, Any]:
        need_refresh = False
        with self._lock:
            if time.time() - self._last_ts > 1800.0 and not self._fetching:
                need_refresh = True
            data = dict(self._data)
        if need_refresh:
            self.trigger_refresh_async()
        return data

    def trigger_refresh_async(self) -> None:
        with self._lock:
            if self._fetching:
                return
            self._fetching = True
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            import httpx
            from urllib.parse import quote

            with httpx.Client(timeout=6.0) as client:
                geo = client.get(
                    f"https://geocoding-api.open-meteo.com/v1/search?name={quote(self._location)}&count=1&language=en&format=json"
                )
                lat, lon = 23.8103, 90.4125  # Default Dhaka fallback
                if geo.status_code == 200:
                    res = (geo.json() or {}).get("results") or []
                    if res:
                        lat = float(res[0].get("latitude", lat))
                        lon = float(res[0].get("longitude", lon))

                w = client.get(
                    f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                    "&current=temperature_2m,weather_code,is_day"
                )
                if w.status_code == 200:
                    cur = (w.json() or {}).get("current") or {}
                    temp_c = int(round(float(cur.get("temperature_2m", 0))))
                    code = int(cur.get("weather_code", 0))
                    is_day = bool(cur.get("is_day", 1))
                    cond = self._map_wmo(code, is_day)
                    with self._lock:
                        self._data = {
                            "ok": True,
                            "temp_c": temp_c,
                            "condition": cond,
                            "label": f"{temp_c}°",
                        }
                        self._last_ts = time.time()
        except Exception:
            log.debug("Weather refresh failed", exc_info=True)
        finally:
            with self._lock:
                self._fetching = False

    @staticmethod
    def _map_wmo(code: int, is_day: bool) -> str:
        if code in (0, 1):
            return "clear_day" if is_day else "clear_night"
        if code in (2, 3, 45, 48):
            return "cloudy"
        if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
            return "rain"
        if code in (71, 73, 75, 77, 85, 86):
            return "snow"
        if code in (95, 96, 99):
            return "storm"
        return "cloudy"


# ---------------------------------------------------------------------------
# 5. Synced Live Lyrics Tracker (lrclib.net — Free, Zero API Key)
# ---------------------------------------------------------------------------

class SyncedLyricsTracker:
    """Fetches timestamped LRC lyrics from lrclib.net and returns the active line for any song position."""

    _LRC_LINE_RE = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)")
    _LRC_OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\]", re.IGNORECASE)
    _LRC_WORD_TAG_RE = re.compile(r"<(\d+):(\d+(?:\.\d+)?)>")

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: dict[str, dict[str, Any]] = {}
        self._fetching_key: str = ""

    def request_track(self, artist: str, title: str, duration_sec: float = 0.0) -> None:
        if not title.strip():
            return
        key = f"{artist.strip().lower()}||{title.strip().lower()}"
        with self._lock:
            if key in self._cache or self._fetching_key == key:
                return
            self._fetching_key = key
        threading.Thread(
            target=self._fetch_worker,
            args=(key, artist.strip(), title.strip(), float(duration_sec)),
            daemon=True,
        ).start()

    @staticmethod
    def _norm_meta(s: str) -> str:
        s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", (s or "").lower())
        s = re.sub(r"\b(feat|ft|featuring|remaster(?:ed)?|radio edit|explicit|clean|version)\b.*", " ", s)
        s = re.sub(r"[^a-z0-9\s]", " ", s)
        return " ".join(s.split())

    @classmethod
    def _candidate_matches(cls, item: dict[str, Any], want_artist: str, want_title: str) -> bool:
        """Strictly verify an lrclib result actually matches BOTH the song title and artist (never show wrong song!)."""
        c_title = cls._norm_meta(str(item.get("trackName") or ""))
        c_artist = cls._norm_meta(str(item.get("artistName") or ""))
        w_title = cls._norm_meta(want_title)
        w_artist = cls._norm_meta(want_artist)
        if not c_title or not w_title:
            return False
        # Title must match closely (exact, substring, or >=75% word overlap)
        t_words = set(w_title.split())
        ct_words = set(c_title.split())
        t_overlap = len(t_words & ct_words) / max(1, len(t_words))
        title_ok = (w_title == c_title) or (w_title in c_title) or (c_title in w_title) or (t_overlap >= 0.75)
        if not title_ok:
            return False
        # If artist is known, artist MUST also match (at least one primary artist token matches)
        if w_artist and c_artist:
            a_words = {w for w in w_artist.split() if len(w) >= 2}
            ca_words = {w for w in c_artist.split() if len(w) >= 2}
            artist_ok = (w_artist in c_artist) or (c_artist in w_artist) or bool(a_words & ca_words)
            if not artist_ok:
                return False
        return True

    def _fetch_worker(self, key: str, artist: str, title: str, duration_sec: float = 0.0) -> None:
        result: dict[str, Any] = {"status": "none", "synced": [], "plain": []}
        try:
            import httpx
            from urllib.parse import quote

            clean_title = re.sub(r"\s*[\(\[].*?[\)\]]", "", title).strip() or title
            primary_artist = artist.split(",")[0].strip() if "," in artist else artist
            with httpx.Client(timeout=5.0, headers={"User-Agent": "JARVIS-Notch/2.7"}) as client:
                item = None
                # 1. Exact artist + track lookup (do NOT pass strict duration first, as ±3s causes 404!)
                if primary_artist:
                    r = client.get(
                        f"https://lrclib.net/api/get?artist_name={quote(primary_artist)}&track_name={quote(clean_title)}"
                    )
                    if r.status_code == 200:
                        cand = r.json()
                        if cand and (cand.get("syncedLyrics") or cand.get("plainLyrics")) and self._candidate_matches(cand, primary_artist, clean_title):
                            item = cand

                # 2. Structured search fallback with STRICT artist + title verification
                if not item:
                    if primary_artist:
                        s_url = f"https://lrclib.net/api/search?track_name={quote(clean_title)}&artist_name={quote(primary_artist)}"
                    else:
                        s_url = f"https://lrclib.net/api/search?track_name={quote(clean_title)}"
                    r2 = client.get(s_url)
                    if r2.status_code == 200:
                        arr = r2.json() or []
                        valid = [x for x in arr if self._candidate_matches(x, primary_artist, clean_title)]
                        synced_valid = [x for x in valid if x.get("syncedLyrics")]
                        pool = synced_valid or [x for x in valid if x.get("plainLyrics")]
                        if pool:
                            if duration_sec > 10.0:
                                pool.sort(key=lambda x: abs(float(x.get("duration") or 0.0) - duration_sec))
                            item = pool[0]

                if item:
                    synced_raw = str(item.get("syncedLyrics") or "").strip()
                    plain_raw = str(item.get("plainLyrics") or "").strip()
                    synced_lines: list[tuple[float, str, list[tuple[float, str]]]] = []
                    lrc_offset_sec = 0.0
                    if synced_raw:
                        m_off = self._LRC_OFFSET_RE.search(synced_raw)
                        if m_off:
                            try:
                                lrc_offset_sec = int(m_off.group(1)) / 1000.0
                            except ValueError:
                                lrc_offset_sec = 0.0
                        for ln in synced_raw.splitlines():
                            m = self._LRC_LINE_RE.match(ln.strip())
                            if m:
                                ts = max(0.0, int(m.group(1)) * 60.0 + float(m.group(2)) - lrc_offset_sec)
                                raw_body = m.group(3)
                                # Parse TRUE enhanced-LRC word timestamps (<mm:ss.xx> word) when present!
                                word_timings: list[tuple[float, str]] = []
                                tag_matches = list(self._LRC_WORD_TAG_RE.finditer(raw_body))
                                if tag_matches:
                                    for k, tm in enumerate(tag_matches):
                                        wts = max(0.0, int(tm.group(1)) * 60.0 + float(tm.group(2)) - lrc_offset_sec)
                                        seg_end = tag_matches[k + 1].start() if k + 1 < len(tag_matches) else len(raw_body)
                                        w_txt = raw_body[tm.end():seg_end].strip()
                                        if w_txt:
                                            word_timings.append((wts, w_txt))
                                txt = self._LRC_WORD_TAG_RE.sub("", raw_body).strip()
                                synced_lines.append((ts, txt, word_timings))
                        synced_lines.sort(key=lambda x: x[0])
                    if synced_lines:
                        result = {"status": "synced", "synced": synced_lines, "plain": []}
                    elif plain_raw:
                        pl = [l.strip() for l in plain_raw.splitlines() if l.strip()]
                        result = {"status": "plain", "synced": [], "plain": pl}
        except Exception:
            log.debug("Lyrics fetch failed for %s - %s", artist, title, exc_info=True)
        finally:
            with self._lock:
                self._cache[key] = result
                if self._fetching_key == key:
                    self._fetching_key = ""

    def get_lines_at(
        self, artist: str, title: str, pos_sec: float, duration_sec: float = 0.0, offset_sec: float = 0.0
    ) -> tuple[str, str, str, float]:
        """Return (status ['loading'|'synced'|'plain'|'none'], active_line, next_line, word_progress_0_to_1)."""
        key = f"{artist.strip().lower()}||{title.strip().lower()}"
        with self._lock:
            entry = self._cache.get(key)
            fetching = self._fetching_key == key
        if entry is None:
            if not fetching:
                self.request_track(artist, title, duration_sec=duration_sec)
            return "loading", "Searching synced lyrics…", "", 0.0

        status = entry["status"]
        if status == "synced":
            lines = entry["synced"]
            # Exact Spotify GSMTC clock (zero artificial drift; user can still nudge +/-0.25s if an LRC upload is offset)
            eff_pos = pos_sec + offset_sec
            idx = -1
            for i, row in enumerate(lines):
                if row[0] <= eff_pos:
                    idx = i
                else:
                    break
            if 0 <= idx < len(lines):
                cur_ts, cur, word_timings = lines[idx]
                nxt = lines[idx + 1][1] if (idx + 1 < len(lines)) else ""
                if word_timings:
                    # TRUE per-word enhanced LRC timestamps -> exact word-by-word progress!
                    w_idx = 0
                    for wi, (wts, _wt) in enumerate(word_timings):
                        if wts <= eff_pos:
                            w_idx = wi
                        else:
                            break
                    prog = (w_idx + 1.0) / max(1.0, float(len(word_timings)))
                    return "synced", cur or "♪  •  ♪", nxt, prog
                # Line-only LRC -> compute true elapsed line progress (0.0 -> 1.0) from exact LRC start..next timestamps
                nxt_ts = lines[idx + 1][0] if (idx + 1 < len(lines)) else (cur_ts + 4.2)
                span = max(1.0, min(9.0, float(nxt_ts - cur_ts)))
                sung_span = max(0.85, span * 0.86)
                line_prog = max(0.0, min(1.0, (eff_pos - cur_ts) / sung_span))
                return "synced", cur or "♪  •  ♪", nxt, line_prog
            first = lines[0][1] if lines else ""
            return "synced", "♪  •  ♪", first, 0.0

    def get_line_duration_at(
        self, artist: str, title: str, pos_sec: float, offset_sec: float = 0.0
    ) -> float:
        """Return exact duration (seconds) of the active LRC line for smooth 60fps phonetic word sweep."""
        key = f"{artist.strip().lower()}||{title.strip().lower()}"
        with self._lock:
            entry = self._cache.get(key)
        if not entry or entry.get("status") != "synced":
            return 3.5
        lines = entry.get("synced") or []
        eff_pos = pos_sec + offset_sec
        idx = -1
        for i, row in enumerate(lines):
            if row[0] <= eff_pos:
                idx = i
            else:
                break
        if 0 <= idx < len(lines):
            cur_ts = float(lines[idx][0])
            nxt_ts = float(lines[idx + 1][0]) if (idx + 1 < len(lines)) else (cur_ts + 4.2)
            return round(max(1.0, min(9.0, nxt_ts - cur_ts)), 2)
        return 3.5

    def get_synced_reel_at(
        self, artist: str, title: str, pos_sec: float, duration_sec: float = 0.0, offset_sec: float = 0.0
    ) -> tuple[str, int, list[dict[str, Any]]]:
        """Return (status, active_idx, [{t, text}, ...]) for true smooth vertical-scrolling Apple Music lyrics."""
        key = f"{artist.strip().lower()}||{title.strip().lower()}"
        with self._lock:
            entry = self._cache.get(key)
            fetching = self._fetching_key == key
        if entry is None:
            if not fetching:
                self.request_track(artist, title, duration_sec=duration_sec)
            return "loading", -1, []
        status = entry.get("status", "none")
        if status == "synced":
            lines = entry.get("synced") or []
            eff_pos = pos_sec + offset_sec
            idx = -1
            for i, row in enumerate(lines):
                if row[0] <= eff_pos:
                    idx = i
                else:
                    break
            reel = [{"t": round(float(r[0]), 2), "text": str(r[1] or "♪  •  ♪")} for r in lines]
            return "synced", idx, reel
        if status == "plain":
            pl = entry.get("plain") or []
            reel = [{"t": -1.0, "text": str(ln)} for ln in pl if str(ln).strip()]
            return "plain", 0 if reel else -1, reel
        return "none", -1, []
        if status == "plain":
            pl: list[str] = entry["plain"]
            return "plain", pl[0] if pl else "", pl[1] if len(pl) > 1 else "", 1.0
        return "none", "No synced lyrics found", "", 0.0


# ---------------------------------------------------------------------------
# 6. Windows Audio Output Device Switcher (CoreAudio COM via PowerShell / C#)
# ---------------------------------------------------------------------------

_PS_AUDIO_DEVICES_CS = r"""
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;

public static class AudioSwitchHelper {
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    private class MMDeviceEnumeratorComObject {}

    [Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceEnumerator {
        int EnumAudioEndpoints(int dataFlow, int dwStateMask, out IMMDeviceCollection ppDevices);
        int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppEndpoint);
    }

    [Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceCollection {
        int GetCount(out uint pcDevices);
        int Item(uint nDevice, out IMMDevice ppDevice);
    }

    [Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDevice {
        int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
        int OpenPropertyStore(int stgmAccess, out IPropertyStore ppProperties);
        int GetId([MarshalAs(UnmanagedType.LPWStr)] out string ppstrId);
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct PROPERTYKEY {
        public Guid fmtid;
        public uint pid;
    }

    [StructLayout(LayoutKind.Explicit)]
    private struct PROPVARIANT {
        [FieldOffset(0)] public ushort vt;
        [FieldOffset(8)] public IntPtr pwszVal;
    }

    [Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IPropertyStore {
        int GetCount(out uint cProps);
        int GetAt(uint iProp, out PROPERTYKEY pkey);
        int GetValue(ref PROPERTYKEY key, out PROPVARIANT pv);
    }

    [ComImport, Guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")]
    private class PolicyConfigClient {}

    [Guid("f8679f50-850a-41cf-9c72-430f290290c8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IPolicyConfig {
        int GetMixFormat(string pszDeviceName, IntPtr ppFormat);
        int GetDeviceFormat(string pszDeviceName, int bDefault, IntPtr ppFormat);
        int ResetDeviceFormat(string pszDeviceName);
        int SetDeviceFormat(string pszDeviceName, IntPtr pEndpointFormat, IntPtr MixFormat);
        int GetProcessingPeriod(string pszDeviceName, int bDefault, IntPtr pmftDefaultPeriod, IntPtr pmftMinimumPeriod);
        int SetProcessingPeriod(string pszDeviceName, IntPtr pmftPeriod);
        int GetShareMode(string pszDeviceName, IntPtr pMode);
        int SetShareMode(string pszDeviceName, IntPtr mode);
        int GetPropertyValue(string pszDeviceName, ref PROPERTYKEY key, IntPtr pv);
        int SetPropertyValue(string pszDeviceName, ref PROPERTYKEY key, IntPtr pv);
        int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string wszDeviceId, int role);
        int SetEndpointVisibility(string pszDeviceName, int bVisible);
    }

    public static string ListDevices() {
        var enumerator = (IMMDeviceEnumerator)new MMDeviceEnumeratorComObject();
        IMMDevice defDev;
        string defId = "";
        if (enumerator.GetDefaultAudioEndpoint(0, 0, out defDev) == 0 && defDev != null) {
            defDev.GetId(out defId);
        }
        IMMDeviceCollection col;
        enumerator.EnumAudioEndpoints(0, 1, out col);
        uint count;
        col.GetCount(out count);
        var pkey = new PROPERTYKEY { fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), pid = 14 };
        var lines = new List<string>();
        for (uint i = 0; i < count; i++) {
            IMMDevice dev;
            col.Item(i, out dev);
            string id;
            dev.GetId(out id);
            IPropertyStore store;
            dev.OpenPropertyStore(0, out store);
            PROPVARIANT pv;
            store.GetValue(ref pkey, out pv);
            string name = (pv.vt == 31 && pv.pwszVal != IntPtr.Zero) ? Marshal.PtrToStringUni(pv.pwszVal) : id;
            lines.Add((id == defId ? "1" : "0") + "|" + id + "|" + name);
        }
        return string.Join("\n", lines);
    }

    public static void SetDefault(string deviceId) {
        var pc = (IPolicyConfig)new PolicyConfigClient();
        pc.SetDefaultEndpoint(deviceId, 0); // eConsole
        pc.SetDefaultEndpoint(deviceId, 1); // eMultimedia
        pc.SetDefaultEndpoint(deviceId, 2); // eCommunications
    }
}
"""


_AUDIO_CACHE_TTL_SEC = 15.0
_audio_cache_lock = threading.Lock()
_audio_cache_devices: list[dict[str, Any]] = []
_audio_cache_ts: float = 0.0
_audio_fetching: bool = False
_audio_callbacks: list[Callable[[list[dict[str, Any]]], Any]] = []


def get_cached_audio_output_devices(max_age_sec: float = _AUDIO_CACHE_TTL_SEC) -> list[dict[str, Any]] | None:
    """Return cached playback devices if fresh within max_age_sec, else None."""
    with _audio_cache_lock:
        if _audio_cache_devices and (time.time() - _audio_cache_ts) <= max(0.0, float(max_age_sec)):
            return [dict(d) for d in _audio_cache_devices]
    return None


def invalidate_audio_output_cache() -> None:
    """Clear cached playback devices so the next async request fetches fresh state."""
    global _audio_cache_ts
    with _audio_cache_lock:
        _audio_cache_devices.clear()
        _audio_cache_ts = 0.0


def _audio_fetch_worker() -> None:
    global _audio_cache_ts, _audio_fetching
    devices: list[dict[str, Any]] = []
    try:
        devices = list_audio_output_devices_sync() or []
    except Exception:
        log.debug("Async audio output fetch failed", exc_info=True)
        devices = []
    finally:
        with _audio_cache_lock:
            if devices:
                _audio_cache_devices[:] = [dict(d) for d in devices]
                _audio_cache_ts = time.time()
            callbacks = list(_audio_callbacks)
            _audio_callbacks.clear()
            _audio_fetching = False

    for cb in callbacks:
        try:
            cb([dict(d) for d in devices])
        except Exception:
            log.debug("Audio output callback raised an exception", exc_info=True)


def list_audio_output_devices_async(
    callback: Callable[[list[dict[str, Any]]], Any],
    *,
    force_refresh: bool = False,
    max_age_sec: float = _AUDIO_CACHE_TTL_SEC,
) -> None:
    """Fetch playback devices off the UI thread with TTL cache & concurrent request coalescing."""
    global _audio_fetching
    cached: list[dict[str, Any]] | None = None
    start_worker = False
    with _audio_cache_lock:
        if (
            not force_refresh
            and _audio_cache_devices
            and (time.time() - _audio_cache_ts) <= max(0.0, float(max_age_sec))
        ):
            cached = [dict(d) for d in _audio_cache_devices]
        else:
            _audio_callbacks.append(callback)
            if not _audio_fetching:
                _audio_fetching = True
                start_worker = True

    if cached is not None:
        try:
            callback(cached)
        except Exception:
            log.debug("Audio output cached callback raised an exception", exc_info=True)
        return

    if start_worker:
        threading.Thread(target=_audio_fetch_worker, daemon=True).start()


def warm_audio_output_devices_async() -> None:
    """Pre-warm the audio output device cache in the background."""
    list_audio_output_devices_async(lambda _devs: None)


def list_audio_output_devices_sync() -> list[dict[str, Any]]:
    """List active Windows audio playback devices (Speakers, Headphones, Bluetooth) with default flag."""
    if os.name != "nt":
        return []
    import base64

    ps = f"Add-Type -TypeDefinition @'\n{_PS_AUDIO_DEVICES_CS}\n'@; [AudioSwitchHelper]::ListDevices()"
    enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        devices: list[dict[str, Any]] = []
        for ln in (res.stdout or "").splitlines():
            parts = ln.strip().split("|", 2)
            if len(parts) == 3:
                devices.append({
                    "default": parts[0] == "1",
                    "id": parts[1],
                    "name": parts[2],
                })
        return devices
    except Exception:
        log.debug("Failed to list Windows audio outputs", exc_info=True)
        return []


def set_default_audio_output_sync(device_id: str) -> bool:
    """Switch Windows default audio output device immediately via IPolicyConfig."""
    global _audio_cache_ts
    if os.name != "nt" or not device_id:
        return False
    import base64

    safe_id = device_id.replace("'", "''")
    ps = f"Add-Type -TypeDefinition @'\n{_PS_AUDIO_DEVICES_CS}\n'@; [AudioSwitchHelper]::SetDefault('{safe_id}')"
    enc = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", enc],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ok = res.returncode == 0
        if ok:
            with _audio_cache_lock:
                if _audio_cache_devices:
                    if any(d.get("id") == device_id for d in _audio_cache_devices):
                        for d in _audio_cache_devices:
                            d["default"] = d.get("id") == device_id
                        _audio_cache_ts = time.time()
                    else:
                        _audio_cache_devices.clear()
                        _audio_cache_ts = 0.0
        return ok
    except Exception:
        log.debug("Failed to switch default audio output", exc_info=True)
        return False


# ---------------------------------------------------------------------------
# 8. Fullscreen App / Game / Video Detector (Win32 — < 0.1ms)
# ---------------------------------------------------------------------------


def is_primary_monitor_fullscreen(exclude_hwnd: int = 0) -> bool:
    """Return True if a fullscreen video (YouTube/VLC/F11), presentation, or game covers the primary monitor."""
    apis = _get_win32_apis()
    if apis is None:
        return False
    try:
        u32 = apis.user32
        sh32 = apis.shell32

        # 1. Check Windows Shell notification state (catches exclusive D3D fullscreen games & presentation mode)
        # Note: Do NOT include QUNS_BUSY (2) — Windows 11 returns QUNS_BUSY during Focus Assist / DND even on normal desktop.
        state = ctypes.c_int(0)
        if sh32.SHQueryUserNotificationState(ctypes.byref(state)) == 0:
            # 3=QUNS_RUNNING_D3D_FULL_SCREEN (ignore 4=QUNS_PRESENTATION_MODE so screen sharing shows the notch)
            if state.value == 3:
                return True

        # 2. Check foreground window rect against primary monitor full bounds (catches YouTube/Chrome F11/borderless games)
        fg = u32.GetForegroundWindow()
        if not fg or fg == exclude_hwnd:
            return False
        if not u32.IsWindowVisible(fg) or u32.IsIconic(fg):
            return False

        cls_buf = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(fg, cls_buf, 128)
        if cls_buf.value in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow"):
            return False

        wr = wt.RECT()
        if not u32.GetWindowRect(fg, ctypes.byref(wr)):
            return False

        mon = u32.MonitorFromWindow(fg, 2)  # MONITOR_DEFAULTTONEAREST
        if not mon:
            return False
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False

        # Only hide the notch if the fullscreen window is on the primary monitor (where the notch lives)
        if not (mi.dwFlags & 1):  # MONITORINFOF_PRIMARY == 1
            return False

        mr = mi.rcMonitor
        # Allow 1px tolerance for borderless fullscreen apps
        return (
            wr.left <= mr.left + 1
            and wr.top <= mr.top + 1
            and wr.right >= mr.right - 1
            and wr.bottom >= mr.bottom - 1
        )
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 7. Display Brightness Reader (WMI laptop displays — non-blocking)
# ---------------------------------------------------------------------------

def get_display_brightness_sync() -> int | None:
    """Read current Windows display brightness (0..100) if supported (laptops/internal panels)."""
    if os.name != "nt":
        return None
    try:
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-WindowStyle",
                "Hidden",
                "-Command",
                "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction SilentlyContinue | Select-Object -First 1).CurrentBrightness",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        txt = (res.stdout or "").strip()
        if txt.isdigit():
            return max(0, min(100, int(txt)))
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# 9. Caps Lock / Num Lock Instant State (Win32 GetKeyState — < 0.05ms)
# ---------------------------------------------------------------------------

def get_lock_key_states() -> tuple[bool, bool]:
    """Return (caps_lock_on, num_lock_on) via Win32 GetKeyState."""
    apis = _get_win32_apis()
    if apis is None:
        return False, False
    try:
        u32 = apis.user32
        caps = bool(u32.GetKeyState(0x14) & 0x0001)
        num = bool(u32.GetKeyState(0x90) & 0x0001)
        return caps, num
    except Exception:
        return False, False


# ---------------------------------------------------------------------------
# 10. Non-Blocking Display Brightness Tracker (auto-disables on desktops)
# ---------------------------------------------------------------------------

class BrightnessTracker:
    """Polls laptop display brightness in a background thread and reports changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._supported: bool | None = None
        self._last_val: int | None = None
        self._changed_val: int | None = None
        self._last_poll: float = 0.0
        self._polling: bool = False

    def pop_changed_brightness(self) -> int | None:
        now = time.time()
        with self._lock:
            val = self._changed_val
            self._changed_val = None
            should_poll = (
                self._supported is not False
                and not self._polling
                and (now - self._last_poll) >= 1.2
            )
            if should_poll:
                self._polling = True
                self._last_poll = now
        if should_poll:
            threading.Thread(target=self._poll_bg, daemon=True).start()
        return val

    def _poll_bg(self) -> None:
        try:
            b = get_display_brightness_sync()
            with self._lock:
                if b is None:
                    self._supported = False
                else:
                    self._supported = True
                    if self._last_val is not None and b != self._last_val:
                        self._changed_val = b
                    self._last_val = b
        finally:
            with self._lock:
                self._polling = False


# ---------------------------------------------------------------------------
# 11. Network / Wi-Fi Drop & Live Speed Tracker (Win32 wininet + iphlpapi)
# ---------------------------------------------------------------------------

class _MIB_IFROW(ctypes.Structure):
    _fields_ = [
        ("wszName", ctypes.c_wchar * 256),
        ("dwIndex", wt.DWORD),
        ("dwType", wt.DWORD),
        ("dwMtu", wt.DWORD),
        ("dwSpeed", wt.DWORD),
        ("dwPhysAddrLen", wt.DWORD),
        ("bPhysAddr", ctypes.c_ubyte * 8),
        ("dwAdminStatus", wt.DWORD),
        ("dwOperStatus", wt.DWORD),
        ("dwLastChange", wt.DWORD),
        ("dwInOctets", wt.DWORD),
        ("dwInUcastPkts", wt.DWORD),
        ("dwInNUcastPkts", wt.DWORD),
        ("dwInDiscards", wt.DWORD),
        ("dwInErrors", wt.DWORD),
        ("dwInUnknownProtos", wt.DWORD),
        ("dwOutOctets", wt.DWORD),
        ("dwOutUcastPkts", wt.DWORD),
        ("dwOutNUcastPkts", wt.DWORD),
        ("dwOutDiscards", wt.DWORD),
        ("dwOutErrors", wt.DWORD),
        ("dwOutQLen", wt.DWORD),
        ("dwDescrLen", wt.DWORD),
        ("bDescr", ctypes.c_ubyte * 256),
    ]


def _get_net_bytes_total() -> tuple[int, int]:
    """Sum active non-loopback network interface rx/tx bytes via 64-bit Win32 GetIfTable2 (<0.5ms)."""
    apis = _get_win32_apis()
    if apis is None:
        return 0, 0
    iph = apis.iphlpapi

    if hasattr(iph, "GetIfTable2") and hasattr(iph, "FreeMibTable"):
        tbl_ptr = ctypes.c_void_p()
        try:
            if iph.GetIfTable2(ctypes.byref(tbl_ptr)) == 0 and tbl_ptr.value:
                num = ctypes.cast(tbl_ptr, ctypes.POINTER(wt.ULONG))[0]
                row_size = ctypes.sizeof(_MIB_IF_ROW2)
                base_addr = int(tbl_ptr.value) + _MIB_IF_TABLE2.Table.offset
                hw_rx, hw_tx = 0, 0
                hw_count = 0
                other_rx, other_tx = 0, 0
                for i in range(min(int(num), 256)):
                    row = _MIB_IF_ROW2.from_address(base_addr + i * row_size)
                    if row.Type == 24:  # IF_TYPE_SOFTWARE_LOOPBACK
                        continue
                    if row.OperStatus != 1:  # IfOperStatusUp == 1
                        continue
                    flags = int(row.InterfaceAndOperStatusFlags)
                    if flags & 0x02:  # FilterInterface (WFP/QoS LightWeight Filter)
                        continue
                    in_oct = int(row.InOctets)
                    out_oct = int(row.OutOctets)
                    if flags & 0x01:  # HardwareInterface
                        hw_rx += in_oct
                        hw_tx += out_oct
                        hw_count += 1
                    else:
                        other_rx += in_oct
                        other_tx += out_oct
                if hw_count > 0:
                    return hw_rx, hw_tx
                return other_rx, other_tx
        except Exception:
            pass
        finally:
            if tbl_ptr.value:
                try:
                    iph.FreeMibTable(tbl_ptr)
                except Exception:
                    pass

    try:
        size = wt.ULONG(0)
        iph.GetIfTable(None, ctypes.byref(size), False)
        if size.value <= 0 or size.value > 2_000_000:
            return 0, 0
        buf = ctypes.create_string_buffer(size.value)
        if iph.GetIfTable(buf, ctypes.byref(size), False) != 0:
            return 0, 0
        num = ctypes.cast(buf, ctypes.POINTER(wt.DWORD))[0]
        row_size = ctypes.sizeof(_MIB_IFROW)
        base_addr = ctypes.addressof(buf) + 4
        rx, tx = 0, 0
        for i in range(min(int(num), 64)):
            row = _MIB_IFROW.from_address(base_addr + i * row_size)
            if row.dwType == 24:  # MIB_IF_TYPE_LOOPBACK
                continue
            if row.dwOperStatus >= 4:  # Operational / Connected
                rx += int(row.dwInOctets)
                tx += int(row.dwOutOctets)
        return rx, tx
    except Exception:
        return 0, 0


def _is_internet_connected() -> bool:
    apis = _get_win32_apis()
    if apis is None:
        return True
    try:
        flags = wt.DWORD(0)
        return bool(apis.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
    except Exception:
        return True


def _fmt_rate(bps: float) -> str:
    if bps >= 1_048_576:
        return f"{bps / 1_048_576:.1f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.0f} KB/s"
    return f"{int(max(0.0, bps))} B/s"


class NetworkTracker:
    """Tracks Wi-Fi/Internet drop & reconnect events plus live download/upload speed."""

    def __init__(self) -> None:
        self._last_online: bool | None = None
        self._last_rx: int = 0
        self._last_tx: int = 0
        self._last_ts: float = 0.0
        self._down_bps: float = 0.0
        self._up_bps: float = 0.0

    def poll(self) -> dict[str, Any]:
        """Fast (<0.5ms) poll returning online state, transition event, and formatted speed."""
        now = time.time()
        if now - self._last_ts < 1.0:
            return {
                "online": self._last_online if self._last_online is not None else True,
                "event": "",
                "down_text": _fmt_rate(self._down_bps),
                "up_text": _fmt_rate(self._up_bps),
                "down_bps": self._down_bps,
            }
        online = _is_internet_connected()
        event = ""
        if self._last_online is not None and online != self._last_online:
            event = "reconnected" if online else "offline"
        self._last_online = online

        rx, tx = _get_net_bytes_total()
        if self._last_ts > 0.0:
            dt = max(0.2, now - self._last_ts)
            drx = rx - self._last_rx
            dtx = tx - self._last_tx
            self._down_bps = (drx / dt) if drx >= 0 else 0.0
            self._up_bps = (dtx / dt) if dtx >= 0 else 0.0
        self._last_rx = rx
        self._last_tx = tx
        self._last_ts = now
        return {
            "online": online,
            "event": event,
            "down_text": _fmt_rate(self._down_bps),
            "up_text": _fmt_rate(self._up_bps),
            "down_bps": self._down_bps,
        }


# ---------------------------------------------------------------------------
# 12. Bluetooth Device Connect / Disconnect & Battery Tracker (Background)
# ---------------------------------------------------------------------------

_PS_BT_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
Get-PnpDevice -Class Bluetooth -PresentOnly | ForEach-Object {
    $c = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName '{83DA6326-97A6-4088-9453-A1923F573B29} 15').Data
    if ($c -eq $true) {
        $b = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2').Data
        $nm = [string]$_.FriendlyName
        if ($nm -and $nm -notmatch 'Microsoft Bluetooth|Enumerator|Adapter|Radio|LE Generic') {
            Write-Output ("{0}|{1}" -f $nm, $(if ($null -ne $b) { [int]$b } else { -1 }))
        }
    }
}
""".strip()


class BluetoothTracker:
    """Detects Bluetooth audio/controller connect & disconnect events + battery % in background."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._connected: dict[str, int] | None = None
        self._pending_event: dict[str, Any] | None = None
        self._last_poll: float = 0.0
        self._polling: bool = False
        import base64
        self._enc = base64.b64encode(_PS_BT_SCRIPT.encode("utf-16le")).decode("ascii")

    def pop_event(self) -> dict[str, Any] | None:
        now = time.time()
        with self._lock:
            ev = self._pending_event
            self._pending_event = None
            should_poll = (not self._polling) and (now - self._last_poll >= 4.5)
            if should_poll:
                self._polling = True
                self._last_poll = now
        if should_poll and os.name == "nt":
            threading.Thread(target=self._poll_bg, daemon=True).start()
        return ev

    def _poll_bg(self) -> None:
        try:
            cur: dict[str, int] = {}
            used_rust = False
            try:
                from services.native_bridge import native_bridge
                bt_names = native_bridge.list_connected_bluetooth()
                if bt_names is not None:
                    used_rust = True
                    for name in bt_names:
                        cur[name] = -1
            except Exception:
                used_rust = False

            if not used_rust:
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-EncodedCommand", self._enc],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                for ln in (res.stdout or "").splitlines():
                    parts = ln.strip().split("|", 1)
                    if len(parts) == 2 and parts[0]:
                        name = parts[0].strip()
                        try:
                            batt = int(parts[1].strip())
                        except ValueError:
                            batt = -1
                        cur[name] = max(cur.get(name, -1), batt)
            with self._lock:
                if self._connected is not None:
                    for nm, batt in cur.items():
                        if nm not in self._connected:
                            self._pending_event = {"name": nm, "connected": True, "battery": batt}
                            break
                    else:
                        for nm in self._connected:
                            if nm not in cur:
                                self._pending_event = {"name": nm, "connected": False, "battery": -1}
                                break
                self._connected = cur
        except Exception:
            pass
        finally:
            with self._lock:
                self._polling = False


# ---------------------------------------------------------------------------
# 13. CoreAudio Default Microphone Mute Toggle & Active Call Detector
# ---------------------------------------------------------------------------

def _mic_endpoint_mute(toggle: bool = False) -> bool:
    """Read or toggle default capture (microphone) mute via CoreAudio IAudioEndpointVolume."""
    apis = _get_win32_apis()
    if apis is None:
        return False
    try:
        from ctypes import POINTER, byref, c_int, c_uint, c_void_p, HRESULT

        ole32 = apis.ole32
        ole32.CoInitialize(None)
        clsid = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
        iid_enum = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
        iid_epv = _GUID.from_str("5CDF2C82-841E-4546-9722-0CF74078229A")

        enum_p = c_void_p()
        if ole32.CoCreateInstance(byref(clsid), None, 23, byref(iid_enum), byref(enum_p)) != 0 or not enum_p:
            return False
        vt = ctypes.cast(ctypes.cast(enum_p, POINTER(c_void_p))[0], POINTER(c_void_p))
        get_def = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_int, c_int, POINTER(c_void_p))(vt[4])
        rel_enum = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vt[2])

        dev_p = c_void_p()
        if get_def(enum_p, 1, 0, byref(dev_p)) != 0 or not dev_p:  # eCapture=1, eConsole=0
            rel_enum(enum_p)
            return False
        dvt = ctypes.cast(ctypes.cast(dev_p, POINTER(c_void_p))[0], POINTER(c_void_p))
        act = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(_GUID), c_uint, c_void_p, POINTER(c_void_p))(dvt[3])
        rel_dev = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(dvt[2])

        epv_p = c_void_p()
        muted_val = False
        if act(dev_p, byref(iid_epv), 23, None, byref(epv_p)) == 0 and epv_p:
            evt = ctypes.cast(ctypes.cast(epv_p, POINTER(c_void_p))[0], POINTER(c_void_p))
            set_mute = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_int, c_void_p)(evt[14])
            get_mute = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_int))(evt[15])
            rel_epv = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(evt[2])
            cur = c_int(0)
            if get_mute(epv_p, byref(cur)) == 0:
                muted_val = bool(cur.value)
                if toggle:
                    new_m = 0 if muted_val else 1
                    if set_mute(epv_p, new_m, None) == 0:
                        muted_val = bool(new_m)
            rel_epv(epv_p)
        rel_dev(dev_p)
        rel_enum(enum_p)
        return muted_val
    except Exception:
        return False


def get_default_mic_muted() -> bool:
    return _mic_endpoint_mute(toggle=False)


def toggle_default_mic_mute() -> bool:
    return _mic_endpoint_mute(toggle=True)


class MicPeakMeter:
    """Zero-interference 60fps Windows CoreAudio IAudioMeterInformation meter on default microphone (eCapture)."""

    def __init__(self) -> None:
        self._meter: Any = None
        self._get_peak_fn: Any = None
        self._release_fn: Any = None
        self._init_attempted: float = 0.0

    def close(self) -> None:
        if self._meter is not None and self._release_fn is not None:
            try:
                self._release_fn(self._meter)
            except Exception:
                pass
        self._meter = None
        self._get_peak_fn = None
        self._release_fn = None

    def _ensure_init(self) -> bool:
        if self._get_peak_fn is not None:
            return True
        now = time.time()
        if now - self._init_attempted < 3.0:
            return False
        self._init_attempted = now
        apis = _get_win32_apis()
        if apis is None:
            return False
        try:
            from ctypes import POINTER, byref, c_float, c_int, c_uint, c_void_p, HRESULT

            ole32 = apis.ole32
            ole32.CoInitialize(None)
            clsid = _GUID.from_str("BCDE0395-E52F-467C-8E3D-C4579291692E")
            iid_enum = _GUID.from_str("A95664D2-9614-4F35-A746-DE8DB63617E6")
            iid_meter = _GUID.from_str("C02216F6-8C67-4B5B-9D00-D008E73E0064")

            enum_p = c_void_p()
            if ole32.CoCreateInstance(byref(clsid), None, 23, byref(iid_enum), byref(enum_p)) != 0 or not enum_p:
                return False
            vt = ctypes.cast(ctypes.cast(enum_p, POINTER(c_void_p))[0], POINTER(c_void_p))
            get_def = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_int, c_int, POINTER(c_void_p))(vt[4])
            rel_enum = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vt[2])

            dev_p = c_void_p()
            # Try eCommunications (2) first for call mics, fall back to eConsole (0)
            hr = get_def(enum_p, 1, 2, byref(dev_p))
            if hr != 0 or not dev_p:
                hr = get_def(enum_p, 1, 0, byref(dev_p))
            rel_enum(enum_p)
            if hr != 0 or not dev_p:
                return False

            dvt = ctypes.cast(ctypes.cast(dev_p, POINTER(c_void_p))[0], POINTER(c_void_p))
            act = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(_GUID), c_uint, c_void_p, POINTER(c_void_p))(dvt[3])
            rel_dev = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(dvt[2])

            meter_p = c_void_p()
            hr = act(dev_p, byref(iid_meter), 23, None, byref(meter_p))
            rel_dev(dev_p)
            if hr != 0 or not meter_p:
                return False

            mvt = ctypes.cast(ctypes.cast(meter_p, POINTER(c_void_p))[0], POINTER(c_void_p))
            self._meter = meter_p
            self._release_fn = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(mvt[2])
            self._get_peak_fn = ctypes.WINFUNCTYPE(HRESULT, c_void_p, POINTER(c_float))(mvt[3])
            return True
        except Exception:
            return False

    def get_peak(self) -> float:
        """Return live microphone linear peak amplitude (0.0..1.0) in <0.1ms."""
        if not self._ensure_init():
            return 0.0
        try:
            pk = ctypes.c_float(0.0)
            if self._get_peak_fn(self._meter, ctypes.byref(pk)) == 0:
                return max(0.0, min(1.0, float(pk.value)))
        except Exception:
            self.close()
        return 0.0


class CallActivityTracker:
    """Detects active Discord / Google Meet / Zoom / Teams calls when the microphone is live."""

    _CALL_HINTS: tuple[tuple[str, str], ...] = (
        ("discord", "Discord"),
        ("meet.google", "Meet"),
        ("google meet", "Meet"),
        ("zoom meeting", "Zoom"),
        ("zoom workplace", "Zoom"),
        ("microsoft teams", "Teams"),
        ("whatsapp", "WhatsApp"),
    )

    def __init__(self) -> None:
        self._call_app: str = ""
        self._started_ts: float = 0.0
        self._last_scan: float = 0.0
        self._muted: bool = False

    def _detect_call_window(self) -> str:
        apis = _get_win32_apis()
        if apis is None:
            return ""
        found = [""]
        try:
            u32 = apis.user32

            def _cb(hwnd: Any, _lp: Any) -> bool:
                if not u32.IsWindowVisible(hwnd):
                    return True
                buf = ctypes.create_unicode_buffer(256)
                if u32.GetWindowTextW(hwnd, buf, 256) > 0:
                    low = buf.value.lower()
                    for needle, label in self._CALL_HINTS:
                        if needle in low:
                            found[0] = label
                            return False
                return True

            u32.EnumWindows(_ENUM_WINDOWS_PROC(_cb), 0)
        except Exception:
            pass
        return found[0]

    def update(self, mic_active: bool) -> dict[str, Any]:
        now = time.time()
        if not mic_active:
            self._call_app = ""
            self._started_ts = 0.0
            return {"active": False, "app": "", "duration": "", "muted": False}

        if now - self._last_scan >= 1.5:
            self._last_scan = now
            app = self._detect_call_window()
            if app:
                if not self._call_app:
                    self._started_ts = now
                self._call_app = app
                self._muted = get_default_mic_muted()
            else:
                self._call_app = ""
                self._started_ts = 0.0

        if not self._call_app:
            return {"active": False, "app": "", "duration": "", "muted": False}

        elapsed = max(0, int(now - self._started_ts))
        m, s = divmod(elapsed, 60)
        h, m = divmod(m, 60)
        dur = f"{h}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
        return {"active": True, "app": self._call_app, "duration": dur, "muted": self._muted}

    def toggle_mute(self) -> bool:
        self._muted = toggle_default_mic_mute()
        return self._muted
