# UI Widgets — Utilisateurs (`ui/widgets/users`)

Dedicated UI module for the **Utilisateurs** navigation bar workspace (`Page 5`, `tab_users`).

## Files and Purpose

- **`__init__.py`**: Package initializer exporting `UserManagementTab`, `UserDialog`, and `SYSTEM_PERMISSIONS`.
- **`user_management_tab.py`**: User account management interface (`UserManagementTab`, loading users asynchronously via `ui.async_loader` after instant shell render) and role/permission matrix dialog (`UserDialog`) covering all modules including `Bureaux Opérationnels` (`10. BUREAUX_WORKFLOW`, including `tab_desk_dispatch_force_auth` for Admin forced physical exit), `Service Après-Vente` (`11. SAV_WORKSPACE`), `Versement` (`12. VERSEMENT`), `Paiement Livraison` (`13. PAIEMENT_LIVRAISON`), and `Trésorerie & Caisse` (`14. TRESORERIE`).
