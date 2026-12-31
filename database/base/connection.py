import mysql.connector
from mysql.connector import pooling
import logging
import os
import threading
import time
from contextlib import contextmanager
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from .config import get_env_bool, get_external_path

DEFAULT_POOL_SIZE = 24
INITIAL_WARM_CONNECTIONS = 4
POOL_ACQUIRE_TIMEOUT_S = 3.0


class Database:
    _instance = None
    _pool = None
    _pool_size = 0
    _pool_created = 0
    _pool_lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(Database, cls).__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self):
        if getattr(self, '_initialized', False):
            return

        env_path = get_external_path(".env")
        load_dotenv(env_path, override=True)

        self.db_config = {
            'host': os.getenv('DB_HOST', 'localhost'),
            'user': os.getenv('DB_USER'),
            'password': os.getenv('DB_PASSWORD'),
            'database': os.getenv('DB_NAME'),
            'port': int(os.getenv('DB_PORT', 3306)),
            'connection_timeout': int(os.getenv('DB_CONNECT_TIMEOUT', 5))
        }

        if not all([self.db_config['user'], self.db_config['password'], self.db_config['database']]):
            raise ValueError("Database configuration is missing in .env file.")

        self._ensure_database_exists()

        if Database._pool is None:
            try:
                max_allowed = int(getattr(pooling, "CNX_POOL_MAXSIZE", 32))
                try:
                    requested_size = int(os.getenv("DB_POOL_SIZE", DEFAULT_POOL_SIZE))
                except (TypeError, ValueError):
                    requested_size = DEFAULT_POOL_SIZE
                pool_size = max(4, min(requested_size, max_allowed))

                pool = pooling.MySQLConnectionPool(
                    pool_name="modernlam_pool",
                    pool_size=pool_size,
                    pool_reset_session=True,
                )
                pool.set_config(
                    use_pure=True,
                    auth_plugin='mysql_native_password',
                    **self.db_config,
                )
                # Pre-warm a compact baseline for fast startup and grow lazily up to pool_size.
                warm_count = min(INITIAL_WARM_CONNECTIONS, pool_size)
                for _ in range(warm_count):
                    pool.add_connection()

                with Database._pool_lock:
                    Database._pool = pool
                    Database._pool_size = pool_size
                    Database._pool_created = warm_count

                logging.info(
                    "Connection pool initialized successfully (Max size: %s, initial: %s).",
                    pool_size,
                    warm_count,
                )
            except Exception as e:
                logging.error(f"❌ Failed to initialize Connection Pool: {e}")
                raise

        try:
            db_url = URL.create(
                "mysql+mysqlconnector",
                username=self.db_config['user'],
                password=self.db_config['password'],
                host=self.db_config['host'],
                port=self.db_config['port'],
                database=self.db_config['database']
            )
            self.engine = create_engine(
                db_url,
                connect_args={
                    'use_pure': True,
                    'auth_plugin': 'mysql_native_password',
                    'connection_timeout': self.db_config['connection_timeout'],
                },
                pool_pre_ping=True,
                pool_recycle=1800,
                echo=False
            )
        except Exception as e:
            logging.error(f"Failed to create SQLAlchemy engine: {e}")
            raise

        self.schema_check_on_startup = get_env_bool(
            "DB_SCHEMA_CHECK_ON_STARTUP",
            default=False
        )
        schema_missing = self._schema_missing()
        is_local = self.db_config['host'] in ['127.0.0.1', 'localhost']
        if schema_missing:
            logging.info("Database schema is missing. Running initial schema setup.")
            self._initialize_schema()
        elif is_local and self.schema_check_on_startup:
            self._initialize_schema()
        else:
            logging.info(
                "Schema startup checks skipped. Set DB_SCHEMA_CHECK_ON_STARTUP=true "
                "in .env to run migrations."
            )
        self._initialized = True

    @classmethod
    def reset_connection_state(cls):
        instance = cls._instance
        if instance is not None:
            engine = getattr(instance, 'engine', None)
            if engine is not None:
                try:
                    engine.dispose()
                except Exception:
                    logging.debug("Failed to dispose SQLAlchemy engine during reset.", exc_info=True)
            for attr in ('db_config', 'engine', 'schema_check_on_startup', '_initialized'):
                if hasattr(instance, attr):
                    try:
                        delattr(instance, attr)
                    except Exception:
                        pass
        with cls._pool_lock:
            cls._pool = None
            cls._pool_size = 0
            cls._pool_created = 0
        cls._instance = None

    def _ensure_database_exists(self):
        try:
            conn_config = self.db_config.copy()
            db_name = conn_config.pop('database')
            conn_config['use_pure'] = True
            conn_config['auth_plugin'] = 'mysql_native_password'

            with mysql.connector.connect(**conn_config) as conn:
                cursor = conn.cursor()
                escaped_db_name = db_name.replace("`", "``")
                cursor.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{escaped_db_name}` "
                    f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
                )
        except mysql.connector.Error as err:
            logging.error(f"❌ Could not verify/create database: {err}")
            raise

    def _schema_missing(self):
        try:
            with self.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SHOW TABLES LIKE 'Users'")
                return cursor.fetchone() is None
        except mysql.connector.Error as err:
            logging.warning(f"Could not verify database schema presence: {err}")
            return False

    @classmethod
    def _is_pool_error(cls, exc: Exception) -> bool:
        pool_err_type = getattr(mysql.connector, "PoolError", None) or getattr(pooling, "PoolError", None)
        if pool_err_type is not None and isinstance(exc, pool_err_type):
            return True
        return exc.__class__.__name__ == "PoolError"

    @classmethod
    def _acquire_pooled_connection(cls, timeout_s: float = POOL_ACQUIRE_TIMEOUT_S):
        """Checkout a pooled connection, lazily growing up to _pool_size and retrying on PoolError."""
        pool = cls._pool
        if pool is None:
            raise RuntimeError("Database connection pool is not initialized.")

        deadline = time.monotonic() + max(0.0, float(timeout_s))
        sleep_s = 0.015
        last_err = None

        while True:
            try:
                return pool.get_connection()
            except Exception as err:
                if not cls._is_pool_error(err):
                    raise
                last_err = err

                grow = False
                with cls._pool_lock:
                    if cls._pool_created < cls._pool_size:
                        cls._pool_created += 1
                        grow = True

                if grow:
                    try:
                        pool.add_connection()
                        continue
                    except Exception as grow_err:
                        with cls._pool_lock:
                            cls._pool_created = max(0, cls._pool_created - 1)
                        if cls._is_pool_error(grow_err):
                            # Another thread returned a connection concurrently; retry checkout.
                            continue
                        last_err = grow_err
                        logging.warning("Lazy pool expansion failed; waiting for free connection: %s", grow_err)

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logging.error("Connection pool exhausted after %.2fs wait: %s", timeout_s, last_err)
                    raise last_err

                time.sleep(min(sleep_s, max(0.005, remaining)))
                sleep_s = min(sleep_s * 1.5, 0.06)

    @contextmanager
    def get_db_connection(self):
        conn = None
        try:
            conn = Database._acquire_pooled_connection()
            yield conn
            conn.commit()
        except mysql.connector.Error as err:
            logging.error(f"Database error: {err}")
            if conn:
                try:
                    if conn.is_connected():
                        conn.rollback()
                except Exception:
                    logging.debug("Rollback skipped on broken connection.", exc_info=True)
            raise
        finally:
            if conn is not None:
                # PooledMySQLConnection sets _cnx = None once returned; guard against double-close.
                if getattr(conn, "_cnx", True) is not None:
                    try:
                        conn.close()
                    except Exception:
                        logging.debug("Error returning pooled DB connection.", exc_info=True)

    def get_raw_connection(self):
        return Database._acquire_pooled_connection()
