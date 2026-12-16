# -*- coding: utf-8 -*-
"""Dedicated management workspace for the independent Crédit navbar section."""

from typing import Any, Dict, Optional

from PySide6.QtWidgets import QWidget

from i18n import tr
from ui.widgets.versement.bon_payments_workspace import BonPaymentsWorkspaceWidget


class CreditTab(BonPaymentsWorkspaceWidget):
    """Main Crédit page mirroring PaiementLivraisonTab for BON_CREDIT orders."""

    def __init__(
        self,
        data_manager: Any = None,
        current_user: Optional[Dict[str, Any]] = None,
        read_only: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(
            data_manager=data_manager,
            current_user=current_user,
            bond_type="BON_CREDIT",
            title=tr("credit.title"),
            subtitle=tr("credit.subtitle"),
            icon_name="shield_admin",
            add_button_text=tr("credit.add_button_text"),
            add_dialog_title=tr("credit.add_dialog_title"),
            manage_dialog_title=tr("credit.manage_dialog_title"),
            title_key="credit.title",
            subtitle_key="credit.subtitle",
            add_button_key="credit.add_button_text",
            add_dialog_title_key="credit.add_dialog_title",
            manage_dialog_title_key="credit.manage_dialog_title",
            read_only=read_only,
            parent=parent,
        )
