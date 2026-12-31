# SAV Workspace Package (`ui/widgets/sav/sav_workspace_view/`)

Modularized dedicated SAV workspace preserving the `ui.widgets.sav.sav_workspace_view` public API.

## Files and Purpose

- **`__init__.py`**: Public facade exporting `TABLE_STYLE`, `SAVReceptionResolutionDialog`, `ActionCellWidget`, and `SAVWorkspaceTab`.
- **`_dialogs.py`**: Shared `TABLE_STYLE`, `SAVReceptionResolutionDialog`, and `ActionCellWidget`.
- **`_actions.py`**: `SAVWorkspaceActionsMixin` (intake, resolution, atelier dispatch/return, client delivery, irreparable credit, PDF export, details).
- **`_workspace.py`**: `SAVWorkspaceTab` UI, RBAC gating, lazy stage tabs (tabs 1..5 built on first click), async `refresh_tickets` (`run_async` + `attach_loading_bar`), live filtering, and table population.
