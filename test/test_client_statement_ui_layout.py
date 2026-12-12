# -*- coding: utf-8 -*-
"""Regression tests for ClientStatementDialog UI geometry, badge/button non-clipping,
RTL/LTR header alignment, and toolbar icon contrast under global styles.qss."""

from pathlib import Path
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from i18n import get_translator
from ui.widgets.clients.client_statement_dialog import ClientStatementDialog


class _DummyClientsManager:
    def get_client_ledger(self, cid, start_date=None, end_date=None):
        return {
            "client": {
                "Client_Name": "AZEA",
                "Phone": "AZEAZE",
                "City": "EAZE",
                "Price_Tier": "Prix_1",
                "Credit_Limit": 10000.0,
            },
            "initial_balance": 0.0,
            "final_balance": -73934.0,
            "transactions": [
                {
                    "date": "2026-12-07",
                    "type": "Paiement Complet (PC)",
                    "reference": "FAC-C-2600010",
                    "debit": 46683.0,
                    "credit": 0.0,
                    "balance": 46683.0,
                    "notes": "Statut: Paid",
                },
                {
                    "date": "2026-12-07",
                    "type": "Règlement Caisse (Bureau)",
                    "reference": "FAC-C-2600010",
                    "debit": 0.0,
                    "credit": 46683.0,
                    "balance": 0.0,
                    "notes": "Encaissement sur Paiement Complet (PC)",
                },
                {
                    "date": "2026-12-07",
                    "type": "Paiement Caisse (TPE_2)",
                    "reference": "LEGACY_BACKFILL",
                    "debit": 0.0,
                    "credit": 46683.0,
                    "balance": -46683.0,
                    "notes": "Paiement direct à la vente",
                },
            ],
        }


class _DummyDataManager:
    def __init__(self):
        self.clients = _DummyClientsManager()


@pytest.fixture(scope="module")
def styled_qapp():
    app = QApplication.instance() or QApplication([])
    root = Path(__file__).resolve().parents[1]
    cairo = root / "assets" / "fonts" / "Cairo.ttf"
    if cairo.exists():
        QFontDatabase.addApplicationFont(str(cairo))
    qss = root / "ui" / "styles.qss"
    if qss.exists():
        app.setStyleSheet(qss.read_text(encoding="utf-8"))
    return app


@pytest.mark.parametrize("lang", ["ar", "fr"])
def test_statement_table_cells_and_header_not_clipped(styled_qapp, lang):
    tr_inst = get_translator()
    prev_lang = tr_inst.current_language
    try:
        tr_inst.set_language(lang)
        dlg = ClientStatementDialog(_DummyDataManager(), client_id=1, embedded=True)
        dlg.resize(1380, 620)
        dlg.show()
        styled_qapp.processEvents()

        # 1. Details buttons must fit completely inside their cell container (no bottom clipping)
        for row in range(dlg.table.rowCount()):
            act_container = dlg.table.cellWidget(row, 7)
            assert act_container is not None
            btn = act_container.findChild(QPushButton, "BtnStatementDetails")
            assert btn is not None
            assert act_container.rect().contains(btn.geometry()), (
                f"Row {row} Details button {btn.geometry()} clipped by container {act_container.rect()}"
            )

        # 2. Type badges (especially 'Règlement Caisse (Bureau)') must not be truncated
        for row in range(dlg.table.rowCount()):
            badge_container = dlg.table.cellWidget(row, 1)
            assert badge_container is not None
            lbl = badge_container.findChild(QLabel, "StatementTypeBadge")
            assert lbl is not None
            assert badge_container.rect().contains(lbl.geometry()), (
                f"Row {row} badge {lbl.geometry()} clipped by container {badge_container.rect()}"
            )
            assert lbl.width() >= lbl.sizeHint().width(), (
                f"Row {row} badge width {lbl.width()} < sizeHint {lbl.sizeHint().width()}"
            )

        # 3. Header title and metadata sit on opposite sides (title at RTL right / LTR left)
        title_g = dlg.lbl_client_title.geometry()
        meta_g = dlg.lbl_client_meta.geometry()
        if lang == "ar":
            assert title_g.left() > meta_g.right()
        else:
            assert meta_g.left() > title_g.right()

        # 4. Toolbar icons must be non-null (pdf_white, refresh, print)
        assert not dlg.btn_export_pdf.icon().isNull()
        assert not dlg.btn_refresh.icon().isNull()
        assert not dlg.btn_print.icon().isNull()

        # 5. Date pickers have enough width so date digits aren't clipped
        assert dlg.date_start.width() >= 132
        assert dlg.date_end.width() >= 132

        # 6. All 4 KPI cards have balanced equal widths
        widths = [c.width() for c in (dlg.card_initial, dlg.card_debit, dlg.card_credit, dlg.card_final)]
        assert max(widths) - min(widths) <= 2

        dlg.close()
    finally:
        tr_inst.set_language(prev_lang)
