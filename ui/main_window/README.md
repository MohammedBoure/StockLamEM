# Main Window Package (`ui/main_window/`)

Modularized main application window preserving the `ui.main_window` public API (`MainWindow`, patchable `AutoBackupWorker`).

## Files and Purpose

- **`__init__.py`**: Public facade exporting `MainWindow` and `AutoBackupWorker` (keeps `patch("ui.main_window.AutoBackupWorker")` intact).
- **`_window.py`**: Core `MainWindow` lifecycle, startup initialization, backup status pill, client updater hook, stylesheet loading, logout, and close handling.
- **`_sidebar.py`**: `MainWindowSidebarMixin` building the collapsible sidebar, header layout, compact toggle animation, and live RTL/LTR retranslation.
- **`_navigation.py`**: `MainWindowNavigationMixin` handling RBAC permission checks, lazy page instantiation, sidebar/legacy page routing, and cross-page navigation helpers.
