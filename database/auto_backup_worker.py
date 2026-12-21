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
