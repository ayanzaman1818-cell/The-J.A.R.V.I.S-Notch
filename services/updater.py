"""Silent background auto-updater for The J.A.R.V.I.S Notch (Python source + prebuilt Rust binary).

Safely skips developer working trees with uncommitted local edits, and automatically
pulls new commits + prebuilt `jarvis-notch.exe` GitHub Releases on user installs,
relying on main.py's Python hot-reload and notch_api.py's lock-free Rust binary
hot-reload watchdog for seamless zero-downtime updates.
"""

from __future__ import annotations

import io
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import config

log = logging.getLogger("jarvis.updater")

REPO_OWNER = "ayanzaman1818-cell"
REPO_NAME = "The-J.A.R.V.I.S-Notch"
_UA = "JARVIS-Notch-Updater/2.1"
_LATEST_RELEASE_WEB = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/latest"
_COMMIT_API = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/commits/main"
_ZIP_URL = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/archive/refs/heads/main.zip"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_STARTED = False


def _http_json(url: str, timeout: float = 12.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def _http_download(url: str, dest: Path, timeout: float = 45.0) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if len(data) < 100_000:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        os.replace(tmp, dest)
        return True
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        return False


def _is_dirty_dev_repo(root: Path) -> bool:
    """Return True if this folder is a git repo with uncommitted tracked changes (developer machine)."""
    if not (root / ".git").exists():
        return False
    try:
        res = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=_NO_WINDOW,
        )
        return bool((res.stdout or "").strip())
    except Exception:
        return False


def _sync_requirements(root: Path) -> None:
    req = root / "requirements-notch.txt"
    if not req.is_file():
        return
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", str(req), "--quiet"],
            capture_output=True,
            timeout=90,
            creationflags=_NO_WINDOW,
        )
    except Exception:
        log.debug("Auto-updater pip sync failed", exc_info=True)


def _latest_release_tag(timeout: float = 10.0) -> str:
    """Resolve the newest GitHub Release tag via /releases/latest redirect (zero REST API rate limits!)."""
    try:
        req = urllib.request.Request(_LATEST_RELEASE_WEB, headers={"User-Agent": _UA}, method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = str(resp.geturl() or "")
        if "/releases/tag/" in final_url:
            return final_url.rsplit("/releases/tag/", 1)[-1].strip().strip("/")
    except Exception:
        pass
    return ""


def _update_rust_binary(root: Path) -> bool:
    """Download newer prebuilt jarvis-notch.exe from GitHub Releases if available."""
    if os.name != "nt":
        return False
    cache_dir = root / ".cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    tag_file = cache_dir / "installed_release.txt"
    cur_tag = tag_file.read_text(encoding="utf-8", errors="ignore").strip() if tag_file.is_file() else ""

    latest_tag = _latest_release_tag(timeout=10.0)
    if not latest_tag or latest_tag == cur_tag:
        return False

    exe_url = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/download/{latest_tag}/jarvis-notch.exe"
    target = root / "native" / "target" / "release" / "jarvis-notch.exe"
    log.info("Auto-updater: downloading jarvis-notch.exe (%s)...", latest_tag)
    if _http_download(exe_url, target, timeout=45.0):
        tag_file.write_text(latest_tag, encoding="utf-8")
        log.info("Auto-updater: updated jarvis-notch.exe to %s (hot-reloading Notch!)", latest_tag)
        return True
    return False


_LAST_ZIP_CHECK = 0.0


def _update_python_source(root: Path) -> bool:
    """Pull latest Python/UI updates from origin/main (git pull or ZIP archive for non-git installs)."""
    global _LAST_ZIP_CHECK
    req_file = root / "requirements-notch.txt"
    req_before = req_file.read_bytes() if req_file.is_file() else b""

    if (root / ".git").exists():
        try:
            # Lightweight zero-API-limit ref check before fetching objects
            ls_out = subprocess.check_output(
                ["git", "-C", str(root), "ls-remote", "origin", "refs/heads/main"],
                text=True,
                timeout=10,
                creationflags=_NO_WINDOW,
            ).strip()
            remote_sha = ls_out.split()[0] if ls_out else ""
            local_sha = subprocess.check_output(
                ["git", "-C", str(root), "rev-parse", "HEAD"],
                text=True,
                timeout=6,
                creationflags=_NO_WINDOW,
            ).strip()
            if not remote_sha or local_sha == remote_sha:
                return False
            res = subprocess.run(
                ["git", "-C", str(root), "pull", "--ff-only", "--quiet", "origin", "main"],
                capture_output=True,
                timeout=25,
                creationflags=_NO_WINDOW,
            )
            if res.returncode != 0:
                return False
            log.info("Auto-updater: pulled new commits (%s -> %s)", local_sha[:7], remote_sha[:7])
        except Exception:
            return False
    else:
        # ZIP-installed user (no Git): throttle REST API check to every 10 min to avoid 60/hr IP limit
        now = time.monotonic()
        if _LAST_ZIP_CHECK > 0 and (now - _LAST_ZIP_CHECK) < 600.0:
            return False
        _LAST_ZIP_CHECK = now
        cache_dir = root / ".cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        sha_file = cache_dir / "installed_commit.txt"
        cur_sha = sha_file.read_text(encoding="utf-8", errors="ignore").strip() if sha_file.is_file() else ""
        try:
            info = _http_json(_COMMIT_API, timeout=10.0)
            latest_sha = str(info.get("sha") or "").strip()
            if not latest_sha or latest_sha == cur_sha:
                return False
            req = urllib.request.Request(_ZIP_URL, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=45.0) as resp:
                zbytes = resp.read()
            skip_top = {".env", ".venv", "venv", ".cache", "backups", "jarvis.db", "jarvis.log"}
            with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                for member in zf.infolist():
                    if member.is_dir():
                        continue
                    parts = Path(member.filename).parts
                    if len(parts) < 2:
                        continue
                    rel_parts = parts[1:]
                    if rel_parts[0] in skip_top:
                        continue
                    dest = root.joinpath(*rel_parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(member) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
            sha_file.write_text(latest_sha, encoding="utf-8")
            log.info("Auto-updater: updated archive files to %s", latest_sha[:7])
        except Exception:
            return False

    req_after = req_file.read_bytes() if req_file.is_file() else b""
    if req_after != req_before:
        _sync_requirements(root)
    return True


_RELEASES_API = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/releases?per_page=5"
_UPDATE_INFO_CACHE: dict[str, Any] = {}
_UPDATE_INFO_TS = 0.0


def _parse_ver_tuple(tag: str) -> tuple[int, ...]:
    nums = [int(x) for x in str(tag or "").lstrip("vV").split(".") if x.isdigit()]
    return tuple(nums) if nums else (0,)


def _local_git_sha(root: Path) -> str:
    if not (root / ".git").exists():
        return ""
    try:
        return subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            text=True,
            timeout=5,
            creationflags=_NO_WINDOW,
        ).strip()
    except Exception:
        return ""


def get_update_status(*, force_refresh: bool = False, root: Path | None = None) -> dict[str, Any]:
    """Return installed version, latest GitHub release metadata, changelog & recent releases (cached 5m)."""
    global _UPDATE_INFO_CACHE, _UPDATE_INFO_TS
    base = root or config.BASE_DIR
    tag_file = base / ".cache" / "installed_release.txt"
    cur_ver = tag_file.read_text(encoding="utf-8", errors="ignore").strip() if tag_file.is_file() else ""
    if not cur_ver:
        cur_ver = "v2.4.1"

    is_git = (base / ".git").exists()
    is_dirty = _is_dirty_dev_repo(base) if is_git else False
    cur_sha = _local_git_sha(base) if is_git else ""

    now = time.time()
    cached_remote = _UPDATE_INFO_CACHE if (not force_refresh and _UPDATE_INFO_CACHE and (now - _UPDATE_INFO_TS) < 300.0) else None

    if cached_remote is None:
        remote: dict[str, Any] = {
            "latest_version": "",
            "release_name": "",
            "release_notes": "",
            "release_url": _LATEST_RELEASE_WEB,
            "published_at": "",
            "has_windows_binary": False,
            "binary_size_kb": 0,
            "recent_releases": [],
            "error": "",
        }
        try:
            rels = _http_json(_RELEASES_API, timeout=10.0)
            if isinstance(rels, list) and rels:
                top = rels[0]
                remote["latest_version"] = str(top.get("tag_name") or "").strip()
                remote["release_name"] = str(top.get("name") or remote["latest_version"]).strip()
                remote["release_notes"] = str(top.get("body") or "").strip()[:2400]
                remote["release_url"] = str(top.get("html_url") or _LATEST_RELEASE_WEB).strip()
                remote["published_at"] = str(top.get("published_at") or "").strip()
                for asset in top.get("assets") or []:
                    if str(asset.get("name") or "").lower() == "jarvis-notch.exe":
                        remote["has_windows_binary"] = True
                        remote["binary_size_kb"] = int(round(int(asset.get("size") or 0) / 1024))
                        break
                recent = []
                for item in rels[:4]:
                    recent.append(
                        {
                            "tag": str(item.get("tag_name") or "").strip(),
                            "name": str(item.get("name") or item.get("tag_name") or "").strip(),
                            "published_at": str(item.get("published_at") or "")[:10],
                            "url": str(item.get("html_url") or _LATEST_RELEASE_WEB).strip(),
                        }
                    )
                remote["recent_releases"] = recent
        except Exception as exc:
            # Fallback to zero-rate-limit redirect tag lookup
            tag = _latest_release_tag(timeout=8.0)
            if tag:
                remote["latest_version"] = tag
                remote["release_name"] = f"The J.A.R.V.I.S Notch {tag}"
                remote["release_url"] = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/tag/{tag}"
            else:
                remote["error"] = str(exc)[:140]
        _UPDATE_INFO_CACHE = remote
        _UPDATE_INFO_TS = now
        cached_remote = remote

    latest = str(cached_remote.get("latest_version") or cur_ver)
    update_available = bool(latest and _parse_ver_tuple(latest) > _parse_ver_tuple(cur_ver))

    return {
        "current_version": cur_ver,
        "latest_version": latest,
        "update_available": update_available,
        "is_dev_dirty": is_dirty,
        "install_mode": "git" if is_git else "standalone",
        "current_commit": cur_sha,
        "auto_update_enabled": bool(getattr(config, "AUTO_UPDATE_ENABLED", True)),
        "release_name": cached_remote.get("release_name") or f"The J.A.R.V.I.S Notch {latest}",
        "release_notes": cached_remote.get("release_notes") or "",
        "release_url": cached_remote.get("release_url") or _LATEST_RELEASE_WEB,
        "published_at": str(cached_remote.get("published_at") or "")[:10],
        "has_windows_binary": bool(cached_remote.get("has_windows_binary", False)),
        "binary_size_kb": int(cached_remote.get("binary_size_kb") or 0),
        "recent_releases": list(cached_remote.get("recent_releases") or []),
        "error": cached_remote.get("error") or "",
        "checked_at": int(_UPDATE_INFO_TS or now),
    }


def check_and_apply_updates_once(root: Path | None = None, *, force: bool = False) -> dict[str, bool]:
    """Run one safe auto-update cycle. Skips automatically on dirty developer git repos."""
    base = root or config.BASE_DIR
    if not force and not getattr(config, "AUTO_UPDATE_ENABLED", True):
        return {"skipped": True, "binary": False, "source": False}
    if _is_dirty_dev_repo(base):
        log.debug("Auto-updater: dirty local git working tree detected (dev mode) — skipping auto-update.")
        return {"skipped": True, "binary": False, "source": False}

    bin_updated = _update_rust_binary(base)
    src_updated = _update_python_source(base)
    return {"skipped": False, "binary": bin_updated, "source": src_updated}


def start_auto_updater(*, initial_delay_sec: float = 2.0, interval_sec: float = 45.0) -> None:
    """Start the near-instant silent background auto-updater (respecting user interval preference)."""
    global _STARTED
    if _STARTED:
        return
    _STARTED = True

    def _loop() -> None:
        time.sleep(initial_delay_sec)
        while True:
            sleep_sec = interval_sec
            try:
                from services.notch_pro import load_notch_preferences

                pref_iv = int(load_notch_preferences().get("update_interval_sec", interval_sec))
                if pref_iv <= 0:
                    time.sleep(30.0)
                    continue
                sleep_sec = max(15.0, float(pref_iv))
            except Exception:
                pass
            try:
                if getattr(config, "AUTO_UPDATE_ENABLED", True):
                    check_and_apply_updates_once()
            except Exception:
                log.debug("Auto-updater cycle error", exc_info=True)
            time.sleep(sleep_sec)

    threading.Thread(target=_loop, name="jarvis-auto-updater", daemon=True).start()
