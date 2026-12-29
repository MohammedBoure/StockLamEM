# database/base/schema_initializer/_mixin.py

import json
import logging

import mysql.connector

from ._indexes import INDEX_QUERIES
from ._permissions import _ALL_PERMISSIONS
from ._tables_core import CORE_SCHEMA_QUERIES
from ._tables_workflow import WORKFLOW_SCHEMA_QUERIES

SCHEMA_QUERIES = CORE_SCHEMA_QUERIES + WORKFLOW_SCHEMA_QUERIES


class SchemaInitializerMixin:
    """Mixin that provides _initialize_schema() to the Database class."""

    def _create_default_admin(self, cursor, force_grant_all: bool = False):
        cursor.execute("SELECT User_ID FROM Users WHERE Username = 'admin'")
        admin_exists = cursor.fetchone()

        perms_dict = {perm: True for perm in _ALL_PERMISSIONS}
        perms_json = json.dumps(perms_dict)

        plain_pw = "admin123"

        if not admin_exists:
            logging.info("Creating default Admin account...")
            query = """
                INSERT INTO Users (Username, Password, Role, Full_Name, Permissions)
                VALUES (%s, %s, %s, %s, %s)
            """
            cursor.execute(
                query,
                ("admin", plain_pw, "Admin", "Administrateur Système", perms_json),
            )
        else:
            cursor.execute("SELECT Permissions FROM Users WHERE Username = 'admin'")
            res = cursor.fetchone()
            current_perms = {}
            if res and res[0]:
                try:
                    if isinstance(res[0], str):
                        current_perms = json.loads(res[0])
                    elif isinstance(res[0], dict):
                        current_perms = res[0]
                except Exception:
                    current_perms = {}

            updated = False
            for perm in _ALL_PERMISSIONS:
                if force_grant_all:
                    if current_perms.get(perm) is not True:
                        current_perms[perm] = True
                        updated = True
                elif perm not in current_perms:
                    current_perms[perm] = True
                    updated = True

            if force_grant_all:
                cursor.execute(
                    "UPDATE Users SET Role = 'Admin', Is_Active = 1, Permissions = %s WHERE Username = 'admin'",
                    (json.dumps(current_perms),),
                )
            elif updated:
                cursor.execute(
                    "UPDATE Users SET Permissions = %s WHERE Username = 'admin'",
                    (json.dumps(current_perms),),
                )

    def _initialize_schema(self):
        try:
            with self.get_db_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")

                logging.info("Initializing schema tables and migrations...")

                # Execute all schema creation and migration queries in one go
                for query in SCHEMA_QUERIES:
                    try:
                        cursor.execute(query)
                        while cursor.nextset():
                            pass
                    except mysql.connector.Error as err:
                        # Log but ignore errors related to ALTER TABLE if column already exists
                        # Error 1060: Duplicate column name
                        # Error 1061/1826: Duplicate key/foreign-key name.
                        # Error 1091: Key does not exist during DROP INDEX migrations.
                        if err.errno in (1060, 1061, 1091, 1826):
                            pass
                        elif err.errno == 1022:
                            logging.info(
                                "Skipped a schema constraint because existing rows "
                                "would conflict; no existing data was changed."
                            )
                        else:
                            logging.warning(
                                f"Schema warning during query '{query[:30]}...': {err}"
                            )

                logging.info("Creating performance indexes...")
                for query in INDEX_QUERIES:
                    try:
                        cursor.execute(query)
                        while cursor.nextset():
                            pass
                    except mysql.connector.Error as err:
                        if err.errno == 1061:  # Duplicate index name
                            pass
                        elif err.errno == 1022:
                            logging.info(
                                "Skipped a unique index because existing rows contain "
                                "duplicate values; no rows were deleted or rewritten."
                            )
                        else:
                            logging.warning(f"Index creation warning: {err}")

                # Create Default Admin User
                self._create_default_admin(cursor)

                cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
                logging.info("✅ Schema initialized successfully.")

        except mysql.connector.Error as err:
            logging.error(f"❌ Failed to initialize schema: {err}")
