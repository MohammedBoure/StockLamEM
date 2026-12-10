# ui/widgets/inventory/tabs_batches/linked_companion_dialog.py
"""
Dialogue de liaison d'un produit en stock avec un ou plusieurs produits compagnons à prix 0
(ex: unité intérieure + unité extérieure d'un climatiseur).
Lors de la vente de l'un ou l'autre, les deux produits sont vendus et sortis ensemble du stock.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QMessageBox, QFrame
)
from PySide6.QtCore import Qt

from i18n import is_rtl, tr
from ui.theme_tokens import BRAND_TEAL, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, scoped_dialog_qss


class LinkedCompanionDialog(QDialog):
    """Permet de lier/délier des produits compagnons à prix 0 (achat 0 / vente 0) à un produit."""

    def __init__(self, manager, batch_data: dict, parent=None):
        super().__init__(parent)
        self.setObjectName("LinkedCompanionDialog")
        self.manager = manager
        self.batch_data = batch_data or {}
        self.product_id = int(self.batch_data.get("Product_ID") or 0)
        self.product_name = str(self.batch_data.get("Product_Name") or f"#{self.product_id}")
        self._candidates = []
        self._selected_ids = set()

        self.setModal(True)
        self.setMinimumSize(540, 440)
        self.resize(600, 500)
        self._build_ui()
        self._load_data()

    def _build_ui(self):
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("inventory.batches.linked_dialog.title"))
        self.setStyleSheet(scoped_dialog_qss("LinkedCompanionDialog"))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        lbl_title = QLabel(tr("inventory.batches.linked_dialog.header", name=self.product_name))
        lbl_title.setWordWrap(True)
        lbl_title.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {BRAND_TEAL};")
        lay.addWidget(lbl_title)

        lbl_hint = QLabel(tr("inventory.batches.linked_dialog.hint"))
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("font-size: 12px; color: #475569; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 8px 10px;")
        lay.addWidget(lbl_hint)

        self.inp_search = QLineEdit()
        self.inp_search.setPlaceholderText(tr("inventory.batches.linked_dialog.search_placeholder"))
        self.inp_search.setMinimumHeight(34)
        self.inp_search.textChanged.connect(self._render_list)
        lay.addWidget(self.inp_search)

        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(True)
        self.list_widget.setStyleSheet(
            "QListWidget { border: 1px solid #CBD5E1; border-radius: 6px; padding: 4px; background: #FFFFFF; }"
            "QListWidget::item { padding: 6px 8px; }"
        )
        self.list_widget.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.list_widget, 1)

        self.lbl_count = QLabel("")
        self.lbl_count.setStyleSheet("font-size: 12px; font-weight: 700; color: #0F766E;")
        lay.addWidget(self.lbl_count)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setFrameShadow(QFrame.Sunken)
        lay.addWidget(sep)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)

        btn_cancel = QPushButton(tr("common.cancel"))
        btn_cancel.setMinimumHeight(34)
        btn_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton(tr("common.save"))
        btn_save.setMinimumHeight(36)
        btn_save.setStyleSheet(PRIMARY_CTA_QSS)
        btn_save.clicked.connect(self._on_save)

        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        lay.addLayout(btn_row)

    def _load_data(self):
        if not self.product_id or not hasattr(self.manager, "products"):
            return
        try:
            existing = self.manager.products.get_linked_companions(self.product_id) or []
            self._selected_ids = {int(r["Product_ID"]) for r in existing}
            self._candidates = self.manager.products.get_zero_price_companion_candidates(
                exclude_product_id=self.product_id
            ) or []
            # Include any already-linked item even if its price changed later
            cand_ids = {int(c["Product_ID"]) for c in self._candidates}
            for ex in existing:
                if int(ex["Product_ID"]) not in cand_ids:
                    self._candidates.insert(0, ex)
        except Exception as err:
            QMessageBox.warning(self, tr("common.error"), str(err))
            self._candidates = []
        self._render_list()

    def _render_list(self):
        q = self.inp_search.text().strip().lower()
        self.list_widget.blockSignals(True)
        self.list_widget.clear()

        shown = 0
        for c in self._candidates:
            cid = int(c["Product_ID"])
            name = str(c.get("Product_Name") or "")
            bc = str(c.get("Barcode") or "").strip()
            ref = str(c.get("Manuf_Cat_No") or "").strip()
            stk = int(float(c.get("Stock_Qty") or 0))
            haystack = f"{name} {bc} {ref}".lower()
            if q and q not in haystack:
                continue

            parts = [name]
            if bc:
                parts.append(f"BC: {bc}")
            if ref:
                parts.append(f"Réf: {ref}")
            parts.append(tr("inventory.batches.linked_dialog.stock_badge", qty=stk))

            it = QListWidgetItem("  |  ".join(parts))
            it.setData(Qt.UserRole, cid)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if cid in self._selected_ids else Qt.Unchecked)
            self.list_widget.addItem(it)
            shown += 1

        if shown == 0:
            empty_it = QListWidgetItem(tr("inventory.batches.linked_dialog.no_candidates"))
            empty_it.setFlags(Qt.NoItemFlags)
            self.list_widget.addItem(empty_it)

        self.list_widget.blockSignals(False)
        self._update_count_label()

    def _on_item_changed(self, item: QListWidgetItem):
        cid = item.data(Qt.UserRole)
        if cid is None:
            return
        if item.checkState() == Qt.Checked:
            self._selected_ids.add(int(cid))
        else:
            self._selected_ids.discard(int(cid))
        self._update_count_label()

    def _update_count_label(self):
        self.lbl_count.setText(
            tr("inventory.batches.linked_dialog.selected_count", count=len(self._selected_ids))
        )

    def _on_save(self):
        ok, msg = self.manager.products.set_linked_companions(
            self.product_id,
            sorted(self._selected_ids),
        )
        if not ok:
            QMessageBox.warning(self, tr("common.error"), msg)
            return
        self.accept()
