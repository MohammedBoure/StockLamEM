from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabBar,
    QVBoxLayout,
)

from .pdf_config_tab import PdfConfigWidget
from ..local_settings import LocalSettingsStore
from i18n import get_translator, is_rtl, tr


class PdfConfigDialog(QDialog):
    """Full-screen PDF settings workspace with shared stamp administration."""

    def __init__(
        self,
        data_manager,
        current_user=None,
        can_manage_stamps=None,
        local_store=None,
        parent=None,
    ):
        super().__init__(parent)
        from PySide6.QtGui import QGuiApplication
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.setMinimumSize(min(820, max(520, avail.width() - 32)), min(520, max(380, avail.height() - 32)))
        else:
            self.setMinimumSize(820, 520)
        self.setWindowState(Qt.WindowMaximized)
        self.local_store = local_store or LocalSettingsStore(current_user)
        self.config_widget = PdfConfigWidget(
            data_manager,
            current_user=current_user,
            can_manage_stamps=can_manage_stamps,
            local_store=self.local_store,
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_top_bar())
        layout.addWidget(self.config_widget, stretch=1)
        layout.addWidget(self._build_action_bar())

        self.btn_back.clicked.connect(self.reject)
        self.btn_load_db.clicked.connect(self.load_from_database)
        self.btn_save_local.clicked.connect(self.save_local)
        self.btn_save_db.clicked.connect(self.save_to_database)

        manager = getattr(data_manager, "company_settings", None)
        self._db_save_unavailable = manager is None or not hasattr(manager, "update_settings")
        if self._db_save_unavailable:
            self.btn_save_db.setEnabled(False)

        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

    def _build_top_bar(self):
        top_bar = QFrame()
        top_bar.setObjectName("pdfTopBar")

        row = QHBoxLayout(top_bar)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(10)

        self.btn_back = QPushButton()
        self.btn_back.setMinimumHeight(38)

        self.lbl_top_title = QLabel()

        self.top_tabs = QTabBar()
        self.top_tabs.setExpanding(True)
        self.top_tabs.setElideMode(Qt.ElideRight)
        self.top_tabs.setUsesScrollButtons(True)
        for index in range(self.config_widget.tabs.count()):
            self.top_tabs.addTab(self.config_widget.tabs.tabText(index))
        self.top_tabs.currentChanged.connect(self._show_pdf_tab)
        self.config_widget.tabs.currentChanged.connect(self._show_top_tab)
        self.top_tabs.setCurrentIndex(self.config_widget.tabs.currentIndex())

        row.addWidget(self.btn_back)
        row.addWidget(self.lbl_top_title)
        row.addWidget(self.top_tabs, stretch=1)
        return top_bar

    def _build_action_bar(self):
        action_bar = QFrame()
        action_bar.setStyleSheet("background: #f5f7f9; border-top: 1px solid #ccd6dd;")
        actions = QHBoxLayout(action_bar)
        actions.setContentsMargins(18, 10, 18, 10)
        actions.setSpacing(10)

        self.btn_load_db = QPushButton()
        self.btn_save_local = QPushButton()
        self.btn_save_db = QPushButton()
        self.btn_save_local.setStyleSheet(
            "background-color: #27ae60; color: white; font-weight: bold; padding: 9px 14px;"
        )
        self.btn_save_db.setStyleSheet(
            "background-color: #2877ad; color: white; font-weight: bold; padding: 9px 14px;"
        )

        actions.addWidget(self.btn_load_db)
        actions.addStretch()
        actions.addWidget(self.btn_save_local)
        actions.addWidget(self.btn_save_db)
        return action_bar

    def retranslate_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("settings.pdf.dialog_title"))
        self.lbl_top_title.setText(tr("settings.pdf.dialog_title"))
        self.btn_back.setText(tr("settings.pdf.btn_back"))
        self.btn_load_db.setText(tr("settings.pdf.btn_load_db"))
        self.btn_load_db.setToolTip(tr("settings.pdf.btn_load_db_tip"))
        self.btn_save_local.setText(tr("settings.pdf.btn_save_local"))
        self.btn_save_local.setToolTip(tr("settings.pdf.btn_save_local_tip"))
        self.btn_save_db.setText(tr("settings.pdf.btn_save_db"))
        if self._db_save_unavailable:
            self.btn_save_db.setToolTip(tr("settings.pdf.save_db_disabled_tip"))
        else:
            self.btn_save_db.setToolTip(tr("settings.pdf.btn_save_db_tip"))

        for index in range(min(self.top_tabs.count(), self.config_widget.tabs.count())):
            self.top_tabs.setTabText(index, self.config_widget.tabs.tabText(index))

    def _show_pdf_tab(self, index):
        if index >= 0 and self.config_widget.tabs.currentIndex() != index:
            self.config_widget.tabs.setCurrentIndex(index)

    def _show_top_tab(self, index):
        if index >= 0 and self.top_tabs.currentIndex() != index:
            self.top_tabs.setCurrentIndex(index)

    def load_from_database(self):
        if self.config_widget.load_from_database():
            QMessageBox.information(
                self,
                tr("settings.pdf.dialog_title"),
                tr("settings.pdf.loaded_from_db"),
            )

    def save_local(self):
        try:
            self.config_widget.save_settings()
            QMessageBox.information(
                self,
                tr("settings.pdf.dialog_title"),
                tr("settings.pdf.saved_local"),
            )
        except Exception as exc:
            QMessageBox.critical(self, tr("settings.pdf.dialog_title"), str(exc))

    def save_to_database(self):
        try:
            self.config_widget.save_to_database()
            QMessageBox.information(
                self,
                tr("settings.pdf.dialog_title"),
                tr("settings.pdf.saved_db"),
            )
        except Exception as exc:
            QMessageBox.critical(self, tr("settings.pdf.dialog_title"), str(exc))
