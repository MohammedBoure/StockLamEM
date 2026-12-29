# -*- coding: utf-8 -*-
"""Sales price modification and price audit history dialogs."""

import datetime
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLineEdit, QComboBox, QHBoxLayout, QPushButton, QLabel, QMessageBox,
    QFrame, QTableWidget, QTableWidgetItem, QHeaderView, QGroupBox, QAbstractItemView, QCheckBox,
    QDoubleSpinBox, QGridLayout,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_quantity
from ui.theme_tokens import (
    BRAND_TEAL, CARD_BG, BORDER_CONTROL, BORDER_HAIRLINE, TEXT_PRIMARY, STATUS_WARN,
    CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, scoped_dialog_qss,
)
from decimal import Decimal

class PriceHistoryDialog(QDialog):
    """نافذة سجل تتبع تعديلات أسعار البيع للوط أو المنتج"""

    def __init__(self, manager, parent=None, batch_id=None, product_id=None, product_name=""):
        super().__init__(parent)
        self.manager = manager
        self.batch_id = batch_id
        self.product_id = product_id
        self.product_name = product_name or tr("inventory.common.product")

        self.setObjectName("PriceHistoryDialog")
        self.setModal(True)
        self.resize(880, 500)
        self.setStyleSheet(scoped_dialog_qss("PriceHistoryDialog", bg=CARD_BG))

        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_history()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet(f"font-size: 14px; color: {BRAND_TEAL}; padding: 4px 0;")
        layout.addWidget(self.lbl_title)

        self.table = QTableWidget()
        self.table.setColumnCount(8)
        header = self.table.horizontalHeader()
        for c in range(8):
            header.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(7, QHeaderView.Stretch)

        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table)

        btn_box = QHBoxLayout()
        btn_box.addStretch()
        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setMinimumHeight(34)
        self.btn_close.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_close.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_close)
        layout.addLayout(btn_box)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.dialogs.price_history.title", product=self.product_name))
        self.lbl_title.setText(tr("inventory.dialogs.price_history.header_html", product=self.product_name))
        self.table.setHorizontalHeaderLabels([
            tr("inventory.dialogs.price_history.headers.datetime"),
            tr("inventory.dialogs.price_history.headers.user"),
            tr("inventory.dialogs.price_history.headers.lot"),
            tr("inventory.dialogs.price_history.headers.price_type"),
            tr("inventory.dialogs.price_history.headers.old_price"),
            tr("inventory.dialogs.price_history.headers.new_price"),
            tr("inventory.dialogs.price_history.headers.diff"),
            tr("inventory.dialogs.price_history.headers.reason"),
        ])
        self.btn_close.setText(tr("common.close"))

    def load_history(self):
        try:
            logs = self.manager.batches.get_price_change_history(
                product_id=self.product_id,
                batch_id=self.batch_id,
                limit=200
            )
            self.table.setRowCount(0)
            if not logs:
                self.table.insertRow(0)
                item = QTableWidgetItem(tr("inventory.dialogs.price_history.empty_msg"))
                item.setTextAlignment(Qt.AlignCenter)
                item.setForeground(QColor("#7f8c8d"))
                self.table.setItem(0, 0, item)
                self.table.setSpan(0, 0, 1, 8)
                return

            for r, log in enumerate(logs):
                self.table.insertRow(r)
                dt_str = str(log.get('Changed_At', ''))[:19]
                user_str = log.get('Changed_By_Name') or tr("inventory.dialogs.price_history.system_user")
                lot_str = log.get('Lot_Number') or "---"
                price_type = log.get('Price_Type') or tr("inventory.dialogs.price_history.default_price_type")
                old_p = float(log.get('Old_Price') or 0.0)
                new_p = float(log.get('New_Price') or 0.0)
                diff = new_p - old_p
                reason = log.get('Reason') or "---"

                def _item(text, align=Qt.AlignLeft | Qt.AlignVCenter, color=None, bold=False):
                    it = QTableWidgetItem(str(text))
                    it.setTextAlignment(align)
                    if color:
                        it.setForeground(color)
                    if bold:
                        font = it.font()
                        font.setBold(True)
                        it.setFont(font)
                    return it

                self.table.setItem(r, 0, _item(dt_str))
                self.table.setItem(r, 1, _item(user_str))
                self.table.setItem(r, 2, _item(lot_str, align=Qt.AlignCenter))
                self.table.setItem(r, 3, _item(price_type, bold=True))
                self.table.setItem(r, 4, _item(format_money(old_p), align=Qt.AlignRight | Qt.AlignVCenter))
                self.table.setItem(r, 5, _item(format_money(new_p), align=Qt.AlignRight | Qt.AlignVCenter, bold=True))

                diff_color = QColor("#27ae60") if diff > 0 else (QColor("#c0392b") if diff < 0 else QColor("#7f8c8d"))
                diff_sign = "+" if diff > 0 else ""
                diff_str = f"{diff_sign}{format_money(diff)}"
                self.table.setItem(r, 6, _item(diff_str, align=Qt.AlignRight | Qt.AlignVCenter, color=diff_color, bold=True))
                self.table.setItem(r, 7, _item(reason))

        except Exception as e:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.dialogs.price_history.load_error", error=e))

class ModifySalesPricesDialog(QDialog):
    """حوار تعديل أسعار البيع (Prix Vente 1, 2, 3, 4 et TVA) مع احتساب الهامش والتدقيق"""

    def __init__(self, batch_data, manager, parent=None):
        super().__init__(parent)
        self.batch_data = batch_data
        self.manager = manager
        self.current_user = getattr(parent, 'current_user', None) if parent else None

        self.setObjectName("ModifySalesPricesDialog")
        self.setModal(True)
        self.resize(650, 520)
        self.setStyleSheet(scoped_dialog_qss("ModifySalesPricesDialog", bg=CARD_BG))

        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _prices_group_qss(self):
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return f"""
            QGroupBox#ModifyPricesGroup {{
                font-weight: 700;
                color: {BRAND_TEAL};
                border: 1px solid {BORDER_HAIRLINE};
                border-radius: 8px;
                margin-top: 6px;
                padding-top: 14px;
                background-color: {CARD_BG};
            }}
            QGroupBox#ModifyPricesGroup::title {{
                subcontrol-origin: margin;
                {side}
                padding: 0 6px;
                background-color: {CARD_BG};
            }}
            QGroupBox#ModifyPricesGroup QDoubleSpinBox,
            QGroupBox#ModifyPricesGroup QComboBox,
            QGroupBox#ModifyPricesGroup QLineEdit {{
                background-color: {CARD_BG};
                border: 1px solid {BORDER_CONTROL};
                border-radius: 6px;
                padding: 4px 8px;
                min-height: 28px;
                font-size: 12px;
                color: {TEXT_PRIMARY};
            }}
            QGroupBox#ModifyPricesGroup QDoubleSpinBox:focus,
            QGroupBox#ModifyPricesGroup QComboBox:focus,
            QGroupBox#ModifyPricesGroup QLineEdit:focus {{
                border: 1.5px solid {BRAND_TEAL};
            }}
        """

    def _audit_group_qss(self):
        side = "right: 10px;" if is_rtl() else "left: 10px;"
        return f"""
            QGroupBox#ModifyAuditGroup {{
                font-weight: 700;
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_HAIRLINE};
                border-radius: 8px;
                margin-top: 6px;
                padding-top: 14px;
                background-color: {CARD_BG};
            }}
            QGroupBox#ModifyAuditGroup::title {{
                subcontrol-origin: margin;
                {side}
                padding: 0 6px;
                background-color: {CARD_BG};
            }}
        """

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        # 1. Product & Batch Summary Card
        card = QFrame()
        card.setObjectName("ModifyPriceBatchCard")
        card.setStyleSheet("""
            QFrame#ModifyPriceBatchCard {
                background-color: #f8fafc;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 4px;
                padding: 8px;
            }
            QFrame#ModifyPriceBatchCard QLabel {
                font-size: 12px;
                color: #2c3e50;
                border: none;
                background: transparent;
            }
        """)
        card_layout = QGridLayout(card)
        card_layout.setContentsMargins(5, 5, 5, 5)
        card_layout.setSpacing(8)

        prod_name = self.batch_data.get('Product_Name', '---')
        lot_no = self.batch_data.get('Lot_Number', '---')
        stock_qty = format_quantity(self.batch_data.get('Quantity_Current', 0))
        unit_str = self.batch_data.get('Stock_Unit') or tr("inventory.dialogs.unpack_transfer.unit_generic")

        # Coût d'achat pour calcul de marge
        self.unit_cost_ht = float(self.batch_data.get('Unit_Price_Received', 0.0) or 0.0)
        disc = float(self.batch_data.get('Discount_Percent', 0.0) or 0.0) / 100.0
        tax = float(self.batch_data.get('Tax_Rate_Percent', 0.0) or 0.0) / 100.0
        self.unit_cost_ttc = self.unit_cost_ht * (1 - disc) * (1 + tax)

        self.lbl_card_prod = QLabel()
        self.lbl_card_lot = QLabel()
        self.lbl_card_stock = QLabel()
        self.lbl_card_cost_ht = QLabel()
        self.lbl_card_cost_ttc = QLabel()

        card_layout.addWidget(self.lbl_card_prod, 0, 0)
        card_layout.addWidget(QLabel(f"<b>{prod_name}</b>"), 0, 1, 1, 3)

        card_layout.addWidget(self.lbl_card_lot, 1, 0)
        card_layout.addWidget(QLabel(lot_no), 1, 1)

        card_layout.addWidget(self.lbl_card_stock, 1, 2)
        card_layout.addWidget(QLabel(f"<b>{stock_qty} {unit_str}</b>"), 1, 3)

        card_layout.addWidget(self.lbl_card_cost_ht, 2, 0)
        card_layout.addWidget(QLabel(f"{format_money(self.unit_cost_ht)} DA"), 2, 1)

        card_layout.addWidget(self.lbl_card_cost_ttc, 2, 2)
        card_layout.addWidget(QLabel(f"{format_money(self.unit_cost_ttc)} DA"), 2, 3)

        main_layout.addWidget(card)

        # 2. Formulaire des Prix de Vente
        self.group_prices = QGroupBox()
        self.group_prices.setObjectName("ModifyPricesGroup")
        self.group_prices.setStyleSheet(self._prices_group_qss())

        form_layout = QGridLayout(self.group_prices)
        form_layout.setContentsMargins(12, 12, 12, 12)
        form_layout.setSpacing(10)

        # Prix Vente 1 (Principal)
        self.lbl_p1 = QLabel()
        form_layout.addWidget(self.lbl_p1, 0, 0)
        self.spin_p1 = QDoubleSpinBox()
        self.spin_p1.setRange(0.0, 99999999.99)
        self.spin_p1.setDecimals(2)
        self.spin_p1.setValue(float(self.batch_data.get('Selling_Price_HT', 0.0) or 0.0))
        self.spin_p1.setSuffix(" DA")
        self.spin_p1.valueChanged.connect(self._update_margin_label)
        form_layout.addWidget(self.spin_p1, 0, 1)

        self.lbl_margin = QLabel()
        self.lbl_margin.setStyleSheet("font-size: 11px; font-weight: bold;")
        form_layout.addWidget(self.lbl_margin, 0, 2)

        # TVA Vente (masquée — 0%)
        self.lbl_tva_v = QLabel()
        self.lbl_tva_v.setVisible(False)
        form_layout.addWidget(self.lbl_tva_v, 1, 0)
        self.spin_tva = QDoubleSpinBox()
        self.spin_tva.setRange(0.0, 100.0)
        self.spin_tva.setDecimals(2)
        self.spin_tva.setValue(0.0)
        self.spin_tva.setSuffix(" %")
        self.spin_tva.setVisible(False)
        form_layout.addWidget(self.spin_tva, 1, 1)

        # Prix Vente 2
        self.lbl_p2 = QLabel()
        form_layout.addWidget(self.lbl_p2, 2, 0)
        self.spin_p2 = QDoubleSpinBox()
        self.spin_p2.setRange(0.0, 99999999.99)
        self.spin_p2.setDecimals(2)
        self.spin_p2.setValue(float(self.batch_data.get('Selling_Price_HT_2', 0.0) or 0.0))
        self.spin_p2.setSuffix(" DA")
        form_layout.addWidget(self.spin_p2, 2, 1)

        # Prix Vente 3
        self.lbl_p3 = QLabel()
        form_layout.addWidget(self.lbl_p3, 3, 0)
        self.spin_p3 = QDoubleSpinBox()
        self.spin_p3.setRange(0.0, 99999999.99)
        self.spin_p3.setDecimals(2)
        self.spin_p3.setValue(float(self.batch_data.get('Selling_Price_HT_3', 0.0) or 0.0))
        self.spin_p3.setSuffix(" DA")
        form_layout.addWidget(self.spin_p3, 3, 1)

        # Prix Vente 4
        self.lbl_p4 = QLabel()
        form_layout.addWidget(self.lbl_p4, 4, 0)
        self.spin_p4 = QDoubleSpinBox()
        self.spin_p4.setRange(0.0, 99999999.99)
        self.spin_p4.setDecimals(2)
        self.spin_p4.setValue(float(self.batch_data.get('Selling_Price_HT_4', 0.0) or 0.0))
        self.spin_p4.setSuffix(" DA")
        form_layout.addWidget(self.spin_p4, 4, 1)

        main_layout.addWidget(self.group_prices)

        # 3. Scope & Audit Reason
        self.group_audit = QGroupBox()
        self.group_audit.setObjectName("ModifyAuditGroup")
        self.group_audit.setStyleSheet(self._audit_group_qss())
        audit_layout = QVBoxLayout(self.group_audit)
        audit_layout.setContentsMargins(12, 12, 12, 12)
        audit_layout.setSpacing(8)

        reason_layout = QHBoxLayout()
        self.lbl_reason = QLabel()
        reason_layout.addWidget(self.lbl_reason)
        self.combo_reason = QComboBox()
        self.combo_reason.setEditable(True)
        for reason_key in ("periodic", "supplier_hike", "market", "promo", "typo", "other"):
            self.combo_reason.addItem("", reason_key)
        reason_layout.addWidget(self.combo_reason, 1)
        audit_layout.addLayout(reason_layout)

        self.cb_all_batches = QCheckBox()
        self.cb_all_batches.setStyleSheet(f"font-weight: 700; color: {STATUS_WARN}; padding-top: 4px;")
        audit_layout.addWidget(self.cb_all_batches)

        main_layout.addWidget(self.group_audit)

        # 4. Action Buttons
        btn_bar = QHBoxLayout()

        self.btn_history = QPushButton()
        self.btn_history.setCursor(Qt.PointingHandCursor)
        self.btn_history.setMinimumHeight(34)
        self.btn_history.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_history.clicked.connect(self.open_history_view)
        btn_bar.addWidget(self.btn_history)

        btn_bar.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)
        btn_bar.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setMinimumHeight(36)
        self.btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_save.clicked.connect(self.save_prices)
        btn_bar.addWidget(self.btn_save)

        main_layout.addLayout(btn_bar)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        prod_name = self.batch_data.get('Product_Name') or tr("inventory.common.product")
        self.setWindowTitle(tr("inventory.dialogs.modify_prices.title", product=prod_name))
        self.lbl_card_prod.setText(tr("inventory.dialogs.modify_prices.lbl_product"))
        self.lbl_card_lot.setText(tr("inventory.dialogs.modify_prices.lbl_lot"))
        self.lbl_card_stock.setText(tr("inventory.dialogs.modify_prices.lbl_stock"))
        self.lbl_card_cost_ht.setText(tr("inventory.dialogs.modify_prices.lbl_cost_ht"))
        self.lbl_card_cost_ttc.setText(tr("inventory.dialogs.modify_prices.lbl_cost_ttc"))
        self.group_prices.setTitle(tr("inventory.dialogs.modify_prices.grp_prices"))
        self.group_prices.setStyleSheet(self._prices_group_qss())
        self.lbl_p1.setText(tr("inventory.dialogs.modify_prices.lbl_p1"))
        self.lbl_tva_v.setText(tr("inventory.dialogs.modify_prices.lbl_tva"))
        self.lbl_p2.setText(tr("inventory.dialogs.modify_prices.lbl_p2"))
        self.lbl_p3.setText(tr("inventory.dialogs.modify_prices.lbl_p3"))
        self.lbl_p4.setText(tr("inventory.dialogs.modify_prices.lbl_p4"))
        self.group_audit.setTitle(tr("inventory.dialogs.modify_prices.grp_audit"))
        self.group_audit.setStyleSheet(self._audit_group_qss())
        self.lbl_reason.setText(tr("inventory.dialogs.modify_prices.lbl_reason"))
        curr_idx = self.combo_reason.currentIndex()
        for idx in range(self.combo_reason.count()):
            rk = self.combo_reason.itemData(idx)
            if rk:
                self.combo_reason.setItemText(idx, tr(f"inventory.dialogs.modify_prices.reasons.{rk}"))
        if 0 <= curr_idx < self.combo_reason.count():
            self.combo_reason.setCurrentIndex(curr_idx)
        self.cb_all_batches.setText(tr("inventory.dialogs.modify_prices.chk_all_batches"))
        self.btn_history.setText(tr("inventory.dialogs.modify_prices.btn_history"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_save.setText(tr("inventory.dialogs.modify_prices.btn_save"))
        self._update_margin_label()

    def _update_margin_label(self):
        p1 = self.spin_p1.value()
        if self.unit_cost_ht > 0 and p1 > 0:
            margin_da = p1 - self.unit_cost_ht
            margin_pct = (margin_da / self.unit_cost_ht) * 100.0
            color = "#27ae60" if margin_da >= 0 else "#c0392b"
            sign = "+" if margin_da >= 0 else ""
            self.lbl_margin.setText(
                tr(
                    "inventory.dialogs.modify_prices.margin_fmt",
                    sign=sign,
                    amount=format_money(margin_da),
                    pct=f"{margin_pct:.1f}",
                )
            )
            self.lbl_margin.setStyleSheet(f"font-size: 11px; font-weight: bold; color: {color};")
        else:
            self.lbl_margin.setText("")

    def open_history_view(self):
        dlg = PriceHistoryDialog(
            manager=self.manager,
            parent=self,
            batch_id=self.batch_data.get('Batch_ID'),
            product_id=self.batch_data.get('Product_ID'),
            product_name=self.batch_data.get('Product_Name', '')
        )
        dlg.exec()

    def save_prices(self):
        user_id = getattr(self.current_user, 'get', lambda k, d=None: None)('User_ID') if self.current_user else None
        if not user_id and hasattr(self.parent(), 'window'):
            win = self.parent().window()
            if hasattr(win, 'current_user') and isinstance(win.current_user, dict):
                user_id = win.current_user.get('User_ID')

        new_prices = {
            'Selling_Price_HT': Decimal(str(self.spin_p1.value())),
            'Selling_Price_HT_2': Decimal(str(self.spin_p2.value())),
            'Selling_Price_HT_3': Decimal(str(self.spin_p3.value())),
            'Selling_Price_HT_4': Decimal(str(self.spin_p4.value())),
            'Selling_TVA_Percent': Decimal(str(self.spin_tva.value()))
        }

        update_all = self.cb_all_batches.isChecked()
        reason = self.combo_reason.currentText().strip()

        success, err, count = self.manager.batches.update_batch_sales_prices(
            batch_id=self.batch_data['Batch_ID'],
            new_prices=new_prices,
            update_all_product_batches=update_all,
            reason=reason,
            user_id=user_id
        )

        if success:
            msg = tr("inventory.dialogs.modify_prices.save_success", count=count)
            if update_all:
                msg += tr("inventory.dialogs.modify_prices.save_success_sync")
            QMessageBox.information(self, tr("common.success"), msg)
            super().accept()
        else:
            QMessageBox.critical(self, tr("common.error"), tr("inventory.dialogs.modify_prices.save_error", err=err))
