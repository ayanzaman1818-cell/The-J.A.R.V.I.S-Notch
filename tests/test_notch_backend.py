"""Unit tests for Milestone M1 backend trackers, Win32 64-bit ctypes safety, and model persistence."""

from __future__ import annotations

import ast
import base64
import ctypes
import ctypes.wintypes as wt
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import brain.gemini as gemini
import config
import main
import services.clock_tracker as clock_tracker
import services.notch_extras as notch_extras


def _wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


class Win32RegistryAndAbiTests(unittest.TestCase):
    def test_notch_extras_has_no_pyside6_imports(self):
        src = Path(notch_extras.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertFalse(alias.name.startswith("PySide6"), f"Unexpected PySide6 import: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                self.assertFalse(mod.startswith("PySide6"), f"Unexpected PySide6 from-import: {mod}")

    @unittest.skipUnless(os.name == "nt", "Win32 DLL checks require Windows")
    def test_private_windll_signatures_and_global_windll_untouched(self):
        apis = notch_extras._get_win32_apis()
        self.assertIsNotNone(apis)
        assert apis is not None

        # Private WinDLL instances must NOT alias global ctypes.windll.*
        self.assertIsNot(apis.user32, ctypes.windll.user32)
        self.assertIsNot(apis.kernel32, ctypes.windll.kernel32)
        self.assertIsNot(apis.advapi32, ctypes.windll.advapi32)
        self.assertIsNot(apis.ole32, ctypes.windll.ole32)
        self.assertIsNot(apis.iphlpapi, ctypes.windll.iphlpapi)

        # Global ctypes.windll.user32.EnumWindows must remain untouched so desktop_overlay.py works
        self.assertIsNone(ctypes.windll.user32.EnumWindows.argtypes)

        expected_apis = [
            (apis.kernel32, "GetSystemPowerStatus", wt.BOOL),
            (apis.ole32, "CoInitialize", ctypes.HRESULT),
            (apis.ole32, "CoCreateInstance", ctypes.HRESULT),
            (apis.advapi32, "OpenSCManagerW", wt.HANDLE),
            (apis.advapi32, "OpenServiceW", wt.HANDLE),
            (apis.advapi32, "QueryServiceStatusEx", wt.BOOL),
            (apis.advapi32, "CloseServiceHandle", wt.BOOL),
            (apis.ntdll, "NtQuerySystemInformation", ctypes.c_long),
            (apis.shell32, "SHQueryUserNotificationState", ctypes.HRESULT),
            (apis.user32, "GetForegroundWindow", wt.HWND),
            (apis.user32, "IsWindowVisible", wt.BOOL),
            (apis.user32, "IsIconic", wt.BOOL),
            (apis.user32, "GetClassNameW", ctypes.c_int),
            (apis.user32, "GetWindowRect", wt.BOOL),
            (apis.user32, "MonitorFromWindow", wt.HMONITOR),
            (apis.user32, "GetMonitorInfoW", wt.BOOL),
            (apis.user32, "GetKeyState", ctypes.c_short),
            (apis.user32, "EnumWindows", wt.BOOL),
            (apis.user32, "GetWindowTextW", ctypes.c_int),
            (apis.wininet, "InternetGetConnectedState", wt.BOOL),
            (apis.iphlpapi, "GetIfTable", wt.DWORD),
        ]
        if hasattr(apis.iphlpapi, "GetIfTable2"):
            expected_apis.append((apis.iphlpapi, "GetIfTable2", wt.DWORD))
        if hasattr(apis.iphlpapi, "FreeMibTable"):
            expected_apis.append((apis.iphlpapi, "FreeMibTable", None))

        for dll, fn_name, expected_restype in expected_apis:
            fn = getattr(dll, fn_name)
            self.assertIsNotNone(fn.argtypes, f"{fn_name}.argtypes must be explicitly set")
            self.assertEqual(fn.restype, expected_restype, f"{fn_name}.restype mismatch")

        # Clock tracker private kernel32 check
        k32 = clock_tracker._get_clock_kernel32()
        self.assertIsNotNone(k32)
        self.assertIsNot(k32, ctypes.windll.kernel32)
        for fn_name, expected_restype in [
            ("CreateToolhelp32Snapshot", wt.HANDLE),
            ("Process32FirstW", wt.BOOL),
            ("Process32NextW", wt.BOOL),
            ("CloseHandle", wt.BOOL),
        ]:
            fn = getattr(k32, fn_name)
            self.assertIsNotNone(fn.argtypes, f"clock_tracker {fn_name}.argtypes must be set")
            self.assertEqual(fn.restype, expected_restype, f"clock_tracker {fn_name}.restype mismatch")

        self.assertEqual(notch_extras._ENUM_WINDOWS_PROC._restype_, wt.BOOL)

    def test_system_power_status_unsigned_byte_255_and_laptop_values(self):
        sps = notch_extras._SYSTEM_POWER_STATUS()
        sps.BatteryFlag = 128
        sps.BatteryLifePercent = 255
        self.assertEqual(sps.BatteryFlag, 128)
        self.assertEqual(sps.BatteryLifePercent, 255)

        if os.name != "nt":
            return

        apis = notch_extras._get_win32_apis()
        assert apis is not None

        def _fake_desktop_power(ptr):
            st = ctypes.cast(ptr, ctypes.POINTER(notch_extras._SYSTEM_POWER_STATUS)).contents
            st.ACLineStatus = 1
            st.BatteryFlag = 128
            st.BatteryLifePercent = 255
            st.BatteryLifeTime = 0xFFFFFFFF
            return 1

        with patch.object(apis.kernel32, "GetSystemPowerStatus", side_effect=_fake_desktop_power):
            res = notch_extras.get_battery_status()
        self.assertEqual(
            res,
            {"present": False, "percent": 100, "charging": False, "ac_online": True, "secs_left": -1},
        )

        def _fake_laptop_power(ptr):
            st = ctypes.cast(ptr, ctypes.POINTER(notch_extras._SYSTEM_POWER_STATUS)).contents
            st.ACLineStatus = 0
            st.BatteryFlag = 1
            st.BatteryLifePercent = 82
            st.BatteryLifeTime = 5400
            return 1

        with patch.object(apis.kernel32, "GetSystemPowerStatus", side_effect=_fake_laptop_power):
            res2 = notch_extras.get_battery_status()
        self.assertEqual(
            res2,
            {"present": True, "percent": 82, "charging": False, "ac_online": False, "secs_left": 5400},
        )


class NetworkCounterTests(unittest.TestCase):
    def test_mib_if_row2_struct_offsets_x64(self):
        self.assertEqual(ctypes.sizeof(notch_extras._MIB_IF_ROW2), 1352)
        self.assertEqual(notch_extras._MIB_IF_ROW2.InOctets.offset, 1208)
        self.assertEqual(notch_extras._MIB_IF_ROW2.OutOctets.offset, 1280)
        self.assertEqual(notch_extras._MIB_IF_TABLE2.Table.offset, 8)

    @unittest.skipUnless(os.name == "nt", "Win32 GetIfTable2 test requires Windows")
    def test_get_net_bytes_total_64bit_filter_exclusion_and_free(self):
        apis = notch_extras._get_win32_apis()
        assert apis is not None

        def _build_table_buf(rows_spec):
            row_size = ctypes.sizeof(notch_extras._MIB_IF_ROW2)
            header = notch_extras._MIB_IF_TABLE2.Table.offset
            buf = ctypes.create_string_buffer(header + len(rows_spec) * row_size)
            ctypes.cast(buf, ctypes.POINTER(wt.ULONG))[0] = len(rows_spec)
            base = ctypes.addressof(buf) + header
            for idx, (if_type, oper, flags, rx, tx) in enumerate(rows_spec):
                r = notch_extras._MIB_IF_ROW2.from_address(base + idx * row_size)
                r.Type = if_type
                r.OperStatus = oper
                r.InterfaceAndOperStatusFlags = flags
                r.InOctets = rx
                r.OutOctets = tx
            return buf

        # 1) Loopback (ignored), 2) Hardware NIC (>4 GiB), 3) NDIS Filter duplicate (excluded), 4) VPN (excluded when HW up)
        buf = _build_table_buf([
            (24, 1, 0x01, 999_999, 888_888),
            (6, 1, 0x01, 5_000_000_000, 6_000_000_000),
            (6, 1, 0x02, 5_000_000_000, 6_000_000_000),
            (53, 1, 0x00, 1_000_000, 2_000_000),
        ])
        freed = []

        def _fake_get_if_table2(ptr_ref):
            ctypes.cast(ptr_ref, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(buf)
            return 0

        def _fake_free_mib_table(ptr):
            freed.append(ptr)

        with patch.object(apis.iphlpapi, "GetIfTable2", side_effect=_fake_get_if_table2), patch.object(
            apis.iphlpapi, "FreeMibTable", side_effect=_fake_free_mib_table
        ):
            rx, tx = notch_extras._get_net_bytes_total()

        self.assertEqual((rx, tx), (5_000_000_000, 6_000_000_000))
        self.assertEqual(len(freed), 1)

        # Fallback to non-filter virtual adapter when no HardwareInterface is up
        buf2 = _build_table_buf([
            (6, 2, 0x01, 100, 200),  # down hardware
            (53, 1, 0x00, 4_500_000_123, 2_500_000_456),  # active tunnel
        ])

        def _fake_get_if_table2_fallback(ptr_ref):
            ctypes.cast(ptr_ref, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(buf2)
            return 0

        with patch.object(apis.iphlpapi, "GetIfTable2", side_effect=_fake_get_if_table2_fallback), patch.object(
            apis.iphlpapi, "FreeMibTable", side_effect=_fake_free_mib_table
        ):
            rx2, tx2 = notch_extras._get_net_bytes_total()

        self.assertEqual((rx2, tx2), (4_500_000_123, 2_500_000_456))
        self.assertEqual(len(freed), 2)

    def test_network_tracker_negative_delta_resets_rates_to_zero(self):
        tracker = notch_extras.NetworkTracker()
        samples = iter([(1000, 500), (3000, 1500), (100, 50)])
        times = iter([100.0, 102.0, 104.0])

        with patch("services.notch_extras._is_internet_connected", return_value=True), patch(
            "services.notch_extras._get_net_bytes_total", side_effect=lambda: next(samples)
        ), patch("services.notch_extras.time.time", side_effect=lambda: next(times)):
            r1 = tracker.poll()
            self.assertEqual(r1["down_bps"], 0.0)
            r2 = tracker.poll()
            self.assertAlmostEqual(r2["down_bps"], 1000.0, places=3)
            self.assertAlmostEqual(tracker._up_bps, 500.0, places=3)
            r3 = tracker.poll()
            self.assertEqual(r3["down_bps"], 0.0)
            self.assertEqual(tracker._up_bps, 0.0)


class AsyncAudioOutputTests(unittest.TestCase):
    def setUp(self):
        notch_extras.invalidate_audio_output_cache()

    def tearDown(self):
        notch_extras.invalidate_audio_output_cache()

    def test_coalescing_ttl_cache_force_refresh_and_empty_non_caching(self):
        gate = threading.Event()
        sync_calls = 0
        sample_devices = [
            {"default": True, "id": "dev-1", "name": "Speakers"},
            {"default": False, "id": "dev-2", "name": "Headphones"},
        ]

        def _fake_sync():
            nonlocal sync_calls
            sync_calls += 1
            gate.wait(timeout=1.5)
            return [dict(d) for d in sample_devices]

        results = []
        done = threading.Event()
        res_lock = threading.Lock()

        def _make_cb(idx):
            def _cb(devs):
                with res_lock:
                    results.append((idx, devs))
                    if len(results) == 4:
                        done.set()
            return _cb

        with patch("services.notch_extras.list_audio_output_devices_sync", side_effect=_fake_sync):
            for i in range(4):
                notch_extras.list_audio_output_devices_async(_make_cb(i))
            time.sleep(0.05)
            gate.set()
            self.assertTrue(done.wait(timeout=2.0), "Coalesced callbacks did not complete")

        self.assertEqual(sync_calls, 1)
        self.assertEqual(len(results), 4)
        for _idx, devs in results:
            self.assertEqual(devs, sample_devices)

        cached = notch_extras.get_cached_audio_output_devices()
        self.assertEqual(cached, sample_devices)

        # Second call within TTL uses cache without calling sync
        hit_res = []
        with patch("services.notch_extras.list_audio_output_devices_sync", side_effect=AssertionError("Should hit cache")):
            notch_extras.list_audio_output_devices_async(lambda d: hit_res.append(d))
        self.assertEqual(hit_res, [sample_devices])

        # force_refresh=True bypasses cache
        refreshed = threading.Event()
        with patch("services.notch_extras.list_audio_output_devices_sync", return_value=[{"default": True, "id": "dev-3", "name": "DAC"}]):
            notch_extras.list_audio_output_devices_async(lambda d: refreshed.set(), force_refresh=True)
            self.assertTrue(refreshed.wait(timeout=2.0))
        self.assertEqual(notch_extras.get_cached_audio_output_devices()[0]["id"], "dev-3")

        # Empty result must NOT populate cache
        notch_extras.invalidate_audio_output_cache()
        self.assertIsNone(notch_extras.get_cached_audio_output_devices())
        empty_done = threading.Event()
        with patch("services.notch_extras.list_audio_output_devices_sync", return_value=[]):
            notch_extras.list_audio_output_devices_async(lambda d: empty_done.set())
            self.assertTrue(empty_done.wait(timeout=2.0))
        self.assertIsNone(notch_extras.get_cached_audio_output_devices())

    def test_callback_exception_resilience(self):
        gate = threading.Event()
        second_res = []
        done = threading.Event()

        def _fake_sync():
            gate.wait(timeout=1.0)
            return [{"default": True, "id": "dev-1", "name": "Speakers"}]

        def _bad_cb(_devs):
            raise RuntimeError("boom in UI callback")

        def _good_cb(devs):
            second_res.append(devs)
            done.set()

        with patch("services.notch_extras.list_audio_output_devices_sync", side_effect=_fake_sync):
            notch_extras.list_audio_output_devices_async(_bad_cb)
            notch_extras.list_audio_output_devices_async(_good_cb)
            gate.set()
            self.assertTrue(done.wait(timeout=2.0))
        self.assertEqual(len(second_res), 1)
        self.assertFalse(notch_extras._audio_fetching)

    @unittest.skipUnless(os.name == "nt", "set_default_audio_output_sync requires os.name == 'nt'")
    def test_set_default_audio_output_updates_cache(self):
        done = threading.Event()
        initial = [
            {"default": True, "id": "dev-1", "name": "Speakers"},
            {"default": False, "id": "dev-2", "name": "Headphones"},
        ]
        with patch("services.notch_extras.list_audio_output_devices_sync", return_value=initial):
            notch_extras.list_audio_output_devices_async(lambda _d: done.set())
            self.assertTrue(done.wait(timeout=2.0))

        class _FakeProc:
            returncode = 0

        with patch("services.notch_extras.subprocess.run", return_value=_FakeProc()):
            ok = notch_extras.set_default_audio_output_sync("dev-2")

        self.assertTrue(ok)
        cached = notch_extras.get_cached_audio_output_devices()
        self.assertIsNotNone(cached)
        assert cached is not None
        self.assertFalse(cached[0]["default"])
        self.assertTrue(cached[1]["default"])


class ClockTrackerTests(unittest.TestCase):
    def test_ps_clock_script_guards_uiautomation_and_encoded_matches(self):
        self.assertIn("if ($timeProcAlive)", clock_tracker._PS_CLOCK_SCRIPT)
        decoded = base64.b64decode(clock_tracker._ENCODED_CLOCK_PS).decode("utf-16le")
        self.assertEqual(decoded, clock_tracker._PS_CLOCK_SCRIPT)

    @unittest.skipUnless(os.name == "nt", "Win32 Toolhelp snapshot test requires Windows")
    def test_is_time_exe_running_detects_time_exe_and_closes_handle(self):
        # Sanity call against live Windows host
        self.assertIsInstance(clock_tracker._is_time_exe_running(), bool)

        k32 = clock_tracker._get_clock_kernel32()
        closed = []

        def _fake_first(snap, pe_ptr):
            pe = ctypes.cast(pe_ptr, ctypes.POINTER(clock_tracker._PROCESSENTRY32W)).contents
            pe.szExeFile = "explorer.exe"
            return 1

        def _fake_next(snap, pe_ptr):
            pe = ctypes.cast(pe_ptr, ctypes.POINTER(clock_tracker._PROCESSENTRY32W)).contents
            pe.szExeFile = "Time.exe"
            return 1

        with patch.object(k32, "CreateToolhelp32Snapshot", return_value=12345), patch.object(
            k32, "Process32FirstW", side_effect=_fake_first
        ), patch.object(k32, "Process32NextW", side_effect=_fake_next), patch.object(
            k32, "CloseHandle", side_effect=lambda h: closed.append(h) or 1
        ):
            self.assertTrue(clock_tracker._is_time_exe_running())
        self.assertEqual(closed, [12345])

    def test_adaptive_idle_backoff_and_immediate_wake(self):
        tracker = clock_tracker.WindowsClockTracker()
        now_box = [1000.0]
        proc_alive_box = [False]
        ps_calls = []

        def _fake_time():
            return now_box[0]

        def _fake_ps():
            ps_calls.append(now_box[0])
            return {
                "active": False,
                "mode": "",
                "due_ts": 0.0,
                "seconds": 0.0,
                "win": False,
                "alive": proc_alive_box[0],
                "ts": now_box[0],
            }

        with patch("services.clock_tracker.time.time", side_effect=_fake_time), patch(
            "services.clock_tracker._is_time_exe_running", side_effect=lambda: proc_alive_box[0]
        ), patch("services.clock_tracker.query_windows_clock_sync", side_effect=_fake_ps):
            # 1. Initial startup poll runs immediately
            tracker.trigger_poll_async()
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(len(ps_calls), 1)
            self.assertEqual(tracker._idle_backoff_sec, 15.0)

            # 2. During next 10s while idle & Time.exe absent, PS must NOT run
            for dt in (2.1, 4.2, 6.3, 10.0):
                now_box[0] = 1000.0 + dt
                tracker.trigger_poll_async()
                self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(len(ps_calls), 1)

            # 3. Past 15s backoff, PS runs once and backs off to 30s
            now_box[0] = 1015.5
            tracker.trigger_poll_async()
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(len(ps_calls), 2)
            self.assertEqual(tracker._idle_backoff_sec, 30.0)

            # 4. At +20s (<30s backoff), PS does NOT run
            now_box[0] = 1035.5
            tracker.trigger_poll_async()
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(len(ps_calls), 2)

            # 5. Time.exe appears (False -> True) -> immediate wake!
            proc_alive_box[0] = True
            now_box[0] = 1037.6
            tracker.trigger_poll_async()
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(len(ps_calls), 3)
            self.assertEqual(tracker._idle_backoff_sec, 15.0)

            # 6. force=True runs immediately even within 1.8s gate
            now_box[0] = 1037.7
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(len(ps_calls), 4)

    def test_local_quick_timer_expiry_metadata_and_backwards_compat(self):
        tracker = clock_tracker.WindowsClockTracker()
        now_box = [2000.0]

        with patch("services.clock_tracker.time.time", side_effect=lambda: now_box[0]):
            tracker.start_quick_timer(60, "Pomodoro")
            self.assertTrue(tracker.has_quick_timer())
            self.assertTrue(tracker.is_local_timer)
            self.assertEqual(tracker.timer_source, "local")
            self.assertEqual(tracker.active_label, "Pomodoro")

            now_box[0] = 2015.0
            state = tracker.current_state()
            self.assertEqual(len(state), 5)
            active, mode, fmt, sec, frac = state
            self.assertTrue(active)
            self.assertEqual(mode, "timer")
            self.assertEqual(fmt, "00:45")
            self.assertAlmostEqual(sec, 45.0)
            self.assertAlmostEqual(frac, 0.75)

            # Expire local quick timer -> cleans up label & triggers finished event once
            now_box[0] = 2060.5
            self.assertEqual(tracker.current_state(), (False, "", "", 0.0, 0.0))
            self.assertEqual(tracker.pop_finished_timer_label(), "Pomodoro")
            self.assertEqual(tracker.pop_finished_timer_label(), "")
            self.assertEqual(tracker._local_timer_label, "")
            self.assertFalse(tracker.is_local_timer)
            self.assertEqual(tracker.timer_source, "")

            # Backwards-compatible stop_quick_timer
            tracker.start_quick_timer(30, "Tea")
            self.assertTrue(tracker.has_quick_timer())
            tracker.stop_quick_timer()
            self.assertFalse(tracker.has_quick_timer())

    def test_stop_active_timer_suppresses_windows_clock_until_new_or_restarted(self):
        tracker = clock_tracker.WindowsClockTracker()
        now_box = [3000.0]
        ps_payload = {
            "active": True,
            "mode": "timer",
            "due_ts": 3120.0,
            "seconds": 0.0,
            "win": True,
            "alive": True,
            "ts": 3000.0,
        }

        with patch("services.clock_tracker.time.time", side_effect=lambda: now_box[0]), patch(
            "services.clock_tracker._is_time_exe_running", return_value=True
        ), patch("services.clock_tracker.query_windows_clock_sync", side_effect=lambda: dict(ps_payload)):
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertFalse(tracker.is_local_timer)
            self.assertEqual(tracker.timer_source, "windows_clock")
            self.assertEqual(tracker.active_label, "Timer")
            self.assertTrue(tracker.current_state()[0])

            # Stop active Windows Clock timer -> suppressed non-destructively
            self.assertTrue(tracker.stop_active_timer())
            self.assertFalse(tracker.current_state()[0])
            self.assertEqual(tracker.timer_source, "")

            # Same Windows Clock timer due_ts remains suppressed on next poll
            now_box[0] = 3002.0
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertFalse(tracker.current_state()[0])

            # New Windows Clock timer (due_ts shifted > 2s) unsuppresses!
            ps_payload["due_ts"] = 3300.0
            now_box[0] = 3004.0
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertTrue(tracker.current_state()[0])
            self.assertEqual(tracker.timer_source, "windows_clock")

            # Stopwatch suppression & restart cycle
            ps_payload.update({"active": True, "mode": "stopwatch", "due_ts": 0.0, "seconds": 12.0, "ts": 3006.0})
            now_box[0] = 3006.0
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertEqual(tracker.active_label, "Stopwatch")
            self.assertTrue(tracker.stop_active_timer())
            self.assertFalse(tracker.current_state()[0])

            # Still running in Clock -> stays suppressed
            now_box[0] = 3008.0
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertFalse(tracker.current_state()[0])

            # Clock stopwatch stopped/paused (win=True, active=False) -> clears suppression
            ps_payload.update({"active": False, "mode": "", "win": True})
            now_box[0] = 3010.0
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))

            # Restarted stopwatch shows again
            ps_payload.update({"active": True, "mode": "stopwatch", "seconds": 1.0, "ts": 3012.0})
            now_box[0] = 3012.0
            tracker.trigger_poll_async(force=True)
            self.assertTrue(_wait_until(lambda: not tracker._polling))
            self.assertTrue(tracker.current_state()[0])


class ModelPersistenceAndHotReloadTests(unittest.TestCase):
    def setUp(self):
        self._orig_base = config.BASE_DIR
        self._orig_models = (config.LLM_MODEL, config.LLM_FAST_MODEL, config.LLM_DEEP_MODEL)
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self):
        config.BASE_DIR = self._orig_base
        config.LLM_MODEL, config.LLM_FAST_MODEL, config.LLM_DEEP_MODEL = self._orig_models
        self._tmp.cleanup()

    def test_set_active_model_writes_cache_without_touching_env(self):
        env_path = self.tmp_dir / ".env"
        env_bytes = b"LLM_MODEL=gemini-3.5-flash-lite\nLLM_FAST_MODEL=gemini-3.5-flash-lite\n"
        env_path.write_bytes(env_bytes)
        old_mtime = env_path.stat().st_mtime

        with patch.object(config, "BASE_DIR", self.tmp_dir):
            resolved = gemini.set_active_model("gemma26b")

        self.assertEqual(resolved, "gemma-4-26b-a4b-it")
        self.assertEqual(gemini.get_active_model(), "gemma-4-26b-a4b-it")
        self.assertEqual(config.LLM_MODEL, "gemma-4-26b-a4b-it")
        self.assertEqual(config.LLM_FAST_MODEL, "gemma-4-26b-a4b-it")
        self.assertEqual(config.LLM_DEEP_MODEL, "gemma-4-26b-a4b-it")

        # .env MUST remain untouched (exact bytes and mtime)
        self.assertEqual(env_path.read_bytes(), env_bytes)
        self.assertEqual(env_path.stat().st_mtime, old_mtime)

        state_file = self.tmp_dir / ".cache" / "active_model.json"
        self.assertTrue(state_file.exists())
        data = json.loads(state_file.read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "gemma-4-26b-a4b-it")
        self.assertIn("env_model", data)

    def test_load_persisted_model_restores_and_yields_to_manual_env_edit(self):
        cache_dir = self.tmp_dir / ".cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        state_file = cache_dir / "active_model.json"
        state_file.write_text(
            json.dumps({"model": "gemini-3.8-flash", "env_model": gemini._INITIAL_ENV_MODEL}),
            encoding="utf-8",
        )

        with patch.object(config, "BASE_DIR", self.tmp_dir):
            restored = gemini.load_persisted_model()
        self.assertEqual(restored, "gemini-3.8-flash")
        self.assertEqual(config.LLM_MODEL, "gemini-3.8-flash")

        # Simulate manual .env edit (cached env_model differs from _INITIAL_ENV_MODEL)
        state_file.write_text(
            json.dumps({"model": "gemini-3.8-flash", "env_model": "old-env-model"}),
            encoding="utf-8",
        )
        config.LLM_MODEL = "manual-env-model"
        config.LLM_FAST_MODEL = "manual-env-model"
        config.LLM_DEEP_MODEL = "manual-env-model"
        with patch.object(config, "BASE_DIR", self.tmp_dir), patch.object(
            gemini, "_INITIAL_ENV_MODEL", "manual-env-model"
        ):
            result = gemini.load_persisted_model()
        self.assertEqual(result, "manual-env-model")
        self.assertEqual(config.LLM_MODEL, "manual-env-model")

    def test_main_snapshot_source_mtimes_ignores_cache_json(self):
        py_file = self.tmp_dir / "sample_mod.py"
        py_file.write_text("x = 1\n", encoding="utf-8")
        env_file = self.tmp_dir / ".env"
        env_file.write_text("LLM_MODEL=gemini-3.5-flash-lite\n", encoding="utf-8")
        cache_file = self.tmp_dir / ".cache" / "active_model.json"
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text('{"model": "gemma-4-26b-a4b-it"}\n', encoding="utf-8")

        with patch.object(config, "BASE_DIR", self.tmp_dir):
            snap = main._snapshot_source_mtimes()

        self.assertIn(str(py_file), snap)
        self.assertIn(str(env_file), snap)
        self.assertNotIn(str(cache_file), snap)

    def test_gemini_db_import_and_local_system_prompt_recall(self):
        from database.repository import DatabaseRepository

        self.assertTrue(hasattr(gemini, "db"), "brain.gemini must import db")
        repo = DatabaseRepository(self.tmp_dir / "gemini_db_test.db")
        repo.init()
        repo.add_knowledge_note(
            title="Casual Reading: Quantum Computing",
            content="Logical qubits improved error suppression.",
            tags="casual-reading",
            user_id=1,
        )
        with patch.object(gemini, "db", repo), patch(
            "tools.knowledge.quick_knowledge_context", return_value=""
        ):
            prompt = gemini._local_system_prompt("hello", user_id=1)
        self.assertIn("Quantum Computing", prompt)
        self.assertIn("Logical qubits improved error suppression.", prompt)

    def test_weather_and_lyrics_trackers_deduplicate_concurrent_requests(self):
        started = threading.Event()
        release = threading.Event()
        calls = [0]

        def _slow_weather(_self):
            calls[0] += 1
            started.set()
            release.wait(timeout=1.0)
            with _self._lock:
                _self._fetching = False

        with patch.object(notch_extras.WeatherTracker, "_worker", _slow_weather):
            wt_tracker = notch_extras.WeatherTracker("Dhaka")
            self.assertTrue(started.wait(timeout=1.0))
            for _ in range(5):
                wt_tracker.trigger_refresh_async()
            release.set()
            _wait_until(lambda: not wt_tracker._fetching)
        self.assertEqual(calls[0], 1)

        l_started = threading.Event()
        l_release = threading.Event()
        l_calls = [0]

        def _slow_lyrics(self_l, key, _art, _title, _dur=0.0):
            l_calls[0] += 1
            l_started.set()
            l_release.wait(timeout=1.0)
            with self_l._lock:
                self_l._cache[key] = {"status": "none", "synced": [], "plain": []}
                if self_l._fetching_key == key:
                    self_l._fetching_key = ""

        st = notch_extras.SyncedLyricsTracker()
        with patch.object(notch_extras.SyncedLyricsTracker, "_fetch_worker", _slow_lyrics):
            st.request_track("Daft Punk", "One More Time")
            self.assertTrue(l_started.wait(timeout=1.0))
            for _ in range(5):
                st.request_track("Daft Punk", "One More Time")
            l_release.set()
            _wait_until(lambda: not st._fetching_key)
        self.assertEqual(l_calls[0], 1)


if __name__ == "__main__":
    unittest.main()
