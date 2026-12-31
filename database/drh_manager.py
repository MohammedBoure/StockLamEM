# -*- coding: utf-8 -*-
"""
database/drh_manager.py
=======================
Isolated DRH & Pointeuse (HR, Attendance, Hourly/Monthly Payroll & Advances) manager.

Architecture:
  - Completely isolated tables (zero modification to sales/stock/delivery tables).
  - Feature toggle stored in DRH_Settings.Is_Enabled (ON/OFF at any time).
  - ONLY bridge to the main ERP: `pay_from_caisse(...)`, which logs a `Cash_Out`
    movement in the currently open `pos_cash_sessions` so the daily Z-Report stays exact.
  - Optionally reads price-conditional `bonus_da` from `Employee_Points_Manager`
    when `DRH_Employees.Linked_User_ID` is set.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional


def _parse_time_hm(raw: str) -> Optional[time]:
    s = str(raw or "").strip()
    if not s:
        return None
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(s, fmt).time()
        except Exception:
            pass
    return None


def _hours_between(t_in: Optional[time], t_out: Optional[time]) -> float:
    if not t_in or not t_out:
        return 0.0
    d0 = datetime.combine(date.today(), t_in)
    d1 = datetime.combine(date.today(), t_out)
    if d1 < d0:
        d1 += timedelta(days=1)
    return round(max(0.0, (d1 - d0).total_seconds() / 3600.0), 2)


class DRHManager:
    """Isolated HR, attendance (CSV/USB ZKTeco), hourly/monthly payroll, and caisse payout manager."""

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
                    CREATE TABLE IF NOT EXISTS DRH_Settings (
                        Setting_ID INT NOT NULL PRIMARY KEY,
                        Is_Enabled TINYINT(1) NOT NULL DEFAULT 1,
                        Std_Daily_Hours DECIMAL(5,2) NOT NULL DEFAULT 8.00,
                        Std_Monthly_Days INT NOT NULL DEFAULT 26,
                        Default_Overtime_Mult DECIMAL(4,2) NOT NULL DEFAULT 1.50,
                        Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                cur.execute(
                    "INSERT IGNORE INTO DRH_Settings (Setting_ID, Is_Enabled, Std_Daily_Hours, Std_Monthly_Days, Default_Overtime_Mult) VALUES (1, 1, 8.00, 26, 1.50)"
                )
                for _col_sql in (
                    "ALTER TABLE DRH_Settings ADD COLUMN Pointeuse_IP VARCHAR(64) DEFAULT ''",
                    "ALTER TABLE DRH_Settings ADD COLUMN Pointeuse_Port INT NOT NULL DEFAULT 4370",
                    "ALTER TABLE DRH_Settings ADD COLUMN Pointeuse_Auto_Sync TINYINT(1) NOT NULL DEFAULT 0",
                    "ALTER TABLE DRH_Settings ADD COLUMN Pointeuse_Sync_Minutes INT NOT NULL DEFAULT 15",
                    "ALTER TABLE DRH_Settings ADD COLUMN Pointeuse_Last_Sync_At DATETIME NULL",
                ):
                    try:
                        cur.execute(_col_sql)
                    except Exception:
                        pass
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS DRH_Employees (
                        Emp_ID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        Full_Name VARCHAR(140) NOT NULL,
                        Phone VARCHAR(40) DEFAULT '',
                        Job_Title VARCHAR(100) DEFAULT '',
                        Pay_Type ENUM('HOURLY','MONTHLY') NOT NULL DEFAULT 'MONTHLY',
                        Hourly_Rate_DA DECIMAL(12,2) NOT NULL DEFAULT 0.00,
                        Monthly_Salary_DA DECIMAL(12,2) NOT NULL DEFAULT 0.00,
                        Overtime_Rate_DA DECIMAL(12,2) NOT NULL DEFAULT 0.00,
                        Pointeuse_User_ID VARCHAR(40) DEFAULT '',
                        CNAS_Number VARCHAR(60) DEFAULT '',
                        Hire_Date DATE NULL,
                        Linked_User_ID INT NULL,
                        Is_Active TINYINT(1) NOT NULL DEFAULT 1,
                        Created_At DATETIME DEFAULT CURRENT_TIMESTAMP
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS DRH_Attendance_Logs (
                        Log_ID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        Emp_ID INT NOT NULL,
                        Work_Date DATE NOT NULL,
                        Check_In TIME NULL,
                        Check_Out TIME NULL,
                        Worked_Hours DECIMAL(6,2) NOT NULL DEFAULT 0.00,
                        Overtime_Hours DECIMAL(6,2) NOT NULL DEFAULT 0.00,
                        Source ENUM('MANUAL','CSV','ZKTECO') NOT NULL DEFAULT 'MANUAL',
                        Notes VARCHAR(255) DEFAULT '',
                        Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE KEY uq_emp_day (Emp_ID, Work_Date)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS DRH_Advances_And_Payouts (
                        Pay_ID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                        Emp_ID INT NOT NULL,
                        Pay_Kind ENUM('ADVANCE','SALARY','BONUS') NOT NULL DEFAULT 'ADVANCE',
                        Period_YM VARCHAR(7) NOT NULL,
                        Amount_DA DECIMAL(12,2) NOT NULL,
                        Cash_Session_ID INT NULL,
                        Notes VARCHAR(255) DEFAULT '',
                        Created_By INT NULL,
                        Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                        KEY idx_emp_period (Emp_ID, Period_YM)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                    """
                )
                conn.commit()
            finally:
                cur.close()

    def get_settings(self) -> Dict[str, Any]:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT * FROM DRH_Settings WHERE Setting_ID = 1 LIMIT 1")
                r = cur.fetchone() or {}
                return {
                    "is_enabled": bool(int(r.get("Is_Enabled") if r.get("Is_Enabled") is not None else 1)),
                    "std_daily_hours": float(r.get("Std_Daily_Hours") or 8.0),
                    "std_monthly_days": int(r.get("Std_Monthly_Days") or 26),
                    "default_overtime_mult": float(r.get("Default_Overtime_Mult") or 1.5),
                    "pointeuse_ip": str(r.get("Pointeuse_IP") or "").strip(),
                    "pointeuse_port": int(r.get("Pointeuse_Port") or 4370),
                    "pointeuse_auto_sync": bool(int(r.get("Pointeuse_Auto_Sync") or 0)),
                    "pointeuse_sync_minutes": max(1, int(r.get("Pointeuse_Sync_Minutes") or 15)),
                    "pointeuse_last_sync_at": str(r.get("Pointeuse_Last_Sync_At") or "")[:19],
                }
            finally:
                cur.close()

    def set_enabled(self, enabled: bool) -> None:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("UPDATE DRH_Settings SET Is_Enabled = %s WHERE Setting_ID = 1", (1 if enabled else 0,))
                conn.commit()
            finally:
                cur.close()

    def update_pointeuse_settings(
        self,
        ip: str,
        port: int = 4370,
        auto_sync: bool = False,
        sync_minutes: int = 15,
    ) -> None:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    UPDATE DRH_Settings
                    SET Pointeuse_IP = %s,
                        Pointeuse_Port = %s,
                        Pointeuse_Auto_Sync = %s,
                        Pointeuse_Sync_Minutes = %s
                    WHERE Setting_ID = 1
                    """,
                    (
                        str(ip or "").strip()[:64],
                        int(port or 4370),
                        1 if auto_sync else 0,
                        max(1, int(sync_minutes or 15)),
                    ),
                )
                conn.commit()
            finally:
                cur.close()

    def sync_from_zkteco(self, ip: Optional[str] = None, port: Optional[int] = None) -> Dict[str, Any]:
        """Pull attendance punches directly from a LAN ZKTeco device (port 4370) via pyzk."""
        st = self.get_settings()
        host = str(ip if ip is not None else st["pointeuse_ip"]).strip()
        prt = int(port if port is not None else st["pointeuse_port"] or 4370)
        if not host:
            raise ValueError("أدخل عنوان IP الخاص بجهاز البصمة أولاً (مثل: 192.168.1.201).")
        try:
            from zk import ZK  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "مكتبة pyzk غير مثبتة حالياً. ثبّتها عبر الأمر:\n"
                ".\\venv\\Scripts\\pip.exe install pyzk"
            ) from exc

        emps = self.list_employees(only_active=False)
        by_pt = {
            str(e.get("Pointeuse_User_ID") or "").strip(): int(e["Emp_ID"])
            for e in emps
            if str(e.get("Pointeuse_User_ID") or "").strip()
        }
        zk = ZK(host, port=prt, timeout=8)
        conn_zk = zk.connect()
        try:
            logs = conn_zk.get_attendance() or []
        finally:
            try:
                conn_zk.disconnect()
            except Exception:
                pass

        # Group punches by (emp_id, work_date) -> earliest check_in, latest check_out
        grouped: Dict[tuple, List[datetime]] = {}
        for lg in logs:
            uid_s = str(getattr(lg, "user_id", "") or "").strip()
            ts = getattr(lg, "timestamp", None)
            eid = by_pt.get(uid_s)
            if not eid or not ts:
                continue
            key = (eid, ts.date().isoformat())
            grouped.setdefault(key, []).append(ts)

        imported = 0
        for (eid, wdate), punches in grouped.items():
            punches.sort()
            c_in = punches[0].strftime("%H:%M:%S")
            c_out = punches[-1].strftime("%H:%M:%S") if len(punches) > 1 else c_in
            self.record_attendance(eid, wdate, c_in, c_out, source="ZKTECO", notes=f"LAN {host}:{prt}")
            imported += 1

        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("UPDATE DRH_Settings SET Pointeuse_Last_Sync_At = NOW() WHERE Setting_ID = 1")
                conn.commit()
            finally:
                cur.close()
        return {"imported": imported, "raw_punches": len(logs), "host": host, "port": prt}

    def list_employees(self, only_active: bool = False) -> List[Dict[str, Any]]:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                sql = "SELECT * FROM DRH_Employees" + (" WHERE Is_Active = 1" if only_active else "") + " ORDER BY Is_Active DESC, Full_Name ASC"
                cur.execute(sql)
                return cur.fetchall() or []
            finally:
                cur.close()

    def add_employee(
        self,
        full_name: str,
        phone: str = "",
        job_title: str = "",
        pay_type: str = "MONTHLY",
        hourly_rate_da: float = 0.0,
        monthly_salary_da: float = 0.0,
        overtime_rate_da: float = 0.0,
        pointeuse_user_id: str = "",
        cnas_number: str = "",
        hire_date: Optional[str] = None,
        linked_user_id: Optional[int] = None,
    ) -> int:
        self.ensure_schema()
        pt = "HOURLY" if str(pay_type or "MONTHLY").upper() == "HOURLY" else "MONTHLY"
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    INSERT INTO DRH_Employees (
                        Full_Name, Phone, Job_Title, Pay_Type,
                        Hourly_Rate_DA, Monthly_Salary_DA, Overtime_Rate_DA,
                        Pointeuse_User_ID, CNAS_Number, Hire_Date, Linked_User_ID, Is_Active
                    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1)
                    """,
                    (
                        str(full_name).strip(),
                        str(phone or "").strip(),
                        str(job_title or "").strip(),
                        pt,
                        max(0.0, float(hourly_rate_da)),
                        max(0.0, float(monthly_salary_da)),
                        max(0.0, float(overtime_rate_da)),
                        str(pointeuse_user_id or "").strip(),
                        str(cnas_number or "").strip(),
                        hire_date or date.today().isoformat(),
                        int(linked_user_id) if linked_user_id else None,
                    ),
                )
                conn.commit()
                return int(cur.lastrowid)
            finally:
                cur.close()

    def toggle_employee(self, emp_id: int, is_active: bool) -> None:
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("UPDATE DRH_Employees SET Is_Active = %s WHERE Emp_ID = %s", (1 if is_active else 0, int(emp_id)))
                conn.commit()
            finally:
                cur.close()

    def record_attendance(
        self,
        emp_id: int,
        work_date: str,
        check_in: str,
        check_out: str,
        source: str = "MANUAL",
        notes: str = "",
    ) -> float:
        self.ensure_schema()
        settings = self.get_settings()
        std_h = float(settings["std_daily_hours"])
        t_in = _parse_time_hm(check_in)
        t_out = _parse_time_hm(check_out)
        worked = _hours_between(t_in, t_out)
        overtime = round(max(0.0, worked - std_h), 2)
        src = source if source in ("MANUAL", "CSV", "ZKTECO") else "MANUAL"
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    INSERT INTO DRH_Attendance_Logs
                        (Emp_ID, Work_Date, Check_In, Check_Out, Worked_Hours, Overtime_Hours, Source, Notes)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        Check_In = VALUES(Check_In),
                        Check_Out = VALUES(Check_Out),
                        Worked_Hours = VALUES(Worked_Hours),
                        Overtime_Hours = VALUES(Overtime_Hours),
                        Source = VALUES(Source),
                        Notes = VALUES(Notes)
                    """,
                    (
                        int(emp_id),
                        work_date,
                        t_in.strftime("%H:%M:%S") if t_in else None,
                        t_out.strftime("%H:%M:%S") if t_out else None,
                        worked,
                        overtime,
                        src,
                        str(notes or "")[:255],
                    ),
                )
                conn.commit()
                return worked
            finally:
                cur.close()

    def import_pointeuse_csv(self, file_path: str) -> Dict[str, int]:
        """Import USB/CSV pointeuse log (columns: user_id/emp_id, date, check_in, check_out)."""
        emps = self.list_employees(only_active=False)
        by_pk = {str(e["Emp_ID"]): int(e["Emp_ID"]) for e in emps}
        by_pt = {str(e.get("Pointeuse_User_ID") or "").strip(): int(e["Emp_ID"]) for e in emps if e.get("Pointeuse_User_ID")}
        imported = 0
        skipped = 0
        with open(file_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
                uid_raw = norm.get("pointeuse_user_id") or norm.get("user_id") or norm.get("emp_id") or norm.get("id") or ""
                eid = by_pt.get(uid_raw) or by_pk.get(uid_raw)
                wdate = norm.get("date") or norm.get("work_date") or ""
                cin = norm.get("check_in") or norm.get("in") or norm.get("entree") or ""
                cout = norm.get("check_out") or norm.get("out") or norm.get("sortie") or ""
                if not eid or not wdate or not cin or not cout:
                    skipped += 1
                    continue
                try:
                    self.record_attendance(eid, wdate[:10], cin, cout, source="CSV", notes="USB/CSV Import")
                    imported += 1
                except Exception:
                    skipped += 1
        return {"imported": imported, "skipped": skipped}

    def list_attendance(self, period_ym: str) -> List[Dict[str, Any]]:
        self.ensure_schema()
        ym = str(period_ym or date.today().strftime("%Y-%m"))[:7]
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT a.*, e.Full_Name, e.Job_Title
                    FROM DRH_Attendance_Logs a
                    INNER JOIN DRH_Employees e ON e.Emp_ID = a.Emp_ID
                    WHERE DATE_FORMAT(a.Work_Date, '%%Y-%%m') = %s
                    ORDER BY a.Work_Date DESC, e.Full_Name ASC
                    """,
                    (ym,),
                )
                return cur.fetchall() or []
            finally:
                cur.close()

    def compute_monthly_payroll(self, period_ym: str) -> List[Dict[str, Any]]:
        """Compute monthly payroll supporting BOTH HOURLY and MONTHLY employees + overtime + Points bonus - advances."""
        self.ensure_schema()
        ym = str(period_ym or date.today().strftime("%Y-%m"))[:7]
        settings = self.get_settings()
        emps = self.list_employees(only_active=False)

        # Optional integration with Employee Points bonus_da
        bonus_by_uid: Dict[int, float] = {}
        try:
            from database.employee_points_manager import EmployeePointsManager
            lb = EmployeePointsManager(self.db).compute_leaderboard("MONTH")
            for u in lb.get("rows") or []:
                bonus_by_uid[int(u["user_id"])] = float(u.get("bonus_da") or 0.0)
        except Exception:
            bonus_by_uid = {}

        att_map: Dict[int, Dict[str, Any]] = {}
        pay_map: Dict[int, Dict[str, float]] = {}
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT Emp_ID,
                           COUNT(*) AS days_worked,
                           COALESCE(SUM(Worked_Hours), 0) AS total_hours,
                           COALESCE(SUM(Overtime_Hours), 0) AS overtime_hours
                    FROM DRH_Attendance_Logs
                    WHERE DATE_FORMAT(Work_Date, '%%Y-%%m') = %s
                    GROUP BY Emp_ID
                    """,
                    (ym,),
                )
                for r in (cur.fetchall() or []):
                    att_map[int(r["Emp_ID"])] = r

                cur.execute(
                    """
                    SELECT Emp_ID, Pay_Kind, COALESCE(SUM(Amount_DA), 0) AS amt
                    FROM DRH_Advances_And_Payouts
                    WHERE Period_YM = %s
                    GROUP BY Emp_ID, Pay_Kind
                    """,
                    (ym,),
                )
                for r in (cur.fetchall() or []):
                    eid = int(r["Emp_ID"])
                    pay_map.setdefault(eid, {"ADVANCE": 0.0, "SALARY": 0.0, "BONUS": 0.0})
                    pay_map[eid][str(r["Pay_Kind"])] = float(r.get("amt") or 0.0)
            finally:
                cur.close()

        out: List[Dict[str, Any]] = []
        for e in emps:
            eid = int(e["Emp_ID"])
            pt = str(e.get("Pay_Type") or "MONTHLY").upper()
            att = att_map.get(eid) or {}
            days_w = int(att.get("days_worked") or 0)
            tot_h = float(att.get("total_hours") or 0.0)
            ot_h = float(att.get("overtime_hours") or 0.0)
            reg_h = max(0.0, tot_h - ot_h)

            h_rate = float(e.get("Hourly_Rate_DA") or 0.0)
            m_sal = float(e.get("Monthly_Salary_DA") or 0.0)
            ot_rate = float(e.get("Overtime_Rate_DA") or 0.0)
            if ot_rate <= 0.0:
                base_h = h_rate if pt == "HOURLY" else (m_sal / max(1.0, settings["std_monthly_days"] * settings["std_daily_hours"]))
                ot_rate = round(base_h * settings["default_overtime_mult"], 2)

            if pt == "HOURLY":
                base_pay = round(reg_h * h_rate, 2)
            else:
                base_pay = round(m_sal, 2)
            ot_pay = round(ot_h * ot_rate, 2)

            luid = e.get("Linked_User_ID")
            points_bonus = round(bonus_by_uid.get(int(luid), 0.0), 2) if luid else 0.0

            pm = pay_map.get(eid) or {"ADVANCE": 0.0, "SALARY": 0.0, "BONUS": 0.0}
            advances = pm["ADVANCE"]
            paid_sal = pm["SALARY"]
            paid_bon = pm["BONUS"]

            gross = round(base_pay + ot_pay + points_bonus, 2)
            net_remaining = round(max(0.0, gross - advances - paid_sal - paid_bon), 2)

            out.append({
                "emp_id": eid,
                "full_name": str(e.get("Full_Name") or ""),
                "job_title": str(e.get("Job_Title") or ""),
                "cnas_number": str(e.get("CNAS_Number") or ""),
                "hire_date": str(e.get("Hire_Date") or ""),
                "pay_type": pt,
                "days_worked": days_w,
                "total_hours": round(tot_h, 2),
                "overtime_hours": round(ot_h, 2),
                "base_pay_da": base_pay,
                "overtime_pay_da": ot_pay,
                "points_bonus_da": points_bonus,
                "gross_da": gross,
                "advances_da": advances,
                "already_paid_da": round(paid_sal + paid_bon, 2),
                "net_to_pay_da": net_remaining,
                "is_active": bool(int(e.get("Is_Active") or 0)),
            })
        return out

    def pay_from_caisse(
        self,
        emp_id: int,
        pay_kind: str,
        amount_da: float,
        period_ym: str,
        notes: str = "",
        created_by: int = 1,
    ) -> Dict[str, Any]:
        """ONLY bridge to the rest of StockLam: withdraw ADVANCE/SALARY/BONUS from open pos_cash_sessions."""
        self.ensure_schema()
        amt = Decimal(str(round(float(amount_da or 0.0), 2)))
        if amt <= Decimal("0.00"):
            raise ValueError("المبلغ يجب أن يكون أكبر من 0 DA.")
        kind = str(pay_kind or "ADVANCE").upper()
        if kind not in ("ADVANCE", "SALARY", "BONUS"):
            kind = "ADVANCE"
        ym = str(period_ym or date.today().strftime("%Y-%m"))[:7]

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT Full_Name FROM DRH_Employees WHERE Emp_ID = %s LIMIT 1", (int(emp_id),))
                er = cur.fetchone()
                if not er:
                    raise ValueError("العامل غير موجود.")
                emp_name = str(er["Full_Name"])

                cur.execute(
                    """
                    SELECT Cash_Session_ID, Expected_Cash
                    FROM pos_cash_sessions
                    WHERE Status = 'Open'
                    ORDER BY Cash_Session_ID DESC
                    LIMIT 1
                    FOR UPDATE
                    """
                )
                sess = cur.fetchone()
                if not sess:
                    raise ValueError(
                        "لا توجد جلسة كاس مفتوحة! افتح لاكاس أولاً لتسجيل صرف الأموال من الصندوق."
                    )
                sess_id = int(sess["Cash_Session_ID"])
                kind_lbl = {"ADVANCE": "سلفة / Avance", "SALARY": "راتب / Salaire", "BONUS": "مكافأة / Prime"}[kind]
                ref = f"DRH-{kind[:3]}-{ym}-{emp_id}"
                cur.execute(
                    """
                    INSERT INTO DRH_Advances_And_Payouts (Emp_ID, Pay_Kind, Period_YM, Amount_DA, Cash_Session_ID, Notes, Created_By)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (int(emp_id), kind, ym, amt, sess_id, str(notes or "")[:255], int(created_by or 1)),
                )
                pay_id = int(cur.lastrowid)
                cur.execute(
                    """
                    INSERT INTO pos_cash_movements (Cash_Session_ID, Movement_Type, Amount, Reason, Reference, Created_By, Created_At)
                    VALUES (%s, 'Cash_Out', %s, %s, %s, %s, NOW())
                    """,
                    (sess_id, amt, f"DRH {kind_lbl} — {emp_name} ({ym}) {notes}".strip()[:250], ref, int(created_by or 1)),
                )
                cur.execute(
                    "UPDATE pos_cash_sessions SET Expected_Cash = COALESCE(Expected_Cash, 0.00) - %s WHERE Cash_Session_ID = %s",
                    (amt, sess_id),
                )
                conn.commit()
                return {"pay_id": pay_id, "cash_session_id": sess_id, "amount_da": float(amt), "emp_name": emp_name, "reference": ref}
            finally:
                cur.close()
