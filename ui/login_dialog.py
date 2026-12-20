from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLineEdit, QPushButton, 
                               QMessageBox, QCheckBox)
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
import qtawesome as qta
import json
import os
from branding import get_login_window_title, get_logo_path
from i18n import get_translator, is_rtl, tr

class SessionManager:
    SESSION_FILE = "user_session.json"

    @staticmethod
    def save_session(username, password):
        """حفظ اسم المستخدم فقط محلياً (دون تخزين كلمة المرور بنص صريح)"""
        data = {"username": username}
        try:
            with open(SessionManager.SESSION_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f)
        except Exception as e:
            print(f"Erreur sauvegarde session: {e}")

    @staticmethod
    def load_session():
        """قراءة بيانات الدخول المحفوظة"""
        if not os.path.exists(SessionManager.SESSION_FILE):
            return None
        try:
            with open(SessionManager.SESSION_FILE, 'r') as f:
                return json.load(f)
        except:
            return None

    @staticmethod
    def clear_session():
        if os.path.exists(SessionManager.SESSION_FILE):
            os.remove(SessionManager.SESSION_FILE)
class LoginDialog(QDialog):
    def __init__(self, data_manager, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.user_data = None
        self.setWindowTitle(get_login_window_title())
        self.setFixedSize(380, 250)
        self.init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(40, 40, 40, 40)

        logo_path = get_logo_path()
        if os.path.exists(logo_path):
            self.setWindowIcon(QIcon(logo_path))
        else:
            self.setWindowIcon(qta.icon('fa5s.heartbeat', color='#007572'))

        self.username_input = QLineEdit()
        self.username_input.setFixedHeight(40)
        layout.addWidget(self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.Password)
        self.password_input.setFixedHeight(40)
        layout.addWidget(self.password_input)

        self.remember_me = QCheckBox()
        self.remember_me.setChecked(True)
        layout.addWidget(self.remember_me)

        self.btn_login = QPushButton()
        self.btn_login.setFixedHeight(45)
        self.btn_login.setStyleSheet("""
            QPushButton { background-color: #007572; color: white; font-weight: bold; border-radius: 5px; }
            QPushButton:hover { background-color: #005f5c; }
        """)
        self.btn_login.clicked.connect(self.handle_login)
        layout.addWidget(self.btn_login)

        self.username_input.returnPressed.connect(self.password_input.setFocus)
        self.password_input.returnPressed.connect(self.handle_login)
        self.username_input.setFocus()

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(get_login_window_title())
        self.username_input.setPlaceholderText(tr("login.username_placeholder"))
        self.password_input.setPlaceholderText(tr("login.password_placeholder"))
        self.remember_me.setText(tr("login.remember_me"))
        self.btn_login.setText(tr("login.btn_login"))

    def handle_login(self):
        user = self.username_input.text().strip()
        pwd = self.password_input.text().strip()
        
        # --- التحقق من الخانات قبل المحاولة ---
        
        # إذا كان اسم المستخدم فارغاً، نضع المؤشر عليه ولا نفعل شيئاً
        if not user:
            self.username_input.setFocus()
            return

        if not pwd:
            self.password_input.setFocus()
            return

        result = self.data_manager.users.authenticate(user, pwd)
        
        if result:
            self.user_data = result
            
            if self.remember_me.isChecked():
                SessionManager.save_session(user, pwd)
            else:
                SessionManager.clear_session()
                
            self.accept()
        else:
            QMessageBox.warning(self, tr("common.failed"), tr("login.failed_msg"))
            self.password_input.clear()
            self.password_input.setFocus()
