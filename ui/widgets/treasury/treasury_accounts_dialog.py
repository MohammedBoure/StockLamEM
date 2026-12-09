# -*- coding: utf-8 -*-
"""
Clean modal dialog to manage multiple CCP accounts and TPE terminals
in Trésorerie (add, rename, set number/ID, activate/deactivate, view per-account balance).
"""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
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
from ui.formatting import format_money_ltr
from ui.icons import apply_button_icon, get_duotone_icon


class TreasuryAccountsDialog(QDialog):
    """Manage CCP accounts & TPE terminals individually while preserving system defaults."""

    def __init__(
        self,
        treasury_mgr: Any,
        balances_by_account: Optional[Dict[str, float]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._mgr = treasury_mgr
        self._balances: Dict[str, float] = dict(balances_by_account or {})
        self._accounts: List[Dict[str, Any]] = []
        self.changed: bool = False

        self.setModal(True)
        self.resize(740, 500)
        self.setMinimumSize(540, 380)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_accounts()

    def _apply_dialog_style(self) -> None:
        rtl = is_rtl()
        combo_pad = "5px 10px 5px 28px" if rtl else "5px 28px 5px 10px"
        arrow_pos = "center left" if rtl else "center right"
        self.setStyleSheet(
            f"""
            QDialog#TreasuryAccountsDialog {{ background-color: #F8FAFC; color: #0F172A; }}
            QDialog#TreasuryAccountsDialog QLabel {{ border: none; background: transparent; }}
            QFrame#AccCard {{
                background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px;
            }}
            QDialog#TreasuryAccountsDialog QLineEdit,
            QDialog#TreasuryAccountsDialog QComboBox {{
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                padding: 5px 10px; min-height: 24px; font-size: 13px; color: #0F172A;
            }}
            QDialog#TreasuryAccountsDialog QComboBox {{
                padding: {combo_pad};
            }}
            QDialog#TreasuryAccountsDialog QComboBox::drop-down {{
                subcontrol-origin: border;
                subcontrol-position: {arrow_pos};
                width: 26px;
                border: none;
                background: transparent;
            }}
            QDialog#TreasuryAccountsDialog QLineEdit:focus,
            QDialog#TreasuryAccountsDialog QComboBox:focus {{
                border: 1.5px solid #0E7471;
            }}
            """
        )

    def _init_ui(self) -> None:
        self.setObjectName("TreasuryAccountsDialog")
        self._apply_dialog_style()
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Header
        hdr = QFrame()
        hdr.setObjectName("AccCard")
        hl = QHBoxLayout(hdr)
        hl.setContentsMargins(14, 10, 14, 10)
        hl.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(get_duotone_icon("pay_ccp", 22).pixmap(22, 22))
        hl.addWidget(ic)
        tc = QVBoxLayout()
        tc.setSpacing(2)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0F172A;")
        self.lbl_sub = QLabel()
        self.lbl_sub.setWordWrap(True)
        self.lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        tc.addWidget(self.lbl_title)
        tc.addWidget(self.lbl_sub)
        hl.addLayout(tc, 1)
        root.addWidget(hdr)

        # Quick-Add Bar for new CCP / TPE
        add_card = QFrame()
        add_card.setObjectName("AccCard")
        al = QHBoxLayout(add_card)
        al.setContentsMargins(12, 10, 12, 10)
        al.setSpacing(8)

        self.cbo_type = QComboBox()
        self.cbo_type.setMinimumHeight(38)
        self.cbo_type.setMinimumWidth(115)
        self.cbo_type.addItem(get_duotone_icon("pay_ccp", 15), "CCP", "CCP")
        self.cbo_type.addItem(get_duotone_icon("pay_tpe", 15), "TPE", "TPE")
        al.addWidget(self.cbo_type)

        self.txt_name = QLineEdit()
        self.txt_name.setMinimumHeight(38)
        self.txt_name.returnPressed.connect(self._add_account)
        al.addWidget(self.txt_name, 2)

        self.txt_number = QLineEdit()
        self.txt_number.setMinimumHeight(38)
        self.txt_number.returnPressed.connect(self._add_account)
        al.addWidget(self.txt_number, 1)

        self.btn_add = QPushButton()
        apply_button_icon(self.btn_add, "plus_white", 15)
        self.btn_add.setMinimumHeight(38)
        self.btn_add.setCursor(Qt.PointingHandCursor)
        self.btn_add.setStyleSheet(
            "QPushButton { background: #0E7471; color: #FFFFFF; border: none; border-radius: 6px; "
            "font-size: 12.5px; font-weight: 700; padding: 0 16px; min-height: 36px; }"
            "QPushButton:hover { background: #0A5C59; }"
        )
        self.btn_add.clicked.connect(self._add_account)
        al.addWidget(self.btn_add)
        root.addWidget(add_card)

        # Accounts Table
        tbl_card = QFrame()
        tbl_card.setObjectName("AccCard")
        tl = QVBoxLayout(tbl_card)
        tl.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, 6)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.horizontalHeader().setFixedHeight(36)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setStyleSheet(
            """
            QTableWidget {
                background-color: #FFFFFF; border: none; border-radius: 10px;
                gridline-color: #F1F5F9; font-size: 12.5px; color: #0F172A;
            }
            QTableWidget::item {
                padding: 4px 8px; border-bottom: 1px solid #F1F5F9;
            }
            QHeaderView::section {
                background-color: #F8FAFC; color: #334155; font-weight: 700; font-size: 12px;
                border: none; border-bottom: 2px solid #0E7471; padding: 6px 8px;
            }
            """
        )
        th = self.table.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        th.setSectionResizeMode(1, QHeaderView.Stretch)
        th.setSectionResizeMode(2, QHeaderView.Stretch)
        th.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        th.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        th.setSectionResizeMode(5, QHeaderView.Fixed)
        self.table.setColumnWidth(5, 168)
        tl.addWidget(self.table, 1)
        root.addWidget(tbl_card, 1)

        # Footer
        ftr = QHBoxLayout()
        ftr.addStretch(1)
        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px; "
            "color: #334155; font-size: 12px; font-weight: 700; padding: 0 18px; }"
            "QPushButton:hover { background: #F1F5F9; }"
        )
        self.btn_close.clicked.connect(self.accept)
        ftr.addWidget(self.btn_close)
        root.addLayout(ftr)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self._apply_dialog_style()
        self.setWindowTitle(tr("treasury.accounts_dialog.window_title"))
        self.lbl_title.setText(tr("treasury.accounts_dialog.title"))
        self.lbl_sub.setText(tr("treasury.accounts_dialog.subtitle"))
        self.txt_name.setPlaceholderText(tr("treasury.accounts_dialog.name_ph"))
        self.txt_number.setPlaceholderText(tr("treasury.accounts_dialog.number_ph"))
        self.btn_add.setText(tr("treasury.accounts_dialog.btn_add"))
        self.btn_close.setText(tr("treasury.accounts_dialog.btn_close"))
        self.table.setHorizontalHeaderLabels([
            tr("treasury.accounts_dialog.col_type"),
            tr("treasury.accounts_dialog.col_name"),
            tr("treasury.accounts_dialog.col_number"),
            tr("treasury.accounts_dialog.col_balance"),
            tr("treasury.accounts_dialog.col_status"),
            tr("treasury.accounts_dialog.col_actions"),
        ])
        if self._accounts:
            self._render_table()

    def _load_accounts(self) -> None:
        if self._mgr is None:
            return
        self._accounts = self._mgr.list_accounts(active_only=False)
        try:
            snap = self._mgr.get_treasury_snapshot()
            if isinstance(snap, dict) and isinstance(snap.get("balances_by_account"), dict):
                self._balances = dict(snap["balances_by_account"])
        except Exception:
            pass
        self._render_table()

    def _render_table(self) -> None:
        self.table.setRowCount(0)
        bold = QFont()
        bold.setBold(True)
        for r_idx, acc in enumerate(self._accounts):
            self.table.insertRow(r_idx)
            code = str(acc.get("Account_Code") or "")
            atype = str(acc.get("Account_Type") or "Cash")
            name = str(acc.get("Account_Name") or code)
            number = str(acc.get("Account_Number") or "")
            is_def = bool(acc.get("Is_Default"))
            is_act = bool(acc.get("Is_Active") if acc.get("Is_Active") is not None else 1)
            bal = float(self._balances.get(code, 0.0) or 0.0)

            it_type = QTableWidgetItem(atype)
            it_type.setFlags(it_type.flags() & ~Qt.ItemIsEditable)
            it_type.setTextAlignment(Qt.AlignCenter)
            it_type.setFont(bold)
            it_type.setData(Qt.UserRole, acc)

            it_name = QTableWidgetItem(name)
            it_num = QTableWidgetItem(number)

            it_bal = QTableWidgetItem(format_money_ltr(bal, "DA"))
            it_bal.setFlags(it_bal.flags() & ~Qt.ItemIsEditable)
            it_bal.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_bal.setFont(bold)
            it_bal.setForeground(QColor("#DC2626" if bal < -0.01 else "#0E7471"))

            st_txt = (
                tr("treasury.accounts_dialog.status_default")
                if is_def
                else (tr("treasury.accounts_dialog.status_active") if is_act else tr("treasury.accounts_dialog.status_inactive"))
            )
            it_st = QTableWidgetItem(st_txt)
            it_st.setFlags(it_st.flags() & ~Qt.ItemIsEditable)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor("#0E7471" if is_act else "#64748B"))

            self.table.setItem(r_idx, 0, it_type)
            self.table.setItem(r_idx, 1, it_name)
            self.table.setItem(r_idx, 2, it_num)
            self.table.setItem(r_idx, 3, it_bal)
            self.table.setItem(r_idx, 4, it_st)

            act_w = QWidget()
            act_w.setStyleSheet("background: transparent;")
            al = QHBoxLayout(act_w)
            al.setContentsMargins(6, 4, 6, 4)
            al.setSpacing(6)
            al.setAlignment(Qt.AlignCenter)

            btn_save = QPushButton(tr("treasury.accounts_dialog.btn_save"))
            btn_save.setFixedHeight(30)
            btn_save.setFixedWidth(68)
            btn_save.setCursor(Qt.PointingHandCursor)
            btn_save.setStyleSheet(
                "QPushButton { background: #FFFFFF; border: 1px solid #0E7471; border-radius: 5px; "
                "color: #0E7471; font-size: 11px; font-weight: 700; padding: 0 8px; min-height: 28px; }"
                "QPushButton:hover { background: #F0FDFA; }"
            )
            btn_save.clicked.connect(lambda _=False, row=r_idx: self._save_row(row))
            al.addWidget(btn_save)

            if not is_def:
                btn_del = QPushButton(tr("treasury.accounts_dialog.btn_remove"))
                btn_del.setFixedHeight(30)
                btn_del.setFixedWidth(68)
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.setStyleSheet(
                    "QPushButton { background: #FFFFFF; border: 1px solid #FCA5A5; border-radius: 5px; "
                    "color: #DC2626; font-size: 11px; font-weight: 700; padding: 0 8px; min-height: 28px; }"
                    "QPushButton:hover { background: #FEF2F2; }"
                )
                btn_del.clicked.connect(lambda _=False, row=r_idx: self._remove_row(row))
                al.addWidget(btn_del)

            self.table.setCellWidget(r_idx, 5, act_w)

    def _add_account(self) -> None:
        if self._mgr is None:
            return
        atype = str(self.cbo_type.currentData() or "CCP")
        name = self.txt_name.text().strip()
        number = self.txt_number.text().strip()
        if not name:
            QMessageBox.warning(self, tr("treasury.accounts_dialog.err_title"), tr("treasury.accounts_dialog.err_name_req"))
            return
        try:
            self._mgr.create_account(account_type=atype, account_name=name, account_number=number)
            self.txt_name.clear()
            self.txt_number.clear()
            self.changed = True
            self._load_accounts()
        except Exception as exc:
            QMessageBox.warning(self, tr("treasury.accounts_dialog.err_title"), str(exc))

    def _save_row(self, row_idx: int) -> None:
        if self._mgr is None:
            return
        it_type = self.table.item(row_idx, 0)
        acc = it_type.data(Qt.UserRole) if it_type else None
        if not isinstance(acc, dict) or acc.get("Account_ID") is None:
            return
        new_name = (self.table.item(row_idx, 1).text() if self.table.item(row_idx, 1) else "").strip()
        new_num = (self.table.item(row_idx, 2).text() if self.table.item(row_idx, 2) else "").strip()
        try:
            self._mgr.update_account(int(acc["Account_ID"]), account_name=new_name, account_number=new_num, is_active=True)
            self.changed = True
            self._load_accounts()
        except Exception as exc:
            QMessageBox.warning(self, tr("treasury.accounts_dialog.err_title"), str(exc))

    def _remove_row(self, row_idx: int) -> None:
        if self._mgr is None:
            return
        it_type = self.table.item(row_idx, 0)
        acc = it_type.data(Qt.UserRole) if it_type else None
        if not isinstance(acc, dict) or acc.get("Account_ID") is None:
            return
        try:
            self._mgr.delete_or_deactivate_account(int(acc["Account_ID"]))
            self.changed = True
            self._load_accounts()
        except Exception as exc:
            QMessageBox.warning(self, tr("treasury.accounts_dialog.err_title"), str(exc))
