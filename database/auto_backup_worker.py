# database/auto_backup_worker.py

import time
import logging
from PySide6.QtCore import QThread
from ui.widgets.settings.local_settings import get_local_settings_store

class AutoBackupWorker(QThread):
    def __init__(self, data_manager):
        super().__init__()
        self.data_manager = data_manager
        self.local_settings = get_local_settings_store(data_manager)
        self.running = True

    def run(self):
        # مهم جداً: إعادة تعيين المتغير إلى True في حال تم عمل Restart للـ Thread من الإعدادات
        self.running = True
        if not self.data_manager or not getattr(self.data_manager, 'db', None):
            logging.info("Auto-backup worker skipped: no database connection is available.")
            return

        logging.info("🔄 Auto-backup worker started in background.")
        last_warn_key = None

        while self.running:
            try:
                # 1. قراءة الإعدادات
                config = self.local_settings.load_general()

                # 2. استخراج قيم الحفظ التلقائي
                is_enabled = config.get("auto_backup_enabled", False)
                interval_mins = float(config.get("auto_backup_interval", 60.0))
                password = config.get("auto_backup_password", "")
                max_auto_backups = int(config.get("auto_backup_max_files", 5))

                backup_paths = config.get("backup_paths", [])
                if not backup_paths and config.get("backup_path"):
                    backup_paths = [config["backup_path"]]

                if not is_enabled:
                    warn_key = "disabled"
                    if last_warn_key != warn_key:
                        logging.warning("⚠️ Data readiness: auto-backup is DISABLED in local settings.")
                        last_warn_key = warn_key
                    self._sleep_check(60)
                    continue

                if not backup_paths:
                    warn_key = "no_paths"
                    if last_warn_key != warn_key:
                        logging.warning("⚠️ Data readiness: auto-backup is enabled but no backup folder is configured.")
                        last_warn_key = warn_key
                    self._sleep_check(60)
                    continue

                import os
                missing_paths = [p for p in backup_paths if not os.path.isdir(str(p))]
                if len(missing_paths) == len(backup_paths):
                    warn_key = ("all_missing", tuple(missing_paths))
                    if last_warn_key != warn_key:
                        logging.warning(f"⚠️ Data readiness: none of the configured backup paths exist: {missing_paths}")
                        last_warn_key = warn_key
                    self._sleep_check(60)
                    continue
                if missing_paths:
                    warn_key = ("some_missing", tuple(missing_paths))
                    if last_warn_key != warn_key:
                        logging.warning(f"⚠️ Data readiness: some backup paths are missing and will be skipped: {missing_paths}")
                        last_warn_key = warn_key
                else:
                    last_warn_key = None
                backup_paths = [p for p in backup_paths if os.path.isdir(str(p))]

                # 3. تنفيذ عملية الحفظ
                # (تم تصحيح الاستدعاء هنا)
                success, msg = self.data_manager.db.create_multi_backup(backup_paths, password, is_auto=True, max_auto_backups=max_auto_backups)

                if success:
                    logging.info(f"✅ Auto-backup success: {msg}")
                else:
                    logging.warning(f"⚠️ Auto-backup issue: {msg}")

                # 4. النوم للفترة المحددة في الإعدادات (تحويل الدقائق إلى ثواني)
                sleep_seconds = int(interval_mins * 60)
                self._sleep_check(sleep_seconds)

            except Exception as e:
                logging.error(f"❌ Critical error in auto-backup thread: {e}")
                self._sleep_check(60) # راحة دقيقة في حال حدوث خطأ كارثي لتجنب تجميد المعالج

    def _sleep_check(self, seconds):
        """
        دالة ذكية للنوم:
        تنام ثانية بثانية لتسمح بالتوقف الفوري للـ Thread عند إغلاق التطبيق
        بدلاً من تجميد الواجهة لوقت طويل.
        """
        for _ in range(seconds):
            if not self.running:
                break
            time.sleep(1)

    def stop(self):
        """إيقاف الـ Thread بأمان تام"""
        self.running = False
        self.wait()


def get_backup_status_summary(data_manager) -> dict:
    """Inspect local auto-backup configuration and newest backup file on disk.

    Returns a dict with:
      - level: 'ok' | 'warn' | 'danger'
      - short_label: compact status pill text
      - detail: multi-line Arabic summary
      - latest_file: full path or None
      - latest_time: datetime or None
      - age_hours: float or None
      - enabled: bool
      - paths: list[str]
    """
    import os
    from datetime import datetime

    store = get_local_settings_store(data_manager)
    config = store.load_general() if store else {}
    enabled = bool(config.get("auto_backup_enabled", False))
    paths = list(config.get("backup_paths") or [])
    if not paths and config.get("backup_path"):
        paths = [str(config["backup_path"])]
    existing_paths = [str(p) for p in paths if p and os.path.isdir(str(p))]

    valid_exts = (".sql", ".zip", ".bak", ".gz", ".enc", ".dump")
    newest_file = None
    newest_mtime = 0.0
    for folder in existing_paths:
        try:
            for entry in os.scandir(folder):
                if entry.is_file() and entry.name.lower().endswith(valid_exts):
                    mt = entry.stat().st_mtime
                    if mt > newest_mtime:
                        newest_mtime = mt
                        newest_file = entry.path
        except OSError:
            continue

    if not paths:
        return {
            "level": "danger",
            "short_label": "⚠ النسخ الاحتياطي غير مُعدّ",
            "detail": "لم يتم تحديد مجلد للنسخ الاحتياطي بعد.\nيُنصح بشدة باختيار مجلد على قرص خارجي أو USB لحماية بيانات المحل.",
            "latest_file": None,
            "latest_time": None,
            "age_hours": None,
            "enabled": enabled,
            "paths": [],
        }

    if not existing_paths:
        return {
            "level": "danger",
            "short_label": "⚠ مجلد النسخ غير متوفر",
            "detail": "المجلدات المضبوطة غير متصلة حالياً:\n" + "\n".join(str(p) for p in paths),
            "latest_file": None,
            "latest_time": None,
            "age_hours": None,
            "enabled": enabled,
            "paths": paths,
        }

    if not newest_file:
        return {
            "level": "danger",
            "short_label": "⚠ لا توجد نسخة احتياطية",
            "detail": "المجلد موجود لكن لا يحتوي على أي نسخة احتياطية بعد.\nاضغط «نسخ احتياطي الآن» لإنشاء أول نسخة.",
            "latest_file": None,
            "latest_time": None,
            "age_hours": None,
            "enabled": enabled,
            "paths": existing_paths,
        }

    dt = datetime.fromtimestamp(newest_mtime)
    age_hours = max(0.0, (datetime.now() - dt).total_seconds() / 3600.0)
    if age_hours < 1:
        age_txt = "منذ أقل من ساعة"
    elif age_hours < 24:
        age_txt = f"منذ {int(age_hours)} ساعة"
    else:
        age_txt = f"منذ {int(age_hours // 24)} يوم"

    if age_hours <= 24 and enabled:
        level = "ok"
        short = f"💾 النسخ الاحتياطي: {age_txt}"
    elif age_hours <= 72:
        level = "warn"
        short = f"⚠ النسخ الاحتياطي: {age_txt}"
    else:
        level = "danger"
        short = f"🚨 النسخ الاحتياطي قديم ({age_txt})"

    mode_txt = "مفعّل تلقائياً" if enabled else "معطّل تلقائياً (يُنصح بتفعيله)"
    detail = (
        f"الحالة: {mode_txt}\n"
        f"آخر نسخة: {os.path.basename(newest_file)}\n"
        f"التاريخ: {dt.strftime('%Y-%m-%d %H:%M')} ({age_txt})\n"
        f"المجلدات: {', '.join(existing_paths)}"
    )
    return {
        "level": level,
        "short_label": short,
        "detail": detail,
        "latest_file": newest_file,
        "latest_time": dt,
        "age_hours": age_hours,
        "enabled": enabled,
        "paths": existing_paths,
    }
