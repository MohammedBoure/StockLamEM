# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/warehouse_task_dialog.py
===================================================
Ultra-simple Voice-Only Warehouse Task Dispatcher:
1. Pick worker name (1 click)
2. Record voice note (🎙️ سجّل -> ⏹ إيقاف)
3. Click "📤 إرسال للمخزن" -> stored in MySQL -> live banner in 3. Sortie Magasin!
   Task stays PENDING until the Magasinier listens and clicks "✓ تم".
"""

from __future__ import annotations

import html
import logging
import os
import tempfile
from datetime import datetime, timedelta
from typing import Any, List, Optional

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QTextDocument
from PySide6.QtMultimedia import (
    QAudioInput,
    QAudioOutput,
    QMediaCaptureSession,
    QMediaFormat,
    QMediaPlayer,
    QMediaRecorder,
)
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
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

from ui.theme_tokens import CLEAN_TABLE_QSS, PRIMARY_CTA_QSS, SLATE_OUTLINE_QSS, fit_dialog_to_screen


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
    """Minimal Voice-Only task sender & Magasinier confirmation list."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None, inbox_only: bool = False) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        self.inbox_only = bool(inbox_only)
        ensure_warehouse_tasks_schema(self.db)
        self.setWindowTitle("🔔 رسائل صوتية للمخزن" if self.inbox_only else "🎙️ رسالة صوتية للمخزن")
        self.setLayoutDirection(Qt.RightToLeft)
        self._selected_worker = ""
        self._worker_btns: List[QPushButton] = []
        self._rec_file: Optional[str] = None
        self._rec_seconds = 0
        self._is_recording = False
        self._capture_session: Optional[QMediaCaptureSession] = None
        self._audio_input: Optional[QAudioInput] = None
        self._recorder: Optional[QMediaRecorder] = None
        self._player: Optional[QMediaPlayer] = None
        self._audio_output: Optional[QAudioOutput] = None
        self._rec_timer = QTimer(self)
        self._rec_timer.setInterval(1000)
        self._rec_timer.timeout.connect(self._on_rec_tick)
        self._init_media()
        self._build_ui()
        if not self.inbox_only:
            self._load_workers()
        self._refresh_history()
        fit_dialog_to_screen(self, 660 if self.inbox_only else 700, 460 if self.inbox_only else 560)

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
        self._current_play_btn: Optional[QPushButton] = None
        self._current_play_path: Optional[str] = None

    def _on_player_error(self, _err, err_str: str) -> None:
        logging.warning("QMediaPlayer error: %s", err_str)
        # Fallback to native Windows media player if Qt codec stalls
        if self._current_play_path and os.path.exists(self._current_play_path):
            try:
                os.startfile(self._current_play_path)
            except Exception:
                QMessageBox.warning(self, "خطأ تشغيل الصوت", f"تعذّر تشغيل التسجيل:\n{err_str}")

    def _on_playback_state_changed(self, state) -> None:
        if not self._current_play_btn:
            return
        try:
            if state == QMediaPlayer.PlaybackState.PlayingState:
                self._current_play_btn.setText("⏹ إيقاف")
            else:
                self._current_play_btn.setText("▶ استماع")
        except RuntimeError:
            self._current_play_btn = None

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        # Admin sender controls (hidden in Magasinier inbox_only mode!)
        self.worker_row = QHBoxLayout()
        self.worker_row.setSpacing(8)
        self.worker_group = QButtonGroup(self)
        self.worker_group.setExclusive(True)

        if self.inbox_only:
            lbl_in = QLabel("🔔 رسائل صوتية واردة من الإدارة — استمع للرسالة واضغط «✓ تم» بعد التنفيذ")
            lbl_in.setStyleSheet(
                "background:#FEF3C7; color:#92400E; border:1.5px solid #F59E0B; "
                "border-radius:10px; padding:10px 14px; font-size:13.5px; font-weight:900;"
            )
            lbl_in.setAlignment(Qt.AlignCenter)
            root.addWidget(lbl_in)
        else:
            # 1. Worker row
            w_hdr = QHBoxLayout()
            lbl_w = QLabel("1. اختر العامل:")
            lbl_w.setStyleSheet("font-size:14px; font-weight:900; color:#0F172A;")
            w_hdr.addWidget(lbl_w)
            w_hdr.addStretch()
            btn_add = QPushButton("➕")
            btn_add.setFixedSize(34, 30)
            btn_add.setToolTip("إضافة اسم عامل")
            btn_add.setStyleSheet(SLATE_OUTLINE_QSS)
            btn_add.setCursor(Qt.PointingHandCursor)
            btn_add.clicked.connect(self._add_worker_name)
            w_hdr.addWidget(btn_add)
            root.addLayout(w_hdr)
            root.addLayout(self.worker_row)

            # 2. BIG Voice Controls ONLY
            rec_row = QHBoxLayout()
            rec_row.setSpacing(10)

            self.btn_rec = QPushButton("🎙️ اضغط للتسجيل الصوتي")
            self.btn_rec.setFixedHeight(58)
            self.btn_rec.setCursor(Qt.PointingHandCursor)
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#DC2626; color:#FFFFFF; border:none; "
                "border-radius:12px; font-size:16px; font-weight:900; padding:0 18px; }"
                "QPushButton:hover { background:#B91C1C; }"
            )
            self.btn_rec.clicked.connect(self._toggle_voice_record)
            rec_row.addWidget(self.btn_rec, 2)

            self.btn_play_preview = QPushButton("▶ استماع")
            self.btn_play_preview.setFixedHeight(58)
            self.btn_play_preview.setEnabled(False)
            self.btn_play_preview.setCursor(Qt.PointingHandCursor)
            self.btn_play_preview.setStyleSheet(
                "QPushButton { background:#EFF6FF; color:#1D4ED8; border:2px solid #93C5FD; "
                "border-radius:12px; font-size:14px; font-weight:800; padding:0 14px; }"
                "QPushButton:disabled { background:#F1F5F9; color:#94A3B8; border-color:#E2E8F0; }"
            )
            self.btn_play_preview.clicked.connect(self._play_preview)
            rec_row.addWidget(self.btn_play_preview, 1)

            self.btn_send = QPushButton("📤 إرسال للمخزن")
            self.btn_send.setFixedHeight(58)
            self.btn_send.setCursor(Qt.PointingHandCursor)
            self.btn_send.setStyleSheet(PRIMARY_CTA_QSS + "QPushButton { font-size:15px; border-radius:12px; padding:0 18px; }")
            self.btn_send.clicked.connect(self._send_voice_task)
            rec_row.addWidget(self.btn_send, 1)
            root.addLayout(rec_row)

            self.lbl_rec_status = QLabel("اضغط الزر الأحمر وتكلّم… ثم اضغط «إرسال للمخزن»")
            self.lbl_rec_status.setAlignment(Qt.AlignCenter)
            self.lbl_rec_status.setStyleSheet("color:#64748B; font-size:13px; font-weight:700;")
            root.addWidget(self.lbl_rec_status)

        # 3. Clean task list
        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["العامل", "الوقت", "الصوت", "الحالة", "إجراء"])
        self.tbl.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(42)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setAlternatingRowColors(True)
        hd = self.tbl.horizontalHeader()
        hd.setSectionResizeMode(0, QHeaderView.Stretch)
        hd.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(2, QHeaderView.Fixed)
        self.tbl.setColumnWidth(2, 110)
        hd.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(4, QHeaderView.Fixed)
        self.tbl.setColumnWidth(4, 100)
        root.addWidget(self.tbl, 1)

        # Minimal footer: optional A4 daily program print (Admin only)
        if not self.inbox_only:
            foot = QHBoxLayout()
            foot.addStretch()
            btn_sop = QPushButton("📅 طباعة برنامج اليوم (A4)")
            btn_sop.setFixedHeight(30)
            btn_sop.setCursor(Qt.PointingHandCursor)
            btn_sop.setStyleSheet(SLATE_OUTLINE_QSS)
            btn_sop.clicked.connect(self._print_daily_program_a4)
            foot.addWidget(btn_sop)
            root.addLayout(foot)

    def _clear_worker_row(self) -> None:
        while self.worker_row.count():
            item = self.worker_row.takeAt(0)
            w = item.widget()
            if w:
                self.worker_group.removeButton(w)
                w.deleteLater()
        self._worker_btns.clear()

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
        self._render_worker_buttons(names)

    def _render_worker_buttons(self, names: List[str]) -> None:
        self._clear_worker_row()
        for idx, nm in enumerate(names[:6]):
            b = QPushButton(f"👤 {nm}")
            b.setCheckable(True)
            b.setFixedHeight(44)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:#F8FAFC; color:#0F172A; border:1.5px solid #CBD5E1; "
                "border-radius:10px; font-size:14px; font-weight:800; padding:0 12px; }"
                "QPushButton:checked { background:#0F766E; color:#FFFFFF; border-color:#0F766E; }"
            )
            b.clicked.connect(lambda _=False, n=nm: setattr(self, "_selected_worker", n))
            self.worker_group.addButton(b)
            self.worker_row.addWidget(b, 1)
            self._worker_btns.append(b)
            if idx == 0 and not self._selected_worker:
                b.setChecked(True)
                self._selected_worker = nm
            elif nm == self._selected_worker:
                b.setChecked(True)

    def _add_worker_name(self) -> None:
        nm, ok = QInputDialog.getText(self, "إضافة عامل", "اسم العامل الجديد:")
        if not ok or not nm.strip():
            return
        name = nm.strip()
        existing = [b.text().replace("👤 ", "").strip() for b in self._worker_btns]
        if name not in existing:
            existing.insert(0, name)
        self._selected_worker = name
        self._render_worker_buttons(existing)

    def _toggle_voice_record(self) -> None:
        if self._is_recording:
            try:
                if self._recorder:
                    self._recorder.stop()
            except Exception:
                pass
            self._rec_timer.stop()
            self._is_recording = False
            self.btn_rec.setText("🎙️ إعادة التسجيل")
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#DC2626; color:#FFFFFF; border:none; "
                "border-radius:12px; font-size:15px; font-weight:900; padding:0 18px; }"
            )
            self.btn_play_preview.setEnabled(True)
            self.lbl_rec_status.setText(f"✅ تم تسجيل الصوت ({self._rec_seconds} ث) — اضغط «إرسال للمخزن»")
            self.lbl_rec_status.setStyleSheet("color:#059669; font-weight:900; font-size:13px;")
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
            self.btn_rec.setText("⏹ إيقاف التسجيل (00:00)")
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#991B1B; color:#FFFFFF; border:2px solid #FCA5A5; "
                "border-radius:12px; font-size:15px; font-weight:900; padding:0 18px; }"
            )
            self.btn_play_preview.setEnabled(False)
            self.lbl_rec_status.setText("🔴 جاري التسجيل الآن… تكلّم!")
            self.lbl_rec_status.setStyleSheet("color:#DC2626; font-weight:900; font-size:13px;")
            self._rec_timer.start()
        except Exception as exc:
            QMessageBox.warning(self, "الميكروفون غير متاح", f"تعذّر بدء التسجيل:\n{exc}")

    def _on_rec_tick(self) -> None:
        self._rec_seconds += 1
        m, s = divmod(self._rec_seconds, 60)
        self.btn_rec.setText(f"⏹ إيقاف التسجيل ({m:02d}:{s:02d})")

    def _play_local_file(self, path: str, btn: Optional[QPushButton] = None) -> None:
        if not path or not os.path.exists(path):
            return
        # Clicking the same button while playing -> stop cleanly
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
                self._current_play_btn.setText("▶ استماع")
            except RuntimeError:
                pass
        self._current_play_btn = btn
        self._current_play_path = path
        if not self._player:
            try:
                os.startfile(path)
            except Exception as exc:
                QMessageBox.warning(self, "خطأ تشغيل الصوت", str(exc))
            return
        try:
            self._player.stop()
            self._player.setSource(QUrl())
            self._player.setSource(QUrl.fromLocalFile(path))
            self._player.play()
        except Exception as exc:
            logging.warning("Direct Qt playback failed, falling back: %s", exc)
            try:
                os.startfile(path)
            except Exception:
                QMessageBox.warning(self, "خطأ تشغيل الصوت", str(exc))

    def _play_preview(self) -> None:
        if self._rec_file and os.path.exists(self._rec_file):
            self._play_local_file(self._rec_file, self.btn_play_preview)

    def _play_task_audio(self, task_id: int, btn: Optional[QPushButton] = None) -> None:
        if not self.db:
            return
        # If already playing this exact button, stop immediately without re-querying DB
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
            QMessageBox.information(self, "لا يوجد تسجيل", "هذه المهمة بدون تسجيل صوتي.")
            return
        ext = str(row.get("Audio_Ext") or "m4a").lstrip(".")
        # Unique temp filename prevents Windows file-locking crashes on repeat clicks!
        stamp = datetime.now().strftime("%H%M%S%f")
        tmp_p = os.path.join(tempfile.gettempdir(), f"stocklam_play_{task_id}_{stamp}.{ext}")
        with open(tmp_p, "wb") as f:
            f.write(bytes(row["Audio_Blob"]))
        self._play_local_file(tmp_p, btn)

    def _send_voice_task(self) -> None:
        if self._is_recording:
            self._toggle_voice_record()
        worker = (self._selected_worker or "").strip()
        if not worker:
            QMessageBox.warning(self, "اختر العامل", "اختر اسم العامل أولاً.")
            return
        if not self._rec_file or not os.path.exists(self._rec_file) or os.path.getsize(self._rec_file) < 100:
            QMessageBox.warning(self, "سجّل صوتياً أولاً", "اضغط زر «🎙️ اضغط للتسجيل الصوتي» وسجّل الرسالة قبل الإرسال.")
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
                    (code, worker, "🎙️ رسالة صوتية", due, created_by, audio_bytes),
                )
                conn.commit()
            finally:
                cur.close()

        self._rec_file = None
        self._rec_seconds = 0
        self.btn_play_preview.setEnabled(False)
        self.btn_rec.setText("🎙️ اضغط للتسجيل الصوتي")
        self.lbl_rec_status.setText(f"✅ أُرسلت الرسالة الصوتية إلى «{worker}» — ستظهر فوراً في Sortie Magasin!")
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
                b_play = QPushButton("▶ استماع")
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
            it_st = QTableWidgetItem("✓ تم" if st == "DONE" else "⏳ معلّقة")
            it_st.setTextAlignment(Qt.AlignCenter)
            it_st.setForeground(QColor("#059669" if st == "DONE" else "#D97706"))
            it_st.setFont(QFont("Segoe UI", 10, QFont.Bold))
            self.tbl.setItem(ri, 3, it_st)

            if st == "PENDING":
                b_done = QPushButton("✓ تم")
                b_done.setFixedHeight(32)
                b_done.setCursor(Qt.PointingHandCursor)
                b_done.setStyleSheet(
                    "QPushButton { background:#ECFDF5; color:#065F46; border:1.5px solid #6EE7B7; "
                    "border-radius:7px; font-weight:900; font-size:12px; }"
                )
                b_done.clicked.connect(lambda _=False, tid=int(r["Task_ID"]): self._mark_done(tid))
                self.tbl.setCellWidget(ri, 4, b_done)
            else:
                it_e = QTableWidgetItem("—")
                it_e.setTextAlignment(Qt.AlignCenter)
                self.tbl.setItem(ri, 4, it_e)

    def build_daily_program_html(self, workers: List[str], now: Optional[datetime] = None) -> str:
        dt = now or datetime.now()
        ar_days = {0: ("الإثنين", 2), 1: ("الثلاثاء", 0), 2: ("الأربعاء", 1), 3: ("الخميس", 2), 4: ("الجمعة", 0), 5: ("السبت", 0), 6: ("الأحد", 1)}
        day_name, rot_idx = ar_days.get(dt.weekday(), ("اليوم", 0))
        w_list = [w for w in workers if w.strip()]
        while len(w_list) < 3:
            w_list.append(f"العامل {len(w_list) + 1}")
        w3 = w_list[:3]
        lunch_duty = w3[rot_idx % 3]
        others = " + ".join(w for i, w in enumerate(w3) if i != (rot_idx % 3))
        date_s = f"<span dir='ltr'>\u2066{dt.strftime('%Y-%m-%d')}\u2069</span>"
        return f"""
        <html dir='rtl' lang='ar'><head><meta charset='utf-8'/>
        <style>
          body{{font-family:'Segoe UI',Tahoma,Arial;color:#0F172A;font-size:9.5pt;}}
          h1{{color:#0F766E;font-size:16pt;margin:0 0 2px;text-align:center;}}
          .sub{{text-align:center;color:#475569;font-size:10pt;margin-bottom:10px;}}
          h2{{color:#0F766E;font-size:11pt;margin:10px 0 4px;border-bottom:1.5px solid #0D9488;padding-bottom:2px;}}
          table{{width:100%;border-collapse:collapse;margin-top:4px;}}
          th{{background:#F0FDFA;color:#0F766E;border:1px solid #99F6E4;padding:5px;}}
          td{{border:1px solid #CBD5E1;padding:6px 7px;vertical-align:middle;}}
          .duty{{background:#FFFBEB;border:2px solid #F59E0B;padding:9px 12px;margin:8px 0;font-size:10.5pt;}}
          .lead{{background:#EFF6FF;border:1.5px solid #93C5FD;padding:8px 10px;margin:6px 0;}}
          .sig td{{width:50%;text-align:center;vertical-align:top;font-weight:bold;}}
        </style></head><body>
          <h1>📅 برنامج العمل اليومي — فريق المخزن (الطابق السفلي)</h1>
          <div class='sub'><b>اليوم: {day_name}</b> • التاريخ: {date_s}</div>
          <div class='lead'><b>🏷️ مسؤول المخزن والباركود:</b> تركيز كامل على الباركود وSortie Magasin (معفى من الرفع والتنظيف والغداء).</div>
          <div class='duty'><b>🍽️🧹 مناوب الغداء وتنظيف المكان اليوم:</b> <b style='color:#B45309;font-size:12pt;'>{html.escape(lunch_duty)}</b> • الباقي: <b>{html.escape(others)}</b></div>
          <h2>1. الروتين اليومي</h2>
          <table><thead><tr><th>الفترة</th><th>المهمة</th><th>المسؤول</th><th>الحالة</th></tr></thead><tbody>
            <tr><td align='center'>08:00 – 09:00</td><td>ترتيب الرفوف وتهيئة مكان استقبال السلعة</td><td align='center'>العمال الـ 3</td><td align='center'>☐ تم</td></tr>
            <tr><td align='center'>09:00 – 10:30</td><td>استلام السلعة + تسليم الزبائن + تزويد العلوي</td><td align='center'>العمال الـ 3</td><td align='center'>☐ تم</td></tr>
            <tr><td align='center'>10:30 – 12:30</td><td>إعادة الترتيب والتنسيق بين الطابقين</td><td align='center'>العمال الـ 3</td><td align='center'>☐ تم</td></tr>
            <tr style='background:#FFFBEB;'><td align='center'>12:30 – 13:30</td><td><b>إحضار الغداء</b> + استراحة (15–20 د)</td><td align='center'><b>{html.escape(lunch_duty)}</b></td><td align='center'>☐ تم</td></tr>
            <tr style='background:#FFFBEB;'><td align='center'>بعد الغداء</td><td><b>تنظيف مكان الغداء</b> + تحضير التوصيل</td><td align='center'><b>{html.escape(lunch_duty)}</b></td><td align='center'>☐ تم</td></tr>
            <tr><td align='center'>بعد العصر ← الإغلاق</td><td>خروج السلع والناقلين + تنظيف ختامي</td><td align='center'>العمال الـ 3</td><td align='center'>☐ تم</td></tr>
          </tbody></table>
          <h2>2. المناوبة الأسبوعية</h2>
          <table><thead><tr><th>العامل</th><th>أيام الغداء والتنظيف</th></tr></thead><tbody>
            <tr><td align='center'><b>{html.escape(w3[0])}</b></td><td align='center'>السبت + الثلاثاء</td></tr>
            <tr><td align='center'><b>{html.escape(w3[1])}</b></td><td align='center'>الأحد + الأربعاء</td></tr>
            <tr><td align='center'><b>{html.escape(w3[2])}</b></td><td align='center'>الإثنين + الخميس</td></tr>
          </tbody></table>
          <h2>3. الإمضاء</h2>
          <table class='sig'><tr><td>مسؤول المخزن<br/><br/><br/>&nbsp;</td><td>الإدارة (الأدمن)<br/><br/><br/>&nbsp;</td></tr></table>
        </body></html>
        """

    def _print_daily_program_a4(self) -> None:
        workers = [b.text().replace("👤 ", "").strip() for b in self._worker_btns if b.text().strip()]
        printers = [p.printerName() for p in QPrinterInfo.availablePrinters()]
        a4_pref = next(
            (pn for pn in printers if any(k in pn.lower() for k in ("brother", "hl-", "laser", "hp ", "canon", "epson", "samsung")) and "80c" not in pn.lower()),
            QPrinterInfo.defaultPrinter().printerName(),
        )
        if not a4_pref:
            QMessageBox.warning(self, "لا توجد طابعة", "لم يتم العثور على طابعة A4.")
            return
        pr = QPrinter(QPrinter.HighResolution)
        pr.setPrinterName(a4_pref)
        pr.setOutputFormat(QPrinter.NativeFormat)
        doc = QTextDocument()
        doc.setHtml(self.build_daily_program_html(workers))
        doc.print_(pr)
        QMessageBox.information(self, "تمت الطباعة", f"✅ طُبع برنامج اليوم على {a4_pref}")
