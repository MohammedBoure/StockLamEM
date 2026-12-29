# `ui/widgets/appliance_desks/dispatch_desk_view`

Package implementing `DispatchDeskWidget` (Sortie Magasin / مكتب الإخراج والمخزن), split from the former monolithic `dispatch_desk_view.py`.

## Files
- **`__init__.py`**: Public package facade exporting `DispatchDeskWidget` and `logger`.
- **`_widget.py`**: `DispatchDeskWidget` class definition, `stockDispatched` signal, initialization, and focus/show hooks.
- **`_ui.py`**: `_DispatchDeskUiMixin` handling `_init_ui` and `retranslate_ui`.
- **`_target_pc.py`**: `_DispatchTargetPcMixin` handling bring-up polling, target-PC identity/toggle, sound chimes, reminders, and order status predicates.
- **`_filters.py`**: `_DispatchFiltersMixin` handling `refresh_dispatch_queue`, type/status counters, and live search/date filtering.
- **`_table.py`**: `_DispatchTableMixin` handling `_populate_bons_table` and transporter cache loading.
- **`_actions.py`**: `_DispatchActionsMixin` handling delivery completion, rescheduling (with admin auth), return-to-shop, warehouse task/slip/entry/exit/route-planner dialogs, and barcode scan launching.
