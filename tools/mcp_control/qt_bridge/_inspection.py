# -*- coding: utf-8 -*-
"""
Thread-safe PySide6/Qt Vision & Full-Control Bridge for StockLam MCP Server.

All Qt widget inspection, screenshots, and interactive controls execute safely
on the Qt Main Thread via queued signal dispatch — including while blocking
modal dialogs (QDialog.exec() / QMessageBox.exec()) are open!
"""

import base64
import logging
import re
import weakref
from typing import (
    Any,
    Dict,
    List,
    Optional,
)

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QPoint,
    Qt,
)
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDoubleSpinBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QSpinBox,
    QStackedWidget,
    QTableView,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QWidget,
)

logger = logging.getLogger("StockLam.MCP.QtBridge")

_HTML_TAG_RE = re.compile(r"<[^>]+>")

_KEY_MAP: Dict[str, Qt.Key] = {
    "enter": Qt.Key_Return,
    "return": Qt.Key_Return,
    "escape": Qt.Key_Escape,
    "esc": Qt.Key_Escape,
    "tab": Qt.Key_Tab,
    "backtab": Qt.Key_Backtab,
    "backspace": Qt.Key_Backspace,
    "delete": Qt.Key_Delete,
    "del": Qt.Key_Delete,
    "insert": Qt.Key_Insert,
    "space": Qt.Key_Space,
    "up": Qt.Key_Up,
    "down": Qt.Key_Down,
    "left": Qt.Key_Left,
    "right": Qt.Key_Right,
    "home": Qt.Key_Home,
    "end": Qt.Key_End,
    "pageup": Qt.Key_PageUp,
    "pagedown": Qt.Key_PageDown,
    "f1": Qt.Key_F1,
    "f2": Qt.Key_F2,
    "f3": Qt.Key_F3,
    "f4": Qt.Key_F4,
    "f5": Qt.Key_F5,
    "f6": Qt.Key_F6,
    "f7": Qt.Key_F7,
    "f8": Qt.Key_F8,
    "f9": Qt.Key_F9,
    "f10": Qt.Key_F10,
    "f11": Qt.Key_F11,
    "f12": Qt.Key_F12,
}

_MOD_MAP: Dict[str, Qt.KeyboardModifier] = {
    "ctrl": Qt.ControlModifier,
    "control": Qt.ControlModifier,
    "shift": Qt.ShiftModifier,
    "alt": Qt.AltModifier,
    "meta": Qt.MetaModifier,
}


from ._common import _clean_text


class _InspectionMixin:
    """Window/widget introspection, screenshot capture, and table reading."""

    def _window_summary(self, w: QWidget, idx: int) -> Dict[str, Any]:
        win_ref = f"win{idx}"
        self._window_registry[win_ref] = weakref.ref(w)
        geom = w.geometry()
        info: Dict[str, Any] = {
            "window_ref": win_ref,
            "class": w.__class__.__name__,
            "object_name": w.objectName() or "",
            "title": _clean_text(w.windowTitle()),
            "is_dialog": isinstance(w, QDialog),
            "is_modal": bool(w.isModal()),
            "visible": bool(w.isVisible()),
            "active": bool(w.isActiveWindow()),
            "rect": {"x": geom.x(), "y": geom.y(), "w": geom.width(), "h": geom.height()},
        }
        if isinstance(w, QMessageBox):
            info["message_text"] = _clean_text(w.text(), max_len=500)
            info["informative_text"] = _clean_text(w.informativeText(), max_len=300)
        return info

    def _get_active_context_summary_ui(self) -> Dict[str, Any]:
        app = QApplication.instance()
        QApplication.processEvents()
        wins = self._get_top_windows()
        self._window_registry.clear()
        win_list = [self._window_summary(w, i + 1) for i, w in enumerate(wins)]

        active_modal = app.activeModalWidget() if app else None
        active_win = app.activeWindow() if app else None
        mw = self.main_window

        current_page: Optional[Dict[str, Any]] = None
        if mw is not None and hasattr(mw, "nav_group"):
            try:
                checked_id = mw.nav_group.checkedId()
                checked_btn = mw.nav_group.checkedButton()
                current_page = {
                    "page_id": checked_id,
                    "label": _clean_text(checked_btn.text()) if checked_btn else "",
                }
            except Exception:
                pass

        lang_info: Dict[str, Any] = {}
        try:
            from i18n import get_language, is_rtl

            lang_info = {"language": get_language(), "rtl": bool(is_rtl())}
        except Exception:
            pass

        user_info: Dict[str, Any] = {}
        if mw is not None and isinstance(getattr(mw, "current_user", None), dict):
            cu = mw.current_user
            user_info = {
                "username": cu.get("Username") or cu.get("username") or "",
                "role": cu.get("Role") or cu.get("role") or "",
            }

        modal_info = None
        if self._is_alive(active_modal) and active_modal.isVisible():
            modal_info = {
                "class": active_modal.__class__.__name__,
                "object_name": active_modal.objectName() or "",
                "title": _clean_text(active_modal.windowTitle()),
            }
            if isinstance(active_modal, QMessageBox):
                modal_info["message_text"] = _clean_text(active_modal.text(), max_len=500)

        return {
            "active_window": {
                "class": active_win.__class__.__name__,
                "object_name": active_win.objectName() or "",
                "title": _clean_text(active_win.windowTitle()),
            }
            if self._is_alive(active_win)
            else None,
            "modal_open": modal_info is not None,
            "active_modal": modal_info,
            "current_page": current_page,
            "i18n": lang_info,
            "user": user_info,
            "windows": win_list,
        }

    def get_app_state(self) -> Dict[str, Any]:
        return self.run_on_ui(self._get_active_context_summary_ui)

    def list_windows(self) -> List[Dict[str, Any]]:
        return self.get_app_state()["windows"]

    def list_navigation(self) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            pages: List[Dict[str, Any]] = []
            mw = self.main_window
            if mw is not None and hasattr(mw, "nav_group"):
                for btn in mw.nav_group.buttons():
                    if not self._is_alive(btn):
                        continue
                    pid = mw.nav_group.id(btn)
                    pages.append(
                        {
                            "page_id": pid,
                            "text": _clean_text(btn.text().replace("&", "")),
                            "tooltip": _clean_text(btn.toolTip()),
                            "checked": bool(btn.isChecked()),
                            "visible": bool(btn.isVisible()),
                            "enabled": bool(btn.isEnabled()),
                        }
                    )

            tabs_list: List[Dict[str, Any]] = []
            try:
                active = self._resolve_target_window("active")
                for tw in active.findChildren(QTabWidget):
                    if not self._is_alive(tw) or not tw.isVisible():
                        continue
                    t_items = []
                    for i in range(tw.count()):
                        t_items.append(
                            {
                                "index": i,
                                "text": _clean_text(tw.tabText(i).replace("&", "")),
                                "active": i == tw.currentIndex(),
                                "enabled": bool(tw.isTabEnabled(i)),
                            }
                        )
                    tabs_list.append(
                        {
                            "object_name": tw.objectName() or "",
                            "current_index": tw.currentIndex(),
                            "tabs": t_items,
                        }
                    )
            except Exception:
                pass

            return {"sidebar_pages": pages, "visible_tab_widgets": tabs_list}

        return self.run_on_ui(_op)

    def _describe_widget(self, w: QWidget, root: QWidget, ref_id: str) -> Dict[str, Any]:
        cls_name = w.__class__.__name__
        pos = w.mapTo(root, QPoint(0, 0))
        node: Dict[str, Any] = {
            "ref_id": ref_id,
            "class": cls_name,
            "enabled": bool(w.isEnabled()),
            "visible": bool(w.isVisible()),
            "rect": {"x": pos.x(), "y": pos.y(), "w": w.width(), "h": w.height()},
        }
        if w.objectName():
            node["object_name"] = w.objectName()
        if w.toolTip():
            node["tooltip"] = _clean_text(w.toolTip(), max_len=160)

        if isinstance(w, QDialog):
            node["title"] = _clean_text(w.windowTitle())
            node["is_modal"] = bool(w.isModal())
            if isinstance(w, QMessageBox):
                node["text"] = _clean_text(w.text(), max_len=500)
        elif isinstance(w, QAbstractButton):
            node["text"] = _clean_text(w.text().replace("&", ""))
            if w.isCheckable():
                node["checked"] = bool(w.isChecked())
        elif isinstance(w, QLabel):
            t = _clean_text(w.text())
            if t:
                node["text"] = t
        elif isinstance(w, QLineEdit):
            if w.echoMode() == QLineEdit.Password:
                node["value"] = "***" if w.text() else ""
                node["is_password"] = True
            else:
                node["value"] = w.text()
            if w.placeholderText():
                node["placeholder"] = _clean_text(w.placeholderText())
            if w.isReadOnly():
                node["read_only"] = True
        elif isinstance(w, (QTextEdit, QPlainTextEdit)):
            node["value"] = _clean_text(w.toPlainText(), max_len=500)
            if w.placeholderText():
                node["placeholder"] = _clean_text(w.placeholderText())
            if w.isReadOnly():
                node["read_only"] = True
        elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
            node["value"] = w.value()
            node["min"] = w.minimum()
            node["max"] = w.maximum()
            if w.suffix():
                node["suffix"] = w.suffix()
        elif isinstance(w, QComboBox):
            node["current_index"] = w.currentIndex()
            node["value"] = _clean_text(w.currentText())
            items = [_clean_text(w.itemText(i), max_len=80) for i in range(min(w.count(), 40))]
            node["items"] = items
            if w.count() > 40:
                node["total_items"] = w.count()
        elif isinstance(w, QDateTimeEdit):
            fmt = "yyyy-MM-dd" if isinstance(w, QDateEdit) else "yyyy-MM-dd HH:mm:ss"
            node["value"] = w.dateTime().toString(fmt)
        elif isinstance(w, QGroupBox):
            if w.title():
                node["title"] = _clean_text(w.title())
        elif isinstance(w, QTabWidget):
            node["current_index"] = w.currentIndex()
            node["tabs"] = [
                {
                    "index": i,
                    "text": _clean_text(w.tabText(i).replace("&", "")),
                    "active": i == w.currentIndex(),
                }
                for i in range(w.count())
            ]
        elif isinstance(w, QTableWidget):
            node["row_count"] = w.rowCount()
            node["col_count"] = w.columnCount()
            headers = []
            for c in range(w.columnCount()):
                hi = w.horizontalHeaderItem(c)
                headers.append(_clean_text(hi.text()) if hi else f"Col {c}")
            node["headers"] = headers
            sel = w.selectionModel()
            if sel:
                node["selected_rows"] = sorted({ix.row() for ix in sel.selectedRows()})
        elif isinstance(w, QTableView):
            m = w.model()
            if m is not None:
                node["row_count"] = m.rowCount()
                node["col_count"] = m.columnCount()
                node["headers"] = [
                    _clean_text(m.headerData(c, Qt.Horizontal, Qt.DisplayRole))
                    for c in range(m.columnCount())
                ]
        elif isinstance(w, QListWidget):
            node["item_count"] = w.count()
            node["current_row"] = w.currentRow()

        return node

    @staticmethod
    def _is_meaningful_widget(w: QWidget) -> bool:
        if isinstance(
            w,
            (
                QAbstractButton,
                QLineEdit,
                QTextEdit,
                QPlainTextEdit,
                QSpinBox,
                QDoubleSpinBox,
                QComboBox,
                QDateTimeEdit,
                QTabWidget,
                QTableWidget,
                QTableView,
                QListWidget,
                QGroupBox,
                QDialog,
                QMainWindow,
            ),
        ):
            return True
        if isinstance(w, QLabel):
            return bool(_clean_text(w.text()))
        # Keep custom named clickable frames/cards (e.g., _BonTypeCard, _CaisseIndicatorCard)
        if w.objectName() and w.cursor().shape() == Qt.PointingHandCursor:
            return True
        return False

    def inspect_ui(
        self,
        target: str = "active",
        include_hidden: bool = False,
        max_widgets: int = 300,
        filter_text: str = "",
        filter_type: str = "",
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            QApplication.processEvents()
            root = self._resolve_target_window(target)
            self._widget_registry.clear()

            ft_text = str(filter_text or "").strip().lower()
            ft_type = str(filter_type or "").strip().lower()
            limit = max(10, min(int(max_widgets or 300), 1000))

            widgets_out: List[Dict[str, Any]] = []
            counter = 0
            truncated = False

            def _walk(w: QWidget) -> None:
                nonlocal counter, truncated
                if truncated or not self._is_alive(w):
                    return
                if not include_hidden and w is not root and not w.isVisible():
                    return

                # Don't traverse inactive pages of QStackedWidget (unless include_hidden)
                if isinstance(w, QStackedWidget) and not include_hidden:
                    cur = w.currentWidget()
                    if cur is not None:
                        _walk(cur)
                    return

                if self._is_meaningful_widget(w):
                    counter += 1
                    ref_id = f"w{counter}"
                    self._widget_registry[ref_id] = weakref.ref(w)
                    desc = self._describe_widget(w, root, ref_id)

                    matches = True
                    if ft_type and ft_type not in desc["class"].lower():
                        matches = False
                    if ft_text and matches:
                        hay = " ".join(
                            str(desc.get(k) or "")
                            for k in ("object_name", "text", "title", "value", "placeholder", "tooltip")
                        ).lower()
                        if ft_text not in hay:
                            matches = False

                    if matches:
                        if len(widgets_out) >= limit:
                            truncated = True
                            return
                        widgets_out.append(desc)

                # For tables/combos/spinboxes, don't descend into internal Qt sub-widgets (qt_spinbox_lineedit, scrollbars)
                if isinstance(w, (QSpinBox, QDoubleSpinBox, QDateTimeEdit, QComboBox, QTableWidget, QTableView)):
                    return

                for ch in w.children():
                    if isinstance(ch, QWidget):
                        _walk(ch)

            _walk(root)
            return {
                "target_window": {
                    "class": root.__class__.__name__,
                    "object_name": root.objectName() or "",
                    "title": _clean_text(root.windowTitle()),
                    "is_modal": bool(root.isModal()),
                    "size": {"w": root.width(), "h": root.height()},
                },
                "widget_count": len(widgets_out),
                "truncated": truncated,
                "widgets": widgets_out,
            }

        return self.run_on_ui(_op)

    def capture_screenshot(
        self,
        target: str = "active",
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        max_width: Optional[int] = 1440,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            QApplication.processEvents()
            if widget_ref or object_name:
                w = self._resolve_widget(widget_ref=widget_ref, object_name=object_name, target=target)
            else:
                w = self._resolve_target_window(target)

            pixmap: QPixmap = w.grab()
            if pixmap.isNull():
                raise RuntimeError("Failed to capture screenshot: grabbed pixmap is null.")

            orig_w, orig_h = pixmap.width(), pixmap.height()
            if max_width and orig_w > int(max_width):
                pixmap = pixmap.scaledToWidth(int(max_width), Qt.SmoothTransformation)

            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.WriteOnly)
            ok = pixmap.save(buf, "PNG")
            buf.close()
            if not ok:
                raise RuntimeError("Failed to encode screenshot as PNG.")

            b64 = base64.b64encode(bytes(ba.data())).decode("ascii")
            return {
                "mime_type": "image/png",
                "base64_png": b64,
                "width": pixmap.width(),
                "height": pixmap.height(),
                "original_width": orig_w,
                "original_height": orig_h,
                "target": {
                    "class": w.__class__.__name__,
                    "object_name": w.objectName() or "",
                    "title": _clean_text(w.windowTitle()),
                    "is_modal": bool(w.isModal()),
                },
            }

        return self.run_on_ui(_op)

    def read_table(
        self,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        target: str = "active",
        start_row: int = 0,
        max_rows: int = 80,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            if widget_ref or object_name:
                w = self._resolve_widget(widget_ref=widget_ref, object_name=object_name, target=target)
            else:
                root = self._resolve_target_window(target)
                tables = [t for t in root.findChildren(QTableView) if self._is_alive(t) and t.isVisible()]
                if not tables:
                    raise ValueError(f"No visible table found in target '{target}'.")
                w = tables[0]

            s_row = max(0, int(start_row or 0))
            limit = max(1, min(int(max_rows or 80), 300))

            if isinstance(w, QTableWidget):
                total_rows = w.rowCount()
                total_cols = w.columnCount()
                headers = []
                for c in range(total_cols):
                    hi = w.horizontalHeaderItem(c)
                    headers.append(_clean_text(hi.text()) if hi else f"Col {c}")
                end_row = min(total_rows, s_row + limit)
                rows_out = []
                for r in range(s_row, end_row):
                    row_vals = []
                    for c in range(total_cols):
                        it = w.item(r, c)
                        if it is not None:
                            row_vals.append(_clean_text(it.text()))
                        else:
                            cw = w.cellWidget(r, c)
                            if cw is not None:
                                btns = [
                                    _clean_text(b.text().replace("&", ""))
                                    for b in cw.findChildren(QAbstractButton)
                                    if b.isVisible()
                                ]
                                row_vals.append(" / ".join(b for b in btns if b) or f"[{cw.__class__.__name__}]")
                            else:
                                row_vals.append("")
                    rows_out.append({"row": r, "cells": row_vals})
                sel = w.selectionModel()
                sel_rows = sorted({ix.row() for ix in sel.selectedRows()}) if sel else []
                return {
                    "object_name": w.objectName() or "",
                    "total_rows": total_rows,
                    "total_cols": total_cols,
                    "start_row": s_row,
                    "returned_rows": len(rows_out),
                    "selected_rows": sel_rows,
                    "headers": headers,
                    "rows": rows_out,
                }

            if isinstance(w, QTableView):
                m = w.model()
                if m is None:
                    return {"object_name": w.objectName() or "", "total_rows": 0, "headers": [], "rows": []}
                total_rows = m.rowCount()
                total_cols = m.columnCount()
                headers = [
                    _clean_text(m.headerData(c, Qt.Horizontal, Qt.DisplayRole))
                    for c in range(total_cols)
                ]
                end_row = min(total_rows, s_row + limit)
                rows_out = []
                for r in range(s_row, end_row):
                    row_vals = [_clean_text(m.data(m.index(r, c), Qt.DisplayRole)) for c in range(total_cols)]
                    rows_out.append({"row": r, "cells": row_vals})
                sel = w.selectionModel()
                sel_rows = sorted({ix.row() for ix in sel.selectedRows()}) if sel else []
                return {
                    "object_name": w.objectName() or "",
                    "total_rows": total_rows,
                    "total_cols": total_cols,
                    "start_row": s_row,
                    "returned_rows": len(rows_out),
                    "selected_rows": sel_rows,
                    "headers": headers,
                    "rows": rows_out,
                }

            raise ValueError(f"Widget '{w.__class__.__name__}' is not a table.")

        return self.run_on_ui(_op)
