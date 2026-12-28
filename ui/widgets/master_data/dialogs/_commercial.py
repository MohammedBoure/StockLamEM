# ui/widgets/master_data/dialogs/_commercial.py

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)
from database.client_manager import generate_unique_client_code
from i18n import get_translator, tr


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

