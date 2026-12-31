# ui/widgets/settings/barcode_visual_editor.py

import copy
import io
import logging
import shiboken6
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QFormLayout, 
    QComboBox, QPushButton, QLineEdit, QLabel, QCheckBox,
    QScrollArea, QSpinBox, QMessageBox, QSplitter, QDoubleSpinBox
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QImage
import barcode
from barcode.writer import ImageWriter
from i18n import get_translator, is_rtl, tr
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from database.label_text_utils import draw_label_text, load_label_font

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
except ImportError as e:
    logging.error(f"Missing PIL: {e}")

class BarcodeVisualEditor(QWidget):
    def __init__(self, data_manager, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        
        self.zoom_factor = 2.0
        self._templates_loaded = False
        self._initial_load_scheduled = False
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.setInterval(150)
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

    @staticmethod
    def _default_label_config():
        return {
            "label_width_mm": 40.0,
            "label_height_mm": 20.0,
            "dpi": 203,  # 8 px per mm
            "elements": {
                "barcode": {"show": True, "x": 2.0, "y": 2.0, "width": 30.0, "height": 8.0, "text_size": 10},
                "product": {"show": True, "x": 2.0, "y": 11.5, "size": 12, "font": "arial.ttf", "angle": 0},
                "ref": {"show": True, "x": 2.0, "y": 15.5, "size": 10, "font": "arial.ttf", "angle": 0, "prefix": "Réf: "},
                "company": {"show": False, "text": "StockLam", "x": 2.0, "y": 0.5, "size": 10, "font": "arial.ttf", "angle": 0},
            },
        }

    @classmethod
    def _normalize_label_config(cls, raw_cfg):
        cfg = cls._default_label_config()
        if isinstance(raw_cfg, dict):
            for k, v in raw_cfg.items():
                if k == "elements" and isinstance(v, dict):
                    for ek, ev in v.items():
                        if ek in cfg["elements"] and isinstance(ev, dict):
                            cfg["elements"][ek].update(ev)
                else:
                    cfg[k] = v
        return cfg

    def load_config(self):
        # Load from printer.config (or legacy data_manager.config)
        printer_cfg = getattr(getattr(self.data_manager, 'printer', None), 'config', None)
        saved = (
            (printer_cfg or {}).get("label_settings")
            or (getattr(self.data_manager, 'config', {}) or {}).get("label_settings")
            or {}
        )
        self.label_config = self._normalize_label_config(saved)

    def _sync_printer_config(self, persist: bool = False):
        """Sync current label_config & active template to PrinterManager (and optionally LocalSettingsStore)."""
        if not self.data_manager:
            return
        printer = getattr(self.data_manager, 'printer', None)
        active_name = self.cmb_template.currentText() if hasattr(self, 'cmb_template') else ""
        if not active_name and printer is not None:
            active_name = printer.config.get("active_label_template", "Standard")
        cfg_copy = copy.deepcopy(self.label_config)

        if printer is not None:
            printer.config["label_settings"] = cfg_copy
            if active_name:
                printer.config["active_label_template"] = active_name

        if persist:
            store = getattr(self.data_manager, 'local_settings', None) or (
                getattr(printer, 'local_settings', None) if printer is not None else None
            )
            if store is not None:
                try:
                    general = store.load_general({}) or {}
                    if active_name:
                        general["active_label_template"] = active_name
                    general["label_settings"] = cfg_copy
                    store.save_general(general)
                except Exception as exc:
                    logging.warning(f"Failed to persist barcode settings to local store: {exc}")

    def save_config(self):
        self._sync_printer_config(persist=False)

    def trigger_preview(self, *args):
        self.preview_timer.start()

    def zoom_in(self): 
        self.zoom_factor += 0.5
        self.generate_preview()
        
    def zoom_out(self): 
        if self.zoom_factor > 0.5: 
            self.zoom_factor -= 0.5
            self.generate_preview()
            
    def zoom_reset(self): 
        self.zoom_factor = 2.0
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

        # 1. General Settings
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

        self.grp_gen = QGroupBox()
        self.f_gen = QFormLayout(self.grp_gen)
        
        self.sp_w = QDoubleSpinBox()
        self.sp_w.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.sp_w.setRange(10, 200)
        self.sp_w.setValue(self.label_config["label_width_mm"])
        self.sp_h = QDoubleSpinBox()
        self.sp_h.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.sp_h.setRange(10, 200)
        self.sp_h.setValue(self.label_config["label_height_mm"])
        
        self.sp_w.valueChanged.connect(self.update_config_from_ui)
        self.sp_h.valueChanged.connect(self.update_config_from_ui)

        self._gen_label_bindings = []
        for field, key in (
            (self.sp_w, "settings.barcode_editor.width_mm"),
            (self.sp_h, "settings.barcode_editor.height_mm"),
        ):
            lbl = QLabel()
            self.f_gen.addRow(lbl, field)
            self._gen_label_bindings.append((lbl, key))
        form_layout.addWidget(self.grp_gen)

        # 2. Elements Settings
        self.grp_el = QGroupBox()
        v_el = QVBoxLayout(self.grp_el)
        self._el_i18n_refs = {}

        # Helper to create row
        def create_element_row(key, label_key, is_barcode=False, has_prefix=False, has_text=False):
            el = self.label_config["elements"][key]
            row_main = QVBoxLayout()
            
            h_top = QHBoxLayout()
            chk = QCheckBox()
            chk.setChecked(el["show"])
            chk.stateChanged.connect(self.update_config_from_ui)
            h_top.addWidget(chk)
            
            inp_prefix, inp_text = None, None
            if has_prefix:
                inp_prefix = QLineEdit(el.get("prefix", ""))
                inp_prefix.textChanged.connect(self.update_config_from_ui)
                h_top.addWidget(inp_prefix)
            if has_text:
                inp_text = QLineEdit(el.get("text", ""))
                inp_text.textChanged.connect(self.update_config_from_ui)
                h_top.addWidget(inp_text)
                
            row_main.addLayout(h_top)
            
            grid_bot = QGridLayout()
            grid_bot.setHorizontalSpacing(6)
            grid_bot.setVerticalSpacing(4)
            sx = QDoubleSpinBox(); sx.setLayoutDirection(Qt.LayoutDirection.LeftToRight); sx.setRange(0, 300); sx.setValue(el["x"])
            sy = QDoubleSpinBox(); sy.setLayoutDirection(Qt.LayoutDirection.LeftToRight); sy.setRange(0, 300); sy.setValue(el["y"])
            sx.valueChanged.connect(self.update_config_from_ui)
            sy.valueChanged.connect(self.update_config_from_ui)
            lbl_x = QLabel(); lbl_y = QLabel(); lbl_sz = QLabel()
            grid_bot.addWidget(lbl_x, 0, 0); grid_bot.addWidget(sx, 0, 1)
            grid_bot.addWidget(lbl_y, 0, 2); grid_bot.addWidget(sy, 0, 3)
            
            sz = QSpinBox(); sz.setLayoutDirection(Qt.LayoutDirection.LeftToRight); sz.setRange(4, 72)
            sz.setValue(el.get("text_size" if is_barcode else "size", 10))
            sz.valueChanged.connect(self.update_config_from_ui)
            grid_bot.addWidget(lbl_sz, 0, 4); grid_bot.addWidget(sz, 0, 5)
            
            lbl_w = lbl_h = lbl_a = None
            if is_barcode:
                sw = QDoubleSpinBox(); sw.setLayoutDirection(Qt.LayoutDirection.LeftToRight); sw.setRange(5, 200); sw.setValue(el.get("width", 30))
                sh = QDoubleSpinBox(); sh.setLayoutDirection(Qt.LayoutDirection.LeftToRight); sh.setRange(2, 100); sh.setValue(el.get("height", 8))
                sw.valueChanged.connect(self.update_config_from_ui)
                sh.valueChanged.connect(self.update_config_from_ui)
                lbl_w = QLabel(); lbl_h = QLabel()
                grid_bot.addWidget(lbl_w, 1, 0); grid_bot.addWidget(sw, 1, 1)
                grid_bot.addWidget(lbl_h, 1, 2); grid_bot.addWidget(sh, 1, 3)
                setattr(self, f"sp_{key}_w", sw)
                setattr(self, f"sp_{key}_h", sh)
            else:
                cmb_a = QComboBox(); cmb_a.setLayoutDirection(Qt.LayoutDirection.LeftToRight); cmb_a.addItems(["0°", "90°", "270°"])
                cmb_a.setCurrentText(f"{el.get('angle', 0)}°")
                cmb_a.currentTextChanged.connect(self.update_config_from_ui)
                lbl_a = QLabel()
                grid_bot.addWidget(lbl_a, 1, 0); grid_bot.addWidget(cmb_a, 1, 1)
                setattr(self, f"cmb_{key}_a", cmb_a)

            row_main.addLayout(grid_bot)
            
            # Divider
            line = QWidget()
            line.setFixedHeight(1)
            line.setStyleSheet("background-color: #ddd; margin: 5px 0;")
            row_main.addWidget(line)
            
            v_el.addLayout(row_main)
            
            setattr(self, f"chk_{key}", chk)
            setattr(self, f"sp_{key}_x", sx)
            setattr(self, f"sp_{key}_y", sy)
            setattr(self, f"sp_{key}_sz", sz)
            if has_prefix: setattr(self, f"inp_{key}_pref", inp_prefix)
            if has_text: setattr(self, f"inp_{key}_txt", inp_text)
            self._el_i18n_refs[key] = {
                "chk": chk, "label_key": label_key, "inp_prefix": inp_prefix, "inp_text": inp_text,
                "lbl_x": lbl_x, "lbl_y": lbl_y, "lbl_sz": lbl_sz, "lbl_w": lbl_w, "lbl_h": lbl_h, "lbl_a": lbl_a,
            }

        create_element_row("barcode", "settings.barcode_editor.el_barcode", is_barcode=True)
        create_element_row("product", "settings.barcode_editor.el_product")
        create_element_row("ref", "settings.barcode_editor.el_ref", has_prefix=True)
        create_element_row("company", "settings.barcode_editor.el_company", has_text=True)

        form_layout.addWidget(self.grp_el)
        form_layout.addStretch()
        
        content.setLayout(form_layout)
        scroll.setWidget(content)
        left_layout.addWidget(scroll)

        # Preview Panel (Right)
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
        self.lbl_preview.setAlignment(Qt.AlignCenter)
        self.lbl_preview.setStyleSheet("background-color: #e0e0e0;")
        scroll_prev.setWidget(self.lbl_preview)
        l_prev.addWidget(scroll_prev)
        
        right_layout.addWidget(self.grp_prev)

        self.splitter.addWidget(left_panel)
        self.splitter.addWidget(right_panel)
        self.splitter.setSizes([400, 600])
        self._loading_bar = attach_loading_bar(self)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        if hasattr(self, "splitter"):
            self.splitter.setLayoutDirection(direction)
        self.grp_tpl.setTitle(tr("settings.barcode_editor.group_templates"))
        self.lbl_current_tpl.setText(tr("settings.barcode_editor.current_template"))
        self.btn_tpl_new.setText(tr("common.new"))
        self.btn_tpl_save.setText(tr("common.save"))
        self.btn_tpl_ren.setText(tr("common.rename"))
        self.btn_tpl_del.setText(tr("common.delete"))

        self.grp_gen.setTitle(tr("settings.barcode_editor.group_dimensions"))
        for lbl, key in self._gen_label_bindings:
            lbl.setText(tr(key))

        self.grp_el.setTitle(tr("settings.barcode_editor.group_elements"))
        for ref in self._el_i18n_refs.values():
            ref["chk"].setText(tr(ref["label_key"]))
            if ref["inp_prefix"] is not None:
                ref["inp_prefix"].setPlaceholderText(tr("settings.barcode_editor.prefix_placeholder"))
            if ref["inp_text"] is not None:
                ref["inp_text"].setPlaceholderText(tr("settings.barcode_editor.free_text_placeholder"))
            ref["lbl_x"].setText(tr("settings.barcode_editor.x_label"))
            ref["lbl_y"].setText(tr("settings.barcode_editor.y_label"))
            ref["lbl_sz"].setText(tr("settings.barcode_editor.size_label"))
            if ref["lbl_w"] is not None:
                ref["lbl_w"].setText(tr("settings.barcode_editor.w_label"))
            if ref["lbl_h"] is not None:
                ref["lbl_h"].setText(tr("settings.barcode_editor.h_label"))
            if ref["lbl_a"] is not None:
                ref["lbl_a"].setText(tr("settings.barcode_editor.angle_label"))

        self.grp_prev.setTitle(tr("settings.barcode_editor.group_preview"))
        self.btn_zout.setText(tr("settings.barcode_editor.zoom_out"))
        self.btn_zres.setText(tr("settings.barcode_editor.zoom_reset"))
        self.btn_zin.setText(tr("settings.barcode_editor.zoom_in"))
        if self.isVisible():
            self.trigger_preview()

    def update_config_from_ui(self):
        # Prevent update loop
        if not hasattr(self, 'sp_w'): return
        
        self.label_config["label_width_mm"] = self.sp_w.value()
        self.label_config["label_height_mm"] = self.sp_h.value()
        
        for key in ["barcode", "product", "ref", "company"]:
            el = self.label_config["elements"][key]
            chk = getattr(self, f"chk_{key}")
            sx = getattr(self, f"sp_{key}_x")
            sy = getattr(self, f"sp_{key}_y")
            sz = getattr(self, f"sp_{key}_sz")
            
            el["show"] = chk.isChecked()
            el["x"] = sx.value()
            el["y"] = sy.value()
            
            if key == "barcode":
                el["text_size"] = sz.value()
                el["width"] = self.sp_barcode_w.value()
                el["height"] = self.sp_barcode_h.value()
            else:
                el["size"] = sz.value()
                cmb_a = getattr(self, f"cmb_{key}_a")
                el["angle"] = int(cmb_a.currentText().replace("°", ""))
                
            if key == "ref":
                inp = getattr(self, f"inp_{key}_pref")
                el["prefix"] = inp.text()
                
            if key == "company":
                inp = getattr(self, f"inp_{key}_txt")
                el["text"] = inp.text()
                
        self.save_config()
        self.trigger_preview()

    def generate_preview(self):
        cfg = copy.deepcopy(self.label_config)
        px_per_mm = 8.0  # 203 dpi
        w_px = int(cfg["label_width_mm"] * px_per_mm)
        h_px = int(cfg["label_height_mm"] * px_per_mm)
        if w_px <= 0 or h_px <= 0:
            return

        sample_prod = tr("settings.barcode.sample_product")
        zoom = float(self.zoom_factor)

        def _render_rgba():
            img = Image.new("L", (w_px, h_px), 255)
            draw = ImageDraw.Draw(img)
            els = cfg["elements"]

            def draw_text(text, x_mm, y_mm, size_pt, angle, font_name=None):
                x_px = int(float(x_mm) * px_per_mm)
                y_px = int(float(y_mm) * px_per_mm)
                draw_label_text(img, draw, text, x_px, y_px, size_pt, angle=angle, font_name=font_name, fill=0)

            if els["company"]["show"]:
                draw_text(els["company"].get("text", "StockLam"), els["company"]["x"], els["company"]["y"], els["company"]["size"], els["company"]["angle"])

            if els["product"]["show"]:
                draw_text(sample_prod, els["product"]["x"], els["product"]["y"], els["product"]["size"], els["product"]["angle"])

            if els["ref"]["show"]:
                draw_text(f"{els['ref'].get('prefix', 'Réf: ')}REF-2026", els["ref"]["x"], els["ref"]["y"], els["ref"]["size"], els["ref"]["angle"])

            if els["barcode"]["show"]:
                b_el = els["barcode"]
                try:
                    bc_class = barcode.get_barcode_class("code128")
                    writer = ImageWriter()
                    opts = {"module_width": 0.5, "module_height": 10.0, "quiet_zone": 1.0, "write_text": False}

                    fp = io.BytesIO()
                    bc_obj = bc_class("123456789012", writer=writer)
                    bc_obj.write(fp, options=opts)
                    fp.seek(0)
                    bc_img = Image.open(fp).convert("L")

                    target_w = int(b_el["width"] * px_per_mm)
                    target_h = int(b_el["height"] * px_per_mm)
                    bc_img = bc_img.resize((target_w, target_h), Image.Resampling.LANCZOS)

                    img.paste(bc_img, (int(b_el["x"] * px_per_mm), int(b_el["y"] * px_per_mm)))

                    f_bc = load_label_font(b_el["text_size"])
                    bbox = draw.textbbox((0, 0), "123456789012", font=f_bc)
                    txt_w = bbox[2] - bbox[0]
                    text_y = int(b_el["y"] * px_per_mm) + target_h + 2
                    text_x = int(b_el["x"] * px_per_mm) + max(0, (target_w - txt_w) // 2)
                    draw.text((text_x, text_y), "123456789012", font=f_bc, fill=0)
                except Exception as e:
                    logging.error(f"Error drawing barcode preview: {e}")

            draw.rectangle([0, 0, w_px - 1, h_px - 1], outline=0)
            rgba_bytes = img.convert("RGBA").tobytes("raw", "RGBA")
            return rgba_bytes, img.size[0], img.size[1]

        def _apply_pixmap(payload):
            rgba_bytes, img_w, img_h = payload
            qimg = QImage(rgba_bytes, img_w, img_h, QImage.Format_RGBA8888).copy()
            final_w = int(qimg.width() * zoom)
            final_h = int(qimg.height() * zoom)
            qimg_scaled = qimg.scaled(final_w, final_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.lbl_preview.setPixmap(QPixmap.fromImage(qimg_scaled))
            self.lbl_preview.setFixedSize(final_w, final_h)

        run_async(self, "barcode_preview", _render_rgba, _apply_pixmap)

    def load_templates(self):
        db = getattr(self.data_manager, "db", None) if self.data_manager else None
        existing_mgr = getattr(self, "tpl_mgr", None)
        default_cfg = copy.deepcopy(self.label_config)
        printer = getattr(self.data_manager, "printer", None) if self.data_manager else None
        active_name = printer.config.get("active_label_template", "Standard") if printer is not None else "Standard"

        def _fetch():
            tpl_mgr = existing_mgr
            templates = []
            if db is not None:
                from database.template_manager import TemplateManager
                if tpl_mgr is None:
                    tpl_mgr = TemplateManager(db)
                templates = tpl_mgr.get_templates("label") or []
                if not templates:
                    tpl_mgr.save_template("label", "Standard", default_cfg)
                    templates = tpl_mgr.get_templates("label") or []
            return tpl_mgr, templates

        def _on_success(payload):
            tpl_mgr, templates = payload
            if tpl_mgr is not None:
                self.tpl_mgr = tpl_mgr
            self._templates_loaded = True

            self.cmb_template.blockSignals(True)
            self.cmb_template.clear()
            for t in (templates or []):
                self.cmb_template.addItem(t["name"], t["settings"])

            idx = self.cmb_template.findText(active_name)
            if idx >= 0:
                self.cmb_template.setCurrentIndex(idx)
                self.label_config = self._normalize_label_config(self.cmb_template.itemData(idx))
            elif self.cmb_template.count() > 0:
                self.cmb_template.setCurrentIndex(0)
                self.label_config = self._normalize_label_config(self.cmb_template.itemData(0))
                if printer is not None:
                    printer.config["active_label_template"] = self.cmb_template.currentText()
            self.cmb_template.blockSignals(False)

            self._sync_printer_config(persist=False)
            self.update_ui_from_config()
            if self.isVisible() or is_sync_test_mode():
                self.trigger_preview()

        run_async(
            self,
            "barcode_templates",
            _fetch,
            _on_success,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def on_template_changed(self, text):
        idx = self.cmb_template.findText(text)
        if idx >= 0:
            self.label_config = self._normalize_label_config(self.cmb_template.itemData(idx))
            self._sync_printer_config(persist=True)
            self.update_ui_from_config()
            self.trigger_preview()

    def new_template(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        if not hasattr(self, 'tpl_mgr'):
            return
        name, ok = QInputDialog.getText(
            self, tr("settings.barcode_editor.new_tpl_title"), tr("settings.barcode_editor.new_tpl_prompt")
        )
        if ok and name:
            if self.cmb_template.findText(name) >= 0:
                QMessageBox.warning(self, tr("common.error"), tr("settings.barcode_editor.tpl_exists"))
                return
            self.tpl_mgr.save_template('label', name, self.label_config)
            if self.data_manager and getattr(self.data_manager, 'printer', None):
                self.data_manager.printer.config["active_label_template"] = name
            self.load_templates()
            self._sync_printer_config(persist=True)

    def save_template(self):
        from PySide6.QtWidgets import QMessageBox
        name = self.cmb_template.currentText() or "Standard"
        if hasattr(self, 'tpl_mgr'):
            self.tpl_mgr.save_template('label', name, self.label_config)
        self._sync_printer_config(persist=True)
        QMessageBox.information(self, tr("common.success"), tr("settings.barcode_editor.tpl_saved"))
        if hasattr(self, 'tpl_mgr'):
            self.load_templates()

    def rename_template(self):
        from PySide6.QtWidgets import QInputDialog, QMessageBox
        if not hasattr(self, 'tpl_mgr'):
            return
        old_name = self.cmb_template.currentText()
        if not old_name: return
        new_name, ok = QInputDialog.getText(
            self,
            tr("settings.barcode_editor.rename_tpl_title"),
            tr("settings.barcode_editor.rename_tpl_prompt"),
            text=old_name,
        )
        if ok and new_name and new_name != old_name:
            success, msg = self.tpl_mgr.rename_template('label', old_name, new_name)
            if success:
                if self.data_manager and getattr(self.data_manager, 'printer', None):
                    self.data_manager.printer.config["active_label_template"] = new_name
                self.load_templates()
                self._sync_printer_config(persist=True)
            else:
                QMessageBox.warning(self, tr("common.error"), msg)

    def delete_template(self):
        from PySide6.QtWidgets import QMessageBox
        if not hasattr(self, 'tpl_mgr'):
            return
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
            self.tpl_mgr.delete_template('label', name)
            self.load_templates()
            self._sync_printer_config(persist=True)

    def update_ui_from_config(self):
        self.sp_w.blockSignals(True); self.sp_w.setValue(self.label_config["label_width_mm"]); self.sp_w.blockSignals(False)
        self.sp_h.blockSignals(True); self.sp_h.setValue(self.label_config["label_height_mm"]); self.sp_h.blockSignals(False)
        
        for key in ["barcode", "product", "ref", "company"]:
            el = self.label_config["elements"][key]
            chk = getattr(self, f"chk_{key}", None)
            if chk:
                chk.blockSignals(True); chk.setChecked(el["show"]); chk.blockSignals(False)
                
            sx = getattr(self, f"sp_{key}_x", None)
            if sx:
                sx.blockSignals(True); sx.setValue(el["x"]); sx.blockSignals(False)
                
            sy = getattr(self, f"sp_{key}_y", None)
            if sy:
                sy.blockSignals(True); sy.setValue(el["y"]); sy.blockSignals(False)
                
            sz = getattr(self, f"sp_{key}_sz", None)
            if sz:
                sz.blockSignals(True)
                sz.setValue(el.get("text_size" if key == "barcode" else "size", 10))
                sz.blockSignals(False)
                
            if key == "barcode":
                sw = getattr(self, "sp_barcode_w", None)
                if sw: sw.blockSignals(True); sw.setValue(el.get("width", 30)); sw.blockSignals(False)
                sh = getattr(self, "sp_barcode_h", None)
                if sh: sh.blockSignals(True); sh.setValue(el.get("height", 8)); sh.blockSignals(False)
            else:
                cmb_a = getattr(self, f"cmb_{key}_a", None)
                if cmb_a:
                    cmb_a.blockSignals(True)
                    cmb_a.setCurrentText(f"{el.get('angle', 0)}°")
                    cmb_a.blockSignals(False)
                    
            if key == "ref":
                inp_pref = getattr(self, f"inp_{key}_pref", None)
                if inp_pref:
                    inp_pref.blockSignals(True); inp_pref.setText(el.get("prefix", "")); inp_pref.blockSignals(False)
                    
            if key == "company":
                inp_txt = getattr(self, f"inp_{key}_txt", None)
                if inp_txt:
                    inp_txt.blockSignals(True); inp_txt.setText(el.get("text", "")); inp_txt.blockSignals(False)
