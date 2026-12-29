# Bond Dispatch Mixin (`database/bond_lifecycle_manager/_dispatch`)

Dispatch Exit Bonds (`Bon de Sortie`), serial scanning, transporters, returns, rescheduling, and delivery tracking.

## Files and Purpose

- **`__init__.py`** : Composes `BondDispatchMixin` from all dispatch submodules.
- **`_serials.py`** : Serial-based dispatch validation and supplier pull logging (`DispatchSerialsMixin`).
- **`_transporters.py`** : Transporter lookup, creation, and assignment to exit bonds (`DispatchTransportersMixin`).
- **`_dispatch_items.py`** : Item-level dispatch validation and gate exit creation (`DispatchItemsMixin`).
- **`_returns_cancel.py`** : Completed dispatch cancellation with stock return and `Bon de Retour` processing (`DispatchReturnsCancelMixin`).
- **`_reschedule.py`** : Delivery rescheduling and delivery metadata updates (`DispatchRescheduleMixin`).
- **`_delivery.py`** : Delivery completion, bring-up-to-shop, urgency, and client-called flags (`DispatchDeliveryMixin`).
