# database/sales_manager/_queries.py

import logging
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import mysql.connector

from ..pos_feature_manager import PAYMENT_METHODS, POSFeatureManager, money
from ..system_logger import active_user_id, log_methods
from ui.formatting import format_money


class SalesQueriesMixin:
    """Consultation des factures, détails profitables et historique unifié des ventes."""

    def get_invoice_by_id(self, invoice_id):
        """
        جلب فاتورة محددة مع تفاصيلها.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                
                # الفاتورة
                query = "SELECT * FROM Sales_Invoices WHERE Invoice_ID = %s"
                cursor.execute(query, (invoice_id,))
                invoice = cursor.fetchone()
                
                if invoice:
                    # التفاصيل
                    detail_query = """
                        SELECT sd.*, p.Product_Name, b.Lot_Number, b.Expiry_Date
                        FROM Sales_Details sd
                        JOIN Products_Master p ON sd.Product_ID = p.Product_ID
                        JOIN Inventory_Batches b ON sd.Batch_ID = b.Batch_ID
                        WHERE sd.Invoice_ID = %s
                    """
                    cursor.execute(detail_query, (invoice_id,))
                    details = cursor.fetchall()
                    if not details and invoice.get('Order_ID'):
                        details = self._get_theoretical_order_details_for_invoice(cursor, invoice['Order_ID'], invoice_id)
                    invoice['details'] = details
                    cursor.execute(
                        "SELECT * FROM POS_Sale_Payments WHERE Invoice_ID = %s ORDER BY Payment_Line_No",
                        (invoice_id,),
                    )
                    payments = cursor.fetchall()
                    if not payments and (
                        float(invoice.get('Amount_Paid_Cash') or 0) > 0
                        or float(invoice.get('Amount_Paid_Card') or 0) > 0
                        or float(invoice.get('Amount_Paid_Wallet') or 0) > 0
                    ):
                        payments = []
                        if float(invoice.get('Amount_Paid_Cash') or 0) > 0:
                            payments.append({
                                'Payment_Method': 'Cash',
                                'Amount': float(invoice['Amount_Paid_Cash']),
                                'Payment_Date': invoice.get('Invoice_Date'),
                            })
                        if float(invoice.get('Amount_Paid_Card') or 0) > 0:
                            payments.append({
                                'Payment_Method': 'Card',
                                'Amount': float(invoice['Amount_Paid_Card']),
                                'Payment_Date': invoice.get('Invoice_Date'),
                            })
                        if float(invoice.get('Amount_Paid_Wallet') or 0) > 0:
                            payments.append({
                                'Payment_Method': 'Versement / Portefeuille',
                                'Amount': float(invoice['Amount_Paid_Wallet']),
                                'Payment_Date': invoice.get('Invoice_Date'),
                            })
                    invoice['payments'] = payments

                return invoice
        except mysql.connector.Error as e:
            logging.error(f"Error fetching invoice {invoice_id}: {e}")
            raise


    def _get_theoretical_order_details_for_invoice(self, cursor, order_id, invoice_id=None):
        """
        جلب تفاصيل الطلبية النظرية والأرقام التسلسليّة الخارجة لفواتير المكاتب (Bon C / Bon Crédit / Bon de Livraison).
        """
        try:
            cursor.execute(
                """
                SELECT
                    l.Line_ID,
                    l.Order_ID,
                    l.Product_ID,
                    l.Requested_Color,
                    l.Quantity_Ordered AS Qty_Sold,
                    l.Quantity_Dispatched,
                    l.Unit_Price_HT,
                    0.0 AS Discount_Percent,
                    l.Tax_Rate AS TVA_Percent,
                    ROUND(l.Quantity_Ordered * l.Unit_Price_HT, 2) AS Line_Total_HT,
                    l.Line_Total_TTC,
                    l.Unit_Price_TTC,
                    p.Product_Name,
                    COALESCE(p.Brand_Mark, '') AS Brand_Mark,
                    COALESCE(l.Requested_Color, p.Color_Finish, '') AS Color_Finish,
                    (
                        SELECT GROUP_CONCAT(ps.Serial_Number SEPARATOR ', ')
                        FROM Delivery_Exit_Bonds deb
                        JOIN Delivery_Exit_Serials des ON deb.Exit_Bond_ID = des.Exit_Bond_ID
                        JOIN Product_Serials ps ON des.Serial_ID = ps.Serial_ID
                        WHERE deb.Order_ID = l.Order_ID AND ps.Product_ID = l.Product_ID
                    ) AS Dispatched_Serials,
                    COALESCE(
                        (
                            SELECT AVG(COALESCE(ib.Unit_Price_Received, 0))
                            FROM Inventory_Batches ib
                            WHERE ib.Product_ID = l.Product_ID
                        ),
                        0.0
                    ) AS Unit_Price_Received
                FROM Sales_Order_Lines_Theoretical l
                JOIN Products_Master p ON l.Product_ID = p.Product_ID
                WHERE l.Order_ID = %s
                ORDER BY l.Line_ID ASC
                """,
                (int(order_id),),
            )
            lines = cursor.fetchall() or []
            result = []
            for ln in lines:
                qty = float(ln.get('Qty_Sold') or 0)
                line_ht = float(ln.get('Line_Total_HT') or 0.0)
                unit_cost = float(ln.get('Unit_Price_Received') or 0.0)
                serials_str = ln.get('Dispatched_Serials')
                lot_display = f"S/N: {serials_str}" if serials_str else "En attente Bon de Sortie"
                brand = ln.get('Brand_Mark') or ''
                color = ln.get('Color_Finish') or ''
                prod_label = ln.get('Product_Name') or ''
                if brand and brand.lower() not in prod_label.lower():
                    prod_label = f"{brand} - {prod_label}"
                if color and color.lower() not in ("standard", "-"):
                    prod_label = f"{prod_label} ({color})"
                result.append({
                    'Detail_ID': None,
                    'Line_ID': ln.get('Line_ID'),
                    'Invoice_ID': invoice_id,
                    'Order_ID': order_id,
                    'Batch_ID': None,
                    'Product_ID': ln.get('Product_ID'),
                    'Product_Name': prod_label,
                    'Lot_Number': lot_display,
                    'Expiry_Date': None,
                    'Qty_Sold': int(qty),
                    'Unit_Price_HT': float(ln.get('Unit_Price_HT') or 0.0),
                    'Discount_Percent': 0.0,
                    'TVA_Percent': float(ln.get('TVA_Percent') or 19.0),
                    'Line_Total_HT': line_ht,
                    'Line_Total_TTC': float(ln.get('Line_Total_TTC') or 0.0),
                    'Unit_Price_Received': unit_cost,
                    'Line_Profit': round(line_ht - (qty * unit_cost), 2),
                    'Is_Theoretical_Order_Line': True,
                })
            return result
        except Exception as err:
            logging.error(f"Error fetching theoretical order details for Order #{order_id}: {err}")
            return []


    def get_sales_with_profit(self, start_date=None, end_date=None, client_id=None):
        """
        جلب الفواتير مع حساب الفائدة (الربح) لكل فاتورة وللفترة المحددة.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                
                query = """
                    SELECT 
                        i.Invoice_ID, i.Invoice_No, i.Invoice_Date, i.Status, i.Total_Amount_HT, i.Total_Amount_TTC,
                        i.Total_Discount, i.Total_TVA, i.Payment_Method, i.Terminal_ID, i.Cash_Session_ID, i.Created_By,
                        i.Client_ID, i.Sale_Type, i.Due_Date,
                        i.Order_ID, i.Bond_Settlement_Type, i.Delivery_Status,
                        i.Amount_Paid_Cash, i.Amount_Paid_Card, i.Amount_Paid_Wallet, i.Amount_Remaining_Credit,
                        DATEDIFF(CURRENT_DATE, i.Due_Date) AS Days_Overdue,
                        COALESCE(NULLIF(u.Full_Name, ''), u.Username, 'Admin') AS User_Name,
                        COALESCE((SELECT GROUP_CONCAT(CONCAT(pp.Payment_Method, ': ', FORMAT(pp.Amount, 2)) SEPARATOR ' | ') FROM POS_Sale_Payments pp WHERE pp.Invoice_ID = i.Invoice_ID), i.Payment_Method) AS Payment_Summary,
                        CASE 
                            WHEN i.Bond_Settlement_Type IS NOT NULL OR i.Order_ID IS NOT NULL
                            THEN LEAST(
                                i.Total_Amount_TTC,
                                ROUND(
                                    COALESCE(i.Amount_Paid_Cash, 0.0)
                                    + COALESCE(i.Amount_Paid_Card, 0.0)
                                    + COALESCE(i.Amount_Paid_Wallet, 0.0)
                                    + COALESCE((SELECT SUM(cp.Amount) FROM Client_Payments cp WHERE cp.Invoice_ID = i.Invoice_ID), 0.0),
                                    2
                                )
                            )
                            WHEN EXISTS (SELECT 1 FROM POS_Sale_Payments pp WHERE pp.Invoice_ID = i.Invoice_ID)
                                 OR EXISTS (SELECT 1 FROM Client_Payments cp WHERE cp.Invoice_ID = i.Invoice_ID)
                            THEN COALESCE((SELECT SUM(pp.Amount) FROM POS_Sale_Payments pp WHERE pp.Invoice_ID = i.Invoice_ID AND pp.Payment_Method != 'Credit'), 0)
                               + COALESCE((SELECT SUM(cp.Amount) FROM Client_Payments cp WHERE cp.Invoice_ID = i.Invoice_ID), 0)
                            WHEN i.Payment_Method = 'Credit' THEN 0.0
                            ELSE i.Total_Amount_TTC
                        END AS Paid_Amount,
                        COALESCE((SELECT SUM(pp.Change_Amount) FROM POS_Sale_Payments pp WHERE pp.Invoice_ID = i.Invoice_ID), 0) AS Change_Amount,
                        t.Terminal_Name, s.Session_No,
                        c.Client_Name,
                        COALESCE(
                            NULLIF(SUM(sd.Qty_Sold * COALESCE(b.Unit_Price_Received, 0)), 0),
                            (
                                SELECT SUM(
                                    sol.Quantity_Ordered * COALESCE(
                                        (
                                            SELECT AVG(COALESCE(ib.Unit_Price_Received, 0))
                                            FROM Inventory_Batches ib
                                            WHERE ib.Product_ID = sol.Product_ID
                                        ),
                                        0
                                    )
                                )
                                FROM Sales_Order_Lines_Theoretical sol
                                WHERE sol.Order_ID = i.Order_ID
                            ),
                            0
                        ) AS Total_Cost,
                        COALESCE(SUM(sd.Line_Total_HT - (sd.Qty_Sold * COALESCE(b.Unit_Price_Received, 0))), 0) AS Total_Profit
                    FROM Sales_Invoices i
                    LEFT JOIN Clients c ON i.Client_ID = c.Client_ID
                    LEFT JOIN POS_Terminals t ON i.Terminal_ID = t.Terminal_ID
                    LEFT JOIN POS_Cash_Sessions s ON i.Cash_Session_ID = s.Cash_Session_ID
                    LEFT JOIN Users u ON i.Created_By = u.User_ID
                    LEFT JOIN Sales_Details sd ON i.Invoice_ID = sd.Invoice_ID
                    LEFT JOIN Inventory_Batches b ON sd.Batch_ID = b.Batch_ID
                    WHERE 1=1
                """
                params = []
                
                if start_date:
                    query += " AND i.Invoice_Date >= %s"
                    params.append(start_date)
                if end_date:
                    query += " AND i.Invoice_Date <= %s"
                    params.append(end_date)
                if client_id:
                    query += " AND i.Client_ID = %s"
                    params.append(client_id)
                    
                query += """
                    GROUP BY i.Invoice_ID
                    ORDER BY i.Invoice_Date DESC, i.Invoice_ID DESC
                """
                
                cursor.execute(query, tuple(params))
                results = cursor.fetchall() or []
                for r in results:
                    if r.get('Order_ID') and float(r.get('Total_Profit') or 0.0) == 0.0:
                        ht_val = float(r.get('Total_Amount_HT') or r.get('Total_Amount_TTC') or 0.0)
                        cost_val = float(r.get('Total_Cost') or 0.0)
                        r['Total_Profit'] = round(ht_val - cost_val, 2)
                    bond_st = str(r.get('Bond_Settlement_Type') or '').upper()
                    if bond_st:
                        parts = []
                        c_paid = float(r.get('Amount_Paid_Cash') or 0.0)
                        k_paid = float(r.get('Amount_Paid_Card') or 0.0)
                        w_paid = float(r.get('Amount_Paid_Wallet') or 0.0)
                        rem_cred = float(r.get('Total_Amount_TTC') or 0.0) - float(r.get('Paid_Amount') or 0.0)
                        if c_paid > 0:
                            parts.append(f"Espèces: {format_money(c_paid)}")
                        if k_paid > 0:
                            parts.append(f"Carte: {format_money(k_paid)}")
                        if w_paid > 0:
                            parts.append(f"Portefeuille: {format_money(w_paid)}")
                        if rem_cred > 0.009:
                            parts.append(f"Reste: {format_money(rem_cred)}")
                        if parts:
                            r['Payment_Summary'] = " | ".join(parts)
                return results
        except mysql.connector.Error as e:
            logging.error(f"Error fetching sales with profit: {e}")
            return []


    def get_sales_operations_history(self, start_date=None, end_date=None, client_id=None):
        rows = []
        invoices = self.get_sales_with_profit(start_date, end_date, client_id)
        for inv in invoices:
            inv['Row_Type'] = 'Sale'
            inv['Event_Date'] = inv.get('Invoice_Date')
            sale_type = inv.get('Sale_Type')
            bond_type = str(inv.get('Bond_Settlement_Type') or '').upper()
            inv_no = str(inv.get('Invoice_No') or '').upper()
            if bond_type == 'BON_C_CASH' or inv_no.startswith('FAC-BC-'):
                inv['Operation_Label'] = 'Paiement Complet (PC)'
            elif bond_type == 'BON_CREDIT' or inv_no.startswith('FAC-BCR-'):
                inv['Operation_Label'] = 'Paiement à Crédit (CR)'
            elif bond_type == 'BON_LIVRAISON' or inv_no.startswith('FAC-BL-'):
                inv['Operation_Label'] = 'Paiement à la Livraison (PL)'
            elif bond_type == 'BON_VERSEMENT' or inv_no.startswith('FAC-VRS-'):
                inv['Operation_Label'] = 'Versement'
            elif sale_type == 'Wholesale':
                inv['Operation_Label'] = 'Vente en Gros'
            elif sale_type == 'Retail_POS':
                inv['Operation_Label'] = 'Vente Détail (POS)'
            else:
                inv['Operation_Label'] = 'Vente'
            inv['Amount_Entered'] = None
            inv['Caisse_Label'] = (
                inv.get('Terminal_Name')
                or ("Caisse Bureaux" if bond_type else ("Gros B2B" if sale_type == 'Wholesale' else "-"))
            )
            rows.append(inv)

        # Include Bon de Retour (Return_Bonds) so returns with Versement Virtuel appear in Sales History
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                ret_query = """
                    SELECT
                        rb.Return_Bond_ID,
                        rb.Return_Bond_Number,
                        rb.Original_Invoice_ID,
                        rb.Client_ID,
                        rb.Return_Reason,
                        rb.Total_Return_Value,
                        rb.Return_Date,
                        COALESCE(c.Client_Name, 'Client Comptoir') AS Client_Name,
                        COALESCE(NULLIF(u.Full_Name, ''), u.Username, 'Caissier') AS User_Name
                    FROM Return_Bonds rb
                    LEFT JOIN Clients c ON rb.Client_ID = c.Client_ID
                    LEFT JOIN Users u ON rb.Received_By_User_ID = u.User_ID
                    WHERE 1=1
                """
                ret_params = []
                if start_date:
                    ret_query += " AND rb.Return_Date >= %s"
                    ret_params.append(start_date)
                if end_date:
                    ret_query += " AND rb.Return_Date <= %s"
                    ret_params.append(end_date)
                if client_id:
                    ret_query += " AND rb.Client_ID = %s"
                    ret_params.append(client_id)
                cursor.execute(ret_query, tuple(ret_params))
                for rb in cursor.fetchall() or []:
                    amt = float(rb.get('Total_Return_Value') or 0.0)
                    rows.append({
                        'Row_Type': 'Return',
                        'Operation_ID': f"RET-{rb['Return_Bond_ID']}",
                        'Invoice_ID': rb.get('Original_Invoice_ID'),
                        'Invoice_No': rb.get('Return_Bond_Number'),
                        'Invoice_Date': rb.get('Return_Date'),
                        'Event_Date': rb.get('Return_Date'),
                        'Operation_Label': 'Bon de Retour (Avoir Virtuel)',
                        'Client_Name': rb.get('Client_Name') or 'Client Comptoir',
                        'Status': 'Returned',
                        'Due_Date': None,
                        'Days_Overdue': None,
                        'Terminal_Name': 'Caisse Bureaux',
                        'Caisse_Label': 'Caisse Bureaux',
                        'User_Name': rb.get('User_Name') or 'Caissier',
                        'Payment_Method': 'Versement Virtuel',
                        'Payment_Summary': f"Versement Virtuel: {format_money(amt)}",
                        'Paid_Amount': amt,
                        'Total_Amount_HT': amt,
                        'Total_Amount_TTC': amt,
                        'Total_Cost': 0.0,
                        'Total_Profit': 0.0,
                    })
        except Exception as ret_err:
            logging.debug(f"Return_Bonds lookup skipped in history: {ret_err}")

        if client_id:
            rows.sort(key=lambda row: str(row.get('Event_Date') or row.get('Invoice_Date') or ""), reverse=True)
            return rows

        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT
                        s.Cash_Session_ID, s.Session_No, s.Status,
                        s.Opening_Amount, s.Expected_Cash, s.Expected_Card, s.Expected_Transfer,
                        s.Counted_Cash, s.Cash_Difference, s.Opened_At, s.Closed_At,
                        COALESCE(tot.Expected_Total, 0) AS Expected_Total,
                        t.Terminal_Name, t.Terminal_Code,
                        COALESCE(open_user.Full_Name, open_user.Username) AS Opened_By_Name,
                        COALESCE(close_user.Full_Name, close_user.Username) AS Closed_By_Name
                    FROM POS_Cash_Sessions s
                    LEFT JOIN POS_Terminals t ON s.Terminal_ID = t.Terminal_ID
                    LEFT JOIN Users open_user ON s.Opened_By = open_user.User_ID
                    LEFT JOIN Users close_user ON s.Closed_By = close_user.User_ID
                    LEFT JOIN (
                        SELECT Cash_Session_ID, SUM(Total_Amount_TTC) AS Expected_Total
                        FROM Sales_Invoices
                        WHERE Status <> 'Cancelled'
                        GROUP BY Cash_Session_ID
                    ) tot ON s.Cash_Session_ID = tot.Cash_Session_ID
                    WHERE 1=1
                """
                params = []
                if start_date:
                    query += " AND (DATE(s.Opened_At) >= %s OR DATE(s.Closed_At) >= %s)"
                    params.extend([start_date, start_date])
                if end_date:
                    query += " AND (DATE(s.Opened_At) <= %s OR DATE(s.Closed_At) <= %s)"
                    params.extend([end_date, end_date])
                cursor.execute(query, tuple(params))
                sessions = cursor.fetchall()
        except mysql.connector.Error as e:
            logging.error(f"Error fetching sales operation history: {e}")
            sessions = []

        def event_in_range(value):
            if not value:
                return False
            date_text = str(value)[:10]
            if start_date and date_text < str(start_date):
                return False
            if end_date and date_text > str(end_date):
                return False
            return True

        for session in sessions:
            caisse_label = session.get('Terminal_Name') or session.get('Terminal_Code') or "-"
            if event_in_range(session.get('Opened_At')):
                rows.append({
                    'Row_Type': 'Cash_Open',
                    'Operation_ID': f"OPEN-{session['Cash_Session_ID']}",
                    'Cash_Session_ID': session['Cash_Session_ID'],
                    'Invoice_No': session.get('Session_No'),
                    'Invoice_ID': None,
                    'Invoice_Date': session.get('Opened_At'),
                    'Event_Date': session.get('Opened_At'),
                    'Operation_Label': 'Ouverture caisse',
                    'Client_Name': f"Fond Initial: {format_money(session.get('Opening_Amount') or 0)} DA",
                    'Status': 'Open',
                    'Total_Amount_HT': 0,
                    'Total_Amount_TTC': 0,
                    'Total_Cost': 0,
                    'Total_Profit': 0,
                    'Payment_Method': '-',
                    'Terminal_Name': caisse_label,
                    'Caisse_Label': caisse_label,
                    'Session_No': session.get('Session_No'),
                    'User_Name': session.get('Opened_By_Name') or "-",
                    'Amount_Entered': session.get('Opening_Amount'),
                    'Opening_Amount': session.get('Opening_Amount'),
                    'Counted_Cash': None,
                    'Cash_Difference': None,
                })
            if event_in_range(session.get('Closed_At')):
                expected_total = session.get('Expected_Total') or 0
                diff = float(session.get('Cash_Difference') or 0)
                diff_sign = "+" if diff > 0 else ""
                diff_txt = f"Écart: {diff_sign}{format_money(diff)} DA"
                rows.append({
                    'Row_Type': 'Cash_Close',
                    'Operation_ID': f"CLOSE-{session['Cash_Session_ID']}",
                    'Cash_Session_ID': session['Cash_Session_ID'],
                    'Invoice_No': session.get('Session_No'),
                    'Invoice_ID': None,
                    'Invoice_Date': session.get('Closed_At'),
                    'Event_Date': session.get('Closed_At'),
                    'Operation_Label': 'Cloture caisse',
                    'Client_Name': (
                        f"Sortie/Compté: {format_money(session.get('Counted_Cash') or 0)} DA | {diff_txt}"
                    ),
                    'Status': 'Closed',
                    'Total_Amount_HT': 0,
                    'Total_Amount_TTC': expected_total,
                    'Total_Cost': 0,
                    'Total_Profit': 0,
                    'Payment_Method': '-',
                    'Terminal_Name': caisse_label,
                    'Caisse_Label': caisse_label,
                    'Session_No': session.get('Session_No'),
                    'User_Name': session.get('Closed_By_Name') or "-",
                    'Amount_Entered': session.get('Counted_Cash'),
                    'Opening_Amount': session.get('Opening_Amount'),
                    'Counted_Cash': session.get('Counted_Cash'),
                    'Cash_Difference': session.get('Cash_Difference'),
                })

        def sort_key(row):
            value = row.get('Event_Date') or row.get('Invoice_Date') or ""
            return str(value)

        rows.sort(key=sort_key, reverse=True)
        return rows


    def get_invoice_details_with_profit(self, invoice_id):
        """
        جلب تفاصيل فاتورة مع حساب الربح لكل عنصر.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT 
                        sd.*, 
                        p.Product_Name, 
                        b.Lot_Number, 
                        b.Unit_Price_Received,
                        (sd.Line_Total_HT - (sd.Qty_Sold * b.Unit_Price_Received)) AS Line_Profit
                    FROM Sales_Details sd
                    JOIN Products_Master p ON sd.Product_ID = p.Product_ID
                    JOIN Inventory_Batches b ON sd.Batch_ID = b.Batch_ID
                    WHERE sd.Invoice_ID = %s
                """
                cursor.execute(query, (invoice_id,))
                details = cursor.fetchall() or []
                if not details:
                    cursor.execute("SELECT Order_ID FROM Sales_Invoices WHERE Invoice_ID = %s", (invoice_id,))
                    inv_row = cursor.fetchone()
                    if inv_row and inv_row.get('Order_ID'):
                        details = self._get_theoretical_order_details_for_invoice(cursor, inv_row['Order_ID'], invoice_id)
                return details
        except mysql.connector.Error as e:
            logging.error(f"Error fetching invoice details with profit: {e}")
            return []


