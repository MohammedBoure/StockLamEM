# Treasury Manager (`database/treasury_manager`)

Manages multi-account treasury balances (`Cash`, `BaridiMob`, `TPE`, `CCP`) and unified financial movements.

## Files and Purpose

- **`__init__.py`** : Composes `TreasuryManager` and re-exports treasury constants/helpers.
- **`_common.py`** : Canonical payment methods, account defaults, categories, and formatting helpers.
- **`_accounts.py`** : Treasury account CRUD and setup (`TreasuryAccountsMixin`).
- **`_movements.py`** : Manual entries, exits, internal transfers, and cancellations (`TreasuryMovementsMixin`).
- **`_snapshot.py`** : Real-time multi-account balance snapshots and aggregation queries (`TreasurySnapshotMixin`).
