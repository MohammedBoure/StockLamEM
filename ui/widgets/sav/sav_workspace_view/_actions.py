# -*- coding: utf-8 -*-
"""Ticket workflow actions mixin for SAVWorkspaceTab."""

from decimal import Decimal
from typing import Any, Dict
from PySide6.QtWidgets import QDialog, QInputDialog, QLineEdit, QMessageBox
from i18n import tr
from ui.formatting import format_money
from ..sav_kanban_view import IrreparableDefectModal, SAVReceptionDialog

from ._dialogs import SAVReceptionResolutionDialog, logger

class SAVWorkspaceActionsMixin:
    """Ticket workflow actions: intake, resolution, tech dispatch/return, delivery, irreparable, PDF print."""

    def _open_reception_dialog(self) -> None:
        dlg = SAVReceptionDialog(data_manager=self.data_manager, parent=self)
        if dlg.exec() == QDialog.Accepted and dlg.created_ticket:
            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.reception_saved_title"),
                tr(
                    "sav.workspace.dialogs.reception_saved_msg",
                    ticket=dlg.created_ticket.get('ticket_number'),
                    bon=dlg.created_ticket.get('bon_reparation_barcode'),
                    serial=dlg.created_ticket.get('serial_number'),
                ),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(1)  # Focus on Réception tab

    def _open_reception_resolution_dialog(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        price = float(
            ticket.get("Purchase_Price")
            or ticket.get("Unit_Price_TTC")
            or ticket.get("Selling_Price_TTC")
            or 0.0
        )
        dlg = SAVReceptionResolutionDialog(ticket, default_price=price, parent=self)
        if dlg.exec() == QDialog.Accepted:
            try:
                if self.data_manager and hasattr(self.data_manager, "sav"):
                    u_id = int((self.current_user or {}).get("User_ID") or 1)
                    self.data_manager.sav.process_sav_reception_resolution(
                        sav_ticket_id=int(t_id),
                        admin_user_id=u_id,
                        resolution_mode=dlg.selected_mode,
                        refund_amount=Decimal(str(dlg.refund_amount)),
                        cash_session_id=1,
                        notes=dlg.notes,
                    )
                else:
                    ticket["Current_Stage"] = "SAV_CLOSED_DELIVERED"
                    ticket["Resolution_Status"] = dlg.selected_mode

                amt_str = format_money(dlg.refund_amount)
                if dlg.selected_mode == "GOOD_RESTOCK_CASH_REFUND":
                    msg = tr("sav.workspace.dialogs.res_good_msg", amount=amt_str)
                elif dlg.selected_mode == "DAMAGED_CASH_REFUND":
                    msg = tr("sav.workspace.dialogs.res_damaged_cash_msg", amount=amt_str)
                else:
                    msg = tr("sav.workspace.dialogs.res_damaged_wallet_msg", amount=amt_str)
                QMessageBox.information(self, tr("sav.workspace.dialogs.res_saved_title"), msg)
                self.refresh_tickets()
            except Exception as err:
                QMessageBox.critical(self, tr("sav.workspace.dialogs.res_error_title"), str(err))

    def _open_dispatch_dialog(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        tech_name, ok = QInputDialog.getText(
            self,
            tr("sav.workspace.dialogs.dispatch_title"),
            tr("sav.workspace.dialogs.dispatch_prompt", ticket=ticket.get('Ticket_Number')),
            QLineEdit.Normal,
            "",
        )
        if not ok or not tech_name.strip():
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                u_id = int((self.current_user or {}).get("User_ID") or 1)
                self.data_manager.sav.dispatch_to_technician(
                    sav_ticket_id=int(t_id),
                    technician_id=None,
                    user_id=u_id,
                    notes=tr("sav.workspace.dialogs.dispatch_note_prefix", tech=tech_name.strip()),
                )
            else:
                ticket["Current_Stage"] = "SAV_SENT_TO_TECH"
                ticket["Technician_Name"] = tech_name.strip()

            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.dispatch_success_title"),
                tr("sav.workspace.dialogs.dispatch_success_msg", tech=tech_name.strip()),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(2)  # Focus on En Atelier tab
        except Exception as err:
            QMessageBox.critical(self, tr("sav.workspace.dialogs.dispatch_error_title"), str(err))

    def _open_return_dialog(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        diag, ok = QInputDialog.getText(
            self,
            tr("sav.workspace.dialogs.return_title"),
            tr("sav.workspace.dialogs.return_prompt", ticket=ticket.get('Ticket_Number')),
            QLineEdit.Normal,
            "",
        )
        if not ok or not diag.strip():
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                u_id = int((self.current_user or {}).get("User_ID") or 1)
                self.data_manager.sav.record_technician_return(
                    sav_ticket_id=int(t_id),
                    resolution_status="REPAIRED",
                    diagnostic_summary=diag.strip(),
                    user_id=u_id,
                )
            else:
                ticket["Current_Stage"] = "SAV_RETURNED_FROM_TECH"
                ticket["Resolution_Status"] = "REPAIRED"

            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.return_success_title"),
                tr("sav.workspace.dialogs.return_success_msg"),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(3)  # Focus on Prêts tab
        except Exception as err:
            QMessageBox.critical(self, tr("sav.workspace.dialogs.return_error_title"), str(err))

    def _deliver_to_client(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        reply = QMessageBox.question(
            self,
            tr("sav.workspace.dialogs.deliver_title"),
            tr(
                "sav.workspace.dialogs.deliver_confirm",
                client=ticket.get('Client_Name'),
                ticket=ticket.get('Ticket_Number'),
                serial=ticket.get('Serial_Number'),
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if reply != QMessageBox.Yes:
            return

        try:
            if self.data_manager and hasattr(self.data_manager, "sav"):
                u_id = int((self.current_user or {}).get("User_ID") or 1)
                self.data_manager.sav.deliver_repaired_to_client(
                    sav_ticket_id=int(t_id),
                    user_id=u_id,
                )
            else:
                ticket["Current_Stage"] = "SAV_CLOSED_DELIVERED"
                ticket["Resolution_Status"] = "REPAIRED"

            QMessageBox.information(
                self,
                tr("sav.workspace.dialogs.deliver_success_title"),
                tr("sav.workspace.dialogs.deliver_success_msg"),
            )
            self.refresh_tickets()
            self.tabs.setCurrentIndex(4)  # Focus on Clôturés tab
        except Exception as err:
            QMessageBox.critical(self, tr("sav.workspace.dialogs.deliver_error_title"), str(err))

    def _declare_irreparable(self, ticket: Dict[str, Any]) -> None:
        t_id = ticket.get("SAV_Ticket_ID") or ticket.get("Ticket_ID") or ticket.get("ticket_id")
        price = float(
            ticket.get("Purchase_Price")
            or ticket.get("Unit_Price_TTC")
            or ticket.get("Selling_Price_TTC")
            or 80000.0
        )

        dlg = IrreparableDefectModal(
            ticket_id=str(ticket.get("Ticket_Number") or t_id),
            client_name=str(ticket.get("Client_Name") or tr("sav.workspace.dialogs.client_fallback")),
            appliance_model=str(ticket.get("Product_Name") or tr("sav.workspace.dialogs.appliance_fallback")),
            purchase_price=price,
            parent=self,
        )
        if dlg.exec() == QDialog.Accepted and dlg.compensation_confirmed:
            try:
                if self.data_manager and hasattr(self.data_manager, "sav"):
                    u_id = int((self.current_user or {}).get("User_ID") or 1)
                    self.data_manager.sav.process_irreparable_compensation(
                        sav_ticket_id=int(t_id),
                        admin_user_id=u_id,
                        compensation_amount=Decimal(str(dlg.compensation_amount)),
                    )
                else:
                    ticket["Current_Stage"] = "SAV_CLOSED_DELIVERED"
                    ticket["Resolution_Status"] = "IRREPARABLE_COMPENSATED"

                QMessageBox.information(
                    self,
                    tr("sav.workspace.dialogs.irrep_success_title"),
                    tr("sav.workspace.dialogs.irrep_success_msg", amount=format_money(dlg.compensation_amount)),
                )
                self.refresh_tickets()
                self.tabs.setCurrentIndex(5)  # Focus on Irréparables tab
            except Exception as err:
                QMessageBox.critical(self, tr("sav.workspace.dialogs.irrep_error_title"), str(err))

    def _print_bon_reparation(self, ticket: Dict[str, Any]) -> None:
        from ui.widgets.appliance_desks.bon_pdf_export import export_sav_bon_to_pdf

        warranty_str = tr("sav.workspace.warranty_full_yes") if ticket.get('Is_Under_Warranty') else tr("sav.workspace.warranty_no")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle(tr("sav.workspace.dialogs.bon_title"))
        box.setText(
            tr(
                "sav.workspace.dialogs.bon_body",
                ticket=ticket.get('Ticket_Number'),
                bon=ticket.get('Bon_Reparation_Barcode'),
                client=ticket.get('Client_Name'),
                product=ticket.get('Product_Name'),
                serial=ticket.get('Serial_Number'),
                warranty=warranty_str,
                symptom=ticket.get('Customer_Stated_Symptom'),
                date=str(ticket.get('Reception_Date'))[:16],
            )
        )
        btn_pdf = box.addButton("PDF", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Ok)
        box.exec()
        if box.clickedButton() == btn_pdf:
            export_sav_bon_to_pdf(self.data_manager, ticket, parent_widget=self)

    def _show_ticket_details(self, ticket: Dict[str, Any]) -> None:
        QMessageBox.information(
            self,
            tr("sav.workspace.dialogs.details_title", ticket=ticket.get('Ticket_Number')),
            tr(
                "sav.workspace.dialogs.details_body",
                ticket=ticket.get('Ticket_Number'),
                bon=ticket.get('Bon_Reparation_Barcode'),
                client=ticket.get('Client_Name'),
                product=ticket.get('Product_Name'),
                serial=ticket.get('Serial_Number'),
                stage=ticket.get('Current_Stage'),
                resolution=ticket.get('Resolution_Status'),
                tech=ticket.get('Technician_Name'),
                symptom=ticket.get('Customer_Stated_Symptom'),
                date=str(ticket.get('Reception_Date'))[:16],
            ),
        )
