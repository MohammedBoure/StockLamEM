# Bond Queries & Payments Mixin (`database/bond_lifecycle_manager/_queries_payments`)

Queue queries for Caisse and Dispatch desks, bon payment CRUD, money adjustments, and unified cancellation.

## Files and Purpose

- **`__init__.py`** : Composes `BondQueriesAndPaymentsMixin` from all query/payment submodules.
- **`_queues.py`** : Caisse/Dispatch queue queries and order line inspection (`BondQueuesMixin`).
- **`_payments_core.py`** : Bon payment listing, method normalization, and payment insertion (`BondPaymentsCoreMixin`).
- **`_payments_edit.py`** : Bon payment updates, deletions, and money adjustments (`BondPaymentsEditMixin`).
- **`_cancel.py`** : Return stock movement logging and unified bon cancellation/deletion (`BondCancelUnifiedMixin`).
