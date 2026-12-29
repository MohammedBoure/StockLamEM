# Client Manager (`database/client_manager`)

Manages client records, balances, debt analytics, activity summaries, and chronological statements.

## Files and Purpose

- **`__init__.py`** : Composes `ClientManager` from all client mixins.
- **`_crud.py`** : Client CRUD, O(1) unique client code generation, and lookup helpers (`ClientCrudMixin`).
- **`_balances.py`** : Real-time client balance calculations and name search integration (`ClientBalancesMixin`).
- **`_debts.py`** : Debtor client summaries and debt aging queries (`ClientDebtsMixin`).
- **`_ledger.py`** : Chronological client ledger / account statement generation (`ClientLedgerMixin`).
- **`_activity.py`** : Client activity workspace queries across orders, payments, and returns (`ClientActivityMixin`).
