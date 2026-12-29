# Schema Initializer (`database/base/schema_initializer`)

Splits database DDL definitions, indexes, granular permissions, and the initialization mixin into cohesive modules.

## Files and Purpose

- **`__init__.py`** : Re-exports `_ALL_PERMISSIONS`, `SCHEMA_QUERIES`, `INDEX_QUERIES`, and `SchemaInitializerMixin`.
- **`_permissions.py`** : Full `_ALL_PERMISSIONS` registry for role and sidebar access control.
- **`_tables_core.py`** : `CORE_SCHEMA_QUERIES` — users, settings, master data, procurement, reception, inventory, and counting tables.
- **`_tables_workflow.py`** : `WORKFLOW_SCHEMA_QUERIES` — sales, POS, clients, appliance-store bonds, dispatch, wallets, SAV, and audit tables.
- **`_indexes.py`** : `INDEX_QUERIES` — secondary and unique index creation DDL.
- **`_mixin.py`** : `SchemaInitializerMixin` (`_create_default_admin`, `_initialize_schema`) combining `CORE_SCHEMA_QUERIES + WORKFLOW_SCHEMA_QUERIES`.
