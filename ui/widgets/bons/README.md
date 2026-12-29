# UI Widgets — Bons (`ui/widgets/bons/`)

Unified read-only **Bons** consultation hub (`Page 17`, `nav_bons`) replacing the legacy separated Versement / Paiement Livraison / Crédit tabs.

## Files and Purpose

- **`__init__.py`**: Package initializer exporting `BonsHubTab`.
- **`bons_hub_tab.py`**: Unified sidebar `BonsHubTab` wrapping `BonPaymentsWorkspaceWidget` in read-only ledger mode (`bond_type="ALL"`).
- **`bon_stage_bar.py`**: Visual Odoo-style lifecycle stage stepper (`BonStageBarWidget`, `compute_bon_stages`) displaying ordered stages for any bon.
