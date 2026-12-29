# -*- coding: utf-8 -*-
"""Clean modal editor for Facture Proforma, Facture Réelle, BL, and BC (live FR/AR)."""

from decimal import Decimal
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateEdit, QDialog, QFormLayout, QFrame,
    QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout,
)

from database.commercial_document_manager import (
    DOC_TYPES,
    DEFAULT_TVA_RATE,
    compute_document_totals,
)
from i18n import get_translator, is_rtl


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


class DocumentEditorDialog(QDialog):
    """Create or edit a commercial document with optional stock deduction."""

    def __init__(
        self,
        data_manager,
        doc_type: str = "PROFORMA",
        existing_doc: Optional[Dict[str, Any]] = None,
        current_user: Optional[Dict[str, Any]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self.current_user = current_user or {}
        self.existing_doc = existing_doc
        self.initial_type = str((existing_doc or {}).get("Doc_Type") or doc_type or "PROFORMA").upper()
        self.saved_doc: Optional[Dict[str, Any]] = None
        self.print_after_save = False
        self._clients: List[Dict[str, Any]] = []
        self._catalog: List[Dict[str, Any]] = []
        self._line_product_ids: List[Optional[int]] = []

        self.resize(980, 700)
        self.setMinimumSize(760, 560)
        self.setStyleSheet(
            """
            QDialog { background: #F8FAFC; color: #0F172A; }
            QFrame#Card {
                background: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
            }
            QLabel { border: none; background: transparent; color: #1E293B; }
            QLineEdit, QComboBox, QDateEdit, QTextEdit {
                background: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                padding: 4px 8px;
                color: #0F172A;
            }
            QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QTextEdit:focus {
                border: 1.5px solid #0F766E;
            }
            """
        )
        self._load_lookups()
        self._build_ui()
        if existing_doc:
            self._populate_existing(existing_doc)
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._sync_type_rules()
        self._recalc_totals()

    def _load_lookups(self) -> None:
        if not self.data_manager:
            return
        try:
            if hasattr(self.data_manager, "clients") and hasattr(self.data_manager.clients, "get_all_clients"):
                self._clients = list(self.data_manager.clients.get_all_clients() or [])
        except Exception:
            self._clients = []
        try:
            serials = getattr(self.data_manager, "serials", None)
            if serials is not None and hasattr(serials, "get_catalog_with_theoretical_stock"):
                try:
                    raw = serials.get_catalog_with_theoretical_stock(only_available=False)
                except TypeError:
                    raw = serials.get_catalog_with_theoretical_stock()
                self._catalog = list(raw or [])
        except Exception:
            self._catalog = []

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        top_card = QFrame()
        top_card.setObjectName("Card")
        top_row = QHBoxLayout(top_card)
        top_row.setContentsMargins(12, 10, 12, 10)
        top_row.setSpacing(12)

        self.lbl_type = QLabel()
        top_row.addWidget(self.lbl_type)
        self.cbo_type = QComboBox()
        self.cbo_type.setFixedHeight(34)
        self.cbo_type.setMinimumWidth(200)
        for code in DOC_TYPES:
            self.cbo_type.addItem("", code)
        idx = self.cbo_type.findData(self.initial_type)
        if idx >= 0:
            self.cbo_type.setCurrentIndex(idx)
        self.cbo_type.currentIndexChanged.connect(self._sync_type_rules)
        top_row.addWidget(self.cbo_type)

        self.lbl_date = QLabel()
        top_row.addWidget(self.lbl_date)
        self.dt_date = QDateEdit(QDate.currentDate())
        self.dt_date.setCalendarPopup(True)
        self.dt_date.setDisplayFormat("yyyy-MM-dd")
        self.dt_date.setFixedHeight(34)
        top_row.addWidget(self.dt_date)

        self.lbl_pay = QLabel()
        top_row.addWidget(self.lbl_pay)
        self.cbo_payment = QComboBox()
        self.cbo_payment.setFixedHeight(34)
        self.cbo_payment.addItem("", "ESPECES")
        self.cbo_payment.addItem("", "CHEQUE")
        self.cbo_payment.addItem("", "VIREMENT")
        self.cbo_payment.addItem("", "TERME")
        top_row.addWidget(self.cbo_payment)
        top_row.addStretch()
        root.addWidget(top_card)

        cli_card = QFrame()
        cli_card.setObjectName("Card")
        cli_grid = QGridLayout(cli_card)
        cli_grid.setContentsMargins(12, 10, 12, 10)
        cli_grid.setSpacing(8)

        self.lbl_cli_pick = QLabel()
        cli_grid.addWidget(self.lbl_cli_pick, 0, 0)
        self.cbo_client = QComboBox()
        self.cbo_client.setEditable(True)
        self.cbo_client.setFixedHeight(32)
        self.cbo_client.addItem("", None)
        for c in self._clients:
            cid = c.get("Client_ID")
            cname = str(c.get("Client_Name") or "")
            self.cbo_client.addItem(f"{cname} (#{cid})", c)
        self.cbo_client.currentIndexChanged.connect(self._on_client_picked)
        cli_grid.addWidget(self.cbo_client, 0, 1, 1, 3)

        self.lbl_cli_name = QLabel()
        self.lbl_cli_phone = QLabel()
        self.lbl_cli_addr = QLabel()
        self.txt_client_name = QLineEdit()
        self.txt_client_phone = QLineEdit()
        self.txt_client_addr = QLineEdit()
        self.txt_rc = QLineEdit()
        self.txt_rc.setPlaceholderText("N° RC")
        self.txt_nif = QLineEdit()
        self.txt_nif.setPlaceholderText("NIF")
        self.txt_nis = QLineEdit()
        self.txt_nis.setPlaceholderText("NIS")
        self.txt_ai = QLineEdit()
        self.txt_ai.setPlaceholderText("AI")

        cli_grid.addWidget(self.lbl_cli_name, 1, 0)
        cli_grid.addWidget(self.txt_client_name, 1, 1)
        cli_grid.addWidget(self.lbl_cli_phone, 1, 2)
        cli_grid.addWidget(self.txt_client_phone, 1, 3)
        cli_grid.addWidget(self.lbl_cli_addr, 2, 0)
        cli_grid.addWidget(self.txt_client_addr, 2, 1, 1, 3)
        cli_grid.addWidget(self.txt_rc, 3, 0)
        cli_grid.addWidget(self.txt_nif, 3, 1)
        cli_grid.addWidget(self.txt_nis, 3, 2)
        cli_grid.addWidget(self.txt_ai, 3, 3)
        root.addWidget(cli_card)

        lines_card = QFrame()
        lines_card.setObjectName("Card")
        lines_layout = QVBoxLayout(lines_card)
        lines_layout.setContentsMargins(12, 10, 12, 10)
        lines_layout.setSpacing(8)

        add_bar = QHBoxLayout()
        self.cbo_catalog = QComboBox()
        self.cbo_catalog.setEditable(True)
        self.cbo_catalog.setFixedHeight(32)
        self.cbo_catalog.addItem("", None)
        for p in self._catalog:
            pname = str(p.get("Product_Name") or "")
            price = float(p.get("Selling_Price_TTC") or p.get("Unit_Price_TTC") or 0.0)
            self.cbo_catalog.addItem(f"{pname}  —  {_fmt(price)} DA", p)
        add_bar.addWidget(self.cbo_catalog, 1)

        self.btn_add_cat = QPushButton()
        self.btn_add_cat.setFixedHeight(32)
        self.btn_add_cat.setCursor(Qt.PointingHandCursor)
        self.btn_add_cat.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFF; font-weight:700; border-radius:5px; padding:0 12px; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_add_cat.clicked.connect(self._add_catalog_line)
        add_bar.addWidget(self.btn_add_cat)

        self.btn_add_free = QPushButton()
        self.btn_add_free.setFixedHeight(32)
        self.btn_add_free.setCursor(Qt.PointingHandCursor)
        self.btn_add_free.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#0F766E; border:1px solid #0F766E; font-weight:700; border-radius:5px; padding:0 12px; }"
            "QPushButton:hover { background:#F0FDFA; }"
        )
        self.btn_add_free.clicked.connect(lambda: self._append_line("", "U", 1.0, 0.0, 0.0, None))
        add_bar.addWidget(self.btn_add_free)
        lines_layout.addLayout(add_bar)

        self.tbl = QTableWidget(0, 7)
        hdr = self.tbl.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.Fixed)
        self.tbl.setColumnWidth(6, 44)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.itemChanged.connect(self._on_table_item_changed)
        lines_layout.addWidget(self.tbl, 1)
        root.addWidget(lines_card, 1)

        bot_row = QHBoxLayout()
        bot_row.setSpacing(12)

        opt_card = QFrame()
        opt_card.setObjectName("Card")
        opt_layout = QVBoxLayout(opt_card)
        opt_layout.setContentsMargins(12, 10, 12, 10)
        opt_layout.setSpacing(6)

        checks_row = QHBoxLayout()
        self.chk_tva = QCheckBox("TVA 19%")
        self.chk_tva.setChecked(True)
        self.chk_tva.toggled.connect(self._recalc_totals)
        checks_row.addWidget(self.chk_tva)

        self.chk_timbre = QCheckBox()
        self.chk_timbre.setChecked(False)
        self.chk_timbre.toggled.connect(self._recalc_totals)
        checks_row.addWidget(self.chk_timbre)

        self.chk_stock = QCheckBox()
        self.chk_stock.setChecked(False)
        self.chk_stock.setStyleSheet("QCheckBox { color: #B45309; font-weight: 700; }")
        checks_row.addWidget(self.chk_stock)
        checks_row.addStretch()
        opt_layout.addLayout(checks_row)

        self.txt_notes = QTextEdit()
        self.txt_notes.setFixedHeight(58)
        opt_layout.addWidget(self.txt_notes)
        bot_row.addWidget(opt_card, 3)

        tot_card = QFrame()
        tot_card.setObjectName("Card")
        self.tot_form = QFormLayout(tot_card)
        self.tot_form.setContentsMargins(14, 10, 14, 10)
        self.tot_form.setSpacing(4)
        self.lbl_ht_key = QLabel()
        self.lbl_tva_key = QLabel()
        self.lbl_timbre_key = QLabel()
        self.lbl_ttc_key = QLabel()
        self.lbl_ht = QLabel("0.00 DA")
        self.lbl_tva = QLabel("0.00 DA")
        self.lbl_timbre = QLabel("0.00 DA")
        self.lbl_ttc = QLabel("0.00 DA")
        self.lbl_ttc.setStyleSheet("font-size: 16px; font-weight: 900; color: #0F766E;")
        self.tot_form.addRow(self.lbl_ht_key, self.lbl_ht)
        self.tot_form.addRow(self.lbl_tva_key, self.lbl_tva)
        self.tot_form.addRow(self.lbl_timbre_key, self.lbl_timbre)
        self.tot_form.addRow(self.lbl_ttc_key, self.lbl_ttc)
        bot_row.addWidget(tot_card, 2)
        root.addLayout(bot_row)

        btns = QHBoxLayout()
        btns.addStretch()
        self.btn_cancel = QPushButton()
        self.btn_cancel.setFixedHeight(38)
        self.btn_cancel.clicked.connect(self.reject)
        btns.addWidget(self.btn_cancel)

        self.btn_save = QPushButton()
        self.btn_save.setFixedHeight(38)
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFF; font-weight:800; border-radius:6px; padding:0 18px; }"
            "QPushButton:hover { background:#0D9488; }"
        )
        self.btn_save.clicked.connect(lambda: self._save(print_after=False))
        btns.addWidget(self.btn_save)

        self.btn_save_pdf = QPushButton()
        self.btn_save_pdf.setFixedHeight(38)
        self.btn_save_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_save_pdf.setStyleSheet(
            "QPushButton { background:#1E293B; color:#FFF; font-weight:800; border-radius:6px; padding:0 18px; }"
            "QPushButton:hover { background:#334155; }"
        )
        self.btn_save_pdf.clicked.connect(lambda: self._save(print_after=True))
        btns.addWidget(self.btn_save_pdf)
        root.addLayout(btns)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        if self.existing_doc:
            self.setWindowTitle(
                _L(f"Modifier {self.existing_doc['Doc_Number']}", f"تعديل الوثيقة {self.existing_doc['Doc_Number']}")
            )
        else:
            self.setWindowTitle(_L("Nouveau Document", "وثيقة جديدة"))

        self.lbl_type.setText(f"<b>{_L('Type :', 'النوع :')}</b>")
        for i in range(self.cbo_type.count()):
            code = str(self.cbo_type.itemData(i) or "")
            self.cbo_type.setItemText(i, _doc_label(code))
        self.lbl_date.setText(f"<b>{_L('Date :', 'التاريخ :')}</b>")
        self.lbl_pay.setText(f"<b>{_L('Paiement :', 'الدفع :')}</b>")
        pay_labels = {
            "ESPECES": _L("Espèces", "نقدًا"),
            "CHEQUE": _L("Chèque", "شيك"),
            "VIREMENT": _L("Virement", "تحويل بنكي"),
            "TERME": _L("À terme", "لأجل"),
        }
        for i in range(self.cbo_payment.count()):
            pc = str(self.cbo_payment.itemData(i) or "")
            self.cbo_payment.setItemText(i, pay_labels.get(pc, pc))

        self.lbl_cli_pick.setText(f"<b>{_L('Client enregistré :', 'زبون مسجّل :')}</b>")
        self.cbo_client.setItemText(0, _L("— Saisie libre —", "— إدخال حر —"))
        self.lbl_cli_name.setText(_L("Nom * :", "الاسم * :"))
        self.lbl_cli_phone.setText(_L("Téléphone :", "الهاتف :"))
        self.lbl_cli_addr.setText(_L("Adresse :", "العنوان :"))
        self.txt_client_name.setPlaceholderText(_L("Nom / Raison sociale *", "الاسم أو الشركة *"))
        self.txt_client_phone.setPlaceholderText(_L("Téléphone", "رقم الهاتف"))
        self.txt_client_addr.setPlaceholderText(_L("Adresse", "العنوان"))
        self.cbo_catalog.setItemText(0, _L("— Choisir un produit du catalogue —", "— اختر منتجًا من الكتالوج —"))
        self.btn_add_cat.setText(_L("+ Ajouter produit", "+ إضافة منتج"))
        self.btn_add_free.setText(_L("+ Ligne libre", "+ سطر حر"))
        self.tbl.setHorizontalHeaderLabels([
            _L("Désignation", "البيان"),
            _L("Unité", "الوحدة"),
            _L("Qté", "الكمية"),
            _L("P.U. HT", "سعر الوحدة HT"),
            _L("Remise %", "الخصم %"),
            _L("Total HT", "المجموع HT"),
            "",
        ])
        self.chk_timbre.setText(_L("Timbre Fiscal", "طابع جبائي"))
        self.chk_stock.setText(_L("Déduire du stock", "خصم من المخزون"))
        self.txt_notes.setPlaceholderText(_L("Notes supplémentaires...", "ملاحظات إضافية..."))
        self.lbl_ht_key.setText(_L("Total HT :", "المجموع HT :"))
        self.lbl_tva_key.setText(_L("TVA (19%) :", "الرسم TVA (19%) :"))
        self.lbl_timbre_key.setText(_L("Timbre Fiscal :", "الطابع الجبائي :"))
        self.lbl_ttc_key.setText(f"<b>{_L('Total TTC :', 'المجموع TTC :')}</b>")
        self.btn_cancel.setText(_L("Annuler", "إلغاء"))
        self.btn_save.setText(_L("Enregistrer", "حفظ"))
        self.btn_save_pdf.setText(_L("Enregistrer & PDF", "حفظ وتصدير PDF"))

    def _sync_type_rules(self) -> None:
        is_proforma = str(self.cbo_type.currentData() or "").upper() == "PROFORMA"
        if is_proforma:
            self.chk_stock.setChecked(False)
            self.chk_stock.setEnabled(False)
            self.chk_stock.setVisible(False)
        else:
            self.chk_stock.setEnabled(True)
            self.chk_stock.setVisible(True)

    def _on_client_picked(self, index: int) -> None:
        data = self.cbo_client.itemData(index)
        if not isinstance(data, dict):
            return
        self.txt_client_name.setText(str(data.get("Client_Name") or ""))
        self.txt_client_phone.setText(str(data.get("Phone") or ""))
        self.txt_client_addr.setText(str(data.get("Address") or ""))
        self.txt_rc.setText(str(data.get("Commercial_Reg_No") or ""))
        self.txt_nif.setText(str(data.get("Tax_ID_Number") or ""))

    def _add_catalog_line(self) -> None:
        data = self.cbo_catalog.currentData()
        if not isinstance(data, dict):
            QMessageBox.information(
                self,
                _L("Catalogue", "الكتالوج"),
                _L("Veuillez sélectionner un produit ou utiliser « Ligne libre ».", "يرجى اختيار منتج أو استخدام «سطر حر»."),
            )
            return
        pname = str(data.get("Product_Name") or "")
        pid = int(data.get("Product_ID") or 0) or None
        ttc = float(data.get("Selling_Price_TTC") or data.get("Unit_Price_TTC") or 0.0)
        pu_ht = round(ttc / 1.19, 2) if self.chk_tva.isChecked() and ttc > 0 else ttc
        self._append_line(pname, "U", 1.0, pu_ht, 0.0, pid)

    def _append_line(self, designation: str, unit: str, qty: float, pu_ht: float, disc: float, product_id: Optional[int]) -> None:
        self.tbl.blockSignals(True)
        row = self.tbl.rowCount()
        self.tbl.insertRow(row)
        self._line_product_ids.append(product_id)
        self.tbl.setItem(row, 0, QTableWidgetItem(designation))
        self.tbl.setItem(row, 1, QTableWidgetItem(unit or "U"))
        self.tbl.setItem(row, 2, QTableWidgetItem(f"{qty:.2f}"))
        self.tbl.setItem(row, 3, QTableWidgetItem(f"{pu_ht:.2f}"))
        self.tbl.setItem(row, 4, QTableWidgetItem(f"{disc:.1f}"))
        total_item = QTableWidgetItem("0.00")
        total_item.setFlags(total_item.flags() & ~Qt.ItemIsEditable)
        total_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tbl.setItem(row, 5, total_item)
        btn_del = QPushButton("✕")
        btn_del.setCursor(Qt.PointingHandCursor)
        btn_del.setStyleSheet("QPushButton { color:#DC2626; border:none; font-weight:800; }")
        btn_del.clicked.connect(lambda _=False, b=btn_del: self._remove_row_by_button(b))
        self.tbl.setCellWidget(row, 6, btn_del)
        self.tbl.blockSignals(False)
        self._recalc_totals()

    def _remove_row_by_button(self, btn: QPushButton) -> None:
        for r in range(self.tbl.rowCount()):
            if self.tbl.cellWidget(r, 6) is btn:
                self.tbl.removeRow(r)
                if r < len(self._line_product_ids):
                    self._line_product_ids.pop(r)
                self._recalc_totals()
                break

    def _on_table_item_changed(self, _item: QTableWidgetItem) -> None:
        self._recalc_totals()

    def _collect_lines(self) -> List[Dict[str, Any]]:
        lines: List[Dict[str, Any]] = []
        for r in range(self.tbl.rowCount()):
            des = (self.tbl.item(r, 0).text() if self.tbl.item(r, 0) else "").strip()
            if not des:
                continue
            unit = (self.tbl.item(r, 1).text() if self.tbl.item(r, 1) else "U").strip() or "U"
            try:
                qty = float((self.tbl.item(r, 2).text() if self.tbl.item(r, 2) else "1").replace(",", ".").replace(" ", ""))
            except ValueError:
                qty = 1.0
            try:
                pu = float((self.tbl.item(r, 3).text() if self.tbl.item(r, 3) else "0").replace(",", ".").replace(" ", ""))
            except ValueError:
                pu = 0.0
            try:
                disc = float((self.tbl.item(r, 4).text() if self.tbl.item(r, 4) else "0").replace(",", ".").replace(" ", ""))
            except ValueError:
                disc = 0.0
            pid = self._line_product_ids[r] if r < len(self._line_product_ids) else None
            lines.append({
                "product_id": pid,
                "designation": des,
                "unit_label": unit,
                "quantity": max(0.0, qty),
                "unit_price_ht": max(0.0, pu),
                "discount_pct": max(0.0, min(100.0, disc)),
            })
        return lines

    def _recalc_totals(self) -> None:
        self.tbl.blockSignals(True)
        for r in range(self.tbl.rowCount()):
            try:
                qty = float((self.tbl.item(r, 2).text() if self.tbl.item(r, 2) else "0").replace(",", ".").replace(" ", ""))
            except ValueError:
                qty = 0.0
            try:
                pu = float((self.tbl.item(r, 3).text() if self.tbl.item(r, 3) else "0").replace(",", ".").replace(" ", ""))
            except ValueError:
                pu = 0.0
            try:
                disc = float((self.tbl.item(r, 4).text() if self.tbl.item(r, 4) else "0").replace(",", ".").replace(" ", ""))
            except ValueError:
                disc = 0.0
            l_ht = qty * pu * (1.0 - max(0.0, min(100.0, disc)) / 100.0)
            if self.tbl.item(r, 5):
                self.tbl.item(r, 5).setText(_fmt(l_ht))
        self.tbl.blockSignals(False)
        totals = compute_document_totals(
            self._collect_lines(),
            apply_tva=self.chk_tva.isChecked(),
            tva_rate=DEFAULT_TVA_RATE,
            apply_timbre=self.chk_timbre.isChecked(),
        )
        self.lbl_ht.setText(f"{_fmt(totals['total_ht'])} DA")
        self.lbl_tva.setText(f"{_fmt(totals['total_tva'])} DA")
        self.lbl_timbre.setText(f"{_fmt(totals['timbre_amount'])} DA")
        self.lbl_ttc.setText(f"{_fmt(totals['total_ttc'])} DA")

    def _populate_existing(self, doc: Dict[str, Any]) -> None:
        d_str = str(doc.get("Doc_Date") or "")[:10]
        parsed = QDate.fromString(d_str, "yyyy-MM-dd")
        if parsed.isValid():
            self.dt_date.setDate(parsed)
        pi = self.cbo_payment.findData(str(doc.get("Payment_Mode") or "ESPECES").upper())
        if pi >= 0:
            self.cbo_payment.setCurrentIndex(pi)
        self.txt_client_name.setText(str(doc.get("Client_Name") or ""))
        self.txt_client_phone.setText(str(doc.get("Client_Phone") or ""))
        self.txt_client_addr.setText(str(doc.get("Client_Address") or ""))
        self.txt_rc.setText(str(doc.get("Client_RC") or ""))
        self.txt_nif.setText(str(doc.get("Client_NIF") or ""))
        self.txt_nis.setText(str(doc.get("Client_NIS") or ""))
        self.txt_ai.setText(str(doc.get("Client_AI") or ""))
        self.chk_tva.setChecked(bool(doc.get("Apply_TVA")))
        self.chk_timbre.setChecked(bool(doc.get("Apply_Timbre")))
        self.chk_stock.setChecked(bool(doc.get("Stock_Deducted")))
        self.txt_notes.setPlainText(str(doc.get("Notes") or ""))
        for ln in (doc.get("lines") or []):
            self._append_line(
                str(ln.get("Designation") or ""),
                str(ln.get("Unit_Label") or "U"),
                float(ln.get("Quantity") or 1),
                float(ln.get("Unit_Price_HT") or 0),
                float(ln.get("Discount_Pct") or 0),
                int(ln["Product_ID"]) if ln.get("Product_ID") else None,
            )

    def _save(self, print_after: bool = False) -> None:
        client_name = self.txt_client_name.text().strip()
        if not client_name:
            QMessageBox.warning(self, _L("Champ requis", "حقل مطلوب"), _L("Veuillez saisir le nom du client.", "يرجى إدخال اسم الزبون."))
            return
        lines = self._collect_lines()
        if not lines:
            QMessageBox.warning(self, _L("Document vide", "وثيقة فارغة"), _L("Veuillez ajouter au moins une ligne.", "يرجى إضافة سطر واحد على الأقل."))
            return
        mgr = getattr(self.data_manager, "commercial_docs", None)
        if not mgr:
            QMessageBox.critical(self, _L("Erreur", "خطأ"), "Service commercial_docs indisponible.")
            return
        c_data = self.cbo_client.currentData()
        client_id = int(c_data.get("Client_ID")) if isinstance(c_data, dict) and c_data.get("Client_ID") else (
            self.existing_doc.get("Client_ID") if self.existing_doc else None
        )
        uid = int(self.current_user.get("User_ID") or 1)
        kwargs = dict(
            doc_type=self.cbo_type.currentData(),
            lines=lines,
            client_name=client_name,
            doc_date=self.dt_date.date().toString("yyyy-MM-dd"),
            client_id=client_id,
            client_address=self.txt_client_addr.text().strip(),
            client_phone=self.txt_client_phone.text().strip(),
            client_rc=self.txt_rc.text().strip(),
            client_nif=self.txt_nif.text().strip(),
            client_nis=self.txt_nis.text().strip(),
            client_ai=self.txt_ai.text().strip(),
            payment_mode=self.cbo_payment.currentData(),
            apply_tva=self.chk_tva.isChecked(),
            tva_rate=Decimal("19.00"),
            apply_timbre=self.chk_timbre.isChecked(),
            deduct_stock=self.chk_stock.isChecked(),
            notes=self.txt_notes.toPlainText().strip(),
            user_id=uid,
        )
        try:
            if self.existing_doc:
                self.saved_doc = mgr.update_document(int(self.existing_doc["Doc_ID"]), **kwargs)
            else:
                self.saved_doc = mgr.create_document(**kwargs)
            self.print_after_save = print_after
            self.accept()
        except Exception as err:
            QMessageBox.critical(self, _L("Erreur", "خطأ"), str(err))
