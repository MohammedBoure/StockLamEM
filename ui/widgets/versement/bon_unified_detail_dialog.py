# -*- coding: utf-8 -*-
"""
Unified 3-Tab Bon Card Dialog (`BonUnifiedDetailDialog`)
Consolidates into a single clean workspace:
  Tab 1: Produits, Client & Livraison (full unrestricted editing across all states)
  Tab 2: Argent & Paiements (explicit +Encaisser, -Rembourser Caisse, Surplus -> Avoir, manage installments)
  Tab 3: Historique Complet (full chronological audit trail from Bon_History_Log)
"""

import logging
from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDateTime, QSize, Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money_ltr
from ui.icons import get_duotone_icon
from ui.theme_tokens import fit_dialog_to_screen
from ui.widgets.flow_layout import FlowLayout
from .bon_money_choice_dialog import BonMoneyChoiceDialog
from .bon_payments_dialogs import BonPaymentAddDialog, BonPaymentsManageDialog, _resolve_bonds_manager
from .bon_revision_dialogs import BonStageSnapshotDialog

logger = logging.getLogger("StockLam.UI.BonUnifiedDetailDialog")

_UNIFIED_BON_TYPES = (
    ("BON_C", "PC"),
    ("BON_C__WITH_DELIVERY", "PC+L"),
    ("BON_LIVRAISON", "PL"),
    ("BON_VERSEMENT", "V"),
    ("BON_CREDIT", "CR"),
)

_UNIFIED_BON_TYPE_STYLE = {
    "BON_C": ("#DCFCE7", "#15803D", "#86EFAC"),
    "BON_C__WITH_DELIVERY": ("#CCFBF1", "#0F766E", "#5EEAD4"),
    "BON_LIVRAISON": ("#E0F2FE", "#0369A1", "#BAE6FD"),
    "BON_VERSEMENT": ("#EEF2FF", "#4338CA", "#C7D2FE"),
    "BON_CREDIT": ("#FEF3C7", "#B45309", "#FDE68A"),
}


class BonUnifiedDetailDialog(QDialog):
    """Unified 3-Tab Card for any Bon (Order, Caisse, Dispatch, Money, History)."""

    def __init__(
        self,
        data_manager: Any,
        bon_data: Dict[str, Any],
        current_user: Optional[Dict[str, Any]] = None,
        read_only: bool = False,
        initial_tab: int = 0,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._bonds_mgr = _resolve_bonds_manager(data_manager)
        self.bon_data = dict(bon_data or {})
        self.current_user = current_user or (getattr(data_manager, "current_user", None) or {})
        self.order_id = int(self.bon_data.get("Order_ID") or 0)
        self.read_only = bool(read_only)
        self._initial_tab = max(0, min(2, int(initial_tab)))
        self.has_changes = False
        self.was_deleted = False

        self._order_full: Dict[str, Any] = {}
        self._pay_summary: Dict[str, Any] = {}
        self._payments: List[Dict[str, Any]] = []
        self._history_rows: List[Dict[str, Any]] = []
        self._catalog_items: List[Dict[str, Any]] = []
        self._filtered_catalog: List[Dict[str, Any]] = []
        self._bon_lines: List[Dict[str, Any]] = []
        self._clients_list: List[Dict[str, Any]] = []

        self._total_paid = 0.0
        self._ord_num = str(self.bon_data.get("Order_Number") or f"#{self.order_id}")

        self.setModal(True)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.Window
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowCloseButtonHint
        )
        from PySide6.QtWidgets import QApplication
        _scr = QApplication.primaryScreen()
        if _scr is not None:
            _ag = _scr.availableGeometry()
            _w = min(_ag.width(), max(960, int(_ag.width() * 0.94)))
            _h = min(_ag.height(), max(620, int(_ag.height() * 0.90)))
            self.setGeometry(
                _ag.x() + (_ag.width() - _w) // 2,
                _ag.y() + (_ag.height() - _h) // 2,
                _w,
                _h,
            )
        else:
            self.resize(1240, 760)
        self.setMinimumSize(760, 500)

        self._load_catalog_and_clients()
        self._init_ui()
        self._reload_bon_state()
        self.tabs.setCurrentIndex(self._initial_tab)
        self.retranslate_ui()
        self.setUpdatesEnabled(False)
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.updatesEnabled():
            if self.layout() is not None:
                self.layout().activate()
            self.setUpdatesEnabled(True)
            self.repaint()

    # ------------------------------------------------------------------
    # Data Loading
    # ------------------------------------------------------------------
    def _load_catalog_and_clients(self) -> None:
        if not self.data_manager:
            return
        if not self.read_only:
            try:
                serials = getattr(self.data_manager, "serials", None)
                if serials is not None and hasattr(serials, "get_catalog_with_theoretical_stock"):
                    try:
                        raw_cat = serials.get_catalog_with_theoretical_stock(only_available=False)
                    except TypeError:
                        raw_cat = serials.get_catalog_with_theoretical_stock()
                    self._catalog_items = list(raw_cat or [])
            except Exception as err:
                logger.warning(f"Catalog load skipped: {err}")
        try:
            if hasattr(self.data_manager, "clients") and hasattr(self.data_manager.clients, "get_all_clients"):
                self._clients_list = list(self.data_manager.clients.get_all_clients() or [])
        except Exception as err:
            logger.warning(f"Clients load skipped: {err}")

    def _reload_bon_state(self) -> None:
        if self._bonds_mgr and self.order_id:
            try:
                fetched = self._bonds_mgr.get_order_by_id(self.order_id)
                if isinstance(fetched, dict):
                    self._order_full = fetched
            except Exception as err:
                logger.error(f"Error loading order #{self.order_id}: {err}")
            try:
                pdata = self._bonds_mgr.get_bon_payments(self.order_id) or {}
                self._pay_summary = dict(pdata.get("bon") or {})
                self._payments = list(pdata.get("payments") or [])
            except Exception as err:
                logger.error(f"Error loading payments #{self.order_id}: {err}")
            try:
                if hasattr(self._bonds_mgr, "get_bon_history"):
                    self._history_rows = list(self._bonds_mgr.get_bon_history(self.order_id) or [])
            except Exception as err:
                logger.error(f"Error loading history #{self.order_id}: {err}")

        if not self._order_full:
            self._order_full = dict(self.bon_data)

        if hasattr(self, "stage_bar"):
            merged = dict(self.bon_data or {})
            merged.update(self._order_full or {})
            merged.update(self._pay_summary or {})
            self.stage_bar.update_from_bon(merged)

        self._ord_num = str(self._order_full.get("Order_Number") or self.bon_data.get("Order_Number") or f"#{self.order_id}")
        self._total_paid = float(
            self._pay_summary.get("Total_Paid")
            if self._pay_summary.get("Total_Paid") is not None
            else (
                self._order_full.get("Amount_Paid_So_Far")
                or self.bon_data.get("Total_Paid")
                or self.bon_data.get("Amount_Paid_So_Far")
                or 0.0
            )
        )

        # Populate editable lines
        raw_lines = self._order_full.get("lines") or []
        if not raw_lines and self._bonds_mgr and hasattr(self._bonds_mgr, "get_order_lines") and self.order_id:
            try:
                raw_lines = self._bonds_mgr.get_order_lines(self.order_id) or []
            except Exception:
                raw_lines = []
        self._bon_lines = []
        for ln in raw_lines:
            self._bon_lines.append(
                {
                    "product_id": int(ln.get("Product_ID") or 0),
                    "name": str(ln.get("Product_Name") or f"Produit #{ln.get('Product_ID', '')}"),
                    "brand": str(ln.get("Brand_Mark") or ""),
                    "color": str(ln.get("Color_Finish") or ln.get("Requested_Color") or ""),
                    "barcode": str(ln.get("Barcode") or ""),
                    "quantity": max(1, int(ln.get("Quantity_Ordered") or 1)),
                    "dispatched": int(ln.get("Quantity_Dispatched") or 0),
                    "unit_price_ttc": float(ln.get("Unit_Price_TTC") or 0.0),
                }
            )

        # Populate client & delivery controls
        cur_cid = int(self._order_full.get("Client_ID") or self.bon_data.get("Client_ID") or 0)
        if hasattr(self, "cmb_client"):
            self.cmb_client.blockSignals(True)
            idx = self.cmb_client.findData(cur_cid)
            if idx < 0 and cur_cid > 0:
                cname = str(self._order_full.get("Client_Name") or f"Client #{cur_cid}")
                self.cmb_client.addItem(f"{cname} (#{cur_cid})", cur_cid)
                idx = self.cmb_client.findData(cur_cid)
            self.cmb_client.setCurrentIndex(max(0, idx))
            self.cmb_client.blockSignals(False)

        if hasattr(self, "chk_delivery"):
            dmode = str(self._order_full.get("Delivery_Mode") or "").upper()
            btype = str(self._order_full.get("Bond_Type") or "").upper()
            self.chk_delivery.setChecked(dmode == "WITH_DELIVERY" or btype == "BON_LIVRAISON")
            self.txt_deliv_addr.setText(str(self._order_full.get("Delivery_Address") or ""))
            deliv_ph = str(self._order_full.get("Delivery_Phone") or "").strip()
            if not deliv_ph:
                deliv_ph = str(self._order_full.get("Client_Phone") or self.bon_data.get("Client_Phone") or "").strip()
            self.txt_deliv_phone.setText(deliv_ph)
            self.txt_deliv_notes.setText(str(self._order_full.get("Delivery_Notes") or ""))
            if hasattr(self, "cmb_sched_type"):
                st_raw = str(self._order_full.get("Delivery_Schedule_Type") or "ON_CALL").upper()
                si = self.cmb_sched_type.findData(st_raw)
                self.cmb_sched_type.setCurrentIndex(si if si >= 0 else 0)
            if hasattr(self, "dt_sched_at"):
                req_raw = str(self._order_full.get("Delivery_Requested_At") or "").strip()[:19]
                parsed_dt = QDateTime.fromString(req_raw, "yyyy-MM-dd HH:mm:ss") if req_raw else QDateTime()
                if not parsed_dt.isValid() and req_raw:
                    parsed_dt = QDateTime.fromString(req_raw[:16], "yyyy-MM-dd HH:mm")
                self.dt_sched_at.setDateTime(parsed_dt if parsed_dt.isValid() else QDateTime.currentDateTime().addSecs(3600))
            if hasattr(self, "_sync_sched_controls"):
                self._sync_sched_controls()
            if hasattr(self, "lbl_deliv_summary"):
                if dmode == "WITH_DELIVERY" or btype == "BON_LIVRAISON":
                    _addr_s = str(self._order_full.get("Delivery_Address") or "—").strip()
                    _ph_s = deliv_ph or "—"
                    _req_s = str(self._order_full.get("Delivery_Requested_At") or "").strip()[:16]
                    _st_s = str(self._order_full.get("Delivery_Schedule_Type") or "ON_CALL").upper()
                    _when_s = _req_s if (_st_s == "SCHEDULED" and _req_s) else ("اتصال الزبون" if _st_s == "ON_CALL" else "اتصال المحل")
                    _drv_s = str(self._order_full.get("Transporter_Name") or "").strip() or "غير معيّن"
                    self.lbl_deliv_summary.setText(
                        f"🚚 مع التوصيل  •  📍 {_addr_s}  •  📞 {_ph_s}  •  ⏰ {_when_s}  •  🚛 {_drv_s}"
                    )
                    self.lbl_deliv_summary.setStyleSheet(
                        "background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
                        "border-radius:7px; padding:6px 10px; font-size:12px; font-weight:700;"
                    )
                else:
                    self.lbl_deliv_summary.setText("🏪 استلام مباشر من المحل (Sans livraison)")
                    self.lbl_deliv_summary.setStyleSheet(
                        "background:#F8FAFC; color:#475569; border:1px solid #CBD5E1; "
                        "border-radius:7px; padding:6px 10px; font-size:12px; font-weight:700;"
                    )

        self._refresh_header_badges()
        self._filter_catalog()
        self._rebuild_lines_table()
        self._render_money_tab()
        self._render_history_tab()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _init_ui(self) -> None:
        self.setObjectName("BonUnifiedDetailDialog")
        self.setStyleSheet(
            """
            QDialog#BonUnifiedDetailDialog { background-color: #F8FAFC; color: #0F172A; }
            QFrame#UnifiedCard { background-color: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 10px; }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
                background-color: #FFFFFF; border: 1px solid #CBD5E1; border-radius: 6px;
                padding: 4px 8px; color: #0F172A; font-size: 12px; font-weight: 600;
            }
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
                border: 1.5px solid #0E7471;
            }
            QTabWidget::pane { border: 1px solid #CBD5E1; border-radius: 8px; background: #FFFFFF; top: -1px; }
            QTabBar::tab {
                background: #E2E8F0; color: #475569; padding: 9px 18px; margin-right: 4px;
                border-top-left-radius: 8px; border-top-right-radius: 8px;
                font-size: 12.5px; font-weight: 700;
            }
            QTabBar::tab:selected { background: #FFFFFF; color: #0E7471; border-bottom: 2px solid #0E7471; }
            QTableWidget {
                background: #FFFFFF; alternate-background-color: #F8FAFC;
                border: 1px solid #E2E8F0; border-radius: 6px; gridline-color: #F1F5F9;
            }
            QTableWidget QHeaderView::section {
                background: #F8FAFC; color: #334155; font-weight: 700; font-size: 11.5px;
                border: none; border-bottom: 2px solid #0E7471; padding: 6px 8px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # Header Card
        hdr = QFrame()
        hdr.setObjectName("UnifiedCard")
        hdr_lay = FlowLayout(margin=12, h_spacing=14, v_spacing=8)

        self.lbl_bon_title = QLabel()
        self.lbl_bon_title.setStyleSheet("font-size: 16px; font-weight: 900; color: #0E7471;")
        hdr_lay.addWidget(self.lbl_bon_title)

        self.lbl_client_hdr = QLabel()
        self.lbl_client_hdr.setStyleSheet("font-size: 13px; font-weight: 700; color: #1E293B;")
        hdr_lay.addWidget(self.lbl_client_hdr)

        self.cmb_bon_type = QComboBox()
        self.cmb_bon_type.setObjectName("CmbUnifiedBonType")
        self.cmb_bon_type.setFixedHeight(30)
        self.cmb_bon_type.setMinimumWidth(148)
        for b_code, b_short in _UNIFIED_BON_TYPES:
            self.cmb_bon_type.addItem(f"{b_short} — {tr(f'desks.caisse.bond_types.{b_code}', default=b_short)}", b_code)
        self.cmb_bon_type.currentIndexChanged.connect(self._on_bon_type_changed)
        hdr_lay.addWidget(self.cmb_bon_type)

        self.lbl_pay_badge = QLabel()
        self.lbl_pay_badge.setStyleSheet("padding: 4px 10px; border-radius: 10px; font-size: 11.5px; font-weight: 800;")
        hdr_lay.addWidget(self.lbl_pay_badge)

        self.lbl_stock_badge = QLabel()
        self.lbl_stock_badge.setStyleSheet("padding: 4px 10px; border-radius: 10px; font-size: 11.5px; font-weight: 800;")
        hdr_lay.addWidget(self.lbl_stock_badge)

        self.lbl_rev_code_badge = QLabel()
        self.lbl_rev_code_badge.setObjectName("LblCurrentRevisionBadge")
        self.lbl_rev_code_badge.setVisible(False)
        hdr_lay.addWidget(self.lbl_rev_code_badge)

        hdr.setLayout(hdr_lay)
        root.addWidget(hdr)

        # 3-Tab Body
        self.tabs = QTabWidget()
        self.tab_products = self._build_products_tab()
        self.tab_money = self._build_money_tab()
        self.tab_history = self._build_history_tab()
        self.tabs.addTab(self.tab_products, "")
        self.tabs.addTab(self.tab_money, "")
        self.tabs.addTab(self.tab_history, "")
        from ui.widgets.bons.bon_stage_bar import BonStageBarWidget
        self.stage_bar = BonStageBarWidget(self)
        root.addWidget(self.stage_bar)

        # Unified 4-Tile Action Hub (dafa/recuperer • modifier/supprimer produit • retour • supprimer bon)
        action_hub = QFrame()
        action_hub.setObjectName("UnifiedActionHub")
        action_hub.setStyleSheet(
            "QFrame#UnifiedActionHub { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:10px; }"
        )
        ah_lay = QHBoxLayout(action_hub)
        ah_lay.setContentsMargins(8, 6, 8, 6)
        ah_lay.setSpacing(8)
        ar = is_rtl()

        def _hub_btn(label: str, bg: str, fg: str, br: str, hover: str, enabled: bool = True) -> QPushButton:
            b = QPushButton(label)
            b.setFixedHeight(36)
            b.setCursor(Qt.PointingHandCursor)
            b.setEnabled(enabled)
            b.setStyleSheet(
                f"QPushButton {{ background:{bg}; color:{fg}; border:1.5px solid {br}; border-radius:8px; "
                "padding:0 12px; font-size:12px; font-weight:800; }"
                f"QPushButton:hover {{ background:{hover}; }}"
                "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#CBD5E1; }"
            )
            return b

        self.btn_hub_money = _hub_btn(
            "💰 دفع / استرجاع مال" if ar else "💰 Encaisser / Récupérer",
            "#ECFDF5", "#065F46", "#6EE7B7", "#D1FAE5",
        )
        self.btn_hub_money.clicked.connect(lambda: self.tabs.setCurrentIndex(1))

        self.btn_hub_edit = _hub_btn(
            "✏️ تعديل / حذف منتج" if ar else "✏️ Modifier / Suppr. article",
            "#EFF6FF", "#1D4ED8", "#93C5FD", "#DBEAFE",
        )
        self.btn_hub_edit.clicked.connect(lambda: self.tabs.setCurrentIndex(0))

        self.btn_hub_retour = _hub_btn(
            "↩️ إرجاع سلعة (Retour)" if ar else "↩️ Retour article",
            "#FFFBEB", "#92400E", "#FCD34D", "#FEF3C7",
            enabled=(not self.read_only),
        )
        self.btn_hub_retour.clicked.connect(self._open_retour_from_hub)

        self.btn_hub_delivery = _hub_btn(
            "🚚 تعديل التوصيل" if ar else "🚚 Modifier la livraison",
            "#F0FDFA", "#0F766E", "#5EEAD4", "#CCFBF1",
            enabled=(not self.read_only),
        )
        self.btn_hub_delivery.clicked.connect(self._open_delivery_edit_from_hub)

        self.btn_hub_delete = _hub_btn(
            "🗑️ حذف البون (Admin)" if ar else "🗑️ Supprimer le bon (Admin)",
            "#FEF2F2", "#B91C1C", "#FCA5A5", "#FEE2E2",
            enabled=(not self.read_only),
        )
        self.btn_hub_delete.clicked.connect(self._delete_bon)

        for hb in (self.btn_hub_money, self.btn_hub_edit, self.btn_hub_delivery, self.btn_hub_retour, self.btn_hub_delete):
            ah_lay.addWidget(hb, 1)
        root.addWidget(action_hub)

        root.addWidget(self.tabs, 1)

        # Footer Bar
        foot = QHBoxLayout()
        foot.setSpacing(8)

        self.btn_print = QPushButton()
        self.btn_print.setIcon(get_duotone_icon("printer", 15))
        self.btn_print.setFixedHeight(36)
        self.btn_print.setCursor(Qt.PointingHandCursor)
        self.btn_print.clicked.connect(self._print_bon)
        foot.addWidget(self.btn_print)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setIcon(get_duotone_icon("pdf_file", 15))
        self.btn_pdf.setFixedHeight(36)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.clicked.connect(self._export_pdf)
        foot.addWidget(self.btn_pdf)

        self.btn_unlock_edit = QPushButton()
        self.btn_unlock_edit.setIcon(get_duotone_icon("edit", 15))
        self.btn_unlock_edit.setFixedHeight(36)
        self.btn_unlock_edit.setCursor(Qt.PointingHandCursor)
        self.btn_unlock_edit.setStyleSheet(
            "QPushButton { background:#F0FDFA; color:#0E7471; border:1px solid #99F6E4; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#CCFBF1; border-color:#0E7471; }"
        )
        self.btn_unlock_edit.clicked.connect(self._enable_editing_mode)
        self.btn_unlock_edit.setVisible(self.read_only and self._bonds_mgr is not None)
        foot.addWidget(self.btn_unlock_edit)

        self.btn_delete_bon = QPushButton()
        self.btn_delete_bon.setIcon(get_duotone_icon("trash", 15))
        self.btn_delete_bon.setFixedHeight(36)
        self.btn_delete_bon.setCursor(Qt.PointingHandCursor)
        self.btn_delete_bon.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#DC2626; border:1px solid #FCA5A5; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#FEE2E2; border-color:#DC2626; }"
        )
        self.btn_delete_bon.clicked.connect(self._delete_bon)
        foot.addWidget(self.btn_delete_bon)
        if self.read_only:
            self.btn_delete_bon.hide()

        foot.addStretch()

        self.btn_close = QPushButton()
        self.btn_close.setFixedHeight(36)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; border-radius:7px; padding:0 18px; font-weight:700; }"
            "QPushButton:hover { background:#F1F5F9; }"
        )
        self.btn_close.clicked.connect(self.accept)
        foot.addWidget(self.btn_close)
        root.addLayout(foot)

    # ------------------------------------------------------------------
    # Tab 1: Products, Client & Delivery
    # ------------------------------------------------------------------
    def _build_products_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(10)

        # Top Bar: Client + Delivery Meta (clean 2-row layout, zero clipping)
        meta_frame = QFrame()
        meta_frame.setStyleSheet(
            "QFrame { background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
            "QCheckBox { border:none; background:transparent; font-weight:700; color:#0F172A; }"
        )
        m_lay = QVBoxLayout(meta_frame)
        m_lay.setContentsMargins(12, 10, 12, 10)
        m_lay.setSpacing(8)

        row_top = QHBoxLayout()
        row_top.setSpacing(10)

        self.lbl_client_sel = QLabel()
        self.lbl_client_sel.setStyleSheet("font-weight:700; color:#334155;")
        row_top.addWidget(self.lbl_client_sel)

        self.cmb_client = QComboBox()
        self.cmb_client.setEditable(True)
        self.cmb_client.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_client.setMinimumWidth(260)
        self.cmb_client.setFixedHeight(36)
        has_client_1 = any(int(cl.get("Client_ID") or 0) == 1 for cl in self._clients_list)
        if not has_client_1:
            self.cmb_client.addItem("Client Comptoir (0)", 1)
        for cl in self._clients_list:
            cid = int(cl.get("Client_ID") or 0)
            if cid <= 0:
                continue
            cname = str(cl.get("Client_Name") or "")
            cph = str(cl.get("Phone") or "").strip()
            lbl = f"{cname} ({cph})" if cph else cname
            self.cmb_client.addItem(f"{lbl} [#{cid}]", cid)
        self.cmb_client.setEnabled(not self.read_only)
        row_top.addWidget(self.cmb_client, 2)

        self.chk_delivery = QCheckBox()
        self.chk_delivery.setEnabled(not self.read_only)
        row_top.addWidget(self.chk_delivery)

        self.txt_deliv_phone = QLineEdit()
        self.txt_deliv_phone.setFixedHeight(36)
        self.txt_deliv_phone.setMinimumWidth(145)
        self.txt_deliv_phone.setMaximumWidth(190)
        self.txt_deliv_phone.setReadOnly(self.read_only)
        row_top.addWidget(self.txt_deliv_phone)
        m_lay.addLayout(row_top)

        row_bot = QHBoxLayout()
        row_bot.setSpacing(10)

        self.txt_deliv_addr = QLineEdit()
        self.txt_deliv_addr.setFixedHeight(36)
        self.txt_deliv_addr.setMinimumWidth(240)
        self.txt_deliv_addr.setReadOnly(self.read_only)
        row_bot.addWidget(self.txt_deliv_addr, 2)

        self.txt_deliv_notes = QLineEdit()
        self.txt_deliv_notes.setFixedHeight(36)
        self.txt_deliv_notes.setMinimumWidth(200)
        self.txt_deliv_notes.setReadOnly(self.read_only)
        row_bot.addWidget(self.txt_deliv_notes, 2)

        self.cmb_sched_type = QComboBox()
        self.cmb_sched_type.setFixedHeight(36)
        self.cmb_sched_type.setMinimumWidth(145)
        self.cmb_sched_type.addItem("📞 على اتصال الزبون" if is_rtl() else "📞 Sur appel client", "ON_CALL")
        self.cmb_sched_type.addItem("📅 موعد محدد" if is_rtl() else "📅 Date & heure", "SCHEDULED")
        self.cmb_sched_type.addItem("🏪 اتصال المحل" if is_rtl() else "🏪 Appel magasin", "ON_STORE_CALL")
        self.cmb_sched_type.setEnabled(not self.read_only)
        row_bot.addWidget(self.cmb_sched_type)

        self.dt_sched_at = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.dt_sched_at.setCalendarPopup(True)
        self.dt_sched_at.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.dt_sched_at.setFixedHeight(36)
        self.dt_sched_at.setMinimumWidth(145)
        self.dt_sched_at.setEnabled(False)
        row_bot.addWidget(self.dt_sched_at)

        def _sync_sched_controls() -> None:
            on_deliv = self.chk_delivery.isChecked() and not self.read_only
            self.cmb_sched_type.setEnabled(on_deliv)
            self.dt_sched_at.setEnabled(on_deliv and str(self.cmb_sched_type.currentData() or "") == "SCHEDULED")
        self._sync_sched_controls = _sync_sched_controls
        self.chk_delivery.toggled.connect(lambda _c: _sync_sched_controls())
        self.cmb_sched_type.currentIndexChanged.connect(lambda _i: _sync_sched_controls())

        m_lay.addLayout(row_bot)

        # Single clean read-only summary strip in tab_products (all delivery editing lives in BonDeliveryEditDialog!)
        self.lbl_deliv_summary = QLabel("")
        self.lbl_deliv_summary.setWordWrap(True)
        self.lbl_deliv_summary.setStyleSheet(
            "background:#F0FDFA; color:#0F766E; border:1px solid #99F6E4; "
            "border-radius:7px; padding:6px 10px; font-size:12px; font-weight:700;"
        )
        m_lay.addWidget(self.lbl_deliv_summary)

        # Keep hidden backing controls so existing save/reload logic remains 100% compatible
        self.chk_delivery.hide()
        self.txt_deliv_phone.hide()
        self.txt_deliv_addr.hide()
        self.txt_deliv_notes.hide()
        self.cmb_sched_type.hide()
        self.dt_sched_at.hide()

        lay.addWidget(meta_frame)

        # Splitter: Left Catalog (hidden in read_only), Right Lines
        splitter = QSplitter(Qt.Horizontal)
        splitter.setChildrenCollapsible(False)

        self.left_cat_panel = QFrame()
        l_lay = QVBoxLayout(self.left_cat_panel)
        l_lay.setContentsMargins(0, 0, 6, 0)
        l_lay.setSpacing(6)

        self.txt_cat_search = QLineEdit()
        self.txt_cat_search.setFixedHeight(36)
        self.txt_cat_search.setClearButtonEnabled(True)
        self.txt_cat_search.textChanged.connect(self._filter_catalog)
        l_lay.addWidget(self.txt_cat_search)

        self.cat_table = QTableWidget(0, 4)
        self.cat_table.verticalHeader().setVisible(False)
        self.cat_table.verticalHeader().setDefaultSectionSize(40)
        self.cat_table.setAlternatingRowColors(True)
        self.cat_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.cat_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.cat_table.doubleClicked.connect(self._on_catalog_double_click)
        self.cat_table.cellClicked.connect(self._on_catalog_cell_click)
        ch = self.cat_table.horizontalHeader()
        ch.setMinimumSectionSize(36)
        ch.setSectionResizeMode(0, QHeaderView.Stretch)
        ch.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        ch.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ch.setSectionResizeMode(3, QHeaderView.Fixed)
        self.cat_table.setColumnWidth(3, 52)
        l_lay.addWidget(self.cat_table, 1)
        splitter.addWidget(self.left_cat_panel)
        self.left_cat_panel.setVisible(not self.read_only)

        right_panel = QFrame()
        r_lay = QVBoxLayout(right_panel)
        r_lay.setContentsMargins(6 if not self.read_only else 0, 0, 0, 0)
        r_lay.setSpacing(8)

        self.lines_table = QTableWidget(0, 6 if not self.read_only else 5)
        self.lines_table.verticalHeader().setVisible(False)
        self.lines_table.verticalHeader().setDefaultSectionSize(44)
        self.lines_table.setAlternatingRowColors(True)
        self.lines_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.lines_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.lines_table.setWordWrap(True)
        lh = self.lines_table.horizontalHeader()
        lh.setMinimumSectionSize(38)
        lh.setSectionResizeMode(0, QHeaderView.Stretch)
        lh.setSectionResizeMode(1, QHeaderView.Fixed)
        self.lines_table.setColumnWidth(1, 118)
        lh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        lh.setSectionResizeMode(3, QHeaderView.Fixed)
        self.lines_table.setColumnWidth(3, 98)
        lh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        if not self.read_only:
            lh.setSectionResizeMode(5, QHeaderView.Fixed)
            self.lines_table.setColumnWidth(5, 44)
        r_lay.addWidget(self.lines_table, 1)

        save_bar = QHBoxLayout()
        self.lbl_edit_totals = QLabel()
        self.lbl_edit_totals.setStyleSheet("font-size: 13px; font-weight: 800; color: #0F172A;")
        save_bar.addWidget(self.lbl_edit_totals)
        save_bar.addStretch()

        self.btn_save_products = QPushButton()
        self.btn_save_products.setIcon(get_duotone_icon("check", 15))
        self.btn_save_products.setFixedHeight(38)
        self.btn_save_products.setCursor(Qt.PointingHandCursor)
        self.btn_save_products.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; padding:0 18px; font-weight:700; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        self.btn_save_products.clicked.connect(self._save_products_changes)
        save_bar.addWidget(self.btn_save_products)
        if self.read_only:
            self.btn_save_products.hide()
        r_lay.addLayout(save_bar)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        lay.addWidget(splitter, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 2: Money & Payments
    # ------------------------------------------------------------------
    def _build_money_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        self.lbl_m_total = QLabel()
        self.lbl_m_paid = QLabel()
        self.lbl_m_balance = QLabel()
        for lbl, bg, fg in (
            (self.lbl_m_total, "#F1F5F9", "#0F172A"),
            (self.lbl_m_paid, "#ECFDF5", "#15803D"),
            (self.lbl_m_balance, "#FEF3C7", "#B45309"),
        ):
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(
                f"background:{bg}; color:{fg}; border:1px solid #E2E8F0; border-radius:8px; padding:10px; font-size:13.5px; font-weight:800;"
            )
            kpi_row.addWidget(lbl, 1)
        lay.addLayout(kpi_row)

        # Explicit Manual Financial Actions
        act_row = FlowLayout(margin=0, h_spacing=8, v_spacing=8)
        self.btn_add_cash = QPushButton()
        self.btn_add_cash.setIcon(get_duotone_icon("payment_white", 15))
        self.btn_add_cash.setFixedHeight(36)
        self.btn_add_cash.setCursor(Qt.PointingHandCursor)
        self.btn_add_cash.setStyleSheet(
            "QPushButton { background:#0E7471; color:#FFFFFF; border:none; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        self.btn_add_cash.clicked.connect(self._on_add_payment)
        act_row.addWidget(self.btn_add_cash)

        self.btn_refund_caisse = QPushButton()
        self.btn_refund_caisse.setIcon(get_duotone_icon("wallet_out", 15))
        self.btn_refund_caisse.setFixedHeight(36)
        self.btn_refund_caisse.setCursor(Qt.PointingHandCursor)
        self.btn_refund_caisse.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#B91C1C; border:1px solid #FCA5A5; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#FEE2E2; }"
        )
        self.btn_refund_caisse.clicked.connect(lambda: self._on_manual_money_adjustment("REFUND_CAISSE"))
        act_row.addWidget(self.btn_refund_caisse)

        self.btn_to_avoir = QPushButton()
        self.btn_to_avoir.setIcon(get_duotone_icon("wallet", 15))
        self.btn_to_avoir.setFixedHeight(36)
        self.btn_to_avoir.setCursor(Qt.PointingHandCursor)
        self.btn_to_avoir.setStyleSheet(
            "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1px solid #93C5FD; border-radius:7px; padding:0 14px; font-weight:700; }"
            "QPushButton:hover { background:#DBEAFE; }"
        )
        self.btn_to_avoir.clicked.connect(lambda: self._on_manual_money_adjustment("CLIENT_AVOIR"))
        act_row.addWidget(self.btn_to_avoir)

        self.btn_manage_pay_full = QPushButton()
        self.btn_manage_pay_full.setIcon(get_duotone_icon("edit", 15))
        self.btn_manage_pay_full.setFixedHeight(36)
        self.btn_manage_pay_full.setCursor(Qt.PointingHandCursor)
        self.btn_manage_pay_full.clicked.connect(self._on_manage_payments_dialog)
        act_row.addWidget(self.btn_manage_pay_full)

        act_wrap = QWidget()
        act_wrap.setLayout(act_row)
        self._money_act_wrap = act_wrap
        lay.addWidget(act_wrap)
        act_wrap.setVisible(not self.read_only)

        self.money_table = QTableWidget(0, 5)
        self.money_table.verticalHeader().setVisible(False)
        self.money_table.verticalHeader().setDefaultSectionSize(40)
        self.money_table.setAlternatingRowColors(True)
        self.money_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        mh = self.money_table.horizontalHeader()
        mh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        mh.setSectionResizeMode(4, QHeaderView.Stretch)
        lay.addWidget(self.money_table, 1)
        return w

    # ------------------------------------------------------------------
    # Tab 3: Complete History
    # ------------------------------------------------------------------
    def _build_history_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.lbl_hist_sub = QLabel()
        self.lbl_hist_sub.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #475569;")
        top.addWidget(self.lbl_hist_sub)
        top.addStretch()
        self.btn_hist_refresh = QPushButton()
        self.btn_hist_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_hist_refresh.setFixedHeight(32)
        self.btn_hist_refresh.clicked.connect(self._reload_bon_state)
        top.addWidget(self.btn_hist_refresh)
        lay.addLayout(top)

        self.hist_table = QTableWidget(0, 8)
        self.hist_table.verticalHeader().setVisible(False)
        self.hist_table.verticalHeader().setDefaultSectionSize(42)
        self.hist_table.setAlternatingRowColors(True)
        self.hist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.hist_table.setWordWrap(True)
        self.hist_table.cellDoubleClicked.connect(lambda r, _c: self._open_history_snapshot(r))
        hh = self.hist_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.Stretch)
        hh.setSectionResizeMode(7, QHeaderView.Fixed)
        self.hist_table.setColumnWidth(7, 118)
        lay.addWidget(self.hist_table, 1)
        return w

    # ------------------------------------------------------------------
    # Rendering & Retranslation
    # ------------------------------------------------------------------
    def retranslate_ui(self) -> None:
        _target_dir = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        if self.layoutDirection() != _target_dir:
            self.setLayoutDirection(_target_dir)
        self.setWindowTitle(tr("desks.caisse.unified.card_window_title", order_num=self._ord_num))
        self.tabs.setTabText(0, tr("desks.caisse.unified.tab_products"))
        self.tabs.setTabText(1, tr("desks.caisse.unified.tab_money"))
        self.tabs.setTabText(2, tr("desks.caisse.unified.tab_history"))

        self.lbl_client_sel.setText(tr("desks.caisse.unified.lbl_client"))
        self.chk_delivery.setText(tr("desks.caisse.unified.chk_delivery"))
        self.txt_deliv_addr.setPlaceholderText(tr("desks.caisse.unified.ph_deliv_addr"))
        self.txt_deliv_phone.setPlaceholderText(tr("desks.caisse.unified.ph_deliv_phone"))
        self.txt_deliv_notes.setPlaceholderText(tr("desks.caisse.unified.ph_deliv_notes"))
        self.txt_cat_search.setPlaceholderText(tr("versement.products_dialog.catalog_search_placeholder"))

        self.cat_table.setHorizontalHeaderLabels([
            tr("versement.products_dialog.cat_col_product"),
            tr("versement.products_dialog.cat_col_ref"),
            tr("versement.products_dialog.cat_col_stock"),
            "",
        ])
        line_hdrs = [
            tr("versement.products_dialog.lines_col_product"),
            tr("versement.products_dialog.lines_col_qty"),
            tr("desks.caisse.unified.col_dispatched"),
            tr("versement.products_dialog.lines_col_unit_price"),
            tr("versement.products_dialog.lines_col_total_ttc"),
        ]
        if not self.read_only:
            line_hdrs.append(tr("versement.products_dialog.lines_col_remove"))
        self.lines_table.setHorizontalHeaderLabels(line_hdrs)

        self.btn_save_products.setText(tr("desks.caisse.unified.btn_save_changes"))
        self.btn_add_cash.setText(tr("desks.caisse.unified.btn_add_cash"))
        self.btn_refund_caisse.setText(tr("desks.caisse.unified.btn_refund_caisse"))
        self.btn_to_avoir.setText(tr("desks.caisse.unified.btn_to_avoir"))
        self.btn_manage_pay_full.setText(tr("desks.caisse.recent_bons.act_manage_payments"))

        self.money_table.setHorizontalHeaderLabels([
            tr("versement.manage_dialog.col_date"),
            tr("versement.manage_dialog.col_source"),
            tr("versement.manage_dialog.col_mode"),
            tr("versement.manage_dialog.col_amount"),
            tr("versement.manage_dialog.col_notes"),
        ])
        self.lbl_hist_sub.setText(tr("desks.caisse.unified.hist_subtitle"))
        self.btn_hist_refresh.setText(tr("common.refresh"))
        self.hist_table.setHorizontalHeaderLabels([
            tr("desks.caisse.unified.hcol_date"),
            tr("desks.revision.hcol_code"),
            tr("desks.caisse.unified.hcol_user"),
            tr("desks.caisse.unified.hcol_event"),
            tr("desks.caisse.unified.hcol_old"),
            tr("desks.caisse.unified.hcol_new"),
            tr("desks.caisse.unified.hcol_summary"),
            tr("desks.revision.hcol_details"),
        ])
        self.btn_print.setText(tr("desks.caisse.recent_bons.btn_row_print"))
        self.btn_pdf.setText(tr("desks.caisse.recent_bons.btn_save_pdf"))
        if hasattr(self, "btn_unlock_edit"):
            self.btn_unlock_edit.setText(tr("desks.caisse.unified.btn_unlock_edit"))
        self.btn_delete_bon.setText(tr("desks.caisse.recent_bons.act_cancel_refund"))
        self.btn_close.setText(tr("common.close"))

        self._refresh_header_badges()
        self._update_edit_totals()
        self._render_money_tab()
        self._render_history_tab()

    def _enable_editing_mode(self) -> None:
        """Unlocks the unified card from read-only consultation into edit/return mode."""
        if not self.read_only:
            return
        self.read_only = False
        if hasattr(self, "btn_unlock_edit"):
            self.btn_unlock_edit.setVisible(False)
        if hasattr(self, "btn_delete_bon"):
            self.btn_delete_bon.setVisible(True)
        if hasattr(self, "btn_save_products"):
            self.btn_save_products.setVisible(True)
        if hasattr(self, "left_cat_panel"):
            self.left_cat_panel.setVisible(True)
        if hasattr(self, "_money_act_wrap"):
            self._money_act_wrap.setVisible(True)
        if hasattr(self, "cmb_client"):
            self.cmb_client.setEnabled(True)
        if hasattr(self, "chk_delivery"):
            self.chk_delivery.setEnabled(True)
        for txt in (getattr(self, "txt_deliv_addr", None), getattr(self, "txt_deliv_phone", None), getattr(self, "txt_deliv_notes", None)):
            if txt is not None:
                txt.setReadOnly(False)
        if hasattr(self, "lines_table"):
            self.lines_table.setColumnCount(6)
            lh = self.lines_table.horizontalHeader()
            lh.setSectionResizeMode(5, QHeaderView.Fixed)
            self.lines_table.setColumnWidth(5, 44)
        self._load_catalog_and_clients()
        self._filter_catalog()
        self._rebuild_lines_table()
        self.retranslate_ui()

    def _refresh_header_badges(self) -> None:
        if hasattr(self, "btn_unlock_edit"):
            st_up_chk = str(self._order_full.get("Status") or "").upper()
            self.btn_unlock_edit.setVisible(self.read_only and self._bonds_mgr is not None and st_up_chk != "CANCELLED")
        self.lbl_bon_title.setText(f"Bon {self._ord_num}")
        cname = str(self._order_full.get("Client_Name") or self.bon_data.get("Client_Name") or "Client Comptoir")
        cphone = str(self._order_full.get("Client_Phone") or self.bon_data.get("Client_Phone") or "").strip()
        self.lbl_client_hdr.setText(f"{cname} ({cphone})" if cphone else cname)

        btype_cur = str(self._order_full.get("Bond_Type") or self.bon_data.get("Bond_Type") or "BON_C").upper()
        dmode_cur = str(self._order_full.get("Delivery_Mode") or self.bon_data.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
        combo_key = "BON_C__WITH_DELIVERY" if (btype_cur == "BON_C" and dmode_cur == "WITH_DELIVERY") else btype_cur
        st_up_raw = str(self._order_full.get("Status") or "").upper()
        if hasattr(self, "cmb_bon_type"):
            self.cmb_bon_type.blockSignals(True)
            for idx_t, (b_code, b_short) in enumerate(_UNIFIED_BON_TYPES):
                if b_code == "BON_C__WITH_DELIVERY":
                    label_t = "PC+L — Paiement Complet + Livraison"
                else:
                    label_t = f"{b_short} — {tr(f'desks.caisse.bond_types.{b_code}', default=b_short)}"
                self.cmb_bon_type.setItemText(idx_t, label_t)
            cur_idx = self.cmb_bon_type.findData(combo_key)
            if cur_idx >= 0:
                self.cmb_bon_type.setCurrentIndex(cur_idx)
            can_change_type = (
                not self.read_only
                and self._bonds_mgr is not None
                and hasattr(self._bonds_mgr, "convert_caisse_bon_type")
                and st_up_raw not in ("CANCELLED", "VOIDED", "REFUNDED")
            )
            self.cmb_bon_type.setEnabled(can_change_type)
            bg_h, fg_h, bc_h = _UNIFIED_BON_TYPE_STYLE.get(combo_key, ("#F1F5F9", "#334155", "#CBD5E1"))
            self.cmb_bon_type.setStyleSheet(
                f"QComboBox#CmbUnifiedBonType {{ background-color:{bg_h}; color:{fg_h}; border:1.5px solid {bc_h}; "
                f"border-radius:8px; padding:2px 10px; font-size:11.5px; font-weight:800; }}"
            )
            if can_change_type:
                self.cmb_bon_type.setToolTip(tr("desks.caisse.unified.lbl_bon_type"))
            else:
                self.cmb_bon_type.setToolTip(
                    tr("desks.caisse.unified.type_switch_locked_tip", status=st_up_raw or "—")
                )
            self.cmb_bon_type.blockSignals(False)

        tot = float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
        rem = max(0.0, round(tot - self._total_paid, 2))
        surplus = max(0.0, round(self._total_paid - tot, 2))
        if surplus > 0.01:
            p_txt = tr("desks.caisse.unified.badge_surplus", amount=format_money_ltr(surplus))
            p_css = "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif rem <= 0.01 and tot > 0.0:
            p_txt = tr("desks.caisse.unified.badge_paid")
            p_css = "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif self._total_paid > 0.01:
            p_txt = tr("desks.caisse.unified.badge_partial", rem=format_money_ltr(rem))
            p_css = "background:#FEF3C7; color:#B45309; border:1px solid #FDE68A; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        else:
            p_txt = tr("desks.caisse.unified.badge_unpaid")
            p_css = "background:#FEE2E2; color:#B91C1C; border:1px solid #FCA5A5; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        self.lbl_pay_badge.setText(p_txt)
        self.lbl_pay_badge.setStyleSheet(p_css)

        q_ord = sum(int(ln.get("quantity") or 0) for ln in self._bon_lines)
        q_disp = sum(int(ln.get("dispatched") or 0) for ln in self._bon_lines)
        st_up = str(self._order_full.get("Status") or "").upper()
        if st_up == "CANCELLED":
            s_txt = tr("desks.caisse.unified.stock_cancelled")
            s_css = "background:#F1F5F9; color:#64748B; border:1px solid #CBD5E1; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif q_ord > 0 and q_disp >= q_ord:
            s_txt = tr("desks.caisse.unified.stock_dispatched")
            s_css = "background:#CCFBF1; color:#0F766E; border:1px solid #99F6E4; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        elif q_disp > 0 or st_up == "PARTIALLY_DISPATCHED":
            s_txt = tr("desks.caisse.unified.stock_partial", disp=q_disp, tot=q_ord)
            s_css = "background:#FEF3C7; color:#B45309; border:1px solid #FDE68A; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        else:
            s_txt = tr("desks.caisse.unified.stock_pending")
            s_css = "background:#E0F2FE; color:#0369A1; border:1px solid #BAE6FD; padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
        self.lbl_stock_badge.setText(s_txt)
        self.lbl_stock_badge.setStyleSheet(s_css)

        if hasattr(self, "lbl_rev_code_badge"):
            cur_rev = str(self._order_full.get("Current_Revision_Code") or "").strip()
            if cur_rev:
                self.lbl_rev_code_badge.setText(tr("desks.revision.badge_valid", code=cur_rev))
                self.lbl_rev_code_badge.setStyleSheet(
                    "background:#FFFBEB; color:#B45309; border:1.5px solid #FDE68A; "
                    "padding:4px 10px; border-radius:10px; font-size:11.5px; font-weight:800;"
                )
                self.lbl_rev_code_badge.setVisible(True)
            else:
                self.lbl_rev_code_badge.setVisible(False)

    def _on_bon_type_changed(self, _idx: int) -> None:
        if self.read_only or not self._bonds_mgr or not hasattr(self._bonds_mgr, "convert_caisse_bon_type"):
            return
        new_key = str(self.cmb_bon_type.currentData() or "").upper()
        old_type = str(self._order_full.get("Bond_Type") or self.bon_data.get("Bond_Type") or "BON_C").upper()
        old_deliv = str(self._order_full.get("Delivery_Mode") or self.bon_data.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
        old_key = "BON_C__WITH_DELIVERY" if (old_type == "BON_C" and old_deliv == "WITH_DELIVERY") else old_type
        if not new_key or new_key == old_key:
            return
        target_bt = "BON_C" if new_key == "BON_C__WITH_DELIVERY" else new_key
        target_dm = (
            "WITH_DELIVERY" if new_key in ("BON_C__WITH_DELIVERY", "BON_LIVRAISON")
            else ("WITHOUT_DELIVERY" if new_key == "BON_C" else None)
        )
        uid = int(self.current_user.get("User_ID") or 1)
        try:
            self._bonds_mgr.convert_caisse_bon_type(
                order_id=self.order_id,
                target_bond_type=target_bt,
                cashier_user_id=uid,
                delivery_mode=target_dm,
                reason=f"Conversion via Modification Bon ({old_key} -> {new_key})",
            )
            self.has_changes = True
            self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))
            self._refresh_header_badges()

    # ------------------------------------------------------------------
    # Catalog & Line Editing
    # ------------------------------------------------------------------
    def _filter_catalog(self) -> None:
        if not hasattr(self, "cat_table"):
            return
        q = self.txt_cat_search.text().strip().lower()
        res: List[Dict[str, Any]] = []
        for p in self._catalog_items:
            if q:
                hay = " ".join([
                    str(p.get("Product_Name") or ""),
                    str(p.get("Primary_Ref") or ""),
                    str(p.get("All_Refs") or ""),
                    str(p.get("Manuf_Cat_No") or ""),
                    str(p.get("Barcode") or ""),
                    str(p.get("Split_Partner_Barcode") or ""),
                    str(p.get("Brand_Mark") or ""),
                    str(p.get("Category_Name") or ""),
                    str(p.get("Color_Finish") or ""),
                ]).lower()
                if q not in hay:
                    continue
            res.append(p)
        self._filtered_catalog = res[:80]
        self.cat_table.setRowCount(0)
        for row_idx, p in enumerate(self._filtered_catalog):
            self.cat_table.insertRow(row_idx)
            it_name = QTableWidgetItem(str(p.get("Product_Name") or ""))
            self.cat_table.setItem(row_idx, 0, it_name)

            ref_c = str(p.get("Primary_Ref") or p.get("Manuf_Cat_No") or p.get("Barcode") or "—")
            it_ref = QTableWidgetItem(ref_c)
            it_ref.setTextAlignment(Qt.AlignCenter)
            self.cat_table.setItem(row_idx, 1, it_ref)

            phys_raw = p.get("Physical_Qty") if p.get("Physical_Qty") is not None else p.get("Physical_Stock_Qty")
            phys_q = int(phys_raw or 0)
            avail = int(p.get("Available_Theoretical_Qty") if p.get("Available_Theoretical_Qty") is not None else phys_q)
            it_stk = QTableWidgetItem(str(avail))
            it_stk.setTextAlignment(Qt.AlignCenter)
            it_stk.setForeground(QColor("#15803D" if avail > 0 else ("#D97706" if phys_q > 0 else "#DC2626")))
            self.cat_table.setItem(row_idx, 2, it_stk)

            can_add = (avail > 0 or phys_q > 0) and not self.read_only
            it_add = QTableWidgetItem("+" if can_add else "—")
            it_add.setTextAlignment(Qt.AlignCenter)
            f_add = it_add.font()
            f_add.setBold(True)
            f_add.setPointSize(12)
            it_add.setFont(f_add)
            if can_add:
                it_add.setForeground(QColor("#0F766E"))
                it_add.setBackground(QColor("#CCFBF1"))
                it_add.setToolTip("إضافة المنتج إلى البون")
            else:
                it_add.setForeground(QColor("#94A3B8"))
            self.cat_table.setItem(row_idx, 3, it_add)

    def _on_catalog_cell_click(self, row: int, col: int) -> None:
        if col == 3 and not self.read_only and 0 <= row < len(self._filtered_catalog):
            self._add_product(self._filtered_catalog[row])

    def _on_catalog_double_click(self, index) -> None:
        if self.read_only:
            return
        r = index.row()
        if 0 <= r < len(self._filtered_catalog):
            self._add_product(self._filtered_catalog[r])

    def _add_product(self, prod: Dict[str, Any]) -> None:
        if self.read_only:
            return
        phys_raw = prod.get("Physical_Qty") if prod.get("Physical_Qty") is not None else prod.get("Physical_Stock_Qty")
        phys_q = int(phys_raw or 0)
        avail = int(prod.get("Available_Theoretical_Qty") if prod.get("Available_Theoretical_Qty") is not None else phys_q)
        if avail <= 0 and phys_q <= 0:
            return
        pid = int(prod.get("Product_ID") or 0)
        if pid <= 0:
            return
        for ln in self._bon_lines:
            if ln["product_id"] == pid:
                ln["quantity"] += 1
                self._rebuild_lines_table()
                return
        raw_pr = prod.get("Retail_Selling_Price_TTC") or prod.get("Unit_Price_TTC") or prod.get("Selling_Price") or 0.0
        self._bon_lines.append(
            {
                "product_id": pid,
                "name": str(prod.get("Product_Name") or f"Produit #{pid}"),
                "brand": str(prod.get("Brand_Mark") or ""),
                "color": str(prod.get("Color_Finish") or ""),
                "barcode": str(prod.get("Barcode") or ""),
                "quantity": 1,
                "dispatched": 0,
                "unit_price_ttc": float(raw_pr),
            }
        )
        self._rebuild_lines_table()

    def _rebuild_lines_table(self) -> None:
        if not hasattr(self, "lines_table"):
            return
        self.lines_table.setRowCount(0)
        bold = QFont("Segoe UI", 9, QFont.Bold)
        for idx, ln in enumerate(self._bon_lines):
            self.lines_table.insertRow(idx)
            it_n = QTableWidgetItem(ln["name"])
            it_n.setFont(bold)
            self.lines_table.setItem(idx, 0, it_n)

            if self.read_only:
                it_q = QTableWidgetItem(str(int(ln["quantity"])))
                it_q.setTextAlignment(Qt.AlignCenter)
                self.lines_table.setItem(idx, 1, it_q)
            else:
                q_wrap = QWidget(self.lines_table)
                q_lay = QHBoxLayout(q_wrap)
                q_lay.setContentsMargins(2, 2, 2, 2)
                q_lay.setSpacing(3)

                btn_minus = QPushButton("−", q_wrap)
                btn_minus.setFixedSize(28, 28)
                btn_minus.setCursor(Qt.PointingHandCursor)
                btn_minus.setStyleSheet(
                    "QPushButton { background:#F1F5F9; color:#0F172A; border:1px solid #CBD5E1; "
                    "border-radius:6px; font-size:15px; font-weight:900; padding:0; }"
                    "QPushButton:hover { background:#FEE2E2; color:#B91C1C; border-color:#FCA5A5; }"
                )

                sp_q = QSpinBox(q_wrap)
                sp_q.setButtonSymbols(QAbstractSpinBox.NoButtons)
                sp_q.setAlignment(Qt.AlignCenter)
                sp_q.setRange(1, 9999)
                sp_q.setValue(int(ln["quantity"]))
                sp_q.setFixedSize(44, 28)
                sp_q.setStyleSheet(
                    "QSpinBox { background:#FFFFFF; color:#0F172A; border:1.5px solid #0F766E; "
                    "border-radius:6px; font-size:13px; font-weight:900; padding:0 2px; }"
                )

                btn_plus = QPushButton("+", q_wrap)
                btn_plus.setFixedSize(28, 28)
                btn_plus.setCursor(Qt.PointingHandCursor)
                btn_plus.setStyleSheet(
                    "QPushButton { background:#CCFBF1; color:#0F766E; border:1px solid #5EEAD4; "
                    "border-radius:6px; font-size:15px; font-weight:900; padding:0; }"
                    "QPushButton:hover { background:#0F766E; color:#FFFFFF; }"
                )

                btn_minus.clicked.connect(lambda _=False, s=sp_q: s.setValue(max(1, s.value() - 1)))
                btn_plus.clicked.connect(lambda _=False, s=sp_q: s.setValue(min(9999, s.value() + 1)))
                sp_q.valueChanged.connect(lambda val, i=idx: self._on_qty_changed(i, val))

                q_lay.addWidget(btn_minus)
                q_lay.addWidget(sp_q)
                q_lay.addWidget(btn_plus)
                self.lines_table.setCellWidget(idx, 1, q_wrap)

            disp_q = int(ln.get("dispatched") or 0)
            it_d = QTableWidgetItem(f"{disp_q} / {int(ln['quantity'])}")
            it_d.setTextAlignment(Qt.AlignCenter)
            it_d.setForeground(QColor("#0F766E" if disp_q >= int(ln["quantity"]) else "#B45309"))
            self.lines_table.setItem(idx, 2, it_d)

            if self.read_only:
                it_p = QTableWidgetItem(format_money_ltr(float(ln["unit_price_ttc"]), currency="DA"))
                it_p.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.lines_table.setItem(idx, 3, it_p)
            else:
                sp_p = QDoubleSpinBox()
                sp_p.setButtonSymbols(QAbstractSpinBox.NoButtons)
                sp_p.setAlignment(Qt.AlignCenter)
                sp_p.setRange(0.0, 99999999.0)
                sp_p.setDecimals(2)
                sp_p.setValue(float(ln["unit_price_ttc"]))
                sp_p.setFixedHeight(30)
                sp_p.valueChanged.connect(lambda val, i=idx: self._on_price_changed(i, val))
                self.lines_table.setCellWidget(idx, 3, sp_p)

            ltot = float(ln["quantity"]) * float(ln["unit_price_ttc"])
            it_t = QTableWidgetItem(format_money_ltr(ltot, currency="DA"))
            it_t.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_t.setFont(bold)
            self.lines_table.setItem(idx, 4, it_t)

            if not self.read_only:
                btn_rm = QPushButton()
                btn_rm.setIcon(get_duotone_icon("trash", 14))
                btn_rm.setFixedSize(28, 28)
                btn_rm.setCursor(Qt.PointingHandCursor)
                btn_rm.setStyleSheet(
                    "QPushButton { background:#FEF2F2; border:1px solid #FCA5A5; border-radius:5px; }"
                    "QPushButton:hover { background:#FEE2E2; }"
                )
                btn_rm.clicked.connect(lambda _=False, i=idx: self._remove_line(i))
                wrap = QWidget()
                wl = QHBoxLayout(wrap)
                wl.setContentsMargins(2, 2, 2, 2)
                wl.setAlignment(Qt.AlignCenter)
                wl.addWidget(btn_rm)
                self.lines_table.setCellWidget(idx, 5, wrap)
        self._update_edit_totals()

    def _on_qty_changed(self, idx: int, val: int) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines[idx]["quantity"] = int(val)
            ltot = float(val) * float(self._bon_lines[idx]["unit_price_ttc"])
            it_t = self.lines_table.item(idx, 4)
            if it_t:
                it_t.setText(format_money_ltr(ltot, currency="DA"))
            disp_q = int(self._bon_lines[idx].get("dispatched") or 0)
            it_d = self.lines_table.item(idx, 2)
            if it_d:
                it_d.setText(f"{disp_q} / {int(val)}")
                it_d.setForeground(QColor("#0F766E" if disp_q >= int(val) else "#B45309"))
            self._update_edit_totals()

    def _on_price_changed(self, idx: int, val: float) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines[idx]["unit_price_ttc"] = float(val)
            ltot = float(self._bon_lines[idx]["quantity"]) * float(val)
            it_t = self.lines_table.item(idx, 4)
            if it_t:
                it_t.setText(format_money_ltr(ltot, currency="DA"))
            self._update_edit_totals()

    def _remove_line(self, idx: int) -> None:
        if 0 <= idx < len(self._bon_lines):
            self._bon_lines.pop(idx)
            self._rebuild_lines_table()

    def _update_edit_totals(self) -> None:
        if not hasattr(self, "lbl_edit_totals"):
            return
        new_tot = sum(float(ln["quantity"]) * float(ln["unit_price_ttc"]) for ln in self._bon_lines)
        rem = max(0.0, new_tot - self._total_paid)
        surplus = max(0.0, self._total_paid - new_tot)
        if surplus > 0.01:
            bal_str = tr("desks.caisse.unified.lbl_surplus_preview", amount=format_money_ltr(surplus))
        else:
            bal_str = tr("versement.products_dialog.lbl_new_rem", amount=format_money_ltr(rem))
        self.lbl_edit_totals.setText(
            f"{tr('versement.products_dialog.lbl_new_total', amount=format_money_ltr(new_tot))}   •   {bal_str}"
            + (f"   •   {tr('desks.caisse.unified.hint_empty_lines_delete')}" if not self._bon_lines and not self.read_only else "")
        )
        if hasattr(self, "btn_save_products"):
            self.btn_save_products.setEnabled(bool(self._bon_lines) and not self.read_only)

    def _save_products_changes(self) -> None:
        if self.read_only or not self._bon_lines or not self._bonds_mgr:
            return
        client_id = int(self.cmb_client.currentData() or self._order_full.get("Client_ID") or 1)
        is_deliv = self.chk_delivery.isChecked()
        bond_type = str(self._order_full.get("Bond_Type") or "BON_C")
        if not is_deliv and bond_type == "BON_LIVRAISON":
            bond_type = "BON_C"

        new_total_ttc = sum(
            float(ln.get("unit_price_ttc") or 0.0) * int(ln.get("quantity") or 0)
            for ln in self._bon_lines
        )
        # Rule: Pure additions / quantity increases do NOT require Admin authorization.
        # Removing a product, reducing quantity, lowering a price, or dropping the total DOES require Admin.
        orig_lines = self._order_full.get("lines") or []
        orig_qty_by_pid: Dict[int, int] = {}
        orig_price_by_pid: Dict[int, float] = {}
        orig_total_ttc = 0.0
        for ol in orig_lines:
            pid = int(ol.get("Product_ID") or ol.get("product_id") or 0)
            q_old = int(ol.get("Quantity_Ordered") or ol.get("quantity") or 0)
            p_old = float(ol.get("Unit_Price_TTC") or ol.get("unit_price_ttc") or 0.0)
            if pid > 0:
                orig_qty_by_pid[pid] = orig_qty_by_pid.get(pid, 0) + q_old
                if pid not in orig_price_by_pid or p_old < orig_price_by_pid[pid]:
                    orig_price_by_pid[pid] = p_old
            orig_total_ttc += q_old * p_old

        new_qty_by_pid: Dict[int, int] = {}
        new_price_by_pid: Dict[int, float] = {}
        for nl in self._bon_lines:
            pid = int(nl.get("product_id") or 0)
            q_new = int(nl.get("quantity") or 0)
            p_new = float(nl.get("unit_price_ttc") or 0.0)
            if pid > 0:
                new_qty_by_pid[pid] = new_qty_by_pid.get(pid, 0) + q_new
                if pid not in new_price_by_pid or p_new < new_price_by_pid[pid]:
                    new_price_by_pid[pid] = p_new

        has_removal = any(
            new_qty_by_pid.get(pid, 0) < q_old
            for pid, q_old in orig_qty_by_pid.items()
        )
        has_price_drop = any(
            pid in new_price_by_pid and new_price_by_pid[pid] < p_old - 0.01
            for pid, p_old in orig_price_by_pid.items()
        )
        has_total_drop = new_total_ttc < orig_total_ttc - 0.01
        needs_admin = bool(orig_lines) and (has_removal or has_price_drop or has_total_drop)

        if needs_admin:
            from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
            modal = AdminAuthModal(
                data_manager=self.data_manager,
                client_name=str(self._order_full.get("Client_Name") or ""),
                requested_amount=new_total_ttc,
                credit_limit=0.0,
                prior_debt=0.0,
                parent=self,
                window_title="Autorisation Administrateur — Retrait / Réduction",
                header_title="Validation Administrateur Requise (Retrait produit / Baisse prix)",
                amount_label="Nouveau Total TTC :",
                confirm_text="Autoriser la modification",
                show_credit_limit=False,
            )
            if modal.exec() != QDialog.Accepted:
                return
            uid = int(getattr(modal, "admin_user_id", None) or self.current_user.get("User_ID") or 1)
        else:
            uid = int(self.current_user.get("User_ID") or 1)

        items_payload = [
            {
                "product_id": int(ln["product_id"]),
                "quantity": int(ln["quantity"]),
                "unit_price_ttc": Decimal(str(ln["unit_price_ttc"])).quantize(Decimal("0.01")),
                "color": ln.get("color") or None,
            }
            for ln in self._bon_lines
        ]
        try:
            # Logical auto-conversion: if a PC (BON_C) bon is edited upward so a balance remains due,
            # it can no longer stay "Paiement Complet" (PC) -> auto-convert to PL (BON_LIVRAISON)!
            _new_rem_due = round(new_total_ttc - self._total_paid, 2)
            _auto_pc_to_pl = False
            if bond_type == "BON_C" and _new_rem_due > 0.01:
                bond_type = "BON_LIVRAISON"
                _auto_pc_to_pl = True

            _sched_type = str(self.cmb_sched_type.currentData() or "ON_CALL") if is_deliv else None
            _sched_at = (
                self.dt_sched_at.dateTime().toString("yyyy-MM-dd HH:mm:ss")
                if (is_deliv and _sched_type == "SCHEDULED")
                else None
            )
            res = self._bonds_mgr.update_sales_order_draft(
                order_id=self.order_id,
                client_id=client_id,
                bond_type=bond_type,
                items=items_payload,
                delivery_address=self.txt_deliv_addr.text().strip() or None,
                user_id=uid,
                delivery_mode="WITH_DELIVERY" if is_deliv else "WITHOUT_DELIVERY",
                delivery_cost_payer=self._order_full.get("Delivery_Cost_Payer"),
                delivery_schedule_type=_sched_type,
                delivery_requested_at=_sched_at,
                delivery_notes=self.txt_deliv_notes.text().strip() or None,
                delivery_phone=(
                    self.txt_deliv_phone.text().strip()
                    or next(
                        (
                            str(cl.get("Phone") or "").strip()
                            for cl in self._clients_list
                            if int(cl.get("Client_ID") or 0) == client_id
                        ),
                        "",
                    )
                    or None
                ),
            )
            self.has_changes = True
            surplus = float((res or {}).get("surplus") or 0.0)
            if surplus > 0.01 and hasattr(self._bonds_mgr, "record_bon_money_adjustment"):
                choice = BonMoneyChoiceDialog(
                    order_number=self._ord_num,
                    amount=surplus,
                    context_mode="SURPLUS",
                    client_name=str(self._order_full.get("Client_Name") or ""),
                    parent=self,
                )
                if choice.exec() == QDialog.Accepted and choice.chosen_action in ("REFUND_CAISSE", "CLIENT_AVOIR"):
                    self._bonds_mgr.record_bon_money_adjustment(
                        order_id=self.order_id,
                        user_id=uid,
                        action=choice.chosen_action,
                        amount=Decimal(str(surplus)).quantize(Decimal("0.01")),
                        payment_method=getattr(choice, "refund_method", "Cash") or "Cash",
                        reason=choice.reason_text or f"Surplus modif {self._ord_num}",
                    )
            # Check if client has available Portefeuille (Avoir) balance to apply automatically when total increases!
            _wallet_applied = 0.0
            if _new_rem_due > 0.01 and client_id > 0 and self.data_manager and hasattr(self.data_manager, "db"):
                try:
                    with self.data_manager.db.get_db_connection() as _wc:
                        _wcur = _wc.cursor(dictionary=True)
                        try:
                            _wcur.execute(
                                "SELECT Wallet_ID, COALESCE(Current_Balance, 0) AS Bal "
                                "FROM Client_Wallets WHERE Client_ID = %s LIMIT 1",
                                (int(client_id),),
                            )
                            _wrow = _wcur.fetchone()
                            _wbal = float((_wrow or {}).get("Bal") or 0.0)
                        finally:
                            _wcur.close()
                    if _wbal > 0.01:
                        _use_amt = round(min(_wbal, _new_rem_due), 2)
                        _ask = QMessageBox.question(
                            self,
                            "💰 رصيد Portefeuille متوفر",
                            f"لدى الزبون رصيد {_wbal:,.2f} DA في الـ Portefeuille (Avoir)!\n\n"
                            f"هل تريد خصم {_use_amt:,.2f} DA تلقائياً من رصيده لسداد البون الآن؟",
                            QMessageBox.Yes | QMessageBox.No,
                            QMessageBox.Yes,
                        )
                        if _ask == QMessageBox.Yes:
                            with self.data_manager.db.get_db_connection() as _wc2:
                                _wcur2 = _wc2.cursor()
                                try:
                                    _wcur2.execute(
                                        "UPDATE Client_Wallets SET Current_Balance = Current_Balance - %s "
                                        "WHERE Client_ID = %s AND Current_Balance >= %s",
                                        (_use_amt, int(client_id), _use_amt),
                                    )
                                    if _wcur2.rowcount > 0:
                                        _wcur2.execute(
                                            "SELECT Invoice_ID FROM Sales_Invoices WHERE Order_ID = %s ORDER BY Invoice_ID DESC LIMIT 1",
                                            (int(self.order_id),),
                                        )
                                        _inv_r = _wcur2.fetchone()
                                        _inv_id = int(_inv_r[0]) if _inv_r else None
                                        _wcur2.execute(
                                            """
                                            INSERT INTO client_payments (
                                                Client_ID, Invoice_ID, Payment_Date, Amount,
                                                Payment_Method, Reference, Notes, Created_By
                                            ) VALUES (%s, %s, CURDATE(), %s, 'Avoir / Portefeuille', %s, %s, %s)
                                            """,
                                            (
                                                int(client_id),
                                                _inv_id,
                                                _use_amt,
                                                self._ord_num,
                                                f"خصم تلقائي من Portefeuille عند تعديل البون {self._ord_num}",
                                                int(uid),
                                            ),
                                        )
                                        _left_after = round(_new_rem_due - _use_amt, 2)
                                        if _left_after <= 0.01 and _auto_pc_to_pl:
                                            _wcur2.execute(
                                                "UPDATE Sales_Orders_Theoretical SET Bond_Type = 'BON_C' WHERE Order_ID = %s",
                                                (int(self.order_id),),
                                            )
                                            _auto_pc_to_pl = False
                                        _wallet_applied = _use_amt
                                    _wc2.commit()
                                finally:
                                    _wcur2.close()
                except Exception as _w_err:
                    logger.warning("Auto wallet apply warning: %s", _w_err)

            self._reload_bon_state()
            if _auto_pc_to_pl:
                _rem_now = max(
                    0.0,
                    round(float(self._order_full.get("Total_Amount_TTC") or new_total_ttc) - self._total_paid, 2),
                )
                if _rem_now > 0.01:
                    _cur_dm = str(self._order_full.get("Delivery_Mode") or "WITHOUT_DELIVERY").upper()
                    _pc_tag = "PC+L" if _cur_dm == "WITH_DELIVERY" else "PC"
                    _box = QMessageBox(self)
                    _box.setIcon(QMessageBox.Question)
                    if is_rtl():
                        _box.setWindowTitle(f"💳 زيادة على بون {_pc_tag} — اختر طريقة التسوية")
                        _wallet_note = (
                            f"\n💰 تم خصم {_wallet_applied:,.2f} DA تلقائياً من الـ Portefeuille."
                            if _wallet_applied > 0.01 else ""
                        )
                        _box.setText(
                            f"تم حفظ الزيادة بنجاح.{_wallet_note}\n\n"
                            f"بقي فرق غير مدفوع قدره: {_rem_now:,.2f} DA\n"
                            f"كيف تريد تسوية هذا الفرق؟"
                        )
                        _btn_pay_now = _box.addButton(f"💵 {_pc_tag} — يخلص الآن", QMessageBox.AcceptRole)
                        _btn_keep_pl = _box.addButton("🚚 PL — عند التوصيل", QMessageBox.ActionRole)
                        _btn_vers = _box.addButton("🏦 V — Versement", QMessageBox.ActionRole)
                        _btn_cred = _box.addButton("📋 CR — كريدي (Admin)", QMessageBox.DestructiveRole)
                    else:
                        _box.setWindowTitle(f"💳 Ajout sur Bon {_pc_tag} — Mode de règlement ?")
                        _wallet_note = (
                            f"\n💰 {_wallet_applied:,.2f} DA déduits du Portefeuille."
                            if _wallet_applied > 0.01 else ""
                        )
                        _box.setText(
                            f"Modification enregistrée.{_wallet_note}\n\n"
                            f"Reste à payer : {_rem_now:,.2f} DA\n"
                            f"Comment régler la différence ?"
                        )
                        _btn_pay_now = _box.addButton(f"💵 {_pc_tag} — Régler maintenant", QMessageBox.AcceptRole)
                        _btn_keep_pl = _box.addButton("🚚 PL — À la livraison", QMessageBox.ActionRole)
                        _btn_vers = _box.addButton("🏦 V — Versement", QMessageBox.ActionRole)
                        _btn_cred = _box.addButton("📋 CR — Crédit (Admin)", QMessageBox.DestructiveRole)
                    _box.setDefaultButton(_btn_pay_now)
                    _box.exec()
                    _clicked = _box.clickedButton()
                    if _clicked == _btn_pay_now:
                        self._on_add_payment()
                        _rem_after = max(
                            0.0,
                            round(float(self._order_full.get("Total_Amount_TTC") or 0.0) - self._total_paid, 2),
                        )
                        if _rem_after <= 0.01 and hasattr(self._bonds_mgr, "convert_caisse_bon_type"):
                            self._bonds_mgr.convert_caisse_bon_type(
                                order_id=self.order_id,
                                target_bond_type="BON_C",
                                cashier_user_id=uid,
                                delivery_mode=_cur_dm,
                                reason=f"Règlement immédiat après ajout produit (retour {_pc_tag})",
                            )
                            self._reload_bon_state()
                            QMessageBox.information(
                                self,
                                tr("common.success"),
                                f"✅ تم تسديد الفرق بالكامل — البون بقي {_pc_tag}!"
                                if is_rtl()
                                else f"✅ Différence réglée — le bon reste en {_pc_tag} !",
                            )
                    elif _clicked == _btn_vers:
                        if hasattr(self._bonds_mgr, "convert_caisse_bon_type"):
                            self._bonds_mgr.convert_caisse_bon_type(
                                order_id=self.order_id,
                                target_bond_type="BON_VERSEMENT",
                                cashier_user_id=uid,
                                delivery_mode=_cur_dm,
                                reason="Passage en Versement (V) après ajout produit",
                            )
                        self._reload_bon_state()
                        self._on_add_payment()
                    elif _clicked == _btn_cred:
                        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
                        _cr_modal = AdminAuthModal(
                            data_manager=self.data_manager,
                            client_name=str(self._order_full.get("Client_Name") or ""),
                            requested_amount=_rem_now,
                            credit_limit=float(self._order_full.get("Credit_Limit") or 0.0),
                            prior_debt=float(self._order_full.get("Current_Debt") or 0.0),
                            parent=self,
                            window_title="Autorisation Administrateur — Conversion en Crédit (CR)",
                            header_title="Validation Administrateur Requise (Bon Crédit CR)",
                            amount_label="Montant à passer en Crédit :",
                            confirm_text="Autoriser Crédit (CR)",
                            show_credit_limit=True,
                        )
                        if _cr_modal.exec() == QDialog.Accepted:
                            _adm_uid = int(getattr(_cr_modal, "admin_user_id", None) or uid)
                            if hasattr(self._bonds_mgr, "convert_caisse_bon_type"):
                                self._bonds_mgr.convert_caisse_bon_type(
                                    order_id=self.order_id,
                                    target_bond_type="BON_CREDIT",
                                    cashier_user_id=_adm_uid,
                                    delivery_mode=_cur_dm,
                                    reason="Conversion en Crédit (CR) autorisée par Admin après ajout produit",
                                )
                            self._reload_bon_state()
                            QMessageBox.information(
                                self,
                                tr("common.success"),
                                f"✅ تم تحويل البون إلى CR (كريدي) بموافقة Admin (الباقي: {_rem_now:,.2f} DA)."
                                if is_rtl()
                                else f"✅ Bon converti en CR (Crédit) avec autorisation Admin (reste : {_rem_now:,.2f} DA).",
                            )
                        else:
                            QMessageBox.information(
                                self,
                                tr("common.warning"),
                                f"تم إلغاء تحويل الكريدي — بقي البون PL مؤقتاً (الباقي: {_rem_now:,.2f} DA)."
                                if is_rtl()
                                else f"Conversion en Crédit annulée — le bon reste en PL (reste : {_rem_now:,.2f} DA).",
                            )
                    else:
                        QMessageBox.information(
                            self,
                            tr("common.success"),
                            f"🔄 تم تحويل البون إلى PL (الباقي عند التوصيل: {_rem_now:,.2f} DA)."
                            if is_rtl()
                            else f"🔄 Bon converti en PL (reste à la livraison : {_rem_now:,.2f} DA).",
                        )
                    return

            _msg_done = tr("desks.caisse.unified.msg_saved")
            if _wallet_applied > 0.01:
                _msg_done += f"\n\n💰 تم خصم {_wallet_applied:,.2f} DA تلقائياً من Portefeuille الزبون!"
            QMessageBox.information(self, tr("common.success"), _msg_done)
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    # ------------------------------------------------------------------
    # Tab 2: Money Rendering & Actions
    # ------------------------------------------------------------------
    def _render_money_tab(self) -> None:
        if not hasattr(self, "money_table"):
            return
        tot = float(self._order_full.get("Total_Amount_TTC") or self.bon_data.get("Total_Amount_TTC") or 0.0)
        rem = max(0.0, round(tot - self._total_paid, 2))
        surplus = max(0.0, round(self._total_paid - tot, 2))

        self.lbl_m_total.setText(f"{tr('desks.caisse.recent_bons.headers.total')}\n{format_money_ltr(tot, currency='DA')}")
        self.lbl_m_paid.setText(f"{tr('desks.caisse.recent_bons.headers.paid')}\n{format_money_ltr(self._total_paid, currency='DA')}")
        if surplus > 0.01:
            self.lbl_m_balance.setText(tr("desks.caisse.unified.kpi_surplus", amount=format_money_ltr(surplus)))
            self.lbl_m_balance.setStyleSheet(
                "background:#DCFCE7; color:#15803D; border:1px solid #86EFAC; border-radius:8px; padding:10px; font-size:13.5px; font-weight:800;"
            )
        else:
            self.lbl_m_balance.setText(f"{tr('desks.caisse.recent_bons.headers.remaining')}\n{format_money_ltr(rem, currency='DA')}")
            self.lbl_m_balance.setStyleSheet(
                "background:#FEF3C7; color:#B45309; border:1px solid #FDE68A; border-radius:8px; padding:10px; font-size:13.5px; font-weight:800;"
            )

        if hasattr(self, "btn_refund_caisse"):
            self.btn_refund_caisse.setEnabled(self._total_paid > 0.01)
            self.btn_to_avoir.setEnabled(self._total_paid > 0.01)

        self.money_table.setRowCount(0)
        for row_idx, entry in enumerate(self._payments):
            self.money_table.insertRow(row_idx)
            amt = float(entry.get("amount") or 0.0)
            self.money_table.setItem(row_idx, 0, QTableWidgetItem(str(entry.get("payment_date") or "")))
            self.money_table.setItem(row_idx, 1, QTableWidgetItem(str(entry.get("entry_type") or "")))
            self.money_table.setItem(row_idx, 2, QTableWidgetItem(str(entry.get("payment_method") or "")))
            it_a = QTableWidgetItem(format_money_ltr(amt, currency="DA"))
            it_a.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            it_a.setForeground(QColor("#15803D" if amt >= 0 else "#DC2626"))
            self.money_table.setItem(row_idx, 3, it_a)
            self.money_table.setItem(row_idx, 4, QTableWidgetItem(str(entry.get("notes") or "")))

    def _on_add_payment(self) -> None:
        if self.read_only:
            return
        payload = dict(self._order_full)
        payload["Total_Paid"] = self._total_paid
        payload["Remaining_Amount"] = max(0.0, float(payload.get("Total_Amount_TTC") or 0.0) - self._total_paid)
        dlg = BonPaymentAddDialog(
            data_manager=self.data_manager,
            bon_data=payload,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted:
            self.has_changes = True
            self._reload_bon_state()

    def _on_manual_money_adjustment(self, action: str) -> None:
        if self.read_only or not self._bonds_mgr or not hasattr(self._bonds_mgr, "record_bon_money_adjustment"):
            return
        tot = float(self._order_full.get("Total_Amount_TTC") or 0.0)
        surplus = max(0.0, round(self._total_paid - tot, 2))
        default_amt = surplus if surplus > 0.01 else self._total_paid
        if default_amt <= 0.01:
            return

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(self._order_full.get("Client_Name") or ""),
            requested_amount=default_amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Retour / Remboursement d’argent",
            header_title="Validation Administrateur Requise (Remboursement / Avoir)",
            amount_label="Montant concerné :",
            confirm_text="Autoriser l’opération",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        authorized_uid = int(getattr(modal, "admin_user_id", None) or 0)

        amt_val, ok = QInputDialog.getDouble(
            self,
            tr("desks.caisse.unified.btn_refund_caisse") if action == "REFUND_CAISSE" else tr("desks.caisse.unified.btn_to_avoir"),
            tr("desks.caisse.unified.prompt_money_amount", max_amt=format_money_ltr(self._total_paid)),
            default_amt,
            0.01,
            max(default_amt, self._total_paid),
            2,
        )
        if not ok or amt_val <= 0.0:
            return
        uid = authorized_uid or int(self.current_user.get("User_ID") or 1)
        try:
            self._bonds_mgr.record_bon_money_adjustment(
                order_id=self.order_id,
                user_id=uid,
                action=action,
                amount=Decimal(str(amt_val)).quantize(Decimal("0.01")),
            )
            self.has_changes = True
            self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _on_manage_payments_dialog(self) -> None:
        dlg = BonPaymentsManageDialog(
            data_manager=self.data_manager,
            order_id=self.order_id,
            current_user=self.current_user,
            parent=self,
        )
        dlg.exec()
        if getattr(dlg, "has_changes", False):
            self.has_changes = True
            self._reload_bon_state()

    # ------------------------------------------------------------------
    # Tab 3: Complete History
    # ------------------------------------------------------------------
    def _open_history_snapshot(self, row_idx: int) -> None:
        if 0 <= row_idx < len(self._history_rows):
            h = self._history_rows[row_idx]
            cur_rev = str(self._order_full.get("Current_Revision_Code") or "").strip()
            row_rev = str(h.get("Revision_Code") or "").strip()
            is_cur = bool(cur_rev and row_rev == cur_rev)
            dlg = BonStageSnapshotDialog(h, is_current_revision=is_cur, parent=self)
            dlg.exec()

    def _render_history_tab(self) -> None:
        if not hasattr(self, "hist_table"):
            return
        cur_rev = str(self._order_full.get("Current_Revision_Code") or "").strip()
        self.hist_table.setRowCount(0)
        for row_idx, h in enumerate(self._history_rows):
            self.hist_table.insertRow(row_idx)
            dt_str = str(h.get("Created_At") or "")[:19]
            row_rev = str(h.get("Revision_Code") or "").strip()
            uname = str(h.get("User_Name") or f"User #{h.get('User_ID') or ''}")
            ev = str(h.get("Event_Type") or "")
            ev_lbl = tr(f"desks.caisse.unified.events.{ev}", default=ev)

            self.hist_table.setItem(row_idx, 0, QTableWidgetItem(dt_str))

            it_rev = QTableWidgetItem(row_rev or "—")
            it_rev.setTextAlignment(Qt.AlignCenter)
            if row_rev:
                it_rev.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
                if cur_rev and row_rev == cur_rev:
                    it_rev.setForeground(QColor("#15803D"))
                    it_rev.setToolTip(tr("desks.revision.badge_valid", code=row_rev))
                else:
                    it_rev.setForeground(QColor("#B91C1C"))
                    it_rev.setToolTip(tr("desks.revision.badge_old", code=row_rev))
            else:
                it_rev.setForeground(QColor("#94A3B8"))
            self.hist_table.setItem(row_idx, 1, it_rev)

            self.hist_table.setItem(row_idx, 2, QTableWidgetItem(uname))
            it_ev = QTableWidgetItem(ev_lbl)
            it_ev.setFont(QFont("Segoe UI", 9, QFont.Bold))
            it_ev.setForeground(QColor("#DC2626" if "CANCEL" in ev or "REFUND" in ev or "DELETE" in ev else "#0E7471"))
            self.hist_table.setItem(row_idx, 3, it_ev)
            rtl_mode = is_rtl()
            def _iso_val(raw_val: Any) -> str:
                txt = str(raw_val or "—")
                if rtl_mode and txt != "—" and any("A" <= ch <= "Z" or "a" <= ch <= "z" for ch in txt):
                    return f"\u2066{txt}\u2069"
                return txt
            self.hist_table.setItem(row_idx, 4, QTableWidgetItem(_iso_val(h.get("Old_Value"))))
            self.hist_table.setItem(row_idx, 5, QTableWidgetItem(_iso_val(h.get("New_Value"))))
            self.hist_table.setItem(row_idx, 6, QTableWidgetItem(_iso_val(h.get("Summary"))))

            btn_snap = QPushButton(tr("desks.revision.btn_view_stage"))
            btn_snap.setCursor(Qt.PointingHandCursor)
            btn_snap.setFixedHeight(28)
            btn_snap.setStyleSheet(
                "QPushButton { background:#F0FDFA; color:#0E7471; border:1px solid #99F6E4; "
                "border-radius:5px; font-size:11px; font-weight:700; padding:0 8px; }"
                "QPushButton:hover { background:#0E7471; color:#FFFFFF; }"
            )
            btn_snap.clicked.connect(lambda _=False, r=row_idx: self._open_history_snapshot(r))
            self.hist_table.setCellWidget(row_idx, 7, btn_snap)

    # ------------------------------------------------------------------
    # Footer Actions (Print, PDF, Unified Delete)
    # ------------------------------------------------------------------
    def _print_bon(self) -> None:
        from ui.widgets.appliance_desks.bon_pdf_export import print_bon_directly

        payload = dict(self._order_full)
        payload["Amount_Paid_So_Far"] = self._total_paid
        payload["Amount_Remaining_Credit"] = max(0.0, float(payload.get("Total_Amount_TTC") or 0.0) - self._total_paid)
        payload["Amount_Surplus"] = max(0.0, self._total_paid - float(payload.get("Total_Amount_TTC") or 0.0))
        print_bon_directly(self.data_manager, payload, parent_widget=self)

    def _export_pdf(self) -> None:
        from ui.widgets.appliance_desks.bon_pdf_export import export_order_bon_to_pdf

        payload = dict(self._order_full)
        payload["Amount_Paid_So_Far"] = self._total_paid
        payload["Amount_Remaining_Credit"] = max(0.0, float(payload.get("Total_Amount_TTC") or 0.0) - self._total_paid)
        payload["Amount_Surplus"] = max(0.0, self._total_paid - float(payload.get("Total_Amount_TTC") or 0.0))
        export_order_bon_to_pdf(self.data_manager, payload, parent_widget=self)

    def _open_delivery_edit_from_hub(self) -> None:
        if self.read_only or not self.data_manager:
            return
        try:
            from ui.widgets.versement.bon_delivery_edit_dialog import BonDeliveryEditDialog
            merged = dict(self.bon_data or {})
            merged.update(self._order_full or {})
            dlg = BonDeliveryEditDialog(
                data_manager=self.data_manager,
                order_data=merged,
                total_paid=self._total_paid,
                parent=self,
            )
            if dlg.exec() == QDialog.Accepted and dlg.has_changes:
                self.has_changes = True
                self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _open_retour_from_hub(self) -> None:
        if self.read_only or not self.data_manager:
            return
        try:
            from ui.widgets.appliance_desks.cashier_desk_view import BonRetourDialog
            dlg = BonRetourDialog(self.data_manager, self)
            if dlg.exec() == QDialog.Accepted:
                self.has_changes = True
                self._reload_bon_state()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))

    def _delete_bon(self) -> None:
        if self.read_only or not self._bonds_mgr:
            return

        from ui.widgets.appliance_desks.cashier_desk_view import AdminAuthModal
        tot_amt = float(self._order_full.get("Total_Amount_TTC") or self._total_paid or 0.0)
        modal = AdminAuthModal(
            data_manager=self.data_manager,
            client_name=str(self._order_full.get("Client_Name") or ""),
            requested_amount=self._total_paid if self._total_paid > 0.01 else tot_amt,
            credit_limit=0.0,
            prior_debt=0.0,
            parent=self,
            window_title="Autorisation Administrateur — Suppression / Annulation de Bon",
            header_title="Validation Administrateur Requise (Annulation / Suppression de Bon)",
            amount_label="Montant encaissé :" if self._total_paid > 0.01 else "Montant du Bon :",
            confirm_text="Autoriser l’annulation",
            show_credit_limit=False,
        )
        if modal.exec() != QDialog.Accepted:
            return
        uid = int(getattr(modal, "admin_user_id", None) or self.current_user.get("User_ID") or 1)
        money_action = "NONE"
        reason = ""
        return_condition = "GOOD"
        refund_method = "Cash"
        if self._total_paid > 0.01:
            choice = BonMoneyChoiceDialog(
                order_number=self._ord_num,
                amount=self._total_paid,
                context_mode="DELETE",
                client_name=str(self._order_full.get("Client_Name") or ""),
                parent=self,
            )
            if choice.exec() != QDialog.Accepted:
                return
            money_action = choice.chosen_action or "NONE"
            reason = choice.reason_text or ""
            return_condition = getattr(choice, "return_condition", "GOOD") or "GOOD"
            refund_method = getattr(choice, "refund_method", "Cash") or "Cash"
        else:
            confirm = QMessageBox.question(
                self,
                tr("desks.caisse.recent_bons.act_cancel_refund"),
                tr("desks.caisse.unified.confirm_delete_bon", order_num=self._ord_num),
                QMessageBox.Yes | QMessageBox.No,
            )
            if confirm != QMessageBox.Yes:
                return

        try:
            try:
                self._bonds_mgr.cancel_or_delete_bon_unified(
                    order_id=self.order_id,
                    user_id=uid,
                    money_action=money_action,
                    reason=reason or f"Suppression {self._ord_num}",
                    return_condition=return_condition,
                    refund_method=refund_method,
                )
            except TypeError:
                self._bonds_mgr.cancel_or_delete_bon_unified(
                    order_id=self.order_id,
                    user_id=uid,
                    money_action=money_action,
                    reason=reason or f"Suppression {self._ord_num}",
                )
            self.has_changes = True
            self.was_deleted = True
            self.accept()
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))
