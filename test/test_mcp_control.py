# -*- coding: utf-8 -*-
"""End-to-end tests for StockLam's embedded MCP Control & Vision Server and Settings UI."""

import base64
import json
import threading
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

import pytest
from PySide6.QtCore import QEventLoop, QMetaObject, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator
from tools.mcp_control.mcp_server import McpServerController
from ui.widgets.settings.mcp_settings_tab import McpSettingsTab


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _http_post(url: str, payload: Dict[str, Any], token: str = "") -> Dict[str, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_get(url: str, token: str = "") -> Dict[str, Any]:
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _call_tool(url: str, name: str, arguments: Optional[Dict[str, Any]] = None, token: str = "") -> Dict[str, Any]:
    resp = _http_post(
        url,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        },
        token=token,
    )
    return resp["result"]


class _DemoModalDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DemoModalDialog")
        self.setWindowTitle("Test Modal Dialog")
        self.setModal(True)
        lay = QVBoxLayout(self)
        self.txt_modal = QLineEdit()
        self.txt_modal.setObjectName("ModalInput")
        self.btn_ok = QPushButton("Confirm Modal")
        self.btn_ok.setObjectName("BtnModalOk")
        self.btn_ok.clicked.connect(self.accept)
        lay.addWidget(self.txt_modal)
        lay.addWidget(self.btn_ok)


class _DemoMainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setObjectName("DemoMainWindow")
        self.setWindowTitle("StockLam Demo")
        self.resize(640, 460)
        self.modal_result_text = ""

        central = QWidget()
        lay = QVBoxLayout(central)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("DemoTabs")

        # Tab 0: Controls + Modal trigger
        t0 = QWidget()
        l0 = QVBoxLayout(t0)
        self.lbl_status = QLabel("Ready")
        self.lbl_status.setObjectName("LblDemoStatus")
        self.txt_name = QLineEdit()
        self.txt_name.setObjectName("TxtDemoName")
        self.spn_amount = QDoubleSpinBox()
        self.spn_amount.setObjectName("SpnDemoAmount")
        self.spn_amount.setRange(0.0, 999999.0)
        self.combo_mode = QComboBox()
        self.combo_mode.setObjectName("ComboDemoMode")
        self.combo_mode.addItems(["Cash", "Versement", "BL"])
        self.chk_flag = QCheckBox("Active")
        self.chk_flag.setObjectName("ChkDemoFlag")
        self.btn_open_modal = QPushButton("Open Modal")
        self.btn_open_modal.setObjectName("BtnOpenModal")
        self.btn_open_modal.clicked.connect(self._open_modal)
        for w in (self.lbl_status, self.txt_name, self.spn_amount, self.combo_mode, self.chk_flag, self.btn_open_modal):
            l0.addWidget(w)

        # Tab 1: Table
        t1 = QWidget()
        l1 = QVBoxLayout(t1)
        self.table = QTableWidget(2, 2)
        self.table.setObjectName("DemoTable")
        self.table.setHorizontalHeaderLabels(["Code", "Amount"])
        self.table.setItem(0, 0, QTableWidgetItem("1-PC-001"))
        self.table.setItem(0, 1, QTableWidgetItem("50000 DA"))
        self.table.setItem(1, 0, QTableWidgetItem("3-PL-002"))
        self.table.setItem(1, 1, QTableWidgetItem("25000 DA"))
        l1.addWidget(self.table)

        self.tabs.addTab(t0, "Controls")
        self.tabs.addTab(t1, "Table View")
        lay.addWidget(self.tabs)
        self.setCentralWidget(central)

    def _open_modal(self):
        dlg = _DemoModalDialog(self)
        if dlg.exec() == QDialog.Accepted:
            self.modal_result_text = dlg.txt_modal.text()
            self.lbl_status.setText(f"Accepted: {self.modal_result_text}")


def _run_client_while_qt_spins(qapp, fn):
    """Runs blocking HTTP MCP client calls on a worker thread while Qt's event loop runs freely."""
    box: Dict[str, Any] = {}
    loop = QEventLoop()

    def _worker():
        try:
            box["value"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            QMetaObject.invokeMethod(loop, "quit", Qt.QueuedConnection)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    loop.exec()
    t.join(timeout=5)
    if "error" in box:
        raise box["error"]
    return box.get("value")


def test_mcp_full_vision_control_and_modal_dialog_e2e(qapp, tmp_path):
    cfg_file = str(tmp_path / "mcp_config.json")
    ctrl = McpServerController(config_path=cfg_file)
    ctrl.update_config(
        {
            "enabled": True,
            "host": "127.0.0.1",
            "port": 18791,
            "allow_control": True,
            "allow_screenshots": True,
            "auth_token": "",
        },
        apply_runtime=False,
    )

    win = _DemoMainWindow()
    win.show()
    qapp.processEvents()

    ctrl.attach_window(win)
    ok, url = ctrl.start()
    assert ok is True
    health_url = url.replace("/mcp", "/health")

    try:
        def _scenario():
            # 1. Health + MCP initialize + tools/list
            health = _http_get(health_url)
            assert health["running"] is True
            assert health["tools_count"] >= 15

            init_resp = _http_post(url, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            assert init_resp["result"]["serverInfo"]["name"] == "stocklam-desktop-mcp"

            tools_resp = _http_post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
            assert {"get_app_state", "inspect_ui", "capture_screenshot", "click_widget", "set_value", "handle_dialog"} <= tool_names

            # 2. Vision: inspect_ui & capture_screenshot on main window
            ui_res = _call_tool(url, "inspect_ui", {"target": "active"})
            assert ui_res["isError"] is False
            ui_data = json.loads(ui_res["content"][0]["text"])
            obj_names = {w.get("object_name") for w in ui_data["widgets"]}
            assert {"TxtDemoName", "SpnDemoAmount", "ComboDemoMode", "ChkDemoFlag", "BtnOpenModal"} <= obj_names

            shot_res = _call_tool(url, "capture_screenshot", {"target": "active", "max_width": 800})
            assert shot_res["isError"] is False
            assert shot_res["content"][0]["type"] == "image"
            assert shot_res["content"][0]["mimeType"] == "image/png"
            png_bytes = base64.b64decode(shot_res["content"][0]["data"])
            assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")

            # 3. Full Control: set_value on QLineEdit, QDoubleSpinBox, QComboBox, QCheckBox
            assert not _call_tool(url, "set_value", {"object_name": "TxtDemoName", "value": "Client Test"})["isError"]
            assert not _call_tool(url, "set_value", {"object_name": "SpnDemoAmount", "value": 45000.5})["isError"]
            assert not _call_tool(url, "set_value", {"object_name": "ComboDemoMode", "value": "Versement"})["isError"]
            assert not _call_tool(url, "set_value", {"object_name": "ChkDemoFlag", "value": True})["isError"]

            # 4. Switch tab & read table
            tab_res = _call_tool(url, "select_tab", {"tab_text": "Table View"})
            assert tab_res["isError"] is False
            tbl_res = _call_tool(url, "read_table", {"object_name": "DemoTable"})
            tbl_data = json.loads(tbl_res["content"][0]["text"])
            assert tbl_data["total_rows"] == 2
            assert tbl_data["rows"][0]["cells"] == ["1-PC-001", "50000 DA"]

            # Switch back to Controls tab
            assert not _call_tool(url, "select_tab", {"tab_index": 0})["isError"]

            # 5. Blocking Modal Dialog (QDialog.exec()) — Open, See, Screenshot, Type, and Accept!
            click_res = _call_tool(url, "click_widget", {"object_name": "BtnOpenModal", "wait_ms": 200})
            assert click_res["isError"] is False
            click_data = json.loads(click_res["content"][0]["text"])
            assert click_data["state"]["modal_open"] is True
            assert click_data["state"]["active_modal"]["title"] == "Test Modal Dialog"

            # Screenshot while modal QDialog.exec() is open
            modal_shot = _call_tool(url, "capture_screenshot", {"target": "active"})
            assert modal_shot["isError"] is False
            assert base64.b64decode(modal_shot["content"][0]["data"]).startswith(b"\x89PNG")

            # Inspect and interact inside open modal dialog
            modal_ui = json.loads(_call_tool(url, "inspect_ui", {"target": "active"})["content"][0]["text"])
            modal_objs = {w.get("object_name") for w in modal_ui["widgets"]}
            assert {"ModalInput", "BtnModalOk"} <= modal_objs

            assert not _call_tool(url, "set_value", {"object_name": "ModalInput", "value": "MCP Dialog OK"})["isError"]
            close_res = _call_tool(url, "handle_dialog", {"action": "accept", "wait_ms": 200})
            close_data = json.loads(close_res["content"][0]["text"])
            assert close_data["state"]["modal_open"] is False

            return True

        assert _run_client_while_qt_spins(qapp, _scenario) is True
        assert win.txt_name.text() == "Client Test"
        assert win.spn_amount.value() == 45000.5
        assert win.combo_mode.currentText() == "Versement"
        assert win.chk_flag.isChecked() is True
        assert win.modal_result_text == "MCP Dialog OK"
        assert win.lbl_status.text() == "Accepted: MCP Dialog OK"
    finally:
        ctrl.stop()
        win.close()


def test_mcp_auth_and_readonly_enforcement(qapp, tmp_path):
    cfg_file = str(tmp_path / "mcp_sec.json")
    ctrl = McpServerController(config_path=cfg_file)
    ctrl.update_config(
        {
            "enabled": True,
            "host": "127.0.0.1",
            "port": 18792,
            "allow_control": False,
            "allow_screenshots": True,
            "auth_token": "secret-token-123",
        },
        apply_runtime=False,
    )
    win = _DemoMainWindow()
    win.show()
    qapp.processEvents()
    ctrl.attach_window(win)
    ok, url = ctrl.start()
    assert ok is True

    try:
        def _scenario():
            # Missing token -> 401
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                _http_post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
            assert exc_info.value.code == 401

            # Valid token: vision works, control is blocked
            state_res = _call_tool(url, "get_app_state", token="secret-token-123")
            assert state_res["isError"] is False

            denied_res = _call_tool(url, "click_widget", {"object_name": "BtnOpenModal"}, token="secret-token-123")
            assert denied_res["isError"] is True
            assert "Read-Only" in denied_res["content"][0]["text"]
            return True

        assert _run_client_while_qt_spins(qapp, _scenario) is True
    finally:
        ctrl.stop()
        win.close()


@pytest.mark.parametrize("lang", ["ar", "fr"])
def test_mcp_settings_tab_ui(qapp, tmp_path, lang):
    tr_inst = get_translator()
    prev = tr_inst.current_language
    ctrl = McpServerController(config_path=str(tmp_path / f"mcp_ui_{lang}.json"))
    try:
        tr_inst.set_language(lang)
        tab = McpSettingsTab(controller=ctrl)
        tab.resize(900, 700)
        tab.show()
        qapp.processEvents()

        tab.spn_port.setValue(18795 if lang == "ar" else 18796)
        tab.chk_allow_control.setChecked(True)
        tab.btn_gen_token.click()
        assert len(tab.txt_token.text()) >= 16

        saved = tab.save_and_apply()
        assert ctrl.is_running() is True
        assert saved["port"] in (18795, 18796)
        assert f":{saved['port']}/mcp" in tab.txt_endpoint.text()
        assert f":{saved['port']}/mcp" in tab.txt_http_snippet.toPlainText()
        assert "stdio_bridge.py" in tab.txt_stdio_snippet.toPlainText()

        # Stop server from UI button
        tab.btn_toggle_server.click()
        assert ctrl.is_running() is False

        tab.close()
    finally:
        ctrl.stop()
        tr_inst.set_language(prev)
