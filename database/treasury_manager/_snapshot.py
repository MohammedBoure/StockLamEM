# database/treasury_manager/_snapshot.py

from datetime import date, datetime
from decimal import Decimal
import logging
from typing import Any, Dict, List, Optional, Tuple

from ..document_code_generator import next_sequential_code
from ._common import (
    CANONICAL_PAYMENT_METHODS,
    DEFAULT_TREASURY_ACCOUNTS,
    ENTRY_CATEGORIES,
    EXIT_CATEGORIES,
    MANAGED_MULTI_ACCOUNT_TYPES,
    _to_decimal,
    _to_iso_datetime,
    logger,
    normalize_treasury_method,
)


class TreasurySnapshotMixin:
    """Agrégation multi-sources des flux financiers et calcul de l'instantané Trésorerie."""

    def _safe_fetch_all(self, cursor, sql: str, params: Tuple = ()) -> List[Dict[str, Any]]:
        try:
            cursor.execute(sql, params)
            return cursor.fetchall() or []
        except Exception as exc:
            logger.debug(f"Treasury query skipped ({exc}): {sql[:80]}")
            return []


    def _collect_all_raw_movements(self) -> List[Dict[str, Any]]:
        """Collects all non-cancelled financial inflows/outflows across the database."""
        movements: List[Dict[str, Any]] = []
        conn = self._get_connection()
        if conn is None or not hasattr(conn, "cursor"):
            return movements

        cursor = conn.cursor(dictionary=True)
        try:
            accounts_list = self._fetch_accounts_with_cursor(cursor, active_only=False)
            accounts_map = {a["Account_Code"]: a for a in accounts_list}

            def _label_for(code: str) -> str:
                acc = accounts_map.get(code)
                return str(acc.get("Account_Name") or code) if acc else code

            # 1. Sales_Invoices initial Caisse / Bon settlements
            inv_rows = self._safe_fetch_all(
                cursor,
                """
                SELECT
                    i.Invoice_ID,
                    i.Invoice_No,
                    i.Order_ID,
                    i.Invoice_Date,
                    i.Created_At,
                    i.Payment_Method,
                    i.Bond_Settlement_Type,
                    COALESCE(i.Amount_Paid_Cash, 0.00) AS Amount_Paid_Cash,
                    COALESCE(i.Amount_Paid_Card, 0.00) AS Amount_Paid_Card,
                    o.Order_Number,
                    COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                    COALESCE(u.Full_Name, u.Username, 'Système') AS Operator_Name
                FROM Sales_Invoices i
                LEFT JOIN Sales_Orders_Theoretical o ON i.Order_ID = o.Order_ID
                LEFT JOIN Clients c ON i.Client_ID = c.Client_ID
                LEFT JOIN Users u ON i.Created_By = u.User_ID
                -- Historical inflows remain in Treasury even if the invoice is later cancelled;
                -- cash refunds offset them via explicit Treasury_Movements OUT rows, while Avoir keeps cash in Caisse.
                WHERE (COALESCE(i.Amount_Paid_Cash, 0.00) > 0 OR COALESCE(i.Amount_Paid_Card, 0.00) > 0)
                """,
            )
            settlement_labels = {
                "BON_C_CASH": "Caisse — Paiement complet",
                "BON_VERSEMENT": "Caisse — Bon Versement",
                "BON_LIVRAISON": "Caisse — Paiement Livraison",
                "BON_CREDIT": "Caisse — Acompte Crédit",
                "BON_WALLET_AVOIR": "Caisse — Portefeuille",
                "BON_MIXED": "Caisse — Mixte",
            }
            for row in inv_rows:
                cash_amt = float(row.get("Amount_Paid_Cash") or 0.0)
                card_amt = float(row.get("Amount_Paid_Card") or 0.0)
                raw_pm = str(row.get("Payment_Method") or "").strip()
                bst = str(row.get("Bond_Settlement_Type") or "").strip().upper()
                origin_label = settlement_labels.get(bst, "Caisse — Encaissement Vente")
                ts = _to_iso_datetime(row.get("Created_At") or row.get("Invoice_Date"))
                inv_no = str(row.get("Invoice_No") or f"FAC-{row.get('Invoice_ID')}")
                ord_no = str(row.get("Order_Number") or "").strip()
                ref_display = f"{inv_no}" if not ord_no else f"{inv_no} ({ord_no})"
                client_name = str(row.get("Client_Name") or "Client Comptoir")
                op_name = str(row.get("Operator_Name") or "Système")

                acct_code, pm_type = self.resolve_payment_account(raw_pm, accounts_map)

                if cash_amt > 0.009:
                    if card_amt <= 0.009 and pm_type in ("BaridiMob", "TPE", "CCP"):
                        pm_cash = pm_type
                        cash_acct = acct_code
                    else:
                        pm_cash = "Cash"
                        cash_acct = "Cash"
                    cash_acct_lbl = _label_for(cash_acct)
                    movements.append(
                        {
                            "uid": f"INV-CASH-{row['Invoice_ID']}",
                            "movement_id": None,
                            "movement_code": inv_no,
                            "timestamp": ts,
                            "direction": "IN",
                            "operation_type": bst or "SALE_INVOICE",
                            "payment_method": pm_cash,
                            "payment_account": cash_acct,
                            "payment_account_name": cash_acct_lbl,
                            "raw_payment_method": raw_pm or cash_acct,
                            "amount": round(cash_amt, 2),
                            "category": origin_label,
                            "reason": f"Encaissement {ord_no or inv_no}",
                            "reference": ref_display,
                            "counterparty": client_name,
                            "notes": f"Règlement initial ({cash_acct_lbl})",
                            "operator": op_name,
                            "is_manual": False,
                            "is_transfer": False,
                            "source_table": "Sales_Invoices",
                            "source_id": int(row["Invoice_ID"]),
                        }
                    )

                if card_amt > 0.009:
                    pm_card = pm_type if pm_type in ("BaridiMob", "TPE", "CCP") else "TPE"
                    card_acct = acct_code if pm_type in ("BaridiMob", "TPE", "CCP") else "TPE"
                    card_acct_lbl = _label_for(card_acct)
                    movements.append(
                        {
                            "uid": f"INV-CARD-{row['Invoice_ID']}",
                            "movement_id": None,
                            "movement_code": inv_no,
                            "timestamp": ts,
                            "direction": "IN",
                            "operation_type": bst or "SALE_INVOICE",
                            "payment_method": pm_card,
                            "payment_account": card_acct,
                            "payment_account_name": card_acct_lbl,
                            "raw_payment_method": raw_pm or card_acct,
                            "amount": round(card_amt, 2),
                            "category": origin_label,
                            "reason": f"Encaissement {ord_no or inv_no}",
                            "reference": ref_display,
                            "counterparty": client_name,
                            "notes": f"Règlement électronique ({card_acct_lbl})",
                            "operator": op_name,
                            "is_manual": False,
                            "is_transfer": False,
                            "source_table": "Sales_Invoices",
                            "source_id": int(row["Invoice_ID"]),
                        }
                    )

            # 2. Direct POS sales from POS_Sale_Payments where Sales_Invoices has 0 initial cash/card
            pos_rows = self._safe_fetch_all(
                cursor,
                """
                SELECT
                    p.Payment_ID,
                    p.Invoice_ID,
                    p.Payment_Method,
                    p.Amount,
                    p.Reference,
                    p.Created_At,
                    i.Invoice_No,
                    i.Invoice_Date,
                    COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                    COALESCE(u.Full_Name, u.Username, 'Système') AS Operator_Name
                FROM POS_Sale_Payments p
                JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                LEFT JOIN Clients c ON i.Client_ID = c.Client_ID
                LEFT JOIN Users u ON COALESCE(p.Created_By, i.Created_By) = u.User_ID
                WHERE COALESCE(i.Amount_Paid_Cash, 0.00) = 0
                  AND COALESCE(i.Amount_Paid_Card, 0.00) = 0
                  AND p.Payment_Method NOT IN ('Credit', 'Versement')
                  AND p.Amount > 0
                """,
            )
            for row in pos_rows:
                amt = float(row.get("Amount") or 0.0)
                if amt <= 0.009:
                    continue
                raw_pm = str(row.get("Payment_Method") or "Cash")
                acct_code, pm = self.resolve_payment_account(raw_pm, accounts_map)
                inv_no = str(row.get("Invoice_No") or f"FAC-{row.get('Invoice_ID')}")
                movements.append(
                    {
                        "uid": f"POS-PAY-{row['Payment_ID']}",
                        "movement_id": None,
                        "movement_code": inv_no,
                        "timestamp": _to_iso_datetime(row.get("Created_At") or row.get("Invoice_Date")),
                        "direction": "IN",
                        "operation_type": "POS_PAYMENT",
                        "payment_method": pm,
                        "payment_account": acct_code,
                        "payment_account_name": _label_for(acct_code),
                        "raw_payment_method": raw_pm,
                        "amount": round(amt, 2),
                        "category": "Vente POS",
                        "reason": f"Paiement facture {inv_no}",
                        "reference": str(row.get("Reference") or inv_no),
                        "counterparty": str(row.get("Client_Name") or "Client Comptoir"),
                        "notes": f"Mode POS : {raw_pm}",
                        "operator": str(row.get("Operator_Name") or "Système"),
                        "is_manual": False,
                        "is_transfer": False,
                        "source_table": "POS_Sale_Payments",
                        "source_id": int(row["Payment_ID"]),
                    }
                )

            # 3. Client_Payments (subsequent Versement / Livraison tranches + standalone Versements)
            cp_rows = self._safe_fetch_all(
                cursor,
                """
                SELECT
                    cp.Payment_ID,
                    cp.Client_ID,
                    cp.Invoice_ID,
                    cp.Payment_Date,
                    cp.Created_At,
                    cp.Amount,
                    cp.Payment_Method,
                    cp.Reference,
                    cp.Notes,
                    i.Invoice_No,
                    i.Bond_Settlement_Type,
                    COALESCE(c.Client_Name, 'Client') AS Client_Name,
                    COALESCE(u.Full_Name, u.Username, 'Système') AS Operator_Name
                FROM Client_Payments cp
                LEFT JOIN Sales_Invoices i ON cp.Invoice_ID = i.Invoice_ID
                LEFT JOIN Clients c ON cp.Client_ID = c.Client_ID
                LEFT JOIN Users u ON cp.Created_By = u.User_ID
                WHERE cp.Amount > 0
                """,
            )
            for row in cp_rows:
                amt = float(row.get("Amount") or 0.0)
                if amt <= 0.009:
                    continue
                raw_pm = str(row.get("Payment_Method") or "Cash")
                acct_code, pm = self.resolve_payment_account(raw_pm, accounts_map)
                bst = str(row.get("Bond_Settlement_Type") or "").upper()
                if raw_pm.lower() == "versement" and not row.get("Invoice_ID"):
                    cat = "Caisse — Dépôt Versement"
                elif bst == "BON_LIVRAISON":
                    cat = "Paiement Livraison (Tranche)"
                elif bst == "BON_VERSEMENT":
                    cat = "Versement (Tranche)"
                else:
                    cat = "Règlement Client"

                ref = str(row.get("Reference") or row.get("Invoice_No") or f"PAY-{row['Payment_ID']}")
                ts = _to_iso_datetime(row.get("Created_At") or row.get("Payment_Date"))
                movements.append(
                    {
                        "uid": f"CP-{row['Payment_ID']}",
                        "movement_id": None,
                        "movement_code": ref,
                        "timestamp": ts,
                        "direction": "IN",
                        "operation_type": "CLIENT_PAYMENT",
                        "payment_method": pm,
                        "payment_account": acct_code,
                        "payment_account_name": _label_for(acct_code),
                        "raw_payment_method": raw_pm,
                        "amount": round(amt, 2),
                        "category": cat,
                        "reason": str(row.get("Notes") or cat),
                        "reference": ref,
                        "counterparty": str(row.get("Client_Name") or "Client"),
                        "notes": str(row.get("Notes") or ""),
                        "operator": str(row.get("Operator_Name") or "Système"),
                        "is_manual": False,
                        "is_transfer": False,
                        "source_table": "Client_Payments",
                        "source_id": int(row["Payment_ID"]),
                    }
                )

            # 4. POS_Cash_Movements (legacy POS drawer cash in / out / refund)
            pcm_rows = self._safe_fetch_all(
                cursor,
                """
                SELECT
                    m.Movement_ID,
                    m.Movement_Type,
                    m.Amount,
                    m.Reason,
                    m.Reference,
                    m.Created_At,
                    COALESCE(u.Full_Name, u.Username, 'Système') AS Operator_Name
                FROM POS_Cash_Movements m
                LEFT JOIN Users u ON m.Created_By = u.User_ID
                WHERE m.Amount > 0
                """,
            )
            for row in pcm_rows:
                amt = float(row.get("Amount") or 0.0)
                if amt <= 0.009:
                    continue
                mtype = str(row.get("Movement_Type") or "Cash_In")
                direction = "IN" if mtype == "Cash_In" else "OUT"
                cat = "Caisse POS — Entrée" if direction == "IN" else (
                    "Caisse POS — Remboursement" if mtype == "Refund" else "Caisse POS — Sortie"
                )
                ref = str(row.get("Reference") or f"POSM-{row['Movement_ID']}")
                movements.append(
                    {
                        "uid": f"PCM-{row['Movement_ID']}",
                        "movement_id": None,
                        "movement_code": ref,
                        "timestamp": _to_iso_datetime(row.get("Created_At")),
                        "direction": direction,
                        "operation_type": mtype.upper(),
                        "payment_method": "Cash",
                        "payment_account": "Cash",
                        "payment_account_name": _label_for("Cash"),
                        "raw_payment_method": "Cash",
                        "amount": round(amt, 2),
                        "category": cat,
                        "reason": str(row.get("Reason") or cat),
                        "reference": ref,
                        "counterparty": "Tiroir Caisse POS",
                        "notes": "",
                        "operator": str(row.get("Operator_Name") or "Système"),
                        "is_manual": False,
                        "is_transfer": False,
                        "source_table": "POS_Cash_Movements",
                        "source_id": int(row["Movement_ID"]),
                    }
                )

            # 5. Treasury_Movements (Manual Entrée, Sortie, Transfert Interne)
            tm_rows = self._safe_fetch_all(
                cursor,
                """
                SELECT
                    t.Movement_ID,
                    t.Movement_Code,
                    t.Direction,
                    t.Operation_Type,
                    t.Payment_Method,
                    t.Amount,
                    t.Category,
                    t.Reason,
                    t.Reference,
                    t.Counterparty,
                    t.Transfer_Group_ID,
                    t.Notes,
                    t.Movement_Date,
                    t.Created_At,
                    COALESCE(u.Full_Name, u.Username, 'Système') AS Operator_Name
                FROM Treasury_Movements t
                LEFT JOIN Users u ON t.Created_By = u.User_ID
                WHERE t.Is_Cancelled = 0
                """,
            )
            for row in tm_rows:
                amt = float(row.get("Amount") or 0.0)
                if amt <= 0.009:
                    continue
                direction = str(row.get("Direction") or "IN").upper()
                op_type = str(row.get("Operation_Type") or "MANUAL_IN").upper()
                acct_code, pm = self.resolve_payment_account(row.get("Payment_Method"), accounts_map)
                is_transfer = op_type in ("TRANSFER_IN", "TRANSFER_OUT") or bool(row.get("Transfer_Group_ID"))
                default_cat = "Transfert Interne" if is_transfer else ("Entrée Manuelle" if direction == "IN" else "Sortie Manuelle")
                movements.append(
                    {
                        "uid": f"TM-{row['Movement_ID']}",
                        "movement_id": int(row["Movement_ID"]),
                        "movement_code": str(row.get("Movement_Code") or f"TR-{row['Movement_ID']}"),
                        "timestamp": _to_iso_datetime(row.get("Movement_Date") or row.get("Created_At")),
                        "direction": direction,
                        "operation_type": op_type,
                        "payment_method": pm,
                        "payment_account": acct_code,
                        "payment_account_name": _label_for(acct_code),
                        "raw_payment_method": str(row.get("Payment_Method") or acct_code),
                        "amount": round(amt, 2),
                        "category": str(row.get("Category") or default_cat),
                        "reason": str(row.get("Reason") or ""),
                        "reference": str(row.get("Reference") or row.get("Movement_Code") or ""),
                        "counterparty": str(row.get("Counterparty") or "—"),
                        "transfer_group_id": row.get("Transfer_Group_ID"),
                        "notes": str(row.get("Notes") or ""),
                        "operator": str(row.get("Operator_Name") or "Système"),
                        "is_manual": True,
                        "is_transfer": is_transfer,
                        "source_table": "Treasury_Movements",
                        "source_id": int(row["Movement_ID"]),
                    }
                )
        finally:
            cursor.close()
            self._close_conn(conn)

        return movements


    def get_treasury_snapshot(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        payment_method: str = "ALL",
        direction: str = "ALL",
        search: str = "",
    ) -> Dict[str, Any]:
        """
        Computes:
        - Live balances by canonical method, by individual account/terminal, & global total
        - Running balance per movement (global, method, and individual account)
        - Filtered movements list & period summary totals
        - Per-method and per-account summary metrics (Today / This Month / Count / Last Movement)
        """
        accounts_list = self.list_accounts(active_only=False)
        accounts_map = {a["Account_Code"]: a for a in accounts_list}
        all_movs = self._collect_all_raw_movements()

        # Sort chronologically ascending to compute exact running balances
        all_movs.sort(key=lambda m: (m.get("timestamp") or "", str(m.get("uid") or "")))

        balances_by_method: Dict[str, float] = {m: 0.0 for m in CANONICAL_PAYMENT_METHODS}
        balances_by_account: Dict[str, float] = {a["Account_Code"]: 0.0 for a in accounts_list}
        global_running = 0.0

        today_str = date.today().strftime("%Y-%m-%d")
        month_prefix = date.today().strftime("%Y-%m")

        def _empty_stat(code: str, ptype: str, name: str, num: str = "", is_def: int = 0, is_act: int = 1) -> Dict[str, Any]:
            return {
                "payment_method": ptype,
                "account_code": code,
                "account_name": name,
                "account_number": num,
                "account_type": ptype,
                "is_default": is_def,
                "is_active": is_act,
                "balance": 0.0,
                "today_in": 0.0,
                "today_out": 0.0,
                "month_in": 0.0,
                "month_out": 0.0,
                "total_in": 0.0,
                "total_out": 0.0,
                "count": 0,
                "last_timestamp": "",
            }

        method_stats: Dict[str, Dict[str, Any]] = {
            m: _empty_stat(m, m, m, is_def=1, is_act=1)
            for m in CANONICAL_PAYMENT_METHODS
        }
        account_stats: Dict[str, Dict[str, Any]] = {
            a["Account_Code"]: _empty_stat(
                a["Account_Code"],
                a["Account_Type"],
                a["Account_Name"],
                a.get("Account_Number", ""),
                int(a.get("Is_Default") or 0),
                int(a.get("Is_Active") if a.get("Is_Active") is not None else 1),
            )
            for a in accounts_list
        }

        for mov in all_movs:
            pm = mov["payment_method"]
            if pm not in balances_by_method:
                pm = "Cash"
                mov["payment_method"] = pm
            acct_code = str(mov.get("payment_account") or pm)
            if acct_code not in balances_by_account:
                balances_by_account[acct_code] = 0.0
                account_stats[acct_code] = _empty_stat(acct_code, pm, str(mov.get("payment_account_name") or acct_code), is_def=0, is_act=1)

            amt = float(mov["amount"] or 0.0)
            signed = amt if mov["direction"] == "IN" else -amt

            global_running = round(global_running + signed, 2)
            balances_by_method[pm] = round(balances_by_method[pm] + signed, 2)
            balances_by_account[acct_code] = round(balances_by_account[acct_code] + signed, 2)

            mov["running_balance_global"] = global_running
            mov["running_balance_method"] = balances_by_method[pm]
            mov["running_balance_account"] = balances_by_account[acct_code]

            ts = str(mov.get("timestamp") or "")
            day_part = ts[:10]
            month_part = ts[:7]
            for stats_row, bal_val in ((method_stats[pm], balances_by_method[pm]), (account_stats[acct_code], balances_by_account[acct_code])):
                stats_row["balance"] = bal_val
                stats_row["count"] += 1
                stats_row["last_timestamp"] = ts
                if mov["direction"] == "IN":
                    stats_row["total_in"] = round(stats_row["total_in"] + amt, 2)
                    if day_part == today_str:
                        stats_row["today_in"] = round(stats_row["today_in"] + amt, 2)
                    if month_part == month_prefix:
                        stats_row["month_in"] = round(stats_row["month_in"] + amt, 2)
                else:
                    stats_row["total_out"] = round(stats_row["total_out"] + amt, 2)
                    if day_part == today_str:
                        stats_row["today_out"] = round(stats_row["today_out"] + amt, 2)
                    if month_part == month_prefix:
                        stats_row["month_out"] = round(stats_row["month_out"] + amt, 2)

        total_balance = round(sum(balances_by_method.values()), 2)

        # Apply UI filters
        pm_filter = str(payment_method or "ALL").strip()
        is_type_filter = pm_filter.upper().startswith("TYPE:") or pm_filter.upper().startswith("ALL_")
        filter_target_type = (
            normalize_treasury_method(pm_filter.split(":", 1)[-1] if ":" in pm_filter else pm_filter.split("_", 1)[-1])
            if is_type_filter
            else None
        )
        dir_filter = str(direction or "ALL").strip().upper()
        q = str(search or "").strip().lower()
        sd = str(start_date or "").strip()[:10]
        ed = str(end_date or "").strip()[:10]

        filtered: List[Dict[str, Any]] = []
        period_in = 0.0
        period_out = 0.0

        for mov in reversed(all_movs):  # newest first
            day_part = str(mov.get("timestamp") or "")[:10]
            if sd and day_part and day_part < sd:
                continue
            if ed and day_part and day_part > ed:
                continue
            if pm_filter != "ALL":
                if is_type_filter:
                    if mov["payment_method"] != filter_target_type:
                        continue
                else:
                    mov_acct = str(mov.get("payment_account") or mov["payment_method"])
                    if mov_acct != pm_filter:
                        continue
            if dir_filter == "IN" and (mov["direction"] != "IN" or mov.get("is_transfer")):
                continue
            if dir_filter == "OUT" and (mov["direction"] != "OUT" or mov.get("is_transfer")):
                continue
            if dir_filter == "TRANSFER" and not mov.get("is_transfer"):
                continue

            if q:
                haystack = " ".join(
                    str(mov.get(k) or "")
                    for k in (
                        "movement_code",
                        "reference",
                        "category",
                        "reason",
                        "counterparty",
                        "operator",
                        "payment_method",
                        "payment_account",
                        "payment_account_name",
                        "notes",
                    )
                ).lower()
                if q not in haystack:
                    continue

            if pm_filter == "ALL":
                mov["display_balance_after"] = mov["running_balance_global"]
            elif is_type_filter:
                mov["display_balance_after"] = mov["running_balance_method"]
            else:
                mov["display_balance_after"] = mov.get("running_balance_account", mov["running_balance_method"])
            filtered.append(mov)

            if not mov.get("is_transfer") or pm_filter != "ALL":
                if mov["direction"] == "IN":
                    period_in = round(period_in + float(mov["amount"] or 0.0), 2)
                else:
                    period_out = round(period_out + float(mov["amount"] or 0.0), 2)

        ordered_acct_summaries = [
            account_stats[a["Account_Code"]]
            for a in accounts_list
            if a["Account_Code"] in account_stats and (int(a.get("Is_Active") if a.get("Is_Active") is not None else 1) or account_stats[a["Account_Code"]]["count"] > 0 or abs(account_stats[a["Account_Code"]]["balance"]) > 0.001)
        ]
        for k, row in account_stats.items():
            if k not in accounts_map:
                ordered_acct_summaries.append(row)

        return {
            "total_balance": total_balance,
            "balances_by_method": balances_by_method,
            "balances_by_account": balances_by_account,
            "accounts": accounts_list,
            "method_summaries": [method_stats[m] for m in CANONICAL_PAYMENT_METHODS],
            "account_summaries": ordered_acct_summaries,
            "movements": filtered,
            "total_count": len(all_movs),
            "filtered_count": len(filtered),
            "period_in": period_in,
            "period_out": period_out,
            "period_net": round(period_in - period_out, 2),
        }


