# -*- coding: utf-8 -*-
"""
Thread-safe PySide6/Qt Vision & Full-Control Bridge for StockLam MCP Server.

All Qt widget inspection, screenshots, and interactive controls execute safely
on the Qt Main Thread via queued signal dispatch — including while blocking
modal dialogs (QDialog.exec() / QMessageBox.exec()) are open!
"""

import logging
import re
import threading
import weakref
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import (
    QEvent,
    QObject,
    Qt,
    QThread,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QSpinBox,
    QTabBar,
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


class _BridgeCoreMixin:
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
