# -*- coding: utf-8 -*-
"""Commercial Documents Manager (Facture Proforma, Facture Réelle, BL, BC).

Strictly isolated from daily Caisse / Sales_Orders_Theoretical.
Creates `Commercial_Documents` and `Commercial_Document_Lines` safely on demand.
Stock deduction is opt-in (default OFF) and fully traceable in `Stock_Movement_Log`.
"""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("StockLam.CommercialDocs")

DOC_TYPES: Dict[str, Tuple[str, str, str]] = {
    # code: (prefix, French label, Arabic label)
    "PROFORMA": ("PRO", "Facture Proforma", "فاتورة شكلية"),
    "FACTURE": ("FAC", "Facture Définitive", "فاتورة حقيقية"),
    "BL": ("BL", "Bon de Livraison", "وصل تسليم"),
    "BC": ("BC", "Bon de Commande", "وصل طلب"),
}

DEFAULT_TVA_RATE = Decimal("19.00")


def _q2(val: Any) -> Decimal:
    try:
        return Decimal(str(val or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0.00")


def compute_timbre_fiscal(ttc_before_timbre: Decimal) -> Decimal:
    """Standard Algerian cash stamp duty heuristic: 1% (min 5 DA, max 2 500 DA)."""
    amt = _q2(ttc_before_timbre)
    if amt <= Decimal("0.00"):
        return Decimal("0.00")
    t = (amt * Decimal("0.01")).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if t < Decimal("5"):
        t = Decimal("5")
    if t > Decimal("2500"):
        t = Decimal("2500")
    return _q2(t)


def compute_document_totals(
    lines: List[Dict[str, Any]],
    apply_tva: bool = True,
    tva_rate: Decimal = DEFAULT_TVA_RATE,
    apply_timbre: bool = False,
) -> Dict[str, Decimal]:
    total_ht = Decimal("0.00")
    for ln in lines:
        qty = _q2(ln.get("quantity") or ln.get("Quantity") or 0)
        pu = _q2(ln.get("unit_price_ht") or ln.get("Unit_Price_HT") or 0)
        disc_pct = _q2(ln.get("discount_pct") or ln.get("Discount_Pct") or 0)
        line_ht = (qty * pu) * (Decimal("1.00") - disc_pct / Decimal("100.00"))
        total_ht += _q2(line_ht)
    total_ht = _q2(total_ht)
    rate = _q2(tva_rate) if apply_tva else Decimal("0.00")
    total_tva = _q2(total_ht * rate / Decimal("100.00")) if apply_tva else Decimal("0.00")
    sub_ttc = total_ht + total_tva
    timbre = compute_timbre_fiscal(sub_ttc) if apply_timbre else Decimal("0.00")
    total_ttc = _q2(sub_ttc + timbre)
    return {
        "total_ht": total_ht,
        "tva_rate": rate,
        "total_tva": total_tva,
        "timbre_amount": timbre,
        "total_ttc": total_ttc,
    }


class CommercialDocumentManager:
    """CRUD, numbering, conversion, and optional stock deduction for commercial docs."""

    def __init__(self, db_instance):
        self.db = db_instance
        self._schema_ready = False

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Commercial_Documents (
                    Doc_ID INT AUTO_INCREMENT PRIMARY KEY,
                    Doc_Type VARCHAR(20) NOT NULL,
                    Doc_Number VARCHAR(40) NOT NULL UNIQUE,
                    Doc_Date DATE NOT NULL,
                    Client_ID INT NULL,
                    Client_Name VARCHAR(255) NOT NULL DEFAULT '',
                    Client_Address VARCHAR(500) NULL DEFAULT '',
                    Client_Phone VARCHAR(80) NULL DEFAULT '',
                    Client_RC VARCHAR(80) NULL DEFAULT '',
                    Client_NIF VARCHAR(80) NULL DEFAULT '',
                    Client_NIS VARCHAR(80) NULL DEFAULT '',
                    Client_AI VARCHAR(80) NULL DEFAULT '',
                    Payment_Mode VARCHAR(40) NOT NULL DEFAULT 'ESPECES',
                    Apply_TVA TINYINT(1) NOT NULL DEFAULT 1,
                    TVA_Rate DECIMAL(5,2) NOT NULL DEFAULT 19.00,
                    Apply_Timbre TINYINT(1) NOT NULL DEFAULT 0,
                    Total_HT DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                    Total_TVA DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                    Timbre_Amount DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                    Total_TTC DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                    Stock_Deducted TINYINT(1) NOT NULL DEFAULT 0,
                    Status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE',
                    Source_Doc_ID INT NULL,
                    Source_Doc_Number VARCHAR(40) NULL,
                    Notes TEXT NULL,
                    Created_By INT NULL,
                    Created_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    Updated_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    INDEX idx_cd_type (Doc_Type),
                    INDEX idx_cd_date (Doc_Date),
                    INDEX idx_cd_client (Client_ID)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Commercial_Document_Lines (
                    Line_ID INT AUTO_INCREMENT PRIMARY KEY,
                    Doc_ID INT NOT NULL,
                    Line_Order INT NOT NULL DEFAULT 0,
                    Product_ID INT NULL,
                    Designation VARCHAR(500) NOT NULL,
                    Unit_Label VARCHAR(40) NOT NULL DEFAULT 'U',
                    Quantity DECIMAL(12,2) NOT NULL DEFAULT 1.00,
                    Unit_Price_HT DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                    Discount_Pct DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    Line_Total_HT DECIMAL(14,2) NOT NULL DEFAULT 0.00,
                    INDEX idx_cdl_doc (Doc_ID),
                    CONSTRAINT fk_cdl_doc FOREIGN KEY (Doc_ID)
                        REFERENCES Commercial_Documents(Doc_ID) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            conn.commit()
            cur.close()
        self._schema_ready = True

    def _next_doc_number_locked(self, cursor, doc_type: str, doc_date_obj: date) -> str:
        prefix = DOC_TYPES.get(doc_type, ("DOC", "", ""))[0]
        yy = str(doc_date_obj.year)[-2:]
        like_pat = f"{prefix}-{yy}-%"
        cursor.execute(
            """
            SELECT Doc_Number FROM Commercial_Documents
            WHERE Doc_Number LIKE %s
            ORDER BY Doc_ID DESC LIMIT 50
            """,
            (like_pat,),
        )
        max_seq = 0
        for row in cursor.fetchall() or []:
            num_str = row.get("Doc_Number") if isinstance(row, dict) else row[0]
            try:
                seq = int(str(num_str).rsplit("-", 1)[-1])
                if seq > max_seq:
                    max_seq = seq
            except (ValueError, IndexError):
                pass
        return f"{prefix}-{yy}-{max_seq + 1:04d}"

    def _apply_stock_delta_locked(
        self, cursor, lines: List[Dict[str, Any]], doc_number: str, user_id: int, is_deduct: bool
    ) -> None:
        """Atomically deduct (is_deduct=True) or restore (is_deduct=False) stock for product lines."""
        for ln in lines:
            pid = ln.get("product_id") if "product_id" in ln else ln.get("Product_ID")
            try:
                pid_int = int(pid or 0)
            except (TypeError, ValueError):
                pid_int = 0
            if pid_int <= 0:
                continue
            qty_raw = ln.get("quantity") if "quantity" in ln else ln.get("Quantity")
            qty_int = int(round(float(qty_raw or 0)))
            if qty_int <= 0:
                continue
            cursor.execute(
                "SELECT Batch_ID FROM Inventory_Batches WHERE Product_ID = %s ORDER BY Batch_ID DESC LIMIT 1",
                (pid_int,),
            )
            b_row = cursor.fetchone()
            if not b_row:
                continue
            batch_id = int(b_row["Batch_ID"] if isinstance(b_row, dict) else b_row[0])
            delta = -qty_int if is_deduct else qty_int
            cursor.execute(
                "UPDATE Inventory_Batches SET Quantity_Current = Quantity_Current + %s WHERE Batch_ID = %s",
                (delta, batch_id),
            )
            try:
                cursor.execute(
                    "SELECT COALESCE(SUM(Quantity_Current), 0) AS Total_Stock FROM Inventory_Batches WHERE Product_ID = %s",
                    (pid_int,),
                )
                stk_row = cursor.fetchone()
                stk_after = (
                    (stk_row.get("Total_Stock") if isinstance(stk_row, dict) else stk_row[0])
                    if stk_row
                    else 0
                )
                m_type = "Sale" if is_deduct else "Sale_Return"
                note = (
                    f"Facturation {doc_number} (خصم من المخزون)"
                    if is_deduct
                    else f"Annulation/Modification Facturation {doc_number} (إرجاع للمخزون)"
                )
                cursor.execute(
                    """
                    INSERT INTO Stock_Movement_Log (
                        Product_ID, Batch_ID, Movement_Type, Qty_Change, Unit_Used,
                        Notes, User_ID, Transaction_Date, Stock_After
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                    """,
                    (pid_int, batch_id, m_type, delta, "Pièce", note, int(user_id or 1), stk_after),
                )
            except Exception as err:
                logger.warning(f"Could not log Stock_Movement_Log for {doc_number}: {err}")

    def list_documents(
        self,
        doc_type: Optional[str] = None,
        search: Optional[str] = None,
        include_cancelled: bool = False,
    ) -> List[Dict[str, Any]]:
        self.ensure_schema()
        clauses = ["1=1"]
        params: List[Any] = []
        if not include_cancelled:
            clauses.append("Status != 'CANCELLED'")
        if doc_type and doc_type.upper() in DOC_TYPES:
            clauses.append("Doc_Type = %s")
            params.append(doc_type.upper())
        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(Doc_Number LIKE %s OR Client_Name LIKE %s OR Client_Phone LIKE %s OR Client_NIF LIKE %s)")
            params.extend([like, like, like, like])
        sql = f"""
            SELECT * FROM Commercial_Documents
            WHERE {' AND '.join(clauses)}
            ORDER BY Doc_Date DESC, Doc_ID DESC
            LIMIT 500
        """
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute(sql, tuple(params))
            rows = cur.fetchall() or []
            cur.close()
            return rows

    def get_document(self, doc_id: int) -> Optional[Dict[str, Any]]:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            cur.execute("SELECT * FROM Commercial_Documents WHERE Doc_ID = %s", (int(doc_id),))
            doc = cur.fetchone()
            if not doc:
                cur.close()
                return None
            cur.execute(
                "SELECT * FROM Commercial_Document_Lines WHERE Doc_ID = %s ORDER BY Line_Order ASC, Line_ID ASC",
                (int(doc_id),),
            )
            doc["lines"] = cur.fetchall() or []
            cur.close()
            return doc

    def create_document(
        self,
        doc_type: str,
        lines: List[Dict[str, Any]],
        client_name: str,
        doc_date: Optional[str] = None,
        client_id: Optional[int] = None,
        client_address: str = "",
        client_phone: str = "",
        client_rc: str = "",
        client_nif: str = "",
        client_nis: str = "",
        client_ai: str = "",
        payment_mode: str = "ESPECES",
        apply_tva: bool = True,
        tva_rate: Decimal = DEFAULT_TVA_RATE,
        apply_timbre: bool = False,
        deduct_stock: bool = False,
        notes: str = "",
        source_doc_id: Optional[int] = None,
        source_doc_number: Optional[str] = None,
        user_id: int = 1,
    ) -> Dict[str, Any]:
        self.ensure_schema()
        dtype = str(doc_type or "PROFORMA").upper()
        if dtype not in DOC_TYPES:
            raise ValueError(f"Type de document invalide: {dtype}")
        if dtype == "PROFORMA":
            deduct_stock = False
        if not lines:
            raise ValueError("Le document doit contenir au moins une ligne.")
        d_obj = (
            datetime.strptime(str(doc_date)[:10], "%Y-%m-%d").date()
            if doc_date
            else date.today()
        )
        totals = compute_document_totals(lines, apply_tva=apply_tva, tva_rate=tva_rate, apply_timbre=apply_timbre)

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                conn.start_transaction()
                doc_num = self._next_doc_number_locked(cur, dtype, d_obj)
                cur.execute(
                    """
                    INSERT INTO Commercial_Documents (
                        Doc_Type, Doc_Number, Doc_Date, Client_ID, Client_Name,
                        Client_Address, Client_Phone, Client_RC, Client_NIF, Client_NIS, Client_AI,
                        Payment_Mode, Apply_TVA, TVA_Rate, Apply_Timbre,
                        Total_HT, Total_TVA, Timbre_Amount, Total_TTC,
                        Stock_Deducted, Status, Source_Doc_ID, Source_Doc_Number,
                        Notes, Created_By
                    ) VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, 'ACTIVE', %s, %s,
                        %s, %s
                    )
                    """,
                    (
                        dtype, doc_num, d_obj, int(client_id) if client_id else None, str(client_name or "").strip(),
                        str(client_address or "").strip(), str(client_phone or "").strip(),
                        str(client_rc or "").strip(), str(client_nif or "").strip(),
                        str(client_nis or "").strip(), str(client_ai or "").strip(),
                        str(payment_mode or "ESPECES"), int(bool(apply_tva)), totals["tva_rate"], int(bool(apply_timbre)),
                        totals["total_ht"], totals["total_tva"], totals["timbre_amount"], totals["total_ttc"],
                        int(bool(deduct_stock)), int(source_doc_id) if source_doc_id else None, source_doc_number,
                        str(notes or "").strip(), int(user_id or 1),
                    ),
                )
                doc_id = cur.lastrowid
                for idx, ln in enumerate(lines):
                    qty = _q2(ln.get("quantity") or 0)
                    pu = _q2(ln.get("unit_price_ht") or 0)
                    disc = _q2(ln.get("discount_pct") or 0)
                    l_ht = _q2((qty * pu) * (Decimal("1.00") - disc / Decimal("100.00")))
                    pid = int(ln["product_id"]) if ln.get("product_id") else None
                    cur.execute(
                        """
                        INSERT INTO Commercial_Document_Lines (
                            Doc_ID, Line_Order, Product_ID, Designation, Unit_Label,
                            Quantity, Unit_Price_HT, Discount_Pct, Line_Total_HT
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            doc_id, idx, pid,
                            str(ln.get("designation") or "").strip(),
                            str(ln.get("unit_label") or "U").strip() or "U",
                            qty, pu, disc, l_ht,
                        ),
                    )
                if deduct_stock:
                    self._apply_stock_delta_locked(cur, lines, doc_num, user_id, is_deduct=True)
                conn.commit()
                return self.get_document(doc_id) or {"Doc_ID": doc_id, "Doc_Number": doc_num}
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()

    def update_document(
        self,
        doc_id: int,
        doc_type: str,
        lines: List[Dict[str, Any]],
        client_name: str,
        doc_date: Optional[str] = None,
        client_id: Optional[int] = None,
        client_address: str = "",
        client_phone: str = "",
        client_rc: str = "",
        client_nif: str = "",
        client_nis: str = "",
        client_ai: str = "",
        payment_mode: str = "ESPECES",
        apply_tva: bool = True,
        tva_rate: Decimal = DEFAULT_TVA_RATE,
        apply_timbre: bool = False,
        deduct_stock: bool = False,
        notes: str = "",
        user_id: int = 1,
    ) -> Dict[str, Any]:
        self.ensure_schema()
        if not lines:
            raise ValueError("Le document doit contenir au moins une ligne.")
        if str(doc_type or "").upper() == "PROFORMA":
            deduct_stock = False
        d_obj = (
            datetime.strptime(str(doc_date)[:10], "%Y-%m-%d").date()
            if doc_date
            else date.today()
        )
        totals = compute_document_totals(lines, apply_tva=apply_tva, tva_rate=tva_rate, apply_timbre=apply_timbre)

        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                conn.start_transaction()
                cur.execute(
                    "SELECT * FROM Commercial_Documents WHERE Doc_ID = %s FOR UPDATE",
                    (int(doc_id),),
                )
                old_doc = cur.fetchone()
                if not old_doc:
                    raise ValueError(f"Document #{doc_id} introuvable.")
                doc_num = old_doc["Doc_Number"]
                if int(old_doc.get("Stock_Deducted") or 0) == 1:
                    cur.execute("SELECT * FROM Commercial_Document_Lines WHERE Doc_ID = %s", (int(doc_id),))
                    old_lines = cur.fetchall() or []
                    self._apply_stock_delta_locked(cur, old_lines, doc_num, user_id, is_deduct=False)

                cur.execute("DELETE FROM Commercial_Document_Lines WHERE Doc_ID = %s", (int(doc_id),))
                cur.execute(
                    """
                    UPDATE Commercial_Documents SET
                        Doc_Type = %s, Doc_Date = %s, Client_ID = %s, Client_Name = %s,
                        Client_Address = %s, Client_Phone = %s, Client_RC = %s,
                        Client_NIF = %s, Client_NIS = %s, Client_AI = %s,
                        Payment_Mode = %s, Apply_TVA = %s, TVA_Rate = %s, Apply_Timbre = %s,
                        Total_HT = %s, Total_TVA = %s, Timbre_Amount = %s, Total_TTC = %s,
                        Stock_Deducted = %s, Notes = %s
                    WHERE Doc_ID = %s
                    """,
                    (
                        str(doc_type or old_doc["Doc_Type"]).upper(), d_obj,
                        int(client_id) if client_id else None, str(client_name or "").strip(),
                        str(client_address or "").strip(), str(client_phone or "").strip(),
                        str(client_rc or "").strip(), str(client_nif or "").strip(),
                        str(client_nis or "").strip(), str(client_ai or "").strip(),
                        str(payment_mode or "ESPECES"), int(bool(apply_tva)), totals["tva_rate"], int(bool(apply_timbre)),
                        totals["total_ht"], totals["total_tva"], totals["timbre_amount"], totals["total_ttc"],
                        int(bool(deduct_stock)), str(notes or "").strip(), int(doc_id),
                    ),
                )
                for idx, ln in enumerate(lines):
                    qty = _q2(ln.get("quantity") or 0)
                    pu = _q2(ln.get("unit_price_ht") or 0)
                    disc = _q2(ln.get("discount_pct") or 0)
                    l_ht = _q2((qty * pu) * (Decimal("1.00") - disc / Decimal("100.00")))
                    pid = int(ln["product_id"]) if ln.get("product_id") else None
                    cur.execute(
                        """
                        INSERT INTO Commercial_Document_Lines (
                            Doc_ID, Line_Order, Product_ID, Designation, Unit_Label,
                            Quantity, Unit_Price_HT, Discount_Pct, Line_Total_HT
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            int(doc_id), idx, pid,
                            str(ln.get("designation") or "").strip(),
                            str(ln.get("unit_label") or "U").strip() or "U",
                            qty, pu, disc, l_ht,
                        ),
                    )
                if deduct_stock:
                    self._apply_stock_delta_locked(cur, lines, doc_num, user_id, is_deduct=True)
                conn.commit()
                return self.get_document(doc_id) or {"Doc_ID": doc_id, "Doc_Number": doc_num}
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()

    def convert_document(
        self, source_doc_id: int, target_type: str, user_id: int = 1, deduct_stock: bool = False
    ) -> Dict[str, Any]:
        src = self.get_document(source_doc_id)
        if not src:
            raise ValueError(f"Document #{source_doc_id} introuvable.")
        lines = [
            {
                "product_id": ln.get("Product_ID"),
                "designation": ln.get("Designation"),
                "unit_label": ln.get("Unit_Label") or "U",
                "quantity": float(ln.get("Quantity") or 0),
                "unit_price_ht": float(ln.get("Unit_Price_HT") or 0),
                "discount_pct": float(ln.get("Discount_Pct") or 0),
            }
            for ln in (src.get("lines") or [])
        ]
        # Avoid double-deducting if source already deducted stock
        effective_deduct = bool(deduct_stock) and not bool(src.get("Stock_Deducted"))
        return self.create_document(
            doc_type=target_type,
            lines=lines,
            client_name=str(src.get("Client_Name") or ""),
            client_id=src.get("Client_ID"),
            client_address=str(src.get("Client_Address") or ""),
            client_phone=str(src.get("Client_Phone") or ""),
            client_rc=str(src.get("Client_RC") or ""),
            client_nif=str(src.get("Client_NIF") or ""),
            client_nis=str(src.get("Client_NIS") or ""),
            client_ai=str(src.get("Client_AI") or ""),
            payment_mode=str(src.get("Payment_Mode") or "ESPECES"),
            apply_tva=bool(src.get("Apply_TVA")),
            tva_rate=_q2(src.get("TVA_Rate") or DEFAULT_TVA_RATE),
            apply_timbre=bool(src.get("Apply_Timbre")),
            deduct_stock=effective_deduct,
            notes=str(src.get("Notes") or ""),
            source_doc_id=int(src["Doc_ID"]),
            source_doc_number=str(src["Doc_Number"]),
            user_id=user_id,
        )

    def cancel_document(self, doc_id: int, user_id: int = 1) -> None:
        self.ensure_schema()
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                conn.start_transaction()
                cur.execute(
                    "SELECT * FROM Commercial_Documents WHERE Doc_ID = %s FOR UPDATE",
                    (int(doc_id),),
                )
                doc = cur.fetchone()
                if not doc:
                    raise ValueError(f"Document #{doc_id} introuvable.")
                if str(doc.get("Status") or "").upper() == "CANCELLED":
                    return
                if int(doc.get("Stock_Deducted") or 0) == 1:
                    cur.execute("SELECT * FROM Commercial_Document_Lines WHERE Doc_ID = %s", (int(doc_id),))
                    lines = cur.fetchall() or []
                    self._apply_stock_delta_locked(cur, lines, doc["Doc_Number"], user_id, is_deduct=False)
                cur.execute(
                    "UPDATE Commercial_Documents SET Status = 'CANCELLED', Stock_Deducted = 0 WHERE Doc_ID = %s",
                    (int(doc_id),),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                cur.close()
