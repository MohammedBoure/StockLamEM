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
from ui.formatting import format_money

class _RoutePlannerActionsMixin:
    """Driver portal publishing, WhatsApp sharing, PDF export, and driver assignment."""

    def _publish_route_to_driver_portal(self, route_idx: int, route: Dict[str, Any]) -> None:
        """Publish a route to the Driver Portal board (general info only until claimed)."""
        from PySide6.QtWidgets import QApplication
        from api.driver_portal import get_lan_ip, publish_route_to_board

        db_obj = getattr(self.data_manager, "db", None)
        if not db_obj:
            QMessageBox.warning(self, "تنبيه", "قاعدة البيانات غير متاحة حالياً.")
            return

        period_lbl = self.cmb_period.currentText() if hasattr(self, "cmb_period") else "كل اليوم"
        used_pts = float(route.get("used_pts") or 1.0)
        load_type = "شحنة خفيفة — توصيل سريع" if used_pts <= 3.0 else ("شحنة متوسطة — توصيل مجمّع" if used_pts <= 6.0 else "شحنة ثقيلة")

        private_stops = []
        for o in route.get("orders") or []:
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot - paid)
                pay_s = (
                    f"PL تحصيل: \u2066{format_money(rem)} DA\u2069"
                    if rem > 0.01
                    else "خالص مسبقاً (\u20660 DA\u2069)"
                )
            else:
                pay_s = "خالص (PC)"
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
                "تم نشر الجولة للسائقين",
                f"✅ تم نشر الجولة بنجاح برمز: \u2066{res['route_code']}\u2069\n"
                f"• الأجرة الظاهرة للسائقين: \u2066{drv_fee_disp} DA\u2069\n"
                f"• رابط بوابة السائقين (تم نسخه للحافظة):\n\u2066{url}\u2069",
            )
        except Exception as exc:
            QMessageBox.warning(self, "خطأ في النشر", str(exc))

    def _send_route_whatsapp(self, route_idx: int, route: Dict[str, Any], cmb_tr: QComboBox) -> None:
        """Copy formatted Arabic route sheet to clipboard and open WhatsApp Web/App for the selected driver."""
        from urllib.parse import quote
        from PySide6.QtWidgets import QApplication

        period_lbl = self.cmb_period.currentText() if hasattr(self, "cmb_period") else "كل اليوم"
        lines = [
            f"🚚 *جولة {route_idx} — {route['corridor_label']}* ({period_lbl})",
            f"📍 الانطلاق: الطاهير وسط المدينة",
            f"📌 {route['unique_stops']} محطة • ⏱ ~{route['est_duration_min']} د • الحجم: {route['used_pts']}/{route['capacity_pts']} نقطة",
        ]
        if float(route.get("cod_total") or 0.0) > 0.01:
            lines.append(f"💰 *مجموع تحصيل PL: {format_money(route['cod_total'])} DA*")
        lines.append("──────────────")

        for o in route.get("orders") or []:
            ord_no = str(o.get("Order_Number") or "")
            cli = str(o.get("Client_Name") or "")
            tel = str(o.get("Delivery_Phone") or o.get("Client_Phone") or "").strip()
            addr = str(o.get("Delivery_Address") or "—").strip()
            zone = str(o.get("_zone_label") or "").strip()
            urg = " 🚨 مستعجل" if "[URGENT]" in str(o.get("Delivery_Notes") or "") else ""
            b_type = str(o.get("Bond_Type") or "").upper()
            if b_type == "BON_LIVRAISON":
                tot = float(o.get("Total_Amount_TTC") or 0.0)
                paid = float(o.get("Amount_Paid_Total") or o.get("Deposit_Paid") or 0.0)
                rem = max(0.0, tot - paid)
                pay_s = f"PL تحصيل: {format_money(rem)} DA" if rem > 0.01 else "خالص مسبقاً (0 DA تحصيل)"
            else:
                pay_s = "PC (خالص)"
            pickup_srcs = [str(s).upper() for s in (o.get("_pickup_sources") or [])]
            pickup_lbls = []
            if "ETS_KENIOUA" in pickup_srcs:
                pickup_lbls.append("مخزن بوشرقة")
            if "JIJEL_CASINO" in pickup_srcs:
                pickup_lbls.append("محل جيجل كنيوة")
            pickup_line = f"   📦 استلام قبل التسليم: {' + '.join(pickup_lbls)}" if pickup_lbls else ""
            lines.append(f"*{o['_stop_seq']}. {ord_no}*{urg} (تحميل #{o['_load_seq']})")
            if pickup_line:
                lines.append(pickup_line)
            lines.append(f"   📍 {zone + ' — ' if zone else ''}{addr}")
            lines.append(f"   👤 {cli}" + (f" • ☎ {tel}" if tel else ""))
            lines.append(f"   💳 {pay_s}")

        attached_be = route.get("_attached_be_slips") or []
        if attached_be:
            lines.append("──────────────")
            lines.append("📥 *في طريق الرجعة للمحل — سحب من المخزن (BE):*")
            for sl in attached_be:
                urg = f" 🚨 مستعجل ({int(sl.get('Driver_Fee_DA') or 0)} DA)" if int(sl.get("Is_Urgent") or 0) else ""
                its = " ، ".join(f"{it.get('name')} ×{it.get('qty')}" for it in (sl.get("items") or []))
                lines.append(f"• {sl.get('Slip_Ref')} — {sl.get('Source_Short')}{urg}: {its}")

        msg = "\n".join(lines)
        QApplication.clipboard().setText(msg)

        drv = cmb_tr.currentData()
        if (route.get("_attached_be_slips") or []) and isinstance(drv, dict):
            if not int(drv.get("Is_Warehouse_Approved") or 0):
                QMessageBox.warning(
                    self,
                    "🛡️ سائق غير معتمد",
                    f"الجولة تتضمن وصولات سحب من المخزن.\n"
                    f"لا يمكن إرسالها عبر WhatsApp للسائق غير المعتمد «{drv.get('Full_Name')}» — اختر سائقاً معتمداً (🛡️).",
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
        QMessageBox.information(
            self,
            "تم تجهيز رسالة WhatsApp",
            "✅ تم نسخ تفاصيل الجولة إلى الحافظة وفتح WhatsApp.\n"
            + (f"المستلم: {drv.get('Full_Name')} ({raw_phone})" if digits else "اختر السائق من WhatsApp ثم اضغط إرسال."),
        )

    def _export_route_pdf(self, route_idx: int, route: Dict[str, Any], combo: QComboBox) -> None:
        sel = combo.currentData()
        drv_name = str(sel.get("Full_Name") or "").strip() if isinstance(sel, dict) else "غير معيّن"
        drv_phone = str(sel.get("Phone") or "").strip() if isinstance(sel, dict) else ""
        default_name = f"Feuille_Route_G{route_idx}_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "حفظ ورقة الطريق والتحميل (PDF)",
            os.path.join(os.path.expanduser("~"), "Desktop", default_name),
            "PDF Files (*.pdf)",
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
                pay_txt = f"PL — تحصيل {format_money(rem)} DA" if rem > 0.01 else "خالص مسبقاً (0 DA تحصيل)"
            else:
                pay_txt = "PC (خالص)"
            p_parts = []
            for ln in (o.get("lines") or []):
                rem_q = max(0, int(ln.get("Quantity_Ordered") or 0) - int(ln.get("Quantity_Dispatched") or 0))
                if rem_q > 0:
                    p_parts.append(f"{_html.escape(str(ln.get('Product_Name') or ''))} ×{rem_q}")
            pickup_srcs = [str(s).upper() for s in (o.get("_pickup_sources") or [])]
            if "ETS_KENIOUA" in pickup_srcs:
                p_parts.append("<b>[📦 استلام: مخزن بوشرقة]</b>")
            if "JIJEL_CASINO" in pickup_srcs:
                p_parts.append("<b>[📦 استلام: محل جيجل كنيوة]</b>")
            prods_txt = "<br/>".join(p_parts) if p_parts else "—"
            rows_html.append(
                f"<tr>"
                f"<td align='center'>☐</td>"
                f"<td align='center'><b>محطة {o['_stop_seq']}</b></td>"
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
            pay_s = f"🚨 مستعجل ({fee} DA)" if is_u else "دخول مخزن (BE)"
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
        html = f"""
        <html dir='rtl'>
        <body style='font-family: Cairo, Segoe UI, Arial; font-size: 9.5pt; color: #0F172A;'>
          <h2 style='margin:0; color:#0F766E;'>ورقة الطريق والتحميل — الجولة {route_idx}</h2>
          <p style='margin:4px 0;'>
            <b>نقطة الانطلاق:</b> الطاهير (وسط المدينة) &nbsp;|&nbsp;
            <b>المحور:</b> {route['corridor_label']} &nbsp;|&nbsp;
            <b>التاريخ:</b> {now_str}
          </p>
          <p style='margin:4px 0;'>
            <b>السائق:</b> {drv_name} {f'({drv_phone})' if drv_phone else ''} &nbsp;|&nbsp;
            <b>الامتلاء:</b> {route['used_pts']}/{route['capacity_pts']} نقطة ({route['fill_pct']}%) &nbsp;|&nbsp;
            <b>الوقت التقديري:</b> ~{route['est_duration_min']} دقيقة &nbsp;|&nbsp;
            <b>مجموع تحصيل PL:</b> {format_money(route['cod_total'])} DA
          </p>
          <table width='100%' border='1' cellspacing='0' cellpadding='5' style='border-collapse:collapse; margin-top:10px;'>
            <tr style='background:#E6F4F1;'>
              <th>تم</th><th>المحطة</th><th>التحميل</th><th>البون</th>
              <th>الحي / المنطقة</th><th>الزبون والهاتف</th><th>العنوان</th><th>المنتجات</th><th>الدفع</th>
            </tr>
            {''.join(rows_html)}
          </table>
          <p style='margin-top:10px; font-size:9pt; color:#475569;'>
            * التحميل بالعكس: القطعة رقم <b>#1</b> تُحمَّل أولاً في مؤخرة المركبة (الأبعد)، وآخر رقم عند الباب (الأقرب للطاهير).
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
            QMessageBox.warning(self, "تنبيه", "الرجاء اختيار السائق أولاً.")
            return
        if not self.data_manager or not hasattr(self.data_manager, "bonds"):
            return
        tid = sel.get("Transporter_ID")
        tname = str(sel.get("Full_Name") or "").strip()
        tphone = str(sel.get("Phone") or "").strip()
        if (route.get("_attached_be_slips") or []) and not int(sel.get("Is_Warehouse_Approved") or 0):
            QMessageBox.warning(
                self,
                "🛡️ سائق غير معتمد",
                f"الجولة تتضمن وصولات سحب من المخزن.\n"
                f"لا يمكن تعيين السائق غير المعتمد «{tname}» — اختر سائقاً معتمداً (🛡️) أو أزل علامة الإرفاق.",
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
                                    "🔒 جولة محجوزة عبر بوابة السائقين",
                                    f"هذه الجولة محجوزة حالياً ({cr.get('Route_Code')}) باسم السائق: {c_name}.\n"
                                    "لتغيير السائق، اسحب الجولة أولاً بموافقة Admin من شاشة Sortie Magasin.",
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
                "تم تعيين الجولة",
                f"تم تعيين السائق «{tname}» لـ {ok_cnt} طلبية على محور:\n{route['corridor_label']}",
            )
