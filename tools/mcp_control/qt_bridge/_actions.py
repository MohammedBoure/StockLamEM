# -*- coding: utf-8 -*-
"""
Thread-safe PySide6/Qt Vision & Full-Control Bridge for StockLam MCP Server.

All Qt widget inspection, screenshots, and interactive controls execute safely
on the Qt Main Thread via queued signal dispatch — including while blocking
modal dialogs (QDialog.exec() / QMessageBox.exec()) are open!
"""

import logging
import re
import time
from typing import (
    Any,
    Dict,
    List,
    Optional,
)

from PySide6.QtCore import (
    QDate,
    QDateTime,
    QEvent,
    QPoint,
    QPointF,
    Qt,
    QThread,
    QTimer,
)
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractScrollArea,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDoubleSpinBox,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QRadioButton,
    QSpinBox,
    QTableView,
    QTableWidget,
    QTabWidget,
    QTextEdit,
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


from ._common import _KEY_MAP, _MOD_MAP, _clean_text


class _ActionsMixin:
    """Interactive Qt actions (navigation, clicking, typing, keys, dialogs, scrolling)."""

    def _sleep_and_summarize(self, wait_ms: int = 200) -> Dict[str, Any]:
        ms = max(0, min(int(wait_ms or 0), 5000))
        if ms > 0:
            app = QApplication.instance()
            if app is not None and QThread.currentThread() == app.thread():
                # Avoid blocking Qt main thread if called directly in unit tests
                deadline = time.monotonic() + (ms / 1000.0)
                while time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.01)
            else:
                time.sleep(ms / 1000.0)
        return self.get_app_state()

    def navigate_page(self, page_id: Optional[int] = None, name: Optional[str] = None, wait_ms: int = 250) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            mw = self.main_window
            if not self._is_alive(mw):
                raise RuntimeError("MainWindow is not attached.")
            resolved_id = page_id
            resolved_label = ""

            if resolved_id is None and name:
                needle = str(name).strip().lower()
                if hasattr(mw, "nav_group"):
                    for btn in mw.nav_group.buttons():
                        lbl = _clean_text(btn.text().replace("&", ""))
                        tip = _clean_text(btn.toolTip())
                        if needle == lbl.lower() or needle in lbl.lower() or needle in tip.lower():
                            resolved_id = mw.nav_group.id(btn)
                            resolved_label = lbl
                            break
                if resolved_id is None:
                    raise ValueError(f"Navigation page matching '{name}' not found.")

            if resolved_id is None:
                raise ValueError("Provide either 'page_id' or 'name'.")

            if hasattr(mw, "nav_group"):
                btn = mw.nav_group.button(int(resolved_id))
                if btn is not None:
                    resolved_label = _clean_text(btn.text().replace("&", ""))
                    btn.setChecked(True)
            if hasattr(mw, "switch_page"):
                QTimer.singleShot(0, lambda pid=int(resolved_id): mw.switch_page(pid))
            else:
                raise RuntimeError("MainWindow does not expose switch_page().")
            return {"navigated_page_id": int(resolved_id), "label": resolved_label}

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def select_tab(
        self,
        tab_index: Optional[int] = None,
        tab_text: Optional[str] = None,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        target: str = "active",
        wait_ms: int = 180,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            if widget_ref or object_name:
                tw = self._resolve_widget(widget_ref=widget_ref, object_name=object_name, target=target)
            else:
                root = self._resolve_target_window(target)
                tab_widgets = [t for t in root.findChildren(QTabWidget) if self._is_alive(t) and t.isVisible()]
                if not tab_widgets:
                    raise ValueError(f"No visible QTabWidget found in target '{target}'.")
                # If tab_text is provided, pick the QTabWidget that actually contains it
                tw = tab_widgets[0]
                if tab_text:
                    needle = str(tab_text).strip().lower()
                    for cand in tab_widgets:
                        for i in range(cand.count()):
                            if needle in _clean_text(cand.tabText(i).replace("&", "")).lower():
                                tw = cand
                                break

            if not isinstance(tw, QTabWidget):
                raise ValueError(f"Target widget '{tw.__class__.__name__}' is not a QTabWidget.")

            idx = tab_index
            if idx is None and tab_text is not None:
                needle = str(tab_text).strip().lower()
                for i in range(tw.count()):
                    if needle in _clean_text(tw.tabText(i).replace("&", "")).lower():
                        idx = i
                        break
            if idx is None or idx < 0 or idx >= tw.count():
                raise ValueError(f"Tab not found (index={tab_index}, text={tab_text}).")

            tw.setCurrentIndex(int(idx))
            return {
                "tab_index": int(idx),
                "tab_text": _clean_text(tw.tabText(int(idx)).replace("&", "")),
                "object_name": tw.objectName() or "",
            }

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def click_widget(
        self,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        text: Optional[str] = None,
        target: str = "active",
        wait_ms: int = 220,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            w = self._resolve_widget(
                widget_ref=widget_ref,
                object_name=object_name,
                text=text,
                target=target,
                prefer_interactive=True,
            )
            if not w.isEnabled():
                raise ValueError(
                    f"Widget '{w.objectName() or w.__class__.__name__}' is disabled. Tooltip: '{w.toolTip()}'"
                )
            info = {
                "clicked_class": w.__class__.__name__,
                "clicked_object_name": w.objectName() or "",
                "clicked_text": _clean_text(w.text().replace("&", "")) if isinstance(w, QAbstractButton) else "",
            }

            def _trigger() -> None:
                if not self._is_alive(w):
                    return
                if isinstance(w, QAbstractButton):
                    w.click()
                else:
                    center = QPointF(w.width() / 2.0, w.height() / 2.0)
                    gpos = QPointF(w.mapToGlobal(QPoint(w.width() // 2, w.height() // 2)))
                    ev_p = QMouseEvent(
                        QEvent.MouseButtonPress, center, gpos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier
                    )
                    ev_r = QMouseEvent(
                        QEvent.MouseButtonRelease, center, gpos, Qt.LeftButton, Qt.NoButton, Qt.NoModifier
                    )
                    QApplication.sendEvent(w, ev_p)
                    QApplication.sendEvent(w, ev_r)

            # Schedule asynchronously so buttons that call QDialog.exec() NEVER deadlock the caller!
            QTimer.singleShot(0, _trigger)
            return info

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def click_point(
        self,
        x: int,
        y: int,
        button: str = "left",
        double_click: bool = False,
        target: str = "active",
        wait_ms: int = 220,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            root = self._resolve_target_window(target)
            pt = QPoint(int(x), int(y))
            child = root.childAt(pt) or root
            local_pt = child.mapFrom(root, pt)
            global_pt = root.mapToGlobal(pt)
            qt_btn = Qt.RightButton if str(button).lower() == "right" else Qt.LeftButton

            info = {
                "target_window": root.objectName() or root.__class__.__name__,
                "hit_widget": child.objectName() or child.__class__.__name__,
                "x": int(x),
                "y": int(y),
                "double_click": bool(double_click),
            }

            def _trigger() -> None:
                if not self._is_alive(child):
                    return
                lp = QPointF(local_pt)
                gp = QPointF(global_pt)
                QApplication.sendEvent(
                    child,
                    QMouseEvent(QEvent.MouseButtonPress, lp, gp, qt_btn, qt_btn, Qt.NoModifier),
                )
                QApplication.sendEvent(
                    child,
                    QMouseEvent(QEvent.MouseButtonRelease, lp, gp, qt_btn, Qt.NoButton, Qt.NoModifier),
                )
                if double_click:
                    QApplication.sendEvent(
                        child,
                        QMouseEvent(QEvent.MouseButtonDblClick, lp, gp, qt_btn, qt_btn, Qt.NoModifier),
                    )
                    QApplication.sendEvent(
                        child,
                        QMouseEvent(QEvent.MouseButtonRelease, lp, gp, qt_btn, Qt.NoButton, Qt.NoModifier),
                    )

            QTimer.singleShot(0, _trigger)
            return info

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def set_value(
        self,
        value: Any,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        text: Optional[str] = None,
        target: str = "active",
        press_enter: bool = False,
        wait_ms: int = 120,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            w = self._resolve_widget(
                widget_ref=widget_ref,
                object_name=object_name,
                text=text,
                target=target,
                prefer_interactive=True,
            )
            if not w.isEnabled():
                raise ValueError(f"Widget '{w.objectName() or w.__class__.__name__}' is disabled.")

            w.setFocus()
            if isinstance(w, QLineEdit):
                w.setText(str(value if value is not None else ""))
                if press_enter:
                    QTimer.singleShot(0, w.returnPressed.emit)
                final_val: Any = w.text()
            elif isinstance(w, (QTextEdit, QPlainTextEdit)):
                w.setPlainText(str(value if value is not None else ""))
                final_val = w.toPlainText()
            elif isinstance(w, QSpinBox):
                w.setValue(int(round(float(value))))
                final_val = w.value()
            elif isinstance(w, QDoubleSpinBox):
                w.setValue(float(value))
                final_val = w.value()
            elif isinstance(w, QComboBox):
                if isinstance(value, int) and 0 <= value < w.count():
                    w.setCurrentIndex(value)
                else:
                    needle = str(value).strip().lower()
                    matched = -1
                    for i in range(w.count()):
                        if w.itemText(i).strip().lower() == needle:
                            matched = i
                            break
                    if matched < 0:
                        for i in range(w.count()):
                            if needle in w.itemText(i).strip().lower():
                                matched = i
                                break
                    if matched >= 0:
                        w.setCurrentIndex(matched)
                    elif w.isEditable():
                        w.setEditText(str(value))
                    else:
                        raise ValueError(f"ComboBox option '{value}' not found.")
                final_val = w.currentText()
            elif isinstance(w, (QCheckBox, QRadioButton)):
                desired = value if isinstance(value, bool) else str(value).strip().lower() in ("true", "1", "yes", "on")
                w.setChecked(desired)
                final_val = bool(w.isChecked())
            elif isinstance(w, QDateEdit):
                d = QDate.fromString(str(value).strip()[:10], "yyyy-MM-dd")
                if not d.isValid():
                    raise ValueError(f"Invalid date '{value}'. Expected YYYY-MM-DD.")
                w.setDate(d)
                final_val = w.date().toString("yyyy-MM-dd")
            elif isinstance(w, QDateTimeEdit):
                dt = QDateTime.fromString(str(value).strip(), "yyyy-MM-dd HH:mm:ss")
                if not dt.isValid():
                    dt = QDateTime.fromString(str(value).strip()[:10], "yyyy-MM-dd")
                if not dt.isValid():
                    raise ValueError(f"Invalid datetime '{value}'.")
                w.setDateTime(dt)
                final_val = w.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            else:
                raise ValueError(f"Widget '{w.__class__.__name__}' does not accept value input.")

            return {
                "widget_class": w.__class__.__name__,
                "object_name": w.objectName() or "",
                "value": final_val,
            }

        res = self.run_on_ui(_op)
        if press_enter or wait_ms > 0:
            res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def select_table_row(
        self,
        row: int,
        col: int = 0,
        double_click: bool = False,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        target: str = "active",
        wait_ms: int = 220,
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

            r = int(row)
            c = int(col or 0)
            if isinstance(w, QTableWidget):
                if r < 0 or r >= w.rowCount():
                    raise ValueError(f"Row {r} out of range (0..{w.rowCount() - 1}).")
                w.selectRow(r)
                w.setCurrentCell(r, min(c, max(0, w.columnCount() - 1)))
                if double_click:
                    QTimer.singleShot(0, lambda rr=r, cc=c: w.cellDoubleClicked.emit(rr, cc))
            elif isinstance(w, QTableView):
                m = w.model()
                if m is None or r < 0 or r >= m.rowCount():
                    raise ValueError(f"Row {r} out of range.")
                idx = m.index(r, min(c, max(0, m.columnCount() - 1)))
                w.selectRow(r)
                w.setCurrentIndex(idx)
                if double_click:
                    QTimer.singleShot(0, lambda ix=idx: w.doubleClicked.emit(ix))
            else:
                raise ValueError(f"Widget '{w.__class__.__name__}' is not a table.")

            return {"object_name": w.objectName() or "", "row": r, "col": c, "double_click": bool(double_click)}

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def press_key(
        self,
        key: str,
        modifiers: Optional[List[str]] = None,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        target: str = "active",
        wait_ms: int = 180,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            if widget_ref or object_name:
                w = self._resolve_widget(widget_ref=widget_ref, object_name=object_name, target=target)
                w.setFocus()
            else:
                w = QApplication.focusWidget()
                if not self._is_alive(w):
                    w = self._resolve_target_window(target)

            k_clean = str(key or "").strip()
            k_low = k_clean.lower()
            qt_mods = Qt.NoModifier
            for m in modifiers or []:
                mod = _MOD_MAP.get(str(m).strip().lower())
                if mod is not None:
                    qt_mods |= mod

            if k_low in _KEY_MAP:
                qt_key = _KEY_MAP[k_low]
                key_text = "\r" if qt_key == Qt.Key_Return else (" " if qt_key == Qt.Key_Space else "")
            elif len(k_clean) == 1:
                qt_key = getattr(Qt, f"Key_{k_clean.upper()}", Qt.Key_unknown)
                key_text = k_clean
            else:
                raise ValueError(f"Unsupported key '{key}'.")

            def _trigger() -> None:
                if not self._is_alive(w):
                    return
                ev_p = QKeyEvent(QEvent.KeyPress, qt_key, qt_mods, key_text)
                ev_r = QKeyEvent(QEvent.KeyRelease, qt_key, qt_mods, key_text)
                QApplication.sendEvent(w, ev_p)
                QApplication.sendEvent(w, ev_r)

            QTimer.singleShot(0, _trigger)
            return {"key": k_clean, "modifiers": list(modifiers or []), "target": w.objectName() or w.__class__.__name__}

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def handle_dialog(
        self,
        action: str = "accept",
        button_text: Optional[str] = None,
        wait_ms: int = 200,
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            dlg = self._resolve_target_window("modal")
            act = str(action or "accept").strip().lower()
            info = {
                "dialog_class": dlg.__class__.__name__,
                "dialog_title": _clean_text(dlg.windowTitle()),
                "action": act,
            }

            def _safe_click(target_btn: QAbstractButton) -> None:
                try:
                    if self._is_alive(dlg) and self._is_alive(target_btn):
                        target_btn.click()
                except RuntimeError:
                    pass

            def _safe_dialog_action(method_name: str) -> None:
                try:
                    if self._is_alive(dlg):
                        getattr(dlg, method_name)()
                except RuntimeError:
                    pass

            if act == "click_button" and button_text:
                needle = str(button_text).strip().lower()
                btn = None
                for b in dlg.findChildren(QAbstractButton):
                    if self._is_alive(b) and b.isVisible() and b.isEnabled():
                        if needle in _clean_text(b.text().replace("&", "")).lower():
                            btn = b
                            break
                if btn is None:
                    raise ValueError(f"Dialog button matching '{button_text}' not found.")
                info["button_clicked"] = _clean_text(btn.text().replace("&", ""))
                QTimer.singleShot(0, lambda b=btn: _safe_click(b))
            elif act == "accept":
                if isinstance(dlg, QMessageBox):
                    btn = dlg.defaultButton() or (dlg.buttons()[0] if dlg.buttons() else None)
                    if btn is not None and self._is_alive(btn):
                        QTimer.singleShot(0, lambda b=btn: _safe_click(b))
                    else:
                        QTimer.singleShot(0, lambda: _safe_dialog_action("accept"))
                elif isinstance(dlg, QDialog):
                    QTimer.singleShot(0, lambda: _safe_dialog_action("accept"))
                else:
                    QTimer.singleShot(0, lambda: _safe_dialog_action("close"))
            elif act == "reject":
                if isinstance(dlg, QDialog):
                    QTimer.singleShot(0, lambda: _safe_dialog_action("reject"))
                else:
                    QTimer.singleShot(0, lambda: _safe_dialog_action("close"))
            else:
                raise ValueError("action must be 'accept', 'reject', or 'click_button'.")
            return info

        res = self.run_on_ui(_op)
        res["state"] = self._sleep_and_summarize(wait_ms)
        return res

    def scroll_widget(
        self,
        direction: str = "down",
        amount: int = 3,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        target: str = "active",
    ) -> Dict[str, Any]:
        def _op() -> Dict[str, Any]:
            if widget_ref or object_name:
                w = self._resolve_widget(widget_ref=widget_ref, object_name=object_name, target=target)
            else:
                root = self._resolve_target_window(target)
                areas = [a for a in root.findChildren(QAbstractScrollArea) if self._is_alive(a) and a.isVisible()]
                if not areas:
                    raise ValueError(f"No scrollable widget found in target '{target}'.")
                w = areas[0]

            if not isinstance(w, QAbstractScrollArea):
                # Walk up to parent scroll area
                p = w.parentWidget()
                while p is not None and not isinstance(p, QAbstractScrollArea):
                    p = p.parentWidget()
                if p is None:
                    raise ValueError("Target widget is not scrollable.")
                w = p

            sb = w.verticalScrollBar()
            step = max(1, int(amount or 3)) * max(20, sb.singleStep())
            d = str(direction or "down").strip().lower()
            if d == "top":
                sb.setValue(sb.minimum())
            elif d == "bottom":
                sb.setValue(sb.maximum())
            elif d == "up":
                sb.setValue(max(sb.minimum(), sb.value() - step))
            else:
                sb.setValue(min(sb.maximum(), sb.value() + step))

            return {
                "object_name": w.objectName() or w.__class__.__name__,
                "scroll_value": sb.value(),
                "scroll_min": sb.minimum(),
                "scroll_max": sb.maximum(),
            }

        return self.run_on_ui(_op)

    def wait(self, ms: int = 300) -> Dict[str, Any]:
        return self._sleep_and_summarize(ms)
