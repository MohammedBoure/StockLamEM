# Sales Manager (`database/sales_manager`)

Handles sales invoice queries, wholesale document creation, and sales schema helpers.

## Files and Purpose

- **`__init__.py`** : Composes `SalesManager` from all sales mixins.
- **`_schema_helpers.py`** : POS/sales schema checks, invoice numbering, and linked companion expansion (`SalesSchemaHelpersMixin`).
- **`_wholesale.py`** : B2B wholesale document creation (`DEV`, `BC`, `BL`, `FAC`) (`SalesWholesaleMixin`).
- **`_queries.py`** : Invoice details, sales history, and profit calculation queries (`SalesQueriesMixin`).
