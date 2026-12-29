from datetime import datetime
import qtawesome as qta
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QDateEdit, QPushButton,
    QFrame, QCompleter, QCheckBox, QMessageBox, QGridLayout, QGroupBox, QScrollArea, QWidget,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QFont

from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.widgets.procurement.reception_dialog.auto_select_widgets import (
    AutoSelectSpinBox, AutoSelectDoubleSpinBox, AutoSelectLineEdit
)
from ui.widgets.inventory.location_tree_combo import LocationTreeComboBox
from ui.theme_tokens import (
    BRAND_TEAL, STATUS_DANGER, STATUS_SUCCESS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS,
    scoped_dialog_qss,
)

class QuickAddDialog(QDialog):
    def __init__(self, manager, parent=None, batch_data=None):
        super().__init__(parent)
        self.setObjectName("QuickAddDialog")
        self.manager = manager
        self.batch_data = batch_data

        self.product_defaults = {}

        self._build_ui()
        self._apply_responsive_size()
        self._setup_connections()
        self._load_products()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        if batch_data:
            self.chk_print.setChecked(False)
            self._prefill_data()

    def _prefill_data(self):
        d = self.batch_data

        # Product
        for i in range(self.cb_product.count()):
            p = self.cb_product.itemData(i)
            if p and p['Product_ID'] == d.get('Product_ID'):
                self.cb_product.setCurrentIndex(i)
                break

        # Location
        self.cb_location.select_location_id(d.get('Location_ID'))

        # Supplier
        supp_id = d.get('Supplier_ID')
        if supp_id:
            for i in range(self.cb_supplier.count()):
                if self.cb_supplier.itemData(i) == supp_id:
                    self.cb_supplier.setCurrentIndex(i)
                    break

        # Qty
        self.inp_qty.setValue(float(d.get('Quantity_Initial', 1)))

        # Lot, Exp
        self.inp_lot.setText(d.get('Lot_Number', ''))

        exp = d.get('Expiry_Date')
        from PySide6.QtCore import QDate
        if exp and str(exp).strip() and str(exp) != 'None':
            # handle str or date obj
            if isinstance(exp, str):
                parts = exp.split('-')
                if len(parts) == 3:
                    self.inp_expiry.setDate(QDate(int(parts[0]), int(parts[1]), int(parts[2])))
            else:
                self.inp_expiry.setDate(QDate(exp.year, exp.month, exp.day))

        # Prices
        self.inp_price.setValue(float(d.get('Unit_Price_Received') or 0))
        self.inp_remise.setValue(float(d.get('Discount_Percent') or 0))
        self.cb_remise_type.setCurrentText('%')
        self.chk_tva.setChecked(float(d.get('Tax_Rate_Percent') or 0) > 0)

        self.inp_sell_price.setValue(float(d.get('Selling_Price_HT') or 0))
        self.inp_sell_price_2.setValue(float(d.get('Selling_Price_HT_2') or 0))
        self.inp_sell_price_3.setValue(float(d.get('Selling_Price_HT_3') or 0))
        self.inp_sell_price_4.setValue(float(d.get('Selling_Price_HT_4') or 0))
        self.chk_sell_tva.setChecked(float(d.get('Selling_TVA_Percent') or 0) > 0)

        self.inp_observation.setText(d.get('Batch_Observation') or d.get('Batch_Note') or '')
        raw_recl = str(d.get('Reception_Note') or '').strip()
        if raw_recl.lower().startswith('réclamation:'):
            raw_recl = raw_recl[len('réclamation:'):].strip()
        self.inp_reclamation.setText(raw_recl)
        self.inp_barcode.setText(d.get('External_Barcode') or '')
        if hasattr(self, 'inp_bl_number'):
            self.inp_bl_number.setText(d.get('BL_Number') or d.get('Supplier_BL_Ref') or '')

        self.calculate_live_item_ttc()
        self.calculate_live_sell_ttc()

        # If linked to a Bon de Réception (BR_ID), lock initial accounting values in Stock Actuel edit mode
        if d.get('BR_ID') is not None:
            lock_tip = tr("inventory.batches.quick_add.lock_tip")
            for w in (
                self.cb_product,
                self.cb_supplier,
                self.inp_qty,
                self.inp_price,
                self.inp_price_ttc,
                self.inp_remise,
                self.cb_remise_type,
                self.chk_tva,
                self.inp_bl_number,
            ):
                if w is not None:
                    w.setEnabled(False)
                    w.setToolTip(lock_tip)

    def _apply_responsive_size(self):
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            avail_w = max(520, avail.width() - 32)
            avail_h = max(400, avail.height() - 32)
        else:
            avail_w, avail_h = 1024, 720

        min_w = min(740, avail_w)
        min_h = min(440, avail_h)
        self.setMinimumSize(min_w, min_h)
        self.setMaximumSize(avail_w, avail_h)
        self.resize(min(840, avail_w), min(690, avail_h))

    def _build_ui(self):
        self.setStyleSheet(
            scoped_dialog_qss("QuickAddDialog")
            + "QDialog#QuickAddDialog QScrollArea { background-color: #FFFFFF; border: none; }"
        )
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(14, 12, 14, 12)

        self.lbl_header = QLabel()
        self.lbl_header.setFont(QFont("Arial", 14, QFont.Bold))
        self.lbl_header.setStyleSheet(f"color: {BRAND_TEAL}; padding-bottom: 4px;")
        self.lbl_header.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.lbl_header)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll_area.viewport().setStyleSheet("background-color: #FFFFFF;")

        body_widget = QWidget()
        body_widget.setStyleSheet("background-color: #FFFFFF;")
        body_layout = QVBoxLayout(body_widget)
        body_layout.setSpacing(10)
        body_layout.setContentsMargins(2, 2, 6, 4)

        # ---------------------------------------------------------
        # Product & Location Group
        # ---------------------------------------------------------
        self.grp_prod = QGroupBox()
        lay_prod = QGridLayout(self.grp_prod)
        lay_prod.setSpacing(10)

        self.cb_product = QComboBox()
        self.cb_product.setEditable(True)
        self.cb_product.setInsertPolicy(QComboBox.NoInsert)
        self.cb_product.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cb_product.setMinimumContentsLength(12)
        self.cb_product.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cb_product.setLineEdit(AutoSelectLineEdit())
        prod_completer = self.cb_product.completer()
        prod_completer.setFilterMode(Qt.MatchContains)
        prod_completer.setCaseSensitivity(Qt.CaseInsensitive)
        prod_completer.setCompletionMode(QCompleter.PopupCompletion)
        prod_completer.popup().setMinimumWidth(420)

        self.cb_location = LocationTreeComboBox(self.manager.locations)
        self.cb_supplier = QComboBox()
        self.cb_supplier.setEditable(True)
        self.cb_supplier.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cb_supplier.setMinimumContentsLength(10)
        self.cb_supplier.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.cb_supplier.completer().setFilterMode(Qt.MatchContains)
        self.cb_supplier.setLineEdit(AutoSelectLineEdit())

        self.lbl_prod = QLabel()
        self.lbl_location = QLabel()
        self.lbl_supplier = QLabel()
        self.lbl_location.setVisible(False)
        self.cb_location.setVisible(False)

        lay_prod.addWidget(self.lbl_prod, 0, 0)
        lay_prod.addWidget(self.cb_product, 0, 1, 1, 5)

        lay_prod.addWidget(self.lbl_supplier, 1, 0)
        lay_prod.addWidget(self.cb_supplier, 1, 1, 1, 5)

        lay_prod.setColumnStretch(1, 1)

        body_layout.addWidget(self.grp_prod)

        # ---------------------------------------------------------
        # Quantities & Dates Group
        # ---------------------------------------------------------
        self.grp_qty = QGroupBox()
        lay_qty = QHBoxLayout(self.grp_qty)
        lay_qty.setSpacing(12)

        self.inp_qty = AutoSelectSpinBox()
        self.inp_qty.setRange(0, 999999)
        self.inp_qty.setValue(1)

        self.inp_lot = AutoSelectLineEdit()

        self.inp_expiry = QDateEdit(QDate.currentDate().addYears(2))
        self.inp_expiry.setCalendarPopup(True)

        self.inp_barcode = AutoSelectLineEdit()

        self.lbl_qty = QLabel()
        self.lbl_lot = QLabel()
        self.lbl_lot.setVisible(False)
        self.inp_lot.setVisible(False)
        self.lbl_exp = QLabel()
        self.lbl_exp.setVisible(False)
        self.inp_expiry.setVisible(False)
        self.lbl_ext_bc = QLabel()
        self.lbl_ext_bc.setVisible(False)
        self.inp_barcode.setVisible(False)

        lay_qty.addWidget(self.lbl_qty)
        lay_qty.addWidget(self.inp_qty)
        lay_qty.addWidget(self.lbl_lot)
        lay_qty.addWidget(self.inp_lot, 1)
        lay_qty.addWidget(self.lbl_exp)
        lay_qty.addWidget(self.inp_expiry)
        lay_qty.addWidget(self.lbl_ext_bc)
        lay_qty.addWidget(self.inp_barcode, 1)
        lay_qty.addStretch(1)

        body_layout.addWidget(self.grp_qty)

        # ---------------------------------------------------------
        # Purchase Prices Group
        # ---------------------------------------------------------
        self.grp_achat = QGroupBox()
        lay_achat = QGridLayout(self.grp_achat)
        lay_achat.setSpacing(10)

        self.inp_price = AutoSelectDoubleSpinBox()
        self.inp_price.setRange(0, 99999999.99)
        self.inp_price.setDecimals(2)
        self.inp_price.setGroupSeparatorShown(True)

        self.inp_price_ttc = AutoSelectDoubleSpinBox()
        self.inp_price_ttc.setRange(0, 99999999.99)
        self.inp_price_ttc.setDecimals(2)
        self.inp_price_ttc.setGroupSeparatorShown(True)

        self.inp_remise = AutoSelectDoubleSpinBox()
        self.inp_remise.setRange(0, 99999999.99)
        self.inp_remise.setDecimals(2)

        self.cb_remise_type = QComboBox()
        self.cb_remise_type.addItems(["%", "DA"])

        self.chk_tva = QCheckBox()
        self.chk_tva.setChecked(False)
        self.chk_tva.setVisible(False)

        self.lbl_item_ttc = QLabel()
        self.lbl_item_ttc.setStyleSheet(f"color: {STATUS_DANGER}; font-weight: 700; font-size: 14px;")

        self.lbl_buy_price = QLabel()
        self.lbl_prix_ttc = QLabel()
        self.lbl_prix_ttc.setVisible(False)
        self.inp_price_ttc.setVisible(False)
        self.lbl_remise = QLabel()

        lay_achat.addWidget(self.lbl_buy_price, 0, 0)
        lay_achat.addWidget(self.inp_price, 0, 1)
        lay_achat.addWidget(self.lbl_prix_ttc, 0, 2)
        lay_achat.addWidget(self.inp_price_ttc, 0, 3)

        lay_achat.addWidget(self.lbl_remise, 1, 0)
        lay_rem = QHBoxLayout()
        lay_rem.addWidget(self.inp_remise)
        lay_rem.addWidget(self.cb_remise_type)
        lay_achat.addLayout(lay_rem, 1, 1)

        lay_achat.addWidget(self.chk_tva, 1, 2)
        lay_achat.addWidget(self.lbl_item_ttc, 1, 3, alignment=Qt.AlignRight)

        self.btn_price_history = QPushButton()
        self.btn_price_history.setCursor(Qt.PointingHandCursor)
        self.btn_price_history.setFixedHeight(30)
        self.btn_price_history.setStyleSheet(
            "QPushButton { background-color: #EFF6FF; color: #1D4ED8; "
            "border: 1.5px solid #BFDBFE; border-radius: 6px; padding: 0 12px; "
            "font-size: 11.5px; font-weight: 700; }"
            "QPushButton:hover { background-color: #DBEAFE; }"
        )
        self.btn_price_history.clicked.connect(self._show_purchase_price_history)
        lay_achat.addWidget(self.btn_price_history, 2, 0, 1, 4, alignment=Qt.AlignLeft)

        body_layout.addWidget(self.grp_achat)

        # Allow Admins and Magasinier to view purchase cost and use quick margin presets
        self._is_admin = self._check_is_admin()
        if not self._is_admin:
            self.grp_achat.setVisible(False)

        # ---------------------------------------------------------
        # Selling Prices Group
        # ---------------------------------------------------------
        self.grp_vente = QGroupBox()
        lay_vente = QGridLayout(self.grp_vente)
        lay_vente.setSpacing(10)

        self.inp_sell_price = AutoSelectDoubleSpinBox()
        self.inp_sell_price_2 = AutoSelectDoubleSpinBox()
        self.inp_sell_price_3 = AutoSelectDoubleSpinBox()
        self.inp_sell_price_4 = AutoSelectDoubleSpinBox()

        for sp in [self.inp_sell_price, self.inp_sell_price_2, self.inp_sell_price_3, self.inp_sell_price_4]:
            sp.setRange(0, 99999999.99)
            sp.setDecimals(2)
            sp.setGroupSeparatorShown(True)

        self.chk_sell_tva = QCheckBox()
        self.chk_sell_tva.setChecked(False)
        self.chk_sell_tva.setVisible(False)

        self.lbl_sell_ttc = QLabel()
        self.lbl_sell_ttc.setStyleSheet(f"color: {STATUS_SUCCESS}; font-weight: 700; font-size: 14px;")
        self.lbl_sell_ttc.setVisible(False)

        self.lbl_sell_1 = QLabel()
        self.lbl_sell_2 = QLabel()
        self.lbl_sell_3 = QLabel()
        self.lbl_sell_4 = QLabel()

        lay_vente.addWidget(self.lbl_sell_1, 0, 0)
        lay_vente.addWidget(self.inp_sell_price, 0, 1)
        lay_vente.addWidget(self.lbl_sell_2, 0, 2)
        lay_vente.addWidget(self.inp_sell_price_2, 0, 3)

        lay_vente.addWidget(self.lbl_sell_3, 1, 0)
        lay_vente.addWidget(self.inp_sell_price_3, 1, 1)
        lay_vente.addWidget(self.lbl_sell_4, 1, 2)
        lay_vente.addWidget(self.inp_sell_price_4, 1, 3)

        lay_vente.addWidget(self.chk_sell_tva, 2, 0, 1, 2)
        lay_vente.addWidget(self.lbl_sell_ttc, 2, 2, 1, 2, alignment=Qt.AlignRight)

        # 4 quick margin preset buttons (Admin-only, hidden when purchase cost is restricted)
        self.margin_presets_widget = QWidget(self.grp_vente)
        lay_margins = QHBoxLayout(self.margin_presets_widget)
        lay_margins.setContentsMargins(0, 6, 0, 0)
        lay_margins.setSpacing(8)
        self._lbl_margin_hint = QLabel()
        self._lbl_margin_hint.setStyleSheet("color: #475569; font-weight: 700; font-size: 12px;")
        lay_margins.addWidget(self._lbl_margin_hint)
        self._margin_buttons = []
        for pct in (5, 10, 15, 20):
            btn = QPushButton(f"+{pct}%")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(32)
            btn.setStyleSheet(
                "QPushButton { background-color: #F0FDFA; color: #0F766E; "
                "border: 1.5px solid #99F6E4; border-radius: 6px; padding: 0 10px; "
                "font-size: 12px; font-weight: 800; }"
                "QPushButton:hover { background-color: #CCFBF1; border-color: #14B8A6; }"
            )
            btn.clicked.connect(lambda _=False, p=pct: self._apply_margin_preset(p))
            lay_margins.addWidget(btn)
            self._margin_buttons.append((pct, btn))
        lay_margins.addStretch()
        self.margin_presets_widget.setVisible(self._is_admin)
        lay_vente.addWidget(self.margin_presets_widget, 3, 0, 1, 4)

        body_layout.addWidget(self.grp_vente)

        # ---------------------------------------------------------
        # Observation & Actions
        # ---------------------------------------------------------
        lay_obs = QHBoxLayout()
        self.inp_bl_number = AutoSelectLineEdit()
        self.inp_observation = AutoSelectLineEdit()
        self.lbl_bl = QLabel()
        self.lbl_obs = QLabel()
        lay_obs.addWidget(self.lbl_bl)
        lay_obs.addWidget(self.inp_bl_number, 1)
        lay_obs.addWidget(self.lbl_obs)
        lay_obs.addWidget(self.inp_observation, 2)
        body_layout.addLayout(lay_obs)

        lay_recl = QHBoxLayout()
        self.inp_reclamation = AutoSelectLineEdit()
        self.lbl_recl = QLabel()
        self.lbl_recl.setStyleSheet("color: #B91C1C; font-weight: 700;")
        lay_recl.addWidget(self.lbl_recl)
        lay_recl.addWidget(self.inp_reclamation, 1)
        body_layout.addLayout(lay_recl)

        self.chk_print = QCheckBox()
        self.chk_print.setChecked(True)
        self.chk_print.setStyleSheet(f"color: {BRAND_TEAL}; font-weight: 700;")
        body_layout.addWidget(self.chk_print)
        body_layout.addStretch(1)

        self.scroll_area.setWidget(body_widget)
        main_layout.addWidget(self.scroll_area, 1)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        main_layout.addWidget(line)

        btns = QHBoxLayout()
        btns.addStretch()

        self.btn_cancel = QPushButton()
        self.btn_cancel.setMinimumHeight(34)
        self.btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_add = QPushButton()
        self.btn_add.setIcon(qta.icon('fa5s.plus', color='white'))
        self.btn_add.setMinimumHeight(36)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.validate_and_accept)

        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_add)
        main_layout.addLayout(btns)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self.batch_data:
            self.setWindowTitle(tr("inventory.batches.quick_add.title_edit"))
            self.btn_add.setText(tr("inventory.batches.quick_add.btn_save"))
        else:
            self.setWindowTitle(tr("inventory.batches.quick_add.title_add"))
            self.btn_add.setText(tr("inventory.batches.quick_add.btn_add"))

        self.lbl_header.setText(tr("inventory.batches.quick_add.header_title"))
        self.grp_prod.setTitle(tr("inventory.batches.quick_add.grp_prod"))
        self.lbl_prod.setText(tr("inventory.batches.quick_add.lbl_product"))
        self.lbl_location.setText(tr("inventory.batches.quick_add.lbl_location"))
        self.lbl_supplier.setText(tr("inventory.batches.quick_add.lbl_supplier"))

        if self.cb_product.count() > 0 and self.cb_product.itemData(0) is None:
            self.cb_product.setItemText(0, tr("inventory.batches.quick_add.select_prod_item"))
        if self.cb_supplier.count() > 0 and self.cb_supplier.itemData(0) is None:
            self.cb_supplier.setItemText(0, tr("inventory.batches.quick_add.no_supplier_item"))

        self.grp_qty.setTitle(tr("inventory.batches.quick_add.grp_qty"))
        self.lbl_qty.setText(tr("inventory.batches.quick_add.lbl_qty"))
        self.lbl_lot.setText(tr("inventory.batches.quick_add.lbl_lot"))
        self.inp_lot.setPlaceholderText(tr("inventory.batches.quick_add.lot_placeholder"))
        self.lbl_exp.setText(tr("inventory.batches.quick_add.lbl_exp"))
        self.lbl_ext_bc.setText(tr("inventory.batches.quick_add.lbl_ext_bc"))
        self.inp_barcode.setPlaceholderText(tr("inventory.batches.quick_add.ext_bc_placeholder"))

        self.grp_achat.setTitle(tr("inventory.batches.quick_add.grp_buy"))
        self.lbl_buy_price.setText(tr("inventory.batches.quick_add.lbl_buy_price"))
        self.lbl_prix_ttc.setText(tr("inventory.batches.quick_add.lbl_price_ttc"))
        self.lbl_remise.setText(tr("inventory.batches.quick_add.lbl_remise"))
        self.chk_tva.setText(tr("inventory.batches.quick_add.chk_tva"))
        self.btn_price_history.setText(tr("inventory.batches.quick_add.btn_price_history"))
        self._lbl_margin_hint.setText(tr("inventory.batches.quick_add.lbl_margin_hint"))
        self.calculate_live_item_ttc()

        self.grp_vente.setTitle(tr("inventory.batches.quick_add.grp_sell"))
        self.lbl_sell_1.setText(tr("inventory.batches.quick_add.lbl_sell_1"))
        self.lbl_sell_2.setText(tr("inventory.batches.quick_add.lbl_sell_2"))
        self.lbl_sell_3.setText(tr("inventory.batches.quick_add.lbl_sell_3"))
        self.lbl_sell_4.setText(tr("inventory.batches.quick_add.lbl_sell_4"))
        self.chk_sell_tva.setText(tr("inventory.batches.quick_add.chk_sell_tva"))
        self.calculate_live_sell_ttc()

        self.lbl_bl.setText(tr("inventory.batches.quick_add.lbl_bl"))
        self.inp_bl_number.setPlaceholderText(tr("inventory.batches.quick_add.bl_placeholder"))
        self.lbl_obs.setText(tr("inventory.batches.quick_add.lbl_obs"))
        self.inp_observation.setPlaceholderText(tr("inventory.batches.quick_add.obs_placeholder"))
        self.lbl_recl.setText(tr("inventory.batches.quick_add.lbl_recl"))
        self.inp_reclamation.setPlaceholderText(tr("inventory.batches.quick_add.recl_placeholder"))
        self.chk_print.setText(tr("inventory.batches.quick_add.chk_print"))
        self.btn_cancel.setText(tr("common.cancel"))

        if self.batch_data and self.batch_data.get('BR_ID') is not None:
            lock_tip = tr("inventory.batches.quick_add.lock_tip")
            for w in (
                self.cb_product, self.cb_supplier, self.inp_qty,
                self.inp_price, self.inp_price_ttc, self.inp_remise, self.cb_remise_type,
                self.chk_tva, self.inp_bl_number,
            ):
                if w is not None:
                    w.setToolTip(lock_tip)

    def _setup_connections(self):
        self.cb_product.currentIndexChanged.connect(self.on_product_selected)

        # Calculate TTC for purchase
        self.inp_price.valueChanged.connect(lambda: self.on_price_changed('ht'))
        self.inp_price_ttc.valueChanged.connect(lambda: self.on_price_changed('ttc'))
        self.inp_remise.valueChanged.connect(self.calculate_live_item_ttc)
        self.cb_remise_type.currentIndexChanged.connect(self.calculate_live_item_ttc)
        self.chk_tva.toggled.connect(self.calculate_live_item_ttc)
        self.inp_qty.valueChanged.connect(self.calculate_live_item_ttc)

        # Calculate TTC for sell
        self.inp_sell_price.valueChanged.connect(self.calculate_live_sell_ttc)
        self.chk_sell_tva.toggled.connect(self.calculate_live_sell_ttc)

    def _load_products(self):
        all_products = self.manager.products.get_all_products()
        self.cb_product.addItem(tr("inventory.batches.quick_add.select_prod_item"), None)
        for p in all_products:
            if str(p.get('Split_Role') or '').upper() == 'EXT' and p.get('Split_Partner_ID'):
                continue
            display_name = str(p.get('Split_Base_Name') or p.get('Product_Name') or '').strip()
            brand = p.get('Manuf_Name') or "---"
            ref = p.get('All_Refs') or p.get('Primary_Ref') or p.get('Manuf_Cat_No') or p.get('Reference') or p.get('Product_Code') or p.get('Barcode') or "---"
            partner_bc = str(p.get('Split_Partner_Barcode') or '').strip()
            bc_extra = f" | {partner_bc}" if partner_bc else ""
            item_payload = dict(p)
            item_payload['Product_Name'] = display_name
            self.cb_product.addItem(f"{display_name}  |  {tr('inventory.batches.headers.col_24')}: {ref}{bc_extra}  ({brand})", item_payload)

        # Load Suppliers
        self.cb_supplier.addItem(tr("inventory.batches.quick_add.no_supplier_item"), None)
        try:
            conn = self.manager.db.get_raw_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT Supplier_ID, Supplier_Name FROM Suppliers WHERE Deleted_At IS NULL ORDER BY Supplier_Name")
            for row in cursor.fetchall():
                self.cb_supplier.addItem(row['Supplier_Name'], row['Supplier_ID'])
            conn.close()
        except:
            pass

    def on_product_selected(self):
        p = self.cb_product.currentData()

        if not p:
            self.inp_price.setValue(0)
            self.inp_sell_price.setValue(0)
            return

        self.chk_tva.setChecked(False)
        self.chk_sell_tva.setChecked(False)

        self.inp_sell_price.setValue(float(p.get('Default_Selling_Price_HT', 0)))

        # Suggest the last known non-zero purchase price for this product so it's never left at 0 by mistake
        try:
            pid = int(p.get('Product_ID') or 0)
            if pid > 0 and self.inp_price.value() <= 0 and hasattr(self.manager, "db"):
                db_obj = getattr(self.manager, "db", None)
                if db_obj and hasattr(db_obj, "get_db_connection"):
                    with db_obj.get_db_connection() as conn:
                        cur = conn.cursor()
                        cur.execute(
                            "SELECT Unit_Price_Received FROM Inventory_Batches "
                            "WHERE Product_ID = %s AND Unit_Price_Received > 0 "
                            "ORDER BY Batch_ID DESC LIMIT 1",
                            (pid,),
                        )
                        row = cur.fetchone()
                        if row and row[0] is not None and float(row[0]) > 0:
                            self.inp_price.setValue(float(row[0]))
        except Exception:
            pass

        self.calculate_live_item_ttc()
        self.calculate_live_sell_ttc()

    def on_price_changed(self, source='ht'):
        if not self.cb_product.currentData(): return
        self.inp_price.blockSignals(True)
        self.inp_price_ttc.blockSignals(True)

        tva = 1.19 if self.chk_tva.isChecked() else 1.0
        if source == 'ht':
            ht = self.inp_price.value()
            self.inp_price_ttc.setValue(ht * tva)
        else:
            ttc = self.inp_price_ttc.value()
            self.inp_price.setValue(ttc / tva)

        self.inp_price.blockSignals(False)
        self.inp_price_ttc.blockSignals(False)
        self.calculate_live_item_ttc()

    def calculate_live_item_ttc(self):
        ht = self.inp_price.value()
        remise = self.inp_remise.value()

        if self.cb_remise_type.currentText() == '%':
            ht = ht * (1 - remise / 100.0)
        else:
            ht = ht - remise

        if ht < 0: ht = 0

        tva = 1.19 if self.chk_tva.isChecked() else 1.0
        ttc = ht * tva
        qty = self.inp_qty.value()

        total = ttc * qty

        self.lbl_item_ttc.setText(tr("inventory.batches.quick_add.total_ttc_fmt", total=format_money(total)))
        self._refresh_margin_buttons()

    def _check_is_admin(self) -> bool:
        for obj in (self.manager, getattr(self.manager, "db", None), self.parent()):
            if obj is None:
                continue
            cu = getattr(obj, "current_user", None)
            if isinstance(cu, dict):
                role = str(cu.get("Role") or "").strip().lower()
                if role:
                    return role in (
                        "admin",
                        "superadmin",
                        "administrator",
                        "manager",
                        "magasinier",
                        "storekeeper",
                        "stock",
                    )
        # Default safe: allow only if no user context is attached (standalone tool)
        return True

    def _get_effective_unit_cost(self) -> float:
        ht = float(self.inp_price.value() or 0.0)
        remise = float(self.inp_remise.value() or 0.0)
        if self.cb_remise_type.currentText() == '%':
            ht = ht * (1.0 - remise / 100.0)
        else:
            ht = ht - remise
        if ht < 0:
            ht = 0.0
        tva = 1.19 if self.chk_tva.isChecked() else 1.0
        return ht * tva

    @staticmethod
    def _round_nice_da(value: float) -> float:
        if value <= 0:
            return 0.0
        step = 100.0 if value >= 1000.0 else 10.0
        return float(round(value / step) * step)

    def _refresh_margin_buttons(self) -> None:
        if not hasattr(self, "_margin_buttons"):
            return
        cost = self._get_effective_unit_cost()
        for pct, btn in self._margin_buttons:
            if cost > 0:
                suggested = self._round_nice_da(cost * (1.0 + pct / 100.0))
                btn.setText(f"+{pct}%  •  {format_money(suggested)} DA")
                btn.setEnabled(True)
            else:
                btn.setText(f"+{pct}%")
                btn.setEnabled(False)

    def _apply_margin_preset(self, pct: int) -> None:
        cost = self._get_effective_unit_cost()
        if cost <= 0:
            return
        suggested = self._round_nice_da(cost * (1.0 + pct / 100.0))
        self.inp_sell_price.setValue(suggested)
        self.calculate_live_sell_ttc()

    def _show_purchase_price_history(self) -> None:
        p = self.cb_product.currentData()
        if not p:
            QMessageBox.information(
                self,
                tr("inventory.batches.price_history.title"),
                tr("inventory.batches.price_history.msg_select_product"),
            )
            return
        pid = int(p.get("Product_ID") or 0)
        pname = str(p.get("Product_Name") or f"#{pid}")
        db_obj = getattr(self.manager, "db", None)
        if not db_obj or not hasattr(db_obj, "get_db_connection"):
            return

        rows = []
        try:
            with db_obj.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    """
                    SELECT b.Batch_ID, b.Created_At, b.Quantity_Initial, b.Quantity_Current,
                           COALESCE(b.Unit_Price_Received, 0) AS Unit_Price,
                           COALESCE(b.BL_Number, '') AS BL_Number,
                           COALESCE(s.Supplier_Name, '—') AS Supplier_Name
                    FROM Inventory_Batches b
                    LEFT JOIN Suppliers s ON b.Supplier_ID = s.Supplier_ID
                    WHERE b.Product_ID = %s
                    ORDER BY b.Batch_ID ASC
                    """,
                    (pid,),
                )
                rows = cur.fetchall() or []
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), tr("inventory.batches.price_history.msg_load_error", error=err))
            return

        if not rows:
            QMessageBox.information(
                self,
                tr("inventory.batches.price_history.title"),
                tr("inventory.batches.price_history.msg_no_batches", name=pname),
            )
            return

        from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem

        # Compute price delta compared to previous batch (chronological order)
        enriched = []
        prev_price = None
        valid_prices = []
        for r in rows:
            pr = float(r.get("Unit_Price") or 0.0)
            delta = (pr - prev_price) if (prev_price is not None and pr > 0 and prev_price > 0) else None
            if pr > 0:
                prev_price = pr
                valid_prices.append(pr)
            enriched.append((r, pr, delta))
        enriched.reverse()  # Show newest first

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("inventory.batches.price_history.window_title", name=pname))
        dlg.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        dlg.resize(780, 440)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        lbl_head = QLabel(tr("inventory.batches.price_history.header_fmt", name=pname, count=len(enriched)))
        lbl_head.setStyleSheet("font-size: 14px; color: #0F172A;")
        lay.addWidget(lbl_head)

        tbl = QTableWidget(len(enriched), 6)
        tbl.setHorizontalHeaderLabels([
            tr("inventory.batches.price_history.col_date"),
            tr("inventory.batches.price_history.col_supplier"),
            tr("inventory.batches.price_history.col_bl"),
            tr("inventory.batches.price_history.col_qty"),
            tr("inventory.batches.price_history.col_price"),
            tr("inventory.batches.price_history.col_delta"),
        ])
        tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectRows)
        tbl.verticalHeader().setVisible(False)
        tbl.setAlternatingRowColors(True)
        hdr = tbl.horizontalHeader()
        for col_i in range(6):
            hdr.setSectionResizeMode(col_i, QHeaderView.Stretch if col_i == 1 else QHeaderView.ResizeToContents)

        for i, (r, pr, delta) in enumerate(enriched):
            tbl.setItem(i, 0, QTableWidgetItem(str(r.get("Created_At") or "")[:16]))
            tbl.setItem(i, 1, QTableWidgetItem(str(r.get("Supplier_Name") or "—")))
            tbl.setItem(i, 2, QTableWidgetItem(str(r.get("BL_Number") or "—")))
            q_init = r.get("Quantity_Initial") or 0
            q_cur = r.get("Quantity_Current") or 0
            it_q = QTableWidgetItem(f"{q_init} / {q_cur}")
            it_q.setTextAlignment(Qt.AlignCenter)
            tbl.setItem(i, 3, it_q)
            it_p = QTableWidgetItem(f"{format_money(pr)} DA" if pr > 0 else tr("inventory.batches.price_history.free_price"))
            it_p.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tbl.setItem(i, 4, it_p)
            if delta is None or abs(delta) < 0.01:
                it_d = QTableWidgetItem("—")
            elif delta > 0:
                it_d = QTableWidgetItem(f"+{format_money(delta)} DA ↑")
                it_d.setForeground(Qt.red)
            else:
                it_d = QTableWidgetItem(f"-{format_money(abs(delta))} DA ↓")
                it_d.setForeground(Qt.darkGreen)
            it_d.setTextAlignment(Qt.AlignCenter)
            tbl.setItem(i, 5, it_d)

        lay.addWidget(tbl, 1)

        if valid_prices:
            lbl_sum = QLabel(
                tr(
                    "inventory.batches.price_history.summary_fmt",
                    min_p=format_money(min(valid_prices)),
                    last_p=format_money(valid_prices[-1]),
                    max_p=format_money(max(valid_prices)),
                )
            )
            lbl_sum.setStyleSheet("font-size: 12.5px; color: #334155; padding: 6px; background: #F1F5F9; border-radius: 6px;")
            lay.addWidget(lbl_sum)

        btn_ok = QPushButton(tr("common.close"))
        btn_ok.setFixedHeight(32)
        btn_ok.clicked.connect(dlg.accept)
        lay.addWidget(btn_ok, alignment=Qt.AlignLeft if is_rtl() else Qt.AlignRight)
        dlg.exec()

    def calculate_live_sell_ttc(self):
        ht = self.inp_sell_price.value()
        tva = 1.19 if self.chk_sell_tva.isChecked() else 1.0
        ttc = ht * tva
        self.lbl_sell_ttc.setText(tr("inventory.batches.quick_add.sell_ttc_fmt", ttc=format_money(ttc)))

    def validate_and_accept(self):
        p_data = self.cb_product.currentData()
        loc_id = self.cb_location.get_current_location_id()
        supplier_id = self.cb_supplier.currentData()
        lot_number = self.inp_lot.text().strip()
        qty = self.inp_qty.value()
        buy_price = self.inp_price.value()
        sell_price = self.inp_sell_price.value()

        if not p_data:
            QMessageBox.warning(self, tr("inventory.batches.quick_add.incomplete_title"), tr("inventory.batches.quick_add.val_product"))
            self.cb_product.setFocus()
            return

        if not supplier_id:
            QMessageBox.warning(self, tr("inventory.batches.quick_add.incomplete_title"), tr("inventory.batches.quick_add.val_supplier"))
            self.cb_supplier.setFocus()
            return

        if qty <= 0:
            QMessageBox.warning(self, tr("inventory.batches.quick_add.incomplete_title"), tr("inventory.batches.quick_add.val_qty"))
            self.inp_qty.setFocus()
            return

        if self._is_admin and buy_price <= 0:
            QMessageBox.warning(self, tr("inventory.batches.quick_add.incomplete_title"), tr("inventory.batches.quick_add.val_buy_price"))
            self.inp_price.setFocus()
            return

        if sell_price <= 0:
            QMessageBox.warning(self, tr("inventory.batches.quick_add.incomplete_title"), tr("inventory.batches.quick_add.val_sell_price"))
            self.inp_sell_price.setFocus()
            return

        self.accept()

    def get_data(self):
        p_data = self.cb_product.currentData()
        effective_qty = self.inp_qty.value()

        remise = self.inp_remise.value()
        if self.cb_remise_type.currentText() == 'DA':
            # convert DA to percentage relative to price
            base_price = self.inp_price.value()
            discount_pct = (remise / base_price * 100) if base_price > 0 else 0
        else:
            discount_pct = remise

        chosen_color = str((self.batch_data or {}).get('Color_Finish') or '').strip()

        raw_lot = self.inp_lot.text().strip()
        if not raw_lot or raw_lot.upper() in ("N/A", "NONE", "NULL"):
            raw_lot = f"LOT-{datetime.now().strftime('%y%m%d%H%M%S')}"

        return {
            'Product_ID': p_data['Product_ID'],
            'Product_Name': p_data['Product_Name'],
            'Location_ID': (self.batch_data or {}).get('Location_ID') or self.cb_location.get_current_location_id(),
            'Ref_Code': str((self.batch_data or {}).get('Ref_Code') or p_data.get('Primary_Ref') or p_data.get('Manuf_Cat_No') or '').strip(),
            'Color_Finish': chosen_color,
            'Quantity': effective_qty,
            'Lot_Number': raw_lot,
            'Expiry_Date': None,
            'Unit_Price_HT': self.inp_price.value(),
            'Discount_Percent': discount_pct,
            'Tax_Rate_Percent': 0.0,

            'Selling_Price_HT': self.inp_sell_price.value(),
            'Selling_Price_HT_2': self.inp_sell_price_2.value(),
            'Selling_Price_HT_3': self.inp_sell_price_3.value(),
            'Selling_Price_HT_4': self.inp_sell_price_4.value(),
            'Selling_TVA_Percent': 0.0,

            'Batch_Note': self.inp_observation.text().strip(),
            'Reclamation_Note': self.inp_reclamation.text().strip(),
            'BL_Number': self.inp_bl_number.text().strip(),
            'External_Barcode': self.inp_barcode.text().strip(),

            'Supplier_ID': self.cb_supplier.currentData(),
            'Print_Label': self.chk_print.isChecked(),
        }
