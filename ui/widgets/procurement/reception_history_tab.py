# ui/widgets/procurement/reception_history_tab.py

import os
import time
import logging
import traceback
from datetime import datetime
import shiboken6
from PySide6.QtWidgets import (
                               QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, QFrame, QMenu,
                               QTableWidgetItem, QHeaderView, QPushButton, QLineEdit,
                               QInputDialog, QMessageBox, QLabel, QFileDialog, QDateEdit,
                               QComboBox, QSizePolicy,
)
from PySide6.QtGui import QAction
from PySide6.QtCore import Qt, QDate, QTimer
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from ui.widgets.flow_layout import FlowLayout

# --- ReportLab Imports for PDF ---
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors, utils
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image
    from reportlab.lib.units import cm
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False

from .reception_dialog import ReceptionDialog
from ui.formatting import format_money, _to_decimal
from ui.widgets.settings.pdf.pdf_stamp import SignatureFooter, get_active_stamp
from ui.widgets.settings.pdf.pdf_document_service import (
    build_document_header, build_info_card, doc_tr, format_doc_money, get_doc_metrics,
    has_top_banner, make_doc_styles, make_modern_table_style, make_paragraph,
    make_stamp_header_drawer, resolve_pdf_preferences, rtl_row, rtl_widths,
    sanitize_barcode_value, scale_widths,
)
from i18n import get_translator, is_rtl, tr

class NumericTableWidgetItem(QTableWidgetItem):
    def __lt__(self, other):
        if other is None:
            return False
        v1 = self.data(Qt.UserRole)
        v2 = other.data(Qt.UserRole)
        if v1 is not None and v2 is not None:
            try:
                return float(v1) < float(v2)
            except (ValueError, TypeError):
                pass
        return super().__lt__(other)

class ReceptionHistoryTab(QWidget):
    """
    تبويب يعرض سجل جميع عمليات الاستلام المكتملة.
    """
    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self._ui_ready = False
        self._product_filter_id = None
        self._product_filter_name = ""
        self._suppliers_loaded = False
        self._suppliers_loading = False
        self._show_load_pending = False
        self._last_load_started = 0.0
        self._cached_rows = []
        self.init_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def showEvent(self, event):
        super().showEvent(event)
        self._request_show_load()

    def _request_show_load(self):
        if is_sync_test_mode():
            if not self._suppliers_loaded and not self._suppliers_loading:
                self.load_suppliers()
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
        if not self._suppliers_loaded and not self._suppliers_loading:
            self.load_suppliers()
        if (time.monotonic() - self._last_load_started) >= 0.25:
            self.load_data()

    def _on_search_text_changed(self):
        if is_sync_test_mode():
            self.load_data()
        else:
            self._search_timer.start()

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # --- Toolbar ---
        toolbar = FlowLayout(margin=0, h_spacing=8, v_spacing=6)
        
        self.lbl_date = QLabel()
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setMinimumWidth(128)
        current_date = QDate.currentDate()
        self.date_from.setDate(QDate(current_date.year(), current_date.month(), 1))
        self.date_from.dateChanged.connect(self.load_data)

        self.lbl_to = QLabel()
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setMinimumWidth(128)
        self.date_to.setDate(current_date)
        self.date_to.dateChanged.connect(self.load_data)

        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS
        self.search_input = QLineEdit()
        self.search_input.setMinimumWidth(160)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self.load_data)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        
        # --- [جديد] فلتر الموردين ---
        self.supplier_filter = QComboBox()
        self.supplier_filter.setMinimumWidth(160)
        self.supplier_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.supplier_filter.addItem("", None)
        self.supplier_filter.currentTextChanged.connect(self.load_data)
        # -----------------------------

        self.status_filter = QComboBox()
        self.status_filter.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        from ui.icons import get_duotone_icon
        self._status_filter_items = [
            ("procurement.reception_history.status_all", "ALL", "filter"),
            ("procurement.reception_history.status_completed", "Terminée", "kpi_recovered"),
            ("procurement.reception_history.status_variance", "Variance détectée", "alert_warning"),
            ("procurement.reception_history.status_pending_audit", "Pending Audit", "kpi_overdue"),
            ("procurement.reception_history.status_with_notes", "Avec notes", "statement"),
        ]
        for key, code, st_ic in self._status_filter_items:
            self.status_filter.addItem(get_duotone_icon(st_ic, 15), tr(key), code)
        self.status_filter.currentTextChanged.connect(self.load_data)
        
        from ui.icons import apply_button_icon
        self.btn_refresh = QPushButton()
        apply_button_icon(self.btn_refresh, "refresh", 15)
        self.btn_refresh.setMinimumHeight(34)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_data)

        self.btn_new_direct_bl = QPushButton()
        apply_button_icon(self.btn_new_direct_bl, "plus_white", 15)
        self.btn_new_direct_bl.setMinimumHeight(34)
        self.btn_new_direct_bl.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_new_direct_bl.clicked.connect(self.create_direct_reception)
        
        self.btn_edit = QPushButton()
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.edit_reception)

        self.btn_pdf = QPushButton()
        apply_button_icon(self.btn_pdf, "pdf_doc", 15)
        self.btn_pdf.setMinimumHeight(34)
        self.btn_pdf.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_pdf.clicked.connect(self.export_reception_pdf)
        
        dates_wrap = QWidget()
        dates_wrap.setStyleSheet("background: transparent;")
        dw_lay = QHBoxLayout(dates_wrap)
        dw_lay.setContentsMargins(0, 0, 0, 0)
        dw_lay.setSpacing(6)
        dw_lay.addWidget(self.lbl_date)
        dw_lay.addWidget(self.date_from)
        dw_lay.addWidget(self.lbl_to)
        dw_lay.addWidget(self.date_to)

        toolbar.addWidget(dates_wrap)
        toolbar.addWidget(self.search_input)
        toolbar.addWidget(self.supplier_filter) # إضافة الفلتر هنا
        toolbar.addWidget(self.status_filter)
        toolbar.addWidget(self.btn_refresh)
        toolbar.addWidget(self.btn_new_direct_bl)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_pdf)
        
        layout.addLayout(toolbar)

        # --- شريط تنبيه فلترة منتج محدد ---
        self.product_filter_bar = QFrame()
        self.product_filter_bar.setStyleSheet(
            "QFrame { background: #E6F4F1; border: 1px solid #99F6E4; border-radius: 6px; padding: 4px 10px; }"
        )
        pfb_lay = QHBoxLayout(self.product_filter_bar)
        pfb_lay.setContentsMargins(8, 4, 8, 4)
        pfb_lay.setSpacing(10)
        self.lbl_product_filter = QLabel()
        self.lbl_product_filter.setStyleSheet("font-weight: 700; color: #0F766E; border: none; background: transparent;")
        self.btn_clear_product_filter = QPushButton()
        self.btn_clear_product_filter.setCursor(Qt.PointingHandCursor)
        self.btn_clear_product_filter.setMinimumHeight(26)
        self.btn_clear_product_filter.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_clear_product_filter.clicked.connect(self.clear_product_filter)
        pfb_lay.addWidget(self.lbl_product_filter, 1)
        pfb_lay.addWidget(self.btn_clear_product_filter)
        self.product_filter_bar.setVisible(False)
        layout.addWidget(self.product_filter_bar)

        # --- Table ---
        self.table = QTableWidget()
        self.table.setColumnCount(9)
        self.table.setColumnHidden(5, True)  # TVA non requise dans Bons de Réceptions
        self.table.setColumnHidden(8, True)  # Origine (PO) masquée (réceptions autonomes)
        
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnHidden(0, True)
        
        # 2. تفعيل القائمة المخصصة (Right Click)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)
        
        self.table.doubleClicked.connect(self.edit_reception)
        
        layout.addWidget(self.table)
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        self._ui_ready = True
        if is_sync_test_mode():
            self.load_suppliers()
            self.load_data()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_date.setText(tr("procurement.reception_history.lbl_date"))
        self.lbl_to.setText(tr("procurement.reception_history.lbl_to"))
        self.search_input.setPlaceholderText(tr("procurement.reception_history.search_placeholder"))

        self.supplier_filter.blockSignals(True)
        if self.supplier_filter.count() > 0:
            self.supplier_filter.setItemText(0, tr("procurement.reception_history.all_suppliers"))
        self.supplier_filter.blockSignals(False)

        self.status_filter.blockSignals(True)
        for idx, (key, _code, _ic) in enumerate(self._status_filter_items):
            if idx < self.status_filter.count():
                self.status_filter.setItemText(idx, tr(key))
        self.status_filter.blockSignals(False)

        self.btn_refresh.setText(tr("procurement.reception_history.btn_refresh"))
        self.btn_new_direct_bl.setText(tr("procurement.reception_history.btn_new_direct_bl"))
        self.btn_new_direct_bl.setToolTip(tr("procurement.reception_history.btn_new_direct_bl_tooltip"))
        self.btn_edit.setText(tr("procurement.reception_history.btn_edit"))
        self.btn_pdf.setText(tr("procurement.reception_history.btn_pdf"))
        self.btn_clear_product_filter.setText(tr("procurement.reception_history.btn_clear_product_filter"))
        if self._product_filter_id:
            self.lbl_product_filter.setText(
                tr("procurement.reception_history.product_filter_banner", product=self._product_filter_name or f"#{self._product_filter_id}")
            )

        headers = get_translator().t("procurement.reception_history.headers")
        if isinstance(headers, list) and len(headers) == 9:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels([
                "ID (BR)", "Réf. Facture", "Fournisseur", "Date", "Total HT", "Total TVA", "Remise", "Total TTC", "Origine (PO)"
            ])

        if self._ui_ready:
            self._render_receptions_table(self._cached_rows)

    def load_suppliers(self):
        """تحميل قائمة الموردين في الفلتر بشكل غير متزامن."""
        sup_mgr = getattr(self.manager, "suppliers", None)
        if not sup_mgr or not hasattr(sup_mgr, "get_all_suppliers"):
            self._suppliers_loaded = True
            return
        self._suppliers_loading = True

        def _fetch():
            return sup_mgr.get_all_suppliers() or []

        def _on_success(suppliers):
            self._suppliers_loaded = True
            self._suppliers_loading = False
            prev_data = self.supplier_filter.currentData()
            self.supplier_filter.blockSignals(True)
            try:
                self.supplier_filter.clear()
                self.supplier_filter.addItem(tr("procurement.reception_history.all_suppliers"), None)
                for s in (suppliers or []):
                    self.supplier_filter.addItem(s["Supplier_Name"], s["Supplier_ID"])
                if prev_data is not None:
                    idx = self.supplier_filter.findData(prev_data)
                    if idx >= 0:
                        self.supplier_filter.setCurrentIndex(idx)
            finally:
                self.supplier_filter.blockSignals(False)

        def _on_error(exc):
            self._suppliers_loading = False
            logging.error(f"Erreur chargement fournisseurs history: {exc}")

        run_async(self, "reception_suppliers", _fetch, _on_success, on_error=_on_error)

    def open_reclamation_dialog(self):
        """فتح نافذة صغيرة لإضافة ملاحظة عامة على الاستلام"""
        row = self.table.currentRow()
        if row < 0: return
        
        item = self.table.item(row, 0)
        if not item: return
        
        # استرجاع البيانات المخزنة (التي تحتوي الآن على Variance_Notes بفضل تعديل المدير)
        reception_data = item.data(Qt.UserRole)
        br_id = reception_data.get('BR_ID')
        current_note = reception_data.get('Variance_Notes', '')
        
        # فتح مربع حوار للنصوص المتعددة الأسطر
        text, ok = QInputDialog.getMultiLineText(
            self, 
            tr("procurement.reception_history.note_dialog_title"), 
            tr("procurement.reception_history.note_dialog_prompt", br_id=br_id), 
            current_note
        )
        
        if ok:
            # استدعاء دالة التحديث الموجودة بالفعل في المدير
            if hasattr(self.manager.reception, 'update_variance_note'):
                success = self.manager.reception.update_variance_note(br_id, text.strip())
                if success:
                    QMessageBox.information(self, tr("common.success"), tr("procurement.reception_history.msg_note_saved"))
                    self.load_data() # تحديث الجدول لإظهار التغييرات (الأيقونات أو الألوان)
                else:
                    QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_note_failed"))
            else:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_note_missing_fn"))

    def show_context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid(): return

        from ui.icons import get_duotone_icon
        menu = QMenu(self)
        
        # خيار التعديل
        action_edit = QAction(get_duotone_icon("edit", 16), tr("procurement.reception_history.ctx_edit"), self)
        action_edit.triggered.connect(self.edit_reception)
        menu.addAction(action_edit)

        # [جديد] خيار إضافة/تعديل ملاحظة
        action_note = QAction(get_duotone_icon("reclamations", 16), tr("procurement.reception_history.ctx_note"), self)
        action_note.triggered.connect(self.open_reclamation_dialog)
        menu.addAction(action_note)

        menu.addSeparator()

        # خيار الـ PDF
        action_pdf = QAction(get_duotone_icon("pdf_doc", 16), tr("procurement.reception_history.ctx_pdf"), self)
        action_pdf.triggered.connect(self.export_reception_pdf)
        menu.addAction(action_pdf)

        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _create_centered_item(self, text, is_numeric=False, raw_value=None):
        if is_numeric:
            item = NumericTableWidgetItem(str(text))
            val = raw_value if raw_value is not None else float(_to_decimal(text))
            item.setData(Qt.UserRole, val)
        else:
            item = QTableWidgetItem(str(text))
        
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def _has_variance_notes(self, po_id: int) -> bool:
        try:
            with self.manager.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "SELECT COUNT(*) FROM Inventory_Batches b JOIN Reception_Log rl ON b.BR_ID = rl.BR_ID WHERE rl.PO_ID = %s AND b.Reception_Note IS NOT NULL AND b.Reception_Note != ''"
                cursor.execute(query, (po_id,))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logging.error(f"Error checking variance notes: {e}")
            return False
        
    def _has_po_notes(self, po_id: int) -> bool:
        try:
            with self.manager.db.get_db_connection() as conn:
                cursor = conn.cursor()
                query = "SELECT COUNT(*) FROM PO_Details WHERE PO_ID = %s AND Item_Note IS NOT NULL AND Item_Note != ''"
                cursor.execute(query, (po_id,))
                count = cursor.fetchone()[0]
                return count > 0
        except Exception as e:
            logging.error(f"Error checking PO notes: {e}")
            return False

    def _fetch_po_note_flags_batch(self, po_ids) -> tuple:
        """Fetch variance-note and PO-note PO_ID sets in ONE batched IN(...) query (eliminates N+1)."""
        unique_ids = sorted({int(pid) for pid in po_ids if pid is not None})
        if not unique_ids:
            return set(), set()
        db = getattr(self.manager, "db", None)
        if db is None or not hasattr(db, "get_db_connection"):
            return set(), set()
        variance_ids = set()
        po_note_ids = set()
        placeholders = ", ".join(["%s"] * len(unique_ids))
        query = (
            "SELECT DISTINCT rl.PO_ID, 'variance' AS note_kind "
            "FROM Inventory_Batches b "
            "JOIN Reception_Log rl ON b.BR_ID = rl.BR_ID "
            f"WHERE rl.PO_ID IN ({placeholders}) "
            "AND b.Reception_Note IS NOT NULL AND b.Reception_Note != '' "
            "UNION ALL "
            "SELECT DISTINCT PO_ID, 'po' AS note_kind "
            "FROM PO_Details "
            f"WHERE PO_ID IN ({placeholders}) "
            "AND Item_Note IS NOT NULL AND Item_Note != ''"
        )
        params = tuple(unique_ids) + tuple(unique_ids)
        try:
            with db.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(query, params)
                for row in (cursor.fetchall() or []):
                    pid_val, kind = row[0], row[1]
                    if pid_val is None:
                        continue
                    pid_int = int(pid_val)
                    if kind == "variance":
                        variance_ids.add(pid_int)
                    else:
                        po_note_ids.add(pid_int)
        except Exception as e:
            logging.error(f"Error batch-checking reception/PO notes: {e}")
        return variance_ids, po_note_ids

    def load_data(self):
        """
        تحميل سجل الاستلام بشكل غير متزامن مع منع التكرار وفلترة البيانات بدون استعلامات N+1.
        """
        self._last_load_started = time.monotonic()
        # Capture all widget state on the main thread before spawning worker.
        product_filter_id = self._product_filter_id
        from_date = datetime.combine(self.date_from.date().toPyDate(), datetime.min.time())
        to_date = datetime.combine(self.date_to.date().toPyDate(), datetime.max.time())
        search_txt = self.search_input.text().lower().strip()
        filter_status = self.status_filter.currentData()
        supplier_idx = self.supplier_filter.currentIndex()
        supplier_sel = self.supplier_filter.currentText()
        reception_mgr = getattr(self.manager, "reception", None)
        if reception_mgr is None:
            return

        def _fetch():
            if product_filter_id and hasattr(reception_mgr, "get_receptions_for_product"):
                receptions = reception_mgr.get_receptions_for_product(product_filter_id) or []
            else:
                receptions = reception_mgr.get_all_receptions() or []

            candidates = []
            added_ids = set()
            for reception in receptions:
                br_id = reception.get("BR_ID")
                if not br_id or br_id in added_ids:
                    continue

                r_date = reception.get("Reception_Date")
                current_r_date = None
                try:
                    if isinstance(r_date, str):
                        current_r_date = datetime.strptime(r_date[:10], "%Y-%m-%d")
                    elif hasattr(r_date, "year"):
                        current_r_date = datetime(r_date.year, r_date.month, r_date.day)
                    if current_r_date and not (from_date <= current_r_date <= to_date):
                        continue
                except Exception:
                    pass

                if supplier_idx > 0 and reception.get("Supplier_Name") != supplier_sel:
                    continue

                full_search_str = (
                    f"{br_id} {reception.get('Supplier_Name', '')} "
                    f"{reception.get('Supplier_Invoice_Ref', '')} "
                    f"{reception.get('Supplier_BL_Ref', '')} "
                    f"{reception.get('PO_ID', '')}"
                ).lower()
                if search_txt and search_txt not in full_search_str:
                    continue

                added_ids.add(br_id)
                display_date = current_r_date.strftime("%Y-%m-%d") if current_r_date else str(r_date)
                candidates.append((reception, display_date))

            need_notes = filter_status in ("Avec notes", "Variance détectée")
            variance_po_ids, po_note_po_ids = (
                self._fetch_po_note_flags_batch(
                    [r.get("PO_ID") for r, _ in candidates if r.get("PO_ID") is not None]
                )
                if need_notes
                else (set(), set())
            )

            filtered_rows = []
            for reception, display_date in candidates:
                po_id = reception.get("PO_ID")
                po_int = int(po_id) if po_id is not None else None
                db_status = reception.get("Status", "Completed")
                status_match = True

                if filter_status == "Avec notes":
                    has_notes = po_int is not None and (po_int in variance_po_ids or po_int in po_note_po_ids)
                    if not has_notes:
                        status_match = False
                elif filter_status == "Variance détectée":
                    if po_int is None or po_int not in variance_po_ids:
                        status_match = False
                elif filter_status not in (None, "ALL") and filter_status != db_status:
                    status_match = False

                if status_match:
                    filtered_rows.append((reception, display_date))

            return filtered_rows

        def _on_success(rows):
            self._cached_rows = list(rows or [])
            self._render_receptions_table(self._cached_rows)

        def _on_error(exc):
            logging.error(f"Error loading receptions: {exc}\n{traceback.format_exc()}")

        run_async(
            self,
            "reception_history",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _render_receptions_table(self, rows):
        """Render pre-fetched reception rows on the GUI thread (also used for DB-free retranslate)."""
        self.table.setSortingEnabled(False)
        try:
            self.table.setRowCount(0)
            for reception, display_date in rows:
                br_id = reception.get("BR_ID")
                po_id = reception.get("PO_ID")

                row = self.table.rowCount()
                self.table.insertRow(row)

                total_ht = float(reception.get("Invoice_Total_HT") or 0)
                total_tva = float(reception.get("Invoice_Total_TVA") or 0)
                total_ttc = float(reception.get("Invoice_Total_TTC") or 0)

                remise = float(reception.get("Total_Discount") or 0)
                if remise == 0 and total_ttc > 0:
                    remise = max(0.0, (total_ht + total_tva) - total_ttc)

                ref_invoice = reception.get("Supplier_Invoice_Ref")
                ref_bl = reception.get("Supplier_BL_Ref")
                ref_invoice = str(ref_invoice).strip() if ref_invoice else None
                ref_bl = str(ref_bl).strip() if ref_bl else None
                display_ref = ref_invoice if ref_invoice else (ref_bl if ref_bl else "---")

                self.table.setItem(row, 0, self._create_centered_item(br_id))
                self.table.setItem(row, 1, self._create_centered_item(display_ref))
                self.table.setItem(row, 2, self._create_centered_item(reception.get("Supplier_Name", "N/A")))
                self.table.setItem(row, 3, self._create_centered_item(display_date))
                self.table.setItem(row, 4, self._create_centered_item(format_money(total_ht), is_numeric=True, raw_value=total_ht))
                self.table.setItem(row, 5, self._create_centered_item(format_money(total_tva), is_numeric=True, raw_value=total_tva))
                self.table.setItem(row, 6, self._create_centered_item(format_money(remise), is_numeric=True, raw_value=remise))
                self.table.setItem(row, 7, self._create_centered_item(format_money(total_ttc), is_numeric=True, raw_value=total_ttc))
                self.table.setItem(
                    row, 8,
                    self._create_centered_item(
                        tr("procurement.reception_history.origin_po", po_id=po_id)
                        if po_id else tr("procurement.reception_history.origin_direct")
                    )
                )
                self.table.item(row, 0).setData(Qt.UserRole, reception)
        finally:
            self.table.setSortingEnabled(True)


    def create_direct_reception(self):
        """إنشاء وصل استلام (BL) مباشر مرتبط بمورد بدون أمر شراء (Bon de Commande)."""
        try:
            sup_id = self.supplier_filter.currentData() if self.supplier_filter.currentIndex() > 0 else None
            sup_name = self.supplier_filter.currentText() if sup_id is not None else None
            locations = self.manager.locations.get_all_locations_flat()

            po_data = {
                "PO_ID": None,
                "Supplier_ID": sup_id,
                "Supplier_Name": sup_name,
            }
            dialog = ReceptionDialog(
                po_data=po_data,
                locations_list=locations,
                location_manager=self.manager.locations,
                manager=self.manager,
                printer_manager=self.manager.printer,
                parent=self,
                edit_mode=False,
            )
            if dialog.exec() or getattr(dialog, 'br_id', None):
                self.load_data()
        except Exception as e:
            logging.error(f"Error creating direct BL reception: {str(e)}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_direct_bl_failed", error=str(e)))

    def edit_reception(self):
        """
        فتح نافذة التعديل (يتم استدعاؤها عند الضغط المزدوج أو زر التعديل).
        """
        try:
            row = self.table.currentRow()
            if row < 0:
                QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_history.msg_select_reception"))
                return
            
            item = self.table.item(row, 0)
            if not item: return

            reception = item.data(Qt.UserRole)
            if not reception:
                QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_reception_not_found"))
                return

            br_id = reception.get('BR_ID')
            po_id = reception.get('PO_ID')

            if not br_id:
                QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_missing_br_id"))
                return

            logging.info(f"Ouverture modification BR: {br_id}, PO: {po_id}")

            full_po_data = self.manager.po.get_full_order_details(po_id) if po_id else None
            if not full_po_data:
                # محاولة تحميل جزئي إذا لم نجد PO (لأنه قد يكون PO وهمي أو محذوف)
                # لكن الأفضل هنا افتراض وجود بيانات
                pass

            locations = self.manager.locations.get_all_locations_flat()
            reception_data = None
            if hasattr(self.manager.reception, 'get_reception_full_details'):
                reception_data = self.manager.reception.get_reception_full_details(br_id)
            if not reception_data:
                reception_data = self.manager.reception.get_reception_summary(br_id)
            
            if not reception_data:
                raise ValueError(f"Impossible de charger le résumé de la réception #{br_id}")
            
            # إذا لم يوجد PO linked، نصنع واحداً وهمياً للعرض
            if not full_po_data:
                full_po_data = {
                    'PO_ID': po_id, 
                    'Supplier_Name': reception.get('Supplier_Name'), 
                    'Supplier_ID': reception.get('Supplier_ID')
                }

            dialog = ReceptionDialog(
                po_data=full_po_data,
                locations_list=locations,
                location_manager=self.manager.locations, 
                manager=self.manager.reception,
                printer_manager=self.manager.printer,
                parent=self,
                edit_mode=True,
                reception_data=reception_data
            )
            
            if dialog.exec():
                self.load_data()
                
        except Exception as e:
            logging.error(f"Error editing reception: {str(e)}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_open_edit_failed", error=str(e)))

    def export_reception_pdf(self):
        """
        تصدير ملف PDF مع التفاف النص وإظهار الباركود.
        """
        if not HAS_REPORTLAB:
            QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_no_reportlab"))
            return

        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("procurement.po_list.msg_warn_title"), tr("procurement.reception_history.msg_select_export"))
            return

        item = self.table.item(row, 0)
        reception_data_basic = item.data(Qt.UserRole)
        br_id = reception_data_basic.get('BR_ID')

        try:
            # جلب البيانات التفصيلية
            full_data = self.manager.reception.get_reception_details(br_id)
            if not full_data:
                QMessageBox.warning(self, tr("common.error"), tr("procurement.reception_history.msg_fetch_details_failed"))
                return

            header = full_data['Header']
            batches = full_data['Batches']

            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("procurement.reception_history.save_pdf_title"),
                f"Bon_Reception_BR_{br_id}.pdf",
                tr("procurement.reception_history.pdf_filter")
            )
            if not path: return

            prefs = resolve_pdf_preferences(self.manager)
            doc_lang = prefs["doc_lang"]
            metrics = get_doc_metrics(prefs["paper_size"])
            settings = prefs["settings"]
            local_store = prefs["local_store"]
            company = prefs["company"]
            styles = make_doc_styles(doc_lang, metrics, accent_hex=prefs["theme_color"])
            pad = metrics["cell_pad"]
            m_pt = metrics["margin_pt"]

            has_banner = has_top_banner(prefs)
            banner_h_cm = float(settings.get('banner_height_cm', 4.8))
            top_m = max(m_pt, (banner_h_cm + 0.4) * cm * metrics["scale"]) if has_banner else m_pt

            doc = SimpleDocTemplate(
                path,
                pagesize=metrics["pagesize"],
                rightMargin=m_pt,
                leftMargin=m_pt,
                topMargin=top_m,
                bottomMargin=m_pt,
            )
            elements = []

            bc_rec = sanitize_barcode_value(header.get("BR_Number") or f"BR-{br_id}") or f"BR-{br_id}"
            elements.append(
                build_document_header(
                    doc_title=doc_tr("pdf_docs.rec_title", doc_lang),
                    doc_ref=f"{doc_tr('pdf_docs.rec_no', doc_lang)} #{br_id}",
                    doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {header.get('Reception_Date') or ''}",
                    barcode_value=bc_rec,
                    prefs=prefs,
                    metrics=metrics,
                    styles=styles,
                    accent_hex=prefs["theme_color"],
                    data_manager=self.manager,
                )
            )
            elements.append(Spacer(1, metrics["spacer_sm"]))

            # Metadata Card (2 balanced columns, mirrored RTL)
            col_inner = max(40.0, (metrics["avail_w"] * 0.5) - 2 * pad)
            info_rows_raw = [
                [
                    make_paragraph(f"{doc_tr('pdf_docs.supplier', doc_lang)} {header.get('Supplier_Name') or ''}", styles["body"], max_width_pt=col_inner, bold=True),
                    make_paragraph(f"{doc_tr('pdf_docs.po_no', doc_lang)} #{header.get('PO_ID') or '-'}", styles["body"], max_width_pt=col_inner),
                ],
                [
                    make_paragraph(f"{doc_tr('pdf_docs.invoice_ref', doc_lang)} {header.get('Supplier_Invoice_Ref') or '-'}", styles["body"], max_width_pt=col_inner),
                    make_paragraph(f"{doc_tr('pdf_docs.rec_no', doc_lang)} #{br_id}", styles["body"], max_width_pt=col_inner, bold=True),
                ],
            ]
            elements.append(
                build_info_card(
                    info_rows_raw,
                    [9.0, 9.0],
                    doc_lang,
                    metrics,
                    accent_hex=prefs["theme_color"],
                )
            )
            elements.append(Spacer(1, metrics["spacer_md"]))

            # Products Table
            w_ltr = scale_widths([7.5, 2.5, 2.5, 1.5, 2.5, 3.0], metrics["avail_w"])
            c_widths = rtl_widths(w_ltr, doc_lang)
            raw_hdrs = [
                doc_tr("pdf_docs.col_desig_code", doc_lang),
                doc_tr("pdf_docs.col_lot", doc_lang),
                doc_tr("pdf_docs.col_exp", doc_lang),
                doc_tr("pdf_docs.col_qty", doc_lang),
                doc_tr("pdf_docs.col_unit_price", doc_lang),
                doc_tr("pdf_docs.col_total_ttc", doc_lang),
            ]
            table_data = [
                rtl_row(
                    [
                        make_paragraph(h, styles["tbl_header"] if i == 0 else styles["tbl_header_center"], bold=True)
                        for i, h in enumerate(raw_hdrs)
                    ],
                    doc_lang,
                )
            ]

            for b in batches:
                product_name = str(b.get('Product_Name') or 'N/A')
                barcode = str(b.get('Internal_Barcode') or b.get('Barcode') or '---')
                code_line = doc_tr("pdf_docs.code_prefix", doc_lang, code=barcode)
                prod_w = max(40.0, w_ltr[0] - 2 * pad)
                prod_cell = [
                    make_paragraph(product_name, styles["tbl_cell"], max_width_pt=prod_w, bold=True),
                    make_paragraph(code_line, styles["meta"], max_width_pt=prod_w),
                ]

                try:
                    q = int(float(b.get('Quantity_Initial') or 0))
                except Exception:
                    q = float(b.get('Quantity_Initial') or 0)

                p = float(b.get('Unit_Price_Received') or 0)
                discount = float(b.get('Discount_Percent', 0))
                tax = float(b.get('Tax_Rate_Percent', 0))
                line_ttc = q * p * (1 - discount / 100) * (1 + tax / 100)

                row_cells = [
                    prod_cell,
                    make_paragraph(str(b.get('Lot_Number') or '—'), styles["tbl_cell_center"], max_width_pt=max(20.0, w_ltr[1] - 2 * pad)),
                    make_paragraph(str(b.get('Expiry_Date') or '—'), styles["tbl_cell_center"]),
                    make_paragraph(str(q), styles["tbl_cell_center"]),
                    make_paragraph(format_doc_money(p, doc_lang, include_currency=False), styles["tbl_cell_num"]),
                    make_paragraph(format_doc_money(line_ttc, doc_lang, include_currency=False), styles["tbl_cell_num"], bold=True),
                ]
                table_data.append(rtl_row(row_cells, doc_lang))

            main_t = Table(table_data, colWidths=c_widths, repeatRows=1)
            main_t.setStyle(
                TableStyle(
                    make_modern_table_style(
                        prefs["theme_color"],
                        metrics,
                        header_dark=True,
                        compact_pad=True,
                    )
                )
            )
            elements.append(main_t)
            elements.append(Spacer(1, metrics["spacer_md"]))

            t_ttc = float(header.get('Invoice_Total_TTC') or 0)
            tot_row = rtl_row(
                [
                    make_paragraph(doc_tr("pdf_docs.total_ttc", doc_lang), styles["total_label"], bold=True),
                    make_paragraph(format_doc_money(t_ttc, doc_lang), styles["total_value"], bold=True),
                ],
                doc_lang,
            )
            tot_w = rtl_widths(scale_widths([4.4, 3.8], metrics["avail_w"] * 0.50), doc_lang)
            tot_tbl = Table([tot_row], colWidths=tot_w, hAlign="LEFT" if doc_lang == "ar" else "RIGHT")
            tot_tbl.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor(prefs["theme_color"])),
                ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ('LEFTPADDING', (0, 0), (-1, -1), pad + 2),
                ('RIGHTPADDING', (0, 0), (-1, -1), pad + 2),
                ('TOPPADDING', (0, 0), (-1, -1), pad),
                ('BOTTOMPADDING', (0, 0), (-1, -1), pad),
            ]))
            elements.append(tot_tbl)
            elements.append(Spacer(1, metrics["spacer_md"] * 1.4))

            stamp_provider = getattr(self.manager, "company_settings", None) or local_store
            active_stamp = get_active_stamp(stamp_provider)

            f_left = doc_tr("pdf_docs.sign_sender", doc_lang)
            f_right = doc_tr("pdf_docs.sign_receiver_supplier", doc_lang)
            if doc_lang == "fr":
                f_left = settings.get('footer_left_rt', f_left)
                f_right = settings.get('footer_right_rt', f_right)
            footer_height = float(settings.get('footer_height_cm', 2.5))
            left_x = float(settings.get('footer_left_x_cm', 1.0))
            right_x = float(settings.get('footer_right_x_cm', 12.0))
            stamp_gap = float(settings.get('footer_stamp_gap_cm', 0.3))
            stamp_area_w = float(settings.get('footer_stamp_area_w_cm', 6.0))
            stamp_area_h = float(settings.get('footer_stamp_area_h_cm', 3.5))

            footer = SignatureFooter(
                f_left, f_right,
                left_x, right_x,
                footer_height,
                active_stamp,
                stamp_gap, stamp_area_w, stamp_area_h,
                doc_lang=doc_lang,
                paper_size=prefs["paper_size"],
            )
            elements.append(footer)

            banner_drawer = make_stamp_header_drawer(prefs, metrics)
            doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
            if os.name == 'nt' and not os.environ.get("PYTEST_CURRENT_TEST"):
                os.startfile(path)

        except Exception as e:
            logging.error(f"PDF Error: {e}")
            QMessageBox.critical(self, tr("common.error"), tr("procurement.reception_history.msg_pdf_failed", error=e))

    def show_history_for_po(self, po_id):
        """تصفية السجل لعرض استلامات طلب محدد فقط"""
        logging.info(f"Filtering history for PO #{po_id}")
        self._product_filter_id = None
        self._product_filter_name = ""
        if hasattr(self, 'product_filter_bar'):
            self.product_filter_bar.setVisible(False)
        
        # 1. توسيع مجال البحث في التاريخ ليشمل كل الفترات
        # (نضع تاريخاً قديماً جداً وتاريخاً مستقبلياً لضمان عدم إخفاء أي سجل)
        self.date_from.setDate(QDate(2020, 1, 1))
        self.date_to.setDate(QDate.currentDate().addYears(1))
        
        # 2. تصفير فلاتر الحالة والموردين (لأننا نبحث عن طلب محدد بغض النظر عن حالته)
        self.status_filter.setCurrentIndex(0) # Tous
        if hasattr(self, 'supplier_filter'):
            self.supplier_filter.setCurrentIndex(0) # Tous
            
        # 3. وضع رقم الطلب في مربع البحث (هذا سيقوم بتفعيل الفلترة تلقائياً في load_data)
        self.search_input.setText(str(po_id))
        
        # 4. تنفيذ التحميل
        self.load_data()

    def show_history_for_product(self, product_id: int, product_name: str = ""):
        """تصفية السجل لعرض وصول الاستلام التي تحتوي على منتج محدد."""
        logging.info(f"Filtering reception history for Product #{product_id} ({product_name})")
        self._product_filter_id = int(product_id) if product_id else None
        self._product_filter_name = str(product_name or (f"#{product_id}" if product_id else "")).strip()

        self.date_from.blockSignals(True)
        self.date_to.blockSignals(True)
        self.status_filter.blockSignals(True)
        if hasattr(self, 'supplier_filter'):
            self.supplier_filter.blockSignals(True)
        self.search_input.blockSignals(True)

        self.date_from.setDate(QDate(2020, 1, 1))
        self.date_to.setDate(QDate.currentDate().addYears(1))
        self.status_filter.setCurrentIndex(0)
        if hasattr(self, 'supplier_filter'):
            self.supplier_filter.setCurrentIndex(0)
        self.search_input.clear()

        self.date_from.blockSignals(False)
        self.date_to.blockSignals(False)
        self.status_filter.blockSignals(False)
        if hasattr(self, 'supplier_filter'):
            self.supplier_filter.blockSignals(False)
        self.search_input.blockSignals(False)

        if hasattr(self, 'product_filter_bar'):
            self.lbl_product_filter.setText(
                tr("procurement.reception_history.product_filter_banner", product=self._product_filter_name)
            )
            self.btn_clear_product_filter.setText(tr("procurement.reception_history.btn_clear_product_filter"))
            self.product_filter_bar.setVisible(bool(self._product_filter_id))

        self.load_data()

    def clear_product_filter(self):
        """إلغاء فلترة المنتوج والعودة إلى عرض جميع وصول الاستلام."""
        self._product_filter_id = None
        self._product_filter_name = ""
        if hasattr(self, 'product_filter_bar'):
            self.product_filter_bar.setVisible(False)
        self.load_data()
