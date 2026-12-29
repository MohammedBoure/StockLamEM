# -*- coding: utf-8 -*-
"""Standalone sidebar page: Facturation & Documents (Proforma, Facture Réelle, BL, BC)."""

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from database.commercial_document_manager import DOC_TYPES
from .document_editor_dialog import DocumentEditorDialog
from .document_pdf_export import export_document_to_pdf, print_document_directly

_BADGE_COLORS = {
    "PROFORMA": ("#EFF6FF", "#1D4ED8"),
    "FACTURE": ("#F0FDFA", "#0F766E"),
    "BL": ("#FEF3C7", "#B45309"),
    "BC": ("#F3E8FF", "#7E22CE"),
}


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
        self._build_ui()
        self.refresh_data()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # --- Header + 4 quick-create buttons ---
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
        lbl_t = QLabel("Facturation & Documents  /  الفوترة والوثائق التجارية")
        lbl_t.setStyleSheet("font-size: 16px; font-weight: 900; color: #0F172A;")
        lbl_sub = QLabel(
            "Facture Proforma • Facture Réelle • Bon de Livraison • Bon de Commande  —  منفصلة عن الكاس (خصم المخزون اختياري)"
        )
        lbl_sub.setStyleSheet("font-size: 11px; color: #64748B;")
        title_col.addWidget(lbl_t)
        title_col.addWidget(lbl_sub)
        hdr_layout.addLayout(title_col, 1)

        for code, bg, fg, label in (
            ("PROFORMA", "#1D4ED8", "#FFFFFF", "+ Proforma / شكلية"),
            ("FACTURE", "#0F766E", "#FFFFFF", "+ Facture / حقيقية"),
            ("BL", "#B45309", "#FFFFFF", "+ BL / تسليم"),
            ("BC", "#7E22CE", "#FFFFFF", "+ BC / طلب"),
        ):
            btn = QPushButton(label)
            btn.setFixedHeight(36)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                f"QPushButton {{ background:{bg}; color:{fg}; font-weight:800; font-size:11.5px;"
                f" border-radius:6px; padding:0 12px; }}"
                f"QPushButton:hover {{ opacity:0.9; }}"
            )
            btn.clicked.connect(lambda _=False, c=code: self._open_new(c))
            hdr_layout.addWidget(btn)
        root.addWidget(hdr_card)

        # --- Filter row ---
        flt_row = QHBoxLayout()
        flt_row.setSpacing(8)
        self.cbo_filter_type = QComboBox()
        self.cbo_filter_type.setFixedHeight(34)
        self.cbo_filter_type.addItem("Tous les documents / الكل", "")
        for code, (_, fr, ar) in DOC_TYPES.items():
            self.cbo_filter_type.addItem(f"{fr} / {ar}", code)
        self.cbo_filter_type.currentIndexChanged.connect(self.refresh_data)
        flt_row.addWidget(self.cbo_filter_type)

        self.txt_search = QLineEdit()
        self.txt_search.setFixedHeight(34)
        self.txt_search.setPlaceholderText("Rechercher par N°, Client, Tél, NIF... / بحث برقم الوثيقة أو الزبون")
        self.txt_search.textChanged.connect(self.refresh_data)
        flt_row.addWidget(self.txt_search, 1)

        btn_refresh = QPushButton("Actualiser / تحديث")
        btn_refresh.setFixedHeight(34)
        btn_refresh.setCursor(Qt.PointingHandCursor)
        btn_refresh.clicked.connect(self.refresh_data)
        flt_row.addWidget(btn_refresh)
        root.addLayout(flt_row)

        # --- Archive Table ---
        self.tbl = QTableWidget(0, 8)
        self.tbl.setHorizontalHeaderLabels([
            "N° / الرقم", "Type / النوع", "Date", "Client / الزبون",
            "Total HT", "Total TTC", "Stock", "Réf. origine"
        ])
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
        root.addWidget(self.tbl, 1)

        # --- Bottom action bar ---
        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.lbl_count = QLabel("0 document(s)")
        self.lbl_count.setStyleSheet("color: #64748B; font-weight: 700;")
        act_row.addWidget(self.lbl_count)
        act_row.addStretch()

        btn_edit = QPushButton("Modifier / تعديل")
        btn_edit.setFixedHeight(36)
        btn_edit.clicked.connect(self._edit_selected)
        act_row.addWidget(btn_edit)

        self.btn_convert = QPushButton("Convertir → / تحويل")
        self.btn_convert.setFixedHeight(36)
        conv_menu = QMenu(self)
        for code, (_, fr, ar) in DOC_TYPES.items():
            conv_menu.addAction(f"→ {fr} / {ar}", lambda c=code: self._convert_selected(c))
        self.btn_convert.setMenu(conv_menu)
        act_row.addWidget(self.btn_convert)

        btn_print = QPushButton("Imprimer / طباعة")
        btn_print.setFixedHeight(36)
        btn_print.clicked.connect(self._print_selected)
        act_row.addWidget(btn_print)

        btn_pdf = QPushButton("Exporter PDF / تصدير PDF")
        btn_pdf.setFixedHeight(36)
        btn_pdf.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFF; font-weight:700; border-radius:5px; padding:0 12px; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        btn_pdf.clicked.connect(self._pdf_selected)
        act_row.addWidget(btn_pdf)

        btn_cancel = QPushButton("Annuler doc / إلغاء")
        btn_cancel.setFixedHeight(36)
        btn_cancel.setStyleSheet(
            "QPushButton { color:#DC2626; border:1px solid #FCA5A5; background:#FEF2F2; border-radius:5px; padding:0 10px; font-weight:700; }"
        )
        btn_cancel.clicked.connect(self._cancel_selected)
        act_row.addWidget(btn_cancel)

        root.addLayout(act_row)

    def _selected_doc(self) -> Optional[Dict[str, Any]]:
        row = self.tbl.currentRow()
        if row < 0 or row >= len(self._docs):
            return None
        return self._docs[row]

    def refresh_data(self) -> None:
        mgr = getattr(self.data_manager, "commercial_docs", None)
        if not mgr:
            return
        try:
            self._docs = mgr.list_documents(
                doc_type=self.cbo_filter_type.currentData() or None,
                search=self.txt_search.text().strip() or None,
            )
        except Exception as err:
            QMessageBox.warning(self, "Erreur", str(err))
            self._docs = []

        self.tbl.setRowCount(0)
        for doc in self._docs:
            r = self.tbl.rowCount()
            self.tbl.insertRow(r)
            dtype = str(doc.get("Doc_Type") or "")
            _, fr, ar = DOC_TYPES.get(dtype, ("DOC", dtype, ""))
            bg_hex, fg_hex = _BADGE_COLORS.get(dtype, ("#F1F5F9", "#334155"))

            self.tbl.setItem(r, 0, QTableWidgetItem(str(doc.get("Doc_Number") or "")))
            t_item = QTableWidgetItem(f"{fr} / {ar}")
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
            stk_item = QTableWidgetItem("✓ Déduit" if doc.get("Stock_Deducted") else "—")
            stk_item.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(r, 6, stk_item)
            self.tbl.setItem(r, 7, QTableWidgetItem(str(doc.get("Source_Doc_Number") or "—")))
        self.lbl_count.setText(f"{len(self._docs)} document(s)")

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
            QMessageBox.information(self, "Conversion", "Veuillez sélectionner un document d'abord.")
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        if not mgr:
            return
        # Double-conversion guard: warn if a target document from this source already exists
        try:
            existing_convs = [
                d for d in mgr.list_documents(doc_type=target_type)
                if int(d.get("Source_Doc_ID") or 0) == int(sel["Doc_ID"])
            ]
            if existing_convs:
                nums = ", ".join(str(d.get("Doc_Number") or "") for d in existing_convs)
                ans_dup = QMessageBox.warning(
                    self,
                    "Document déjà converti / تم التحويل مسبقًا",
                    f"Ce document a déjà été converti en : {nums}\n"
                    f"Voulez-vous créer une autre copie ?\n"
                    f"تم تحويل هذه الوثيقة مسبقًا إلى ({nums}). هل تريد إنشاء نسخة أخرى؟",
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
                "Stock / المخزون",
                "Voulez-vous déduire les quantités du stock ?\nهل تريد خصم الكميات من المخزون؟",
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
                "Conversion réussie / تم التحويل",
                f"Document créé : {new_doc.get('Doc_Number')}",
            )
        except Exception as err:
            QMessageBox.critical(self, "Erreur", str(err))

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
        msg = f"Annuler le document {sel.get('Doc_Number')} ?"
        if sel.get("Stock_Deducted"):
            msg += "\n(Le stock déduit sera automatiquement restauré / سيتم إرجاع المخزون تلقائيًا)"
        if QMessageBox.question(self, "Confirmation", msg, QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        try:
            uid = int(self.current_user.get("User_ID") or 1)
            mgr.cancel_document(int(sel["Doc_ID"]), user_id=uid)
            self.refresh_data()
        except Exception as err:
            QMessageBox.critical(self, "Erreur", str(err))
