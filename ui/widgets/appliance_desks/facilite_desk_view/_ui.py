# -*- coding: utf-8 -*-

"""UI construction, KPIs, and table rendering mixin for FaciliteDeskWidget."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from i18n import is_rtl, tr
from ui.async_loader import run_async, set_loading
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.flow_layout import FlowLayout
from ui.theme_tokens import (
    BRAND_TEAL_ALT,
    BRAND_TEAL_TINT,
    CLEAN_TABLE_QSS,
    FILTER_CHIP_QSS,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
)

class _FaciliteDeskUiMixin:
    """UI layout, KPIs, filtering, dossier table, and installment schedule rendering."""

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        root.setSpacing(10)

        # KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_remaining = self._make_kpi(tr("desks.facilite.kpi_remaining"), "0 DA", BRAND_TEAL_ALT, BRAND_TEAL_TINT, "#99F6E4")
        self.kpi_overdue = self._make_kpi(tr("desks.facilite.kpi_overdue"), "0 DA", "#DC2626", "#FEF2F2", "#FCA5A5")
        self.kpi_active = self._make_kpi(tr("desks.facilite.kpi_active"), "0", "#1D4ED8", "#EFF6FF", "#BFDBFE")
        self.kpi_paid = self._make_kpi(tr("desks.facilite.kpi_paid"), "0", "#059669", "#ECFDF5", "#6EE7B7")
        for c in (self.kpi_remaining, self.kpi_overdue, self.kpi_active, self.kpi_paid):
            kpi_row.addWidget(c, 1)
        root.addLayout(kpi_row)

        # Toolbar
        tb = QHBoxLayout()
        tb.setSpacing(8)
        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(34)
        self.txt_search.setClearButtonEnabled(True)
        self.txt_search.setStyleSheet(INPUT_QSS)
        self.txt_search.setPlaceholderText(tr("desks.facilite.search_placeholder"))
        self.txt_search.textChanged.connect(self._render_dossiers)
        tb.addWidget(self.txt_search, 1)

        self._fgroup = QButtonGroup(self)
        self._fgroup.setExclusive(True)
        self._filter_buttons = {}
        for code, key in (
            ("ALL", "desks.facilite.filter_all"),
            ("OVERDUE", "desks.facilite.filter_overdue"),
            ("ACTIVE", "desks.facilite.filter_active"),
            ("PAID_OFF", "desks.facilite.filter_paid"),
        ):
            b = QPushButton(tr(key))
            b.setCheckable(True)
            b.setChecked(code == "ALL")
            b.setFixedHeight(34)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(FILTER_CHIP_QSS)
            b.clicked.connect(lambda _=False, c=code: self._set_filter(c))
            self._fgroup.addButton(b)
            self._filter_buttons[code] = b
            tb.addWidget(b)

        self.btn_reconcile = QPushButton(tr("desks.facilite.btn_reconcile"))
        self.btn_reconcile.setIcon(get_duotone_icon("receipt_in", 15))
        self.btn_reconcile.setIconSize(QSize(15, 15))
        self.btn_reconcile.setFixedHeight(34)
        self.btn_reconcile.setCursor(Qt.PointingHandCursor)
        self.btn_reconcile.setToolTip(tr("desks.facilite.btn_reconcile_tip"))
        self.btn_reconcile.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_reconcile.clicked.connect(self._import_ccp_reconciliation_csv)
        tb.addWidget(self.btn_reconcile)

        self.btn_csv = QPushButton(tr("desks.facilite.btn_csv"))
        self.btn_csv.setIcon(get_duotone_icon("export", 15))
        self.btn_csv.setIconSize(QSize(15, 15))
        self.btn_csv.setFixedHeight(34)
        self.btn_csv.setCursor(Qt.PointingHandCursor)
        self.btn_csv.setToolTip(tr("desks.facilite.btn_csv_tip"))
        self.btn_csv.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_csv.clicked.connect(self._export_ccp_batch_csv)
        tb.addWidget(self.btn_csv)

        self.btn_new = QPushButton(tr("desks.facilite.btn_new"))
        self.btn_new.setFixedHeight(34)
        self.btn_new.setCursor(Qt.PointingHandCursor)
        self.btn_new.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_new.clicked.connect(self._open_new_dossier_dialog)
        tb.addWidget(self.btn_new)
        root.addLayout(tb)

        # Split view: Dossiers (top) + Selected Échéancier (bottom)
        splitter = QSplitter(Qt.Vertical)

        self.tbl_dossiers = QTableWidget(0, 9)
        self.tbl_dossiers.setHorizontalHeaderLabels([
            tr("desks.facilite.hdr_dossier"),
            tr("desks.facilite.hdr_client_phone"),
            tr("desks.facilite.hdr_ccp"),
            tr("desks.facilite.hdr_product"),
            tr("desks.facilite.hdr_total"),
            tr("desks.facilite.hdr_remaining"),
            tr("desks.facilite.hdr_overdue"),
            tr("desks.facilite.hdr_next_due"),
            tr("desks.facilite.hdr_status"),
        ])
        self.tbl_dossiers.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl_dossiers.verticalHeader().setVisible(False)
        self.tbl_dossiers.verticalHeader().setDefaultSectionSize(42)
        self.tbl_dossiers.horizontalHeader().setFixedHeight(36)
        self.tbl_dossiers.setAlternatingRowColors(True)
        self.tbl_dossiers.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl_dossiers.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl_dossiers.setSelectionMode(QAbstractItemView.SingleSelection)
        hd = self.tbl_dossiers.horizontalHeader()
        hd.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(1, QHeaderView.Stretch)
        hd.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(3, QHeaderView.Stretch)
        for col in (4, 5, 6, 7, 8):
            hd.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.tbl_dossiers.itemSelectionChanged.connect(self._on_dossier_selected)
        splitter.addWidget(self.tbl_dossiers)

        # Bottom detail frame: Échéancier
        det = QFrame()
        det.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #D8E1EC; border-radius:10px; }"
            "QLabel { border:none; background:transparent; }"
        )
        dl = QVBoxLayout(det)
        dl.setContentsMargins(12, 8, 12, 8)
        dl.setSpacing(6)

        self.lbl_det_title = QLabel(tr("desks.facilite.det_placeholder"))
        self.lbl_det_title.setStyleSheet(f"font-size:13px; font-weight:800; color:{BRAND_TEAL_ALT};")
        dl.addWidget(self.lbl_det_title)

        dh = FlowLayout(margin=0, h_spacing=6, v_spacing=5)

        self.btn_wa_remind = QPushButton(tr("desks.facilite.btn_wa_remind"))
        self.btn_wa_remind.setFixedHeight(32)
        self.btn_wa_remind.setEnabled(False)
        self.btn_wa_remind.setCursor(Qt.PointingHandCursor)
        self.btn_wa_remind.setStyleSheet(
            "QPushButton { background:#DCFCE7; color:#166534; border:1px solid #86EFAC; "
            "border-radius:7px; padding:0 12px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#64748B; border-color:#CBD5E1; }"
        )
        self.btn_wa_remind.clicked.connect(self._send_whatsapp_reminder)
        dh.addWidget(self.btn_wa_remind)

        self.btn_auth_pdf = QPushButton(tr("desks.facilite.btn_auth_pdf"))
        self.btn_auth_pdf.setFixedHeight(32)
        self.btn_auth_pdf.setEnabled(False)
        self.btn_auth_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_auth_pdf.setToolTip(tr("desks.facilite.btn_auth_pdf_tip"))
        self.btn_auth_pdf.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_auth_pdf.clicked.connect(self._export_autorisation_pdf)
        dh.addWidget(self.btn_auth_pdf)

        self.btn_swap_serial = QPushButton(tr("desks.facilite.btn_swap_serial"))
        self.btn_swap_serial.setIcon(get_duotone_icon("transfer_arrows", 14))
        self.btn_swap_serial.setIconSize(QSize(14, 14))
        self.btn_swap_serial.setFixedHeight(32)
        self.btn_swap_serial.setEnabled(False)
        self.btn_swap_serial.setCursor(Qt.PointingHandCursor)
        self.btn_swap_serial.setToolTip(tr("desks.facilite.btn_swap_serial_tip"))
        self.btn_swap_serial.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_swap_serial.clicked.connect(self._open_swap_serial_dialog)
        dh.addWidget(self.btn_swap_serial)

        self.btn_cancel_dossier = QPushButton(tr("desks.facilite.btn_cancel_dossier"))
        self.btn_cancel_dossier.setFixedHeight(32)
        self.btn_cancel_dossier.setEnabled(False)
        self.btn_cancel_dossier.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_dossier.setToolTip(tr("desks.facilite.btn_cancel_dossier_tip"))
        self.btn_cancel_dossier.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#475569; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 10px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#64748B; border-color:#CBD5E1; }"
        )
        self.btn_cancel_dossier.clicked.connect(self._open_cancel_dossier_dialog)
        dh.addWidget(self.btn_cancel_dossier)

        self.btn_early_settle = QPushButton(tr("desks.facilite.btn_early_settle"))
        self.btn_early_settle.setFixedHeight(32)
        self.btn_early_settle.setEnabled(False)
        self.btn_early_settle.setCursor(Qt.PointingHandCursor)
        self.btn_early_settle.setToolTip(tr("desks.facilite.btn_early_settle_tip"))
        self.btn_early_settle.setStyleSheet(
            "QPushButton { background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
            "border-radius:7px; padding:0 10px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
        )
        self.btn_early_settle.clicked.connect(self._open_early_settlement_dialog)
        dh.addWidget(self.btn_early_settle)

        self.btn_notice_pdf = QPushButton(tr("desks.facilite.btn_notice_pdf"))
        self.btn_notice_pdf.setIcon(get_duotone_icon("alert_warning", 14))
        self.btn_notice_pdf.setIconSize(QSize(14, 14))
        self.btn_notice_pdf.setFixedHeight(32)
        self.btn_notice_pdf.setEnabled(False)
        self.btn_notice_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_notice_pdf.setToolTip(tr("desks.facilite.btn_notice_pdf_tip"))
        self.btn_notice_pdf.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#991B1B; border:1px solid #FCA5A5; "
            "border-radius:7px; padding:0 10px; font-weight:800; font-size:11.5px; }"
            "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
        )
        self.btn_notice_pdf.clicked.connect(self._export_mise_en_demeure_pdf)
        dh.addWidget(self.btn_notice_pdf)

        self.btn_pdf = QPushButton(tr("desks.facilite.btn_pdf"))
        self.btn_pdf.setFixedHeight(32)
        self.btn_pdf.setEnabled(False)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_pdf.clicked.connect(self._export_contract_pdf)
        dh.addWidget(self.btn_pdf)
        self._sync_detail_action_tooltips()
        dl.addLayout(dh)

        self.tbl_inst = QTableWidget(0, 7)
        self.tbl_inst.setHorizontalHeaderLabels([
            tr("desks.facilite.inst_hdr_no"),
            tr("desks.facilite.inst_hdr_due"),
            tr("desks.facilite.inst_hdr_amount"),
            tr("desks.facilite.inst_hdr_paid"),
            tr("desks.facilite.inst_hdr_status"),
            tr("desks.facilite.inst_hdr_ref"),
            tr("desks.facilite.inst_hdr_action"),
        ])
        self.tbl_inst.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl_inst.verticalHeader().setVisible(False)
        self.tbl_inst.verticalHeader().setDefaultSectionSize(42)
        self.tbl_inst.horizontalHeader().setFixedHeight(34)
        self.tbl_inst.setAlternatingRowColors(True)
        self.tbl_inst.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hi = self.tbl_inst.horizontalHeader()
        for col in (0, 1, 2, 3, 4):
            hi.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        hi.setSectionResizeMode(5, QHeaderView.Stretch)
        hi.setSectionResizeMode(6, QHeaderView.Fixed)
        self.tbl_inst.setColumnWidth(6, 150)
        dl.addWidget(self.tbl_inst, 1)

        splitter.addWidget(det)
        splitter.setSizes([320, 260])
        root.addWidget(splitter, 1)

    def _sync_detail_action_tooltips(self) -> None:
        """Ensure detail action buttons always carry clear explanatory tooltips when enabled or disabled."""
        rtl = is_rtl()
        if hasattr(self, "btn_wa_remind"):
            if self.btn_wa_remind.isEnabled():
                self.btn_wa_remind.setToolTip(
                    "إرسال تذكير WhatsApp للزبون بالقسط القادم أو المتأخر"
                    if rtl
                    else "Envoyer un rappel WhatsApp au client pour l'échéance à venir ou en retard"
                )
            elif self._selected_dossier is None:
                self.btn_wa_remind.setToolTip(
                    "اختر ملف تقسيط نشط أولاً لإرسال تذكير WhatsApp للزبون"
                    if rtl
                    else "Sélectionnez d'abord un dossier actif pour envoyer un rappel WhatsApp"
                )
            else:
                self.btn_wa_remind.setToolTip(
                    "تذكير WhatsApp متاح فقط لملفات التقسيط النشطة"
                    if rtl
                    else "Le rappel WhatsApp est disponible uniquement pour les dossiers actifs"
                )
        if hasattr(self, "btn_pdf"):
            if self.btn_pdf.isEnabled():
                self.btn_pdf.setToolTip(
                    "طباعة وتصدير عقد البيع بالتقسيط وجدول الأقساط PDF"
                    if rtl
                    else "Imprimer et exporter le contrat de facilité et l'échéancier PDF"
                )
            else:
                self.btn_pdf.setToolTip(
                    "اختر ملف تقسيط أولاً لطباعة العقد وجدول الأقساط PDF"
                    if rtl
                    else "Sélectionnez d'abord un dossier facilité pour imprimer le contrat PDF"
                )

    def _make_kpi(self, title: str, val: str, fg: str, bg: str, br: str) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            f"QFrame {{ background:{bg}; border:1.5px solid {br}; border-radius:10px; }}"
            "QLabel { border:none; background:transparent; }"
        )
        v = QVBoxLayout(f)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(2)
        lt = QLabel(title); lt.setObjectName("t"); lt.setStyleSheet(f"font-size:11.5px; font-weight:700; color:{fg};")
        lv = QLabel(val); lv.setObjectName("v"); lv.setStyleSheet(f"font-size:18px; font-weight:900; color:{fg};")
        v.addWidget(lt); v.addWidget(lv)
        return f

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        )
        for card, key in (
            (self.kpi_remaining, "desks.facilite.kpi_remaining"),
            (self.kpi_overdue, "desks.facilite.kpi_overdue"),
            (self.kpi_active, "desks.facilite.kpi_active"),
            (self.kpi_paid, "desks.facilite.kpi_paid"),
        ):
            lbl = card.findChild(QLabel, "t")
            if lbl is not None:
                lbl.setText(tr(key))

        self.txt_search.setPlaceholderText(tr("desks.facilite.search_placeholder"))
        for code, key in (
            ("ALL", "desks.facilite.filter_all"),
            ("OVERDUE", "desks.facilite.filter_overdue"),
            ("ACTIVE", "desks.facilite.filter_active"),
            ("PAID_OFF", "desks.facilite.filter_paid"),
        ):
            btn = self._filter_buttons.get(code)
            if btn is not None:
                btn.setText(tr(key))

        self.btn_reconcile.setText(tr("desks.facilite.btn_reconcile"))
        self.btn_reconcile.setToolTip(tr("desks.facilite.btn_reconcile_tip"))
        self.btn_csv.setText(tr("desks.facilite.btn_csv"))
        self.btn_csv.setToolTip(tr("desks.facilite.btn_csv_tip"))
        self.btn_new.setText(tr("desks.facilite.btn_new"))

        self.tbl_dossiers.setHorizontalHeaderLabels([
            tr("desks.facilite.hdr_dossier"),
            tr("desks.facilite.hdr_client_phone"),
            tr("desks.facilite.hdr_ccp"),
            tr("desks.facilite.hdr_product"),
            tr("desks.facilite.hdr_total"),
            tr("desks.facilite.hdr_remaining"),
            tr("desks.facilite.hdr_overdue"),
            tr("desks.facilite.hdr_next_due"),
            tr("desks.facilite.hdr_status"),
        ])

        self.btn_wa_remind.setText(tr("desks.facilite.btn_wa_remind"))
        self.btn_auth_pdf.setText(tr("desks.facilite.btn_auth_pdf"))
        self.btn_auth_pdf.setToolTip(tr("desks.facilite.btn_auth_pdf_tip"))
        self.btn_swap_serial.setText(tr("desks.facilite.btn_swap_serial"))
        self.btn_swap_serial.setToolTip(tr("desks.facilite.btn_swap_serial_tip"))
        self.btn_cancel_dossier.setText(tr("desks.facilite.btn_cancel_dossier"))
        self.btn_cancel_dossier.setToolTip(tr("desks.facilite.btn_cancel_dossier_tip"))
        self.btn_early_settle.setText(tr("desks.facilite.btn_early_settle"))
        self.btn_early_settle.setToolTip(tr("desks.facilite.btn_early_settle_tip"))
        self.btn_notice_pdf.setText(tr("desks.facilite.btn_notice_pdf"))
        self.btn_notice_pdf.setToolTip(tr("desks.facilite.btn_notice_pdf_tip"))
        self.btn_pdf.setText(tr("desks.facilite.btn_pdf"))
        self._sync_detail_action_tooltips()

        self.tbl_inst.setHorizontalHeaderLabels([
            tr("desks.facilite.inst_hdr_no"),
            tr("desks.facilite.inst_hdr_due"),
            tr("desks.facilite.inst_hdr_amount"),
            tr("desks.facilite.inst_hdr_paid"),
            tr("desks.facilite.inst_hdr_status"),
            tr("desks.facilite.inst_hdr_ref"),
            tr("desks.facilite.inst_hdr_action"),
        ])

        prev_id = self._selected_dossier.get("Dossier_ID") if isinstance(self._selected_dossier, dict) else None
        if self._dossiers:
            self._render_dossiers(preserve_dossier_id=prev_id)
        else:
            self.lbl_det_title.setText(tr("desks.facilite.det_placeholder"))

    def _set_filter(self, code: str) -> None:
        self._status_filter = code
        self._render_dossiers()

    def refresh_data(self) -> None:
        def _fetch():
            try:
                mgr = self.manager
                return mgr.get_dossiers() or []
            except Exception:
                return []

        def _on_success(dossiers) -> None:
            self._dossiers = list(dossiers or [])
            tot_rem = sum(float(d.get("Reste_Total") or 0.0) for d in self._dossiers if d.get("Status") != "CANCELLED")
            tot_ov = sum(float(d.get("Overdue_Amount") or 0.0) for d in self._dossiers if d.get("Status") != "CANCELLED")
            cnt_act = sum(1 for d in self._dossiers if str(d.get("Status") or "") == "ACTIVE")
            cnt_paid = sum(1 for d in self._dossiers if str(d.get("Status") or "") == "PAID_OFF")
            self.kpi_remaining.findChild(QLabel, "v").setText(f"\u2066{format_money(tot_rem)} DA\u2069")
            self.kpi_overdue.findChild(QLabel, "v").setText(f"\u2066{format_money(tot_ov)} DA\u2069")
            self.kpi_active.findChild(QLabel, "v").setText(str(cnt_act))
            self.kpi_paid.findChild(QLabel, "v").setText(str(cnt_paid))
            self._render_dossiers()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "facilite_dossiers",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _render_dossiers(self, _text: object = None, preserve_dossier_id: object = None) -> None:
        q = self.txt_search.text().strip().lower()
        shown = []
        for d in self._dossiers:
            ov = int(d.get("Overdue_Count") or 0)
            st = str(d.get("Status") or "")
            if self._status_filter == "OVERDUE" and ov <= 0:
                continue
            if self._status_filter == "ACTIVE" and st != "ACTIVE":
                continue
            if self._status_filter == "PAID_OFF" and st != "PAID_OFF":
                continue
            if q:
                blob = f"{d.get('Dossier_Number','')} {d.get('Client_Name','')} {d.get('Client_Phone','')} {d.get('CCP_Account','')} {d.get('Product_Name','')}".lower()
                if q not in blob:
                    continue
            shown.append(d)

        self.tbl_dossiers.setRowCount(0)
        target_row = 0
        for ri, d in enumerate(shown):
            if preserve_dossier_id is not None and d.get("Dossier_ID") == preserve_dossier_id:
                target_row = ri
            self.tbl_dossiers.insertRow(ri)
            it0 = QTableWidgetItem(str(d.get("Dossier_Number") or ""))
            it0.setData(Qt.UserRole, d)
            it0.setTextAlignment(Qt.AlignCenter)
            it0.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_dossiers.setItem(ri, 0, it0)

            ph = str(d.get("Client_Phone") or "")
            cli = str(d.get("Client_Name") or "")
            self.tbl_dossiers.setItem(ri, 1, QTableWidgetItem(f"{cli} ({ph})" if ph else cli))

            ccp = str(d.get("CCP_Account") or "—")
            key = str(d.get("CCP_Key") or "")
            it_ccp = QTableWidgetItem(f"{ccp}/{key}" if key else ccp)
            it_ccp.setTextAlignment(Qt.AlignCenter)
            self.tbl_dossiers.setItem(ri, 2, it_ccp)

            self.tbl_dossiers.setItem(ri, 3, QTableWidgetItem(str(d.get("Product_Name") or "")))

            it_tot = QTableWidgetItem(f"\u2066{format_money(float(d.get('Total_Facilite_TTC') or 0))} DA\u2069")
            it_tot.setTextAlignment(Qt.AlignCenter)
            self.tbl_dossiers.setItem(ri, 4, it_tot)

            it_rem = QTableWidgetItem(f"\u2066{format_money(float(d.get('Reste_Total') or 0))} DA\u2069")
            it_rem.setTextAlignment(Qt.AlignCenter)
            it_rem.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_dossiers.setItem(ri, 5, it_rem)

            ov_cnt = int(d.get("Overdue_Count") or 0)
            ov_amt = float(d.get("Overdue_Amount") or 0.0)
            it_ov = QTableWidgetItem(
                f"{ov_cnt} (\u2066{format_money(ov_amt)} DA\u2069)" if ov_cnt > 0 else "—"
            )
            if ov_cnt > 0:
                it_ov.setIcon(get_duotone_icon("alert_warning", 14))
            it_ov.setTextAlignment(Qt.AlignCenter)
            it_ov.setForeground(QColor("#DC2626" if ov_cnt > 0 else "#94A3B8"))
            self.tbl_dossiers.setItem(ri, 6, it_ov)

            nd = str(d.get("Next_Due_Date") or "—")[:10]
            it_nd = QTableWidgetItem(nd)
            it_nd.setTextAlignment(Qt.AlignCenter)
            self.tbl_dossiers.setItem(ri, 7, it_nd)

            st = str(d.get("Status") or "ACTIVE")
            if st == "PAID_OFF":
                st_lbl, st_col = tr("desks.facilite.status_paid_off"), "#059669"
            elif st == "CANCELLED":
                st_lbl, st_col = tr("desks.facilite.status_cancelled"), "#64748B"
            elif ov_cnt > 0:
                st_lbl, st_col = tr("desks.facilite.status_overdue"), "#DC2626"
            else:
                st_lbl, st_col = tr("desks.facilite.status_active"), "#1D4ED8"
            it_st = QTableWidgetItem(st_lbl)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor(st_col))
            it_st.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_dossiers.setItem(ri, 8, it_st)

        if shown:
            self.tbl_dossiers.selectRow(target_row)
        else:
            self._selected_dossier = None
            self._selected_installments = []
            self.tbl_inst.setRowCount(0)
            self.lbl_det_title.setText(tr("desks.facilite.det_empty"))
            self.btn_pdf.setEnabled(False)
            self.btn_auth_pdf.setEnabled(False)
            self.btn_notice_pdf.setEnabled(False)
            self.btn_swap_serial.setEnabled(False)
            self.btn_cancel_dossier.setEnabled(False)
            self.btn_early_settle.setEnabled(False)
            self.btn_wa_remind.setEnabled(False)
            self._sync_detail_action_tooltips()

    def _on_dossier_selected(self) -> None:
        rows = self.tbl_dossiers.selectionModel().selectedRows()
        if not rows:
            return
        d = self.tbl_dossiers.item(rows[0].row(), 0).data(Qt.UserRole)
        if not isinstance(d, dict):
            return
        self._selected_dossier = d
        oid = int(d["Dossier_ID"])
        d_status = str(d.get("Status") or "ACTIVE").upper()
        is_active = d_status == "ACTIVE"

        self.lbl_det_title.setText(
            tr(
                "desks.facilite.det_title",
                dossier=d["Dossier_Number"],
                client=d["Client_Name"],
                product=d["Product_Name"],
            )
        )
        self.btn_pdf.setEnabled(True)
        self.btn_auth_pdf.setEnabled(True)
        self.btn_swap_serial.setEnabled(is_active)
        self.btn_cancel_dossier.setEnabled(is_active)
        self.btn_wa_remind.setEnabled(is_active)
        self._sync_detail_action_tooltips()

        mgr = self.manager

        def _fetch_inst():
            try:
                return mgr.get_installments(oid) or []
            except Exception:
                return []

        def _apply_inst(installments) -> None:
            cur = getattr(self, "_selected_dossier", None)
            if not isinstance(cur, dict) or int(cur.get("Dossier_ID") or 0) != oid:
                return
            self._selected_installments = list(installments or [])
            has_overdue = any(
                str(i.get("Effective_Status") or "").upper() == "OVERDUE"
                for i in self._selected_installments
            )
            has_unpaid = is_active and any(
                str(i.get("Status") or "").upper() not in ("PAID", "CANCELLED")
                for i in self._selected_installments
            )
            self.btn_notice_pdf.setEnabled(has_overdue and is_active)
            self.btn_early_settle.setEnabled(has_unpaid)
            self._sync_detail_action_tooltips()
            self._render_installments()

        run_async(
            self,
            "facilite_installments",
            _fetch_inst,
            _apply_inst,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def _render_installments(self) -> None:
        self.tbl_inst.setRowCount(0)
        for ri, inst in enumerate(self._selected_installments):
            self.tbl_inst.insertRow(ri)
            it0 = QTableWidgetItem(f"#{inst['Installment_No']}")
            it0.setTextAlignment(Qt.AlignCenter)
            it0.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl_inst.setItem(ri, 0, it0)

            it_due = QTableWidgetItem(str(inst.get("Due_Date") or "")[:10])
            it_due.setTextAlignment(Qt.AlignCenter)
            self.tbl_inst.setItem(ri, 1, it_due)

            due = float(inst.get("Amount_Due") or 0.0)
            paid = float(inst.get("Amount_Paid") or 0.0)
            rem = max(0.0, due - paid)
            it_amt = QTableWidgetItem(f"\u2066{format_money(due)} DA\u2069")
            it_amt.setTextAlignment(Qt.AlignCenter)
            self.tbl_inst.setItem(ri, 2, it_amt)

            it_pd = QTableWidgetItem(f"\u2066{format_money(paid)} DA\u2069")
            it_pd.setTextAlignment(Qt.AlignCenter)
            it_pd.setForeground(QColor("#059669" if paid > 0 else "#64748B"))
            self.tbl_inst.setItem(ri, 3, it_pd)

            eff = str(inst.get("Effective_Status") or inst.get("Status") or "PENDING")
            days_late = int(inst.get("Days_Late") or 0)
            if eff == "PAID":
                lbl, col = tr("desks.facilite.inst_status_paid"), "#059669"
            elif eff == "OVERDUE":
                lbl, col = tr("desks.facilite.inst_status_overdue", days=days_late), "#DC2626"
            elif eff == "PARTIAL":
                lbl, col = tr("desks.facilite.inst_status_partial", rem=format_money(rem)), "#B45309"
            else:
                lbl, col = tr("desks.facilite.inst_status_pending"), "#475569"
            it_st = QTableWidgetItem(lbl)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor(col))
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            self.tbl_inst.setItem(ri, 4, it_st)

            self.tbl_inst.setItem(ri, 5, QTableWidgetItem(str(inst.get("CCP_Ref") or "—")))

            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(6, 4, 6, 4)
            wl.setAlignment(Qt.AlignCenter)
            btn_pay = QPushButton(tr("desks.facilite.btn_paid") if eff == "PAID" else tr("desks.facilite.btn_collect"))
            btn_pay.setFixedHeight(30)
            btn_pay.setEnabled(eff != "PAID")
            if eff == "PAID":
                btn_pay.setToolTip(tr("desks.facilite.inst_status_paid"))
            btn_pay.setCursor(Qt.PointingHandCursor)
            btn_pay.setStyleSheet(PRIMARY_CTA_QSS if eff != "PAID" else SLATE_OUTLINE_QSS)
            if eff != "PAID":
                btn_pay.clicked.connect(lambda _=False, row=inst: self._collect_installment(row))
            wl.addWidget(btn_pay)
            self.tbl_inst.setCellWidget(ri, 6, wrap)
