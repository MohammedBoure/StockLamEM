# SAV Kanban View Package (`ui/widgets/sav/sav_kanban_view/`)

Modularized 4-stage SAV repair dialogs and Kanban board preserving the `sav_kanban_view` public API.

## Files and Purpose

- **`__init__.py`**: Public facade exporting `INPUT_STYLE`, `IrreparableDefectModal`, `SAVReceptionDialog`, and `SAVKanbanWidget`.
- **`_modals.py`**: Shared `INPUT_STYLE`, logger, and `IrreparableDefectModal`.
- **`_reception_dialog.py`**: `SAVReceptionDialog` with Bon Rouge and client bon lookup tables.
- **`_kanban.py`**: `SAVKanbanWidget` 4-column stage board and ticket transitions.
