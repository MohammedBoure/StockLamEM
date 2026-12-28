# ui/widgets/settings/updates_tab.py
# -*- coding: utf-8 -*-
"""Settings tab for StockLam LAN Auto-Updater (Server release publishing + Client fleet monitoring)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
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
    request_force_push_all,
)
from i18n import is_rtl
from updater.config import (
    get_terminal_identity,
    get_update_server_url,
    get_update_storage_dir,
    is_update_server,
)

logger = logging.getLogger("StockLam.UpdatesTab")

_STATUS_STYLE = {
    "UP_TO_DATE": ("✅ محدّث", "#DCFCE7", "#065F46"),
    "UPDATED": ("✅ تم التحديث", "#DCFCE7", "#065F46"),
    "AVAILABLE": ("🆕 تحديث متوفر", "#FEF3C7", "#92400E"),
    "DOWNLOADING": ("⬇️ جاري التحميل", "#E0F2FE", "#0C4A6E"),
    "VERIFYING": ("🔍 جاري التحقق", "#E0F2FE", "#0C4A6E"),
    "READY": ("📦 جاهز لإعادة التشغيل", "#CCFBF1", "#115E59"),
    "APPLYING": ("🔄 جاري التطبيق", "#EDE9FE", "#5B21B6"),
    "FAILED": ("❌ فشل التحديث", "#FEE2E2", "#991B1B"),
    "FAILED_ROLLED_BACK": ("↩️ رجع للنسخة السابقة", "#FEF2F2", "#B91C1C"),
}


class _PublishWorker(QThread):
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
            )
            self.finished_ok.emit(manifest)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdatesTab(QWidget):
    """Unified Network Auto-Update Console inside Settings."""

    def __init__(self, data_manager: Any = None, current_user: Optional[Dict[str, Any]] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.current_user = current_user or getattr(data_manager, "current_user", None) or {}
        self._pub_worker: Optional[_PublishWorker] = None
        if self.db is not None:
            ensure_update_schema(self.db)

        self._build_ui()
        self.refresh_all()

        self._timer = QTimer(self)
        self._timer.setInterval(8000)
        self._timer.timeout.connect(self._auto_refresh)
        self._timer.start()

    def _auto_refresh(self) -> None:
        if self.isVisible():
            self.refresh_all()

    def _build_ui(self) -> None:
        if is_rtl():
            self.setLayoutDirection(Qt.RightToLeft)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # 1. Current PC Info Card
        info_card = QFrame()
        info_card.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        ig = QGridLayout(info_card)
        ig.setContentsMargins(14, 10, 14, 10)
        ig.setHorizontalSpacing(18)
        ig.setVerticalSpacing(6)

        t_code, t_name = get_terminal_identity()
        role_txt = "🖥️ السيرفر الرئيسي (ناشر التحديثات)" if is_update_server() else "💻 جهاز Client (مستقبل للتحديثات)"
        srv_url = get_update_server_url() or "— (السيرفر المحلي أو غير محدد)"
        cur_ver = f"{branding.APP_VERSION} (build {branding.get_app_build()})"

        lbl_t = QLabel("🔄 نظام التحديث الأوتوماتيكي عبر الشبكة المحلية (StockLam.exe + _internal)")
        lbl_t.setStyleSheet("font-size:14px; font-weight:900; color:#0F766E;")
        ig.addWidget(lbl_t, 0, 0, 1, 4)

        for col_i, (k, v) in enumerate((
            ("الإصدار الحالي:", cur_ver),
            ("المحطة:", f"{t_code} — {t_name}"),
            ("الدور:", role_txt),
            ("السيرفر:", srv_url),
        )):
            lk = QLabel(k)
            lk.setStyleSheet("font-size:11.5px; font-weight:700; color:#64748B;")
            lv = QLabel(v)
            lv.setStyleSheet("font-size:12.5px; font-weight:800; color:#0F172A;")
            ig.addWidget(lk, 1, col_i)
            ig.addWidget(lv, 2, col_i)

        btn_row_client = QHBoxLayout()
        self.btn_check_now = QPushButton("🔍 فحص التحديثات الآن")
        self.btn_check_now.setFixedHeight(34)
        self.btn_check_now.setCursor(Qt.PointingHandCursor)
        self.btn_check_now.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; padding:0 14px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_check_now.clicked.connect(self._on_client_check)
        btn_row_client.addWidget(self.btn_check_now)

        self.lbl_client_status = QLabel("")
        self.lbl_client_status.setStyleSheet("font-size:12px; font-weight:700; color:#334155;")
        btn_row_client.addWidget(self.lbl_client_status, 1)

        btn_refresh = QPushButton("↻ تحديث الجداول")
        btn_refresh.setFixedHeight(34)
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.clicked.connect(self.refresh_all)
        btn_row_client.addWidget(btn_refresh)
        ig.addLayout(btn_row_client, 3, 0, 1, 4)
        root.addWidget(info_card)

        # 2. Admin Publisher Card
        pub_card = QFrame()
        pub_card.setStyleSheet(
            "QFrame { background:#F8FAFC; border:1.5px solid #99F6E4; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        pl = QVBoxLayout(pub_card)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.setSpacing(8)

        lbl_pub = QLabel("📦 نشر تحديث جديد من السيرفر الرئيسي (تغليف StockLam.exe + _internal فقط — يحمي .env والملفات)")
        lbl_pub.setStyleSheet("font-size:13px; font-weight:900; color:#0F766E;")
        pl.addWidget(lbl_pub)

        row_fields = QHBoxLayout()
        row_fields.setSpacing(8)

        default_dist = str(Path(".") / "dist" / branding.get_exe_name())
        self.txt_dist_dir = QLineEdit(default_dist)
        self.txt_dist_dir.setPlaceholderText("مسار مجلد dist/StockLam")
        self.txt_dist_dir.setFixedHeight(34)
        row_fields.addWidget(QLabel("مجلد البناء:"))
        row_fields.addWidget(self.txt_dist_dir, 2)

        btn_browse = QPushButton("📂 استعراض")
        btn_browse.setFixedHeight(34)
        btn_browse.clicked.connect(self._browse_dist)
        row_fields.addWidget(btn_browse)

        self.txt_ver = QLineEdit(str(branding.APP_VERSION))
        self.txt_ver.setFixedHeight(34)
        self.txt_ver.setFixedWidth(95)
        row_fields.addWidget(QLabel("الإصدار:"))
        row_fields.addWidget(self.txt_ver)

        self.txt_build = QLineEdit(str(int(branding.get_app_build()) + 1))
        self.txt_build.setFixedHeight(34)
        self.txt_build.setFixedWidth(65)
        row_fields.addWidget(QLabel("Build:"))
        row_fields.addWidget(self.txt_build)
        pl.addLayout(row_fields)

        row_notes = QHBoxLayout()
        row_notes.setSpacing(8)
        self.txt_notes = QLineEdit()
        self.txt_notes.setPlaceholderText("ملاحظات الإصدار (مثال: إصلاحات الجولات وتحسين السرعة)...")
        self.txt_notes.setFixedHeight(34)
        row_notes.addWidget(self.txt_notes, 1)

        self.chk_mandatory = QCheckBox("إجباري (عدّاد 60ث)")
        self.chk_mandatory.setStyleSheet("font-weight:800; color:#991B1B;")
        row_notes.addWidget(self.chk_mandatory)

        self.btn_publish = QPushButton("📦 تغليف ونشر التحديث")
        self.btn_publish.setFixedHeight(36)
        self.btn_publish.setCursor(Qt.PointingHandCursor)
        self.btn_publish.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; padding:0 14px; font-weight:900; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        self.btn_publish.clicked.connect(self._on_publish_clicked)
        row_notes.addWidget(self.btn_publish)

        self.btn_force_push = QPushButton("🚀 إرسال الآن لكل الأجهزة")
        self.btn_force_push.setFixedHeight(36)
        self.btn_force_push.setCursor(Qt.PointingHandCursor)
        self.btn_force_push.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:7px; padding:0 14px; font-weight:900; }"
            "QPushButton:hover { background:#B91C1C; }"
        )
        self.btn_force_push.clicked.connect(self._on_force_push_all)
        row_notes.addWidget(self.btn_force_push)
        pl.addLayout(row_notes)

        self.pub_progress = QProgressBar()
        self.pub_progress.setRange(0, 100)
        self.pub_progress.setFixedHeight(18)
        self.pub_progress.setVisible(False)
        pl.addWidget(self.pub_progress)
        root.addWidget(pub_card)

        # 3. Fleet Terminals Table
        lbl_fleet = QLabel("🖥️ حالة الأجهزة المتصلة (Client Terminals)")
        lbl_fleet.setStyleSheet("font-size:13px; font-weight:900; color:#0F172A;")
        root.addWidget(lbl_fleet)

        self.tbl_terminals = QTableWidget(0, 7)
        self.tbl_terminals.setHorizontalHeaderLabels([
            "رمز المحطة", "الاسم", "IP", "الإصدار الحالي", "حالة التحديث", "التقدّم", "آخر ظهور / خطأ"
        ])
        self.tbl_terminals.verticalHeader().setVisible(False)
        self.tbl_terminals.verticalHeader().setDefaultSectionSize(34)
        self.tbl_terminals.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_terminals.setSelectionBehavior(QAbstractItemView.SelectRows)
        th = self.tbl_terminals.horizontalHeader()
        for i in range(6):
            th.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        th.setSectionResizeMode(6, QHeaderView.Stretch)
        root.addWidget(self.tbl_terminals, 1)

        # 4. Releases History Table (with instant rollback)
        lbl_rel = QLabel("📚 سجل الإصدارات المنشورة (يمكنك التراجع وتفعيل أي إصدار سابق بضغطة زر)")
        lbl_rel.setStyleSheet("font-size:13px; font-weight:900; color:#0F172A;")
        root.addWidget(lbl_rel)

        self.tbl_releases = QTableWidget(0, 6)
        self.tbl_releases.setHorizontalHeaderLabels([
            "الإصدار", "الحجم", "ملفات _internal", "التاريخ والناشر", "الحالة / ملاحظات", "إجراء"
        ])
        self.tbl_releases.verticalHeader().setVisible(False)
        self.tbl_releases.verticalHeader().setDefaultSectionSize(36)
        self.tbl_releases.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_releases.setSelectionBehavior(QAbstractItemView.SelectRows)
        rh = self.tbl_releases.horizontalHeader()
        for i in (0, 1, 2, 5):
            rh.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        rh.setSectionResizeMode(4, QHeaderView.Stretch)
        root.addWidget(self.tbl_releases, 1)

    def _browse_dist(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "اختر مجلد dist/StockLam", self.txt_dist_dir.text().strip() or ".")
        if chosen:
            self.txt_dist_dir.setText(chosen)

    def _on_client_check(self) -> None:
        mw = self.window()
        ctrl = getattr(mw, "update_controller", None)
        if ctrl is not None:
            ctrl.check_now(force_manual=True)
            self.lbl_client_status.setText("⏳ جاري فحص السيرفر...")
        else:
            QMessageBox.information(self, "تحديثات", "مدير التحديث غير مفعّل في هذه الجلسة.")

    def _on_publish_clicked(self) -> None:
        if self._pub_worker and self._pub_worker.isRunning():
            return
        dist_p = Path(self.txt_dist_dir.text().strip())
        if not dist_p.is_dir():
            QMessageBox.warning(self, "خطأ", f"مجلد البناء غير موجود:\n{dist_p}")
            return
        ver = self.txt_ver.text().strip()
        try:
            bld = int(self.txt_build.text().strip())
        except ValueError:
            QMessageBox.warning(self, "خطأ", "رقم Build يجب أن يكون عدداً صحيحاً.")
            return
        notes = self.txt_notes.text().strip()
        mandatory = self.chk_mandatory.isChecked()
        pub_by = str(self.current_user.get("Username") or self.current_user.get("Full_Name") or "admin")

        self.btn_publish.setEnabled(False)
        self.pub_progress.setValue(0)
        self.pub_progress.setVisible(True)
        self._pub_worker = _PublishWorker(
            dist_dir=dist_p,
            version=ver,
            build_number=bld,
            notes=notes,
            mandatory=mandatory,
            published_by=pub_by,
            db=self.db,
            parent=self,
        )
        self._pub_worker.progress.connect(lambda p, m: (self.pub_progress.setValue(p), self.pub_progress.setFormat(f"%p% — {m}")))
        self._pub_worker.finished_ok.connect(self._on_publish_ok)
        self._pub_worker.failed.connect(self._on_publish_fail)
        self._pub_worker.start()

    def _on_publish_ok(self, manifest: Dict[str, Any]) -> None:
        self.btn_publish.setEnabled(True)
        self.pub_progress.setVisible(False)
        size_mb = float(manifest.get("file_size_bytes") or 0) / (1024 * 1024)
        self.txt_build.setText(str(int(manifest.get("build_number") or 1) + 1))
        QMessageBox.information(
            self,
            "تم النشر",
            f"✅ تم تغليف ونشر الإصدار {manifest.get('version')} (b{manifest.get('build_number')})\n"
            f"• الحجم المضغوط: {size_mb:.1f} MB\n"
            f"• عدد ملفات _internal: {manifest.get('internal_file_count')}\n"
            f"• تم إرسال إشعار فوري لجميع أجهزة الشبكة!",
        )
        self.refresh_all()

    def _on_publish_fail(self, err: str) -> None:
        self.btn_publish.setEnabled(True)
        self.pub_progress.setVisible(False)
        QMessageBox.critical(self, "فشل النشر", f"تعذر تغليف أو نشر التحديث:\n{err}")

    def _on_force_push_all(self) -> None:
        if self.db is None:
            return
        reply = QMessageBox.question(
            self,
            "تأكيد الإرسال الإجباري",
            "هل تريد دفع آخر إصدار مفعّل فوراً إلى جميع الأجهزة المتصلة على الشبكة؟",
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply != QMessageBox.Yes:
            return
        brand = branding.get_brand_key()
        flagged = request_force_push_all(self.db, brand_key=brand)
        try:
            from api.discovery import broadcast_update_notification
            from database.update_manager import get_active_release
            from updater.config import get_env_config
            rel = get_active_release(self.db, brand_key=brand)
            cfg = get_env_config()
            if rel:
                broadcast_update_notification(
                    api_port=int(cfg.get("INVENTORY_MOBILE_API_PORT") or 8787),
                    version=str(rel.get("version") or ""),
                    build_number=int(rel.get("build_number") or 0),
                    force=True,
                    discovery_port=int(cfg.get("INVENTORY_MOBILE_DISCOVERY_PORT") or 8788),
                )
        except Exception:
            pass
        QMessageBox.information(self, "تم الإرسال", f"🚀 تم إرسال أمر التحديث الفوري لـ {flagged} محطة.")
        self.refresh_all()

    def _activate_release_id(self, rid: int, ver: str) -> None:
        if self.db is None:
            return
        res = QMessageBox.question(
            self,
            "تفعيل / تراجع لإصدار",
            f"هل تريد تفعيل الإصدار {ver} ليصبح هو الإصدار النشط لجميع الأجهزة؟",
            QMessageBox.Yes | QMessageBox.No,
        )
        if res != QMessageBox.Yes:
            return
        mf = activate_release(self.db, rid, storage_dir=get_update_storage_dir())
        if mf:
            QMessageBox.information(self, "تم", f"تم تفعيل الإصدار {ver}.")
            self.refresh_all()

    def refresh_all(self) -> None:
        if self.db is None:
            return
        try:
            terms = list_terminals(self.db)
        except Exception:
            terms = []
        self.tbl_terminals.setRowCount(len(terms))
        for i, t in enumerate(terms):
            st_raw = str(t.get("Update_Status") or "UP_TO_DATE").upper()
            st_txt, bg_h, fg_h = _STATUS_STYLE.get(st_raw, (st_raw, "#F1F5F9", "#334155"))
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

        try:
            rels = list_releases(self.db, brand_key=branding.get_brand_key(), limit=20)
        except Exception:
            rels = []
        self.tbl_releases.setRowCount(len(rels))
        for i, r in enumerate(rels):
            sz_mb = float(r.get("file_size_bytes") or 0) / (1024 * 1024)
            is_act = bool(r.get("is_active"))
            ver_s = f"{r.get('version')} (b{r.get('build_number')})"
            meta_s = ("🟢 نشط حالياً" if is_act else "أرشيف")
            if r.get("is_mandatory"):
                meta_s += " • إجباري"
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
                lbl_a = QLabel("النشط")
                lbl_a.setAlignment(Qt.AlignCenter)
                lbl_a.setStyleSheet("color:#065F46; font-weight:800;")
                self.tbl_releases.setCellWidget(i, 5, lbl_a)
            else:
                btn_act = QPushButton("↩️ تفعيل")
                btn_act.setFixedHeight(28)
                btn_act.setCursor(Qt.PointingHandCursor)
                rid = int(r.get("release_id") or 0)
                btn_act.clicked.connect(lambda _=False, _rid=rid, _v=ver_s: self._activate_release_id(_rid, _v))
                self.tbl_releases.setCellWidget(i, 5, btn_act)
