# -*- coding: utf-8 -*-
"""
Odoo-inspired Visual Stage Stepper Bar (`شريط مراحل مرئي`) for any Bon.

Usage:
    bar = BonStageBarWidget()
    bar.update_from_bon(bon_dict)
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from i18n import get_translator, is_rtl, tr


def compute_bon_stages(bon: Dict[str, Any]) -> Tuple[List[Dict[str, str]], bool]:
    """
    Derive ordered lifecycle stages from a bon dict.
    Returns `(stages, is_cancelled)`.
    Each stage dict has keys: `title`, `sub`, `state` ('done'|'active'|'warn'|'error'|'todo').
    """
    pay_state_raw = str(bon.get("Payment_State") or "").upper()
    ord_status = str(bon.get("Status") or "").upper()
    is_cancelled = pay_state_raw == "CANCELLED" or ord_status == "CANCELLED"
    if is_cancelled:
        return ([], True)

    ord_num = str(bon.get("Order_Number") or "").strip()
    ord_date = str(bon.get("Order_Date") or "")[:10]
    total_ttc = float(bon.get("Total_Amount_TTC") or 0.0)
    total_paid = float(bon.get("Total_Paid") or 0.0)
    rem = max(
        0.0,
        float(bon.get("Remaining_Amount") if bon.get("Remaining_Amount") is not None else max(0.0, total_ttc - total_paid)),
    )
    surplus = max(
        0.0,
        float(bon.get("Surplus_Amount") if bon.get("Surplus_Amount") is not None else max(0.0, total_paid - total_ttc)),
    )
    stock_state = str(bon.get("Stock_State") or "").upper()
    if not stock_state:
        if ord_status in ("COMPLETED", "DISPATCHED_PENDING_COD", "DELIVERED", "VALIDATED_EXIT"):
            stock_state = "DISPATCHED"
        else:
            stock_state = "PENDING"

    d_mode = str(bon.get("Delivery_Mode") or "").upper()
    t_name = str(bon.get("Transporter_Name") or "").strip()
    is_with_delivery = d_mode == "WITH_DELIVERY" or bool(t_name)

    # 1. Order stage
    s1 = {
        "title": tr("bons.stage_bar.stage1_title"),
        "sub": ord_date or ord_num or "—",
        "state": "done",
    }

    # 2. Payment stage
    if surplus > 0.01:
        s2_state, s2_sub = "done", tr("bons.stage_bar.pay_surplus")
    elif rem <= 0.01 and (total_ttc > 0.0 or total_paid > 0.0):
        s2_state, s2_sub = "done", tr("bons.stage_bar.pay_settled")
    elif total_paid > 0.01:
        s2_state, s2_sub = "warn", tr("bons.stage_bar.pay_partial")
    else:
        s2_state, s2_sub = "error", tr("bons.stage_bar.pay_unpaid")
    s2 = {
        "title": tr("bons.stage_bar.stage2_title"),
        "sub": s2_sub,
        "state": s2_state,
    }

    # 3. Warehouse exit stage
    if stock_state == "DISPATCHED":
        s3_state, s3_sub = "done", tr("bons.stage_bar.stock_dispatched")
    elif stock_state == "PARTIAL":
        s3_state, s3_sub = "warn", tr("bons.stage_bar.stock_partial")
    else:
        s3_state, s3_sub = ("active" if s2_state == "done" else "todo"), tr("bons.stage_bar.stock_pending")
    s3 = {
        "title": tr("bons.stage_bar.stage3_title"),
        "sub": s3_sub,
        "state": s3_state,
    }

    # 4. Delivery / Closure stage
    d_notes_str = str(bon.get("Delivery_Notes") or "")
    is_deliv_tag = "[DÉLIVRÉ]" in d_notes_str or ord_status == "DELIVERED"
    is_ret_shop_tag = "[RETOUR_MAGASIN]" in d_notes_str and not is_deliv_tag
    if is_with_delivery:
        if is_deliv_tag:
            s4_state, s4_sub = "done", tr("bons.stage_bar.deliv_done")
        elif is_ret_shop_tag:
            s4_state, s4_sub = "warn", tr("bons.stage_bar.deliv_returned")
        elif stock_state == "DISPATCHED":
            s4_state = "active"
            s4_sub = t_name if t_name else tr("bons.stage_bar.deliv_wait_driver")
        else:
            s4_state = "todo"
            s4_sub = t_name if t_name else tr("bons.stage_bar.deliv_with_delivery")
        s4 = {
            "title": tr("bons.stage_bar.stage4_delivery_title"),
            "sub": s4_sub,
            "state": s4_state,
        }
    else:
        if stock_state == "DISPATCHED" and s2_state == "done":
            s4_state, s4_sub = "done", tr("bons.stage_bar.close_done")
        elif stock_state == "DISPATCHED":
            s4_state, s4_sub = "warn", tr("bons.stage_bar.close_debt")
        else:
            s4_state, s4_sub = "todo", tr("bons.stage_bar.close_pickup")
        s4 = {
            "title": tr("bons.stage_bar.stage4_close_title"),
            "sub": s4_sub,
            "state": s4_state,
        }

    return ([s1, s2, s3, s4], False)


_STATE_STYLES: Dict[str, Tuple[str, str, str, str]] = {
    # state -> (bg, border, title_fg, sub_fg)
    "done": ("#ECFDF5", "#10B981", "#065F46", "#047857"),
    "active": ("#EFF6FF", "#3B82F6", "#1E3A8A", "#1D4ED8"),
    "warn": ("#FFFBEB", "#F59E0B", "#92400E", "#B45309"),
    "error": ("#FEF2F2", "#EF4444", "#991B1B", "#B91C1C"),
    "todo": ("#F8FAFC", "#CBD5E1", "#64748B", "#94A3B8"),
}


class BonStageBarWidget(QFrame):
    """Compact horizontal stage progress bar showing where a Bon currently stands."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("BonStageBar")
        self.setStyleSheet(
            "QFrame#BonStageBar { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:10px; }"
        )
        self._current_bon: Optional[Dict[str, Any]] = None
        self._current_placeholder: Optional[str] = None
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(10, 7, 10, 7)
        self._lay.setSpacing(6)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self._current_bon is not None:
            self.update_from_bon(self._current_bon)
        else:
            self.clear(self._current_placeholder)

    def _clear_layout(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def clear(self, placeholder: Optional[str] = None) -> None:
        self._current_bon = None
        self._current_placeholder = placeholder
        self.setUpdatesEnabled(False)
        try:
            self._clear_layout()
            msg = placeholder or tr("bons.stage_bar.placeholder")
            lbl = QLabel(msg, self)
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet("color:#94A3B8; font-size:11.5px; font-weight:700; border:none; background:transparent;")
            self._lay.addWidget(lbl, 1)
        finally:
            self.setUpdatesEnabled(True)

    def update_from_bon(self, bon: Optional[Dict[str, Any]]) -> None:
        if not bon:
            self.clear()
            return
        self._current_bon = bon
        self._current_placeholder = None
        self.setUpdatesEnabled(False)
        try:
            self._clear_layout()
            ar = is_rtl()
            ord_num = str(bon.get("Order_Number") or f"#{bon.get('Order_ID', '')}").strip()
            stages, is_cancelled = compute_bon_stages(bon)

            # Bon ref chip on the leading side
            ref_chip = QLabel(ord_num, self)
            ref_chip.setAlignment(Qt.AlignCenter)
            ref_chip.setStyleSheet(
                "background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; "
                "padding:4px 10px; font-family:Consolas,'Segoe UI',monospace; font-size:11.5px; font-weight:800;"
            )
            self._lay.addWidget(ref_chip)

            if is_cancelled:
                lbl = QLabel(tr("bons.stage_bar.cancelled"), self)
                lbl.setAlignment(Qt.AlignCenter)
                lbl.setStyleSheet(
                    "background:#FEF2F2; color:#B91C1C; border:1.5px solid #EF4444; border-radius:8px; "
                    "padding:5px 14px; font-size:12px; font-weight:900;"
                )
                self._lay.addWidget(lbl, 1)
                return

            arrow_char = "‹" if ar else "›"
            for idx, st in enumerate(stages):
                bg, br, t_fg, s_fg = _STATE_STYLES.get(st["state"], _STATE_STYLES["todo"])
                pill = QFrame(self)
                pill.setStyleSheet(
                    f"QFrame {{ background:{bg}; border:1.5px solid {br}; border-radius:8px; }}"
                )
                pl = QVBoxLayout(pill)
                pl.setContentsMargins(10, 4, 10, 4)
                pl.setSpacing(1)
                lt = QLabel(st["title"], pill)
                lt.setAlignment(Qt.AlignCenter)
                lt.setStyleSheet(f"color:{t_fg}; font-size:11.5px; font-weight:800; border:none; background:transparent;")
                ls = QLabel(st["sub"], pill)
                ls.setAlignment(Qt.AlignCenter)
                ls.setStyleSheet(f"color:{s_fg}; font-size:10.5px; font-weight:700; border:none; background:transparent;")
                pl.addWidget(lt)
                pl.addWidget(ls)
                self._lay.addWidget(pill, 1)

                if idx < len(stages) - 1:
                    arr = QLabel(arrow_char, self)
                    arr.setAlignment(Qt.AlignCenter)
                    arr.setStyleSheet("color:#94A3B8; font-size:18px; font-weight:900; border:none; background:transparent;")
                    self._lay.addWidget(arr)
        finally:
            self.setUpdatesEnabled(True)
