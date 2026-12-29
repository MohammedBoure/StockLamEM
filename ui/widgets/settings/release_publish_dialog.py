# ui/widgets/settings/release_publish_dialog.py
# -*- coding: utf-8 -*-
"""
Visual Release Assembly & Live LAN Distribution Dialog.
Shows:
  1. 4-stage visual stepper (الفحص -> التجميع والضغط -> التحقق والتسجيل -> التوزيع التلقائي على الأجهزة).
  2. Live progress bar with exact file count & MB status + timestamped activity log.
  3. Live per-device installation progress table (with embedded QProgressBar per client PC!).
  4. KPI counters (total, updated, in-progress, failed) auto-refreshing every 2s.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import branding
from database.update_manager import (
    get_active_release,
    list_terminals,
    request_force_push_all,
)
from i18n import get_translator, is_rtl, tr
from updater.config import get_env_config, get_update_client_ips, get_update_storage_dir, get_update_target_ips

_TERM_BADGE = {
    "UP_TO_DATE": ("settings.release_publish.badge_up_to_date", "#DCFCE7", "#065F46", "#16A34A"),
    "UPDATED": ("settings.release_publish.badge_updated", "#DCFCE7", "#065F46", "#16A34A"),
    "AVAILABLE": ("settings.release_publish.badge_available", "#FEF3C7", "#92400E", "#D97706"),
    "DOWNLOADING": ("settings.release_publish.badge_downloading", "#E0F2FE", "#0C4A6E", "#0284C7"),
    "VERIFYING": ("settings.release_publish.badge_verifying", "#E0F2FE", "#0C4A6E", "#0284C7"),
    "READY": ("settings.release_publish.badge_ready", "#CCFBF1", "#115E59", "#0F766E"),
    "APPLYING": ("settings.release_publish.badge_applying", "#EDE9FE", "#5B21B6", "#7C3AED"),
    "FAILED": ("settings.release_publish.badge_failed", "#FEE2E2", "#991B1B", "#DC2626"),
    "FAILED_ROLLED_BACK": ("settings.release_publish.badge_rolled_back", "#FEF2F2", "#B91C1C", "#DC2626"),
    "WAITING": ("settings.release_publish.badge_waiting", "#F1F5F9", "#475569", "#94A3B8"),
}


class _ReleasePackageWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        *,
        dist_dir: Path,
        version: str,
        build_number: int,
        notes: str,
        mandatory: bool,
        published_by: str,
        db: Any,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.dist_dir = dist_dir
        self.version = version
        self.build_number = build_number
        self.notes = notes
        self.mandatory = mandatory
        self.published_by = published_by
        self.db = db
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            from tools.release_builder import package_release

            manifest = package_release(
                brand_key=branding.get_brand_key(),
                dist_dir=self.dist_dir,
                storage_dir=get_update_storage_dir(),
                version=self.version,
                build_number=self.build_number,
                release_notes=self.notes,
                is_mandatory=self.mandatory,
                published_by=self.published_by,
                keep_releases=3,
                db=self.db,
                register_db=self.db is not None,
                notify_lan=True,
                progress_cb=lambda p, m: self.progress.emit(p, m),
                is_cancelled=lambda: self._cancelled,
            )
            # Also flag all connected client terminals for immediate pickup if mandatory
            if self.db is not None and self.mandatory:
                try:
                    request_force_push_all(self.db, brand_key=branding.get_brand_key())
                except Exception:
                    pass
            self.finished_ok.emit(manifest)
        except Exception as exc:
            self.failed.emit(str(exc))


class ReleasePublishDialog(QDialog):
    """Visual work window displaying assembly progress and live LAN distribution per device."""

    def __init__(
        self,
        *,
        mode: str = "publish",  # "publish" | "push_only"
        data_manager: Any = None,
        dist_dir: Optional[Path] = None,
        version: str = "",
        build_number: int = 1,
        notes: str = "",
        mandatory: bool = False,
        published_by: str = "admin",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.mode = mode
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.dist_dir = dist_dir
        self.target_version = str(version or branding.APP_VERSION)
        self.target_build = int(build_number or 1)
        self.notes = str(notes or "")
        self.mandatory = bool(mandatory)
        self.published_by = str(published_by or "admin")
        self.result_manifest: Optional[Dict[str, Any]] = None
        self._worker: Optional[_ReleasePackageWorker] = None
        self._last_log_msg = ""
        self._packaging_done = False
        self._kpi_counts = (0, 0, 0, 0)
        self._phase_key = "settings.release_publish.phase_preparing"
        self._phase_kwargs: Dict[str, Any] = {}
        self._title_is_push = False

        self.setObjectName("ReleasePublishDialog")
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        self.resize(980, 700)
        self.setMinimumSize(840, 580)
        self.setStyleSheet(
            "QDialog#ReleasePublishDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
        )

        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        # Live fleet tracker timer (every 2 seconds)
        self._fleet_timer = QTimer(self)
        self._fleet_timer.setInterval(2000)
        self._fleet_timer.timeout.connect(self._refresh_fleet_table)
        self._fleet_timer.start()

        self._refresh_fleet_table()
        if self.mode == "publish":
            QTimer.singleShot(150, self._start_packaging)
        else:
            self._start_push_only_view()

    # ------------------------------------------------------------------
    # UI Layout
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header card
        hdr = QFrame()
        hdr.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-right:6px solid #0F766E; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.setSpacing(4)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size:15.5px; font-weight:900; color:#0F766E;")
        hl.addWidget(self.lbl_title)

        self.lbl_sub = QLabel()
        self.lbl_sub.setWordWrap(True)
        self.lbl_sub.setStyleSheet("font-size:12px; font-weight:700; color:#475569;")
        hl.addWidget(self.lbl_sub)
        root.addWidget(hdr)

        # 4-Stage Visual Stepper
        step_row = QHBoxLayout()
        step_row.setSpacing(8)
        self._step_labels: list[QLabel] = []
        for _idx in range(4):
            lb = QLabel()
            lb.setAlignment(Qt.AlignCenter)
            lb.setFixedHeight(36)
            step_row.addWidget(lb, 1)
            self._step_labels.append(lb)
        root.addLayout(step_row)
        self._set_stage_visual(0)

        # Main progress card
        prog_card = QFrame()
        prog_card.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        pl = QVBoxLayout(prog_card)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.setSpacing(8)

        self.lbl_phase = QLabel()
        self.lbl_phase.setStyleSheet("font-size:13px; font-weight:800; color:#0F172A;")
        pl.addWidget(self.lbl_phase)

        self.main_progress = QProgressBar()
        self.main_progress.setRange(0, 100)
        self.main_progress.setValue(0)
        self.main_progress.setFixedHeight(26)
        self.main_progress.setStyleSheet(
            "QProgressBar { background:#E2E8F0; border:none; border-radius:8px; text-align:center; "
            "font-size:12.5px; font-weight:900; color:#0F172A; }"
            "QProgressBar::chunk { background:#0F766E; border-radius:8px; }"
        )
        pl.addWidget(self.main_progress)

        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setFixedHeight(96)
        self.txt_log.setStyleSheet(
            "QPlainTextEdit { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:7px; "
            "font-family:'Consolas','Segoe UI',sans-serif; font-size:11.5px; color:#334155; padding:4px 8px; }"
        )
        pl.addWidget(self.txt_log)
        root.addWidget(prog_card)

        # KPI summary pills for LAN client installation
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self._kpi_total = self._make_kpi_pill("", "#F1F5F9", "#0F172A", "#CBD5E1")
        self._kpi_done = self._make_kpi_pill("", "#DCFCE7", "#065F46", "#86EFAC")
        self._kpi_busy = self._make_kpi_pill("", "#E0F2FE", "#0C4A6E", "#7DD3FC")
        self._kpi_fail = self._make_kpi_pill("", "#FEE2E2", "#991B1B", "#FCA5A5")
        for kp in (self._kpi_total, self._kpi_done, self._kpi_busy, self._kpi_fail):
            kpi_row.addWidget(kp, 1)
        root.addLayout(kpi_row)

        # Live Fleet Installation Table
        self.lbl_tbl = QLabel()
        self.lbl_tbl.setStyleSheet("font-size:12.5px; font-weight:900; color:#0F172A;")
        root.addWidget(self.lbl_tbl)

        self.tbl_devices = QTableWidget(0, 6)
        self.tbl_devices.verticalHeader().setVisible(False)
        self.tbl_devices.verticalHeader().setDefaultSectionSize(38)
        self.tbl_devices.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_devices.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.tbl_devices.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.Fixed)
        self.tbl_devices.setColumnWidth(4, 175)
        hh.setSectionResizeMode(5, QHeaderView.Stretch)
        root.addWidget(self.tbl_devices, 1)

        # Action Footer
        foot = QHBoxLayout()
        foot.setSpacing(8)

        self.btn_resend = QPushButton()
        self.btn_resend.setFixedHeight(36)
        self.btn_resend.setCursor(Qt.PointingHandCursor)
        self.btn_resend.setEnabled(self.mode == "push_only")
        self.btn_resend.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:7px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#B91C1C; }"
            "QPushButton:disabled { background:#E2E8F0; color:#94A3B8; }"
        )
        self.btn_resend.clicked.connect(self._on_resend_broadcast)
        foot.addWidget(self.btn_resend)

        foot.addStretch(1)

        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setVisible(self.mode == "publish")
        self.btn_cancel.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; border-radius:7px; padding:0 16px; font-weight:800; }"
            "QPushButton:hover { background:#FEE2E2; }"
        )
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        foot.addWidget(self.btn_cancel)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setEnabled(self.mode == "push_only")
        self.btn_close.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 20px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
            "QPushButton:disabled { background:#CBD5E1; color:#64748B; }"
        )
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.setWindowTitle(tr("settings.release_publish.window_title"))
        title_key = (
            "settings.release_publish.header_push_title"
            if self._title_is_push
            else "settings.release_publish.header_title"
        )
        self.lbl_title.setText(tr(title_key, version=self.target_version, build=self.target_build))
        src_txt = str(self.dist_dir) if self.dist_dir else tr("settings.release_publish.src_latest_server")
        ips_txt = "  •  ".join(get_update_client_ips()) or "—"
        self.lbl_sub.setText(tr("settings.release_publish.header_subtitle", src=src_txt, ips=ips_txt))
        step_keys = (
            "settings.release_publish.step_1",
            "settings.release_publish.step_2",
            "settings.release_publish.step_3",
            "settings.release_publish.step_4",
        )
        for lb, sk in zip(self._step_labels, step_keys):
            lb.setText(tr(sk))
        if self._phase_key:
            self.lbl_phase.setText(tr(self._phase_key, **self._phase_kwargs))
        cnt_total, cnt_done, cnt_busy, cnt_fail = self._kpi_counts
        self._kpi_total.setText(tr("settings.release_publish.kpi_total", count=cnt_total))
        self._kpi_done.setText(tr("settings.release_publish.kpi_done", count=cnt_done))
        self._kpi_busy.setText(tr("settings.release_publish.kpi_busy", count=cnt_busy))
        self._kpi_fail.setText(tr("settings.release_publish.kpi_fail", count=cnt_fail))
        self.lbl_tbl.setText(tr("settings.release_publish.table_title"))
        self.tbl_devices.setHorizontalHeaderLabels([
            tr("settings.release_publish.col_terminal"),
            tr("settings.release_publish.col_name_ip"),
            tr("settings.release_publish.col_version"),
            tr("settings.release_publish.col_status"),
            tr("settings.release_publish.col_progress"),
            tr("settings.release_publish.col_note"),
        ])
        self.btn_resend.setText(tr("settings.release_publish.btn_resend"))
        self.btn_cancel.setText(tr("settings.release_publish.btn_cancel"))
        self.btn_close.setText(tr("common.close"))

    def _make_kpi_pill(self, text: str, bg: str, fg: str, br: str) -> QLabel:
        lb = QLabel(text)
        lb.setAlignment(Qt.AlignCenter)
        lb.setFixedHeight(34)
        lb.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1px solid {br}; border-radius:8px; "
            "padding:0 10px; font-size:12px; font-weight:800;"
        )
        return lb

    def _set_stage_visual(self, active_idx: int, failed: bool = False) -> None:
        """Highlights completed (green), active (teal/red), and pending (slate) stages."""
        for idx, lb in enumerate(self._step_labels):
            if failed and idx == active_idx:
                bg, fg, br = "#FEE2E2", "#991B1B", "#DC2626"
            elif idx < active_idx:
                bg, fg, br = "#DCFCE7", "#065F46", "#16A34A"
            elif idx == active_idx:
                bg, fg, br = "#0F766E", "#FFFFFF", "#0F766E"
            else:
                bg, fg, br = "#E2E8F0", "#64748B", "#CBD5E1"
            lb.setStyleSheet(
                f"background:{bg}; color:{fg}; border:1.5px solid {br}; border-radius:8px; "
                "font-size:12px; font-weight:800; padding:0 8px;"
            )

    def _append_log(self, msg: str) -> None:
        if not msg or msg == self._last_log_msg:
            return
        self._last_log_msg = msg
        ts = datetime.now().strftime("%H:%M:%S")
        self.txt_log.appendPlainText(f"[{ts}] {msg}")
        sb = self.txt_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ------------------------------------------------------------------
    # Workflows
    # ------------------------------------------------------------------
    def _start_packaging(self) -> None:
        if not self.dist_dir or not self.dist_dir.is_dir():
            self._on_pack_failed(tr("settings.release_publish.err_dist_missing", path=self.dist_dir))
            return
        self._append_log(tr("settings.release_publish.log_scan_start", path=self.dist_dir))
        self._set_stage_visual(0)
        self._worker = _ReleasePackageWorker(
            dist_dir=self.dist_dir,
            version=self.target_version,
            build_number=self.target_build,
            notes=self.notes,
            mandatory=self.mandatory,
            published_by=self.published_by,
            db=self.db,
            parent=self,
        )
        self._worker.progress.connect(self._on_pack_progress)
        self._worker.finished_ok.connect(self._on_pack_ok)
        self._worker.failed.connect(self._on_pack_failed)
        self._worker.start()

    def _start_push_only_view(self) -> None:
        self._packaging_done = True
        self._title_is_push = True
        if self.db is not None:
            try:
                active = get_active_release(self.db, brand_key=branding.get_brand_key())
                if isinstance(active, dict):
                    self.result_manifest = active
                    self.target_version = str(active.get("version") or self.target_version)
                    self.target_build = int(active.get("build_number") or self.target_build)
                    self.lbl_title.setText(
                        tr("settings.release_publish.header_push_title", version=self.target_version, build=self.target_build)
                    )
            except Exception:
                pass
        self._set_stage_visual(3)
        self.main_progress.setValue(100)
        self._phase_key = "settings.release_publish.phase_pushing"
        self._phase_kwargs = {}
        self.lbl_phase.setText(tr(self._phase_key))
        self._on_resend_broadcast(silent_if_no_db=True)

    def _on_pack_progress(self, pct: int, msg: str) -> None:
        self.main_progress.setValue(int(pct))
        self._phase_key = ""
        self.lbl_phase.setText(msg)
        self._append_log(msg)
        if pct < 8:
            self._set_stage_visual(0)
        elif pct < 84:
            self._set_stage_visual(1)
        elif pct < 96:
            self._set_stage_visual(2)
        else:
            self._set_stage_visual(3)

    def _on_pack_ok(self, manifest: Dict[str, Any]) -> None:
        self._packaging_done = True
        self.result_manifest = manifest
        self._set_stage_visual(4)  # All 4 green!
        self.main_progress.setValue(100)
        sz_mb = float(manifest.get("file_size_bytes") or 0) / (1024 * 1024)
        self._phase_key = "settings.release_publish.phase_done"
        self._phase_kwargs = {"size_mb": f"{sz_mb:.1f}", "count": manifest.get("internal_file_count")}
        self.lbl_phase.setText(tr(self._phase_key, **self._phase_kwargs))
        self._append_log(
            tr(
                "settings.release_publish.log_ready",
                filename=manifest.get("zip_filename"),
                sha=str(manifest.get("sha256_zip") or "")[:16],
            )
        )
        self.btn_cancel.setVisible(False)
        self.btn_resend.setEnabled(True)
        self.btn_close.setEnabled(True)
        self._refresh_fleet_table()

    def _on_pack_failed(self, err: str) -> None:
        self._packaging_done = True
        self._set_stage_visual(1, failed=True)
        self.main_progress.setStyleSheet(
            "QProgressBar { background:#FEE2E2; border:none; border-radius:8px; text-align:center; "
            "font-size:12.5px; font-weight:900; color:#7F1D1D; }"
            "QProgressBar::chunk { background:#DC2626; border-radius:8px; }"
        )
        self._phase_key = "settings.release_publish.phase_failed"
        self._phase_kwargs = {"err": err}
        self.lbl_phase.setText(tr(self._phase_key, **self._phase_kwargs))
        self._append_log(f"ERROR: {err}")
        self.btn_cancel.setVisible(False)
        self.btn_close.setEnabled(True)

    def _on_cancel_clicked(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self.btn_cancel.setEnabled(False)
            self._append_log(tr("settings.release_publish.log_cancelling"))

    def _on_resend_broadcast(self, silent_if_no_db: bool = False) -> None:
        brand = branding.get_brand_key()
        flagged = 0
        rel = self.result_manifest
        if self.db is not None:
            try:
                flagged = request_force_push_all(self.db, brand_key=brand)
                if not rel:
                    rel = get_active_release(self.db, brand_key=brand)
            except Exception as exc:
                if not silent_if_no_db:
                    QMessageBox.warning(self, tr("common.warning"), str(exc))
        elif not silent_if_no_db:
            return

        sent_udp = False
        targets: list[str] = []
        try:
            from api.discovery import broadcast_update_notification
            cfg = get_env_config()
            targets = get_update_target_ips(db=self.db)
            if rel:
                sent_udp = broadcast_update_notification(
                    api_port=int(cfg.get("INVENTORY_MOBILE_API_PORT") or 8787),
                    version=str(rel.get("version") or self.target_version),
                    build_number=int(rel.get("build_number") or self.target_build),
                    force=True,
                    discovery_port=int(cfg.get("INVENTORY_MOBILE_DISCOVERY_PORT") or 8788),
                    target_ips=targets,
                )
        except Exception:
            sent_udp = False

        t_str = ", ".join(targets) if targets else "broadcast"
        self._append_log(
            tr(
                "settings.release_publish.log_broadcast",
                targets=t_str,
                flagged=flagged,
                udp="OK" if sent_udp else "—",
            )
        )
        self._refresh_fleet_table()

    # ------------------------------------------------------------------
    # Live Fleet Tracker
    # ------------------------------------------------------------------
    def _refresh_fleet_table(self) -> None:
        if self.db is None:
            return
        try:
            terms = list(list_terminals(self.db) or [])
        except Exception:
            return

        # Pre-list configured static LAN client IPs (e.g. 192.168.2.2, 192.168.2.3) if not yet seen
        seen_ips = {str(t.get("IP_Address") or "").strip() for t in terms if t.get("IP_Address")}
        for cip in get_update_client_ips():
            if cip not in seen_ips:
                terms.append({
                    "Terminal_Code": cip,
                    "Terminal_Name": tr("settings.release_publish.client_waiting_name"),
                    "IP_Address": cip,
                    "Current_Version": "—",
                    "Current_Build": 0,
                    "Update_Status": "WAITING",
                    "Progress_Pct": 0,
                    "Last_Seen_At": tr("settings.release_publish.not_connected_yet"),
                    "Last_Error": "",
                })

        cnt_total = len(terms)
        cnt_done = 0
        cnt_busy = 0
        cnt_fail = 0
        target_ver = str((self.result_manifest or {}).get("version") or self.target_version)
        target_bld = int((self.result_manifest or {}).get("build_number") or self.target_build)

        self.tbl_devices.setRowCount(cnt_total)
        for i, t in enumerate(terms):
            st_raw = str(t.get("Update_Status") or "UP_TO_DATE").upper()
            st_entry = _TERM_BADGE.get(st_raw)
            if st_entry:
                st_key, bg_h, fg_h, bar_color = st_entry
                st_txt = tr(st_key)
            else:
                st_txt, bg_h, fg_h, bar_color = st_raw, "#F1F5F9", "#334155", "#64748B"
            c_ver = str(t.get("Current_Version") or "—")
            c_bld = int(t.get("Current_Build") or 0)
            pct = int(t.get("Progress_Pct") or 0)
            if st_raw in ("UPDATED", "UP_TO_DATE") and (c_ver == target_ver and c_bld >= target_bld):
                cnt_done += 1
                pct = 100
            elif st_raw in ("UPDATED", "UP_TO_DATE") and self.mode == "push_only":
                pct = 100
                cnt_done += 1
            elif st_raw in ("FAILED", "FAILED_ROLLED_BACK"):
                cnt_fail += 1
            elif st_raw in ("DOWNLOADING", "VERIFYING", "READY", "APPLYING", "AVAILABLE"):
                cnt_busy += 1

            it_code = QTableWidgetItem(str(t.get("Terminal_Code") or ""))
            it_code.setTextAlignment(Qt.AlignCenter)
            it_code.setFont(QFont("Consolas", 9, QFont.Bold))
            self.tbl_devices.setItem(i, 0, it_code)

            self.tbl_devices.setItem(i, 1, QTableWidgetItem(f"{t.get('Terminal_Name') or ''}\n{t.get('IP_Address') or '—'}"))

            it_ver = QTableWidgetItem(f"{c_ver} (b{c_bld})")
            it_ver.setTextAlignment(Qt.AlignCenter)
            self.tbl_devices.setItem(i, 2, it_ver)

            it_st = QTableWidgetItem(st_txt)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setBackground(QColor(bg_h))
            it_st.setForeground(QColor(fg_h))
            f_st = it_st.font()
            f_st.setBold(True)
            it_st.setFont(f_st)
            self.tbl_devices.setItem(i, 3, it_st)

            pb = QProgressBar()
            pb.setRange(0, 100)
            pb.setValue(max(0, min(100, pct)))
            pb.setFixedHeight(20)
            pb.setFormat("%p%")
            pb.setStyleSheet(
                "QProgressBar { background:#E2E8F0; border:none; border-radius:6px; text-align:center; "
                "font-size:11px; font-weight:800; color:#0F172A; }"
                f"QProgressBar::chunk {{ background:{bar_color}; border-radius:6px; }}"
            )
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(6, 4, 6, 4)
            wl.addWidget(pb)
            self.tbl_devices.setCellWidget(i, 4, wrap)

            note = str(t.get("Last_Seen_At") or "")[:19]
            if t.get("Last_Error"):
                note += f" — ⚠️ {t.get('Last_Error')}"
            self.tbl_devices.setItem(i, 5, QTableWidgetItem(note))

        self._kpi_counts = (cnt_total, cnt_done, cnt_busy, cnt_fail)
        self._kpi_total.setText(tr("settings.release_publish.kpi_total", count=cnt_total))
        self._kpi_done.setText(tr("settings.release_publish.kpi_done", count=cnt_done))
        self._kpi_busy.setText(tr("settings.release_publish.kpi_busy", count=cnt_busy))
        self._kpi_fail.setText(tr("settings.release_publish.kpi_fail", count=cnt_fail))

    def closeEvent(self, event) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.information(
                self,
                tr("settings.release_publish.msg_busy_title"),
                tr("settings.release_publish.msg_busy_body"),
            )
            event.ignore()
            return
        self._fleet_timer.stop()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._fleet_timer.stop()
        super().done(result)
