# ui/widgets/settings/receipt_visual_editor.py

import copy
import io
import logging
import shiboken6
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox, QFormLayout, 
    QComboBox, QPushButton, QLineEdit, QLabel, QCheckBox,
    QScrollArea, QSpinBox, QSplitter, QDoubleSpinBox, QTextEdit, QFileDialog
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QImage
from branding import get_logo_path
from .receipt_config import merge_receipt_config
import barcode
from barcode.writer import ImageWriter
from datetime import datetime
from i18n import get_translator, is_rtl, tr
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError as e:
    logging.error(f"Missing PIL: {e}")

class ReceiptVisualEditor(QWidget):
    def __init__(self, data_manager, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        
        self.zoom_factor = 1.0
        self._templates_loaded = False
        self._initial_load_scheduled = False
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(200)
        self.preview_timer.timeout.connect(self.generate_preview)
        
        self.load_config()
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self._initial_load_scheduled = True
            self.load_templates()
            self.trigger_preview()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_load_scheduled:
            self._initial_load_scheduled = True
            if is_sync_test_mode():
                self._start_initial_load()
            else:
                QTimer.singleShot(0, self._start_initial_load)

    def _start_initial_load(self):
        if not shiboken6.isValid(self):
            return
        self.load_templates()

    def load_config(self):
        # Default receipt config
        self.receipt_config = {
            "paper_width_mm": 80.0,
            "dpi": 203,
            "header": {
                "show": True,
                "text": "Nom Entreprise\nAdresse\nTel: 000000000",
                "align": "center",
                "size": 16
            },
            "logo": {
                "show": True,
                "path": "",
                "max_width_mm": 42.0,
                "max_height_mm": 18.0,
                "align": "center"
            },
            "font": {
                "family": "Segoe UI",
                "regular_path": "",
                "bold_path": ""
            },
            "info": {
                "show_date": True,
                "show_client": True,
                "show_cashier": True,
                "size": 12
            },
            "table": {
                "size": 12,
                "show_header": True,
                "show_unit_price": True,
                "show_price_before": True,
                "show_discount": True,
                "show_tva": True
            },
            "totals": {
                "size": 14,
                "bold": True
            },
            "footer": {
                "show": True,
                "text": "Merci pour votre visite!",
                "align": "center",
                "size": 14
            },
            "barcode": {
                "show": True,
                "height_mm": 10.0,
                "size": 12
            }
        }

        # Keep a clean schema baseline so legacy database templates can be
        # normalized without inheriting values from a previously selected
        # template.
        self._receipt_config_defaults = merge_receipt_config(self.receipt_config, {})
        
        saved = {}
        if self.data_manager and hasattr(self.data_manager, 'config'):
            saved = self.data_manager.config.get("receipt_settings", {})
        if not saved and self.data_manager and hasattr(self.data_manager, 'printer'):
            saved = self.data_manager.printer.config.get("receipt_settings", {})
        self.receipt_config = merge_receipt_config(self.receipt_config, saved)

    def save_config(self):
        if self.data_manager and hasattr(self.data_manager, 'config'):
            self.data_manager.config["receipt_settings"] = self.receipt_config
        if self.data_manager and hasattr(self.data_manager, 'printer'):
            self.data_manager.printer.config["receipt_settings"] = self.receipt_config
            if self.cmb_template.currentText():
                self.data_manager.printer.config["active_receipt_template"] = self.cmb_template.currentText()

    def trigger_preview(self, *args):
        self.preview_timer.start()

    def zoom_in(self): 
        self.zoom_factor += 0.2
        self.generate_preview()
        
    def zoom_out(self): 
        if self.zoom_factor > 0.4: 
            self.zoom_factor -= 0.2
            self.generate_preview()
            
    def zoom_reset(self): 
        self.zoom_factor = 1.0
        self.generate_preview()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        self.splitter = QSplitter(Qt.Horizontal) 
        main_layout.addWidget(self.splitter)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        form_layout = QVBoxLayout(content)

        # 0. Template Management
        self.grp_tpl = QGroupBox()
        v_tpl = QVBoxLayout(self.grp_tpl)
        
        h_combo = QHBoxLayout()
        self.cmb_template = QComboBox()
        self.cmb_template.currentTextChanged.connect(self.on_template_changed)
        self.lbl_current_tpl = QLabel()
        h_combo.addWidget(self.lbl_current_tpl)
        h_combo.addWidget(self.cmb_template, 1)
        
        h_btn = QHBoxLayout()
        self.btn_tpl_new = QPushButton()
        self.btn_tpl_save = QPushButton()
        self.btn_tpl_ren = QPushButton()
        self.btn_tpl_del = QPushButton()
        
        self.btn_tpl_new.clicked.connect(self.new_template)
        self.btn_tpl_save.clicked.connect(self.save_template)
        self.btn_tpl_ren.clicked.connect(self.rename_template)
        self.btn_tpl_del.clicked.connect(self.delete_template)
        
        h_btn.addWidget(self.btn_tpl_new)
        h_btn.addWidget(self.btn_tpl_save)
        h_btn.addWidget(self.btn_tpl_ren)
        h_btn.addWidget(self.btn_tpl_del)
        
        v_tpl.addLayout(h_combo)
        v_tpl.addLayout(h_btn)
        form_layout.addWidget(self.grp_tpl)

        # 1. Dimensions
        self._form_label_bindings = []
        self.grp_gen = QGroupBox()
        self.f_gen = QFormLayout(self.grp_gen)
        self.cmb_width = QComboBox()
        self.cmb_width.addItems(["80mm", "58mm"])
        if self.receipt_config["paper_width_mm"] == 58.0:
            self.cmb_width.setCurrentText("58mm")
        else:
            self.cmb_width.setCurrentText("80mm")
        self.cmb_width.currentTextChanged.connect(self.update_config_from_ui)
        lbl_pw = QLabel()
        self.f_gen.addRow(lbl_pw, self.cmb_width)
        self._form_label_bindings.append((lbl_pw, "settings.receipt_editor.paper_width"))
        form_layout.addWidget(self.grp_gen)

        # 2. Logo and visual style
        self.grp_logo = QGroupBox()
        v_logo = QVBoxLayout(self.grp_logo)
        self.chk_logo = QCheckBox()
        self.chk_logo.setChecked(self.receipt_config["logo"].get("show", True))
        self.chk_logo.stateChanged.connect(self.update_config_from_ui)

        logo_path_layout = QHBoxLayout()
        self.txt_logo_path = QLineEdit(self.receipt_config["logo"].get("path", ""))
        self.txt_logo_path.textChanged.connect(self.update_config_from_ui)
        self.btn_logo = QPushButton()
        self.btn_logo.clicked.connect(self.choose_logo)
        logo_path_layout.addWidget(self.txt_logo_path, 1)
        logo_path_layout.addWidget(self.btn_logo)

        self.logo_options = QFormLayout()
        self.sp_logo_w = QDoubleSpinBox(); self.sp_logo_w.setRange(10, 70); self.sp_logo_w.setSuffix(" mm")
        self.sp_logo_w.setValue(self.receipt_config["logo"].get("max_width_mm", 42.0))
        self.sp_logo_w.valueChanged.connect(self.update_config_from_ui)
        self.sp_logo_h = QDoubleSpinBox(); self.sp_logo_h.setRange(5, 40); self.sp_logo_h.setSuffix(" mm")
        self.sp_logo_h.setValue(self.receipt_config["logo"].get("max_height_mm", 18.0))
        self.sp_logo_h.valueChanged.connect(self.update_config_from_ui)
        self.cmb_logo_al = QComboBox(); self.cmb_logo_al.addItems(["left", "center", "right"])
        self.cmb_logo_al.setCurrentText(self.receipt_config["logo"].get("align", "center"))
        self.cmb_logo_al.currentTextChanged.connect(self.update_config_from_ui)
        for field, key in (
            (logo_path_layout, "settings.receipt_editor.logo_file"),
            (self.sp_logo_w, "settings.receipt_editor.logo_max_w"),
            (self.sp_logo_h, "settings.receipt_editor.logo_max_h"),
            (self.cmb_logo_al, "settings.receipt_editor.align_label"),
        ):
            lbl = QLabel()
            self.logo_options.addRow(lbl, field)
            self._form_label_bindings.append((lbl, key))
        self._logo_path_layout = logo_path_layout

        self.style_options = QFormLayout()
        self.cmb_font = QComboBox(); self.cmb_font.addItems(["Segoe UI", "Arial", "Calibri", "Tahoma"])
        self.cmb_font.setCurrentText(self.receipt_config["font"].get("family", "Segoe UI"))
        self.cmb_font.currentTextChanged.connect(self.update_config_from_ui)
        lbl_font = QLabel()
        self.style_options.addRow(lbl_font, self.cmb_font)
        self._form_label_bindings.append((lbl_font, "settings.receipt_editor.font_label"))
        v_logo.addWidget(self.chk_logo)
        v_logo.addLayout(self.logo_options)
        v_logo.addLayout(self.style_options)
        form_layout.addWidget(self.grp_logo)

        # 3. Product detail visibility and sizing
        self.grp_items = QGroupBox()
        self.f_items = QFormLayout(self.grp_items)
        self.sp_table_sz = QSpinBox(); self.sp_table_sz.setRange(9, 28)
        self.sp_table_sz.setValue(self.receipt_config["table"].get("size", 13))
        self.sp_table_sz.valueChanged.connect(self.update_config_from_ui)
        self.chk_table_header = QCheckBox()
        self.chk_table_header.setChecked(self.receipt_config["table"].get("show_header", True))
        self.chk_table_header.stateChanged.connect(self.update_config_from_ui)
        self.chk_unit_price = QCheckBox()
        self.chk_unit_price.setChecked(self.receipt_config["table"].get("show_unit_price", True))
        self.chk_unit_price.stateChanged.connect(self.update_config_from_ui)
        self.chk_price_before = QCheckBox()
        self.chk_price_before.setChecked(self.receipt_config["table"].get("show_price_before", True))
        self.chk_price_before.stateChanged.connect(self.update_config_from_ui)
        self.chk_line_discount = QCheckBox()
        self.chk_line_discount.setChecked(self.receipt_config["table"].get("show_discount", True))
        self.chk_line_discount.stateChanged.connect(self.update_config_from_ui)
        self.chk_line_tva = QCheckBox()
        self.chk_line_tva.setChecked(self.receipt_config["table"].get("show_tva", True))
        self.chk_line_tva.stateChanged.connect(self.update_config_from_ui)
        self.sp_total_sz = QSpinBox(); self.sp_total_sz.setRange(12, 32)
        self.sp_total_sz.setValue(self.receipt_config["totals"].get("size", 18))
        self.sp_total_sz.valueChanged.connect(self.update_config_from_ui)
        self.chk_total_bold = QCheckBox()
        self.chk_total_bold.setChecked(self.receipt_config["totals"].get("bold", True))
        self.chk_total_bold.stateChanged.connect(self.update_config_from_ui)
        lbl_rows_sz = QLabel()
        self.f_items.addRow(lbl_rows_sz, self.sp_table_sz)
        self._form_label_bindings.append((lbl_rows_sz, "settings.receipt_editor.rows_size"))
        self.f_items.addRow(self.chk_table_header)
        self.f_items.addRow(self.chk_unit_price)
        self.f_items.addRow(self.chk_price_before)
        self.f_items.addRow(self.chk_line_discount)
        self.f_items.addRow(self.chk_line_tva)
        lbl_tot_sz = QLabel()
        self.f_items.addRow(lbl_tot_sz, self.sp_total_sz)
        self._form_label_bindings.append((lbl_tot_sz, "settings.receipt_editor.total_size"))
        self.f_items.addRow(self.chk_total_bold)
        form_layout.addWidget(self.grp_items)

        # 2. En-tête (Header)
        self.grp_header = QGroupBox()
        v_head = QVBoxLayout(self.grp_header)
        self.chk_head = QCheckBox()
        self.chk_head.setChecked(self.receipt_config["header"]["show"])
        self.chk_head.stateChanged.connect(self.update_config_from_ui)
        self.txt_head = QTextEdit(self.receipt_config["header"]["text"])
        self.txt_head.setMaximumHeight(80)
        self.txt_head.textChanged.connect(self.update_config_from_ui)
        
        h_head = QHBoxLayout()
        self.sp_head_sz = QSpinBox(); self.sp_head_sz.setRange(8, 36)
        self.sp_head_sz.setValue(self.receipt_config["header"]["size"])
        self.sp_head_sz.valueChanged.connect(self.update_config_from_ui)
        self.cmb_head_al = QComboBox(); self.cmb_head_al.addItems(["left", "center", "right"])
        self.cmb_head_al.setCurrentText(self.receipt_config["header"]["align"])
        self.cmb_head_al.currentTextChanged.connect(self.update_config_from_ui)
        self.lbl_head_sz = QLabel()
        self.lbl_head_al = QLabel()
        h_head.addWidget(self.lbl_head_sz); h_head.addWidget(self.sp_head_sz)
        h_head.addWidget(self.lbl_head_al); h_head.addWidget(self.cmb_head_al)
        
        v_head.addWidget(self.chk_head)
        v_head.addWidget(self.txt_head)
        v_head.addLayout(h_head)
        form_layout.addWidget(self.grp_header)

        # 3. Informations
        self.grp_info = QGroupBox()
        self.f_info = QFormLayout(self.grp_info)
        self.chk_date = QCheckBox(); self.chk_date.setChecked(self.receipt_config["info"]["show_date"])
        self.chk_client = QCheckBox(); self.chk_client.setChecked(self.receipt_config["info"]["show_client"])
        self.chk_cashier = QCheckBox(); self.chk_cashier.setChecked(self.receipt_config["info"]["show_cashier"])
        self.sp_info_sz = QSpinBox(); self.sp_info_sz.setRange(8, 24); self.sp_info_sz.setValue(self.receipt_config["info"]["size"])
        self.chk_date.stateChanged.connect(self.update_config_from_ui)
        self.chk_client.stateChanged.connect(self.update_config_from_ui)
        self.chk_cashier.stateChanged.connect(self.update_config_from_ui)
        self.sp_info_sz.valueChanged.connect(self.update_config_from_ui)
        
        self.f_info.addRow(self.chk_date, self.chk_client)
        self.f_info.addRow(self.chk_cashier, None)
        lbl_info_sz = QLabel()
        self.f_info.addRow(lbl_info_sz, self.sp_info_sz)
        self._form_label_bindings.append((lbl_info_sz, "settings.receipt_editor.text_size"))
        form_layout.addWidget(self.grp_info)

        # 4. Pied de page & Code-barres
        self.grp_foot = QGroupBox()
        v_foot = QVBoxLayout(self.grp_foot)
        
        self.chk_foot = QCheckBox()
        self.chk_foot.setChecked(self.receipt_config["footer"]["show"])
        self.chk_foot.stateChanged.connect(self.update_config_from_ui)
        self.txt_foot = QTextEdit(self.receipt_config["footer"]["text"])
        self.txt_foot.setMaximumHeight(60)
        self.txt_foot.textChanged.connect(self.update_config_from_ui)
        
        h_foot = QHBoxLayout()
        self.sp_foot_sz = QSpinBox(); self.sp_foot_sz.setRange(8, 36)
        self.sp_foot_sz.setValue(self.receipt_config["footer"]["size"])
        self.sp_foot_sz.valueChanged.connect(self.update_config_from_ui)
        self.lbl_foot_sz = QLabel()
        h_foot.addWidget(self.lbl_foot_sz); h_foot.addWidget(self.sp_foot_sz)
        
        line = QWidget(); line.setFixedHeight(1); line.setStyleSheet("background-color: #ddd;")
        
        self.chk_bc = QCheckBox()
        self.chk_bc.setChecked(self.receipt_config["barcode"]["show"])
        self.chk_bc.stateChanged.connect(self.update_config_from_ui)
        
        h_bc = QHBoxLayout()
        self.sp_bc_h = QDoubleSpinBox(); self.sp_bc_h.setRange(5, 50)
        self.sp_bc_h.setValue(self.receipt_config["barcode"]["height_mm"])
        self.sp_bc_h.valueChanged.connect(self.update_config_from_ui)
        self.lbl_bc_h = QLabel()
        h_bc.addWidget(self.lbl_bc_h); h_bc.addWidget(self.sp_bc_h)

        v_foot.addWidget(self.chk_foot)
        v_foot.addWidget(self.txt_foot)
        v_foot.addLayout(h_foot)
        v_foot.addWidget(line)
        v_foot.addWidget(self.chk_bc)
        v_foot.addLayout(h_bc)
        form_layout.addWidget(self.grp_foot)
        
        form_layout.addStretch()
        content.setLayout(form_layout)
        scroll.setWidget(content)
        left_layout.addWidget(scroll)

        # Preview Panel
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        self.grp_prev = QGroupBox()
        l_prev = QVBoxLayout(self.grp_prev)
        
        tools_h = QHBoxLayout()
        self.btn_zout = QPushButton(); self.btn_zout.clicked.connect(self.zoom_out)
        self.btn_zres = QPushButton(); self.btn_zres.clicked.connect(self.zoom_reset)
        self.btn_zin = QPushButton(); self.btn_zin.clicked.connect(self.zoom_in)
        tools_h.addWidget(self.btn_zout); tools_h.addWidget(self.btn_zres); tools_h.addWidget(self.btn_zin)
        l_prev.addLayout(tools_h)

        scroll_prev = QScrollArea()
        scroll_prev.setAlignment(Qt.AlignCenter)
        self.lbl_preview = QLabel()
        self.lbl_preview.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.lbl_preview.setStyleSheet("background-color: #e0e0e0; margin: 10px;")
        scroll_prev.setWidget(self.lbl_preview)
        l_prev.addWidget(scroll_prev)
        
        right_layout.addWidget(self.grp_prev)

        self.splitter.addWidget(left_panel)
        self.splitter.addWidget(right_panel)
        self.splitter.setSizes([400, 600])
        self._loading_bar = attach_loading_bar(self)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.grp_tpl.setTitle(tr("settings.receipt_editor.group_templates"))
        self.lbl_current_tpl.setText(tr("settings.receipt_editor.current_template"))
        self.btn_tpl_new.setText(tr("common.new"))
        self.btn_tpl_save.setText(tr("common.save"))
        self.btn_tpl_ren.setText(tr("common.rename"))
        self.btn_tpl_del.setText(tr("common.delete"))

        self.grp_gen.setTitle(tr("settings.receipt_editor.group_paper"))

        self.grp_logo.setTitle(tr("settings.receipt_editor.group_logo"))
        self.chk_logo.setText(tr("settings.receipt_editor.show_logo"))
        self.txt_logo_path.setPlaceholderText(tr("settings.receipt_editor.logo_default_ph", path=get_logo_path()))
        self.btn_logo.setText(tr("common.choose"))
        for lbl, key in self._form_label_bindings:
            lbl.setText(tr(key))

        self.grp_items.setTitle(tr("settings.receipt_editor.group_items"))
        self.chk_table_header.setText(tr("settings.receipt_editor.show_table_header"))
        self.chk_unit_price.setText(tr("settings.receipt_editor.show_unit_price"))
        self.chk_price_before.setText(tr("settings.receipt_editor.show_price_before"))
        self.chk_line_discount.setText(tr("settings.receipt_editor.show_discount"))
        self.chk_line_tva.setText(tr("settings.receipt_editor.show_tva"))
        self.chk_total_bold.setText(tr("settings.receipt_editor.total_bold"))

        self.grp_header.setTitle(tr("settings.receipt_editor.group_header"))
        self.chk_head.setText(tr("settings.receipt_editor.show_header"))
        self.lbl_head_sz.setText(tr("settings.receipt_editor.size_label"))
        self.lbl_head_al.setText(tr("settings.receipt_editor.align_short"))

        self.grp_info.setTitle(tr("settings.receipt_editor.group_info"))
        self.chk_date.setText(tr("settings.receipt_editor.show_date"))
        self.chk_client.setText(tr("settings.receipt_editor.show_client"))
        self.chk_cashier.setText(tr("settings.receipt_editor.show_cashier"))

        self.grp_foot.setTitle(tr("settings.receipt_editor.group_footer"))
        self.chk_foot.setText(tr("settings.receipt_editor.show_footer"))
        self.lbl_foot_sz.setText(tr("settings.receipt_editor.size_label"))
        self.chk_bc.setText(tr("settings.receipt_editor.show_barcode"))
        self.lbl_bc_h.setText(tr("settings.receipt_editor.barcode_height"))

        self.grp_prev.setTitle(tr("settings.receipt_editor.group_preview"))
        self.btn_zout.setText(tr("settings.receipt_editor.zoom_out"))
        self.btn_zres.setText(tr("settings.receipt_editor.zoom_reset"))
        self.btn_zin.setText(tr("settings.receipt_editor.zoom_in"))

    def choose_logo(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("settings.receipt_editor.choose_logo_title"),
            "",
            "Images (*.png *.jpg *.jpeg *.bmp *.webp)",
        )
        if path:
            self.txt_logo_path.setText(path)

    def update_config_from_ui(self):
        if not hasattr(self, 'cmb_width'): return
        
        self.receipt_config["paper_width_mm"] = 58.0 if "58" in self.cmb_width.currentText() else 80.0
        
        self.receipt_config["header"]["show"] = self.chk_head.isChecked()
        self.receipt_config["header"]["text"] = self.txt_head.toPlainText()
        self.receipt_config["header"]["size"] = self.sp_head_sz.value()
        self.receipt_config["header"]["align"] = self.cmb_head_al.currentText()

        self.receipt_config["logo"]["show"] = self.chk_logo.isChecked()
        self.receipt_config["logo"]["path"] = self.txt_logo_path.text().strip()
        self.receipt_config["logo"]["max_width_mm"] = self.sp_logo_w.value()
        self.receipt_config["logo"]["max_height_mm"] = self.sp_logo_h.value()
        self.receipt_config["logo"]["align"] = self.cmb_logo_al.currentText()
        self.receipt_config["font"]["family"] = self.cmb_font.currentText()
        
        self.receipt_config["info"]["show_date"] = self.chk_date.isChecked()
        self.receipt_config["info"]["show_client"] = self.chk_client.isChecked()
        self.receipt_config["info"]["show_cashier"] = self.chk_cashier.isChecked()
        self.receipt_config["info"]["size"] = self.sp_info_sz.value()

        self.receipt_config["table"]["size"] = self.sp_table_sz.value()
        self.receipt_config["table"]["show_header"] = self.chk_table_header.isChecked()
        self.receipt_config["table"]["show_unit_price"] = self.chk_unit_price.isChecked()
        self.receipt_config["table"]["show_price_before"] = self.chk_price_before.isChecked()
        self.receipt_config["table"]["show_discount"] = self.chk_line_discount.isChecked()
        self.receipt_config["table"]["show_tva"] = self.chk_line_tva.isChecked()
        self.receipt_config["totals"]["size"] = self.sp_total_sz.value()
        self.receipt_config["totals"]["bold"] = self.chk_total_bold.isChecked()
        
        self.receipt_config["footer"]["show"] = self.chk_foot.isChecked()
        self.receipt_config["footer"]["text"] = self.txt_foot.toPlainText()
        self.receipt_config["footer"]["size"] = self.sp_foot_sz.value()
        
        self.receipt_config["barcode"]["show"] = self.chk_bc.isChecked()
        self.receipt_config["barcode"]["height_mm"] = self.sp_bc_h.value()

        self.save_config()
        self.trigger_preview()

    def generate_preview(self):
        cfg = copy.deepcopy(self.receipt_config)
        printer = getattr(self.data_manager, "printer", None)
        logo_path = cfg["logo"].get("path") or get_logo_path()
        zoom = float(self.zoom_factor)

        def _render_rgba():
            try:
                if printer and hasattr(printer, "_create_receipt_image"):
                    sample_data = {
                        "id": "2026/0001",
                        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "client": "Client Exemple",
                        "cashier": "Caisse Demo",
                        "currency": "DA",
                        "logo_path": logo_path,
                        "items": [
                            {
                                "name": "Produit A",
                                "qty": 2,
                                "unit_price_ht": 500.0,
                                "price_before": 1000.0,
                                "discount_percent": 5.0,
                                "discount_amount": 50.0,
                                "net_ht": 950.0,
                                "tva_percent": 19.0,
                                "tva_amount": 180.5,
                                "total": 1130.5,
                            },
                            {
                                "name": "Produit B",
                                "qty": 1,
                                "unit_price_ht": 1200.0,
                                "price_before": 1200.0,
                                "discount_percent": 0.0,
                                "discount_amount": 0.0,
                                "net_ht": 1200.0,
                                "tva_percent": 19.0,
                                "tva_amount": 228.0,
                                "total": 1428.0,
                            },
                        ],
                        "subtotal_ht": 2200.0,
                        "remise_total": 50.0,
                        "net_ht": 2150.0,
                        "tva_total": 408.5,
                        "total": 2558.5,
                    }
                    img = printer._create_receipt_image(sample_data, config_override=cfg)
                    if img is not None:
                        rgba_bytes = img.convert("RGBA").tobytes("raw", "RGBA")
                        w_val, h_val = img.size[0], img.size[1]
                        if isinstance(rgba_bytes, (bytes, bytearray)) and isinstance(w_val, int) and isinstance(h_val, int):
                            return rgba_bytes, w_val, h_val
            except Exception as e:
                logging.error(f"Receipt preview error: {e}", exc_info=True)

            px_per_mm = 8.0  # 203 dpi
            w_px = int(cfg["paper_width_mm"] * px_per_mm)
            margin = int(2 * px_per_mm)
            print_w = w_px - (margin * 2)

            h_px = 3000
            img = Image.new("L", (w_px, h_px), 255)
            draw = ImageDraw.Draw(img)
            current_y = margin

            def get_font(size_pt, bold=False):
                try:
                    font_name = "arialbd.ttf" if bold else "arial.ttf"
                    return ImageFont.truetype(font_name, size_pt)
                except Exception:
                    return ImageFont.load_default()

            def draw_text(text, y, font, align="left", fill=0):
                lines = text.split("\n")
                new_y = y
                for line in lines:
                    bbox = draw.textbbox((0, 0), line, font=font)
                    lw = bbox[2] - bbox[0]
                    lh = bbox[3] - bbox[1] + 4
                    if align == "center":
                        x = (w_px - lw) // 2
                    elif align == "right":
                        x = w_px - margin - lw
                    else:
                        x = margin
                    draw.text((x, new_y), line, font=font, fill=fill)
                    new_y += lh
                return new_y

            if cfg["header"]["show"]:
                f_head = get_font(cfg["header"]["size"], bold=True)
                current_y = draw_text(cfg["header"]["text"], current_y, f_head, cfg["header"]["align"])
                current_y += 10

            draw.line([(margin, current_y), (w_px - margin, current_y)], fill=0, width=2)
            current_y += 10

            f_info = get_font(cfg["info"]["size"])
            draw_text("Facture: #FCT-260713", current_y, f_info)
            current_y += cfg["info"]["size"] + 4

            if cfg["info"]["show_date"]:
                draw_text(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M')}", current_y, f_info)
                current_y += cfg["info"]["size"] + 4
            if cfg["info"]["show_client"]:
                draw_text("Client: Client Passager", current_y, f_info)
                current_y += cfg["info"]["size"] + 4
            if cfg["info"]["show_cashier"]:
                draw_text("Caissier: Admin", current_y, f_info)
                current_y += cfg["info"]["size"] + 4

            current_y += 5
            draw.line([(margin, current_y), (w_px - margin, current_y)], fill=0, width=1)
            current_y += 10

            f_table = get_font(cfg["table"]["size"])
            draw_text("Article", margin, f_table)
            draw_text("Qte", margin + int(print_w * 0.5), f_table)
            draw_text("Prix", margin + int(print_w * 0.7), f_table)
            draw_text("Total", w_px - margin - 40, f_table)

            current_y += cfg["table"]["size"] + 4
            draw.line([(margin, current_y), (w_px - margin, current_y)], fill=0, width=1)
            current_y += 10

            items = [("Produit A", "2", "500", "1000"), ("Produit B", "1", "1200", "1200")]
            for item, q, p, t in items:
                draw_text(item, margin, f_table)
                draw_text(q, margin + int(print_w * 0.5), f_table)
                draw_text(p, margin + int(print_w * 0.7), f_table)
                draw_text(t, w_px - margin - 40, f_table)
                current_y += cfg["table"]["size"] + 6

            draw.line([(margin, current_y), (w_px - margin, current_y)], fill=0, width=2)
            current_y += 10

            f_tot = get_font(cfg["totals"]["size"], bold=True)
            draw_text("TOTAL A PAYER:", margin + int(print_w * 0.2), f_tot)
            current_y = draw_text("2200 DA", current_y, f_tot, align="right")
            current_y += 20

            if cfg["footer"]["show"]:
                f_foot = get_font(cfg["footer"]["size"])
                current_y = draw_text(cfg["footer"]["text"], current_y, f_foot, align="center")
                current_y += 20

            if cfg["barcode"]["show"]:
                try:
                    bc_class = barcode.get_barcode_class("code128")
                    writer = ImageWriter()
                    opts = {"module_width": 0.4, "module_height": 8.0, "quiet_zone": 1.0, "write_text": False}

                    fp = io.BytesIO()
                    bc_obj = bc_class("FCT-260713", writer=writer)
                    bc_obj.write(fp, options=opts)
                    fp.seek(0)
                    bc_img = Image.open(fp).convert("L")

                    target_w = int(print_w * 0.8)
                    target_h = int(cfg["barcode"]["height_mm"] * px_per_mm)
                    bc_img = bc_img.resize((target_w, target_h), Image.Resampling.LANCZOS)

                    bc_x = (w_px - target_w) // 2
                    img.paste(bc_img, (bc_x, current_y))
                    current_y += target_h + 5

                    f_bc = get_font(cfg["barcode"]["size"])
                    current_y = draw_text("FCT-260713", current_y, f_bc, align="center")
                    current_y += 20
                except Exception as e:
                    logging.error(f"Error drawing barcode: {e}")

            img = img.crop((0, 0, w_px, current_y + margin))
            return img.convert("RGBA").tobytes("raw", "RGBA"), img.size[0], img.size[1]

        def _apply_pixmap(payload):
            if not payload:
                return
            rgba_bytes, img_w, img_h = payload
            qimg = QImage(rgba_bytes, img_w, img_h, QImage.Format_RGBA8888).copy()
            final_w = int(qimg.width() * zoom)
            final_h = int(qimg.height() * zoom)
            qimg_scaled = qimg.scaled(final_w, final_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.lbl_preview.setPixmap(QPixmap.fromImage(qimg_scaled))
            self.lbl_preview.setFixedSize(final_w, final_h)

        run_async(self, "receipt_preview", _render_rgba, _apply_pixmap)

    def load_templates(self):
        db = getattr(self.data_manager, "db", None) if self.data_manager else None
        existing_mgr = getattr(self, "tpl_mgr", None)
        defaults = copy.deepcopy(self._receipt_config_defaults)
        cur_cfg = copy.deepcopy(self.receipt_config)
        printer = getattr(self.data_manager, "printer", None) if self.data_manager else None
        active_name = (
            printer.config.get("active_receipt_template", "Standard")
            if printer is not None and isinstance(getattr(printer, "config", None), dict)
            else "Standard"
        )

        def _fetch():
            tpl_mgr = existing_mgr
            templates = []
            if db is not None:
                from database.template_manager import TemplateManager
                if tpl_mgr is None:
                    tpl_mgr = TemplateManager(db)
                templates = tpl_mgr.get_templates("receipt") or []
                if not templates:
                    tpl_mgr.save_template("receipt", "Standard", cur_cfg)
                    templates = tpl_mgr.get_templates("receipt") or []
            return tpl_mgr, templates

        def _on_success(payload):
            tpl_mgr, templates = payload
            if tpl_mgr is not None:
                self.tpl_mgr = tpl_mgr
            self._templates_loaded = True

            self.cmb_template.blockSignals(True)
            self.cmb_template.clear()
            for t in (templates or []):
                settings = merge_receipt_config(defaults, t.get("settings"))
                self.cmb_template.addItem(t["name"], settings)

            idx = self.cmb_template.findText(active_name)
            if idx >= 0:
                self.cmb_template.setCurrentIndex(idx)
                self.receipt_config = merge_receipt_config(defaults, self.cmb_template.itemData(idx))
            elif self.cmb_template.count() > 0:
                self.cmb_template.setCurrentIndex(0)
                self.receipt_config = merge_receipt_config(defaults, self.cmb_template.itemData(0))
                if printer is not None and isinstance(getattr(printer, "config", None), dict):
                    printer.config["active_receipt_template"] = self.cmb_template.currentText()
            self.cmb_template.blockSignals(False)

            self.update_ui_from_config()
            if self.isVisible() or is_sync_test_mode():
                self.trigger_preview()

        run_async(
            self,
            "receipt_templates",
            _fetch,
            _on_success,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def on_template_changed(self, text):
        idx = self.cmb_template.findText(text)
        if idx >= 0:
            self.receipt_config = merge_receipt_config(
                self._receipt_config_defaults,
                self.cmb_template.itemData(idx),
            )
            self.data_manager.printer.config["active_receipt_template"] = text
            self.update_ui_from_config()
            self.trigger_preview()

    def new_template(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        name, ok = QInputDialog.getText(
            self, tr("settings.barcode_editor.new_tpl_title"), tr("settings.barcode_editor.new_tpl_prompt")
        )
        if ok and name:
            if self.cmb_template.findText(name) >= 0:
                QMessageBox.warning(self, tr("common.error"), tr("settings.barcode_editor.tpl_exists"))
                return
            self.tpl_mgr.save_template('receipt', name, self.receipt_config)
            self.data_manager.printer.config["active_receipt_template"] = name
            self.load_templates()

    def save_template(self):
        from PySide6.QtWidgets import QMessageBox
        name = self.cmb_template.currentText()
        if name:
            self.tpl_mgr.save_template('receipt', name, self.receipt_config)
            QMessageBox.information(self, tr("common.success"), tr("settings.barcode_editor.tpl_saved"))
            self.load_templates()

    def rename_template(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        old_name = self.cmb_template.currentText()
        if not old_name: return
        new_name, ok = QInputDialog.getText(
            self,
            tr("settings.barcode_editor.rename_tpl_title"),
            tr("settings.barcode_editor.rename_tpl_prompt"),
            text=old_name,
        )
        if ok and new_name and new_name != old_name:
            success, msg = self.tpl_mgr.rename_template('receipt', old_name, new_name)
            if success:
                self.data_manager.printer.config["active_receipt_template"] = new_name
                self.load_templates()
            else:
                QMessageBox.warning(self, tr("common.error"), msg)

    def delete_template(self):
        from PySide6.QtWidgets import QMessageBox
        name = self.cmb_template.currentText()
        if not name: return
        if self.cmb_template.count() <= 1:
            QMessageBox.warning(self, tr("common.error"), tr("settings.barcode_editor.delete_last_err"))
            return
            
        reply = QMessageBox.question(
            self,
            tr("common.confirm"),
            tr("settings.barcode_editor.delete_confirm", name=name),
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            self.tpl_mgr.delete_template('receipt', name)
            # Switch to first available
            self.load_templates()

    def update_ui_from_config(self):
        self.receipt_config = merge_receipt_config(
            getattr(self, '_receipt_config_defaults', self.receipt_config),
            self.receipt_config,
        )
        self.cmb_width.blockSignals(True)
        self.cmb_width.setCurrentText(f"{int(self.receipt_config.get('paper_width_mm', 80))}mm")
        self.cmb_width.blockSignals(False)
        
        self.chk_head.blockSignals(True); self.chk_head.setChecked(self.receipt_config["header"]["show"]); self.chk_head.blockSignals(False)
        self.txt_head.blockSignals(True); self.txt_head.setPlainText(self.receipt_config["header"]["text"]); self.txt_head.blockSignals(False)
        self.sp_head_sz.blockSignals(True); self.sp_head_sz.setValue(self.receipt_config["header"]["size"]); self.sp_head_sz.blockSignals(False)
        self.cmb_head_al.blockSignals(True); self.cmb_head_al.setCurrentText(self.receipt_config["header"]["align"]); self.cmb_head_al.blockSignals(False)

        self.chk_logo.blockSignals(True); self.chk_logo.setChecked(self.receipt_config["logo"].get("show", True)); self.chk_logo.blockSignals(False)
        self.txt_logo_path.blockSignals(True); self.txt_logo_path.setText(self.receipt_config["logo"].get("path", "")); self.txt_logo_path.blockSignals(False)
        self.sp_logo_w.blockSignals(True); self.sp_logo_w.setValue(self.receipt_config["logo"].get("max_width_mm", 42.0)); self.sp_logo_w.blockSignals(False)
        self.sp_logo_h.blockSignals(True); self.sp_logo_h.setValue(self.receipt_config["logo"].get("max_height_mm", 18.0)); self.sp_logo_h.blockSignals(False)
        self.cmb_logo_al.blockSignals(True); self.cmb_logo_al.setCurrentText(self.receipt_config["logo"].get("align", "center")); self.cmb_logo_al.blockSignals(False)
        self.cmb_font.blockSignals(True); self.cmb_font.setCurrentText(self.receipt_config["font"].get("family", "Segoe UI")); self.cmb_font.blockSignals(False)
        
        self.chk_date.blockSignals(True); self.chk_date.setChecked(self.receipt_config["info"]["show_date"]); self.chk_date.blockSignals(False)
        self.chk_client.blockSignals(True); self.chk_client.setChecked(self.receipt_config["info"]["show_client"]); self.chk_client.blockSignals(False)
        self.chk_cashier.blockSignals(True); self.chk_cashier.setChecked(self.receipt_config["info"]["show_cashier"]); self.chk_cashier.blockSignals(False)
        self.sp_info_sz.blockSignals(True); self.sp_info_sz.setValue(self.receipt_config["info"]["size"]); self.sp_info_sz.blockSignals(False)

        self.sp_table_sz.blockSignals(True); self.sp_table_sz.setValue(self.receipt_config["table"].get("size", 13)); self.sp_table_sz.blockSignals(False)
        self.chk_table_header.blockSignals(True); self.chk_table_header.setChecked(self.receipt_config["table"].get("show_header", True)); self.chk_table_header.blockSignals(False)
        self.chk_unit_price.blockSignals(True); self.chk_unit_price.setChecked(self.receipt_config["table"].get("show_unit_price", True)); self.chk_unit_price.blockSignals(False)
        self.chk_price_before.blockSignals(True); self.chk_price_before.setChecked(self.receipt_config["table"].get("show_price_before", True)); self.chk_price_before.blockSignals(False)
        self.chk_line_discount.blockSignals(True); self.chk_line_discount.setChecked(self.receipt_config["table"].get("show_discount", True)); self.chk_line_discount.blockSignals(False)
        self.chk_line_tva.blockSignals(True); self.chk_line_tva.setChecked(self.receipt_config["table"].get("show_tva", True)); self.chk_line_tva.blockSignals(False)
        self.sp_total_sz.blockSignals(True); self.sp_total_sz.setValue(self.receipt_config["totals"].get("size", 18)); self.sp_total_sz.blockSignals(False)
        self.chk_total_bold.blockSignals(True); self.chk_total_bold.setChecked(self.receipt_config["totals"].get("bold", True)); self.chk_total_bold.blockSignals(False)
        
        self.chk_foot.blockSignals(True); self.chk_foot.setChecked(self.receipt_config["footer"]["show"]); self.chk_foot.blockSignals(False)
        self.txt_foot.blockSignals(True); self.txt_foot.setPlainText(self.receipt_config["footer"]["text"]); self.txt_foot.blockSignals(False)
        self.sp_foot_sz.blockSignals(True); self.sp_foot_sz.setValue(self.receipt_config["footer"]["size"]); self.sp_foot_sz.blockSignals(False)
        
        self.chk_bc.blockSignals(True); self.chk_bc.setChecked(self.receipt_config["barcode"]["show"]); self.chk_bc.blockSignals(False)
        self.sp_bc_h.blockSignals(True); self.sp_bc_h.setValue(self.receipt_config["barcode"]["height_mm"]); self.sp_bc_h.blockSignals(False)
