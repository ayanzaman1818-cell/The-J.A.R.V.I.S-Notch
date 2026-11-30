"""Optional Rust native bridge (`native/target/release/jarvis_native.dll`) for zero-PowerShell,
ultra-low-memory Windows hardware tracking (Battery, Lock Keys, Fullscreen, Network, Bluetooth, Working-Set Trim).

Falls back transparently to pure Python if the compiled DLL is not present.
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path
from typing import Any


class _RustBatteryInfo(ctypes.Structure):
    _fields_ = [
        ("present", ctypes.c_uint8),
        ("percent", ctypes.c_uint8),
        ("charging", ctypes.c_uint8),
        ("ac_online", ctypes.c_uint8),
        ("secs_left", ctypes.c_int32),
    ]


class _RustNetworkInfo(ctypes.Structure):
    _fields_ = [
        ("online", ctypes.c_uint8),
        ("rx_bytes", ctypes.c_uint64),
        ("tx_bytes", ctypes.c_uint64),
    ]


class _NativeBridge:
    def __init__(self) -> None:
        self._dll: Any = None
        if os.name != "nt":
            return
        root = Path(__file__).resolve().parent.parent
        candidates = (
            root / "native" / "target" / "release" / "jarvis_native.dll",
            root / "native" / "jarvis_native.dll",
        )
        for path in candidates:
            if path.is_file():
                try:
                    dll = ctypes.CDLL(str(path))
                    dll.jarvis_get_battery.argtypes = [ctypes.POINTER(_RustBatteryInfo)]
                    dll.jarvis_get_battery.restype = ctypes.c_int32

                    dll.jarvis_get_lock_keys.argtypes = []
                    dll.jarvis_get_lock_keys.restype = ctypes.c_uint32

                    dll.jarvis_is_primary_fullscreen.argtypes = [ctypes.c_ssize_t]
                    dll.jarvis_is_primary_fullscreen.restype = ctypes.c_int32

                    dll.jarvis_get_network.argtypes = [ctypes.POINTER(_RustNetworkInfo)]
                    dll.jarvis_get_network.restype = ctypes.c_int32

                    dll.jarvis_list_connected_bt.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
                    dll.jarvis_list_connected_bt.restype = ctypes.c_int32

                    dll.jarvis_trim_working_set.argtypes = []
                    dll.jarvis_trim_working_set.restype = ctypes.c_int32

                    self._dll = dll
                    break
                except Exception:
                    self._dll = None

    @property
    def available(self) -> bool:
        return self._dll is not None

    def get_battery(self) -> dict[str, Any] | None:
        if self._dll is None:
            return None
        info = _RustBatteryInfo()
        if self._dll.jarvis_get_battery(ctypes.byref(info)):
            return {
                "present": bool(info.present),
                "percent": int(info.percent),
                "charging": bool(info.charging),
                "ac_online": bool(info.ac_online),
                "secs_left": int(info.secs_left),
            }
        return None

    def get_lock_keys(self) -> tuple[bool, bool] | None:
        if self._dll is None:
            return None
        mask = int(self._dll.jarvis_get_lock_keys())
        return bool(mask & 1), bool(mask & 2)

    def is_primary_fullscreen(self, exclude_hwnd: int = 0) -> bool | None:
        if self._dll is None:
            return None
        return bool(self._dll.jarvis_is_primary_fullscreen(int(exclude_hwnd)))

    def get_network(self) -> tuple[bool, int, int] | None:
        if self._dll is None:
            return None
        info = _RustNetworkInfo()
        if self._dll.jarvis_get_network(ctypes.byref(info)):
            return bool(info.online), int(info.rx_bytes), int(info.tx_bytes)
        return None

    def list_connected_bluetooth(self) -> list[str] | None:
        if self._dll is None:
            return None
        buf = ctypes.create_string_buffer(4096)
        n = int(self._dll.jarvis_list_connected_bt(buf, len(buf)))
        if n < 0:
            return None
        if n == 0:
            return []
        raw = buf.raw[:n].decode("utf-8", errors="ignore")
        return [ln.strip() for ln in raw.splitlines() if ln.strip()]

    def trim_working_set(self) -> bool:
        if self._dll is None:
            return False
        try:
            return bool(self._dll.jarvis_trim_working_set())
        except Exception:
            return False


native_bridge = _NativeBridge()
