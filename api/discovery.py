# api/discovery.py
"""UDP Discovery Server for automatic detection of StockLam PC on local network."""

import json
import logging
import socket
from typing import Tuple

DISCOVERY_PORT = 8788
DISCOVERY_REQUEST = b"STOCKLAM_DISCOVER_V1"
UPDATE_NOTIFY_PREFIX = "STOCKLAM_UPDATE_NOTIFY_V1:"


def broadcast_update_notification(
    api_port: int = 8787,
    version: str = "",
    build_number: int = 0,
    force: bool = False,
    discovery_port: int = DISCOVERY_PORT,
    target_ips: list[str] | None = None,
) -> bool:
    """
    Send lightweight UDP wake-up packets so LAN clients check for the new release immediately.
    Sends direct UNICAST to each IP in `target_ips` (essential on dual-NIC PCs like
    Ethernet 192.168.2.1 + Wi-Fi 192.168.1.x), plus /24 directed broadcast and 255.255.255.255.
    """
    payload = UPDATE_NOTIFY_PREFIX + json.dumps(
        {
            "app": "StockLam",
            "api_port": int(api_port),
            "version": str(version or ""),
            "build_number": int(build_number or 0),
            "force": bool(force),
        },
        ensure_ascii=False,
    )
    data = payload.encode("utf-8")
    destinations: list[str] = []
    for ip in (target_ips or []):
        ip_s = str(ip or "").strip()
        if not ip_s:
            continue
        if ip_s not in destinations:
            destinations.append(ip_s)
        parts = ip_s.split(".")
        if len(parts) == 4 and all(p.isdigit() for p in parts):
            bcast = f"{parts[0]}.{parts[1]}.{parts[2]}.255"
            if bcast not in destinations:
                destinations.append(bcast)
    if "255.255.255.255" not in destinations:
        destinations.append("255.255.255.255")

    sent_any = False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for dest in destinations:
                try:
                    sock.sendto(data, (dest, int(discovery_port)))
                    sent_any = True
                except OSError as sub_exc:
                    logging.debug("Update UDP notify failed to %s: %s", dest, sub_exc)
        return sent_any
    except OSError as exc:
        logging.debug("Update UDP broadcast failed: %s", exc)
        return False


class InventoryDiscoveryServer:
    """Répondeur UDP permettant aux téléphones de détecter automatiquement les postes StockLam sur le réseau local."""

    def __init__(
        self,
        host: str,
        port: int,
        api_port: int,
        device_name: str,
        device_id: str,
        on_update_notify=None,
    ):
        self.host = host
        self.port = int(port)
        self.api_port = int(api_port)
        self.device_name = device_name
        self.device_id = device_id
        self.on_update_notify = on_update_notify
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except OSError:
            pass
        self._socket.bind((self.host, self.port))
        self._socket.settimeout(1.0)
        self._running = False

    def serve_forever(self):
        self._running = True
        while self._running:
            try:
                data, address = self._socket.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break

            if data.startswith(UPDATE_NOTIFY_PREFIX.encode("utf-8")):
                if callable(self.on_update_notify):
                    try:
                        raw_json = data[len(UPDATE_NOTIFY_PREFIX):].decode("utf-8", errors="ignore")
                        info = json.loads(raw_json or "{}")
                        if isinstance(info, dict):
                            info["sender_ip"] = address[0]
                        self.on_update_notify(info)
                    except Exception as cb_err:
                        logging.debug("on_update_notify callback error: %s", cb_err)
                continue

            if data.strip() != DISCOVERY_REQUEST:
                continue

            try:
                import branding
                ver_str = str(branding.APP_VERSION)
                bld_num = int(getattr(branding, "APP_BUILD", 1))
            except Exception:
                ver_str, bld_num = "1.0", 1

            payload = json.dumps({
                "app": "StockLam",
                "service": "inventory_mobile_api",
                "device_name": self.device_name,
                "device_id": self.device_id,
                "api_port": self.api_port,
                "version": ver_str,
                "build_number": bld_num,
            }).encode("utf-8")

            try:
                self._socket.sendto(payload, address)
            except OSError as error:
                logging.debug("Discovery response failed to %s: %s", address, error)

    def shutdown(self):
        self._running = False

    def server_close(self):
        self._socket.close()


def build_discovery_server(
    host: str,
    port: int,
    api_port: int,
    device_name: str,
    device_id: str,
    on_update_notify=None,
) -> InventoryDiscoveryServer:
    return InventoryDiscoveryServer(
        host,
        port,
        api_port,
        device_name,
        device_id,
        on_update_notify=on_update_notify,
    )
