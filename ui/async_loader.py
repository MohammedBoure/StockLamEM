# -*- coding: utf-8 -*-
"""
Crash-proof asynchronous UI loader for PySide6.

Runs read-only database / I/O fetch functions on a dedicated bounded QThreadPool
(`_UI_LOADER_POOL`, max 4 threads) and delivers results safely back to the main
Qt GUI thread via queued signals (`Qt.QueuedConnection`), guarded against:
  - stale/superseded requests (per-(owner, key) generation counter),
  - destroyed Qt widgets/objects (`shiboken6.isValid(owner)`),
  - premature PySide6 GC of in-flight runnables/signal bridges (`_IN_FLIGHT`),
  - application shutdown / logout (`_SHUTTING_DOWN` + epoch invalidation),
  - synchronous unit tests (`is_sync_test_mode()` executes inline by default).
"""

import logging
import os
import threading
import weakref
from typing import Any, Callable, Optional, Set, Tuple, TypeVar

import shiboken6
from PySide6.QtCore import QEvent, QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QApplication, QBoxLayout, QLayout, QProgressBar, QWidget

logger = logging.getLogger("StockLam.UI.AsyncLoader")

T = TypeVar("T")

# Dedicated pool so UI background reads never starve the MySQL connection pool.
_UI_LOADER_POOL = QThreadPool()
_UI_LOADER_POOL.setMaxThreadCount(4)

# Strong-reference registry for in-flight (runnable, bridge, epoch) tuples so
# PySide6/Python GC never destroys signal bridges before queued delivery.
_IN_FLIGHT: Set[Tuple[Any, Any, int]] = set()
_IN_FLIGHT_LOCK = threading.Lock()

# Global shutdown flag and monotonic session epoch (bumped on shutdown/reset).
_SHUTTING_DOWN: bool = False
_LOADER_EPOCH: int = 0
_STATE_LOCK = threading.Lock()

# Weak reference to the QApplication instance whose aboutToQuit is hooked.
_QUIT_HOOKED_APP_REF: Optional[Any] = None

_LOADING_BAR_HEIGHT_PX = 3
_LOADING_BAR_QSS = """
QProgressBar#AsyncLoadingBar {
    background-color: rgba(13, 148, 136, 0.14);
    border: none;
    border-radius: 1px;
    min-height: 3px;
    max-height: 3px;
}
QProgressBar#AsyncLoadingBar::chunk {
    background-color: #0D9488;
    border-radius: 1px;
}
"""


def is_sync_test_mode() -> bool:
    """Return True during pytest runs unless async mode is explicitly forced."""
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) and (
        os.environ.get("STOCKLAM_FORCE_ASYNC_IN_TESTS") != "1"
    )


def _is_owner_alive(owner: Any) -> bool:
    """Safely check whether an owner (QObject/QWidget or plain Python object) is alive."""
    if owner is None:
        return False
    if isinstance(owner, QObject):
        return bool(shiboken6.isValid(owner))
    return True


def _ensure_quit_hook() -> None:
    """Auto-connect QApplication.aboutToQuit to shutdown_async_loader() once per app."""
    global _QUIT_HOOKED_APP_REF
    app = QApplication.instance()
    if app is None:
        return
    if _QUIT_HOOKED_APP_REF is not None and _QUIT_HOOKED_APP_REF() is app:
        return
    try:
        app.aboutToQuit.connect(shutdown_async_loader)
        _QUIT_HOOKED_APP_REF = weakref.ref(app)
    except Exception:
        logger.debug("Could not hook QApplication.aboutToQuit for async loader.", exc_info=True)


def _bump_generation(owner: Any, key: str) -> int:
    """Increment and return the generation counter for (owner, key)."""
    gens = getattr(owner, "_async_gen", None)
    if not isinstance(gens, dict):
        gens = {}
        setattr(owner, "_async_gen", gens)
    gen = int(gens.get(key, 0)) + 1
    gens[key] = gen
    return gen


def cancel_async(owner: Any, key: Optional[str] = None) -> None:
    """Invalidate in-flight async requests for `owner` (one key or all keys)."""
    if owner is None or not _is_owner_alive(owner):
        return
    gens = getattr(owner, "_async_gen", None)
    if not isinstance(gens, dict):
        if key is not None:
            _bump_generation(owner, key)
        return
    if key is not None:
        gens[key] = int(gens.get(key, 0)) + 1
    else:
        for existing_key in list(gens.keys()):
            gens[existing_key] = int(gens.get(existing_key, 0)) + 1


class _SignalBridge(QObject):
    """Main-thread QObject receiver delivering background results via Qt.QueuedConnection."""

    completed = Signal(bool, object)

    def __init__(
        self,
        owner: Any,
        key: str,
        gen: int,
        epoch: int,
        on_success: Optional[Callable[[Any], None]],
        on_error: Optional[Callable[[Exception], None]],
        on_loading: Optional[Callable[[bool], None]],
    ) -> None:
        super().__init__()
        self._owner = owner
        self._key = key
        self._gen = gen
        self._epoch = epoch
        self._on_success = on_success
        self._on_error = on_error
        self._on_loading = on_loading
        self._handle: Optional[Tuple[Any, Any, int]] = None
        self.completed.connect(self._deliver, Qt.QueuedConnection)

    def set_handle(self, handle: Tuple[Any, Any, int]) -> None:
        self._handle = handle

    def _is_still_latest(self) -> bool:
        if _SHUTTING_DOWN or self._epoch != _LOADER_EPOCH:
            return False
        if not _is_owner_alive(self._owner):
            return False
        gens = getattr(self._owner, "_async_gen", None)
        return isinstance(gens, dict) and gens.get(self._key) == self._gen

    @Slot(bool, object)
    def _deliver(self, ok: bool, payload: Any) -> None:
        handle = self._handle
        owner = self._owner
        on_success = self._on_success
        on_error = self._on_error
        on_loading = self._on_loading

        try:
            if not self._is_still_latest():
                return

            try:
                if ok:
                    if callable(on_success):
                        on_success(payload)
                else:
                    if callable(on_error):
                        on_error(payload)
                    else:
                        logger.error(
                            "Async loader task '%s' failed: %s",
                            self._key,
                            payload,
                            exc_info=payload if isinstance(payload, BaseException) else None,
                        )
            except Exception:
                logger.exception("Unhandled error in async loader callback for key=%r", self._key)
            finally:
                if callable(on_loading) and self._is_still_latest():
                    try:
                        on_loading(False)
                    except Exception:
                        logger.exception(
                            "Unhandled error in on_loading(False) for key=%r", self._key
                        )
        finally:
            if handle is not None:
                with _IN_FLIGHT_LOCK:
                    _IN_FLIGHT.discard(handle)
            self._handle = None
            self._owner = None
            self._on_success = None
            self._on_error = None
            self._on_loading = None
            if shiboken6.isValid(self):
                self.deleteLater()


class _AsyncRunnable(QRunnable):
    """Worker runnable executing pure-Python fetch_fn on _UI_LOADER_POOL."""

    def __init__(
        self,
        fetch_fn: Callable[[], Any],
        bridge: _SignalBridge,
        epoch: int,
    ) -> None:
        super().__init__()
        # Python owns lifetime via _IN_FLIGHT so C++ worker never deletes wrapper prematurely.
        self.setAutoDelete(False)
        self._fetch_fn = fetch_fn
        self._bridge = bridge
        self._epoch = epoch

    def run(self) -> None:
        if _SHUTTING_DOWN:
            return

        if self._epoch != _LOADER_EPOCH:
            self._emit_result(False, None)
            return

        try:
            result = self._fetch_fn()
            ok = True
            payload: Any = result
        except Exception as exc:
            ok = False
            payload = exc

        if _SHUTTING_DOWN:
            return

        self._emit_result(ok, payload)

    def _emit_result(self, ok: bool, payload: Any) -> None:
        bridge = self._bridge
        if bridge is None:
            return
        try:
            if shiboken6.isValid(bridge):
                bridge.completed.emit(ok, payload)
        except RuntimeError:
            # Qt application / bridge torn down concurrently during exit.
            pass


def run_async(
    owner: Any,
    key: str,
    fetch_fn: Callable[[], T],
    on_success: Optional[Callable[[T], None]],
    on_error: Optional[Callable[[Exception], None]] = None,
    on_loading: Optional[Callable[[bool], None]] = None,
) -> int:
    """
    Execute `fetch_fn` asynchronously on `_UI_LOADER_POOL` and deliver the result
    to `on_success` / `on_error` on the main GUI thread.

    - Increments `owner._async_gen[key]` and drops stale/superseded completions.
    - Runs synchronously inline during pytest (`is_sync_test_mode() == True`) so
      existing unit tests remain 100% deterministic.
    - Returns the captured generation integer for `(owner, key)`.
    """
    _ensure_quit_hook()

    if owner is None or not _is_owner_alive(owner):
        return 0

    gen = _bump_generation(owner, key)

    if is_sync_test_mode():
        if callable(on_loading):
            on_loading(True)
        try:
            try:
                result = fetch_fn()
                failed = False
                err: Optional[Exception] = None
            except Exception as exc:
                result = None  # type: ignore[assignment]
                failed = True
                err = exc

            is_latest = (
                _is_owner_alive(owner)
                and isinstance(getattr(owner, "_async_gen", None), dict)
                and owner._async_gen.get(key) == gen
            )
            if is_latest:
                if failed:
                    if callable(on_error):
                        on_error(err)  # type: ignore[arg-type]
                    else:
                        logger.error(
                            "Sync test async-loader task '%s' failed: %s",
                            key,
                            err,
                            exc_info=err,
                        )
                elif callable(on_success):
                    on_success(result)
        finally:
            is_latest = (
                _is_owner_alive(owner)
                and isinstance(getattr(owner, "_async_gen", None), dict)
                and owner._async_gen.get(key) == gen
            )
            if callable(on_loading) and is_latest:
                on_loading(False)
        return gen

    with _STATE_LOCK:
        if _SHUTTING_DOWN:
            return gen
        epoch = _LOADER_EPOCH

    if callable(on_loading):
        try:
            on_loading(True)
        except Exception:
            logger.exception("Unhandled error in on_loading(True) for key=%r", key)

    bridge = _SignalBridge(
        owner=owner,
        key=key,
        gen=gen,
        epoch=epoch,
        on_success=on_success,
        on_error=on_error,
        on_loading=on_loading,
    )
    runnable = _AsyncRunnable(fetch_fn=fetch_fn, bridge=bridge, epoch=epoch)
    handle = (runnable, bridge, epoch)
    bridge.set_handle(handle)

    with _IN_FLIGHT_LOCK:
        _IN_FLIGHT.add(handle)

    _UI_LOADER_POOL.start(runnable)
    return gen


class _TopEdgeOverlayFilter(QObject):
    """Keeps an overlay loading bar flush along the top edge of its parent widget."""

    def __init__(self, parent_widget: QWidget, bar: QProgressBar) -> None:
        super().__init__(parent_widget)
        self._bar = bar

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()
        if etype in (QEvent.Resize, QEvent.Show):
            if (
                isinstance(watched, QWidget)
                and shiboken6.isValid(watched)
                and shiboken6.isValid(self._bar)
            ):
                self._bar.setGeometry(0, 0, watched.width(), self._bar.height())
                if not self._bar.isHidden():
                    self._bar.raise_()
        return False


def attach_loading_bar(
    parent_widget: QWidget,
    layout: Optional[QLayout] = None,
) -> QProgressBar:
    """
    Create and attach a sleek 3px indeterminate teal (#0D9488) QProgressBar.

    - Hidden by default (`setRange(0, 0)`).
    - When `layout` is None, attaches as a zero-jump top-edge overlay synced to
      `parent_widget` width via an event filter (reuses existing overlay if already attached).
    - When `layout` is provided, inserts at top of the layout with
      `retainSizeWhenHidden(True)` so toggling never causes a vertical jump.
    """
    if layout is None:
        existing = getattr(parent_widget, "_async_loading_bar", None)
        if isinstance(existing, QProgressBar) and shiboken6.isValid(existing):
            return existing

    bar = QProgressBar(parent_widget)
    bar.setObjectName("AsyncLoadingBar")
    bar.setTextVisible(False)
    bar.setRange(0, 0)
    bar.setFixedHeight(_LOADING_BAR_HEIGHT_PX)
    bar.setStyleSheet(_LOADING_BAR_QSS)
    bar.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    if layout is not None:
        sp = bar.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        bar.setSizePolicy(sp)
        bar._is_overlay = False  # type: ignore[attr-defined]
        if isinstance(layout, QBoxLayout):
            layout.insertWidget(0, bar)
        else:
            layout.addWidget(bar)
    else:
        bar._is_overlay = True  # type: ignore[attr-defined]
        bar.setGeometry(0, 0, max(0, parent_widget.width()), _LOADING_BAR_HEIGHT_PX)
        overlay_filter = _TopEdgeOverlayFilter(parent_widget, bar)
        parent_widget.installEventFilter(overlay_filter)
        bar._overlay_filter = overlay_filter  # type: ignore[attr-defined]
        parent_widget._async_loading_bar = bar  # type: ignore[attr-defined]

    bar.hide()
    return bar


def set_loading(bar: Optional[QProgressBar], active: bool) -> None:
    """Safely toggle visibility of a loading bar created by `attach_loading_bar`."""
    if bar is None or not _is_owner_alive(bar):
        return
    if active:
        if getattr(bar, "_is_overlay", False):
            parent = bar.parentWidget()
            if parent is not None and shiboken6.isValid(parent):
                bar.setGeometry(0, 0, parent.width(), bar.height())
            bar.raise_()
        if bar.minimum() != 0 or bar.maximum() != 0:
            bar.setRange(0, 0)
        bar.show()
    else:
        bar.hide()


def shutdown_async_loader(timeout_ms: int = 1500) -> None:
    """
    Stop accepting new async UI loads, cancel queued tasks, and briefly wait
    for active worker runnables to finish cleanly before exit/logout.
    """
    global _SHUTTING_DOWN, _LOADER_EPOCH
    with _STATE_LOCK:
        _SHUTTING_DOWN = True
        _LOADER_EPOCH += 1
        current_epoch = _LOADER_EPOCH

    try:
        _UI_LOADER_POOL.clear()
        _UI_LOADER_POOL.waitForDone(max(0, int(timeout_ms)))
    except Exception:
        logger.debug("Error waiting for _UI_LOADER_POOL during shutdown.", exc_info=True)

    # Clean up cancelled/finished handles on the main thread when pool has drained.
    if _UI_LOADER_POOL.activeThreadCount() == 0:
        with _IN_FLIGHT_LOCK:
            stale = [h for h in _IN_FLIGHT if h[2] != current_epoch]
            for h in stale:
                _IN_FLIGHT.discard(h)
        for _runnable, bridge, _ep in stale:
            try:
                if bridge is not None and shiboken6.isValid(bridge):
                    bridge.deleteLater()
            except Exception:
                pass


def reset_async_loader() -> None:
    """Re-arm the async loader after a logout/shutdown for a new session or test."""
    global _SHUTTING_DOWN, _LOADER_EPOCH
    with _STATE_LOCK:
        _LOADER_EPOCH += 1
        _SHUTTING_DOWN = False


_ensure_quit_hook()

__all__ = [
    "_UI_LOADER_POOL",
    "_IN_FLIGHT",
    "is_sync_test_mode",
    "run_async",
    "cancel_async",
    "attach_loading_bar",
    "set_loading",
    "shutdown_async_loader",
    "reset_async_loader",
]
