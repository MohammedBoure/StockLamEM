# -*- coding: utf-8 -*-
"""
Dedicated Clients Directory UI Module (Navbar: Clients).
Uses PEP 562 lazy exports so importing `ClientsTab` does not eagerly pull in
ReportLab / Statement / Activity modules until those inner tabs are actually opened.
"""

__all__ = [
    "ClientsTab",
    "ClientStatementDialog",
    "TransactionDetailsDialog",
    "ClientVersementsDialog",
    "ClientActivityWorkspace",
]


def __getattr__(name: str):
    if name == "ClientsTab":
        from .clients_tab import ClientsTab
        return ClientsTab
    if name in ("ClientStatementDialog", "TransactionDetailsDialog"):
        from .client_statement_dialog import ClientStatementDialog, TransactionDetailsDialog
        return ClientStatementDialog if name == "ClientStatementDialog" else TransactionDetailsDialog
    if name == "ClientVersementsDialog":
        from .client_versements_dialog import ClientVersementsDialog
        return ClientVersementsDialog
    if name == "ClientActivityWorkspace":
        from .client_activity_workspace import ClientActivityWorkspace
        return ClientActivityWorkspace
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
