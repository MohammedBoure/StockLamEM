# ui/widgets/master_data/products_tab.py - Version Française Mise à Jour (Sans Code-barres ni Qté / Commande)

import logging
import time
import traceback
import shiboken6
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
                               QTableWidgetItem, QHeaderView, QPushButton, QLineEdit, 
                               QMessageBox, QAbstractItemView, QSizePolicy)
from PySide6.QtCore import Qt, QTimer
from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.widgets.flow_layout import FlowLayout
from .dialogs import ProductDialog

class ProductsTab(QWidget):
    """
    Onglet de gestion du registre des produits (Master Data).
    Mise à jour : Suppression des colonnes "Code-barres" et "Qté / Commande" comme demandé.
    Affichage clair et utile des informations essentielles.
    """
    def __init__(self, data_manager, defer_initial_load: bool = False):
        super().__init__()
        self.data_manager = data_manager
        self._products = []
        self._has_loaded = False
        self._last_load_monotonic = 0.0
        self._auto_reload_interval_seconds = 15.0
        self._load_timer = QTimer(self)
        self._load_timer.setSingleShot(True)
        self._load_timer.timeout.connect(self._on_scheduled_load)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(200)
        self._search_timer.timeout.connect(self.load_products_data)
        self.init_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if not defer_initial_load and is_sync_test_mode():
            self.load_products_data()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # --- Barre d'outils ---
        toolbar = FlowLayout(margin=0, h_spacing=8, v_spacing=6)
        self.search_input = QLineEdit()
        self.search_input.setMinimumHeight(35)
        self.search_input.setMinimumWidth(180)
        self.search_input.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.search_input.textChanged.connect(self._on_search_changed)

        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS
        from ui.icons import apply_button_icon
        self.btn_add = QPushButton()
        apply_button_icon(self.btn_add, "plus_white", 15)
        self.btn_add.setMinimumHeight(35)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.open_add_dialog)

        self.btn_refresh = QPushButton()
        apply_button_icon(self.btn_refresh, "refresh", 15)
        self.btn_refresh.setMinimumHeight(35)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_products_data)
        
        toolbar.addWidget(self.search_input)
        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_refresh)
        layout.addLayout(toolbar)

        # --- Tableau avec colonnes essentielles uniquement ---
        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        self.table.setColumnCount(8)

        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        header.setMinimumSectionSize(80)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col in (2, 3, 4, 5, 6, 7):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setColumnHidden(0, True)  # إخفاء عمود ID

        self.table.doubleClicked.connect(self.open_edit_dialog)
        layout.addWidget(self.table)

        # --- Boutons d'actions ---
        actions = QHBoxLayout()
        self.btn_edit = QPushButton()
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.open_edit_dialog)
        
        self.btn_delete = QPushButton()
        apply_button_icon(self.btn_delete, "trash", 15)
        self.btn_delete.setMinimumHeight(34)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_product)
        
        actions.addStretch()
        actions.addWidget(self.btn_edit)
        actions.addWidget(self.btn_delete)
        layout.addLayout(actions)

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.search_input.setPlaceholderText(tr("master_data.products.search_placeholder"))
        self.btn_add.setText(tr("master_data.products.btn_add"))
        self.btn_refresh.setText(tr("master_data.products.btn_refresh"))
        self.table.setHorizontalHeaderLabels([
            tr("master_data.products.headers.id"),
            tr("master_data.products.headers.name"),
            tr("master_data.products.headers.ref"),
            tr("master_data.products.headers.family"),
            tr("master_data.products.headers.brand"),
            tr("master_data.products.headers.min_stock"),
            tr("master_data.products.headers.alerts"),
            tr("master_data.products.headers.barcode"),
        ])
        self.btn_edit.setText(tr("master_data.products.btn_edit"))
        self.btn_delete.setText(tr("master_data.products.btn_delete"))
        if self._products:
            self._render_products_table(self._products)

    def _on_search_changed(self):
        if is_sync_test_mode():
            self.load_products_data()
        else:
            self._search_timer.start()

    def _create_centered_item(self, text, is_numeric=False):
        item = QTableWidgetItem(str(text) if text is not None else '---')
        item.setTextAlignment(Qt.AlignCenter)
        if is_numeric and text is not None:
            try:
                item.setData(Qt.EditRole, float(text))
            except:
                pass
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        return item

    def ensure_loaded(self, force: bool = False):
        now = time.monotonic()
        if force or not self._has_loaded or (now - self._last_load_monotonic) >= self._auto_reload_interval_seconds:
            if not self._load_timer.isActive():
                self._load_timer.start(0)

    def _on_scheduled_load(self):
        if shiboken6.isValid(self):
            self.load_products_data()

    def showEvent(self, event):
        super().showEvent(event)
        self.ensure_loaded()

    def _render_products_table(self, products):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for row_idx, product in enumerate(products):
            self.table.insertRow(row_idx)

            # 0. ID + données complètes
            id_item = QTableWidgetItem()
            id_item.setData(Qt.EditRole, product['Product_ID'])
            id_item.setData(Qt.UserRole, product)
            self.table.setItem(row_idx, 0, id_item)

            # 1. Nom du Produit
            self.table.setItem(row_idx, 1, self._create_centered_item(product['Product_Name']))

            # 2. Réf unique
            ref_val = str(product.get('Primary_Ref') or product.get('Manuf_Cat_No') or '').strip() or '---'
            self.table.setItem(row_idx, 2, self._create_centered_item(ref_val))

            # 3. Famille
            self.table.setItem(row_idx, 3, self._create_centered_item(product.get('Family_Name', '---')))

            # 4. Marque
            self.table.setItem(row_idx, 4, self._create_centered_item(product.get('Manuf_Name', '---')))

            # 5. Seuil Min
            min_stock = product.get('Minimum_Stock_Level', 0)
            self.table.setItem(row_idx, 5, self._create_centered_item(min_stock, is_numeric=True))

            # 6. Alertes
            show_alerts = product.get('Show_In_Alerts', False)
            alert_text = tr("master_data.products.val_yes") if show_alerts else tr("master_data.products.val_no")
            self.table.setItem(row_idx, 6, self._create_centered_item(alert_text))

            # 7. Code-Barres
            bc_val = str(product.get('Barcode') or '').strip() or '---'
            self.table.setItem(row_idx, 7, self._create_centered_item(bc_val))

        self.table.setSortingEnabled(True)

    def load_products_data(self):
        if self._load_timer.isActive():
            self._load_timer.stop()
        if self._search_timer.isActive():
            self._search_timer.stop()

        search_term = self.search_input.text().strip()
        products_mgr = getattr(self.data_manager, "products", None)
        if products_mgr is None:
            return

        def _fetch():
            return products_mgr.search_products(search_term) or []

        def _on_success(products):
            self._products = list(products)
            self._has_loaded = True
            self._last_load_monotonic = time.monotonic()
            self._render_products_table(self._products)
            logging.info(f"{len(self._products)} produits chargés dans le tableau.")

        def _on_error(e):
            logging.error(f"Erreur lors du chargement des produits : {e}", exc_info=True)
            if self.isVisible():
                QMessageBox.critical(self, tr("master_data.products.title_error"), tr("master_data.products.msg_load_error", error=e))

        run_async(
            self,
            "products_load",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def open_add_dialog(self):
        try:
            manufacturers = self.data_manager.manufacturers.get_all_manufacturers()
            families = self.data_manager.families.get_all_families()
            
            barcode_gen = getattr(self.data_manager.products, "generate_new_barcode", None)
            dialog = ProductDialog(
                manufacturers,
                [],
                families,
                [],
                parent=self,
                barcode_generator=barcode_gen,
                data_manager=self.data_manager,
            )
            if dialog.exec():
                product_data = dialog.get_data()
                if not product_data:
                    QMessageBox.warning(self, tr("master_data.products.title_error"), tr("master_data.products.msg_no_form_data"))
                    return
                    
                is_split_family = bool(product_data.get("Is_Split_Family"))
                if not is_split_family and product_data.get("Family_ID") is not None:
                    for fam in (families or []):
                        if fam.get("Family_ID") == product_data.get("Family_ID") or str(fam.get("Family_ID")) == str(product_data.get("Family_ID")):
                            is_split_family = ProductDialog._is_truthy_flag(fam.get("Is_Split"))
                            break

                if is_split_family and hasattr(self.data_manager.products, "add_split_products"):
                    created = self.data_manager.products.add_split_products(product_data)
                    if isinstance(created, (list, tuple)) and len(created) >= 2:
                        self.load_products_data()
                        QMessageBox.information(
                            self,
                            tr("master_data.products.title_split_success"),
                            tr(
                                "master_data.products.msg_split_created",
                                int_name=created[0].get("Product_Name", ""),
                                int_bc=created[0].get("Barcode", ""),
                                ext_name=created[1].get("Product_Name", ""),
                                ext_bc=created[1].get("Barcode", ""),
                            ),
                        )
                    else:
                        QMessageBox.warning(self, tr("master_data.products.title_error"), tr("master_data.products.msg_add_db_fail"))
                    return

                success = self.data_manager.products.add_product(product_data)
                if success:
                    self.load_products_data()
                else:
                    QMessageBox.warning(self, tr("master_data.products.title_error"), tr("master_data.products.msg_add_db_fail"))
        except Exception as e:
            logging.error(f"Exception ajout produit : {traceback.format_exc()}")
            QMessageBox.critical(self, tr("master_data.products.title_error"), tr("master_data.products.msg_add_fail", error=e))

    def open_edit_dialog(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, tr("master_data.products.title_info"), tr("master_data.products.msg_select_edit"))
            return

        product_data = self.table.item(row, 0).data(Qt.UserRole)
        if not product_data:
            QMessageBox.warning(self, tr("master_data.products.title_error"), tr("master_data.products.msg_no_product_data"))
            return
        
        try:
            manufacturers = self.data_manager.manufacturers.get_all_manufacturers()
            families = self.data_manager.families.get_all_families()

            barcode_gen = getattr(self.data_manager.products, "generate_new_barcode", None)
            dialog = ProductDialog(
                manufacturers, 
                [], 
                families, 
                [], 
                parent=self, 
                data=product_data,
                barcode_generator=barcode_gen,
                data_manager=self.data_manager,
            )
            
            if dialog.exec():
                new_data = dialog.get_data()
                if new_data:
                    res = self.data_manager.products.update_product(product_data['Product_ID'], new_data)
                    if isinstance(res, tuple):
                        ok, err_msg = res
                    else:
                        ok, err_msg = bool(res), tr("master_data.products.msg_update_db_fail")
                    if ok:
                        self.load_products_data()
                    else:
                        QMessageBox.warning(self, tr("master_data.products.title_error"), err_msg or tr("master_data.products.msg_update_db_fail"))
                
        except Exception as e:
            logging.error(f"Erreur édition produit : {traceback.format_exc()}")
            QMessageBox.critical(self, tr("master_data.products.title_error"), tr("master_data.products.msg_edit_error", error=e))

    def delete_product(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, tr("master_data.products.title_warning"), tr("master_data.products.msg_select_delete"))
            return

        product_data = self.table.item(row, 0).data(Qt.UserRole)
        confirm = QMessageBox.question(self, tr("master_data.products.title_confirm"), 
                                       tr("master_data.products.msg_delete_confirm", name=product_data['Product_Name']),
                                       QMessageBox.Yes | QMessageBox.No)
        
        if confirm == QMessageBox.Yes:
            try:
                if self.data_manager.products.delete_product(product_data['Product_ID']):
                    self.load_products_data()
                else:
                    QMessageBox.warning(self, tr("master_data.products.title_warning"), tr("master_data.products.msg_delete_blocked"))
            except Exception as e:
                logging.error(f"Erreur suppression : {traceback.format_exc()}")
                QMessageBox.critical(self, tr("master_data.products.title_error"), tr("master_data.products.msg_delete_fail", error=e))
