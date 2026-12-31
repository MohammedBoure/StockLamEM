# -*- coding: utf-8 -*-
"""Mobile-first Arabic RTL Driver Dispatch Portal & Admin Live Map package."""

from ._backend import (
    ensure_driver_portal_schema,
    get_lan_ip,
    publish_route_to_board,
    _normalize_phone,
    list_routes_for_driver,
    get_route_by_code,
    mark_route_sheet_printed,
    claim_route_atomic,
    release_route,
    complete_route,
    update_driver_location,
    list_active_driver_locations,
    _hash_driver_pin,
    set_driver_pin,
    verify_driver_pin,
    make_driver_session_token,
    verify_driver_session_token,
    make_admin_session_token,
    verify_admin_session_token,
)
from ._templates import (
    DRIVER_PORTAL_HTML,
    ADMIN_MAP_HTML,
)

__all__ = [
    "ensure_driver_portal_schema",
    "get_lan_ip",
    "publish_route_to_board",
    "_normalize_phone",
    "list_routes_for_driver",
    "get_route_by_code",
    "mark_route_sheet_printed",
    "claim_route_atomic",
    "release_route",
    "complete_route",
    "update_driver_location",
    "list_active_driver_locations",
    "_hash_driver_pin",
    "set_driver_pin",
    "verify_driver_pin",
    "make_driver_session_token",
    "verify_driver_session_token",
    "make_admin_session_token",
    "verify_admin_session_token",
    "DRIVER_PORTAL_HTML",
    "ADMIN_MAP_HTML",
]
