# ui/widgets/settings/updates_tab.py
# -*- coding: utf-8 -*-
"""
Settings tab for StockLam LAN Auto-Updater.
Clean, simplified, zero-overlap layout tuned for 1366x705 screens:
  - Client PCs (`not is_update_server()`): ONE clean status & check card (no publisher clutter, no empty tables).
  - Server PC (`is_update_server()`): compact info bar + release publisher card + sub-tabs for Fleet & History.
Fully bilingual (Arabic RTL / French LTR).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import branding
from database.update_manager import (
    activate_release,
    ensure_update_schema,
    list_releases,
    list_terminals,
)
from i18n import get_translator, is_rtl, tr
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from updater.config import (
    get_terminal_identity,
    get_update_client_ips,
    get_update_server_url,
    get_update_source_dir,
    get_update_storage_dir,
    is_update_server,
)

logger = logging.getLogger("StockLam.UpdatesTab")

_STATUS_STYLE = {
    "UP_TO_DATE": ("settings.updates.status_up_to_date", "#DCFCE7", "#065F46"),
    "UPDATED": ("settings.updates.status_updated", "#DCFCE7", "#065F46"),
    "AVAILABLE": ("settings.updates.status_available", "#FEF3C7", "#92400E"),
    "DOWNLOADING": ("settings.updates.status_downloading", "#E0F2FE", "#0C4A6E"),
    "VERIFYING": ("settings.updates.status_verifying", "#E0F2FE", "#0C4A6E"),
    "READY": ("settings.updates.status_ready", "#CCFBF1", "#115E59"),
    "APPLYING": ("settings.updates.status_applying", "#EDE9FE", "#5B21B6"),
    "FAILED": ("settings.updates.status_failed", "#FEE2E2", "#991B1B"),
    "FAILED_ROLLED_BACK": ("settings.updates.status_rolled_back", "#FEF2F2", "#B91C1C"),
    "WAITING": ("settings.updates.status_waiting", "#F1F5F9", "#475569"),
}


class UpdatesTab(QWidget):
    """Simplified Network Auto-Update Console inside Settings."""

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.current_user = current_user or getattr(data_manager, "current_user", None) or {}
        self._is_server = is_update_server()
        self._last_status_msg = ""
        self._schema_ensured = False
        self._initial_load_scheduled = False

        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        self._timer = QTimer(self)
        self._timer.setInterval(8000)
        self._timer.timeout.connect(self._auto_refresh)

        if is_sync_test_mode() and self._is_server:
            self._initial_load_scheduled = True
            self.refresh_all()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._is_server:
            if not self._timer.isActive():
                self._timer.start()
            if not self._initial_load_scheduled:
                self._initial_load_scheduled = True
                if is_sync_test_mode():
                    self.refresh_all()
                else:
                    QTimer.singleShot(0, self._deferred_initial_refresh)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if hasattr(self, "_timer") and self._timer.isActive():
            self._timer.stop()

    def _deferred_initial_refresh(self) -> None:
        if shiboken6.isValid(self) and self._is_server:
            self.refresh_all()

    def _auto_refresh(self) -> None:
        if self.isVisible() and self._is_server:
            self.refresh_all()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        outer.addWidget(scroll)

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        root = QVBoxLayout(body)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(12)
        scroll.setWidget(body)

        # ------------------------------------------------------------------
        # 1. Clean Single Info & Check Card (shown on BOTH Client and Server)
        # ------------------------------------------------------------------
        info_card = QFrame()
        info_card.setObjectName("UpdateInfoCard")
        info_card.setStyleSheet(
            "QFrame#UpdateInfoCard { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }"
            "QFrame#UpdateInfoCard QLabel { border:none; background:transparent; }"
        )
        il = QVBoxLayout(info_card)
        il.setContentsMargins(18, 14, 18, 14)
        il.setSpacing(12)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size:15px; font-weight:900; color:#0F766E;")
        il.addWidget(self.lbl_title)

        # Clean 4-pill metadata row (no overlapping grid)
        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self._pill_ver = self._make_meta_pill()
        self._pill_term = self._make_meta_pill()
        self._pill_role = self._make_meta_pill()
        self._pill_srv = self._make_meta_pill()
        for p in (self._pill_ver, self._pill_term, self._pill_role, self._pill_srv):
            meta_row.addWidget(p, 1)
        il.addLayout(meta_row)

        # Clean action row
        act_row = QHBoxLayout()
        act_row.setSpacing(10)

        self.btn_check_now = QPushButton()
        self.btn_check_now.setMinimumHeight(38)
        self.btn_check_now.setCursor(Qt.PointingHandCursor)
        self.btn_check_now.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 18px; font-size:13px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_check_now.clicked.connect(self._on_client_check)
        act_row.addWidget(self.btn_check_now)

        self.lbl_client_status = QLabel("")
        self.lbl_client_status.setWordWrap(True)
        self.lbl_client_status.setStyleSheet(
            "background:#F8FAFC; border:1px solid #E2E8F0; border-radius:7px; "
            "padding:6px 12px; font-size:12.5px; font-weight:700; color:#334155;"
        )
        act_row.addWidget(self.lbl_client_status, 1)

        if self._is_server:
            self.btn_refresh = QPushButton()
            self.btn_refresh.setMinimumHeight(38)
            self.btn_refresh.setCursor(Qt.PointingHandCursor)
            self.btn_refresh.setStyleSheet(
                "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
                "border-radius:7px; padding:0 14px; font-weight:700; }"
                "QPushButton:hover { background:#F1F5F9; }"
            )
            self.btn_refresh.clicked.connect(self.refresh_all)
            act_row.addWidget(self.btn_refresh)

        il.addLayout(act_row)
        root.addWidget(info_card)

        # ------------------------------------------------------------------
        # 2. Client-only calm hint (no publisher clutter or empty tables!)
        # ------------------------------------------------------------------
        if not self._is_server:
            self.lbl_client_hint = QLabel()
            self.lbl_client_hint.setWordWrap(True)
            self.lbl_client_hint.setStyleSheet(
                "background:#F0FDFA; color:#115E59; border:1px solid #99F6E4; "
                "border-radius:9px; padding:12px 16px; font-size:12.5px; font-weight:600;"
            )
            root.addWidget(self.lbl_client_hint)
            root.addStretch(1)
            return

        # ------------------------------------------------------------------
        # 3. Server-only Publisher Card + Sub-tabs (clean & spacious at 1366x705)
        # ------------------------------------------------------------------
        pub_card = QFrame()
        pub_card.setObjectName("UpdatePublishCard")
        pub_card.setStyleSheet(
            "QFrame#UpdatePublishCard { background:#F8FAFC; border:1.5px solid #99F6E4; border-radius:10px; }"
            "QFrame#UpdatePublishCard QLabel { border:none; background:transparent; }"
        )
        pl = QVBoxLayout(pub_card)
        pl.setContentsMargins(16, 12, 16, 14)
        pl.setSpacing(10)

        self.lbl_pub_title = QLabel()
        self.lbl_pub_title.setStyleSheet("font-size:13.5px; font-weight:900; color:#0F766E;")
        pl.addWidget(self.lbl_pub_title)

        row_fields = QHBoxLayout()
        row_fields.setSpacing(8)
        self.lbl_src = QLabel()
        self.lbl_src.setStyleSheet("font-weight:700; color:#334155;")
        row_fields.addWidget(self.lbl_src)

        default_dist = str(get_update_source_dir(branding.get_exe_name()))
        self.txt_dist_dir = QLineEdit(default_dist)
        self.txt_dist_dir.setMinimumHeight(34)
        row_fields.addWidget(self.txt_dist_dir, 2)

        self.btn_browse = QPushButton()
        self.btn_browse.setMinimumHeight(34)
        self.btn_browse.setCursor(Qt.PointingHandCursor)
        self.btn_browse.clicked.connect(self._browse_dist)
        row_fields.addWidget(self.btn_browse)

        self.lbl_ver_cap = QLabel()
        self.lbl_ver_cap.setStyleSheet("font-weight:700; color:#334155;")
        row_fields.addWidget(self.lbl_ver_cap)
        self.txt_ver = QLineEdit(str(branding.APP_VERSION))
        self.txt_ver.setMinimumHeight(34)
        self.txt_ver.setFixedWidth(92)
        row_fields.addWidget(self.txt_ver)

        self.lbl_bld_cap = QLabel("Build:")
        self.lbl_bld_cap.setStyleSheet("font-weight:700; color:#334155;")
        row_fields.addWidget(self.lbl_bld_cap)
        self.txt_build = QLineEdit(str(int(branding.get_app_build()) + 1))
        self.txt_build.setMinimumHeight(34)
        self.txt_build.setFixedWidth(64)
        row_fields.addWidget(self.txt_build)
        pl.addLayout(row_fields)

        row_notes = QHBoxLayout()
        row_notes.setSpacing(10)
        self.txt_notes = QLineEdit()
        self.txt_notes.setMinimumHeight(36)
        row_notes.addWidget(self.txt_notes, 1)

        self.chk_mandatory = QCheckBox()
        self.chk_mandatory.setStyleSheet("font-weight:800; color:#991B1B;")
        row_notes.addWidget(self.chk_mandatory)

        self.btn_publish = QPushButton()
        self.btn_publish.setMinimumHeight(36)
        self.btn_publish.setCursor(Qt.PointingHandCursor)
        self.btn_publish.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-weight:800; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        self.btn_publish.clicked.connect(self._on_publish_clicked)
        row_notes.addWidget(self.btn_publish)

        self.btn_force_push = QPushButton()
        self.btn_force_push.setMinimumHeight(36)
        self.btn_force_push.setCursor(Qt.PointingHandCursor)
        self.btn_force_push.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-weight:800; }"
            "QPushButton:hover { background:#B91C1C; }"
        )
        self.btn_force_push.clicked.connect(self._on_force_push_all)
        row_notes.addWidget(self.btn_force_push)
        pl.addLayout(row_notes)
        root.addWidget(pub_card)

        # Sub-tabs so each table has plenty of breathing room on 1366x705
        self.sub_tabs = QTabWidget()
        self.tbl_terminals = QTableWidget(0, 7)
        self.tbl_terminals.verticalHeader().setVisible(False)
        self.tbl_terminals.verticalHeader().setDefaultSectionSize(36)
        self.tbl_terminals.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_terminals.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_terminals.setMinimumHeight(200)
        th = self.tbl_terminals.horizontalHeader()
        for i in range(6):
            th.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        th.setSectionResizeMode(6, QHeaderView.Stretch)

        self.tbl_releases = QTableWidget(0, 6)
        self.tbl_releases.verticalHeader().setVisible(False)
        self.tbl_releases.verticalHeader().setDefaultSectionSize(38)
        self.tbl_releases.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_releases.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_releases.setMinimumHeight(200)
        rh = self.tbl_releases.horizontalHeader()
        for i in (0, 1, 2, 3, 5):
            rh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(4, QHeaderView.Stretch)

        self.sub_tabs.addTab(self.tbl_terminals, "")
        self.sub_tabs.addTab(self.tbl_releases, "")
        root.addWidget(self.sub_tabs, 1)
        self._loading_bar = attach_loading_bar(self)

    def _make_meta_pill(self) -> QLabel:
        lb = QLabel()
        lb.setWordWrap(True)
        lb.setStyleSheet(
            "background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; "
            "padding:8px 12px; font-size:12px; color:#0F172A;"
        )
        return lb

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        t_code, _t_name = get_terminal_identity()
        cur_ver = f"{branding.APP_VERSION} (b{branding.get_app_build()})"
        srv_url = get_update_server_url() or "—"

        self.lbl_title.setText(tr("settings.updates.title"))
        self._pill_ver.setText(
            f"<span style='color:#64748B;font-size:11px;'>{tr('settings.updates.pill_version')}</span><br/><b>{cur_ver}</b>"
        )
        self._pill_term.setText(
            f"<span style='color:#64748B;font-size:11px;'>{tr('settings.updates.pill_terminal')}</span><br/><b>{t_code}</b>"
        )
        role_txt = tr("settings.updates.role_server") if self._is_server else tr("settings.updates.role_client")
        self._pill_role.setText(
            f"<span style='color:#64748B;font-size:11px;'>{tr('settings.updates.pill_role')}</span><br/><b>{role_txt}</b>"
        )
        self._pill_srv.setText(
            f"<span style='color:#64748B;font-size:11px;'>{tr('settings.updates.pill_server')}</span><br/>"
            f"<bdi dir='ltr'><b>{srv_url}</b></bdi>"
        )
        self.btn_check_now.setText(tr("settings.updates.btn_check_now"))

        if not self._last_status_msg:
            self.lbl_client_status.setText(tr("settings.updates.ready_hint"))

        if not self._is_server:
            if hasattr(self, "lbl_client_hint"):
                self.lbl_client_hint.setText(tr("settings.updates.client_hint"))
            return

        self.btn_refresh.setText(tr("settings.updates.btn_refresh"))
        self.lbl_pub_title.setText(tr("settings.updates.pub_title"))
        self.lbl_src.setText(tr("settings.updates.lbl_src"))
        self.btn_browse.setText(tr("settings.updates.btn_browse"))
        self.lbl_ver_cap.setText(tr("settings.updates.lbl_version"))
        self.txt_notes.setPlaceholderText(tr("settings.updates.notes_placeholder"))
        self.chk_mandatory.setText(tr("settings.updates.chk_mandatory"))
        self.btn_publish.setText(tr("settings.updates.btn_publish"))
        self.btn_force_push.setText(tr("settings.updates.btn_force_push"))

        self.tbl_terminals.setHorizontalHeaderLabels([
            tr("settings.updates.col_terminal"),
            tr("settings.updates.col_name"),
            "IP",
            tr("settings.updates.col_version"),
            tr("settings.updates.col_status"),
            tr("settings.updates.col_progress"),
            tr("settings.updates.col_last_activity"),
        ])
        self.tbl_releases.setHorizontalHeaderLabels([
            tr("settings.updates.col_version"),
            tr("settings.updates.col_size"),
            tr("settings.updates.col_internal_files"),
            tr("settings.updates.col_date_author"),
            tr("settings.updates.col_status_notes"),
            tr("settings.updates.col_action"),
        ])
        self.sub_tabs.setTabText(0, tr("settings.updates.subtab_clients"))
        self.sub_tabs.setTabText(1, tr("settings.updates.subtab_releases"))

    def _browse_dist(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            tr("settings.updates.browse_title"),
            self.txt_dist_dir.text().strip() or ".",
        )
        if chosen:
            self.txt_dist_dir.setText(chosen)

    def _on_client_check(self) -> None:
        mw = self.window()
        ctrl = getattr(mw, "update_controller", None)
        if ctrl is not None:
            self._last_status_msg = tr("settings.updates.checking_server")
            self.lbl_client_status.setText(self._last_status_msg)
            ctrl.check_now(force_manual=True)
        else:
            QMessageBox.information(
                self,
                tr("settings.updates.msg_updates_title"),
                tr("settings.updates.msg_manager_inactive"),
            )

    def _on_publish_clicked(self) -> None:
        dist_p = Path(self.txt_dist_dir.text().strip())
        if not dist_p.is_dir():
            QMessageBox.warning(
                self,
                tr("common.error"),
                tr("settings.updates.msg_dist_missing", path=dist_p),
            )
            return
        ver = self.txt_ver.text().strip()
        try:
            bld = int(self.txt_build.text().strip())
        except ValueError:
            QMessageBox.warning(
                self,
                tr("common.error"),
                tr("settings.updates.msg_build_invalid"),
            )
            return
        notes = self.txt_notes.text().strip()
        mandatory = self.chk_mandatory.isChecked()
        pub_by = str(self.current_user.get("Username") or self.current_user.get("Full_Name") or "admin")

        from .release_publish_dialog import ReleasePublishDialog
        dlg = ReleasePublishDialog(
            mode="publish",
            data_manager=self.data_manager,
            dist_dir=dist_p,
            version=ver,
            build_number=bld,
            notes=notes,
            mandatory=mandatory,
            published_by=pub_by,
            parent=self,
        )
        dlg.exec()
        if dlg.result_manifest:
            self.txt_build.setText(str(int(dlg.result_manifest.get("build_number") or 1) + 1))
        self.refresh_all()

    def _on_force_push_all(self) -> None:
        if self.db is None:
            return
        reply = QMessageBox.question(
            self,
            tr("settings.updates.confirm_push_title"),
            tr("settings.updates.confirm_push_msg"),
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        from .release_publish_dialog import ReleasePublishDialog
        try:
            b_guess = max(1, int(self.txt_build.text().strip() or 1) - 1)
        except ValueError:
            b_guess = int(branding.get_app_build())
        dlg = ReleasePublishDialog(
            mode="push_only",
            data_manager=self.data_manager,
            dist_dir=Path(self.txt_dist_dir.text().strip()) if self.txt_dist_dir.text().strip() else None,
            version=self.txt_ver.text().strip() or str(branding.APP_VERSION),
            build_number=b_guess,
            parent=self,
        )
        dlg.exec()
        self.refresh_all()

    def _activate_release_id(self, rid: int, ver: str) -> None:
        if self.db is None:
            return
        res = QMessageBox.question(
            self,
            tr("settings.updates.confirm_activate_title"),
            tr("settings.updates.confirm_activate_msg", version=ver),
            QMessageBox.Yes | QMessageBox.No,
        )
        if res != QMessageBox.Yes:
            return
        mf = activate_release(self.db, rid, storage_dir=get_update_storage_dir())
        if mf:
            QMessageBox.information(self, tr("common.done"), tr("settings.updates.msg_activated", version=ver))
            self.refresh_all()

    def _compute_next_build_number(self, releases=None) -> int:
        highest = int(branding.get_app_build())
        try:
            from database.update_manager import load_latest_manifest_from_disk
            disk = load_latest_manifest_from_disk(get_update_storage_dir())
            if isinstance(disk, dict):
                highest = max(highest, int(disk.get("build_number") or 0))
        except Exception:
            pass
        if releases is not None:
            for r in releases:
                highest = max(highest, int(r.get("build_number") or 0))
        elif self.db is not None:
            try:
                rels = list_releases(self.db, brand_key=branding.get_brand_key(), limit=5)
                for r in rels or []:
                    highest = max(highest, int(r.get("build_number") or 0))
            except Exception:
                pass
        return highest + 1

    def refresh_all(self) -> None:
        if not self._is_server:
            return
        db = self.db
        need_schema = (db is not None) and (not self._schema_ensured)
        brand_key = branding.get_brand_key()
        app_build = int(branding.get_app_build())
        storage_dir = get_update_storage_dir()
        static_ips = list(get_update_client_ips())

        def _fetch():
            # Single App_Releases fetch used for both releases table AND next build number!
            # (list_releases / list_terminals handle schema initialization internally.)
            rels = []
            if db is not None:
                try:
                    rels = list(list_releases(db, brand_key=brand_key, limit=20) or [])
                except Exception:
                    rels = []
            schema_done = db is not None

            highest = app_build
            try:
                from database.update_manager import load_latest_manifest_from_disk
                disk = load_latest_manifest_from_disk(storage_dir)
                if isinstance(disk, dict):
                    highest = max(highest, int(disk.get("build_number") or 0))
            except Exception:
                pass
            for r in rels:
                highest = max(highest, int(r.get("build_number") or 0))
            next_build = highest + 1

            terms = []
            if db is not None:
                try:
                    terms = list(list_terminals(db) or [])
                except Exception:
                    terms = []

            return {
                "schema_done": schema_done,
                "next_build": next_build,
                "terms": terms,
                "rels": rels,
                "static_ips": static_ips,
            }

        def _on_success(payload):
            if not isinstance(payload, dict):
                return
            if payload.get("schema_done"):
                self._schema_ensured = True
            if hasattr(self, "txt_build"):
                self.txt_build.setText(str(payload.get("next_build", app_build + 1)))
            if db is None:
                return

            terms = list(payload.get("terms") or [])
            seen_ips = {str(t.get("IP_Address") or "").strip() for t in terms if t.get("IP_Address")}
            for cip in payload.get("static_ips") or []:
                if cip not in seen_ips:
                    terms.append({
                        "Terminal_Code": cip,
                        "Terminal_Name": tr("settings.updates.client_default_name"),
                        "IP_Address": cip,
                        "Current_Version": "—",
                        "Current_Build": 0,
                        "Update_Status": "WAITING",
                        "Progress_Pct": 0,
                        "Last_Seen_At": tr("settings.updates.not_connected_yet"),
                        "Last_Error": "",
                    })

            self.tbl_terminals.setRowCount(len(terms))
            for i, t in enumerate(terms):
                st_raw = str(t.get("Update_Status") or "UP_TO_DATE").upper()
                st_entry = _STATUS_STYLE.get(st_raw)
                if st_entry:
                    st_key, bg_h, fg_h = st_entry
                    st_txt = tr(st_key)
                else:
                    st_txt, bg_h, fg_h = st_raw, "#F1F5F9", "#334155"
                ver_txt = f"{t.get('Current_Version') or '—'} (b{t.get('Current_Build') or 0})"
                last_info = str(t.get("Last_Seen_At") or "")[:19]
                if t.get("Last_Error"):
                    last_info += f" — ⚠️ {t.get('Last_Error')}"

                vals = (
                    str(t.get("Terminal_Code") or ""),
                    str(t.get("Terminal_Name") or ""),
                    str(t.get("IP_Address") or "—"),
                    ver_txt,
                    st_txt,
                    f"{int(t.get('Progress_Pct') or 0)}%",
                    last_info,
                )
                for c, val in enumerate(vals):
                    it = QTableWidgetItem(val)
                    if c == 4:
                        it.setBackground(QColor(bg_h))
                        it.setForeground(QColor(fg_h))
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                        it.setTextAlignment(Qt.AlignCenter)
                    elif c in (0, 2, 3, 5):
                        it.setTextAlignment(Qt.AlignCenter)
                    self.tbl_terminals.setItem(i, c, it)

            rels = list(payload.get("rels") or [])
            self.tbl_releases.setRowCount(len(rels))
            for i, r in enumerate(rels):
                sz_mb = float(r.get("file_size_bytes") or 0) / (1024 * 1024)
                is_act = bool(r.get("is_active"))
                ver_s = f"{r.get('version')} (b{r.get('build_number')})"
                meta_s = tr("settings.updates.release_active_badge") if is_act else tr("settings.updates.release_archive_badge")
                if r.get("is_mandatory"):
                    meta_s += tr("settings.updates.release_mandatory_suffix")
                if r.get("release_notes"):
                    meta_s += f" — {r.get('release_notes')}"
                self.tbl_releases.setItem(i, 0, QTableWidgetItem(ver_s))
                self.tbl_releases.setItem(i, 1, QTableWidgetItem(f"{sz_mb:.1f} MB"))
                self.tbl_releases.setItem(i, 2, QTableWidgetItem(str(r.get("internal_file_count") or 0)))
                self.tbl_releases.setItem(i, 3, QTableWidgetItem(f"{str(r.get('published_at') or '')[:16]} • {r.get('published_by') or ''}"))
                it_m = QTableWidgetItem(meta_s)
                if is_act:
                    it_m.setForeground(QColor("#065F46"))
                    f = it_m.font()
                    f.setBold(True)
                    it_m.setFont(f)
                self.tbl_releases.setItem(i, 4, it_m)

                if is_act:
                    lbl_a = QLabel(tr("settings.updates.release_active_cell"))
                    lbl_a.setAlignment(Qt.AlignCenter)
                    lbl_a.setStyleSheet("color:#065F46; font-weight:800;")
                    self.tbl_releases.setCellWidget(i, 5, lbl_a)
                else:
                    btn_act = QPushButton(tr("settings.updates.btn_activate_release"))
                    btn_act.setFixedHeight(28)
                    btn_act.setCursor(Qt.PointingHandCursor)
                    rid = int(r.get("release_id") or 0)
                    btn_act.clicked.connect(lambda _=False, _rid=rid, _v=ver_s: self._activate_release_id(_rid, _v))
                    self.tbl_releases.setCellWidget(i, 5, btn_act)

        def _on_error(exc):
            logger.error("Error refreshing updates tab: %s", exc, exc_info=True)

        run_async(
            self,
            "updates_refresh",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )
