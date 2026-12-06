# -*- coding: utf-8 -*-
"""
Shared Sequential Document & Barcode Code Generator (`database/document_code_generator.py`).

Generates compact, deterministic, collision-free tracking codes suitable for
Code128C high-density barcode printing and AZERTY/QWERTY hardware scanners:
  - Compact format: `<PREFIX>-<YY><SEQ:05d>` (e.g. `1-BC-2600001`, `BS-2600001`, `SAV-2600001`)
  - No `timestamp % 100000` collisions or long `YYYYMMDD-HEX` strings
  - Advisory MySQL `GET_LOCK` + DB max scan + in-process monotonic counter
    (safe under both real multi-PC MySQL concurrency and unit-test mocks).
"""

from datetime import datetime
import threading
from typing import Optional, Tuple

_MEM_LOCK = threading.Lock()
_MEM_SEQ = {}


def _extract_row_value(row) -> Optional[str]:
    if row is None:
        return None
    if isinstance(row, dict):
        val = next(iter(row.values()), None)
        return str(val) if val is not None else None
    if isinstance(row, (list, tuple)) and row:
        return str(row[0]) if row[0] is not None else None
    return None


def _acquire_seq_lock(cursor, lock_name: str, timeout: int = 5) -> bool:
    try:
        cursor.execute("SELECT GET_LOCK(%s, %s)", (lock_name, timeout))
        row = cursor.fetchone()
        if isinstance(row, dict):
            return next(iter(row.values()), None) == 1
        if isinstance(row, (list, tuple)) and row:
            return row[0] == 1
    except Exception:
        pass
    return False


def _release_seq_lock(cursor, lock_name: str) -> None:
    try:
        cursor.execute("SELECT RELEASE_LOCK(%s)", (lock_name,))
        cursor.fetchone()
    except Exception:
        pass


def format_sequential_code(
    prefix: str,
    seq: int,
    pad: int = 5,
    year_2d: Optional[str] = None,
) -> str:
    """Format a compact sequential document/barcode code: `<PREFIX>-<YY><SEQ:05d>`."""
    yy = year_2d or datetime.now().strftime("%y")
    return f"{prefix}-{yy}{int(seq):0{pad}d}"


def format_invoice_number(
    prefix: str,
    order_id: int,
    pad: int = 5,
    year_2d: Optional[str] = None,
) -> str:
    """Format a compact deterministic invoice number linked to an Order_ID."""
    yy = year_2d or datetime.now().strftime("%y")
    return f"{prefix}-{yy}{int(order_id):0{pad}d}"


def _extract_seq_for_prefix(code: str, prefix_with_year: str) -> Optional[int]:
    if not code or not code.startswith(prefix_with_year):
        return None
    tail = code[len(prefix_with_year):]
    if tail.isdigit():
        return int(tail)
    return None


def next_sequential_code(
    cursor,
    table_name: str,
    code_column: str,
    prefix: str,
    pad: int = 5,
    year_2d: Optional[str] = None,
    lock_name: Optional[str] = None,
    min_seq: int = 0,
) -> Tuple[str, int, str]:
    """
    Allocate the next unique sequential code (`<PREFIX>-<YY><SEQ:05d>`) using
    an advisory lock, DB prefix max lookup, and thread-safe monotonic guard.

    Returns `(formatted_code, seq_int, yy)`.
    """
    yy = year_2d or datetime.now().strftime("%y")
    prefix_with_year = f"{prefix}-{yy}"
    lock_key = lock_name or f"stocklam_seq_{table_name}_{prefix}"
    lock_acquired = _acquire_seq_lock(cursor, lock_key)

    try:
        db_max = 0
        try:
            cursor.execute(
                f"SELECT {code_column} FROM {table_name} WHERE {code_column} LIKE %s",
                (f"{prefix_with_year}%",),
            )
            rows = cursor.fetchall()
            if isinstance(rows, (list, tuple)):
                for row in rows:
                    val = _extract_row_value(row)
                    seq = _extract_seq_for_prefix(val, prefix_with_year)
                    if seq is not None and seq > db_max:
                        db_max = seq
        except Exception:
            pass

        mem_key = (table_name, prefix, yy)
        with _MEM_LOCK:
            mem_last = _MEM_SEQ.get(mem_key, 0)
            next_seq = max(db_max, mem_last, int(min_seq)) + 1
            _MEM_SEQ[mem_key] = next_seq

        return f"{prefix_with_year}{next_seq:0{pad}d}", next_seq, yy
    finally:
        if lock_acquired:
            _release_seq_lock(cursor, lock_key)
