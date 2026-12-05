# ui/widgets/master_data/products_tab.py - Version Française Mise à Jour (Sans Code-barres ni Qté / Commande)

import logging
import traceback
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
                               QTableWidgetItem, QHeaderView, QPushButton, QLineEdit, 
                               QMessageBox)
from PySide6.QtCore import Qt
from i18n import get_translator, is_rtl, tr
from .dialogs import ProductDialog

class ProductsTab(QWidget):
    """
    Onglet de gestion du registre des produits (Master Data).
    Mise à jour : Suppression des colonnes "Code-barres" et "Qté / Commande" comme demandé.
    Affichage clair et utile des informations essentielles.
    """
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self._initialized = False
        self.init_ui()
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self.load_products_data()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # --- Barre d'outils ---
        toolbar = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Rechercher un produit (Nom, Famille, Marque, Unité)...")
        self.search_input.setMinimumHeight(35)
        self.search_input.textChanged.connect(self.load_products_data)

        from ui.theme_tokens import PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, CLEAN_TABLE_QSS
        from ui.icons import apply_button_icon
        self.btn_add = QPushButton("Ajouter un Nouveau Produit")
        apply_button_icon(self.btn_add, "plus_white", 15)
        self.btn_add.setMinimumHeight(35)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.open_add_dialog)

        self.btn_refresh = QPushButton("Actualiser")
        apply_button_icon(self.btn_refresh, "refresh", 15)
        self.btn_refresh.setMinimumHeight(35)
        self.btn_refresh.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_refresh.clicked.connect(self.load_products_data)
        
        toolbar.addWidget(self.search_input, 1)
        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_refresh)
        layout.addLayout(toolbar)

        # --- Tableau avec colonnes sélectionnées ---
        self.table = QTableWidget()
        self.table.setStyleSheet(CLEAN_TABLE_QSS)
        columns = [
            "ID",                  # 0 - مخفية
            "Nom du Produit",      # 1
            "Réf",                 # 2
            "Famille",             # 3
            "Marque",              # 4
            "Unité Stock",         # 5
            "Unité Commande",      # 6
            "Seuil Min",           # 7
            "Température",         # 8
            "Automate Préféré",    # 9
            "Alertes",             # 10
            "Groupe Vente"         # 11
        ]
        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)

        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setDefaultSectionSize(45)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setColumnHidden(0, True)  # إخفاء عمود ID

        self.table.doubleClicked.connect(self.open_edit_dialog)
        layout.addWidget(self.table)

        # --- Boutons d'actions ---
        actions = QHBoxLayout()
        self.btn_edit = QPushButton("Modifier le Produit Sélectionné")
        apply_button_icon(self.btn_edit, "edit", 15)
        self.btn_edit.setMinimumHeight(34)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.open_edit_dialog)
        
        self.btn_delete = QPushButton("Supprimer")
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
            tr("master_data.products.headers.stock_unit"),
            tr("master_data.products.headers.order_unit"),
            tr("master_data.products.headers.min_stock"),
            tr("master_data.products.headers.temperature"),
            tr("master_data.products.headers.automate"),
            tr("master_data.products.headers.alerts"),
            tr("master_data.products.headers.pos_group"),
        ])
        self.btn_edit.setText(tr("master_data.products.btn_edit"))
        self.btn_delete.setText(tr("master_data.products.btn_delete"))
        if self._initialized:
            self.load_products_data()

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
    
    def showEvent(self, event):
        super().showEvent(event)
        self.load_products_data()

    def load_products_data(self):
        try:
            self.table.setSortingEnabled(False)
            search_term = self.search_input.text().strip()
            products = self.data_manager.products.search_products(search_term)
            
            all_automates = {}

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
                
                # 5. Unité Stock
                self.table.setItem(row_idx, 5, self._create_centered_item(product.get('Stock_Unit', '---')))
                
                # 6. Unité Commande
                self.table.setItem(row_idx, 6, self._create_centered_item(product.get('Ordering_Unit', '---')))
                
                # 7. Seuil Min
                min_stock = product.get('Minimum_Stock_Level', 0)
                self.table.setItem(row_idx, 7, self._create_centered_item(min_stock, is_numeric=True))
                
                # 8. Température
                temp = product.get('Storage_Temp_Req', '')
                temp_map = {
                    'Sec': tr("master_data.products.temp_sec"),
                    'Frigo': tr("master_data.products.temp_frigo"),
                    'Congélateur': tr("master_data.products.temp_freezer"),
                }
                temp_display = temp_map.get(temp, temp) if temp else tr("master_data.products.val_ambient")
                self.table.setItem(row_idx, 8, self._create_centered_item(temp_display))
                
                # 9. Automate Préféré ← مصحح هنا
                preferred_id = product.get('Preferred_Automate_ID')
                automate_name = all_automates.get(preferred_id, tr("master_data.products.val_none")) if preferred_id else tr("master_data.products.val_none")
                self.table.setItem(row_idx, 9, self._create_centered_item(automate_name))

                # 10. Alertes
                show_alerts = product.get('Show_In_Alerts', False)
                alert_text = tr("master_data.products.val_yes") if show_alerts else tr("master_data.products.val_no")
                self.table.setItem(row_idx, 10, self._create_centered_item(alert_text))

                # 11. Groupe Vente (Caisse)
                pos_grp = product.get('POS_Priority_Group')
                grp_text = tr("master_data.products.val_pos_list", group=pos_grp) if pos_grp else "---"
                self.table.setItem(row_idx, 11, self._create_centered_item(grp_text))

            self.table.setSortingEnabled(True)
            logging.info(f"{len(products)} produits chargés dans le tableau.")
        except Exception as e:
            logging.error(f"Erreur lors du chargement des produits : {traceback.format_exc()}")
            QMessageBox.critical(self, tr("master_data.products.title_error"), tr("master_data.products.msg_load_error", error=e))

    def open_add_dialog(self):
        try:
            manufacturers = self.data_manager.manufacturers.get_all_manufacturers()
            families = self.data_manager.families.get_all_families()
            
            dialog = ProductDialog(manufacturers, [], families, [], parent=self)
            if dialog.exec():
                product_data = dialog.get_data()
                if not product_data:
                    QMessageBox.warning(self, tr("master_data.products.title_error"), tr("master_data.products.msg_no_form_data"))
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

            dialog = ProductDialog(
                manufacturers, 
                [], 
                families, 
                [], 
                parent=self, 
                data=product_data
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
