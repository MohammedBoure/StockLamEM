# ui/widgets/reclamation/reclamation_tab.py

import logging
import time
import shiboken6
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTableWidget, QHeaderView, 
                               QTableWidgetItem, QMessageBox, QLabel, QHBoxLayout, QPushButton,
                               QAbstractItemView, QDateEdit, QFrame)
from PySide6.QtCore import Qt, QDate, QTimer
from PySide6.QtGui import QColor, QBrush, QFont
import qtawesome as qta

from .reclamation_dialog import ReclamationDialog
from i18n import get_translator, is_rtl, tr
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)

class ReclamationTab(QWidget):
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self._ui_ready = False
        self._show_load_pending = False
        self._last_load_started = 0.0
        self._cached_data = []
        self._cached_start = ""
        self._cached_end = ""
        self.init_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        
        # Toolbar
        top_frame = QFrame()
        top_frame.setObjectName("ReclamationTopToolbar")
        top_frame.setStyleSheet(
            "QFrame#ReclamationTopToolbar { background-color: #FFFFFF; border: none; border-bottom: 1px solid #E2E8F0; }"
            "QFrame#ReclamationTopToolbar QLabel { border: none; background: transparent; }"
        )
        top_layout = QHBoxLayout(top_frame)
        top_layout.setContentsMargins(10, 5, 10, 5)
        
        # --- [جديد] إضافة حقول النطاق التاريخي ---
        self.date_from = QDateEdit(QDate.currentDate().addMonths(-3)) # الافتراضي: آخر 3 أشهر
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.dateChanged.connect(self.load_data)

        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.dateChanged.connect(self.load_data)
        # -----------------------------------------

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(qta.icon("fa5s.sync-alt"))
        self.btn_refresh.clicked.connect(self.load_data)
        
        top_layout.addStretch()
        
        # إضافة الفلاتر للتخطيط
        self.lbl_from = QLabel()
        self.lbl_to = QLabel()
        top_layout.addWidget(self.lbl_from)
        top_layout.addWidget(self.date_from)
        top_layout.addWidget(self.lbl_to)
        top_layout.addWidget(self.date_to)
        top_layout.addSpacing(10)
        
        top_layout.addWidget(self.btn_refresh)
        layout.addWidget(top_frame)

        # Table
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        
        # منع التعديل المباشر عند النقر المزدوج
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers) 
        
        self.table.doubleClicked.connect(self.open_details)
        
        layout.addWidget(self.table)
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        self._ui_ready = True
        if is_sync_test_mode():
            self.load_data()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_from.setText(tr("reclamation.tab.lbl_from"))
        self.lbl_to.setText(tr("reclamation.tab.lbl_to"))
        self.btn_refresh.setText(tr("reclamation.tab.btn_refresh"))

        headers = get_translator().t("reclamation.tab.headers")
        if isinstance(headers, list) and len(headers) == 5:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels(["ID (BR)", "Fournisseur", "Date", "Type Problème", "Statut"])

        if self._ui_ready:
            self._render_table()

    def showEvent(self, event):
        super().showEvent(event)
        self._request_show_load()

    def _request_show_load(self):
        if is_sync_test_mode():
            if (time.monotonic() - self._last_load_started) >= 0.25:
                self.load_data()
            return
        if not self._show_load_pending:
            self._show_load_pending = True
            QTimer.singleShot(0, self._run_deferred_show_load)

    def _run_deferred_show_load(self):
        self._show_load_pending = False
        if not shiboken6.isValid(self) or not self.isVisible():
            return
        if (time.monotonic() - self._last_load_started) >= 0.25:
            self.load_data()

    def load_data(self):
        self._last_load_started = time.monotonic()
        reception_mgr = getattr(self.manager, "reception", None)
        if not reception_mgr or not hasattr(reception_mgr, "get_receptions_with_issues"):
            return

        start_date_str = self.date_from.date().toString("yyyy-MM-dd")
        end_date_str = self.date_to.date().toString("yyyy-MM-dd")

        def _fetch():
            return reception_mgr.get_receptions_with_issues() or []

        def _on_success(data):
            self._cached_data = list(data or [])
            self._cached_start = start_date_str
            self._cached_end = end_date_str
            self._render_table()

        def _on_error(exc):
            logging.error(f"Error loading reclamations: {exc}")

        run_async(
            self,
            "reclamations",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _render_table(self):
        self.table.setSortingEnabled(False)
        try:
            self.table.setRowCount(0)
            start_date_str = self._cached_start or self.date_from.date().toString("yyyy-MM-dd")
            end_date_str = self._cached_end or self.date_to.date().toString("yyyy-MM-dd")

            for item in self._cached_data:
                raw_date = str(item.get("Reception_Date", ""))
                display_date = raw_date[:10]
                if not (start_date_str <= display_date <= end_date_str):
                    continue

                header_note = str(item.get("Variance_Notes") or "").strip()
                if header_note.lower() in ("none", "null"):
                    header_note = ""

                prod_issues = item.get("Product_Issues_Count", 0)
                issue_desc = []
                if header_note:
                    issue_desc.append(tr("reclamation.tab.issue_invoice_bl"))
                if prod_issues > 0:
                    issue_desc.append(tr("reclamation.tab.issue_products_count", count=prod_issues))
                if not issue_desc:
                    continue

                row = self.table.rowCount()
                self.table.insertRow(row)

                final_issue = " + ".join(issue_desc)
                self.table.setItem(row, 0, QTableWidgetItem(str(item["BR_ID"])))
                self.table.setItem(row, 1, QTableWidgetItem(item.get("Supplier_Name", "")))
                self.table.setItem(row, 2, QTableWidgetItem(display_date))

                item_issue = QTableWidgetItem(final_issue)
                item_issue.setForeground(QBrush(QColor("#c0392b")))
                item_issue.setFont(QFont("Arial", 9, QFont.Bold))
                self.table.setItem(row, 3, item_issue)

                self.table.setItem(row, 4, QTableWidgetItem(item.get("Status", "")))
                self.table.item(row, 0).setData(Qt.UserRole, item["BR_ID"])
        finally:
            self.table.setSortingEnabled(True)

    def open_details(self):
        row = self.table.currentRow()
        if row < 0: return
        
        br_id = self.table.item(row, 0).data(Qt.UserRole)
        
        try:
            full_data = self.manager.reception.get_reception_details(br_id)
            if not full_data:
                raise ValueError(tr("reclamation.tab.error_data_not_found"))

            # تمرير المدير (manager) للنافذة لتمكين الحفظ
            dialog = ReclamationDialog(full_data, self.manager, self)
            dialog.exec()
            
            # تحديث الجدول بعد الإغلاق
            self.load_data()
            
        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), tr("reclamation.tab.error_open_details", error=e))
