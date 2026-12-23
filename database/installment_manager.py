# -*- coding: utf-8 -*-
"""
database/installment_manager.py
===============================
Algerian Facilité / Installment Sales Engine (CCP Commercial / Business Cashless).

Self-initializing MySQL tables:
- Facilite_Dossiers: Client, CNI, CCP account, Guarantor, Product, Fixed Terms
- Facilite_Installments: Auto-generated monthly schedule (Échéancier), partial/full
  payments, CCP reference numbers, and real-time overdue detection.
"""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def _add_months(base_date: date, months: int, due_day: int) -> date:
    """Add `months` to `base_date` and clamp day safely (e.g. Feb 28/29)."""
    year = base_date.year + (base_date.month - 1 + months) // 12
    month = (base_date.month - 1 + months) % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(max(1, int(due_day)), last_day))


def calculate_installment_plan(
    cash_price: float,
    markup_pct: float,
    apport: float,
    months_count: int,
    monthly_income: float = 0.0,
) -> Dict[str, Any]:
    """Deterministic, fixed-price Sharia & Algerian Civil Law compliant calculation."""
    cash = max(0.0, float(cash_price or 0.0))
    pct = max(0.0, float(markup_pct or 0.0))
    total_facilite = float(
        (Decimal(str(cash)) * (Decimal("1") + Decimal(str(pct)) / Decimal("100"))).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
    app = max(0.0, min(float(apport or 0.0), total_facilite))
    remaining = max(0.0, total_facilite - app)
    n = max(1, int(months_count or 1))
    monthly = float(
        (Decimal(str(remaining)) / Decimal(str(n))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    apport_pct = round((app / total_facilite * 100.0), 1) if total_facilite > 0 else 0.0
    income = max(0.0, float(monthly_income or 0.0))
    debt_ratio_pct = round((monthly / income * 100.0), 1) if income > 0 else 0.0

    if income <= 0:
        risk_level = "UNKNOWN"
    elif debt_ratio_pct <= 30.0:
        risk_level = "SAFE"
    elif debt_ratio_pct <= 40.0:
        risk_level = "WARN"
    else:
        risk_level = "DANGER"

    return {
        "cash_price": cash,
        "markup_pct": pct,
        "markup_amount": round(total_facilite - cash, 2),
        "total_facilite": total_facilite,
        "apport": app,
        "apport_pct": apport_pct,
        "remaining": remaining,
        "months_count": n,
        "monthly_installment": monthly,
        "debt_ratio_pct": debt_ratio_pct,
        "risk_level": risk_level,
    }


class InstallmentManager:
    """Manages CCP Commercial installment dossiers, schedules, payments, and overdue detection."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self._schema_ready = False
        try:
            self.ensure_schema()
        except Exception as exc:
            logger.warning("InstallmentManager schema init deferred: %s", exc)

    def ensure_schema(self) -> None:
        if self._schema_ready or self.db is None:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS Facilite_Dossiers (
                        Dossier_ID INT AUTO_INCREMENT PRIMARY KEY,
                        Dossier_Number VARCHAR(40) NOT NULL UNIQUE,
                        Client_ID INT NULL,
                        Client_Name VARCHAR(180) NOT NULL,
                        Client_Phone VARCHAR(60) DEFAULT '',
                        Client_CNI VARCHAR(80) DEFAULT '',
                        Client_Address VARCHAR(255) DEFAULT '',
                        CCP_Account VARCHAR(60) DEFAULT '',
                        CCP_Key VARCHAR(16) DEFAULT '',
                        Employer VARCHAR(180) DEFAULT '',
                        Monthly_Income DECIMAL(14,2) DEFAULT 0.00,
                        Guarantor_Name VARCHAR(180) DEFAULT '',
                        Guarantor_Phone VARCHAR(60) DEFAULT '',
                        Guarantor_CNI VARCHAR(80) DEFAULT '',
                        Product_ID INT NULL,
                        Product_Name VARCHAR(255) NOT NULL,
                        Serial_Number VARCHAR(120) DEFAULT '',
                        Quantity INT DEFAULT 1,
                        Cash_Price_TTC DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                        Markup_Pct DECIMAL(6,2) NOT NULL DEFAULT 0.00,
                        Total_Facilite_TTC DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                        Apport_Amount DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                        Remaining_Principal DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                        Months_Count INT NOT NULL DEFAULT 6,
                        Monthly_Installment DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                        Due_Day INT NOT NULL DEFAULT 25,
                        Start_Date DATE NOT NULL,
                        Payment_Mode VARCHAR(40) NOT NULL DEFAULT 'CCP_PRELEVEMENT',
                        Status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
                        Notes TEXT,
                        Created_By INT DEFAULT 1,
                        Created_At DATETIME DEFAULT CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS Facilite_Installments (
                        Installment_ID INT AUTO_INCREMENT PRIMARY KEY,
                        Dossier_ID INT NOT NULL,
                        Installment_No INT NOT NULL,
                        Due_Date DATE NOT NULL,
                        Amount_Due DECIMAL(14,2) NOT NULL,
                        Amount_Paid DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                        Paid_Date DATETIME NULL,
                        Payment_Method VARCHAR(40) DEFAULT '',
                        CCP_Ref VARCHAR(100) DEFAULT '',
                        Status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
                        Notes VARCHAR(255) DEFAULT '',
                        INDEX idx_fac_inst_dossier (Dossier_ID),
                        INDEX idx_fac_inst_due (Due_Date, Status)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                    """
                )
                conn.commit()
                self._schema_ready = True
            finally:
                cur.close()

    def _next_dossier_number(self, cur: Any) -> str:
        yr = date.today().strftime("%y")
        cur.execute("SELECT COUNT(*) FROM Facilite_Dossiers")
        cnt = int((cur.fetchone() or [0])[0] or 0) + 1
        while True:
            cand = f"FAC-{yr}-{cnt:04d}"
            cur.execute("SELECT 1 FROM Facilite_Dossiers WHERE Dossier_Number = %s", (cand,))
            if not cur.fetchone():
                return cand
            cnt += 1

    def check_client_overdue(self, client_id: Optional[int], client_phone: str = "") -> Dict[str, Any]:
        """Et-Taj El-Akhdar style guard: warn/block opening a new file if client has overdue installments."""
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                if client_id:
                    cur.execute(
                        """
                        SELECT d.Dossier_Number, COUNT(i.Installment_ID) AS overdue_cnt,
                               COALESCE(SUM(i.Amount_Due - i.Amount_Paid), 0) AS overdue_amt
                        FROM Facilite_Dossiers d
                        JOIN Facilite_Installments i ON i.Dossier_ID = d.Dossier_ID
                        WHERE d.Client_ID = %s
                          AND d.Status != 'CANCELLED'
                          AND i.Status != 'PAID'
                          AND i.Due_Date < CURDATE()
                        GROUP BY d.Dossier_Number
                        """,
                        (int(client_id),),
                    )
                elif client_phone:
                    cur.execute(
                        """
                        SELECT d.Dossier_Number, COUNT(i.Installment_ID) AS overdue_cnt,
                               COALESCE(SUM(i.Amount_Due - i.Amount_Paid), 0) AS overdue_amt
                        FROM Facilite_Dossiers d
                        JOIN Facilite_Installments i ON i.Dossier_ID = d.Dossier_ID
                        WHERE d.Client_Phone = %s
                          AND d.Status != 'CANCELLED'
                          AND i.Status != 'PAID'
                          AND i.Due_Date < CURDATE()
                        GROUP BY d.Dossier_Number
                        """,
                        (str(client_phone).strip(),),
                    )
                else:
                    return {"has_overdue": False, "count": 0, "amount": 0.0, "dossiers": []}
                rows = cur.fetchall() or []
                return {
                    "has_overdue": len(rows) > 0,
                    "count": sum(int(r.get("overdue_cnt") or 0) for r in rows),
                    "amount": float(sum(float(r.get("overdue_amt") or 0.0) for r in rows)),
                    "dossiers": [str(r.get("Dossier_Number") or "") for r in rows],
                }
            finally:
                cur.close()

    def create_dossier(self, data: Dict[str, Any], user_id: int = 1) -> Dict[str, Any]:
        """Create an installment dossier + auto-generate its full monthly Échéancier."""
        self.ensure_schema()
        plan = calculate_installment_plan(
            cash_price=float(data.get("cash_price") or 0.0),
            markup_pct=float(data.get("markup_pct") or 0.0),
            apport=float(data.get("apport") or 0.0),
            months_count=int(data.get("months_count") or 6),
            monthly_income=float(data.get("monthly_income") or 0.0),
        )
        start_dt_raw = data.get("start_date") or date.today()
        if isinstance(start_dt_raw, str):
            start_dt = date.fromisoformat(start_dt_raw[:10])
        else:
            start_dt = start_dt_raw
        due_day = max(1, min(28, int(data.get("due_day") or 25)))
        n = int(plan["months_count"])
        remaining = Decimal(str(plan["remaining"]))
        base_monthly = (remaining / Decimal(str(n))).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                d_num = self._next_dossier_number(cur)
                cur.execute(
                    """
                    INSERT INTO Facilite_Dossiers (
                        Dossier_Number, Client_ID, Client_Name, Client_Phone, Client_CNI, Client_Address,
                        CCP_Account, CCP_Key, Employer, Monthly_Income,
                        Guarantor_Name, Guarantor_Phone, Guarantor_CNI,
                        Product_ID, Product_Name, Serial_Number, Quantity,
                        Cash_Price_TTC, Markup_Pct, Total_Facilite_TTC, Apport_Amount, Remaining_Principal,
                        Months_Count, Monthly_Installment, Due_Day, Start_Date, Payment_Mode,
                        Status, Notes, Created_By
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s
                    )
                    """,
                    (
                        d_num,
                        data.get("client_id") or None,
                        str(data.get("client_name") or "").strip(),
                        str(data.get("client_phone") or "").strip(),
                        str(data.get("client_cni") or "").strip(),
                        str(data.get("client_address") or "").strip(),
                        str(data.get("ccp_account") or "").strip(),
                        str(data.get("ccp_key") or "").strip(),
                        str(data.get("employer") or "").strip(),
                        float(data.get("monthly_income") or 0.0),
                        str(data.get("guarantor_name") or "").strip(),
                        str(data.get("guarantor_phone") or "").strip(),
                        str(data.get("guarantor_cni") or "").strip(),
                        data.get("product_id") or None,
                        str(data.get("product_name") or "").strip(),
                        str(data.get("serial_number") or "").strip(),
                        max(1, int(data.get("quantity") or 1)),
                        plan["cash_price"],
                        plan["markup_pct"],
                        plan["total_facilite"],
                        plan["apport"],
                        plan["remaining"],
                        n,
                        float(base_monthly),
                        due_day,
                        start_dt.isoformat(),
                        str(data.get("payment_mode") or "CCP_PRELEVEMENT"),
                        "ACTIVE" if plan["remaining"] > 0 else "PAID_OFF",
                        str(data.get("notes") or "").strip(),
                        int(user_id or 1),
                    ),
                )
                dossier_id = int(cur.lastrowid)

                # Generate exact monthly installments; last installment absorbs rounding diff
                allocated = Decimal("0")
                for idx in range(1, n + 1):
                    d_due = _add_months(start_dt, idx, due_day)
                    if idx < n:
                        amt = base_monthly
                        allocated += amt
                    else:
                        amt = max(Decimal("0"), remaining - allocated)
                    cur.execute(
                        """
                        INSERT INTO Facilite_Installments
                            (Dossier_ID, Installment_No, Due_Date, Amount_Due, Amount_Paid, Status)
                        VALUES (%s, %s, %s, %s, 0.00, 'PENDING')
                        """,
                        (dossier_id, idx, d_due.isoformat(), float(amt)),
                    )
                conn.commit()
                return {"dossier_id": dossier_id, "dossier_number": d_num, "plan": plan}
            finally:
                cur.close()

    def get_dossiers(self) -> List[Dict[str, Any]]:
        """Return all dossiers enriched with real-time paid/remaining/overdue counts."""
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT d.*,
                           COALESCE(SUM(i.Amount_Paid), 0) AS Paid_Installments,
                           COALESCE(SUM(CASE WHEN i.Status != 'PAID' THEN (i.Amount_Due - i.Amount_Paid) ELSE 0 END), 0) AS Reste_Total,
                           COALESCE(SUM(CASE WHEN i.Status != 'PAID' AND i.Due_Date < CURDATE() THEN 1 ELSE 0 END), 0) AS Overdue_Count,
                           COALESCE(SUM(CASE WHEN i.Status != 'PAID' AND i.Due_Date < CURDATE() THEN (i.Amount_Due - i.Amount_Paid) ELSE 0 END), 0) AS Overdue_Amount,
                           MIN(CASE WHEN i.Status != 'PAID' THEN i.Due_Date ELSE NULL END) AS Next_Due_Date,
                           SUM(CASE WHEN i.Status = 'PAID' THEN 1 ELSE 0 END) AS Paid_Count
                    FROM Facilite_Dossiers d
                    LEFT JOIN Facilite_Installments i ON i.Dossier_ID = d.Dossier_ID
                    GROUP BY d.Dossier_ID
                    ORDER BY Overdue_Count DESC, d.Dossier_ID DESC
                    """
                )
                return cur.fetchall() or []
            finally:
                cur.close()

    def get_installments(self, dossier_id: int) -> List[Dict[str, Any]]:
        self.ensure_schema()
        today = date.today()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT * FROM Facilite_Installments
                    WHERE Dossier_ID = %s
                    ORDER BY Installment_No ASC
                    """,
                    (int(dossier_id),),
                )
                rows = cur.fetchall() or []
                for r in rows:
                    due = r.get("Due_Date")
                    st = str(r.get("Status") or "PENDING").upper()
                    if st != "PAID" and isinstance(due, date) and due < today:
                        r["Days_Late"] = (today - due).days
                        r["Effective_Status"] = "OVERDUE"
                    else:
                        r["Days_Late"] = 0
                        r["Effective_Status"] = st
                return rows
            finally:
                cur.close()

    def record_payment(
        self,
        installment_id: int,
        amount: float,
        payment_method: str = "CCP_PRELEVEMENT",
        ccp_ref: str = "",
        notes: str = "",
    ) -> Dict[str, Any]:
        """Record a full or partial payment against one installment and auto-close dossier when done."""
        self.ensure_schema()
        pay_amt = float(amount or 0.0)
        if pay_amt <= 0:
            raise ValueError("يجب أن يكون المبلغ أكبر من صفر.")

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    "SELECT * FROM Facilite_Installments WHERE Installment_ID = %s",
                    (int(installment_id),),
                )
                inst = cur.fetchone()
                if not inst:
                    raise ValueError("القسط غير موجود.")
                dossier_id = int(inst["Dossier_ID"])
                due = float(inst["Amount_Due"] or 0.0)
                already = float(inst["Amount_Paid"] or 0.0)
                new_paid = min(due, round(already + pay_amt, 2))
                new_status = "PAID" if new_paid + 0.01 >= due else "PARTIAL"

                cur.execute(
                    """
                    UPDATE Facilite_Installments
                    SET Amount_Paid = %s,
                        Paid_Date = %s,
                        Payment_Method = %s,
                        CCP_Ref = %s,
                        Status = %s,
                        Notes = %s
                    WHERE Installment_ID = %s
                    """,
                    (
                        new_paid,
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        str(payment_method or "CCP_PRELEVEMENT"),
                        str(ccp_ref or "").strip(),
                        new_status,
                        str(notes or "").strip(),
                        int(installment_id),
                    ),
                )

                # Update dossier status automatically
                cur.execute(
                    "SELECT COUNT(*) AS rem_cnt FROM Facilite_Installments WHERE Dossier_ID = %s AND Status != 'PAID'",
                    (dossier_id,),
                )
                rem_cnt = int((cur.fetchone() or {}).get("rem_cnt") or 0)
                if rem_cnt == 0:
                    cur.execute(
                        "UPDATE Facilite_Dossiers SET Status = 'PAID_OFF' WHERE Dossier_ID = %s",
                        (dossier_id,),
                    )
                conn.commit()
                return {
                    "installment_id": int(installment_id),
                    "dossier_id": dossier_id,
                    "new_paid": new_paid,
                    "status": new_status,
                    "dossier_paid_off": rem_cnt == 0,
                }
            finally:
                cur.close()

    def get_dossier_by_id(self, dossier_id: int) -> Optional[Dict[str, Any]]:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT * FROM Facilite_Dossiers WHERE Dossier_ID = %s", (int(dossier_id),))
                return cur.fetchone()
            finally:
                cur.close()

    def get_monthly_ccp_batch(self, year_month: Optional[str] = None) -> List[Dict[str, Any]]:
        """Return all unpaid CCP_PRELEVEMENT installments due up to end of selected YYYY-MM for batch bank export."""
        self.ensure_schema()
        ym = year_month or date.today().strftime("%Y-%m")
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT d.Dossier_Number, d.Client_Name, d.Client_Phone, d.Client_CNI,
                           d.CCP_Account, d.CCP_Key, d.Payment_Mode,
                           i.Installment_No, i.Due_Date,
                           (i.Amount_Due - i.Amount_Paid) AS Amount_To_Deduct
                    FROM Facilite_Dossiers d
                    JOIN Facilite_Installments i ON i.Dossier_ID = d.Dossier_ID
                    WHERE d.Status = 'ACTIVE'
                      AND i.Status != 'PAID'
                      AND DATE_FORMAT(i.Due_Date, '%Y-%m') <= %s
                    ORDER BY i.Due_Date ASC, d.Dossier_Number ASC
                    """,
                    (ym,),
                )
                return cur.fetchall() or []
            finally:
                cur.close()

    def delete_dossier(self, dossier_id: int) -> None:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("DELETE FROM Facilite_Installments WHERE Dossier_ID = %s", (int(dossier_id),))
                cur.execute("DELETE FROM Facilite_Dossiers WHERE Dossier_ID = %s", (int(dossier_id),))
                conn.commit()
            finally:
                cur.close()
