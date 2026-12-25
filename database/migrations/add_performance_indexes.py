"""
Idempotent migration: add missing high-impact MySQL indexes for order/dispatch/client lookups.

Run standalone with:
    python -m database.migrations.add_performance_indexes
"""
from __future__ import annotations

from typing import List, Tuple

PERFORMANCE_INDEXES: List[Tuple[str, str, str]] = [
    ("sales_orders_theoretical", "idx_sot_status_date", "(`Status`, `Order_Date`)"),
    ("sales_orders_theoretical", "idx_sot_updated_at", "(`Updated_At`)"),
    ("sales_orders_theoretical", "idx_sot_client", "(`Client_ID`)"),
    ("sales_orders_theoretical", "idx_sot_bond_type", "(`Bond_Type`)"),
    ("sales_invoices", "idx_si_order_status", "(`Order_ID`, `Status`)"),
    ("delivery_exit_bonds", "idx_deb_order_status_id", "(`Order_ID`, `Exit_Status`, `Exit_Bond_ID`)"),
    ("delivery_exit_bonds", "idx_deb_order_exit_ts", "(`Order_ID`, `Exit_Status`, `Exit_Timestamp`)"),
    ("clients", "idx_clients_phone", "(`Phone`)"),
    ("clients", "idx_clients_phone2", "(`Phone_2`)"),
]


def apply_performance_indexes(conn) -> List[str]:
    """Create missing indexes safely; returns list of newly created index names."""
    created: List[str] = []
    cur = conn.cursor()
    try:
        for table_name, index_name, cols_sql in PERFORMANCE_INDEXES:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = %s
                  AND INDEX_NAME = %s
                """,
                (table_name, index_name),
            )
            if cur.fetchone()[0] == 0:
                cur.execute(f"CREATE INDEX `{index_name}` ON `{table_name}` {cols_sql}")
                created.append(f"{table_name}.{index_name}")
        if created:
            conn.commit()
    finally:
        cur.close()
    return created


if __name__ == "__main__":
    from database.base.database import Database

    db = Database()
    raw_conn = db.get_raw_connection()
    try:
        added = apply_performance_indexes(raw_conn)
        print(f"Created {len(added)} index(es):", added)
    finally:
        raw_conn.close()
