# ui/widgets/settings/user_management_tab.py

import json
import logging
import shiboken6
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
    QTableWidgetItem, QPushButton, QHeaderView, QMessageBox, 
    QAbstractItemView, QFormLayout, QLineEdit, QComboBox,
    QTreeWidget, QTreeWidgetItem, QLabel, QDialogButtonBox
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QBrush
import qtawesome as qta
from ui.async_loader import (
    attach_loading_bar,
    is_sync_test_mode,
    run_async,
    set_loading,
)
from ui.widgets.master_data.dialogs import BaseDialog
from i18n import get_translator, is_rtl, tr

logger = logging.getLogger(__name__)

SYSTEM_PERMISSIONS = {
    "1. TABLEAU_DE_BORD": {
        "label": "Tableau de Bord",
        "icon": "fa5s.chart-pie",
        "perms": {
            "nav_dashboard": "Accès au Tableau de bord",
            "tab_dash_overview": "Vue d'ensemble",
            "tab_dash_alerts": "Alertes"
        }
    },
    "2. DONNEES_DE_BASE": {
        "label": "Données de Base",
        "icon": "fa5s.layer-group",
        "perms": {
            "nav_data": "Accès aux Données de base",
            "tab_data_products": "Produits",
            "tab_data_families": "Familles",
            "tab_data_suppliers": "Fournisseurs",
            "tab_data_manufacturers": "Marque",
            "tab_data_decharge_types": "Types de Décharges",
            "tab_data_transporters": "Transporteurs"
        }
    },
    "2b. CLIENTS": {
        "label": "Clients",
        "icon": "fa5s.user-friends",
        "perms": {
            "nav_clients": "Accès aux Clients"
        }
    },
    "3. ACHATS": {
        "label": "Achats & Entrées",
        "icon": "fa5s.shopping-cart",
        "perms": {
            "nav_procurement": "Accès aux Achats",
            "tab_proc_reception": "Bons de Réceptions"
        }
    },
    "3a. RECLAMATIONS": {
        "label": "Réclamations",
        "icon": "fa5s.exclamation-circle",
        "perms": {
            "tab_proc_reclamation": "Accès aux Réclamations"
        }
    },
    "4. STOCK": {
        "label": "Stock & Magasin",
        "icon": "fa5s.boxes",
        "perms": {
            "nav_inventory": "Accès au Stock",
            "tab_inv_list": "1. Stock Actuel",
            "tab_inv_financials": "Voir les valeurs financières (Prix/Total)",
            "tab_inv_stock_auth": "Autoriser Sortie / Ajustement Stock"
        }
    },
    "7. TRACABILITE": {
        "label": "Traçabilité",
        "icon": "fa5s.history",
        "perms": {
            "nav_history": "Accès à la Traçabilité"
        }
    },
    "8. UTILISATEURS": {
        "label": "Utilisateurs",
        "icon": "fa5s.users",
        "perms": {
            "tab_users": "Accès aux Utilisateurs"
        }
    },
    "9. PARAMETRES": {
        "label": "Paramètres",
        "icon": "fa5s.sliders-h",
        "perms": {
            "nav_settings": "Accès aux Paramètres",
            "tab_config": "Informations du Laboratoire",
            "tab_auto_backup": "Sauvegarde Automatique",
            "tab_set_db": "Base de données",
            "tab_set_printer": "Imprimante",
            "tab_set_system": "Système",
            "tab_system_logs": "Logs Système",
            "tab_set_pdf": "Configuration PDF"
        }
    },
    "10. BUREAUX_WORKFLOW": {
        "label": "Bureaux",
        "icon": "fa5s.cash-register",
        "perms": {
            "nav_appliance_workflow": "Accès aux Bureaux",
            "tab_desk_order": "1. Commandes",
            "tab_desk_caisse": "2. Caisse",
            "tab_desk_dispatch": "3. Gestion Magasin",
            "tab_desk_credit_auth": "Autoriser Bon Crédit (Validation)",
            "tab_desk_dispatch_force_auth": "Autoriser Sortie Forcée (Admin)"
        }
    },
    "11. SAV_WORKSPACE": {
        "label": "Service Après-Vente (SAV)",
        "icon": "fa5s.wrench",
        "perms": {
            "nav_sav": "Accès au Service Après-Vente (SAV)",
            "tab_sav_all": "Toutes les Demandes",
            "tab_sav_received": "1. Réception (Dépôt)",
            "tab_sav_atelier": "2. En Atelier",
            "tab_sav_returned": "3. Prêts Restitution",
            "tab_sav_closed": "4. Clôturés & Livrés",
            "tab_sav_irreparable": "5. Irréparables"
        }
    },
    "12. VERSEMENT": {
        "label": "Versement",
        "icon": "fa5s.wallet",
        "perms": {
            "nav_versement": "Accès aux Versements"
        }
    },
    "13. PAIEMENT_LIVRAISON": {
        "label": "Paiement Livraison",
        "icon": "fa5s.truck",
        "perms": {
            "nav_paiement_livraison": "Accès au Paiement Livraison"
        }
    },
    "13b. CREDIT": {
        "label": "Crédit",
        "icon": "fa5s.file-contract",
        "perms": {
            "nav_credit": "Accès aux Crédits Clients"
        }
    },
    "14. TRESORERIE": {
        "label": "Trésorerie & Caisse",
        "icon": "fa5s.coins",
        "perms": {
            "nav_treasury": "Accès à la Trésorerie",
            "tab_treasury_journal": "Journal des Mouvements",
            "tab_treasury_balances": "Synthèse par Mode de Paiement"
        }
    },
    "15. DECHARGES": {
        "label": "Décharges",
        "icon": "fa5s.file-invoice-dollar",
        "perms": {
            "nav_decharges": "Accès aux Décharges"
        }
    }
}

PERM_GROUP_I18N_KEYS = {
    "1. TABLEAU_DE_BORD": "users.perm_groups.dashboard",
    "2. DONNEES_DE_BASE": "users.perm_groups.master_data",
    "2b. CLIENTS": "users.perm_groups.clients",
    "3. ACHATS": "users.perm_groups.procurement",
    "3a. RECLAMATIONS": "users.perm_groups.reclamations",
    "4. STOCK": "users.perm_groups.inventory",
    "7. TRACABILITE": "users.perm_groups.history",
    "8. UTILISATEURS": "users.perm_groups.users",
    "9. PARAMETRES": "users.perm_groups.settings",
    "10. BUREAUX_WORKFLOW": "users.perm_groups.bureaux",
    "11. SAV_WORKSPACE": "users.perm_groups.sav",
    "12. VERSEMENT": "users.perm_groups.versement",
    "13. PAIEMENT_LIVRAISON": "users.perm_groups.paiement_livraison",
    "13b. CREDIT": "users.perm_groups.credit",
    "14. TRESORERIE": "users.perm_groups.treasury",
    "15. DECHARGES": "users.perm_groups.decharges",
}

ROLE_I18N_KEYS = {
    "Admin": "users.roles.admin",
    "Manager": "users.roles.manager",
    "Technician": "users.roles.technician",
}


def _translate_role_label(db_role):
    key = ROLE_I18N_KEYS.get(db_role)
    return tr(key) if key else db_role


# =================================================================================
# 1. CLASS UserDialog (نافذة الإضافة والتعديل المدمجة مع شجرة الصلاحيات)
# =================================================================================
class UserDialog(BaseDialog):
    """Boîte de dialogue pour ajouter/modifier un utilisateur avec permissions granulaires"""
    def __init__(self, parent=None, data=None):
        title = tr("users.dialog.edit_title") if data else tr("users.dialog.add_title")
        super().__init__(title, parent)
        self.resize(850, 600)  # توسيع النافذة لتسع شجرة الصلاحيات
        self.data = data
        self._group_items = []
        self._perm_items = []
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        # الاعتماد على تخطيط أفقي لفصل البيانات الأساسية عن الصلاحيات
        main_layout = QHBoxLayout(self.form_widget)
        
        # --- اللوحة اليسرى (بيانات الحساب) ---
        left_widget = QWidget()
        form_layout = QFormLayout(left_widget)
        
        self.username_input = QLineEdit()
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        
        self.full_name_input = QLineEdit()
        self.role_combo = QComboBox()
        self.role_combo.addItem(tr("users.roles.admin"), "Admin")
        self.role_combo.addItem(tr("users.roles.manager"), "Manager")
        self.role_combo.addItem(tr("users.roles.technician"), "Technician")

        self.lbl_username = QLabel()
        self.lbl_password = QLabel()
        self.lbl_full_name = QLabel()
        self.lbl_role = QLabel()

        form_layout.addRow(self.lbl_username, self.username_input)
        form_layout.addRow(self.lbl_password, self.password_input)
        form_layout.addRow(self.lbl_full_name, self.full_name_input)
        form_layout.addRow(self.lbl_role, self.role_combo)
        
        main_layout.addWidget(left_widget, 1) # الوزن 1

        # --- اللوحة اليمنى (شجرة الصلاحيات) ---
        self.tree_perms = QTreeWidget()
        self.tree_perms.itemChanged.connect(self.handle_item_changed)
        self.build_permissions_tree()
        main_layout.addWidget(self.tree_perms, 2) # الوزن 2 لتكون أوسع

        # --- تعبئة البيانات إذا كنا في وضع التعديل ---
        if self.data:
            self.username_input.setText(self.data.get('Username', ''))
            self.full_name_input.setText(self.data.get('Full_Name', ''))
            
            db_role = self.data.get('Role', 'Technician')
            idx = self.role_combo.findData(db_role)
            if idx >= 0:
                self.role_combo.setCurrentIndex(idx)
            else:
                self.role_combo.setCurrentIndex(self.role_combo.findData('Technician'))
            
            # إسقاط الصلاحيات على الشجرة
            self.set_permissions(self.data.get('Permissions', {}))
        else:
            self.role_combo.currentIndexChanged.connect(
                lambda _idx: self._apply_role_defaults(self.role_combo.currentData())
            )
            self._apply_role_defaults(self.role_combo.currentData())

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)
        self.setWindowTitle(tr("users.dialog.edit_title") if self.data else tr("users.dialog.add_title"))

        if hasattr(self, "buttons") and self.buttons is not None:
            save_btn = self.buttons.button(QDialogButtonBox.Save)
            if save_btn:
                save_btn.setText(tr("common.save"))
            cancel_btn = self.buttons.button(QDialogButtonBox.Cancel)
            if cancel_btn:
                cancel_btn.setText(tr("common.cancel"))

        self.lbl_username.setText(tr("users.dialog.username_label"))
        self.lbl_password.setText(tr("users.dialog.password_label"))
        self.lbl_full_name.setText(tr("users.dialog.full_name_label"))
        self.lbl_role.setText(tr("users.dialog.role_label"))
        if self.data:
            self.password_input.setPlaceholderText(tr("users.dialog.password_placeholder_edit"))

        self.role_combo.blockSignals(True)
        for idx, role_code in enumerate(("Admin", "Manager", "Technician")):
            if idx < self.role_combo.count():
                self.role_combo.setItemText(idx, _translate_role_label(role_code))
        self.role_combo.blockSignals(False)

        self.tree_perms.setHeaderLabel(tr("users.dialog.perms_header"))
        self.tree_perms.blockSignals(True)
        for group_item, group_id, fallback_label in self._group_items:
            group_key = PERM_GROUP_I18N_KEYS.get(group_id)
            group_item.setText(0, tr(group_key, default=fallback_label) if group_key else fallback_label)
        for child_item, perm_key, fallback_label in self._perm_items:
            child_item.setText(0, tr(f"users.perms.{perm_key}", default=fallback_label))
        self.tree_perms.blockSignals(False)

    def _apply_role_defaults(self, role_name=None):
        """Applique des permissions par défaut selon le rôle lors de l'ajout d'un utilisateur."""
        if role_name is None:
            role_name = self.role_combo.currentData() or self.role_combo.currentText()
        all_keys = []
        for group in SYSTEM_PERMISSIONS.values():
            if "perms" in group:
                all_keys.extend(group["perms"].keys())

        if role_name in ('Admin', 'Administrateur'):
            self.set_permissions({k: True for k in all_keys})
        elif role_name in ('Manager', 'Responsable'):
            excluded = {"tab_set_db", "tab_system_logs", "tab_set_system"}
            self.set_permissions({k: (k not in excluded) for k in all_keys})
        else:
            tech_perms = {
                "nav_clients": True,
                "nav_inventory": True, "tab_inv_list": True,
                "nav_procurement": True, "tab_proc_reception": True,
                # Bureaux & SAV pour profil Technicien
                "nav_appliance_workflow": True,
                "tab_desk_order": True,
                "tab_desk_dispatch": True,
                "nav_sav": True,
                "tab_sav_all": True,
                "tab_sav_received": True,
                "tab_sav_atelier": True,
                "tab_sav_returned": True,
            }
            self.set_permissions(tech_perms)

    def build_permissions_tree(self):
        self.tree_perms.blockSignals(True)
        self.tree_perms.clear()
        self._group_items = []
        self._perm_items = []
        
        header_font = QFont()
        header_font.setBold(True)

        def _sort_key(item):
            prefix = item[0].split(".")[0].strip()
            num_part = "".join(ch for ch in prefix if ch.isdigit())
            alpha_part = "".join(ch for ch in prefix if not ch.isdigit())
            return (int(num_part) if num_part else 999, alpha_part)

        for group_id, content in sorted(SYSTEM_PERMISSIONS.items(), key=_sort_key):
            group_item = QTreeWidgetItem(self.tree_perms)
            group_key = PERM_GROUP_I18N_KEYS.get(group_id)
            group_label = tr(group_key, default=content["label"]) if group_key else content["label"]
            group_item.setText(0, group_label)
            group_item.setIcon(0, qta.icon(content["icon"], color="#d4af37"))
            
            group_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
            group_item.setCheckState(0, Qt.Unchecked)
            group_item.setFont(0, header_font)
            group_item.setForeground(0, QBrush(QColor("#2c3e50")))
            group_item.setBackground(0, QBrush(QColor("#F8FAFC")))
            self._group_items.append((group_item, group_id, content["label"]))

            if "perms" in content:
                for key, label in content["perms"].items():
                    child = QTreeWidgetItem(group_item)
                    child.setText(0, tr(f"users.perms.{key}", default=label))
                    child.setData(0, Qt.UserRole, key) # تخزين الـ Key (مثال: nav_dashboard)
                    child.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                    child.setCheckState(0, Qt.Unchecked)
                    self._perm_items.append((child, key, label))

        self.tree_perms.expandAll()
        self.tree_perms.blockSignals(False)

    def handle_item_changed(self, item, column):
        self.tree_perms.blockSignals(True)
        # إذا كان العنصر "أب" (مجموعة)
        if item.childCount() > 0:
            state = item.checkState(0)
            for i in range(item.childCount()):
                item.child(i).setCheckState(0, state)
        # إذا كان العنصر "ابن" (صلاحية مفردة)
        else:
            parent = item.parent()
            if parent:
                checked_count = sum(1 for i in range(parent.childCount()) if parent.child(i).checkState(0) == Qt.Checked)
                if checked_count == 0:
                    parent.setCheckState(0, Qt.Unchecked)
                elif checked_count == parent.childCount():
                    parent.setCheckState(0, Qt.Checked)
                else:
                    parent.setCheckState(0, Qt.PartiallyChecked)
        self.tree_perms.blockSignals(False)

    def set_permissions(self, perms_data):
        self.tree_perms.blockSignals(True)
        
        # تحويل النص إلى كائن برمجي إذا تم تمريره كنص
        if isinstance(perms_data, str):
            try: perms_data = json.loads(perms_data)
            except: perms_data = {}

        for i in range(self.tree_perms.topLevelItemCount()):
            group = self.tree_perms.topLevelItem(i)
            checked_children = 0
            for j in range(group.childCount()):
                child = group.child(j)
                key = child.data(0, Qt.UserRole)
                
                # فحص ما إذا كان المفتاح مفعلاً بناءً على الصلاحيات المخزنة فقط (دون اعتماد اسم الدور)
                is_checked = False
                if isinstance(perms_data, list):
                    is_checked = key in perms_data or (
                        key == "tab_desk_credit_auth" and "CREDIT_ADMIN_AUTHORIZE" in perms_data
                    )
                elif isinstance(perms_data, dict):
                    lookup_key = key
                    if key not in perms_data and key == "tab_desk_credit_auth" and "CREDIT_ADMIN_AUTHORIZE" in perms_data:
                        lookup_key = "CREDIT_ADMIN_AUTHORIZE"
                    if lookup_key in perms_data:
                        val = perms_data.get(lookup_key)
                        if isinstance(val, str):
                            is_checked = val.strip().lower() not in {"", "0", "false", "no", "none", "null"}
                        else:
                            is_checked = bool(val)
                
                if is_checked:
                    child.setCheckState(0, Qt.Checked)
                    checked_children += 1
                else:
                    child.setCheckState(0, Qt.Unchecked)
                    
            if checked_children == 0: group.setCheckState(0, Qt.Unchecked)
            elif checked_children == group.childCount(): group.setCheckState(0, Qt.Checked)
            else: group.setCheckState(0, Qt.PartiallyChecked)

        self.tree_perms.blockSignals(False)

    def get_selected_permissions(self):
        perms = {}
        if isinstance(self.data, dict):
            existing = self.data.get("Permissions")
            if isinstance(existing, str):
                try:
                    existing = json.loads(existing)
                except Exception:
                    existing = {}
            if isinstance(existing, dict):
                perms.update(existing)
        for i in range(self.tree_perms.topLevelItemCount()):
            group = self.tree_perms.topLevelItem(i)
            for j in range(group.childCount()):
                child = group.child(j)
                key = child.data(0, Qt.UserRole)
                if key:
                    perms[key] = (child.checkState(0) == Qt.Checked)
        if "tab_desk_credit_auth" in perms:
            perms["CREDIT_ADMIN_AUTHORIZE"] = bool(perms["tab_desk_credit_auth"])
        return perms

    def get_data(self):
        db_role = self.role_combo.currentData()
        if not db_role:
            role_map = {
                'Administrateur': 'Admin',
                'Responsable': 'Manager',
                'Technicien': 'Technician'
            }
            db_role = role_map.get(self.role_combo.currentText(), 'Technician')

        data = {
            "Username": self.username_input.text().strip(),
            "Full_Name": self.full_name_input.text().strip(),
            "Role": db_role,
            "Permissions": self.get_selected_permissions() # إضافة الصلاحيات الديناميكية
        }
        
        pwd = self.password_input.text().strip()
        if pwd:
            data["Password"] = pwd
            
        return data

# =================================================================================
# 2. CLASS UserManagementTab (الواجهة الرئيسية لإدارة المستخدمين)
# =================================================================================
class UserManagementTab(QWidget):
    def __init__(self, data_manager):
        super().__init__() 
        self.data_manager = data_manager
        self.users_list = []
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.load_users()
        else:
            QTimer.singleShot(0, self._deferred_initial_load)

    def _deferred_initial_load(self):
        if shiboken6.isValid(self):
            self.load_users()

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # --- Barre d'outils ---
        toolbar = QHBoxLayout()
        
        from ui.theme_tokens import (
            PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, DANGER_OUTLINE_QSS, SECONDARY_OUTLINE_QSS, BRAND_TEAL,
        )
        self.btn_add = QPushButton()
        self.btn_add.setIcon(qta.icon("fa5s.plus", color="white"))
        self.btn_add.setMinimumHeight(36)
        self.btn_add.setStyleSheet(PRIMARY_CTA_QSS)
        self.btn_add.clicked.connect(self.add_user)
        
        self.btn_edit = QPushButton()
        self.btn_edit.setIcon(qta.icon("fa5s.edit", color="#334155"))
        self.btn_edit.setMinimumHeight(36)
        self.btn_edit.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_edit.clicked.connect(self.edit_selected_user)
        
        self.btn_delete = QPushButton()
        self.btn_delete.setIcon(qta.icon("fa5s.trash-alt", color="#DC2626"))
        self.btn_delete.setMinimumHeight(36)
        self.btn_delete.setStyleSheet(DANGER_OUTLINE_QSS)
        self.btn_delete.clicked.connect(self.delete_selected_user)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setIcon(qta.icon("fa5s.sync-alt", color=BRAND_TEAL))
        self.btn_refresh.setMinimumHeight(36)
        self.btn_refresh.setStyleSheet(SECONDARY_OUTLINE_QSS) 
        self.btn_refresh.clicked.connect(self.load_users)

        toolbar.addWidget(self.btn_add)
        toolbar.addWidget(self.btn_edit)
        toolbar.addWidget(self.btn_delete)
        toolbar.addSpacing(10)
        toolbar.addWidget(self.btn_refresh)
        
        toolbar.addStretch()
        layout.addLayout(toolbar)

        # --- Tableau ---
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.doubleClicked.connect(self.edit_selected_user)
        
        layout.addWidget(self.table)
        self._loading_bar = attach_loading_bar(self)

    def retranslate_ui(self):
        direction = Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.btn_add.setText(tr("users.toolbar.add"))
        self.btn_edit.setText(tr("users.toolbar.edit"))
        self.btn_delete.setText(tr("users.toolbar.delete"))
        self.btn_refresh.setText(tr("users.toolbar.refresh"))

        self.table.setHorizontalHeaderLabels([
            tr("users.table.id"),
            tr("users.table.username"),
            tr("users.table.full_name"),
            tr("users.table.role"),
        ])

        for row in range(self.table.rowCount()):
            role_item = self.table.item(row, 3)
            if role_item is not None:
                db_role = role_item.data(Qt.UserRole)
                if db_role:
                    role_item.setText(_translate_role_label(db_role))

    def load_users(self):
        users_mgr = getattr(self.data_manager, "users", None)
        if users_mgr is None or not hasattr(users_mgr, "get_all_users"):
            self.users_list = []
            self.table.setRowCount(0)
            return

        def _fetch():
            return users_mgr.get_all_users(include_inactive=True) or []

        def _on_success(users):
            self.users_list = list(users or [])
            self.table.setRowCount(0)
            for row, u in enumerate(self.users_list):
                self.table.insertRow(row)
                self.table.setItem(row, 0, QTableWidgetItem(str(u["User_ID"])))
                self.table.setItem(row, 1, QTableWidgetItem(u["Username"]))
                self.table.setItem(row, 2, QTableWidgetItem(u["Full_Name"] or ""))

                db_role = u["Role"]
                role_item = QTableWidgetItem(_translate_role_label(db_role))
                role_item.setData(Qt.UserRole, db_role)
                self.table.setItem(row, 3, role_item)

        def _on_error(exc):
            logger.error("Failed to load users list: %s", exc, exc_info=True)

        run_async(
            self,
            "users_list",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=lambda active: set_loading(getattr(self, "_loading_bar", None), active),
        )

    def get_selected_user_data(self):
        selected_row = self.table.currentRow()
        if selected_row >= 0:
            user_id = int(self.table.item(selected_row, 0).text())
            for user in self.users_list:
                if user['User_ID'] == user_id:
                    return user
        return None

    def add_user(self):
        dlg = UserDialog(self)
        if dlg.exec():
            data = dlg.get_data()
            if data['Username'] and data.get('Password'):
                perms = data.pop('Permissions', {})
                res = self.data_manager.users.add_user(
                    data['Username'], data['Password'], data['Role'], data['Full_Name'], permissions=perms
                )
                if res == -1:
                    QMessageBox.warning(self, tr("common.error"), tr("users.messages.username_exists"))
                elif res is None:
                    QMessageBox.critical(self, tr("common.error"), tr("users.messages.db_error"))
                
                self.load_users()
            else:
                QMessageBox.warning(self, tr("users.messages.required_title"), tr("users.messages.required_msg"))

    def edit_selected_user(self):
        user_data = self.get_selected_user_data()
        if not user_data:
            QMessageBox.warning(self, tr("users.messages.selection_title"), tr("users.messages.selection_msg"))
            return

        dlg = UserDialog(self, data=user_data)
        if dlg.exec():
            updated_data = dlg.get_data()
            success = self.data_manager.users.update_user(user_data['User_ID'], **updated_data)
            if success:
                # تحديث صلاحيات المستخدم الحالي فوراً في الذاكرة وإعادة تطبيق القائمة الجانبية والتبويبات الداخلية
                if hasattr(self.data_manager, 'current_user') and self.data_manager.current_user:
                    curr_id = self.data_manager.current_user.get('User_ID') or self.data_manager.current_user.get('id')
                    if curr_id and curr_id == user_data['User_ID']:
                        new_perms = updated_data.get('Permissions', {})
                        self.data_manager.current_user['Permissions'] = new_perms
                        main_win = self.window()
                        if hasattr(main_win, 'current_user') and isinstance(main_win.current_user, dict):
                            main_win.current_user['Permissions'] = new_perms
                        if hasattr(main_win, 'apply_permissions'):
                            main_win.apply_permissions(reload_pages=True)
                self.load_users()
            else:
                QMessageBox.critical(self, tr("common.error"), tr("users.messages.update_failed"))

    def delete_selected_user(self):
        user_data = self.get_selected_user_data()
        if not user_data:
            QMessageBox.warning(self, tr("users.messages.selection_title"), tr("users.messages.selection_msg"))
            return

        if user_data['Username'].lower() == "admin":
            QMessageBox.critical(self, tr("users.messages.forbidden_title"), tr("users.messages.delete_admin_forbidden"))
            return

        confirm = QMessageBox.question(
            self, tr("common.confirm"), 
            tr("users.messages.delete_confirm", username=user_data['Username']),
            QMessageBox.Yes | QMessageBox.No
        )

        if confirm == QMessageBox.Yes:
            success = self.data_manager.users.update_user(user_data['User_ID'], Is_Active=0)
            if success:
                self.load_users()
            else:
                QMessageBox.critical(self, tr("common.error"), tr("users.messages.delete_failed"))
