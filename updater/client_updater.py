# updater/client_updater.py
# -*- coding: utf-8 -*-
"""
Client-side LAN Auto-Update Engine for StockLam.
- Checks server (`/api/updates/latest`) on startup, every 60s, and immediately on UDP wake-up.
- Streams the full update ZIP in 256 KB chunks with HTTP Range resume support.
- Verifies disk space, ZIP SHA-256, Zip-Slip allowlist, and EXE SHA-256 BEFORE staging.
- Launches detached `apply_update.ps1` outside `_internal/` for atomic swap + automatic rollback.
- Disables file replacement in Python dev mode (`not sys.frozen`) so source files are never touched.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import QObject, QThread, QTimer, Signal

import branding
from .config import (
    MIN_FREE_DISK_BYTES,
    check_free_disk_space,
    compute_sha256,
    extract_zip_safely,
    get_failed_flag_path,
    get_ok_flag_path,
    get_stage_dir,
    get_terminal_identity,
    get_update_log_path,
    get_update_server_url,
    get_update_token,
    get_updater_dir,
    is_auto_update_enabled,
    is_newer_release,
    is_update_server,
    validate_staged_bundle,
)

logger = logging.getLogger("StockLam.ClientUpdater")


def _local_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return ""


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 8,
) -> Dict[str, Any]:
    token = get_update_token()
    headers = {"X-API-Key": token, "Accept": "application/json"}
    data_bytes = None
    if payload is not None:
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw or "{}")


def report_status_to_server(
    *,
    db: Any = None,
    server_url: Optional[str] = None,
    update_status: str,
    progress_pct: int = 0,
    last_error: str = "",
    clear_force_flag: bool = False,
) -> bool:
    code, name = get_terminal_identity()
    brand = branding.get_brand_key()
    cur_ver = str(branding.APP_VERSION)
    cur_bld = int(branding.get_app_build())
    ip_addr = _local_ip()

    base = (server_url if server_url is not None else get_update_server_url()).rstrip("/")
    if base:
        try:
            _http_json(
                f"{base}/api/updates/report",
                method="POST",
                payload={
                    "terminal_code": code,
                    "terminal_name": name,
                    "brand_key": brand,
                    "ip_address": ip_addr,
                    "current_version": cur_ver,
                    "current_build": cur_bld,
                    "update_status": update_status,
                    "progress_pct": int(progress_pct),
                    "last_error": str(last_error or ""),
                    "clear_force_flag": bool(clear_force_flag),
                },
                timeout=6,
            )
            return True
        except Exception as exc:
            logger.debug("HTTP update report skipped: %s", exc)

    if db is not None:
        try:
            from database.update_manager import report_terminal_status
            return report_terminal_status(
                db,
                terminal_code=code,
                terminal_name=name,
                brand_key=brand,
                ip_address=ip_addr,
                current_version=cur_ver,
                current_build=cur_bld,
                update_status=update_status,
                progress_pct=int(progress_pct),
                last_error=str(last_error or ""),
                clear_force_flag=clear_force_flag,
            )
        except Exception as exc:
            logger.debug("DB update report skipped: %s", exc)
    return False


def download_with_resume(
    download_url: str,
    dest_zip: Path,
    expected_size: int = 0,
    token: Optional[str] = None,
    progress_cb=None,
    retries: int = 3,
    is_cancelled=None,
) -> Path:
    """Downloads ZIP using chunked streaming and HTTP Range resume across transient drops."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_zip.with_suffix(dest_zip.suffix + ".part")
    api_token = token if token is not None else get_update_token()
    last_err: Optional[Exception] = None

    for attempt in range(1, max(1, retries) + 1):
        if is_cancelled and is_cancelled():
            from i18n import tr
            raise RuntimeError(tr("updater.error.download_cancelled"))
        existing = part_path.stat().st_size if part_path.is_file() else 0
        if expected_size > 0 and existing > expected_size:
            part_path.unlink(missing_ok=True)
            existing = 0

        headers = {"X-API-Key": api_token}
        if existing > 0:
            headers["Range"] = f"bytes={existing}-"

        req = urllib.request.Request(download_url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                status_code = getattr(resp, "status", 200)
                if status_code == 206 and existing > 0:
                    mode = "ab"
                    downloaded = existing
                else:
                    mode = "wb"
                    downloaded = 0

                cl = int(resp.headers.get("Content-Length") or 0)
                total = (existing + cl) if (status_code == 206 and cl > 0) else (expected_size or cl)

                with open(part_path, mode) as out_f:
                    while True:
                        if is_cancelled and is_cancelled():
                            from i18n import tr
                            raise RuntimeError(tr("updater.error.download_cancelled"))
                        chunk = resp.read(256 * 1024)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb and total > 0:
                            from i18n import tr
                            pct = min(85, int(downloaded * 85 / total))
                            progress_cb(
                                pct,
                                tr(
                                    "updater.status.downloading_progress",
                                    downloaded=f"{downloaded / (1024*1024):.1f}",
                                    total=f"{total / (1024*1024):.1f}",
                                ),
                            )
            part_path.replace(dest_zip)
            return dest_zip
        except urllib.error.HTTPError as he:
            # 416 = range not satisfiable -> restart cleanly
            if he.code == 416:
                part_path.unlink(missing_ok=True)
            last_err = he
        except Exception as exc:
            last_err = exc
        if attempt < retries:
            time.sleep(1.5 * attempt)

    from i18n import tr
    raise RuntimeError(tr("updater.error.download_failed", retries=retries, err=last_err))


def locate_apply_script_source() -> Optional[Path]:
    """Finds updater/apply_update.ps1 in PyInstaller bundle or repo."""
    candidates = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "updater" / "apply_update.ps1")
    candidates.append(Path(__file__).resolve().parent / "apply_update.ps1")
    candidates.append(Path(os.path.abspath(".")) / "updater" / "apply_update.ps1")
    for c in candidates:
        if c.is_file():
            return c
    return None


def launch_external_updater(
    manifest: Dict[str, Any],
    extracted_dir: Path,
    install_dir: Optional[Path] = None,
) -> Tuple[bool, str]:
    """
    Copies `apply_update.ps1` outside `_internal\\` into `%LOCALAPPDATA%\\StockLam\\updater\\`
    and spawns it detached to perform the atomic swap after this process exits.
    """
    if not getattr(sys, "frozen", False):
        from i18n import tr
        return False, tr("updater.error.dev_mode_disabled")

    src_ps1 = locate_apply_script_source()
    if src_ps1 is None:
        from i18n import tr
        return False, tr("updater.error.apply_script_missing")

    upd_dir = get_updater_dir()
    dst_ps1 = upd_dir / "apply_update.ps1"
    shutil.copy2(src_ps1, dst_ps1)

    target_install = Path(install_dir) if install_dir else Path(os.path.dirname(os.path.abspath(sys.executable)))
    exe_name = str(manifest.get("exe_filename") or f"{branding.get_exe_name()}.exe")
    ver = str(manifest.get("version") or "0.0.0")
    bld = int(manifest.get("build_number") or 0)
    exe_sha = str(manifest.get("sha256_exe") or "")

    ps_exe = shutil.which("powershell.exe") or "powershell.exe"
    cmd = [
        ps_exe,
        "-STA",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(dst_ps1),
        "-InstallDir",
        str(target_install),
        "-StageDir",
        str(extracted_dir),
        "-ExeName",
        exe_name,
        "-WaitPid",
        str(os.getpid()),
        "-TargetVersion",
        ver,
        "-TargetBuild",
        str(bld),
        "-ExpectedExeSha256",
        exe_sha,
        "-OkFlagPath",
        str(get_ok_flag_path()),
        "-FailedFlagPath",
        str(get_failed_flag_path()),
        "-LogPath",
        str(get_update_log_path()),
        "-HealthTimeoutSec",
        "60",
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(cmd, close_fds=True, creationflags=creationflags)
    from i18n import tr
    return True, tr("updater.status.external_launched")


class UpdateCheckWorker(QThread):
    result_ready = Signal(bool, object, str)  # (has_update, manifest_or_none, message)

    def __init__(self, server_url: str, db: Any = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.server_url = server_url.rstrip("/")
        self.db = db

    def run(self) -> None:
        code, _name = get_terminal_identity()
        brand = branding.get_brand_key()
        cur_ver = str(branding.APP_VERSION)
        cur_bld = int(branding.get_app_build())
        try:
            q = urllib.parse.urlencode({"brand": brand, "terminal_code": code})
            data = _http_json(f"{self.server_url}/api/updates/latest?{q}", timeout=6)
            if not data.get("success"):
                from i18n import tr
                self.result_ready.emit(False, None, str(data.get("message") or tr("updater.error.read_updates_failed")))
                return
            rel = data.get("release")
            if not data.get("available") or not isinstance(rel, dict):
                from i18n import tr
                report_status_to_server(
                    db=self.db,
                    server_url=self.server_url,
                    update_status="UP_TO_DATE",
                    progress_pct=0,
                    clear_force_flag=True,
                )
                self.result_ready.emit(False, None, tr("updater.status.no_updates"))
                return
            newer = is_newer_release(
                cur_ver,
                cur_bld,
                str(rel.get("version") or "0.0.0"),
                int(rel.get("build_number") or 0),
            )
            if newer:
                from i18n import tr
                report_status_to_server(
                    db=self.db,
                    server_url=self.server_url,
                    update_status="AVAILABLE",
                    progress_pct=0,
                )
                self.result_ready.emit(
                    True,
                    rel,
                    tr("updater.status.update_available", version=rel.get("version"), build=rel.get("build_number")),
                )
            else:
                from i18n import tr
                report_status_to_server(
                    db=self.db,
                    server_url=self.server_url,
                    update_status="UP_TO_DATE",
                    progress_pct=100,
                    clear_force_flag=True,
                )
                self.result_ready.emit(False, rel, tr("updater.status.up_to_date"))
        except Exception as exc:
            from i18n import tr
            self.result_ready.emit(False, None, tr("updater.error.server_unreachable", err=exc))


class UpdateDownloadWorker(QThread):
    progress = Signal(int, str)
    ready = Signal(dict, str)  # (manifest, extracted_dir)
    failed = Signal(str)

    def __init__(self, server_url: str, manifest: Dict[str, Any], db: Any = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.server_url = server_url.rstrip("/")
        self.manifest = dict(manifest)
        self.db = db
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            ver = str(self.manifest.get("version") or "0.0.0")
            bld = int(self.manifest.get("build_number") or 0)
            dl_path = str(self.manifest.get("download_path") or f"/api/updates/download/{self.manifest.get('release_id') or ver}")
            url = dl_path if dl_path.startswith("http") else f"{self.server_url}{dl_path}"
            expected_size = int(self.manifest.get("file_size_bytes") or 0)
            expected_zip_sha = str(self.manifest.get("sha256_zip") or "").strip().lower()
            expected_exe_sha = str(self.manifest.get("sha256_exe") or "").strip().lower()
            exe_name = str(self.manifest.get("exe_filename") or f"{branding.get_exe_name()}.exe")

            stage_root = get_stage_dir()
            needed = max(MIN_FREE_DISK_BYTES, expected_size * 3)
            ok_space, free_bytes = check_free_disk_space(stage_root, needed)
            if not ok_space:
                from i18n import tr
                raise RuntimeError(
                    tr(
                        "updater.error.disk_space",
                        free_mb=f"{free_bytes / (1024*1024):.0f}",
                        needed_mb=f"{needed / (1024*1024):.0f}",
                    )
                )

            zip_name = Path(str(self.manifest.get("zip_filename") or f"StockLam_{ver}_b{bld}.zip")).name
            dest_zip = stage_root / zip_name
            extracted_dir = stage_root / "extracted"

            # Reuse already-downloaded & verified ZIP if present
            need_download = True
            if dest_zip.is_file() and expected_zip_sha:
                if compute_sha256(dest_zip) == expected_zip_sha:
                    need_download = False

            if need_download:
                report_status_to_server(
                    db=self.db,
                    server_url=self.server_url,
                    update_status="DOWNLOADING",
                    progress_pct=1,
                )
                last_reported = [-1]

                def _on_prog(pct: int, msg: str) -> None:
                    self.progress.emit(pct, msg)
                    if pct - last_reported[0] >= 15:
                        last_reported[0] = pct
                        report_status_to_server(
                            db=self.db,
                            server_url=self.server_url,
                            update_status="DOWNLOADING",
                            progress_pct=pct,
                        )

                download_with_resume(
                    url,
                    dest_zip,
                    expected_size=expected_size,
                    progress_cb=_on_prog,
                    retries=3,
                    is_cancelled=lambda: self._cancelled,
                )

            from i18n import tr
            self.progress.emit(88, tr("updater.status.verifying_sha"))
            report_status_to_server(
                db=self.db,
                server_url=self.server_url,
                update_status="VERIFYING",
                progress_pct=88,
            )
            if expected_zip_sha:
                actual_zip = compute_sha256(dest_zip)
                if actual_zip != expected_zip_sha:
                    dest_zip.unlink(missing_ok=True)
                    raise RuntimeError(tr("updater.error.corrupt_zip", sha=actual_zip[:12]))

            self.progress.emit(93, tr("updater.status.extracting"))
            extract_zip_safely(dest_zip, extracted_dir, exe_filename=exe_name)

            ok_bundle, bundle_msg = validate_staged_bundle(
                extracted_dir,
                exe_filename=exe_name,
                expected_exe_sha256=expected_exe_sha,
            )
            if not ok_bundle:
                raise RuntimeError(bundle_msg)

            self.progress.emit(100, tr("updater.status.ready_to_apply", version=ver))
            report_status_to_server(
                db=self.db,
                server_url=self.server_url,
                update_status="READY",
                progress_pct=100,
            )
            self.ready.emit(self.manifest, str(extracted_dir))
        except Exception as exc:
            err = str(exc)
            logger.warning("Update download/verify failed: %s", err)
            report_status_to_server(
                db=self.db,
                server_url=self.server_url,
                update_status="FAILED",
                progress_pct=0,
                last_error=err,
            )
            self.failed.emit(err)


class ClientUpdateController(QObject):
    """Coordinates update checks, background downloads, UDP wake-ups, health flag, and restart."""

    status_changed = Signal(str, int, str)  # (state, pct, message)
    update_available = Signal(dict)
    update_ready = Signal(dict, str)
    update_failed = Signal(str)
    udp_notify_received = Signal(dict)

    def __init__(self, data_manager: Any = None, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self._check_worker: Optional[UpdateCheckWorker] = None
        self._dl_worker: Optional[UpdateDownloadWorker] = None
        self._pending_manifest: Optional[Dict[str, Any]] = None
        self._ready_extracted_dir: Optional[str] = None
        self._auto_download_started_for: Optional[str] = None

        self.udp_notify_received.connect(self._on_udp_notify_main_thread)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(60_000)
        self._poll_timer.timeout.connect(self.check_now)

    def start(self) -> None:
        self._handle_post_update_flags()
        if not is_auto_update_enabled() or is_update_server():
            # Server still sends a heartbeat so it appears in the fleet table
            QTimer.singleShot(2000, self._send_server_heartbeat)
            return
        if not get_update_server_url():
            return
        QTimer.singleShot(4000, self.check_now)
        self._poll_timer.start()

    def stop(self) -> None:
        self._poll_timer.stop()
        if self._dl_worker and self._dl_worker.isRunning():
            self._dl_worker.cancel()

    def _send_server_heartbeat(self) -> None:
        if self.db is not None:
            report_status_to_server(
                db=self.db,
                server_url="",
                update_status="UP_TO_DATE",
                progress_pct=100,
            )

    def _handle_post_update_flags(self) -> None:
        """Confirms healthy startup after an update, or reports an automatic rollback."""
        post_ver = os.environ.get("STOCKLAM_POST_UPDATE_CHECK", "").strip()
        if post_ver:
            try:
                ok_flag = get_ok_flag_path()
                ok_flag.write_text(post_ver, encoding="utf-8")
                logger.info("Wrote post-update health flag for v%s", post_ver)
                report_status_to_server(
                    db=self.db,
                    update_status="UPDATED",
                    progress_pct=100,
                    clear_force_flag=True,
                )
            except Exception as exc:
                logger.warning("Could not write update_ok.flag: %s", exc)

        failed_flag = get_failed_flag_path()
        if failed_flag.is_file():
            try:
                raw = failed_flag.read_text(encoding="utf-8-sig", errors="replace").strip()
                failed_flag.unlink(missing_ok=True)
                if raw:
                    report_status_to_server(
                        db=self.db,
                        update_status="FAILED_ROLLED_BACK",
                        progress_pct=0,
                        last_error=raw,
                        clear_force_flag=True,
                    )
                    from i18n import tr
                    self.update_failed.emit(tr("updater.error.rolled_back", err=raw))
            except Exception as exc:
                logger.warning("Failed reading update_failed.flag: %s", exc)

    def on_udp_notify_from_thread(self, info: Dict[str, Any]) -> None:
        """Thread-safe entry point called from InventoryDiscoveryServer UDP thread."""
        self.udp_notify_received.emit(dict(info or {}))

    def _on_udp_notify_main_thread(self, _info: Dict[str, Any]) -> None:
        if is_update_server() or not is_auto_update_enabled():
            return
        self._auto_download_started_for = None
        self.check_now(force_manual=True)

    def check_now(self, force_manual: bool = False) -> None:
        server_url = get_update_server_url()
        if not server_url:
            if force_manual:
                from i18n import tr
                self.status_changed.emit("IDLE", 0, tr("updater.error.server_url_missing"))
            return
        if is_update_server() and not force_manual:
            return
        if self._check_worker and self._check_worker.isRunning():
            return
        from i18n import tr
        self.status_changed.emit("CHECKING", 0, tr("updater.status.checking"))
        self._check_worker = UpdateCheckWorker(server_url, db=self.db, parent=self)
        self._check_worker.result_ready.connect(self._on_check_finished)
        self._check_worker.start()

    def _on_check_finished(self, has_update: bool, manifest: Any, message: str) -> None:
        if not has_update or not isinstance(manifest, dict):
            self.status_changed.emit("UP_TO_DATE", 0, message)
            return
        self._pending_manifest = manifest
        key = f"{manifest.get('version')}_b{manifest.get('build_number')}"
        self.update_available.emit(manifest)
        self.status_changed.emit("AVAILABLE", 0, message)

        # Auto-download silently in background on frozen clients (never overwrites until user clicks or forced)
        if getattr(sys, "frozen", False) and self._auto_download_started_for != key:
            self._auto_download_started_for = key
            self.start_download(manifest)

    def start_download(self, manifest: Optional[Dict[str, Any]] = None) -> None:
        target = manifest or self._pending_manifest
        if not target:
            return
        server_url = get_update_server_url()
        if not server_url:
            from i18n import tr
            self.update_failed.emit(tr("updater.error.server_url_not_set"))
            return
        if self._dl_worker and self._dl_worker.isRunning():
            return
        from i18n import tr
        self._pending_manifest = target
        self.status_changed.emit("DOWNLOADING", 1, tr("updater.status.downloading_version", version=target.get("version")))
        self._dl_worker = UpdateDownloadWorker(server_url, target, db=self.db, parent=self)
        self._dl_worker.progress.connect(lambda p, m: self.status_changed.emit("DOWNLOADING", p, m))
        self._dl_worker.ready.connect(self._on_download_ready)
        self._dl_worker.failed.connect(self._on_download_failed)
        self._dl_worker.start()

    def _on_download_ready(self, manifest: Dict[str, Any], extracted_dir: str) -> None:
        from i18n import tr
        self._pending_manifest = manifest
        self._ready_extracted_dir = extracted_dir
        self.status_changed.emit("READY", 100, tr("updater.status.version_ready", version=manifest.get("version")))
        self.update_ready.emit(manifest, extracted_dir)

    def _on_download_failed(self, err: str) -> None:
        self.status_changed.emit("FAILED", 0, err)
        self.update_failed.emit(err)
