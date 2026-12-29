# -*- coding: utf-8 -*-
"""
ui/widgets/inventory/jijel_balance_dialog.py
============================================
كشف المقاصة (الصافي) بين محل الطاهير ومحل جيجل كنيوة:
- ما أخذناه من محل جيجل (علينا ليه) ← Reception_Log تحت المورّد "Magasin Jijel"
- ما أخذه محل جيجل من عندنا (لينا عليه) ← Sales_Orders_Theoretical تحت الزبون "محل جيجل كنيوة"
- الصافي = علينا ليه - لينا عليه (+ ندفعه لجيجل / - يدفعوه لنا / 0 متوازن)
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money


class JijelBalanceDialog(QDialog):
    def __init__(self, data_manager=None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self._from_jijel_rows: List[Dict[str, Any]] = []
        self._to_jijel_rows: List[Dict[str, Any]] = []
        self._total_from_jijel: float = 0.0
        self._total_to_jijel: float = 0.0

        self.resize(980, 620)
        self.setStyleSheet(
            """
            QDialog { background-color: #F8FAFC; color: #0F172A; }
            QFrame#KpiCard { background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px; }
            QTableWidget {
                background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px;
                gridline-color: #F1F5F9; font-size: 12px; color: #0F172A;
            }
            QHeaderView::section {
                background-color: #F1F5F9; color: #334155; font-weight: 800;
                border: none; border-bottom: 1.5px solid #CBD5E1; padding: 7px 8px;
            }
            QTabWidget::pane { border: 1px solid #E2E8F0; border-radius: 8px; background: #FFFFFF; }
            QTabBar::tab {
                background: #F1F5F9; color: #475569; padding: 8px 18px;
                font-weight: 700; font-size: 12.5px; border-top-left-radius: 6px; border-top-right-radius: 6px;
                margin-left: 4px;
            }
            QTabBar::tab:selected { background: #0F766E; color: #FFFFFF; }
            """
        )

        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_data()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # Header + period filter
        head = QHBoxLayout()
        title_box = QVBoxLayout()
        self.lbl_t = QLabel()
        self.lbl_t.setStyleSheet("font-size: 16px; font-weight: 900; color: #0F172A;")
        self.lbl_sub = QLabel()
        self.lbl_sub.setStyleSheet("font-size: 12px; color: #64748B;")
        title_box.addWidget(self.lbl_t)
        title_box.addWidget(self.lbl_sub)
        head.addLayout(title_box, 1)

        self.cmb_period = QComboBox()
        self.cmb_period.addItem("", "ALL")
        self.cmb_period.addItem("", "MONTH")
        self.cmb_period.addItem("", "WEEK")
        self.cmb_period.setFixedHeight(34)
        self.cmb_period.setMinimumWidth(140)
        self.cmb_period.currentIndexChanged.connect(self._load_data)
        head.addWidget(self.cmb_period)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_refresh.clicked.connect(self._load_data)
        head.addWidget(self.btn_refresh)
        root.addLayout(head)

        # 3 KPI Cards
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)

        def _make_card(color: str):
            card = QFrame()
            card.setObjectName("KpiCard")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(14, 10, 14, 10)
            lay.setSpacing(4)
            l_lbl = QLabel()
            l_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #64748B;")
            l_val = QLabel("0.00 DA")
            l_val.setStyleSheet(f"font-size: 20px; font-weight: 900; color: {color};")
            l_note = QLabel("")
            l_note.setStyleSheet("font-size: 11px; font-weight: 700; color: #475569;")
            lay.addWidget(l_lbl)
            lay.addWidget(l_val)
            lay.addWidget(l_note)
            return card, l_lbl, l_val, l_note

        c_from, self.lbl_from_title, self.lbl_from_total, self.lbl_from_cnt = _make_card("#DC2626")
        c_to, self.lbl_to_title, self.lbl_to_total, self.lbl_to_cnt = _make_card("#0F766E")
        c_net, self.lbl_net_title, self.lbl_net_total, self.lbl_net_dir = _make_card("#1D4ED8")

        kpi_row.addWidget(c_from, 1)
        kpi_row.addWidget(c_to, 1)
        kpi_row.addWidget(c_net, 1)
        root.addLayout(kpi_row)

        # Tabbed detail tables
        self.tabs = QTabWidget()

        self.tbl_from = self._make_table(5)
        self.tbl_to = self._make_table(5)

        self.tabs.addTab(self.tbl_from, "")
        self.tabs.addTab(self.tbl_to, "")
        root.addWidget(self.tabs, 1)

        # Footer
        foot = QHBoxLayout()
        self.lbl_hint = QLabel()
        self.lbl_hint.setStyleSheet("font-size: 11.5px; color: #64748B;")
        foot.addWidget(self.lbl_hint)
        foot.addStretch()

        self.btn_pdf = QPushButton()
        self.btn_pdf.setFixedHeight(36)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; "
            "border-radius:7px; padding:0 18px; font-size:12.5px; font-weight:800; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_pdf.clicked.connect(self._export_pdf)
        foot.addWidget(self.btn_pdf)

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-size:12.5px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.jijel_balance.window_title"))
        self.lbl_t.setText(tr("inventory.jijel_balance.title"))
        self.lbl_sub.setText(tr("inventory.jijel_balance.subtitle"))
        period_keys = ("period_all", "period_month", "period_week")
        for idx, pkey in enumerate(period_keys):
            if idx < self.cmb_period.count():
                self.cmb_period.setItemText(idx, tr(f"inventory.jijel_balance.{pkey}"))
        self.btn_refresh.setText(tr("inventory.jijel_balance.btn_refresh"))
        self.lbl_from_title.setText(tr("inventory.jijel_balance.kpi_from_title"))
        self.lbl_to_title.setText(tr("inventory.jijel_balance.kpi_to_title"))
        self.lbl_net_title.setText(tr("inventory.jijel_balance.kpi_net_title"))
        self.tbl_from.setHorizontalHeaderLabels([
            tr("inventory.jijel_balance.col_date"),
            tr("inventory.jijel_balance.col_order_ref"),
            tr("inventory.jijel_balance.col_bs_ref"),
            tr("inventory.jijel_balance.col_details"),
            tr("inventory.jijel_balance.col_amount"),
        ])
        self.tbl_to.setHorizontalHeaderLabels([
            tr("inventory.jijel_balance.col_date"),
            tr("inventory.jijel_balance.col_bon_ref"),
            tr("inventory.jijel_balance.col_bon_type"),
            tr("inventory.jijel_balance.col_status"),
            tr("inventory.jijel_balance.col_amount"),
        ])
        self.tabs.setTabText(0, tr("inventory.jijel_balance.tab_from"))
        self.tabs.setTabText(1, tr("inventory.jijel_balance.tab_to"))
        self.lbl_hint.setText(tr("inventory.jijel_balance.hint"))
        self.btn_pdf.setText(tr("inventory.jijel_balance.btn_pdf"))
        self.btn_close.setText(tr("common.close"))
        self._update_kpi_labels()

    def _update_kpi_labels(self) -> None:
        net = self._total_from_jijel - self._total_to_jijel
        self.lbl_from_total.setText(f"{format_money(self._total_from_jijel)} DA")
        self.lbl_from_cnt.setText(tr("inventory.jijel_balance.count_from", count=len(self._from_jijel_rows)))
        self.lbl_to_total.setText(f"{format_money(self._total_to_jijel)} DA")
        self.lbl_to_cnt.setText(tr("inventory.jijel_balance.count_to", count=len(self._to_jijel_rows)))
        self.lbl_net_total.setText(f"{format_money(abs(net))} DA")
        if net > 0.01:
            self.lbl_net_total.setStyleSheet("font-size: 20px; font-weight: 900; color: #DC2626;")
            self.lbl_net_dir.setText(tr("inventory.jijel_balance.net_we_owe"))
        elif net < -0.01:
            self.lbl_net_total.setStyleSheet("font-size: 20px; font-weight: 900; color: #0F766E;")
            self.lbl_net_dir.setText(tr("inventory.jijel_balance.net_they_owe"))
        else:
            self.lbl_net_total.setStyleSheet("font-size: 20px; font-weight: 900; color: #1D4ED8;")
            self.lbl_net_dir.setText(tr("inventory.jijel_balance.net_balanced"))

    @staticmethod
    def _make_table(col_count: int) -> QTableWidget:
        tbl = QTableWidget(0, col_count)
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        tbl.verticalHeader().setVisible(False)
        tbl.setAlternatingRowColors(True)
        hdr = tbl.horizontalHeader()
        for i in range(col_count):
            if i == 3:
                hdr.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                hdr.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        return tbl

    def _get_db(self):
        dm = self.data_manager
        if dm is None:
            return None
        if hasattr(dm, "get_db_connection"):
            return dm
        return getattr(dm, "db", None)

    def _load_data(self) -> None:
        db = self._get_db()
        if db is None:
            return
        period = str(self.cmb_period.currentData() or "ALL")
        rec_date_clause = ""
        ord_date_clause = ""
        if period == "MONTH":
            rec_date_clause = "AND r.Reception_Date >= DATE_FORMAT(NOW(), '%Y-%m-01')"
            ord_date_clause = "AND o.Order_Date >= DATE_FORMAT(NOW(), '%Y-%m-01')"
        elif period == "WEEK":
            rec_date_clause = "AND r.Reception_Date >= DATE_SUB(NOW(), INTERVAL 7 DAY)"
            ord_date_clause = "AND o.Order_Date >= DATE_SUB(NOW(), INTERVAL 7 DAY)"

        self._from_jijel_rows = []
        self._to_jijel_rows = []
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                # 1. What WE pulled FROM Magasin Jijel (Supplier)
                cur.execute(
                    f"""
                    SELECT r.BR_ID, r.Reception_Date, r.Supplier_Invoice_Ref, r.Supplier_BL_Ref,
                           COALESCE(r.Invoice_Total_TTC, 0) AS Amount,
                           COALESCE(r.Variance_Notes, '') AS Notes
                    FROM Reception_Log r
                    JOIN Suppliers s ON r.Supplier_ID = s.Supplier_ID
                    WHERE s.Deleted_At IS NULL
                      AND (LOWER(TRIM(s.Supplier_Name)) = 'magasin jijel' OR s.Supplier_Name LIKE '%جيجل%')
                      AND COALESCE(r.Variance_Notes, '') NOT LIKE '%[ANNULÉ]%'
                      {rec_date_clause}
                    ORDER BY r.Reception_Date DESC, r.BR_ID DESC
                    LIMIT 500
                    """
                )
                self._from_jijel_rows = cur.fetchall() or []

                # 2. What Magasin Jijel pulled FROM US (Client)
                cur.execute(
                    f"""
                    SELECT o.Order_ID, o.Order_Number, o.Order_Date, o.Bond_Type, o.Status,
                           COALESCE(o.Total_Amount_TTC, 0) AS Amount
                    FROM Sales_Orders_Theoretical o
                    LEFT JOIN Clients c ON o.Client_ID = c.Client_ID
                    WHERE o.Status NOT IN ('CANCELLED', 'REJECTED')
                      AND (
                          UPPER(COALESCE(c.Client_Code, '')) = 'JIJEL-KENIOUA'
                          OR COALESCE(c.Client_Name, '') LIKE '%جيجل كنيوة%'
                          OR COALESCE(c.Client_Name, '') LIKE '%magasin jijel%'
                      )
                      {ord_date_clause}
                    ORDER BY o.Order_Date DESC, o.Order_ID DESC
                    LIMIT 500
                    """
                )
                self._to_jijel_rows = cur.fetchall() or []
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), tr("inventory.jijel_balance.msg_load_error", error=err))
            return

        self._total_from_jijel = sum(float(r.get("Amount") or 0.0) for r in self._from_jijel_rows)
        self._total_to_jijel = sum(float(r.get("Amount") or 0.0) for r in self._to_jijel_rows)
        self._update_kpi_labels()
        self._fill_tables()

    def _fill_tables(self) -> None:
        self.tbl_from.setRowCount(len(self._from_jijel_rows))
        for i, r in enumerate(self._from_jijel_rows):
            dt = str(r.get("Reception_Date") or "")[:16]
            self.tbl_from.setItem(i, 0, QTableWidgetItem(dt))
            self.tbl_from.setItem(i, 1, QTableWidgetItem(str(r.get("Supplier_Invoice_Ref") or "—")))
            self.tbl_from.setItem(i, 2, QTableWidgetItem(str(r.get("Supplier_BL_Ref") or "—")))
            self.tbl_from.setItem(i, 3, QTableWidgetItem(str(r.get("Notes") or "—")))
            it_amt = QTableWidgetItem(f"{format_money(float(r.get('Amount') or 0.0))} DA")
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tbl_from.setItem(i, 4, it_amt)

        self.tbl_to.setRowCount(len(self._to_jijel_rows))
        for i, r in enumerate(self._to_jijel_rows):
            dt = str(r.get("Order_Date") or "")[:16]
            self.tbl_to.setItem(i, 0, QTableWidgetItem(dt))
            self.tbl_to.setItem(i, 1, QTableWidgetItem(str(r.get("Order_Number") or "—")))
            self.tbl_to.setItem(i, 2, QTableWidgetItem(str(r.get("Bond_Type") or "—")))
            self.tbl_to.setItem(i, 3, QTableWidgetItem(str(r.get("Status") or "—")))
            it_amt = QTableWidgetItem(f"{format_money(float(r.get('Amount') or 0.0))} DA")
            it_amt.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tbl_to.setItem(i, 4, it_amt)

    def _export_pdf(self) -> None:
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.lib.units import mm
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
            from ui.widgets.appliance_desks.bon_pdf_export import _ensure_arabic_font, _shape_rtl

            font_name = _ensure_arabic_font()
            period_lbl = self.cmb_period.currentText()
            net = self._total_from_jijel - self._total_to_jijel
            pdf_fmt = _shape_rtl if is_rtl() else (lambda s: s)
            align_code = 2 if is_rtl() else 0
            if net > 0.01:
                net_dir = tr("inventory.jijel_balance.pdf_net_we_owe", amount=format_money(abs(net)))
            elif net < -0.01:
                net_dir = tr("inventory.jijel_balance.pdf_net_they_owe", amount=format_money(abs(net)))
            else:
                net_dir = tr("inventory.jijel_balance.pdf_net_balanced")

            out_path = os.path.join(
                tempfile.gettempdir(),
                f"compensation_jijel_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf",
            )
            doc = SimpleDocTemplate(out_path, pagesize=A4, rightMargin=14 * mm, leftMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
            s_title = ParagraphStyle("t", fontName=font_name, fontSize=15, alignment=align_code, textColor=colors.HexColor("#0F172A"))
            s_sub = ParagraphStyle("s", fontName=font_name, fontSize=9.5, alignment=align_code, textColor=colors.HexColor("#475569"))
            s_h = ParagraphStyle("h", fontName=font_name, fontSize=11, alignment=align_code, textColor=colors.HexColor("#0F766E"))
            s_cell = ParagraphStyle("c", fontName=font_name, fontSize=8.5, alignment=align_code, textColor=colors.HexColor("#0F172A"))

            story = [
                Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_title")), s_title),
                Spacer(1, 2 * mm),
                Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_subtitle", period=period_lbl, date=datetime.now().strftime('%Y-%m-%d %H:%M'))), s_sub),
                Spacer(1, 5 * mm),
            ]

            kpi_tbl = Table(
                [
                    [Paragraph(pdf_fmt(net_dir), s_h),
                     Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_kpi_to", amount=format_money(self._total_to_jijel))), s_cell),
                     Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_kpi_from", amount=format_money(self._total_from_jijel))), s_cell)],
                ],
                colWidths=[70 * mm, 56 * mm, 56 * mm],
            )
            kpi_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]))
            story.append(kpi_tbl)
            story.append(Spacer(1, 6 * mm))

            # Section 1: From Jijel
            story.append(Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_sec1", count=len(self._from_jijel_rows))), s_h))
            story.append(Spacer(1, 2 * mm))
            rows1 = [[Paragraph(pdf_fmt(tr(f"inventory.jijel_balance.{hk}")), s_cell) for hk in ("pdf_col_amount", "pdf_col_details", "pdf_col_exit", "pdf_col_order", "pdf_col_date")]]
            for r in self._from_jijel_rows[:60]:
                rows1.append([
                    Paragraph(f"{format_money(float(r.get('Amount') or 0.0))} DA", s_cell),
                    Paragraph(pdf_fmt(str(r.get("Notes") or "—")[:90]), s_cell),
                    Paragraph(str(r.get("Supplier_BL_Ref") or "—"), s_cell),
                    Paragraph(str(r.get("Supplier_Invoice_Ref") or "—"), s_cell),
                    Paragraph(str(r.get("Reception_Date") or "")[:10], s_cell),
                ])
            t1 = Table(rows1, colWidths=[28 * mm, 82 * mm, 26 * mm, 24 * mm, 22 * mm], repeatRows=1)
            t1.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(t1)
            story.append(Spacer(1, 6 * mm))

            # Section 2: To Jijel
            story.append(Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_sec2", count=len(self._to_jijel_rows))), s_h))
            story.append(Spacer(1, 2 * mm))
            rows2 = [[Paragraph(pdf_fmt(tr(f"inventory.jijel_balance.{hk}")), s_cell) for hk in ("pdf_col_amount", "pdf_col_status", "pdf_col_type", "pdf_col_bon", "pdf_col_date")]]
            for r in self._to_jijel_rows[:60]:
                rows2.append([
                    Paragraph(f"{format_money(float(r.get('Amount') or 0.0))} DA", s_cell),
                    Paragraph(str(r.get("Status") or "—"), s_cell),
                    Paragraph(str(r.get("Bond_Type") or "—"), s_cell),
                    Paragraph(str(r.get("Order_Number") or "—"), s_cell),
                    Paragraph(str(r.get("Order_Date") or "")[:10], s_cell),
                ])
            t2 = Table(rows2, colWidths=[34 * mm, 46 * mm, 32 * mm, 38 * mm, 32 * mm], repeatRows=1)
            t2.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(t2)
            story.append(Spacer(1, 10 * mm))

            sig = Table(
                [[Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_sig_jijel")), s_cell), Paragraph(pdf_fmt(tr("inventory.jijel_balance.pdf_sig_tahir")), s_cell)]],
                colWidths=[91 * mm, 91 * mm],
            )
            sig.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, -1), 8)]))
            story.append(sig)

            doc.build(story)
            os.startfile(out_path)
        except Exception as err:
            QMessageBox.warning(self, tr("inventory.jijel_balance.msg_pdf_error_title"), tr("inventory.jijel_balance.msg_pdf_error", error=err))
