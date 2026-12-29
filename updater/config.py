# updater/config.py
# -*- coding: utf-8 -*-
"""Shared configuration, hashing, safe extraction, and version helpers for StockLam LAN Auto-Updater."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import socket
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from dotenv import dotenv_values

DEFAULT_UPDATE_TOKEN = "StockLam-Inventaire-Mobile-2026"
DEFAULT_ASSEMBLY_DIR = r"E:\StockLam\StockLam"
DEFAULT_CLIENT_IPS = ("192.168.2.2", "192.168.2.3")
MIN_FREE_DISK_BYTES = 750 * 1024 * 1024  # 750 MB safety floor


def _get_external_root() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(".")


def _external_path(filename: str) -> str:
    return os.path.join(_get_external_root(), filename)


def _as_bool(val: Any, default: bool = False) -> bool:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("1", "true", "yes", "y", "on")


def get_env_config() -> Dict[str, str]:
    """Read .env values overlaid with process environment variables."""
    env_file = _external_path(".env")
    merged: Dict[str, str] = {}
    if os.path.isfile(env_file):
        for k, v in (dotenv_values(env_file) or {}).items():
            if k and v is not None:
                merged[str(k)] = str(v)
    for k in (
        "DB_HOST",
        "INVENTORY_MOBILE_API_PORT",
        "INVENTORY_MOBILE_DISCOVERY_PORT",
        "STOCKLAM_API_TOKEN",
        "UPDATE_API_TOKEN",
        "UPDATE_SERVER_URL",
        "UPDATE_STORAGE_DIR",
        "UPDATE_SOURCE_DIR",
        "UPDATE_CLIENT_IPS",
        "IS_UPDATE_SERVER",
        "AUTO_UPDATE_ENABLED",
        "POS_TERMINAL_CODE",
        "POS_TERMINAL_NAME",
    ):
        env_v = os.environ.get(k)
        if env_v is not None and str(env_v).strip() != "":
            merged[k] = str(env_v).strip()
    return merged


def get_update_token() -> str:
    cfg = get_env_config()
    tok = (cfg.get("UPDATE_API_TOKEN") or cfg.get("STOCKLAM_API_TOKEN") or "").strip()
    return tok or DEFAULT_UPDATE_TOKEN


def _is_loopback_host(host: str) -> bool:
    return str(host or "").strip().lower() in ("127.0.0.1", "localhost", "::1")


def is_update_server() -> bool:
    cfg = get_env_config()
    raw = (cfg.get("IS_UPDATE_SERVER") or "").strip()
    if raw != "":
        return _as_bool(raw, default=False)
    # Zero-config fallback: local DB host acts as update server, remote IP acts as client.
    db_host = (cfg.get("DB_HOST") or "").strip()
    return _is_loopback_host(db_host) if db_host else False


def is_auto_update_enabled() -> bool:
    cfg = get_env_config()
    raw = (cfg.get("AUTO_UPDATE_ENABLED") or "").strip()
    if raw != "":
        return _as_bool(raw, default=True)
    return not is_update_server()


def get_update_storage_dir() -> Path:
    cfg = get_env_config()
    raw = (cfg.get("UPDATE_STORAGE_DIR") or "updates").strip()
    p = Path(raw)
    if p.is_absolute():
        return p
    return Path(_get_external_root()) / p


def get_update_source_dir(exe_stem: str = "StockLam") -> Path:
    """
    Returns the default assembly/build directory containing `<ExeName>.exe` and `_internal/`.
    Priority:
      1) UPDATE_SOURCE_DIR in .env / environment
      2) E:\\StockLam\\StockLam (configured production assembly directory) if present
      3) <project_root>\\dist\\<exe_stem>
    """
    cfg = get_env_config()
    raw = (cfg.get("UPDATE_SOURCE_DIR") or "").strip()
    if raw:
        return Path(raw)
    default_asm = Path(DEFAULT_ASSEMBLY_DIR)
    if default_asm.is_dir():
        return default_asm
    return Path(_get_external_root()) / "dist" / exe_stem


def get_update_client_ips() -> list[str]:
    """
    Returns configured LAN client IPs for direct UDP unicast push (crucial on dual-NIC servers
    where global 255.255.255.255 broadcasts only exit the default Wi-Fi route).
    """
    cfg = get_env_config()
    raw = (cfg.get("UPDATE_CLIENT_IPS") or "").strip()
    source_items = [p.strip() for p in re.split(r"[,;\s]+", raw) if p.strip()] if raw else list(DEFAULT_CLIENT_IPS)
    out: list[str] = []
    for ip in source_items:
        if ip.lower() in ("127.0.0.1", "localhost", "::1"):
            continue
        if ip not in out:
            out.append(ip)
    return out


def get_update_target_ips(db: Any = None) -> list[str]:
    """Merges configured UPDATE_CLIENT_IPS with any previously seen Client_Terminals IPs."""
    targets = list(get_update_client_ips())
    if db is not None:
        try:
            from database.update_manager import list_terminals
            for t in list_terminals(db) or []:
                ip = str(t.get("IP_Address") or "").strip()
                if ip and ip not in ("127.0.0.1", "localhost", "::1") and ip not in targets:
                    targets.append(ip)
        except Exception:
            pass
    return targets


def get_update_server_url() -> str:
    cfg = get_env_config()
    explicit = (cfg.get("UPDATE_SERVER_URL") or "").strip().rstrip("/")
    if explicit:
        return explicit
    db_host = (cfg.get("DB_HOST") or "").strip()
    if not db_host or _is_loopback_host(db_host):
        return ""
    api_port = (cfg.get("INVENTORY_MOBILE_API_PORT") or "8787").strip()
    return f"http://{db_host}:{api_port}"


def get_terminal_identity() -> Tuple[str, str]:
    cfg = get_env_config()
    host = socket.gethostname() or "StockLam-PC"
    code = (cfg.get("POS_TERMINAL_CODE") or host).strip()
    name = (cfg.get("POS_TERMINAL_NAME") or code).strip()
    return code, name


def get_runtime_data_dir() -> Path:
    if os.name == "nt":
        base = os.getenv("LOCALAPPDATA") or os.path.expanduser("~")
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    d = Path(base) / "StockLam"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_stage_dir() -> Path:
    d = get_runtime_data_dir() / "update_stage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_updater_dir() -> Path:
    d = get_runtime_data_dir() / "updater"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_ok_flag_path() -> Path:
    return get_runtime_data_dir() / "update_ok.flag"


def get_failed_flag_path() -> Path:
    return get_runtime_data_dir() / "update_failed.flag"


def get_update_log_path() -> Path:
    return get_runtime_data_dir() / "update.log"


def parse_version_tuple(version_str: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(version_str or "0"))]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def is_newer_release(
    current_version: str,
    current_build: int,
    remote_version: str,
    remote_build: int,
) -> bool:
    cur_t = parse_version_tuple(current_version)
    rem_t = parse_version_tuple(remote_version)
    if rem_t != cur_t:
        return rem_t > cur_t
    return int(remote_build or 0) > int(current_build or 0)


def compute_sha256(file_path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def check_free_disk_space(target_dir: str | Path, required_bytes: int) -> Tuple[bool, int]:
    probe = Path(target_dir)
    probe.mkdir(parents=True, exist_ok=True)
    free = int(shutil.disk_usage(str(probe)).free)
    return free >= int(required_bytes), free


def _is_allowed_archive_member(member_name: str, exe_filename: str) -> bool:
    """Strict allowlist: ONLY `<exe_filename>` and `_internal/...` are permitted."""
    raw_norm = member_name.replace("\\", "/")
    if raw_norm.startswith("/") or ".." in raw_norm.split("/"):
        return False
    norm = raw_norm
    while norm.startswith("./"):
        norm = norm[2:]
    if not norm or norm.endswith("/"):
        return False
    parts = norm.split("/")
    if any(p in ("", "..", ".") for p in parts):
        return False
    if norm.startswith("/") or ":" in parts[0]:
        return False
    lower_first = parts[0].lower()
    if len(parts) == 1:
        return lower_first == exe_filename.lower()
    return lower_first == "_internal"


def extract_zip_safely(
    zip_path: str | Path,
    dest_dir: str | Path,
    exe_filename: str = "StockLam.exe",
) -> int:
    """
    Extracts ONLY `<exe_filename>` and `_internal/` with strict Zip-Slip protection.
    Clears `dest_dir` before extraction so no stale files remain.
    Returns number of extracted files.
    """
    dest = Path(dest_dir).resolve()
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)

    extracted = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            name = info.filename
            if info.is_dir():
                continue
            raw_norm = name.replace("\\", "/")
            # Reject suspicious path traversal explicitly before stripping leading "./"
            if (
                ".." in raw_norm.split("/")
                or raw_norm.startswith("/")
                or (len(raw_norm) > 1 and raw_norm[1] == ":")
            ):
                raise ValueError(f"Unsafe archive entry rejected (Zip-Slip): {name}")
            norm = raw_norm
            while norm.startswith("./"):
                norm = norm[2:]
            if not _is_allowed_archive_member(norm, exe_filename):
                # Reject unexpected root files (e.g., .env, config.json, scripts)
                raise ValueError(f"Disallowed file inside update archive: {name}")
            target = (dest / norm).resolve()
            if not str(target).startswith(str(dest) + os.sep):
                raise ValueError(f"Archive path escaped destination: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, length=256 * 1024)
            extracted += 1
    return extracted


def validate_staged_bundle(
    stage_dir: str | Path,
    exe_filename: str = "StockLam.exe",
    expected_exe_sha256: Optional[str] = None,
) -> Tuple[bool, str]:
    stage = Path(stage_dir)
    exe_path = stage / exe_filename
    internal_dir = stage / "_internal"
    if not exe_path.is_file():
        from i18n import tr
        return False, tr("updater.error.exe_missing", exe_filename=exe_filename)
    if not internal_dir.is_dir() or not any(internal_dir.iterdir()):
        from i18n import tr
        return False, tr("updater.error.internal_missing")
    if expected_exe_sha256:
        actual = compute_sha256(exe_path)
        if actual.lower() != str(expected_exe_sha256).strip().lower():
            from i18n import tr
            return False, tr(
                "updater.error.exe_sha_mismatch",
                actual=actual[:12],
                expected=str(expected_exe_sha256)[:12],
            )
    return True, "OK"
