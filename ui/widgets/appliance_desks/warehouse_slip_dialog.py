# ui/widgets/appliance_desks/warehouse_slip_dialog.py
"""
Warehouse Pickup Slip Dialog (📝 وصل جلب سلعة من المخزن — ETS Kenioua / Magasin Jijel).
- Selects real catalog products from Products_Master (so Entrée Magasin can auto-add to Stock accurately!).
- Only APPROVED drivers (🛡️ معتمد) can be selected.
- Supports 🚨 Urgent run toggle with editable driver fee defaulting to 400 DA.
- Creating/printing does NOT touch stock; actual entry happens in Sortie/Entrée Magasin ('📥 دخول للمخزن').
"""

from __future__ import annotations

import os
from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QMarginsF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPageLayout, QPageSize, QPainter, QPen, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from database.warehouse_slip_manager import (
    DEFAULT_URGENT_FEE_DA, SOURCES, create_slip, ensure_warehouse_slip_schema,
    list_approved_drivers, list_catalog_products, list_slips,
)
from i18n import get_translator, is_rtl, tr


def _source_label(code: str) -> str:
    key = "desks.warehouse_slip.source_jijel_casino_label" if str(code).upper() == "JIJEL_CASINO" else "desks.warehouse_slip.source_ets_kenioua_label"
    fallback = (SOURCES.get(str(code).upper()) or SOURCES["ETS_KENIOUA"])["label"]
    return tr(key, fallback)


def _source_address(code: str) -> str:
    key = "desks.warehouse_slip.source_jijel_casino_address" if str(code).upper() == "JIJEL_CASINO" else "desks.warehouse_slip.source_ets_kenioua_address"
    fallback = (SOURCES.get(str(code).upper()) or SOURCES["ETS_KENIOUA"])["address"]
    return tr(key, fallback)


class WarehouseSlipDialog(QDialog):
    """Create, print, and track warehouse pickup slips linked to Products_Master."""

    def __init__(self, parent: Optional[QWidget] = None, data_manager: Any = None, user_id: Optional[int] = None):
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.user_id = user_id
        self._draft_items: List[Dict[str, Any]] = []
        self._catalog_map: Dict[str, Dict[str, Any]] = {}
        self._archive_rows: List[Dict[str, Any]] = []

        self.setObjectName("WarehouseSlipDialog")
        self.setMinimumSize(880, 500)
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint | Qt.WindowMinimizeButtonHint)
        from ui.dialog_utils import fit_dialog_to_screen
        self.resize(1220, 640)
        fit_dialog_to_screen(self, center=True)
        self.setStyleSheet(
            "QDialog#WarehouseSlipDialog { background:#F1F5F9; }"
            "QLabel { color:#0F172A; }"
            "QComboBox, QLineEdit, QSpinBox { min-height:34px; border:1.5px solid #CBD5E1; "
            "border-radius:7px; padding:0 8px; background:#FFFFFF; color:#0F172A; font-size:12.5px; }"
            "QTableWidget { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:8px; "
            "gridline-color:#E2E8F0; font-size:12px; }"
            "QHeaderView::section { background:#F8FAFC; color:#334155; font-weight:800; "
            "font-size:11.5px; padding:5px; border:none; border-bottom:1.5px solid #CBD5E1; }"
        )
        try:
            ensure_warehouse_slip_schema(self.db)
        except Exception:
            pass
        self._init_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        self._load_approved_drivers()
        self._load_catalog_products()
        self._reload_archive()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        hdr = QFrame()
        hdr.setStyleSheet("QFrame { background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; }")
        hl = QVBoxLayout(hdr)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.setSpacing(2)
        self._lbl_title = QLabel()
        self._lbl_title.setStyleSheet("font-size:14px; font-weight:900; color:#0F766E; border:none;")
        self._lbl_sub = QLabel()
        self._lbl_sub.setWordWrap(True)
        self._lbl_sub.setStyleSheet("font-size:11.5px; color:#475569; border:none;")
        hl.addWidget(self._lbl_title)
        hl.addWidget(self._lbl_sub)
        root.addWidget(hdr)

        card = QFrame()
        card.setStyleSheet("QFrame { background:#FFFFFF; border:1.5px solid #99F6E4; border-radius:10px; }")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        row_top = QHBoxLayout()
        row_top.setSpacing(8)
        self._lbl_source = QLabel()
        row_top.addWidget(self._lbl_source)
        self.cmb_source = QComboBox()
        self.cmb_source.addItem("", "ETS_KENIOUA")
        self.cmb_source.addItem("", "JIJEL_CASINO")
        self.cmb_source.setMinimumWidth(250)
        row_top.addWidget(self.cmb_source)

        self._lbl_driver = QLabel()
        row_top.addWidget(self._lbl_driver)
        self.cmb_driver = QComboBox()
        self.cmb_driver.setMinimumWidth(230)
        row_top.addWidget(self.cmb_driver, 1)

        self._btn_refresh_drv = QPushButton("↻")
        self._btn_refresh_drv.setFixedSize(34, 34)
        self._btn_refresh_drv.clicked.connect(self._load_approved_drivers)
        row_top.addWidget(self._btn_refresh_drv)
        cl.addLayout(row_top)

        self.lbl_drv_warn = QLabel()
        self.lbl_drv_warn.setStyleSheet(
            "font-size:11px; font-weight:700; color:#B45309; background:#FFFBEB; "
            "border:1px solid #FCD34D; border-radius:6px; padding:4px 8px;"
        )
        self.lbl_drv_warn.setVisible(False)
        cl.addWidget(self.lbl_drv_warn)

        # Catalog product selector row
        row_item = QHBoxLayout()
        row_item.setSpacing(8)
        self.cmb_product = QComboBox()
        self.cmb_product.setEditable(True)
        self.cmb_product.setInsertPolicy(QComboBox.NoInsert)
        self.cmb_product.setMinimumWidth(360)
        self._lbl_product = QLabel()
        row_item.addWidget(self._lbl_product)
        row_item.addWidget(self.cmb_product, 1)

        self.spn_qty = QSpinBox()
        self.spn_qty.setRange(1, 999)
        self.spn_qty.setValue(1)
        self.spn_qty.setMinimumWidth(70)
        self._lbl_qty = QLabel()
        row_item.addWidget(self._lbl_qty)
        row_item.addWidget(self.spn_qty)

        self._btn_add_item = QPushButton()
        self._btn_add_item.setCursor(Qt.PointingHandCursor)
        self._btn_add_item.setFixedHeight(34)
        self._btn_add_item.setStyleSheet(
            "QPushButton { background:#0F766E; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 14px; font-weight:800; font-size:12px; }"
            "QPushButton:hover { background:#0A5C59; }"
        )
        self._btn_add_item.clicked.connect(self._add_draft_item)
        row_item.addWidget(self._btn_add_item)
        cl.addLayout(row_item)

        self.tbl_draft = QTableWidget(0, 4)
        self.tbl_draft.verticalHeader().setVisible(False)
        self.tbl_draft.setFixedHeight(125)
        self.tbl_draft.setEditTriggers(QTableWidget.NoEditTriggers)
        dh = self.tbl_draft.horizontalHeader()
        dh.setSectionResizeMode(0, QHeaderView.Stretch)
        dh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        dh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        dh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        cl.addWidget(self.tbl_draft)

        # Urgent 400 DA row
        urg_row = QHBoxLayout()
        urg_row.setSpacing(10)
        self.chk_urgent = QCheckBox()
        self.chk_urgent.setCursor(Qt.PointingHandCursor)
        self.chk_urgent.setStyleSheet(
            "QCheckBox { background:#FEF2F2; color:#DC2626; border:1px solid #FCA5A5; "
            "border-radius:6px; padding:5px 10px; font-size:12px; font-weight:800; }"
            "QCheckBox:checked { background:#DC2626; color:#FFFFFF; border-color:#B91C1C; }"
        )
        urg_row.addWidget(self.chk_urgent)

        self._lbl_fee = QLabel()
        self._lbl_fee.setStyleSheet("font-size:12px; font-weight:700; color:#334155;")
        self.spn_fee = QSpinBox()
        self.spn_fee.setRange(0, 20000)
        self.spn_fee.setSingleStep(100)
        self.spn_fee.setValue(DEFAULT_URGENT_FEE_DA)
        self.spn_fee.setSuffix(" DA")
        self.spn_fee.setEnabled(False)
        self.spn_fee.setMinimumWidth(110)
        self.chk_urgent.toggled.connect(self.spn_fee.setEnabled)
        urg_row.addWidget(self._lbl_fee)
        urg_row.addWidget(self.spn_fee)
        urg_row.addStretch()
        cl.addLayout(urg_row)

        row_save = QHBoxLayout()
        row_save.setSpacing(8)
        self.txt_notes = QLineEdit()
        self._lbl_notes = QLabel()
        row_save.addWidget(self._lbl_notes)
        row_save.addWidget(self.txt_notes, 1)

        self._btn_save_print = QPushButton()
        self._btn_save_print.setCursor(Qt.PointingHandCursor)
        self._btn_save_print.setFixedHeight(36)
        self._btn_save_print.setStyleSheet(
            "QPushButton { background:#1D4ED8; color:#FFFFFF; border:none; border-radius:7px; "
            "padding:0 16px; font-weight:800; font-size:12.5px; }"
            "QPushButton:hover { background:#1E40AF; }"
        )
        self._btn_save_print.clicked.connect(self._on_save_and_print)
        row_save.addWidget(self._btn_save_print)
        cl.addLayout(row_save)
        root.addWidget(card)

        self._lbl_arch = QLabel()
        self._lbl_arch.setStyleSheet("font-size:12.5px; font-weight:800; color:#334155;")
        root.addWidget(self._lbl_arch)

        self.tbl_archive = QTableWidget(0, 7)
        self.tbl_archive.verticalHeader().setVisible(False)
        self.tbl_archive.verticalHeader().setDefaultSectionSize(44)
        self.tbl_archive.setAlternatingRowColors(False)
        self.tbl_archive.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_archive.setSelectionBehavior(QTableWidget.SelectRows)
        class _SlipArchiveColorDelegate(QStyledItemDelegate):
            def paint(self, painter: QPainter, option, index) -> None:
                bg_val = index.data(Qt.BackgroundRole)
                bg_c = bg_val.color() if hasattr(bg_val, "color") else (bg_val if isinstance(bg_val, QColor) else None)
                if bg_c is None or not bg_c.isValid():
                    super().paint(painter, option, index)
                    return
                fg_val = index.data(Qt.ForegroundRole)
                fg_c = fg_val.color() if hasattr(fg_val, "color") else (fg_val if isinstance(fg_val, QColor) else QColor("#0F172A"))
                painter.save()
                r = option.rect
                painter.fillRect(r, bg_c)
                painter.setPen(QPen(QColor("#CBD5E1"), 1))
                painter.drawLine(r.left(), r.bottom(), r.right(), r.bottom())
                if option.state & QStyle.State_Selected:
                    painter.setPen(QPen(QColor("#0F766E"), 2))
                    painter.drawLine(r.left(), r.top() + 1, r.right(), r.top() + 1)
                    painter.drawLine(r.left(), r.bottom() - 1, r.right(), r.bottom() - 1)
                font = option.font
                font.setBold(True)
                painter.setFont(font)
                painter.setPen(fg_c)
                al_val = index.data(Qt.TextAlignmentRole)
                default_al = Qt.AlignVCenter | (Qt.AlignRight if is_rtl() else Qt.AlignLeft)
                al = int(al_val) if al_val else int(default_al)
                painter.drawText(r.adjusted(6, 2, -6, -2), al, str(index.data(Qt.DisplayRole) or ""))
                painter.restore()
        self.tbl_archive.setItemDelegate(_SlipArchiveColorDelegate(self.tbl_archive))
        self._archive_fp: Optional[str] = None
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(5000)
        self._live_timer.timeout.connect(self._poll_archive_sync)
        self._live_timer.start()
        ah = self.tbl_archive.horizontalHeader()
        ah.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        ah.setSectionResizeMode(5, QHeaderView.Stretch)
        ah.setSectionResizeMode(6, QHeaderView.ResizeToContents)
        root.addWidget(self.tbl_archive, 1)

        bot = QHBoxLayout()
        bot.addStretch()
        self._btn_close = QPushButton()
        self._btn_close.setFixedHeight(34)
        self._btn_close.setCursor(Qt.PointingHandCursor)
        self._btn_close.setStyleSheet(
            "QPushButton { background:#FFFFFF; color:#334155; border:1px solid #CBD5E1; "
            "border-radius:7px; padding:0 18px; font-weight:700; }"
        )
        self._btn_close.clicked.connect(self.accept)
        bot.addWidget(self._btn_close)
        root.addLayout(bot)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(tr("desks.warehouse_slip.title"))
        self._lbl_title.setText(tr("desks.warehouse_slip.header_title"))
        self._lbl_sub.setText(tr("desks.warehouse_slip.header_subtitle"))
        self._lbl_source.setText(tr("desks.warehouse_slip.lbl_source"))
        for i in range(self.cmb_source.count()):
            code = str(self.cmb_source.itemData(i) or "ETS_KENIOUA")
            self.cmb_source.setItemText(i, _source_label(code))
        self._lbl_driver.setText(tr("desks.warehouse_slip.lbl_driver"))
        self._btn_refresh_drv.setToolTip(tr("desks.warehouse_slip.btn_refresh_drivers_tip"))
        self.lbl_drv_warn.setText(tr("desks.warehouse_slip.lbl_driver_warn"))
        self._lbl_product.setText(tr("desks.warehouse_slip.lbl_product"))
        self.cmb_product.lineEdit().setPlaceholderText(tr("desks.warehouse_slip.product_placeholder"))
        self._lbl_qty.setText(tr("desks.warehouse_slip.lbl_qty"))
        self._btn_add_item.setText(tr("desks.warehouse_slip.btn_add_item"))
        self.tbl_draft.setHorizontalHeaderLabels([
            tr("desks.warehouse_slip.draft_col_product"),
            tr("desks.warehouse_slip.draft_col_qty"),
            tr("desks.warehouse_slip.draft_col_linked"),
            tr("desks.warehouse_slip.draft_col_delete"),
        ])
        self.chk_urgent.setText(tr("desks.warehouse_slip.chk_urgent"))
        self._lbl_fee.setText(tr("desks.warehouse_slip.lbl_fee"))
        self._lbl_notes.setText(tr("desks.warehouse_slip.lbl_notes"))
        self.txt_notes.setPlaceholderText(tr("desks.warehouse_slip.notes_placeholder"))
        self._btn_save_print.setText(tr("desks.warehouse_slip.btn_save_print"))
        self._lbl_arch.setText(tr("desks.warehouse_slip.lbl_archive"))
        self.tbl_archive.setHorizontalHeaderLabels([
            tr("desks.warehouse_slip.arch_col_ref"),
            tr("desks.warehouse_slip.arch_col_date"),
            tr("desks.warehouse_slip.arch_col_source"),
            tr("desks.warehouse_slip.arch_col_driver"),
            tr("desks.warehouse_slip.arch_col_priority"),
            tr("desks.warehouse_slip.arch_col_items"),
            tr("desks.warehouse_slip.arch_col_status"),
        ])
        self._btn_close.setText(tr("common.close"))
        self._refresh_draft_table()
        if self._archive_rows:
            self._render_archive()

    def _load_approved_drivers(self) -> None:
        drivers = list_approved_drivers(self.db)
        self.cmb_driver.clear()
        for d in drivers:
            name = str(d.get("Full_Name") or "")
            phone = str(d.get("Phone") or "").strip()
            disp = f"🛡️ {name} ({phone})" if phone else f"🛡️ {name}"
            self.cmb_driver.addItem(disp, d)
        self.lbl_drv_warn.setVisible(len(drivers) == 0)

    def _load_catalog_products(self) -> None:
        prods = list_catalog_products(self.db)
        self._catalog_map = {}
        self.cmb_product.clear()
        for p in prods:
            name = str(p.get("Product_Name") or "")
            ref = str(p.get("Manuf_Cat_No") or p.get("Barcode") or "").strip()
            disp = f"{name}  [{ref}]" if ref else name
            self._catalog_map[disp] = p
            self.cmb_product.addItem(disp, p)
        comp = self.cmb_product.completer()
        if comp:
            comp.setCaseSensitivity(Qt.CaseInsensitive)
            comp.setFilterMode(Qt.MatchContains)
        self.cmb_product.setCurrentIndex(-1)
        self.cmb_product.lineEdit().clear()

    def _add_draft_item(self) -> None:
        import re as _re
        typed = self.cmb_product.currentText().strip()
        if not typed:
            return
        prod = self._catalog_map.get(typed)
        if prod is None:
            idx = self.cmb_product.currentIndex()
            if idx >= 0 and self.cmb_product.itemText(idx).strip() == typed:
                prod = self.cmb_product.itemData(idx)
        if prod is None:
            # Try exact case-insensitive match or [REF] bracket code match
            low = typed.lower()
            m_ref = _re.search(r"\[([^\]]+)\]", typed)
            ref_tok = m_ref.group(1).strip().lower() if m_ref else ""
            for disp, p in self._catalog_map.items():
                if disp.lower() == low or str(p.get("Product_Name") or "").strip().lower() == low:
                    prod = p
                    break
                if ref_tok and (
                    str(p.get("Manuf_Cat_No") or "").strip().lower() == ref_tok
                    or str(p.get("Barcode") or "").strip().lower() == ref_tok
                ):
                    prod = p
                    break
        qty = int(self.spn_qty.value())
        if isinstance(prod, dict):
            self._draft_items.append({
                "product_id": int(prod["Product_ID"]),
                "name": str(prod["Product_Name"]),
                "qty": qty,
            })
        else:
            QMessageBox.warning(
                self,
                tr("desks.warehouse_slip.warn_unknown_product_title"),
                tr("desks.warehouse_slip.warn_unknown_product_body", name=typed),
            )
            self.cmb_product.setFocus()
            return
        self.cmb_product.setCurrentIndex(-1)
        self.cmb_product.lineEdit().clear()
        self.spn_qty.setValue(1)
        self._refresh_draft_table()

    def _refresh_draft_table(self) -> None:
        self.tbl_draft.setRowCount(len(self._draft_items))
        for i, it in enumerate(self._draft_items):
            self.tbl_draft.setItem(i, 0, QTableWidgetItem(str(it["name"])))
            iq = QTableWidgetItem(str(it["qty"]))
            iq.setTextAlignment(Qt.AlignCenter)
            self.tbl_draft.setItem(i, 1, iq)
            linked = bool(it.get("product_id"))
            il = QTableWidgetItem(
                tr("desks.warehouse_slip.linked_yes") if linked else tr("desks.warehouse_slip.linked_free")
            )
            il.setTextAlignment(Qt.AlignCenter)
            if linked:
                il.setForeground(Qt.darkGreen)
            self.tbl_draft.setItem(i, 2, il)
            btn_rm = QPushButton("✖")
            btn_rm.setCursor(Qt.PointingHandCursor)
            btn_rm.setStyleSheet("QPushButton { color:#B91C1C; border:none; font-weight:900; }")
            btn_rm.clicked.connect(lambda _=False, idx=i: self._remove_draft_item(idx))
            self.tbl_draft.setCellWidget(i, 3, btn_rm)

    def _remove_draft_item(self, idx: int) -> None:
        if 0 <= idx < len(self._draft_items):
            self._draft_items.pop(idx)
            self._refresh_draft_table()

    def _on_save_and_print(self) -> None:
        if self.cmb_product.currentText().strip():
            self._add_draft_item()
        if not self._draft_items:
            QMessageBox.warning(self, tr("common.warning"), tr("desks.warehouse_slip.warn_need_item"))
            return
        drv = self.cmb_driver.currentData()
        if not isinstance(drv, dict):
            QMessageBox.warning(
                self,
                tr("desks.warehouse_slip.warn_need_driver_title"),
                tr("desks.warehouse_slip.warn_need_driver_body"),
            )
            return
        src = str(self.cmb_source.currentData() or "ETS_KENIOUA")
        notes = self.txt_notes.text().strip()
        is_urg = self.chk_urgent.isChecked()
        fee_da = int(self.spn_fee.value()) if is_urg else 0
        try:
            slip = create_slip(
                source_code=src,
                driver_id=int(drv["Transporter_ID"]),
                driver_name=str(drv.get("Full_Name") or ""),
                items=self._draft_items,
                notes=notes,
                is_urgent=is_urg,
                driver_fee_da=fee_da,
                created_by=self.user_id,
                db=self.db,
            )
            self._draft_items = []
            self.txt_notes.clear()
            self.chk_urgent.setChecked(False)
            self._refresh_draft_table()
            self._reload_archive()
            self._export_slip_pdf(slip)
        except Exception as exc:
            QMessageBox.warning(self, tr("common.error"), str(exc))

    def _archive_fingerprint(self) -> Optional[str]:
        try:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*), COALESCE(MAX(Updated_At), ''), "
                    "COALESCE(SUM(CASE WHEN Status = 'ARRIVED' THEN 1 ELSE 0 END), 0), "
                    "COALESCE(SUM(CASE WHEN Driver_Stage = 'ON_THE_WAY' THEN 1 ELSE 0 END), 0), "
                    "COALESCE(SUM(CASE WHEN Driver_Stage = 'ACCEPTED' THEN 1 ELSE 0 END), 0) "
                    "FROM warehouse_pickup_slips"
                )
                row = cur.fetchone()
                cur.close()
                return str(row)
        except Exception:
            return None

    def _poll_archive_sync(self) -> None:
        if not self.isVisible():
            return
        fp = self._archive_fingerprint()
        if fp and fp == self._archive_fp:
            return
        self._archive_fp = fp
        self._reload_archive()

    def closeEvent(self, event) -> None:
        if hasattr(self, "_live_timer") and self._live_timer is not None:
            self._live_timer.stop()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        if hasattr(self, "_live_timer") and self._live_timer is not None:
            self._live_timer.stop()
        super().done(result)

    def _reload_archive(self) -> None:
        self._archive_fp = self._archive_fingerprint()
        self._archive_rows = list_slips(limit=40, db=self.db)
        self._render_archive()

    def _render_archive(self) -> None:
        rows = self._archive_rows
        self.tbl_archive.setRowCount(len(rows))
        for r_idx, r in enumerate(rows):
            st = str(r.get("Status") or "PENDING").upper()
            stage = str(r.get("Driver_Stage") or "WAITING").upper()
            is_urg = bool(int(r.get("Is_Urgent") or 0))
            fee = int(r.get("Driver_Fee_DA") or 0)

            if st in ("ARRIVED", "CONFIRMED"):
                row_bg, row_fg, ref_prefix = QColor("#86EFAC"), QColor("#065F46"), "🟢 "
            elif st == "CANCELLED":
                row_bg, row_fg, ref_prefix = QColor("#E2E8F0"), QColor("#475569"), "⛔ "
            elif stage == "ON_THE_WAY":
                row_bg, row_fg, ref_prefix = QColor("#BAE6FD"), QColor("#0C4A6E"), "🚚 "
            elif stage == "ACCEPTED":
                row_bg, row_fg, ref_prefix = QColor("#FDE68A"), QColor("#78350F"), "🟡 "
            elif is_urg:
                row_bg, row_fg, ref_prefix = QColor("#FECACA"), QColor("#7F1D1D"), "🚨 "
            else:
                row_bg, row_fg, ref_prefix = QColor("#FEE2E2"), QColor("#991B1B"), "🔴 "

            it_ref = QTableWidgetItem(f"{ref_prefix}{str(r.get('Slip_Ref') or '')}")
            dt_raw = str(r.get("Created_At") or "")[:16]
            it_dt = QTableWidgetItem(dt_raw)
            it_src = QTableWidgetItem(str(r.get("Source_Short") or ""))
            it_drv = QTableWidgetItem(f"🛡️ {r.get('Driver_Name') or '—'}")
            it_u = QTableWidgetItem(
                tr("desks.warehouse_slip.priority_urgent", fee=fee) if is_urg else tr("desks.warehouse_slip.priority_normal")
            )
            it_u.setTextAlignment(Qt.AlignCenter)
            sep = " ، " if is_rtl() else ", "
            summary = sep.join(f"{it.get('name')} ×{it.get('qty')}" for it in (r.get("items") or []))
            if r.get("Notes"):
                summary += f"  ({r['Notes']})"
            it_sum = QTableWidgetItem(summary)

            for col_i, it_c in enumerate((it_ref, it_dt, it_src, it_drv, it_u, it_sum)):
                it_c.setBackground(row_bg)
                it_c.setForeground(row_fg)
                self.tbl_archive.setItem(r_idx, col_i, it_c)

            aw = QWidget()
            aw.setStyleSheet(f"background:{row_bg.name()};")
            al = QHBoxLayout(aw)
            al.setContentsMargins(3, 2, 3, 2)
            al.setSpacing(4)
            if st == "PENDING":
                if stage == "ON_THE_WAY":
                    lbl_p = QLabel(tr("desks.warehouse_slip.status_on_the_way"))
                    lbl_p.setStyleSheet("color:#0C4A6E; font-size:10.5px; font-weight:800;")
                elif stage == "ACCEPTED":
                    lbl_p = QLabel(tr("desks.warehouse_slip.status_accepted"))
                    lbl_p.setStyleSheet("color:#78350F; font-size:10.5px; font-weight:800;")
                else:
                    lbl_p = QLabel(tr("desks.warehouse_slip.status_pending"))
                    lbl_p.setStyleSheet("color:#991B1B; font-size:10.5px; font-weight:800;")
                al.addWidget(lbl_p)
            elif st in ("ARRIVED", "CONFIRMED"):
                bl_txt = f" ({r.get('Warehouse_BL_Ref')})" if r.get("Warehouse_BL_Ref") else ""
                lbl = QLabel(tr("desks.warehouse_slip.status_entered", bl=bl_txt))
                lbl.setStyleSheet("color:#065F46; font-size:10.5px; font-weight:800;")
                al.addWidget(lbl)
            else:
                lbl = QLabel(tr("desks.warehouse_slip.status_cancelled"))
                lbl.setStyleSheet("color:#475569; font-size:11px; font-weight:700;")
                al.addWidget(lbl)

            btn_pdf = QPushButton("🖨️")
            btn_pdf.setToolTip(tr("desks.warehouse_slip.btn_reprint_tip"))
            btn_pdf.setCursor(Qt.PointingHandCursor)
            btn_pdf.clicked.connect(lambda _=False, sl=r: self._export_slip_pdf(sl))
            al.addWidget(btn_pdf)
            self.tbl_archive.setCellWidget(r_idx, 6, aw)


    def _export_slip_pdf(self, slip: Dict[str, Any]) -> None:
        sref = str(slip.get("Slip_Ref") or "DEM")
        default_name = f"Bon_Demande_{sref}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("desks.warehouse_slip.save_pdf_title"),
            os.path.join(os.path.expanduser("~"), "Desktop", default_name),
            "PDF Files (*.pdf)",
        )
        if not out_path:
            return

        src_code = str(slip.get("Source_Code") or "ETS_KENIOUA").upper()
        meta = SOURCES.get(src_code) or SOURCES["ETS_KENIOUA"]
        src_addr = _source_address(src_code)
        is_urg = bool(int(slip.get("Is_Urgent") or 0))
        fee_da = int(slip.get("Driver_Fee_DA") or 0)
        accent = "#DC2626" if is_urg else ("#B45309" if src_code == "JIJEL_CASINO" else "#1D4ED8")
        soft_bg = "#FEE2E2" if is_urg else ("#FEF3C7" if src_code == "JIJEL_CASINO" else "#DBEAFE")
        dt_str = str(slip.get("Created_At") or datetime.now().strftime("%Y-%m-%d %H:%M"))[:16]
        drv_name = escape(str(slip.get("Driver_Name") or "—"))
        note = escape(str(slip.get("Notes") or ""))
        urg_badge = (
            f"<span style='background:#DC2626; color:#FFFFFF; padding:3px 9px; font-weight:bold; font-size:9pt;'>"
            f"{escape(tr('desks.warehouse_slip.pdf_urgent_badge', fee=fee_da))}</span>&nbsp;&nbsp;"
            if is_urg
            else ""
        )

        rows_html = []
        for i, it in enumerate(slip.get("items") or [], 1):
            rows_html.append(
                f"<tr>"
                f"<td style='border:1px solid #94A3B8; padding:6px; text-align:center;'>{i}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; font-weight:bold;'>{escape(str(it.get('name') or ''))}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; text-align:center; font-weight:bold; font-size:10.5pt;'>{int(it.get('qty') or 1)}</td>"
                f"<td style='border:1px solid #94A3B8; padding:6px; width:120px;'>&nbsp;</td>"
                f"</tr>"
            )
        note_html = (
            f"<p style='margin:8px 0; font-size:9pt;'><b>{escape(tr('desks.warehouse_slip.pdf_notes'))}</b> {note}</p>"
            if note
            else ""
        )
        dir_val = "rtl" if is_rtl() else "ltr"
        opp_align = "left" if is_rtl() else "right"

        html = f"""
        <html dir='{dir_val}'>
        <body style='font-family: Cairo, Segoe UI, Arial; color:#0F172A;'>
          <div style='border:2px solid {accent}; border-radius:8px; padding:14px 16px;'>
            <table style='width:100%; border-collapse:collapse;'>
              <tr>
                <td style='font-size:13pt; font-weight:bold; color:{accent};'>
                  {escape(tr('desks.warehouse_slip.pdf_title', source=meta['short']))}
                </td>
                <td style='text-align:{opp_align}; font-size:9.5pt;'>
                  {urg_badge}
                  <span style='background:{soft_bg}; color:{accent}; border:1px solid {accent}; padding:3px 9px; font-weight:bold;'>
                    {escape(sref)}
                  </span>
                </td>
              </tr>
            </table>
            <p style='margin:6px 0 10px 0; font-size:9.5pt; color:#334155;'>
              <b>{escape(tr('desks.warehouse_slip.pdf_source'))}</b> {escape(src_addr)} &nbsp;|&nbsp;
              <b>{escape(tr('desks.warehouse_slip.pdf_driver'))}</b> {drv_name} &nbsp;|&nbsp;
              <b>{escape(tr('desks.warehouse_slip.pdf_date'))}</b> {escape(dt_str)}
            </p>
            <table style='width:100%; border-collapse:collapse; font-size:9.5pt;'>
              <tr style='background:{soft_bg};'>
                <th style='border:1px solid #94A3B8; padding:6px; width:36px;'>#</th>
                <th style='border:1px solid #94A3B8; padding:6px;'>{escape(tr('desks.warehouse_slip.pdf_col_item'))}</th>
                <th style='border:1px solid #94A3B8; padding:6px; width:70px;'>{escape(tr('desks.warehouse_slip.pdf_col_qty'))}</th>
                <th style='border:1px solid #94A3B8; padding:6px; width:120px;'>{escape(tr('desks.warehouse_slip.pdf_col_delivered'))}</th>
              </tr>
              {''.join(rows_html)}
            </table>
            {note_html}
            <p style='margin:10px 0 0 0; font-size:8.5pt; color:#64748B;'>
              {escape(tr('desks.warehouse_slip.pdf_footnote'))}
            </p>
            <table style='width:100%; margin-top:24px; font-size:9pt; text-align:center;'>
              <tr>
                <td style='width:33%;'><b>{escape(tr('desks.warehouse_slip.pdf_sig_requester'))}</b><br/><br/>___________________</td>
                <td style='width:33%;'><b>{escape(tr('desks.warehouse_slip.pdf_sig_source', source=meta['short']))}</b><br/><br/>___________________</td>
                <td style='width:34%;'><b>{escape(tr('desks.warehouse_slip.pdf_sig_driver'))}</b><br/><br/>___________________</td>
              </tr>
            </table>
          </div>
        </body>
        </html>
        """
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setPageSize(QPageSize(QPageSize.A4))
        printer.setPageMargins(QMarginsF(12, 12, 12, 12), QPageLayout.Millimeter)
        printer.setOutputFileName(out_path)
        doc = QTextDocument()
        doc.setHtml(html)
        doc.print_(printer)
        QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))
