# -*- coding: utf-8 -*-
"""Dedicated management workspace for the independent Versement navbar section."""

from typing import Any, Dict, Optional

from PySide6.QtWidgets import QWidget

from i18n import tr
from .bon_payments_workspace import BonPaymentsWorkspaceWidget


class VersementTab(BonPaymentsWorkspaceWidget):
    """Main Versement page listing all Bons de versement with add & edit actions."""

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
            bond_type="BON_VERSEMENT",
            title=tr("versement.title"),
            subtitle=tr("versement.subtitle"),
            icon_name="kpi_wallet",
            add_button_text=tr("versement.add_button_text"),
            add_dialog_title=tr("versement.add_dialog_title"),
            manage_dialog_title=tr("versement.manage_dialog_title"),
            title_key="versement.title",
            subtitle_key="versement.subtitle",
            add_button_key="versement.add_button_text",
            add_dialog_title_key="versement.add_dialog_title",
            manage_dialog_title_key="versement.manage_dialog_title",
            read_only=read_only,
            parent=parent,
        )
