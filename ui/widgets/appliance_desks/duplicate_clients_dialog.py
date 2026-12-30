# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/duplicate_clients_dialog.py
======================================================
Detects duplicate clients across Arabic <-> French spellings and Phone / Phone_2,
and lets the Admin merge a duplicate into the primary client in 1 click.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.base.database import Database
from database.name_search_utils import matches_bilingual_query, normalize_phone
from i18n import get_translator, is_rtl, tr


def find_duplicate_client_pairs(clients: List[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], Dict[str, Any], str]]:
    """Return list of (keep_client, dup_client, reason)."""
    pairs: List[Tuple[Dict[str, Any], Dict[str, Any], str]] = []
    n = len(clients)
    for i in range(n):
        c1 = clients[i]
        d1 = {d for d in (normalize_phone(c1.get("Phone")), normalize_phone(c1.get("Phone_2"))) if len(d) >= 8}
        n1 = str(c1.get("Client_Name") or "").strip()
        for j in range(i + 1, n):
            c2 = clients[j]
            d2 = {d for d in (normalize_phone(c2.get("Phone")), normalize_phone(c2.get("Phone_2"))) if len(d) >= 8}
            n2 = str(c2.get("Client_Name") or "").strip()
            if d1 and d2 and (d1 & d2):
                pairs.append((c1, c2, tr("desks.duplicate_clients.reason_same_phone")))
            elif n1 and n2 and len(n1) >= 4 and len(n2) >= 4:
                if matches_bilingual_query(n1, n2) and matches_bilingual_query(n2, n1):
                    pairs.append((c1, c2, tr("desks.duplicate_clients.reason_similar_name")))
    return pairs


class DuplicateClientsDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.db = Database()
        self._clients: List[Dict[str, Any]] = []
        self._pairs: List[Tuple[Dict[str, Any], Dict[str, Any], str]] = []
        self._scan_error: Optional[str] = None
        self._scanned = False
        self.any_merged = False
        self.resize(840, 480)
        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._scan()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("font-size:13px; font-weight:800; color:#1E3A8A;")
        root.addWidget(self.lbl_info)

        self.tbl = QTableWidget(0, 4)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(40)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        root.addWidget(self.tbl, 1)

        bot = QHBoxLayout()
        self.btn_rescan = QPushButton()
        self.btn_rescan.clicked.connect(self._scan)
        bot.addWidget(self.btn_rescan)
        bot.addStretch(1)
        self.btn_close = QPushButton()
        self.btn_close.clicked.connect(self.accept)
        bot.addWidget(self.btn_close)
        root.addLayout(bot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.duplicate_clients.title"))
        self.tbl.setHorizontalHeaderLabels([
            tr("desks.duplicate_clients.col_keep"),
            tr("desks.duplicate_clients.col_dup"),
            tr("desks.duplicate_clients.col_reason"),
            tr("desks.duplicate_clients.col_action"),
        ])
        self.btn_rescan.setText(tr("desks.duplicate_clients.btn_rescan"))
        self.btn_close.setText(tr("common.close"))
        if not self._scanned:
            self.lbl_info.setText(tr("desks.duplicate_clients.status_scanning"))
        elif self._scan_error is not None:
            self.lbl_info.setText(tr("desks.duplicate_clients.status_error", error=self._scan_error))
        else:
            self._render_pairs()

    def _scan(self) -> None:
        self._scan_error = None
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    "SELECT Client_ID, Client_Code, Client_Name, Phone, Phone_2 "
                    "FROM Clients WHERE Deleted_At IS NULL ORDER BY Client_ID ASC"
                )
                self._clients = cur.fetchall() or []
        except Exception as exc:
            self._scanned = True
            self._scan_error = str(exc)
            self.lbl_info.setText(tr("desks.duplicate_clients.status_error", error=exc))
            return

        self._scanned = True
        self._render_pairs()

    def _render_pairs(self) -> None:
        clients = self._clients
        self._pairs = find_duplicate_client_pairs(clients)
        self.tbl.setRowCount(0)
        if not self._pairs:
            self.lbl_info.setText(tr("desks.duplicate_clients.status_none", count=len(clients)))
            return

        self.lbl_info.setText(
            tr("desks.duplicate_clients.status_found", pairs=len(self._pairs), count=len(clients))
        )
        for keep, dup, reason in self._pairs:
            ri = self.tbl.rowCount()
            self.tbl.insertRow(ri)
            k_txt = f"#{keep['Client_ID']} — {keep['Client_Name']} ({keep.get('Phone') or '—'})"
            d_txt = f"#{dup['Client_ID']} — {dup['Client_Name']} ({dup.get('Phone') or '—'})"
            self.tbl.setItem(ri, 0, QTableWidgetItem(k_txt))
            self.tbl.setItem(ri, 1, QTableWidgetItem(d_txt))
            it_r = QTableWidgetItem(reason)
            it_r.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(ri, 2, it_r)

            btn_m = QPushButton(tr("desks.duplicate_clients.btn_merge"))
            btn_m.setCursor(Qt.PointingHandCursor)
            btn_m.setStyleSheet(
                "QPushButton { background:#0F766E; color:white; font-weight:800; "
                "border-radius:5px; padding:4px 12px; }"
            )
            btn_m.clicked.connect(lambda _c=False, k=keep, d=dup: self._merge_pair(k, d))
            self.tbl.setCellWidget(ri, 3, btn_m)

    def _merge_pair(self, keep: Dict[str, Any], dup: Dict[str, Any]) -> None:
        kid, did = int(keep["Client_ID"]), int(dup["Client_ID"])
        if kid == did:
            return
        ans = QMessageBox.question(
            self,
            tr("desks.duplicate_clients.confirm_merge_title"),
            tr(
                "desks.duplicate_clients.confirm_merge_body",
                dup_name=dup["Client_Name"],
                dup_id=did,
                keep_name=keep["Client_Name"],
                keep_id=kid,
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                # Preserve dup phone as Phone_2 on keep if different
                k_ph = normalize_phone(keep.get("Phone"))
                d_ph = str(dup.get("Phone") or "").strip()
                if d_ph and normalize_phone(d_ph) != k_ph and not str(keep.get("Phone_2") or "").strip():
                    cur.execute("UPDATE Clients SET Phone_2 = %s WHERE Client_ID = %s", (d_ph, kid))
                for tbl in (
                    "Sales_Orders_Theoretical",
                    "Sales_Invoices",
                    "Client_Payments",
                    "Client_Payment_Schedules",
                    "Client_Wallet_Transactions",
                    "SAV_Tickets",
                    "Facilite_Dossiers",
                ):
                    cur.execute("SHOW TABLES LIKE %s", (tbl,))
                    if cur.fetchone():
                        cur.execute(f"UPDATE `{tbl}` SET Client_ID = %s WHERE Client_ID = %s", (kid, did))
                # Merge wallet balances atomically when both clients have wallets
                cur.execute("SHOW TABLES LIKE 'Client_Wallets'")
                if cur.fetchone():
                    cur.execute(
                        "SELECT Wallet_ID, COALESCE(Current_Balance, 0) AS bal, "
                        "COALESCE(Real_Deposit_Balance, 0) AS rbal, "
                        "COALESCE(Virtual_Credit_Balance, 0) AS vbal "
                        "FROM Client_Wallets WHERE Client_ID = %s",
                        (did,),
                    )
                    dup_w = cur.fetchone()
                    if dup_w:
                        dup_wid = dup_w[0] if not isinstance(dup_w, dict) else dup_w["Wallet_ID"]
                        dup_bal = dup_w[1] if not isinstance(dup_w, dict) else dup_w["bal"]
                        dup_rbal = dup_w[2] if not isinstance(dup_w, dict) else dup_w["rbal"]
                        dup_vbal = dup_w[3] if not isinstance(dup_w, dict) else dup_w["vbal"]
                        cur.execute("SELECT Wallet_ID FROM Client_Wallets WHERE Client_ID = %s", (kid,))
                        keep_w = cur.fetchone()
                        if keep_w:
                            keep_wid = keep_w[0] if not isinstance(keep_w, dict) else keep_w["Wallet_ID"]
                            cur.execute(
                                "UPDATE Client_Wallets SET Current_Balance = Current_Balance + %s, "
                                "Real_Deposit_Balance = Real_Deposit_Balance + %s, "
                                "Virtual_Credit_Balance = Virtual_Credit_Balance + %s WHERE Wallet_ID = %s",
                                (dup_bal, dup_rbal, dup_vbal, keep_wid),
                            )
                            cur.execute(
                                "UPDATE Client_Wallet_Transactions SET Wallet_ID = %s WHERE Wallet_ID = %s",
                                (keep_wid, dup_wid),
                            )
                            cur.execute("DELETE FROM Client_Wallets WHERE Wallet_ID = %s", (dup_wid,))
                        else:
                            cur.execute("UPDATE Client_Wallets SET Client_ID = %s WHERE Wallet_ID = %s", (kid, dup_wid))
                # Sum Current_Debt onto keeper and clear on duplicate
                cur.execute(
                    "UPDATE Clients k JOIN Clients d ON d.Client_ID = %s "
                    "SET k.Current_Debt = COALESCE(k.Current_Debt, 0) + COALESCE(d.Current_Debt, 0), "
                    "d.Current_Debt = 0.00, d.Deleted_At = NOW() "
                    "WHERE k.Client_ID = %s",
                    (did, kid),
                )
                conn.commit()
            self.any_merged = True
            QMessageBox.information(
                self,
                tr("desks.duplicate_clients.merge_success_title"),
                tr("desks.duplicate_clients.merge_success_body", dup_id=did, keep_id=kid),
            )
            self._scan()
        except Exception as exc:
            QMessageBox.critical(self, tr("desks.duplicate_clients.merge_error_title"), str(exc))
