# -*- coding: utf-8 -*-
"""
database/employee_points_manager.py
===================================
Employee Points & Price-Conditional Product Bonus Rules manager.

Auto-creates two small tables (no changes to existing sales/invoice tables):
  - Employee_Points_Settings (seller/cashier conversion rates)
  - Employee_Product_Bonus_Rules (product bonuses awarded ONLY when Unit_Price_TTC >= Min_Price_TTC)

Computes live leaderboards for TODAY / MONTH / YEAR / ALL strictly from real finalized sales,
deducting Return_Bonds and cash Refunds so points stay 100% accurate and audit-safe.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional


class EmployeePointsManager:
    """Backend service for employee sales/cashier points and conditional product bonuses."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.ensure_schema()

    def ensure_schema(self) -> None:
        if not self.db:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS Employee_Points_Settings (
                        Setting_ID INT NOT NULL PRIMARY KEY,
                        Seller_DA_Per_Point DECIMAL(12,2) NOT NULL DEFAULT 1000.00,
                        Cashier_DA_Per_Point DECIMAL(12,2) NOT NULL DEFAULT 2000.00,
                        Seller_Bon_Bonus_Pts DECIMAL(10,2) NOT NULL DEFAULT 0.00,
                        Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                cur.execute(
                    """
                    INSERT IGNORE INTO Employee_Points_Settings (Setting_ID, Seller_DA_Per_Point, Cashier_DA_Per_Point, Seller_Bon_Bonus_Pts)
                    VALUES (1, 1000.00, 2000.00, 0.00)
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS Employee_Product_Bonus_Rules (
                        Rule_ID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        Product_ID INT NOT NULL,
                        Min_Price_TTC DECIMAL(12,2) NOT NULL DEFAULT 0.00,
                        Bonus_Points DECIMAL(10,2) NOT NULL DEFAULT 0.00,
                        Bonus_DA DECIMAL(12,2) NOT NULL DEFAULT 0.00,
                        Start_Date DATE NULL,
                        End_Date DATE NULL,
                        Is_Active TINYINT(1) NOT NULL DEFAULT 1,
                        Notes VARCHAR(255) DEFAULT '',
                        Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                        KEY idx_prod_active (Product_ID, Is_Active)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                conn.commit()
            finally:
                cur.close()

    def get_settings(self) -> Dict[str, float]:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT * FROM Employee_Points_Settings WHERE Setting_ID = 1 LIMIT 1")
                r = cur.fetchone() or {}
                return {
                    "seller_da_per_point": max(1.0, float(r.get("Seller_DA_Per_Point") or 1000.0)),
                    "cashier_da_per_point": max(1.0, float(r.get("Cashier_DA_Per_Point") or 2000.0)),
                    "seller_bon_bonus_pts": max(0.0, float(r.get("Seller_Bon_Bonus_Pts") or 0.0)),
                }
            finally:
                cur.close()

    def update_settings(
        self,
        seller_da_per_point: float,
        cashier_da_per_point: float,
        seller_bon_bonus_pts: float = 0.0,
    ) -> None:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    UPDATE Employee_Points_Settings
                    SET Seller_DA_Per_Point = %s,
                        Cashier_DA_Per_Point = %s,
                        Seller_Bon_Bonus_Pts = %s
                    WHERE Setting_ID = 1
                    """,
                    (
                        max(1.0, float(seller_da_per_point)),
                        max(1.0, float(cashier_da_per_point)),
                        max(0.0, float(seller_bon_bonus_pts)),
                    ),
                )
                conn.commit()
            finally:
                cur.close()

    def list_products_for_rules(self) -> List[Dict[str, Any]]:
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT Product_ID, Product_Name FROM products_master ORDER BY Product_Name ASC")
                return cur.fetchall() or []
            finally:
                cur.close()

    def list_bonus_rules(self) -> List[Dict[str, Any]]:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT r.*, COALESCE(p.Product_Name, CONCAT('Produit #', r.Product_ID)) AS Product_Name
                    FROM Employee_Product_Bonus_Rules r
                    LEFT JOIN products_master p ON p.Product_ID = r.Product_ID
                    ORDER BY r.Is_Active DESC, r.Rule_ID DESC
                    """
                )
                return cur.fetchall() or []
            finally:
                cur.close()

    def add_bonus_rule(
        self,
        product_id: int,
        min_price_ttc: float,
        bonus_points: float,
        bonus_da: float = 0.0,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        notes: str = "",
    ) -> int:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    INSERT INTO Employee_Product_Bonus_Rules
                        (Product_ID, Min_Price_TTC, Bonus_Points, Bonus_DA, Start_Date, End_Date, Is_Active, Notes)
                    VALUES (%s, %s, %s, %s, %s, %s, 1, %s)
                    """,
                    (
                        int(product_id),
                        max(0.0, float(min_price_ttc)),
                        max(0.0, float(bonus_points)),
                        max(0.0, float(bonus_da)),
                        start_date or None,
                        end_date or None,
                        str(notes or "")[:255],
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)
            finally:
                cur.close()

    def toggle_bonus_rule(self, rule_id: int, is_active: bool) -> None:
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "UPDATE Employee_Product_Bonus_Rules SET Is_Active = %s WHERE Rule_ID = %s",
                    (1 if is_active else 0, int(rule_id)),
                )
                conn.commit()
            finally:
                cur.close()

    def delete_bonus_rule(self, rule_id: int) -> None:
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("DELETE FROM Employee_Product_Bonus_Rules WHERE Rule_ID = %s", (int(rule_id),))
                conn.commit()
            finally:
                cur.close()

    @staticmethod
    def _period_clause(period: str, col: str) -> tuple[str, list]:
        p = str(period or "MONTH").upper()
        today = date.today()
        if p == "TODAY":
            return f"DATE({col}) = %s", [today.isoformat()]
        if p == "MONTH":
            return f"YEAR({col}) = %s AND MONTH({col}) = %s", [today.year, today.month]
        if p == "YEAR":
            return f"YEAR({col}) = %s", [today.year]
        return "1=1", []

    def compute_leaderboard(self, period: str = "MONTH") -> Dict[str, Any]:
        """Compute live employee leaderboard for TODAY / MONTH / YEAR / ALL."""
        self.ensure_schema()
        settings = self.get_settings()
        s_rate = settings["seller_da_per_point"]
        c_rate = settings["cashier_da_per_point"]
        bon_bonus = settings["seller_bon_bonus_pts"]

        ord_cond, ord_params = self._period_clause(period, "si.Invoice_Date")
        pay_cond, pay_params = self._period_clause(period, "cp.Payment_Date")
        ref_cond, ref_params = self._period_clause(period, "cm.Created_At")

        users_map: Dict[int, Dict[str, Any]] = {}
        rules_by_pid: Dict[int, List[Dict[str, Any]]] = {}

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT User_ID, Full_Name, Username, Role FROM Users ORDER BY User_ID ASC")
                for u in (cur.fetchall() or []):
                    uid = int(u["User_ID"])
                    users_map[uid] = {
                        "user_id": uid,
                        "name": str(u.get("Full_Name") or u.get("Username") or f"User #{uid}"),
                        "role": str(u.get("Role") or ""),
                        "orders_count": 0,
                        "gross_sales_da": 0.0,
                        "returns_da": 0.0,
                        "net_sales_da": 0.0,
                        "sales_pts": 0.0,
                        "bonus_pts": 0.0,
                        "bonus_da": 0.0,
                        "collected_da": 0.0,
                        "cash_refunds_da": 0.0,
                        "net_collected_da": 0.0,
                        "cashier_pts": 0.0,
                        "total_pts": 0.0,
                    }

                # Active bonus rules grouped by Product_ID
                cur.execute("SELECT * FROM Employee_Product_Bonus_Rules WHERE Is_Active = 1")
                for r in (cur.fetchall() or []):
                    rules_by_pid.setdefault(int(r["Product_ID"]), []).append(r)

                # 1. Finalized Seller Sales (deducting Return_Bonds per invoice)
                cur.execute(
                    f"""
                    SELECT si.Invoice_ID, si.Order_ID, si.Invoice_Date,
                           si.Total_Amount_TTC, si.Created_By,
                           COALESCE(si.Amount_Paid_Cash,0)+COALESCE(si.Amount_Paid_Card,0)+COALESCE(si.Amount_Paid_Wallet,0) AS inv_paid,
                           o.Order_Desk_User_ID,
                           COALESCE((SELECT SUM(rb.Total_Return_Value) FROM Return_Bonds rb WHERE rb.Original_Invoice_ID = si.Invoice_ID), 0) AS ret_tot
                    FROM Sales_Invoices si
                    LEFT JOIN Sales_Orders_Theoretical o ON o.Order_ID = si.Order_ID
                    WHERE si.Status != 'Cancelled'
                      AND (o.Status IS NULL OR o.Status != 'CANCELLED')
                      AND {ord_cond}
                    """,
                    tuple(ord_params),
                )
                invoices = cur.fetchall() or []
                inv_by_oid: Dict[int, Dict[str, Any]] = {}
                for inv in invoices:
                    seller_uid = int(inv.get("Order_Desk_User_ID") or inv.get("Created_By") or 0)
                    cashier_uid = int(inv.get("Created_By") or 0)
                    tot_ttc = float(inv.get("Total_Amount_TTC") or 0.0)
                    ret_tot = float(inv.get("ret_tot") or 0.0)
                    net_sale = max(0.0, tot_ttc - ret_tot)
                    inv_paid = float(inv.get("inv_paid") or 0.0)

                    if seller_uid in users_map:
                        u = users_map[seller_uid]
                        u["orders_count"] += 1
                        u["gross_sales_da"] += tot_ttc
                        u["returns_da"] += ret_tot
                        u["net_sales_da"] += net_sale
                    if cashier_uid in users_map:
                        users_map[cashier_uid]["collected_da"] += inv_paid
                    if inv.get("Order_ID"):
                        inv_by_oid[int(inv["Order_ID"])] = {
                            "seller_uid": seller_uid,
                            "inv_date": inv.get("Invoice_Date"),
                            "fully_returned": (tot_ttc > 0.0 and ret_tot >= tot_ttc - 0.01),
                        }

                # 2. Price-conditional product bonus rules (skip fully returned invoices)
                if inv_by_oid and rules_by_pid:
                    oids = list(inv_by_oid.keys())
                    ph = ",".join(["%s"] * len(oids))
                    cur.execute(
                        f"""
                        SELECT Order_ID, Product_ID, Quantity_Ordered, Unit_Price_TTC
                        FROM sales_order_lines_theoretical
                        WHERE Order_ID IN ({ph})
                        """,
                        tuple(oids),
                    )
                    for ln in (cur.fetchall() or []):
                        oid = int(ln["Order_ID"])
                        meta = inv_by_oid.get(oid)
                        if not meta or meta["fully_returned"]:
                            continue
                        seller_uid = meta["seller_uid"]
                        if seller_uid not in users_map:
                            continue
                        pid = int(ln["Product_ID"])
                        rules = rules_by_pid.get(pid)
                        if not rules:
                            continue
                        up = float(ln.get("Unit_Price_TTC") or 0.0)
                        qty = max(1, int(ln.get("Quantity_Ordered") or 1))
                        inv_dt = meta["inv_date"]
                        inv_d = inv_dt.date() if isinstance(inv_dt, datetime) else inv_dt
                        for rule in rules:
                            sd = rule.get("Start_Date")
                            ed = rule.get("End_Date")
                            if sd and inv_d and inv_d < sd:
                                continue
                            if ed and inv_d and inv_d > ed:
                                continue
                            if up >= float(rule.get("Min_Price_TTC") or 0.0) - 0.01:
                                users_map[seller_uid]["bonus_pts"] += qty * float(rule.get("Bonus_Points") or 0.0)
                                users_map[seller_uid]["bonus_da"] += qty * float(rule.get("Bonus_DA") or 0.0)

                # 3. Additional versement / credit payments collected by cashiers
                cur.execute(
                    f"""
                    SELECT cp.Created_By, COALESCE(SUM(cp.Amount), 0) AS amt
                    FROM client_payments cp
                    WHERE {pay_cond}
                    GROUP BY cp.Created_By
                    """,
                    tuple(pay_params),
                )
                for row in (cur.fetchall() or []):
                    cuid = int(row.get("Created_By") or 0)
                    if cuid in users_map:
                        users_map[cuid]["collected_da"] += float(row.get("amt") or 0.0)

                # 4. Deduct direct cash refunds processed by cashier
                try:
                    cur.execute(
                        f"""
                        SELECT cm.Created_By, COALESCE(SUM(cm.Amount), 0) AS amt
                        FROM pos_cash_movements cm
                        WHERE cm.Movement_Type = 'Refund' AND {ref_cond}
                        GROUP BY cm.Created_By
                        """,
                        tuple(ref_params),
                    )
                    for row in (cur.fetchall() or []):
                        cuid = int(row.get("Created_By") or 0)
                        if cuid in users_map:
                            users_map[cuid]["cash_refunds_da"] += float(row.get("amt") or 0.0)
                except Exception:
                    pass
            finally:
                cur.close()

        rows: List[Dict[str, Any]] = []
        for u in users_map.values():
            u["sales_pts"] = round((u["net_sales_da"] / s_rate) + (u["orders_count"] * bon_bonus), 1)
            u["net_collected_da"] = max(0.0, u["collected_da"] - u["cash_refunds_da"])
            u["cashier_pts"] = round(u["net_collected_da"] / c_rate, 1)
            u["bonus_pts"] = round(u["bonus_pts"], 1)
            u["bonus_da"] = round(u["bonus_da"], 2)
            u["total_pts"] = round(u["sales_pts"] + u["bonus_pts"] + u["cashier_pts"], 1)
            rows.append(u)

        rows.sort(key=lambda x: (-x["total_pts"], -x["net_sales_da"], x["user_id"]))
        return {"settings": settings, "period": period, "rows": rows}
