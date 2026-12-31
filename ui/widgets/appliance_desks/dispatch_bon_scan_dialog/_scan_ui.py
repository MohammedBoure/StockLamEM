# -*- coding: utf-8 -*-

"""UI layout, i18n, and table rendering mixin for DispatchBonScanDialog."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QCompleter,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from i18n import is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon
from ui.widgets.appliance_desks._theme import (
    AMBER_OUTLINE_QSS,
    BORDER_SUBTLE,
    BRAND_TEAL,
    BRAND_TEAL_TINT,
    BUREAUX_TABLE_QSS,
    CARD_BG,
    INPUT_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    TEXT_PRIMARY,
)
from ._dialogs import OrderDeliveryInfoDialog

class _DispatchBonScanUiMixin:
    """UI construction, retranslation, and table rendering for DispatchBonScanDialog."""

    def _init_ui(self) -> None:
        self.setObjectName("DispatchBonScanDialog")
        self.setStyleSheet(
            f"QDialog#DispatchBonScanDialog {{ background-color: #F8FAFC; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # 1. Header Info Card
        hdr_card = QFrame()
        hdr_card.setObjectName("DispatchDialogHeader")
        hdr_card.setStyleSheet(
            f"QFrame#DispatchDialogHeader {{ background-color: {CARD_BG}; border: 1px solid {BORDER_SUBTLE}; border-radius: 10px; }}"
            "QFrame#DispatchDialogHeader QLabel { border: none; background: transparent; }"
        )
        hdr_lay = QVBoxLayout(hdr_card)
        hdr_lay.setContentsMargins(16, 12, 16, 12)
        hdr_lay.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        ord_num = self._ord_num
        self.lbl_bon = QLabel()
        self.lbl_bon.setStyleSheet(f"font-size: 17px; font-weight: 800; color: {TEXT_PRIMARY};")
        top_row.addWidget(self.lbl_bon)

        b_type = str(self.order_data.get("Bond_Type") or "BON_C").upper()
        type_map = {
            "BON_C": (tr("desks.dispatch_scan.type_BON_C"), "#0F766E", "#CCFBF1"),
            "BON_VERSEMENT": (tr("desks.dispatch_scan.type_BON_VERSEMENT"), "#0F766E", "#CCFBF1"),
            "BON_LIVRAISON": (tr("desks.dispatch_scan.type_BON_LIVRAISON"), "#B45309", "#FEF3C7"),
            "BON_CREDIT": (tr("desks.dispatch_scan.type_BON_CREDIT"), "#1D4ED8", "#DBEAFE"),
        }
        t_txt, t_fg, t_bg = type_map.get(b_type, (b_type, "#334155", "#E2E8F0"))
        self.lbl_type = QLabel(t_txt)
        self.lbl_type.setStyleSheet(
            f"font-size: 11.5px; font-weight: 700; color: {t_fg}; background-color: {t_bg}; "
            f"border-radius: 10px; padding: 3px 10px;"
        )
        top_row.addWidget(self.lbl_type)
        top_row.addStretch(1)

        self.lbl_progress = QLabel("")
        self.lbl_progress.setStyleSheet(
            f"font-size: 13px; font-weight: 800; color: {BRAND_TEAL}; background-color: {BRAND_TEAL_TINT}; "
            f"border-radius: 8px; padding: 5px 12px;"
        )
        top_row.addWidget(self.lbl_progress)
        hdr_lay.addLayout(top_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(18)
        self.lbl_client = QLabel()
        self.lbl_client.setStyleSheet("font-size: 12.5px; color: #334155;")
        meta_row.addWidget(self.lbl_client)

        addr = str(self.order_data.get("Delivery_Address") or "").strip()
        self.lbl_addr = QLabel()
        self.lbl_addr.setStyleSheet("font-size: 12.5px; color: #475569;")
        self.lbl_addr.setVisible(bool(addr))
        meta_row.addWidget(self.lbl_addr)

        meta_row.addStretch(1)
        self.btn_delivery_info = QPushButton()
        self.btn_delivery_info.setIcon(get_duotone_icon("truck_delivery", 14))
        self.btn_delivery_info.setIconSize(QSize(14, 14))
        self.btn_delivery_info.setFixedHeight(30)
        self.btn_delivery_info.setCursor(Qt.PointingHandCursor)
        self.btn_delivery_info.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_delivery_info.clicked.connect(
            lambda: OrderDeliveryInfoDialog(self.order_data, parent=self).exec()
        )
        meta_row.addWidget(self.btn_delivery_info)

        self.lbl_tot = QLabel()
        self.lbl_tot.setStyleSheet("font-size: 13px; color: #0F172A;")
        meta_row.addWidget(self.lbl_tot)
        hdr_lay.addLayout(meta_row)

        self.lbl_delivery_details = QLabel()
        self.lbl_delivery_details.setWordWrap(True)
        self.lbl_delivery_details.setStyleSheet(
            "font-size: 12px; font-weight: 700; color: #065F5B; background-color: #CCFBF1; "
            "border: 1px solid #99F6E4; border-radius: 6px; padding: 6px 10px;"
        )
        self.lbl_delivery_details.setVisible(False)
        hdr_lay.addWidget(self.lbl_delivery_details)

        self.done_banner = None
        if self.is_completed:
            self.done_banner = QLabel()
            self.done_banner.setStyleSheet(
                "font-size: 12.5px; font-weight: 700; color: #15803D; background-color: #DCFCE7; "
                "border-radius: 6px; padding: 6px 10px;"
            )
            hdr_lay.addWidget(self.done_banner)

        # 1b. Transporter / Chauffeur Assignment Row (available both before and after Bon Rouge / Sortie)
        tr_row = QHBoxLayout()
        tr_row.setSpacing(8)
        tr_icon = QLabel()
        tr_icon.setPixmap(get_duotone_icon("truck_delivery", 18).pixmap(18, 18))
        tr_row.addWidget(tr_icon)

        self.lbl_transporter = QLabel()
        self.lbl_transporter.setStyleSheet(f"font-size: 12.5px; font-weight: 700; color: {TEXT_PRIMARY};")
        tr_row.addWidget(self.lbl_transporter)

        self.cb_transporter = QComboBox()
        self.cb_transporter.setObjectName("DispatchTransporterCombo")
        self.cb_transporter.setEditable(True)
        self.cb_transporter.setInsertPolicy(QComboBox.NoInsert)
        self.cb_transporter.setFixedHeight(36)
        self.cb_transporter.setMinimumWidth(240)
        self.cb_transporter.setStyleSheet(INPUT_QSS)
        if self.cb_transporter.completer():
            self.cb_transporter.completer().setCompletionMode(QCompleter.PopupCompletion)
            self.cb_transporter.completer().setFilterMode(Qt.MatchContains)
        self.cb_transporter.currentIndexChanged.connect(self._on_transporter_selection_changed)
        tr_row.addWidget(self.cb_transporter, 1)

        self.btn_add_transporter = QPushButton("+")
        self.btn_add_transporter.setObjectName("BtnAddTransporter")
        self.btn_add_transporter.setFixedSize(36, 36)
        self.btn_add_transporter.setCursor(Qt.PointingHandCursor)
        self.btn_add_transporter.setStyleSheet(
            SLATE_OUTLINE_QSS
            + "QPushButton#BtnAddTransporter { font-size: 16px; font-weight: 800; padding: 0px; }"
        )
        self.btn_add_transporter.clicked.connect(self._open_add_transporter_dialog)
        tr_row.addWidget(self.btn_add_transporter)

        self.btn_assign_transporter = QPushButton()
        self.btn_assign_transporter.setObjectName("BtnAssignTransporter")
        self.btn_assign_transporter.setIcon(get_duotone_icon("check_white", 15))
        self.btn_assign_transporter.setIconSize(QSize(15, 15))
        self.btn_assign_transporter.setFixedHeight(36)
        self.btn_assign_transporter.setCursor(Qt.PointingHandCursor)
        self.btn_assign_transporter.setStyleSheet(PRIMARY_CTA_QSS + "QPushButton { padding: 0 14px; font-size: 12px; }")
        self.btn_assign_transporter.clicked.connect(self._save_transporter_assignment)
        self.btn_assign_transporter.setVisible(self.is_completed)
        tr_row.addWidget(self.btn_assign_transporter)

        self.lbl_transporter_badge = QLabel("")
        self.lbl_transporter_badge.setVisible(False)
        tr_row.addWidget(self.lbl_transporter_badge)

        hdr_lay.addLayout(tr_row)

        root.addWidget(hdr_card)

        # 2. Scanner Input Card (only for pending bons)
        if not self.is_completed:
            scan_card = QFrame()
            scan_card.setObjectName("DispatchDialogScanCard")
            scan_card.setStyleSheet(
                f"QFrame#DispatchDialogScanCard {{ background-color: {CARD_BG}; border: 1.5px solid {BRAND_TEAL}; border-radius: 10px; }}"
                "QFrame#DispatchDialogScanCard QLabel { border: none; background: transparent; }"
            )
            sc_lay = QVBoxLayout(scan_card)
            sc_lay.setContentsMargins(14, 10, 14, 10)
            sc_lay.setSpacing(6)

            row_in = QHBoxLayout()
            row_in.setSpacing(8)

            ic = QLabel()
            ic.setPixmap(get_duotone_icon("barcode_scan", 20).pixmap(20, 20))
            row_in.addWidget(ic)

            self.txt_scan = QLineEdit()
            self.txt_scan.setFixedHeight(40)
            self.txt_scan.setStyleSheet(INPUT_QSS + "QLineEdit { font-size: 13.5px; font-weight: 600; }")
            self.txt_scan.returnPressed.connect(self._on_scan_submit)
            self.txt_scan.textChanged.connect(self._on_scan_text_changed)

            self._auto_scan_timer = QTimer(self)
            self._auto_scan_timer.setSingleShot(True)
            self._auto_scan_timer.timeout.connect(self._on_scan_submit)

            scan_suggestions = sorted({
                str(c).strip()
                for st in self._line_states
                for c in st.get("valid_codes", set())
                if str(c).strip()
            })
            if scan_suggestions:
                scan_comp = QCompleter(scan_suggestions, self)
                scan_comp.setCaseSensitivity(Qt.CaseInsensitive)
                scan_comp.setFilterMode(Qt.MatchContains)
                scan_comp.setCompletionMode(QCompleter.PopupCompletion)
                scan_comp.activated.connect(self._on_scan_completer_activated)
                self.txt_scan.setCompleter(scan_comp)

            row_in.addWidget(self.txt_scan, 1)

            self.btn_reset_scans = QPushButton()
            self.btn_reset_scans.setIcon(get_duotone_icon("refresh", 15))
            self.btn_reset_scans.setIconSize(QSize(15, 15))
            self.btn_reset_scans.setFixedHeight(40)
            self.btn_reset_scans.setCursor(Qt.PointingHandCursor)
            self.btn_reset_scans.setStyleSheet(SLATE_OUTLINE_QSS)
            self.btn_reset_scans.clicked.connect(self._reset_scans)
            row_in.addWidget(self.btn_reset_scans)

            sc_lay.addLayout(row_in)

            self.lbl_scan_feedback = QLabel()
            self.lbl_scan_feedback.setStyleSheet("font-size: 12px; color: #475569; font-weight: 600;")
            sc_lay.addWidget(self.lbl_scan_feedback)
            root.addWidget(scan_card)

        # 3. Pre-selected Products Table
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            tr("desks.dispatch_scan.col_product"),
            tr("desks.dispatch_scan.col_brand_color"),
            tr("desks.dispatch_scan.col_ref_barcode"),
            tr("desks.dispatch_scan.col_qty_expected"),
            tr("desks.dispatch_scan.col_scanned"),
            tr("desks.dispatch_scan.col_last_code"),
            tr("desks.dispatch_scan.col_status"),
        ])
        self.table.setStyleSheet(
            BUREAUX_TABLE_QSS
            + "\nQTableWidget::item { padding: 5px 6px; font-size: 12px; }\n"
            + "QHeaderView::section { padding: 6px 5px; font-size: 11px; }\n"
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setFixedHeight(38)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)

        hdr = self.table.horizontalHeader()
        hdr.setMinimumSectionSize(55)
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for col_idx, col_w in (
            (1, 114),
            (2, 145),
            (3, 88),
            (4, 70),
            (5, 140),
            (6, 95),
        ):
            hdr.setSectionResizeMode(col_idx, QHeaderView.Interactive)
            self.table.setColumnWidth(col_idx, col_w)
        root.addWidget(self.table, 1)

        # 4. Footer Actions
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self.btn_close = QPushButton()
        self.btn_close.setIcon(get_duotone_icon("close_slate", 15))
        self.btn_close.setIconSize(QSize(15, 15))
        self.btn_close.setFixedHeight(40)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_close.clicked.connect(self.reject)
        footer.addWidget(self.btn_close)

        footer.addStretch(1)

        if self.is_completed:
            self.btn_reprint_sortie = QPushButton()
            self.btn_reprint_sortie.setIcon(get_duotone_icon("print_white", 16))
            self.btn_reprint_sortie.setIconSize(QSize(16, 16))
            self.btn_reprint_sortie.setFixedHeight(42)
            self.btn_reprint_sortie.setCursor(Qt.PointingHandCursor)
            self.btn_reprint_sortie.setStyleSheet(PRIMARY_CTA_QSS)
            self.btn_reprint_sortie.clicked.connect(lambda: self._export_completed_pdf("BON_SORTIE"))
            footer.addWidget(self.btn_reprint_sortie)
        else:
            self.btn_force_admin_exit = QPushButton()
            self.btn_force_admin_exit.setIcon(get_duotone_icon("shield_admin", 16))
            self.btn_force_admin_exit.setIconSize(QSize(16, 16))
            self.btn_force_admin_exit.setFixedHeight(42)
            self.btn_force_admin_exit.setCursor(Qt.PointingHandCursor)
            self.btn_force_admin_exit.setStyleSheet(AMBER_OUTLINE_QSS)
            self.btn_force_admin_exit.clicked.connect(self._force_admin_dispatch)
            footer.addWidget(self.btn_force_admin_exit)

            self.btn_confirm_sortie = QPushButton()
            self.btn_confirm_sortie.setIcon(get_duotone_icon("print_white", 16))
            self.btn_confirm_sortie.setIconSize(QSize(16, 16))
            self.btn_confirm_sortie.setFixedHeight(42)
            self.btn_confirm_sortie.setCursor(Qt.PointingHandCursor)
            self.btn_confirm_sortie.setStyleSheet(PRIMARY_CTA_QSS)
            self.btn_confirm_sortie.setEnabled(False)
            self.btn_confirm_sortie.clicked.connect(lambda: self._confirm_dispatch("BON_SORTIE"))
            footer.addWidget(self.btn_confirm_sortie)

        root.addLayout(footer)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        disp_ord = f"\u2066{self._ord_num}\u2069" if (is_rtl() and self._ord_num) else self._ord_num
        self.setWindowTitle(tr("desks.dispatch_scan.window_title", order_num=disp_ord))
        self.lbl_bon.setText(tr("desks.dispatch_scan.lbl_bon", order_num=disp_ord))

        b_type = str(self.order_data.get("Bond_Type") or "BON_C").upper()
        type_key = f"desks.dispatch_scan.type_{b_type}"
        self.lbl_type.setText(tr(type_key, default=b_type))

        client_name = str(self.order_data.get("Client_Name") or tr("desks.dispatch_scan.client_walkin"))
        phone = str(self.order_data.get("Client_Phone") or "").strip()
        phone_part = tr("desks.dispatch_scan.lbl_phone_part", phone=phone) if phone else ""
        self.lbl_client.setText(tr("desks.dispatch_scan.lbl_client", client=client_name) + phone_part)

        addr = str(self.order_data.get("Delivery_Address") or "").strip()
        if addr:
            self.lbl_addr.setText(tr("desks.dispatch_scan.lbl_addr", addr=addr))
        total_ttc = float(self.order_data.get("Total_Amount_TTC") or 0.0)
        self.lbl_tot.setText(tr("desks.dispatch_scan.lbl_total_ttc", amount=format_money(total_ttc)))
        if hasattr(self, "btn_delivery_info"):
            self.btn_delivery_info.setText(tr("desks.dispatch.btn_delivery_info"))
            self.btn_delivery_info.setToolTip(tr("desks.dispatch.btn_delivery_info_tip"))

        if hasattr(self, "lbl_delivery_details"):
            d_mode = str(self.order_data.get("Delivery_Mode") or "").upper()
            d_payer = str(self.order_data.get("Delivery_Cost_Payer") or "").upper()
            d_sched = str(self.order_data.get("Delivery_Schedule_Type") or "").upper()
            d_req = str(self.order_data.get("Delivery_Requested_At") or "")[:16]
            d_phone = str(self.order_data.get("Delivery_Phone") or "").strip()
            d_notes = str(self.order_data.get("Delivery_Notes") or "").strip()
            if d_mode == "WITH_DELIVERY":
                payer_lbl = tr("desks.order.delivery_payer_magasin") if d_payer == "MAGASIN" else tr("desks.order.delivery_payer_client")
                sched_lbl = (
                    tr("desks.order.delivery_on_call_short")
                    if d_sched == "ON_CALL"
                    else (
                        tr("desks.order.delivery_on_store_call_short")
                        if d_sched == "ON_STORE_CALL"
                        else (d_req or "")
                    )
                )
                d_parts = [tr("desks.order.btn_with_delivery"), payer_lbl]
                if sched_lbl:
                    d_parts.append(sched_lbl)
                if addr:
                    d_parts.append(addr)
                if d_phone:
                    d_parts.append(d_phone)
                if d_notes and d_notes not in " | ".join(d_parts):
                    d_parts.append(d_notes)
                self.lbl_delivery_details.setText(" • ".join(p for p in d_parts if p))
                self.lbl_delivery_details.setVisible(True)
            elif d_mode == "WITHOUT_DELIVERY" or d_notes or d_phone:
                d_parts = [tr("desks.order.btn_without_delivery") if d_mode == "WITHOUT_DELIVERY" else ""]
                if addr:
                    d_parts.append(addr)
                if d_phone:
                    d_parts.append(d_phone)
                if d_notes:
                    d_parts.append(d_notes)
                txt = " • ".join(p for p in d_parts if p)
                self.lbl_delivery_details.setText(txt)
                self.lbl_delivery_details.setVisible(bool(txt))
            else:
                self.lbl_delivery_details.setVisible(False)

        if self.done_banner is not None:
            exit_no = str(self.order_data.get("Exit_Bond_Number") or "—")
            disp_exit_no = f"\u2066{exit_no}\u2069" if (is_rtl() and exit_no != "—") else exit_no
            doc_t = tr(
                "desks.dispatch_scan.doc_bon_rouge"
                if self.order_data.get("Exit_Doc_Type") == "BON_ROUGE"
                else "desks.dispatch_scan.doc_bon_sortie"
            )
            ts = str(self.order_data.get("Exit_Timestamp") or "")[:16]
            ts_part = tr("desks.dispatch_scan.done_banner_ts", ts=ts) if ts else ""
            self.done_banner.setText(
                tr("desks.dispatch_scan.done_banner", doc_t=doc_t, exit_no=disp_exit_no, ts_part=ts_part)
            )

        if not self.is_completed:
            self.txt_scan.setPlaceholderText(tr("desks.dispatch_scan.scan_placeholder"))
            self.btn_reset_scans.setText(tr("desks.dispatch_scan.btn_reset"))
            self.btn_reset_scans.setToolTip(tr("desks.dispatch_scan.btn_reset_tip"))
            self.lbl_scan_feedback.setText(tr("desks.dispatch_scan.feedback_init"))

        self.table.setHorizontalHeaderLabels([
            tr("desks.dispatch_scan.col_product"),
            tr("desks.dispatch_scan.col_brand_color"),
            tr("desks.dispatch_scan.col_ref_barcode"),
            tr("desks.dispatch_scan.col_qty_expected"),
            tr("desks.dispatch_scan.col_scanned"),
            tr("desks.dispatch_scan.col_last_code"),
            tr("desks.dispatch_scan.col_status"),
        ])
        self.btn_close.setText(tr("desks.dispatch_scan.btn_close"))
        self.lbl_transporter.setText(tr("desks.dispatch_scan.lbl_transporter"))
        self.btn_add_transporter.setToolTip(tr("desks.dispatch_scan.tip_add_transporter"))
        self.btn_assign_transporter.setText(tr("desks.dispatch_scan.btn_assign_transporter"))
        self.btn_assign_transporter.setToolTip(tr("desks.dispatch_scan.tip_assign_transporter"))
        if self.cb_transporter.count() > 0 and self.cb_transporter.itemData(0) is None:
            self.cb_transporter.setItemText(0, tr("desks.dispatch_scan.transporter_none"))
        self._refresh_transporter_badge()
        if self.is_completed:
            self.btn_reprint_sortie.setText(tr("desks.dispatch_scan.btn_reprint_sortie"))
        else:
            self.btn_force_admin_exit.setText(tr("desks.dispatch_scan.btn_force_admin_exit"))
            self.btn_confirm_sortie.setText(tr("desks.dispatch_scan.btn_confirm_sortie"))
        self._refresh_table()

    def _refresh_table(self) -> None:
        self.table.setRowCount(0)
        total_req = 0
        total_done = 0

        for st in self._line_states:
            row = self.table.rowCount()
            self.table.insertRow(row)

            req = st["qty_required"]
            f_src = str(st.get("fulfillment_source") or "TAHER").strip().upper()
            is_external = f_src != "TAHER"
            done = req if is_external else len(st["scanned_codes"])
            total_req += req
            total_done += done
            complete = done >= req

            it_prod = QTableWidgetItem(st["product_name"])
            it_prod.setFont(QFont("Segoe UI", 10, QFont.Bold))
            it_prod.setToolTip(st["product_name"])
            self.table.setItem(row, 0, it_prod)

            meta = " • ".join(p for p in (st["brand"], st["color"]) if p) or "—"
            it_meta = QTableWidgetItem(meta)
            it_meta.setTextAlignment(Qt.AlignCenter)
            it_meta.setToolTip(meta)
            self.table.setItem(row, 1, it_meta)

            it_code = QTableWidgetItem(st["code_display"])
            it_code.setTextAlignment(Qt.AlignCenter)
            it_code.setFont(QFont("Consolas", 9))
            it_code.setToolTip(st["code_display"])
            self.table.setItem(row, 2, it_code)

            it_req = QTableWidgetItem(str(req))
            it_req.setTextAlignment(Qt.AlignCenter)
            it_req.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.table.setItem(row, 3, it_req)

            it_done = QTableWidgetItem(f"{done} / {req}")
            it_done.setTextAlignment(Qt.AlignCenter)
            it_done.setFont(QFont("Segoe UI", 10, QFont.Bold))
            it_done.setForeground(QColor("#15803D" if complete else "#B45309"))
            self.table.setItem(row, 4, it_done)

            last_code = st["scanned_codes"][-1] if st["scanned_codes"] else "—"
            it_last = QTableWidgetItem(last_code)
            it_last.setTextAlignment(Qt.AlignCenter)
            it_last.setFont(QFont("Consolas", 9, QFont.Bold))
            it_last.setToolTip(last_code)
            self.table.setItem(row, 5, it_last)

            if is_external:
                ext_lbl = (
                    tr("desks.dispatch_scan.src_jijel_casino")
                    if f_src == "JIJEL_CASINO"
                    else tr("desks.dispatch_scan.src_ets_kenioua")
                )
                ext_bg = "#FEF3C7" if f_src == "JIJEL_CASINO" else "#DBEAFE"
                ext_fg = "#92400E" if f_src == "JIJEL_CASINO" else "#1E40AF"
                st_full = f"{ext_lbl} {tr('desks.dispatch_scan.no_scan_needed')}"
                it_st = QTableWidgetItem(st_full)
                it_st.setTextAlignment(Qt.AlignCenter)
                it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_st.setBackground(QColor(ext_bg))
                it_st.setForeground(QColor(ext_fg))
                it_st.setToolTip(st_full)
            else:
                st_text = (
                    tr("desks.dispatch_scan.status_completed")
                    if complete
                    else tr("desks.dispatch_scan.status_remaining", rem=req - done)
                )
                it_st = QTableWidgetItem(st_text)
                it_st.setTextAlignment(Qt.AlignCenter)
                it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
                it_st.setForeground(QColor("#15803D" if complete else "#D97706"))
                it_st.setToolTip(st_text)
            self.table.setItem(row, 6, it_st)

        all_complete = total_req > 0 and total_done >= total_req
        self.lbl_progress.setText(tr("desks.dispatch_scan.progress_fmt", done=total_done, total=total_req))
        if all_complete:
            self.lbl_progress.setStyleSheet(
                "font-size: 13px; font-weight: 800; color: #15803D; background-color: #DCFCE7; "
                "border-radius: 8px; padding: 5px 12px;"
            )
        else:
            self.lbl_progress.setStyleSheet(
                f"font-size: 13px; font-weight: 800; color: {BRAND_TEAL}; background-color: {BRAND_TEAL_TINT}; "
                f"border-radius: 8px; padding: 5px 12px;"
            )

        if not self.is_completed:
            tip_disabled = tr("desks.dispatch_scan.tip_scan_remaining", done=total_done, total=total_req)
            self.btn_confirm_sortie.setEnabled(all_complete)
            self.btn_confirm_sortie.setToolTip(
                tr("desks.dispatch_scan.tip_confirm_sortie") if all_complete else tip_disabled
            )
            self.btn_force_admin_exit.setEnabled(total_req > 0 and not all_complete)
            self.btn_force_admin_exit.setToolTip(
                tr("desks.dispatch_scan.tip_force_already_complete")
                if all_complete
                else tr("desks.dispatch_scan.tip_force_admin_exit")
            )
