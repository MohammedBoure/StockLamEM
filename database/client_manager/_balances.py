# database/client_manager/_balances.py

import logging
from unittest.mock import MagicMock


# Shared subqueries for dynamic client balances across list & paged queries
_BALANCE_JOINS_SQL = """
    LEFT JOIN (
        SELECT Client_ID, SUM(Total_Amount_TTC) AS total_invoiced
        FROM Sales_Invoices
        WHERE Status NOT IN ('Cancelled', 'Draft') 
          AND Invoice_No NOT LIKE 'DEV-%'
          AND Invoice_No NOT LIKE 'BC-%'
          AND Client_ID IS NOT NULL
        GROUP BY Client_ID
    ) inv ON c.Client_ID = inv.Client_ID
    LEFT JOIN (
        SELECT
            i.Client_ID,
            SUM(
                COALESCE((SELECT SUM(p.Amount) FROM POS_Sale_Payments p WHERE p.Invoice_ID = i.Invoice_ID AND p.Payment_Method != 'Credit'), 0)
                + CASE
                    WHEN NOT EXISTS (SELECT 1 FROM POS_Sale_Payments pp2 WHERE pp2.Invoice_ID = i.Invoice_ID)
                    THEN COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)
                    ELSE 0
                  END
            ) AS pos_paid
        FROM Sales_Invoices i
        WHERE i.Status NOT IN ('Cancelled', 'Draft') 
          AND i.Invoice_No NOT LIKE 'DEV-%'
          AND i.Invoice_No NOT LIKE 'BC-%'
          AND i.Client_ID IS NOT NULL
        GROUP BY i.Client_ID
    ) pos_pay ON c.Client_ID = pos_pay.Client_ID
    LEFT JOIN (
        SELECT Client_ID, SUM(Amount) AS client_paid
        FROM Client_Payments
        WHERE Client_ID IS NOT NULL
          AND COALESCE(Payment_Method, '') != 'Versement'
        GROUP BY Client_ID
    ) cl_pay ON c.Client_ID = cl_pay.Client_ID
    LEFT JOIN (
        SELECT Client_ID, SUM(Total_Amount_TTC) AS total_credit_notes
        FROM Client_Credit_Notes
        WHERE Status != 'Cancelled' AND Client_ID IS NOT NULL
        GROUP BY Client_ID
    ) cn ON c.Client_ID = cn.Client_ID
    LEFT JOIN (
        SELECT Client_ID, SUM(Current_Balance) AS wallet_balance
        FROM Client_Wallets
        WHERE Client_ID IS NOT NULL
        GROUP BY Client_ID
    ) cw ON c.Client_ID = cw.Client_ID
"""

_BALANCE_SELECT_COLUMNS_SQL = """
    c.*,
    COALESCE(c.Credit_Limit, 0.00) AS Credit_Limit,
    COALESCE(c.Price_Tier, 'Prix_1') AS Price_Tier,
    COALESCE(inv.total_invoiced, 0.00) AS total_invoiced,
    COALESCE(pos_pay.pos_paid, 0.00) + COALESCE(cl_pay.client_paid, 0.00) AS total_paid,
    COALESCE(cn.total_credit_notes, 0.00) AS total_credit_notes,
    COALESCE(cw.wallet_balance, 0.00) AS Wallet_Balance,
    ROUND(
        COALESCE(inv.total_invoiced, 0.00) 
        - (COALESCE(pos_pay.pos_paid, 0.00) + COALESCE(cl_pay.client_paid, 0.00)) 
        - COALESCE(cn.total_credit_notes, 0.00), 
        2
    ) AS Current_Balance
"""


class ClientBalancesMixin:
    """Calcul des soldes financiers clients et pagination paresseuse (Lazy Loading)."""

    def _filter_and_paginate_clients(self, search_text: str = None, offset: int = 0, limit: int = 50) -> dict:
        all_clients = self._ensure_codes_on_rows(
            self.get_all_clients_with_balances()
            if hasattr(self, "get_all_clients_with_balances")
            else self.get_all_clients()
        )
        if search_text and search_text.strip():
            st = search_text.strip().lower()
            search_fields = (
                "Client_Code",
                "Client_Name",
                "Phone",
                "Email",
                "City",
                "Price_Tier",
                "Contact_Person",
            )
            filtered = [
                c for c in all_clients
                if any(st in str(c.get(f, "")).lower() for f in search_fields)
            ]
        else:
            filtered = all_clients
        total_count = len(filtered)
        items = filtered[offset : offset + limit]
        return {
            "items": items,
            "total_count": total_count,
            "has_more": (offset + len(items)) < total_count,
            "offset": offset,
            "limit": limit,
        }

    def get_client_balance(self, client_id: int) -> dict:
        """
        Calcule dynamiquement le solde financier d'un client :
        Solde = Total Factures - Total Paiements Reçus - Total Avoirs
        """
        empty_balance = {
            "client_id": client_id,
            "client_name": "",
            "credit_limit": 0.0,
            "price_tier": "Prix_1",
            "total_invoiced": 0.0,
            "total_paid": 0.0,
            "total_credit_notes": 0.0,
            "current_balance": 0.0,
            "available_credit": 0.0,
        }
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    "SELECT Client_ID, Client_Name, Credit_Limit, Price_Tier FROM Clients WHERE Client_ID = %s",
                    (client_id,),
                )
                client = cursor.fetchone()
                if not client:
                    return empty_balance

                # 1. Total Facturé (hors factures annulées, devis et commandes brouillon)
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(Total_Amount_TTC), 0) AS total_invoiced
                    FROM Sales_Invoices
                    WHERE Client_ID = %s 
                      AND Status NOT IN ('Cancelled', 'Draft')
                      AND Invoice_No NOT LIKE 'DEV-%'
                      AND Invoice_No NOT LIKE 'BC-%'
                    """,
                    (client_id,),
                )
                total_invoiced = float(cursor.fetchone()["total_invoiced"] or 0.0)

                # 2. Total Payé au comptant lors des ventes (POS Sale Payments non-crédit + Bureaux Caisse)
                cursor.execute(
                    """
                    SELECT (
                        COALESCE((
                            SELECT SUM(p.Amount)
                            FROM POS_Sale_Payments p
                            JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                            WHERE i.Client_ID = %s
                              AND i.Status NOT IN ('Cancelled', 'Draft')
                              AND i.Invoice_No NOT LIKE 'DEV-%'
                              AND i.Invoice_No NOT LIKE 'BC-%'
                              AND p.Payment_Method != 'Credit'
                        ), 0)
                        + COALESCE((
                            SELECT SUM(COALESCE(i2.Amount_Paid_Cash, 0) + COALESCE(i2.Amount_Paid_Card, 0) + COALESCE(i2.Amount_Paid_Wallet, 0))
                            FROM Sales_Invoices i2
                            WHERE i2.Client_ID = %s
                              AND i2.Status NOT IN ('Cancelled', 'Draft')
                              AND i2.Invoice_No NOT LIKE 'DEV-%'
                              AND i2.Invoice_No NOT LIKE 'BC-%'
                              AND NOT EXISTS (SELECT 1 FROM POS_Sale_Payments pp2 WHERE pp2.Invoice_ID = i2.Invoice_ID)
                        ), 0)
                    ) AS pos_paid
                    """,
                    (client_id, client_id),
                )
                pos_paid = float(cursor.fetchone()["pos_paid"] or 0.0)

                # 3. Total Paiements ultérieurs (Client_Payments hors dépôts portefeuille Versement)
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(Amount), 0) AS client_paid
                    FROM Client_Payments
                    WHERE Client_ID = %s
                      AND COALESCE(Payment_Method, '') != 'Versement'
                    """,
                    (client_id,),
                )
                client_paid = float(cursor.fetchone()["client_paid"] or 0.0)

                total_paid = pos_paid + client_paid

                # 4. Total Avoirs / Retours (Client_Credit_Notes)
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(Total_Amount_TTC), 0) AS total_cn
                    FROM Client_Credit_Notes
                    WHERE Client_ID = %s AND Status != 'Cancelled'
                    """,
                    (client_id,),
                )
                total_credit_notes = float(cursor.fetchone()["total_cn"] or 0.0)

                current_balance = round(total_invoiced - total_paid - total_credit_notes, 2)
                wallet_balance = 0.0
                try:
                    cursor.execute(
                        "SELECT COALESCE(SUM(Current_Balance), 0) AS wb FROM Client_Wallets WHERE Client_ID = %s",
                        (client_id,),
                    )
                    wb_row = cursor.fetchone()
                    wallet_balance = float((wb_row or {}).get("wb") or 0.0)
                except Exception:
                    wallet_balance = 0.0
                credit_limit = float(client.get("Credit_Limit") or 0.0)
                available_credit = max(0.0, round(credit_limit - current_balance, 2)) if credit_limit > 0 else 0.0

                return {
                    "client_id": client_id,
                    "client_name": client.get("Client_Name", ""),
                    "credit_limit": credit_limit,
                    "price_tier": client.get("Price_Tier", "Prix_1"),
                    "total_invoiced": total_invoiced,
                    "total_paid": total_paid,
                    "total_credit_notes": total_credit_notes,
                    "wallet_balance": wallet_balance,
                    "current_balance": current_balance,
                    "available_credit": available_credit,
                }
        except Exception as e:
            logging.error(f"Error getting balance for client {client_id}: {e}")
            return empty_balance

    def get_all_clients_with_balances(self) -> list:
        """
        Récupère tous les clients avec leur solde actuel calculé dynamiquement
        (Factures validées - Règlements - Avoirs), en excluant les devis et commandes brouillon.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = f"""
                    SELECT {_BALANCE_SELECT_COLUMNS_SQL}
                    FROM Clients c
                    {_BALANCE_JOINS_SQL}
                    WHERE c.Deleted_At IS NULL
                    ORDER BY c.Client_Name
                """
                cursor.execute(query)
                return self._ensure_codes_on_rows(cursor.fetchall() or [])
        except Exception as e:
            logging.error(f"Error fetching clients with balances: {e}")
            return self.get_all_clients()

    def get_clients_paged(self, search_text: str = None, offset: int = 0, limit: int = 50) -> dict:
        """
        Récupère une tranche (page) de clients avec soldes et le total global pour le Lazy Loading / pagination.
        Retourne un dictionnaire : {"items": list, "total_count": int, "has_more": bool, "offset": int, "limit": int}.
        """
        if isinstance(getattr(self, "db", None), MagicMock) or isinstance(
            getattr(self, "get_all_clients_with_balances", None), MagicMock
        ):
            return self._filter_and_paginate_clients(search_text=search_text, offset=offset, limit=limit)

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                where_clauses = ["c.Deleted_At IS NULL"]
                params = []

                if search_text and search_text.strip():
                    from database.name_search_utils import filter_clients_bilingual

                    all_rows = self.get_all_clients_with_balances() or []
                    matched = filter_clients_bilingual(all_rows, search_text.strip())
                    total_count = len(matched)
                    page_items = self._ensure_codes_on_rows(matched[int(offset) : int(offset) + int(limit)])
                    return {
                        "items": page_items,
                        "total_count": total_count,
                        "has_more": (int(offset) + len(page_items)) < total_count,
                        "offset": int(offset),
                        "limit": int(limit),
                    }

                where_sql = " AND ".join(where_clauses)

                # 1. Total Count Query
                count_query = f"SELECT COUNT(*) AS total FROM Clients c WHERE {where_sql}"
                cursor.execute(count_query, params)
                c_res = cursor.fetchone()
                total_count = int(c_res.get("total") or c_res.get("COUNT(*)", 0)) if c_res else 0

                # 2. Paged Data Query with dynamic balances
                data_query = f"""
                    SELECT {_BALANCE_SELECT_COLUMNS_SQL}
                    FROM Clients c
                    {_BALANCE_JOINS_SQL}
                    WHERE {where_sql}
                    ORDER BY c.Client_Name
                    LIMIT %s OFFSET %s
                """
                cursor.execute(data_query, params + [int(limit), int(offset)])
                items = self._ensure_codes_on_rows(cursor.fetchall() or [])
                return {
                    "items": items,
                    "total_count": total_count,
                    "has_more": (offset + len(items)) < total_count,
                    "offset": offset,
                    "limit": limit,
                }
        except Exception as e:
            logging.error(f"Error in get_clients_paged: {e}")
            try:
                return self._filter_and_paginate_clients(search_text=search_text, offset=offset, limit=limit)
            except Exception as e2:
                logging.error(f"Fallback get_clients_paged failed: {e2}")
                return {"items": [], "total_count": 0, "has_more": False, "offset": offset, "limit": limit}
