# `ui/widgets/appliance_desks/order_bons_dialog`

Package implementing `OrderDeskBonsDialog`, `OrderBonDetailsDialog`, and `OrderBonEditDialog`, split from the former monolithic `order_bons_dialog.py`.

## Files
- **`__init__.py`**: Public package facade exporting `logger`, `BOND_TYPE_LABEL_KEYS`, `STATUS_LABEL_KEYS`, `OrderBonEditDialog`, `OrderBonDetailsDialog`, and `OrderDeskBonsDialog`.
- **`_constants.py`**: Shared `logger`, `BOND_TYPE_LABEL_KEYS`, and `STATUS_LABEL_KEYS`.
- **`_edit_dialog.py`**: `OrderBonEditDialog` for editing draft/unsettled bons.
- **`_details_dialog.py`**: `OrderBonDetailsDialog` for read-only inspection with edit trigger.
- **`_bons_dialog.py`**: `OrderDeskBonsDialog` for browsing today's bons and unclosed `Bon de Livraison` vouchers (resolving `OrderBonEditDialog` via the package module for test patch compatibility).
