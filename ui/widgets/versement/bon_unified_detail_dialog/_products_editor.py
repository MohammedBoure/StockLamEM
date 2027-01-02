# -*- coding: utf-8 -*-
"""Catalog search, line editing, totals preview, and save mixin for BonUnifiedDetailDialog."""

import logging
from decimal import Decimal
from typing import Any, Dict, List

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidgetItem,
    QWidget,
)

from i18n import is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ..bon_money_choice_dialog import BonMoneyChoiceDialog

logger = logging.getLogger("StockLam.UI.BonUnifiedDetailDialog")


class _UnifiedBonProductsEditorMixin:
    """Manages product catalog filtering, line add/qty/price/remove, admin gate, and save."""

    def _filter_catalog(self) -> None:
        if not hasattr(self, "cat_table"):
            return
        q = self.txt_cat_search.text().strip().lower()
        res: List[Dict[str, Any]] = []
        for p in self._catalog_items:
            if q:
                hay = " ".join([
                    str(p.get("Product_Name") or ""),
                    str(p.get("Primary_Ref") or ""),
                    str(p.get("All_Refs") or ""),
                    str(p.get("Manuf_Cat_No") or ""),
                    str(p.get("Barcode") or ""),
                    str(p.get("Split_Partner_Barcode") or ""),
                    str(p.get("Brand_Mark") or ""),
                    str(p.get("Category_Name") or ""),
                    str(p.get("Color_Finish") or ""),
                ]).lower()
                if q not in hay:
                    continue
            res.append(p)
        self._filtered_catalog = res[:80]
        self.cat_table.setRowCount(0)
        for row_idx, p in enumerate(self._filtered_catalog):
            self.cat_table.insertRow(row_idx)
            p_name = str(p.get("Product_Name") or "")
            it_name = QTableWidgetItem(p_name)
            it_name.setToolTip(p_name)
            self.cat_table.setItem(row_idx, 0, it_name)

            ref_c = str(p.get("Primary_Ref") or p.get("Manuf_Cat_No") or p.get("Barcode") or "—")
            it_ref = QTableWidgetItem(ref_c)
            it_ref.setTextAlignment(Qt.AlignCenter)
            it_ref.setToolTip(ref_c)
            self.cat_table.setItem(row_idx, 1, it_ref)

            phys_raw = p.get("Physical_Qty") if p.get("Physical_Qty") is not None else p.get("Physical_Stock_Qty")
            phys_q = int(phys_raw or 0)
            avail = int(p.get("Available_Theoretical_Qty") if p.get("Available_Theoretical_Qty") is not None else phys_q)
            it_stk = QTableWidgetItem(str(avail))
            it_stk.setTextAlignment(Qt.AlignCenter)
            it_stk.setForeground(QColor("#15803D" if avail > 0 else ("#D97706" if phys_q > 0 else "#DC2626")))
            self.cat_table.setItem(row_idx, 2, it_stk)

            can_add = (avail > 0 or phys_q > 0) and not self.read_only
            it_add = QTableWidgetItem("+" if can_add else "—")
            it_add.setTextAlignment(Qt.AlignCenter)
            f_add = it_add.font()
            f_add.setBold(True)
            f_add.setPointSize(12)
            it_add.setFont(f_add)
            if can_add:
                it_add.setForeground(QColor("#0F766E"))
                it_add.setBackground(QColor("#CCFBF1"))
                it_add.setToolTip(tr("versement.unified.cat_add_tip"))
            else:
                it_add.setForeground(QColor("#94A3B8"))
            self.cat_table.setItem(row_idx, 3, it_add)

    def _on_catalog_cell_click(self, row: int, col: int) -> None:
        if col == 3 and not self.read_only and 0 <= row < len(self._filtered_catalog):
            self._add_product(self._filtered_catalog[row])

    def _on_catalog_double_click(self, index) -> None:
        if self.read_only:
            return
        r = index.row()
        if 0 <= r < len(self._filtered_catalog):
            self._add_product(self._filtered_catalog[r])

    def _add_product(self, prod: Dict[str, Any]) -> None:
        if self.read_only:
            return
        phys_raw = prod.get("Physical_Qty") if prod.get("Physical_Qty") is not None else prod.get("Physical_Stock_Qty")
        phys_q = int(phys_raw or 0)
        avail = int(prod.get("Available_Theoretical_Qty") if prod.get("Available_Theoretical_Qty") is not None else phys_q)
        if avail <= 0 and phys_q <= 0:
            return
        pid = int(prod.get("Product_ID") or 0)
        if pid <= 0:
            return
        for ln in self._bon_lines:
            if ln["product_id"] == pid:
                ln["quantity"] += 1
                self._rebuild_lines_table()
                return
        raw_pr = prod.get("Retail_Selling_Price_TTC") or prod.get("Unit_Price_TTC") or prod.get("Selling_Price") or 0.0
        self._bon_lines.append(
            {
                "product_id": pid,
                "name": str(prod.get("Product_Name") or f"Produit #{pid}"),
                "brand": str(prod.get("Brand_Mark") or ""),
                "color": str(prod.get("Color_Finish") or ""),
                "barcode": str(prod.get("Barcode") or ""),
                "quantity": 1,
                "dispatched": 0,
                "unit_price_ttc": float(raw_pr),
            }
        )
        self._rebuild_lines_table()

    def _rebuild_lines_table(self) -> None:
        if not hasattr(self, "lines_table"):
            return
        self.lines_table.setRowCount(0)
        bold = QFont("Segoe UI", 9, QFont.Bold)
        for idx, ln in enumerate(self._bon_lines):
            self.lines_table.insertRow(idx)
            self.lines_table.setRowHeight(idx, 52)
            it_n = QTableWidgetItem("")
            it_n.setToolTip(ln["name"])
            self.lines_table.setItem(idx, 0, it_n)
            n_wrap = QWidget(self.lines_table)
            n_wrap.setStyleSheet("background: transparent;")
            n_lay = QHBoxLayout(n_wrap)
            n_lay.setContentsMargins(4, 2, 4, 2)
            n_lay.setSpacing(6)
            from PySide6.QtWidgets import QLabel as _QLabel
            lbl_pn = _QLabel(ln["name"], n_wrap)
            lbl_pn.setFont(bold)
            lbl_pn.setStyleSheet("color:#0F172A; font-size:11.5px; background:transparent;")
            lbl_pn.setWordWrap(False)
            n_lay.addWidget(lbl_pn, 1)

            f_src = str(ln.get("fulfillment_source") or "TAHER").strip().upper()
            _src_meta = {
                "TAHER": (
                    "🏪 المحل",
                    "مصدر التحميل: المحل (اضغط للتحويل إلى مخزن بوشرقة)",
                    "QPushButton { background:#F1F5F9; color:#334155; border:1px solid #CBD5E1; border-radius:6px; font-size:10.5px; font-weight:700; padding:0 7px; }"
                    "QPushButton:hover { background:#FEF3C7; color:#92400E; border-color:#D97706; }",
                ),
                "ETS_KENIOUA": (
                    "🏭 بوشرقة",
                    "مصدر التحميل: مخزن بوشرقة (اضغط للتحويل إلى محل جيجل)",
                    "QPushButton { background:#FEF3C7; color:#92400E; border:1.5px solid #D97706; border-radius:6px; font-size:10.5px; font-weight:800; padding:0 7px; }"
                    "QPushButton:hover { background:#FDE68A; }",
                ),
                "JIJEL_CASINO": (
                    "🏬 جيجل",
                    "مصدر التحميل: محل جيجل كنيوة (اضغط لإرجاعه إلى المحل)",
                    "QPushButton { background:#DBEAFE; color:#1E40AF; border:1.5px solid #2563EB; border-radius:6px; font-size:10.5px; font-weight:800; padding:0 7px; }"
                    "QPushButton:hover { background:#BFDBFE; }",
                ),
            }
            _s_lbl, _s_tip, _s_qss = _src_meta.get(f_src, _src_meta["TAHER"])
            btn_src = QPushButton(_s_lbl, n_wrap)
            btn_src.setCursor(Qt.PointingHandCursor)
            btn_src.setFixedHeight(26)
            btn_src.setToolTip(_s_tip)
            btn_src.setStyleSheet(_s_qss)
            btn_src.clicked.connect(lambda _=False, i=idx: self._toggle_line_source_boucharka(i))
            n_lay.addWidget(btn_src)
            self.lines_table.setCellWidget(idx, 0, n_wrap)

            if self.read_only:
                it_q = QTableWidgetItem(str(int(ln["quantity"])))
                it_q.setTextAlignment(Qt.AlignCenter)
                self.lines_table.setItem(idx, 1, it_q)
            else:
                q_wrap = QWidget(self.lines_table)
                q_wrap.setStyleSheet("background: transparent;")
                q_lay = QHBoxLayout(q_wrap)
                q_lay.setContentsMargins(1, 2, 1, 2)
                q_lay.setSpacing(2)
                q_lay.setAlignment(Qt.AlignCenter)

                btn_minus = QPushButton("−", q_wrap)
                btn_minus.setObjectName("UnifiedQtyMinusBtn")
                btn_minus.setFixedSize(22, 28)
                btn_minus.setCursor(Qt.PointingHandCursor)
                btn_minus.setStyleSheet(
                    "QPushButton#UnifiedQtyMinusBtn { background:#F1F5F9; color:#0F172A; border:1px solid #CBD5E1; "
                    "border-radius:6px; font-size:14px; font-weight:900; padding:0px; margin:0px; "
                    "min-width:22px; max-width:22px; min-height:28px; max-height:30px; }"
                    "QPushButton#UnifiedQtyMinusBtn:hover { background:#FEE2E2; color:#B91C1C; border-color:#FCA5A5; }"
                )

                sp_q = QSpinBox(q_wrap)
                sp_q.setObjectName("UnifiedQtySpin")
                sp_q.setButtonSymbols(QAbstractSpinBox.NoButtons)
                sp_q.setAlignment(Qt.AlignCenter)
                sp_q.setRange(1, 9999)
                sp_q.setValue(int(ln["quantity"]))
                sp_q.setFixedSize(34, 28)
                sp_q.setStyleSheet(
                    "QSpinBox#UnifiedQtySpin { background:#FFFFFF; color:#0F172A; border:1.5px solid #0F766E; "
                    "border-radius:6px; font-size:12px; font-weight:800; padding:0px 2px; margin:0px; "
                    "min-height:28px; max-height:30px; }"
                    "QSpinBox#UnifiedQtySpin::up-button, QSpinBox#UnifiedQtySpin::down-button "
                    "{ width:0px; height:0px; border:none; background:transparent; }"
                )

                btn_plus = QPushButton("+", q_wrap)
                btn_plus.setObjectName("UnifiedQtyPlusBtn")
                btn_plus.setFixedSize(22, 28)
                btn_plus.setCursor(Qt.PointingHandCursor)
                btn_plus.setStyleSheet(
                    "QPushButton#UnifiedQtyPlusBtn { background:#CCFBF1; color:#0F766E; border:1px solid #5EEAD4; "
                    "border-radius:6px; font-size:14px; font-weight:900; padding:0px; margin:0px; "
                    "min-width:22px; max-width:22px; min-height:28px; max-height:30px; }"
                    "QPushButton#UnifiedQtyPlusBtn:hover { background:#0F766E; color:#FFFFFF; }"
                )

                btn_minus.clicked.connect(lambda _=False, s=sp_q: s.setValue(max(1, s.value() - 1)))
                btn_plus.clicked.connect(lambda _=False, s=sp_q: s.setValue(min(9999, s.value() + 1)))
                sp_q.valueChanged.connect(lambda val, i=idx: self._on_qty_changed(i, val))

                q_lay.addWidget(btn_minus)
                q_lay.addWidget(sp_q)
                q_lay.addWidget(btn_plus)
                self.lines_table.setCellWidget(idx, 1, q_wrap)

            disp_q = int(ln.get("dispatched") or 0)
            it_d = QTableWidgetItem(f"{disp_q} / {int(ln['quantity'])}")
            it_d.setTextAlignment(Qt.AlignCenter)
            it_d.setForeground(QColor("#0F766E" if disp_q >= int(ln["quantity"]) else "#B45309"))
            self.lines_table.setItem(idx, 2, it_d)

            if self.read_only:
                it_p = QTableWidgetItem(format_money_ltr(float(ln["unit_price_ttc"]), currency="DA"))
                it_p.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.lines_table.setItem(idx, 3, it_p)
            else:
                p_wrap = QWidget(self.lines_table)
                p_wrap.setStyleSheet("background: transparent;")
                p_lay = QHBoxLayout(p_wrap)
                p_lay.setContentsMargins(1, 2, 1, 2)
                p_lay.setAlignment(Qt.AlignCenter)
                sp_p = QDoubleSpinBox(p_wrap)
                sp_p.setObjectName("UnifiedPriceSpin")
                sp_p.setButtonSymbols(QAbstractSpinBox.NoButtons)
                sp_p.setAlignment(Qt.AlignCenter)
                sp_p.setRange(0.0, 99999999.0)
                sp_p.setDecimals(2)
                sp_p.setValue(float(ln["unit_price_ttc"]))
                sp_p.setFixedSize(78, 28)
                sp_p.setStyleSheet(
                    "QDoubleSpinBox#UnifiedPriceSpin { background:#FFFFFF; color:#0F172A; "
                    "border:1px solid #CBD5E1; border-radius:6px; font-size:11.5px; font-weight:700; "
                    "padding:0px 4px; margin:0px; min-height:28px; max-height:30px; }"
                    "QDoubleSpinBox#UnifiedPriceSpin:focus { border:1.5px solid #0E7471; }"
                    "QDoubleSpinBox#UnifiedPriceSpin::up-button, QDoubleSpinBox#UnifiedPriceSpin::down-button "
                    "{ width:0px; height:0px; border:none; background:transparent; }"
                )
                sp_p.valueChanged.connect(lambda val, i=idx: self._on_price_changed(i, val))
                p_lay.addWidget(sp_p)
                self.lines_table.setCellWidget(idx, 3, p_wrap)

            ltot = float(ln["quantity"]) * float(ln["unit_price_ttc"])
            it_t = QTableWidgetItem(format_money_ltr(ltot, currency="DA"))
            it_t.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_t.setFont(bold)
            self.lines_table.setItem(idx, 4, it_t)

            if not self.read_only:
                btn_rm = QPushButton()
                btn_rm.setObjectName("UnifiedRemoveLineBtn")
                btn_rm.setIcon(get_duotone_icon("trash", 14))
                btn_rm.setIconSize(QSize(14, 14))
                btn_rm.setFixedSize(28, 28)
                btn_rm.setCursor(Qt.PointingHandCursor)
                btn_rm.setToolTip(tr("versement.products_dialog.lines_col_remove"))
                btn_rm.setStyleSheet(
                    "QPushButton#UnifiedRemoveLineBtn { background:#FEF2F2; border:1px solid #FCA5A5; "
                    "border-radius:6px; padding:0px; margin:0px; min-width:28px; max-width:28px; "
                    "min-height:28px; max-height:30px; }"
                    "QPushButton#UnifiedRemoveLineBtn:hover { background:#FEE2E2; border-color:#DC2626; }"
                )
                btn_rm.clicked.connect(lambda _=False, i=idx: self._remove_line(i))
                wrap = QWidget()
                wrap.setStyleSheet("background: transparent;")
                wl = QHBoxLayout(wrap)
                wl.setContentsMargins(1, 2, 1, 2)
                wl.setAlignment(Qt.AlignCenter)
                wl.addWidget(btn_rm)
                self.lines_table.setCellWidget(idx, 5, wrap)
        self._update_edit_totals()

    def _on_qty_changed(self, idx: int, val: int) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines[idx]["quantity"] = int(val)
            ltot = float(val) * float(self._bon_lines[idx]["unit_price_ttc"])
            it_t = self.lines_table.item(idx, 4)
            if it_t:
                it_t.setText(format_money_ltr(ltot, currency="DA"))
            disp_q = int(self._bon_lines[idx].get("dispatched") or 0)
            it_d = self.lines_table.item(idx, 2)
            if it_d:
                it_d.setText(f"{disp_q} / {int(val)}")
                it_d.setForeground(QColor("#0F766E" if disp_q >= int(val) else "#B45309"))
            self._update_edit_totals()

    def _on_price_changed(self, idx: int, val: float) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines[idx]["unit_price_ttc"] = float(val)
            ltot = float(self._bon_lines[idx]["quantity"]) * float(val)
            it_t = self.lines_table.item(idx, 4)
            if it_t:
                it_t.setText(format_money_ltr(ltot, currency="DA"))
            self._update_edit_totals()

    def _remove_line(self, idx: int) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines.pop(idx)
            self._rebuild_lines_table()

    def _update_edit_totals(self) -> None:
        if not hasattr(self, "lbl_edit_totals"):
            return
        if getattr(self, "_lines_load_failed", False) and not self._bon_lines:
            self.lbl_edit_totals.setText(tr("desks.caisse.unified.lines_load_error"))
            if hasattr(self, "btn_save_products"):
                self.btn_save_products.setEnabled(False)
                self.btn_save_products.setToolTip(tr("desks.caisse.unified.lines_load_error"))
            return
        new_tot = sum(float(ln["quantity"]) * float(ln["unit_price_ttc"]) for ln in self._bon_lines)
        rem = max(0.0, new_tot - self._total_paid)
        surplus = max(0.0, self._total_paid - new_tot)
        if surplus > 0.01:
            bal_str = tr("desks.caisse.unified.lbl_surplus_preview", amount=format_money_ltr(surplus))
        else:
            bal_str = tr("versement.products_dialog.lbl_new_rem", amount=format_money_ltr(rem))
        self.lbl_edit_totals.setText(
            f"{tr('versement.products_dialog.lbl_new_total', amount=format_money_ltr(new_tot))}   •   {bal_str}"
            + (f"   •   {tr('desks.caisse.unified.hint_empty_lines_delete')}" if not self._bon_lines and not self.read_only else "")
        )
        if hasattr(self, "btn_save_products"):
            can_save = bool(self._bon_lines) and not self.read_only
            self.btn_save_products.setEnabled(can_save)
            self.btn_save_products.setToolTip(
                "" if can_save else tr("desks.caisse.unified.hint_empty_lines_delete")
            )

    def _save_products_changes(self) -> None:
        if self.read_only or not self._bon_lines or not self._bonds_mgr:
            return
        client_id = int(self.cmb_client.currentData() or self._order_full.get("Client_ID") or 1)
        is_deliv = self.chk_delivery.isChecked()
        bond_type = str(self._order_full.get("Bond_Type") or "BON_C")

        new_total_ttc = sum(
            float(ln.get("unit_price_ttc") or 0.0) * int(ln.get("quantity") or 0)
            for ln in self._bon_lines
        )
        # Rule: Pure additions / quantity increases do NOT require Admin authorization.
        # Removing a product, reducing quantity, lowering a price, or dropping the total DOES require Admin.
        orig_lines = self._order_full.get("lines") or []
        orig_qty_by_pid: Dict[int, int] = {}
        orig_price_by_pid: Dict[int, float] = {}
        orig_total_ttc = 0.0
        for ol in orig_lines:
            pid = int(ol.get("Product_ID") or ol.get("product_id") or 0)
            q_old = int(ol.get("Quantity_Ordered") or ol.get("quantity") or 0)
            p_old = float(ol.get("Unit_Price_TTC") or ol.get("unit_price_ttc") or 0.0)
            if pid > 0:
                orig_qty_by_pid[pid] = orig_qty_by_pid.get(pid, 0) + q_old
                if pid not in orig_price_by_pid or p_old < orig_price_by_pid[pid]:
                    orig_price_by_pid[pid] = p_old
            orig_total_ttc += q_old * p_old

        new_qty_by_pid: Dict[int, int] = {}
        new_price_by_pid: Dict[int, float] = {}
        for nl in self._bon_lines:
            pid = int(nl.get("product_id") or 0)
            q_new = int(nl.get("quantity") or 0)
            p_new = float(nl.get("unit_price_ttc") or 0.0)
            if pid > 0:
                new_qty_by_pid[pid] = new_qty_by_pid.get(pid, 0) + q_new
                if pid not in new_price_by_pid or p_new < new_price_by_pid[pid]:
                    new_price_by_pid[pid] = p_new

        has_removal = any(
            new_qty_by_pid.get(pid, 0) < q_old
            for pid, q_old in orig_qty_by_pid.items()
        )
        has_price_drop = any(
            pid in new_price_by_pid and new_price_by_pid[pid] < p_old - 0.01
            for pid, p_old in orig_price_by_pid.items()
        )
        has_total_drop = new_total_ttc < orig_total_ttc - 0.01
        needs_admin = bool(orig_lines) and (has_removal or has_price_drop or has_total_drop)

        if needs_admin:
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(self._order_full.get("Client_Name") or ""),
                requested_amount=new_total_ttc,
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="Autorisation Administrateur — Retrait / Réduction",
                header_title="Validation Administrateur Requise (Retrait produit / Baisse prix)",
                amount_label="Nouveau Total TTC :",
                confirm_text="Autoriser la modification",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return
            uid = int(getattr(modal, "admin_user_id", None) or self.current_user.get("User_ID") or 1)
        else:
            uid = int(self.current_user.get("User_ID") or 1)

        items_payload = [
            {
                "product_id": int(ln["product_id"]),
                "quantity": int(ln["quantity"]),
                "unit_price_ttc": Decimal(str(ln["unit_price_ttc"])).quantize(Decimal("0.01")),
                "color": ln.get("color") or None,
                "fulfillment_source": str(ln.get("fulfillment_source") or "TAHER").strip().upper(),
            }
            for ln in self._bon_lines
        ]
        try:
            # Exact business rules on unpaid vs paid balance (preserving Admin-authorized BON_CREDIT):
            #   - Avec livraison   + Paiement non complet -> PL (BON_LIVRAISON)
            #   - Sans livraison   + Paiement non complet -> Versement (BON_VERSEMENT)
            #   - Paiement complet                        -> PC / PC+L (BON_C)
            _new_rem_due = round(new_total_ttc - self._total_paid, 2)
            _auto_pc_to_pl = False
            if bond_type != "BON_CREDIT":
                if _new_rem_due > 0.01:
                    if is_deliv:
                        if bond_type != "BON_LIVRAISON":
                            _auto_pc_to_pl = (bond_type == "BON_C")
                        bond_type = "BON_LIVRAISON"
                    else:
                        bond_type = "BON_VERSEMENT"
                        _cli_nm = next(
                            (
                                str(cl.get("Client_Name") or "")
                                for cl in self._clients_list
                                if int(cl.get("Client_ID") or 0) == client_id
                            ),
                            str(self._order_full.get("Client_Name") or ""),
                        ).strip().lower()
                        if any(tok in _cli_nm for tok in ("comptoir", "passager", "عابر")):
                            QMessageBox.warning(
                                self,
                                "زبون مسجّل إجباري" if is_rtl() else "Client identifié obligatoire",
                                "لا يمكن تحويل بون «الزبون العابر» (Client Comptoir) إلى Versement!\nيرجى اختيار زبون مسجّل أو تفعيل التوصيل (PL) أو الدفع الكامل (PC)."
                                if is_rtl()
                                else "Impossible de passer un bon Client Comptoir en Versement !\nVeuillez sélectionner un client identifié, activer la livraison (PL), ou encaisser la totalité (PC).",
                            )
                            return
                else:
                    bond_type = "BON_C"

            _sched_type = str(self.cmb_sched_type.currentData() or "ON_CALL") if is_deliv else None
            _sched_at = (
                self.dt_sched_at.dateTime().toString("yyyy-MM-dd HH:mm:ss")
                if (is_deliv and _sched_type == "SCHEDULED")
                else None
            )
            res = self._bonds_mgr.update_sales_order_draft(
                order_id=self.order_id,
                client_id=client_id,
                bond_type=bond_type,
                items=items_payload,
                delivery_address=self.txt_deliv_addr.text().strip() or None,
                user_id=uid,
                delivery_mode="WITH_DELIVERY" if is_deliv else "WITHOUT_DELIVERY",
                delivery_cost_payer=self._order_full.get("Delivery_Cost_Payer"),
                delivery_schedule_type=_sched_type,
                delivery_requested_at=_sched_at,
                delivery_notes=self.txt_deliv_notes.text().strip() or None,
                delivery_phone=(
                    self.txt_deliv_phone.text().strip()
                    or next(
                        (
                            str(cl.get("Phone") or "").strip()
                            for cl in self._clients_list
                            if int(cl.get("Client_ID") or 0) == client_id
                        ),
                        "",
                    )
                    or None
                ),
            )
            self.has_changes = True
            # Keep external pickup QR tokens synced after saving any line/source changes
            try:
                from database.external_pickup_manager import sync_order_pickup_tokens
                sync_order_pickup_tokens(
                    getattr(self.data_manager, "db", None),
                    order_id=int(self.order_id),
                    order_number=str(self._ord_num or ""),
                    client_name=str((self._order_full or {}).get("Client_Name") or ""),
                )
            except Exception:
                pass
            surplus = float((res or {}).get("surplus") or 0.0)
            if surplus > 0.01 and hasattr(self._bonds_mgr, "record_bon_money_adjustment"):
                choice = BonMoneyChoiceDialog(
                    order_number=self._ord_num,
                    amount=surplus,
                    context_mode="SURPLUS",
                    client_name=str(self._order_full.get("Client_Name") or ""),
                    parent=self,
                )
                if choice.exec() == QDialog.Accepted and choice.chosen_action in ("REFUND_CAISSE", "CLIENT_AVOIR"):
                    self._bonds_mgr.record_bon_money_adjustment(
                        order_id=self.order_id,
                        user_id=uid,
                        action=choice.chosen_action,
                        amount=Decimal(str(surplus)).quantize(Decimal("0.01")),
                        payment_method=getattr(choice, "refund_method", "Cash") or "Cash",
                        reason=choice.reason_text or f"Surplus modif {self._ord_num}",
                    )
            # Check if client has available Portefeuille (Avoir) balance to apply automatically when total increases!
            _wallet_applied = 0.0
            if _new_rem_due > 0.01 and client_id > 0 and self.data_manager and hasattr(self.data_manager, "db"):
                try:
                    with self.data_manager.db.get_db_connection() as _wc:
                        _wcur = _wc.cursor(dictionary=True)
                        try:
                            _wcur.execute(
                                "SELECT Wallet_ID, COALESCE(Current_Balance, 0) AS Bal "
                                "FROM Client_Wallets WHERE Client_ID = %s LIMIT 1",
                                (int(client_id),),
                            )
                            _wrow = _wcur.fetchone()
                            _wbal = float((_wrow or {}).get("Bal") or 0.0)
                        finally:
                            _wcur.close()
                    if _wbal > 0.01:
                        _use_amt = round(min(_wbal, _new_rem_due), 2)
                        _ask = QMessageBox.question(
                            self,
                            tr("versement.unified.wallet_available_title"),
                            tr(
                                "versement.unified.wallet_available_body",
                                balance=f"{_wbal:,.2f}",
                                use_amt=f"{_use_amt:,.2f}",
                            ),
                            QMessageBox.Yes | QMessageBox.No,
                            QMessageBox.Yes,
                        )
                        if _ask == QMessageBox.Yes:
                            with self.data_manager.db.get_db_connection() as _wc2:
                                _wcur2 = _wc2.cursor()
                                try:
                                    _wcur2.execute(
                                        "UPDATE Client_Wallets SET Current_Balance = Current_Balance - %s "
                                        "WHERE Client_ID = %s AND Current_Balance >= %s",
                                        (_use_amt, int(client_id), _use_amt),
                                    )
                                    if _wcur2.rowcount > 0:
                                        _wcur2.execute(
                                            "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s ORDER BY Invoice_ID DESC LIMIT 1",
                                            (int(self.order_id),),
                                        )
                                        _inv_r = _wcur2.fetchone()
                                        _inv_id = int(_inv_r[0]) if _inv_r else None
                                        _wcur2.execute(
                                            """
                                            INSERT INTO client_payments (
                                                Client_ID, Invoice_ID, Payment_Date, Amount,
                                                Payment_Method, Reference, Notes, Created_By
                                            ) VALUES (%s, %s, CURDATE(), %s, 'Avoir / Portefeuille', %s, %s, %s)
                                            """,
                                            (
                                                int(client_id),
                                                _inv_id,
                                                _use_amt,
                                                self._ord_num,
                                                tr("versement.unified.wallet_auto_deduct_note", order_num=self._ord_num),
                                                int(uid),
                                            ),
                                        )
                                        _left_after = round(_new_rem_due - _use_amt, 2)
                                        if _inv_id is not None:
                                            _wcur2.execute(
                                                """
                                                UPDATE Sales_Invoices
                                                SET Amount_Paid_Wallet = COALESCE(Amount_Paid_Wallet, 0) + %s,
                                                    Amount_Remaining_Credit = %s,
                                                    Status = %s
                                                WHERE Invoice_ID = %s
                                                """,
                                                (
                                                    _use_amt,
                                                    max(0.0, _left_after),
                                                    "Paid" if _left_after <= 0.01 else "Partial",
                                                    int(_inv_id),
                                                ),
                                            )
                                        if _left_after <= 0.01 and bond_type != "BON_CREDIT":
                                            _wcur2.execute(
                                                "UPDATE Sales_Orders_Theoretical SET Bond_Type = 'BON_C' WHERE Order_ID = %s",
                                                (int(self.order_id),),
                                            )
                                            _auto_pc_to_pl = False
                                        _wallet_applied = _use_amt
                                    _wc2.commit()
                                finally:
                                    _wcur2.close()
                except Exception as _w_err:
                    logger.warning("Auto wallet apply warning: %s", _w_err)

            self._reload_bon_state()
            _msg_done = tr("desks.caisse.unified.msg_saved")
            if _wallet_applied > 0.01:
                _msg_done += tr("versement.unified.msg_wallet_applied", amount=f"{_wallet_applied:,.2f}")
            if _auto_pc_to_pl:
                _msg_done += tr("versement.unified.msg_auto_pc_to_pl", rem=f"{_new_rem_due:,.2f}")
            QMessageBox.information(self, tr("common.success"), _msg_done)
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _toggle_line_source_boucharka(self, idx: int) -> None:
        """Toggle a single bon product line between shop (TAHER) and Boucharka warehouse (ETS_KENIOUA)."""
        if not (0 <= idx < len(self._bon_lines)):
            return
        ln = self._bon_lines[idx]
        line_id = int(ln.get("line_id") or 0)
        pid = int(ln.get("product_id") or 0)
        cur_src = str(ln.get("fulfillment_source") or "TAHER").strip().upper()
        _cycle = {"TAHER": "ETS_KENIOUA", "ETS_KENIOUA": "JIJEL_CASINO", "JIJEL_CASINO": "TAHER"}
        new_src = _cycle.get(cur_src, "ETS_KENIOUA")

        db = getattr(self.data_manager, "db", None) if self.data_manager else None
        if db is None or not self.order_id:
            ln["fulfillment_source"] = new_src
            # Keep self._order_full["lines"] in sync so immediate Print/PDF reflects the new warehouse!
            for _fln in (self._order_full.get("lines") or []):
                _flid = int(_fln.get("Line_ID") or _fln.get("line_id") or 0)
                _fpid = int(_fln.get("Product_ID") or _fln.get("product_id") or 0)
                if (line_id > 0 and _flid == line_id) or (line_id <= 0 and _fpid == pid):
                    _fln["Fulfillment_Source"] = new_src
                    _fln["fulfillment_source"] = new_src
            self._rebuild_lines_table()
            return
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor()
                try:
                    if line_id > 0:
                        cur.execute(
                            "UPDATE Sales_Order_Lines_Theoretical SET Fulfillment_Source = %s WHERE Line_ID = %s",
                            (new_src, line_id),
                        )
                    else:
                        cur.execute(
                            "UPDATE Sales_Order_Lines_Theoretical SET Fulfillment_Source = %s "
                            "WHERE Order_ID = %s AND Product_ID = %s",
                            (new_src, int(self.order_id), pid),
                        )
                    conn.commit()
                finally:
                    cur.close()
            # Log in bon_history_log
            if self._bonds_mgr and hasattr(self._bonds_mgr, "log_bon_event"):
                try:
                    uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)
                    _src_names = {
                        "TAHER": "المحل (TAHER)",
                        "ETS_KENIOUA": "مخزن بوشرقة (ETS_KENIOUA)",
                        "JIJEL_CASINO": "محل جيجل كنيوة (JIJEL_CASINO)",
                    }
                    lbl = _src_names.get(new_src, new_src)
                    with db.get_db_connection() as conn2:
                        c2 = conn2.cursor()
                        try:
                            self._bonds_mgr.log_bon_event(
                                c2,
                                order_id=int(self.order_id),
                                order_number=self._ord_num,
                                event_type="SOURCE_CHANGED",
                                old_value=cur_src,
                                new_value=new_src,
                                summary=f"تحويل مصدر تحميل «{ln['name']}» إلى: {lbl}",
                                user_id=uid,
                            )
                            conn2.commit()
                        finally:
                            c2.close()
                except Exception:
                    pass
            ln["fulfillment_source"] = new_src
            # Sync external pickup QR tokens live (create/update for Boucharka/Jijel, cancel if back to TAHER)
            try:
                from database.external_pickup_manager import sync_order_pickup_tokens
                sync_order_pickup_tokens(
                    db,
                    order_id=int(self.order_id),
                    order_number=str(self._ord_num or ""),
                    client_name=str((self._order_full or {}).get("Client_Name") or ""),
                )
            except Exception:
                pass
            self.has_changes = True
            # Keep self._order_full["lines"] in sync so immediate Print/PDF reflects the new warehouse!
            for _fln in (self._order_full.get("lines") or []):
                _flid = int(_fln.get("Line_ID") or _fln.get("line_id") or 0)
                _fpid = int(_fln.get("Product_ID") or _fln.get("product_id") or 0)
                if (line_id > 0 and _flid == line_id) or (line_id <= 0 and _fpid == pid):
                    _fln["Fulfillment_Source"] = new_src
                    _fln["fulfillment_source"] = new_src
            self._rebuild_lines_table()
            if hasattr(self, "on_saved") and callable(self.on_saved):
                try:
                    self.on_saved()
                except Exception:
                    pass
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))
