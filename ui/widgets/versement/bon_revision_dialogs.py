# -*- coding: utf-8 -*-
"""
Modular dialogs for 6-digit Bon Revision Code verification (Dispatch)
and Bon Stage Snapshot inspection (History tab).
"""

import json
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen


def _iso_ltr(text: str) -> str:
    """Isolate Latin/numeric codes (e.g. '10-0004') so RTL BiDi never flips hyphens."""
    s = str(text or "")
    if not s or not is_rtl():
        return s
    return f"\u2066{s}\u2069"


class RevisionBarcodePromptDialog(QDialog):
    """
    Modal verification gate shown at Dispatch when a bon has been modified
    (has a revision chain). Requires scanning the 2nd 6-digit barcode printed
    on the latest valid copy before opening DispatchBonScanDialog.
    """

    def __init__(
        self,
        data_manager: Any,
        order_id: int,
        order_number: str,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.order_id = int(order_id)
        self.order_number = str(order_number or f"#{order_id}")
        self.verified = False

        self.setObjectName("RevisionBarcodePromptDialog")
        self.setModal(True)
        self.setMinimumWidth(480)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        disp_ord = _iso_ltr(self.order_number)
        self.setWindowTitle(tr("desks.revision.prompt_title", order_num=disp_ord))
        self.setStyleSheet(
            """
            QDialog#RevisionBarcodePromptDialog { background-color: #FFFFFF; color: #0F172A; }
            QLabel { border: none; background: transparent; }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon("shield_admin", 28).pixmap(28, 28))
        hdr.addWidget(ic)
        title = QLabel(tr("desks.revision.prompt_heading", order_num=disp_ord))
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 15px; font-weight: 800; color: #B45309;")
        hdr.addWidget(title, 1)
        root.addLayout(hdr)

        banner = QFrame()
        banner.setObjectName("RevInfoBanner")
        banner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
        banner.setStyleSheet(
            "QFrame#RevInfoBanner { background-color: #FFFBEB; border: 1px solid #FDE68A; border-radius: 8px; }"
        )
        b_lay = QVBoxLayout(banner)
        b_lay.setContentsMargins(14, 12, 14, 12)
        desc = QLabel(tr("desks.revision.prompt_body"))
        desc.setWordWrap(True)
        desc.setMinimumWidth(408)
        desc.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding)
        desc.setStyleSheet("font-size: 12.5px; color: #78350F; font-weight: 600; border: none; background: transparent;")
        b_lay.addWidget(desc)
        root.addWidget(banner)

        lbl_in = QLabel(tr("desks.revision.prompt_input_label"))
        lbl_in.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        root.addWidget(lbl_in)

        self.txt_code = QLineEdit()
        self.txt_code.setObjectName("TxtRevisionBarcode")
        self.txt_code.setMaxLength(12)
        self.txt_code.setFixedHeight(44)
        self.txt_code.setAlignment(Qt.AlignCenter)
        self.txt_code.setPlaceholderText("000000")
        self.txt_code.setStyleSheet(
            """
            QLineEdit#TxtRevisionBarcode {
                background-color: #F8FAFC;
                border: 2px solid #0E7471;
                border-radius: 8px;
                font-size: 20px;
                font-weight: 800;
                letter-spacing: 4px;
                color: #0F172A;
            }
            QLineEdit#TxtRevisionBarcode:focus {
                background-color: #FFFFFF;
                border-color: #0F766E;
            }
            """
        )
        self.txt_code.returnPressed.connect(self._verify_input)
        root.addWidget(self.txt_code)

        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setMinimumWidth(408)
        self.lbl_error.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.lbl_error.setVisible(False)
        self.lbl_error.setStyleSheet(
            "background-color: #FEF2F2; color: #B91C1C; border: 1px solid #FECACA; "
            "border-radius: 6px; padding: 8px 12px; font-size: 12px; font-weight: 700;"
        )
        root.addWidget(self.lbl_error)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)

        btn_cancel = QPushButton(tr("common.cancel"))
        btn_cancel.setFixedHeight(38)
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.setStyleSheet(
            "QPushButton { background: #FFFFFF; color: #475569; border: 1px solid #CBD5E1; "
            "border-radius: 6px; padding: 0 18px; font-weight: 700; }"
            "QPushButton:hover { background: #F8FAFC; }"
        )
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)

        self.btn_verify = QPushButton(tr("desks.revision.btn_verify"))
        self.btn_verify.setObjectName("BtnVerifyRevisionBarcode")
        self.btn_verify.setFixedHeight(38)
        self.btn_verify.setCursor(Qt.PointingHandCursor)
        self.btn_verify.setStyleSheet(
            "QPushButton { background: #0E7471; color: #FFFFFF; border: none; "
            "border-radius: 6px; padding: 0 22px; font-weight: 800; }"
            "QPushButton:hover { background: #0A5C59; }"
        )
        self.btn_verify.clicked.connect(self._verify_input)
        btns.addWidget(self.btn_verify)
        root.addLayout(btns)

        self.txt_code.setFocus()

    def process_scan(self, raw_code: str) -> None:
        self.txt_code.setText(str(raw_code or "").strip())
        self._verify_input()

    def _verify_input(self) -> None:
        code = self.txt_code.text().strip()
        if not code:
            self._show_error(tr("desks.revision.err_empty"))
            return
        bonds_mgr = getattr(self.data_manager, "bonds", None) if self.data_manager else None
        if not bonds_mgr or not hasattr(bonds_mgr, "verify_bon_revision_code"):
            self._show_error(tr("desks.revision.err_unavailable"))
            return
        res = bonds_mgr.verify_bon_revision_code(self.order_id, code)
        if res.get("valid"):
            self.verified = True
            self.verified_code = code
            self.accept()
            return
        status = str(res.get("status") or "INVALID").upper()
        if status == "OBSOLETE":
            self._show_error(tr("desks.revision.err_obsolete"))
        else:
            self._show_error(tr("desks.revision.err_invalid"))
        self.txt_code.clear()
        self.txt_code.setFocus()

    def _show_error(self, msg: str) -> None:
        self.lbl_error.setText(msg)
        self.lbl_error.setVisible(True)
        self.layout().activate()
        self.adjustSize()


class BonStageSnapshotDialog(QDialog):
    """Displays the exact captured state (header + client + delivery + products table) of a bon at a history stage."""

    def __init__(
        self,
        history_row: Dict[str, Any],
        is_current_revision: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.history_row = dict(history_row or {})
        self.is_current_revision = bool(is_current_revision)

        snap = self.history_row.get("Snapshot")
        if not isinstance(snap, dict):
            raw = self.history_row.get("Snapshot_JSON")
            if isinstance(raw, str) and raw.strip():
                try:
                    snap = json.loads(raw)
                except Exception:
                    snap = {}
            else:
                snap = {}
        self.snapshot: Dict[str, Any] = snap or {}

        rev_code = str(self.history_row.get("Revision_Code") or self.snapshot.get("revision_code") or "").strip()
        ord_num = str(self.history_row.get("Order_Number") or self.snapshot.get("order_number") or "")
        disp_ord = _iso_ltr(ord_num)
        self.setObjectName("BonStageSnapshotDialog")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(
            tr(
                "desks.revision.snapshot_title",
                order_num=disp_ord,
                rev=rev_code or "—",
            )
        )
        self.resize(860, 540)
        self.setMinimumSize(600, 380)
        self.setStyleSheet(
            """
            QDialog#BonStageSnapshotDialog { background-color: #F8FAFC; color: #0F172A; }
            QFrame#SnapCard { background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; }
            QLabel { border: none; background: transparent; color: #0F172A; }
            QTableWidget {
                background-color: #FFFFFF; color: #0F172A; border: 1px solid #E2E8F0; border-radius: 6px;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget::item { color: #0F172A; }
            QTableWidget QHeaderView::section {
                background-color: #F8FAFC; color: #334155; font-weight: 700; font-size: 11.5px;
                border: none; border-bottom: 2px solid #0E7471; padding: 6px 8px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header card
        hdr = QFrame()
        hdr.setObjectName("SnapCard")
        h_lay = QHBoxLayout(hdr)
        h_lay.setContentsMargins(14, 10, 14, 10)
        h_lay.setSpacing(12)

        ev = str(self.history_row.get("Event_Type") or "")
        ev_lbl = tr(f"desks.caisse.unified.events.{ev}", default=ev)
        dt_str = str(self.history_row.get("Created_At") or "")[:19]
        uname = str(self.history_row.get("User_Name") or "")
        lbl_ev = QLabel(f"{disp_ord}  •  {ev_lbl}")
        lbl_ev.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        h_lay.addWidget(lbl_ev, 1)

        if rev_code:
            lbl_rev = QLabel(
                tr(
                    "desks.revision.badge_valid" if self.is_current_revision else "desks.revision.badge_old",
                    code=rev_code,
                )
            )
            bg, fg, bc = (
                ("#DCFCE7", "#15803D", "#86EFAC")
                if self.is_current_revision
                else ("#FEE2E2", "#B91C1C", "#FECACA")
            )
            lbl_rev.setStyleSheet(
                f"background:{bg}; color:{fg}; border:1px solid {bc}; border-radius:8px; "
                f"padding:4px 10px; font-size:12px; font-weight:800;"
            )
            h_lay.addWidget(lbl_rev)

        lbl_meta = QLabel(f"{dt_str}  •  {uname}" if uname else dt_str)
        lbl_meta.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B;")
        h_lay.addWidget(lbl_meta)
        root.addWidget(hdr)

        # Details card
        if self.snapshot:
            det = QFrame()
            det.setObjectName("SnapCard")
            d_lay = QVBoxLayout(det)
            d_lay.setContentsMargins(14, 10, 14, 10)
            d_lay.setSpacing(6)

            btype = str(self.snapshot.get("bond_type") or "")
            btype_lbl = tr(f"desks.caisse.bond_types.{btype}", default=btype)
            cname = str(self.snapshot.get("client_name") or "—")
            cphone = str(self.snapshot.get("client_phone") or "").strip()
            tot_ttc = float(self.snapshot.get("total_amount_ttc") or 0.0)
            paid = float(self.snapshot.get("total_paid") or 0.0)
            rem = float(self.snapshot.get("remaining_amount") or 0.0)
            d_addr = str(self.snapshot.get("delivery_address") or "").strip()

            info_txt = f"<b>{tr('desks.revision.lbl_client')}</b> {cname}" + (f" ({cphone})" if cphone else "")
            info_txt += f"  •  <b>{tr('desks.revision.lbl_type')}</b> {btype_lbl}"
            if d_addr:
                info_txt += f"  •  <b>{tr('desks.revision.lbl_delivery')}</b> {d_addr}"
            lbl_info = QLabel(info_txt)
            lbl_info.setWordWrap(True)
            lbl_info.setStyleSheet("font-size: 12.5px; color: #1E293B;")
            d_lay.addWidget(lbl_info)

            money_txt = (
                f"<b>{tr('desks.revision.lbl_total')}</b> {format_money_ltr(tot_ttc)}  •  "
                f"<span style='color:#15803D;'><b>{tr('desks.revision.lbl_paid')}</b> {format_money_ltr(paid)}</span>  •  "
                f"<span style='color:#B45309;'><b>{tr('desks.revision.lbl_remaining')}</b> {format_money_ltr(rem)}</span>"
            )
            lbl_money = QLabel(money_txt)
            lbl_money.setStyleSheet("font-size: 12.5px;")
            d_lay.addWidget(lbl_money)
            root.addWidget(det)

            # Products Table
            lines = self.snapshot.get("lines") or []
            self.tbl_products = QTableWidget(0, 6)
            self.tbl_products.verticalHeader().setVisible(False)
            self.tbl_products.verticalHeader().setDefaultSectionSize(38)
            self.tbl_products.setAlternatingRowColors(True)
            self.tbl_products.setEditTriggers(QAbstractItemView.NoEditTriggers)
            self.tbl_products.setSelectionBehavior(QAbstractItemView.SelectRows)
            self.tbl_products.setHorizontalHeaderLabels([
                tr("desks.revision.col_product"),
                tr("desks.revision.col_ref"),
                tr("desks.revision.col_qty"),
                tr("desks.revision.col_dispatched"),
                tr("desks.revision.col_unit_price"),
                tr("desks.revision.col_line_total"),
            ])
            hh = self.tbl_products.horizontalHeader()
            hh.setSectionResizeMode(0, QHeaderView.Stretch)
            for c in range(1, 6):
                hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)

            for r_idx, ln in enumerate(lines):
                self.tbl_products.insertRow(r_idx)
                self.tbl_products.setItem(r_idx, 0, QTableWidgetItem(str(ln.get("product_name") or "")))
                self.tbl_products.setItem(r_idx, 1, QTableWidgetItem(str(ln.get("ref") or ln.get("barcode") or "—")))
                it_q = QTableWidgetItem(str(int(ln.get("quantity_ordered") or 0)))
                it_q.setTextAlignment(Qt.AlignCenter)
                self.tbl_products.setItem(r_idx, 2, it_q)
                it_d = QTableWidgetItem(str(int(ln.get("quantity_dispatched") or 0)))
                it_d.setTextAlignment(Qt.AlignCenter)
                self.tbl_products.setItem(r_idx, 3, it_d)
                it_u = QTableWidgetItem(format_money_ltr(float(ln.get("unit_price_ttc") or 0.0)))
                it_u.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tbl_products.setItem(r_idx, 4, it_u)
                it_l = QTableWidgetItem(format_money_ltr(float(ln.get("line_total_ttc") or 0.0)))
                it_l.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_l.setFont(QFont("Segoe UI", 9, QFont.Bold))
                self.tbl_products.setItem(r_idx, 5, it_l)

            root.addWidget(self.tbl_products, 1)
        else:
            empty = QLabel(tr("desks.revision.no_snapshot"))
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("font-size: 13px; color: #64748B; padding: 30px;")
            root.addWidget(empty, 1)

        # Summary line + Close button
        summary = str(self.history_row.get("Summary") or "").strip()
        if summary:
            lbl_sum = QLabel(summary)
            lbl_sum.setWordWrap(True)
            lbl_sum.setStyleSheet("font-size: 12px; color: #475569; padding: 4px 2px;")
            root.addWidget(lbl_sum)

        foot = QHBoxLayout()
        foot.addStretch(1)
        btn_close = QPushButton(tr("common.close"))
        btn_close.setFixedHeight(36)
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(
            "QPushButton { background: #0E7471; color: #FFFFFF; border: none; "
            "border-radius: 6px; padding: 0 22px; font-weight: 700; }"
            "QPushButton:hover { background: #0A5C59; }"
        )
        btn_close.clicked.connect(self.accept)
        foot.addWidget(btn_close)
        root.addLayout(foot)
        fit_dialog_to_screen(self, center=True)
