from decimal import Decimal
import re
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import sys
try:
    import mysql.connector
except ImportError:
    import types
    fake_mysql = types.ModuleType("mysql")
    fake_connector = types.ModuleType("mysql.connector")
    fake_errorcode = types.ModuleType("mysql.connector.errorcode")
    fake_pooling = types.ModuleType("mysql.connector.pooling")
    class Error(Exception):
        pass
    fake_connector.Error = Error
    fake_connector.errorcode = fake_errorcode
    fake_connector.pooling = fake_pooling
    fake_mysql.connector = fake_connector
    mysql = fake_mysql
    sys.modules["mysql"] = fake_mysql
    sys.modules["mysql.connector"] = fake_connector
    sys.modules["mysql.connector.errorcode"] = fake_errorcode
    sys.modules["mysql.connector.pooling"] = fake_pooling

try:
    import dotenv
except ImportError:
    import types
    fake_dotenv = types.ModuleType("dotenv")
    fake_dotenv.load_dotenv = lambda *args, **kwargs: None
    sys.modules["dotenv"] = fake_dotenv

try:
    import sqlalchemy
    import sqlalchemy.engine
except ImportError:
    import types
    fake_sqlalchemy = types.ModuleType("sqlalchemy")
    fake_sqlalchemy.__path__ = []
    fake_engine = types.ModuleType("sqlalchemy.engine")
    class URL:
        @staticmethod
        def create(*args, **kwargs):
            return ""
    fake_engine.URL = URL
    fake_sqlalchemy.create_engine = lambda *args, **kwargs: None
    fake_sqlalchemy.text = lambda s: s
    fake_sqlalchemy.inspect = lambda s: None
    fake_sqlalchemy.engine = fake_engine
    sys.modules["sqlalchemy"] = fake_sqlalchemy
    sys.modules["sqlalchemy.engine"] = fake_engine
try:
    import pandas
except ImportError:
    import types
    fake_pandas = types.ModuleType("pandas")
    sys.modules["pandas"] = fake_pandas

try:
    import numpy
except ImportError:
    import types
    fake_numpy = types.ModuleType("numpy")
    sys.modules["numpy"] = fake_numpy

try:
    import xlsxwriter
    HAS_EXCEL_LIB = True
except ImportError:
    try:
        import openpyxl
        HAS_EXCEL_LIB = True
    except ImportError:
        HAS_EXCEL_LIB = False

from database.inventory_count_manager import InventoryCountManager


class FakeCursor:
    def __init__(
        self,
        fetchone_rows=None,
        fetchall_rows=None,
        lastrowid=123,
        rowcount=1,
        execute_errors=None,
    ):
        self.fetchone_rows = list(fetchone_rows or [])
        self.fetchall_rows = list(fetchall_rows or [])
        self.execute_errors = list(execute_errors or [])
        self.executed = []
        self.closed = False
        self.lastrowid = lastrowid
        self.rowcount = rowcount

    def execute(self, query, params=None):
        if self.execute_errors:
            error = self.execute_errors.pop(0)
            if error:
                raise error
        if params is not None and isinstance(params, (tuple, list)):
            num_placeholders = len(re.findall(r"%s", query))
            if num_placeholders != len(params):
                raise mysql.connector.Error(
                    f"Not all parameters were used in the SQL statement: expected {num_placeholders}, got {len(params)}"
                )
        self.executed.append((query, params))

    def fetchone(self):
        if self.fetchone_rows:
            return self.fetchone_rows.pop(0)
        return None

    def fetchall(self):
        if self.fetchall_rows:
            return self.fetchall_rows.pop(0)
        return []

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, cursor):
        self.cursor_obj = cursor
        self.started = False
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def start_transaction(self):
        self.started = True

    def cursor(self, dictionary=False):
        self.dictionary = dictionary
        return self.cursor_obj

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def is_connected(self):
        return not self.closed

    def close(self):
        self.closed = True


class FakeDb:
    def __init__(self, connection):
        if isinstance(connection, list):
            self.connections = list(connection)
            self.connection = self.connections[0] if self.connections else None
        else:
            self.connections = [connection]
            self.connection = connection

    def get_raw_connection(self):
        return self._next_connection()

    def get_db_connection(self):
        return self._next_connection()

    def _next_connection(self):
        if len(self.connections) > 1:
            self.connection = self.connections.pop(0)
            return self.connection
        return self.connections[0]


class ErrorDb:
    def __init__(self, error=None):
        self.error = error or mysql.connector.Error("database boom")

    def get_raw_connection(self):
        raise self.error

    def get_db_connection(self):
        raise self.error


class FakeStockMovementLog:
    def __init__(self, movement_id=501):
        self.movement_id = movement_id
        self.calls = []

    def create_movement_log(self, **kwargs):
        self.calls.append(kwargs)
        return self.movement_id


def make_manager(db=None, stock_movement_log=None):
    manager = InventoryCountManager.__new__(InventoryCountManager)
    manager.db = db
    manager.stock_movement_log = stock_movement_log
    return manager
