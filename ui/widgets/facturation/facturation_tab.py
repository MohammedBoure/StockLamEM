# -*- coding: utf-8 -*-
"""Standalone sidebar page: Facturation & Documents (live FR/AR following app language)."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from database.commercial_document_manager import DOC_TYPES
from i18n import get_translator, is_rtl
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ui.icons import get_duotone_icon
from .document_editor_dialog import DocumentEditorDialog
from .document_pdf_export import export_document_to_pdf, print_document_directly

_BADGE_COLORS = {
    "PROFORMA": ("#EFF6FF", "#1D4ED8"),
    "FACTURE": ("#F0FDFA", "#0F766E"),
    "BL": ("#FEF3C7", "#B45309"),
    "BC": ("#F3E8FF", "#7E22CE"),
}


def _L(fr: str, ar: str) -> str:
    return ar if is_rtl() else fr


def _doc_label(code: str) -> str:
    entry = DOC_TYPES.get(str(code).upper())
    if not entry:
        return str(code)
    return entry[2] if is_rtl() else entry[1]


def _fmt(val: Any) -> str:
    try:
        return f"{float(val or 0):,.2f}".replace(",", " ")
    except (TypeError, ValueError):
        return "0.00"


class FacturationTab(QWidget):
    """Dedicated archive & launcher for commercial documents (isolated from Caisse)."""

    def __init__(self, data_manager, current_user: Optional[Dict[str, Any]] = None, parent=None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self._docs: List[Dict[str, Any]] = []
        self._create_btns: Dict[str, QPushButton] = {}
        self._loading_bar = None
        self._build_ui()
        self._loading_bar = attach_loading_bar(self)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if is_sync_test_mode():
            self.refresh_data()
        else:
            QTimer.singleShot(0, self.refresh_data)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        hdr_card = QFrame()
        hdr_card.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:8px; }"
            "QLabel { border:none; background:transparent; }"
        )
        hdr_layout = QHBoxLayout(hdr_card)
        hdr_layout.setContentsMargins(14, 10, 14, 10)
        hdr_layout.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 900; color: #0F172A;")
        self.lbl_sub = QLabel()
        self.lbl_sub.setStyleSheet("font-size: 11px; color: #64748B;")
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_sub)
        hdr_layout.addLayout(title_col, 1)

        for code, bg, fg in (
            ("PROFORMA", "#1D4ED8", "#FFFFFF"),
            ("FACTURE", "#0F766E", "#FFFFFF"),
            ("BL", "#B45309", "#FFFFFF"),
            ("BC", "#7E22CE", "#FFFFFF"),
        ):
            btn = QPushButton()
            btn.setFixedHeight(36)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background:{bg}; color:{fg}; font-weight:800; font-size:12px;"
                f" border-radius:6px; padding:0 13px; }}"
            )
            btn.clicked.connect(lambda _=False, c=code: self._open_new(c))
            self._create_btns[code] = btn
            hdr_layout.addWidget(btn)
        root.addWidget(hdr_card)

        flt_row = QHBoxLayout()
        flt_row.setSpacing(8)
        self.cbo_filter_type = QComboBox()
        self.cbo_filter_type.setFixedHeight(34)
        self.cbo_filter_type.setMinimumWidth(200)
        self.cbo_filter_type.addItem("", "")
        for code in DOC_TYPES:
            self.cbo_filter_type.addItem("", code)
        self.cbo_filter_type.currentIndexChanged.connect(self.refresh_data)
        flt_row.addWidget(self.cbo_filter_type)

        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(34)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self.refresh_data)
        self.txt_search.textChanged.connect(self._on_search_changed)
        flt_row.addWidget(self.txt_search, 1)

        self.btn_refresh = QPushButton()
        self.btn_refresh.setObjectName("BtnFactRefresh")
        self.btn_refresh.setIcon(get_duotone_icon("refresh", 14))
        self.btn_refresh.setIconSize(QSize(14, 14))
        self.btn_refresh.setFixedHeight(34)
        self.btn_refresh.setCursor(Qt.PointingHandCursor)
        self.btn_refresh.setStyleSheet(
            "QPushButton#BtnFactRefresh { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:6px; padding:0 12px; font-weight:700; font-size:12px; }"
            "QPushButton#BtnFactRefresh:hover { background:#F1F5F9; border-color:#94A3B8; color:#0F172A; }"
        )
        self.btn_refresh.clicked.connect(self.refresh_data)
        flt_row.addWidget(self.btn_refresh)
        root.addLayout(flt_row)

        self.tbl = QTableWidget(0, 8)
        hdr = self.tbl.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeToContents)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.doubleClicked.connect(lambda _idx: self._edit_selected())
        self.tbl.itemSelectionChanged.connect(self._update_row_actions_state)

        self.empty_state = QFrame()
        self.empty_state.setObjectName("FacturationEmptyState")
        self.empty_state.setStyleSheet(
            "QFrame#FacturationEmptyState { background:#FFFFFF; border:1px dashed #CBD5E1; border-radius:8px; }"
            "QFrame#FacturationEmptyState QLabel { border:none; background:transparent; }"
        )
        es_lay = QVBoxLayout(self.empty_state)
        es_lay.setAlignment(Qt.AlignCenter)
        es_lay.setSpacing(8)
        es_ic = QLabel()
        es_ic.setAlignment(Qt.AlignCenter)
        es_ic.setPixmap(get_duotone_icon("order_doc", 38).pixmap(38, 38))
        es_lay.addWidget(es_ic)
        self.lbl_empty_title = QLabel()
        self.lbl_empty_title.setAlignment(Qt.AlignCenter)
        self.lbl_empty_title.setStyleSheet("font-size:14px; font-weight:800; color:#0F172A;")
        es_lay.addWidget(self.lbl_empty_title)
        self.lbl_empty_desc = QLabel()
        self.lbl_empty_desc.setAlignment(Qt.AlignCenter)
        self.lbl_empty_desc.setWordWrap(True)
        self.lbl_empty_desc.setStyleSheet("font-size:12px; color:#64748B;")
        es_lay.addWidget(self.lbl_empty_desc)

        self.table_stack = QStackedWidget()
        self.table_stack.addWidget(self.tbl)
        self.table_stack.addWidget(self.empty_state)
        root.addWidget(self.table_stack, 1)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.lbl_count = QLabel()
        self.lbl_count.setStyleSheet("color: #64748B; font-weight: 700;")
        act_row.addWidget(self.lbl_count)
        act_row.addStretch()

        neutral_btn_qss = (
            "QPushButton#{name} {{ background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:6px; padding:0 12px; font-weight:700; font-size:12px; }}"
            "QPushButton#{name}:hover:enabled {{ background:#F1F5F9; border-color:#94A3B8; color:#0F172A; }}"
            "QPushButton#{name}:disabled {{ background:#F1F5F9; color:#94A3B8; border:1px solid #E2E8F0; }}"
        )

        self.btn_edit = QPushButton()
        self.btn_edit.setObjectName("BtnFactEdit")
        self.btn_edit.setIcon(get_duotone_icon("edit", 14))
        self.btn_edit.setIconSize(QSize(14, 14))
        self.btn_edit.setFixedHeight(36)
        self.btn_edit.setCursor(Qt.PointingHandCursor)
        self.btn_edit.setStyleSheet(neutral_btn_qss.format(name="BtnFactEdit"))
        self.btn_edit.clicked.connect(self._edit_selected)
        act_row.addWidget(self.btn_edit)

        self.btn_convert = QPushButton()
        self.btn_convert.setObjectName("BtnFactConvert")
        self.btn_convert.setIcon(get_duotone_icon("transfer_arrows", 14))
        self.btn_convert.setIconSize(QSize(14, 14))
        self.btn_convert.setFixedHeight(36)
        self.btn_convert.setCursor(Qt.PointingHandCursor)
        self.btn_convert.setStyleSheet(
            "QPushButton#BtnFactConvert { background:#FFFFFF; color:#0F766E; border:1px solid #99F6E4; "
            "border-radius:6px; padding:0 14px; font-weight:700; font-size:12px; }"
            "QPushButton#BtnFactConvert:hover:enabled { background:#F0FDFA; border-color:#0D9488; }"
            "QPushButton#BtnFactConvert:disabled { background:#F1F5F9; color:#94A3B8; border:1px solid #E2E8F0; }"
            "QPushButton#BtnFactConvert::menu-indicator { image: none; width: 0px; }"
        )
        self.conv_menu = QMenu(self)
        self.btn_convert.setMenu(self.conv_menu)
        act_row.addWidget(self.btn_convert)

        self.btn_print = QPushButton()
        self.btn_print.setObjectName("BtnFactPrint")
        self.btn_print.setIcon(get_duotone_icon("print", 14))
        self.btn_print.setIconSize(QSize(14, 14))
        self.btn_print.setFixedHeight(36)
        self.btn_print.setCursor(Qt.PointingHandCursor)
        self.btn_print.setStyleSheet(neutral_btn_qss.format(name="BtnFactPrint"))
        self.btn_print.clicked.connect(self._print_selected)
        act_row.addWidget(self.btn_print)

        self.btn_pdf = QPushButton()
        self.btn_pdf.setObjectName("BtnFactPdf")
        self.btn_pdf.setIcon(get_duotone_icon("pdf_white", 14))
        self.btn_pdf.setIconSize(QSize(14, 14))
        self.btn_pdf.setFixedHeight(36)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.setStyleSheet(
            "QPushButton#BtnFactPdf { background:#0F766E; color:#FFF; font-weight:700; border:none; border-radius:6px; padding:0 14px; font-size:12px; }"
            "QPushButton#BtnFactPdf:hover:enabled { background:#0D9488; }"
            "QPushButton#BtnFactPdf:disabled { background:#E2E8F0; color:#64748B; border:1px solid #CBD5E1; }"
        )
        self.btn_pdf.clicked.connect(self._pdf_selected)
        act_row.addWidget(self.btn_pdf)

        self.btn_cancel = QPushButton()
        self.btn_cancel.setObjectName("BtnFactCancel")
        self.btn_cancel.setIcon(get_duotone_icon("trash", 14))
        self.btn_cancel.setIconSize(QSize(14, 14))
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(
            "QPushButton#BtnFactCancel { color:#DC2626; border:1px solid #FCA5A5; background:#FEF2F2; border-radius:6px; padding:0 12px; font-weight:700; font-size:12px; }"
            "QPushButton#BtnFactCancel:hover:enabled { background:#FEE2E2; border-color:#DC2626; }"
            "QPushButton#BtnFactCancel:disabled { background:#F1F5F9; color:#94A3B8; border:1px solid #E2E8F0; }"
        )
        self.btn_cancel.clicked.connect(self._cancel_selected)
        act_row.addWidget(self.btn_cancel)
        root.addLayout(act_row)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.lbl_title.setText(_L("Facturation & Documents", "الفوترة والوثائق التجارية"))
        self.lbl_sub.setText(
            _L(
                "Facture Proforma • Facture Définitive • Bon de Livraison • Bon de Commande  —  Séparé de la Caisse",
                "فاتورة شكلية • فاتورة حقيقية • وصل تسليم • وصل طلب  —  منفصلة عن الكاس",
            )
        )
        self._create_btns["PROFORMA"].setText(_L("+ Proforma", "+ فاتورة شكلية"))
        self._create_btns["FACTURE"].setText(_L("+ Facture", "+ فاتورة حقيقية"))
        self._create_btns["BL"].setText(_L("+ Bon de Livraison", "+ وصل تسليم"))
        self._create_btns["BC"].setText(_L("+ Bon de Commande", "+ وصل طلب"))

        self.cbo_filter_type.blockSignals(True)
        self.cbo_filter_type.setItemText(0, _L("Tous les documents", "جميع الوثائق"))
        for i in range(1, self.cbo_filter_type.count()):
            code = str(self.cbo_filter_type.itemData(i) or "")
            self.cbo_filter_type.setItemText(i, _doc_label(code))
        self.cbo_filter_type.blockSignals(False)

        self.txt_search.setPlaceholderText(
            _L("Rechercher par N°, Client, Tél, NIF...", "بحث برقم الوثيقة، الزبون، الهاتف، NIF...")
        )
        self.btn_refresh.setText(_L("Actualiser", "تحديث"))
        self.tbl.setHorizontalHeaderLabels([
            _L("N°", "الرقم"),
            _L("Type", "النوع"),
            _L("Date", "التاريخ"),
            _L("Client", "الزبون"),
            _L("Total HT", "المجموع HT"),
            _L("Total TTC", "المجموع TTC"),
            _L("Stock", "المخزون"),
            _L("Réf. origine", "المرجع"),
        ])
        self.lbl_empty_title.setText(
            _L("Aucun document commercial", "لا توجد وثائق تجارية حالياً")
        )
        self.lbl_empty_desc.setText(
            _L(
                "Créez une facture proforma, facture définitive, bon de livraison ou bon de commande à l'aide des boutons ci-dessus.",
                "يمكنك إنشاء فاتورة شكلية أو فاتورة حقيقية أو وصل تسليم أو وصل طلب عبر الأزرار أعلاه.",
            )
        )
        self.btn_edit.setText(_L("Modifier", "تعديل"))
        self.btn_convert.setText(_L("Convertir", "تحويل"))
        self.conv_menu.clear()
        for code in DOC_TYPES:
            self.conv_menu.addAction(f"{_doc_label(code)}", lambda c=code: self._convert_selected(c))
        self.btn_print.setText(_L("Imprimer", "طباعة"))
        self.btn_pdf.setText(_L("Exporter PDF", "تصدير PDF"))
        self.btn_cancel.setText(_L("Annuler", "إلغاء"))
        self._render_rows()

    def _update_row_actions_state(self) -> None:
        has_sel = self._selected_doc() is not None
        disabled_tip = _L(
            "Sélectionnez d'abord un document dans la liste",
            "اختر وثيقة من القائمة أولاً",
        )
        for btn in (self.btn_edit, self.btn_convert, self.btn_print, self.btn_pdf, self.btn_cancel):
            btn.setEnabled(has_sel)
            btn.setToolTip("" if has_sel else disabled_tip)

    def _selected_doc(self) -> Optional[Dict[str, Any]]:
        row = self.tbl.currentRow()
        if row < 0 or row >= len(self._docs):
            return None
        return self._docs[row]

    def _on_search_changed(self, _text: str = "") -> None:
        if is_sync_test_mode():
            self.refresh_data()
        else:
            self._search_timer.start()

    def refresh_data(self) -> None:
        mgr = getattr(self.data_manager, "commercial_docs", None)
        if not mgr:
            return
        doc_type = self.cbo_filter_type.currentData() or None
        search_q = self.txt_search.text().strip() or None

        def _fetch() -> List[Dict[str, Any]]:
            return list(mgr.list_documents(doc_type=doc_type, search=search_q) or [])

        def _on_success(rows: List[Dict[str, Any]]) -> None:
            self._docs = rows
            self._render_rows()

        def _on_error(err: Exception) -> None:
            QMessageBox.warning(self, _L("Erreur", "خطأ"), str(err))
            self._docs = []
            self._render_rows()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "facturation_docs",
            _fetch,
            _on_success,
            on_error=_on_error,
            on_loading=_on_loading,
        )

    def _render_rows(self) -> None:
        self.tbl.setRowCount(0)
        for doc in self._docs:
            r = self.tbl.rowCount()
            self.tbl.insertRow(r)
            dtype = str(doc.get("Doc_Type") or "")
            bg_hex, fg_hex = _BADGE_COLORS.get(dtype, ("#F1F5F9", "#334155"))

            self.tbl.setItem(r, 0, QTableWidgetItem(str(doc.get("Doc_Number") or "")))
            t_item = QTableWidgetItem(_doc_label(dtype))
            t_item.setBackground(QColor(bg_hex))
            t_item.setForeground(QColor(fg_hex))
            self.tbl.setItem(r, 1, t_item)
            self.tbl.setItem(r, 2, QTableWidgetItem(str(doc.get("Doc_Date") or "")[:10]))
            self.tbl.setItem(r, 3, QTableWidgetItem(str(doc.get("Client_Name") or "")))
            ht_item = QTableWidgetItem(f"{_fmt(doc.get('Total_HT'))} DA")
            ht_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tbl.setItem(r, 4, ht_item)
            ttc_item = QTableWidgetItem(f"{_fmt(doc.get('Total_TTC'))} DA")
            ttc_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.tbl.setItem(r, 5, ttc_item)
            stk_txt = _L("✓ Déduit", "✓ مخصوم") if doc.get("Stock_Deducted") else "—"
            stk_item = QTableWidgetItem(stk_txt)
            stk_item.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(r, 6, stk_item)
            self.tbl.setItem(r, 7, QTableWidgetItem(str(doc.get("Source_Doc_Number") or "—")))
        self.lbl_count.setText(_L(f"{len(self._docs)} document(s)", f"{len(self._docs)} وثيقة"))
        if hasattr(self, "table_stack"):
            self.table_stack.setCurrentWidget(self.tbl if self._docs else self.empty_state)
        self._update_row_actions_state()

    def _open_new(self, doc_type: str) -> None:
        dlg = DocumentEditorDialog(
            self.data_manager,
            doc_type=doc_type,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.saved_doc:
            self.refresh_data()
            if dlg.print_after_save:
                export_document_to_pdf(self.data_manager, dlg.saved_doc, parent=self)

    def _edit_selected(self) -> None:
        sel = self._selected_doc()
        if not sel:
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        full = mgr.get_document(int(sel["Doc_ID"])) if mgr else None
        if not full:
            return
        dlg = DocumentEditorDialog(
            self.data_manager,
            doc_type=full["Doc_Type"],
            existing_doc=full,
            current_user=self.current_user,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.saved_doc:
            self.refresh_data()
            if dlg.print_after_save:
                export_document_to_pdf(self.data_manager, dlg.saved_doc, parent=self)

    def _convert_selected(self, target_type: str) -> None:
        sel = self._selected_doc()
        if not sel:
            QMessageBox.information(
                self,
                _L("Conversion", "تحويل"),
                _L("Veuillez sélectionner un document d'abord.", "يرجى اختيار وثيقة أولًا."),
            )
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        if not mgr:
            return
        try:
            existing_convs = [
                d for d in mgr.list_documents(doc_type=target_type)
                if int(d.get("Source_Doc_ID") or 0) == int(sel["Doc_ID"])
            ]
            if existing_convs:
                nums = ", ".join(str(d.get("Doc_Number") or "") for d in existing_convs)
                ans_dup = QMessageBox.warning(
                    self,
                    _L("Document déjà converti", "تم التحويل مسبقًا"),
                    _L(
                        f"Ce document a déjà été converti en : {nums}\nVoulez-vous créer une autre copie ?",
                        f"تم تحويل هذه الوثيقة مسبقًا إلى ({nums}).\nهل تريد إنشاء نسخة أخرى؟",
                    ),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if ans_dup != QMessageBox.Yes:
                    return
        except Exception:
            pass
        deduct = False
        if not sel.get("Stock_Deducted") and target_type in ("FACTURE", "BL"):
            ans = QMessageBox.question(
                self,
                _L("Stock", "المخزون"),
                _L(
                    "Voulez-vous déduire les quantités du stock ?",
                    "هل تريد خصم الكميات من المخزون؟",
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            deduct = ans == QMessageBox.Yes
        try:
            uid = int(self.current_user.get("User_ID") or 1)
            new_doc = mgr.convert_document(int(sel["Doc_ID"]), target_type, user_id=uid, deduct_stock=deduct)
            self.refresh_data()
            QMessageBox.information(
                self,
                _L("Conversion réussie", "تم التحويل بنجاح"),
                _L(
                    f"Document créé : {new_doc.get('Doc_Number')}",
                    f"تم إنشاء الوثيقة: {new_doc.get('Doc_Number')}",
                ),
            )
        except Exception as err:
            QMessageBox.critical(self, _L("Erreur", "خطأ"), str(err))

    def _print_selected(self) -> None:
        sel = self._selected_doc()
        if not sel:
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        full = mgr.get_document(int(sel["Doc_ID"])) if mgr else None
        if full:
            print_document_directly(self.data_manager, full, parent=self)

    def _pdf_selected(self) -> None:
        sel = self._selected_doc()
        if not sel:
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        full = mgr.get_document(int(sel["Doc_ID"])) if mgr else None
        if full:
            export_document_to_pdf(self.data_manager, full, parent=self)

    def _cancel_selected(self) -> None:
        sel = self._selected_doc()
        if not sel:
            return
        msg = _L(
            f"Annuler le document {sel.get('Doc_Number')} ?",
            f"هل تريد إلغاء الوثيقة {sel.get('Doc_Number')}؟",
        )
        if sel.get("Stock_Deducted"):
            msg += "\n" + _L(
                "(Le stock déduit sera automatiquement restauré.)",
                "(سيتم إرجاع الكميات المخصومة إلى المخزون تلقائيًا.)",
            )
        if QMessageBox.question(self, _L("Confirmation", "تأكيد"), msg, QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        try:
            uid = int(self.current_user.get("User_ID") or 1)
            mgr.cancel_document(int(sel["Doc_ID"]), user_id=uid)
            self.refresh_data()
        except Exception as err:
            QMessageBox.critical(self, _L("Erreur", "خطأ"), str(err))
