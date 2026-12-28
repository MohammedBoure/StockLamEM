# database/update_manager.py
# -*- coding: utf-8 -*-
"""Database manager for LAN Auto-Update releases (`App_Releases`) and terminal tracking (`Client_Terminals`)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

from updater.config import get_update_storage_dir

logger = logging.getLogger("StockLam.UpdateManager")


def ensure_update_schema(db: Any) -> bool:
    """Idempotently create App_Releases and Client_Terminals tables."""
    if db is None or not hasattr(db, "get_db_connection"):
        return False
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS App_Releases (
                    Release_ID INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                    Brand_Key VARCHAR(40) NOT NULL DEFAULT 'stocklam',
                    Version VARCHAR(40) NOT NULL,
                    Build_Number INT NOT NULL DEFAULT 1,
                    Exe_Filename VARCHAR(120) NOT NULL DEFAULT 'StockLam.exe',
                    Zip_Filename VARCHAR(255) NOT NULL,
                    File_Size_Bytes BIGINT UNSIGNED NOT NULL DEFAULT 0,
                    Internal_File_Count INT UNSIGNED NOT NULL DEFAULT 0,
                    SHA256_Zip CHAR(64) NOT NULL,
                    SHA256_Exe CHAR(64) NOT NULL,
                    Is_Mandatory TINYINT(1) NOT NULL DEFAULT 0,
                    Release_Notes TEXT NULL,
                    Published_By VARCHAR(120) NULL,
                    Published_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    Is_Active TINYINT(1) NOT NULL DEFAULT 0,
                    UNIQUE KEY uq_brand_ver_build (Brand_Key, Version, Build_Number),
                    INDEX idx_active_brand (Brand_Key, Is_Active)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Client_Terminals (
                    Terminal_Code VARCHAR(80) NOT NULL PRIMARY KEY,
                    Terminal_Name VARCHAR(140) NOT NULL,
                    Brand_Key VARCHAR(40) NOT NULL DEFAULT 'stocklam',
                    IP_Address VARCHAR(64) NULL,
                    Current_Version VARCHAR(40) NULL,
                    Current_Build INT NOT NULL DEFAULT 0,
                    Update_Status VARCHAR(40) NOT NULL DEFAULT 'UP_TO_DATE',
                    Progress_Pct INT NOT NULL DEFAULT 0,
                    Last_Error TEXT NULL,
                    Force_Update_Flag TINYINT(1) NOT NULL DEFAULT 0,
                    Last_Seen_At DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    Last_Updated_At DATETIME NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
            conn.commit()
            cur.close()
        return True
    except Exception as exc:
        logger.warning("Could not ensure update schema: %s", exc)
        return False


def _row_to_manifest(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "release_id": int(row.get("Release_ID") or 0),
        "brand_key": str(row.get("Brand_Key") or "stocklam"),
        "version": str(row.get("Version") or "0.0.0"),
        "build_number": int(row.get("Build_Number") or 0),
        "exe_filename": str(row.get("Exe_Filename") or "StockLam.exe"),
        "zip_filename": str(row.get("Zip_Filename") or ""),
        "file_size_bytes": int(row.get("File_Size_Bytes") or 0),
        "internal_file_count": int(row.get("Internal_File_Count") or 0),
        "sha256_zip": str(row.get("SHA256_Zip") or ""),
        "sha256_exe": str(row.get("SHA256_Exe") or ""),
        "is_mandatory": bool(int(row.get("Is_Mandatory") or 0)),
        "release_notes": str(row.get("Release_Notes") or ""),
        "published_by": str(row.get("Published_By") or ""),
        "published_at": str(row.get("Published_At") or ""),
        "is_active": bool(int(row.get("Is_Active") or 0)),
    }


def load_latest_manifest_from_disk(storage_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    base = Path(storage_dir) if storage_dir else get_update_storage_dir()
    mf = base / "latest.json"
    if not mf.is_file():
        return None
    try:
        data = json.loads(mf.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception as exc:
        logger.warning("Failed to read latest.json: %s", exc)
        return None


def register_release(
    db: Any,
    manifest: Dict[str, Any],
    published_by: str = "admin",
    activate: bool = True,
) -> Optional[int]:
    if not ensure_update_schema(db):
        return None
    brand = str(manifest.get("brand_key") or "stocklam").lower()
    ver = str(manifest.get("version") or "0.0.0")
    build = int(manifest.get("build_number") or 1)
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        if activate:
            cur.execute("UPDATE App_Releases SET Is_Active = 0 WHERE Brand_Key = %s", (brand,))
        cur.execute(
            """
            INSERT INTO App_Releases (
                Brand_Key, Version, Build_Number, Exe_Filename, Zip_Filename,
                File_Size_Bytes, Internal_File_Count, SHA256_Zip, SHA256_Exe,
                Is_Mandatory, Release_Notes, Published_By, Is_Active
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                Exe_Filename = VALUES(Exe_Filename),
                Zip_Filename = VALUES(Zip_Filename),
                File_Size_Bytes = VALUES(File_Size_Bytes),
                Internal_File_Count = VALUES(Internal_File_Count),
                SHA256_Zip = VALUES(SHA256_Zip),
                SHA256_Exe = VALUES(SHA256_Exe),
                Is_Mandatory = VALUES(Is_Mandatory),
                Release_Notes = VALUES(Release_Notes),
                Published_By = VALUES(Published_By),
                Published_At = NOW(),
                Is_Active = VALUES(Is_Active)
            """,
            (
                brand,
                ver,
                build,
                str(manifest.get("exe_filename") or "StockLam.exe"),
                str(manifest.get("zip_filename") or ""),
                int(manifest.get("file_size_bytes") or 0),
                int(manifest.get("internal_file_count") or 0),
                str(manifest.get("sha256_zip") or ""),
                str(manifest.get("sha256_exe") or ""),
                1 if manifest.get("is_mandatory") else 0,
                str(manifest.get("release_notes") or ""),
                str(published_by or "admin"),
                1 if activate else 0,
            ),
        )
        cur.execute(
            "SELECT Release_ID FROM App_Releases WHERE Brand_Key=%s AND Version=%s AND Build_Number=%s LIMIT 1",
            (brand, ver, build),
        )
        row = cur.fetchone()
        rid = int(row[0]) if row else None
        conn.commit()
        cur.close()
        return rid


def get_active_release(
    db: Any = None,
    brand_key: Optional[str] = "stocklam",
    storage_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    brand = (brand_key or "stocklam").lower()
    if db is not None and ensure_update_schema(db):
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                cur.execute(
                    """
                    SELECT * FROM App_Releases
                    WHERE Brand_Key = %s AND Is_Active = 1
                    ORDER BY Build_Number DESC, Release_ID DESC
                    LIMIT 1
                    """,
                    (brand,),
                )
                row = cur.fetchone()
                cur.close()
                if row:
                    return _row_to_manifest(row)
        except Exception as exc:
            logger.warning("Failed fetching active release from DB: %s", exc)
    disk = load_latest_manifest_from_disk(storage_dir)
    if disk and str(disk.get("brand_key") or "stocklam").lower() == brand:
        return disk
    return disk


def list_releases(db: Any, brand_key: Optional[str] = "stocklam", limit: int = 20) -> List[Dict[str, Any]]:
    if not ensure_update_schema(db):
        return []
    brand = (brand_key or "stocklam").lower()
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """
            SELECT * FROM App_Releases
            WHERE Brand_Key = %s
            ORDER BY Is_Active DESC, Build_Number DESC, Release_ID DESC
            LIMIT %s
            """,
            (brand, int(limit)),
        )
        rows = cur.fetchall() or []
        cur.close()
        return [_row_to_manifest(r) for r in rows]


def activate_release(
    db: Any,
    release_id: int,
    storage_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Activates a chosen release (for rollback or switching) and refreshes latest.json."""
    if not ensure_update_schema(db):
        return None
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM App_Releases WHERE Release_ID = %s LIMIT 1", (int(release_id),))
        target = cur.fetchone()
        if not target:
            cur.close()
            return None
        brand = str(target.get("Brand_Key") or "stocklam").lower()
        cur.execute("UPDATE App_Releases SET Is_Active = 0 WHERE Brand_Key = %s", (brand,))
        cur.execute("UPDATE App_Releases SET Is_Active = 1 WHERE Release_ID = %s", (int(release_id),))
        conn.commit()
        cur.close()
    target["Is_Active"] = 1
    manifest = _row_to_manifest(target)
    base = Path(storage_dir) if storage_dir else get_update_storage_dir()
    base.mkdir(parents=True, exist_ok=True)
    tmp = base / "latest.json.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(base / "latest.json")
    return manifest


def get_release_by_id_or_version(
    db: Any,
    identifier: str,
    storage_dir: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    raw = str(identifier or "").strip()
    if not raw:
        return None
    if db is not None and ensure_update_schema(db):
        try:
            with db.get_db_connection() as conn:
                cur = conn.cursor(dictionary=True)
                if raw.isdigit():
                    cur.execute("SELECT * FROM App_Releases WHERE Release_ID = %s LIMIT 1", (int(raw),))
                else:
                    cur.execute(
                        "SELECT * FROM App_Releases WHERE Version = %s ORDER BY Is_Active DESC, Build_Number DESC LIMIT 1",
                        (raw,),
                    )
                row = cur.fetchone()
                cur.close()
                if row:
                    return _row_to_manifest(row)
        except Exception as exc:
            logger.warning("Failed lookup release %s: %s", raw, exc)
    disk = load_latest_manifest_from_disk(storage_dir)
    if disk:
        if raw == "latest" or str(disk.get("release_id")) == raw or str(disk.get("version")) == raw:
            return disk
    return None


def report_terminal_status(
    db: Any,
    *,
    terminal_code: str,
    terminal_name: str = "",
    brand_key: str = "stocklam",
    ip_address: str = "",
    current_version: str = "",
    current_build: int = 0,
    update_status: str = "UP_TO_DATE",
    progress_pct: int = 0,
    last_error: str = "",
    clear_force_flag: bool = False,
) -> bool:
    if not ensure_update_schema(db):
        return False
    code = str(terminal_code or "").strip()[:80]
    if not code:
        return False
    name = str(terminal_name or code).strip()[:140]
    st = str(update_status or "UP_TO_DATE").strip().upper()[:40]
    pct = max(0, min(100, int(progress_pct or 0)))
    err_txt = str(last_error or "").strip()[:1000]
    mark_updated = st in ("UPDATED", "UP_TO_DATE")
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO Client_Terminals (
                Terminal_Code, Terminal_Name, Brand_Key, IP_Address,
                Current_Version, Current_Build, Update_Status, Progress_Pct,
                Last_Error, Force_Update_Flag, Last_Seen_At, Last_Updated_At
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 0, NOW(), CASE WHEN %s THEN NOW() ELSE NULL END)
            ON DUPLICATE KEY UPDATE
                Terminal_Name = VALUES(Terminal_Name),
                Brand_Key = VALUES(Brand_Key),
                IP_Address = COALESCE(NULLIF(VALUES(IP_Address), ''), IP_Address),
                Current_Version = COALESCE(NULLIF(VALUES(Current_Version), ''), Current_Version),
                Current_Build = IF(VALUES(Current_Build) > 0, VALUES(Current_Build), Current_Build),
                Update_Status = VALUES(Update_Status),
                Progress_Pct = VALUES(Progress_Pct),
                Last_Error = VALUES(Last_Error),
                Force_Update_Flag = IF(%s, 0, Force_Update_Flag),
                Last_Seen_At = NOW(),
                Last_Updated_At = IF(%s, NOW(), Last_Updated_At)
            """,
            (
                code,
                name,
                str(brand_key or "stocklam").lower(),
                str(ip_address or "")[:64],
                str(current_version or "")[:40],
                int(current_build or 0),
                st,
                pct,
                err_txt,
                1 if mark_updated else 0,
                1 if clear_force_flag else 0,
                1 if mark_updated else 0,
            ),
        )
        conn.commit()
        cur.close()
    return True


def list_terminals(db: Any) -> List[Dict[str, Any]]:
    if not ensure_update_schema(db):
        return []
    with db.get_db_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM Client_Terminals ORDER BY Last_Seen_At DESC, Terminal_Code ASC")
        rows = cur.fetchall() or []
        cur.close()
        return rows


def get_terminal_force_flag(db: Any, terminal_code: str) -> bool:
    if not terminal_code or not ensure_update_schema(db):
        return False
    try:
        with db.get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COALESCE(Force_Update_Flag, 0) FROM Client_Terminals WHERE Terminal_Code = %s LIMIT 1",
                (str(terminal_code).strip(),),
            )
            row = cur.fetchone()
            cur.close()
            return bool(row and int(row[0] or 0) == 1)
    except Exception:
        return False


def request_force_push_all(db: Any, brand_key: str = "stocklam") -> int:
    if not ensure_update_schema(db):
        return 0
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE Client_Terminals
            SET Force_Update_Flag = 1
            WHERE Brand_Key = %s
            """,
            (str(brand_key or "stocklam").lower(),),
        )
        affected = int(cur.rowcount or 0)
        conn.commit()
        cur.close()
        return affected
