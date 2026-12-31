# -*- coding: utf-8 -*-
"""
Master Data tab for managing Types de Décharges (Données de Base -> Types de Décharges).
"""

import logging
import time
import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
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

from i18n import get_translator, is_rtl, tr
from database.decharge_manager import DechargeManager
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.icons import apply_button_icon
from ui.theme_tokens import CLEAN_TABLE_QSS, DANGER_OUTLINE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS


class _DechargeTypeDialog(QDialog):
    def __init__(self, type_data=None, parent=None):
        super().__init__(parent)
        self._is_edit = bool(type_data)
        self.setModal(True)
        self.resize(420, 200)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)
        self.lbl_name = QLabel()
        self.txt_name = QLineEdit(str((type_data or {}).get("Type_Name") or ""))
        self.txt_name.setMinimumHeight(34)
        self.lbl_desc = QLabel()
        self.txt_desc = QLineEdit(str((type_data or {}).get("Description") or ""))
        self.txt_desc.setMinimumHeight(34)
        form.addRow(self.lbl_name, self.txt_name)
        form.addRow(self.lbl_desc, self.txt_desc)
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_cancel = QPushButton()
        apply_button_icon(self.btn_cancel, "close_slate", 15)
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_save = QPushButton()
        apply_button_icon(self.btn_save, "save_white", 15)
        self.btn_save.setMinimumHeight(34)
        self.btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_save.clicked.connect(self._on_save)

        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_save)
        lay.addLayout(btns)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(
            tr("master_data.decharge_types.dialog_title_edit")
            if self._is_edit
            else tr("master_data.decharge_types.dialog_title_add")
        )
        self.lbl_name.setText(tr("master_data.decharge_types.lbl_name"))
        self.txt_name.setPlaceholderText(tr("master_data.decharge_types.name_placeholder"))
        self.lbl_desc.setText(tr("master_data.decharge_types.lbl_desc"))
        self.txt_desc.setPlaceholderText(tr("master_data.decharge_types.desc_placeholder"))
        self.btn_cancel.setText(tr("master_data.decharge_types.btn_cancel"))
        self.btn_save.setText(tr("master_data.decharge_types.btn_save"))

    def _on_save(self):
        if not self.txt_name.text().strip():
            QMessageBox.warning(
                self,
                tr("master_data.decharge_types.title_required"),
                tr("master_data.decharge_types.msg_name_required"),
            )
            self.txt_name.setFocus()
            return
        self.accept()

    def get_values(self):
        return self.txt_name.text().strip(), self.txt_desc.text().strip()


class DechargeTypesTab(QWidget):
    """CRUD workspace for Types de Décharges inside Données de Base."""

    def __init__(self, data_manager, parent=None, defer_initial_load: bool = False):
        super().__init__(parent)
        self.data_manager = data_manager
        self._mgr = getattr(data_manager, "decharges", None)
        if self._mgr is None and getattr(data_manager, "db", None) is not None:
            self._mgr = DechargeManager(data_manager.db)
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

        self.table = QTableWidget(0, 3)
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnHidden(0, True)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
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
        self.search_input.setPlaceholderText(tr("master_data.decharge_types.search_placeholder"))
        self.btn_add.setText(tr("master_data.decharge_types.btn_add"))
        self.btn_refresh.setText(tr("master_data.decharge_types.btn_refresh"))
        self.table.setHorizontalHeaderLabels([
            tr("master_data.decharge_types.headers.id"),
            tr("master_data.decharge_types.headers.name"),
            tr("master_data.decharge_types.headers.desc"),
        ])
        self.btn_edit.setText(tr("master_data.decharge_types.btn_edit"))
        self.btn_delete.setText(tr("master_data.decharge_types.btn_delete"))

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
            return mgr.get_all_types(only_active=True) or []

        def _on_success(rows):
            self._rows = list(rows)
            self._has_loaded = True
            self._last_load_monotonic = time.monotonic()
            self._apply_filter()

        def _on_error(e):
            logging.error(f"Error loading decharge types: {e}")

        run_async(
            self,
            "decharge_types_load",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _apply_filter(self):
        q = self.search_input.text().strip().lower()
        filtered = [
            r for r in self._rows
            if not q or q in str(r.get("Type_Name") or "").lower() or q in str(r.get("Description") or "").lower()
        ]
        self.table.setRowCount(0)
        for row_idx, r in enumerate(filtered):
            self.table.insertRow(row_idx)
            it_id = QTableWidgetItem(str(r["Type_ID"]))
            it_id.setData(Qt.UserRole, r)
            self.table.setItem(row_idx, 0, it_id)
            self.table.setItem(row_idx, 1, QTableWidgetItem(str(r.get("Type_Name") or "")))
            self.table.setItem(row_idx, 2, QTableWidgetItem(str(r.get("Description") or "")))

    def _selected_row_data(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        it = self.table.item(row, 0)
        return it.data(Qt.UserRole) if it else None

    def open_add_dialog(self):
        dlg = _DechargeTypeDialog(parent=self)
        if dlg.exec() == QDialog.Accepted:
            name, desc = dlg.get_values()
            try:
                self._mgr.add_type(name, desc)
                self.load_data()
            except Exception as err:
                QMessageBox.critical(self, tr("master_data.decharge_types.title_error"), str(err))

    def open_edit_dialog(self):
        data = self._selected_row_data()
        if not data:
            QMessageBox.information(
                self,
                tr("master_data.decharge_types.title_selection"),
                tr("master_data.decharge_types.msg_select_edit"),
            )
            return
        dlg = _DechargeTypeDialog(type_data=data, parent=self)
        if dlg.exec() == QDialog.Accepted:
            name, desc = dlg.get_values()
            try:
                self._mgr.update_type(int(data["Type_ID"]), name, desc, is_active=True)
                self.load_data()
            except Exception as err:
                QMessageBox.critical(self, tr("master_data.decharge_types.title_error"), str(err))

    def delete_selected(self):
        data = self._selected_row_data()
        if not data:
            QMessageBox.information(
                self,
                tr("master_data.decharge_types.title_selection"),
                tr("master_data.decharge_types.msg_select_delete"),
            )
            return
        ans = QMessageBox.question(
            self,
            tr("master_data.decharge_types.title_confirm"),
            tr("master_data.decharge_types.msg_delete_confirm", name=data.get("Type_Name")),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            try:
                self._mgr.delete_type(int(data["Type_ID"]))
                self.load_data()
            except Exception as err:
                QMessageBox.critical(self, tr("master_data.decharge_types.title_error"), str(err))
