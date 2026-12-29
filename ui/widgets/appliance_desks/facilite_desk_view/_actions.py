# -*- coding: utf-8 -*-

"""Action handlers, lifecycle dialogs, PDF/CSV I/O, and WhatsApp reminders for FaciliteDeskWidget."""

from __future__ import annotations

import csv
from datetime import date
from typing import Any, Dict
from urllib.parse import quote
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)
from ui.formatting import format_money
from ui.theme_tokens import COMBO_QSS, INPUT_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS
from ui.widgets.appliance_desks.facilite_pdf_export import (
    export_ccp_autorisation_pdf,
    export_ccp_cancellation_pdf,
    export_facilite_contract_pdf,
    export_mise_en_demeure_pdf,
)
from ._new_dossier_dialog import NewFaciliteDossierDialog

class _FaciliteDeskActionsMixin:
    """Installment collection, dossier lifecycle dialogs, PDF/CSV exports, and WhatsApp reminders."""

    def _collect_installment(self, inst: Dict[str, Any]) -> None:
        due = float(inst.get("Amount_Due") or 0.0)
        paid = float(inst.get("Amount_Paid") or 0.0)
        rem = max(0.0, round(due - paid, 2))
        amt, ok = QInputDialog.getDouble(
            self,
            f"تحصيل القسط #{inst['Installment_No']}",
            f"المبلغ المتبقي لهذا القسط: {format_money(rem)} DA\nأدخل المبلغ المحصّل:",
            rem,
            1.0,
            rem,
            0,
        )
        if not ok:
            return
        ref, ok_r = QInputDialog.getText(
            self,
            "مرجع CCP / الوصل",
            "رقم عملية CCP أو الوصل (اختياري):",
        )
        if not ok_r:
            return
        try:
            mode = str((self._selected_dossier or {}).get("Payment_Mode") or "CCP_PRELEVEMENT")
            res = self.manager.record_payment(
                installment_id=int(inst["Installment_ID"]),
                amount=amt,
                payment_method=mode,
                ccp_ref=ref.strip(),
            )
            msg = f"✅ تم تحصيل {format_money(amt)} DA للقسط #{inst['Installment_No']}."
            if res.get("dossier_paid_off"):
                msg += "\n🎉 مبروك! تم تسديد كامل الملف وإغلاقه بنجاح."
            QMessageBox.information(self, "تم التحصيل", msg)
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _open_new_dossier_dialog(self) -> None:
        dlg = NewFaciliteDossierDialog(self.data_manager, self.manager, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.refresh_data()

    def _open_swap_serial_dialog(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        old_sn = str(d.get("Serial_Number") or "—")
        new_sn, ok = QInputDialog.getText(
            self,
            f"استبدال الجهاز — {d['Dossier_Number']}",
            f"الرقم التسلسلي الحالي: {old_sn}\nأدخل الرقم التسلسلي الجديد (N° Série) للجهاز البديل:",
        )
        if not ok or not new_sn.strip():
            return
        reason, ok2 = QInputDialog.getText(
            self,
            "سبب الاستبدال",
            "سبب تبديل الجهاز (يُحفظ في سجل الملف):",
            text="عيب مصنعي / استبدال تحت الضمان",
        )
        if not ok2:
            return
        try:
            res = self.manager.replace_dossier_serial(
                int(d["Dossier_ID"]),
                new_serial=new_sn.strip(),
                reason=reason.strip(),
            )
            QMessageBox.information(
                self,
                "تم تبديل الجهاز",
                f"✅ تم تحديث الرقم التسلسلي للملف {res['dossier_number']} بنجاح:\n"
                f"القديم: {res['old_serial']} ← الجديد: {res['new_serial']}\n\n"
                f"عقد التقسيط وجدول اقتطاع CCP مستمران بدون أي تغيير.",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _open_cancel_dossier_dialog(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        paid_insts = sum(float(i.get("Amount_Paid") or 0.0) for i in self._selected_installments)
        suggested_refund = float(d.get("Apport_Amount") or 0.0) + paid_insts

        dlg = QDialog(self)
        dlg.setWindowTitle(f"إلغاء ملف وإيقاف اقتطاع CCP — {d['Dossier_Number']}")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(430)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        warn = QLabel(
            f"<b>تحذير:</b> سيتم إلغاء الملف <b>{d['Dossier_Number']}</b> وإيقاف جميع الأقساط القادمة في دفعات CCP.<br/>"
            f"<b>تذكير:</b> الماغازيني يسترجع الجهاز إلى <b>SAV/المعيب</b>، والكاشير يُرجع المبلغ من <b>La Caisse</b>."
        )
        warn.setWordWrap(True)
        warn.setStyleSheet(
            "background:#FEF2F2; color:#991B1B; border:1px solid #FCA5A5; border-radius:8px; padding:10px; font-size:12px;"
        )
        lay.addWidget(warn)

        form = QFormLayout()
        txt_reason = QLineEdit()
        txt_reason.setStyleSheet(INPUT_QSS)
        txt_reason.setText("إرجاع منتج معيب لعدم توفر بديل")
        form.addRow("سبب الإلغاء:", txt_reason)

        spn_ref = QDoubleSpinBox()
        spn_ref.setRange(0, 10000000)
        spn_ref.setSingleStep(500)
        spn_ref.setSuffix(" DA")
        spn_ref.setValue(suggested_refund)
        spn_ref.setStyleSheet(INPUT_QSS)
        form.addRow("المبلغ المسترجع للزبون:", spn_ref)
        lay.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch()
        b_no = QPushButton("تراجع")
        b_no.setStyleSheet(SLATE_OUTLINE_QSS)
        b_no.setFixedHeight(34)
        b_no.clicked.connect(dlg.reject)
        b_yes = QPushButton("🚫 تأكيد الإلغاء وطباعة الوثيقة")
        b_yes.setStyleSheet(
            "QPushButton { background:#DC2626; color:#FFFFFF; border:none; border-radius:8px; "
            "padding:0 14px; font-weight:800; font-size:12px; }"
        )
        b_yes.setFixedHeight(34)
        b_yes.clicked.connect(dlg.accept)
        btns.addWidget(b_no)
        btns.addWidget(b_yes)
        lay.addLayout(btns)

        if dlg.exec() != QDialog.Accepted:
            return
        try:
            res = self.manager.cancel_dossier_and_stop_ccp(
                int(d["Dossier_ID"]),
                reason=txt_reason.text().strip(),
                refund_amount=spn_ref.value(),
            )
            export_ccp_cancellation_pdf(
                d,
                refund_amount=res["refund_amount"],
                reason=res["reason"],
                parent=self,
                open_after=True,
            )
            QMessageBox.information(
                self,
                "تم إلغاء الملف",
                f"تم إلغاء الملف {res['dossier_number']} وإيقاف {res['cancelled_installments']} قسط قادم.\n"
                f"المبلغ المسجّل للاسترجاع من لاكيس: {format_money(res['refund_amount'])} DA.",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _open_early_settlement_dialog(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        unpaid = [i for i in self._selected_installments if str(i.get("Status") or "").upper() != "PAID"]
        if not unpaid:
            QMessageBox.information(self, "ملف مخلّص", "هذا الملف مسدد بالكامل بالفعل.")
            return
        gross_rem = sum(
            max(0.0, float(i.get("Amount_Due") or 0.0) - float(i.get("Amount_Paid") or 0.0))
            for i in unpaid
        )

        dlg = QDialog(self)
        dlg.setWindowTitle(f"تسوية مسبقة وإغلاق الملف — {d['Dossier_Number']}")
        dlg.setLayoutDirection(Qt.RightToLeft)
        dlg.setMinimumWidth(420)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)

        lbl = QLabel(
            f"<b>الزبون:</b> {d['Client_Name']}<br/>"
            f"<b>عدد الأقساط المتبقية:</b> {len(unpaid)} قسط<br/>"
            f"<b>إجمالي المتبقي:</b> \u2066{format_money(gross_rem)} DA\u2069"
        )
        lbl.setStyleSheet(
            "background:#F0FDFA; border:1px solid #99F6E4; border-radius:8px; padding:10px; font-size:12.5px;"
        )
        lay.addWidget(lbl)

        form = QFormLayout()
        spn_disc = QDoubleSpinBox()
        spn_disc.setRange(0, gross_rem)
        spn_disc.setSingleStep(500)
        spn_disc.setSuffix(" DA")
        spn_disc.setMinimumHeight(36)
        spn_disc.setStyleSheet(
            INPUT_QSS
            + " QDoubleSpinBox { padding-left: 24px; padding-right: 10px; font-weight: 700; }"
        )
        form.addRow("خصم تسوية مسبقة (اختياري):", spn_disc)

        cmb_method = QComboBox()
        cmb_method.setStyleSheet(COMBO_QSS)
        cmb_method.addItem("💵 دفع نقدي في المحل", "CASH_MENSUEL")
        cmb_method.addItem("🏦 تحويل CCP / BaridiMob", "CCP_VIREMENT")
        cmb_method.addItem("🏛️ اقتطاع CCP تجاري", "CCP_PRELEVEMENT")
        form.addRow("طريقة التسديد:", cmb_method)

        txt_ref = QLineEdit()
        txt_ref.setStyleSheet(INPUT_QSS)
        txt_ref.setPlaceholderText("رقم الوصل أو مرجع CCP (اختياري)")
        form.addRow("المرجع / الوصل:", txt_ref)

        lbl_net = QLabel(f"الصافي المطلوب تحصيله الآن: \u2066{format_money(gross_rem)} DA\u2069")
        lbl_net.setStyleSheet("font-size:14px; font-weight:900; color:#059669; padding:4px 0;")
        spn_disc.valueChanged.connect(
            lambda v: lbl_net.setText(f"الصافي المطلوب تحصيله الآن: \u2066{format_money(max(0.0, gross_rem - v))} DA\u2069")
        )
        lay.addLayout(form)
        lay.addWidget(lbl_net)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = QPushButton("إلغاء")
        b_cancel.setStyleSheet(SLATE_OUTLINE_QSS)
        b_cancel.setFixedHeight(34)
        b_cancel.clicked.connect(dlg.reject)
        b_ok = QPushButton("✅ تأكيد التسوية وإغلاق الملف")
        b_ok.setStyleSheet(PRIMARY_CTA_QSS)
        b_ok.setFixedHeight(34)
        b_ok.clicked.connect(dlg.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        lay.addLayout(btns)

        if dlg.exec() != QDialog.Accepted:
            return
        try:
            res = self.manager.settle_dossier_early(
                int(d["Dossier_ID"]),
                payment_method=str(cmb_method.currentData() or "CASH_MENSUEL"),
                ccp_ref=txt_ref.text().strip(),
                discount_amount=spn_disc.value(),
                notes="إغلاق مبكر بطلب الزبون",
            )
            QMessageBox.information(
                self,
                "تم إغلاق الملف بنجاح",
                f"🎉 تم تسديد وإغلاق الملف {res['dossier_number']} بالكامل!\n"
                f"• الأقساط المغلقة: {res['installments_settled']}\n"
                f"• الخصم: {format_money(res['discount'])} DA\n"
                f"• الصافي المحصّل: {format_money(res['net_collected'])} DA",
            )
            self.refresh_data()
        except Exception as exc:
            QMessageBox.warning(self, "خطأ", str(exc))

    def _export_contract_pdf(self) -> None:
        if not self._selected_dossier:
            return
        export_facilite_contract_pdf(
            self._selected_dossier,
            self._selected_installments,
            parent=self,
            open_after=True,
        )

    def _export_autorisation_pdf(self) -> None:
        if not self._selected_dossier:
            return
        export_ccp_autorisation_pdf(
            self._selected_dossier,
            parent=self,
            open_after=True,
        )

    def _export_mise_en_demeure_pdf(self) -> None:
        if not self._selected_dossier:
            return
        overdue = [
            i for i in self._selected_installments
            if str(i.get("Effective_Status") or "").upper() == "OVERDUE"
        ]
        if not overdue:
            QMessageBox.information(self, "لا توجد متأخرات", "هذا الملف لا يحتوي على أقساط متأخرة حالياً.")
            return
        export_mise_en_demeure_pdf(
            self._selected_dossier,
            overdue,
            parent=self,
            open_after=True,
        )

    def _import_ccp_reconciliation_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "استيراد كشف نتائج اقتطاع بريد الجزائر (CSV)",
            "",
            "CSV Files (*.csv *.txt);;All Files (*.*)",
        )
        if not path:
            return
        content = ""
        for enc in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
            try:
                with open(path, "r", encoding=enc) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
        if not content.strip():
            QMessageBox.warning(self, "ملف فارغ", "تعذر قراءة بيانات من الملف المحدد.")
            return
        sample = content.splitlines()[0]
        delim = ";" if sample.count(";") >= sample.count(",") else ","
        rows = list(csv.DictReader(content.splitlines(), delimiter=delim))
        if not rows:
            QMessageBox.warning(self, "ملف غير صالح", "لم يتم العثور على أسطر صالحة للمطابقة.")
            return
        summary = self.manager.reconcile_ccp_results_rows(rows)
        self.refresh_data()
        preview = "\n".join(summary["details"][:12])
        if len(summary["details"]) > 12:
            preview += f"\n... و{len(summary['details']) - 12} سطر آخر"
        QMessageBox.information(
            self,
            "تقرير المطابقة التلقائية CCP",
            f"✅ أقساط مدفوعة ومطابقة: {summary['matched_paid']} ({format_money(summary['total_amount_paid'])} DA)\n"
            f"⚠ أقساط مرفوضة مسجّلة: {summary['matched_rejected']}\n"
            f"⏭ مدفوعة مسبقاً: {summary['skipped_already_paid']}\n"
            f"❓ غير مطابقة: {summary['unmatched']}\n\n"
            f"{preview}",
        )

    def _send_whatsapp_reminder(self) -> None:
        if not self._selected_dossier:
            return
        d = self._selected_dossier
        phone = "".join(ch for ch in str(d.get("Client_Phone") or "") if ch.isdigit())
        if phone.startswith("0") and len(phone) == 10:
            phone = "213" + phone[1:]
        nxt = next((i for i in self._selected_installments if str(i.get("Status") or "") != "PAID"), None)
        if not nxt:
            QMessageBox.information(self, "لا يوجد قسط متبقي", "هذا الملف مسدد بالكامل.")
            return
        rem = max(0.0, float(nxt["Amount_Due"]) - float(nxt["Amount_Paid"]))
        st_word = "المتأخر" if str(nxt.get("Effective_Status") or "") == "OVERDUE" else "القادم"
        txt = (
            f"السلام عليكم {d.get('Client_Name')},\n"
            f"تذكير لطيف بخصوص القسط {st_word} (#{nxt['Installment_No']}) للملف {d['Dossier_Number']} ({d['Product_Name']}):\n"
            f"• المبلغ: {format_money(rem)} DA\n"
            f"• تاريخ الاستحقاق: {str(nxt['Due_Date'])[:10]}\n"
            f"شكراً لثقتكم."
        )
        url = f"https://wa.me/{phone}?text={quote(txt)}" if phone else f"https://wa.me/?text={quote(txt)}"
        QDesktopServices.openUrl(QUrl(url))

    def _export_ccp_batch_csv(self) -> None:
        ym = date.today().strftime("%Y-%m")
        rows = self.manager.get_monthly_ccp_batch(ym) or []
        if not rows:
            QMessageBox.information(self, "لا توجد أقساط", f"لا توجد أقساط مستحقة للتصدير لشهر {ym}.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "تصدير دفعة اقتطاع CCP (Business Cashless)",
            f"CCP_Batch_{ym}.csv",
            "CSV Files (*.csv)",
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Dossier", "Client", "Phone", "CNI", "CCP_Account", "CCP_Key", "Mode", "Installment_No", "Due_Date", "Amount_DA"])
            for r in rows:
                w.writerow([
                    r.get("Dossier_Number", ""),
                    r.get("Client_Name", ""),
                    r.get("Client_Phone", ""),
                    r.get("Client_CNI", ""),
                    r.get("CCP_Account", ""),
                    r.get("CCP_Key", ""),
                    r.get("Payment_Mode", ""),
                    r.get("Installment_No", ""),
                    str(r.get("Due_Date", ""))[:10],
                    f"{float(r.get('Amount_To_Deduct') or 0.0):.2f}",
                ])
        QMessageBox.information(self, "تم التصدير", f"✅ تم تصدير {len(rows)} قسط مستحق لشهر {ym} إلى:\n{path}")
