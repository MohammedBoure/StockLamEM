# updater/__init__.py
"""StockLam LAN Auto-Updater package (server config, client download & atomic external swap)."""

from .config import (
    DEFAULT_ASSEMBLY_DIR,
    compute_sha256,
    extract_zip_safely,
    get_env_config,
    get_ok_flag_path,
    get_runtime_data_dir,
    get_stage_dir,
    get_terminal_identity,
    get_update_log_path,
    get_update_server_url,
    get_update_source_dir,
    get_update_storage_dir,
    get_update_token,
    get_updater_dir,
    is_auto_update_enabled,
    is_newer_release,
    is_update_server,
    validate_staged_bundle,
)

__all__ = [
    "DEFAULT_ASSEMBLY_DIR",
    "compute_sha256",
    "extract_zip_safely",
    "get_env_config",
    "get_ok_flag_path",
    "get_runtime_data_dir",
    "get_stage_dir",
    "get_terminal_identity",
    "get_update_log_path",
    "get_update_server_url",
    "get_update_source_dir",
    "get_update_storage_dir",
    "get_update_token",
    "get_updater_dir",
    "is_auto_update_enabled",
    "is_newer_release",
    "is_update_server",
    "validate_staged_bundle",
]
