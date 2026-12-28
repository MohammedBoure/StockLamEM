# tools/release_builder.py
# -*- coding: utf-8 -*-
"""
Release Packager for StockLam LAN Auto-Updater.
Packages dist/<ExeName> (`<ExeName>.exe` + `_internal/`) into a single verified ZIP archive
inside `updates/`, writes `latest.json`, prunes old archives (keeping the last N),
optionally registers the release in MySQL (`App_Releases`), and optionally broadcasts
a UDP update notification to LAN clients.

Usage:
  python tools/release_builder.py --brand stocklam --notes "Fixes & speed" --notify
  python tools/release_builder.py --brand stocklam --bump patch --rebuild --notify
  python tools/release_builder.py --dist-dir dist/StockLam --version 1.11.0 --build 2 --no-db
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import branding
from updater.config import compute_sha256, get_update_source_dir, get_update_storage_dir

# Explicitly excluded names at the root of dist/<ExeName> (NEVER packaged into an update!)
EXCLUDED_ROOT_NAMES = {
    ".env",
    "config.json",
    "user_session.json",
    "app.log",
    "documents",
    "exports",
    "local_settings",
    "updates",
    "update_stage",
}


def _bump_semver(ver: str, part: str) -> str:
    nums = [int(x) for x in re.findall(r"\d+", str(ver or "1.0.0"))]
    while len(nums) < 3:
        nums.append(0)
    major, minor, patch = nums[0], nums[1], nums[2]
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def update_branding_version(
    branding_path: Path,
    new_version: Optional[str] = None,
    new_build: Optional[int] = None,
) -> tuple[str, int]:
    text = branding_path.read_text(encoding="utf-8")
    m_ver = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    m_bld = re.search(r"^APP_BUILD\s*=\s*(\d+)", text, flags=re.MULTILINE)
    cur_ver = m_ver.group(1) if m_ver else str(branding.APP_VERSION)
    cur_bld = int(m_bld.group(1)) if m_bld else int(getattr(branding, "APP_BUILD", 1))

    final_ver = str(new_version or cur_ver).strip()
    final_bld = int(new_build) if new_build is not None else cur_bld

    if m_ver:
        text = re.sub(
            r'^APP_VERSION\s*=\s*"[^"]+"',
            f'APP_VERSION = "{final_ver}"',
            text,
            count=1,
            flags=re.MULTILINE,
        )
    if m_bld:
        text = re.sub(
            r"^APP_BUILD\s*=\s*\d+",
            f"APP_BUILD = {final_bld}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    else:
        text = re.sub(
            r'^(APP_VERSION\s*=\s*"[^"]+")',
            f'\\1\nAPP_BUILD = {final_bld}',
            text,
            count=1,
            flags=re.MULTILINE,
        )
    branding_path.write_text(text, encoding="utf-8")
    return final_ver, final_bld


def _prune_old_zips(storage_dir: Path, exe_stem: str, keep: int = 3) -> list[str]:
    keep = max(1, int(keep))
    pattern = f"{exe_stem}_*_b*.zip"
    candidates = sorted(
        storage_dir.glob(pattern),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed: list[str] = []
    for old_zip in candidates[keep:]:
        try:
            old_zip.unlink()
            removed.append(old_zip.name)
        except OSError:
            pass
    return removed


def package_release(
    *,
    brand_key: str = "stocklam",
    dist_dir: Optional[Path] = None,
    storage_dir: Optional[Path] = None,
    version: Optional[str] = None,
    build_number: Optional[int] = None,
    release_notes: str = "",
    is_mandatory: bool = False,
    published_by: str = "admin",
    keep_releases: int = 3,
    db: Any = None,
    register_db: bool = True,
    notify_lan: bool = False,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """
    Packages ONLY `<ExeName>.exe` and `_internal/` from `dist_dir` into a ZIP archive.
    Returns the complete release manifest dict.
    """
    bkey = branding.normalize_brand_key(brand_key) or "stocklam"
    exe_stem = branding.get_exe_name(bkey)
    exe_filename = f"{exe_stem}.exe"

    src_dist = Path(dist_dir) if dist_dir else get_update_source_dir(exe_stem)
    out_dir = Path(storage_dir) if storage_dir else get_update_storage_dir()
    out_dir.mkdir(parents=True, exist_ok=True)

    exe_path = src_dist / exe_filename
    internal_dir = src_dist / "_internal"
    if not exe_path.is_file():
        raise FileNotFoundError(f"الملف التنفيذي غير موجود: {exe_path}")
    if not internal_dir.is_dir():
        raise FileNotFoundError(f"مجلد _internal غير موجود: {internal_dir}")

    ver = str(version or branding.APP_VERSION).strip()
    bld = int(build_number) if build_number is not None else int(getattr(branding, "APP_BUILD", 1))
    safe_ver = re.sub(r"[^0-9A-Za-z.\-_]", "_", ver)
    zip_filename = f"{exe_stem}_{safe_ver}_b{bld}.zip"
    zip_path = out_dir / zip_filename
    tmp_zip_path = out_dir / f"{zip_filename}.tmp"

    if progress_cb:
        progress_cb(4, f"فحص مسار التجميع: {src_dist}")

    internal_files = [p for p in internal_dir.rglob("*") if p.is_file()]
    total_files = 1 + len(internal_files)
    total_bytes = exe_path.stat().st_size + sum(p.stat().st_size for p in internal_files)
    total_mb = total_bytes / (1024 * 1024)
    done_files = 0
    done_bytes = 0

    if is_cancelled and is_cancelled():
        raise RuntimeError("تم إلغاء عملية التجميع من طرف المستخدم.")

    if progress_cb:
        progress_cb(8, f"بدء التجميع والضغط ({total_files} ملف • {total_mb:.1f} MB)...")

    try:
        with zipfile.ZipFile(tmp_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            # 1. Executable at archive root
            zf.write(exe_path, arcname=exe_filename)
            done_files += 1
            done_bytes += exe_path.stat().st_size
            if progress_cb:
                progress_cb(10, f"تمت إضافة {exe_filename} ({done_bytes / (1024*1024):.1f} / {total_mb:.1f} MB)...")

            # 2. All files inside _internal/ (strictly nothing outside!)
            for fpath in internal_files:
                if is_cancelled and is_cancelled():
                    raise RuntimeError("تم إلغاء عملية التجميع من طرف المستخدم.")
                rel_inside = fpath.relative_to(internal_dir).as_posix()
                arcname = f"_internal/{rel_inside}"
                zf.write(fpath, arcname=arcname)
                done_files += 1
                try:
                    done_bytes += fpath.stat().st_size
                except OSError:
                    pass
                if progress_cb and (done_files % 40 == 0 or done_files == total_files):
                    pct = 10 + int(done_bytes * 70 / max(1, total_bytes))
                    progress_cb(
                        min(80, pct),
                        f"ضغط الملفات ({done_files}/{total_files} • {done_bytes / (1024*1024):.1f}/{total_mb:.1f} MB)...",
                    )
    except Exception:
        if tmp_zip_path.exists():
            try:
                tmp_zip_path.unlink()
            except OSError:
                pass
        raise

    if tmp_zip_path.exists():
        tmp_zip_path.replace(zip_path)

    if progress_cb:
        progress_cb(84, "حساب بصمات التحقق SHA-256 للحزمة والملف التنفيذي...")

    sha256_zip = compute_sha256(zip_path)
    sha256_exe = compute_sha256(exe_path)
    file_size = int(zip_path.stat().st_size)

    manifest: Dict[str, Any] = {
        "release_id": 0,
        "brand_key": bkey,
        "version": ver,
        "build_number": bld,
        "exe_filename": exe_filename,
        "zip_filename": zip_filename,
        "file_size_bytes": file_size,
        "internal_file_count": len(internal_files),
        "sha256_zip": sha256_zip,
        "sha256_exe": sha256_exe,
        "is_mandatory": bool(is_mandatory),
        "release_notes": str(release_notes or "").strip(),
        "published_by": str(published_by or "admin"),
        "published_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "is_active": True,
    }

    if register_db and db is not None:
        if progress_cb:
            progress_cb(91, "تسجيل الإصدار في قاعدة البيانات (App_Releases)...")
        from database.update_manager import register_release
        rid = register_release(db, manifest, published_by=published_by, activate=True)
        if rid:
            manifest["release_id"] = int(rid)

    latest_tmp = out_dir / "latest.json.tmp"
    latest_tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    latest_tmp.replace(out_dir / "latest.json")

    pruned = _prune_old_zips(out_dir, exe_stem, keep=keep_releases)
    manifest["pruned_archives"] = pruned

    # Mirror archive & latest.json into live production folder (E:\StockLam\StockLam\updates) when present
    try:
        import shutil
        from updater.config import DEFAULT_ASSEMBLY_DIR
        live_root = Path(DEFAULT_ASSEMBLY_DIR)
        live_updates = (live_root / "updates").resolve()
        if live_root.is_dir() and live_updates != out_dir.resolve():
            live_updates.mkdir(parents=True, exist_ok=True)
            shutil.copy2(zip_path, live_updates / zip_filename)
            shutil.copy2(out_dir / "latest.json", live_updates / "latest.json")
    except Exception:
        pass

    if notify_lan:
        if progress_cb:
            progress_cb(96, "إرسال إشعار التوزيع التلقائي (UDP Unicast + Broadcast) لكل أجهزة الشبكة...")
        try:
            from api.discovery import broadcast_update_notification
            from updater.config import get_env_config, get_update_target_ips
            cfg = get_env_config()
            api_port = int(cfg.get("INVENTORY_MOBILE_API_PORT") or 8787)
            disc_port = int(cfg.get("INVENTORY_MOBILE_DISCOVERY_PORT") or 8788)
            targets = get_update_target_ips(db=db)
            broadcast_update_notification(
                api_port=api_port,
                version=ver,
                build_number=bld,
                force=bool(is_mandatory),
                discovery_port=disc_port,
                target_ips=targets,
            )
            manifest["notified_targets"] = targets
        except Exception:
            pass

    if progress_cb:
        progress_cb(
            100,
            f"اكتمل التجميع ({file_size / (1024*1024):.1f} MB) وتم النشر — جاري التوزيع التلقائي على الأجهزة!",
        )

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Build & publish a StockLam LAN update ZIP.")
    parser.add_argument("--brand", default="stocklam", help="Brand key (stocklam or modernstock)")
    parser.add_argument("--dist-dir", default=None, help="Override dist/<ExeName> directory")
    parser.add_argument("--storage-dir", default=None, help="Override output updates directory")
    parser.add_argument("--version", default=None, help="Explicit version string (e.g. 1.11.0)")
    parser.add_argument("--build", type=int, default=None, help="Explicit integer build number")
    parser.add_argument("--bump", choices=("patch", "minor", "major"), default=None, help="Bump APP_VERSION in branding.py")
    parser.add_argument("--bump-build", action="store_true", help="Increment APP_BUILD in branding.py")
    parser.add_argument("--rebuild", action="store_true", help="Run pyinstaller.py before packaging")
    parser.add_argument("--notes", default="", help="Release notes")
    parser.add_argument("--mandatory", action="store_true", help="Mark release as mandatory")
    parser.add_argument("--published-by", default="admin", help="Publisher name")
    parser.add_argument("--keep", type=int, default=3, help="Keep last N zip archives")
    parser.add_argument("--no-db", action="store_true", help="Skip registering release in MySQL")
    parser.add_argument("--notify", action="store_true", help="Broadcast UDP update notification on LAN")
    args = parser.parse_args()

    branding_file = PROJECT_ROOT / "branding.py"
    target_ver = args.version
    target_bld = args.build
    if args.bump and not target_ver:
        target_ver = _bump_semver(branding.APP_VERSION, args.bump)
    if args.bump_build and target_bld is None:
        target_bld = int(getattr(branding, "APP_BUILD", 1)) + 1
    if target_ver is not None or target_bld is not None:
        target_ver, target_bld = update_branding_version(branding_file, target_ver, target_bld)
        print(f"Updated branding.py -> APP_VERSION={target_ver}, APP_BUILD={target_bld}")

    if args.rebuild:
        print(f"Rebuilding {args.brand} via pyinstaller.py...")
        subprocess.check_call([sys.executable, str(PROJECT_ROOT / "pyinstaller.py"), args.brand], cwd=str(PROJECT_ROOT))
        if not args.dist_dir:
            args.dist_dir = str(PROJECT_ROOT / "dist" / branding.get_exe_name(args.brand))

    db_obj = None
    if not args.no_db:
        try:
            from database.base import Database
            db_obj = Database()
        except Exception as exc:
            print(f"Warning: DB unavailable, publishing manifest to disk only: {exc}")

    manifest = package_release(
        brand_key=args.brand,
        dist_dir=Path(args.dist_dir) if args.dist_dir else None,
        storage_dir=Path(args.storage_dir) if args.storage_dir else None,
        version=target_ver,
        build_number=target_bld,
        release_notes=args.notes,
        is_mandatory=args.mandatory,
        published_by=args.published_by,
        keep_releases=args.keep,
        db=db_obj,
        register_db=not args.no_db,
        notify_lan=args.notify,
        progress_cb=lambda pct, msg: print(f"[{pct:3d}%] {msg}"),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
