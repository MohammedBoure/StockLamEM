# `ui/widgets/appliance_desks/dispatch_desk_view`

Package implementing `DispatchDeskWidget` (Sortie Magasin / مكتب الإخراج والمخزن), split from the former monolithic `dispatch_desk_view.py`.

## Files
- **`__init__.py`**: Public package facade exporting `DispatchDeskWidget` and `logger`.
- **`_widget.py`**: `DispatchDeskWidget` class definition, `stockDispatched` / `queueUpdated` signals, deferred/async initial loading (`defer_until_visible`, `ensure_initial_loaded`, `attach_loading_bar`), and focus/show hooks.
- **`_ui.py`**: `_DispatchDeskUiMixin` handling `_init_ui` and zero-DB `retranslate_ui`.
- **`_target_pc.py`**: `_DispatchTargetPcMixin` handling async bring-up polling and target-PC state checks (`run_async`), sound chimes, reminders, and order status predicates.
- **`_filters.py`**: `_DispatchFiltersMixin` handling async `refresh_dispatch_queue` (batched transporters, queue, `Return_Bonds` totals, BE slips, entry traces, and target-PC state in one background fetch), type/status counters, and live search/date filtering.
- **`_table.py`**: `_DispatchTableMixin` handling zero-DB `_populate_bons_table` (using cached return totals & BE slips, preserving gas/return tags) and transporter cache application.
- **`_actions.py`**: `_DispatchActionsMixin` handling delivery completion, rescheduling (with admin auth), return-to-shop, async warehouse task banner / entry badge refresh (`run_async`), warehouse slip/entry/exit/route-planner dialogs, and barcode scan launching (including `RT-...` hooks).
