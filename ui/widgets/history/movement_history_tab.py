import logging
import shiboken6

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QTableWidget,
    QHeaderView,
    QPushButton,
    QHBoxLayout,
    QLabel,
    QTableWidgetItem,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QAbstractItemView,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QDate, QSize, QTimer
from PySide6.QtGui import QColor, QBrush, QFont

from ui.async_loader import attach_loading_bar, cancel_async, is_sync_test_mode, run_async, set_loading
from ui.icons import get_duotone_icon
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.inventory.dialogs import BarcodeLineEdit
from ui.formatting import format_money, format_quantity
from i18n import get_translator, is_rtl, tr


class MovementDetailsDialog(QDialog):
    def __init__(self, data, parent=None):
        super().__init__(parent)
        self.data = data
        self.resize(550, 600)
        self._label_bindings = []
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        self._build_details_view()

    def _build_details_view(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(12, 12, 12, 12)

        def value(*keys, default="-"):
            for key in keys:
                val = self.data.get(key)
                if val not in (None, ""):
                    return str(val)
            return default

        def add_row(form, label_key, text):
            label_widget = QLabel()
            value_widget = QLabel(text)
            value_widget.setWordWrap(True)
            value_widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
            form.addRow(label_widget, value_widget)
            self._label_bindings.append((label_widget, label_key))
            return value_widget

        self._type_keys = {
            "Purchase_Receive": "history.tab.type_purchase_receive",
            "Patient_Test": "history.tab.type_patient_test",
            "QC_Run": "history.tab.type_qc_run",
            "Calibration": "history.tab.type_calibration",
            "Open_Pack": "history.tab.type_open_pack",
            "Adjustment": "history.tab.type_adjustment",
            "Waste": "history.tab.type_waste",
            "Transfer": "history.tab.type_transfer",
            "External_Transfer": "history.tab.type_external_transfer",
            "Transfer_Return": "history.tab.type_transfer_return",
            "Return_To_Supplier": "history.tab.type_return_to_supplier",
            "Sale": "history.tab.type_sale",
            "Sale_Return": "history.tab.type_sale_return",
        }

        self._movement_type = value("Movement_Type")
        qty_raw = self.data.get("Qty_Change")
        try:
            qty_text = format_quantity(qty_raw, value("Unit_Used", default=""))
        except (TypeError, ValueError):
            qty_text = value("Qty_Change")

        self.main_group = QGroupBox()
        main_form = QFormLayout(self.main_group)
        add_row(main_form, "history.details_dialog.lbl_date", value("Transaction_Date")[:19])
        self._lbl_type_val = add_row(main_form, "history.details_dialog.lbl_type", self._movement_type)
        add_row(main_form, "history.details_dialog.lbl_qty", qty_text)
        add_row(
            main_form,
            "history.details_dialog.lbl_stock_after",
            value("Stock_After", "Batch_Historical_Stock", "Historical_Stock"),
        )
        add_row(main_form, "history.details_dialog.lbl_user", value("Operator_Name"))
        layout.addWidget(self.main_group)

        self.product_group = QGroupBox()
        product_form = QFormLayout(self.product_group)
        add_row(product_form, "history.details_dialog.lbl_product", value("Product_Name"))
        add_row(product_form, "history.details_dialog.lbl_barcode", value("Batch_Barcode", "Product_Barcode"))
        add_row(product_form, "history.details_dialog.lbl_lot", value("Ref_Code", "Manuf_Cat_No"))
        add_row(product_form, "history.details_dialog.lbl_location", value("Location_Name"))
        add_row(product_form, "history.details_dialog.lbl_batch_id", value("Batch_ID"))
        layout.addWidget(self.product_group)

        self.notes_group = QGroupBox()
        notes_form = QFormLayout(self.notes_group)
        add_row(notes_form, "history.details_dialog.lbl_reason", value("Reason_Name"))
        add_row(notes_form, "history.details_dialog.lbl_notes", value("Notes"))
        add_row(notes_form, "history.details_dialog.lbl_movement_id", value("Movement_ID", "Log_ID"))
        layout.addWidget(self.notes_group)

        self.btn_close = QPushButton()
        self.btn_close.setIcon(get_duotone_icon("close_slate", 15))
        self.btn_close.setIconSize(QSize(15, 15))
        self.btn_close.clicked.connect(self.accept)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(self.btn_close)
        layout.addLayout(btn_row)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("history.details_dialog.title"))
        self.main_group.setTitle(tr("history.details_dialog.group_operation"))
        self.product_group.setTitle(tr("history.details_dialog.group_product"))
        self.notes_group.setTitle(tr("history.details_dialog.group_notes"))
        for lbl, key in self._label_bindings:
            lbl.setText(f"<b>{tr(key)}</b>")
        type_key = self._type_keys.get(self._movement_type)
        self._lbl_type_val.setText(tr(type_key) if type_key else self._movement_type)
        self.btn_close.setText(tr("history.details_dialog.btn_close"))


class MovementHistoryTab(QWidget):
    """Movement history with server-side filters and incremental loading."""

    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.current_offset = 0
        self.batch_size = 50
        self.total_records = 0
        self.is_loading = False
        self.has_more_data = True
        self.raw_data = []

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(self._on_debounced_search)

        self._init_timer = QTimer(self)
        self._init_timer.setSingleShot(True)
        self._init_timer.timeout.connect(self._on_scheduled_init)

        self._last_serial_show_not_found = False
        self._last_serial_query = ""
        self._last_serial_result = None
        self.init_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _on_scheduled_init(self):
        if shiboken6.isValid(self):
            self.reset_and_reload()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(10, 10, 10, 10)

        filter_box = QVBoxLayout()
        filter_box.setContentsMargins(0, 0, 0, 0)
        filter_box.setSpacing(6)
        filter_row1 = QHBoxLayout()
        filter_row1.setContentsMargins(0, 0, 0, 0)
        filter_row1.setSpacing(10)
        filter_row2 = QHBoxLayout()
        filter_row2.setContentsMargins(0, 0, 0, 0)
        filter_row2.setSpacing(8)

        self.date_from = QDateEdit(QDate.currentDate().addYears(-1))
        self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("yyyy-MM-dd")
        self.date_from.setMinimumWidth(148)
        self.date_from.setMaximumWidth(180)
        self.date_from.setFixedHeight(36)
        self.date_from.setEnabled(True)
        self.date_from.dateChanged.connect(self.reset_and_reload)

        self.date_to = QDateEdit(QDate.currentDate())
        self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("yyyy-MM-dd")
        self.date_to.setMinimumWidth(148)
        self.date_to.setMaximumWidth(180)
        self.date_to.setFixedHeight(36)
        self.date_to.setEnabled(True)
        self.date_to.dateChanged.connect(self.reset_and_reload)

        self.combo_type = QComboBox()
        self.combo_type.setFixedHeight(36)
        self.combo_type.setIconSize(QSize(15, 15))
        self._movement_filter_items = [
            ("history.tab.filter_all", None, "filter"),
            ("history.tab.filter_purchase_receive", "Purchase_Receive", "receipt_in"),
            ("history.tab.filter_adjustment", "Adjustment", "edit"),
            ("history.tab.filter_waste", "Waste", "waste_bin"),
            ("history.tab.filter_transfer", "Transfer", "transfer_arrows"),
            ("history.tab.filter_external_transfer", "External_Transfer", "truck_delivery"),
            ("history.tab.filter_transfer_return", "Transfer_Return", "return_arrow"),
            ("history.tab.filter_return_to_supplier", "Return_To_Supplier", "return_arrow"),
            ("history.tab.filter_sale", "Sale", "pos"),
            ("history.tab.filter_sale_return", "Sale_Return", "return_arrow"),
        ]
        for key, movement_type, icon_name in self._movement_filter_items:
            self.combo_type.addItem(get_duotone_icon(icon_name, 15), tr(key), movement_type)

        self.combo_type.setMinimumWidth(180)
        self.combo_type.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.combo_type.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.combo_type.setStyleSheet("QComboBox { padding: 4px 8px; font-size: 13px; }")
        self.combo_type.currentIndexChanged.connect(self.reset_and_reload)

        # Unified search & barcode/serial scan input
        self.search_input = BarcodeLineEdit()
        self.search_input.setObjectName("UnifiedTraceSearchInput")
        self.search_input.setFixedHeight(36)
        self.search_input.setMinimumWidth(340)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setStyleSheet(
            "QLineEdit#UnifiedTraceSearchInput {"
            "  background-color: #FFFFFF;"
            "  border: 1.5px solid #CBD5E1;"
            "  border-radius: 6px;"
            "  padding: 4px 10px;"
            "  font-size: 13px;"
            "}"
            "QLineEdit#UnifiedTraceSearchInput:focus {"
            "  border-color: #0E7471;"
            "}"
        )
        self.search_input.textChanged.connect(self.on_search_text_changed)
        self.search_input.returnPressed.connect(self.verify_serial_number)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 16))
        self.btn_refresh.setIconSize(QSize(16, 16))
        self.btn_refresh.setFixedSize(36, 36)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.reset_and_reload)

        ic_cal = QLabel()
        ic_cal.setPixmap(get_duotone_icon("calendar", 16).pixmap(16, 16))
        self.lbl_from = QLabel()
        self.lbl_to = QLabel()

        date_wrap = QWidget()
        date_wrap.setStyleSheet("background: transparent;")
        dw_lay = QHBoxLayout(date_wrap)
        dw_lay.setContentsMargins(0, 0, 0, 0)
        dw_lay.setSpacing(6)
        dw_lay.addWidget(ic_cal)
        dw_lay.addWidget(self.lbl_from)
        dw_lay.addWidget(self.date_from)
        dw_lay.addWidget(self.lbl_to)
        dw_lay.addWidget(self.date_to)

        ic_flt = QLabel()
        ic_flt.setPixmap(get_duotone_icon("filter", 15).pixmap(15, 15))
        type_wrap = QWidget()
        type_wrap.setStyleSheet("background: transparent;")
        tw_lay = QHBoxLayout(type_wrap)
        tw_lay.setContentsMargins(0, 0, 0, 0)
        tw_lay.setSpacing(6)
        tw_lay.addWidget(ic_flt)
        tw_lay.addWidget(self.combo_type)

        filter_row1.addWidget(date_wrap)
        filter_row1.addWidget(type_wrap)
        filter_row1.addStretch(1)
        filter_row1.addWidget(self.btn_refresh)
        filter_row2.addWidget(self.search_input, 1)
        filter_box.addLayout(filter_row1)
        filter_box.addLayout(filter_row2)
        layout.addLayout(filter_box)

        # Compact inline audit banner updated automatically when a serial number is scanned/searched
        self.serial_audit_banner = QFrame()
        self.serial_audit_banner.setObjectName("SerialAuditBanner")
        self.serial_audit_banner.setStyleSheet(
            "QFrame#SerialAuditBanner {"
            "  background-color: #F8FAFC;"
            "  border: 1px solid #CBD5E1;"
            "  border-radius: 6px;"
            "}"
            "QLabel { border: none; background: transparent; }"
        )
        banner_lay = QHBoxLayout(self.serial_audit_banner)
        banner_lay.setContentsMargins(10, 6, 10, 6)
        banner_lay.setSpacing(8)
        self.lbl_serial_audit_result = QLabel("")
        self.lbl_serial_audit_result.setWordWrap(True)
        self.lbl_serial_audit_result.setStyleSheet("color: #334155; font-size: 12px;")
        banner_lay.addWidget(self.lbl_serial_audit_result, 1)
        self.serial_audit_banner.setVisible(False)
        layout.addWidget(self.serial_audit_banner)

        self.PROFIT_COL = 10
        self.table = QTableWidget()
        self.table.setColumnCount(11)

        font = self.table.font()
        font.setPointSize(9)
        self.table.setFont(font)

        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(80)
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(9, QHeaderView.Stretch)
        header.setStretchLastSection(False)
        self.table.setColumnHidden(self.PROFIT_COL, True)

        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.doubleClicked.connect(self.show_full_details)
        self.table.verticalScrollBar().valueChanged.connect(self._on_scroll)
        layout.addWidget(self.table)

        status_layout = QHBoxLayout()
        status_layout.setSpacing(8)
        self.lbl_status = QLabel("0/0")
        self.lbl_status.setStyleSheet(
            "font-weight: bold; font-size: 12px; color: #2c3e50;"
        )
        status_layout.addWidget(self.lbl_status, stretch=1)
        layout.addLayout(status_layout)

        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        if is_sync_test_mode():
            self.reset_and_reload()
        else:
            self._init_timer.start(0)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.lbl_from.setText(tr("history.tab.lbl_from"))
        self.lbl_to.setText(tr("history.tab.lbl_to"))
        self.search_input.setPlaceholderText(tr("history.tab.search_placeholder"))
        self.btn_refresh.setToolTip(tr("history.tab.btn_refresh_tip"))

        self.combo_type.blockSignals(True)
        for idx, (key, _mtype, _icon) in enumerate(self._movement_filter_items):
            if idx < self.combo_type.count():
                self.combo_type.setItemText(idx, tr(key))
        self.combo_type.blockSignals(False)

        headers = get_translator().t("history.tab.headers")
        if isinstance(headers, list) and len(headers) == 11:
            self.table.setHorizontalHeaderLabels(headers)
        else:
            self.table.setHorizontalHeaderLabels([
                "Date", "Produit", "Code-Barres", "Lot", "Type", "Mvt",
                "Stock", "Emplacement", "Utilisateur", "Notes", "Bénéfice",
            ])

        try:
            from ui.navigation_permissions import can_view_purchase_price
            _cur_user = getattr(self.data_manager, "current_user", None) if getattr(self, "data_manager", None) else None
            self.table.setColumnHidden(10, not can_view_purchase_price(_cur_user))
        except Exception:
            pass

        if self.raw_data:
            self.table.setRowCount(0)
            self._append_rows_to_table(self.raw_data)

        if self.serial_audit_banner.isVisible() and self._last_serial_query:
            self._render_serial_badge(
                self._last_serial_query,
                self._last_serial_result,
                show_not_found=self._last_serial_show_not_found,
            )

    def on_search_text_changed(self):
        if not self.search_input.text().strip():
            cancel_async(self, "history_serial_lookup")
            self._last_serial_query = ""
            self._last_serial_result = None
            self.lbl_serial_audit_result.setText("")
            self.serial_audit_banner.setVisible(False)
        self.search_timer.start()

    def _on_debounced_search(self):
        query = self.search_input.text().strip()
        if len(query) >= 3:
            self._lookup_serial_badge(query, show_not_found=False)
        else:
            cancel_async(self, "history_serial_lookup")
            self._last_serial_query = ""
            self._last_serial_result = None
            self.lbl_serial_audit_result.setText("")
            self.serial_audit_banner.setVisible(False)
        self.reset_and_reload()

    def _on_scroll(self, value):
        scroll_bar = self.table.verticalScrollBar()
        if scroll_bar.maximum() > 0 and value >= scroll_bar.maximum() - 20:
            self.load_next_batch()

    def reset_and_reload(self):
        if self._init_timer.isActive():
            self._init_timer.stop()
        if self.search_timer.isActive():
            self.search_timer.stop()
        cancel_async(self, "history_batch")
        self.current_offset = 0
        self.has_more_data = True
        self.is_loading = False
        self.table.setRowCount(0)
        self.total_records = 0
        self.raw_data = []
        is_sales_filter = self.combo_type.currentData() == "Sale"
        self.table.setColumnHidden(self.PROFIT_COL, not is_sales_filter)
        self.load_next_batch()

    def load_data(self):
        """Compatibility entry point used by MainWindow and inventory pages."""
        self.reset_and_reload()


    def get_active_filters(self):
        search_text = self.search_input.text().strip() or None
        return {
            "movement_type": self.combo_type.currentData(),
            "search_text": search_text,
            "start_date": self.date_from.date().toString("yyyy-MM-dd"),
            "end_date": self.date_to.date().toString("yyyy-MM-dd"),
        }

    def load_next_batch(self):
        if self.is_loading or not self.has_more_data:
            return

        movement_mgr = getattr(self.manager, "movement", None)
        if movement_mgr is None:
            return

        # Read all Qt filter inputs on the main thread before submitting worker
        filters = self.get_active_filters()
        offset = self.current_offset
        limit = self.batch_size
        need_count = (offset == 0)

        self.is_loading = True
        self.lbl_status.setText(tr("history.tab.status_loading"))

        def _fetch():
            total = movement_mgr.get_movements_count(**filters) if need_count else None
            movements = movement_mgr.get_movements_log(
                limit=limit,
                offset=offset,
                **filters,
            ) or []
            return {"total": total, "movements": movements}

        def _on_success(payload):
            self.is_loading = False
            if payload["total"] is not None:
                self.total_records = payload["total"]
            movements = payload["movements"]
            if not movements:
                self.has_more_data = False
            else:
                self.raw_data.extend(movements)
                self._append_rows_to_table(movements)
                self.current_offset += len(movements)
                if len(movements) < limit:
                    self.has_more_data = False
            self.update_status_ui()

        def _on_error(error):
            self.is_loading = False
            logging.error("Error fetching lazy movement batch: %s", error)
            self.lbl_status.setText(tr("history.tab.status_error"))

        run_async(
            self,
            "history_batch",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def update_status_ui(self):
        self.lbl_status.setText(f"{self.table.rowCount()}/{self.total_records}")

    def _append_rows_to_table(self, data):
        self.table.setSortingEnabled(False)
        start_row = self.table.rowCount()

        type_map = {
            "Purchase_Receive": tr("history.tab.type_purchase_receive"),
            "Patient_Test": tr("history.tab.type_patient_test"),
            "QC_Run": tr("history.tab.type_qc_run"),
            "Calibration": tr("history.tab.type_calibration"),
            "Open_Pack": tr("history.tab.type_open_pack"),
            "Adjustment": tr("history.tab.type_adjustment"),
            "Waste": tr("history.tab.type_waste"),
            "Transfer": tr("history.tab.type_transfer"),
            "External_Transfer": tr("history.tab.type_external_transfer"),
            "Transfer_Return": tr("history.tab.type_transfer_return"),
            "Return_To_Supplier": tr("history.tab.type_return_to_supplier_short"),
            "Sale": tr("history.tab.type_sale"),
            "Sale_Return": tr("history.tab.type_sale_return"),
        }

        for index, mov in enumerate(data):
            row = start_row + index
            self.table.insertRow(row)

            def item(text, align=Qt.AlignCenter, color=None, font=None):
                value = str(text) if text is not None else "-"
                table_item = QTableWidgetItem(value)
                table_item.setTextAlignment(align)
                if color:
                    table_item.setForeground(QBrush(QColor(color)))
                if font:
                    table_item.setFont(font)
                return table_item

            date_value = mov.get("Transaction_Date", "")
            self.table.setItem(row, 0, item(str(date_value)[:16]))
            self.table.item(row, 0).setData(Qt.UserRole, mov)

            self.table.setItem(
                row,
                1,
                item(mov.get("Product_Name", "-"), font=QFont("Segoe UI", 9, QFont.Bold)),
            )
            self.table.setItem(row, 2, item(mov.get("Batch_Barcode") or "-"))
            self.table.setItem(row, 3, item(mov.get("Ref_Code") or "-"))

            raw_type = mov.get("Movement_Type", "")
            notes_str = str(mov.get("Notes", "") or "")
            display_type = type_map.get(raw_type, raw_type)
            if raw_type == "Sale" and "Bon de Sortie" in notes_str:
                display_type = tr("history.tab.type_sale_dispatch")
            elif raw_type == "Sale_Return" and "Bon de Retour" in notes_str:
                display_type = tr("history.tab.type_sale_return_credit")
            type_item = item(display_type)
            if raw_type == "Purchase_Receive":
                type_item.setBackground(QBrush(QColor("#e8f5e9")))
            elif raw_type == "Waste":
                type_item.setBackground(QBrush(QColor("#ffebee")))
            elif raw_type == "Sale":
                type_item.setForeground(QBrush(QColor("#007572")))
            elif raw_type == "Sale_Return":
                type_item.setForeground(QBrush(QColor("#D97706")))
            elif raw_type in ["Patient_Test", "QC_Run"]:
                type_item.setForeground(QBrush(QColor("#1976d2")))
            self.table.setItem(row, 4, type_item)

            try:
                qty = float(mov.get("Qty_Change", 0) or 0)
            except (TypeError, ValueError):
                qty = 0
            qty_txt = f"+{format_quantity(qty)}" if qty > 0 else format_quantity(qty)
            qty_color = "#15803D" if qty > 0 else ("#B91C1C" if qty < 0 else "#475569")
            self.table.setItem(
                row,
                5,
                item(
                    qty_txt,
                    Qt.AlignCenter,
                    qty_color,
                    font=QFont("Segoe UI", 9, QFont.Bold),
                ),
            )

            batch_stock = mov.get("Batch_Historical_Stock")
            if batch_stock is None:
                batch_stock = mov.get("Stock_After")
            if batch_stock is None:
                batch_stock = mov.get("Historical_Stock")
            stock_text = format_quantity(batch_stock) if batch_stock is not None else "?"
            stock_item = item(stock_text, font=QFont("Arial", 9, QFont.Bold))

            try:
                stock_is_empty = batch_stock is not None and float(batch_stock) <= 0
            except (TypeError, ValueError):
                stock_is_empty = False
            stock_item.setForeground(
                QBrush(QColor("#c0392b" if stock_is_empty else "#2c3e50"))
            )
            self.table.setItem(row, 6, stock_item)

            self.table.setItem(
                row,
                7,
                item(mov.get("Location_Name", "---"), Qt.AlignCenter, "#2980b9"),
            )
            self.table.setItem(
                row,
                8,
                item(mov.get("Operator_Name") or tr("history.tab.default_operator"), Qt.AlignCenter, "#7f8c8d"),
            )
            note = f'{mov.get("Reason_Name", "") or ""} {mov.get("Notes", "") or ""}'.strip()
            self.table.setItem(row, 9, item(note, Qt.AlignLeft | Qt.AlignVCenter))

            # Conditional Sales Profit column (Prix Vente - Prix Moyen PMP)
            profit_val = mov.get("Sale_Profit")
            if profit_val is not None:
                try:
                    p_float = float(profit_val)
                    p_color = "#15803D" if p_float > 0 else ("#DC2626" if p_float < 0 else "#64748B")
                    p_item = item(
                        f"{format_money(p_float)} DA",
                        Qt.AlignRight | Qt.AlignVCenter,
                        p_color,
                        QFont("Segoe UI", 9, QFont.Bold),
                    )
                    u_sale = float(mov.get("Unit_Sale_Price") or 0.0)
                    u_avg = float(mov.get("Avg_Purchase_Price") or 0.0)
                    p_item.setToolTip(
                        tr(
                            "history.tab.profit_tooltip",
                            sale=format_money(u_sale),
                            avg=format_money(u_avg),
                            qty=f"{abs(qty):g}",
                        )
                    )
                except (TypeError, ValueError):
                    p_item = item("—", Qt.AlignRight | Qt.AlignVCenter, "#64748B")
            else:
                p_item = item("—", Qt.AlignRight | Qt.AlignVCenter, "#94A3B8")
            self.table.setItem(row, self.PROFIT_COL, p_item)

        self.table.setSortingEnabled(True)
        self.table.resizeColumnsToContents()
        if self.table.columnWidth(1) < 200:
            self.table.setColumnWidth(1, 200)
        if self.table.columnWidth(9) < 220:
            self.table.setColumnWidth(9, 220)


    def _render_serial_badge(self, query: str, res, show_not_found: bool = True) -> None:
        if isinstance(res, dict) and res:
            st = str(res.get("Status") or "UNKNOWN")
            status_labels = {
                "IN_STOCK": (tr("history.tab.serial_status_in_stock"), "#16A34A"),
                "DISPATCHED": (tr("history.tab.serial_status_dispatched"), "#007572"),
                "SOLD": (tr("history.tab.serial_status_sold"), "#007572"),
                "IN_SAV": (tr("history.tab.serial_status_in_sav"), "#D97706"),
                "SCRAPPED": (tr("history.tab.serial_status_scrapped"), "#DC2626"),
            }
            st_lbl, st_col = status_labels.get(st, (st, "#334155"))
            prod = res.get("Product_Name") or "-"
            brand = res.get("Brand_Mark") or ""
            color = res.get("Color_Finish") or ""
            lot = res.get("Lot_Number") or tr("history.tab.serial_lot_fallback", batch_id=res.get("Batch_ID", "-"))
            client = res.get("Original_Client_Name") or "-"
            inv_no = res.get("Original_Invoice_No") or "-"
            self.lbl_serial_audit_result.setText(
                tr(
                    "history.tab.serial_banner_found",
                    brand=brand,
                    prod=prod,
                    color=color,
                    lot=lot,
                    st_col=st_col,
                    st_lbl=st_lbl,
                    client=client,
                    inv_no=inv_no,
                )
            )
            self.serial_audit_banner.setVisible(True)
        elif show_not_found:
            self.lbl_serial_audit_result.setText(
                tr("history.tab.serial_banner_not_found", query=query)
            )
            self.serial_audit_banner.setVisible(True)
        else:
            self.lbl_serial_audit_result.setText("")
            self.serial_audit_banner.setVisible(False)

    def _lookup_serial_badge(self, query: str, show_not_found: bool = True) -> None:
        self._last_serial_show_not_found = show_not_found
        self._last_serial_query = query
        serial_mgr = getattr(self.manager, "serials", None)
        if not (serial_mgr and hasattr(serial_mgr, "get_serial_details")):
            return

        def _fetch():
            return serial_mgr.get_serial_details(query)

        def _on_success(res):
            self._last_serial_result = res
            self._render_serial_badge(query, res, show_not_found=show_not_found)

        def _on_error(err):
            logging.error(f"Error auditing serial {query}: {err}")

        run_async(
            self,
            "history_serial_lookup",
            _fetch,
            _on_success,
            on_error=_on_error,
        )

    def verify_serial_number(self):
        """Uses the unified search/scan field to audit a N° de Série or barcode and filter logs."""
        self.search_timer.stop()
        sn = self.search_input.text().strip()
        if not sn:
            self.lbl_serial_audit_result.setText("")
            self.serial_audit_banner.setVisible(False)
            self.reset_and_reload()
            return

        self._lookup_serial_badge(sn, show_not_found=True)
        self.reset_and_reload()

    def show_full_details(self):
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        data = item.data(Qt.UserRole) if item else None
        if data:
            MovementDetailsDialog(data, self).exec()
