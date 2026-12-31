# -*- coding: utf-8 -*-
"""Print and ReportLab bilingual A4/A5 PDF export mixin for ClientStatementDialog."""

import os
import logging
from datetime import datetime, date
from PySide6.QtWidgets import QMessageBox, QFileDialog
from i18n import tr
from ui.formatting import format_money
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

if HAS_REPORTLAB:
    from reportlab.lib import colors
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Spacer
from ._helpers import _format_statement_op_label


class _ClientStatementPdfMixin:
    """Handles print_statement, export_pdf, and _generate_pdf_file."""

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

            raw_tier = str(client.get('Price_Tier') or 'Prix_1')
            tier_key = f"clients.tab.tiers.{raw_tier}"
            tier_label = doc_tr(tier_key, doc_lang)
            if tier_label == tier_key:
                tier_label = raw_tier

            client_rows_raw = [
                [
                    make_paragraph(f"{doc_tr('pdf_docs.client', doc_lang)} {client_name}", styles["body"], max_width_pt=c_col0_w, bold=True),
                    make_paragraph(f"{doc_tr('pdf_docs.tier', doc_lang)} {tier_label}", styles["body"], max_width_pt=c_col1_w),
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
