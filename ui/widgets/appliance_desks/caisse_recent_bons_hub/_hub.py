# -*- coding: utf-8 -*-
"""CaisseRecentBonsHub main widget assembling UI, table, actions, and daily Caisse cycle."""

from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import QDialog, QMessageBox, QPushButton, QWidget

from i18n import get_translator, is_rtl, tr
from ui.async_loader import attach_loading_bar, is_sync_test_mode, run_async, set_loading
from ._constants import BON_TYPE_ORDER, BON_TYPE_THEME, _fmt_money_rtl, _strip_ui_symbols, logger
from ._hub_actions import _HubActionsMixin
from ._hub_table import _HubTableMixin
from ._hub_ui import _HubUiMixin
from ._session_dialogs import _CashSessionsHistoryDialog, _CloseCaisseDialog, _OpenCaisseDialog


class CaisseRecentBonsHub(_HubUiMixin, _HubTableMixin, _HubActionsMixin, QWidget):
    """
    Full-width recent bons hub embedded inside CashierDeskWidget.
    Gives every Bon Type its own dedicated, clear interactive section card +
    comprehensive table with direct 1-click printing on every row.
    """

    bonsCountChanged = Signal(int)

    def __init__(
        self,
        data_manager: Any = None,
        on_view_articles: Optional[Callable[[Dict[str, Any]], None]] = None,
        embed_status_panel: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.data_manager = data_manager
        self._on_view_articles_cb = on_view_articles
        self._embed_status_panel = bool(embed_status_panel)
        self._all_bons: List[Dict[str, Any]] = []
        self._filtered_bons: List[Dict[str, Any]] = []
        self._active_type: str = "ALL"
        self._dir_filter: str = "ALL"  # ALL | SORTIE | ENTREE
        self._status_filter: str = "ALL"
        self._daily_status: Dict[str, Any] = {
            "status": "NOT_OPENED",
            "session_id": None,
            "opening_amount": 0.0,
            "cash_sales_in": 0.0,
            "versements_in": 0.0,
            "total_in": 0.0,
            "decharges_out": 0.0,
            "decharges_total": 0.0,
            "decharges_count": 0,
            "current_balance": 0.0,
            "hand_transfer_amount": 0.0,
            "left_in_caisse": 0.0,
            "suggested_opening_amount": 0.0,
        }
        self._initialized = False
        self._returns_by_oid: Optional[Dict[int, float]] = None
        self._loading_bar = None
        self._status_loading_bar = None

        self.setObjectName("CaisseRecentBonsHub")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            "QWidget#CaisseRecentBonsHub { background-color: #F8FAFC; "
            "font-family: 'Cairo', 'Tajawal', 'Segoe UI Variable', 'Segoe UI', 'Tahoma', sans-serif; }"
            "QWidget#CaisseRecentBonsHub QWidget { "
            "font-family: 'Cairo', 'Tajawal', 'Segoe UI Variable', 'Segoe UI', 'Tahoma', sans-serif; }"
        )

        self._init_ui()
        self._loading_bar = attach_loading_bar(self)
        if hasattr(self, "caisse_status_panel") and self.caisse_status_panel is not None:
            self._status_loading_bar = attach_loading_bar(self.caisse_status_panel)
        self.retranslate_ui()
        self._initialized = True
        get_translator().connect_retranslate(self, self.retranslate_ui)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    @staticmethod
    def _fetch_return_totals_by_oid(data_manager: Any, bons: List[Dict[str, Any]]) -> Dict[int, float]:
        """Single batched lookup for Return_Bonds per Order_ID (runs off the UI thread)."""
        returns_by_oid: Dict[int, float] = {}
        try:
            oids = [
                int(b.get("Order_ID") or 0)
                for b in bons
                if b.get("Order_ID") and not b.get("is_entry_trace")
            ]
            db = getattr(data_manager, "db", None) if data_manager is not None else None
            if oids and db is not None:
                with db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        ph = ",".join(["%s"] * len(oids))
                        cur.execute(
                            f"""
                            SELECT si.Order_ID, COALESCE(SUM(rb.Total_Return_Value), 0) AS ret_tot
                            FROM Return_Bonds rb
                            INNER JOIN Sales_Invoices si ON si.Invoice_ID = rb.Original_Invoice_ID
                            WHERE si.Order_ID IN ({ph})
                            GROUP BY si.Order_ID
                            """,
                            tuple(oids),
                        )
                        for rr in (cur.fetchall() or []):
                            if isinstance(rr, dict) and rr.get("Order_ID") is not None:
                                returns_by_oid[int(rr["Order_ID"])] = float(rr.get("ret_tot") or 0.0)
                    finally:
                        cur.close()
        except Exception:
            returns_by_oid = {}
        return returns_by_oid

    def refresh_bons(self, fallback_orders: Optional[List[Dict[str, Any]]] = None) -> None:
        dm = self.data_manager
        fallback_copy = [dict(o) for o in fallback_orders] if fallback_orders else []

        def _fetch() -> tuple:
            bons: List[Dict[str, Any]] = []
            if dm and hasattr(dm, "bonds") and hasattr(dm.bonds, "get_caisse_recent_bons"):
                try:
                    res = dm.bonds.get_caisse_recent_bons(limit=200)
                    if isinstance(res, list):
                        bons = res
                except Exception as err:
                    logger.error(f"Error refreshing recent Caisse bons: {err}")
            if not bons and fallback_copy:
                bons = list(fallback_copy)

            # Include all 4 Bon types (PC / PL / V / CR) + read-only Bon d'Entrée traces (BE)
            bons = [
                b for b in bons
                if str(b.get("Bond_Type") or "BON_C").upper() in BON_TYPE_ORDER
            ]
            try:
                from database.reception_trace import fetch_recent_reception_traces
                entry_traces = fetch_recent_reception_traces(data_manager=dm, limit=30)
                bons = list(entry_traces) + list(bons)
                bons.sort(key=lambda x: str(x.get("Order_Date") or ""), reverse=True)
            except Exception as err:
                logger.debug(f"Reception traces skipped in Caisse recent bons: {err}")

            returns_by_oid = self._fetch_return_totals_by_oid(dm, bons)
            return bons, returns_by_oid

        def _on_success(payload: tuple) -> None:
            bons, returns_by_oid = payload
            self._all_bons = bons
            self._returns_by_oid = returns_by_oid
            self.bonsCountChanged.emit(len(bons))
            # Avoid 10 wasted queries when Caisse Status panel lives in hidden Mode 2!
            status_visible = bool(
                self._embed_status_panel
                or (hasattr(self, "caisse_status_panel") and self.caisse_status_panel.isVisible())
                or is_sync_test_mode()
            )
            if status_visible:
                self.refresh_caisse_status()
            self._update_type_cards()
            self._apply_filters()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_loading_bar", None), active)

        run_async(
            self,
            "recent_bons_hub",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def refresh_caisse_status(self, on_done: Optional[Callable[[], None]] = None) -> None:
        """Loads live daily Caisse status asynchronously (ouverture, entrées, décharges, solde, transfert, laissé)."""
        dm = self.data_manager

        def _fetch() -> Dict[str, Any]:
            status: Dict[str, Any] = {
                "status": "NOT_OPENED",
                "session_id": None,
                "opening_amount": 0.0,
                "cash_sales_in": 0.0,
                "versements_in": 0.0,
                "total_in": 0.0,
                "decharges_out": 0.0,
                "decharges_total": 0.0,
                "decharges_count": 0,
                "current_balance": 0.0,
                "hand_transfer_amount": 0.0,
                "left_in_caisse": 0.0,
                "suggested_opening_amount": 0.0,
            }
            loaded_from_sessions = False
            if (
                dm is not None
                and hasattr(dm, "cash_sessions")
                and hasattr(dm.cash_sessions, "get_daily_caisse_status")
            ):
                try:
                    res = dm.cash_sessions.get_daily_caisse_status()
                    if isinstance(res, dict) and "status" in res:
                        status.update(res)
                        loaded_from_sessions = True
                except Exception as err:
                    logger.error(f"Error loading daily caisse status: {err}")

            if (
                not loaded_from_sessions
                and dm is not None
                and hasattr(dm, "decharges")
                and hasattr(dm.decharges, "get_decharges")
            ):
                try:
                    d_list = dm.decharges.get_decharges()
                    if isinstance(d_list, list):
                        active_d = [d for d in d_list if str(d.get("Status") or "ACTIVE").upper() == "ACTIVE"]
                        d_sum = round(sum(float(d.get("Amount") or 0.0) for d in active_d), 2)
                        status["decharges_total"] = d_sum
                        status["decharges_out"] = d_sum
                        status["decharges_count"] = len(active_d)
                except Exception as err:
                    logger.debug(f"Fallback decharges fetch skipped: {err}")
            return status

        def _on_success(status: Dict[str, Any]) -> None:
            self._daily_status = status
            self._render_caisse_indicators()
            if callable(on_done):
                on_done()

        def _on_loading(active: bool) -> None:
            set_loading(getattr(self, "_status_loading_bar", None), active)

        run_async(
            self,
            "caisse_daily_status",
            _fetch,
            _on_success,
            on_loading=_on_loading,
        )

    def _render_caisse_indicators(self) -> None:
        st = self._daily_status
        state = str(st.get("status") or "NOT_OPENED").upper()
        opening = float(st.get("opening_amount") or 0.0)
        total_in = float(st.get("total_in") or 0.0)
        dch_total = float(st.get("decharges_total") or 0.0)
        dch_count = int(st.get("decharges_count") or 0)
        current_bal = float(st.get("current_balance") or 0.0)
        hand_trf = float(st.get("hand_transfer_amount") or 0.0)
        left_caisse = float(st.get("left_in_caisse") or 0.0)

        # Décharges card
        self.decharges_card.lbl_title.setText(tr("desks.caisse.recent_bons.card_decharges_title"))
        self.decharges_card.lbl_badge.setText(
            tr("desks.caisse.recent_bons.card_decharges_count", count=dch_count)
        )
        self.decharges_card.lbl_total.setText(_fmt_money_rtl(dch_total, "DA"))
        self.decharges_card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_decharges_sub"))

        # La Caisse card + Daily Cycle Strip
        self.la_caisse_card.lbl_title.setText(tr("desks.caisse.recent_bons.card_la_caisse_title"))
        if state == "OPEN":
            st_text = tr("desks.caisse.recent_bons.card_la_caisse_status_open")
            pill_bg, pill_fg, pill_bc = "#DCFCE7", "#15803D", "#BBF7D0"
            self.la_caisse_card.lbl_total.setText(_fmt_money_rtl(current_bal, "DA"))
            self.la_caisse_card.lbl_sub.setText(
                tr(
                    "desks.caisse.recent_bons.card_la_caisse_sub_open",
                    opening=_fmt_money_rtl(opening, "DA"),
                    inflow=_fmt_money_rtl(total_in, "DA"),
                )
            )
            self.btn_caisse_cycle_action.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_close"))
            self.btn_caisse_cycle_action.setStyleSheet("""
                QPushButton#BtnDailyCaisseCycle {
                    background-color: #B45309;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnDailyCaisseCycle:hover { background-color: #92400E; }
                QPushButton#BtnDailyCaisseCycle:pressed { background-color: #78350F; }
            """)
        elif state == "CLOSED":
            st_text = tr("desks.caisse.recent_bons.card_la_caisse_status_closed")
            pill_bg, pill_fg, pill_bc = "#E2E8F0", "#334155", "#CBD5E1"
            self.la_caisse_card.lbl_total.setText(_fmt_money_rtl(left_caisse, "DA"))
            self.la_caisse_card.lbl_sub.setText(
                tr(
                    "desks.caisse.recent_bons.card_la_caisse_sub_closed",
                    withdrawn=_fmt_money_rtl(hand_trf, "DA"),
                    left=_fmt_money_rtl(left_caisse, "DA"),
                )
            )
            self.btn_caisse_cycle_action.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_open"))
            self.btn_caisse_cycle_action.setStyleSheet("""
                QPushButton#BtnDailyCaisseCycle {
                    background-color: #0F766E;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnDailyCaisseCycle:hover { background-color: #0D5F59; }
                QPushButton#BtnDailyCaisseCycle:pressed { background-color: #0A4A45; }
            """)
        else:
            st_text = tr("desks.caisse.recent_bons.card_la_caisse_status_not_opened")
            pill_bg, pill_fg, pill_bc = "#FEF3C7", "#B45309", "#FDE68A"
            self.la_caisse_card.lbl_total.setText(_fmt_money_rtl(current_bal, "DA"))
            self.la_caisse_card.lbl_sub.setText(tr("desks.caisse.recent_bons.card_la_caisse_sub_not_opened"))
            self.btn_caisse_cycle_action.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_open"))
            self.btn_caisse_cycle_action.setStyleSheet("""
                QPushButton#BtnDailyCaisseCycle {
                    background-color: #0F766E;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 16px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnDailyCaisseCycle:hover { background-color: #0D5F59; }
                QPushButton#BtnDailyCaisseCycle:pressed { background-color: #0A4A45; }
            """)

        self.la_caisse_card.lbl_badge.setText(st_text)
        self.la_caisse_card.set_badge_style(pill_bg, pill_fg, pill_bc)

        self.lbl_daily_status_pill.setText(st_text)
        self.lbl_daily_status_pill.setStyleSheet(f"""
            QLabel#DailyCaisseStatusPill {{
                background-color: {pill_bg};
                color: {pill_fg};
                border: 1px solid {pill_bc};
                border-radius: 11px;
                padding: 4px 12px;
                font-size: 11.5px;
                font-weight: 800;
            }}
        """)

        self.lbl_cap_opening.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_opening"))
        self.lbl_cap_available.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_available"))
        self.lbl_cap_hand_transfer.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_hand_transfer"))
        self.lbl_cap_left_in_caisse.setText(tr("desks.caisse.recent_bons.daily_caisse.lbl_left_in_caisse"))

        self.lbl_val_opening.setText(_fmt_money_rtl(opening, "DA"))
        self.lbl_val_available.setText(_fmt_money_rtl(current_bal, "DA"))
        self.lbl_val_hand_transfer.setText(_fmt_money_rtl(hand_trf, "DA"))
        self.lbl_val_left_in_caisse.setText(_fmt_money_rtl(left_caisse, "DA"))

        self.btn_caisse_history.setText(tr("desks.caisse.recent_bons.daily_caisse.btn_history"))
        self.btn_caisse_history.setToolTip(tr("desks.caisse.recent_bons.daily_caisse.btn_history_tip"))

    def _open_caisse_history_dialog(self) -> None:
        dlg = _CashSessionsHistoryDialog(data_manager=self.data_manager, parent=self)
        dlg.exec()

    def _on_caisse_cycle_action_clicked(self) -> None:
        if str(self._daily_status.get("status") or "").upper() == "OPEN":
            self._open_close_caisse_dialog()
        else:
            self._open_morning_caisse_dialog()

    def _open_morning_caisse_dialog(self) -> None:
        suggested = float(self._daily_status.get("suggested_opening_amount") or 0.0)
        dlg = _OpenCaisseDialog(suggested_amount=suggested, parent=self)
        if dlg.exec() != QDialog.Accepted:
            return
        vals = dlg.get_values()
        if (
            self.data_manager is not None
            and hasattr(self.data_manager, "cash_sessions")
            and hasattr(self.data_manager.cash_sessions, "open_daily_caisse")
        ):
            ok, res = self.data_manager.cash_sessions.open_daily_caisse(
                opening_amount=vals["opening_amount"],
                notes=vals["notes"],
            )
            if not ok:
                err_msg = res.get("message", "") if isinstance(res, dict) else str(res)
                QMessageBox.warning(
                    self,
                    tr("desks.caisse.recent_bons.daily_caisse.open_dialog_title"),
                    tr("desks.caisse.recent_bons.daily_caisse.err_open_failed", error=err_msg),
                )
                return
        self.refresh_caisse_status()

    def _open_close_caisse_dialog(self) -> None:
        def _after_refresh() -> None:
            session_id = self._daily_status.get("session_id")
            if not session_id:
                return
            dlg = _CloseCaisseDialog(status=self._daily_status, parent=self)
            if dlg.exec() != QDialog.Accepted:
                return
            vals = dlg.get_values()
            if (
                self.data_manager is not None
                and hasattr(self.data_manager, "cash_sessions")
                and hasattr(self.data_manager.cash_sessions, "close_daily_caisse")
            ):
                ok, res = self.data_manager.cash_sessions.close_daily_caisse(
                    cash_session_id=int(session_id),
                    hand_transfer_amount=vals["hand_transfer_amount"],
                    left_in_caisse=vals["left_in_caisse"],
                    notes=vals["notes"],
                )
                if not ok:
                    err_msg = res.get("message", "") if isinstance(res, dict) else str(res)
                    QMessageBox.warning(
                        self,
                        tr("desks.caisse.recent_bons.daily_caisse.close_dialog_title"),
                        tr("desks.caisse.recent_bons.daily_caisse.err_close_failed", error=err_msg),
                    )
                    return
            self.refresh_caisse_status()

        self.refresh_caisse_status(on_done=_after_refresh)

    def select_bon_type(self, bond_type: str) -> None:
        norm = str(bond_type or "ALL").upper()
        self._active_type = norm if norm in BON_TYPE_ORDER else "ALL"
        for btype, card in self.type_cards.items():
            card.set_active(btype == self._active_type)
        if hasattr(self, "_type_filter_btns"):
            for btype, btn in self._type_filter_btns.items():
                btn.blockSignals(True)
                btn.setChecked(btype == self._active_type)
                btn.blockSignals(False)
        self.btn_show_all_types.setChecked(self._active_type == "ALL")
        self._apply_filters()

    def _on_dir_filter_clicked(self, mode: str) -> None:
        self._dir_filter = "ALL" if self._dir_filter == mode else mode
        if hasattr(self, "btn_dir_sortie"):
            self.btn_dir_sortie.setChecked(self._dir_filter == "SORTIE")
        if hasattr(self, "btn_dir_entree"):
            self.btn_dir_entree.setChecked(self._dir_filter == "ENTREE")
        if self._dir_filter == "ENTREE":
            self._active_type = "ALL"
            for k, btn in getattr(self, "_type_filter_btns", {}).items():
                btn.blockSignals(True)
                btn.setChecked(k == "ALL")
                btn.blockSignals(False)
        self._apply_filters()


    def _on_status_pill_clicked(self, btn: QPushButton) -> None:
        self._status_filter = str(btn.property("status_key") or "ALL")
        self._apply_filters()

    def _on_date_filter_toggled(self, _checked: bool) -> None:
        self._apply_filters()

    def _on_date_range_changed(self, _qdate: QDate) -> None:
        if hasattr(self, "chk_date_filter") and not self.chk_date_filter.isChecked():
            self.chk_date_filter.blockSignals(True)
            self.chk_date_filter.setChecked(True)
            self.chk_date_filter.blockSignals(False)
        self._apply_filters()

    def _reset_filters(self) -> None:
        self.txt_search.clear()
        self._status_filter = "ALL"
        self._status_btns["ALL"].setChecked(True)
        if hasattr(self, "chk_date_filter"):
            self.chk_date_filter.blockSignals(True)
            self.chk_date_filter.setChecked(False)
            self.chk_date_filter.blockSignals(False)
        if hasattr(self, "date_from") and hasattr(self, "date_to"):
            today = QDate.currentDate()
            self.date_from.blockSignals(True)
            self.date_to.blockSignals(True)
            self.date_from.setDate(today)
            self.date_to.setDate(today)
            self.date_from.blockSignals(False)
            self.date_to.blockSignals(False)
        self.select_bon_type("ALL")

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        if hasattr(self, "caisse_status_panel") and self.caisse_status_panel is not None:
            self.caisse_status_panel.setLayoutDirection(
                Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
            )
        for card in self.type_cards.values():
            card.apply_alignment(rtl)
        self.decharges_card.apply_alignment(rtl)
        self.la_caisse_card.apply_alignment(rtl)
        align = (Qt.AlignRight if rtl else Qt.AlignLeft) | Qt.AlignAbsolute | Qt.AlignVCenter
        for lbl in (
            self.lbl_cap_opening,
            self.lbl_val_opening,
            self.lbl_cap_available,
            self.lbl_val_available,
            self.lbl_cap_hand_transfer,
            self.lbl_val_hand_transfer,
            self.lbl_cap_left_in_caisse,
            self.lbl_val_left_in_caisse,
        ):
            lbl.setAlignment(align)

        self.txt_search.setPlaceholderText(tr("desks.caisse.recent_bons.search_placeholder"))
        self.chk_date_filter.setText(tr("desks.caisse.recent_bons.filter_date_chk"))
        self.lbl_date_from.setText(tr("desks.caisse.recent_bons.filter_date_from"))
        self.lbl_date_to.setText(tr("desks.caisse.recent_bons.filter_date_to"))
        self.btn_print_selected.setText(tr("desks.caisse.recent_bons.btn_print_selected"))
        self.btn_save_pdf.setText(tr("desks.caisse.recent_bons.btn_save_pdf"))
        self.btn_view_items.setText(tr("desks.caisse.recent_bons.btn_view_items"))
        if hasattr(self, "btn_driver_cash"):
            self.btn_driver_cash.setText(_strip_ui_symbols(tr("desks.caisse.recent_bons.btn_driver_cash")))
            self.btn_driver_cash.setToolTip(tr("desks.caisse.recent_bons.btn_driver_cash_tip"))
        self.btn_empty_reset.setText(tr("desks.caisse.recent_bons.btn_reset_filters"))

        if hasattr(self, "lbl_type_filter"):
            self.lbl_type_filter.setText(tr("desks.caisse.unified.lbl_bon_type"))
        if hasattr(self, "_type_filter_btns"):
            for btype in BON_TYPE_ORDER:
                self._type_filter_btns[btype].setToolTip(tr(BON_TYPE_THEME[btype]["title_key"]))

        self.table.setHorizontalHeaderLabels([
            tr("desks.caisse.recent_bons.headers.bon_no"),
            tr("desks.caisse.recent_bons.headers.type"),
            tr("desks.caisse.recent_bons.headers.date"),
            tr("desks.caisse.unified.col_pay_status"),
            tr("desks.caisse.recent_bons.headers.client"),
            tr("desks.caisse.recent_bons.headers.total"),
            tr("desks.caisse.recent_bons.headers.paid"),
            tr("desks.caisse.recent_bons.headers.remaining"),
            tr("desks.caisse.unified.col_stock_status"),
            tr("desks.caisse.recent_bons.headers.actions"),
        ])
        hdr_bal = self.table.horizontalHeaderItem(7)
        if hdr_bal is not None:
            hdr_bal.setToolTip(tr("desks.caisse.unified.col_balance"))

        self._render_caisse_indicators()
        self._update_type_cards()
        self._apply_filters()
