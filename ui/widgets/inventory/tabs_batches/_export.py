# ui/widgets/inventory/tabs_batches/_export.py
"""
تصدير البيانات: طباعة الملصقات، Excel، PDF
"""

import logging
import csv
from datetime import date

from PySide6.QtWidgets import QMessageBox, QInputDialog, QFileDialog
from PySide6.QtCore import Qt
from i18n import tr
from ui.formatting import format_money, format_quantity, quantity_to_int


# ---------------------------------------------------------------------------
# استخراج بيانات الجدول (مشترك بين Excel و PDF)
# ---------------------------------------------------------------------------

EXPORT_COLUMN_KEYS = {
    0: 'Product_Name',
    1: 'Quantity_Current',
    2: 'Stock_Unit',
    3: 'Unit_Price_Received',
    4: 'Unit_Price_Received_TTC',
    5: 'Total_Value',
    6: 'Selling_Price_HT',
    7: 'Lot_Number',
    8: 'Expiry_Date',
    9: 'Quantity_Initial',
    10: 'Internal_Barcode',
    11: 'External_Barcode',
    12: 'Location_Name',
    13: 'Family_Name',
    14: 'Manuf_Name',
    15: 'Automate_Name',
    16: 'Supplier_Name',
    17: 'PO_ID',
    18: 'Date_Received',
    19: 'Selling_Price_HT_2',
    20: 'Selling_Price_HT_3',
    21: 'Selling_Price_HT_4',
    22: 'Reception_Note',
    23: 'POS_Priority_Group',
    24: 'Primary_Ref',
    25: 'Available_Qty',
}


def _is_technician(self):
    try:
        role = self.window().current_user.get('Role', 'Technician')
    except Exception:
        role = 'Technician'
    return role == 'Technician'


def _export_column_indices(self):
    is_tech = _is_technician(self)
    return [
        c for c in range(self.table.columnCount())
        if c != 23
        and not self.table.isColumnHidden(c)
        and not (is_tech and c in (3, 4, 5, 6, 19, 20, 21))
    ]


def _header_text(self, column_index):
    item = self.table.horizontalHeaderItem(column_index)
    return item.text() if item else f"Col {column_index}"


def _format_export_cell(row, column_index):
    if column_index == 1:
        return format_quantity(row.get('Quantity_Current', 0))
    if column_index == 25:
        if row.get('Available_Qty') is not None:
            avail = max(0.0, float(row.get('Available_Qty') or 0))
        else:
            avail = max(0.0, float(row.get('Quantity_Current', 0) or 0) - float(row.get('Theoretical_Reserved_Qty', 0) or 0))
        return format_quantity(avail)
    if column_index == 2:
        return str(row.get('Stock_Unit') or '---')
    if column_index == 3:
        return format_money(float(row.get('Unit_Price_Received', 0) or 0))
    if column_index == 4:
        price = float(row.get('Unit_Price_Received', 0) or 0)
        discount = float(row.get('Discount_Percent', 0) or 0) / 100.0
        tax = float(row.get('Tax_Rate_Percent', 0) or 0) / 100.0
        return format_money(price * (1 - discount) * (1 + tax))
    if column_index == 5:
        qty = float(row.get('Quantity_Current', 0) or 0)
        price = float(row.get('Unit_Price_Received', 0) or 0)
        discount = float(row.get('Discount_Percent', 0) or 0) / 100.0
        tax = float(row.get('Tax_Rate_Percent', 0) or 0) / 100.0
        return format_money(qty * price * (1 - discount) * (1 + tax))
    if column_index == 6:
        return format_money(float(row.get('Selling_Price_HT', 0) or 0))
    if column_index == 7:
        return row.get('Lot_Number', '') or ''
    if column_index == 8:
        return str(row.get('Expiry_Date', ''))[:10]
    if column_index == 9:
        return format_quantity(row.get('Quantity_Initial', 0))
    if column_index == 10:
        return row.get('Barcode') or row.get('Internal_Barcode') or ''
    if column_index == 11:
        return row.get('External_Barcode') or ''
    if column_index == 12:
        return row.get('Location_Name', '') or ''
    if column_index == 18:
        return str(row.get('Date_Received') or row.get('Created_At', ''))[:10]
    if column_index in (19, 20, 21):
        keys = {
            19: 'Selling_Price_HT_2',
            20: 'Selling_Price_HT_3',
            21: 'Selling_Price_HT_4',
        }
        return format_money(float(row.get(keys[column_index], 0) or 0))
    if column_index == 23:
        pos_grp = row.get('POS_Priority_Group')
        return f"⭐ {pos_grp}" if pos_grp else "---"

    key = EXPORT_COLUMN_KEYS.get(column_index)
    return row.get(key, '') if key else ''


def get_table_data(self):
    """Return all rows matching the current filters, not only lazy-loaded table rows."""
    column_indices = _export_column_indices(self)
    columns = [_header_text(self, c) for c in column_indices]

    rows = []
    for row in getattr(self, 'filtered_data', []) or []:
        rows.append([
            str(_format_export_cell(row, c) or '')
            for c in column_indices
        ])

    return columns, rows


def print_batch_label(self):
    """طباعة ملصق لكل صف محدد"""
    selected_rows = self.table.selectionModel().selectedRows()

    if not selected_rows:
        current_idx = self.table.currentIndex()
        if current_idx.isValid():
            selected_rows = [current_idx]
        else:
            QMessageBox.warning(self, tr("common.warning"), tr("inventory.batches.export.select_one_label"))
            return

    for index in selected_rows:
        row  = index.row()
        item = self.table.item(row, 0)
        if not item:
            continue
        data = item.data(Qt.UserRole)
        if not data:
            continue

        product_name  = data.get('Product_Name') or tr("inventory.common.product")
        lot_number    = data.get('Lot_Number', '')
        ref_code      = str(
            data.get('Primary_Ref')
            or data.get('Manuf_Cat_No')
            or data.get('Reference')
            or data.get('Product_Code')
            or ''
        ).strip()
        current_qty   = quantity_to_int(data.get('Quantity_Current', 0))
        default_copies = max(1, current_qty)

        barcode_val = str(data.get('Barcode') or data.get('Internal_Barcode') or '').strip()
        if not barcode_val:
            QMessageBox.warning(
                self,
                tr("common.warning"),
                tr("inventory.batches.export.no_barcode_msg", product=product_name),
            )
            continue

        qty, ok = QInputDialog.getInt(
            self,
            tr("inventory.batches.export.label_title", product=product_name),
            tr("inventory.batches.export.label_copies_prompt", lot=lot_number),
            default_copies, 1, 9999
        )
        if ok:
            success, msg = self.manager.printer.print_label(
                product_name,
                barcode_val,
                lot_number,
                data.get('Expiry_Date'),
                qty,
                ref_code=ref_code,
            )
            if not success:
                QMessageBox.warning(self, tr("common.error"), msg)
                break
        else:
            break  # إيقاف الحلقة إذا ألغى المستخدم


# ---------------------------------------------------------------------------
# تصدير Excel / CSV
# ---------------------------------------------------------------------------

def export_to_excel(self):
    """تصدير بيانات الجدول إلى Excel أو CSV"""
    cols, rows = get_table_data(self)
    if not rows:
        QMessageBox.warning(self, tr("inventory.batches.export.export_title"), tr("inventory.batches.export.no_data"))
        return

    filename, _ = QFileDialog.getSaveFileName(
        self, tr("inventory.batches.export.excel_dialog_title"),
        f"Stock_Lots_{date.today()}.xlsx",
        tr("inventory.batches.export.excel_filter")
    )
    if not filename:
        return

    try:
        try:
            import pandas as pd
            has_pandas = True
        except ImportError:
            pd = None
            has_pandas = False

        if filename.endswith('.xlsx') and has_pandas:
            df = pd.DataFrame(rows, columns=cols)
            numeric_headers = {
                'Stock (Actuel)', 'Qté Init.', 'Prix U.', 'Valeur (DA)',
                _header_text(self, 1), _header_text(self, 4), _header_text(self, 5), _header_text(self, 9),
            }
            for col_name in numeric_headers:
                if col_name in df.columns:
                    df[col_name] = (
                        df[col_name]
                        .astype(str)
                        .str.replace(r'[^\d\.\-]', '', regex=True)
                    )
                    df[col_name] = pd.to_numeric(df[col_name], errors='coerce').fillna(0)

            import importlib.util
            sheet_name = tr("inventory.batches.export.excel_sheet_name")[:31]
            if importlib.util.find_spec("xlsxwriter"):
                with pd.ExcelWriter(filename, engine='xlsxwriter') as writer:
                    df.to_excel(writer, sheet_name=sheet_name, index=False)
                    ws = writer.sheets[sheet_name]
                    for idx, col in enumerate(df.columns):
                        max_len = max(df[col].astype(str).map(len).max(), len(col)) + 2
                        ws.set_column(idx, idx, max_len)
            elif importlib.util.find_spec("openpyxl"):
                from openpyxl.utils import get_column_letter
                with pd.ExcelWriter(filename, engine='openpyxl') as writer:
                    df.to_excel(writer, sheet_name=sheet_name, index=False)
                    ws = writer.sheets[sheet_name]
                    for idx, col in enumerate(df.columns):
                        max_len = max(df[col].astype(str).map(len).max(), len(col)) + 2
                        ws.column_dimensions[get_column_letter(idx + 1)].width = max_len
            else:
                raise ImportError("No Excel engine found (install openpyxl or xlsxwriter).")
        else:
            if not filename.endswith('.csv'):
                filename += ".csv"
            with open(filename, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f, delimiter=';')
                writer.writerow(cols)
                writer.writerows(rows)

    except Exception as e:
        logging.error(f"Erreur Export Excel: {e}")
        QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.export.excel_fail", error=str(e)))


# ---------------------------------------------------------------------------
# تصدير PDF (A4 Landscape)
# ---------------------------------------------------------------------------

def export_to_pdf(self):
    """Export the full currently filtered batch list to PDF."""
    cols, rows = get_table_data(self)
    if not rows:
        QMessageBox.warning(self, tr("common.warning"), tr("inventory.batches.export.no_data"))
        return

    filename, _ = QFileDialog.getSaveFileName(
        self, tr("inventory.batches.export.pdf_dialog_title"),
        f"Etat_Stock_{date.today().strftime('%Y-%m-%d')}.pdf",
        tr("inventory.batches.export.pdf_filter")
    )
    if not filename:
        return

    try:
        from reportlab.platypus import SimpleDocTemplate, Spacer, Table, TableStyle
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_CENTER
        from ui.widgets.settings.pdf.pdf_document_service import (
            build_document_header,
            doc_tr,
            get_doc_metrics,
            make_doc_styles,
            make_modern_table_style,
            make_paragraph,
            make_stamp_header_drawer,
            resolve_pdf_preferences,
            rtl_row,
            rtl_widths,
            scale_widths,
        )

        prefs = resolve_pdf_preferences(getattr(self, "manager", None))
        doc_lang = prefs["doc_lang"]
        metrics = get_doc_metrics(prefs["paper_size"], landscape_mode=True)
        styles = make_doc_styles(doc_lang, metrics, accent_hex=prefs["theme_color"])
        m_pt = max(10.0, metrics["margin_pt"] * 0.45)
        avail_w = metrics["page_w"] - 2 * m_pt

        doc = SimpleDocTemplate(
            filename,
            pagesize=metrics["pagesize"],
            rightMargin=m_pt,
            leftMargin=m_pt,
            topMargin=m_pt,
            bottomMargin=m_pt,
        )

        f_sz = 5.0 if metrics["is_a5"] else 6.0
        style_left = ParagraphStyle(
            'CellText',
            parent=styles["tbl_cell"],
            fontSize=f_sz,
            leading=f_sz + 1.5,
            alignment=styles["align_text"],
        )
        style_center = ParagraphStyle(
            'CellCenter',
            parent=styles["tbl_cell_center"],
            fontSize=f_sz,
            leading=f_sz + 1.5,
            alignment=TA_CENTER,
        )
        style_hdr = ParagraphStyle(
            'CellHdr',
            parent=styles["tbl_header_center"],
            fontSize=f_sz,
            leading=f_sz + 1.5,
            alignment=TA_CENTER,
        )

        report_code = f"STK-{date.today().strftime('%Y%m%d')}"
        elements = [
            build_document_header(
                doc_title=doc_tr("pdf_docs.batches_title", doc_lang, date=date.today().strftime('%d/%m/%Y')),
                subtitle=doc_tr(
                    "pdf_docs.batches_subtitle",
                    doc_lang,
                    total=self.lbl_total_value.text(),
                    family=self.combo_family.currentText(),
                ),
                doc_ref=report_code,
                doc_date="",
                barcode_value=report_code,
                prefs=prefs,
                metrics=metrics,
                styles=styles,
                accent_hex=prefs["theme_color"],
                data_manager=getattr(self, "manager", None),
                avail_w_override=avail_w,
            ),
            Spacer(1, 8),
        ]

        text_headers = {
            'Produit', 'Famille', 'Fabricant', 'Automate', 'Fournisseur',
            'Lot', 'Code-Barres', 'PO', 'Emplacement',
            _header_text(self, 0), _header_text(self, 13), _header_text(self, 14),
            _header_text(self, 15), _header_text(self, 16), _header_text(self, 7),
            _header_text(self, 10), _header_text(self, 17), _header_text(self, 12),
        }
        base_widths = {
            'Produit': 140, 'Famille': 45, 'Fabricant': 45, 'Automate': 40,
            'Fournisseur': 45, 'Stock (Actuel)': 35, 'Date Entrée': 45, 'Lot': 40,
            'Expiration': 45, 'Qté Init.': 32, 'Code-Barres': 50, 'Prix U.': 35,
            'Valeur (DA)': 45, 'PO': 35, 'Emplacement': 45,
        }
        raw_widths = scale_widths([base_widths.get(col, 45) for col in cols], avail_w)
        col_widths = rtl_widths(raw_widths, doc_lang)

        header_row = rtl_row([make_paragraph(h, style_hdr, bold=True) for h in cols], doc_lang)
        data = [header_row]

        for row in rows:
            row_data = []
            for idx_c, (header, value) in enumerate(zip(cols, row)):
                st_cell = style_left if header in text_headers else style_center
                row_data.append(make_paragraph(str(value), st_cell, max_width_pt=max(18.0, raw_widths[idx_c] - 4)))
            data.append(rtl_row(row_data, doc_lang))

        total_lbl = make_paragraph(doc_tr("pdf_docs.total_row", doc_lang), style_left, bold=True)
        tot_row_raw = [total_lbl] + [""] * (len(cols) - 1)
        data.append(rtl_row(tot_row_raw, doc_lang))

        pdf_table = Table(data, colWidths=col_widths, repeatRows=1)
        span_end = min(4, len(cols) - 1)
        span_cmd = ('SPAN', (len(cols) - 1 - span_end, -1), (-1, -1)) if doc_lang == "ar" else ('SPAN', (0, -1), (span_end, -1))
        style_cmds = make_modern_table_style(
            prefs["theme_color"],
            metrics,
            has_total_row=True,
            compact_pad=True,
        )
        style_cmds.extend([
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            span_cmd,
        ])
        pdf_table.setStyle(TableStyle(style_cmds))
        elements.append(pdf_table)
        banner_drawer = make_stamp_header_drawer(prefs, metrics)
        doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)

    except Exception as e:
        logging.error(f"PDF Export Error: {e}", exc_info=True)
        QMessageBox.critical(self, tr("common.error"), tr("inventory.batches.export.pdf_fail", error=str(e)))
