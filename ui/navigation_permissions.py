"""Backward-compatible navigation permission checks.

The target application historically stored detailed feature permissions without
always storing the corresponding navigation permission. These helpers preserve
access to an existing feature while still respecting an explicit navigation
deny.
"""

import json


NAVIGATION_PERMISSION_FALLBACKS = {
    "nav_dashboard": (
        "tab_dash_overview",
        "tab_dash_alerts",
    ),
    "nav_data": (
        "tab_data_products",
        "tab_data_families",
        "tab_data_suppliers",
        "tab_data_manufacturers",
        "tab_data_transporters",
        "tab_clients",
    ),
    "nav_clients": (
        "tab_clients",
        "act_add_client",
        "act_edit_client",
        "act_delete_client",
    ),
    "nav_procurement": (
        "tab_proc_reception",
        "tab_proc_reclamation",
    ),
    "nav_inventory": ("tab_inv_list",),
    "nav_inventaire": (
        "act_inventory_create",
        "act_inventory_scan",
        "act_inventory_apply",
        "act_inventory_cancel",
        "act_inventory_export",
    ),
    "nav_services": ("nav_market",),
    "nav_history": ("tab_inv_history",),
    "nav_pos": (
        "nav_sales",
        "act_create_sale",
        "act_validate_sale",
        "act_pos_open_session",
    ),
    "nav_wholesale": (
        "tab_wholesale_sales",
        "act_wholesale_create",
        "act_wholesale_validate",
        "nav_sales",
    ),
    "nav_sales_history": (
        "tab_sales_invoices",
        "tab_sales_returns",
        "tab_sales_payments",
        "nav_sales",
    ),
    "nav_debts": (
        "debts_management:view",
        "debts_management:settle",
        "tab_sales_payments",
        "nav_sales",
    ),
    "nav_sales": (
        "nav_pos",
        "nav_wholesale",
        "nav_sales_history",
        "nav_debts",
        "debts_management:view",
        "debts_management:settle",
        "tab_wholesale_sales",
        "tab_sales_invoices",
        "tab_sales_returns",
        "tab_sales_payments",
        "act_create_sale",
        "act_validate_sale",
        "act_sale_without_client",
        "act_return_sale",
        "act_cancel_sale",
        "act_edit_sale",
        "act_pos_open_session",
        "act_pos_close_session",
        "act_edit_closed_cash_session",
        "act_pos_multi_payment",
        "act_pos_credit_sale",
        "act_pos_hold_sale",
        "act_pos_resume_sale",
        "act_pos_quote",
        "act_pos_discount",
        "act_pos_price_override",
        "act_pos_return",
        "act_pos_return_without_invoice",
        "act_pos_refund",
        "act_pos_exchange",
        "act_pos_cash_movement",
        "act_pos_reopen_session",
        "act_pos_view_profit",
        "act_pos_reprint_invoice",
        "act_pos_manage_promotions",
        "act_pos_manage_loyalty",
        "act_pos_audit",
    ),
    "nav_settings": (
        "tab_config",
        "tab_auto_backup",
        "tab_set_db",
        "tab_set_printer",
        "tab_set_system",
        "tab_system_logs",
        "tab_set_pdf",
    ),
    "nav_appliance_workflow": (
        "tab_desk_order",
        "tab_desk_caisse",
        "tab_desk_dispatch",
    ),
    "nav_facilite": (
        "tab_desk_facilite",
        "tab_desk_order",
        "tab_desk_caisse",
    ),
    "nav_facturation": (
        "nav_bons",
        "tab_desk_caisse",
        "tab_desk_order",
        "nav_clients",
    ),
    "nav_employee_points": (
        "nav_users",
        "nav_bons",
        "nav_dashboard",
        "nav_settings",
    ),
    "nav_drh": (
        "nav_users",
        "nav_bons",
        "nav_dashboard",
        "nav_settings",
    ),
    "nav_sav": (
        "tab_sav_all",
        "tab_sav_received",
        "tab_sav_atelier",
        "tab_sav_returned",
        "tab_sav_closed",
        "tab_sav_irreparable",
        "tab_desk_sav",
    ),
    "nav_bons": (
        "nav_versement",
        "nav_paiement_livraison",
        "nav_credit",
        "tab_clients",
        "tab_desk_caisse",
        "tab_desk_dispatch",
        "CREDIT_INITIATE",
        "CREDIT_ADMIN_AUTHORIZE",
    ),
    "nav_versement": (
        "tab_clients",
        "tab_desk_caisse",
    ),
    "nav_paiement_livraison": (
        "tab_desk_caisse",
        "tab_desk_dispatch",
    ),
    "nav_credit": (
        "tab_desk_caisse",
        "CREDIT_INITIATE",
        "CREDIT_ADMIN_AUTHORIZE",
    ),
    "nav_treasury": (
        "tab_treasury_journal",
        "tab_treasury_balances",
        "tab_desk_caisse",
    ),
    "nav_decharges": (
        "nav_treasury",
        "tab_treasury_journal",
        "tab_desk_caisse",
    ),
}


def _permissions(user):
    if not isinstance(user, dict):
        return {}

    permissions = user.get("Permissions", {})
    if isinstance(permissions, str):
        try:
            permissions = json.loads(permissions)
        except (TypeError, json.JSONDecodeError):
            return {}
    return permissions


def _permission_state(user, permission):
    permissions = _permissions(user)
    if isinstance(permissions, dict):
        if permission not in permissions:
            return False, False
        value = permissions.get(permission)
        if isinstance(value, str):
            value = value.strip().lower() not in {"", "0", "false", "no", "none", "null"}
        return True, bool(value)

    if isinstance(permissions, list):
        return permission in permissions, permission in permissions

    return False, False


def has_permission(user, permission):
    """Return an explicit permission strictly from the user's Permissions data.

    Role names (Admin, Manager, Technician) do not grant implicit permissions;
    every permission must be explicitly enabled in ``user["Permissions"]``.
    """
    present, granted = _permission_state(user, permission)
    if present:
        return granted

    return False


def has_navigation_permission(user, permission):
    """Return navigation access without overriding an explicit deny."""
    present, granted = _permission_state(user, permission)
    if present:
        return granted

    if any(
        has_permission(user, fallback)
        for fallback in NAVIGATION_PERMISSION_FALLBACKS.get(permission, ())
    ):
        return True

    return has_permission(user, permission)


def can_view_purchase_price(user) -> bool:
    """Return True strictly for Admin or Stock users (or explicit act_view_purchase_price permission)."""
    if not isinstance(user, dict):
        return False
    username = str(user.get("Username") or user.get("username") or "").strip().lower()
    role = str(user.get("Role") or user.get("role") or "").strip().lower()
    if username in ("admin", "stock"):
        return True
    if role in (
        "admin",
        "administrateur",
        "stock",
        "stockiste",
        "magasinier",
        "gestionnaire stock",
    ):
        return True
    return bool(has_permission(user, "act_view_purchase_price"))
