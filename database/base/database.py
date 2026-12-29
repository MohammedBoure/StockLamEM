# database/base/database.py

from .connection import Database as _DatabaseBase
from .schema_initializer import SchemaInitializerMixin
from .backup_manager import BackupManagerMixin

class Database(SchemaInitializerMixin, BackupManagerMixin, _DatabaseBase):
    """
    Main Database class.

    Assembled from focused mixins:
      - connection.py         → connection pool, get_db_connection, get_raw_connection
      - schema_initializer.py → _initialize_schema (CREATE TABLE, migrations, indexes)
      - backup_manager.py     → CSV / Excel backup & restore, CSV / Excel archive helpers
    """
