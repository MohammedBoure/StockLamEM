# ui/widgets/inventory/tabs_batches/_ui.py
"""
بناء واجهة المستخدم: فلاتر، الجدول، شريط الأدوات السفلي
"""

from PySide6.QtWidgets import (
    QVBoxLayout, QTableWidget, QHeaderView,
    QFrame, QLabel, QLineEdit, QPushButton, QHBoxLayout,
    QGroupBox, QComboBox, QDateEdit, QCheckBox, QAbstractItemView,
    QSizePolicy
)
from PySide6.QtCore import Qt, QDate, QSize
from PySide6.QtGui import QFont, QKeySequence, QShortcut

from i18n import is_rtl, tr
from ui.icons import get_duotone_icon
from ui.widgets.flow_layout import FlowLayout
from ..location_tree_combo import LocationTreeComboBox
from ._table import BatchesVerticalHeader


def _batches_tab_qss():
    title_side = "right: 10px;" if is_rtl() else "left: 10px;"
    return f"""
        QWidget#BatchesTabRoot {{
            background-color: #ffffff;
        }}
        QGroupBox {{
            font-weight: bold;
            color: #007572;
            border: 1px solid #dcdfe6;
            border-radius: 6px;
            margin-top: 6px;
            background-color: #ffffff;
            padding-top: 14px;
        }}
        QGroupBox::title {{
            subcontrol-origin: margin;
            {title_side}
            padding: 0 6px;
            background-color: #ffffff;
            color: #007572;
        }}
        QLineEdit, QComboBox, QDateEdit {{
            background-color: #ffffff;
            border: 1px solid #ced4da;
            border-radius: 4px;
            padding: 2px 8px;
            min-height: 28px;
            height: 28px;
            font-size: 12px;
            color: #2c3e50;
        }}
        QLineEdit:focus, QComboBox:focus, QDateEdit:focus {{
            border: 1.5px solid #007572;
            background-color: #ffffff;
        }}
        QCheckBox {{
            background-color: transparent;
            font-size: 12px;
            color: #2c3e50;
        }}
        QLabel {{
            background-color: transparent;
            font-size: 12px;
            color: #2c3e50;
        }}
        QTableWidget {{
            background-color: #ffffff;
            border: 1px solid #dcdfe6;
            gridline-color: #f1f5f9;
            font-size: 12px;
            color: #2c3e50;
            selection-background-color: #e6f4f1;
            selection-color: #007572;
        }}
        QHeaderView::section {{
            background-color: #f8fafc;
            color: #2c3e50;
            font-weight: bold;
            font-size: 12px;
            border: none;
            border-bottom: 2px solid #007572;
            border-right: 1px solid #e2e8f0;
            padding: 5px 8px;
        }}
    """


def build_ui(self):
    """تهيئة كامل الواجهة بتصميم أبيض ناصع وعصري وربطها بـ self"""
    self.setStyleSheet(_batches_tab_qss())
    self.setObjectName("BatchesTabRoot")

    layout = QVBoxLayout(self)
    layout.setSpacing(6)
    layout.setContentsMargins(6, 6, 6, 6)

    layout.addWidget(_build_filter_group(self))
    layout.addWidget(_build_table(self), 1)
    layout.addWidget(_build_empty_state(self), 1)
    layout.addWidget(_build_bottom_bar(self))

    self._shortcut_f5 = QShortcut(QKeySequence(Qt.Key_F5), self)
    self._shortcut_f5.setContext(Qt.WidgetWithChildrenShortcut)
    self._shortcut_f5.activated.connect(self.load_data)

    self._shortcut_ctrl_r = QShortcut(QKeySequence("Ctrl+R"), self)
    self._shortcut_ctrl_r.setContext(Qt.WidgetWithChildrenShortcut)
    self._shortcut_ctrl_r.activated.connect(self.load_data)

    self._shortcut_esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
    self._shortcut_esc.setContext(Qt.WidgetWithChildrenShortcut)
    self._shortcut_esc.activated.connect(self.reset_filters)


# ---------------------------------------------------------------------------
# منطقة الفلاتر
# ---------------------------------------------------------------------------

def _build_filter_group(self):
    self.filter_group = QGroupBox()

    main_filter_layout = QHBoxLayout(self.filter_group)
    main_filter_layout.setContentsMargins(10, 14, 10, 10)
    main_filter_layout.setSpacing(10)

    left_layout = _build_left_filters(self)
    main_filter_layout.addLayout(left_layout, 1)

    line = QFrame()
    line.setFrameShape(QFrame.VLine)
    line.setFrameShadow(QFrame.Sunken)
    main_filter_layout.addWidget(line)

    right_layout = _build_right_filters(self)
    main_filter_layout.addLayout(right_layout, 0)

    return self.filter_group


def _build_left_filters(self):
    left_layout = QVBoxLayout()
    left_layout.setSpacing(8)

    # الصف 1: بحث نصي + موقع
    row1 = QHBoxLayout()
    row1.setSpacing(6)
    self.search_input = QLineEdit()
    self.search_input.setMinimumWidth(180)
    self.search_input.setClearButtonEnabled(True)
    self.search_input.returnPressed.connect(self.load_data)
    self.search_input.textChanged.connect(self.apply_filters_local)

    self.loc_filter = LocationTreeComboBox(self.manager.locations)
    self.loc_filter.setMinimumWidth(150)
    self.loc_filter.setVisible(False)
    self.loc_filter.currentIndexChanged.connect(self.apply_filters_local)

    row1.addWidget(self.search_input, 1)
    left_layout.addLayout(row1)

    # الصف 2: القوائم المنسدلة (تلتف تلقائياً على الشاشات الصغيرة بدون قص النص)
    row2 = FlowLayout(margin=0, h_spacing=6, v_spacing=6)

    def _configure_filter_combo(combo, min_width=130):
        combo.setMinimumWidth(min_width)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    self.combo_family = QComboBox()
    self.combo_family.addItem(tr("inventory.batches.filters.families_init"), None)
    _configure_filter_combo(self.combo_family, 130)
    self.populate_families()
    self.combo_family.currentIndexChanged.connect(self.apply_filters_local)

    self.combo_manuf = QComboBox()
    self.combo_manuf.addItem(tr("inventory.batches.filters.manufs_init"), None)
    _configure_filter_combo(self.combo_manuf, 130)
    self.populate_manufacturers()
    self.combo_manuf.currentIndexChanged.connect(self.apply_filters_local)

    self.combo_automate = QComboBox()
    self.combo_automate.addItem(tr("inventory.batches.filters.automates_init"), None)
    _configure_filter_combo(self.combo_automate, 130)
    self.populate_automates()
    self.combo_automate.currentIndexChanged.connect(self.apply_filters_local)
    self.combo_automate.setVisible(False)

    self.combo_supplier = QComboBox()
    self.combo_supplier.addItem(tr("inventory.batches.filters.suppliers_init"), None)
    _configure_filter_combo(self.combo_supplier, 135)
    self.populate_suppliers()
    self.combo_supplier.currentIndexChanged.connect(self.apply_filters_local)

    self.combo_status = QComboBox()
    from ui.icons import get_duotone_icon
    status_items = [
        ("all_pos", "inventory"),
        ("in_stock", "kpi_recovered"),
        ("low", "alert_warning"),
        ("zero", "kpi_overdue"),
        ("waste", "waste_bin"),
    ]
    for st_code, st_icon in status_items:
        self.combo_status.addItem(
            get_duotone_icon(st_icon, 15),
            tr(f"inventory.batches.filters.status_{st_code}"),
            st_code,
        )
    _configure_filter_combo(self.combo_status, 135)
    self.combo_status.setCurrentIndex(1)
    self.combo_status.currentIndexChanged.connect(self.load_data)

    row2.addWidget(self.combo_family)
    row2.addWidget(self.combo_manuf)
    row2.addWidget(self.combo_automate)
    row2.addWidget(self.combo_supplier)
    row2.addWidget(self.combo_status)
    left_layout.addLayout(row2)

    return left_layout


def _build_right_filters(self):
    right_layout = QVBoxLayout()
    right_layout.setSpacing(6)

    # فلتر تاريخ الانتهاء (مخفي حسب طلب العميل)
    exp_layout = QHBoxLayout()
    exp_layout.setSpacing(4)
    self.chk_date_filter = QCheckBox()
    self.chk_date_filter.setStyleSheet("font-weight: bold; color: #c0392b;")
    self.chk_date_filter.setChecked(False)
    self.chk_date_filter.stateChanged.connect(self.toggle_date_filter)

    self.date_from = QDateEdit(QDate.currentDate())
    self.date_from.setCalendarPopup(True)
    self.date_from.setDisplayFormat("yyyy-MM-dd")
    self.date_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    self.date_from.setEnabled(False)
    self.date_from.setFixedWidth(124)
    self.date_from.dateChanged.connect(self.apply_filters_local)

    self.date_to = QDateEdit(QDate.currentDate().addYears(1))
    self.date_to.setCalendarPopup(True)
    self.date_to.setDisplayFormat("yyyy-MM-dd")
    self.date_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    self.date_to.setEnabled(False)
    self.date_to.setFixedWidth(124)
    self.date_to.dateChanged.connect(self.apply_filters_local)

    self.lbl_exp_du = QLabel()
    self.lbl_exp_au = QLabel()
    for w in (self.chk_date_filter, self.lbl_exp_du, self.date_from, self.lbl_exp_au, self.date_to):
        w.setVisible(False)
    exp_layout.addWidget(self.chk_date_filter)
    exp_layout.addStretch()
    exp_layout.addWidget(self.lbl_exp_du)
    exp_layout.addWidget(self.date_from)
    exp_layout.addWidget(self.lbl_exp_au)
    exp_layout.addWidget(self.date_to)

    # فلتر تاريخ الدخول
    ent_layout = QHBoxLayout()
    ent_layout.setSpacing(4)
    self.chk_entry_filter = QCheckBox()
    self.chk_entry_filter.setStyleSheet("font-weight: bold; color: #2980b9;")
    self.chk_entry_filter.setChecked(False)
    self.chk_entry_filter.stateChanged.connect(self.toggle_entry_filter)

    self.date_in_from = QDateEdit(QDate.currentDate().addMonths(-1))
    self.date_in_from.setCalendarPopup(True)
    self.date_in_from.setDisplayFormat("yyyy-MM-dd")
    self.date_in_from.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    self.date_in_from.setEnabled(False)
    self.date_in_from.setFixedWidth(124)
    self.date_in_from.dateChanged.connect(self.apply_filters_local)

    self.date_in_to = QDateEdit(QDate.currentDate())
    self.date_in_to.setCalendarPopup(True)
    self.date_in_to.setDisplayFormat("yyyy-MM-dd")
    self.date_in_to.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    self.date_in_to.setEnabled(False)
    self.date_in_to.setFixedWidth(124)
    self.date_in_to.dateChanged.connect(self.apply_filters_local)

    self.lbl_ent_du = QLabel()
    self.lbl_ent_au = QLabel()

    ent_layout.addWidget(self.chk_entry_filter)
    ent_layout.addStretch()
    ent_layout.addWidget(self.lbl_ent_du)
    ent_layout.addWidget(self.date_in_from)
    ent_layout.addWidget(self.lbl_ent_au)
    ent_layout.addWidget(self.date_in_to)

    right_layout.addLayout(exp_layout)
    right_layout.addLayout(ent_layout)

    # أزرار الإجراءات
    reset_layout = QHBoxLayout()
    reset_layout.setSpacing(6)

    self.chk_reclamation = QCheckBox()
    self.chk_reclamation.setStyleSheet("font-weight: bold; color: #d35400;")
    self.chk_reclamation.setChecked(False)
    self.chk_reclamation.stateChanged.connect(self.apply_filters_local)
    reset_layout.addWidget(self.chk_reclamation)

    reset_layout.addStretch()

    self.btn_refresh = QPushButton()
    self.btn_refresh.setMinimumWidth(92)
    self.btn_refresh.setCursor(Qt.PointingHandCursor)
    self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
    self.btn_refresh.setIconSize(QSize(14, 14))
    self.btn_refresh.setStyleSheet(
        "QPushButton { background-color: #ffffff; color: #334155; font-weight: 600; border: 1px solid #cbd5e1; border-radius: 4px; padding: 4px 10px; min-height: 28px; }"
        "QPushButton:hover { background-color: #f8fafc; border-color: #94a3b8; color: #0f172a; }"
    )
    self.btn_refresh.clicked.connect(self.load_data)

    self.btn_reset = QPushButton()
    self.btn_reset.setMinimumWidth(92)
    self.btn_reset.setCursor(Qt.PointingHandCursor)
    self.btn_reset.setStyleSheet(
        "QPushButton { background-color: #ffffff; color: #475569; font-weight: 600; border: 1px solid #cbd5e1; border-radius: 4px; padding: 4px 10px; min-height: 28px; }"
        "QPushButton:hover { background-color: #f8fafc; border-color: #94a3b8; color: #0f172a; }"
    )
    self.btn_reset.clicked.connect(self.reset_filters)

    reset_layout.addWidget(self.btn_refresh)
    reset_layout.addWidget(self.btn_reset)

    self.btn_jijel_balance = QPushButton("⚖️ مقاصة جيجل")
    self.btn_jijel_balance.setCursor(Qt.PointingHandCursor)
    self.btn_jijel_balance.setStyleSheet(
        "QPushButton { background-color: #F0FDFA; color: #0F766E; font-weight: 700; border: 1.5px solid #99F6E4; border-radius: 4px; padding: 4px 10px; min-height: 28px; }"
        "QPushButton:hover { background-color: #CCFBF1; border-color: #14B8A6; }"
    )
    def _open_jijel_balance():
        from ..jijel_balance_dialog import JijelBalanceDialog
        dlg = JijelBalanceDialog(data_manager=getattr(self, "manager", None), parent=self)
        dlg.exec()
    self.btn_jijel_balance.clicked.connect(_open_jijel_balance)
    reset_layout.addWidget(self.btn_jijel_balance)

    self.btn_stock_pickups = QPushButton("📦 سحب من المخزن / جيجل")
    self.btn_stock_pickups.setCursor(Qt.PointingHandCursor)
    self.btn_stock_pickups.setToolTip(
        "إنشاء أو طباعة وصل سحب مخزون (نسختان) من مخزن بوشرقة / محل جيجل، وتأكيد الاستلام لإضافته أوتوماتيكياً في الستوك"
    )
    self.btn_stock_pickups.setStyleSheet(
        "QPushButton { background-color: #FFFBEB; color: #92400E; font-weight: 700; border: 1.5px solid #FCD34D; border-radius: 4px; padding: 4px 10px; min-height: 28px; }"
        "QPushButton:hover { background-color: #FEF3C7; border-color: #F59E0B; }"
    )
    def _open_stock_pickups():
        from ...appliance_desks.stock_pickup_dialog import StockPickupDialog
        mgr = getattr(self, "manager", None)
        uid = getattr(mgr, "current_user_id", None) if mgr is not None else None
        dlg = StockPickupDialog(parent=self, data_manager=mgr, user_id=uid)
        dlg.exec()
        if hasattr(self, "load_batches"):
            self.load_batches()
        elif hasattr(self, "refresh"):
            self.refresh()
    self.btn_stock_pickups.clicked.connect(_open_stock_pickups)
    reset_layout.addWidget(self.btn_stock_pickups)

    right_layout.addLayout(reset_layout)

    return right_layout


# ---------------------------------------------------------------------------
# الجدول
# ---------------------------------------------------------------------------

def _build_table(self):
    self.table = QTableWidget()
    self.table.setVerticalHeader(BatchesVerticalHeader(self.table))

    self.table.setColumnCount(26)
    cols = [tr(f"inventory.batches.headers.col_{i}") for i in range(26)]
    self.table.setHorizontalHeaderLabels(cols)
    for m_col in (3, 4, 5, 6, 19, 20, 21):
        hdr_it = self.table.horizontalHeaderItem(m_col)
        if hdr_it is not None:
            hdr_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    for qty_col in (1, 9, 25):
        hdr_it = self.table.horizontalHeaderItem(qty_col)
        if hdr_it is not None:
            hdr_it.setTextAlignment(Qt.AlignCenter)
    self.table.setColumnHidden(2, True)   # Unité supprimée
    self.table.setColumnHidden(3, True)   # Prix U. HT non requis
    self.table.setColumnHidden(7, True)   # N° Lot supprimé
    self.table.setColumnHidden(8, True)   # Date Exp. non requise
    self.table.setColumnHidden(9, True)   # Qté Init. supprimée
    self.table.setColumnHidden(11, True)  # Code Ext supprimé
    self.table.setColumnHidden(12, True)  # Emplacement supprimé
    self.table.setColumnHidden(15, True)  # Automate non requis
    self.table.setColumnHidden(17, True)  # Réf PO masquée (réceptions autonomes)
    self.table.setColumnHidden(23, True)  # Groupe Vente supprimé

    try:
        from ui.navigation_permissions import can_view_purchase_price
        _cur_user = getattr(self.data_manager, "current_user", None) if getattr(self, "data_manager", None) else None
        if not can_view_purchase_price(_cur_user):
            self.table.setColumnHidden(4, True)  # Prix d'Achat (réservé Admin / Stock)
            self.table.setColumnHidden(5, True)  # Valeur (DA) dérivée du Prix d'Achat
    except Exception:
        pass

    header = self.table.horizontalHeader()
    for c in range(len(cols)):
        header.setSectionResizeMode(c, QHeaderView.ResizeToContents)
    # Place Qté Dispo visually right beside Stock (Actuel) while keeping logical indices 0..24 intact
    header.moveSection(25, 2)

    self.table.setWordWrap(True)
    self.table.setSortingEnabled(False)
    self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
    self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
    self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    self.table.setAlternatingRowColors(True)
    self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
    self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    self.table.setStyleSheet("""
        QTableWidget {
            background-color: #ffffff;
            border: 1px solid #dcdfe6;
            gridline-color: #f1f5f9;
            font-size: 12px;
            color: #2c3e50;
            selection-background-color: #e6f4f1;
            selection-color: #007572;
        }
        QHeaderView::section {
            background-color: #f8fafc;
            color: #2c3e50;
            font-weight: bold;
            font-size: 12px;
            border: none;
            border-bottom: 2px solid #007572;
            border-right: 1px solid #e2e8f0;
            padding: 5px 8px;
        }
        QScrollBar:horizontal {
            border: 1px solid #cbd5e1;
            background: #f1f5f9;
            height: 18px;
            margin: 0px 22px 0px 22px;
        }
        QScrollBar::handle:horizontal {
            background: #007572;
            min-width: 40px;
            border-radius: 0px;
        }
        QScrollBar::handle:horizontal:hover {
            background: #005a57;
        }
        QScrollBar::handle:horizontal:pressed {
            background: #003d3a;
        }
        QScrollBar::add-line:horizontal {
            border: 1px solid #cbd5e1;
            background: #e2e8f0;
            width: 22px;
            subcontrol-position: right;
            subcontrol-origin: margin;
        }
        QScrollBar::sub-line:horizontal {
            border: 1px solid #cbd5e1;
            background: #e2e8f0;
            width: 22px;
            subcontrol-position: left;
            subcontrol-origin: margin;
        }
        QScrollBar::add-line:horizontal:hover, QScrollBar::sub-line:horizontal:hover {
            background: #cbd5e1;
        }
        QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
            background: #f8fafc;
        }
        QScrollBar:vertical {
            border: 1px solid #cbd5e1;
            background: #f1f5f9;
            width: 16px;
            margin: 20px 0px 20px 0px;
        }
        QScrollBar::handle:vertical {
            background: #007572;
            min-height: 35px;
            border-radius: 0px;
        }
        QScrollBar::handle:vertical:hover {
            background: #005a57;
        }
        QScrollBar::handle:vertical:pressed {
            background: #003d3a;
        }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
            border: 1px solid #cbd5e1;
            background: #e2e8f0;
            height: 20px;
        }
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
            background: #f8fafc;
        }
    """)
    self.table.setContextMenuPolicy(Qt.CustomContextMenu)
    self.table.customContextMenuRequested.connect(self.show_context_menu)

    header.setSectionsClickable(True)
    header.setSortIndicatorShown(False)
    header.sectionClicked.connect(self.on_header_clicked)

    self.table.verticalScrollBar().valueChanged.connect(self.on_scroll_value_changed)
    self.table.verticalHeader().sectionClicked.connect(self.on_vertical_header_clicked)
    self.table.cellClicked.connect(self.on_cell_clicked)
    self.table.doubleClicked.connect(self.show_batch_details)

    return self.table


def _build_empty_state(self):
    empty_frame = QFrame()
    empty_frame.setObjectName("BatchesEmptyState")
    empty_frame.setStyleSheet(
        """
        QFrame#BatchesEmptyState {
            background-color: #FFFFFF;
            border: 1px solid #DCDFE6;
            border-radius: 6px;
        }
        QFrame#BatchesEmptyState QLabel {
            border: none;
            background: transparent;
        }
        """
    )
    lay = QVBoxLayout(empty_frame)
    lay.setAlignment(Qt.AlignCenter)
    lay.setSpacing(10)

    icon_lbl = QLabel()
    icon_lbl.setAlignment(Qt.AlignCenter)
    icon_lbl.setPixmap(get_duotone_icon("inventory", 40).pixmap(40, 40))
    lay.addWidget(icon_lbl)

    self.lbl_empty_title = QLabel()
    self.lbl_empty_title.setAlignment(Qt.AlignCenter)
    self.lbl_empty_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #1E293B;")
    lay.addWidget(self.lbl_empty_title)

    self.lbl_empty_desc = QLabel()
    self.lbl_empty_desc.setAlignment(Qt.AlignCenter)
    self.lbl_empty_desc.setStyleSheet("font-size: 12px; color: #64748B;")
    lay.addWidget(self.lbl_empty_desc)

    self.btn_empty_reset = QPushButton()
    self.btn_empty_reset.setObjectName("BtnBatchesEmptyReset")
    self.btn_empty_reset.setIcon(get_duotone_icon("refresh", 16))
    self.btn_empty_reset.setIconSize(QSize(16, 16))
    self.btn_empty_reset.setFixedHeight(32)
    self.btn_empty_reset.setCursor(Qt.PointingHandCursor)
    self.btn_empty_reset.setStyleSheet(
        """
        QPushButton#BtnBatchesEmptyReset {
            background-color: #FFFFFF;
            color: #334155;
            border: 1px solid #CBD5E1;
            border-radius: 6px;
            padding: 0 14px;
            font-size: 12px;
            font-weight: 700;
        }
        QPushButton#BtnBatchesEmptyReset:hover { background-color: #F8FAFC; border-color: #94A3B8; }
        """
    )
    self.btn_empty_reset.clicked.connect(self.reset_filters)
    lay.addWidget(self.btn_empty_reset, alignment=Qt.AlignCenter)

    empty_frame.setVisible(False)
    self.batches_empty_state = empty_frame
    return empty_frame


# ---------------------------------------------------------------------------
# الشريط السفلي
# ---------------------------------------------------------------------------

def _build_bottom_bar(self):
    bottom_frame = QFrame()
    bottom_frame.setObjectName("BatchesBottomBar")
    self.bottom_frame = bottom_frame
    bottom_frame.setStyleSheet("""
        QFrame#BatchesBottomBar {
            background-color: #f8fafc;
            border-top: 1px solid #cbd5e1;
            border-radius: 0px;
        }
    """)
    bottom_layout = QVBoxLayout(bottom_frame)
    bottom_layout.setContentsMargins(10, 6, 10, 6)
    bottom_layout.setSpacing(6)

    summary_row = QHBoxLayout()
    summary_row.setContentsMargins(0, 0, 0, 0)
    summary_row.setSpacing(12)

    self.lbl_total_value = QLabel()
    self.lbl_total_value.setFont(QFont("Segoe UI", 11, QFont.Bold))
    self.lbl_total_value.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    self.lbl_total_value.setStyleSheet(
        "color: #0E7471; font-weight: 800; padding: 2px 6px; background: transparent; border: none;"
    )
    summary_row.addWidget(self.lbl_total_value)

    self.lbl_total_quantity = QLabel()
    self.lbl_total_quantity.setFont(QFont("Segoe UI", 11, QFont.Bold))
    self.lbl_total_quantity.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    self.lbl_total_quantity.setStyleSheet(
        "color: #0F172A; font-weight: 700; padding: 2px 6px; background: transparent; border: none;"
    )
    summary_row.addWidget(self.lbl_total_quantity)

    self.lbl_count_info = QLabel()
    self.lbl_count_info.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    self.lbl_count_info.setStyleSheet(
        "color: #64748B; font-weight: 600; font-size: 11.5px; margin-left: 4px;"
    )
    summary_row.addWidget(self.lbl_count_info)
    summary_row.addStretch(1)
    bottom_layout.addLayout(summary_row)

    actions_row = FlowLayout(margin=0, h_spacing=6, v_spacing=6)

    def _bar_btn(label, slot, icon_name=None, primary=False, danger=False):
        b = QPushButton(label)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedHeight(32)
        b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        if icon_name:
            b.setIcon(get_duotone_icon(icon_name, 14))
            b.setIconSize(QSize(14, 14))
        if primary:
            b.setStyleSheet(
                "QPushButton { background-color: #0E7471; color: #FFFFFF; font-weight: 700; border: none; border-radius: 5px; padding: 0 14px; font-size: 12px; }"
                "QPushButton:hover { background-color: #0A5C59; }"
            )
        elif danger:
            b.setStyleSheet(
                "QPushButton { background-color: #FFFFFF; color: #DC2626; font-weight: 600; border: 1px solid #FCA5A5; border-radius: 5px; padding: 0 11px; font-size: 12px; }"
                "QPushButton:hover { background-color: #FEF2F2; border-color: #DC2626; }"
            )
        else:
            b.setStyleSheet(
                "QPushButton { background-color: #FFFFFF; color: #334155; font-weight: 600; border: 1px solid #CBD5E1; border-radius: 5px; padding: 0 11px; font-size: 12px; }"
                "QPushButton:hover { background-color: #F1F5F9; border-color: #94A3B8; color: #0F172A; }"
            )
        b.clicked.connect(slot)
        return b

    self.btn_quick_add = _bar_btn("", self.open_quick_add, icon_name="plus_white", primary=True)
    self.btn_details = _bar_btn("", self.show_batch_details, icon_name="statement")
    self.btn_details.setObjectName("BtnBatchesDetails")
    self.btn_quick_edit = _bar_btn("", self.open_quick_edit, icon_name="edit")
    self.btn_sales_price = _bar_btn("", self.open_modify_sales_prices, icon_name="payment")
    self.btn_direct_use = _bar_btn("", self.direct_use_process, icon_name="stock_out")
    self.btn_adjust_stock = _bar_btn("", self.adjust_stock, icon_name="stock_adjust")
    self.btn_waste_batch = _bar_btn("", self.waste_batch, icon_name="trash", danger=True)
    self.btn_print_label = _bar_btn("", self.print_batch_label, icon_name="print")

    actions_row.addWidget(self.btn_quick_add)
    actions_row.addWidget(self.btn_details)
    actions_row.addWidget(self.btn_quick_edit)
    actions_row.addWidget(self.btn_sales_price)
    actions_row.addWidget(self.btn_direct_use)
    actions_row.addWidget(self.btn_adjust_stock)
    actions_row.addWidget(self.btn_waste_batch)
    actions_row.addWidget(self.btn_print_label)

    line_sep = QFrame()
    line_sep.setFrameShape(QFrame.VLine)
    line_sep.setFrameShadow(QFrame.Sunken)
    line_sep.setFixedHeight(24)
    line_sep.setStyleSheet("color: #cbd5e1;")
    actions_row.addWidget(line_sep)

    self.btn_export_excel = _bar_btn("", self.export_to_excel, icon_name="excel_doc")
    self.btn_export_pdf = _bar_btn("", self.export_to_pdf, icon_name="pdf_doc")
    actions_row.addWidget(self.btn_export_excel)
    actions_row.addWidget(self.btn_export_pdf)

    bottom_layout.addLayout(actions_row)

    return bottom_frame


def retranslate_ui(self):
    self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
    self.setStyleSheet(_batches_tab_qss())

    self.filter_group.setTitle(tr("inventory.batches.filters.group_title").replace("&&", "&").replace("&", "&&"))
    self.search_input.setPlaceholderText(tr("inventory.batches.filters.search_placeholder"))
    self.loc_filter.setPlaceholderText(tr("inventory.batches.filters.location_placeholder"))

    for combo, key in (
        (self.combo_family, "inventory.batches.filters.all_families"),
        (self.combo_manuf, "inventory.batches.filters.all_manufs"),
        (self.combo_automate, "inventory.batches.filters.all_automates"),
        (self.combo_supplier, "inventory.batches.filters.all_suppliers"),
    ):
        if combo.count() > 0 and combo.itemData(0) is None:
            combo.setItemText(0, tr(key))

    for i in range(self.combo_status.count()):
        st_code = self.combo_status.itemData(i)
        if st_code:
            self.combo_status.setItemText(i, tr(f"inventory.batches.filters.status_{st_code}"))

    self.chk_date_filter.setText(tr("inventory.batches.filters.chk_expiry"))
    self.lbl_exp_du.setText(tr("inventory.batches.filters.date_from"))
    self.lbl_exp_au.setText(tr("inventory.batches.filters.date_to"))
    self.chk_entry_filter.setText(tr("inventory.batches.filters.chk_entry"))
    self.lbl_ent_du.setText(tr("inventory.batches.filters.date_from"))
    self.lbl_ent_au.setText(tr("inventory.batches.filters.date_to"))
    self.chk_reclamation.setText(tr("inventory.batches.filters.chk_reclamation"))
    self.btn_refresh.setText(tr("inventory.batches.filters.btn_refresh"))
    self.btn_refresh.setToolTip(tr("inventory.batches.filters.btn_refresh_tip"))
    self.btn_reset.setText(tr("inventory.batches.filters.btn_reset"))
    self.btn_reset.setToolTip(tr("inventory.batches.filters.btn_reset_tip"))

    cols = [tr(f"inventory.batches.headers.col_{i}") for i in range(26)]
    self.table.setHorizontalHeaderLabels(cols)
    for m_col in (3, 4, 5, 6, 19, 20, 21):
        hdr_it = self.table.horizontalHeaderItem(m_col)
        if hdr_it is not None:
            hdr_it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
    for qty_col in (1, 9, 25):
        hdr_it = self.table.horizontalHeaderItem(qty_col)
        if hdr_it is not None:
            hdr_it.setTextAlignment(Qt.AlignCenter)

    self.lbl_empty_title.setText(tr("inventory.batches.empty.title"))
    self.lbl_empty_desc.setText(tr("inventory.batches.empty.desc"))
    self.btn_empty_reset.setText(tr("inventory.batches.empty.btn_reset"))

    self.btn_quick_add.setText(tr("inventory.batches.bottom.btn_quick_add"))
    if hasattr(self, "btn_details"):
        self.btn_details.setText(tr("inventory.batches.bottom.btn_details"))
        self.btn_details.setToolTip(tr("inventory.batches.bottom.btn_details_tip"))
    self.btn_quick_edit.setText(tr("inventory.batches.bottom.btn_edit"))
    self.btn_sales_price.setText(tr("inventory.batches.bottom.btn_sales_price"))
    self.btn_direct_use.setText(tr("inventory.batches.bottom.btn_sortie"))
    self.btn_adjust_stock.setText(tr("inventory.batches.bottom.btn_adjust"))
    self.btn_waste_batch.setText(tr("inventory.batches.bottom.btn_waste"))
    self.btn_print_label.setText(tr("inventory.batches.bottom.btn_label"))
    self.btn_export_excel.setText(tr("inventory.batches.bottom.btn_excel"))
    self.btn_export_pdf.setText(tr("inventory.batches.bottom.btn_pdf"))

    if getattr(self, "filtered_data", None):
        from ._filters import _update_total_label
        _update_total_label(self)
        self.lbl_count_info.setText(
            tr("inventory.batches.bottom.showing_count", loaded=self.loaded_count, total=len(self.filtered_data))
        )
    else:
        self.lbl_total_value.setText(tr("inventory.batches.bottom.total_value", val="0,00 DA"))
        self.lbl_total_quantity.setText(tr("inventory.batches.bottom.total_qty", qty="0"))
        self.lbl_count_info.setText(tr("inventory.batches.bottom.elements_zero"))
