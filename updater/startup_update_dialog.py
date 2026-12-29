# updater/startup_update_dialog.py
# -*- coding: utf-8 -*-
"""
Minimal, elegant startup update dialog for StockLam LAN Clients.
Shown ONLY at application launch when a newer version is available on the server.
Zero clutter inside the main application!
"""

from __future__ import annotations

import logging
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

import branding
from i18n import get_translator, is_rtl, tr
from .client_updater import (
    UpdateDownloadWorker,
    _http_json,
    launch_external_updater,
    report_status_to_server,
)
from .config import (
    get_terminal_identity,
    get_update_server_url,
    is_auto_update_enabled,
    is_newer_release,
    is_update_server,
)

logger = logging.getLogger("StockLam.StartupUpdateDialog")


class StartupUpdateDialog(QDialog):
    """Clean, minimal update dialog with a single progress bar shown only at launch."""

    def __init__(self, server_url: str, manifest: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.server_url = server_url.rstrip("/")
        self.manifest = dict(manifest)
        self.update_launched = False
        self._dl_worker: Optional[UpdateDownloadWorker] = None
        self._is_mandatory = bool(manifest.get("force_update") or manifest.get("is_mandatory"))

        self.setObjectName("StartupUpdateDialog")
        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.CustomizeWindowHint | Qt.WindowStaysOnTopHint)
        self.setFixedSize(460, 250)
        self.setStyleSheet(
            "QDialog#StartupUpdateDialog { background:#F8FAFC; }"
            "QFrame#Card { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:12px; }"
            "QLabel { color:#0F172A; border:none; background:transparent; }"
        )

        self._status_key = ""
        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if self._is_mandatory:
            QTimer.singleShot(350, self._start_update)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)

        card = QFrame()
        card.setObjectName("Card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        ver_old = f"{branding.APP_VERSION} (b{branding.get_app_build()})"
        ver_new = f"{self.manifest.get('version') or ''} (b{int(self.manifest.get('build_number') or 0)})"
        size_mb = float(self.manifest.get("file_size_bytes") or 0) / (1024 * 1024)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size:16px; font-weight:900; color:#0F766E;")
        lay.addWidget(self.lbl_title)

        ver_lbl = QLabel(
            f"\u2066{ver_old}  →  {ver_new}\u2069   •   \u2066{size_mb:.1f} MB\u2069"
        )
        ver_lbl.setTextFormat(Qt.PlainText)
        ver_lbl.setAlignment(Qt.AlignCenter)
        ver_lbl.setStyleSheet(
            "background:#F0FDFA; color:#115E59; border:1px solid #99F6E4; "
            "border-radius:7px; padding:5px 10px; font-size:12.5px; font-weight:800;"
        )
        lay.addWidget(ver_lbl)

        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("font-size:12px; color:#475569; font-weight:600;")
        lay.addWidget(self.lbl_status)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(20)
        self.progress.setVisible(self._is_mandatory)
        self.progress.setStyleSheet(
            "QProgressBar { background:#E2E8F0; border:none; border-radius:7px; "
            "text-align:center; font-size:11px; font-weight:800; color:#0F172A; }"
            "QProgressBar::chunk { background:#0F766E; border-radius:7px; }"
        )
        lay.addWidget(self.progress)

        lay.addStretch(1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_skip = QPushButton()
        self.btn_skip.setFixedHeight(36)
        self.btn_skip.setCursor(Qt.PointingHandCursor)
        self.btn_skip.setVisible(not self._is_mandatory)
        self.btn_skip.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#475569; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 16px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_skip.clicked.connect(self._on_skip)
        btn_row.addWidget(self.btn_skip)

        btn_row.addStretch(1)

        self.btn_update = QPushButton()
        self.btn_update.setFixedHeight(36)
        self.btn_update.setCursor(Qt.PointingHandCursor)
        self.btn_update.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 22px; font-size:13px; font-weight:900; }"
            "QPushButton:hover { background:#0D9488; }"
            "QPushButton:disabled { background:#94A3B8; }"
        )
        self.btn_update.clicked.connect(self._start_update)
        btn_row.addWidget(self.btn_update)
        lay.addLayout(btn_row)

        outer.addWidget(card)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.setWindowTitle(tr("updater.dialog.window_title"))
        self.lbl_title.setText(tr("updater.dialog.title"))
        notes = str(self.manifest.get("release_notes") or "").strip()
        if self._status_key:
            self.lbl_status.setText(tr(self._status_key))
        else:
            self.lbl_status.setText(notes or tr("updater.dialog.default_prompt"))
        self.btn_skip.setText(tr("updater.dialog.btn_later"))
        self.btn_update.setText(tr("updater.dialog.btn_update_now"))

    def _start_update(self) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            return
        self.btn_update.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(2)
        self._status_key = "updater.dialog.status_downloading"
        self.lbl_status.setText(tr(self._status_key))

        self._dl_worker = UpdateDownloadWorker(self.server_url, self.manifest, db=None, parent=self)
        self._dl_worker.progress.connect(self._on_progress)
        self._dl_worker.ready.connect(self._on_ready)
        self._dl_worker.failed.connect(self._on_failed)
        self._dl_worker.start()

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(max(0, min(100, int(pct))))
        self._status_key = ""
        self.lbl_status.setText(msg)

    def _on_ready(self, manifest: Dict[str, Any], extracted_dir: str) -> None:
        self.progress.setValue(100)
        self._status_key = "updater.dialog.status_applying"
        self.lbl_status.setText(tr(self._status_key))
        report_status_to_server(
            server_url=self.server_url,
            update_status="APPLYING",
            progress_pct=100,
        )
        ok, err_msg = launch_external_updater(manifest, Path(extracted_dir))
        if ok:
            self.update_launched = True
            QTimer.singleShot(250, self.accept)
        else:
            self._on_failed(err_msg)

    def _on_failed(self, err: str) -> None:
        self.btn_update.setEnabled(True)
        self.btn_skip.setVisible(True)
        self.progress.setStyleSheet(
            "QProgressBar { background:#FEE2E2; border:none; border-radius:7px; "
            "text-align:center; font-size:11px; font-weight:800; color:#7F1D1D; }"
            "QProgressBar::chunk { background:#DC2626; border-radius:7px; }"
        )
        self._status_key = ""
        self.lbl_status.setText(f"⚠️ {err}")

    def _on_skip(self) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            self._dl_worker.cancel()
        self.reject()


def check_and_run_startup_update(parent=None) -> bool:
    """
    Quickly checks the LAN update server on launch (frozen Client PCs only).
    Returns True ONLY when the external updater has been launched and the caller
    should exit immediately so `StockLam.exe` and `_internal` can be replaced.
    """
    if not getattr(sys, "frozen", False):
        return False
    if is_update_server() or not is_auto_update_enabled():
        return False
    server_url = get_update_server_url()
    if not server_url:
        return False

    try:
        code, _name = get_terminal_identity()
        brand = branding.get_brand_key()
        q = urllib.parse.urlencode({"brand": brand, "terminal_code": code})
        data = _http_json(f"{server_url}/api/updates/latest?{q}", timeout=2.5)
        if not data.get("success") or not data.get("available"):
            return False
        rel = data.get("release")
        if not isinstance(rel, dict):
            return False
        if not is_newer_release(
            str(branding.APP_VERSION),
            int(branding.get_app_build()),
            str(rel.get("version") or "0.0.0"),
            int(rel.get("build_number") or 0),
        ):
            return False
    except Exception as exc:
        logger.debug("Startup update check skipped: %s", exc)
        return False

    dlg = StartupUpdateDialog(server_url, rel, parent=parent)
    dlg.exec()
    return bool(dlg.update_launched)
