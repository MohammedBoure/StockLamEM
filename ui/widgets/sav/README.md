# UI Widgets — Service Après-Vente (`ui/widgets/sav`)

Dedicated UI module for the **SAV** navigation bar workspace (`Page 15`, `nav_sav`).

## Files and Purpose

- **`__init__.py`**: Package initializer exporting `SAVWorkspaceTab`, `SAVKanbanWidget`, `SAVReceptionDialog`, and `IrreparableDefectModal`.
- **`sav_workspace_view/`**: Modular SAV & Repairs workspace package (`_dialogs.py`, `_actions.py`, `_workspace.py`) exposing `SAVWorkspaceTab`, `SAVReceptionResolutionDialog`, `ActionCellWidget`, and `TABLE_STYLE`.
- **`sav_kanban_view/`**: Modular 4-stage SAV workflow dialogs and Kanban board package (`_modals.py`, `_reception_dialog.py`, `_kanban.py`) exposing `SAVKanbanWidget`, `SAVReceptionDialog`, `IrreparableDefectModal`, and `INPUT_STYLE`.
