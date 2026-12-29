# -*- coding: utf-8 -*-

"""
Dispatch Desk UI package (Bureau de Sortie & Magasin - مكتب الإخراج والمخزن).

Displays all Caisse-confirmed Bons (both pending/incomplete and completed) with
status & type filters. Opening any Bon launches DispatchBonScanDialog for fresh
scanning and Bon de Sortie / Bon Rouge emission.
"""

from ._widget import DispatchDeskWidget, logger

__all__ = ["DispatchDeskWidget", "logger"]
