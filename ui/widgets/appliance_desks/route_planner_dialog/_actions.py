# -*- coding: utf-8 -*-

"""Route action handlers mixin for RoutePlannerDialog."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QComboBox, QFileDialog, QMessageBox
from i18n import is_rtl, tr
from ui.formatting import format_money

class _RoutePlannerActionsMixin:
    """Driver portal publishing, WhatsApp sharing, PDF export, and driver assignment."""

    def _publish_route_to_driver_portal(self, route_idx: int, route: Dict[str, Any]) -> None:
        """Publish a route to the Driver Portal board (general info only until claimed)."""
        from PySide6.QtWidgets import QApplication
        from api.driver_portal import get_lan_ip, publish_route_to_board

        db_obj = getattr(self.data_manager, "db", None)
        if not db_obj:
            QMessageBox.warning(
                self,
                tr("desks.route_planner.actions.warn_title"),
                tr("desks.route_planner.actions.db_unavailable"),
            )
            return

        period_lbl = (
            self.cmb_period.currentText()
            if hasattr(self, "cmb_period")
            else tr("desks.route_planner.period_all")
        )
        used_pts = float(route.get("used_pts") or 1.0)
        load_type = (
            tr("desks.route_planner.actions.load_light")
            if used_pts <= 3.0
            else (
                tr("desks.route_planner.actions.load_medium")
                if used_pts <= 6.0
                else tr("desks.route_planner.actions.load_heavy")
            )
        )

        private_stops = []
        for o in route.get("orders") or []:
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot - paid)
                pay_s = (
                    tr("desks.route_planner.actions.pay_pl_due", amount=format_money(rem))
                    if rem > 0.01
                    else tr("desks.route_planner.actions.pay_pl_paid")
                )
            else:
                pay_s = tr("desks.route_planner.actions.pay_pc_paid")
            # PRIVACY: NEVER include CLIENT/MAGASIN payer or store transport fee!
            private_stops.append({
                "order_number": str(o.get("Order_Number") or ""),
                "zone": str(o.get("_zone_label") or ""),
                "address": str(o.get("Delivery_Address") or "—"),
                "client_name": str(o.get("Client_Name") or ""),
                "client_phone": str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip(),
                "pay_label": pay_s,
            })

        try:
            res = publish_route_to_board(
                db_obj,
                corridor_label=str(route.get("corridor_label") or ""),
                period_label=period_lbl,
                stops_count=int(route.get("unique_stops") or len(private_stops) or 1),
                load_type=load_type,
                driver_fee_da=int(route.get("default_driver_cost") or 0),
                cod_total_da=float(route.get("cod_total") or 0.0),
                private_stops=private_stops,
            )
            url = f"http://{get_lan_ip()}:8787/driver"
            QApplication.clipboard().setText(url)
            drv_fee_int = int(route.get("default_driver_cost") or 0)
            drv_fee_disp = f"{drv_fee_int:,}".replace(",", " ")
            QMessageBox.information(
                self,
                tr("desks.route_planner.actions.publish_ok_title"),
                tr(
                    "desks.route_planner.actions.publish_ok_msg",
                    code=res["route_code"],
                    fee=drv_fee_disp,
                    url=url,
                ),
            )
        except Exception as exc:
            QMessageBox.warning(
                self,
                tr("desks.route_planner.actions.publish_err_title"),
                str(exc),
            )

    def _send_route_whatsapp(self, route_idx: int, route: Dict[str, Any], cmb_tr: QComboBox) -> None:
        """Copy formatted route sheet to clipboard and open WhatsApp Web/App for the selected driver."""
        from urllib.parse import quote
        from PySide6.QtWidgets import QApplication

        period_lbl = (
            self.cmb_period.currentText()
            if hasattr(self, "cmb_period")
            else tr("desks.route_planner.period_all")
        )
        lines = [
            tr(
                "desks.route_planner.actions.wa_route_hdr",
                idx=route_idx,
                corridor=route["corridor_label"],
                period=period_lbl,
            ),
            tr("desks.route_planner.actions.wa_route_start"),
            tr(
                "desks.route_planner.actions.wa_route_stats",
                stops=route["unique_stops"],
                duration=route["est_duration_min"],
                used=route["used_pts"],
                cap=route["capacity_pts"],
            ),
        ]
        if float(route.get("cod_total") or 0.0) > 0.01:
            lines.append(
                tr("desks.route_planner.actions.wa_route_cod", amount=format_money(route["cod_total"]))
            )
        lines.append("──────────────")

        for o in route.get("orders") or []:
            ord_no = str(o.get("Order_Number") or "")
            cli = str(o.get("Client_Name") or "")
            tel = str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip()
            addr = str(o.get("Delivery_Address") or "—").strip()
            zone = str(o.get("_zone_label") or "").strip()
            urg = (
                tr("desks.route_planner.actions.wa_urgent_tag")
                if "[URGENT]" in str(o.get("Delivery_Notes") or "")
                else ""
            )
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot - paid)
                pay_s = (
                    tr("desks.route_planner.cards.pay_pl_due", amount=format_money(rem))
                    if rem > 0.01
                    else tr("desks.route_planner.cards.pay_pl_paid")
                )
            else:
                pay_s = tr("desks.route_planner.cards.pay_pc_paid")
            pickup_srcs = [str(s).upper() for s in (o.get("_pickup_sources") or [])]
            pickup_lbls = []
            if "ETS_KENIOUA" in pickup_srcs:
                pickup_lbls.append(tr("desks.route_planner.actions.wa_pickup_kenioua"))
            if "JIJEL_CASINO" in pickup_srcs:
                pickup_lbls.append(tr("desks.route_planner.actions.wa_pickup_jijel"))
            pickup_line = (
                tr("desks.route_planner.actions.wa_pickup_line", sources=" + ".join(pickup_lbls))
                if pickup_lbls
                else ""
            )
            lines.append(
                tr(
                    "desks.route_planner.actions.wa_stop_hdr",
                    seq=o["_stop_seq"],
                    ord_no=ord_no,
                    urg=urg,
                    load=o["_load_seq"],
                )
            )
            if pickup_line:
                lines.append(pickup_line)
            lines.append(f"   📍 {zone + ' — ' if zone else ''}{addr}")
            lines.append(f"   👤 {cli}" + (f" • ☎ {tel}" if tel else ""))
            lines.append(f"   💳 {pay_s}")

        attached_be = route.get("_attached_be_slips") or []
        if attached_be:
            lines.append("──────────────")
            lines.append(tr("desks.route_planner.actions.wa_be_return_hdr"))
            for sl in attached_be:
                urg = (
                    tr("desks.route_planner.actions.wa_be_urgent_tag", fee=int(sl.get("Driver_Fee_DA") or 0))
                    if int(sl.get("Is_Urgent") or 0)
                    else ""
                )
                its = " ، ".join(f"{it.get('name')} ×{it.get('qty')}" for it in (sl.get("items") or []))
                lines.append(f"• {sl.get('Slip_Ref')} — {sl.get('Source_Short')}{urg}: {its}")

        msg = "\n".join(lines)
        QApplication.clipboard().setText(msg)

        drv = cmb_tr.currentData()
        if (route.get("_attached_be_slips") or []) and isinstance(drv, dict):
            if not int(drv.get("Is_Warehouse_Approved") or 0):
                QMessageBox.warning(
                    self,
                    tr("desks.route_planner.actions.unapproved_title"),
                    tr("desks.route_planner.actions.unapproved_wa_msg", driver=drv.get("Full_Name")),
                )
                return
        raw_phone = str((drv or {}).get("Phone") or "") if isinstance(drv, dict) else ""
        digits = "".join(ch for ch in raw_phone if ch.isdigit())
        if digits.startswith("0") and len(digits) == 10:
            digits = "213" + digits[1:]
        elif digits.startswith("213"):
            pass
        else:
            digits = ""

        wa_url = f"https://wa.me/{digits}?text={quote(msg)}" if digits else f"https://wa.me/?text={quote(msg)}"
        QDesktopServices.openUrl(QUrl(wa_url))
        recipient = (
            tr("desks.route_planner.actions.wa_recipient_known", name=drv.get("Full_Name"), phone=raw_phone)
            if digits
            else tr("desks.route_planner.actions.wa_recipient_pick")
        )
        QMessageBox.information(
            self,
            tr("desks.route_planner.actions.wa_ready_title"),
            tr("desks.route_planner.actions.wa_ready_msg", recipient=recipient),
        )

    def _export_route_pdf(self, route_idx: int, route: Dict[str, Any], combo: QComboBox) -> None:
        sel = combo.currentData()
        drv_name = (
            str(sel.get("Full_Name") or "").strip()
            if isinstance(sel, dict)
            else tr("desks.route_planner.actions.unassigned_driver")
        )
        drv_phone = str(sel.get("Phone") or "").strip() if isinstance(sel, dict) else ""
        default_name = f"Feuille_Route_G{route_idx}_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("desks.route_planner.actions.pdf_save_title"),
            os.path.join(os.path.expanduser("~"), "Desktop", default_name),
            tr("desks.route_planner.actions.pdf_filter"),
        )
        if not out_path:
            return

        import html as _html
        rows_html = []
        for o in route["orders"]:
            ord_no = _html.escape(str(o.get("Order_Number") or ""))
            cli = _html.escape(str(o.get("Client_Name") or ""))
            tel = _html.escape(str(o.get("Delivery_Phone") or o.get("Client_Phone") or "—"))
            addr = _html.escape(str(o.get("Delivery_Address") or "—"))
            zone = _html.escape(str(o.get("_zone_label") or ""))
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot_ttc = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot_ttc - paid)
                pay_txt = (
                    tr("desks.route_planner.actions.pdf_pay_pl_due", amount=format_money(rem))
                    if rem > 0.01
                    else tr("desks.route_planner.cards.pay_pl_paid")
                )
            else:
                pay_txt = tr("desks.route_planner.cards.pay_pc_paid")
            p_parts = []
            for ln in (o.get("lines") or []):
                rem_q = max(0, int(ln.get("Quantity_Ordered") or 0) - int(ln.get("Quantity_Dispatched") or 0))
                if rem_q > 0:
                    p_parts.append(f"{_html.escape(str(ln.get('Product_Name') or ''))} ×{rem_q}")
            pickup_srcs = [str(s).upper() for s in (o.get("_pickup_sources") or [])]
            if "ETS_KENIOUA" in pickup_srcs:
                p_parts.append(tr("desks.route_planner.actions.pdf_pickup_kenioua"))
            if "JIJEL_CASINO" in pickup_srcs:
                p_parts.append(tr("desks.route_planner.actions.pdf_pickup_jijel"))
            prods_txt = "<br/>".join(p_parts) if p_parts else "—"
            rows_html.append(
                f"<tr>"
                f"<td align='center'>☐</td>"
                f"<td align='center'><b>{tr('desks.route_planner.actions.pdf_stop_cell', seq=o['_stop_seq'])}</b></td>"
                f"<td align='center'><b>#{o['_load_seq']}</b></td>"
                f"<td align='center'><b>{ord_no}</b></td>"
                f"<td>{zone}</td>"
                f"<td>{cli}<br/>{tel}</td>"
                f"<td>{addr}</td>"
                f"<td>{prods_txt}</td>"
                f"<td align='center'>{pay_txt}</td>"
                f"</tr>"
            )

        for sl in (route.get("_attached_be_slips") or []):
            sref = _html.escape(str(sl.get("Slip_Ref") or ""))
            src = _html.escape(str(sl.get("Source_Short") or ""))
            drv_n = _html.escape(str(sl.get("Driver_Name") or "—"))
            is_u = bool(int(sl.get("Is_Urgent") or 0))
            fee = int(sl.get("Driver_Fee_DA") or 0)
            its = "<br/>".join(
                f"{_html.escape(str(it.get('name') or ''))} ×{int(it.get('qty') or 1)}"
                for it in (sl.get("items") or [])
            )
            bg = "#FECACA" if is_u else "#BBF7D0"
            pay_s = (
                tr("desks.route_planner.actions.pdf_be_urgent", fee=fee)
                if is_u
                else tr("desks.route_planner.actions.pdf_be_entry")
            )
            rows_html.append(
                f"<tr style='background:{bg};'>"
                f"<td align='center'>☐</td>"
                f"<td align='center'><b>📥 BE</b></td>"
                f"<td align='center'>—</td>"
                f"<td align='center'><b>{sref}</b></td>"
                f"<td>{src}</td>"
                f"<td>🛡️ {drv_n}</td>"
                f"<td>{_html.escape(str(sl.get('Source_Address') or '—'))}</td>"
                f"<td>{its}</td>"
                f"<td align='center'><b>{pay_s}</b></td>"
                f"</tr>"
            )

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        doc_dir = "rtl" if is_rtl() else "ltr"
        drv_disp = f"{drv_name} ({drv_phone})" if drv_phone else drv_name
        html = f"""
        <html dir='{doc_dir}'>
        <body style='font-family: Cairo, Segoe UI, Arial; font-size: 9.5pt; color: #0F172A;'>
          <h2 style='margin:0; color:#0F766E;'>{tr('desks.route_planner.actions.pdf_title', idx=route_idx)}</h2>
          <p style='margin:4px 0;'>
            {tr('desks.route_planner.actions.pdf_meta1', corridor=route['corridor_label'], now=now_str)}
          </p>
          <p style='margin:4px 0;'>
            {tr('desks.route_planner.actions.pdf_meta2', driver=drv_disp, used=route['used_pts'], cap=route['capacity_pts'], pct=route['fill_pct'], duration=route['est_duration_min'], cod=format_money(route['cod_total']))}
          </p>
          <table width='100%' border='1' cellspacing='0' cellpadding='5' style='border-collapse:collapse; margin-top:10px;'>
            <tr style='background:#E6F4F1;'>
              <th>{tr('desks.route_planner.actions.pdf_th_done')}</th><th>{tr('desks.route_planner.cards.hdr_stop')}</th><th>{tr('desks.route_planner.cards.hdr_load')}</th><th>{tr('desks.route_planner.cards.hdr_bon')}</th>
              <th>{tr('desks.route_planner.cards.hdr_zone')}</th><th>{tr('desks.route_planner.cards.hdr_client')}</th><th>{tr('desks.route_planner.cards.hdr_address')}</th><th>{tr('desks.route_planner.cards.hdr_products')}</th><th>{tr('desks.route_planner.actions.pdf_th_pay')}</th>
            </tr>
            {''.join(rows_html)}
          </table>
          <p style='margin-top:10px; font-size:9pt; color:#475569;'>
            {tr('desks.route_planner.actions.pdf_footer')}
          </p>
        </body>
        </html>
        """
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(out_path)
        doc = QTextDocument()
        doc.setHtml(html)
        doc.print_(printer)
        QDesktopServices.openUrl(QUrl.fromLocalFile(out_path))

    def _assign_route_driver(self, route: Dict[str, Any], combo: QComboBox) -> None:
        sel = combo.currentData()
        if not isinstance(sel, dict):
            QMessageBox.warning(
                self,
                tr("desks.route_planner.actions.warn_title"),
                tr("desks.route_planner.actions.select_driver_first"),
            )
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        tid = sel.get("Transporter_ID")
        tname = str(sel.get("Full_Name") or "").strip()
        tphone = str(sel.get("Phone") or "").strip()
        if (route.get("_attached_be_slips") or []) and not int(sel.get("Is_Warehouse_Approved") or 0):
            QMessageBox.warning(
                self,
                tr("desks.route_planner.actions.unapproved_title"),
                tr("desks.route_planner.actions.unapproved_assign_msg", driver=tname),
            )
            return
        uid = int((getattr(self.data_manager, "current_user", None) or {}).get("User_ID") or 1)

        # Guard against silently overwriting a route already CLAIMED by another driver on /driver
        db_obj = getattr(self.data_manager, "db", None)
        if db_obj and hasattr(db_obj, "get_db_connection"):
            try:
                import json as _json
                order_nums = {str(o.get("Order_Number") or "").strip() for o in route["orders"] if o.get("Order_Number")}
                with db_obj.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    cur.execute(
                        "SELECT Route_ID, Route_Code, Claimed_By_Name, Claimed_By_Phone, Private_Stops_JSON "
                        "FROM Driver_Routes_Board WHERE Status = 'CLAIMED'"
                    )
                    for cr in (cur.fetchall() or []):
                        try:
                            stops = _json.loads(cr.get("Private_Stops_JSON") or "[]")
                        except Exception:
                            stops = []
                        stop_nums = {str(s.get("order_number") or "").strip() for s in stops if isinstance(s, dict)}
                        if order_nums & stop_nums:
                            c_name = str(cr.get("Claimed_By_Name") or "").strip()
                            if c_name and c_name.lower() != tname.lower():
                                QMessageBox.warning(
                                    self,
                                    tr("desks.route_planner.actions.claimed_guard_title"),
                                    tr(
                                        "desks.route_planner.actions.claimed_guard_msg",
                                        code=cr.get("Route_Code"),
                                        driver=c_name,
                                    ),
                                )
                                return
            except Exception:
                pass

        ok_cnt = 0
        for o in route["orders"]:
            oid = int(o.get("Order_ID") or 0)
            if not oid:
                continue
            try:
                self.data_manager.bonds.assign_transporter_to_bon(
                    order_id=oid,
                    transporter_id=tid,
                    transporter_name=tname,
                    transporter_phone=tphone,
                    user_id=uid,
                )
                ok_cnt += 1
            except Exception:
                pass
        if ok_cnt > 0:
            self.any_assigned = True
            QMessageBox.information(
                self,
                tr("desks.route_planner.actions.assign_ok_title"),
                tr(
                    "desks.route_planner.actions.assign_ok_msg",
                    driver=tname,
                    count=ok_cnt,
                    corridor=route["corridor_label"],
                ),
            )
