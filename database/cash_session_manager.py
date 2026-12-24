# database/cash_session_manager.py

import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple


class CashSessionManager:
    """Open/close POS cash sessions and summarize session takings."""

    _schema_checked = False

    def __init__(self, db_instance):
        self.db = db_instance
        self._ensure_schema()

    def _ensure_schema(self):
        if CashSessionManager._schema_checked:
            return
        queries = [
            """
            CREATE TABLE IF NOT EXISTS POS_Terminals (
                Terminal_ID INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Terminal_Code VARCHAR(100) NOT NULL UNIQUE,
                Terminal_Name VARCHAR(150) NOT NULL,
                Is_Active BOOLEAN DEFAULT TRUE,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Cash_Sessions (
                Cash_Session_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Session_No VARCHAR(100) NOT NULL UNIQUE,
                Terminal_ID INT UNSIGNED NOT NULL,
                Opened_By INT UNSIGNED NULL,
                Closed_By INT UNSIGNED NULL,
                Status ENUM('Open', 'Closed', 'Cancelled') NOT NULL DEFAULT 'Open',
                Opening_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Expected_Cash DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Expected_Card DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Expected_Transfer DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Counted_Cash DECIMAL(15, 2) NULL,
                Cash_Difference DECIMAL(15, 2) NULL,
                Notes TEXT NULL,
                Opened_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Closed_At DATETIME NULL,
                Next_Invoice_Seq INT UNSIGNED NOT NULL DEFAULT 1,
                FOREIGN KEY (Terminal_ID) REFERENCES POS_Terminals(Terminal_ID) ON UPDATE CASCADE,
                FOREIGN KEY (Opened_By) REFERENCES Users(User_ID) ON DELETE SET NULL,
                FOREIGN KEY (Closed_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
        ]
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                for query in queries:
                    cursor.execute(query)
                for col_name, col_def in (
                    ("Hand_Transfer_Amount", "DECIMAL(15, 2) NOT NULL DEFAULT 0.00"),
                    ("Closing_Left_In_Caisse", "DECIMAL(15, 2) NULL"),
                ):
                    try:
                        cursor.execute(f"SHOW COLUMNS FROM POS_Cash_Sessions LIKE '{col_name}'")
                        if not cursor.fetchone():
                            cursor.execute(
                                f"ALTER TABLE POS_Cash_Sessions ADD COLUMN {col_name} {col_def}"
                            )
                    except Exception:
                        pass
                if hasattr(conn, "commit"):
                    conn.commit()
                CashSessionManager._schema_checked = True
        except Exception as e:
            logging.error(f"Cash session schema check failed: {e}", exc_info=True)

    def get_open_session(self, terminal_id: int) -> Optional[Dict]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT s.*, t.Terminal_Code, t.Terminal_Name
                    FROM POS_Cash_Sessions s
                    JOIN POS_Terminals t ON s.Terminal_ID = t.Terminal_ID
                    WHERE s.Terminal_ID = %s AND s.Status = 'Open'
                    ORDER BY s.Opened_At DESC
                    LIMIT 1
                    """,
                    (terminal_id,),
                )
                return cursor.fetchone()
        except Exception as e:
            logging.error(f"Could not fetch open cash session: {e}", exc_info=True)
            return None

    def get_terminals(self) -> list:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT * FROM POS_Terminals WHERE Is_Active = 1 ORDER BY Terminal_ID ASC")
                rows = cursor.fetchall()
                if not rows:
                    cursor.execute("INSERT INTO POS_Terminals (Terminal_Code, Terminal_Name, Is_Active) VALUES ('CAISSE-01', 'Caisse Principale', 1)")
                    conn.commit()
                    cursor.execute("SELECT * FROM POS_Terminals WHERE Is_Active = 1 ORDER BY Terminal_ID ASC")
                    rows = cursor.fetchall()
                return rows
        except Exception as e:
            logging.error(f"Could not fetch terminals: {e}", exc_info=True)
            return []

    def get_any_open_session(self, user_id=None) -> Optional[Dict]:
        """Récupère la session ouverte la plus récente, optionnellement pour cet utilisateur."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if user_id:
                    cursor.execute(
                        """
                        SELECT s.*, t.Terminal_Code, t.Terminal_Name
                        FROM POS_Cash_Sessions s
                        JOIN POS_Terminals t ON s.Terminal_ID = t.Terminal_ID
                        WHERE s.Status = 'Open' AND s.Opened_By = %s
                        ORDER BY s.Opened_At DESC
                        LIMIT 1
                        """,
                        (user_id,)
                    )
                    row = cursor.fetchone()
                    if row:
                        return row

                cursor.execute(
                    """
                    SELECT s.*, t.Terminal_Code, t.Terminal_Name
                    FROM POS_Cash_Sessions s
                    JOIN POS_Terminals t ON s.Terminal_ID = t.Terminal_ID
                    WHERE s.Status = 'Open'
                    ORDER BY s.Opened_At DESC
                    LIMIT 1
                    """
                )
                return cursor.fetchone()
        except Exception as e:
            logging.error(f"Could not fetch any open cash session: {e}", exc_info=True)
            return None

    def open_session(self, terminal_id: int, user_id: Optional[int], opening_amount=0.0, notes=None) -> Tuple[bool, Dict]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT * FROM POS_Cash_Sessions
                    WHERE Terminal_ID = %s AND Status = 'Open'
                    ORDER BY Opened_At DESC
                    LIMIT 1
                    """,
                    (terminal_id,),
                )
                existing = cursor.fetchone()
                if existing:
                    # Lock 2: Refuse silently reusing a stale session from a previous calendar day
                    opened_at = existing.get("Opened_At")
                    opened_day = opened_at.date() if hasattr(opened_at, "date") else None
                    if opened_day is not None and opened_day < date.today():
                        conn.rollback()
                        return False, {
                            "error": "STALE_SESSION",
                            "stale_session": existing,
                            "message": (
                                f"يوجد صندوق مفتوح من يوم سابق ({opened_day}) — "
                                "يجب إغلاقه وجرده أولاً قبل فتح جلسة يوم جديد."
                            ),
                        }
                    return True, existing

                today = date.today().strftime("%Y%m%d")
                cursor.execute(
                    """
                    SELECT COUNT(*) AS Cnt
                    FROM POS_Cash_Sessions
                    WHERE Terminal_ID = %s AND DATE(Opened_At) = CURDATE()
                    """,
                    (terminal_id,),
                )
                count_row = cursor.fetchone() or {}
                seq = int(count_row.get("Cnt") or 0) + 1
                session_no = f"CS-{int(terminal_id):02d}-{today}-{seq:02d}"

                if not user_id:
                    try:
                        from database.system_logger import active_user_id
                        user_id = active_user_id.get()
                    except Exception:
                        pass
                # Lock 1: Never fall back to first DB user (often Admin) — require real cashier identity
                if not user_id:
                    conn.rollback()
                    return False, {
                        "error": "USER_REQUIRED",
                        "message": "يجب تسجيل الدخول بحساب كاشيير حقيقي قبل فتح لاكاس.",
                    }

                cursor.execute(
                    """
                    INSERT INTO POS_Cash_Sessions
                    (Session_No, Terminal_ID, Opened_By, Opening_Amount, Notes)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (session_no, terminal_id, user_id, opening_amount, notes),
                )
                session_id = cursor.lastrowid
                return True, {
                    "Cash_Session_ID": session_id,
                    "Session_No": session_no,
                    "Terminal_ID": terminal_id,
                    "Opened_By": user_id,
                    "Opening_Amount": opening_amount,
                    "Status": "Open",
                    "Next_Invoice_Seq": 1,
                }
        except Exception as e:
            logging.error(f"Could not open cash session: {e}", exc_info=True)
            return False, {"message": str(e)}

    def get_session_summary(self, cash_session_id: int) -> Dict:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Cash' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Expected_Cash,
                        COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Card' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Expected_Card,
                        COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Transfer' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Expected_Transfer,
                        COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Versement' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Expected_Versement,
                        COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Other' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Expected_Other,
                        COALESCE(SUM(CASE WHEN COALESCE(p.Payment_Method, i.Payment_Method) = 'Credit' THEN COALESCE(p.Amount, i.Total_Amount_TTC) ELSE 0 END), 0) AS Expected_Credit,
                        COALESCE(SUM(COALESCE(p.Amount, i.Total_Amount_TTC)), 0) AS Expected_Total,
                        COUNT(DISTINCT i.Invoice_ID) AS Invoice_Count
                    FROM Sales_Invoices i
                    LEFT JOIN POS_Sale_Payments p ON p.Invoice_ID = i.Invoice_ID
                    WHERE i.Cash_Session_ID = %s AND i.Status <> 'Cancelled'
                    """,
                    (cash_session_id,),
                )
                summary = cursor.fetchone() or {}
                cursor.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN Movement_Type = 'Cash_In' THEN Amount ELSE 0 END), 0) AS Cash_In,
                        COALESCE(SUM(CASE WHEN Movement_Type IN ('Cash_Out', 'Refund') THEN Amount ELSE 0 END), 0) AS Cash_Out
                    FROM POS_Cash_Movements
                    WHERE Cash_Session_ID = %s
                    """,
                    (cash_session_id,),
                )
                movements = cursor.fetchone() or {}
                summary['Cash_In'] = movements.get('Cash_In') or 0
                summary['Cash_Out'] = movements.get('Cash_Out') or 0
                summary['Expected_Cash'] = float(summary.get('Expected_Cash') or 0) + float(summary['Cash_In']) - float(summary['Cash_Out'])
                return summary
        except Exception as e:
            logging.error(f"Could not summarize cash session: {e}", exc_info=True)
            return {}

    def close_session(self, cash_session_id: int, user_id: Optional[int], counted_cash=0.0, notes=None, counted_card=None, counted_transfer=None, counted_versement=None, counted_other=None, counted_credit=None) -> Tuple[bool, Dict]:
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                conn.start_transaction()
                cursor.execute(
                    """
                    SELECT * FROM POS_Cash_Sessions
                    WHERE Cash_Session_ID = %s AND Status = 'Open'
                    FOR UPDATE
                    """,
                    (cash_session_id,),
                )
                session = cursor.fetchone()
                if not session:
                    conn.rollback()
                    return False, {"message": "Aucune session ouverte a cloturer."}

                summary = self.get_session_summary(cash_session_id)
                expected_cash = float(summary.get("Expected_Cash") or 0)
                expected_card = float(summary.get("Expected_Card") or 0)
                expected_transfer = float(summary.get("Expected_Transfer") or 0)
                expected_versement = float(summary.get("Expected_Versement") or 0)
                expected_other = float(summary.get("Expected_Other") or 0)
                expected_credit = float(summary.get("Expected_Credit") or 0)
                opening_amount = float(session.get("Opening_Amount") or 0)
                # Lock 3 (Blind Close): NEVER auto-fill uncounted TPE/Transfer/Versement with expected values!
                # Unprovided counts default to 0.0 so discrepancies are always exposed honestly.
                counted_card = float(counted_card if counted_card is not None else 0.0)
                counted_transfer = float(counted_transfer if counted_transfer is not None else 0.0)
                counted_versement = float(counted_versement if counted_versement is not None else 0.0)
                counted_other = float(counted_other if counted_other is not None else 0.0)
                counted_credit = float(counted_credit if counted_credit is not None else 0.0)
                cash_difference = round(float(counted_cash) - (opening_amount + expected_cash), 2)
                card_difference = round(counted_card - expected_card, 2)
                transfer_difference = round(counted_transfer - expected_transfer, 2)
                versement_difference = round(counted_versement - expected_versement, 2)
                other_difference = round(counted_other - expected_other, 2)
                credit_difference = round(counted_credit - expected_credit, 2)

                if not user_id:
                    try:
                        from database.system_logger import active_user_id
                        user_id = active_user_id.get()
                    except Exception:
                        pass
                # Lock 1: Require real authenticated cashier identity on close
                if not user_id:
                    conn.rollback()
                    return False, {
                        "error": "USER_REQUIRED",
                        "message": "يجب تسجيل الدخول بحساب كاشيير حقيقي قبل إغلاق لاكاس.",
                    }

                # Track every non-zero discrepancy for immediate Admin audit
                discrepancies = []
                for lbl, dval in (
                    ("Cash", cash_difference),
                    ("TPE/Card", card_difference),
                    ("Transfer", transfer_difference),
                    ("Versement", versement_difference),
                    ("Other", other_difference),
                    ("Credit", credit_difference),
                ):
                    if abs(dval) > 0.01:
                        discrepancies.append(f"{lbl}: {dval:+,.2f} DA")
                if discrepancies:
                    disc_msg = " | ".join(discrepancies)
                    logging.warning(
                        "CASH SESSION DISCREPANCY [Session #%s, User #%s]: %s",
                        cash_session_id, user_id, disc_msg,
                    )
                    audit_tag = f"[⚠️ فرق جرد: {disc_msg}]"
                    notes = f"{notes} {audit_tag}".strip() if notes else audit_tag

                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Status = 'Closed',
                        Closed_By = %s,
                        Closed_At = NOW(),
                        Expected_Cash = %s,
                        Expected_Card = %s,
                        Expected_Transfer = %s,
                        Expected_Versement = %s,
                        Expected_Other = %s,
                        Expected_Credit = %s,
                        Counted_Cash = %s,
                        Counted_Card = %s,
                        Counted_Transfer = %s,
                        Counted_Versement = %s,
                        Counted_Other = %s,
                        Counted_Credit = %s,
                        Cash_Difference = %s,
                        Card_Difference = %s,
                        Transfer_Difference = %s,
                        Versement_Difference = %s,
                        Other_Difference = %s,
                        Credit_Difference = %s,
                        Notes = %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (
                        user_id, expected_cash, expected_card, expected_transfer, expected_versement, expected_other, expected_credit,
                        counted_cash, counted_card, counted_transfer, counted_versement, counted_other, counted_credit,
                        cash_difference, card_difference, transfer_difference, versement_difference, other_difference, credit_difference,
                        notes, cash_session_id,
                    ),
                )
                conn.commit()
                summary.update({
                    "Opening_Amount": opening_amount,
                    "Counted_Cash": float(counted_cash),
                    "Counted_Card": counted_card,
                    "Counted_Transfer": counted_transfer,
                    "Counted_Versement": counted_versement,
                    "Counted_Other": counted_other,
                    "Counted_Credit": counted_credit,
                    "Cash_Difference": cash_difference,
                    "Card_Difference": card_difference,
                    "Transfer_Difference": transfer_difference,
                    "Versement_Difference": versement_difference,
                    "Other_Difference": other_difference,
                    "Credit_Difference": credit_difference,
                    "Has_Discrepancy": bool(discrepancies),
                    "Discrepancies": discrepancies,
                })
                return True, summary
        except Exception as e:
            logging.error(f"Could not close cash session: {e}", exc_info=True)
            try:
                conn.rollback()
            except Exception:
                pass
            return False, {"message": str(e)}

    def get_session_details_full(self, cash_session_id: int) -> Optional[Dict]:
        """Retourne les informations complètes d'une session : caisse, ouvertures, fermetures, écarts, et factures associées."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT s.*, 
                           t.Terminal_Code, t.Terminal_Name,
                           COALESCE(u_open.Full_Name, u_open.Username) AS Opened_By_Name,
                           COALESCE(u_close.Full_Name, u_close.Username) AS Closed_By_Name
                    FROM POS_Cash_Sessions s
                    JOIN POS_Terminals t ON s.Terminal_ID = t.Terminal_ID
                    LEFT JOIN Users u_open ON s.Opened_By = u_open.User_ID
                    LEFT JOIN Users u_close ON s.Closed_By = u_close.User_ID
                    WHERE s.Cash_Session_ID = %s
                    """,
                    (cash_session_id,),
                )
                session = cursor.fetchone()
                if not session:
                    return None

                # Récapitulatif financier
                summary = self.get_session_summary(cash_session_id)
                session["summary"] = summary

                # Factures de vente de la session
                cursor.execute(
                    """
                    SELECT i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Total_Amount_TTC,
                           i.Status, i.Payment_Method,
                           COALESCE(c.Client_Name, 'Vente comptoir') AS Client_Name,
                           COALESCE(u.Full_Name, u.Username) AS Cashier_Name
                    FROM Sales_Invoices i
                    LEFT JOIN Clients c ON i.Client_ID = c.Client_ID
                    LEFT JOIN Users u ON i.Created_By = u.User_ID
                    WHERE i.Cash_Session_ID = %s
                    ORDER BY i.Invoice_Date DESC, i.Invoice_ID DESC
                    """,
                    (cash_session_id,),
                )
                session["invoices"] = cursor.fetchall()
                return session
        except Exception as e:
            logging.error(f"Could not fetch full session details: {e}", exc_info=True)
            return None

    def get_cash_sessions_report(self, start_date=None, end_date=None, terminal_id=None) -> list:
        """Rapport synthétique et détaillé de toutes les sessions de caisse pour une période/caisse donnée."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT s.*,
                           t.Terminal_Code, t.Terminal_Name,
                           COALESCE(u_open.Full_Name, u_open.Username) AS Opened_By_Name,
                           COALESCE(u_close.Full_Name, u_close.Username) AS Closed_By_Name,
                           COALESCE(inv_agg.Invoice_Count, 0) AS Total_Invoices,
                           COALESCE(inv_agg.Total_Sales_TTC, 0) AS Total_Sales_TTC
                    FROM POS_Cash_Sessions s
                    JOIN POS_Terminals t ON s.Terminal_ID = t.Terminal_ID
                    LEFT JOIN Users u_open ON s.Opened_By = u_open.User_ID
                    LEFT JOIN Users u_close ON s.Closed_By = u_close.User_ID
                    LEFT JOIN (
                        SELECT Cash_Session_ID,
                               COUNT(Invoice_ID) AS Invoice_Count,
                               SUM(CASE WHEN Status <> 'Cancelled' THEN Total_Amount_TTC ELSE 0 END) AS Total_Sales_TTC
                        FROM Sales_Invoices
                        GROUP BY Cash_Session_ID
                    ) inv_agg ON s.Cash_Session_ID = inv_agg.Cash_Session_ID
                    WHERE 1=1
                """
                params = []
                if start_date:
                    query += " AND (DATE(s.Opened_At) >= %s OR DATE(s.Closed_At) >= %s)"
                    params.extend([start_date, start_date])
                if end_date:
                    query += " AND (DATE(s.Opened_At) <= %s OR DATE(s.Closed_At) <= %s)"
                    params.extend([end_date, end_date])
                if terminal_id:
                    query += " AND s.Terminal_ID = %s"
                    params.append(terminal_id)

                query += " ORDER BY s.Opened_At DESC"
                cursor.execute(query, tuple(params))
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Could not fetch cash sessions report: {e}", exc_info=True)
            return []

    # ------------------------------------------------------------------
    # Daily Caisse Cycle: Ouverture / Suivi / Clôture & Transfert à main
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_scalar(cursor, sql: str, params: Tuple = (), default: float = 0.0) -> float:
        try:
            cursor.execute(sql, params)
            row = cursor.fetchone()
            if isinstance(row, dict):
                val = next(iter(row.values()), default)
            elif isinstance(row, (list, tuple)) and row:
                val = row[0]
            else:
                val = default
            return round(float(val or 0.0), 2)
        except Exception as exc:
            logging.debug(f"Daily caisse scalar query skipped ({exc})")
            return float(default)

    def get_daily_caisse_status(
        self,
        target_date: Optional[str] = None,
        terminal_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Returns the live daily Caisse cycle state:
        - status: 'OPEN', 'CLOSED', or 'NOT_OPENED'
        - opening_amount (fond de caisse initial du matin)
        - cash_sales_in + versements_in - decharges_out = current_balance
        - decharges_total & decharges_count
        - hand_transfer_amount (retrait liquide / transfert à main)
        - left_in_caisse (solde laissé en caisse)
        """
        day_str = str(target_date or date.today().strftime("%Y-%m-%d"))[:10]
        result: Dict[str, Any] = {
            "date": day_str,
            "status": "NOT_OPENED",
            "session_id": None,
            "session_no": "",
            "terminal_id": terminal_id,
            "opened_at": None,
            "closed_at": None,
            "opening_amount": 0.0,
            "cash_sales_in": 0.0,
            "versements_in": 0.0,
            "total_in": 0.0,
            "decharges_out": 0.0,
            "decharges_total": 0.0,
            "decharges_count": 0,
            "refunds_out": 0.0,
            "refunds_total": 0.0,
            "current_balance": 0.0,
            "hand_transfer_amount": 0.0,
            "left_in_caisse": 0.0,
            "suggested_opening_amount": 0.0,
            "notes": "",
        }
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                # 1. Check active OPEN session
                if terminal_id:
                    cursor.execute(
                        """
                        SELECT * FROM POS_Cash_Sessions
                        WHERE Status = 'Open' AND Terminal_ID = %s
                        ORDER BY Opened_At DESC, Cash_Session_ID DESC
                        LIMIT 1
                        """,
                        (int(terminal_id),),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT * FROM POS_Cash_Sessions
                        WHERE Status = 'Open'
                        ORDER BY Opened_At DESC, Cash_Session_ID DESC
                        LIMIT 1
                        """
                    )
                session = cursor.fetchone()

                if session:
                    result["status"] = "OPEN"
                else:
                    # 2. Check latest CLOSED session for target_date
                    if terminal_id:
                        cursor.execute(
                            """
                            SELECT * FROM POS_Cash_Sessions
                            WHERE Status = 'Closed'
                              AND Terminal_ID = %s
                              AND (DATE(Opened_At) = %s OR DATE(Closed_At) = %s)
                            ORDER BY Closed_At DESC, Cash_Session_ID DESC
                            LIMIT 1
                            """,
                            (int(terminal_id), day_str, day_str),
                        )
                    else:
                        cursor.execute(
                            """
                            SELECT * FROM POS_Cash_Sessions
                            WHERE Status = 'Closed'
                              AND (DATE(Opened_At) = %s OR DATE(Closed_At) = %s)
                            ORDER BY Closed_At DESC, Cash_Session_ID DESC
                            LIMIT 1
                            """,
                            (day_str, day_str),
                        )
                    session = cursor.fetchone()
                    if session:
                        result["status"] = "CLOSED"

                # 3. Suggested opening amount from last closed session's Closing_Left_In_Caisse
                try:
                    cursor.execute(
                        """
                        SELECT Closing_Left_In_Caisse
                        FROM POS_Cash_Sessions
                        WHERE Status = 'Closed' AND Closing_Left_In_Caisse IS NOT NULL
                        ORDER BY Closed_At DESC, Cash_Session_ID DESC
                        LIMIT 1
                        """
                    )
                    prev_row = cursor.fetchone()
                    if prev_row and prev_row.get("Closing_Left_In_Caisse") is not None:
                        result["suggested_opening_amount"] = round(
                            max(0.0, float(prev_row["Closing_Left_In_Caisse"] or 0.0)), 2
                        )
                except Exception:
                    pass

                # 4. Determine movement window
                win_start = f"{day_str} 00:00:00"
                win_end: Optional[str] = f"{day_str} 23:59:59"
                if session:
                    result["session_id"] = session.get("Cash_Session_ID")
                    result["session_no"] = str(session.get("Session_No") or "")
                    result["terminal_id"] = session.get("Terminal_ID")
                    result["opened_at"] = str(session.get("Opened_At") or "")
                    result["closed_at"] = str(session.get("Closed_At") or "") if session.get("Closed_At") else None
                    result["opening_amount"] = round(float(session.get("Opening_Amount") or 0.0), 2)
                    result["notes"] = str(session.get("Notes") or "")
                    if session.get("Opened_At"):
                        win_start = str(session["Opened_At"])
                    win_end = str(session["Closed_At"]) if result["status"] == "CLOSED" and session.get("Closed_At") else None

                time_cond_inv = "COALESCE(i.Created_At, CONCAT(i.Invoice_Date, ' 00:00:00')) >= %s"
                time_params_inv: List[Any] = [win_start]
                if win_end:
                    time_cond_inv += " AND COALESCE(i.Created_At, CONCAT(i.Invoice_Date, ' 23:59:59')) <= %s"
                    time_params_inv.append(win_end)

                # 5a. Cash sales inflows (include Cancelled invoices so cash physically collected
                # stays counted and REFUND_CAISSE nets to 0 instead of double-subtracting; exclude Draft/DEV/BC)
                inv_cash_sales = self._safe_scalar(
                    cursor,
                    f"""
                    SELECT COALESCE(SUM(i.Amount_Paid_Cash), 0.00) AS total
                    FROM Sales_Invoices i
                    WHERE i.Status != 'Draft'
                      AND i.Invoice_No NOT LIKE 'DEV-%%'
                      AND i.Invoice_No NOT LIKE 'BC-%%'
                      AND COALESCE(i.Amount_Paid_Cash, 0.00) > 0
                      AND COALESCE(i.Bond_Settlement_Type, '') != 'BON_VERSEMENT'
                      AND (COALESCE(i.Amount_Paid_Card, 0.00) > 0 OR LOWER(COALESCE(i.Payment_Method, 'Cash')) NOT IN ('baridimob', 'tpe', 'ccp'))
                      AND {time_cond_inv}
                    """,
                    tuple(time_params_inv),
                )

                time_cond_pos = "COALESCE(p.Created_At, i.Created_At, CONCAT(i.Invoice_Date, ' 00:00:00')) >= %s"
                time_params_pos: List[Any] = [win_start]
                if win_end:
                    time_cond_pos += " AND COALESCE(p.Created_At, i.Created_At, CONCAT(i.Invoice_Date, ' 23:59:59')) <= %s"
                    time_params_pos.append(win_end)

                pos_cash_sales = self._safe_scalar(
                    cursor,
                    f"""
                    SELECT COALESCE(SUM(p.Amount), 0.00) AS total
                    FROM POS_Sale_Payments p
                    JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                    WHERE i.Status != 'Draft'
                      AND i.Invoice_No NOT LIKE 'DEV-%%'
                      AND i.Invoice_No NOT LIKE 'BC-%%'
                      AND COALESCE(i.Amount_Paid_Cash, 0.00) = 0
                      AND COALESCE(i.Amount_Paid_Card, 0.00) = 0
                      AND LOWER(COALESCE(p.Payment_Method, 'Cash')) IN ('cash', 'caisse', 'espèces', 'especes', 'espèce', 'espece')
                      AND p.Amount > 0
                      AND {time_cond_pos}
                    """,
                    tuple(time_params_pos),
                )
                cash_sales_in = round(inv_cash_sales + pos_cash_sales, 2)

                # 5b. Versements cash inflows (BON_VERSEMENT initial cash + Client_Payments cash/versement)
                inv_vrs_cash = self._safe_scalar(
                    cursor,
                    f"""
                    SELECT COALESCE(SUM(i.Amount_Paid_Cash), 0.00) AS total
                    FROM Sales_Invoices i
                    WHERE i.Status != 'Draft'
                      AND i.Invoice_No NOT LIKE 'DEV-%%'
                      AND i.Invoice_No NOT LIKE 'BC-%%'
                      AND COALESCE(i.Amount_Paid_Cash, 0.00) > 0
                      AND i.Bond_Settlement_Type = 'BON_VERSEMENT'
                      AND (COALESCE(i.Amount_Paid_Card, 0.00) > 0 OR LOWER(COALESCE(i.Payment_Method, 'Cash')) NOT IN ('baridimob', 'tpe', 'ccp'))
                      AND {time_cond_inv}
                    """,
                    tuple(time_params_inv),
                )

                time_cond_cp = "COALESCE(cp.Created_At, CONCAT(cp.Payment_Date, ' 00:00:00')) >= %s"
                time_params_cp: List[Any] = [win_start]
                if win_end:
                    time_cond_cp += " AND COALESCE(cp.Created_At, CONCAT(cp.Payment_Date, ' 23:59:59')) <= %s"
                    time_params_cp.append(win_end)

                cp_vrs_cash = self._safe_scalar(
                    cursor,
                    f"""
                    SELECT COALESCE(SUM(cp.Amount), 0.00) AS total
                    FROM Client_Payments cp
                    LEFT JOIN Sales_Invoices i ON cp.Invoice_ID = i.Invoice_ID
                    WHERE (cp.Invoice_ID IS NULL OR (i.Status != 'Draft' AND i.Invoice_No NOT LIKE 'DEV-%%' AND i.Invoice_No NOT LIKE 'BC-%%'))
                      AND cp.Amount > 0
                      AND LOWER(COALESCE(cp.Payment_Method, 'Cash')) IN ('cash', 'caisse', 'espèces', 'especes', 'espèce', 'espece', 'versement', '')
                      AND {time_cond_cp}
                    """,
                    tuple(time_params_cp),
                )
                versements_in = round(inv_vrs_cash + cp_vrs_cash, 2)

                # 5c. Décharges (expenses / outflows)
                time_cond_dch = "d.Decharge_Date >= %s"
                time_params_dch: List[Any] = [win_start]
                if win_end:
                    time_cond_dch += " AND d.Decharge_Date <= %s"
                    time_params_dch.append(win_end)

                decharges_total = 0.0
                decharges_cash_out = 0.0
                decharges_count = 0
                try:
                    cursor.execute(
                        f"""
                        SELECT
                            COUNT(*) AS cnt,
                            COALESCE(SUM(d.Amount), 0.00) AS total_all,
                            COALESCE(SUM(
                                CASE
                                    WHEN LOWER(COALESCE(d.Payment_Method, 'Cash'))
                                         NOT IN ('baridimob', 'tpe', 'ccp', 'transfer', 'card', 'virement', 'banque')
                                    THEN d.Amount
                                    ELSE 0.00
                                END
                            ), 0.00) AS total_cash
                        FROM Decharges d
                        WHERE d.Status = 'ACTIVE' AND {time_cond_dch}
                        """,
                        tuple(time_params_dch),
                    )
                    d_row = cursor.fetchone() or {}
                    decharges_count = int(d_row.get("cnt") or 0)
                    decharges_total = round(float(d_row.get("total_all") or 0.0), 2)
                    decharges_cash_out = round(float(d_row.get("total_cash") or 0.0), 2)
                except Exception as exc:
                    logging.debug(f"Daily caisse decharges query skipped ({exc})")

                # 5d. Cash refunds from Caisse / Dispatch / SAV (Treasury_Movements REFUND)
                time_cond_ref = "COALESCE(tm.Movement_Date, tm.Created_At, CONCAT(%s, ' 00:00:00')) >= %s"
                time_params_ref: List[Any] = [day_str, win_start]
                if win_end:
                    time_cond_ref += " AND COALESCE(tm.Movement_Date, tm.Created_At, CONCAT(%s, ' 23:59:59')) <= %s"
                    time_params_ref.extend([day_str, win_end])

                refunds_cash_out = 0.0
                try:
                    refunds_cash_out = self._safe_scalar(
                        cursor,
                        f"""
                        SELECT COALESCE(SUM(tm.Amount), 0.00) AS total
                        FROM Treasury_Movements tm
                        WHERE COALESCE(tm.Is_Cancelled, 0) = 0
                          AND tm.Direction = 'OUT'
                          AND (tm.Operation_Type = 'REFUND' OR tm.Reason LIKE 'Annulation & Remboursement%%')
                          AND LOWER(COALESCE(tm.Payment_Method, 'Cash')) IN ('cash', 'caisse', 'espèces', 'especes', 'espèce', 'espece', '')
                          AND {time_cond_ref}
                        """,
                        tuple(time_params_ref),
                    )
                except Exception as exc:
                    logging.debug(f"Daily caisse refunds query skipped ({exc})")

                # 5e. All other Cash/Caisse Treasury_Movements (Manual IN/OUT, Transfers IN/OUT, Supplier Payments, etc.)
                treasury_cash_in = 0.0
                treasury_cash_out = 0.0
                try:
                    cursor.execute(
                        f"""
                        SELECT
                            COALESCE(SUM(CASE WHEN tm.Direction = 'IN' THEN tm.Amount ELSE 0.00 END), 0.00) AS total_in,
                            COALESCE(SUM(CASE WHEN tm.Direction = 'OUT' THEN tm.Amount ELSE 0.00 END), 0.00) AS total_out
                        FROM Treasury_Movements tm
                        WHERE COALESCE(tm.Is_Cancelled, 0) = 0
                          AND COALESCE(tm.Operation_Type, '') NOT IN ('DECHARGE', 'REFUND')
                          AND COALESCE(tm.Reason, '') NOT LIKE 'Annulation & Remboursement%%'
                          AND LOWER(COALESCE(tm.Payment_Method, 'Cash')) IN ('cash', 'caisse', 'espèces', 'especes', 'espèce', 'espece', '')
                          AND {time_cond_ref}
                        """,
                        tuple(time_params_ref),
                    )
                    tm_row = cursor.fetchone() or {}
                    treasury_cash_in = round(float(tm_row.get("total_in") or 0.0), 2)
                    treasury_cash_out = round(float(tm_row.get("total_out") or 0.0), 2)
                except Exception as exc:
                    logging.debug(f"Daily caisse treasury movements query skipped ({exc})")

                # 5f. POS_Cash_Movements (POS drawer Cash_In / Cash_Out / Refund)
                pos_drawer_in = 0.0
                pos_drawer_out = 0.0
                try:
                    time_cond_pcm = "COALESCE(m.Created_At, CONCAT(%s, ' 00:00:00')) >= %s"
                    time_params_pcm: List[Any] = [day_str, win_start]
                    if win_end:
                        time_cond_pcm += " AND COALESCE(m.Created_At, CONCAT(%s, ' 23:59:59')) <= %s"
                        time_params_pcm.extend([day_str, win_end])
                    cursor.execute(
                        f"""
                        SELECT
                            COALESCE(SUM(CASE WHEN m.Movement_Type = 'Cash_In' THEN m.Amount ELSE 0.00 END), 0.00) AS total_in,
                            COALESCE(SUM(CASE WHEN m.Movement_Type IN ('Cash_Out', 'Refund') THEN m.Amount ELSE 0.00 END), 0.00) AS total_out
                        FROM POS_Cash_Movements m
                        WHERE m.Amount > 0 AND {time_cond_pcm}
                        """,
                        tuple(time_params_pcm),
                    )
                    pcm_row = cursor.fetchone() or {}
                    pos_drawer_in = round(float(pcm_row.get("total_in") or 0.0), 2)
                    pos_drawer_out = round(float(pcm_row.get("total_out") or 0.0), 2)
                except Exception as exc:
                    logging.debug(f"Daily caisse POS_Cash_Movements query skipped ({exc})")

                total_in = round(cash_sales_in + versements_in + treasury_cash_in + pos_drawer_in, 2)
                current_balance = round(
                    result["opening_amount"]
                    + total_in
                    - decharges_cash_out
                    - refunds_cash_out
                    - treasury_cash_out
                    - pos_drawer_out,
                    2,
                )

                result["cash_sales_in"] = cash_sales_in
                result["versements_in"] = versements_in
                result["treasury_cash_in"] = treasury_cash_in
                result["treasury_cash_out"] = treasury_cash_out
                result["pos_drawer_in"] = pos_drawer_in
                result["pos_drawer_out"] = pos_drawer_out
                result["total_in"] = total_in
                result["decharges_out"] = decharges_cash_out
                result["decharges_total"] = decharges_total
                result["decharges_count"] = decharges_count
                result["refunds_out"] = round(refunds_cash_out, 2)
                result["refunds_total"] = round(refunds_cash_out, 2)
                result["current_balance"] = current_balance

                if result["status"] == "CLOSED" and session:
                    ht = round(float(session.get("Hand_Transfer_Amount") or 0.0), 2)
                    if session.get("Closing_Left_In_Caisse") is not None:
                        left = round(float(session.get("Closing_Left_In_Caisse") or 0.0), 2)
                    else:
                        left = round(current_balance - ht, 2)
                    result["hand_transfer_amount"] = ht
                    result["left_in_caisse"] = left
                else:
                    result["hand_transfer_amount"] = 0.0
                    result["left_in_caisse"] = current_balance

                return result
        except Exception as e:
            logging.error(f"Could not compute daily caisse status: {e}", exc_info=True)
            return result

    def open_daily_caisse(
        self,
        opening_amount: float = 0.0,
        user_id: Optional[int] = None,
        notes: str = "",
        terminal_id: Optional[int] = None,
    ) -> Tuple[bool, Dict[str, Any]]:
        """Opens the morning Caisse session with 0 DA or an initial change float (fond de caisse)."""
        amt = round(float(opening_amount or 0.0), 2)

        if not terminal_id:
            terminals = self.get_terminals()
            if terminals:
                terminal_id = int(terminals[0]["Terminal_ID"])
            else:
                terminal_id = 1

        ok, data = self.open_session(
            terminal_id=int(terminal_id),
            user_id=user_id,
            opening_amount=amt,
            notes=(notes or "").strip() or None,
        )
        return ok, data

    def close_daily_caisse(
        self,
        cash_session_id: int,
        hand_transfer_amount: float = 0.0,
        left_in_caisse: Optional[float] = None,
        user_id: Optional[int] = None,
        notes: str = "",
    ) -> Tuple[bool, Dict[str, Any]]:
        """
        Closes the active Caisse session with:
        - hand_transfer_amount: liquid cash withdrawn / transferred by hand (Transfert à main)
        - left_in_caisse: cash balance left inside the drawer (Solde laissé en caisse)
        """
        ht = round(float(hand_transfer_amount or 0.0), 2)
        if ht < 0:
            return False, {"message": "Le montant retiré ne peut pas être négatif."}

        status_before = self.get_daily_caisse_status()
        available = round(float(status_before.get("current_balance") or 0.0), 2)
        if left_in_caisse is None:
            left = round(available - ht, 2)
        else:
            left = round(float(left_in_caisse or 0.0), 2)

        counted_total = round(ht + left, 2)
        cash_diff = round(counted_total - available, 2)

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                if hasattr(conn, "start_transaction"):
                    conn.start_transaction()
                cursor.execute(
                    """
                    SELECT * FROM POS_Cash_Sessions
                    WHERE Cash_Session_ID = %s AND Status = 'Open'
                    FOR UPDATE
                    """,
                    (int(cash_session_id),),
                )
                session = cursor.fetchone()
                if not session:
                    if hasattr(conn, "rollback"):
                        conn.rollback()
                    return False, {"message": "Aucune session ouverte à clôturer."}

                if not user_id:
                    try:
                        from database.system_logger import active_user_id
                        user_id = active_user_id.get()
                    except Exception:
                        pass
                if not user_id:
                    user_id = session.get("Opened_By")

                cursor.execute(
                    """
                    UPDATE POS_Cash_Sessions
                    SET Status = 'Closed',
                        Closed_By = %s,
                        Closed_At = NOW(),
                        Expected_Cash = %s,
                        Counted_Cash = %s,
                        Cash_Difference = %s,
                        Hand_Transfer_Amount = %s,
                        Closing_Left_In_Caisse = %s,
                        Notes = %s
                    WHERE Cash_Session_ID = %s
                    """,
                    (
                        user_id,
                        available,
                        counted_total,
                        cash_diff,
                        ht,
                        left,
                        (notes or "").strip() or session.get("Notes"),
                        int(cash_session_id),
                    ),
                )
                if hasattr(conn, "commit"):
                    conn.commit()

                opening_amt = round(float(session.get("Opening_Amount") or 0.0), 2)
                return True, {
                    "Cash_Session_ID": int(cash_session_id),
                    "Session_No": session.get("Session_No") or "",
                    "opening_amount": opening_amt,
                    "current_balance": available,
                    "hand_transfer_amount": ht,
                    "left_in_caisse": left,
                    "cash_difference": cash_diff,
                }
        except Exception as e:
            logging.error(f"Could not close daily caisse session: {e}", exc_info=True)
            try:
                if hasattr(conn, "rollback"):
                    conn.rollback()
            except Exception:
                pass
            return False, {"message": str(e)}

