# LAN Auto-Updater (`updater/`)

Client-side and shared helpers for StockLam's LAN auto-update system (server packaging lives in `tools/release_builder.py` and `PUBLISH_UPDATE.bat`).

## Files

- **`__init__.py`**: Public package exports for updater configuration, hashing, safe extraction, and version helpers.
- **`config.py`**: Environment configuration loader with zero-config `DB_HOST` role auto-detection (loopback = update server, remote IP = auto-update client, with explicit `IS_UPDATE_SERVER` / `AUTO_UPDATE_ENABLED` overrides), token/URL/directory helpers, client target IP discovery, semver/build comparison, SHA-256 verification, and Zip-Slip-protected bundle extraction (`extract_zip_safely`, `validate_staged_bundle`).
- **`client_updater.py`**: Background update check/download worker (`UpdateDownloadWorker`), server heartbeat/status reporting, post-update health/rollback flag handling (`ClientUpdateController`), and launcher for the external PowerShell updater.
- **`startup_update_dialog.py`**: Minimal Qt dialog shown at application launch when a newer release is available on the LAN update server.
- **`apply_update.ps1`**: External Windows PowerShell 5.1+ atomic swap script replacing `<ExeName>.exe` and `_internal/` with rollback support while preserving `.env` and user data.
