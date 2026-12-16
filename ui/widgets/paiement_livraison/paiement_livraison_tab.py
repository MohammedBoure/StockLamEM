# -*- coding: utf-8 -*-
"""Dedicated management workspace for the independent Paiement Livraison navbar section."""

from typing import Any, Dict, Optional

from PySide6.QtWidgets import QWidget

from i18n import tr
from ui.widgets.versement.bon_payments_workspace import BonPaymentsWorkspaceWidget


class PaiementLivraisonTab(BonPaymentsWorkspaceWidget):
    """Main Paiement Livraison page mirroring VersementTab for BON_LIVRAISON orders."""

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
            bond_type="BON_LIVRAISON",
            title=tr("paiement_livraison.title"),
            subtitle=tr("paiement_livraison.subtitle"),
            icon_name="truck_delivery",
            add_button_text=tr("paiement_livraison.add_button_text"),
            add_dialog_title=tr("paiement_livraison.add_dialog_title"),
            manage_dialog_title=tr("paiement_livraison.manage_dialog_title"),
            title_key="paiement_livraison.title",
            subtitle_key="paiement_livraison.subtitle",
            add_button_key="paiement_livraison.add_button_text",
            add_dialog_title_key="paiement_livraison.add_dialog_title",
            manage_dialog_title_key="paiement_livraison.manage_dialog_title",
            read_only=read_only,
            parent=parent,
        )
