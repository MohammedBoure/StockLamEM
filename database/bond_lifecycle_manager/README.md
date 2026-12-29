# Bond Lifecycle Manager (`database/bond_lifecycle_manager`)

Orchestrates the full multi-desk appliance-store bond lifecycle (Order Desk, Caisse, Dispatch/Exit, Client Wallet, History, and Payments).

## Files and Purpose

- **`__init__.py`** : Composes `BondLifecycleManager` from all mixins and exports `StateCollisionException`, `SplitPaymentMismatchException`, `SecurityViolationException`, `_verify_password_secret`, and `logger`.
- **`_common.py`** : Shared exception classes, secret verification helper, schema helpers, and logger.
- **`_order_desk.py`** : Order Desk bond creation, drafting, edits, and listing (`BondOrderDeskMixin`).
- **`_history.py`** : Immutable bond history logging and query helpers (`BondHistoryMixin`).
- **`_wallet.py`** : Real/virtual client wallet balance tracking and atomic debit/credit helpers (`BondWalletMixin`).
- **`_caisse/`** : Sub-package handling Caisse settlements, bond conversions, credit authorization, COD, and cancellations.
- **`_dispatch/`** : Sub-package handling Dispatch Exit Bonds, serial scans, transporters, returns, and delivery tracking.
- **`_queries_payments/`** : Sub-package handling desk queue queries, bon payment CRUD, money adjustments, and unified cancellation.
