# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/warehouse_task_dialog.py
===================================================
Ultra-clean Voice Message Dispatcher for StockLam Warehouse:
- Admin mode (inbox_only=False): Pick worker -> Record voice -> Send.
- Magasinier mode (inbox_only=True): Listen -> Mark Done (✓ تم).
"""

from __future__ import annotations

import logging
import os
import tempfile
from datetime import datetime, timedelta
from typing import Any, List, Optional

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QFont
from PySide6.QtMultimedia import (
    QAudioInput,
    QAudioOutput,
    QMediaCaptureSession,
    QMediaFormat,
    QMediaPlayer,
    QMediaRecorder,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from i18n import get_translator, is_rtl, tr
from ui.theme_tokens import CLEAN_TABLE_QSS, COMBO_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, fit_dialog_to_screen


def ensure_warehouse_tasks_schema(db: Any) -> None:
    if not db:
        return
    with db.get_db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS Warehouse_Tasks (
                    Task_ID INT NOT NULL AUTO_INCREMENT,
                    Task_Code VARCHAR(40) NOT NULL,
                    Worker_Name VARCHAR(120) NOT NULL,
                    Task_Text TEXT NOT NULL,
                    Deadline_At DATETIME NULL,
                    Status VARCHAR(20) DEFAULT 'PENDING',
                    Printer_Name VARCHAR(160) DEFAULT '',
                    Created_By VARCHAR(120) DEFAULT 'Admin',
                    Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                    Done_At DATETIME NULL,
                    Audio_Blob LONGBLOB NULL,
                    Audio_Ext VARCHAR(12) NULL,
                    PRIMARY KEY (Task_ID),
                    KEY idx_wt_status (Status),
                    KEY idx_wt_worker (Worker_Name)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
                """
            )
            for col_sql in (
                "ALTER TABLE Warehouse_Tasks ADD COLUMN Audio_Blob LONGBLOB NULL",
                "ALTER TABLE Warehouse_Tasks ADD COLUMN Audio_Ext VARCHAR(12) NULL",
            ):
                try:
                    cur.execute(col_sql)
                except Exception:
                    pass
            conn.commit()
        finally:
            cur.close()


class WarehouseTaskDialog(QDialog):
    """Minimal, balanced Voice-Only Dispatcher (Admin) & Inbox (Magasinier)."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None, inbox_only: bool = False) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.inbox_only = bool(inbox_only)
        ensure_warehouse_tasks_schema(self.db)
        self.setStyleSheet("QDialog { background:#F1F5F9; }")

        self._rec_file: Optional[str] = None
        self._rec_seconds = 0
        self._is_recording = False
        self._rec_state = "ready"
        self._last_sent_worker = ""
        self._capture_session: Optional[QMediaCaptureSession] = None
        self._audio_input: Optional[QAudioInput] = None
        self._recorder: Optional[QMediaRecorder] = None
        self._player: Optional[QMediaPlayer] = None
        self._audio_output: Optional[QAudioOutput] = None
        self._current_play_btn: Optional[QPushButton] = None
        self._current_play_path: Optional[str] = None
        self._rec_timer = QTimer(self)
        self._rec_timer.setInterval(1000)
        self._rec_timer.timeout.connect(self._on_rec_tick)

        self._init_media()
        self._build_ui()
        self.retranslate_ui()
        get_translator().connect_retranslate(self, self.retranslate_ui)
        if not self.inbox_only:
            self._load_workers()
        self._refresh_history()
        fit_dialog_to_screen(self, 640, 480 if self.inbox_only else 600)

    def _init_media(self) -> None:
        try:
            self._audio_output = QAudioOutput(self)
            self._audio_output.setVolume(1.0)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_output)
            self._player.errorOccurred.connect(self._on_player_error)
            self._player.playbackStateChanged.connect(self._on_playback_state_changed)
        except Exception as exc:
            logging.warning("Audio playback unavailable: %s", exc)

    def _on_player_error(self, _err, err_str: str) -> None:
        logging.warning("QMediaPlayer error: %s", err_str)
        if self._current_play_path and os.path.exists(self._current_play_path):
            try:
                os.startfile(self._current_play_path)
            except Exception:
                QMessageBox.warning(self, tr("desks.warehouse_task.play_error_title"), str(err_str))

    def _on_playback_state_changed(self, state) -> None:
        if not self._current_play_btn:
            return
        try:
            if state == QMediaPlayer.PlaybackState.PlayingState:
                self._current_play_btn.setText(tr("desks.warehouse_task.btn_stop"))
            else:
                self._current_play_btn.setText(tr("desks.warehouse_task.btn_play"))
        except RuntimeError:
            self._current_play_btn = None

    def _card(self) -> QFrame:
        f = QFrame()
        f.setStyleSheet(
            "QFrame { background:#FFFFFF; border:1px solid #E2E8F0; border-radius:12px; }"
            "QLabel { border:none; background:transparent; }"
        )
        return f

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        if self.inbox_only:
            self._hdr_inbox = QLabel()
            self._hdr_inbox.setAlignment(Qt.AlignCenter)
            self._hdr_inbox.setStyleSheet(
                "background:#FEF3C7; color:#92400E; border:1.5px solid #F59E0B; "
                "border-radius:10px; padding:10px 14px; font-size:13.5px; font-weight:900;"
            )
            root.addWidget(self._hdr_inbox)
        else:
            # Card 1: Worker selection (single clean dropdown + add button)
            c1 = self._card()
            c1_lay = QHBoxLayout(c1)
            c1_lay.setContentsMargins(14, 12, 14, 12)
            c1_lay.setSpacing(10)

            self._lbl_worker = QLabel()
            self._lbl_worker.setStyleSheet("font-size:14px; font-weight:900; color:#0F172A;")
            c1_lay.addWidget(self._lbl_worker)

            self.cmb_worker = QComboBox()
            self.cmb_worker.setFixedHeight(42)
            self.cmb_worker.setStyleSheet(COMBO_QSS + "QComboBox { font-size:14px; font-weight:700; }")
            c1_lay.addWidget(self.cmb_worker, 1)

            self._btn_add_worker = QPushButton()
            self._btn_add_worker.setFixedHeight(42)
            self._btn_add_worker.setCursor(Qt.PointingHandCursor)
            self._btn_add_worker.setStyleSheet(SLATE_OUTLINE_QSS)
            self._btn_add_worker.clicked.connect(self._add_worker_name)
            c1_lay.addWidget(self._btn_add_worker)
            root.addWidget(c1)

            # Card 2: Voice recorder + Listen + Send
            c2 = self._card()
            c2_lay = QVBoxLayout(c2)
            c2_lay.setContentsMargins(14, 14, 14, 14)
            c2_lay.setSpacing(10)

            self.btn_rec = QPushButton()
            self.btn_rec.setFixedHeight(52)
            self.btn_rec.setCursor(Qt.PointingHandCursor)
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#DC2626; color:#FFFFFF; border:none; "
                "border-radius:10px; font-size:15.5px; font-weight:900; }"
                "QPushButton:hover { background:#B91C1C; }"
            )
            self.btn_rec.clicked.connect(self._toggle_voice_record)
            c2_lay.addWidget(self.btn_rec)

            self.lbl_rec_status = QLabel()
            self.lbl_rec_status.setAlignment(Qt.AlignCenter)
            self.lbl_rec_status.setStyleSheet("color:#64748B; font-size:12.5px; font-weight:700;")
            c2_lay.addWidget(self.lbl_rec_status)

            act_row = QHBoxLayout()
            act_row.setSpacing(10)

            self.btn_play_preview = QPushButton()
            self.btn_play_preview.setFixedHeight(44)
            self.btn_play_preview.setEnabled(False)
            self.btn_play_preview.setCursor(Qt.PointingHandCursor)
            self.btn_play_preview.setStyleSheet(
                "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1.5px solid #93C5FD; "
                "border-radius:10px; font-size:14px; font-weight:800; }"
                "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
            )
            self.btn_play_preview.clicked.connect(self._play_preview)
            act_row.addWidget(self.btn_play_preview, 1)

            self.btn_send = QPushButton()
            self.btn_send.setFixedHeight(44)
            self.btn_send.setCursor(Qt.PointingHandCursor)
            self.btn_send.setStyleSheet(PRIMARY_CTA_QSS + "QPushButton { font-size:14.5px; border-radius:10px; }")
            self.btn_send.clicked.connect(self._send_voice_task)
            act_row.addWidget(self.btn_send, 1)
            c2_lay.addLayout(act_row)
            root.addWidget(c2)

        # Card 3: Clean 4-column list
        c3 = self._card()
        c3_lay = QVBoxLayout(c3)
        c3_lay.setContentsMargins(10, 10, 10, 10)
        c3_lay.setSpacing(6)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(44)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionMode(QAbstractItemView.NoSelection)
        self.tbl.setAlternatingRowColors(True)
        hd = self.tbl.horizontalHeader()
        hd.setSectionResizeMode(0, QHeaderView.Stretch)
        hd.setSectionResizeMode(1, QHeaderView.Fixed)
        self.tbl.setColumnWidth(1, 72)
        hd.setSectionResizeMode(2, QHeaderView.Fixed)
        self.tbl.setColumnWidth(2, 110)
        hd.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tbl.setColumnWidth(3, 96)
        c3_lay.addWidget(self.tbl, 1)
        root.addWidget(c3, 1)

    def retranslate_ui(self) -> None:
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if is_rtl() else Qt.LayoutDirection.LeftToRight)
        self.setWindowTitle(
            tr("desks.warehouse_task.title_inbox") if self.inbox_only else tr("desks.warehouse_task.title_send")
        )
        if self.inbox_only:
            self._hdr_inbox.setText(tr("desks.warehouse_task.inbox_header"))
        else:
            self._lbl_worker.setText(tr("desks.warehouse_task.lbl_worker"))
            self._btn_add_worker.setText(tr("desks.warehouse_task.btn_add_worker"))
            self.btn_send.setText(tr("desks.warehouse_task.btn_send"))
            is_playing_preview = bool(
                self._player
                and self._current_play_btn is self.btn_play_preview
                and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
            )
            self.btn_play_preview.setText(
                tr("desks.warehouse_task.btn_stop") if is_playing_preview else tr("desks.warehouse_task.btn_play")
            )
            if self._is_recording:
                m, s = divmod(self._rec_seconds, 60)
                self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_stop", time=f"{m:02d}:{s:02d}"))
                self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_recording"))
            elif self._rec_state == "done":
                self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_again"))
                self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_done", seconds=self._rec_seconds))
            elif self._rec_state == "sent":
                self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_start"))
                self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_sent", worker=self._last_sent_worker))
            else:
                self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_start"))
                self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_ready"))

        self.tbl.setHorizontalHeaderLabels([
            tr("desks.warehouse_task.col_worker"),
            tr("desks.warehouse_task.col_time"),
            tr("desks.warehouse_task.col_message"),
            tr("desks.warehouse_task.col_status"),
        ])
        if self.tbl.rowCount() > 0:
            self._refresh_history()

    def _load_workers(self) -> None:
        names: List[str] = []
        if self.db:
            try:
                with self.db.get_db_connection() as conn:
                    cur = conn.cursor(dictionary=True)
                    try:
                        cur.execute("SELECT Full_Name FROM Users WHERE Is_Active = 1 ORDER BY User_ID ASC")
                        for r in cur.fetchall() or []:
                            nm = str(r.get("Full_Name") or "").strip()
                            if nm and nm not in names:
                                names.append(nm)
                    except Exception:
                        pass
                    try:
                        cur.execute("SELECT DISTINCT Worker_Name FROM Warehouse_Tasks ORDER BY Worker_Name ASC")
                        for r in cur.fetchall() or []:
                            nm = str(r.get("Worker_Name") or "").strip()
                            if nm and nm not in names:
                                names.append(nm)
                    except Exception:
                        pass
                    cur.close()
            except Exception:
                pass
        if not names:
            names = ["أمين", "كريم", "يوسف"]
        self.cmb_worker.clear()
        for nm in names:
            self.cmb_worker.addItem(f"👤 {nm}", nm)

    def _add_worker_name(self) -> None:
        nm, ok = QInputDialog.getText(
            self,
            tr("desks.warehouse_task.add_worker_title"),
            tr("desks.warehouse_task.add_worker_prompt"),
        )
        if not ok or not nm.strip():
            return
        name = nm.strip()
        for i in range(self.cmb_worker.count()):
            if self.cmb_worker.itemData(i) == name:
                self.cmb_worker.setCurrentIndex(i)
                return
        self.cmb_worker.insertItem(0, f"👤 {name}", name)
        self.cmb_worker.setCurrentIndex(0)

    def _toggle_voice_record(self) -> None:
        if self._is_recording:
            try:
                if self._recorder:
                    self._recorder.stop()
            except Exception:
                pass
            self._rec_timer.stop()
            self._is_recording = False
            self._rec_state = "done"
            self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_again"))
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#DC2626; color:#FFFFFF; border:none; "
                "border-radius:10px; font-size:15px; font-weight:900; }"
            )
            self.btn_play_preview.setEnabled(True)
            self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_done", seconds=self._rec_seconds))
            self.lbl_rec_status.setStyleSheet("color:#059669; font-weight:800; font-size:13px;")
            return

        try:
            tmp_path = os.path.join(tempfile.gettempdir(), f"stocklam_voice_{datetime.now().strftime('%H%M%S%f')}.m4a")
            self._rec_file = tmp_path
            self._audio_input = QAudioInput(self)
            self._recorder = QMediaRecorder(self)
            fmt = QMediaFormat()
            fmt.setFileFormat(QMediaFormat.MPEG4)
            fmt.setAudioCodec(QMediaFormat.AudioCodec.AAC)
            self._recorder.setMediaFormat(fmt)
            self._recorder.setOutputLocation(QUrl.fromLocalFile(tmp_path))
            self._capture_session = QMediaCaptureSession(self)
            self._capture_session.setAudioInput(self._audio_input)
            self._capture_session.setRecorder(self._recorder)
            self._recorder.record()
            self._rec_seconds = 0
            self._is_recording = True
            self._rec_state = "recording"
            self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_stop", time="00:00"))
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#991B1B; color:#FFFFFF; border:2px solid #FCA5A5; "
                "border-radius:10px; font-size:15px; font-weight:900; }"
            )
            self.btn_play_preview.setEnabled(False)
            self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_recording"))
            self.lbl_rec_status.setStyleSheet("color:#DC2626; font-weight:900; font-size:13px;")
            self._rec_timer.start()
        except Exception as exc:
            QMessageBox.warning(
                self,
                tr("desks.warehouse_task.mic_error_title"),
                tr("desks.warehouse_task.mic_error_body", error=exc),
            )

    def _on_rec_tick(self) -> None:
        self._rec_seconds += 1
        m, s = divmod(self._rec_seconds, 60)
        self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_stop", time=f"{m:02d}:{s:02d}"))

    def _play_local_file(self, path: str, btn: Optional[QPushButton] = None) -> None:
        if not path or not os.path.exists(path):
            return
        if (
            self._player
            and self._current_play_btn is btn
            and btn is not None
            and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        ):
            self._player.stop()
            return
        if self._current_play_btn and self._current_play_btn is not btn:
            try:
                self._current_play_btn.setText(tr("desks.warehouse_task.btn_play"))
            except RuntimeError:
                pass
        self._current_play_btn = btn
        self._current_play_path = path
        if not self._player:
            try:
                os.startfile(path)
            except Exception as exc:
                QMessageBox.warning(self, tr("desks.warehouse_task.play_error_title"), str(exc))
            return
        try:
            self._player.stop()
            self._player.setSource(QUrl())
            self._player.setSource(QUrl.fromLocalFile(path))
            self._player.play()
        except Exception:
            try:
                os.startfile(path)
            except Exception as exc:
                QMessageBox.warning(self, tr("desks.warehouse_task.play_error_title"), str(exc))

    def _play_preview(self) -> None:
        if self._rec_file and os.path.exists(self._rec_file):
            self._play_local_file(self._rec_file, self.btn_play_preview)

    def _play_task_audio(self, task_id: int, btn: Optional[QPushButton] = None) -> None:
        if not self.db:
            return
        if (
            self._player
            and self._current_play_btn is btn
            and btn is not None
            and self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        ):
            self._player.stop()
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT Audio_Blob, Audio_Ext FROM Warehouse_Tasks WHERE Task_ID=%s", (int(task_id),))
                row = cur.fetchone()
            finally:
                cur.close()
        if not row or not row.get("Audio_Blob"):
            QMessageBox.information(
                self,
                tr("desks.warehouse_task.no_audio_title"),
                tr("desks.warehouse_task.no_audio_body"),
            )
            return
        ext = str(row.get("Audio_Ext") or "m4a").lstrip(".")
        stamp = datetime.now().strftime("%H%M%S%f")
        tmp_p = os.path.join(tempfile.gettempdir(), f"stocklam_play_{task_id}_{stamp}.{ext}")
        with open(tmp_p, "wb") as f:
            f.write(bytes(row["Audio_Blob"]))
        self._play_local_file(tmp_p, btn)

    def _send_voice_task(self) -> None:
        if self._is_recording:
            self._toggle_voice_record()
        worker = str(self.cmb_worker.currentData() or "").strip()
        if not worker:
            QMessageBox.warning(
                self,
                tr("desks.warehouse_task.warn_pick_worker_title"),
                tr("desks.warehouse_task.warn_pick_worker_body"),
            )
            return
        if not self._rec_file or not os.path.exists(self._rec_file) or os.path.getsize(self._rec_file) < 100:
            QMessageBox.warning(
                self,
                tr("desks.warehouse_task.warn_record_first_title"),
                tr("desks.warehouse_task.warn_record_first_body"),
            )
            return
        with open(self._rec_file, "rb") as f:
            audio_bytes = f.read()

        now = datetime.now()
        due = now + timedelta(minutes=30)
        code = f"TK-{now.strftime('%m%d-%H%M%S')}"
        created_by = str((getattr(self.data_manager, "current_user", None) or {}).get("Full_Name") or "Admin")

        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    INSERT INTO Warehouse_Tasks (
                        Task_Code, Worker_Name, Task_Text, Deadline_At, Status,
                        Printer_Name, Created_By, Audio_Blob, Audio_Ext
                    ) VALUES (%s, %s, %s, %s, 'PENDING', '', %s, %s, 'm4a')
                    """,
                    (code, worker, tr("desks.warehouse_task.voice_msg_label"), due, created_by, audio_bytes),
                )
                conn.commit()
            finally:
                cur.close()

        self._rec_file = None
        self._rec_seconds = 0
        self._rec_state = "sent"
        self._last_sent_worker = worker
        self.btn_play_preview.setEnabled(False)
        self.btn_rec.setText(tr("desks.warehouse_task.btn_rec_start"))
        self.lbl_rec_status.setText(tr("desks.warehouse_task.lbl_rec_sent", worker=worker))
        self.lbl_rec_status.setStyleSheet("color:#059669; font-weight:900; font-size:13px;")
        self._refresh_history()

    def _mark_done(self, task_id: int) -> None:
        if not self.db:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("UPDATE Warehouse_Tasks SET Status='DONE', Done_At=NOW() WHERE Task_ID=%s", (int(task_id),))
                conn.commit()
            finally:
                cur.close()
        self._refresh_history()

    def _refresh_history(self) -> None:
        self.tbl.setRowCount(0)
        if not self.db:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute(
                    """
                    SELECT Task_ID, Worker_Name, Created_At, Status,
                           (Audio_Blob IS NOT NULL) AS Has_Audio
                    FROM Warehouse_Tasks
                    ORDER BY FIELD(Status, 'PENDING', 'DONE'), Task_ID DESC
                    LIMIT 30
                    """
                )
                rows = cur.fetchall() or []
            finally:
                cur.close()

        for ri, r in enumerate(rows):
            self.tbl.insertRow(ri)
            it_w = QTableWidgetItem(f"👤 {r.get('Worker_Name') or ''}")
            it_w.setTextAlignment(Qt.AlignCenter)
            it_w.setFont(QFont("Segoe UI", 10.5, QFont.Bold))
            self.tbl.setItem(ri, 0, it_w)

            crt = r.get("Created_At")
            t_s = crt.strftime("%H:%M") if isinstance(crt, datetime) else str(crt or "")[11:16]
            it_t = QTableWidgetItem(t_s)
            it_t.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(ri, 1, it_t)

            if int(r.get("Has_Audio") or 0) == 1:
                b_play = QPushButton(tr("desks.warehouse_task.btn_play"))
                b_play.setFixedHeight(32)
                b_play.setCursor(Qt.PointingHandCursor)
                b_play.setStyleSheet(
                    "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1px solid #93C5FD; "
                    "border-radius:7px; font-weight:800; font-size:12px; }"
                )
                b_play.clicked.connect(lambda _=False, tid=int(r["Task_ID"]), b=b_play: self._play_task_audio(tid, b))
                self.tbl.setCellWidget(ri, 2, b_play)
            else:
                it_a = QTableWidgetItem("—")
                it_a.setTextAlignment(Qt.AlignCenter)
                self.tbl.setItem(ri, 2, it_a)

            st = str(r.get("Status") or "PENDING").upper()
            if st == "PENDING":
                b_done = QPushButton(tr("desks.warehouse_task.btn_done"))
                b_done.setFixedHeight(32)
                b_done.setCursor(Qt.PointingHandCursor)
                b_done.setStyleSheet(
                    "QPushButton { background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
                    "border-radius:7px; font-weight:900; font-size:12px; }"
                )
                b_done.clicked.connect(lambda _=False, tid=int(r["Task_ID"]): self._mark_done(tid))
                self.tbl.setCellWidget(ri, 3, b_done)
            else:
                it_d = QTableWidgetItem(tr("desks.warehouse_task.btn_done"))
                it_d.setTextAlignment(Qt.AlignCenter)
                it_d.setForeground(QColor("#059669"))
                it_d.setFont(QFont("Segoe UI", 10, QFont.Bold))
                self.tbl.setItem(ri, 3, it_d)
