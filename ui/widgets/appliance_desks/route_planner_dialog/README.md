# `ui/widgets/appliance_desks/route_planner_dialog`

Package implementing `RoutePlannerDialog` for Harbin delivery route optimization from Taher Centre Ville, split from the former monolithic `route_planner_dialog.py` (removing unused `QSpinBox` and unused local `QSizePolicy` imports).

## Files
- **`__init__.py`**: Public package facade exporting `RoutePlannerDialog`.
- **`_dialog.py`**: `RoutePlannerDialog` class definition, initialization, live sync fingerprinting/polling, and close/done lifecycle hooks.
- **`_ui.py`**: `_RoutePlannerUiMixin` handling `_init_ui`, card clearing, paid-amount enrichment, period filtering, and `_rebuild_routes`.
- **`_cards.py`**: `_RoutePlannerCardsMixin` handling `_build_be_slip_route_card`, `_send_be_slip_whatsapp`, and `_build_route_card`.
- **`_actions.py`**: `_RoutePlannerActionsMixin` handling driver portal publishing, WhatsApp sharing, route PDF export, and driver assignment.
