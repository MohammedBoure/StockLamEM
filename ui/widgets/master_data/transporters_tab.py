# -*- coding: utf-8 -*-
"""
Master Data tab for managing Transporteurs / Responsables Transport (Données de Base).
"""

import logging
import time
import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.transporter_manager import TransporterManager
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.icons import apply_button_icon
from ui.theme_tokens import (
    BORDER_SUBTLE,
    CARD_BG,
    CLEAN_TABLE_QSS,
    DANGER_OUTLINE_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_PRIMARY,
)


class _TransporterDialog(QDialog):
    """Add/Edit dialog for a transport / delivery person."""

    def __init__(self, transporter_data=None, parent=None):
        super().__init__(parent)
        self._data = transporter_data or {}
        self._is_edit = bool(transporter_data)
        self.setObjectName("TransporterDialog")
        self.setModal(True)
        self.setMinimumSize(520, 440)
        self.resize(540, 460)
        self.setStyleSheet(f"""
            QDialog#TransporterDialog {{
                background-color: {CARD_BG};
            }}
            QDialog#TransporterDialog QLabel {{
                color: {TEXT_PRIMARY};
                font-weight: 600;
                border: none;
                background: transparent;
            }}
            QDialog#TransporterDialog QGroupBox {{
                background-color: #FFFFFF;
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 8px;
                margin-top: 10px;
                padding: 14px 12px 12px 12px;
                font-weight: 700;
                color: {TEXT_PRIMARY};
            }}
            QDialog#TransporterDialog QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
            }}
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(14)

        self.grp_info = QGroupBox()
        self.form = QFormLayout(self.grp_info)
        self.form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.form.setHorizontalSpacing(14)
        self.form.setVerticalSpacing(10)

        self.lbl_name = QLabel()
        self.txt_name = QLineEdit(str(self._data.get("Full_Name") or ""))
        self.txt_name.setMinimumHeight(36)

        self.lbl_phone = QLabel()
        self.txt_phone = QLineEdit(str(self._data.get("Phone") or ""))
        self.txt_phone.setMinimumHeight(36)

        self.lbl_vehicle = QLabel()
        self.txt_vehicle = QLineEdit(str(self._data.get("Vehicle_Type") or ""))
        self.txt_vehicle.setMinimumHeight(36)

        self.lbl_plate = QLabel()
        self.txt_plate = QLineEdit(str(self._data.get("Vehicle_Plate") or ""))
        self.txt_plate.setMinimumHeight(36)

        self.lbl_id_card = QLabel()
        self.txt_id_card = QLineEdit(str(self._data.get("ID_Card_Number") or ""))
        self.txt_id_card.setMinimumHeight(36)

        self.lbl_zone = QLabel()
        self.txt_zone = QLineEdit(str(self._data.get("Zone_Area") or ""))
        self.txt_zone.setMinimumHeight(36)

        self.lbl_notes = QLabel()
        self.txt_notes = QLineEdit(str(self._data.get("Notes") or ""))
        self.txt_notes.setMinimumHeight(36)

        self.lbl_pin = QLabel()
        self.txt_pin = QLineEdit(str(self._data.get("Portal_PIN") or ""))
        self.txt_pin.setMaxLength(6)
        self.txt_pin.setMinimumHeight(36)

        self._inputs = (
            self.txt_name,
            self.txt_phone,
            self.txt_vehicle,
            self.txt_plate,
            self.txt_id_card,
            self.txt_zone,
            self.txt_notes,
            self.txt_pin,
        )

        self.form.addRow(self.lbl_name, self.txt_name)
        self.form.addRow(self.lbl_phone, self.txt_phone)
        self.form.addRow(self.lbl_pin, self.txt_pin)
        self.form.addRow(self.lbl_vehicle, self.txt_vehicle)
        self.form.addRow(self.lbl_plate, self.txt_plate)
        self.form.addRow(self.lbl_id_card, self.txt_id_card)
        self.form.addRow(self.lbl_zone, self.txt_zone)
        self.form.addRow(self.lbl_notes, self.txt_notes)
        self.chk_wh_approved = QCheckBox()
        self.chk_wh_approved.setChecked(bool(int(self._data.get("Is_Warehouse_Approved") or 0)))
        self.chk_wh_approved.setStyleSheet(
            "QCheckBox { font-weight:700; color:#0F766E; padding:4px 0; }"
        )
        self.form.addRow("", self.chk_wh_approved)
        lay.addWidget(self.grp_info, 1)

        btns = QHBoxLayout()
        btns.addStretch()

        self.btn_cancel = QPushButton()
        apply_button_icon(self.btn_cancel, "close_slate", 15)
        self.btn_cancel.setMinimumHeight(36)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton()
        apply_button_icon(self.btn_save, "save_white", 15)
        self.btn_save.setMinimumHeight(36)
        self.btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_save.clicked.connect(self._on_save)

        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_save)
        lay.addLayout(btns)

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        self.form.setLabelAlignment(Qt.AlignVCenter | (Qt.AlignRight if rtl else Qt.AlignLeft))
        align = Qt.AlignRight if rtl else Qt.AlignLeft
        for inp in self._inputs:
            inp.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
            inp.setAlignment(align)
        title_txt = (
            tr("master_data.transporters.dialog_title_edit")
            if self._is_edit
            else tr("master_data.transporters.dialog_title_add")
        )
        self.setWindowTitle(title_txt)
        self.grp_info.setTitle(title_txt)
        self.lbl_name.setText(tr("master_data.transporters.lbl_name"))
        self.txt_name.setPlaceholderText(tr("master_data.transporters.name_placeholder"))
        self.lbl_phone.setText(tr("master_data.transporters.lbl_phone"))
        self.txt_phone.setPlaceholderText(tr("master_data.transporters.phone_placeholder"))
        self.lbl_pin.setText(tr("master_data.transporters.lbl_pin"))
        self.txt_pin.setPlaceholderText(tr("master_data.transporters.pin_placeholder"))
        self.chk_wh_approved.setText(tr("master_data.transporters.chk_wh_approved"))
        self.lbl_vehicle.setText(tr("master_data.transporters.lbl_vehicle"))
        self.txt_vehicle.setPlaceholderText(tr("master_data.transporters.vehicle_placeholder"))
        self.lbl_plate.setText(tr("master_data.transporters.lbl_plate"))
        self.txt_plate.setPlaceholderText(tr("master_data.transporters.plate_placeholder"))
        self.lbl_id_card.setText(tr("master_data.transporters.lbl_id_card"))
        self.txt_id_card.setPlaceholderText(tr("master_data.transporters.id_card_placeholder"))
        self.lbl_zone.setText(tr("master_data.transporters.lbl_zone"))
        self.txt_zone.setPlaceholderText(tr("master_data.transporters.zone_placeholder"))
        self.lbl_notes.setText(tr("master_data.transporters.lbl_notes"))
        self.txt_notes.setPlaceholderText(tr("master_data.transporters.notes_placeholder"))
        self.btn_cancel.setText(tr("master_data.transporters.btn_cancel"))
        self.btn_save.setText(tr("master_data.transporters.btn_save"))

    def _on_save(self):
        if not self.txt_name.text().strip():
            QMessageBox.warning(
                self,
                tr("master_data.transporters.title_required"),
                tr("master_data.transporters.msg_name_required"),
            )
            self.txt_name.setFocus()
            return
        self.accept()

    def get_values(self):
        return {
            "Full_Name": self.txt_name.text().strip(),
            "Phone": self.txt_phone.text().strip(),
            "Portal_PIN": self.txt_pin.text().strip(),
            "Vehicle_Type": self.txt_vehicle.text().strip(),
            "Vehicle_Plate": self.txt_plate.text().strip(),
            "ID_Card_Number": self.txt_id_card.text().strip(),
            "Zone_Area": self.txt_zone.text().strip(),
            "Notes": self.txt_notes.text().strip(),
            "Is_Warehouse_Approved": 1 if self.chk_wh_approved.isChecked() else 0,
        }


class TransportersTab(QWidget):
    """CRUD workspace for Transporteurs / Responsables Transport inside Données de Base."""

    def __init__(self, data_manager, parent=None, defer_initial_load: bool = False):
        super().__init__(parent)
        self.data_manager = data_manager
        self._mgr = getattr(data_manager, "transporters", None)
        if self._mgr is None and getattr(data_manager, "db", None) is not None:
            self._mgr = TransporterManager(data_manager.db)
        self._rows = []
        self._has_loaded = False
        self._last_load_monotonic = 0.0
        self._auto_reload_interval_seconds = 15.0
        self._load_timer = QTimer(self)
        self._load_timer.setSingleShot(True)
        self._load_timer.timeout.connect(self._on_scheduled_load)
        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if not defer_initial_load and is_sync_test_mode():
            self.load_data()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        toolbar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setMinimumHeight(35)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filter)

        self.btn_add = QPushButton()
        apply_button_icon(self.btn_add, "plus_white", 15)
        self.btn_add.setMinimumHeight(35)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.open_add_dialog)

        self.btn_refresh = QPushButton()
        apply_button_icon(self.btn_refresh, "refresh", 15)
        self.btn_refresh.setMinimumHeight(35)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_data)

        toolbar.addWidget(self.search_input, 1)
        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_refresh)
        layout.addLayout(toolbar)

        self.table = QTableWidget(0, 10)
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnHidden(0, True)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(8, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(9, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self.open_edit_dialog)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        actions.addStretch()

        self.btn_edit = QPushButton()
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.open_edit_dialog)

        self.btn_delete = QPushButton()
        apply_button_icon(self.btn_delete, "trash", 15)
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_selected)

        actions.addWidget(self.btn_edit)
        actions.addWidget(self.btn_delete)
        layout.addLayout(actions)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("master_data.transporters.search_placeholder"))
        self.btn_add.setText(tr("master_data.transporters.btn_add"))
        self.btn_refresh.setText(tr("master_data.transporters.btn_refresh"))
        self.table.setHorizontalHeaderLabels([
            tr("master_data.transporters.headers.id"),
            tr("master_data.transporters.headers.name"),
            tr("master_data.transporters.headers.phone"),
            tr("master_data.transporters.headers.pin"),
            tr("master_data.transporters.headers.vehicle"),
            tr("master_data.transporters.headers.plate"),
            tr("master_data.transporters.headers.id_card"),
            tr("master_data.transporters.headers.zone"),
            tr("master_data.transporters.headers.approved"),
            tr("master_data.transporters.headers.notes"),
        ])
        self.btn_edit.setText(tr("master_data.transporters.btn_edit"))
        self.btn_delete.setText(tr("master_data.transporters.btn_delete"))
        if getattr(self, "_rows", None):
            self._apply_filter()

    def ensure_loaded(self, force: bool = False):
        now = time.monotonic()
        if force or not self._has_loaded or (now - self._last_load_monotonic) >= self._auto_reload_interval_seconds:
            if not self._load_timer.isActive():
                self._load_timer.start(0)

    def _on_scheduled_load(self):
        if shiboken6.isValid(self):
            self.load_data()

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_loaded()

    def load_data(self):
        if self._load_timer.isActive():
            self._load_timer.stop()

        mgr = self._mgr
        if mgr is None:
            self._rows = []
            self._apply_filter()
            return

        def _fetch():
            return mgr.get_all_transporters(only_active=True) or []

        def _on_success(rows):
            self._rows = list(rows)
            self._has_loaded = True
            self._last_load_monotonic = time.monotonic()
            self._apply_filter()

        def _on_error(e):
            logging.error(f"Error loading transporters: {e}")

        run_async(
            self,
            "transporters_load",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _apply_filter(self):
        q = self.search_input.text().strip()
        from database.name_search_utils import matches_bilingual_query
        filtered = [
            r for r in self._rows
            if not q or matches_bilingual_query(
                q,
                *(r.get(k) or "" for k in ("Full_Name", "Phone", "Vehicle_Type", "Vehicle_Plate", "ID_Card_Number", "Zone_Area", "Notes")),
            )
        ]
        self.table.setRowCount(0)
        for row_idx, r in enumerate(filtered):
            self.table.insertRow(row_idx)
            it_id = QTableWidgetItem(str(r["Transporter_ID"]))
            it_id.setData(Qt.UserRole, r)
            self.table.setItem(row_idx, 0, it_id)
            self.table.setItem(row_idx, 1, QTableWidgetItem(str(r.get("Full_Name") or "")))
            self.table.setItem(row_idx, 2, QTableWidgetItem(str(r.get("Phone") or "")))
            it_pin = QTableWidgetItem(str(r.get("Portal_PIN") or "—"))
            it_pin.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 3, it_pin)
            self.table.setItem(row_idx, 4, QTableWidgetItem(str(r.get("Vehicle_Type") or "")))
            self.table.setItem(row_idx, 5, QTableWidgetItem(str(r.get("Vehicle_Plate") or "")))
            self.table.setItem(row_idx, 6, QTableWidgetItem(str(r.get("ID_Card_Number") or "")))
            self.table.setItem(row_idx, 7, QTableWidgetItem(str(r.get("Zone_Area") or "")))
            is_app = bool(int(r.get("Is_Warehouse_Approved") or 0))
            it_app = QTableWidgetItem(
                tr("master_data.transporters.badge_approved")
                if is_app
                else tr("master_data.transporters.badge_standard")
            )
            it_app.setTextAlignment(Qt.AlignCenter)
            if is_app:
                it_app.setForeground(Qt.darkGreen)
            self.table.setItem(row_idx, 8, it_app)
            self.table.setItem(row_idx, 9, QTableWidgetItem(str(r.get("Notes") or "")))

    def _selected_row_data(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return it.data(Qt.UserRole) if it else None

    def open_add_dialog(self):
        dlg = _TransporterDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            try:
                self._mgr.add_transporter(dlg.get_values())
                self.load_data()
            except Exception as err:
                QMessageBox.critical(self, tr("master_data.transporters.title_error"), str(err))

    def open_edit_dialog(self):
        data = self._selected_row_data()
        if not data:
            QMessageBox.information(
                self,
                tr("master_data.transporters.title_selection"),
                tr("master_data.transporters.msg_select_edit"),
            )
            return
        dlg = _TransporterDialog(transporter_data=data, parent=self)
        if dlg.exec() == QDialog.Accepted:
            try:
                self._mgr.update_transporter(int(data["Transporter_ID"]), dlg.get_values())
                self.load_data()
            except Exception as err:
                QMessageBox.critical(self, tr("master_data.transporters.title_error"), str(err))

    def delete_selected(self):
        data = self._selected_row_data()
        if not data:
            QMessageBox.information(
                self,
                tr("master_data.transporters.title_selection"),
                tr("master_data.transporters.msg_select_delete"),
            )
            return
        ans = QMessageBox.question(
            self,
            tr("master_data.transporters.title_confirm"),
            tr("master_data.transporters.msg_delete_confirm", name=data.get("Full_Name")),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            try:
                self._mgr.delete_transporter(int(data["Transporter_ID"]))
                self.load_data()
            except Exception as err:
                QMessageBox.critical(self, tr("master_data.transporters.title_error"), str(err))
