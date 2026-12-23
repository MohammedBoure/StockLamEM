# -*- coding: utf-8 -*-
"""
ui/widgets/appliance_desks/warehouse_task_dialog.py
===================================================
Ultra-simple 1-click Warehouse Task Slip System (No phones needed for workers!).

Flow:
1. Pick worker name (big 1-click button)
2. Pick ready task button OR press 🎤 Microphone (auto-triggers Windows Win+H dictation!)
3. Pick deadline (15 / 30 / 60 min / today)
4. Click "طباعة فورية في المخزن" -> logs in DB (Warehouse_Tasks) & prints crisp Arabic RTL
   Task Slip directly to the selected A4 / Thermal printer (default: Brother HL-1110 series).
"""

from __future__ import annotations

import html
import logging
import os
import subprocess
import tempfile
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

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
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.theme_tokens import (
    BRAND_TEAL,
    BRAND_TEAL_ALT,
    CLEAN_TABLE_QSS,
    COMBO_QSS,
    PRIMARY_CTA_QSS,
    SLATE_OUTLINE_QSS,
    fit_dialog_to_screen,
)

QUICK_TASKS: List[str] = [
    "هبط ثلاجة للمحل",
    "هبط غسالة للمحل",
    "هبط تلفاز للمحل",
    "هبط طباخة للمحل",
    "حضّر طلبية توصيل",
    "دخّل سلعة للمخزن",
    "رتّب الرفوف",
    "نظّف الطابق السفلي",
]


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


def _trigger_windows_dictation() -> None:
    """Send Win+H keystroke on Windows to start built-in voice dictation immediately."""
    try:
        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            "Add-Type -TypeDefinition '"
            "using System; using System.Runtime.InteropServices; "
            "public class K { [DllImport(\"user32.dll\")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo); }'; "
            "[K]::keybd_event(0x5B, 0, 0, [UIntPtr]::Zero); "
            "[K]::keybd_event(0x48, 0, 0, [UIntPtr]::Zero); "
            "[K]::keybd_event(0x48, 0, 2, [UIntPtr]::Zero); "
            "[K]::keybd_event(0x5B, 0, 2, [UIntPtr]::Zero);"
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:
        logging.warning("Could not launch Win+H dictation: %s", exc)


class WarehouseTaskDialog(QDialog):
    """Fast 1-click task dispatch + instant A4/Thermal ticket printing + voice dictation."""

    def __init__(self, data_manager: Any = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.data_manager = data_manager
        self.db = getattr(data_manager, "db", None)
        ensure_warehouse_tasks_schema(self.db)
        self.setWindowTitle("📋 إرسال وطباعة مهام المخزن (صوت + طباعة فورية)")
        self.setLayoutDirection(Qt.RightToLeft)
        self._selected_worker = ""
        self._selected_deadline_min = 30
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
        self._load_workers()
        self._refresh_history()
        fit_dialog_to_screen(self, 900, 720)

    def _init_media(self) -> None:
        try:
            self._audio_output = QAudioOutput(self)
            self._player = QMediaPlayer(self)
            self._player.setAudioOutput(self._audio_output)
        except Exception as exc:
            logging.warning("Audio playback unavailable: %s", exc)

    def _toggle_voice_record(self) -> None:
        if self._is_recording:
            try:
                if self._recorder:
                    self._recorder.stop()
            except Exception:
                pass
            self._rec_timer.stop()
            self._is_recording = False
            self.btn_rec.setText("🎙️ إعادة تسجيل")
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#FEF2F2; color:#B91C1C; border:2px solid #FCA5A5; "
                "border-radius:10px; font-size:12px; font-weight:900; padding:0 12px; }"
            )
            self.btn_play_preview.setEnabled(True)
            self.lbl_rec_status.setText(f"✅ تم تسجيل الصوت ({self._rec_seconds} ثانية) — جاهز للإرسال")
            self.lbl_rec_status.setStyleSheet("color:#059669; font-weight:800; font-size:12px;")
            return

        try:
            tmp_path = os.path.join(tempfile.gettempdir(), f"stocklam_task_{datetime.now().strftime('%H%M%S%f')}.m4a")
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
            self.btn_rec.setText("⏹ إيقاف التسجيل")
            self.btn_rec.setStyleSheet(
                "QPushButton { background:#DC2626; color:#FFFFFF; border:none; "
                "border-radius:10px; font-size:12.5px; font-weight:900; padding:0 12px; }"
            )
            self.btn_play_preview.setEnabled(False)
            self.lbl_rec_status.setText("🔴 جاري التسجيل… 00:00")
            self.lbl_rec_status.setStyleSheet("color:#DC2626; font-weight:900; font-size:12px;")
            self._rec_timer.start()
        except Exception as exc:
            QMessageBox.warning(self, "الميكروفون غير متاح", f"تعذّر بدء التسجيل الصوتي:\n{exc}")

    def _on_rec_tick(self) -> None:
        self._rec_seconds += 1
        m, s = divmod(self._rec_seconds, 60)
        self.lbl_rec_status.setText(f"🔴 جاري التسجيل… {m:02d}:{s:02d}")

    def _play_local_file(self, path: str) -> None:
        if not self._player or not path or not os.path.exists(path):
            return
        self._player.stop()
        self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play()

    def _play_preview(self) -> None:
        if self._rec_file and os.path.exists(self._rec_file):
            self._play_local_file(self._rec_file)

    def _play_task_audio(self, task_id: int) -> None:
        if not self.db:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor(dictionary=True)
            try:
                cur.execute("SELECT Audio_Blob, Audio_Ext FROM Warehouse_Tasks WHERE Task_ID=%s", (int(task_id),))
                row = cur.fetchone()
            finally:
                cur.close()
        if not row or not row.get("Audio_Blob"):
            QMessageBox.information(self, "لا يوجد تسجيل", "هذه المهمة لا تحتوي على تسجيل صوتي.")
            return
        ext = str(row.get("Audio_Ext") or "m4a").lstrip(".")
        tmp_p = os.path.join(tempfile.gettempdir(), f"stocklam_play_{task_id}.{ext}")
        with open(tmp_p, "wb") as f:
            f.write(bytes(row["Audio_Blob"]))
        self._play_local_file(tmp_p)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        hdr = QLabel("📋 مهام المخزن — اختر العامل، اضغط المهمة (أو تكلّم 🎤)، واطبع فوراً في المخزن")
        hdr.setStyleSheet(
            f"background:#F0FDFA; color:{BRAND_TEAL_ALT}; border:1.5px solid #99F6E4; "
            "border-radius:9px; padding:8px 12px; font-size:13px; font-weight:800;"
        )
        root.addWidget(hdr)

        # 1. Worker picker (big 1-click buttons)
        w_hdr = QHBoxLayout()
        w_lbl = QLabel("1. اختر العامل المسؤول (واحد فقط):")
        w_lbl.setStyleSheet("font-size:12.5px; font-weight:800; color:#0F172A;")
        w_hdr.addWidget(w_lbl)
        w_hdr.addStretch()
        btn_add_w = QPushButton("➕ إضافة اسم عامل")
        btn_add_w.setFixedHeight(28)
        btn_add_w.setStyleSheet(SLATE_OUTLINE_QSS)
        btn_add_w.setCursor(Qt.PointingHandCursor)
        btn_add_w.clicked.connect(self._add_worker_name)
        w_hdr.addWidget(btn_add_w)
        root.addLayout(w_hdr)

        self.worker_row = QHBoxLayout()
        self.worker_row.setSpacing(6)
        self.worker_group = QButtonGroup(self)
        self.worker_group.setExclusive(True)
        root.addLayout(self.worker_row)

        # 2. Quick task buttons
        t_lbl = QLabel("2. اختر مهمة جاهزة بضغطة واحدة:")
        t_lbl.setStyleSheet("font-size:12.5px; font-weight:800; color:#0F172A;")
        root.addWidget(t_lbl)

        for chunk_start in (0, 4):
            r_t = QHBoxLayout()
            r_t.setSpacing(6)
            for t_txt in QUICK_TASKS[chunk_start:chunk_start + 4]:
                b = QPushButton(t_txt)
                b.setFixedHeight(36)
                b.setCursor(Qt.PointingHandCursor)
                b.setStyleSheet(
                    "QPushButton { background:#FFFFFF; color:#0F766E; border:1.5px solid #99F6E4; "
                    "border-radius:8px; font-size:12px; font-weight:800; padding:0 8px; }"
                    "QPushButton:hover { background:#CCFBF1; }"
                )
                b.clicked.connect(lambda _=False, s=t_txt: self._set_task_text(s))
                r_t.addWidget(b, 1)
            root.addLayout(r_t)

        # 3. Task text box + BIG 1-click Microphone button
        m_row = QHBoxLayout()
        m_row.setSpacing(8)
        self.txt_task = QTextEdit()
        self.txt_task.setPlaceholderText("المهمة المختارة ستظهر هنا… أو اضغط «🎤 تحدّث بالميكروفون» وتكلم مباشرة.")
        self.txt_task.setFixedHeight(66)
        self.txt_task.setStyleSheet(
            "QTextEdit { background:#FFFFFF; border:1.5px solid #94A3B8; border-radius:8px; "
            "padding:6px 10px; font-size:14px; font-weight:700; color:#0F172A; }"
            "QTextEdit:focus { border-color:#0F766E; }"
        )
        m_row.addWidget(self.txt_task, 1)

        btn_mic = QPushButton("🎤\nإملاء نصي\n(Win+H)")
        btn_mic.setFixedSize(88, 66)
        btn_mic.setCursor(Qt.PointingHandCursor)
        btn_mic.setToolTip("يشغّل الكتابة بالصوت تلقائياً (Windows Dictation) داخل خانة المهمة")
        btn_mic.setStyleSheet(
            "QPushButton { background:#F1F5F9; color:#334155; border:1.5px solid #CBD5E1; "
            "border-radius:10px; font-size:11px; font-weight:800; }"
            "QPushButton:hover { background:#E2E8F0; }"
        )
        btn_mic.clicked.connect(self._activate_voice)
        m_row.addWidget(btn_mic)
        root.addLayout(m_row)

        # 3b. REAL voice note recording row (stored in MySQL -> plays live in Basement Sortie Magasin!)
        rec_row = QHBoxLayout()
        rec_row.setSpacing(8)
        self.btn_rec = QPushButton("🎙️ سجّل صوتياً للمخزن")
        self.btn_rec.setFixedHeight(38)
        self.btn_rec.setCursor(Qt.PointingHandCursor)
        self.btn_rec.setStyleSheet(
            "QPushButton { background:#FEF2F2; color:#B91C1C; border:2px solid #FCA5A5; "
            "border-radius:9px; font-size:12.5px; font-weight:900; padding:0 14px; }"
            "QPushButton:hover { background:#FEE2E2; }"
        )
        self.btn_rec.clicked.connect(self._toggle_voice_record)
        rec_row.addWidget(self.btn_rec)

        self.btn_play_preview = QPushButton("▶ استماع")
        self.btn_play_preview.setFixedHeight(38)
        self.btn_play_preview.setEnabled(False)
        self.btn_play_preview.setCursor(Qt.PointingHandCursor)
        self.btn_play_preview.setStyleSheet(SLATE_OUTLINE_QSS)
        self.btn_play_preview.clicked.connect(self._play_preview)
        rec_row.addWidget(self.btn_play_preview)

        self.lbl_rec_status = QLabel("اختياري: سجّل صوتك مباشرة ليسمعه الماغازيني في الطابق السفلي")
        self.lbl_rec_status.setStyleSheet("color:#64748B; font-size:11.5px; font-weight:700;")
        rec_row.addWidget(self.lbl_rec_status, 1)
        root.addLayout(rec_row)

        # 4. Deadline + Printer + Print CTA
        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)
        ctrl.addWidget(QLabel("المهلة:"))
        self.cmb_deadline = QComboBox()
        self.cmb_deadline.setStyleSheet(COMBO_QSS)
        self.cmb_deadline.addItem("15 دقيقة", 15)
        self.cmb_deadline.addItem("30 دقيقة", 30)
        self.cmb_deadline.addItem("ساعة واحدة", 60)
        self.cmb_deadline.addItem("ساعتان", 120)
        self.cmb_deadline.addItem("قبل نهاية اليوم", 480)
        self.cmb_deadline.setCurrentIndex(1)
        ctrl.addWidget(self.cmb_deadline)

        ctrl.addWidget(QLabel("الطابعة:"))
        self.cmb_printer = QComboBox()
        self.cmb_printer.setStyleSheet(COMBO_QSS)
        self.cmb_printer.setMinimumWidth(190)
        default_pr = QPrinterInfo.defaultPrinter().printerName()
        printers = [p.printerName() for p in QPrinterInfo.availablePrinters()]
        for pn in printers:
            self.cmb_printer.addItem(pn, pn)
        # Prefer an A4 printer automatically (avoid thermal XP-80C / virtual PDF)
        a4_pref = next(
            (
                pn for pn in printers
                if any(k in pn.lower() for k in ("brother", "hl-", "laser", "hp ", "canon", "epson", "samsung", "a4"))
                and "80c" not in pn.lower()
            ),
            None,
        )
        if a4_pref:
            self.cmb_printer.setCurrentText(a4_pref)
        elif default_pr and default_pr in printers:
            self.cmb_printer.setCurrentText(default_pr)
        ctrl.addWidget(self.cmb_printer, 1)

        btn_print = QPushButton("📤 إرسال للمخزن (+ طباعة A4)")
        btn_print.setFixedHeight(42)
        btn_print.setCursor(Qt.PointingHandCursor)
        btn_print.setStyleSheet(PRIMARY_CTA_QSS + "QPushButton { font-size:13px; padding:0 16px; }")
        btn_print.clicked.connect(self._send_and_print)
        ctrl.addWidget(btn_print)
        root.addLayout(ctrl)

        # 5. History table (today & pending)
        h_lbl = QLabel("سجل المهام المرسلة (لن تُعتمد المهمة حتى يضغط الماغازيني «✓ تم»):")
        h_lbl.setStyleSheet("font-size:12px; font-weight:800; color:#334155; margin-top:4px;")
        root.addWidget(h_lbl)

        self.tbl = QTableWidget(0, 7)
        self.tbl.setHorizontalHeaderLabels(["الرمز", "العامل", "المهمة", "الصوت", "الوقت / المهلة", "الحالة", "إجراء"])
        self.tbl.setStyleSheet(CLEAN_TABLE_QSS)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(38)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setAlternatingRowColors(True)
        hd = self.tbl.horizontalHeader()
        hd.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(2, QHeaderView.Stretch)
        hd.setSectionResizeMode(3, QHeaderView.Fixed)
        self.tbl.setColumnWidth(3, 96)
        hd.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        hd.setSectionResizeMode(6, QHeaderView.Fixed)
        self.tbl.setColumnWidth(6, 96)
        root.addWidget(self.tbl, 1)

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
        for idx, nm in enumerate(names[:8]):
            b = QPushButton(f"👤 {nm}")
            b.setCheckable(True)
            b.setFixedHeight(38)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton { background:#F8FAFC; color:#0F172A; border:1.5px solid #CBD5E1; "
                "border-radius:8px; font-size:13px; font-weight:800; padding:0 10px; }"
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

    def _set_task_text(self, text: str) -> None:
        self.txt_task.setPlainText(text)
        self.txt_task.setFocus()

    def _activate_voice(self) -> None:
        self.txt_task.setFocus()
        QTimer.singleShot(120, _trigger_windows_dictation)

    def _send_and_print(self) -> None:
        if self._is_recording:
            self._toggle_voice_record()
        worker = (self._selected_worker or "").strip()
        task_text = self.txt_task.toPlainText().strip()
        audio_bytes: Optional[bytes] = None
        audio_ext: Optional[str] = None
        if self._rec_file and os.path.exists(self._rec_file) and os.path.getsize(self._rec_file) > 100:
            with open(self._rec_file, "rb") as f:
                audio_bytes = f.read()
            audio_ext = "m4a"
        if not worker:
            QMessageBox.warning(self, "اختر العامل", "يرجى اختيار اسم العامل المسؤول أولاً.")
            return
        if not task_text and not audio_bytes:
            QMessageBox.warning(self, "أدخل المهمة", "اضغط مهمة جاهزة، اكتب، أو سجّل صوتياً.")
            return
        if not task_text and audio_bytes:
            task_text = "🎙️ مهمة صوتية (اضغط استماع)"

        mins = int(self.cmb_deadline.currentData() or 30)
        now = datetime.now()
        due = now + timedelta(minutes=mins)
        code = f"TK-{now.strftime('%m%d-%H%M%S')}"
        printer_name = str(self.cmb_printer.currentData() or "")
        created_by = str((getattr(self.data_manager, "current_user", None) or {}).get("Full_Name") or "Admin")

        # 1. Log in DB (with voice note blob if recorded!)
        if self.db:
            with self.db.get_db_connection() as conn:
                cur = conn.cursor()
                try:
                    cur.execute(
                        """
                        INSERT INTO Warehouse_Tasks (
                            Task_Code, Worker_Name, Task_Text, Deadline_At, Status,
                            Printer_Name, Created_By, Audio_Blob, Audio_Ext
                        ) VALUES (%s, %s, %s, %s, 'PENDING', %s, %s, %s, %s)
                        """,
                        (code, worker, task_text, due, printer_name, created_by, audio_bytes, audio_ext),
                    )
                    conn.commit()
                finally:
                    cur.close()

        # 2. Print crisp bold Arabic RTL slip directly to A4/Thermal printer (no dialog!)
        if printer_name:
            slip_html = f"""
            <html dir='rtl' lang='ar'>
            <head><meta charset='utf-8'/>
            <style>
              body {{ font-family:'Segoe UI',Tahoma,Arial; color:#000; padding:12px; }}
              .box {{ border:3px solid #000; padding:16px; border-radius:8px; }}
              .hdr {{ text-align:center; font-size:14pt; font-weight:bold; border-bottom:2px solid #000; padding-bottom:6px; margin-bottom:12px; }}
              .worker {{ font-size:24pt; font-weight:900; text-align:center; background:#F1F5F9; padding:10px; border:2px solid #000; margin-bottom:12px; }}
              .task {{ font-size:20pt; font-weight:800; text-align:center; padding:14px 8px; border:1px dashed #333; margin-bottom:12px; }}
              .meta {{ font-size:12pt; line-height:1.8; }}
            </style></head>
            <body>
              <div class='box'>
                <div class='hdr'>📋 بطاقة مهمة مخزن — {html.escape(code)}</div>
                <div class='worker'>العامل المسؤول: {html.escape(worker)}</div>
                <div class='task'>{html.escape(task_text)}</div>
                <div class='meta'>
                  <b>وقت الإرسال:</b> <span dir='ltr'>\u2066{now.strftime('%Y-%m-%d %H:%M')}\u2069</span><br/>
                  <b>المهلة قبل:</b> <span dir='ltr'>\u2066{due.strftime('%H:%M')}\u2069</span> ({mins} دقيقة)<br/>
                  <b>مرسل من:</b> {html.escape(created_by)}<br/>
                  <b>الحالة:</b> ☐ تم التنفيذ — يرجّع هذه الورقة للماغازيني بعد الانتهاء
                </div>
              </div>
            </body></html>
            """
            try:
                pr = QPrinter(QPrinter.HighResolution)
                pr.setPrinterName(printer_name)
                pr.setOutputFormat(QPrinter.NativeFormat)
                doc = QTextDocument()
                doc.setHtml(slip_html)
                doc.print_(pr)
            except Exception as exc:
                QMessageBox.warning(self, "تنبيه الطباعة", f"تم حفظ المهمة لكن تعذّرت الطباعة:\n{exc}")

        self.txt_task.clear()
        self._rec_file = None
        self._rec_seconds = 0
        self.btn_play_preview.setEnabled(False)
        self.btn_rec.setText("🎙️ سجّل صوتياً للمخزن")
        self.lbl_rec_status.setText("اختياري: سجّل صوتك مباشرة ليسمعه الماغازيني في الطابق السفلي")
        self.lbl_rec_status.setStyleSheet("color:#64748B; font-size:11.5px; font-weight:700;")
        self._refresh_history()
        QMessageBox.information(
            self,
            "تم الإرسال والطباعة",
            f"✅ أُرسلت المهمة ({code}) باسم «{worker}» وطُبعت على:\n{printer_name or '—'}",
        )

    def _mark_done(self, task_id: int) -> None:
        if not self.db:
            return
        with self.db.get_db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute(
                    "UPDATE Warehouse_Tasks SET Status='DONE', Done_At=NOW() WHERE Task_ID=%s",
                    (int(task_id),),
                )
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
                    SELECT Task_ID, Task_Code, Worker_Name, Task_Text, Deadline_At, Status, Created_At,
                           (Audio_Blob IS NOT NULL) AS Has_Audio
                    FROM Warehouse_Tasks
                    ORDER BY FIELD(Status, 'PENDING', 'DONE'), Task_ID DESC
                    LIMIT 40
                    """
                )
                rows = cur.fetchall() or []
            finally:
                cur.close()

        now = datetime.now()
        for ri, r in enumerate(rows):
            self.tbl.insertRow(ri)
            it0 = QTableWidgetItem(str(r.get("Task_Code") or ""))
            it0.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(ri, 0, it0)

            it1 = QTableWidgetItem(str(r.get("Worker_Name") or ""))
            it1.setTextAlignment(Qt.AlignCenter)
            it1.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl.setItem(ri, 1, it1)

            self.tbl.setItem(ri, 2, QTableWidgetItem(str(r.get("Task_Text") or "")))

            if int(r.get("Has_Audio") or 0) == 1:
                b_play = QPushButton("▶ استماع")
                b_play.setFixedHeight(28)
                b_play.setCursor(Qt.PointingHandCursor)
                b_play.setStyleSheet(
                    "QPushButton { background:#EFF6FF; color:#1D4ED8; border:1px solid #93C5FD; "
                    "border-radius:6px; font-weight:800; font-size:11px; }"
                )
                b_play.clicked.connect(lambda _=False, tid=int(r["Task_ID"]): self._play_task_audio(tid))
                self.tbl.setCellWidget(ri, 3, b_play)
            else:
                it_a = QTableWidgetItem("—")
                it_a.setTextAlignment(Qt.AlignCenter)
                self.tbl.setItem(ri, 3, it_a)

            due_dt = r.get("Deadline_At")
            due_s = due_dt.strftime("%H:%M") if isinstance(due_dt, datetime) else str(due_dt or "")[:16]
            it3 = QTableWidgetItem(f"قبل {due_s}")
            it3.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(ri, 4, it3)

            st = str(r.get("Status") or "PENDING").upper()
            is_late = st == "PENDING" and isinstance(due_dt, datetime) and now > due_dt
            if st == "DONE":
                st_lbl, st_col = "✓ تم", "#059669"
            elif is_late:
                st_lbl, st_col = "⚠ متأخرة", "#DC2626"
            else:
                st_lbl, st_col = "⏳ قيد التنفيذ", "#D97706"
            it4 = QTableWidgetItem(st_lbl)
            it4.setTextAlignment(Qt.AlignCenter)
            it4.setForeground(QColor(st_col))
            it4.setFont(QFont("Segoe UI", 9.5, QFont.Bold))
            self.tbl.setItem(ri, 5, it4)

            if st == "PENDING":
                b_done = QPushButton("✓ تم")
                b_done.setFixedHeight(28)
                b_done.setCursor(Qt.PointingHandCursor)
                b_done.setStyleSheet(
                    "QPushButton { background:#ECFDF5; color:#065F46; border:1px solid #6EE7B7; "
                    "border-radius:6px; font-weight:800; font-size:11.5px; }"
                )
                b_done.clicked.connect(lambda _=False, tid=int(r["Task_ID"]): self._mark_done(tid))
                self.tbl.setCellWidget(ri, 6, b_done)
            else:
                it5 = QTableWidgetItem("—")
                it5.setTextAlignment(Qt.AlignCenter)
                self.tbl.setItem(ri, 6, it5)
