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
import threading
import time
import weakref
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QDate,
    QDateTime,
    QEvent,
    QIODevice,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractScrollArea,
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabBar,
    QTableView,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QToolButton,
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


def _clean_text(raw: Any, max_len: int = 240) -> str:
    txt = str(raw or "")
    if "<" in txt and ">" in txt:
        txt = _HTML_TAG_RE.sub(" ", txt)
    txt = " ".join(txt.split()).strip()
    if len(txt) > max_len:
        return txt[: max_len - 1] + "…"
    return txt


_INVOKE_EVENT_TYPE = QEvent.Type(QEvent.registerEventType())


class _InvokeEvent(QEvent):
    def __init__(self, fn: Callable[[], Any], box: Dict[str, Any], ev: threading.Event):
        super().__init__(_INVOKE_EVENT_TYPE)
        self.fn = fn
        self.box = box
        self.ev = ev


class _MainThreadInvoker(QObject):
    """Lives on the Qt GUI thread and runs callables posted from any Python worker thread."""

    def customEvent(self, event: QEvent) -> None:
        if isinstance(event, _InvokeEvent):
            try:
                event.box["value"] = event.fn()
            except Exception as exc:
                event.box["error"] = exc
            finally:
                event.ev.set()
            return
        super().customEvent(event)

    def call(self, fn: Callable[[], Any], timeout: float = 15.0) -> Any:
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("QApplication is not running.")
        if QThread.currentThread() == self.thread():
            return fn()
        box: Dict[str, Any] = {}
        ev = threading.Event()
        QApplication.postEvent(self, _InvokeEvent(fn, box, ev))
        if not ev.wait(timeout=timeout):
            raise TimeoutError(f"Qt main thread did not respond within {timeout}s.")
        if "error" in box:
            raise box["error"]
        return box.get("value")


class QtMcpBridge:
    """Full-vision & full-control bridge attached to StockLam's Qt application."""

    def __init__(self, main_window: Optional[QWidget] = None, data_manager: Any = None):
        self._main_window_ref: Optional[weakref.ref] = (
            weakref.ref(main_window) if main_window is not None else None
        )
        self.data_manager = data_manager
        self._invoker: Optional[_MainThreadInvoker] = None
        self._widget_registry: Dict[str, weakref.ref] = {}
        self._window_registry: Dict[str, weakref.ref] = {}
        self._ensure_invoker()

    def _ensure_invoker(self) -> Optional[_MainThreadInvoker]:
        app = QApplication.instance()
        if app is None:
            return None
        if self._invoker is None:
            inv = _MainThreadInvoker()
            if inv.thread() != app.thread():
                inv.moveToThread(app.thread())
            self._invoker = inv
        return self._invoker

    def attach_window(self, main_window: Optional[QWidget], data_manager: Any = None) -> None:
        self._main_window_ref = weakref.ref(main_window) if main_window is not None else None
        if data_manager is not None:
            self.data_manager = data_manager
        self._ensure_invoker()

    @property
    def main_window(self) -> Optional[QWidget]:
        if self._main_window_ref is None:
            return None
        try:
            w = self._main_window_ref()
            if w is not None:
                # Verify C++ Qt object is still alive
                _ = w.objectName()
                return w
        except RuntimeError:
            self._main_window_ref = None
        return None

    def run_on_ui(self, fn: Callable[[], Any], timeout: float = 15.0) -> Any:
        inv = self._ensure_invoker()
        if inv is None:
            raise RuntimeError("Qt GUI is not initialized.")
        return inv.call(fn, timeout=timeout)

    # ------------------------------------------------------------------
    # Target Window & Widget Resolution (Must run on Qt Main Thread)
    # ------------------------------------------------------------------

    @staticmethod
    def _is_alive(widget: Optional[QWidget]) -> bool:
        if widget is None:
            return False
        try:
            _ = widget.objectName()
            return True
        except RuntimeError:
            return False

    def _get_top_windows(self) -> List[QWidget]:
        app = QApplication.instance()
        if app is None:
            return []
        wins: List[QWidget] = []
        for w in app.topLevelWidgets():
            if not self._is_alive(w):
                continue
            if w.isVisible():
                wins.append(w)
        mw = self.main_window
        if mw is not None and mw not in wins and self._is_alive(mw):
            wins.insert(0, mw)
        return wins

    def _resolve_target_window(self, target: str = "active") -> QWidget:
        app = QApplication.instance()
        t = str(target or "active").strip()
        t_low = t.lower()

        if t_low == "modal":
            modal = app.activeModalWidget() if app else None
            if self._is_alive(modal):
                return modal
            for w in reversed(self._get_top_windows()):
                if isinstance(w, QDialog) and w.isVisible():
                    return w
            raise ValueError("No active modal dialog is currently open.")

        if t_low == "main":
            mw = self.main_window
            if self._is_alive(mw):
                return mw
            for w in self._get_top_windows():
                if isinstance(w, QMainWindow):
                    return w
            wins = self._get_top_windows()
            if wins:
                return wins[0]
            raise RuntimeError("No main window found.")

        if t_low == "active":
            if app is not None:
                for candidate in (
                    app.activePopupWidget(),
                    app.activeModalWidget(),
                    app.activeWindow(),
                ):
                    if self._is_alive(candidate) and candidate.isVisible():
                        return candidate
            # Fallback: prefer any visible QDialog over MainWindow
            visible_wins = self._get_top_windows()
            for w in reversed(visible_wins):
                if isinstance(w, QDialog) and w.isVisible():
                    return w
            mw = self.main_window
            if self._is_alive(mw):
                return mw
            if visible_wins:
                return visible_wins[0]
            raise RuntimeError("No active Qt window found.")

        # Specific window ref_id or objectName or title match
        if t in self._window_registry:
            w = self._window_registry[t]()
            if self._is_alive(w):
                return w
        for w in self._get_top_windows():
            if w.objectName() == t or t_low in (w.windowTitle() or "").lower():
                return w
        raise ValueError(f"Target window '{target}' not found.")

    def _resolve_widget(
        self,
        widget_ref: Optional[str] = None,
        object_name: Optional[str] = None,
        text: Optional[str] = None,
        target: str = "active",
        prefer_interactive: bool = False,
    ) -> QWidget:
        if widget_ref:
            ref_key = str(widget_ref).strip()
            wr = self._widget_registry.get(ref_key)
            w = wr() if wr else None
            if self._is_alive(w):
                return w
            raise ValueError(
                f"Widget ref '{ref_key}' is no longer valid. Call inspect_ui to refresh widget refs."
            )

        root = self._resolve_target_window(target)

        if object_name:
            name_clean = str(object_name).strip()
            if root.objectName() == name_clean:
                return root
            matches = root.findChildren(QWidget, name_clean)
            visible = [m for m in matches if self._is_alive(m) and m.isVisible()]
            if visible:
                return visible[0]
            alive = [m for m in matches if self._is_alive(m)]
            if alive:
                return alive[0]
            raise ValueError(f"Widget with objectName='{name_clean}' not found in target '{target}'.")

        if text:
            needle = str(text).strip().lower()
            exact_hits: List[Tuple[int, QWidget]] = []
            partial_hits: List[Tuple[int, QWidget]] = []

            for child in [root] + list(root.findChildren(QWidget)):
                if not self._is_alive(child) or not child.isVisible():
                    continue
                label_candidates = self._widget_searchable_texts(child)
                if not label_candidates:
                    continue
                is_inter = isinstance(
                    child,
                    (
                        QAbstractButton,
                        QLineEdit,
                        QComboBox,
                        QSpinBox,
                        QDoubleSpinBox,
                        QDateEdit,
                        QTextEdit,
                        QPlainTextEdit,
                        QTabWidget,
                        QTabBar,
                    ),
                )
                priority = 0 if (prefer_interactive and is_inter) else (1 if is_inter else 2)
                for cand in label_candidates:
                    cl = cand.lower()
                    if cl == needle:
                        exact_hits.append((priority, child))
                        break
                    if needle in cl:
                        partial_hits.append((priority, child))
                        break

            if exact_hits:
                exact_hits.sort(key=lambda pair: pair[0])
                return exact_hits[0][1]
            if partial_hits:
                partial_hits.sort(key=lambda pair: pair[0])
                return partial_hits[0][1]
            raise ValueError(f"No visible widget matching text='{text}' found in target '{target}'.")

        return root

    @staticmethod
    def _widget_searchable_texts(w: QWidget) -> List[str]:
        out: List[str] = []
        if isinstance(w, QAbstractButton):
            t = _clean_text(w.text().replace("&", ""))
            if t:
                out.append(t)
        elif isinstance(w, QLabel):
            t = _clean_text(w.text())
            if t:
                out.append(t)
        elif isinstance(w, QLineEdit):
            if w.placeholderText():
                out.append(_clean_text(w.placeholderText()))
        elif isinstance(w, QGroupBox):
            if w.title():
                out.append(_clean_text(w.title()))
        elif isinstance(w, QComboBox):
            if w.currentText():
                out.append(_clean_text(w.currentText()))
        if w.toolTip():
            out.append(_clean_text(w.toolTip()))
        if w.accessibleName():
            out.append(_clean_text(w.accessibleName()))
        return out

    # ------------------------------------------------------------------
    # Vision & Introspection Helpers
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Interactive Full-Control Actions (Safe with Modal Dialogs!)
    # ------------------------------------------------------------------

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
