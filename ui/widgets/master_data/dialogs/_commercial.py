# ui/widgets/master_data/dialogs/_commercial.py

import logging
from PySide6.QtCore import QDate, QEvent, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from database.client_manager import generate_unique_client_code
from database.product_manager import generate_random_barcode_candidate
from i18n import get_translator, is_rtl, tr
from ui.formatting import format_money
from ui.icons import get_duotone_icon


from ._base import BaseDialog


class SupplierDialog(BaseDialog):
    """
    Dialog pour Ajouter/Modifier un fournisseur.
    Affiche TOUTES les informations sur une seule page bien organisée, sans onglets.
    """
    def __init__(self, parent=None, data=None):
        self.data = data
        self._group_bindings = []
        title_key = "master_data.dialogs.supplier.title_edit" if self.data else "master_data.dialogs.supplier.title_add"
        super().__init__(title_key, parent)
        
        # حجم مناسب لاستيعاب كافة الحقول براحة مع التكيف مع الشاشات الصغيرة
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(960, max(540, avail.width() - 40)), min(580, max(400, avail.height() - 40)))
        else:
            self.resize(900, 560)
        self.init_ui()
        
        if self.data:
            self.populate_form()

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        main_layout = QVBoxLayout(self.form_widget)
        main_layout.setSpacing(15)
        main_layout.setContentsMargins(15, 15, 15, 15)

        # ---------------------------------------------------------
        # ZONE 1: Général & Fiscalité (المنطقة العلوية)
        # ---------------------------------------------------------
        row1_layout = QHBoxLayout()
        
        # --- Groupe: Général ---
        grp_gen = self._create_group("master_data.dialogs.supplier.grp_general", "#2c3e50")
        grid_gen = QGridLayout(grp_gen)
        
        self.inp_name = QLineEdit()
        self.inp_contact = QLineEdit()
        
        grid_gen.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_name"), 0, 0)
        grid_gen.addWidget(self.inp_name, 0, 1)
        grid_gen.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_contact"), 1, 0)
        grid_gen.addWidget(self.inp_contact, 1, 1)
        
        row1_layout.addWidget(grp_gen, stretch=1)

        # --- Groupe: Fiscalité ---
        grp_fisc = self._create_group("master_data.dialogs.supplier.grp_fiscal", "#8e44ad")
        grid_fisc = QGridLayout(grp_fisc)
        
        self.inp_tax_id = QLineEdit()
        self.inp_rc = QLineEdit()
        
        grid_fisc.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_tax_id"), 0, 0)
        grid_fisc.addWidget(self.inp_tax_id, 0, 1)
        grid_fisc.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_rc"), 1, 0)
        grid_fisc.addWidget(self.inp_rc, 1, 1)
        
        row1_layout.addWidget(grp_fisc, stretch=1)
        main_layout.addLayout(row1_layout)

        # ---------------------------------------------------------
        # ZONE 2: Contact & Adresse (المنطقة الوسطى)
        # ---------------------------------------------------------
        row2_layout = QHBoxLayout()

        # --- Groupe: Contact ---
        grp_contact = self._create_group("master_data.dialogs.supplier.grp_contact", "#2980b9")
        grid_contact = QGridLayout(grp_contact)
        
        self.inp_phone = QLineEdit()
        self.inp_phone.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.inp_phone.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        self.inp_email = QLineEdit()
        self.inp_website = QLineEdit()

        grid_contact.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_phone"), 0, 0)
        grid_contact.addWidget(self.inp_phone, 0, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_email"), 1, 0)
        grid_contact.addWidget(self.inp_email, 1, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_website"), 2, 0)
        grid_contact.addWidget(self.inp_website, 2, 1)

        row2_layout.addWidget(grp_contact, stretch=1)

        # --- Groupe: Adresse ---
        grp_address = self._create_group("master_data.dialogs.supplier.grp_address", "#27ae60")
        grid_addr = QGridLayout(grp_address)
        
        self.inp_addr1 = QLineEdit()
        self.inp_addr2 = QLineEdit()
        self.inp_city = QLineEdit()
        self.inp_postal = QLineEdit()

        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_addr1"), 0, 0)
        grid_addr.addWidget(self.inp_addr1, 0, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_addr2"), 1, 0)
        grid_addr.addWidget(self.inp_addr2, 1, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_city"), 2, 0)
        grid_addr.addWidget(self.inp_city, 2, 1)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_postal"), 2, 2)
        grid_addr.addWidget(self.inp_postal, 2, 3)

        row2_layout.addWidget(grp_address, stretch=1)
        main_layout.addLayout(row2_layout)

        # ---------------------------------------------------------
        # ZONE 3: Banque (المنطقة السفلية)
        # ---------------------------------------------------------
        grp_bank = self._create_group("master_data.dialogs.supplier.grp_bank", "#c0392b")
        hbox_bank = QHBoxLayout(grp_bank)
        
        self.inp_bank_name = QLineEdit()
        self.inp_iban = QLineEdit()
        
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_bank_name"))
        hbox_bank.addWidget(self.inp_bank_name, 1)
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.supplier.lbl_iban"))
        hbox_bank.addWidget(self.inp_iban, 2)
        
        main_layout.addWidget(grp_bank)
        
        # دفع جميع العناصر للأعلى لتجنب التمدد العشوائي
        main_layout.addStretch()

    def _create_group(self, title_key, color):
        """دالة مساعدة لإنشاء QGroupBox بتنسيق موحد"""
        gb = QGroupBox(tr(title_key))
        gb.setStyleSheet(self._groupbox_qss(color))
        self._group_bindings.append((gb, title_key, color))
        return gb

    def retranslate_ui(self):
        self.retranslate_base_ui()
        for gb, key, color in self._group_bindings:
            gb.setTitle(tr(key))
            gb.setStyleSheet(self._groupbox_qss(color))

    def populate_form(self):
        """تعبئة الحقول بالبيانات في حالة التعديل"""
        d = self.data
        if not d: return

        self.inp_name.setText(d.get('Supplier_Name') or "")
        self.inp_contact.setText(d.get('Contact_Person') or "")
        self.inp_phone.setText(d.get('Phone') or "")
        self.inp_email.setText(d.get('Email') or "")
        self.inp_website.setText(d.get('Website') or "")
        
        self.inp_addr1.setText(d.get('Address_Line1') or "")
        self.inp_addr2.setText(d.get('Address_Line2') or "")
        self.inp_city.setText(d.get('City') or "")
        self.inp_postal.setText(str(d.get('Postal_Code') or ""))
        
        self.inp_tax_id.setText(str(d.get('Tax_ID_Number') or ""))
        self.inp_rc.setText(str(d.get('Commercial_Reg_No') or ""))
        
        self.inp_bank_name.setText(d.get('Bank_Name') or "")
        self.inp_iban.setText(d.get('Bank_Account_IBAN') or "")

    def get_data(self):
        """تجهيز البيانات للإرسال إلى قاعدة البيانات"""
        name = self.inp_name.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.supplier.err_name_required"))
            return None

        # تحويل النصوص الفارغة إلى None
        def val(txt): return txt.strip() if txt.strip() else None

        return {
            "Supplier_Name": name,
            "Contact_Person": val(self.inp_contact.text()),
            "Phone": val(self.inp_phone.text()),
            "Email": val(self.inp_email.text()),
            "Website": val(self.inp_website.text()),
            
            "Address_Line1": val(self.inp_addr1.text()),
            "Address_Line2": val(self.inp_addr2.text()),
            "City": val(self.inp_city.text()),
            "Postal_Code": val(self.inp_postal.text()),
            
            "Tax_ID_Number": val(self.inp_tax_id.text()),
            "Commercial_Reg_No": val(self.inp_rc.text()),
            
            "Bank_Name": val(self.inp_bank_name.text()),
            "Bank_Account_IBAN": val(self.inp_iban.text())
        }


class PartnerDialog(BaseDialog):
    """
    Dialog pour Ajouter/Modifier un partenaire.
    Affiche TOUTES les informations disponibles.
    """
    def __init__(self, parent=None, data=None):
        self.data = data # البيانات القادمة من الجدول (Dictionary)
        self._group_bindings = []
        
        title_key = "master_data.dialogs.partner.title_edit" if self.data else "master_data.dialogs.partner.title_add"
        super().__init__(title_key, parent)
        
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(min(980, max(560, avail.width() - 40)), min(620, max(420, avail.height() - 40)))
        else:
            self.resize(960, 600)
        self.init_ui()
        
        # تعبئة البيانات إذا كنا في وضع التعديل
        if self.data:
            self.populate_form()

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        main_layout = QVBoxLayout(self.form_widget)
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)
        
        self.tab_info = QWidget()
        info_layout = QVBoxLayout(self.tab_info)
        info_layout.setSpacing(15)
        info_layout.setContentsMargins(15, 15, 15, 15)
        
        # This variable points to info_layout so the rest of the code works as is
        main_layout = info_layout

        # ---------------------------------------------------------
        # ZONE 1: Identité & Fiscalité (أعلى)
        # ---------------------------------------------------------
        row1_layout = QHBoxLayout()
        
        # --- Groupe: Identité ---
        grp_identity = self._create_group("master_data.dialogs.partner.grp_identity", "#2c3e50")
        grid_id = QGridLayout(grp_identity)
        
        self.inp_name = QLineEdit()
        self.cb_type = QComboBox()
        self.cb_type.addItems(["", "", "", "", "", "", ""])
        self.cb_type.setItemData(0, "Laboratory")
        self.cb_type.setItemData(1, "Doctor")
        self.cb_type.setItemData(2, "Hospital")
        self.cb_type.setItemData(3, "Pharmacy")
        self.cb_type.setItemData(4, "CareRoom")
        self.cb_type.setItemData(5, "Clinic")
        self.cb_type.setItemData(6, "Other")
        
        self.inp_agrement = QLineEdit()

        grid_id.addWidget(self._bind_label("master_data.dialogs.partner.lbl_name"), 0, 0)
        grid_id.addWidget(self.inp_name, 0, 1, 1, 3)
        grid_id.addWidget(self._bind_label("master_data.dialogs.partner.lbl_type"), 1, 0)
        grid_id.addWidget(self.cb_type, 1, 1)
        grid_id.addWidget(self._bind_label("master_data.dialogs.partner.lbl_agrement"), 1, 2)
        grid_id.addWidget(self.inp_agrement, 1, 3)
        
        row1_layout.addWidget(grp_identity, stretch=3)

        # --- Groupe: Fiscalité ---
        grp_fiscal = self._create_group("master_data.dialogs.partner.grp_fiscal", "#8e44ad")
        grid_fiscal = QGridLayout(grp_fiscal)
        
        self.inp_tax_id = QLineEdit() # NIF
        self.inp_rc = QLineEdit()     # RC
        
        grid_fiscal.addWidget(self._bind_label("master_data.dialogs.partner.lbl_tax_id"), 0, 0)
        grid_fiscal.addWidget(self.inp_tax_id, 0, 1)
        grid_fiscal.addWidget(self._bind_label("master_data.dialogs.partner.lbl_rc"), 1, 0)
        grid_fiscal.addWidget(self.inp_rc, 1, 1)
        
        row1_layout.addWidget(grp_fiscal, stretch=2)
        main_layout.addLayout(row1_layout)

        # ---------------------------------------------------------
        # ZONE 2: Contact & Adresse (وسط)
        # ---------------------------------------------------------
        row2_layout = QHBoxLayout()

        # --- Groupe: Contact ---
        grp_contact = self._create_group("master_data.dialogs.partner.grp_contact", "#2980b9")
        grid_contact = QGridLayout(grp_contact)
        
        self.inp_contact_person = QLineEdit()
        self.inp_phone = QLineEdit()
        self.inp_phone.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.inp_phone.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        self.inp_email = QLineEdit()
        self.inp_website = QLineEdit()

        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_contact"), 0, 0)
        grid_contact.addWidget(self.inp_contact_person, 0, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_phone"), 1, 0)
        grid_contact.addWidget(self.inp_phone, 1, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_email"), 2, 0)
        grid_contact.addWidget(self.inp_email, 2, 1)
        grid_contact.addWidget(self._bind_label("master_data.dialogs.partner.lbl_website"), 3, 0)
        grid_contact.addWidget(self.inp_website, 3, 1)

        row2_layout.addWidget(grp_contact, stretch=1)

        # --- Groupe: Adresse ---
        grp_address = self._create_group("master_data.dialogs.partner.grp_address", "#27ae60")
        grid_addr = QGridLayout(grp_address)
        
        self.inp_address1 = QLineEdit()
        self.inp_address2 = QLineEdit()
        self.inp_city = QLineEdit()
        self.inp_postal_code = QLineEdit()

        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_addr1"), 0, 0)
        grid_addr.addWidget(self.inp_address1, 0, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_addr2"), 1, 0)
        grid_addr.addWidget(self.inp_address2, 1, 1, 1, 3)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_city"), 2, 0)
        grid_addr.addWidget(self.inp_city, 2, 1)
        grid_addr.addWidget(self._bind_label("master_data.dialogs.partner.lbl_postal"), 2, 2)
        grid_addr.addWidget(self.inp_postal_code, 2, 3)

        row2_layout.addWidget(grp_address, stretch=2)
        main_layout.addLayout(row2_layout)

        # ---------------------------------------------------------
        # ZONE 3: Banque (أسفل)
        # ---------------------------------------------------------
        grp_bank = self._create_group("master_data.dialogs.partner.grp_bank", "#c0392b")
        hbox_bank = QHBoxLayout(grp_bank)
        
        self.inp_bank_name = QLineEdit()
        self.inp_iban = QLineEdit()
        
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.partner.lbl_bank_name"))
        hbox_bank.addWidget(self.inp_bank_name, 1)
        hbox_bank.addWidget(self._bind_label("master_data.dialogs.partner.lbl_iban"))
        hbox_bank.addWidget(self.inp_iban, 2)
        
        main_layout.addWidget(grp_bank)
        main_layout.addStretch()
        
        self.tabs.addTab(self.tab_info, tr("master_data.dialogs.partner.tab_info"))
        
        if self.data:
            self.tab_bl = QWidget()
            self.tab_br = QWidget()
            self.tabs.addTab(self.tab_bl, tr("master_data.dialogs.partner.tab_bl"))
            self.tabs.addTab(self.tab_br, tr("master_data.dialogs.partner.tab_br"))
            self.init_transfers_tabs()

    def init_transfers_tabs(self):
        from PySide6.QtWidgets import QTableWidget, QHeaderView, QTableWidgetItem
        from PySide6.QtCore import Qt
        
        # BL
        bl_layout = QVBoxLayout(self.tab_bl)
        self.table_bl = QTableWidget(0, 3)
        self.table_bl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_bl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_bl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_bl.setAlternatingRowColors(True)
        bl_layout.addWidget(self.table_bl)
        
        # BR
        br_layout = QVBoxLayout(self.tab_br)
        self.table_br = QTableWidget(0, 3)
        self.table_br.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table_br.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table_br.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_br.setAlternatingRowColors(True)
        br_layout.addWidget(self.table_br)
        
        try:
            manager = self.parent().manager
            with manager.db.get_db_connection() as conn:
                cursor = conn.cursor(dictionary=True)
                cursor.execute("SELECT Transaction_Date, Total_Amount, Status, Transfer_Type FROM External_Transfer_Log WHERE Partner_ID = %s ORDER BY Transaction_Date DESC", (self.data['Partner_ID'],))
                transfers = cursor.fetchall()
            
            for t in transfers:
                raw_dt = t.get('Transaction_Date')
                date_str = raw_dt.strftime("%Y-%m-%d %H:%M") if hasattr(raw_dt, 'strftime') else str(raw_dt or "")[:16]
                amt_val = float(t.get('Total_Amount') or 0)
                row_data = [
                    date_str,
                    format_money(amt_val, 'DA'),
                    str(t.get('Status', ''))
                ]
                ttype = t.get('Transfer_Type') or 'Outbound'
                target_table = self.table_br if ttype == 'Return' else self.table_bl
                
                r = target_table.rowCount()
                target_table.insertRow(r)
                for c, val in enumerate(row_data):
                    item = QTableWidgetItem(val)
                    item.setTextAlignment(Qt.AlignCenter if c != 1 else (Qt.AlignRight | Qt.AlignVCenter))
                    if ttype == 'Return':
                        item.setForeground(Qt.magenta)
                    target_table.setItem(r, c, item)
        except Exception as e:
            import logging
            logging.error(f"Error loading transfers in dialog: {e}")

    def _create_group(self, title_key, color):
        gb = QGroupBox(tr(title_key))
        gb.setStyleSheet(self._groupbox_qss(color))
        self._group_bindings.append((gb, title_key, color))
        return gb

    def retranslate_ui(self):
        self.retranslate_base_ui()
        for gb, key, color in self._group_bindings:
            gb.setTitle(tr(key))
            gb.setStyleSheet(self._groupbox_qss(color))
        type_labels = {
            "Laboratory": tr("master_data.partners.types.Laboratory"),
            "Doctor": tr("master_data.partners.types.Doctor"),
            "Hospital": tr("master_data.partners.types.Hospital"),
            "Pharmacy": tr("master_data.partners.types.Pharmacy"),
            "CareRoom": tr("master_data.partners.types.CareRoom"),
            "Clinic": tr("master_data.partners.types.Clinic"),
            "Other": tr("master_data.partners.types.Other"),
        }
        for i in range(self.cb_type.count()):
            code = self.cb_type.itemData(i)
            if code in type_labels:
                self.cb_type.setItemText(i, type_labels[code])
        self.inp_agrement.setPlaceholderText(tr("master_data.dialogs.partner.agrement_placeholder"))
        self.tabs.setTabText(0, tr("master_data.dialogs.partner.tab_info"))
        if hasattr(self, "tab_bl"):
            idx_bl = self.tabs.indexOf(self.tab_bl)
            if idx_bl >= 0:
                self.tabs.setTabText(idx_bl, tr("master_data.dialogs.partner.tab_bl"))
        if hasattr(self, "tab_br"):
            idx_br = self.tabs.indexOf(self.tab_br)
            if idx_br >= 0:
                self.tabs.setTabText(idx_br, tr("master_data.dialogs.partner.tab_br"))
        transfer_headers = [
            tr("master_data.dialogs.partner.transfer_headers.date"),
            tr("master_data.dialogs.partner.transfer_headers.total"),
            tr("master_data.dialogs.partner.transfer_headers.status"),
        ]
        if hasattr(self, "table_bl"):
            self.table_bl.setHorizontalHeaderLabels(transfer_headers)
        if hasattr(self, "table_br"):
            self.table_br.setHorizontalHeaderLabels(transfer_headers)

    def populate_form(self):
        """
        تعبئة جميع الحقول. 
        يتم استخدام .get() مع قيمة افتراضية "" لتجنب الأخطاء إذا كانت القيمة None.
        """
        d = self.data
        if not d: return

        # 1. Identité
        self.inp_name.setText(d.get('Partner_Name') or "")
        
        # البحث عن النوع في القائمة المنسدلة
        type_code = d.get('Partner_Type', 'Laboratory')
        idx = self.cb_type.findData(type_code)
        if idx >= 0: 
            self.cb_type.setCurrentIndex(idx)
        else:
            self.cb_type.setCurrentIndex(0)

        self.inp_agrement.setText(str(d.get('Agrement_Number') or ""))

        # 2. Fiscalité
        self.inp_tax_id.setText(str(d.get('Tax_ID_Number') or ""))
        self.inp_rc.setText(str(d.get('Commercial_Reg_No') or ""))

        # 3. Contact
        self.inp_contact_person.setText(d.get('Contact_Person') or "")
        self.inp_phone.setText(d.get('Phone') or "")
        self.inp_email.setText(d.get('Email') or "")
        self.inp_website.setText(d.get('Website') or "")

        # 4. Adresse
        self.inp_address1.setText(d.get('Address_Line1') or "")
        self.inp_address2.setText(d.get('Address_Line2') or "")
        self.inp_city.setText(d.get('City') or "")
        self.inp_postal_code.setText(str(d.get('Postal_Code') or ""))

        # 5. Banque
        self.inp_bank_name.setText(d.get('Bank_Name') or "")
        self.inp_iban.setText(d.get('Bank_Account_IBAN') or "")

    def get_data(self):
        """تجهيز البيانات للإرسال إلى قاعدة البيانات"""
        name = self.inp_name.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.partner.err_name_required"))
            return None

        # دالة مساعدة لتحويل النصوص الفارغة إلى None (اختياري، حسب تصميم الـ DB)
        def val(txt): return txt.strip() if txt.strip() else None

        return {
            'Partner_Name': name,
            'Partner_Type': self.cb_type.currentData(),
            'Agrement_Number': val(self.inp_agrement.text()),
            
            'Tax_ID_Number': val(self.inp_tax_id.text()),
            'Commercial_Reg_No': val(self.inp_rc.text()),
            
            'Contact_Person': val(self.inp_contact_person.text()),
            'Phone': val(self.inp_phone.text()),
            'Email': val(self.inp_email.text()),
            'Website': val(self.inp_website.text()),
            
            'Address_Line1': val(self.inp_address1.text()),
            'Address_Line2': val(self.inp_address2.text()),
            'City': val(self.inp_city.text()),
            'Postal_Code': val(self.inp_postal_code.text()),
            
            'Bank_Name': val(self.inp_bank_name.text()),
            'Bank_Account_IBAN': val(self.inp_iban.text())
        }


class ClientDialog(BaseDialog):
    """Fenêtre pour ajouter ou modifier un client."""
    def __init__(self, parent=None, data=None):
        title_key = "master_data.dialogs.client.title_edit" if data else "master_data.dialogs.client.title_add"
        super().__init__(title_key, parent)
        self.resize(500, 480)
        self.data = data
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QFormLayout(self.form_widget)

        # Badge / affichage du N° Client unique (>= 4 chiffres)
        code_row_widget = QWidget()
        code_row_layout = QHBoxLayout(code_row_widget)
        code_row_layout.setContentsMargins(0, 0, 0, 0)
        code_row_layout.setSpacing(8)

        self.lbl_client_code = QLabel()
        self.lbl_client_code.setFixedHeight(30)
        self.btn_copy_code = None
        if self.data:
            cid_val = self.data.get('Client_ID')
            c_code = self.data.get('Client_Code') or (
                generate_unique_client_code(int(cid_val)) if cid_val and int(cid_val) >= 1 else "—"
            )
            self.lbl_client_code.setText(str(c_code))
            self.lbl_client_code.setStyleSheet("""
                QLabel {
                    background-color: #E6F4F1;
                    color: #007572;
                    border: 1px solid #BCE3DC;
                    border-radius: 5px;
                    padding: 0 12px;
                    font-family: 'Consolas', monospace;
                    font-size: 13px;
                    font-weight: 800;
                }
            """)
            code_row_layout.addWidget(self.lbl_client_code)

            self.btn_copy_code = QPushButton()
            self.btn_copy_code.setFixedHeight(30)
            self.btn_copy_code.setCursor(Qt.PointingHandCursor)
            self.btn_copy_code.setStyleSheet("""
                QPushButton {
                    background-color: #F8FAFC;
                    color: #334155;
                    border: 1px solid #CBD5E1;
                    border-radius: 4px;
                    padding: 0 10px;
                    font-size: 11px;
                    font-weight: 700;
                }
                QPushButton:hover { background-color: #E2E8F0; }
            """)
            self.btn_copy_code.clicked.connect(
                lambda: QGuiApplication.clipboard().setText(self.lbl_client_code.text())
            )
            code_row_layout.addWidget(self.btn_copy_code)
            code_row_layout.addStretch()
        else:
            self.lbl_client_code.setStyleSheet("""
                QLabel {
                    background-color: #F8FAFC;
                    color: #64748B;
                    border: 1px dashed #CBD5E1;
                    border-radius: 5px;
                    padding: 0 10px;
                    font-size: 11px;
                    font-weight: 600;
                }
            """)
            code_row_layout.addWidget(self.lbl_client_code, 1)

        self._add_form_row(layout, "master_data.dialogs.client.lbl_client_code", code_row_widget)

        self.name_input = QLineEdit()
        self.contact_input = QLineEdit()
        self.phone_input = QLineEdit()
        self.phone_input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.phone_input.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        self.email_input = QLineEdit()
        self.address_input = QLineEdit()
        self.city_input = QLineEdit()
        self.tax_id_input = QLineEdit()
        self.commercial_reg_input = QLineEdit()

        self.price_tier_combo = QComboBox()
        self.price_tier_combo.addItem("", "Prix_1")
        self.price_tier_combo.addItem("", "Prix_2")
        self.price_tier_combo.addItem("", "Prix_3")
        self.price_tier_combo.addItem("", "Prix_4")

        self.credit_limit_spin = QDoubleSpinBox()
        self.credit_limit_spin.setRange(0.0, 999999999.0)
        self.credit_limit_spin.setDecimals(2)
        self.credit_limit_spin.setSingleStep(1000.0)

        self._add_form_row(layout, "master_data.dialogs.client.lbl_name", self.name_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_contact", self.contact_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_phone", self.phone_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_email", self.email_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_address", self.address_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_city", self.city_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_tax_id", self.tax_id_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_rc", self.commercial_reg_input)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_price_tier", self.price_tier_combo)
        self._add_form_row(layout, "master_data.dialogs.client.lbl_credit_limit", self.credit_limit_spin)

        if self.data:
            self.name_input.setText(self.data.get('Client_Name', ''))
            self.contact_input.setText(self.data.get('Contact_Person', ''))
            self.phone_input.setText(self.data.get('Phone', ''))
            self.email_input.setText(self.data.get('Email', ''))
            self.address_input.setText(self.data.get('Address', ''))
            self.city_input.setText(self.data.get('City', ''))
            self.tax_id_input.setText(self.data.get('Tax_ID_Number', ''))
            self.commercial_reg_input.setText(self.data.get('Commercial_Reg_No', ''))
            pt = self.data.get('Price_Tier', 'Prix_1')
            idx_pt = self.price_tier_combo.findData(pt)
            if idx_pt >= 0:
                self.price_tier_combo.setCurrentIndex(idx_pt)
            self.credit_limit_spin.setValue(float(self.data.get('Credit_Limit') or 0.0))

    def retranslate_ui(self):
        self.retranslate_base_ui()
        if self.btn_copy_code is not None:
            self.btn_copy_code.setText(tr("master_data.dialogs.client.btn_copy"))
        else:
            self.lbl_client_code.setText(tr("master_data.dialogs.client.auto_code_hint"))
        self.name_input.setPlaceholderText(tr("master_data.dialogs.client.name_placeholder"))
        self.contact_input.setPlaceholderText(tr("master_data.dialogs.client.contact_placeholder"))
        self.phone_input.setPlaceholderText(tr("master_data.dialogs.client.phone_placeholder"))
        self.email_input.setPlaceholderText(tr("master_data.dialogs.client.email_placeholder"))
        self.address_input.setPlaceholderText(tr("master_data.dialogs.client.address_placeholder"))
        self.city_input.setPlaceholderText(tr("master_data.dialogs.client.city_placeholder"))
        self.tax_id_input.setPlaceholderText(tr("master_data.dialogs.client.tax_id_placeholder"))
        self.commercial_reg_input.setPlaceholderText(tr("master_data.dialogs.client.rc_placeholder"))
        tier_labels = {
            "Prix_1": tr("master_data.dialogs.client.tier_1"),
            "Prix_2": tr("master_data.dialogs.client.tier_2"),
            "Prix_3": tr("master_data.dialogs.client.tier_3"),
            "Prix_4": tr("master_data.dialogs.client.tier_4"),
        }
        for i in range(self.price_tier_combo.count()):
            code = self.price_tier_combo.itemData(i)
            if code in tier_labels:
                self.price_tier_combo.setItemText(i, tier_labels[code])
        self.credit_limit_spin.setSuffix(tr("master_data.dialogs.client.currency_suffix"))

    def get_data(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, tr("master_data.dialogs.title_error"), tr("master_data.dialogs.client.err_name_required"))
            return None
            
        return {
            'name': name,
            'contact_person': self.contact_input.text().strip(),
            'phone': self.phone_input.text().strip(),
            'email': self.email_input.text().strip(),
            'address': self.address_input.text().strip(),
            'city': self.city_input.text().strip(),
            'tax_id': self.tax_id_input.text().strip(),
            'commercial_reg': self.commercial_reg_input.text().strip(),
            'price_tier': self.price_tier_combo.currentData() or 'Prix_1',
            'credit_limit': self.credit_limit_spin.value()
        }


