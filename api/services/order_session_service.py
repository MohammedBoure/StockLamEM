"""Services REST pour les sessions de commandes (Bureaux -> Commandes)."""

from __future__ import annotations

from typing import Any, Dict, List


def list_clients(data_manager: Any, search: str = "", limit: int = 50) -> List[Dict[str, Any]]:
    """Retourne les clients actifs filtrés pour l'attribution de session mobile."""
    clients_mgr = getattr(data_manager, "clients", None)
    if clients_mgr is None or not hasattr(clients_mgr, "get_all_clients"):
        return [{"client_id": 1, "full_name": "Client Divers", "phone": "", "price_tier": "Prix_1"}]

    raw = clients_mgr.get_all_clients() or []
    q = str(search or "").strip().lower()
    results: List[Dict[str, Any]] = []
    for c in raw:
        name = str(c.get("Client_Name") or c.get("Full_Name") or "").strip()
        phone = str(c.get("Phone") or "").strip()
        address = str(c.get("Address") or "").strip()
        city = str(c.get("City") or "").strip()
        if q and q not in name.lower() and q not in phone.lower() and q not in address.lower():
            continue
        results.append({
            "client_id": int(c.get("Client_ID") or 0),
            "full_name": name,
            "phone": phone,
            "address": address,
            "city": city,
            "price_tier": str(c.get("Price_Tier") or "Prix_1"),
        })
        if len(results) >= max(1, int(limit or 50)):
            break
    return results


def create_client(
    data_manager: Any,
    name: str,
    phone: str = "",
    address: str = "",
    city: str = "Jijel",
    price_tier: str = "Prix_1",
) -> Dict[str, Any]:
    """Crée rapidement un client en base depuis l'application mobile."""
    clean_name = str(name or "").strip()
    if not clean_name:
        return {"success": False, "message": "Le nom du client est obligatoire."}

    clients_mgr = getattr(data_manager, "clients", None)
    if clients_mgr is None or not hasattr(clients_mgr, "add_client"):
        return {"success": False, "message": "Gestionnaire clients indisponible."}

    clean_phone = str(phone or "").strip() or None
    clean_addr = str(address or "").strip() or None
    clean_city = str(city or "").strip() or "Jijel"
    clean_tier = str(price_tier or "Prix_1").strip() or "Prix_1"

    new_id = clients_mgr.add_client(
        name=clean_name,
        phone=clean_phone,
        address=clean_addr,
        city=clean_city,
        price_tier=clean_tier,
    )
    if not new_id:
        # Check if client already exists by exact name
        existing = list_clients(data_manager, search=clean_name, limit=10)
        for c in existing:
            if c["full_name"].strip().lower() == clean_name.lower():
                return {
                    "success": True,
                    "created": False,
                    "message": f"Client « {clean_name} » déjà existant, sélectionné.",
                    "client": c,
                }
        return {"success": False, "message": "Impossible d'enregistrer le client."}

    return {
        "success": True,
        "created": True,
        "message": f"Client « {clean_name} » créé avec succès.",
        "client": {
            "client_id": int(new_id),
            "full_name": clean_name,
            "phone": clean_phone or "",
            "address": clean_addr or "",
            "city": clean_city,
            "price_tier": clean_tier,
        },
    }


def search_catalog(data_manager: Any, search: str = "", limit: int = 30) -> List[Dict[str, Any]]:
    """Recherche les produits disponibles en stock pour ajout dans une session."""
    serials_mgr = getattr(data_manager, "serials", None)
    if serials_mgr is None or not hasattr(serials_mgr, "get_catalog_with_theoretical_stock"):
        return []

    items = serials_mgr.get_catalog_with_theoretical_stock(only_available=True) or []
    q = str(search or "").strip().lower()
    results: List[Dict[str, Any]] = []
    for p in items:
        phys = int(p.get("Physical_Qty") or p.get("Physical_Stock_Qty") or 0)
        avail = int(p.get("Available_Theoretical_Qty") or 0)
        if phys <= 0 and avail <= 0:
            continue
        name = str(p.get("Product_Name") or "")
        brand = str(p.get("Brand_Mark") or "")
        ref = str(
            p.get("Primary_Ref")
            or p.get("Manuf_Cat_No")
            or p.get("Reference")
            or p.get("Product_Code")
            or ""
        )
        all_refs = str(p.get("All_Refs") or "")
        barcode = str(p.get("Barcode") or "")
        if q:
            haystack = f"{name} {brand} {ref} {all_refs} {barcode}".lower()
            if q not in haystack:
                continue
        results.append({
            "product_id": int(p.get("Product_ID") or 0),
            "product_name": name,
            "brand_mark": brand,
            "ref": ref or barcode or "---",
            "color_finish": str(p.get("Color_Finish") or "Standard"),
            "available_qty": avail,
            "price_1": float(p.get("Price_1_TTC") or p.get("Unit_Price_TTC") or p.get("Selling_Price_1_TTC") or 0),
            "price_2": float(p.get("Price_2_TTC") or p.get("Selling_Price_2_TTC") or 0),
            "price_3": float(p.get("Price_3_TTC") or p.get("Selling_Price_3_TTC") or 0),
            "barcode": barcode,
        })
        if len(results) >= max(1, int(limit or 30)):
            break
    return results
