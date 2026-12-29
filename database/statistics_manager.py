# database/statistics_manager.py

import logging
from datetime import datetime
from decimal import Decimal
from .system_logger import log_methods

@log_methods()
class StatisticsManager:
    """
    Gestionnaire avancé des statistiques et du tableau de bord.
    Fournit des données financières précises (Coût Réel TTC avec Remise), des alertes intelligentes,
    et une conversion précise des unités de stock vers les unités d'usage.
    """
    def __init__(self, db_instance):
        self.db = db_instance

    def get_kpi_summary(self):
        """
        واجهة القياس الرئيسية (Dashboard).
        تم التعديل: حساب الاستهلاك والحذف يعرض الآن (وحدات الاستخدام - Tests/Units)
        بدلاً من (وحدات المخزون - Boxes) لإزالة الفواصل العشرية غير المرغوبة في العدد.
        """
        stats = {
            'total_products': 0,
            'total_stock_value': Decimal('0.00'),
            'total_consumed_units': 0,        # تم تغيير النوع إلى int ليكون رقم صحيح
            'total_consumed_value': Decimal('0.00'),
            'total_waste_units': 0,           # تم تغيير النوع إلى int ليكون رقم صحيح
            'total_waste_value': Decimal('0.00'),
            'critical_alerts': 0
        }
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()

                # 1. عدد المنتجات النشطة حالياً
                cursor.execute("SELECT COUNT(*) FROM Products_Master WHERE Deleted_At IS NULL")
                stats['total_products'] = cursor.fetchone()[0]

                # 2. قيمة المخزون الحالي (المتوفر فقط)
                query_stock_val = """
                    SELECT SUM(
                        ib.Quantity_Current *
                        COALESCE(ib.Unit_Price_Received, 0) *
                        (1 - COALESCE(ib.Discount_Percent, 0) / 100.0) *
                        (1 + COALESCE(ib.Tax_Rate_Percent, 0) / 100.0)
                    )
                    FROM Inventory_Batches ib
                    JOIN Products_Master pm ON ib.Product_ID = pm.Product_ID
                    WHERE ib.Quantity_Current > 0
                    AND ib.Status = 'Available'
                    AND pm.Deleted_At IS NULL
                """
                cursor.execute(query_stock_val)
                val = cursor.fetchone()[0]
                stats['total_stock_value'] = Decimal(str(val)) if val else Decimal('0.00')

                # 3. حساب الاستهلاك (Consumption) - وحدة الاستخدام (Tests)
                # التعديل: تم إزالة القسمة في العمود الأول لعرض عدد الاختبارات الفعلي
                query_consumption = """
                    SELECT
                        -- العمود 1: الكمية (عدد الاختبارات/الوحدات المفتوحة)
                        SUM(ABS(sml.Qty_Change)),

                        -- العمود 2: القيمة المالية (تبقى معادلة القسمة هنا ضرورية لحساب التكلفة الجزئية من العلبة)
                        SUM(
                            (ABS(sml.Qty_Change) / COALESCE(NULLIF(pm.Usage_Qty_Per_Stock_Unit, 0), 1)) *
                            COALESCE(ib.Unit_Price_Received, 0) *
                            (1 - COALESCE(ib.Discount_Percent, 0) / 100.0) *
                            (1 + COALESCE(ib.Tax_Rate_Percent, 0) / 100.0)
                        )
                    FROM Stock_Movement_Log sml
                    LEFT JOIN Products_Master pm ON sml.Product_ID = pm.Product_ID
                    LEFT JOIN Inventory_Batches ib ON sml.Batch_ID = ib.Batch_ID
                    WHERE sml.Movement_Type IN ('Patient_Test', 'QC_Run')
                """
                cursor.execute(query_consumption)
                row_cons = cursor.fetchone()
                if row_cons:
                    # تحويل الكمية إلى int لإزالة الفواصل
                    stats['total_consumed_units'] = int(row_cons[0]) if row_cons[0] is not None else 0
                    stats['total_consumed_value'] = Decimal(str(row_cons[1])) if row_cons[1] is not None else Decimal('0.00')

                # 4. حساب الحذف/التلف (Waste) - وحدة الاستخدام والقيمة المالية الدقيقة
                query_waste = """
                    SELECT
                        -- العمود 1: الكمية الإجمالية بوحدة الاستخدام/الوحدات
                        SUM(
                            CASE
                                WHEN sml.Container_ID IS NOT NULL OR LOWER(COALESCE(sml.Unit_Used, '')) = LOWER(COALESCE(pm.Usage_Unit, ''))
                                    THEN ABS(sml.Qty_Change)
                                ELSE ABS(sml.Qty_Change) * COALESCE(NULLIF(pm.Usage_Qty_Per_Stock_Unit, 0), 1)
                            END
                        ),

                        -- العمود 2: القيمة المالية الإجمالية للفاقد (TTC مع التخفيض والضريبة)
                        SUM(
                            (
                                CASE
                                    WHEN sml.Container_ID IS NOT NULL OR LOWER(COALESCE(sml.Unit_Used, '')) = LOWER(COALESCE(pm.Usage_Unit, ''))
                                        THEN ABS(sml.Qty_Change) / COALESCE(NULLIF(pm.Usage_Qty_Per_Stock_Unit, 0), 1)
                                    ELSE ABS(sml.Qty_Change)
                                END
                            ) *
                            COALESCE(
                                NULLIF(ib.Unit_Price_Received, 0),
                                (SELECT NULLIF(ib2.Unit_Price_Received, 0) FROM Inventory_Batches ib2 WHERE ib2.Product_ID = pm.Product_ID AND ib2.Unit_Price_Received > 0 ORDER BY ib2.Batch_ID DESC LIMIT 1),
                                0.0
                            ) *
                            (1 - COALESCE(ib.Discount_Percent, 0) / 100.0) *
                            (1 + COALESCE(ib.Tax_Rate_Percent, 0) / 100.0)
                        )
                    FROM Stock_Movement_Log sml
                    JOIN Products_Master pm ON sml.Product_ID = pm.Product_ID
                    LEFT JOIN Inventory_Batches ib ON sml.Batch_ID = ib.Batch_ID
                    WHERE sml.Movement_Type = 'Waste'
                """
                cursor.execute(query_waste)
                row_waste = cursor.fetchone()
                if row_waste:
                    # تحويل الكمية إلى int لإزالة الفواصل
                    stats['total_waste_units'] = int(row_waste[0]) if row_waste[0] is not None else 0
                    stats['total_waste_value'] = Decimal(str(row_waste[1])) if row_waste[1] is not None else Decimal('0.00')

                # 5. التنبيهات (Alerts)
                alerts = self.get_active_alerts()
                stats['critical_alerts'] = len(alerts)

                return stats
        except Exception as e:
            logging.error(f"Erreur KPIs: {e}")
            return stats

    def get_active_alerts(self):
        """
        جلب التنبيهات مع:
        1. الفلترة (العائلة والماركة).
        2. المنطق الديناميكي: (الكمية × أيام الإنذار).
        """
        alerts = []
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                today = datetime.now().date()

                # 1. تنبيهات انتهاء الصلاحية (Péremption) - مجمعة حسب المنتوج
                query_expiry = """
                    SELECT
                        p.Product_Name,
                        GROUP_CONCAT(DISTINCT b.Lot_Number SEPARATOR ', ') as Lot_Number,
                        MIN(b.Expiry_Date) as Expiry_Date,
                        SUM(b.Quantity_Current) as Total_Qty,
                        MIN(p.Alert_Before_Expiry_Days) as Alert_Before_Expiry_Days,
                        COALESCE(pf.Family_Name, 'Autre') as Family_Name,
                        COALESCE(m.Manuf_Name, 'Autre') as Manuf_Name
                    FROM Inventory_Batches b
                    JOIN Products_Master p ON b.Product_ID = p.Product_ID
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    WHERE b.Quantity_Current > 0 AND b.Expiry_Date IS NOT NULL AND p.Deleted_At IS NULL AND p.Show_In_Alerts = TRUE
                    GROUP BY
                        p.Product_Name,
                        pf.Family_Name,
                        m.Manuf_Name
                    HAVING DATEDIFF(MIN(b.Expiry_Date), CURDATE()) <= (SUM(b.Quantity_Current) * COALESCE(MIN(p.Alert_Before_Expiry_Days), 2))
                """
                cursor.execute(query_expiry)
                for item in cursor.fetchall():
                    days_diff = (item['Expiry_Date'] - today).days
                    fixed_threshold = item['Alert_Before_Expiry_Days'] or 2

                    # تصنيف نوع الخطر
                    if days_diff <= fixed_threshold:
                        alert_type = "Péremption Urgente"
                        crit = "High"
                    else:
                        alert_type = "Péremption Anticipée"
                        crit = "Medium"

                    dynamic_threshold = item['Total_Qty'] * fixed_threshold

                    alerts.append({
                        "Product": item['Product_Name'],
                        "Type": alert_type,
                        "RawValue": days_diff,
                        "Details": f"Lots: {item['Lot_Number']} | Stock Total: {item['Total_Qty']} | Seuil: {dynamic_threshold}j",
                        "Family": item['Family_Name'],
                        "Brand": item['Manuf_Name'],
                        "Criticality": crit,
                        "TotalQty": item['Total_Qty'],
                        "BatchQty": item['Total_Qty']
                    })

                # 2. تنبيهات نفاد المخزون (Rupture)
                query_stock = """
                    SELECT
                        p.Product_Name,
                        MIN(p.Minimum_Stock_Level) as Minimum_Stock_Level,
                        COALESCE(SUM(b.Quantity_Current), 0) as Total,
                        COALESCE(pf.Family_Name, 'Autre') as Family_Name,
                        COALESCE(m.Manuf_Name, 'Autre') as Manuf_Name
                    FROM Products_Master p
                    LEFT JOIN Inventory_Batches b ON p.Product_ID = b.Product_ID AND b.Status='Available'
                    LEFT JOIN Product_Families pf ON p.Family_ID = pf.Family_ID
                    LEFT JOIN Manufacturers m ON p.Manuf_ID = m.Manuf_ID
                    WHERE p.Deleted_At IS NULL AND p.Show_In_Alerts = TRUE
                    GROUP BY
                        p.Product_Name,
                        pf.Family_Name,
                        m.Manuf_Name
                    HAVING COALESCE(SUM(b.Quantity_Current), 0) <= MIN(p.Minimum_Stock_Level)
                """
                cursor.execute(query_stock)
                for item in cursor.fetchall():
                    curr = float(item['Total'] or 0)
                    alerts.append({
                        "Product": item['Product_Name'],
                        "Type": "Rupture de Stock",
                        "RawValue": float(item['Total']),
                        "Details": f"Stock actuel: {item['Total']} (Min: {item['Minimum_Stock_Level']})",
                        "Family": item['Family_Name'],
                        "Brand": item['Manuf_Name'],
                        "Criticality": "High" if float(item['Total']) == 0 else "Medium",
                        "TotalQty": item['Total']
                    })

            return alerts
        except Exception as e:
            logging.error(f"Alerts Error: {e}")
            return []

    def get_all_families(self):
        """جلب جميع العائلات المفعلة لاستخدامها في الفلاتر."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT Family_ID, Family_Name FROM Product_Families WHERE Deleted_At IS NULL ORDER BY Family_Name")
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Error fetching families in stats manager: {e}")
            return []

    def get_all_manufacturers(self):
        """جلب جميع المصنعين/الماركات المفعلة لاستخدامها في الفلاتر."""
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT Manuf_ID, Manuf_Name FROM Manufacturers WHERE Deleted_At IS NULL ORDER BY Manuf_Name")
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Error fetching manufacturers in stats manager: {e}")
            return []

    def get_detailed_consumption_report(self, start_date, end_date, report_type='consumed', family_id=None, manuf_id=None, search_text=None):
        """
        تقرير التفاصيل مع دعم الفلترة بالعائلة، الماركة (المصنع)، والبحث باسم المنتج.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)

                if report_type == 'consumed':
                    mvt_types = "('Patient_Test', 'QC_Run')"
                else:
                    mvt_types = "('Waste')"

                query = f"""
                    SELECT
                        pm.Product_ID,
                        pm.Product_Name,
                        COALESCE(pf.Family_Name, 'Autre') as Family_Name,
                        COALESCE(m.Manuf_Name, 'Autre') as Manuf_Name,

                        -- وحدات القياس
                        pm.Stock_Unit as Stock_Unit,
                        COALESCE(pm.Usage_Unit, 'Unité') as Usage_Unit,

                        -- 1. الكمية بوحدة الاستخدام (Tests)
                        COALESCE(
                            SUM(ABS(sml.Qty_Change) * COALESCE(NULLIF(pm.Usage_Qty_Per_Stock_Unit, 0), 1)),
                            0
                        ) as total_qty_usage,

                        -- 2. الكمية بوحدة التخزين (Boîtes) - هي نفسها المخزنة
                        COALESCE(SUM(ABS(sml.Qty_Change)), 0) as total_qty_stock,

                        -- 3. التكلفة الإجمالية
                        COALESCE(
                            SUM(
                                ABS(sml.Qty_Change) *
                                COALESCE(ib.Unit_Price_Received, 0) *
                                (1 - COALESCE(ib.Discount_Percent, 0) / 100.0) *
                                (1 + COALESCE(ib.Tax_Rate_Percent, 0) / 100.0)
                            ),
                        0) as total_cost_ttc

                    FROM Stock_Movement_Log sml
                    LEFT JOIN Products_Master pm ON sml.Product_ID = pm.Product_ID
                    LEFT JOIN Product_Families pf ON pm.Family_ID = pf.Family_ID
                    LEFT JOIN Manufacturers m ON pm.Manuf_ID = m.Manuf_ID
                    LEFT JOIN Inventory_Batches ib ON sml.Batch_ID = ib.Batch_ID

                    WHERE sml.Movement_Type IN {mvt_types}
                      AND DATE(sml.Transaction_Date) BETWEEN %s AND %s
                """
                params = [start_date, end_date]

                if family_id:
                    query += " AND pm.Family_ID = %s"; params.append(family_id)
                if manuf_id:
                    query += " AND pm.Manuf_ID = %s"; params.append(manuf_id)
                if search_text:
                    term = f"%{search_text.lower()}%"
                    query += " AND (LOWER(pm.Product_Name) LIKE %s OR LOWER(COALESCE(pm.Barcode, '')) LIKE %s)"
                    params.extend([term, term])

                query += """
                    GROUP BY pm.Product_ID, pm.Product_Name, pf.Family_Name, m.Manuf_Name, pm.Stock_Unit, pm.Usage_Unit, pm.Usage_Qty_Per_Stock_Unit
                    ORDER BY total_cost_ttc DESC
                """
                cursor.execute(query, tuple(params))
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Erreur Consumption Report: {e}")
            return []

    def get_consumption_trend(self, start_date, end_date):
        """
        بيانات الاستهلاك (Sorties/Consommation).
        نحسب تكلفة المواد التي خرجت فعلياً (Tests, QC, Waste).
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT
                        DATE(sml.Transaction_Date) as date,
                        COUNT(sml.Movement_ID) as transaction_count,

                        -- حساب التكلفة: الكمية المستهلكة * سعر الشراء الصافي (بعد الخصم والضريبة)
                        SUM(ABS(sml.Qty_Change) * ib.Unit_Price_Received * (1 - COALESCE(ib.Discount_Percent, 0) / 100.0) * (1 + COALESCE(ib.Tax_Rate_Percent, 0) / 100.0)
                        ) as daily_value

                    FROM Stock_Movement_Log sml
                    JOIN Inventory_Batches ib ON sml.Batch_ID = ib.Batch_ID

                    -- تحديد أنواع الحركات التي تعتبر "خروج أموال/استهلاك"
                    WHERE sml.Movement_Type IN ('Patient_Test', 'QC_Run', 'Waste', 'Open_Pack')
                      AND DATE(sml.Transaction_Date) BETWEEN %s AND %s

                    GROUP BY DATE(sml.Transaction_Date)
                    ORDER BY date ASC
                """
                cursor.execute(query, (start_date, end_date))
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Erreur Consumption Trend: {e}")
            return []

    # -------------------------------------------------------------------------
    # NEW FUNCTION: Reception by Family & Date
    # -------------------------------------------------------------------------

    def get_reception_trend(self, start_date, end_date):
        """
        بيانات المشتريات (Entrées/Achats).
        التصحيح: الاعتماد على إجمالي الفاتورة من جدول Reception_Log مباشرة.
        هذا يمنع تضخيم الأرقام الناتج عن أخطاء تحويل الوحدات في الباتشات.
        """
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = """
                    SELECT
                        DATE(Reception_Date) as date,
                        COUNT(BR_ID) as transaction_count,
                        -- نجمع إجمالي الفواتير مباشرة (أدق مالياً)
                        SUM(Invoice_Total_TTC) as daily_value
                    FROM Reception_Log
                    WHERE DATE(Reception_Date) BETWEEN %s AND %s
                      AND Status != 'Pending Audit' -- استثناء الفواتير غير المكتملة
                    GROUP BY DATE(Reception_Date)
                    ORDER BY date ASC
                """
                cursor.execute(query, (start_date, end_date))
                return cursor.fetchall()
        except Exception as e:
            logging.error(f"Erreur Reception Trend: {e}")
            return []

    def get_available_profit_years(self):
        """Returns distinct years that have sales or active décharges, always including current year."""
        from datetime import datetime as _dt
        current_year = _dt.now().year
        years = {current_year}
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute(
                    """
                    SELECT DISTINCT YEAR(Invoice_Date) AS yr
                    FROM Sales_Invoices
                    WHERE Status NOT IN ('Draft', 'Cancelled') AND Invoice_Date IS NOT NULL
                    ORDER BY yr DESC
                    """
                )
                for row in cursor.fetchall() or []:
                    if row.get("yr"):
                        years.add(int(row["yr"]))
                try:
                    cursor.execute(
                        """
                        SELECT DISTINCT YEAR(Decharge_Date) AS yr
                        FROM Decharges
                        WHERE Status = 'ACTIVE' AND Decharge_Date IS NOT NULL
                        ORDER BY yr DESC
                        """
                    )
                    for row in cursor.fetchall() or []:
                        if row.get("yr"):
                            years.add(int(row["yr"]))
                except Exception:
                    pass
        except Exception as e:
            logging.error(f"Error fetching profit years: {e}")
        return sorted(years, reverse=True)

    _PMP_SUBQUERY = """
        SELECT
            Product_ID,
            CASE
                WHEN SUM(COALESCE(Quantity_Initial, 0)) > 0
                THEN SUM(COALESCE(Quantity_Initial, 0) * COALESCE(Unit_Price_Received, 0)) / SUM(COALESCE(Quantity_Initial, 0))
                ELSE COALESCE(AVG(Unit_Price_Received), 0)
            END AS avg_buy_price
        FROM Inventory_Batches
        WHERE Unit_Price_Received IS NOT NULL AND Unit_Price_Received > 0
        GROUP BY Product_ID
    """

    def get_monthly_profit_report(self, year: int):
        """
        Computes monthly sales revenue, weighted average purchase cost (PMP per Product_ID),
        active Décharges, and net profit (prix_vente - prix_moyen - decharges)
        for each of the 12 months of `year`.
        Covers both POS/Wholesale Sales_Details and Bureaux Sales_Order_Lines_Theoretical.
        """
        months = [
            {
                "month": m,
                "revenue": 0.0,
                "avg_cost": 0.0,
                "decharges": 0.0,
                "gross_profit": 0.0,
                "profit": 0.0,
                "units_sold": 0.0,
                "sales_count": 0,
            }
            for m in range(1, 13)
        ]
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = f"""
                    SELECT
                        m_num AS month,
                        COALESCE(SUM(line_revenue), 0) AS revenue,
                        COALESCE(SUM(line_avg_cost), 0) AS avg_cost,
                        COALESCE(SUM(line_revenue - line_avg_cost), 0) AS gross_profit,
                        COALESCE(SUM(qty), 0) AS units_sold,
                        COUNT(DISTINCT inv_id) AS sales_count
                    FROM (
                        -- 1. POS & Wholesale Sales_Details
                        SELECT
                            MONTH(si.Invoice_Date) AS m_num,
                            si.Invoice_ID AS inv_id,
                            sd.Qty_Sold AS qty,
                            COALESCE(sd.Line_Total_TTC, sd.Qty_Sold * sd.Unit_Price_HT * (1 + COALESCE(sd.TVA_Percent, 0) / 100.0)) AS line_revenue,
                            sd.Qty_Sold * COALESCE(pmp.avg_buy_price, 0) AS line_avg_cost
                        FROM Sales_Invoices si
                        JOIN Sales_Details sd ON sd.Invoice_ID = si.Invoice_ID
                        LEFT JOIN ({self._PMP_SUBQUERY}) pmp ON pmp.Product_ID = sd.Product_ID
                        WHERE YEAR(si.Invoice_Date) = %s
                          AND si.Status NOT IN ('Draft', 'Cancelled')

                        UNION ALL

                        -- 2. Bureaux Orders (Sales_Order_Lines_Theoretical) linked to non-cancelled invoices without Sales_Details
                        SELECT
                            MONTH(si.Invoice_Date) AS m_num,
                            si.Invoice_ID AS inv_id,
                            sol.Quantity_Ordered AS qty,
                            COALESCE(sol.Line_Total_TTC, sol.Quantity_Ordered * sol.Unit_Price_TTC) AS line_revenue,
                            sol.Quantity_Ordered * COALESCE(pmp.avg_buy_price, 0) AS line_avg_cost
                        FROM Sales_Invoices si
                        JOIN Sales_Order_Lines_Theoretical sol ON sol.Order_ID = si.Order_ID
                        LEFT JOIN ({self._PMP_SUBQUERY}) pmp ON pmp.Product_ID = sol.Product_ID
                        WHERE YEAR(si.Invoice_Date) = %s
                          AND si.Status NOT IN ('Draft', 'Cancelled')
                          AND si.Order_ID IS NOT NULL
                          AND NOT EXISTS (
                              SELECT 1 FROM Sales_Details sd2 WHERE sd2.Invoice_ID = si.Invoice_ID
                          )
                    ) combined
                    GROUP BY m_num
                    ORDER BY m_num ASC
                """
                cursor.execute(query, (int(year), int(year)))
                for row in cursor.fetchall() or []:
                    m_idx = int(row.get("month") or 0) - 1
                    if 0 <= m_idx < 12:
                        rev = float(row.get("revenue") or 0.0)
                        cost = float(row.get("avg_cost") or 0.0)
                        gross = float(row.get("gross_profit") or (rev - cost))
                        months[m_idx].update({
                            "revenue": rev,
                            "avg_cost": cost,
                            "gross_profit": gross,
                            "profit": gross,
                            "units_sold": float(row.get("units_sold") or 0.0),
                            "sales_count": int(row.get("sales_count") or 0),
                        })

                # Deduct active business Décharges per month (excluding personal withdrawals)
                try:
                    cursor.execute(
                        """
                        SELECT
                            MONTH(d.Decharge_Date) AS m_num,
                            COALESCE(SUM(d.Amount), 0) AS decharges
                        FROM Decharges d
                        LEFT JOIN Decharge_Types dt ON dt.Type_ID = d.Type_ID
                        WHERE YEAR(d.Decharge_Date) = %s
                          AND d.Status = 'ACTIVE'
                          AND COALESCE(LOWER(dt.Type_Name), '') NOT LIKE '%%retrait personnel%%'
                          AND COALESCE(LOWER(dt.Type_Name), '') NOT LIKE '%%prelevement personnel%%'
                          AND COALESCE(LOWER(dt.Type_Name), '') NOT LIKE '%%prélèvement personnel%%'
                          AND COALESCE(dt.Type_Name, '') NOT LIKE '%%سحب شخصي%%'
                          AND COALESCE(dt.Type_Name, '') NOT LIKE '%%مسحوبات شخصية%%'
                        GROUP BY MONTH(d.Decharge_Date)
                        """,
                        (int(year),),
                    )
                    for row in cursor.fetchall() or []:
                        m_idx = int(row.get("m_num") or 0) - 1
                        if 0 <= m_idx < 12:
                            dch = float(row.get("decharges") or 0.0)
                            months[m_idx]["decharges"] = dch
                            months[m_idx]["profit"] = months[m_idx]["gross_profit"] - dch
                except Exception as d_err:
                    logging.warning(f"Skipping Décharges deduction for {year}: {d_err}")
        except Exception as e:
            logging.error(f"Error computing monthly profit report for {year}: {e}")
        return months

    def get_period_profit_report(self, start_date: str, end_date: str):
        """
        Computes daily sales revenue, weighted average purchase cost (PMP),
        active Décharges, and net profit (prix_vente - prix_moyen - decharges)
        for each date in [start_date, end_date] that has sales or décharges.
        """
        by_date = {}
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                query = f"""
                    SELECT
                        DATE_FORMAT(sale_date, '%Y-%m-%d') AS d_str,
                        COALESCE(SUM(line_revenue), 0) AS revenue,
                        COALESCE(SUM(line_avg_cost), 0) AS avg_cost,
                        COALESCE(SUM(line_revenue - line_avg_cost), 0) AS gross_profit,
                        COALESCE(SUM(qty), 0) AS units_sold,
                        COUNT(DISTINCT inv_id) AS sales_count
                    FROM (
                        SELECT
                            DATE(si.Invoice_Date) AS sale_date,
                            si.Invoice_ID AS inv_id,
                            sd.Qty_Sold AS qty,
                            COALESCE(sd.Line_Total_TTC, sd.Qty_Sold * sd.Unit_Price_HT * (1 + COALESCE(sd.TVA_Percent, 0) / 100.0)) AS line_revenue,
                            sd.Qty_Sold * COALESCE(pmp.avg_buy_price, 0) AS line_avg_cost
                        FROM Sales_Invoices si
                        JOIN Sales_Details sd ON sd.Invoice_ID = si.Invoice_ID
                        LEFT JOIN ({self._PMP_SUBQUERY}) pmp ON pmp.Product_ID = sd.Product_ID
                        WHERE DATE(si.Invoice_Date) BETWEEN %s AND %s
                          AND si.Status NOT IN ('Draft', 'Cancelled')

                        UNION ALL

                        SELECT
                            DATE(si.Invoice_Date) AS sale_date,
                            si.Invoice_ID AS inv_id,
                            sol.Quantity_Ordered AS qty,
                            COALESCE(sol.Line_Total_TTC, sol.Quantity_Ordered * sol.Unit_Price_TTC) AS line_revenue,
                            sol.Quantity_Ordered * COALESCE(pmp.avg_buy_price, 0) AS line_avg_cost
                        FROM Sales_Invoices si
                        JOIN Sales_Order_Lines_Theoretical sol ON sol.Order_ID = si.Order_ID
                        LEFT JOIN ({self._PMP_SUBQUERY}) pmp ON pmp.Product_ID = sol.Product_ID
                        WHERE DATE(si.Invoice_Date) BETWEEN %s AND %s
                          AND si.Status NOT IN ('Draft', 'Cancelled')
                          AND si.Order_ID IS NOT NULL
                          AND NOT EXISTS (
                              SELECT 1 FROM Sales_Details sd2 WHERE sd2.Invoice_ID = si.Invoice_ID
                          )
                    ) combined
                    GROUP BY sale_date
                    ORDER BY sale_date ASC
                """
                cursor.execute(query, (start_date, end_date, start_date, end_date))
                for row in cursor.fetchall() or []:
                    d_str = str(row.get("d_str") or "")
                    if not d_str:
                        continue
                    rev = float(row.get("revenue") or 0.0)
                    cost = float(row.get("avg_cost") or 0.0)
                    gross = float(row.get("gross_profit") or (rev - cost))
                    by_date[d_str] = {
                        "date": d_str,
                        "revenue": rev,
                        "avg_cost": cost,
                        "decharges": 0.0,
                        "gross_profit": gross,
                        "profit": gross,
                        "units_sold": float(row.get("units_sold") or 0.0),
                        "sales_count": int(row.get("sales_count") or 0),
                    }

                # Deduct active business Décharges per day (excluding personal withdrawals)
                try:
                    cursor.execute(
                        """
                        SELECT
                            DATE_FORMAT(DATE(d.Decharge_Date), '%Y-%m-%d') AS d_str,
                            COALESCE(SUM(d.Amount), 0) AS decharges
                        FROM Decharges d
                        LEFT JOIN Decharge_Types dt ON dt.Type_ID = d.Type_ID
                        WHERE DATE(d.Decharge_Date) BETWEEN %s AND %s
                          AND d.Status = 'ACTIVE'
                          AND COALESCE(LOWER(dt.Type_Name), '') NOT LIKE '%%retrait personnel%%'
                          AND COALESCE(LOWER(dt.Type_Name), '') NOT LIKE '%%prelevement personnel%%'
                          AND COALESCE(LOWER(dt.Type_Name), '') NOT LIKE '%%prélèvement personnel%%'
                          AND COALESCE(dt.Type_Name, '') NOT LIKE '%%سحب شخصي%%'
                          AND COALESCE(dt.Type_Name, '') NOT LIKE '%%مسحوبات شخصية%%'
                        GROUP BY DATE(d.Decharge_Date)
                        ORDER BY d_str ASC
                        """,
                        (start_date, end_date),
                    )
                    for row in cursor.fetchall() or []:
                        d_str = str(row.get("d_str") or "")
                        if not d_str:
                            continue
                        dch = float(row.get("decharges") or 0.0)
                        entry = by_date.setdefault(
                            d_str,
                            {
                                "date": d_str,
                                "revenue": 0.0,
                                "avg_cost": 0.0,
                                "decharges": 0.0,
                                "gross_profit": 0.0,
                                "profit": 0.0,
                                "units_sold": 0.0,
                                "sales_count": 0,
                            },
                        )
                        entry["decharges"] = dch
                        entry["profit"] = entry["gross_profit"] - dch
                except Exception as d_err:
                    logging.warning(f"Skipping Décharges deduction for period {start_date}..{end_date}: {d_err}")
        except Exception as e:
            logging.error(f"Error computing period profit report ({start_date}..{end_date}): {e}")

        return [by_date[k] for k in sorted(by_date.keys())]
