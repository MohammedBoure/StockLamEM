# database/pos_feature_manager/_schema.py

import logging
import mysql.connector


class POSSchemaMixin:
    """Idempotent POS table, column and index schema migrations."""

    def ensure_schema(self):
        queries = [
            """
            CREATE TABLE IF NOT EXISTS POS_Sale_Payments (
                Payment_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Invoice_ID BIGINT UNSIGNED NOT NULL,
                Payment_Line_No INT UNSIGNED NOT NULL,
                Payment_Method VARCHAR(64) NOT NULL DEFAULT 'Cash',
                Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Tendered_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Change_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Reference VARCHAR(150) NULL,
                Payment_UUID VARCHAR(80) NOT NULL UNIQUE,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Invoice_ID) REFERENCES Sales_Invoices(Invoice_ID) ON DELETE CASCADE,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL,
                UNIQUE KEY uq_pos_sale_payment_line (Invoice_ID, Payment_Line_No)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Sale_Drafts (
                Draft_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Draft_Ref VARCHAR(100) NOT NULL UNIQUE,
                Draft_Type ENUM('Held', 'Quote') NOT NULL DEFAULT 'Held',
                Client_ID INT UNSIGNED NULL,
                Invoice_Date DATE NOT NULL,
                Cart_JSON LONGTEXT NOT NULL,
                Total_Amount_TTC DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Status ENUM('Open', 'Converted', 'Cancelled') NOT NULL DEFAULT 'Open',
                Expires_At DATE NULL,
                Converted_Invoice_ID BIGINT UNSIGNED NULL,
                Notes TEXT NULL,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (Client_ID) REFERENCES Clients(Client_ID) ON DELETE SET NULL,
                FOREIGN KEY (Converted_Invoice_ID) REFERENCES Sales_Invoices(Invoice_ID) ON DELETE SET NULL,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Sale_Returns (
                Return_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Return_No VARCHAR(100) NOT NULL UNIQUE,
                Original_Invoice_ID BIGINT UNSIGNED NULL,
                Client_ID INT UNSIGNED NULL,
                Return_Date DATE NOT NULL,
                Return_Type ENUM('Return', 'Exchange') NOT NULL DEFAULT 'Return',
                Status ENUM('Draft', 'Validated', 'Cancelled') NOT NULL DEFAULT 'Draft',
                Refund_Method VARCHAR(64) NULL,
                Refund_Amount DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Reason VARCHAR(255) NULL,
                Exchange_Invoice_ID BIGINT UNSIGNED NULL,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (Original_Invoice_ID) REFERENCES Sales_Invoices(Invoice_ID) ON DELETE SET NULL,
                FOREIGN KEY (Client_ID) REFERENCES Clients(Client_ID) ON DELETE SET NULL,
                FOREIGN KEY (Exchange_Invoice_ID) REFERENCES Sales_Invoices(Invoice_ID) ON DELETE SET NULL,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Sale_Return_Details (
                Return_Detail_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Return_ID BIGINT UNSIGNED NOT NULL,
                Original_Detail_ID BIGINT UNSIGNED NULL,
                Product_ID INT UNSIGNED NOT NULL,
                Batch_ID BIGINT UNSIGNED NULL,
                Qty_Returned DECIMAL(10, 2) NOT NULL,
                Unit_Price_HT DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                TVA_Percent DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
                Line_Total_HT DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Line_Total_TTC DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                FOREIGN KEY (Return_ID) REFERENCES POS_Sale_Returns(Return_ID) ON DELETE CASCADE,
                FOREIGN KEY (Original_Detail_ID) REFERENCES Sales_Details(Detail_ID) ON DELETE SET NULL,
                FOREIGN KEY (Product_ID) REFERENCES Products_Master(Product_ID) ON UPDATE CASCADE,
                FOREIGN KEY (Batch_ID) REFERENCES Inventory_Batches(Batch_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Cash_Movements (
                Movement_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Cash_Session_ID BIGINT UNSIGNED NOT NULL,
                Movement_Type ENUM('Cash_In', 'Cash_Out', 'Refund') NOT NULL,
                Amount DECIMAL(15, 2) NOT NULL,
                Reason VARCHAR(255) NOT NULL,
                Reference VARCHAR(150) NULL,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Cash_Session_ID) REFERENCES POS_Cash_Sessions(Cash_Session_ID) ON DELETE CASCADE,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Audit_Log (
                Audit_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Entity_Type VARCHAR(60) NOT NULL,
                Entity_ID BIGINT UNSIGNED NULL,
                Action VARCHAR(80) NOT NULL,
                Details TEXT NULL,
                User_ID INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (User_ID) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Promotions (
                Promotion_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Promotion_Code VARCHAR(80) NULL UNIQUE,
                Promotion_Name VARCHAR(150) NOT NULL,
                Promotion_Type ENUM('Percent', 'Fixed', 'BuyXGetY') NOT NULL DEFAULT 'Percent',
                Value DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Buy_Qty DECIMAL(10, 2) NULL,
                Get_Qty DECIMAL(10, 2) NULL,
                Min_Amount DECIMAL(15, 2) NULL,
                Starts_At DATE NULL,
                Ends_At DATE NULL,
                Priority INT NOT NULL DEFAULT 0,
                Is_Stackable BOOLEAN NOT NULL DEFAULT FALSE,
                Is_Active BOOLEAN NOT NULL DEFAULT TRUE,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Promotion_Products (
                Promotion_ID BIGINT UNSIGNED NOT NULL,
                Product_ID INT UNSIGNED NOT NULL,
                PRIMARY KEY (Promotion_ID, Product_ID),
                FOREIGN KEY (Promotion_ID) REFERENCES POS_Promotions(Promotion_ID) ON DELETE CASCADE,
                FOREIGN KEY (Product_ID) REFERENCES Products_Master(Product_ID) ON UPDATE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Loyalty_Accounts (
                Loyalty_Account_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Client_ID INT UNSIGNED NOT NULL UNIQUE,
                Points_Balance DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Total_Earned DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Total_Redeemed DECIMAL(15, 2) NOT NULL DEFAULT 0.00,
                Is_Active BOOLEAN NOT NULL DEFAULT TRUE,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                Updated_At DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                FOREIGN KEY (Client_ID) REFERENCES Clients(Client_ID) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS POS_Loyalty_Transactions (
                Loyalty_Transaction_ID BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
                Loyalty_Account_ID BIGINT UNSIGNED NOT NULL,
                Invoice_ID BIGINT UNSIGNED NULL,
                Transaction_Type ENUM('Earn', 'Redeem', 'Adjust', 'Reverse') NOT NULL,
                Points DECIMAL(15, 2) NOT NULL,
                Notes VARCHAR(255) NULL,
                Created_By INT UNSIGNED NULL,
                Created_At DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (Loyalty_Account_ID) REFERENCES POS_Loyalty_Accounts(Loyalty_Account_ID) ON DELETE CASCADE,
                FOREIGN KEY (Invoice_ID) REFERENCES Sales_Invoices(Invoice_ID) ON DELETE SET NULL,
                FOREIGN KEY (Created_By) REFERENCES Users(User_ID) ON DELETE SET NULL
            )
            """,
            "ALTER TABLE Clients ADD COLUMN Credit_Limit DECIMAL(15, 2) NOT NULL DEFAULT 0.00;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Expected_Versement DECIMAL(15, 2) NOT NULL DEFAULT 0.00;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Expected_Other DECIMAL(15, 2) NOT NULL DEFAULT 0.00;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Expected_Credit DECIMAL(15, 2) NOT NULL DEFAULT 0.00;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Counted_Card DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Counted_Transfer DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Counted_Versement DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Counted_Other DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Counted_Credit DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Card_Difference DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Transfer_Difference DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Versement_Difference DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Other_Difference DECIMAL(15, 2) NULL;",
            "ALTER TABLE POS_Cash_Sessions ADD COLUMN Credit_Difference DECIMAL(15, 2) NULL;"
        ]
        try:
            with self.db.get_db_connection() as conn:
                cursor = conn.cursor()
                for query in queries:
                    try:
                        cursor.execute(query)
                    except mysql.connector.Error as err:
                        if err.errno not in (1050, 1060, 1061, 1091, 1826, 1831):
                            logging.warning("POS schema warning: %s", err)

                for tbl, col_def in (
                    ("Sales_Invoices", "VARCHAR(64) NOT NULL DEFAULT 'Cash'"),
                    ("POS_Sale_Payments", "VARCHAR(64) NOT NULL DEFAULT 'Cash'"),
                    ("POS_Sale_Returns", "VARCHAR(64) NULL"),
                ):
                    col_name = "Refund_Method" if tbl == "POS_Sale_Returns" else "Payment_Method"
                    try:
                        cursor.execute(f"SHOW COLUMNS FROM {tbl} LIKE %s", (col_name,))
                        col = cursor.fetchone()
                        ctype = str((col.get("Type") if isinstance(col, dict) else col[1]) or "").lower() if col else ""
                        if ctype and not ctype.startswith("varchar(64"):
                            cursor.execute(f"ALTER TABLE {tbl} MODIFY COLUMN {col_name} {col_def}")
                    except mysql.connector.Error as err:
                        logging.warning("POS schema warning: %s", err)

                indexes = [
                    "CREATE INDEX idx_pos_payment_invoice ON POS_Sale_Payments(Invoice_ID);",
                    "CREATE INDEX idx_pos_payment_method ON POS_Sale_Payments(Payment_Method);",
                    "CREATE INDEX idx_pos_draft_status ON POS_Sale_Drafts(Status, Created_At);",
                    "CREATE INDEX idx_pos_return_invoice ON POS_Sale_Returns(Original_Invoice_ID);",
                    "CREATE INDEX idx_pos_return_status ON POS_Sale_Returns(Status, Return_Date);",
                    "CREATE INDEX idx_pos_cash_movement_session ON POS_Cash_Movements(Cash_Session_ID, Created_At);",
                    "CREATE INDEX idx_pos_audit_entity ON POS_Audit_Log(Entity_Type, Entity_ID, Created_At);",
                    "CREATE INDEX idx_pos_promotion_active_dates ON POS_Promotions(Is_Active, Starts_At, Ends_At);",
                    "CREATE INDEX idx_pos_loyalty_transaction_invoice ON POS_Loyalty_Transactions(Invoice_ID);",
                ]
                for query in indexes:
                    try:
                        cursor.execute(query)
                    except mysql.connector.Error as err:
                        if err.errno not in (1061, 1022):
                            logging.warning("POS index warning: %s", err)

                # Heal any prior LEGACY_BACKFILL rows that used Total_Amount_TTC instead of actual paid amount
                cursor.execute(
                    """
                    UPDATE POS_Sale_Payments p
                    JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                    SET p.Amount = (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)),
                        p.Tendered_Amount = (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0))
                    WHERE p.Reference = 'LEGACY_BACKFILL'
                      AND p.Amount <> (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0))
                      AND (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)) > 0
                    """
                )
                cursor.execute(
                    """
                    DELETE p FROM POS_Sale_Payments p
                    JOIN Sales_Invoices i ON i.Invoice_ID = p.Invoice_ID
                    WHERE p.Reference = 'LEGACY_BACKFILL'
                      AND (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)) <= 0
                    """
                )

                # Backfill only invoices that have actual direct payments recorded on the header.
                cursor.execute(
                    """
                    INSERT INTO POS_Sale_Payments
                        (Invoice_ID, Payment_Line_No, Payment_Method, Amount,
                         Tendered_Amount, Change_Amount, Reference, Payment_UUID)
                    SELECT i.Invoice_ID, 1,
                           COALESCE(NULLIF(TRIM(i.Payment_Method), ''), 'Cash'),
                           (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)),
                           (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)),
                           0, 'LEGACY_BACKFILL',
                           CONCAT('legacy:', i.Invoice_ID)
                    FROM Sales_Invoices i
                    LEFT JOIN POS_Sale_Payments p ON p.Invoice_ID = i.Invoice_ID
                    WHERE p.Payment_ID IS NULL
                      AND i.Status IN ('Validated', 'Paid')
                      AND (COALESCE(i.Amount_Paid_Cash, 0) + COALESCE(i.Amount_Paid_Card, 0) + COALESCE(i.Amount_Paid_Wallet, 0)) > 0
                    """
                )
        except Exception as exc:
            logging.error("POS feature schema check failed: %s", exc, exc_info=True)

