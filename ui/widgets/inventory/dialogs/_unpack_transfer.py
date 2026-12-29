# -*- coding: utf-8 -*-
"""Batch unpack and retail unit transfer dialog (`UnpackTransferDialog`)."""

import logging

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QLineEdit, QComboBox, QSpinBox, QHBoxLayout, QPushButton,
    QLabel, QWidget, QMessageBox, QFrame, QGroupBox, QCheckBox, QDoubleSpinBox, QScrollArea,
    QGridLayout,
)
from PySide6.QtCore import Qt
from i18n import get_translator, is_rtl, tr
from ui.widgets.master_data.dialogs import BaseDialog
from ui.formatting import format_money, format_quantity, quantity_to_int
from ui.theme_tokens import (
    BRAND_TEAL, CARD_BG, BORDER_CONTROL, TEXT_PRIMARY, TEXT_MUTED, STATUS_SUCCESS, STATUS_INFO,
    STATUS_INFO_BG, STATUS_INFO_BORDER, STATUS_WARN, STATUS_DANGER, PRIMARY_CTA_QSS,
    scoped_dialog_qss, set_enabled_with_reason,
)
from ._base_widgets import _retranslate_base_dialog_buttons
try:
    from ..location_tree_combo import LocationTreeComboBox
except ImportError:
    from PySide6.QtWidgets import QComboBox as LocationTreeComboBox

class UnpackTransferDialog(BaseDialog):
    """
    Dialogue de déconditionnement d'un lot en sous-unités de détail avec transfert vers un emplacement magasin/rayon.
    Mise en page optimisée en 2 colonnes (largeur) pour une parfaite lisibilité sur tous types d'écrans (y compris HD 1280x720).
    """
    def __init__(self, batch_data, location_manager, product_manager=None, batch_manager=None, parent=None):
        super().__init__("", parent)
        self.batch = batch_data
        self.location_manager = location_manager
        self.product_manager = product_manager
        self.batch_manager = batch_manager

        # Charger la hiérarchie des unités et facteurs depuis Données de Base
        self.prod_units = self._load_product_units()

        self.resize(840, 520)
        self.setMinimumSize(580, 380)
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _load_product_units(self):
        prod_id = self.batch.get('Product_ID')
        p = None
        if self.product_manager and prod_id:
            try:
                p = self.product_manager.get_product_by_id(prod_id)
            except Exception:
                pass

        if not p:
            p = self.batch

        ordering_unit = str(p.get('Ordering_Unit') or tr("inventory.dialogs.unpack_transfer.unit_carton")).strip()
        stock_unit = str(p.get('Stock_Unit') or tr("inventory.dialogs.unpack_transfer.unit_box")).strip()

        try:
            stock_qty_per_order = float(p.get('Stock_Qty_Per_Order_Unit') or 1.0)
            if stock_qty_per_order <= 0:
                stock_qty_per_order = 1.0
        except Exception:
            stock_qty_per_order = 1.0

        usage_unit = str(p.get('Usage_Unit') or tr("inventory.dialogs.unpack_transfer.unit_piece")).strip()
        if not usage_unit or usage_unit.lower() in ('none', 'null'):
            usage_unit = tr("inventory.dialogs.unpack_transfer.unit_piece")

        try:
            usage_qty_per_stock = float(p.get('Usage_Qty_Per_Stock_Unit') or 1.0)
            if usage_qty_per_stock <= 0:
                usage_qty_per_stock = 1.0
        except Exception:
            usage_qty_per_stock = 1.0

        return {
            'Ordering_Unit': ordering_unit,
            'Stock_Unit': stock_unit,
            'Stock_Qty_Per_Order_Unit': stock_qty_per_order,
            'Usage_Unit': usage_unit,
            'Usage_Qty_Per_Stock_Unit': usage_qty_per_stock
        }

    def _preview_frame_qss(self):
        border_side = "border-right" if is_rtl() else "border-left"
        return f"""
            QFrame#UnpackPreviewFrame {{
                background-color: #eef9f6;
                border: none;
                {border_side}: 3px solid #007572;
                border-radius: 4px;
                padding: 8px;
            }}
            QFrame#UnpackPreviewFrame QLabel {{
                border: none;
                background: transparent;
            }}
        """

    def init_ui(self):
        self.setObjectName("UnpackTransferDialog")
        self.setStyleSheet(f"""
            {scoped_dialog_qss("UnpackTransferDialog", bg=CARD_BG)}
            QDialog#UnpackTransferDialog QScrollArea {{ background-color: {CARD_BG}; border: none; }}
            QDialog#UnpackTransferDialog QLineEdit,
            QDialog#UnpackTransferDialog QComboBox,
            QDialog#UnpackTransferDialog QSpinBox,
            QDialog#UnpackTransferDialog QDoubleSpinBox {{
                min-height: 34px; font-size: 12px; padding: 2px 8px;
                border: 1px solid {BORDER_CONTROL}; border-radius: 6px;
                background-color: {CARD_BG}; color: {TEXT_PRIMARY};
            }}
            QDialog#UnpackTransferDialog QLineEdit:focus,
            QDialog#UnpackTransferDialog QComboBox:focus,
            QDialog#UnpackTransferDialog QSpinBox:focus,
            QDialog#UnpackTransferDialog QDoubleSpinBox:focus {{
                border: 1.5px solid {BRAND_TEAL};
            }}
        """)

        self.form_widget.setStyleSheet("background-color: #ffffff;")

        # Conteneur avec scroll responsive pour s'adapter à toutes les résolutions (HD 1280x720, etc.)
        outer_layout = QVBoxLayout(self.form_widget)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background-color: #ffffff; border: none;")
        scroll.viewport().setStyleSheet("background-color: #ffffff; border: none;")
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        content_widget = QWidget()
        content_widget.setStyleSheet("background-color: #ffffff;")
        cols_layout = QHBoxLayout(content_widget)
        cols_layout.setSpacing(14)
        cols_layout.setContentsMargins(6, 4, 6, 4)

        # =====================================================================
        # COLONNE GAUCHE : Informations Lot Source & Destination
        # =====================================================================
        left_widget = QWidget()
        left_widget.setStyleSheet("background-color: #ffffff;")
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        # 1. Lot Source & Référentiel Produit
        self.src_group = QGroupBox()
        src_layout = QFormLayout(self.src_group)
        src_layout.setVerticalSpacing(8)
        src_layout.setHorizontalSpacing(10)

        self.lbl_prod = QLabel(f"<b>{self.batch.get('Product_Name', '---')}</b>")
        self.lbl_lot = QLabel()
        self.lbl_curr_loc = QLabel(f"{self.batch.get('Location_Name') or tr('inventory.common.unknown')}")

        self.current_source_unit = self.batch.get('Stock_Unit') or self.prod_units['Stock_Unit'] or tr("inventory.dialogs.unpack_transfer.unit_box")
        curr_stock = quantity_to_int(self.batch.get('Quantity_Current', 0))
        self.lbl_stock_avail = QLabel(f"<b style='color: {STATUS_SUCCESS}; font-size: 13px;'>{format_quantity(curr_stock)} {self.current_source_unit}</b>")

        self.lbl_src_prod_key = QLabel()
        self.lbl_src_lot_key = QLabel()
        self.lbl_src_loc_key = QLabel()
        self.lbl_src_stock_key = QLabel()
        src_layout.addRow(self.lbl_src_prod_key, self.lbl_prod)
        src_layout.addRow(self.lbl_src_lot_key, self.lbl_lot)
        src_layout.addRow(self.lbl_src_loc_key, self.lbl_curr_loc)
        src_layout.addRow(self.lbl_src_stock_key, self.lbl_stock_avail)

        self.ref_badge = QLabel()
        self.ref_badge.setStyleSheet(f"background-color: {STATUS_INFO_BG}; border: 1px solid {STATUS_INFO_BORDER}; border-radius: 6px; padding: 5px 8px; color: {STATUS_INFO}; font-size: 11px;")
        src_layout.addRow(QLabel(), self.ref_badge)
        left_layout.addWidget(self.src_group)

        # 2. Emplacement Destination & Traçabilité
        self.dest_group = QGroupBox()
        dest_layout = QFormLayout(self.dest_group)
        dest_layout.setVerticalSpacing(8)
        dest_layout.setHorizontalSpacing(10)

        self.dest_combo = LocationTreeComboBox(self.location_manager)

        # Code-barres avec bouton Générer inline
        bc_container = QWidget()
        bc_layout = QHBoxLayout(bc_container)
        bc_layout.setContentsMargins(0, 0, 0, 0)
        bc_layout.setSpacing(6)

        self.inp_barcode = QLineEdit()
        self.inp_barcode.textChanged.connect(self._on_barcode_text_changed)

        self.btn_gen_barcode = QPushButton()
        self.btn_gen_barcode.setCursor(Qt.PointingHandCursor)
        self.btn_gen_barcode.setMinimumHeight(34)
        self.btn_gen_barcode.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_gen_barcode.clicked.connect(self._on_generate_barcode)

        bc_layout.addWidget(self.inp_barcode, 1)
        bc_layout.addWidget(self.btn_gen_barcode)

        self.lbl_barcode_status = QLabel()
        self.lbl_barcode_status.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")

        # Options d'impression
        print_container = QWidget()
        print_layout = QHBoxLayout(print_container)
        print_layout.setContentsMargins(0, 0, 0, 0)
        print_layout.setSpacing(8)

        self.cb_print = QCheckBox()
        self.cb_print.setChecked(True)

        self.spin_copies = QSpinBox()
        self.spin_copies.setRange(1, 100)
        self.spin_copies.setValue(1)
        self.cb_print.toggled.connect(self._update_print_copies_state)

        print_layout.addWidget(self.cb_print)
        print_layout.addWidget(self.spin_copies)
        print_layout.addStretch()

        self.lbl_dest_key = QLabel()
        self.lbl_bc_key = QLabel()
        self.lbl_print_key = QLabel()
        dest_layout.addRow(self.lbl_dest_key, self.dest_combo)
        dest_layout.addRow(self.lbl_bc_key, bc_container)
        dest_layout.addRow(QLabel(), self.lbl_barcode_status)
        dest_layout.addRow(self.lbl_print_key, print_container)
        left_layout.addWidget(self.dest_group)
        left_layout.addStretch()

        cols_layout.addWidget(left_widget, 1)

        # =====================================================================
        # COLONNE DROITE : Paramètres de Déconditionnement & Aperçu
        # =====================================================================
        right_widget = QWidget()
        right_widget.setStyleSheet("background-color: #ffffff;")
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        # 3. Paramètres de Déconditionnement
        self.decond_group = QGroupBox()
        decond_layout = QVBoxLayout(self.decond_group)
        decond_layout.setSpacing(8)

        # Modèle préconfiguré
        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self.lbl_preset = QLabel()
        self.lbl_preset.setMinimumWidth(130)
        self.combo_preset = QComboBox()
        self._populate_presets()
        self.combo_preset.currentIndexChanged.connect(self._on_preset_changed)

        preset_row.addWidget(self.lbl_preset)
        preset_row.addWidget(self.combo_preset, 1)
        decond_layout.addLayout(preset_row)

        # Grille pour Quantité et Facteur côte à côte (Distribution en largeur !)
        grid_params = QGridLayout()
        grid_params.setHorizontalSpacing(12)
        grid_params.setVerticalSpacing(4)

        self.lbl_qty_to_unpack = QLabel()
        self.lbl_qty_to_unpack.setStyleSheet("font-weight: 500; font-size: 12px; color: #2c3e50;")

        self.spin_qty = QSpinBox()
        max_q = max(1, curr_stock)
        self.spin_qty.setRange(1, max_q)
        self.spin_qty.setValue(1)
        self.spin_qty.setSuffix(f" {self.current_source_unit}")
        self.spin_qty.valueChanged.connect(self._recalculate_preview)

        self.lbl_factor = QLabel()
        self.lbl_factor.setStyleSheet("font-weight: 500; font-size: 12px; color: #2c3e50;")

        self.spin_factor = QDoubleSpinBox()
        self.spin_factor.setRange(0.01, 1000000.0)
        self.spin_factor.setDecimals(2)
        self.spin_factor.setValue(self.prod_units['Usage_Qty_Per_Stock_Unit'])
        self.spin_factor.valueChanged.connect(self._recalculate_preview)

        grid_params.addWidget(self.lbl_qty_to_unpack, 0, 0)
        grid_params.addWidget(self.lbl_factor, 0, 1)
        grid_params.addWidget(self.spin_qty, 1, 0)
        grid_params.addWidget(self.spin_factor, 1, 1)
        decond_layout.addLayout(grid_params)

        # Nom Unité Détail
        unit_row = QHBoxLayout()
        unit_row.setSpacing(8)
        self.lbl_target_unit = QLabel()
        self.lbl_target_unit.setMinimumWidth(130)
        self.inp_target_unit = QLineEdit(self.prod_units['Usage_Unit'])
        self.inp_target_unit.textChanged.connect(self._recalculate_preview)
        unit_row.addWidget(self.lbl_target_unit)
        unit_row.addWidget(self.inp_target_unit, 1)
        decond_layout.addLayout(unit_row)

        right_layout.addWidget(self.decond_group)

        # 4. Aperçu du Résultat
        self.prev_group = QGroupBox()
        prev_layout = QVBoxLayout(self.prev_group)
        prev_layout.setSpacing(6)

        self.prev_frame = QFrame()
        self.prev_frame.setObjectName("UnpackPreviewFrame")
        self.prev_frame.setStyleSheet(self._preview_frame_qss())
        pf_layout = QVBoxLayout(self.prev_frame)
        pf_layout.setSpacing(6)
        pf_layout.setContentsMargins(6, 6, 6, 6)

        self.lbl_result_qty = QLabel()
        self.lbl_result_qty.setStyleSheet("font-size: 13px; font-weight: bold; color: #117a65;")
        self.lbl_result_cost = QLabel()
        self.lbl_result_cost.setStyleSheet("font-size: 12px; color: #16a085; font-weight: 500;")
        self.lbl_result_remain = QLabel()
        self.lbl_result_remain.setStyleSheet("font-size: 12px; color: #566573;")

        pf_layout.addWidget(self.lbl_result_qty)
        pf_layout.addWidget(self.lbl_result_cost)
        pf_layout.addWidget(self.lbl_result_remain)
        prev_layout.addWidget(self.prev_frame)

        self.lbl_note = QLabel()
        self.lbl_note.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        self.lbl_note.setWordWrap(True)
        prev_layout.addWidget(self.lbl_note)

        right_layout.addWidget(self.prev_group)
        right_layout.addStretch()

        cols_layout.addWidget(right_widget, 1)

        scroll.setWidget(content_widget)
        outer_layout.addWidget(scroll)

        self._recalculate_preview()

    def _populate_presets(self):
        curr_idx = self.combo_preset.currentIndex() if self.combo_preset.count() > 0 else 0
        self.combo_preset.blockSignals(True)
        self.combo_preset.clear()
        ou = self.prod_units['Ordering_Unit']
        su = self.prod_units['Stock_Unit']
        sq = self.prod_units['Stock_Qty_Per_Order_Unit']
        uu = self.prod_units['Usage_Unit']
        uq = self.prod_units['Usage_Qty_Per_Stock_Unit']
        self.combo_preset.addItem(
            tr("inventory.dialogs.unpack_transfer.preset_detail", uu=uu, su=su, uq=f"{uq:g}"),
            {"target_unit": uu, "factor": uq, "source_unit": su},
        )
        if sq > 1 and su.lower() != ou.lower():
            self.combo_preset.addItem(
                tr("inventory.dialogs.unpack_transfer.preset_stock", su=su, ou=ou, sq=f"{sq:g}"),
                {"target_unit": su, "factor": sq, "source_unit": ou},
            )
        if sq > 1 and uq > 1:
            direct_ratio = sq * uq
            self.combo_preset.addItem(
                tr("inventory.dialogs.unpack_transfer.preset_direct", uu=uu, ou=ou, ratio=f"{direct_ratio:g}"),
                {"target_unit": uu, "factor": direct_ratio, "source_unit": ou},
            )
        self.combo_preset.addItem(tr("inventory.dialogs.unpack_transfer.preset_custom"), None)
        if 0 <= curr_idx < self.combo_preset.count():
            self.combo_preset.setCurrentIndex(curr_idx)
        self.combo_preset.blockSignals(False)

    def _update_print_copies_state(self, checked=None):
        is_checked = self.cb_print.isChecked() if checked is None else bool(checked)
        set_enabled_with_reason(
            self.spin_copies,
            is_checked,
            tr("inventory.dialogs.unpack_transfer.copies_disabled_tip"),
            tr("inventory.dialogs.unpack_transfer.copies_enabled_tip"),
        )

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        prod_name = self.batch.get('Product_Name') or tr("inventory.common.product")
        self.setWindowTitle(tr("inventory.dialogs.unpack_transfer.title", product=prod_name))
        self.src_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_source"))
        self.lbl_src_prod_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_product"))
        self.lbl_src_lot_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_lot"))
        self.lbl_src_loc_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_curr_loc"))
        self.lbl_src_stock_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_stock_avail"))
        self.lbl_lot.setText(
            tr(
                "inventory.dialogs.unpack_transfer.lot_exp_fmt",
                lot=self.batch.get('Lot_Number', '---'),
                exp=str(self.batch.get('Expiry_Date', '---'))[:10],
            )
        )
        if not self.batch.get('Location_Name'):
            self.lbl_curr_loc.setText(tr("inventory.common.unknown"))
        ou = self.prod_units['Ordering_Unit']
        su = self.prod_units['Stock_Unit']
        sq = self.prod_units['Stock_Qty_Per_Order_Unit']
        uu = self.prod_units['Usage_Unit']
        uq = self.prod_units['Usage_Qty_Per_Stock_Unit']
        self.ref_badge.setText(
            tr("inventory.dialogs.unpack_transfer.ref_badge_html", ou=ou, sq=f"{sq:g}", su=su, uq=f"{uq:g}", uu=uu)
        )

        self.dest_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_dest"))
        self.lbl_dest_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_dest"))
        self.lbl_bc_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_barcode"))
        self.lbl_print_key.setText(tr("inventory.dialogs.unpack_transfer.lbl_print"))
        self.inp_barcode.setPlaceholderText(tr("inventory.dialogs.unpack_transfer.barcode_placeholder"))
        self.btn_gen_barcode.setText(tr("inventory.dialogs.unpack_transfer.btn_gen_barcode"))
        self.btn_gen_barcode.setToolTip(tr("inventory.dialogs.unpack_transfer.btn_gen_barcode_tip"))
        self._on_barcode_text_changed(self.inp_barcode.text())
        self.cb_print.setText(tr("inventory.dialogs.unpack_transfer.chk_print"))
        self.spin_copies.setSuffix(tr("inventory.dialogs.unpack_transfer.copies_suffix"))
        self._update_print_copies_state()

        self.decond_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_order"))
        self.lbl_preset.setText(tr("inventory.dialogs.unpack_transfer.lbl_preset"))
        self._populate_presets()
        self.lbl_qty_to_unpack.setText(tr("inventory.dialogs.unpack_transfer.lbl_qty_to_unpack", unit=self.current_source_unit))
        self.lbl_factor.setText(tr("inventory.dialogs.unpack_transfer.lbl_factor"))
        self.spin_factor.setToolTip(tr("inventory.dialogs.unpack_transfer.factor_tip"))
        self.lbl_target_unit.setText(tr("inventory.dialogs.unpack_transfer.lbl_target_unit"))
        self.inp_target_unit.setPlaceholderText(tr("inventory.dialogs.unpack_transfer.target_unit_placeholder"))

        self.prev_group.setTitle(tr("inventory.dialogs.unpack_transfer.grp_preview"))
        self.prev_frame.setStyleSheet(self._preview_frame_qss())
        self.lbl_note.setText(tr("inventory.dialogs.unpack_transfer.preview_note_html"))
        self._recalculate_preview()
        _retranslate_base_dialog_buttons(self)

    def _on_generate_barcode(self):
        new_bc = None
        if self.batch_manager and hasattr(self.batch_manager, 'generate_unique_barcode'):
            try:
                new_bc = self.batch_manager.generate_unique_barcode()
            except Exception as e:
                logging.error(f"Error generating unique barcode: {e}")

        if not new_bc:
            import time
            base = "200" + str(int(time.time()))[-9:]
            odds = sum(int(base[i]) for i in range(0, 12, 2))
            evens = sum(int(base[i]) for i in range(1, 12, 2))
            check = (10 - ((odds + (evens * 3)) % 10)) % 10
            new_bc = base + str(check)

        self.inp_barcode.setText(new_bc)

    def _on_barcode_text_changed(self, text):
        clean_code = text.strip()
        if not clean_code:
            self.lbl_barcode_status.setText(tr("inventory.dialogs.unpack_transfer.barcode_auto_status"))
            self.lbl_barcode_status.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
            return

        if self.batch_manager and hasattr(self.batch_manager, 'is_barcode_available'):
            try:
                is_avail, err = self.batch_manager.is_barcode_available(clean_code)
                if is_avail:
                    self.lbl_barcode_status.setText(tr("inventory.dialogs.unpack_transfer.barcode_valid_status"))
                    self.lbl_barcode_status.setStyleSheet(f"color: {STATUS_SUCCESS}; font-size: 11px; font-weight: 700;")
                else:
                    self.lbl_barcode_status.setText(f"{err}")
                    self.lbl_barcode_status.setStyleSheet(f"color: {STATUS_DANGER}; font-size: 11px; font-weight: 700;")
            except Exception as e:
                self.lbl_barcode_status.setText(tr("inventory.dialogs.unpack_transfer.barcode_err_status", error=e))
                self.lbl_barcode_status.setStyleSheet(f"color: {STATUS_WARN}; font-size: 11px;")

    def _on_preset_changed(self, index):
        data = self.combo_preset.currentData()
        if data:
            target_unit = data.get('target_unit') or tr("inventory.dialogs.unpack_transfer.unit_piece")
            factor = float(data.get('factor', 1.0))
            source_unit = data.get('source_unit', self.current_source_unit)

            self.current_source_unit = source_unit
            self.lbl_qty_to_unpack.setText(tr("inventory.dialogs.unpack_transfer.lbl_qty_to_unpack", unit=source_unit))
            self.inp_target_unit.setText(target_unit)
            self.spin_factor.setValue(factor)
            self.spin_qty.setSuffix(f" {source_unit}")

            self._recalculate_preview()

    def _recalculate_preview(self):
        qty_src = self.spin_qty.value()
        factor = self.spin_factor.value()
        unit_tgt = self.inp_target_unit.text().strip() or tr("inventory.dialogs.unpack_transfer.unit_generic")
        src_unit = self.current_source_unit

        target_total_qty = int(qty_src * factor)

        unit_price_src = float(self.batch.get('Unit_Price_Received', 0.0))
        target_unit_cost = unit_price_src / factor if factor > 0 else 0.0

        curr_stock = quantity_to_int(self.batch.get('Quantity_Current', 0))
        remaining = max(0, curr_stock - qty_src)

        self.lbl_result_qty.setText(
            tr(
                "inventory.dialogs.unpack_transfer.preview_qty_html",
                total_qty=format_quantity(target_total_qty),
                unit_tgt=unit_tgt,
                qty_src=format_quantity(qty_src),
                src_unit=src_unit,
            )
        )
        self.lbl_result_cost.setText(
            tr(
                "inventory.dialogs.unpack_transfer.preview_cost_html",
                cost=format_money(target_unit_cost, 'DA'),
                unit_tgt=unit_tgt,
            )
        )
        self.lbl_result_remain.setText(
            tr(
                "inventory.dialogs.unpack_transfer.preview_remain_html",
                remaining=format_quantity(remaining),
                src_unit=src_unit,
            )
        )

    def accept(self):
        # 1. Validation de la quantité
        qty_to_unpack = self.spin_qty.value()
        curr_stock = quantity_to_int(self.batch.get('Quantity_Current', 0))
        if qty_to_unpack <= 0:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_qty_positive"))
            return
        if qty_to_unpack > curr_stock:
            QMessageBox.warning(
                self,
                tr("inventory.common.validation_title"),
                tr("inventory.dialogs.unpack_transfer.val_qty_insufficient", curr_stock=curr_stock, unit=self.current_source_unit),
            )
            return

        # 2. Validation du facteur de conversion
        if self.spin_factor.value() <= 0:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_factor_positive"))
            return

        # 3. Validation de l'unité cible
        unit_tgt = self.inp_target_unit.text().strip()
        if not unit_tgt:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_unit_required"))
            self.inp_target_unit.setFocus()
            return

        # 4. Validation de la destination
        dest_id = self.dest_combo.get_current_location_id()
        if not dest_id:
            QMessageBox.warning(self, tr("inventory.common.validation_title"), tr("inventory.dialogs.unpack_transfer.val_dest_required"))
            return

        # 5. Validation du code-barres spécifique
        custom_bc = self.inp_barcode.text().strip()
        if custom_bc and self.batch_manager and hasattr(self.batch_manager, 'is_barcode_available'):
            is_avail, err = self.batch_manager.is_barcode_available(custom_bc)
            if not is_avail:
                QMessageBox.warning(
                    self,
                    tr("inventory.dialogs.unpack_transfer.val_barcode_title"),
                    tr("inventory.dialogs.unpack_transfer.val_barcode_msg", err=err),
                )
                self.inp_barcode.setFocus()
                return

        super().accept()

    def get_data(self):
        return {
            'qty_to_unpack': self.spin_qty.value(),
            'conversion_factor': float(self.spin_factor.value()),
            'source_unit': self.current_source_unit,
            'target_unit': self.inp_target_unit.text().strip() or tr("inventory.dialogs.unpack_transfer.unit_generic"),
            'selling_price_ht': None,  # Automatiquement calculé et hérité depuis le produit d'origine
            'dest_id': self.dest_combo.get_current_location_id(),
            'custom_barcode': self.inp_barcode.text().strip() or None,
            'print_label': self.cb_print.isChecked(),
            'print_copies': self.spin_copies.value()
        }
