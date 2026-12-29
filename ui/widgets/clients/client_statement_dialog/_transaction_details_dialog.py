# -*- coding: utf-8 -*-
"""Non-modal multi-instance transaction details dialog for client statements."""

import os
import logging
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QFrame,
    QMessageBox,
    QFileDialog,
    QFormLayout,
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QFont, QColor, QBrush
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.settings.pdf.pdf_document_service import (
    HAS_REPORTLAB,
    build_document_header,
    build_info_card,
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
