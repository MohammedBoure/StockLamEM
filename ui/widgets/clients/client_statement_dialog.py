# ui/widgets/master_data/client_statement_dialog.py

import os
import json
import logging
from datetime import datetime, date, timedelta
from typing import Any
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QHeaderView, QDateEdit,
    QComboBox, QFrame, QMessageBox, QFileDialog, QSizePolicy,
    QWidget, QFormLayout, QStyledItemDelegate, QStyleOptionViewItem, QStyle
)
from PySide6.QtCore import Qt, QDate, QSize
from PySide6.QtGui import QFont, QColor, QBrush, QIcon, QPalette
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from branding import get_logo_path
from ui.widgets.settings.pdf.pdf_document_service import (
    HAS_REPORTLAB,
    build_document_header,
    build_info_card,
    currency_unit,
    doc_tr,
    format_doc_money,
    get_doc_metrics,
    has_top_banner,
    make_doc_styles,
    make_modern_table_style,
    make_paragraph,
    make_stamp_header_drawer,
    resolve_pdf_preferences,
    rtl_row,
    rtl_widths,
    sanitize_barcode_value,
    scale_widths,
)
from ui.widgets.settings.pdf.pdf_stamp import SignatureFooter, get_active_stamp

if HAS_REPORTLAB:
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Spacer


def _format_statement_op_label(raw_type: Any, doc_lang: str) -> str:
    """Normalize and localize statement operation labels (PC, CR, PL, Versement) into doc_lang."""
    txt = str(raw_type or "").strip()
    is_ar = doc_lang == "ar"
    low = txt.lower()
    if "bon comptant" in low or "paiement complet" in low:
        return doc_tr("pdf_docs.bon_c", doc_lang)
    if "bon crédit" in low or "paiement à crédit" in low:
        return doc_tr("pdf_docs.bon_credit", doc_lang)
    if "bon de livraison" in low or "paiement à la livraison" in low:
        return doc_tr("pdf_docs.bon_livraison", doc_lang)
    if "versement" in low:
        return doc_tr("pdf_docs.bon_versement", doc_lang)
    if is_ar:
        if "règlement caisse" in low or "paiement caisse" in low:
            return "تحصيل في الصندوق"
        if low.startswith("règlement"):
            return txt.replace("Règlement", "تسوية دفعة", 1)
    return txt


class TransactionDetailsDialog(QDialog):
    """
    Dialogue Non-Modal (Modalless) de consultation détaillée d'une opération financière.
    Permet à l'opérateur d'ouvrir plusieurs fenêtres simultanément, de les déplacer
    sur l'écran, et de consulter l'intégralité des lignes d'articles ou données de règlement
    sans bloquer la fenêtre principale du relevé de compte.
    """

    def __init__(self, data_manager, transaction: dict, client_info: dict = None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.transaction = transaction or {}
        self.client_info = client_info or {}
        self._label_bindings = []

        self.ref = self.transaction.get('reference') or tr("clients.statement.tx_default_ref")

        # Modalless (Non-modal): does NOT block parent, supports multiple simultaneous instances
        self.setModal(False)
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowMinMaxButtonsHint)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAutoFillBackground(True)

        pal = self.palette()
        pal.setColor(self.backgroundRole(), QColor("#FFFFFF"))
        self.setPalette(pal)

        self.setObjectName("ClientTxDetailDialog")
        self.setStyleSheet("""
            QDialog#ClientTxDetailDialog {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 8px;
            }
            QDialog#ClientTxDetailDialog QLabel {
                border: none;
                background: transparent;
            }
        """)
        self.resize(800, 520)
        self.setMinimumSize(520, 360)
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _init_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(18, 18, 18, 18)
        root_layout.setSpacing(12)

        # 1. Header Bar (Flat clean band)
        header_frame = QFrame()
        header_frame.setObjectName("TxHeaderFrame")
        header_frame.setStyleSheet("""
            QFrame#TxHeaderFrame {
                background-color: #F8FAFC;
                border: none;
                border-bottom: 1px solid #E2E8F0;
                border-radius: 4px;
            }
            QFrame#TxHeaderFrame QLabel {
                border: none;
                background: transparent;
            }
        """)
        h_layout = QHBoxLayout(header_frame)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(12)

        v_head = QVBoxLayout()
        v_head.setSpacing(2)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0E7471;")
        self.lbl_sub = QLabel()
        self.lbl_sub.setStyleSheet("font-size: 12px; color: #64748B; font-weight: 600;")
        v_head.addWidget(self.lbl_title)
        v_head.addWidget(self.lbl_sub)
        h_layout.addLayout(v_head, 1)

        # Type Badge
        op_type = self.transaction.get('type') or tr("clients.statement.tx_default_type")
        lbl_badge = QLabel(f"  {op_type}  ")
        lbl_badge.setFixedHeight(28)
        lbl_badge.setStyleSheet("""
            background-color: #E6F4F1;
            color: #0E7471;
            font-size: 12px;
            font-weight: 700;
            border-radius: 4px;
            border: 1px solid #BCE3DC;
        """)
        h_layout.addWidget(lbl_badge)

        root_layout.addWidget(header_frame)

        # 2. Financial Summary Band
        summary_frame = QFrame()
        summary_frame.setObjectName("TxSummaryFrame")
        summary_frame.setStyleSheet("""
            QFrame#TxSummaryFrame {
                background-color: #FFFFFF;
                border: none;
                border-bottom: 1px solid #E2E8F0;
            }
            QFrame#TxSummaryFrame QLabel {
                border: none;
                background: transparent;
            }
        """)
        sum_layout = QHBoxLayout(summary_frame)
        sum_layout.setContentsMargins(14, 10, 14, 10)
        sum_layout.setSpacing(14)

        debit = self.transaction.get('debit', 0.0)
        credit = self.transaction.get('credit', 0.0)
        raw_amt = self.transaction.get('raw_amount') or (debit if debit > 0 else credit)
        is_nb = self.transaction.get('is_non_binding', False)

        currency = tr("clients.statement.currency")

        def make_sum_metric(title_key, val_str, val_color):
            v = QVBoxLayout()
            v.setSpacing(2)
            lbl_t = QLabel(tr(title_key).upper())
            lbl_t.setStyleSheet("font-size: 10px; font-weight: 700; color: #64748B; letter-spacing: 0.5px;")
            self._label_bindings.append((lbl_t, title_key, True))
            lbl_val = QLabel(val_str)
            lbl_val.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {val_color};")
            v.addWidget(lbl_t)
            v.addWidget(lbl_val)
            return v

        self._lbl_off_balance_val = None
        if is_nb:
            sum_layout.addLayout(make_sum_metric("clients.statement.tx_metric_indicative", f"{format_money(raw_amt)} {currency}", "#64748B"))
            v_ob = make_sum_metric("clients.statement.tx_metric_accounting_status", tr("clients.statement.tx_off_balance"), "#D97706")
            self._lbl_off_balance_val = v_ob.itemAt(1).widget()
            sum_layout.addLayout(v_ob)
        elif debit > 0:
            sum_layout.addLayout(make_sum_metric("clients.statement.tx_metric_billed", f"{format_money(debit)} {currency}", "#0284C7"))
            sum_layout.addLayout(make_sum_metric("clients.statement.tx_metric_balance_after", f"{format_money(self.transaction.get('balance', 0.0))} {currency}", "#DC2626"))
        elif credit > 0:
            sum_layout.addLayout(make_sum_metric("clients.statement.tx_metric_collected", f"{format_money(credit)} {currency}", "#16A34A"))
            sum_layout.addLayout(make_sum_metric("clients.statement.tx_metric_balance_after", f"{format_money(self.transaction.get('balance', 0.0))} {currency}", "#16A34A"))

        note_txt = self.transaction.get('notes', '-')
        sum_layout.addLayout(make_sum_metric("clients.statement.tx_metric_notes", note_txt if note_txt else "-", "#334155"))
        sum_layout.addStretch(1)

        root_layout.addWidget(summary_frame)

        # 3. Specific Body Content: Invoices, Payments, or Orders
        doc_cat = self.transaction.get('doc_category')
        ref = self.ref
        invoice_data = None
        if doc_cat == 'invoice' or ref.startswith(('FAC-', 'BL-', 'DEV-', 'BC-')):
            invoice_data = self._fetch_invoice()

        self.lbl_items_title = None
        self.table_items = None
        if invoice_data and invoice_data.get('details'):
            # Articles Table
            self.lbl_items_title = QLabel()
            self.lbl_items_title.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B; letter-spacing: 0.5px; border: none; background: transparent; margin-top: 4px;")
            root_layout.addWidget(self.lbl_items_title)

            table_items = QTableWidget()
            self.table_items = table_items
            table_items.setColumnCount(8)
            table_items.setAlternatingRowColors(True)
            table_items.setSelectionBehavior(QTableWidget.SelectRows)
            table_items.setEditTriggers(QTableWidget.NoEditTriggers)
            table_items.verticalHeader().setVisible(False)
            table_items.verticalHeader().setDefaultSectionSize(34)
            table_items.setShowGrid(True)
            table_items.setStyleSheet("""
                QTableWidget {
                    background-color: #FFFFFF;
                    border: 1px solid #DDE3EA;
                    border-radius: 6px;
                    gridline-color: #E2E8F0;
                    font-size: 12px;
                    color: #1F2937;
                    alternate-background-color: #F8FAFC;
                }
                QHeaderView::section {
                    background-color: #F8FAFC;
                    color: #1F2937;
                    font-weight: 700;
                    font-size: 11px;
                    border: none;
                    border-bottom: 2px solid #0E7471;
                    border-right: 1px solid #E2E8F0;
                    padding: 6px 8px;
                }
            """)
            i_header = table_items.horizontalHeader()
            i_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
            i_header.setSectionResizeMode(1, QHeaderView.Stretch)
            for c_idx in [2, 3, 4, 5, 6, 7]:
                i_header.setSectionResizeMode(c_idx, QHeaderView.ResizeToContents)

            details = invoice_data.get('details', [])
            table_items.setRowCount(len(details))
            for idx, item in enumerate(details):
                p_name = item.get('Product_Name') or tr("clients.statement.tx_default_product")
                lot = item.get('Lot_Number') or "-"
                exp = str(item.get('Expiry_Date') or "-")[:10]
                qty = float(item.get('Quantity') or 0.0)
                pu = float(item.get('Unit_Price_HT') or item.get('Price_HT') or 0.0)
                rem = float(item.get('Discount_Percent') or item.get('Discount') or 0.0)
                ttc = float(item.get('Total_TTC') or item.get('Total_Amount_TTC') or item.get('Total_Price_HT') or 0.0)

                it_no = QTableWidgetItem(str(idx + 1))
                it_no.setTextAlignment(Qt.AlignCenter)
                table_items.setItem(idx, 0, it_no)

                it_p = QTableWidgetItem(p_name)
                it_p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
                table_items.setItem(idx, 1, it_p)

                it_lot = QTableWidgetItem(lot)
                it_lot.setTextAlignment(Qt.AlignCenter)
                table_items.setItem(idx, 2, it_lot)

                it_exp = QTableWidgetItem(exp)
                it_exp.setTextAlignment(Qt.AlignCenter)
                table_items.setItem(idx, 3, it_exp)

                it_qty = QTableWidgetItem(f"{qty:g}")
                it_qty.setTextAlignment(Qt.AlignCenter)
                it_qty.setFont(QFont("Segoe UI", 9, QFont.Bold))
                table_items.setItem(idx, 4, it_qty)

                it_pu = QTableWidgetItem(f"{format_money(pu)} DA")
                it_pu.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table_items.setItem(idx, 5, it_pu)

                it_rem = QTableWidgetItem(f"{rem:g}%" if rem > 0 else "-")
                it_rem.setTextAlignment(Qt.AlignCenter)
                table_items.setItem(idx, 6, it_rem)

                it_ttc = QTableWidgetItem(f"{format_money(ttc)} DA")
                it_ttc.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it_ttc.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_ttc.setForeground(QBrush(QColor("#0E7471")))
                table_items.setItem(idx, 7, it_ttc)

            root_layout.addWidget(table_items, 1)

        else:
            # Payment or General Operation Details Section
            detail_box = QFrame()
            detail_box.setObjectName("TxDetailBox")
            detail_box.setStyleSheet("""
                QFrame#TxDetailBox {
                    background-color: #FFFFFF;
                    border: 1px solid #E2E8F0;
                    border-radius: 6px;
                }
                QFrame#TxDetailBox QLabel {
                    border: none;
                    background: transparent;
                }
            """)
            d_lay = QFormLayout(detail_box)
            d_lay.setContentsMargins(18, 14, 18, 14)
            d_lay.setSpacing(10)

            def make_dtag(key):
                lbl = QLabel(tr(key))
                lbl.setStyleSheet("font-size: 12px; font-weight: 600; color: #64748B;")
                self._label_bindings.append((lbl, key, False))
                return lbl

            d_lay.addRow(make_dtag("clients.statement.tx_lbl_op_type"), QLabel(f"<b>{self.transaction.get('type', '-')}</b>"))
            d_lay.addRow(make_dtag("clients.statement.tx_lbl_ref"), QLabel(f"<b>{self.ref}</b>"))
            d_lay.addRow(make_dtag("clients.statement.tx_lbl_date"), QLabel(str(self.transaction.get('date', '-'))))

            amt_val = credit if credit > 0 else debit
            lbl_amt = QLabel(f"{format_money(amt_val)} {currency}")
            lbl_amt.setStyleSheet("font-size: 15px; font-weight: 800; color: #16A34A;" if credit > 0 else "font-size: 15px; font-weight: 800; color: #0284C7;")
            d_lay.addRow(make_dtag("clients.statement.tx_lbl_amount"), lbl_amt)

            d_lay.addRow(make_dtag("clients.statement.tx_lbl_notes"), QLabel(str(self.transaction.get('notes') or '-')))
            root_layout.addWidget(detail_box, 1)

        # 4. Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(10)

        self.btn_print_inv = None
        if invoice_data:
            self.btn_print_inv = QPushButton()
            self.btn_print_inv.setIcon(get_duotone_icon("print", 14))
            self.btn_print_inv.setIconSize(QSize(14, 14))
            self.btn_print_inv.setCursor(Qt.PointingHandCursor)
            self.btn_print_inv.setFixedHeight(36)
            self.btn_print_inv.setStyleSheet("""
                QPushButton {
                    background-color: #0E7471;
                    color: #FFFFFF;
                    font-weight: 700;
                    padding: 0 16px;
                    border-radius: 6px;
                    border: none;
                    font-size: 12px;
                }
                QPushButton:hover { background-color: #0A5C59; }
                QPushButton:pressed { background-color: #084846; }
            """)
            self.btn_print_inv.clicked.connect(lambda: self._print_invoice(invoice_data))
            btn_layout.addWidget(self.btn_print_inv)

        btn_layout.addStretch(1)

        self.btn_close = QPushButton()
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setFixedHeight(36)
        self.btn_close.setMinimumWidth(100)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #CBD5E1; color: #1E293B; }
            QPushButton:pressed { background-color: #F1F5F9; }
        """)
        self.btn_close.clicked.connect(self.close)
        btn_layout.addWidget(self.btn_close)

        root_layout.addLayout(btn_layout)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("clients.statement.tx_detail_title", ref=self.ref))
        self.lbl_title.setText(tr("clients.statement.tx_piece_label", ref=self.ref))
        client_name = self.client_info.get('Client_Name') or tr("clients.statement.tx_default_client")
        op_date = self.transaction.get('date', '-')
        self.lbl_sub.setText(tr("clients.statement.tx_sub_label", client=client_name, date=op_date))
        for lbl, key, upper in self._label_bindings:
            txt = tr(key)
            lbl.setText(txt.upper() if upper else txt)
        if self._lbl_off_balance_val is not None:
            self._lbl_off_balance_val.setText(tr("clients.statement.tx_off_balance"))
        if self.lbl_items_title is not None:
            self.lbl_items_title.setText(tr("clients.statement.tx_items_title"))
        if self.table_items is not None:
            self.table_items.setHorizontalHeaderLabels([
                tr("clients.statement.tx_items_headers.no"),
                tr("clients.statement.tx_items_headers.product"),
                tr("clients.statement.tx_items_headers.lot"),
                tr("clients.statement.tx_items_headers.expiry"),
                tr("clients.statement.tx_items_headers.qty"),
                tr("clients.statement.tx_items_headers.pu_ht"),
                tr("clients.statement.tx_items_headers.discount"),
                tr("clients.statement.tx_items_headers.total_ttc"),
            ])
        if self.btn_print_inv is not None:
            self.btn_print_inv.setText(tr("clients.statement.tx_btn_print"))
        self.btn_close.setText(tr("clients.statement.tx_btn_close"))

    def _fetch_invoice(self):
        doc_id = self.transaction.get('doc_id')
        ref = self.ref
        try:
            if doc_id:
                return self.data_manager.sales.get_invoice_by_id(doc_id)
            with self.data_manager.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT Invoice_ID FROM Sales_Invoices WHERE Invoice_No = %s", (ref,))
                row = cursor.fetchone()
                if row:
                    return self.data_manager.sales.get_invoice_by_id(row['Invoice_ID'])
        except Exception as e:
            logging.error(f"Error fetching invoice details for {ref}: {e}")
        return None

    def _print_invoice(self, inv_data):
        try:
            if not HAS_REPORTLAB:
                QMessageBox.warning(self, tr("clients.tab.title_error"), tr("clients.statement.tx_err_reportlab"))
                return
            invoice_id = inv_data.get('Invoice_ID')
            details_data = self.data_manager.sales.get_invoice_details_with_profit(invoice_id) if invoice_id else []
            prefs = resolve_pdf_preferences(self.data_manager)
            doc_lang = prefs["doc_lang"]
            metrics = get_doc_metrics(prefs["paper_size"])
            accent_hex = prefs["theme_color"]
            styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)

            client_name = inv_data.get('Client_Name') or self.client_info.get('Client_Name') or doc_tr("pdf_docs.default_client", doc_lang)
            raw_date = str(inv_data.get('Invoice_Date', ''))
            formatted_ref = inv_data.get('Invoice_No') or f"#{invoice_id}"
            safe_ref = "".join(c for c in str(formatted_ref) if c.isalnum() or c in ('-', '_'))
            default_name = f"Facture_{safe_ref}.pdf"
            path, _ = QFileDialog.getSaveFileName(self, tr("clients.statement.tx_save_pdf_title"), default_name, tr("clients.statement.tx_pdf_filter"))
            if not path:
                return

            m_pt = metrics["margin_pt"]
            has_banner = has_top_banner(prefs)
            top_m = (
                max(m_pt, float(prefs["settings"].get("banner_height_cm", 4.8)) * cm * metrics["scale"] + 8)
                if has_banner
                else m_pt
            )
            doc = SimpleDocTemplate(
                path,
                pagesize=metrics["pagesize"],
                rightMargin=m_pt,
                leftMargin=m_pt,
                topMargin=top_m,
                bottomMargin=m_pt,
            )
            pad = metrics["cell_pad"]
            bc_inv = sanitize_barcode_value(formatted_ref) or f"FAC-{invoice_id or 0}"
            elements = [
                build_document_header(
                    doc_title=doc_tr("pdf_docs.invoice_no", doc_lang, ref=formatted_ref),
                    doc_ref=str(formatted_ref),
                    doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {raw_date}",
                    barcode_value=bc_inv,
                    prefs=prefs,
                    metrics=metrics,
                    styles=styles,
                    accent_hex=accent_hex,
                    data_manager=self.data_manager,
                ),
                Spacer(1, metrics["spacer_sm"]),
                build_info_card(
                    [[
                        make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], bold=True),
                        make_paragraph(f"{doc_tr('pdf_docs.date', doc_lang)} {raw_date}", styles["body_opposite"]),
                    ]],
                    [10.0, 7.8],
                    doc_lang,
                    metrics,
                    accent_hex=accent_hex,
                ),
                Spacer(1, metrics["spacer_md"]),
            ]

            col_widths = rtl_widths(scale_widths([9.5, 2.0, 3.0, 3.5], metrics["avail_w"]), doc_lang)
            w_ltr = scale_widths([9.5, 2.0, 3.0, 3.5], metrics["avail_w"])
            raw_headers = [
                doc_tr("pdf_docs.col_designation", doc_lang),
                doc_tr("pdf_docs.col_qty", doc_lang),
                doc_tr("pdf_docs.col_pu_ht", doc_lang),
                doc_tr("pdf_docs.col_total_ttc", doc_lang),
            ]
            table_data = [
                rtl_row(
                    [
                        make_paragraph(h, styles["tbl_header"] if i == 0 else styles["tbl_header_center"], bold=True)
                        for i, h in enumerate(raw_headers)
                    ],
                    doc_lang,
                )
            ]
            for item in details_data:
                table_data.append(
                    rtl_row(
                        [
                            make_paragraph(str(item.get('Product_Name', '-')), styles["tbl_cell"], max_width_pt=max(40.0, w_ltr[0] - 2 * pad)),
                            make_paragraph(str(item.get('Qty_Sold', 0)), styles["tbl_cell_center"]),
                            make_paragraph(format_doc_money(item.get('Unit_Price_HT', 0), doc_lang, include_currency=False), styles["tbl_cell_num"]),
                            make_paragraph(format_doc_money(item.get('Line_Total_TTC', 0), doc_lang, include_currency=False), styles["tbl_cell_num"], bold=True),
                        ],
                        doc_lang,
                    )
                )
            t = Table(table_data, colWidths=col_widths, repeatRows=1)
            t.setStyle(TableStyle(make_modern_table_style(accent_hex, metrics)))
            elements.append(t)
            elements.append(Spacer(1, metrics["spacer_md"]))

            tot_ttc = float(inv_data.get('Total_Amount_TTC', 0))
            tot_row = rtl_row(
                [
                    make_paragraph(doc_tr("pdf_docs.total_ttc", doc_lang), styles["total_label"], bold=True),
                    make_paragraph(format_doc_money(tot_ttc, doc_lang), styles["total_value"], bold=True),
                ],
                doc_lang,
            )
            tot_w = rtl_widths(scale_widths([4.4, 3.8], metrics["avail_w"] * 0.50), doc_lang)
            tot_tbl = Table([tot_row], colWidths=tot_w, hAlign="LEFT" if doc_lang == "ar" else "RIGHT")
            tot_tbl.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor(accent_hex)),
                ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ('LEFTPADDING', (0, 0), (-1, -1), pad + 2),
                ('RIGHTPADDING', (0, 0), (-1, -1), pad + 2),
                ('TOPPADDING', (0, 0), (-1, -1), pad),
                ('BOTTOMPADDING', (0, 0), (-1, -1), pad),
            ]))
            elements.append(tot_tbl)
            elements.append(Spacer(1, metrics["spacer_md"]))

            settings = prefs["settings"]
            stamp_provider = getattr(self.data_manager, "company_settings", None) or prefs["local_store"]
            active_stamp = get_active_stamp(stamp_provider)
            elements.append(
                SignatureFooter(
                    doc_tr("pdf_docs.sign_store", doc_lang),
                    doc_tr("pdf_docs.sign_client", doc_lang),
                    float(settings.get("footer_left_x_cm", 1.0)),
                    float(settings.get("footer_right_x_cm", 12.0)),
                    float(settings.get("footer_height_cm", 2.2)),
                    active_stamp,
                    float(settings.get("footer_stamp_gap_cm", 0.3)),
                    float(settings.get("footer_stamp_area_w_cm", 5.5)),
                    float(settings.get("footer_stamp_area_h_cm", 3.0)),
                    doc_lang=doc_lang,
                    paper_size=prefs["paper_size"],
                )
            )
            banner_drawer = make_stamp_header_drawer(prefs, metrics, accent_hex=accent_hex)
            doc.build(elements, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
            if os.name == 'nt' and not os.environ.get("PYTEST_CURRENT_TEST"):
                os.startfile(path)
        except Exception as e:
            logging.error(f"Error printing invoice from details: {e}")


class _StatementCellDelegate(QStyledItemDelegate):
    """Paints full-bleed row backgrounds/selection while giving text cells crisp
    horizontal padding so QTableWidget::item can keep padding: 0px without clipping
    embedded cellWidgets (status badges & action buttons)."""

    _H_PAD = 10

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()

        bg_opt = QStyleOptionViewItem(opt)
        bg_opt.text = ""
        bg_opt.icon = QIcon()
        style.drawControl(QStyle.CE_ItemViewItem, bg_opt, painter, opt.widget)

        if opt.text:
            painter.save()
            text_rect = opt.rect.adjusted(self._H_PAD, 0, -self._H_PAD, 0)
            painter.setFont(opt.font)
            if opt.state & QStyle.State_Selected:
                pen_color = opt.palette.color(QPalette.HighlightedText)
            else:
                fg_data = index.data(Qt.ForegroundRole)
                if isinstance(fg_data, QBrush):
                    pen_color = fg_data.color()
                elif isinstance(fg_data, QColor):
                    pen_color = fg_data
                else:
                    pen_color = opt.palette.color(QPalette.Text)
            painter.setPen(pen_color)
            elided = opt.fontMetrics.elidedText(opt.text, opt.textElideMode, max(0, text_rect.width()))
            painter.drawText(text_rect, int(opt.displayAlignment), elided)
            painter.restore()

    def sizeHint(self, option, index):
        sh = super().sizeHint(option, index)
        return QSize(sh.width() + self._H_PAD * 2, sh.height())


class ClientStatementDialog(QDialog):
    """
    Dialogue de Relevé de Compte Client (Customer Account Statement).
    Affiche l'historique financier complet (Factures, Règlements, Avoirs),
    calcule le solde initial, les mouvements et le solde progressif,
    et permet l'exportation PDF A4 formaté.
    """

    def __init__(self, data_manager, client_id=None, parent=None, embedded: bool = False):
        super().__init__(parent)
        self.data_manager = data_manager
        self.client_id = client_id
        self._embedded = bool(embedded)
        self.client_manager = data_manager.clients
        self.ledger_data = {}
        self._open_detail_dialogs = []
        self._initialized = False

        if self._embedded:
            self.setWindowFlags(Qt.Widget)
        else:
            self.setWindowFlags(Qt.Window | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
            self.resize(1100, 700)
            self.setMinimumSize(680, 440)

        self.init_ui()
        if self._embedded and hasattr(self, "btn_top_close"):
            self.btn_top_close.setVisible(False)
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if self.client_id is not None:
            self.apply_preset("this_month")

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_embedded", False):
            self.showMaximized()

    def set_client(self, client_id) -> None:
        """Switch the displayed ledger to `client_id` without opening a modal dialog."""
        if client_id is None:
            self.client_id = None
            return
        self.client_id = int(client_id)
        self.load_ledger()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # 1. Flat Header Bar
        self.header_frame = QFrame()
        self.header_frame.setObjectName("ClientLedgerHeader")
        self.header_frame.setStyleSheet("""
            QFrame#ClientLedgerHeader {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientLedgerHeader QLabel {
                border: none;
                background: transparent;
            }
        """)
        header_layout = QHBoxLayout(self.header_frame)
        header_layout.setContentsMargins(16, 10, 16, 10)
        header_layout.setSpacing(12)

        self.lbl_client_title = QLabel()
        self.lbl_client_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0E7471;")
        self.lbl_client_title.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        header_layout.addWidget(self.lbl_client_title)

        header_layout.addStretch(1)

        self.lbl_client_meta = QLabel("")
        self.lbl_client_meta.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600;")
        self.lbl_client_meta.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        header_layout.addWidget(self.lbl_client_meta)

        layout.addWidget(self.header_frame)

        # 2. Controls Toolbar (Dedicated Top Utility Bar with clean <label> texts)
        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(8)

        self.lbl_p = QLabel()
        self.lbl_p.setStyleSheet("font-weight: 600; font-size: 12px; color: #475569; border: none; background: transparent;")
        filter_layout.addWidget(self.lbl_p)

        self.preset_combo = QComboBox()
        self.preset_combo.setObjectName("StatementPresetCombo")
        for preset_key in ("this_month", "last_month", "last_quarter", "last_30_days", "this_year", "all", "custom"):
            self.preset_combo.addItem("", preset_key)
        self.preset_combo.setFixedHeight(36)
        self.preset_combo.setMinimumWidth(122)
        self.preset_combo.setStyleSheet("""
            QComboBox#StatementPresetCombo {
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 600;
                color: #1F2937;
                background-color: #FFFFFF;
            }
            QComboBox#StatementPresetCombo:hover { border-color: #0E7471; }
            QComboBox#StatementPresetCombo:focus { border: 1.5px solid #0E7471; }
        """)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        filter_layout.addWidget(self.preset_combo)

        self.lbl_du = QLabel()
        self.lbl_du.setStyleSheet("font-weight: 600; font-size: 12px; color: #475569; border: none; background: transparent;")
        filter_layout.addWidget(self.lbl_du)

        self.date_start = QDateEdit()
        self.date_start.setCalendarPopup(True)
        self.date_start.setDate(QDate.currentDate().addMonths(-1))
        self.date_start.setFixedHeight(36)
        self.date_start.setMinimumWidth(132)
        self.date_start.setStyleSheet("""
            QDateEdit {
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
                color: #1F2937;
                background-color: #FFFFFF;
            }
            QDateEdit:hover { border-color: #0E7471; }
            QDateEdit:focus { border: 1.5px solid #0E7471; }
        """)
        self.date_start.dateChanged.connect(self._on_date_changed)
        filter_layout.addWidget(self.date_start)

        self.lbl_au = QLabel()
        self.lbl_au.setStyleSheet("font-weight: 600; font-size: 12px; color: #475569; border: none; background: transparent;")
        filter_layout.addWidget(self.lbl_au)

        self.date_end = QDateEdit()
        self.date_end.setCalendarPopup(True)
        self.date_end.setDate(QDate.currentDate())
        self.date_end.setFixedHeight(36)
        self.date_end.setMinimumWidth(132)
        self.date_end.setStyleSheet("""
            QDateEdit {
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 600;
                color: #1F2937;
                background-color: #FFFFFF;
            }
            QDateEdit:hover { border-color: #0E7471; }
            QDateEdit:focus { border: 1.5px solid #0E7471; }
        """)
        self.date_end.dateChanged.connect(self._on_date_changed)
        filter_layout.addWidget(self.date_end)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("BtnStatementRefresh")
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setFixedHeight(36)
        self.btn_refresh.setStyleSheet("""
            QPushButton#BtnStatementRefresh {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 14px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton#BtnStatementRefresh:hover {
                background-color: #F1F5F9;
                border-color: #0E7471;
                color: #0E7471;
            }
            QPushButton#BtnStatementRefresh:pressed { background-color: #E2E8F0; }
        """)
        self.btn_refresh.clicked.connect(self.load_ledger)
        filter_layout.addWidget(self.btn_refresh)

        filter_layout.addStretch(1)

        self.btn_print = QPushButton()
        self.btn_print.setObjectName("BtnStatementPrint")
        self.btn_print.setIcon(get_duotone_icon("print", 14))
        self.btn_print.setIconSize(QSize(14, 14))
        self.btn_print.setCursor(Qt.PointingHandCursor)
        self.btn_print.setFixedHeight(36)
        self.btn_print.setStyleSheet("""
            QPushButton#BtnStatementPrint {
                background-color: #FFFFFF;
                color: #0E7471;
                border: 1.5px solid #0E7471;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 700;
                font-size: 12px;
            }
            QPushButton#BtnStatementPrint:hover { background-color: #E6F4F1; }
            QPushButton#BtnStatementPrint:pressed { background-color: #CCEBE5; }
        """)
        self.btn_print.clicked.connect(self.print_statement)
        filter_layout.addWidget(self.btn_print)

        self.btn_export_pdf = QPushButton()
        self.btn_export_pdf.setObjectName("BtnStatementExportPdf")
        self.btn_export_pdf.setIcon(get_duotone_icon("pdf_white", 14))
        self.btn_export_pdf.setIconSize(QSize(14, 14))
        self.btn_export_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_export_pdf.setFixedHeight(36)
        self.btn_export_pdf.setStyleSheet("""
            QPushButton#BtnStatementExportPdf {
                background-color: #0E7471;
                color: #FFFFFF;
                font-weight: 700;
                padding: 0 18px;
                border: none;
                border-radius: 6px;
                font-size: 12px;
            }
            QPushButton#BtnStatementExportPdf:hover { background-color: #0A5C59; }
            QPushButton#BtnStatementExportPdf:pressed { background-color: #084846; }
        """)
        self.btn_export_pdf.clicked.connect(self.export_pdf)
        filter_layout.addWidget(self.btn_export_pdf)

        self.btn_top_close = QPushButton()
        self.btn_top_close.setCursor(Qt.PointingHandCursor)
        self.btn_top_close.setFixedHeight(36)
        self.btn_top_close.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #475569;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
                padding: 0 16px;
                font-weight: 600;
                font-size: 12px;
            }
            QPushButton:hover { background-color: #F8FAFC; border-color: #CBD5E1; color: #1E293B; }
            QPushButton:pressed { background-color: #F1F5F9; }
        """)
        self.btn_top_close.clicked.connect(self.accept)
        filter_layout.addWidget(self.btn_top_close)

        layout.addLayout(filter_layout)

        # 3. KPI Summary Cards (Flat, clean with strong contrast and smooth borders)
        kpi_layout = QHBoxLayout()
        kpi_layout.setSpacing(10)

        cur = tr("clients.statement.currency")
        self.card_initial = self._create_kpi_card("", f"0.00 {cur}", "#1E293B")
        self.card_debit = self._create_kpi_card("", f"0.00 {cur}", "#0284C7")
        self.card_credit = self._create_kpi_card("", f"0.00 {cur}", "#16A34A")
        self.card_final = self._create_kpi_card("", f"0.00 {cur}", "#DC2626")

        kpi_layout.addWidget(self.card_initial, 1)
        kpi_layout.addWidget(self.card_debit, 1)
        kpi_layout.addWidget(self.card_credit, 1)
        kpi_layout.addWidget(self.card_final, 1)
        layout.addLayout(kpi_layout)

        # 4. Table du Grand Livre (Dense Data Table Spreadsheet)
        self.table = QTableWidget()
        self.table.setObjectName("ClientStatementTable")
        self.table.setColumnCount(8)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setShowGrid(True)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.table.setItemDelegate(_StatementCellDelegate(self.table))

        self.table.setStyleSheet("""
            QTableWidget#ClientStatementTable {
                background-color: #FFFFFF;
                border: 1px solid #DDE3EA;
                border-radius: 6px;
                gridline-color: #E2E8F0;
                font-size: 12px;
                color: #1F2937;
                selection-background-color: #E6F4F1;
                selection-color: #1F2937;
                alternate-background-color: #F8FAFC;
            }
            QTableWidget#ClientStatementTable::item {
                padding: 0px;
                border-bottom: 1px solid #F1F5F9;
            }
            QTableWidget#ClientStatementTable::item:selected {
                background-color: #E6F4F1;
                color: #1F2937;
            }
            QTableWidget#ClientStatementTable QHeaderView::section {
                background-color: #F8FAFC;
                color: #1F2937;
                font-weight: 700;
                font-size: 12px;
                border: none;
                border-bottom: 2px solid #0E7471;
                border-right: 1px solid #E2E8F0;
                padding: 7px 10px;
            }
        """)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Stretch)
        header.setSectionResizeMode(7, QHeaderView.Fixed)
        self.table.setColumnWidth(1, 180)
        self.table.setColumnWidth(7, 130)

        # Interactive double click row preview
        self.table.cellDoubleClicked.connect(lambda row, col: self.open_transaction_details(row))

        layout.addWidget(self.table, 1)

        # 5. Bottom Status and Legend (Single Unified Bar, duplicate bottom close button removed)
        bottom_layout = QHBoxLayout()
        self.lbl_legend = QLabel()
        self.lbl_legend.setStyleSheet("font-size: 11px; color: #64748B; font-style: italic; border: none; background: transparent;")
        bottom_layout.addWidget(self.lbl_legend)
        bottom_layout.addStretch(1)
        layout.addLayout(bottom_layout)

    def retranslate_ui(self):
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        start_align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        end_align = (Qt.AlignLeft if rtl else Qt.AlignRight) | Qt.AlignAbsolute | Qt.AlignVCenter
        self.lbl_client_title.setAlignment(start_align)
        self.lbl_client_meta.setAlignment(end_align)
        for card in (self.card_initial, self.card_debit, self.card_credit, self.card_final):
            for child_name in ("title", "val"):
                lbl = card.findChild(QLabel, child_name)
                if lbl:
                    lbl.setAlignment(start_align)
        self.setWindowTitle(tr("clients.statement.title"))
        self.lbl_p.setText(tr("clients.statement.lbl_period"))
        self.preset_combo.blockSignals(True)
        for i in range(self.preset_combo.count()):
            pkey = self.preset_combo.itemData(i)
            if pkey:
                self.preset_combo.setItemText(i, tr(f"clients.statement.presets.{pkey}"))
        self.preset_combo.blockSignals(False)
        self.lbl_du.setText(tr("clients.statement.lbl_from"))
        self.lbl_au.setText(tr("clients.statement.lbl_to"))
        self.btn_refresh.setText(tr("clients.statement.btn_refresh"))
        self.btn_print.setText(tr("clients.statement.btn_print"))
        self.btn_export_pdf.setText(tr("clients.statement.btn_export_pdf"))
        self.btn_top_close.setText(tr("clients.statement.btn_close"))
        self._update_card_title(self.card_initial, tr("clients.statement.kpi_initial").upper())
        self._update_card_title(self.card_debit, tr("clients.statement.kpi_debit").upper())
        self._update_card_title(self.card_credit, tr("clients.statement.kpi_credit").upper())
        self._update_card_title(self.card_final, tr("clients.statement.kpi_final").upper())
        self.table.setHorizontalHeaderLabels([
            tr("clients.statement.headers.date"),
            tr("clients.statement.headers.type"),
            tr("clients.statement.headers.ref"),
            tr("clients.statement.headers.debit"),
            tr("clients.statement.headers.credit"),
            tr("clients.statement.headers.balance"),
            tr("clients.statement.headers.notes"),
            tr("clients.statement.headers.actions"),
        ])
        self.table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignCenter)
        self.table.horizontalHeaderItem(3).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(4).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(5).setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(6).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeaderItem(7).setTextAlignment(Qt.AlignCenter)
        self.lbl_legend.setText(tr("clients.statement.legend"))
        if self._initialized:
            self.load_ledger()
        else:
            self.lbl_client_title.setText(tr("clients.statement.loading_client"))

    def _create_kpi_card(self, title, default_val, text_color):
        frame = QFrame()
        frame.setObjectName("ClientKpiStrip")
        frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        frame.setStyleSheet("""
            QFrame#ClientKpiStrip {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QFrame#ClientKpiStrip QLabel {
                border: none;
                background: transparent;
            }
        """)
        l = QVBoxLayout(frame)
        l.setContentsMargins(14, 10, 14, 10)
        l.setSpacing(4)

        lbl_t = QLabel(title.upper())
        lbl_t.setObjectName("title")
        lbl_t.setStyleSheet("font-size: 11px; font-weight: 700; color: #64748B; letter-spacing: 0.3px;")
        lbl_v = QLabel(default_val)
        lbl_v.setStyleSheet(f"font-size: 16px; font-weight: 800; color: {text_color};")
        lbl_v.setObjectName("val")

        l.addWidget(lbl_t)
        l.addWidget(lbl_v)
        return frame

    def _update_card_title(self, frame, text):
        title_lbl = frame.findChild(QLabel, "title")
        if title_lbl:
            title_lbl.setText(text)

    def _update_card_val(self, frame, text):
        val_lbl = frame.findChild(QLabel, "val")
        if val_lbl:
            val_lbl.setText(text)

    def _on_date_changed(self):
        idx = self.preset_combo.findData("custom")
        if idx >= 0 and self.preset_combo.currentIndex() != idx:
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(idx)
            self.preset_combo.blockSignals(False)

    def _on_preset_changed(self, index):
        presets = ["this_month", "last_month", "last_quarter", "last_30_days", "this_year", "all", "custom"]
        if 0 <= index < len(presets):
            self.apply_preset(presets[index])

    def apply_preset(self, preset_key):
        if preset_key == "custom":
            self.load_ledger()
            return

        today = date.today()
        if preset_key == "this_month":
            start = date(today.year, today.month, 1)
            end = today
        elif preset_key == "last_month":
            first_this_month = date(today.year, today.month, 1)
            last_day_prev = first_this_month - timedelta(days=1)
            start = date(last_day_prev.year, last_day_prev.month, 1)
            end = last_day_prev
        elif preset_key == "last_quarter":
            curr_quarter = (today.month - 1) // 3 + 1
            if curr_quarter == 1:
                prev_quarter = 4
                year = today.year - 1
            else:
                prev_quarter = curr_quarter - 1
                year = today.year
            start_month = (prev_quarter - 1) * 3 + 1
            start = date(year, start_month, 1)
            end_month = start_month + 2
            if end_month in (1, 3, 5, 7, 8, 10, 12):
                end_day = 31
            elif end_month == 2:
                end_day = 29 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 28
            else:
                end_day = 30
            end = date(year, end_month, end_day)
        elif preset_key == "last_30_days":
            start = today - timedelta(days=30)
            end = today
        elif preset_key == "this_year":
            start = date(today.year, 1, 1)
            end = today
        elif preset_key == "all":
            start = date(2020, 1, 1)
            end = today
        else:
            start = date(today.year, today.month, 1)
            end = today

        self.date_start.blockSignals(True)
        self.date_end.blockSignals(True)
        self.date_start.setDate(QDate(start.year, start.month, start.day))
        self.date_end.setDate(QDate(end.year, end.month, end.day))
        self.date_start.blockSignals(False)
        self.date_end.blockSignals(False)
        self.load_ledger()

    def _fmt_money_display(self, amount: float, currency: str) -> str:
        """Format monetary string safely for both RTL (keeps negative sign attached to number while preserving Arabic 'number + currency' order) and LTR."""
        formatted = format_money(amount)
        if is_rtl():
            return f"\u200f\u2066{formatted}\u2069 {currency}"
        return f"{formatted} {currency}"

    def _format_statement_type(self, tx: dict) -> str:
        code = str(tx.get("doc_code") or "").upper()
        if not code:
            raw_t = str(tx.get("type") or "")
            if "Paiement Complet" in raw_t or "(PC)" in raw_t:
                code = "BON_C"
            elif "Livraison" in raw_t or "(PL)" in raw_t:
                code = "BON_LIVRAISON"
            elif "Crédit" in raw_t or "(CR)" in raw_t:
                code = "BON_CREDIT"
            elif raw_t == "Versement":
                code = "BON_VERSEMENT"
            elif "Paiement" in raw_t or "Règlement" in raw_t:
                code = "PAYMENT"
            elif "Avoir" in raw_t:
                code = "CREDIT_NOTE"
        if code == "PAYMENT":
            raw_m = str(tx.get("payment_method") or "Cash").strip()
            m_base = raw_m.split("_")[0]
            m_lbl = tr(f"clients.statement.methods.{m_base}", default=raw_m)
            return tr("clients.statement.doc_types.PAYMENT", method=m_lbl)
        if code:
            return tr(f"clients.statement.doc_types.{code}", default=str(tx.get("type") or code))
        return str(tx.get("type") or "")

    def _format_statement_note(self, tx: dict) -> str:
        raw_note = str(tx.get("notes") or "").strip()
        if tx.get("doc_category") == "invoice":
            st_raw = str(tx.get("status") or "").strip()
            st_lbl = tr(f"clients.statement.status_notes.{st_raw}", default=st_raw)
            return st_lbl or raw_note
        if raw_note.startswith("Paiement direct sur ") or raw_note.startswith("Encaissement sur ") or raw_note == "Paiement direct à la vente":
            ref_disp = str(tx.get("order_number") or tx.get("reference") or "").strip()
            return tr("clients.statement.direct_payment_note", ref=ref_disp)
        return raw_note

    def _create_type_badge(self, type_label, is_non_binding, doc_code: str = ""):
        w = QWidget()
        w.setObjectName("StatementTypeBadgeCell")
        w.setStyleSheet("QWidget#StatementTypeBadgeCell { background: transparent; }")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setAlignment(Qt.AlignVCenter)
        lbl = QLabel(type_label)
        lbl.setObjectName("StatementTypeBadge")
        lbl.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        code_up = (doc_code or "").upper()
        if is_non_binding:
            bg, fg, bc = "#F1F5F9", "#64748B", "#CBD5E1"
        elif code_up == "BON_C":
            bg, fg, bc = "#DCFCE7", "#15803D", "#86EFAC"
        elif code_up == "BON_LIVRAISON":
            bg, fg, bc = "#E0F2FE", "#0369A1", "#BAE6FD"
        elif code_up == "BON_VERSEMENT":
            bg, fg, bc = "#EEF2FF", "#4338CA", "#C7D2FE"
        elif code_up == "BON_CREDIT":
            bg, fg, bc = "#FEF3C7", "#B45309", "#FDE68A"
        elif code_up == "PAYMENT" or "تسديد" in type_label or "Paiement" in type_label or "Règlement" in type_label:
            bg, fg, bc = "#DCFCE7", "#15803D", "#BBF7D0"
        elif code_up == "CREDIT_NOTE" or "Avoir" in type_label:
            bg, fg, bc = "#F3E8FF", "#7E22CE", "#E9D5FF"
        elif "Gros" in type_label or "Wholesale" in type_label:
            bg, fg, bc = "#E0F2FE", "#0369A1", "#BAE6FD"
        else:
            bg, fg, bc = "#F0FDF4", "#0E7471", "#BCE3DC"

        lbl.setStyleSheet(f"""
            QLabel#StatementTypeBadge {{
                background-color: {bg};
                color: {fg};
                border: 1px solid {bc};
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }}
        """)
        lay.addWidget(lbl)
        lay.addStretch(1)
        return w

    def load_ledger(self):
        if self.client_id is None or not self.client_manager:
            self.ledger_data = {}
            self.lbl_client_title.setText(tr("clients.tab.msg_select_statement"))
            self.lbl_client_meta.setText("")
            if hasattr(self, "table"):
                self.table.setRowCount(0)
            return
        start_str = self.date_start.date().toString("yyyy-MM-dd")
        end_str = self.date_end.date().toString("yyyy-MM-dd")

        self.ledger_data = self.client_manager.get_client_ledger(
            self.client_id, start_date=start_str, end_date=end_str
        )

        client = self.ledger_data.get('client', {})
        name = client.get('Client_Name') or tr("clients.statement.unknown_client")
        contact = client.get('Phone') or client.get('Contact_Person') or ""
        city = client.get('City') or ""
        tier = client.get('Price_Tier') or "Prix_1"
        limit = float(client.get('Credit_Limit') or 0.0)
        currency = tr("clients.statement.currency")

        self.lbl_client_title.setText(name)
        self.lbl_client_meta.setText(
            tr("clients.statement.client_meta", contact=contact, city=city, tier=tier, limit=format_money(limit))
        )

        initial = float(self.ledger_data.get('initial_balance', 0.0))
        final = float(self.ledger_data.get('final_balance', 0.0))
        txs = self.ledger_data.get('transactions', [])

        total_debit = sum(t.get('debit', 0.0) for t in txs)
        total_credit = sum(t.get('credit', 0.0) for t in txs)

        self._update_card_val(self.card_initial, self._fmt_money_display(initial, currency))
        self._update_card_val(self.card_debit, self._fmt_money_display(total_debit, currency))
        self._update_card_val(self.card_credit, self._fmt_money_display(total_credit, currency))
        self._update_card_val(self.card_final, self._fmt_money_display(final, currency))

        # Color final balance
        val_lbl = self.card_final.findChild(QLabel, "val")
        if val_lbl:
            if final <= 0:
                val_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #16A34A;")
            elif limit > 0 and final > limit:
                val_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #DC2626;")
            else:
                val_lbl.setStyleSheet("font-size: 16px; font-weight: 800; color: #D97706;")

        # Populate table
        self.table.setRowCount(0)
        max_badge_w = 0
        for row_idx, t in enumerate(txs):
            self.table.insertRow(row_idx)

            # 0. Date
            date_item = QTableWidgetItem(t['date'])
            date_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row_idx, 0, date_item)

            # 1. Type with localized PC/PL/V/CR badge
            type_label = self._format_statement_type(t)
            is_non_binding = t.get('is_non_binding', False)
            off_tag = tr("clients.statement.off_balance_tag")
            if is_non_binding and "[Hors bilan]" not in type_label and off_tag not in type_label:
                type_label += f" {off_tag}"

            badge_widget = self._create_type_badge(type_label, is_non_binding, doc_code=str(t.get("doc_code") or ""))
            self.table.setCellWidget(row_idx, 1, badge_widget)
            badge_lbl = badge_widget.findChild(QLabel, "StatementTypeBadge")
            if badge_lbl is not None:
                badge_lbl.ensurePolished()
                badge_w = max(badge_widget.sizeHint().width(), badge_lbl.sizeHint().width() + 20)
                max_badge_w = max(max_badge_w, badge_w)

            # 2. Reference (real Bon Number like 9-0007; internal invoice/payment ref in tooltip)
            disp_ref = str(t.get("order_number") or t.get("reference") or "")
            ref_item = QTableWidgetItem(disp_ref)
            ref_item.setTextAlignment(Qt.AlignCenter)
            ref_item.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            internal_ref = str(t.get("internal_ref") or "").strip()
            if internal_ref and internal_ref != disp_ref:
                ref_item.setToolTip(f"{disp_ref}  ({internal_ref})")
            if is_non_binding:
                ref_item.setForeground(QColor("#64748B"))
            else:
                ref_item.setForeground(QColor("#0E7471"))
            self.table.setItem(row_idx, 2, ref_item)

            # 3. Débit (+)
            debit_val = t['debit']
            if is_non_binding:
                raw_amt = t.get('raw_amount', 0.0)
                debit_item = QTableWidgetItem(self._fmt_money_display(0.0, currency))
                debit_item.setToolTip(tr("clients.statement.off_balance_tooltip", amount=format_money(raw_amt)))
                debit_item.setForeground(QColor("#94A3B8"))
                font = debit_item.font()
                font.setItalic(True)
                debit_item.setFont(font)
            else:
                debit_item = QTableWidgetItem(self._fmt_money_display(debit_val, currency) if debit_val > 0 else "-")
                if debit_val > 0:
                    debit_item.setForeground(QColor("#0284C7"))
                    debit_item.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            debit_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row_idx, 3, debit_item)

            # 4. Crédit (-)
            credit_val = t['credit']
            credit_item = QTableWidgetItem(self._fmt_money_display(credit_val, currency) if credit_val > 0 else "-")
            credit_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if credit_val > 0:
                credit_item.setForeground(QColor("#16A34A"))
                credit_item.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
            self.table.setItem(row_idx, 4, credit_item)

            # 5. Solde Progressif
            bal_val = t['balance']
            bal_item = QTableWidgetItem(self._fmt_money_display(bal_val, currency))
            bal_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            bal_item.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if bal_val > 0:
                bal_item.setForeground(QColor("#DC2626"))
            elif bal_val < 0:
                bal_item.setForeground(QColor("#16A34A"))
            else:
                bal_item.setForeground(QColor("#475569"))
            self.table.setItem(row_idx, 5, bal_item)

            # 6. Notes (localized, no raw French status leaks)
            note_str = self._format_statement_note(t)
            if is_non_binding and "Hors bilan" not in note_str:
                note_str = f"{tr('clients.statement.off_balance_note')} | {note_str}".strip(" |")
            note_item = QTableWidgetItem(note_str)
            note_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if is_non_binding:
                note_item.setForeground(QColor("#64748B"))
            self.table.setItem(row_idx, 6, note_item)

            # 7. Actions Button (Modalless Preview)
            act_container = QWidget()
            act_container.setObjectName("StatementActionCell")
            act_container.setStyleSheet("QWidget#StatementActionCell { background: transparent; }")
            act_layout = QHBoxLayout(act_container)
            act_layout.setContentsMargins(8, 0, 8, 0)
            act_layout.setAlignment(Qt.AlignCenter)

            btn_view = QPushButton(tr("clients.statement.btn_details"))
            btn_view.setObjectName("BtnStatementDetails")
            btn_view.setIcon(get_duotone_icon("statement", 13))
            btn_view.setIconSize(QSize(13, 13))
            btn_view.setCursor(Qt.PointingHandCursor)
            btn_view.setFixedHeight(32)
            btn_view.setMinimumWidth(104)
            btn_view.setStyleSheet("""
                QPushButton#BtnStatementDetails {
                    background-color: #F0FDFA;
                    color: #0F766E;
                    font-size: 12px;
                    font-weight: 700;
                    border-radius: 6px;
                    padding: 0px 12px;
                    border: 1.5px solid #0E7471;
                }
                QPushButton#BtnStatementDetails:hover {
                    background-color: #0E7471;
                    color: #FFFFFF;
                    border-color: #0E7471;
                }
                QPushButton#BtnStatementDetails:pressed {
                    background-color: #0A5C59;
                    color: #FFFFFF;
                }
            """)
            btn_view.clicked.connect(lambda _, r=row_idx: self.open_transaction_details(r))
            act_layout.addWidget(btn_view)
            self.table.setCellWidget(row_idx, 7, act_container)

        header_col1_w = self.table.horizontalHeader().sectionSizeHint(1)
        self.table.setColumnWidth(1, max(140, header_col1_w + 16, max_badge_w + 12))

    def open_transaction_details(self, row_idx: int):
        """
        Ouvre un dialogue modalless (non-modal) affichant les détails réels de l'opération.
        Plusieurs fenêtres peuvent être ouvertes et comparées en même temps sans bloquer le relevé.
        """
        if row_idx < 0:
            return
        txs = self.ledger_data.get('transactions', [])
        if row_idx >= len(txs):
            return
        t = txs[row_idx]
        client_info = self.ledger_data.get('client', {})

        dlg = TransactionDetailsDialog(self.data_manager, t, client_info, parent=self)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

        # Conserver la référence pour éviter le garbage collection
        self._open_detail_dialogs.append(dlg)
        dlg.destroyed.connect(lambda: self._open_detail_dialogs.remove(dlg) if dlg in self._open_detail_dialogs else None)

    def print_statement(self):
        """Génère un PDF temporaire et l'ouvre directement pour impression."""
        import tempfile
        client = self.ledger_data.get('client', {})
        client_name = client.get('Client_Name') or "Client"
        safe_name = "".join(c for c in client_name if c.isalnum() or c in (' ', '_', '-')).strip()
        temp_dir = tempfile.gettempdir()
        temp_pdf = os.path.join(temp_dir, f"Releve_{safe_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf")
        if self._generate_pdf_file(temp_pdf):
            try:
                os.startfile(temp_pdf)
            except Exception as e:
                logging.error(f"Error opening statement PDF for printing: {e}")

    def export_pdf(self):
        client = self.ledger_data.get('client', {})
        client_name = client.get('Client_Name') or "Client"
        safe_name = "".join(c for c in client_name if c.isalnum() or c in (' ', '_', '-')).strip()
        default_filename = f"Releve_Compte_{safe_name}_{datetime.now().strftime('%Y%m%d')}.pdf"

        file_path, _ = QFileDialog.getSaveFileName(
            self, tr("clients.statement.save_pdf_title"), default_filename, tr("clients.statement.save_pdf_filter")
        )
        if not file_path:
            return

        if self._generate_pdf_file(file_path):
            reply = QMessageBox.information(
                self,
                tr("clients.statement.title_export_success"),
                tr("clients.statement.msg_export_success", path=file_path),
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                try:
                    os.startfile(file_path)
                except Exception as e:
                    logging.error(f"Error opening exported statement PDF: {e}")

    def _generate_pdf_file(self, file_path: str, paper_size: str = None, doc_language: str = None) -> bool:
        if not HAS_REPORTLAB:
            QMessageBox.warning(self, tr("clients.statement.title_missing_lib"), tr("clients.statement.msg_missing_reportlab"))
            return False

        try:
            prefs = resolve_pdf_preferences(self.data_manager, paper_override=paper_size, lang_override=doc_language)
            doc_lang = prefs["doc_lang"]
            metrics = get_doc_metrics(prefs["paper_size"])
            accent_hex = prefs["theme_color"]
            styles = make_doc_styles(doc_lang, metrics, accent_hex=accent_hex)
            company = prefs["company"]
            cur = currency_unit(doc_lang)
            pad = metrics["cell_pad"]

            client = self.ledger_data.get('client', {})
            client_name = client.get('Client_Name') or doc_tr("pdf_docs.default_client", doc_lang)

            m_pt = metrics["margin_pt"]
            has_banner = has_top_banner(prefs)
            top_margin = (
                max(m_pt, float(prefs["settings"].get("banner_height_cm", 4.8)) * cm * metrics["scale"] + 8)
                if has_banner
                else m_pt
            )
            doc = SimpleDocTemplate(
                file_path,
                pagesize=metrics["pagesize"],
                leftMargin=m_pt,
                rightMargin=m_pt,
                topMargin=top_margin,
                bottomMargin=m_pt,
            )

            story = []

            # 1 & 2. En-tête unifié + Titre du Relevé + Code-Barres Client
            period_str = doc_tr(
                "pdf_docs.statement_period",
                doc_lang,
                start=self.date_start.date().toString('dd/MM/yyyy'),
                end=self.date_end.date().toString('dd/MM/yyyy'),
            )
            bc_client = sanitize_barcode_value(client.get("Client_Code") or f"CL-{self.client_id:04d}") or f"CL-{self.client_id:04d}"
            story.append(
                build_document_header(
                    doc_title=doc_tr("pdf_docs.statement_title", doc_lang),
                    subtitle=period_str,
                    doc_ref=f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}",
                    doc_date=f"{doc_tr('pdf_docs.date', doc_lang)} {datetime.now().strftime('%Y-%m-%d')}",
                    barcode_value=bc_client,
                    prefs=prefs,
                    metrics=metrics,
                    styles=styles,
                    accent_hex=accent_hex,
                    data_manager=self.data_manager,
                )
            )
            story.append(Spacer(1, metrics["spacer_sm"]))

            # 3. Informations Client (2 balanced columns, mirrored in RTL)
            tax_id = client.get('Tax_ID_Number') or client.get('Tax_ID') or '-'
            rc = client.get('Commercial_Reg_No') or client.get('Commercial_Register') or '-'
            c_col0_w = max(40.0, (metrics["avail_w"] * (9.5 / 18.0)) - 2 * pad)
            c_col1_w = max(40.0, (metrics["avail_w"] * (8.5 / 18.0)) - 2 * pad)

            client_rows_raw = [
                [
                    make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], max_width_pt=c_col0_w, bold=True),
                    make_paragraph(f"{doc_tr('pdf_docs.tier', doc_lang)} {client.get('Price_Tier', 'Prix_1')}", styles["body"], max_width_pt=c_col1_w),
                ],
                [
                    make_paragraph(f"{doc_tr('pdf_docs.contact', doc_lang)} {client.get('Contact_Person', '-')}", styles["body"], max_width_pt=c_col0_w),
                    make_paragraph(f"{doc_tr('pdf_docs.tel', doc_lang)} {client.get('Phone', '-')}", styles["body"], max_width_pt=c_col1_w),
                ],
                [
                    make_paragraph(f"{doc_tr('pdf_docs.nif', doc_lang)} {tax_id}", styles["body"], max_width_pt=c_col0_w),
                    make_paragraph(f"{doc_tr('pdf_docs.rc', doc_lang)} {rc}", styles["body"], max_width_pt=c_col1_w),
                ],
                [
                    make_paragraph(f"{doc_tr('pdf_docs.address', doc_lang)} {client.get('City') or client.get('Address') or '-'}", styles["body"], max_width_pt=c_col0_w),
                    make_paragraph(
                        f"{doc_tr('pdf_docs.credit_limit', doc_lang)} {format_doc_money(float(client.get('Credit_Limit') or 0.0), doc_lang)}",
                        styles["body"],
                        max_width_pt=c_col1_w,
                    ),
                ],
            ]
            story.append(
                build_info_card(
                    client_rows_raw,
                    [9.5, 8.5],
                    doc_lang,
                    metrics,
                    accent_hex=accent_hex,
                )
            )
            story.append(Spacer(1, metrics["spacer_sm"]))

            # 4. Tableau Récapitulatif KPI (wrapped Paragraphs -> zero horizontal header clipping/overlap!)
            initial = float(self.ledger_data.get('initial_balance', 0.0))
            final = float(self.ledger_data.get('final_balance', 0.0))
            txs = self.ledger_data.get('transactions', [])
            total_debit = sum(t.get('debit', 0.0) for t in txs)
            total_credit = sum(t.get('credit', 0.0) for t in txs)

            kpi_w = metrics["avail_w"] / 4.0
            kpi_cell_w = max(30.0, kpi_w - 2 * pad)
            kpi_headers = [
                make_paragraph(doc_tr("pdf_docs.kpi_initial", doc_lang), styles["tbl_header_center"], max_width_pt=kpi_cell_w, bold=True),
                make_paragraph(doc_tr("pdf_docs.kpi_debit", doc_lang), styles["tbl_header_center"], max_width_pt=kpi_cell_w, bold=True),
                make_paragraph(doc_tr("pdf_docs.kpi_credit", doc_lang), styles["tbl_header_center"], max_width_pt=kpi_cell_w, bold=True),
                make_paragraph(doc_tr("pdf_docs.kpi_final", doc_lang), styles["tbl_header_center"], max_width_pt=kpi_cell_w, bold=True),
            ]
            kpi_vals = [
                make_paragraph(format_doc_money(initial, doc_lang), styles["tbl_cell_center"], bold=True),
                make_paragraph(format_doc_money(total_debit, doc_lang), styles["tbl_cell_center"], bold=True),
                make_paragraph(format_doc_money(total_credit, doc_lang), styles["tbl_cell_center"], bold=True),
                make_paragraph(format_doc_money(final, doc_lang), styles["tbl_cell_center"], bold=True),
            ]
            t_kpi = Table([rtl_row(kpi_headers, doc_lang), rtl_row(kpi_vals, doc_lang)], colWidths=[kpi_w] * 4)
            t_kpi.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor(accent_hex)),
                ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor('#F1F5F9')),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#DDE3EA')),
                ('LEFTPADDING', (0, 0), (-1, -1), pad),
                ('RIGHTPADDING', (0, 0), (-1, -1), pad),
                ('TOPPADDING', (0, 0), (-1, -1), pad * 0.9),
                ('BOTTOMPADDING', (0, 0), (-1, -1), pad * 0.9),
            ]))
            story.append(t_kpi)
            story.append(Spacer(1, metrics["spacer_sm"]))

            # 5. Détail des Écritures (Ledger Grid - proportional for A4 & A5, mirrored RTL for Arabic)
            l_base_widths = scale_widths([2.3, 4.7, 2.8, 2.7, 2.7, 2.8], metrics["avail_w"])
            l_col_widths = rtl_widths(l_base_widths, doc_lang)
            ledger_headers = [
                doc_tr("pdf_docs.date", doc_lang).rstrip(" :"),
                doc_tr("pdf_docs.col_type", doc_lang),
                doc_tr("pdf_docs.col_ref", doc_lang),
                doc_tr("pdf_docs.col_debit", doc_lang, cur=cur),
                doc_tr("pdf_docs.col_credit", doc_lang, cur=cur),
                doc_tr("pdf_docs.col_balance", doc_lang, cur=cur),
            ]
            ledger_table_data = [
                rtl_row(
                    [
                        make_paragraph(
                            h,
                            styles["tbl_header_center"] if i <= 2 else styles["tbl_header"],
                            max_width_pt=max(24.0, l_base_widths[i] - 2 * pad),
                            bold=True,
                        )
                        for i, h in enumerate(ledger_headers)
                    ],
                    doc_lang,
                )
            ]

            off_tag = doc_tr("pdf_docs.off_balance", doc_lang)
            for t in txs:
                is_nb = t.get('is_non_binding', False)
                type_display = _format_statement_op_label(t.get('type'), doc_lang)
                if is_nb and "[Hors bilan]" not in type_display and off_tag not in type_display:
                    type_display = f"{type_display} {off_tag}"
                d_str = "0.00" if is_nb else (format_money(t['debit']) if float(t.get('debit') or 0) > 0 else "-")
                c_str = format_money(t['credit']) if float(t.get('credit') or 0) > 0 else "-"
                b_str = format_money(t['balance'])

                row_cells = [
                    make_paragraph(str(t.get('date') or ''), styles["tbl_cell_center"]),
                    make_paragraph(type_display, styles["tbl_cell"], max_width_pt=max(36.0, l_base_widths[1] - 2 * pad)),
                    make_paragraph(str(t.get('reference') or ''), styles["tbl_cell_center"], max_width_pt=max(24.0, l_base_widths[2] - 2 * pad)),
                    make_paragraph(d_str, styles["tbl_cell_num"]),
                    make_paragraph(c_str, styles["tbl_cell_num"]),
                    make_paragraph(b_str, styles["tbl_cell_num"], bold=True),
                ]
                ledger_table_data.append(rtl_row(row_cells, doc_lang))

            t_ledger = Table(ledger_table_data, colWidths=l_col_widths, repeatRows=1)
            t_ledger.setStyle(
                TableStyle(
                    make_modern_table_style(
                        accent_hex,
                        metrics,
                        header_dark=True,
                        compact_pad=True,
                    )
                )
            )
            story.append(t_ledger)
            story.append(Spacer(1, metrics["spacer_md"]))

            # 6. Mentions de clôture & Signatures
            sign_w = metrics["avail_w"] / 2.0
            sign_row = rtl_row(
                [
                    make_paragraph(doc_tr("pdf_docs.sign_company", doc_lang), styles["body"], bold=True),
                    make_paragraph(doc_tr("pdf_docs.sign_client_rec", doc_lang), styles["body"], bold=True),
                ],
                doc_lang,
            )
            t_sign = Table([sign_row], colWidths=[sign_w, sign_w])
            t_sign.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING', (0, 0), (-1, -1), 2),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ]))
            story.append(t_sign)

            banner_drawer = make_stamp_header_drawer(prefs, metrics)
            doc.build(story, onFirstPage=banner_drawer, onLaterPages=banner_drawer)
            return True

        except Exception as e:
            logging.error(f"Error generating statement PDF: {e}", exc_info=True)
            QMessageBox.critical(self, tr("clients.statement.title_pdf_error"), tr("clients.statement.msg_pdf_error", error=str(e)))
            return False
