# -*- coding: utf-8 -*-
"""
Settings tab for StockLam's embedded MCP Control & Vision Server.
Allows configuring host, port, permissions (Full Control / Read-Only Vision / Screenshots),
Bearer authentication token, starting/stopping the server live, copying ready-to-use
MCP client JSON configs (HTTP & Stdio), and monitoring live Agent activity logs.
"""

import json
import os
import sys
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from tools.mcp_control.config import generate_auth_token
from tools.mcp_control.mcp_server import McpServerController, get_mcp_controller


def _bridge_script_path() -> str:
    return os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "tools", "mcp_control", "stdio_bridge.py")
    )


class McpSettingsTab(QWidget):
    """Dedicated Settings tab for configuring and controlling StockLam's MCP Server."""

    def __init__(
        self,
        controller: Optional[McpServerController] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.controller: McpServerController = controller or get_mcp_controller()
        self.setObjectName("McpSettingsTab")

        self._init_ui()
        self.load_from_controller()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setInterval(2500)
        self._refresh_timer.timeout.connect(self._on_poll_status)
        self._refresh_timer.start()

    def _make_card(self, obj_name: str) -> QFrame:
        card = QFrame()
        card.setObjectName(obj_name)
        card.setStyleSheet(f"""
            QFrame#{obj_name} {{
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }}
            QFrame#{obj_name} QLabel {{ border: none; background: transparent; }}
        """)
        return card

    def _init_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background-color: #F8FAFC; border: none; }")

        container = QWidget()
        container.setObjectName("McpSettingsContainer")
        container.setStyleSheet("QWidget#McpSettingsContainer { background-color: #F8FAFC; }")
        root = QVBoxLayout(container)
        root.setContentsMargins(14, 14, 14, 18)
        root.setSpacing(12)

        # --------------------------------------------------------------
        # 1. Live Server Status & Controls Card
        # --------------------------------------------------------------
        status_card = self._make_card("McpStatusCard")
        st_lay = QVBoxLayout(status_card)
        st_lay.setContentsMargins(16, 14, 16, 14)
        st_lay.setSpacing(8)

        hdr = QHBoxLayout()
        hdr.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 800; color: #0F172A;")
        self.lbl_subtitle = QLabel()
        self.lbl_subtitle.setWordWrap(True)
        self.lbl_subtitle.setStyleSheet("font-size: 12px; color: #475569;")
        title_col.addWidget(self.lbl_title)
        title_col.addWidget(self.lbl_subtitle)
        hdr.addLayout(title_col, 1)

        self.lbl_status_pill = QLabel()
        self.lbl_status_pill.setObjectName("McpStatusPill")
        hdr.addWidget(self.lbl_status_pill, 0, Qt.AlignTop)
        st_lay.addLayout(hdr)

        ep_row = QHBoxLayout()
        ep_row.setSpacing(8)
        self.lbl_endpoint_cap = QLabel()
        self.lbl_endpoint_cap.setStyleSheet("font-size: 12px; font-weight: 700; color: #334155;")
        self.txt_endpoint = QLineEdit()
        self.txt_endpoint.setObjectName("TxtMcpEndpoint")
        self.txt_endpoint.setReadOnly(True)
        self.txt_endpoint.setFixedHeight(34)
        self.txt_endpoint.setStyleSheet("""
            QLineEdit#TxtMcpEndpoint {
                background-color: #F8FAFC;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 10px;
                font-family: Consolas, monospace;
                font-size: 12px;
                font-weight: 700;
                color: #0F766E;
            }
        """)
        self.btn_copy_url = QPushButton()
        self.btn_copy_url.setObjectName("BtnMcpCopyUrl")
        self.btn_copy_url.setCursor(Qt.PointingHandCursor)
        self.btn_copy_url.setFixedHeight(34)
        self._style_neutral_btn(self.btn_copy_url)
        self.btn_copy_url.clicked.connect(self._copy_endpoint_url)

        self.btn_toggle_server = QPushButton()
        self.btn_toggle_server.setObjectName("BtnMcpToggleServer")
        self.btn_toggle_server.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_server.setFixedHeight(34)
        self.btn_toggle_server.clicked.connect(self._toggle_server)

        self.btn_restart_server = QPushButton()
        self.btn_restart_server.setObjectName("BtnMcpRestartServer")
        self.btn_restart_server.setCursor(Qt.PointingHandCursor)
        self.btn_restart_server.setFixedHeight(34)
        self._style_neutral_btn(self.btn_restart_server)
        self.btn_restart_server.clicked.connect(self._restart_server)

        ep_row.addWidget(self.lbl_endpoint_cap)
        ep_row.addWidget(self.txt_endpoint, 1)
        ep_row.addWidget(self.btn_copy_url)
        ep_row.addWidget(self.btn_toggle_server)
        ep_row.addWidget(self.btn_restart_server)
        st_lay.addLayout(ep_row)

        meta_row = QHBoxLayout()
        self.lbl_status_meta = QLabel()
        self.lbl_status_meta.setStyleSheet("font-size: 11.5px; font-weight: 600; color: #64748B;")
        self.lbl_feedback = QLabel("")
        self.lbl_feedback.setStyleSheet("font-size: 11.5px; font-weight: 700; color: #15803D;")
        meta_row.addWidget(self.lbl_status_meta)
        meta_row.addStretch(1)
        meta_row.addWidget(self.lbl_feedback)
        st_lay.addLayout(meta_row)

        root.addWidget(status_card)

        # --------------------------------------------------------------
        # 2. Configuration Card
        # --------------------------------------------------------------
        cfg_card = self._make_card("McpConfigCard")
        cfg_lay = QVBoxLayout(cfg_card)
        cfg_lay.setContentsMargins(16, 14, 16, 14)
        cfg_lay.setSpacing(10)

        self.lbl_cfg_title = QLabel()
        self.lbl_cfg_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        cfg_lay.addWidget(self.lbl_cfg_title)

        self.chk_enabled = QCheckBox()
        self.chk_enabled.setObjectName("ChkMcpEnabled")
        self.chk_enabled.setStyleSheet("font-size: 12.5px; font-weight: 700; color: #0F172A;")
        cfg_lay.addWidget(self.chk_enabled)

        self.chk_allow_control = QCheckBox()
        self.chk_allow_control.setObjectName("ChkMcpAllowControl")
        self.chk_allow_control.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #1E293B;")
        cfg_lay.addWidget(self.chk_allow_control)

        self.chk_allow_screenshots = QCheckBox()
        self.chk_allow_screenshots.setObjectName("ChkMcpAllowScreenshots")
        self.chk_allow_screenshots.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #1E293B;")
        cfg_lay.addWidget(self.chk_allow_screenshots)

        form = QFormLayout()
        form.setSpacing(10)

        self.lbl_host = QLabel()
        self.combo_host = QComboBox()
        self.combo_host.setObjectName("ComboMcpHost")
        self.combo_host.setFixedHeight(34)
        self.combo_host.addItem("", "127.0.0.1")
        self.combo_host.addItem("", "0.0.0.0")
        form.addRow(self.lbl_host, self.combo_host)

        self.lbl_port = QLabel()
        self.spn_port = QSpinBox()
        self.spn_port.setObjectName("SpnMcpPort")
        self.spn_port.setRange(1024, 65535)
        self.spn_port.setFixedHeight(34)
        self.spn_port.setMaximumWidth(160)
        form.addRow(self.lbl_port, self.spn_port)

        self.lbl_max_width = QLabel()
        self.spn_max_width = QSpinBox()
        self.spn_max_width.setObjectName("SpnMcpMaxWidth")
        self.spn_max_width.setRange(480, 3840)
        self.spn_max_width.setSingleStep(160)
        self.spn_max_width.setFixedHeight(34)
        self.spn_max_width.setMaximumWidth(160)
        form.addRow(self.lbl_max_width, self.spn_max_width)

        self.lbl_token = QLabel()
        tok_row = QHBoxLayout()
        tok_row.setSpacing(6)
        self.txt_token = QLineEdit()
        self.txt_token.setObjectName("TxtMcpAuthToken")
        self.txt_token.setEchoMode(QLineEdit.Password)
        self.txt_token.setFixedHeight(34)
        self.btn_toggle_token = QPushButton()
        self.btn_toggle_token.setObjectName("BtnMcpToggleToken")
        self.btn_toggle_token.setCheckable(True)
        self.btn_toggle_token.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_token.setFixedHeight(34)
        self._style_neutral_btn(self.btn_toggle_token)
        self.btn_toggle_token.toggled.connect(self._on_toggle_token_visibility)

        self.btn_gen_token = QPushButton()
        self.btn_gen_token.setObjectName("BtnMcpGenToken")
        self.btn_gen_token.setCursor(Qt.PointingHandCursor)
        self.btn_gen_token.setFixedHeight(34)
        self._style_neutral_btn(self.btn_gen_token)
        self.btn_gen_token.clicked.connect(self._on_generate_token)

        tok_row.addWidget(self.txt_token, 1)
        tok_row.addWidget(self.btn_toggle_token)
        tok_row.addWidget(self.btn_gen_token)
        form.addRow(self.lbl_token, tok_row)

        cfg_lay.addLayout(form)

        apply_row = QHBoxLayout()
        apply_row.addStretch(1)
        self.btn_apply_mcp = QPushButton()
        self.btn_apply_mcp.setObjectName("BtnMcpApply")
        self.btn_apply_mcp.setCursor(Qt.PointingHandCursor)
        self.btn_apply_mcp.setFixedHeight(36)
        self.btn_apply_mcp.setStyleSheet("""
            QPushButton#BtnMcpApply {
                background-color: #0F766E;
                color: #FFFFFF;
                border: none;
                border-radius: 6px;
                padding: 0 18px;
                font-size: 12.5px;
                font-weight: 800;
            }
            QPushButton#BtnMcpApply:hover { background-color: #0D5F59; }
            QPushButton#BtnMcpApply:pressed { background-color: #0A4A45; }
        """)
        self.btn_apply_mcp.clicked.connect(self.save_and_apply)
        apply_row.addWidget(self.btn_apply_mcp)
        cfg_lay.addLayout(apply_row)

        root.addWidget(cfg_card)

        # --------------------------------------------------------------
        # 3. Agent Connection Snippets Card
        # --------------------------------------------------------------
        conn_card = self._make_card("McpConnectCard")
        conn_lay = QVBoxLayout(conn_card)
        conn_lay.setContentsMargins(16, 14, 16, 14)
        conn_lay.setSpacing(8)

        c_hdr = QHBoxLayout()
        self.lbl_conn_title = QLabel()
        self.lbl_conn_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        self.btn_copy_cfg = QPushButton()
        self.btn_copy_cfg.setObjectName("BtnMcpCopyConfigJson")
        self.btn_copy_cfg.setCursor(Qt.PointingHandCursor)
        self.btn_copy_cfg.setFixedHeight(32)
        self._style_neutral_btn(self.btn_copy_cfg)
        self.btn_copy_cfg.clicked.connect(self._copy_active_snippet)
        c_hdr.addWidget(self.lbl_conn_title)
        c_hdr.addStretch(1)
        c_hdr.addWidget(self.btn_copy_cfg)
        conn_lay.addLayout(c_hdr)

        self.lbl_conn_hint = QLabel()
        self.lbl_conn_hint.setWordWrap(True)
        self.lbl_conn_hint.setStyleSheet("font-size: 12px; color: #475569;")
        conn_lay.addWidget(self.lbl_conn_hint)

        self.snippet_tabs = QTabWidget()
        self.snippet_tabs.setObjectName("McpSnippetTabs")

        self.txt_http_snippet = QPlainTextEdit()
        self.txt_http_snippet.setObjectName("TxtMcpHttpSnippet")
        self.txt_http_snippet.setReadOnly(True)
        self.txt_http_snippet.setFixedHeight(135)
        self.txt_http_snippet.setStyleSheet("""
            QPlainTextEdit {
                background-color: #0F172A;
                color: #E2E8F0;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 8px;
                font-family: Consolas, monospace;
                font-size: 11.5px;
            }
        """)

        self.txt_stdio_snippet = QPlainTextEdit()
        self.txt_stdio_snippet.setObjectName("TxtMcpStdioSnippet")
        self.txt_stdio_snippet.setReadOnly(True)
        self.txt_stdio_snippet.setFixedHeight(135)
        self.txt_stdio_snippet.setStyleSheet(self.txt_http_snippet.styleSheet())

        self.snippet_tabs.addTab(self.txt_http_snippet, "")
        self.snippet_tabs.addTab(self.txt_stdio_snippet, "")
        conn_lay.addWidget(self.snippet_tabs)

        root.addWidget(conn_card)

        # --------------------------------------------------------------
        # 4. Live MCP Activity Log Card
        # --------------------------------------------------------------
        log_card = self._make_card("McpLogCard")
        log_lay = QVBoxLayout(log_card)
        log_lay.setContentsMargins(16, 14, 16, 14)
        log_lay.setSpacing(8)

        l_hdr = QHBoxLayout()
        self.lbl_logs_title = QLabel()
        self.lbl_logs_title.setStyleSheet("font-size: 14px; font-weight: 800; color: #0F172A;")
        self.btn_refresh_logs = QPushButton()
        self.btn_refresh_logs.setObjectName("BtnMcpRefreshLogs")
        self.btn_refresh_logs.setCursor(Qt.PointingHandCursor)
        self.btn_refresh_logs.setFixedHeight(30)
        self._style_neutral_btn(self.btn_refresh_logs)
        self.btn_refresh_logs.clicked.connect(self.refresh_status_and_logs)

        self.btn_clear_logs = QPushButton()
        self.btn_clear_logs.setObjectName("BtnMcpClearLogs")
        self.btn_clear_logs.setCursor(Qt.PointingHandCursor)
        self.btn_clear_logs.setFixedHeight(30)
        self._style_neutral_btn(self.btn_clear_logs)
        self.btn_clear_logs.clicked.connect(self._clear_logs)

        l_hdr.addWidget(self.lbl_logs_title)
        l_hdr.addStretch(1)
        l_hdr.addWidget(self.btn_refresh_logs)
        l_hdr.addWidget(self.btn_clear_logs)
        log_lay.addLayout(l_hdr)

        self.log_table = QTableWidget(0, 4)
        self.log_table.setObjectName("McpActivityLogTable")
        self.log_table.setAlternatingRowColors(True)
        self.log_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.log_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.log_table.verticalHeader().setVisible(False)
        self.log_table.verticalHeader().setDefaultSectionSize(30)
        self.log_table.setMinimumHeight(160)
        self.log_table.setMaximumHeight(240)
        hh = self.log_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        log_lay.addWidget(self.log_table)

        root.addWidget(log_card)
        root.addStretch(1)

        scroll.setWidget(container)
        outer.addWidget(scroll)

        # Keep snippets live when host/port/token are edited
        self.combo_host.currentIndexChanged.connect(self._update_snippets)
        self.spn_port.valueChanged.connect(self._update_snippets)
        self.txt_token.textChanged.connect(self._update_snippets)

    @staticmethod
    def _style_neutral_btn(btn: QPushButton) -> None:
        btn.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #334155;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #F1F5F9;
                border-color: #0F766E;
                color: #0F766E;
            }
        """)

    def load_from_controller(self) -> None:
        cfg = self.controller.reload_config()
        self.chk_enabled.setChecked(bool(cfg.get("enabled", True)))
        self.chk_allow_control.setChecked(bool(cfg.get("allow_control", True)))
        self.chk_allow_screenshots.setChecked(bool(cfg.get("allow_screenshots", True)))
        host = str(cfg.get("host") or "127.0.0.1")
        idx = self.combo_host.findData(host)
        self.combo_host.setCurrentIndex(idx if idx >= 0 else 0)
        self.spn_port.setValue(int(cfg.get("port") or 8790))
        self.spn_max_width.setValue(int(cfg.get("screenshot_max_width") or 1440))
        self.txt_token.setText(str(cfg.get("auth_token") or ""))
        self._update_snippets()
        self.refresh_status_and_logs()

    def collect_config(self) -> Dict[str, Any]:
        return {
            "enabled": bool(self.chk_enabled.isChecked()),
            "host": str(self.combo_host.currentData() or "127.0.0.1"),
            "port": int(self.spn_port.value()),
            "allow_control": bool(self.chk_allow_control.isChecked()),
            "allow_screenshots": bool(self.chk_allow_screenshots.isChecked()),
            "screenshot_max_width": int(self.spn_max_width.value()),
            "auth_token": self.txt_token.text().strip(),
        }

    def save_and_apply(self) -> Dict[str, Any]:
        cfg = self.collect_config()
        saved = self.controller.update_config(cfg, apply_runtime=True)
        self._update_snippets()
        self.refresh_status_and_logs()
        if saved.get("enabled") and not self.controller.is_running() and self.controller.get_health().get("last_error"):
            self._show_feedback(
                tr("settings.mcp.start_error", error=self.controller.get_health().get("last_error")),
                is_error=True,
            )
        else:
            self._show_feedback(tr("settings.mcp.saved_ok"), is_error=False)
        return saved

    def _toggle_server(self) -> None:
        if self.controller.is_running():
            self.controller.stop()
        else:
            self.controller.update_config(self.collect_config(), apply_runtime=False)
            ok, msg = self.controller.start()
            if not ok:
                self._show_feedback(tr("settings.mcp.start_error", error=msg), is_error=True)
        self.refresh_status_and_logs()

    def _restart_server(self) -> None:
        self.controller.update_config(self.collect_config(), apply_runtime=False)
        ok, msg = self.controller.restart()
        if not ok:
            self._show_feedback(tr("settings.mcp.start_error", error=msg), is_error=True)
        else:
            self._show_feedback(tr("settings.mcp.saved_ok"), is_error=False)
        self.refresh_status_and_logs()

    def _on_toggle_token_visibility(self, checked: bool) -> None:
        self.txt_token.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.btn_toggle_token.setText(
            tr("settings.mcp.btn_hide_token") if checked else tr("settings.mcp.btn_toggle_token")
        )

    def _on_generate_token(self) -> None:
        self.txt_token.setText(generate_auth_token())
        self.btn_toggle_token.setChecked(True)

    def _copy_endpoint_url(self) -> None:
        QApplication.clipboard().setText(self.txt_endpoint.text())
        self._show_feedback(tr("settings.mcp.copied_ok"))

    def _copy_active_snippet(self) -> None:
        w = self.snippet_tabs.currentWidget()
        if isinstance(w, QPlainTextEdit):
            QApplication.clipboard().setText(w.toPlainText())
            self._show_feedback(tr("settings.mcp.copied_ok"))

    def _clear_logs(self) -> None:
        self.controller.clear_logs()
        self.refresh_status_and_logs()

    def _show_feedback(self, text: str, is_error: bool = False) -> None:
        color = "#DC2626" if is_error else "#15803D"
        self.lbl_feedback.setStyleSheet(f"font-size: 11.5px; font-weight: 700; color: {color};")
        self.lbl_feedback.setText(text)
        QTimer.singleShot(4500, lambda: self.lbl_feedback.setText("") if self.lbl_feedback.text() == text else None)

    def _update_snippets(self) -> None:
        host = str(self.combo_host.currentData() or "127.0.0.1")
        display_host = "127.0.0.1" if host == "0.0.0.0" else host
        port = int(self.spn_port.value())
        url = f"http://{display_host}:{port}/mcp"
        token = self.txt_token.text().strip()

        self.txt_endpoint.setText(url)

        http_entry: Dict[str, Any] = {"url": url}
        if token:
            http_entry["headers"] = {"Authorization": f"Bearer {token}"}
        http_cfg = {"mcpServers": {"stocklam": http_entry}}
        self.txt_http_snippet.setPlainText(json.dumps(http_cfg, ensure_ascii=False, indent=2))

        bridge_args = [_bridge_script_path(), "--url", url]
        if token:
            bridge_args.extend(["--token", token])
        stdio_cfg = {
            "mcpServers": {
                "stocklam": {
                    "command": sys.executable,
                    "args": bridge_args,
                }
            }
        }
        self.txt_stdio_snippet.setPlainText(json.dumps(stdio_cfg, ensure_ascii=False, indent=2))

    def _on_poll_status(self) -> None:
        if self.isVisible():
            self.refresh_status_and_logs()

    def refresh_status_and_logs(self) -> None:
        health = self.controller.get_health()
        running = bool(health.get("running"))

        if running:
            self.lbl_status_pill.setText(tr("settings.mcp.status_running"))
            self.lbl_status_pill.setStyleSheet("""
                QLabel#McpStatusPill {
                    background-color: #DCFCE7;
                    color: #15803D;
                    border: 1px solid #BBF7D0;
                    border-radius: 11px;
                    padding: 4px 12px;
                    font-size: 12px;
                    font-weight: 800;
                }
            """)
            self.btn_toggle_server.setText(tr("settings.mcp.btn_stop"))
            self.btn_toggle_server.setStyleSheet("""
                QPushButton#BtnMcpToggleServer {
                    background-color: #DC2626;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 14px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnMcpToggleServer:hover { background-color: #B91C1C; }
            """)
        else:
            self.lbl_status_pill.setText(tr("settings.mcp.status_stopped"))
            self.lbl_status_pill.setStyleSheet("""
                QLabel#McpStatusPill {
                    background-color: #F1F5F9;
                    color: #475569;
                    border: 1px solid #CBD5E1;
                    border-radius: 11px;
                    padding: 4px 12px;
                    font-size: 12px;
                    font-weight: 800;
                }
            """)
            self.btn_toggle_server.setText(tr("settings.mcp.btn_start"))
            self.btn_toggle_server.setStyleSheet("""
                QPushButton#BtnMcpToggleServer {
                    background-color: #0F766E;
                    color: #FFFFFF;
                    border: none;
                    border-radius: 6px;
                    padding: 0 14px;
                    font-size: 12px;
                    font-weight: 800;
                }
                QPushButton#BtnMcpToggleServer:hover { background-color: #0D5F59; }
            """)

        self.lbl_status_meta.setText(
            tr(
                "settings.mcp.status_meta",
                tools=int(health.get("tools_count") or 0),
                requests=int(health.get("request_count") or 0),
            )
        )

        logs = self.controller.get_recent_logs()
        self.log_table.setRowCount(len(logs))
        for r, entry in enumerate(logs):
            it_time = QTableWidgetItem(str(entry.get("time") or ""))
            it_time.setTextAlignment(Qt.AlignCenter)
            it_act = QTableWidgetItem(str(entry.get("action") or ""))
            st = str(entry.get("status") or "")
            it_st = QTableWidgetItem(st)
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setFont(QFont("Segoe UI", 9, QFont.Bold))
            if st == "OK":
                it_st.setForeground(QColor("#15803D"))
            elif st == "DENIED":
                it_st.setForeground(QColor("#B45309"))
            else:
                it_st.setForeground(QColor("#DC2626"))
            it_det = QTableWidgetItem(str(entry.get("detail") or ""))
            self.log_table.setItem(r, 0, it_time)
            self.log_table.setItem(r, 1, it_act)
            self.log_table.setItem(r, 2, it_st)
            self.log_table.setItem(r, 3, it_det)

    def retranslate_ui(self) -> None:
        rtl = is_rtl()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)

        self.lbl_title.setText(tr("settings.mcp.title"))
        self.lbl_subtitle.setText(tr("settings.mcp.subtitle"))
        self.lbl_endpoint_cap.setText(tr("settings.mcp.endpoint_label"))
        self.btn_copy_url.setText(tr("settings.mcp.btn_copy_url"))
        self.btn_restart_server.setText(tr("settings.mcp.btn_restart"))

        self.lbl_cfg_title.setText(tr("settings.mcp.card_config_title"))
        self.chk_enabled.setText(tr("settings.mcp.chk_enabled"))
        self.chk_allow_control.setText(tr("settings.mcp.chk_allow_control"))
        self.chk_allow_screenshots.setText(tr("settings.mcp.chk_allow_screenshots"))

        self.lbl_host.setText(tr("settings.mcp.lbl_host"))
        self.combo_host.setItemText(0, tr("settings.mcp.host_local"))
        self.combo_host.setItemText(1, tr("settings.mcp.host_lan"))
        self.lbl_port.setText(tr("settings.mcp.lbl_port"))
        self.lbl_max_width.setText(tr("settings.mcp.lbl_max_width"))
        self.lbl_token.setText(tr("settings.mcp.lbl_token"))
        self.txt_token.setPlaceholderText(tr("settings.mcp.token_placeholder"))
        self.btn_toggle_token.setText(
            tr("settings.mcp.btn_hide_token") if self.btn_toggle_token.isChecked() else tr("settings.mcp.btn_toggle_token")
        )
        self.btn_gen_token.setText(tr("settings.mcp.btn_gen_token"))
        self.btn_apply_mcp.setText(tr("settings.mcp.btn_apply").replace("&&", "&").replace("&", "&&"))

        self.lbl_conn_title.setText(tr("settings.mcp.card_connect_title"))
        self.lbl_conn_hint.setText(tr("settings.mcp.connect_hint"))
        self.btn_copy_cfg.setText(tr("settings.mcp.btn_copy_cfg"))
        self.snippet_tabs.setTabText(0, tr("settings.mcp.tab_http_cfg"))
        self.snippet_tabs.setTabText(1, tr("settings.mcp.tab_stdio_cfg"))

        self.lbl_logs_title.setText(tr("settings.mcp.card_logs_title"))
        self.btn_refresh_logs.setText(tr("settings.mcp.btn_refresh_logs"))
        self.btn_clear_logs.setText(tr("settings.mcp.btn_clear_logs"))
        self.log_table.setHorizontalHeaderLabels([
            tr("settings.mcp.log_headers.time"),
            tr("settings.mcp.log_headers.action"),
            tr("settings.mcp.log_headers.status"),
            tr("settings.mcp.log_headers.detail"),
        ])

        self.refresh_status_and_logs()
