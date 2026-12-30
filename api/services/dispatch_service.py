# api/services/dispatch_service.py
"""Safe dispatch service for stock consumption, location transfers, and bulk operations with FEFO guarantees."""

import logging
from typing import Any, Dict, List, Optional
from .fefo_service import evaluate_fefo_compliance, sort_batches_by_fefo


def safe_consume(
    data_manager: Any,
    batch_id: int,
    qty: int = 1,
    user_id: Optional[int] = None,
    allow_fefo_override: bool = False,
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    """Exécute une consommation directe sécurisée avec contrôle FEFO strict et traçabilité utilisateur.
    
    Si un lot plus ancien existe pour le même produit et que 'allow_fefo_override' est False,
    l'opération est bloquée avec une alerte FEFO détaillée pour validation de l'opérateur.
    """
    if qty <= 0:
        return {"success": False, "message": "La quantité à consommer doit être supérieure à zéro."}

    try:
        all_batches = data_manager.batches.get_all_batches_with_details(include_zero_stock=True)
    except Exception as e:
        return {"success": False, "message": f"Erreur de lecture de l'inventaire: {e}"}

    # Rechercher le lot cible
    current_batch = next((b for b in all_batches if b.get("Batch_ID") == batch_id), None)
    if not current_batch:
        return {"success": False, "message": f"Lot ID {batch_id} introuvable."}

    current_qty = float(current_batch.get("Quantity_Current") or 0)
    if current_qty < qty:
        return {
            "success": False,
            "message": f"Quantité insuffisante en stock ({int(current_qty)} disponible(s), {qty} demandée(s)).",
            "available_qty": current_qty,
        }

    # Vérification FEFO
    product_id = current_batch.get("Product_ID")
    all_product_batches = [
        b for b in all_batches 
        if str(b.get("Product_ID")) == str(product_id) and float(b.get("Quantity_Current") or 0) > 0
    ]

    is_compliant, recommended_batch, is_violation = evaluate_fefo_compliance(
        all_product_batches, current_batch
    )

    if is_violation and not allow_fefo_override:
        rec_lot = recommended_batch.get("Lot_Number") if recommended_batch else "Inconnu"
        rec_exp = str(recommended_batch.get("Expiry_Date") or "")[:10] if recommended_batch else "-"
        curr_lot = current_batch.get("Lot_Number") or "Inconnu"
        curr_exp = str(current_batch.get("Expiry_Date") or "")[:10]

        sorted_list = sort_batches_by_fefo(all_product_batches)
        formatted_list = [
            {
                "Batch_ID": b.get("Batch_ID"),
                "Lot_Number": b.get("Lot_Number"),
                "Expiry_Date": str(b.get("Expiry_Date") or "")[:10],
                "Quantity_Current": float(b.get("Quantity_Current") or 0),
                "Location_Name": b.get("Location_Name", "---"),
                "is_recommended": (b.get("Batch_ID") == (recommended_batch.get("Batch_ID") if recommended_batch else None)),
            }
            for b in sorted_list
        ]

        return {
            "success": False,
            "fefo_violation": True,
            "message": (
                f"Alerte FEFO : Le lot '{rec_lot}' expire plus tôt ({rec_exp}) que le lot sélectionné '{curr_lot}' ({curr_exp}). "
                "Veuillez consommer le lot recommandé ou confirmer l'outrepassation FEFO (allow_fefo_override=True)."
            ),
            "scanned_batch": {
                "Batch_ID": current_batch.get("Batch_ID"),
                "Lot_Number": current_batch.get("Lot_Number"),
                "Expiry_Date": curr_exp,
                "Quantity_Current": current_qty,
                "Location_Name": current_batch.get("Location_Name", "---"),
            },
            "recommended_batch": {
                "Batch_ID": recommended_batch.get("Batch_ID") if recommended_batch else None,
                "Lot_Number": rec_lot,
                "Expiry_Date": rec_exp,
                "Quantity_Current": float(recommended_batch.get("Quantity_Current") or 0) if recommended_batch else 0,
                "Location_Name": recommended_batch.get("Location_Name", "---") if recommended_batch else "---",
            },
            "available_batches": formatted_list,
        }

    # Exécution de la transaction de consommation directe
    try:
        success = data_manager.batches.direct_consume_batch_unit(
            batch_id=batch_id,
            qty=qty,
            user_id=user_id,
            notes=notes,
        )
        if not success:
            return {"success": False, "message": "Échec de l'enregistrement de la consommation en base de données."}

        remaining = max(0.0, current_qty - qty)
        return {
            "success": True,
            "fefo_override_used": is_violation,
            "message": "Consommation enregistrée avec succès.",
            "batch_id": batch_id,
            "product_name": current_batch.get("Product_Name"),
            "lot_number": current_batch.get("Lot_Number"),
            "qty_consumed": qty,
            "remaining_qty": remaining,
        }
    except Exception as exc:
        logging.exception("Erreur lors de la consommation directe sécurisée")
        return {"success": False, "message": f"Erreur système: {exc}"}


def safe_transfer(
    data_manager: Any,
    batch_id: int,
    target_location_id: int,
    qty: int = 1,
    user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Exécute un transfert sécurisé d'un lot vers un nouvel emplacement avec traçabilité utilisateur."""
    if qty <= 0:
        return {"success": False, "message": "La quantité à transférer doit être supérieure à zéro."}

    try:
        all_batches = data_manager.batches.get_all_batches_with_details(include_zero_stock=True)
    except Exception as e:
        return {"success": False, "message": f"Erreur de lecture de l'inventaire: {e}"}

    current_batch = next((b for b in all_batches if b.get("Batch_ID") == batch_id), None)
    if not current_batch:
        return {"success": False, "message": f"Lot ID {batch_id} introuvable."}

    current_qty = float(current_batch.get("Quantity_Current") or 0)
    if current_qty < qty:
        return {
            "success": False,
            "message": f"Quantité disponible insuffisante ({int(current_qty)} disponible(s), {qty} demandée(s)).",
            "available_qty": current_qty,
        }

    # Vérification de l'emplacement cible
    try:
        target_loc = data_manager.locations.get_location_by_id(target_location_id)
        if not target_loc:
            return {"success": False, "message": f"Emplacement de destination ID {target_location_id} introuvable."}
    except Exception as e:
        return {"success": False, "message": f"Erreur de validation de l'emplacement: {e}"}

    source_location_id = current_batch.get("Location_ID")
    if source_location_id == target_location_id:
        return {
            "success": False,
            "message": "L'emplacement de destination doit être différent de l'emplacement source.",
        }

    # Exécution du transfert en base de données
    try:
        success = data_manager.batches.transfer_batch_location(
            batch_id=batch_id,
            new_location_id=target_location_id,
            qty=qty,
            user_id=user_id,
        )
        if not success:
            return {"success": False, "message": "Échec du transfert en base de données."}

        return {
            "success": True,
            "message": "Transfert d'emplacement effectué avec succès.",
            "batch_id": batch_id,
            "product_name": current_batch.get("Product_Name"),
            "lot_number": current_batch.get("Lot_Number"),
            "qty_transferred": qty,
            "source_location_name": current_batch.get("Location_Name", "---"),
            "target_location_id": target_location_id,
            "target_location_name": target_loc.get("Location_Name", "---"),
        }
    except Exception as exc:
        logging.exception("Erreur lors du transfert d'emplacement")
        return {"success": False, "message": f"Erreur système: {exc}"}


def bulk_dispatch(
    data_manager: Any,
    mode: str,
    items: List[Dict[str, Any]],
    user_id: Optional[int] = None,
    allow_fefo_override: bool = False,
) -> Dict[str, Any]:
    """Exécute une saisie rapide multi-produits (sortie groupée ou transfert groupé)

    Chaque opération enregistre l'événement et le User_ID dans Stock_Movement_Logs.
    """
    if not items:
        return {"success": False, "message": "Aucun produit dans la liste à traiter."}

    action_mode = (mode or "consume").lower()
    success_count = 0
    failed_count = 0
    results = []

    for item in items:
        batch_id = item.get("batch_id")
        qty = int(item.get("qty", 1) or 1)
        notes = item.get("notes")
        item_override = item.get("allow_fefo_override", allow_fefo_override)

        if not batch_id:
            failed_count += 1
            results.append({"batch_id": None, "success": False, "message": "ID de lot manquant."})
            continue

        if action_mode == "consume":
            res = safe_consume(
                data_manager=data_manager,
                batch_id=batch_id,
                qty=qty,
                user_id=user_id,
                allow_fefo_override=item_override,
                notes=notes,
            )
        elif action_mode == "transfer":
            target_location_id = item.get("target_location_id")
            if not target_location_id:
                failed_count += 1
                results.append({"batch_id": batch_id, "success": False, "message": "Emplacement de destination manquant."})
                continue
            res = safe_transfer(
                data_manager=data_manager,
                batch_id=batch_id,
                target_location_id=int(target_location_id),
                qty=qty,
                user_id=user_id,
            )
        else:
            failed_count += 1
            results.append({"batch_id": batch_id, "success": False, "message": f"Mode inconnu: {action_mode}"})
            continue

        results.append(res)
        if res.get("success"):
            success_count += 1
        else:
            failed_count += 1

    all_succeeded = (failed_count == 0 and success_count > 0)
    return {
        "success": all_succeeded,
        "mode": action_mode,
        "total_items": len(items),
        "success_count": success_count,
        "failed_count": failed_count,
        "message": f"{success_count}/{len(items)} opération(s) traitée(s) avec succès.",
        "results": results,
    }


def _json_safe_dispatch_value(val: Any) -> Any:
    if val is None or isinstance(val, (str, int, float, bool)):
        return val
    if hasattr(val, "isoformat"):
        return val.isoformat()
    try:
        return float(val)
    except Exception:
        return str(val)


def _serialize_dispatch_order(order: Dict[str, Any]) -> Dict[str, Any]:
    raw_lines = order.get("lines") or order.get("Lines") or []
    lines_out = []
    sum_ordered = 0
    sum_dispatched = 0
    for ln in raw_lines:
        q_ord = int(float(ln.get("Quantity_Ordered") or 0))
        q_disp = int(float(ln.get("Quantity_Dispatched") or 0))
        sum_ordered += q_ord
        sum_dispatched += q_disp
        bc_val = str(ln.get("Barcode") or "").strip()
        if not bc_val and ln.get("Batch_Barcodes"):
            bc_val = str(ln.get("Batch_Barcodes")).split(",")[0].strip()
        lines_out.append({
            "order_item_id": ln.get("Order_Item_ID") if ln.get("Order_Item_ID") is not None else ln.get("Line_ID"),
            "product_id": int(ln.get("Product_ID") or 0),
            "product_name": str(ln.get("Product_Name") or ""),
            "barcode": bc_val,
            "primary_ref": str(ln.get("Primary_Ref") or ln.get("Manuf_Cat_No") or ""),
            "brand_mark": str(ln.get("Brand_Mark") or ""),
            "color_finish": str(ln.get("Color_Finish") or ""),
            "quantity_ordered": q_ord,
            "quantity_dispatched": q_disp,
            "unit_price_ttc": float(ln.get("Unit_Price_TTC") or 0.0),
        })

    raw_total = order.get("Total_Amount_TTC")
    if raw_total is None:
        raw_total = order.get("Total_TTC")
    total_ttc_val = float(raw_total or 0.0)

    total_ordered_val = (
        int(float(order.get("Total_Ordered_Qty")))
        if order.get("Total_Ordered_Qty") is not None
        else sum_ordered
    )
    total_dispatched_val = (
        int(float(order.get("Total_Dispatched_Qty")))
        if order.get("Total_Dispatched_Qty") is not None
        else sum_dispatched
    )
    st_upper = str(order.get("Status") or "").upper()
    has_remaining_qty = total_ordered_val > 0 and total_dispatched_val < total_ordered_val
    is_comp = (
        st_upper in ("COMPLETED", "DISPATCHED_PENDING_COD")
        or (bool(order.get("Is_Completed")) and not has_remaining_qty and st_upper != "PARTIALLY_DISPATCHED")
    )
    exit_status_val = "VALIDATED_EXIT" if is_comp else ("PARTIAL_EXIT" if total_dispatched_val > 0 else "PENDING_EXIT")

    return {
        "order_id": int(order.get("Order_ID") or 0),
        "order_number": str(order.get("Order_Number") or ""),
        "bond_type": str(order.get("Bond_Type") or "BON_C"),
        "client_name": str(order.get("Client_Name") or "Client Comptoir"),
        "client_phone": str(order.get("Client_Phone") or ""),
        "delivery_location": str(order.get("Delivery_Location") or order.get("Delivery_Address") or ""),
        "delivery_address": str(order.get("Delivery_Address") or ""),
        "delivery_phone": str(order.get("Delivery_Phone") or ""),
        "delivery_notes": str(order.get("Delivery_Notes") or ""),
        "delivery_mode": str(order.get("Delivery_Mode") or "WITHOUT_DELIVERY"),
        "delivery_cost_payer": order.get("Delivery_Cost_Payer"),
        "delivery_schedule_type": order.get("Delivery_Schedule_Type"),
        "delivery_requested_at": _json_safe_dispatch_value(order.get("Delivery_Requested_At")),
        "order_date": _json_safe_dispatch_value(order.get("Order_Date")) or "",
        "total_ttc": total_ttc_val,
        "total_ordered_qty": total_ordered_val,
        "total_dispatched_qty": total_dispatched_val,
        "exit_status": exit_status_val,
        "exit_bond_id": order.get("Exit_Bond_ID"),
        "exit_bond_number": str(order.get("Exit_Bond_Number") or ""),
        "exit_doc_type": str(order.get("Exit_Doc_Type") or ""),
        "gate_pass_code": str(order.get("Gate_Pass_Code") or ""),
        "transporter_id": order.get("Transporter_ID"),
        "transporter_name": str(order.get("Transporter_Name") or ""),
        "transporter_phone": str(order.get("Transporter_Phone") or ""),
        "revision_required": bool(str(order.get("Current_Revision_Code") or "").strip()),
        "lines": lines_out,
    }


def list_mobile_dispatch_queue(
    data_manager: Any,
    status_filter: str = "all",
    search: str = "",
) -> Dict[str, Any]:
    """Returns pending/completed Sortie Magasin Bons and active Transporters for the mobile app."""
    bonds = getattr(data_manager, "bonds", None)
    if bonds is None:
        return {"success": False, "message": "Module Sortie Magasin indisponible.", "orders": [], "transporters": []}

    raw_orders = bonds.get_dispatch_order_queue(include_completed=True) or []
    filtered = []
    st_mode = str(status_filter or "all").strip().lower()
    q = str(search or "").strip().lower()

    for o in raw_orders:
        if str(o.get("Bond_Type") or "").upper() == "BON_VERSEMENT":
            continue
        is_comp = (
            bool(o.get("Is_Completed"))
            or str(o.get("Exit_Status") or "").upper() == "VALIDATED_EXIT"
            or str(o.get("Status") or "").upper() in ("COMPLETED", "DISPATCHED_PENDING_COD")
        )
        if st_mode == "pending" and is_comp:
            continue
        if st_mode == "completed" and not is_comp:
            continue
        if q:
            hay = " ".join([
                str(o.get("Order_Number") or ""),
                str(o.get("Exit_Bond_Number") or ""),
                str(o.get("Client_Name") or ""),
                str(o.get("Client_Phone") or ""),
                str(o.get("Delivery_Location") or o.get("Delivery_Address") or ""),
                str(o.get("Delivery_Phone") or ""),
                str(o.get("Delivery_Notes") or ""),
                str(o.get("Transporter_Name") or ""),
                str(o.get("Transporter_Phone") or ""),
            ]).lower()
            if q not in hay:
                continue
        filtered.append(_serialize_dispatch_order(o))

    transporters = []
    for t in (bonds.get_transporters(active_only=True) or []):
        transporters.append({
            "transporter_id": int(t.get("Transporter_ID") or 0),
            "full_name": str(t.get("Full_Name") or ""),
            "phone": str(t.get("Phone") or ""),
            "vehicle_info": str(t.get("Vehicle_Info") or ""),
            "zone_area": str(t.get("Zone_Area") or ""),
        })

    return {
        "success": True,
        "orders": filtered,
        "transporters": transporters,
    }


def resolve_dispatch_barcode(data_manager: Any, barcode: str) -> Dict[str, Any]:
    """Resolves a scanned barcode or serial number to its Product_ID for mobile Sortie scanning."""
    code = str(barcode or "").strip()
    if not code:
        return {"success": False, "message": "Code-barres vide."}

    code_part = code.split("::", 1)[1].strip() if "::" in code else code
    serials = getattr(data_manager, "serials", None)
    if serials is not None:
        if hasattr(serials, "find_serial"):
            try:
                db_serial = serials.find_serial(code_part)
                if db_serial:
                    if db_serial.get("Status") != "IN_STOCK":
                        return {
                            "success": False,
                            "message": f"Numéro de série '{code_part}' indisponible ({db_serial.get('Status')}).",
                        }
                    return {
                        "success": True,
                        "product_id": int(db_serial["Product_ID"]),
                        "product_name": str(db_serial.get("Product_Name") or ""),
                        "barcode": code_part,
                        "is_serial": True,
                    }
            except Exception:
                pass
        if hasattr(serials, "find_product_by_any_barcode"):
            try:
                found = serials.find_product_by_any_barcode(code_part, prefer_split_main=False)
                if isinstance(found, dict) and found.get("Product_ID"):
                    return {
                        "success": True,
                        "product_id": int(found["Product_ID"]),
                        "product_name": str(found.get("Product_Name") or ""),
                        "barcode": code_part,
                        "is_serial": False,
                    }
            except Exception:
                pass

    return {"success": False, "product_id": None, "barcode": code_part, "message": f"Code non reconnu: {code_part}"}


def assign_mobile_bon_transporter(
    data_manager: Any,
    order_id: int,
    transporter_id: Optional[int] = None,
    transporter_name: Optional[str] = None,
    transporter_phone: Optional[str] = None,
    user_id: int = 1,
    exit_bond_id: Optional[int] = None,
    allow_clear: bool = True,
) -> Dict[str, Any]:
    bonds = getattr(data_manager, "bonds", None)
    if bonds is None:
        return {"success": False, "message": "Module Sortie Magasin indisponible."}
    return bonds.assign_transporter_to_bon(
        order_id=int(order_id),
        transporter_id=transporter_id,
        transporter_name=transporter_name,
        transporter_phone=transporter_phone,
        user_id=int(user_id or 1),
        exit_bond_id=exit_bond_id,
        allow_clear=allow_clear,
    )


def validate_mobile_bon_dispatch(
    data_manager: Any,
    order_id: int,
    items: List[Dict[str, Any]],
    user_id: int = 1,
    force_override: bool = False,
    transporter_id: Optional[int] = None,
    transporter_name: Optional[str] = None,
    transporter_phone: Optional[str] = None,
    revision_code: Optional[str] = None,
) -> Dict[str, Any]:
    bonds = getattr(data_manager, "bonds", None)
    if bonds is None:
        return {"success": False, "message": "Module Sortie Magasin indisponible."}
    res = bonds.validate_and_dispatch_items(
        order_id=int(order_id),
        invoice_id=0,
        storekeeper_user_id=int(user_id or 1),
        scanned_items=list(items or []),
        force_admin_exit=bool(force_override),
        transporter_id=transporter_id,
        transporter_name=transporter_name,
        transporter_phone=transporter_phone,
        revision_code=revision_code,
    )
    return {k: _json_safe_dispatch_value(v) for k, v in (res or {}).items()}
