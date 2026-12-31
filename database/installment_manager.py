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
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

def compute_ccp_key(ccp_account: str) -> Optional[str]:
    """Compute the 2-digit Algérie Poste CCP check key (weighted sum from right starting at 4, mod 100)."""
    digits = "".join(ch for ch in str(ccp_account or "") if ch.isdigit())
    if not digits or len(digits) > 10:
        return None
    total = sum(int(ch) * (idx + 4) for idx, ch in enumerate(reversed(digits)))
    return f"{total % 100:02d}"

def compute_rip_from_ccp(ccp_account: str) -> Optional[str]:
    """Generate the official 20-digit Algérie Poste RIP: 007 + 99999 + 10-digit CCP + 2-digit mod-97 key."""
    digits = "".join(ch for ch in str(ccp_account or "") if ch.isdigit())
    if not digits or len(digits) > 10:
        return None
    ccp_10 = digits.zfill(10)
    base_18 = f"00799999{ccp_10}"
    key_rip = 97 - (int(base_18 + "00") % 97)
    return f"{base_18}{key_rip:02d}"

def validate_ccp_account(ccp_account: str, ccp_key: str = "") -> Dict[str, Any]:
    """Validate an Algérie Poste CCP account number and optional 2-digit key, returning RIP."""
    digits = "".join(ch for ch in str(ccp_account or "") if ch.isdigit())
    key_digits = "".join(ch for ch in str(ccp_key or "") if ch.isdigit())
    if not digits:
        return {"valid": False, "expected_key": None, "rip": None, "message": "أدخل رقم حساب CCP (أرقام فقط)"}
    if len(digits) < 4 or len(digits) > 10:
        return {"valid": False, "expected_key": None, "rip": None, "message": "رقم CCP يجب أن يكون بين 4 و10 أرقام"}
    expected_key = compute_ccp_key(digits)
    rip = compute_rip_from_ccp(digits)
    if key_digits:
        padded_key = key_digits.zfill(2) if len(key_digits) == 1 else key_digits
        if padded_key == expected_key:
            return {
                "valid": True,
                "expected_key": expected_key,
                "rip": rip,
                "message": f"✓ مفتاح CCP صحيح ({expected_key}) — RIP: {rip}",
            }
        return {
            "valid": False,
            "expected_key": expected_key,
            "rip": rip,
            "message": f"⚠ مفتاح غير مطابق! المتوقع: {expected_key} (أدخلت {padded_key})",
        }
    return {
        "valid": True,
        "expected_key": expected_key,
        "rip": rip,
        "message": f"المفتاح المقترح: {expected_key} — RIP: {rip}",
    }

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

    def sync_overdue_statuses(self) -> Dict[str, int]:
        """Automatically keep installment & dossier statuses up to date (LATE / OVERDUE / ACTIVE / PAID_OFF)."""
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                # 1. Mark overdue unpaid installments as LATE
                cur.execute(
                    """
                    UPDATE Facilite_Installments
                    SET Status = 'LATE'
                    WHERE Status IN ('PENDING', 'PARTIAL')
                      AND Due_Date < CURDATE()
                      AND (Amount_Due - Amount_Paid) > 0.01
                    """
                )
                late_inst = cur.rowcount

                # 2. Mark fully settled dossiers as PAID_OFF
                cur.execute(
                    """
                    UPDATE Facilite_Dossiers d
                    LEFT JOIN (
                        SELECT Dossier_ID,
                               COALESCE(SUM(CASE WHEN Status != 'PAID' THEN (Amount_Due - Amount_Paid) ELSE 0 END), 0) AS rem
                        FROM Facilite_Installments
                        GROUP BY Dossier_ID
                    ) x ON x.Dossier_ID = d.Dossier_ID
                    SET d.Status = 'PAID_OFF'
                    WHERE d.Status IN ('ACTIVE', 'OVERDUE')
                      AND COALESCE(x.rem, 0) <= 0.01
                    """
                )
                paid_off = cur.rowcount

                # 3. Mark ACTIVE dossiers with overdue installments as OVERDUE
                cur.execute(
                    """
                    UPDATE Facilite_Dossiers d
                    INNER JOIN (
                        SELECT DISTINCT Dossier_ID
                        FROM Facilite_Installments
                        WHERE Status != 'PAID' AND Due_Date < CURDATE()
                    ) x ON x.Dossier_ID = d.Dossier_ID
                    SET d.Status = 'OVERDUE'
                    WHERE d.Status = 'ACTIVE'
                    """
                )
                marked_overdue = cur.rowcount

                # 4. Restore OVERDUE dossiers back to ACTIVE if no overdue installments remain
                cur.execute(
                    """
                    UPDATE Facilite_Dossiers d
                    LEFT JOIN (
                        SELECT DISTINCT Dossier_ID
                        FROM Facilite_Installments
                        WHERE Status != 'PAID' AND Due_Date < CURDATE()
                    ) x ON x.Dossier_ID = d.Dossier_ID
                    SET d.Status = 'ACTIVE'
                    WHERE d.Status = 'OVERDUE' AND x.Dossier_ID IS NULL
                    """
                )
                restored_active = cur.rowcount
                conn.commit()
                return {
                    "late_installments": late_inst,
                    "paid_off_dossiers": paid_off,
                    "marked_overdue": marked_overdue,
                    "restored_active": restored_active,
                }
            finally:
                cur.close()

    def get_dossiers(self) -> List[Dict[str, Any]]:
        """Return all dossiers enriched with real-time paid/remaining/overdue counts."""
        self.ensure_schema()
        try:
            self.sync_overdue_statuses()
        except Exception as exc:
            logger.warning("sync_overdue_statuses skipped: %s", exc)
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

    def reconcile_ccp_results_rows(
        self,
        rows: List[Dict[str, Any]],
        default_ref_prefix: str = "CCP-RET",
    ) -> Dict[str, Any]:
        """Reconcile an imported Algérie Poste CCP deduction result batch (CSV rows).

        Expected flexible column keys (case-insensitive):
          - Dossier_Number / dossier / numero_dossier
          - CCP_Account / ccp
          - Installment_No / installment / num_echeance
          - Amount / Amount_Paid / montant / Amount_To_Deduct
          - Status / statut / etat / result (OK/PAYE/PAID/ACCEPTE/نجاح vs REJET/REFUS/INSUFFISANT/مرفوض)
          - Ref / CCP_Ref / reference / receipt
          - Reason / motif / notes
        """
        self.ensure_schema()
        paid_tokens = {"OK", "PAYE", "PAYÉ", "PAID", "SUCCESS", "ACCEPTE", "ACCEPTÉ", "EXECUTED", "VALIDE", "مدفوع", "مقبول", "نجاح"}
        rej_tokens = {"REJET", "REJETE", "REJETÉ", "REFUS", "REFUSE", "INSUFFISANT", "ECHEC", "ÉCHEC", "FAILED", "REJECTED", "مرفوض", "رصيد", "فشل"}

        summary: Dict[str, Any] = {
            "matched_paid": 0,
            "matched_rejected": 0,
            "skipped_already_paid": 0,
            "unmatched": 0,
            "total_amount_paid": 0.0,
            "details": [],
        }

        def _pick(d: Dict[str, Any], *keys: str) -> str:
            low = {str(k or "").strip().lower().lstrip("\ufeff"): v for k, v in d.items()}
            for k in keys:
                val = low.get(k.lower())
                if val is not None and str(val).strip() != "":
                    return str(val).strip()
            return ""

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT i.Installment_ID, i.Dossier_ID, i.Installment_No, i.Due_Date,
                           i.Amount_Due, i.Amount_Paid, i.Status, i.Notes,
                           d.Dossier_Number, d.Client_Name, d.CCP_Account
                    FROM Facilite_Installments i
                    JOIN Facilite_Dossiers d ON d.Dossier_ID = i.Dossier_ID
                    ORDER BY i.Due_Date ASC, i.Installment_No ASC
                    """
                )
                all_insts = cur.fetchall() or []
            finally:
                cur.close()

        for row in rows:
            d_num = _pick(row, "dossier_number", "dossier", "numero_dossier", "رقم الملف")
            ccp_raw = "".join(ch for ch in _pick(row, "ccp_account", "ccp", "حساب ccp") if ch.isdigit())
            inst_no_s = _pick(row, "installment_no", "installment", "num_echeance", "القسط")
            status_s = _pick(row, "status", "statut", "etat", "result", "الحالة", "النتيجة").upper()
            amt_s = _pick(row, "amount_paid", "amount", "montant", "amount_to_deduct", "المبلغ").replace(",", ".").replace(" ", "")
            ref_s = _pick(row, "ccp_ref", "ref", "reference", "receipt", "المرجع") or f"{default_ref_prefix}-{date.today().strftime('%Y%m')}"
            reason_s = _pick(row, "reason", "motif", "notes", "السبب")

            target = None
            inst_no = int(inst_no_s) if inst_no_s.isdigit() else None
            for cand in all_insts:
                if d_num and str(cand.get("Dossier_Number") or "").upper() != d_num.upper():
                    continue
                if not d_num and ccp_raw:
                    cand_ccp = "".join(ch for ch in str(cand.get("CCP_Account") or "") if ch.isdigit())
                    if cand_ccp.lstrip("0") != ccp_raw.lstrip("0"):
                        continue
                if not d_num and not ccp_raw:
                    continue
                if inst_no is not None and int(cand.get("Installment_No") or 0) != inst_no:
                    continue
                if str(cand.get("Status") or "").upper() == "PAID" and inst_no is None:
                    continue
                target = cand
                break

            if not target:
                summary["unmatched"] += 1
                summary["details"].append(f"غير مطابق: {d_num or ccp_raw or '?'} (القسط {inst_no_s or '?'})")
                continue

            if str(target.get("Status") or "").upper() == "PAID":
                summary["skipped_already_paid"] += 1
                summary["details"].append(f"مدفوع مسبقاً: {target['Dossier_Number']} #{target['Installment_No']}")
                continue

            is_paid = any(tok in status_s for tok in paid_tokens)
            is_rej = any(tok in status_s for tok in rej_tokens)
            if not is_paid and not is_rej:
                is_paid = bool(amt_s) and float(amt_s or 0) > 0

            if is_paid:
                due_rem = max(0.0, float(target.get("Amount_Due") or 0) - float(target.get("Amount_Paid") or 0))
                try:
                    pay_amt = float(amt_s) if amt_s else due_rem
                except ValueError:
                    pay_amt = due_rem
                if pay_amt <= 0:
                    pay_amt = due_rem
                self.record_payment(
                    int(target["Installment_ID"]),
                    pay_amt,
                    payment_method="CCP_PRELEVEMENT",
                    ccp_ref=ref_s,
                    notes=f"مطابقة تلقائية CCP ({status_s or 'OK'})",
                )
                target["Status"] = "PAID"
                summary["matched_paid"] += 1
                summary["total_amount_paid"] += pay_amt
                summary["details"].append(
                    f"✓ مدفوع: {target['Dossier_Number']} #{target['Installment_No']} ({target['Client_Name']}) — {pay_amt:,.0f} DA"
                )
            elif is_rej:
                note_msg = f"[REJET CCP {date.today().isoformat()}] {reason_s or status_s or 'مرفوض'}"
                existing_note = str(target.get("Notes") or "").strip()
                new_note = f"{existing_note} | {note_msg}".strip(" |")
                with self.db.get_db_connection() as conn:
                    cur = conn.cursor()
                    try:
                        cur.execute(
                            "UPDATE Facilite_Installments SET Notes = %s WHERE Installment_ID = %s",
                            (new_note[:250], int(target["Installment_ID"])),
                        )
                        conn.commit()
                    finally:
                        cur.close()
                summary["matched_rejected"] += 1
                summary["details"].append(
                    f"⚠ مرفوض: {target['Dossier_Number']} #{target['Installment_No']} ({target['Client_Name']}) — {reason_s or status_s}"
                )
            else:
                summary["unmatched"] += 1
                summary["details"].append(f"حالة غير معروفة: {target['Dossier_Number']} ({status_s or '-'})")

        return summary

    def settle_dossier_early(
        self,
        dossier_id: int,
        payment_method: str = "CASH_MENSUEL",
        ccp_ref: str = "",
        discount_amount: float = 0.0,
        notes: str = "",
        user_id: int = 1,
    ) -> Dict[str, Any]:
        """Settle all remaining unpaid installments of a dossier in one transaction and close it as PAID_OFF."""
        self.ensure_schema()
        did = int(dossier_id)
        disc = max(0.0, float(discount_amount or 0.0))
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    "SELECT Dossier_Number, Status FROM Facilite_Dossiers WHERE Dossier_ID = %s FOR UPDATE",
                    (did,),
                )
                dos = cur.fetchone()
                if not dos:
                    raise ValueError("ملف التقسيط غير موجود.")
                cur.execute(
                    """
                    SELECT Installment_ID, Installment_No, Amount_Due, Amount_Paid, Notes
                    FROM Facilite_Installments
                    WHERE Dossier_ID = %s AND Status != 'PAID'
                    ORDER BY Installment_No ASC
                    FOR UPDATE
                    """,
                    (did,),
                )
                unpaid = cur.fetchall() or []
                if not unpaid:
                    cur.execute(
                        "UPDATE Facilite_Dossiers SET Status = 'PAID_OFF' WHERE Dossier_ID = %s",
                        (did,),
                    )
                    conn.commit()
                    return {
                        "dossier_number": dos["Dossier_Number"],
                        "installments_settled": 0,
                        "gross_remaining": 0.0,
                        "discount": 0.0,
                        "net_collected": 0.0,
                    }

                gross_rem = sum(
                    max(0.0, float(r["Amount_Due"] or 0.0) - float(r["Amount_Paid"] or 0.0))
                    for r in unpaid
                )
                disc_eff = min(disc, gross_rem)
                net_collected = round(gross_rem - disc_eff, 2)
                ref_s = (ccp_ref or f"EARLY-{date.today().strftime('%Y%m%d')}").strip()[:100]
                tag = f"[تسوية مسبقة {date.today().isoformat()}]"
                if notes.strip():
                    tag = f"{tag} {notes.strip()}"
                if disc_eff > 0:
                    tag = f"{tag} (خصم: {disc_eff:,.0f} DA)"

                # Distribute discount starting from the last unpaid installment (transparent audit trail)
                disc_left = disc_eff
                for r in reversed(unpaid):
                    rem = max(0.0, float(r["Amount_Due"] or 0.0) - float(r["Amount_Paid"] or 0.0))
                    take_disc = min(disc_left, rem)
                    disc_left -= take_disc
                    new_paid = float(r["Amount_Due"] or 0.0) - take_disc
                    old_note = str(r.get("Notes") or "").strip()
                    new_note = f"{old_note} | {tag}".strip(" |")[:250]
                    cur.execute(
                        """
                        UPDATE Facilite_Installments
                        SET Amount_Paid = %s,
                            Status = 'PAID',
                            Paid_Date = %s,
                            Payment_Method = %s,
                            CCP_Ref = %s,
                            Notes = %s
                        WHERE Installment_ID = %s
                        """,
                        (new_paid, date.today(), payment_method, ref_s, new_note, int(r["Installment_ID"])),
                    )

                cur.execute(
                    "UPDATE Facilite_Dossiers SET Status = 'PAID_OFF' WHERE Dossier_ID = %s",
                    (did,),
                )
                conn.commit()
                return {
                    "dossier_number": dos["Dossier_Number"],
                    "installments_settled": len(unpaid),
                    "gross_remaining": round(gross_rem, 2),
                    "discount": round(disc_eff, 2),
                    "net_collected": net_collected,
                }
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()

    def replace_dossier_serial(
        self,
        dossier_id: int,
        new_serial: str,
        reason: str = "",
        new_product_name: str = "",
    ) -> Dict[str, Any]:
        """Swap the defective appliance's serial number inside an active installment dossier (keeping CCP contract intact)."""
        self.ensure_schema()
        did = int(dossier_id)
        new_sn = str(new_serial or "").strip()
        if not new_sn:
            raise ValueError("يرجى إدخال الرقم التسلسلي الجديد (N° Série).")
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    "SELECT Dossier_Number, Product_Name, Serial_Number, Notes FROM Facilite_Dossiers WHERE Dossier_ID = %s FOR UPDATE",
                    (did,),
                )
                dos = cur.fetchone()
                if not dos:
                    raise ValueError("ملف التقسيط غير موجود.")
                old_sn = str(dos.get("Serial_Number") or "—")
                old_prod = str(dos.get("Product_Name") or "")
                eff_prod = str(new_product_name or "").strip() or old_prod
                reason_s = str(reason or "عيب مصنعي / استبدال تحت الضمان").strip()
                tag = f"[تبديل جهاز {date.today().isoformat()}] قديم: {old_sn} ← جديد: {new_sn} | {reason_s}"
                old_note = str(dos.get("Notes") or "").strip()
                new_note = f"{old_note} | {tag}".strip(" |")[:500]
                cur.execute(
                    """
                    UPDATE Facilite_Dossiers
                    SET Serial_Number = %s,
                        Product_Name = %s,
                        Notes = %s
                    WHERE Dossier_ID = %s
                    """,
                    (new_sn, eff_prod, new_note, did),
                )
                conn.commit()
                return {
                    "dossier_number": dos["Dossier_Number"],
                    "old_serial": old_sn,
                    "new_serial": new_sn,
                    "product_name": eff_prod,
                }
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()

    def cancel_dossier_and_stop_ccp(
        self,
        dossier_id: int,
        reason: str = "",
        refund_amount: float = 0.0,
    ) -> Dict[str, Any]:
        """Cancel an installment dossier on product return, stop future CCP deductions, and log refund amount."""
        self.ensure_schema()
        did = int(dossier_id)
        ref_amt = max(0.0, float(refund_amount or 0.0))
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    "SELECT Dossier_Number, Status, Apport_Amount, Notes FROM Facilite_Dossiers WHERE Dossier_ID = %s FOR UPDATE",
                    (did,),
                )
                dos = cur.fetchone()
                if not dos:
                    raise ValueError("ملف التقسيط غير موجود.")
                if str(dos.get("Status") or "").upper() == "CANCELLED":
                    raise ValueError("هذا الملف ملغى مسبقاً.")

                cur.execute(
                    """
                    UPDATE Facilite_Installments
                    SET Status = 'CANCELLED',
                        Notes = TRIM(BOTH ' |' FROM CONCAT(COALESCE(Notes, ''), ' | [إلغاء ملف وإيقاف CCP ', %s, ']'))
                    WHERE Dossier_ID = %s AND Status != 'PAID'
                    """,
                    (date.today().isoformat(), did),
                )
                cancelled_cnt = cur.rowcount or 0

                reason_s = str(reason or "إرجاع المنتج وإلغاء البيع بالتقسيط").strip()
                tag = f"[ملغى وإيقاف CCP {date.today().isoformat()}] السبب: {reason_s} | مسترجع للزبون: {ref_amt:,.0f} DA"
                old_note = str(dos.get("Notes") or "").strip()
                new_note = f"{old_note} | {tag}".strip(" |")[:500]
                cur.execute(
                    "UPDATE Facilite_Dossiers SET Status = 'CANCELLED', Notes = %s WHERE Dossier_ID = %s",
                    (new_note, did),
                )
                conn.commit()
                return {
                    "dossier_number": dos["Dossier_Number"],
                    "cancelled_installments": cancelled_cnt,
                    "refund_amount": ref_amt,
                    "reason": reason_s,
                }
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()
