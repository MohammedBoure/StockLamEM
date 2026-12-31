# -*- coding: utf-8 -*-
"""Bon de Retour and Client Wallet inspection dialogs."""

import os
from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money, format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen
from .._theme import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS
from ..order_desk_view import TABLE_STYLE
from ._admin_auth_modal import AdminAuthModal
from ._constants import logger

class BonRetourDialog(QDialog):
    """Dialog to process a Bon de Retour and issue a Versement Virtuel with zero cash drawer impact."""

    def __init__(
        self,
        data_manager=None,
        parent=None,
        order_data: Optional[Dict[str, Any]] = None,
        bon_lines: Optional[List[Dict[str, Any]]] = None,
        invoice_id: Optional[int] = None,
    ):
        super().__init__(parent)
        self.resize(860, 648)
        self.setMinimumSize(680, 480)
        self.setStyleSheet("""
            QDialog {
                background-color: #FFFFFF;
                color: #1E293B;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        self.data_manager = data_manager
        self._order_data: Dict[str, Any] = dict(order_data or {})
        self._bon_lines: List[Dict[str, Any]] = list(bon_lines or [])
        resolved_inv = int(invoice_id or self._order_data.get("Invoice_ID") or 0)
        if resolved_inv <= 0 and self._order_data.get("Order_ID") and self.data_manager is not None:
            _db = getattr(self.data_manager, "db", None)
            if _db is not None:
                try:
                    with _db.get_db_connection() as _conn:
                        _cur = _conn.cursor(dictionary=True)
                        try:
                            _cur.execute(
                                "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s ORDER BY Invoice_ID DESC LIMIT 1",
                                (int(self._order_data["Order_ID"]),),
                            )
                            _ir = _cur.fetchone()
                            if isinstance(_ir, dict) and isinstance(_ir.get("Invoice_ID"), int) and _ir["Invoice_ID"] > 0:
                                resolved_inv = int(_ir["Invoice_ID"])
                        finally:
                            _cur.close()
                except Exception:
                    pass
        self._fixed_invoice_id: Optional[int] = resolved_inv if resolved_inv > 0 else None
        resolved_cid = int(self._order_data.get("Client_ID") or 0)
        self._fixed_client_id: Optional[int] = resolved_cid if resolved_cid > 0 else None
        self._has_bon_context: bool = bool(self._order_data or self._fixed_invoice_id)
        self._return_mode: str = "PARTIEL"  # "PARTIEL" | "TOTAL"
        self._refund_mode: str = "WALLET"  # "WALLET" | "CASH"
        self.result_data: Optional[Dict[str, Any]] = None
        self._serial_detected: Optional[Dict[str, str]] = None
        self._init_ui()
        self.retranslate_ui()
        fit_dialog_to_screen(self, center=True)
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(7)

        banner_card = QFrame()
        banner_card.setObjectName("RetourFirewallBanner")
        banner_card.setStyleSheet("""
            QFrame#RetourFirewallBanner {
                background-color: #0F172A;
                border: none;
                border-radius: 10px;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        b_row = QHBoxLayout(banner_card)
        b_row.setContentsMargins(14, 10, 14, 10)
        b_row.setSpacing(12)

        b_icon_box = QLabel()
        b_icon_box.setFixedSize(42, 42)
        b_icon_box.setAlignment(Qt.AlignCenter)
        b_icon_box.setPixmap(get_duotone_icon("return_arrow_white", 22).pixmap(22, 22))
        b_icon_box.setStyleSheet("background:#B45309; border-radius:10px;")
        b_row.addWidget(b_icon_box)

        b_layout = QVBoxLayout()
        b_layout.setSpacing(2)
        self.b_title = QLabel()
        self.b_title.setStyleSheet("font-size: 15px; font-weight: 900; color: #FFFFFF;")
        b_layout.addWidget(self.b_title)
        self.b_desc = QLabel()
        self.b_desc.setWordWrap(True)
        self.b_desc.setStyleSheet("font-size: 11px; color: #CBD5E1;")
        b_layout.addWidget(self.b_desc)
        b_row.addLayout(b_layout, 1)

        b_badge = QLabel("BR-RET")
        b_badge.setAlignment(Qt.AlignCenter)
        b_badge.setStyleSheet(
            "background:#FEF3C7; color:#92400E; font-size:11px; font-weight:900; "
            "padding:4px 10px; border-radius:7px;"
        )
        b_row.addWidget(b_badge)
        layout.addWidget(banner_card)

        if self._has_bon_context:
            ctx_card = QFrame()
            ctx_card.setObjectName("RetourBonContextCard")
            ctx_card.setStyleSheet("""
                QFrame#RetourBonContextCard {
                    background-color: #F0FDFA;
                    border: 1px solid #99F6E4;
                    border-radius: 7px;
                }
                QLabel {
                    border: none;
                    background: transparent;
                }
            """)
            ctx_layout = QHBoxLayout(ctx_card)
            ctx_layout.setContentsMargins(12, 7, 12, 7)
            ctx_layout.setSpacing(12)
            self.lbl_ctx_summary = QLabel()
            self.lbl_ctx_summary.setWordWrap(True)
            self.lbl_ctx_summary.setStyleSheet("font-size: 12px; color: #0F172A;")
            ctx_layout.addWidget(self.lbl_ctx_summary)
            layout.addWidget(ctx_card)

        # Step 1 card: Product selection / optional serial
        step1 = QFrame()
        step1.setObjectName("RetourStep1")
        step1.setStyleSheet(
            "QFrame#RetourStep1 { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
        )
        s1_lay = QVBoxLayout(step1)
        s1_lay.setContentsMargins(12, 9, 12, 9)
        s1_lay.setSpacing(7)
        self.lbl_step1_title = QLabel()
        self.lbl_step1_title.setStyleSheet("font-size:12px; font-weight:800; color:#0F766E;")
        s1_lay.addWidget(self.lbl_step1_title)

        # Partial / Full return mode selector (shown when bon lines exist)
        self.btn_mode_partial: Optional[QPushButton] = None
        self.btn_mode_full: Optional[QPushButton] = None
        self.lbl_full_summary: Optional[QLabel] = None
        if self._bon_lines:
            mode_row = QHBoxLayout()
            mode_row.setSpacing(8)
            self.btn_mode_partial = QPushButton()
            self.btn_mode_partial.setCheckable(True)
            self.btn_mode_partial.setChecked(True)
            self.btn_mode_partial.setFixedHeight(40)
            self.btn_mode_partial.setCursor(Qt.PointingHandCursor)
            self.btn_mode_partial.clicked.connect(lambda: self._set_return_mode("PARTIEL"))
            self.btn_mode_full = QPushButton()
            self.btn_mode_full.setCheckable(True)
            self.btn_mode_full.setFixedHeight(40)
            self.btn_mode_full.setCursor(Qt.PointingHandCursor)
            self.btn_mode_full.clicked.connect(lambda: self._set_return_mode("TOTAL"))
            mode_row.addWidget(self.btn_mode_partial, 1)
            mode_row.addWidget(self.btn_mode_full, 1)
            s1_lay.addLayout(mode_row)

            self.lbl_full_summary = QLabel()
            self.lbl_full_summary.setWordWrap(True)
            self.lbl_full_summary.setVisible(False)
            self.lbl_full_summary.setStyleSheet(
                "background:#FEF3C7; color:#92400E; border:1px solid #F59E0B; "
                "border-radius:6px; padding:6px 10px; font-size:11.5px; font-weight:700;"
            )
            s1_lay.addWidget(self.lbl_full_summary)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        self.lbl_inv_id = QLabel()
        self.spn_inv = QSpinBox()
        self.spn_inv.setFixedHeight(32)
        self.spn_inv.setRange(1, 99999999)
        self.spn_inv.setValue(self._fixed_invoice_id or 1)
        form.addRow(self.lbl_inv_id, self.spn_inv)

        self.lbl_client_id = QLabel()
        self.spn_client = QSpinBox()
        self.spn_client.setFixedHeight(32)
        self.spn_client.setRange(1, 99999999)
        self.spn_client.setValue(self._fixed_client_id or 1)
        form.addRow(self.lbl_client_id, self.spn_client)

        if self._has_bon_context:
            if self._fixed_invoice_id:
                form.setRowVisible(self.spn_inv, False)
            if self._fixed_client_id:
                form.setRowVisible(self.spn_client, False)

        self.cbo_bon_product: Optional[QComboBox] = None
        if self._bon_lines:
            self.lbl_bon_product = QLabel("Article du bon :" if not is_rtl() else "المنتج من الوصل :")
            self.cbo_bon_product = QComboBox()
            self.cbo_bon_product.setFixedHeight(34)
            self.cbo_bon_product.setMinimumWidth(260)
            for line in self._bon_lines:
                p_id = int(line.get("product_id") or line.get("Product_ID") or 0)
                p_name = str(line.get("name") or line.get("Product_Name") or f"Produit #{p_id}")
                p_qty = int(line.get("quantity") or line.get("Quantity_Ordered") or 1)
                p_price = float(line.get("unit_price_ttc") or line.get("Unit_Price_TTC") or 0.0)
                self.cbo_bon_product.addItem(
                    f"{p_name}  ({p_qty}x — {format_money_ltr(p_price)})",
                    {"product_id": p_id, "price": p_price, "qty": p_qty, "name": p_name},
                )
            self.cbo_bon_product.currentIndexChanged.connect(self._on_bon_product_selected)
            form.addRow(self.lbl_bon_product, self.cbo_bon_product)

        self.lbl_serial = QLabel()
        self.txt_serial = QLineEdit()
        self.txt_serial.setFixedHeight(34)
        self.txt_serial.textChanged.connect(self._on_serial_changed)
        form.addRow(self.lbl_serial, self.txt_serial)

        self.lbl_serial_spacer = QLabel("")
        self.lbl_serial_info = QLabel()
        self.lbl_serial_info.setWordWrap(True)
        self.lbl_serial_info.setStyleSheet("font-size: 11px; color: #64748B;")
        form.addRow(self.lbl_serial_spacer, self.lbl_serial_info)

        s1_lay.addLayout(form)

        self._table_rows: List[Dict[str, Any]] = []
        self.tbl_retour: Optional[QTableWidget] = None
        if self._bon_lines:
            # 7-col ERP return table: pick exact lines, qty (1..sold), condition & optional serial per line
            self.tbl_retour = QTableWidget(len(self._bon_lines), 7)
            self.tbl_retour.setObjectName("BonRetourLinesTable")
            self.tbl_retour.setStyleSheet(
                TABLE_STYLE
                + "QTableWidget#BonRetourLinesTable::item { padding: 2px 4px; }"
            )
            self.tbl_retour.setAlternatingRowColors(True)
            self.tbl_retour.verticalHeader().setVisible(False)
            self.tbl_retour.setSelectionMode(QTableWidget.NoSelection)
            self.tbl_retour.setMinimumHeight(124)
            hdr = self.tbl_retour.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.Fixed)
            hdr.setSectionResizeMode(1, QHeaderView.Stretch)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
            hdr.setSectionResizeMode(3, QHeaderView.Fixed)
            hdr.setSectionResizeMode(4, QHeaderView.Fixed)
            hdr.setSectionResizeMode(5, QHeaderView.Fixed)
            hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
            self.tbl_retour.setColumnWidth(0, 40)
            self.tbl_retour.setColumnWidth(3, 106)
            self.tbl_retour.setColumnWidth(4, 172)
            self.tbl_retour.setColumnWidth(5, 122)

            _ic_ok = get_duotone_icon("check_circle", 13)
            _ic_sav = get_duotone_icon("alert_warning", 13)
            _ic_scrap = get_duotone_icon("trash", 13)

            for r_idx, line in enumerate(self._bon_lines):
                p_id = int(line.get("product_id") or line.get("Product_ID") or 0)
                p_name = str(line.get("name") or line.get("Product_Name") or f"Produit #{p_id}")
                p_qty = max(1, int(line.get("quantity") or line.get("Quantity_Ordered") or 1))
                p_price = float(line.get("unit_price_ttc") or line.get("Unit_Price_TTC") or 0.0)
                self.tbl_retour.setRowHeight(r_idx, 42)

                chk = QCheckBox()
                chk_wrap = QWidget()
                chk_wrap.setStyleSheet("background: transparent;")
                chk_lay = QHBoxLayout(chk_wrap)
                chk_lay.setContentsMargins(0, 0, 0, 0)
                chk_lay.setAlignment(Qt.AlignCenter)
                chk_lay.addWidget(chk)
                self.tbl_retour.setCellWidget(r_idx, 0, chk_wrap)

                it_name = QTableWidgetItem(p_name)
                it_name.setFlags(Qt.ItemIsEnabled)
                it_name.setToolTip(p_name)
                self.tbl_retour.setItem(r_idx, 1, it_name)

                it_sold = QTableWidgetItem(str(p_qty))
                it_sold.setTextAlignment(Qt.AlignCenter)
                it_sold.setFlags(Qt.ItemIsEnabled)
                self.tbl_retour.setItem(r_idx, 2, it_sold)

                spn_wrap = QWidget()
                spn_wrap.setStyleSheet("background: transparent;")
                spn_lay = QHBoxLayout(spn_wrap)
                spn_lay.setContentsMargins(4, 3, 4, 3)
                spn_lay.setAlignment(Qt.AlignCenter)
                spn_q = QSpinBox(spn_wrap)
                spn_q.setObjectName("RetourQtySpin")
                spn_q.setRange(1, p_qty)
                spn_q.setValue(p_qty)
                spn_q.setFixedSize(92, 30)
                spn_q.setAlignment(Qt.AlignCenter)
                spn_q.setStyleSheet(
                    "QSpinBox#RetourQtySpin { background:#FFFFFF; color:#0F172A; border:1px solid #CBD5E1; "
                    "border-radius:6px; padding:0 2px; font-size:12px; font-weight:700; min-height:28px; max-height:30px; }"
                    "QSpinBox#RetourQtySpin:focus { border:1.5px solid #0F766E; }"
                    "QSpinBox#RetourQtySpin::up-button, QSpinBox#RetourQtySpin::down-button { width:20px; }"
                )
                spn_lay.addWidget(spn_q)
                self.tbl_retour.setCellWidget(r_idx, 3, spn_wrap)

                cbo_c = QComboBox()
                cbo_c.setObjectName("RetourCondCombo")
                cbo_c.setFixedHeight(30)
                cbo_c.setIconSize(QSize(13, 13))
                cbo_c.setStyleSheet(
                    "QComboBox#RetourCondCombo { background:#FFFFFF; color:#0F172A; border:1px solid #CBD5E1; "
                    "border-radius:6px; padding:0 6px; font-size:11.5px; font-weight:700; min-height:28px; max-height:30px; }"
                    "QComboBox#RetourCondCombo:focus { border:1.5px solid #0F766E; }"
                )
                cbo_c.addItem(_ic_ok, "", "LIKE_NEW_RESTOCK")
                cbo_c.addItem(_ic_sav, "", "DEFECTIVE_NEEDS_SAV")
                cbo_c.addItem(_ic_scrap, "", "SCRAP_TOTAL_LOSS")
                self.tbl_retour.setCellWidget(r_idx, 4, cbo_c)

                txt_sn = QLineEdit()
                txt_sn.setObjectName("RetourSerialEdit")
                txt_sn.setFixedHeight(30)
                txt_sn.setStyleSheet(
                    "QLineEdit#RetourSerialEdit { background:#FFFFFF; color:#0F172A; border:1px solid #CBD5E1; "
                    "border-radius:6px; padding:0 6px; font-size:11.5px; min-height:28px; max-height:30px; }"
                    "QLineEdit#RetourSerialEdit:focus { border:1.5px solid #0F766E; }"
                )
                self.tbl_retour.setCellWidget(r_idx, 5, txt_sn)

                it_amt = QTableWidgetItem(format_money_ltr(0.0, currency="DA"))
                it_amt.setTextAlignment(Qt.AlignCenter)
                it_amt.setFlags(Qt.ItemIsEnabled)
                self.tbl_retour.setItem(r_idx, 6, it_amt)

                self._table_rows.append({
                    "product_id": p_id,
                    "name": p_name,
                    "sold_qty": p_qty,
                    "unit_price": p_price,
                    "chk": chk,
                    "spn_qty": spn_q,
                    "cbo_cond": cbo_c,
                    "txt_sn": txt_sn,
                    "it_amt": it_amt,
                })
                chk.toggled.connect(lambda _c: self._recalc_table_totals())
                spn_q.valueChanged.connect(lambda _v: self._recalc_table_totals())
                cbo_c.currentIndexChanged.connect(lambda _i: self._recalc_table_totals())

            s1_lay.addWidget(self.tbl_retour, 1)
        layout.addWidget(step1, 1 if self.tbl_retour is not None else 0)

        # Step 2 card: Inspection condition, value, reason & refund mode
        step2 = QFrame()
        step2.setObjectName("RetourStep2")
        step2.setStyleSheet(
            "QFrame#RetourStep2 { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
        )
        s2_lay = QVBoxLayout(step2)
        s2_lay.setContentsMargins(12, 9, 12, 9)
        s2_lay.setSpacing(7)
        self.lbl_step2_title = QLabel()
        self.lbl_step2_title.setStyleSheet("font-size:12px; font-weight:800; color:#0F766E;")
        s2_lay.addWidget(self.lbl_step2_title)

        form2 = QFormLayout()
        form2.setSpacing(7)
        form2.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        self.lbl_condition = QLabel()
        self.cbo_condition = QComboBox()
        self.cbo_condition.setFixedHeight(34)
        self.cbo_condition.setMinimumWidth(260)
        self.cbo_condition.addItem("", "LIKE_NEW_RESTOCK")
        self.cbo_condition.addItem("", "DEFECTIVE_NEEDS_SAV")
        self.cbo_condition.addItem("", "SCRAP_TOTAL_LOSS")
        self.cbo_condition.currentIndexChanged.connect(lambda _i: self._refresh_impact_strip())
        form2.addRow(self.lbl_condition, self.cbo_condition)

        self.lbl_cond_badge = QLabel()
        self.lbl_cond_badge.setWordWrap(True)
        form2.addRow(QLabel(""), self.lbl_cond_badge)

        self.lbl_credit_val = QLabel()
        self.spn_val = QDoubleSpinBox()
        self.spn_val.setFixedHeight(34)
        self.spn_val.setRange(0.0, 10000000.0)
        self.spn_val.setDecimals(2)
        initial_val = 0.0 if self._has_bon_context else 45000.0
        if self._bon_lines:
            first_price = float(self._bon_lines[0].get("unit_price_ttc") or self._bon_lines[0].get("Unit_Price_TTC") or 0.0)
            if first_price > 0:
                initial_val = first_price
        self.spn_val.setValue(initial_val)
        self.spn_val.valueChanged.connect(lambda _v: self._refresh_impact_strip())
        form2.addRow(self.lbl_credit_val, self.spn_val)

        order_no_for_reason = str(self._order_data.get("Order_Number") or "").strip()
        default_reason = (
            f"Retour sur bon {order_no_for_reason}"
            if order_no_for_reason
            else tr("desks.caisse.bon_retour.default_reason")
        )
        self.lbl_reason = QLabel()
        self.txt_reason = QLineEdit(default_reason)
        self.txt_reason.setFixedHeight(34)
        form2.addRow(self.lbl_reason, self.txt_reason)

        s2_lay.addLayout(form2)

        # Refund method toggle: Wallet (Avoir) vs Direct Cash Refund (with Admin approval & open Caisse)
        ref_row = QHBoxLayout()
        ref_row.setSpacing(8)
        self.btn_ref_wallet = QPushButton()
        self.btn_ref_wallet.setCheckable(True)
        self.btn_ref_wallet.setChecked(True)
        self.btn_ref_wallet.setFixedHeight(40)
        self.btn_ref_wallet.setIconSize(QSize(15, 15))
        self.btn_ref_wallet.setCursor(Qt.PointingHandCursor)
        self.btn_ref_wallet.clicked.connect(lambda: self._set_refund_mode("WALLET"))
        self.btn_ref_cash = QPushButton()
        self.btn_ref_cash.setCheckable(True)
        self.btn_ref_cash.setFixedHeight(40)
        self.btn_ref_cash.setIconSize(QSize(15, 15))
        self.btn_ref_cash.setCursor(Qt.PointingHandCursor)
        self.btn_ref_cash.clicked.connect(lambda: self._set_refund_mode("CASH"))
        ref_row.addWidget(self.btn_ref_wallet, 1)
        ref_row.addWidget(self.btn_ref_cash, 1)
        s2_lay.addLayout(ref_row)

        layout.addWidget(step2)

        if self.tbl_retour is not None:
            # Properly collapse unused QFormLayout rows so zero spacing or widget overlap remains
            form.setRowVisible(self.txt_serial, False)
            form.setRowVisible(self.lbl_serial_info, False)
            if self.cbo_bon_product is not None:
                form.setRowVisible(self.cbo_bon_product, False)
            form2.setRowVisible(self.cbo_condition, False)
            form2.setRowVisible(self.lbl_cond_badge, False)
            form2.setRowVisible(self.spn_val, False)
            if self.lbl_full_summary is not None:
                self.lbl_full_summary.setVisible(False)
            if self._table_rows:
                # Default: first row checked for fast partial return
                self._table_rows[0]["chk"].setChecked(True)

        # Live Financial & Stock Impact Summary Strip
        self.impact_card = QFrame()
        self.impact_card.setObjectName("RetourImpactCard")
        self.impact_card.setStyleSheet(
            "QFrame#RetourImpactCard { background:#ECFDF5; border:1.5px solid #6EE7B7; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
        )
        imp_lay = QHBoxLayout(self.impact_card)
        imp_lay.setContentsMargins(12, 7, 12, 7)
        imp_lay.setSpacing(12)
        self.lbl_imp_caisse = QLabel()
        self.lbl_imp_wallet = QLabel()
        self.lbl_imp_stock = QLabel()
        for lb in (self.lbl_imp_caisse, self.lbl_imp_wallet, self.lbl_imp_stock):
            lb.setAlignment(Qt.AlignCenter)
            lb.setWordWrap(True)
            imp_lay.addWidget(lb, 1)
        layout.addWidget(self.impact_card)

        if self.tbl_retour is None:
            layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setIcon(get_duotone_icon("close_slate", 16))
        self.btn_cancel.setIconSize(QSize(16, 16))
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#334155; border:1.5px solid #CBD5E1; "
            "border-radius:9px; font-size:12.5px; font-weight:800; padding:0 18px; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        self.btn_cancel.setFixedHeight(42)
        self.btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_cancel)

        self.btn_ok = QPushButton()
        self.btn_ok.setIcon(get_duotone_icon("return_arrow_white", 16))
        self.btn_ok.setIconSize(QSize(16, 16))
        self.btn_ok.setCursor(Qt.PointingHandCursor)
        self.btn_ok.setStyleSheet(
            "QPushButton { background:#B45309; color:#FFFFFF; border:none; "
            "border-radius:9px; font-size:12.5px; font-weight:900; padding:0 22px; }"
            "QPushButton:hover { background:#92400E; }"
        )
        self.btn_ok.setFixedHeight(42)
        self.btn_ok.clicked.connect(self._process_return)
        btn_row.addWidget(self.btn_ok)
        layout.addLayout(btn_row)

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.bon_retour.window_title"))
        self.b_title.setText(tr("desks.caisse.bon_retour.banner_title"))
        self.b_desc.setText(tr("desks.caisse.bon_retour.banner_desc"))
        if hasattr(self, "lbl_ctx_summary"):
            order_no = str(self._order_data.get("Order_Number") or f"#{self._order_data.get('Order_ID') or ''}").strip()
            client_name = str(self._order_data.get("Client_Name") or f"Client #{self._fixed_client_id or 1}").strip()
            inv_label = f"#{self._fixed_invoice_id}" if self._fixed_invoice_id else "—"
            if rtl:
                self.lbl_ctx_summary.setText(
                    f"<b>البون :</b> \u2066{order_no}\u2069  &nbsp;|&nbsp;  "
                    f"<b>الزبون :</b> {client_name}  &nbsp;|&nbsp;  "
                    f"<b>الفاتورة :</b> \u2066{inv_label}\u2069"
                )
            else:
                self.lbl_ctx_summary.setText(
                    f"<b>Bon :</b> {order_no}  &nbsp;|&nbsp;  <b>Client :</b> {client_name}  &nbsp;|&nbsp;  <b>Facture :</b> {inv_label}"
                )
        self.lbl_inv_id.setText(tr("desks.caisse.bon_retour.lbl_inv_id"))
        self.lbl_client_id.setText(tr("desks.caisse.bon_retour.lbl_client_id"))
        if hasattr(self, "lbl_bon_product"):
            self.lbl_bon_product.setText("المنتج من الوصل :" if rtl else "Article du bon :")
        self.lbl_serial.setText(
            "الرقم التسلسلي (اختياري) :" if rtl else "N° Série (optionnel) :"
        )
        self.txt_serial.setPlaceholderText(
            "اختياري — اتركه فارغًا إن لم يوجد رقم تسلسلي"
            if rtl
            else "Optionnel — laissez vide si pas de N° série"
        )
        if self._serial_detected:
            self.lbl_serial_info.setText(
                tr("desks.caisse.bon_retour.serial_info_detected", **self._serial_detected)
            )
        else:
            self.lbl_serial_info.setText(
                "يمكنك الإرجاع بالمنتج فقط دون إدخال الرقم التسلسلي."
                if rtl
                else "Vous pouvez retourner l'article sans saisir de numéro de série."
            )
        self.lbl_condition.setText(tr("desks.caisse.bon_retour.lbl_condition"))
        self.cbo_condition.setItemText(0, tr("desks.caisse.bon_retour.cond_like_new"))
        self.cbo_condition.setItemText(1, tr("desks.caisse.bon_retour.cond_defective"))
        self.cbo_condition.setItemText(2, tr("desks.caisse.bon_retour.cond_scrap"))
        self.lbl_credit_val.setText(tr("desks.caisse.bon_retour.lbl_credit_val"))
        self.spn_val.setSuffix(tr("desks.caisse.bon_retour.suffix_da"))
        self.lbl_reason.setText(tr("desks.caisse.bon_retour.lbl_reason"))
        self.btn_cancel.setText(tr("desks.caisse.bon_retour.btn_cancel"))
        self.btn_ok.setText(tr("desks.caisse.bon_retour.btn_confirm"))

        if hasattr(self, "lbl_step1_title"):
            self.lbl_step1_title.setText(
                "1. المنتج والرقم التسلسلي" if rtl else "1. Article & Numéro de série"
            )
        if hasattr(self, "lbl_step2_title"):
            self.lbl_step2_title.setText(
                "2. فحص الحالة وقيمة الإرجاع" if rtl else "2. État physique & Valeur d'avoir"
            )
        if hasattr(self, "btn_ref_wallet"):
            self.btn_ref_wallet.setText("رصيد في المحفظة (Avoir)" if rtl else "Avoir Portefeuille")
            self.btn_ref_cash.setText("استرجاع كاش مباشر (Espèces)" if rtl else "Remboursement Cash")
            self._apply_refund_styles()

        if self.tbl_retour is not None:
            self.tbl_retour.setHorizontalHeaderLabels(
                ["", "المنتج", "المُباع", "كمية الإرجاع", "الحالة", "السيريال", "المبلغ"]
                if rtl
                else ["", "Article", "Vendu", "Qté ret.", "État", "N° Série", "Montant"]
            )
            cond_labels = (
                ("سليمة (Stock)", "معطوبة (SAV)", "تلف (Waste)")
                if rtl
                else ("Bon état (Stock)", "Défectueux (SAV)", "Perte (Waste)")
            )
            sn_ph = "اختياري" if rtl else "Optionnel"
            for row in self._table_rows:
                cbo_c = row["cbo_cond"]
                for idx_c, txt_c in enumerate(cond_labels):
                    if idx_c < cbo_c.count():
                        cbo_c.setItemText(idx_c, txt_c)
                row["txt_sn"].setPlaceholderText(sn_ph)
            self.lbl_step1_title.setText(
                "1. اختر المنتجات والكميات المُرجَعة" if rtl else "1. Sélectionnez les articles et quantités à retourner"
            )
            self.lbl_step2_title.setText("2. سبب الإرجاع وطريقة الاسترجاع" if rtl else "2. Motif et mode de remboursement")
            if self.btn_mode_partial is not None and self.btn_mode_full is not None:
                self.btn_mode_partial.setText("إلغاء التحديد (اختيار يدوي)" if rtl else "Désélectionner tout (partiel)")
                self.btn_mode_full.setText("تحديد الكل (إرجاع كلي)" if rtl else "Tout sélectionner (total)")
                self._apply_mode_styles()
            self._recalc_table_totals()
            return

        if self.btn_mode_partial is not None and self.btn_mode_full is not None:
            self.btn_mode_partial.setText("إرجاع جزئي (منتج واحد)" if rtl else "Retour Partiel (1 article)")
            self.btn_mode_full.setText("إرجاع كلي (كامل البون)" if rtl else "Retour Total (tout le bon)")
            self._apply_mode_styles()
        self._refresh_impact_strip()

    def _apply_refund_styles(self) -> None:
        if not hasattr(self, "btn_ref_wallet"):
            return
        is_cash = self._refund_mode == "CASH"
        w_act = "QPushButton { background:#0F766E; color:#FFFFFF; border:1.5px solid #0F766E; border-radius:8px; font-weight:800; font-size:12px; }"
        c_act = "QPushButton { background:#DC2626; color:#FFFFFF; border:1.5px solid #DC2626; border-radius:8px; font-weight:800; font-size:12px; }"
        idle = "QPushButton { background:#FFFFFF; color:#334155; border:1.5px solid #CBD5E1; border-radius:8px; font-weight:700; font-size:12px; } QPushButton:hover { background:#F1F5F9; }"
        self.btn_ref_wallet.setChecked(not is_cash)
        self.btn_ref_cash.setChecked(is_cash)
        self.btn_ref_wallet.setStyleSheet(idle if is_cash else w_act)
        self.btn_ref_cash.setStyleSheet(c_act if is_cash else idle)
        self.btn_ref_wallet.setIcon(get_duotone_icon("kpi_wallet" if is_cash else "payment_white", 15))
        self.btn_ref_cash.setIcon(get_duotone_icon("payment_white" if is_cash else "wallet_out", 15))

    def _set_refund_mode(self, mode: str) -> None:
        self._refund_mode = "CASH" if str(mode).upper() == "CASH" else "WALLET"
        self._apply_refund_styles()
        if self.tbl_retour is not None:
            self._recalc_table_totals()
        else:
            self._refresh_impact_strip()

    def _recalc_table_totals(self) -> None:
        if self.tbl_retour is None:
            return
        rtl = is_rtl()
        tot_val = 0.0
        tot_qty = 0
        all_checked_full = bool(self._table_rows)
        for row in self._table_rows:
            is_chk = bool(row["chk"].isChecked())
            q = int(row["spn_qty"].value())
            row["spn_qty"].setEnabled(is_chk)
            row["cbo_cond"].setEnabled(is_chk)
            row["txt_sn"].setEnabled(is_chk)
            amt = (q * float(row["unit_price"])) if is_chk else 0.0
            row["it_amt"].setText(format_money_ltr(amt, currency="DA"))
            if is_chk:
                tot_val += amt
                tot_qty += q
                if q < int(row["sold_qty"]):
                    all_checked_full = False
            else:
                all_checked_full = False
        self._return_mode = "TOTAL" if all_checked_full else "PARTIEL"
        self.spn_val.setValue(round(tot_val, 2))
        self._apply_mode_styles()
        if hasattr(self, "lbl_imp_caisse"):
            mode_lbl = ("كلي" if rtl else "TOTAL") if all_checked_full else ("جزئي" if rtl else "PARTIEL")
            zero_s = "\u20660.00 DA\u2069"
            neg_s = f"\u2066-{format_money(tot_val)} DA\u2069"
            pos_s = f"\u2066+{format_money(tot_val)} DA\u2069"
            if self._refund_mode == "CASH":
                self.lbl_imp_caisse.setText(
                    f"<b>{'الكاس' if rtl else 'Caisse'} ({mode_lbl})</b><br/><span style='color:#B91C1C;font-weight:800;'>{neg_s}</span>"
                )
                self.lbl_imp_wallet.setText(
                    f"<b>{'محفظة الزبون' if rtl else 'Portefeuille client'}</b><br/><span style='color:#475569;font-weight:700;'>{zero_s}</span>"
                )
            else:
                self.lbl_imp_caisse.setText(
                    f"<b>{'الكاس' if rtl else 'Caisse'} ({mode_lbl})</b><br/><span style='color:#475569;font-weight:700;'>{zero_s}</span>"
                )
                self.lbl_imp_wallet.setText(
                    f"<b>{'محفظة الزبون' if rtl else 'Portefeuille client'}</b><br/><span style='color:#065F46;font-weight:800;'>{pos_s}</span>"
                )
            self.lbl_imp_stock.setText(
                f"<b>{'القطع المُرجَعة' if rtl else 'Pièces retournées'}</b><br/><span style='color:#0F766E;font-weight:800;'>\u2066{tot_qty}\u2069</span>"
            )

    def _apply_mode_styles(self) -> None:
        if self.btn_mode_partial is None or self.btn_mode_full is None:
            return
        act_qss = "QPushButton { background:#0F766E; color:#FFFFFF; border:1.5px solid #0F766E; border-radius:7px; font-weight:800; font-size:12px; }"
        idle_qss = "QPushButton { background:#FFFFFF; color:#334155; border:1.5px solid #CBD5E1; border-radius:7px; font-weight:700; font-size:12px; } QPushButton:hover { background:#F1F5F9; }"
        is_full = self._return_mode == "TOTAL"
        self.btn_mode_partial.setChecked(not is_full)
        self.btn_mode_full.setChecked(is_full)
        self.btn_mode_partial.setStyleSheet(idle_qss if is_full else act_qss)
        self.btn_mode_full.setStyleSheet(act_qss if is_full else idle_qss)

    def _set_return_mode(self, mode: str) -> None:
        self._return_mode = "TOTAL" if str(mode).upper() == "TOTAL" else "PARTIEL"
        is_full = self._return_mode == "TOTAL"
        if self.tbl_retour is not None:
            for row in self._table_rows:
                row["chk"].blockSignals(True)
                row["spn_qty"].blockSignals(True)
                row["chk"].setChecked(is_full)
                if is_full:
                    row["spn_qty"].setValue(int(row["sold_qty"]))
                row["chk"].blockSignals(False)
                row["spn_qty"].blockSignals(False)
            self._recalc_table_totals()
            return
        self._apply_mode_styles()
        if self.cbo_bon_product is not None:
            self.cbo_bon_product.setEnabled(not is_full)
        self.txt_serial.setEnabled(not is_full)
        if is_full and self._bon_lines:
            tot_val = 0.0
            tot_qty = 0
            parts = []
            for ln in self._bon_lines:
                q = max(1, int(ln.get("quantity") or ln.get("Quantity_Ordered") or 1))
                p = float(ln.get("unit_price_ttc") or ln.get("Unit_Price_TTC") or 0.0)
                nm = str(ln.get("name") or ln.get("Product_Name") or "")
                tot_qty += q
                tot_val += q * p
                parts.append(f"• {nm} ×{q} ({format_money_ltr(q * p)})")
            self.spn_val.setValue(round(tot_val, 2))
            self.spn_val.setReadOnly(True)
            if self.lbl_full_summary is not None:
                hdr = f"سيتم إرجاع كامل البون ({tot_qty} قطعة):" if is_rtl() else f"Tout le bon sera retourné ({tot_qty} pièce(s)) :"
                self.lbl_full_summary.setText(hdr + "\n" + "\n".join(parts))
                self.lbl_full_summary.setVisible(True)
        else:
            self.spn_val.setReadOnly(False)
            if self.lbl_full_summary is not None:
                self.lbl_full_summary.setVisible(False)
            if self.cbo_bon_product is not None:
                self._on_bon_product_selected(self.cbo_bon_product.currentIndex())
        self._refresh_impact_strip()

    def _refresh_impact_strip(self) -> None:
        if not hasattr(self, "lbl_imp_caisse"):
            return
        rtl = is_rtl()
        cond = str(self.cbo_condition.currentData() or "LIKE_NEW_RESTOCK")
        val = float(self.spn_val.value() or 0.0)
        val_txt = format_money_ltr(val)
        is_full = self._return_mode == "TOTAL"
        qty_disp = (
            sum(max(1, int(ln.get("quantity") or ln.get("Quantity_Ordered") or 1)) for ln in self._bon_lines)
            if (is_full and self._bon_lines)
            else 1
        )
        mode_lbl = ("كلي" if rtl else "TOTAL") if is_full else ("جزئي" if rtl else "PARTIEL")
        if cond == "LIKE_NEW_RESTOCK":
            badge_txt = "سليمة — تعود تلقائياً إلى المخزون الصالح (IN_STOCK)" if rtl else "Bon état — Retour automatique en stock (IN_STOCK)"
            badge_style = "color:#065F46; background:#D1FAE5; border-radius:5px; padding:3px 8px; font-size:11px; font-weight:700;"
            stock_txt = f"<b>{'المخزون' if rtl else 'Stock'}</b><br/><span dir='ltr' style='color:#065F46;font-weight:800;'>+{qty_disp} IN_STOCK</span>"
        elif cond == "DEFECTIVE_NEEDS_SAV":
            badge_txt = "معطوبة — تُحوّل إلى الصيانة SAV (لا تعود للمخزون الصالح)" if rtl else "Défectueux — Orienté SAV (hors stock vendable)"
            badge_style = "color:#92400E; background:#FEF3C7; border-radius:5px; padding:3px 8px; font-size:11px; font-weight:700;"
            stock_txt = f"<b>{'المخزون' if rtl else 'Stock'}</b><br/><span dir='ltr' style='color:#92400E;font-weight:800;'>{qty_disp} SAV</span>"
        else:
            badge_txt = "تالفة بالكامل — تُسجّل في الإتلاف (Waste)" if rtl else "Irréparable — Comptabilisé en perte (Waste)"
            badge_style = "color:#991B1B; background:#FEE2E2; border-radius:5px; padding:3px 8px; font-size:11px; font-weight:700;"
            stock_txt = f"<b>{'المخزون' if rtl else 'Stock'}</b><br/><span dir='ltr' style='color:#991B1B;font-weight:800;'>{qty_disp} Waste</span>"
        self.lbl_cond_badge.setText(badge_txt)
        self.lbl_cond_badge.setStyleSheet(badge_style)
        zero_s = "\u20660.00 DA\u2069"
        neg_s = f"\u2066-{format_money(val)} DA\u2069"
        pos_s = f"\u2066+{format_money(val)} DA\u2069"
        if self._refund_mode == "CASH":
            self.lbl_imp_caisse.setText(
                f"<b>{'الكاس' if rtl else 'Caisse'} ({mode_lbl})</b><br/><span style='color:#B91C1C;font-weight:800;'>{neg_s}</span>"
            )
            self.lbl_imp_wallet.setText(
                f"<b>{'محفظة الزبون' if rtl else 'Portefeuille client'}</b><br/><span style='color:#475569;font-weight:700;'>{zero_s}</span>"
            )
        else:
            self.lbl_imp_caisse.setText(
                f"<b>{'الكاس' if rtl else 'Caisse'} ({mode_lbl})</b><br/><span style='color:#475569;font-weight:700;'>{zero_s}</span>"
            )
            self.lbl_imp_wallet.setText(
                f"<b>{'محفظة الزبون' if rtl else 'Portefeuille client'}</b><br/><span style='color:#065F46;font-weight:800;'>{pos_s}</span>"
            )
        self.lbl_imp_stock.setText(stock_txt)

    def _on_bon_product_selected(self, index: int) -> None:
        if self.cbo_bon_product is None or index < 0:
            return
        data = self.cbo_bon_product.itemData(index)
        try:
            p_val = float(data.get("price") if isinstance(data, dict) else (data or 0.0))
            if p_val > 0:
                self.spn_val.setValue(p_val)
        except (TypeError, ValueError):
            pass

    def _on_serial_changed(self, text: str) -> None:
        sn = (text or "").strip()
        if len(sn) < 3 or not self.data_manager or not hasattr(self.data_manager, "serials"):
            return
        try:
            details = self.data_manager.serials.get_serial_details(sn)
            if details and isinstance(details, dict):
                inv_id = details.get("Original_Sales_Invoice_ID")
                cid = details.get("Resolved_Client_ID") or details.get("Original_Client_ID")
                price = float(details.get("Selling_Price_TTC") or 0.0)
                if inv_id and not self._fixed_invoice_id:
                    self.spn_inv.setValue(int(inv_id))
                if cid and not self._fixed_client_id:
                    self.spn_client.setValue(int(cid))
                if price > 0:
                    self.spn_val.setValue(price)
                p_name = details.get("Product_Name") or tr("desks.caisse.bon_retour.default_product_name")
                c_name = details.get("Original_Client_Name") or tr(
                    "desks.caisse.bon_retour.default_client_name", id=cid or 1
                )
                inv_no = details.get("Original_Invoice_No") or f"#{inv_id or 1}"
                self._serial_detected = {"product": p_name, "client": c_name, "invoice": inv_no}
                self.lbl_serial_info.setText(
                    tr("desks.caisse.bon_retour.serial_info_detected", **self._serial_detected)
                )
        except Exception as err:
            logger.debug(f"Serial auto-lookup in BonRetourDialog skipped: {err}")

    def _process_return(self) -> None:
        table_selected: List[Dict[str, Any]] = []
        if self.tbl_retour is not None:
            for row in self._table_rows:
                if not row["chk"].isChecked():
                    continue
                q = max(1, int(row["spn_qty"].value()))
                unit_p = float(row["unit_price"])
                sn_row = str(row["txt_sn"].text() or "").strip()
                item_d: Dict[str, Any] = {
                    "inspection_condition": row["cbo_cond"].currentData(),
                    "unit_credit_value": Decimal(str(round(unit_p * q, 2))),
                }
                if sn_row:
                    item_d["serial_number"] = sn_row
                else:
                    item_d["product_id"] = int(row["product_id"])
                    item_d["quantity"] = q
                table_selected.append(item_d)
            if not table_selected:
                QMessageBox.warning(
                    self,
                    "لم يتم تحديد منتج" if is_rtl() else "Aucun article sélectionné",
                    "يرجى تحديد منتج واحد على الأقل للإرجاع." if is_rtl() else "Veuillez cocher au moins un article à retourner.",
                )
                return
        is_full = self._return_mode == "TOTAL" and bool(self._bon_lines)
        sn = "" if (is_full or self.tbl_retour is not None) else self.txt_serial.text().strip()
        selected_product_id = 0
        if self.tbl_retour is None and not is_full and self.cbo_bon_product is not None and self.cbo_bon_product.currentIndex() >= 0:
            pdata = self.cbo_bon_product.currentData()
            if isinstance(pdata, dict):
                selected_product_id = int(pdata.get("product_id") or 0)
        if self.tbl_retour is None and not is_full and not sn and selected_product_id <= 0:
            QMessageBox.warning(
                self,
                tr("desks.caisse.bon_retour.msg_missing_title"),
                tr("desks.caisse.bon_retour.msg_missing_body"),
            )
            return
        resolved_client_name = str(
            (self._serial_detected or {}).get("client")
            or self._order_data.get("Client_Name")
            or ""
        ).strip()
        low_cname = resolved_client_name.lower()
        if self._refund_mode == "WALLET" and any(tok in low_cname for tok in ("comptoir", "passager", "زبون عابر")):
            QMessageBox.warning(
                self,
                "Client Comptoir / زبون عابر",
                "Impossible de créditer un avoir portefeuille pour un Client Comptoir.\n"
                "اختر «استرجاع كاش مباشر» أو سجّل زبوناً لإضافة رصيد في المحفظة.",
            )
            return
        # Double-return guard: ensure cumulative returned value never exceeds original invoice total
        db_chk = getattr(self.data_manager, "db", None)
        req_val = float(self.spn_val.value() or 0.0)
        if db_chk and self.spn_inv.value() > 0 and req_val > 0:
            try:
                with db_chk.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        cur.execute(
                            "SELECT COALESCE(Total_Amount_TTC, 0) AS inv_tot FROM Sales_Invoices WHERE Invoice_ID = %s LIMIT 1",
                            (int(self.spn_inv.value()),),
                        )
                        ir = cur.fetchone()
                        cur.execute(
                            "SELECT COALESCE(SUM(Total_Return_Value), 0) AS ret_tot FROM Return_Bonds WHERE Original_Invoice_ID = %s",
                            (int(self.spn_inv.value()),),
                        )
                        rr = cur.fetchone()
                    finally:
                        cur.close()
                inv_tot = float(ir.get("inv_tot") or 0.0) if isinstance(ir, dict) else 0.0
                ret_tot = float(rr.get("ret_tot") or 0.0) if isinstance(rr, dict) else 0.0
                rem_returnable = max(0.0, round(inv_tot - ret_tot, 2))
                if inv_tot > 0.0 and req_val > rem_returnable + 0.01:
                    QMessageBox.warning(
                        self,
                        "تجاوز قيمة البون" if is_rtl() else "Dépassement du bon",
                        (
                            f"لا يمكن إرجاع مبلغ ({format_money_ltr(req_val)}) يتجاوز القيمة المتبقية من البون!\n"
                            f"الأصلي: {format_money_ltr(inv_tot)} | المُرجَع سابقاً: {format_money_ltr(ret_tot)} | المتبقي القابل للإرجاع: {format_money_ltr(rem_returnable)}."
                            if is_rtl()
                            else f"Impossible de retourner {format_money_ltr(req_val)} : dépasse le montant restant du bon !\n"
                            f"Original : {format_money_ltr(inv_tot)} | Déjà retourné : {format_money_ltr(ret_tot)} | Restant retournable : {format_money_ltr(rem_returnable)}."
                        ),
                    )
                    return
            except Exception as err:
                logger.warning("Double-return guard skipped: %s", err)
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=resolved_client_name or f"Client #{self.spn_client.value()}",
            requested_amount=float(self.spn_val.value()),
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Bon de Retour",
            header_title="Validation Administrateur Requise (Retour Produit & Avoir)",
            amount_label="Valeur de retour :",
            confirm_text="Autoriser le retour",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)
        try:
            if self.data_manager and hasattr(self.data_manager, "bonds"):
                uid = authorized_uid or int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                if self.tbl_retour is not None:
                    return_items = table_selected
                    reason_prefix = "Retour TOTAL — " if is_full else "Retour PARTIEL — "
                elif is_full:
                    cond_val = self.cbo_condition.currentData()
                    return_items = []
                    for ln in self._bon_lines:
                        pid = int(ln.get("product_id") or ln.get("Product_ID") or 0)
                        q = max(1, int(ln.get("quantity") or ln.get("Quantity_Ordered") or 1))
                        p = float(ln.get("unit_price_ttc") or ln.get("Unit_Price_TTC") or 0.0)
                        if pid > 0:
                            return_items.append({
                                "inspection_condition": cond_val,
                                "unit_credit_value": Decimal(str(round(p * q, 2))),
                                "product_id": pid,
                                "quantity": q,
                            })
                    reason_prefix = "Retour TOTAL — "
                else:
                    return_item: Dict[str, Any] = {
                        "inspection_condition": self.cbo_condition.currentData(),
                        "unit_credit_value": Decimal(str(self.spn_val.value())),
                    }
                    if sn:
                        return_item["serial_number"] = sn
                    else:
                        return_item["product_id"] = selected_product_id
                        return_item["quantity"] = 1
                    return_items = [return_item]
                    reason_prefix = "Retour PARTIEL — "
                raw_reason = self.txt_reason.text().strip()
                final_reason = (
                    raw_reason
                    if raw_reason.startswith("Retour TOTAL") or raw_reason.startswith("Retour PARTIEL")
                    else f"{reason_prefix}{raw_reason}"
                )
                self.result_data = self.data_manager.bonds.process_bon_retour(
                    original_invoice_id=self.spn_inv.value(),
                    client_id=self.spn_client.value(),
                    received_by_user_id=uid,
                    return_reason=final_reason,
                    returned_serials=return_items,
                    verify_dispatched_on_invoice=True,
                    refund_mode=self._refund_mode,
                )
                # Auto-generate clean printable A4 Bon de Retour PDF (BR-RET-...)
                try:
                    from ui.widgets.appliance_desks.bon_pdf_export.return_bon_pdf import export_return_bon_pdf
                    name_by_pid = {
                        int(ln.get("product_id") or ln.get("Product_ID") or 0): str(ln.get("name") or ln.get("Product_Name") or "")
                        for ln in self._bon_lines
                    }
                    pdf_items = []
                    for it in return_items:
                        it_copy = dict(it)
                        if not it_copy.get("name"):
                            it_copy["name"] = name_by_pid.get(int(it_copy.get("product_id") or 0), "")
                        pdf_items.append(it_copy)
                    br_num = str((self.result_data or {}).get("return_bond_number") or "BR-RET")
                    export_return_bon_pdf(
                        return_bond_number=br_num,
                        order_number=str(self._order_data.get("Order_Number") or f"#{self._order_data.get('Order_ID') or ''}"),
                        client_name=resolved_client_name,
                        client_phone=str(self._order_data.get("Client_Phone") or self._order_data.get("Delivery_Phone") or ""),
                        invoice_label=f"#{self.spn_inv.value()}",
                        return_mode="TOTAL" if is_full else "PARTIEL",
                        reason=final_reason,
                        items=pdf_items,
                        original_total=float(self._order_data.get("Total_Amount_TTC") or 0.0),
                        return_total=float(self.spn_val.value() or 0.0),
                        approved_by=f"Admin #{uid}",
                        refund_mode=self._refund_mode,
                        open_after=(not bool(os.environ.get("PYTEST_CURRENT_TEST"))),
                    )
                except Exception as pdf_err:
                    logger.warning("Bon de Retour PDF generation skipped: %s", pdf_err)
            else:
                self.result_data = {
                    "success": True,
                    "return_bond_number": "BR-SIM-001",
                    "credited_virtual_amount": self.spn_val.value(),
                    "physical_till_delta": 0.0,
                }
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, tr("desks.caisse.bon_retour.msg_error_title"), str(err))


class ClientWalletDialog(QDialog):
    """
    Dialog allowing cashiers to view the Versement & Virtual Credit Wallet balance of any client.
    Displays:
    - Versement (Dépôt Espèces en Caisse)
    - Versement Virtuel (Avoirs Retours & SAV)
    - Total Portefeuille Disponible
    - Historique des transactions récentes
    """

    def __init__(self, data_manager=None, parent=None, default_client_id: Optional[int] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.default_client_id = default_client_id
        self.resize(700, 520)
        self.setMinimumSize(500, 380)
        self.setModal(True)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_clients()

    def _init_ui(self):
        self.setStyleSheet("""
            QDialog {
                background-color: #FFFFFF;
                color: #1E293B;
            }
            QLabel {
                border: none;
                background: transparent;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Minimalist Header + Client Selector Row (no extra container frames)
        sel_layout = QHBoxLayout()
        sel_layout.setContentsMargins(0, 0, 0, 0)
        sel_layout.setSpacing(10)

        self.lbl_c = QLabel()
        self.lbl_c.setStyleSheet("font-weight: 700; color: #334155; font-size: 12px; border: none; background: transparent;")
        sel_layout.addWidget(self.lbl_c)

        self.cbo_clients = QComboBox()
        self.cbo_clients.setEditable(True)
        self.cbo_clients.setFixedHeight(34)
        self.cbo_clients.setStyleSheet("""
            QComboBox {
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 4px;
                padding: 4px 10px;
                font-size: 12px;
                color: #1E293B;
            }
            QComboBox:focus {
                border: 1.5px solid #007572;
            }
            QComboBox::drop-down {
                border: none;
                width: 20px;
            }
        """)
        self.cbo_clients.currentIndexChanged.connect(self._on_client_selection_changed)
        sel_layout.addWidget(self.cbo_clients, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 13))
        self.btn_refresh.setIconSize(QSize(13, 13))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #007572;
                border: 1px solid #007572;
                font-weight: 700;
                font-size: 11px;
                padding: 0 12px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #E6F4F1; }
        """)
        self.btn_refresh.clicked.connect(self._refresh_client_wallet)
        sel_layout.addWidget(self.btn_refresh)

        layout.addLayout(sel_layout)

        # 3 Clean Scoped Metric KPI Cards (strictly scoped by objectName so QLabel children never get borders)
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(10)

        self.card_real = self._create_kpi_card(
            obj_name="WalletCardReal",
            title="",
            value="0.00 DA",
            accent_color="#007572",
            bg_color="#F0FDFA",
            border_color="#BCE3DC",
        )
        cards_layout.addWidget(self.card_real)

        self.card_virt = self._create_kpi_card(
            obj_name="WalletCardVirt",
            title="",
            value="0.00 DA",
            accent_color="#0284C7",
            bg_color="#F0F9FF",
            border_color="#BAE6FD",
        )
        cards_layout.addWidget(self.card_virt)

        self.card_tot = self._create_kpi_card(
            obj_name="WalletCardTot",
            title="",
            value="0.00 DA",
            accent_color="#0F172A",
            bg_color="#F8FAFC",
            border_color="#CBD5E1",
        )
        cards_layout.addWidget(self.card_tot)

        layout.addLayout(cards_layout)

        self.table_tx = QTableWidget()
        self.table_tx.setColumnCount(5)
        self.table_tx.setStyleSheet(TABLE_STYLE)
        self.table_tx.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table_tx.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.table_tx.verticalHeader().setVisible(False)
        self.table_tx.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_tx.setAlternatingRowColors(True)
        layout.addWidget(self.table_tx, 1)

        # Bottom close button
        btn_box = QHBoxLayout()
        btn_box.addStretch()

        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedHeight(36)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #475569;
                border: 1.5px solid #CBD5E1;
                font-weight: 700;
                font-size: 12px;
                padding: 0 20px;
                border-radius: 5px;
            }
            QPushButton:hover { background-color: #F1F5F9; border-color: #94A3B8; color: #1E293B; }
        """)
        self.btn_close.clicked.connect(self.accept)
        btn_box.addWidget(self.btn_close)
        layout.addLayout(btn_box)

    def _create_kpi_card(self, obj_name, title, value, accent_color, bg_color, border_color):
        card = QFrame()
        card.setObjectName(obj_name)
        card.setStyleSheet(f"""
            QFrame#{obj_name} {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 6px;
            }}
            QFrame#{obj_name} QLabel {{
                border: none;
                background: transparent;
            }}
        """)
        l = QVBoxLayout(card)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(2)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("lbl_kpi_title")
        lbl_t.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {accent_color}; border: none; background: transparent;")
        l.addWidget(lbl_t)

        lbl_v = QLabel(value)
        lbl_v.setObjectName("lbl_kpi_val")
        lbl_v.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {accent_color}; border: none; background: transparent;")
        l.addWidget(lbl_v)
        return card

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.caisse.wallet_dialog.window_title"))
        self.lbl_c.setText(tr("desks.caisse.wallet_dialog.lbl_client"))
        self.btn_refresh.setText(tr("desks.caisse.wallet_dialog.btn_refresh"))
        self.btn_close.setText(tr("desks.caisse.wallet_dialog.btn_close"))
        for card, key in (
            (self.card_real, "desks.caisse.wallet_dialog.card_real_title"),
            (self.card_virt, "desks.caisse.wallet_dialog.card_virt_title"),
            (self.card_tot, "desks.caisse.wallet_dialog.card_tot_title"),
        ):
            lbl_t = card.findChild(QLabel, "lbl_kpi_title")
            if lbl_t:
                lbl_t.setText(tr(key))
        self.table_tx.setHorizontalHeaderLabels([
            tr("desks.caisse.wallet_dialog.col_datetime"),
            tr("desks.caisse.wallet_dialog.col_type"),
            tr("desks.caisse.wallet_dialog.col_amount"),
            tr("desks.caisse.wallet_dialog.col_new_balance"),
            tr("desks.caisse.wallet_dialog.col_notes"),
        ])
        if self.cbo_clients.count() > 0:
            self._refresh_client_wallet()

    def _load_clients(self):
        clients = []
        if self.data_manager and hasattr(self.data_manager, "clients"):
            try:
                if hasattr(self.data_manager.clients, "get_all_clients"):
                    clients = self.data_manager.clients.get_all_clients() or []
                elif hasattr(self.data_manager.clients, "get_all_clients_with_balances"):
                    clients = self.data_manager.clients.get_all_clients_with_balances() or []
            except Exception as e:
                logger.error(f"Error loading clients: {e}")

        if not clients and self.default_client_id:
            clients = [{"Client_ID": self.default_client_id, "Client_Name": f"Client #{self.default_client_id}"}]

        self.cbo_clients.blockSignals(True)
        self.cbo_clients.clear()
        target_index = 0
        for idx, c in enumerate(clients):
            cid = c.get("Client_ID") or c.get("id") or (idx + 1)
            name = c.get("Client_Name") or f"Client #{cid}"
            phone = c.get("Phone") or ""
            disp = f"{name} (ID: {cid})" + (f" - {phone}" if phone else "")
            self.cbo_clients.addItem(disp, cid)
            if self.default_client_id and int(cid) == int(self.default_client_id):
                target_index = idx

        if self.cbo_clients.count() > 0:
            self.cbo_clients.setCurrentIndex(target_index)
        self.cbo_clients.blockSignals(False)

        self._refresh_client_wallet()

    def _on_client_selection_changed(self):
        self._refresh_client_wallet()

    def _refresh_client_wallet(self):
        cid = self.cbo_clients.currentData()
        if not cid:
            return

        wallet_info = {"current_balance": 0.0, "real_deposit_balance": 0.0, "virtual_credit_balance": 0.0}
        txs = []
        if self.data_manager and hasattr(self.data_manager, "bonds"):
            try:
                wallet_info = self.data_manager.bonds.get_client_wallet(int(cid))
                if hasattr(self.data_manager.bonds, "get_client_wallet_transactions"):
                    txs = self.data_manager.bonds.get_client_wallet_transactions(int(cid))
            except Exception as e:
                logger.error(f"Error fetching wallet details for client {cid}: {e}")

        real_val = float(wallet_info.get("real_deposit_balance", 0.0))
        virt_val = float(wallet_info.get("virtual_credit_balance", 0.0))
        tot_val = float(wallet_info.get("current_balance", 0.0))

        lbl_r = self.card_real.findChild(QLabel, "lbl_kpi_val")
        if lbl_r:
            lbl_r.setText(f"{format_money(real_val)} DA")

        lbl_v = self.card_virt.findChild(QLabel, "lbl_kpi_val")
        if lbl_v:
            lbl_v.setText(f"{format_money(virt_val)} DA")

        lbl_t = self.card_tot.findChild(QLabel, "lbl_kpi_val")
        if lbl_t:
            lbl_t.setText(f"{format_money(tot_val)} DA")

        # Populate Transactions Table
        self.table_tx.setRowCount(0)
        type_labels = {
            "REAL_CASH_VERSEMENT": tr("desks.caisse.wallet_dialog.tx_real_cash"),
            "RETURN_VIRTUAL_CREDIT": tr("desks.caisse.wallet_dialog.tx_return_virtual"),
            "SAV_IRREPARABLE_COMPENSATION": tr("desks.caisse.wallet_dialog.tx_sav_comp"),
            "SALES_PURCHASE_DEBIT": tr("desks.caisse.wallet_dialog.tx_sales_debit"),
            "ADMIN_ADJUSTMENT": tr("desks.caisse.wallet_dialog.tx_admin_adj"),
            "CASH_DISBURSEMENT_REFUND": tr("desks.caisse.wallet_dialog.tx_cash_refund"),
        }
        for tx in txs:
            row = self.table_tx.rowCount()
            self.table_tx.insertRow(row)

            dt = str(tx.get("Created_At") or "")[:19]
            self.table_tx.setItem(row, 0, QTableWidgetItem(dt))

            raw_t = str(tx.get("Transaction_Type") or "")
            it_type = QTableWidgetItem(type_labels.get(raw_t, raw_t))
            self.table_tx.setItem(row, 1, it_type)

            amt = float(tx.get("Amount") or 0.0)
            is_credit = raw_t in ("REAL_CASH_VERSEMENT", "RETURN_VIRTUAL_CREDIT", "SAV_IRREPARABLE_COMPENSATION")
            amt_str = f"{'+' if is_credit else '-'} {format_money(amt)} DA"
            it_amt = QTableWidgetItem(amt_str)
            it_amt.setForeground(QColor("#007572" if is_credit else "#DC2626"))
            it_amt.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_tx.setItem(row, 2, it_amt)

            bal_after = float(tx.get("Balance_After") or 0.0)
            it_bal = QTableWidgetItem(f"{format_money(bal_after)} DA")
            it_bal.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.table_tx.setItem(row, 3, it_bal)

            notes = str(tx.get("Transaction_Notes") or "")
            self.table_tx.setItem(row, 4, QTableWidgetItem(notes))
