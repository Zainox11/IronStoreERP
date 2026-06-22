"""
Database Manager for IronStoreERP.

This module owns:
  - schema creation & lightweight migrations
  - authentication (bcrypt, with transparent migration from legacy SHA-256)
  - all SQL parameterization
  - atomic sales / returns / refunds transactions
  - rotated, debounced backups

Public methods are the only API the UI should use. Raw cursors are exposed
through .connect() ONLY for legacy read-only callers; new code should use
the typed helpers.
"""
import os
import sys
import shutil
import sqlite3
import logging
import hashlib
import time
from datetime import datetime
from contextlib import contextmanager

import bcrypt

from config import Config


# ============================================================
# Custom exception so the UI can distinguish DB errors cleanly
# ============================================================
class DatabaseError(Exception):
    pass


class DatabaseManager:

    def __init__(self, db_name=None):
        self.db_name = db_name or Config.DB_PATH
        os.makedirs(os.path.dirname(self.db_name) or ".", exist_ok=True)
        self.create_tables()
        self.check_and_update_db()
        # NOTE: removed startup backup. We only back up on shutdown now [H6].

    # ==========================================================
    # CONNECTION & CORE HELPERS
    # ==========================================================
    @contextmanager
    def get_connection(self):
        """Context-managed connection with foreign keys enabled."""
        conn = sqlite3.connect(self.db_name)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute_query(self, query, params=(), fetch_one=False, fetch_all=False):
        """
        Run a single statement. Returns:
            - dict-like Row for fetch_one
            - list of dict-like Rows for fetch_all
            - True / False otherwise
        Raises DatabaseError on failure so the UI can surface it [M1].
        """
        with self.get_connection() as conn:
            try:
                cur = conn.execute(query, params)
                conn.commit()
                if fetch_one:
                    return cur.fetchone()
                if fetch_all:
                    return cur.fetchall()
                return True
            except sqlite3.Error as e:
                logging.error(f"SQL failed: {query[:80]}... err={e}")
                raise DatabaseError(str(e)) from e

    def connect(self):
        """Legacy raw-cursor accessor used by older UI pages."""
        return sqlite3.connect(self.db_name)

    # ==========================================================
    # AUTHENTICATION  [H2, H3]
    # ==========================================================
    def _hash_password(self, password: str) -> str:
        """Hash with bcrypt. Cost factor from Config."""
        return bcrypt.hashpw(
            password.encode("utf-8"),
            bcrypt.gensalt(rounds=Config.BCRYPT_ROUNDS)
        ).decode("utf-8")

    def _verify_password(self, password: str, stored: str) -> bool:
        """
        Verify password.
        - New hashes: bcrypt (start with $2)
        - Legacy hashes: 64-char hex SHA-256 (one-time migrated below)
        """
        if not stored:
            return False
        if stored.startswith("$2"):
            try:
                return bcrypt.checkpw(password.encode("utf-8"), stored.encode("utf-8"))
            except Exception:
                return False
        # Legacy SHA-256: 64 hex chars
        if len(stored) == 64 and all(c in "0123456789abcdef" for c in stored.lower()):
            legacy = hashlib.sha256(password.encode("utf-8")).hexdigest()
            return legacy == stored.lower()
        return False

    def has_admin(self) -> bool:
        """Used by the first-run setup screen [H2]."""
        row = self.execute_query(
            "SELECT 1 FROM users WHERE role='Admin' LIMIT 1", fetch_one=True
        )
        return row is not None

    def create_admin(self, username: str, password: str):
        """Create the initial admin (used during first-run setup)."""
        if not username or not password or len(password) < 4:
            return False, "Password must be at least 4 characters"
        try:
            self.execute_query(
                "INSERT INTO users (username, password, role) VALUES (?, ?, 'Admin')",
                (username, self._hash_password(password))
            )
            return True, "Admin created"
        except DatabaseError as e:
            return False, f"DB Error: {e}"

    def check_admin_password(self, password: str) -> bool:
        """Verify against stored hash. Auto-migrates legacy SHA-256 -> bcrypt on success."""
        row = self.execute_query(
            "SELECT id, password FROM users WHERE role='Admin' LIMIT 1", fetch_one=True
        )
        if not row:
            return False
        if not self._verify_password(password, row["password"]):
            return False
        # Transparent migration: if the stored hash is legacy, rehash with bcrypt
        if not row["password"].startswith("$2"):
            try:
                self.execute_query(
                    "UPDATE users SET password=? WHERE id=?",
                    (self._hash_password(password), row["id"])
                )
                logging.info("Migrated legacy admin password to bcrypt")
            except DatabaseError:
                pass
        return True

    def change_admin_password(self, new_password: str):
        if not new_password or len(new_password) < 4:
            return False, "Password must be at least 4 characters"
        try:
            self.execute_query(
                "UPDATE users SET password=? WHERE role='Admin'",
                (self._hash_password(new_password),)
            )
            return True, "Password updated"
        except DatabaseError as e:
            return False, f"DB Error: {e}"

    # ==========================================================
    # BACKUP  [H6]
    # ==========================================================
    def backup_database(self, retain=None, min_gap_seconds=None):
        """
        Debounced, rotated backup. Safe to call frequently;
        will skip if a recent backup already exists.
        """
        retain = retain or Config.BACKUP_RETAIN
        min_gap = min_gap_seconds if min_gap_seconds is not None else Config.BACKUP_MIN_GAP_SEC

        os.makedirs(Config.BACKUP_FOLDER, exist_ok=True)

        existing = sorted(
            f for f in os.listdir(Config.BACKUP_FOLDER)
            if f.startswith("store_backup_") and f.endswith(".db")
        )

        # Skip if newest backup is recent enough
        if existing:
            newest_path = os.path.join(Config.BACKUP_FOLDER, existing[-1])
            try:
                if time.time() - os.path.getmtime(newest_path) < min_gap:
                    return  # too recent, skip
            except OSError:
                pass

        # Create the new backup (daily backup format YYYY-MM-DD to overwrite on same-day runs)
        date_str = datetime.now().strftime("%Y-%m-%d")
        new_backup = os.path.join(Config.BACKUP_FOLDER, f"store_backup_{date_str}.db")
        try:
            if os.path.exists(self.db_name):
                shutil.copy(self.db_name, new_backup)
        except Exception as e:
            logging.error(f"Backup failed: {e}")
            return

        # Prune old backups, keep only `retain` newest
        existing = sorted(
            f for f in os.listdir(Config.BACKUP_FOLDER)
            if f.startswith("store_backup_") and f.endswith(".db")
        )
        for old in existing[:-retain]:
            try:
                os.remove(os.path.join(Config.BACKUP_FOLDER, old))
            except OSError:
                pass

    # ==========================================================
    # SCHEMA
    # ==========================================================
    def create_tables(self):
        queries = [
            """CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'Cashier'
            )""",
            """CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT,
                item_type TEXT NOT NULL,
                gauge TEXT,
                size TEXT,
                cost_price REAL DEFAULT 0,
                selling_price REAL DEFAULT 0,
                stock_qty REAL DEFAULT 0,
                stock_feet REAL DEFAULT 0,
                stock_weight REAL DEFAULT 0,
                weight_per_foot REAL DEFAULT 0,
                low_stock_alert INTEGER DEFAULT 10,
                supplier_name TEXT DEFAULT '',
                supplier_phone TEXT DEFAULT ''
            )""",
            """CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bill_id TEXT,
                date_time TEXT,
                customer_id INTEGER,
                customer_name TEXT DEFAULT 'Cash Customer',
                item_name TEXT,
                item_type TEXT,
                quantity_sold REAL,
                total_amount REAL,
                profit REAL,
                is_return INTEGER DEFAULT 0,
                bill_paid REAL DEFAULT 0
            )""",
            """CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT,
                phone_normalized TEXT,
                address TEXT,
                current_balance REAL DEFAULT 0
            )""",
            """CREATE TABLE IF NOT EXISTS customer_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER,
                date_time TEXT,
                description TEXT,
                debit REAL DEFAULT 0,
                credit REAL DEFAULT 0,
                balance REAL,
                FOREIGN KEY(customer_id) REFERENCES customers(id)
            )""",
            """CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                phone TEXT,
                balance REAL DEFAULT 0
            )""",
            """CREATE TABLE IF NOT EXISTS supplier_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                supplier_id INTEGER,
                date_time TEXT,
                description TEXT,
                debit REAL DEFAULT 0,
                credit REAL DEFAULT 0,
                balance REAL,
                FOREIGN KEY(supplier_id) REFERENCES suppliers(id)
            )""",
            """CREATE TABLE IF NOT EXISTS delivery_boys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT,
                status TEXT DEFAULT 'Active'
            )""",
            """CREATE TABLE IF NOT EXISTS shipping_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                delivery_boy_id INTEGER,
                bill_id TEXT,
                amount REAL,
                status TEXT DEFAULT 'Pending',
                date_time TEXT,
                FOREIGN KEY(delivery_boy_id) REFERENCES delivery_boys(id)
            )""",
            # Cash ledger: tracks physical cash movements so refunds are visible [H5]
            """CREATE TABLE IF NOT EXISTS cash_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_time TEXT,
                description TEXT,
                cash_in REAL DEFAULT 0,
                cash_out REAL DEFAULT 0,
                ref_bill_id TEXT,
                user_id INTEGER
            )""",
            # ========================================================
            # NEW IN v2.3
            # ========================================================
            # Audit log: every sensitive action is recorded here
            """CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_time TEXT NOT NULL,
                user_id INTEGER,
                username TEXT,
                action TEXT NOT NULL,
                entity_type TEXT,
                entity_id TEXT,
                old_value TEXT,
                new_value TEXT,
                notes TEXT
            )""",
            # Expense categories (Rent, Electricity, Salary, Fuel, etc.)
            """CREATE TABLE IF NOT EXISTS expense_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                is_active INTEGER DEFAULT 1
            )""",
            # Expense entries
            """CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date_time TEXT NOT NULL,
                category_id INTEGER,
                category_name TEXT,
                amount REAL NOT NULL,
                description TEXT,
                paid_by TEXT DEFAULT 'Cash',
                user_id INTEGER,
                FOREIGN KEY(category_id) REFERENCES expense_categories(id)
            )""",
            # Generic key/value settings (printer name, opening cash, etc.)
            """CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT
            )""",
            # Cash day-book sessions (open/close shift)
            """CREATE TABLE IF NOT EXISTS cash_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                opened_at TEXT NOT NULL,
                closed_at TEXT,
                opening_cash REAL DEFAULT 0,
                counted_cash REAL,
                expected_cash REAL,
                variance REAL,
                opened_by INTEGER,
                closed_by INTEGER,
                notes TEXT
            )""",
            # Pending bank/cheque payments
            """CREATE TABLE IF NOT EXISTS pending_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                bill_id TEXT NOT NULL,
                customer_id INTEGER,
                customer_name TEXT,
                payment_method TEXT,
                amount REAL,
                status TEXT DEFAULT 'Pending',
                date_time TEXT
            )"""
        ]

        for q in queries:
            self.execute_query(q)

        # Seed default expense categories
        try:
            existing = self.execute_query(
                "SELECT COUNT(*) AS n FROM expense_categories", fetch_one=True
            )
            if existing and (existing["n"] or 0) == 0:
                for cat in ["Rent", "Electricity", "Salary", "Fuel", "Packaging",
                            "Stationery", "Maintenance", "Tea/Refreshments",
                            "Internet/Phone", "Loading/Unloading", "Other"]:
                    self.execute_query(
                        "INSERT OR IGNORE INTO expense_categories (name) VALUES (?)",
                        (cat,)
                    )
        except Exception:
            pass

    def check_and_update_db(self):
        """Lightweight migrations for older installations."""
        # inventory columns
        cols = [c["name"] for c in self.execute_query(
            "PRAGMA table_info(inventory)", fetch_all=True) or []]
        for col, ddl in [
            ("supplier_name", "ALTER TABLE inventory ADD COLUMN supplier_name TEXT DEFAULT ''"),
            ("supplier_phone", "ALTER TABLE inventory ADD COLUMN supplier_phone TEXT DEFAULT ''"),
            # v2.3 additions
            ("barcode", "ALTER TABLE inventory ADD COLUMN barcode TEXT"),
            ("reorder_qty", "ALTER TABLE inventory ADD COLUMN reorder_qty REAL DEFAULT 0"),
            ("uom_sale", "ALTER TABLE inventory ADD COLUMN uom_sale TEXT DEFAULT 'pcs'"),
            ("uom_purchase", "ALTER TABLE inventory ADD COLUMN uom_purchase TEXT DEFAULT 'pcs'"),
            ("uom_conversion", "ALTER TABLE inventory ADD COLUMN uom_conversion REAL DEFAULT 1"),
        ]:
            if col not in cols:
                self.execute_query(ddl)

        # Index on barcode for fast lookup (only if column exists now)
        try:
            self.execute_query(
                "CREATE INDEX IF NOT EXISTS idx_inventory_barcode ON inventory(barcode)"
            )
        except Exception:
            pass

        # sales columns
        sales_cols = [c["name"] for c in self.execute_query(
            "PRAGMA table_info(sales)", fetch_all=True) or []]
        for col, ddl in [
            ("customer_id", "ALTER TABLE sales ADD COLUMN customer_id INTEGER"),
            # v2.3 additions
            ("discount", "ALTER TABLE sales ADD COLUMN discount REAL DEFAULT 0"),
            ("cashier_id", "ALTER TABLE sales ADD COLUMN cashier_id INTEGER"),
            ("cashier_name", "ALTER TABLE sales ADD COLUMN cashier_name TEXT"),
            ("return_reason", "ALTER TABLE sales ADD COLUMN return_reason TEXT"),
        ]:
            if col not in sales_cols:
                self.execute_query(ddl)

        # suppliers.balance
        sup_cols = [c["name"] for c in self.execute_query(
            "PRAGMA table_info(suppliers)", fetch_all=True) or []]
        if "balance" not in sup_cols:
            self.execute_query("ALTER TABLE suppliers ADD COLUMN balance REAL DEFAULT 0")

        # customers.phone_normalized [M3]
        cust_cols = [c["name"] for c in self.execute_query(
            "PRAGMA table_info(customers)", fetch_all=True) or []]
        if "phone_normalized" not in cust_cols:
            self.execute_query("ALTER TABLE customers ADD COLUMN phone_normalized TEXT")
            # Backfill once
            try:
                rows = self.execute_query(
                    "SELECT id, phone FROM customers", fetch_all=True) or []
                for r in rows:
                    self.execute_query(
                        "UPDATE customers SET phone_normalized=? WHERE id=?",
                        (self._normalize_phone(r["phone"]), r["id"])
                    )
            except Exception:
                pass

        # cash_ledger.user_id (v2.3)
        cl_cols = [c["name"] for c in self.execute_query(
            "PRAGMA table_info(cash_ledger)", fetch_all=True) or []]
        if "user_id" not in cl_cols:
            self.execute_query("ALTER TABLE cash_ledger ADD COLUMN user_id INTEGER")

        # users.is_active (v2.3 — for cashier soft-deletes)
        u_cols = [c["name"] for c in self.execute_query(
            "PRAGMA table_info(users)", fetch_all=True) or []]
        if "is_active" not in u_cols:
            self.execute_query(
                "ALTER TABLE users ADD COLUMN is_active INTEGER DEFAULT 1"
            )

    @staticmethod
    def _normalize_phone(phone):
        """Strip whitespace, dashes, leading +92/0 for stable customer matching [M3]."""
        if not phone:
            return ""
        s = "".join(c for c in str(phone) if c.isdigit())
        if s.startswith("92"):
            s = s[2:]
        if s.startswith("0"):
            s = s[1:]
        return s

    # ==========================================================
    # SALES — atomic, ledger-correct  [M2, M7, H5]
    # ==========================================================
    def process_sale_transaction(self, bill_id, cart_items, total_bill,
                                 customer_id, customer_name, paid_amount,
                                 date_time=None, shipping_fee=0,
                                 rider_id=None, return_action=None,
                                 cashier=None, return_reason=None,
                                 payment_method="Cash"):
        save_date = date_time or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cashier_id = (cashier or {}).get("id")
        cashier_name = (cashier or {}).get("username")

        # Determine inserted paid amount (goods only, bank transfer starts at 0)
        if payment_method == "Cash":
            inserted_paid_amount = max(0.0, paid_amount - shipping_fee)
        else:
            inserted_paid_amount = 0.0

        with self.get_connection() as conn:
            try:
                # ---- 1. Update inventory atomically ----
                for item in cart_items:
                    if not item.get("id"):
                        continue
                    col = "stock_weight" if item.get("type") == "Iron" else "stock_qty"
                    qty = float(item["qty"])
                    is_return = bool(item.get("is_return"))

                    # Single atomic UPDATE: rowcount=0 if stock would go negative [M2]
                    # For a return, qty is already negative, so subtraction adds stock back.
                    if is_return:
                        cur = conn.execute(
                            f"UPDATE inventory SET {col} = {col} - ? WHERE id=?",
                            (qty, item["id"])
                        )
                    else:
                        cur = conn.execute(
                            f"UPDATE inventory SET {col} = {col} - ? "
                            f"WHERE id=? AND {col} >= ?",
                            (qty, item["id"], qty)
                        )
                    if cur.rowcount == 0:
                        # Either item missing or insufficient stock
                        row = conn.execute(
                            "SELECT name FROM inventory WHERE id=?", (item["id"],)
                        ).fetchone()
                        name = row["name"] if row else f"id {item['id']}"
                        raise ValueError(f"Stock low for: {name}")

                    # ---- 2. Insert sales row ----
                    profit = item.get("profit", 0) or 0
                    if is_return and profit > 0:
                        profit = -profit

                    discount = float(item.get("discount", 0) or 0)

                    conn.execute(
                        """INSERT INTO sales
                           (bill_id, customer_id, customer_name, item_name, item_type,
                            quantity_sold, total_amount, profit, date_time, is_return,
                            bill_paid, discount, cashier_id, cashier_name, return_reason)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (bill_id, customer_id, customer_name, item["name"],
                         item.get("type", ""), qty, item["total"], profit,
                         save_date, 1 if is_return else 0, inserted_paid_amount,
                         discount, cashier_id, cashier_name,
                         return_reason if is_return else None)
                    )

                # ---- 3. Shipping fee row + ledger ----
                if shipping_fee and shipping_fee > 0:
                    conn.execute(
                        """INSERT INTO sales
                           (bill_id, customer_id, customer_name, item_name, item_type,
                            quantity_sold, total_amount, profit, date_time, is_return, bill_paid)
                            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                        (bill_id, customer_id, customer_name, "Shipping Fee", "",
                         1, shipping_fee, shipping_fee, save_date, 0, 0)
                    )
                    if rider_id:
                        conn.execute(
                            "INSERT INTO shipping_ledger "
                            "(delivery_boy_id, bill_id, amount, status, date_time) "
                            "VALUES (?,?,?,?,?)",
                            (rider_id, bill_id, shipping_fee, "Pending", save_date)
                        )

                # ---- 4. Customer ledger & cash ledger ----
                # We compute balances in Python and write explicit values
                # rather than relying on read-after-write subqueries [M7].
                if total_bill < 0:
                    # ---- RETURN ----
                    refund = abs(total_bill)
                    if return_action == "CASH_REFUND":
                        # Cash physically leaves the till [H5]
                        conn.execute(
                            "INSERT INTO cash_ledger "
                            "(date_time, description, cash_in, cash_out, ref_bill_id, user_id) "
                            "VALUES (?,?,?,?,?,?)",
                            (save_date, f"Cash refund for return {bill_id}",
                             0, refund, bill_id, cashier_id)
                        )
                        # Informational ledger row so the customer can see it
                        if customer_id:
                            cur_bal = self._get_customer_balance(conn, customer_id)
                            conn.execute(
                                "INSERT INTO customer_ledger "
                                "(customer_id, date_time, description, debit, credit, balance) "
                                "VALUES (?,?,?,0,0,?)",
                                (customer_id, save_date,
                                 f"Cash refund Rs {int(refund)} : {bill_id}", cur_bal)
                            )
                    else:
                        # LEDGER_CREDIT: credit it to the customer's account
                        if customer_id:
                            cur_bal = self._get_customer_balance(conn, customer_id)
                            new_bal = cur_bal - refund
                            conn.execute(
                                "UPDATE customers SET current_balance=? WHERE id=?",
                                (new_bal, customer_id)
                            )
                            conn.execute(
                                "INSERT INTO customer_ledger "
                                "(customer_id, date_time, description, debit, credit, balance) "
                                "VALUES (?,?,?,0,?,?)",
                                (customer_id, save_date,
                                 f"Return credit {bill_id}", refund, new_bal)
                            )

                elif not rider_id:
                    # ---- NORMAL SALE (not COD) ----
                    if payment_method == "Cash":
                        pending = total_bill - inserted_paid_amount
                        # Record paid cash
                        if inserted_paid_amount > 0:
                            conn.execute(
                                "INSERT INTO cash_ledger "
                                "(date_time, description, cash_in, cash_out, ref_bill_id, user_id) "
                                "VALUES (?,?,?,?,?,?)",
                                (save_date, f"Cash received for {bill_id}",
                                 inserted_paid_amount, 0, bill_id, cashier_id)
                            )
                        # Record shipping cash if received at counter
                        if shipping_fee > 0:
                            conn.execute(
                                "INSERT INTO cash_ledger "
                                "(date_time, description, cash_in, cash_out, ref_bill_id, user_id) "
                                "VALUES (?,?,?,?,?,?)",
                                (save_date, f"Shipping fee cash received for {bill_id}",
                                 shipping_fee, 0, bill_id, cashier_id)
                            )
                        # Customer ledger if there's an outstanding amount
                        if customer_id and abs(pending) > 0.1:
                            cur_bal = self._get_customer_balance(conn, customer_id)
                            new_bal = cur_bal + pending
                            conn.execute(
                                "UPDATE customers SET current_balance=? WHERE id=?",
                                (new_bal, customer_id)
                            )
                            conn.execute(
                                "INSERT INTO customer_ledger "
                                "(customer_id, date_time, description, debit, credit, balance) "
                                "VALUES (?,?,?,?,0,?)",
                                (customer_id, save_date,
                                 f"Sale bill {bill_id}", pending, new_bal)
                            )
                    else:  # Bank Transfer
                        pending = total_bill - paid_amount
                        # Record pending bank transfer payment
                        if paid_amount > 0:
                            conn.execute(
                                "INSERT INTO pending_payments (bill_id, customer_id, customer_name, payment_method, amount, status, date_time) "
                                "VALUES (?,?,?,?,?,?,?)",
                                (bill_id, customer_id, customer_name, payment_method, paid_amount, "Pending", save_date)
                            )
                        # Customer ledger if there's an outstanding amount (the credit portion)
                        if customer_id and abs(pending) > 0.1:
                            cur_bal = self._get_customer_balance(conn, customer_id)
                            new_bal = cur_bal + pending
                            conn.execute(
                                "UPDATE customers SET current_balance=? WHERE id=?",
                                (new_bal, customer_id)
                            )
                            conn.execute(
                                "INSERT INTO customer_ledger "
                                "(customer_id, date_time, description, debit, credit, balance) "
                                "VALUES (?,?,?,?,0,?)",
                                (customer_id, save_date,
                                 f"Sale bill {bill_id} (credit part)", pending, new_bal)
                            )

                conn.commit()
                return True, "Transaction Successful"

            except ValueError as ve:
                conn.rollback()
                return False, str(ve)
            except Exception as e:
                conn.rollback()
                logging.exception("process_sale_transaction failed")
                return False, f"System Error: {e}"

    @staticmethod
    def _get_customer_balance(conn, customer_id):
        row = conn.execute(
            "SELECT current_balance FROM customers WHERE id=?", (customer_id,)
        ).fetchone()
        return (row["current_balance"] if row else 0) or 0

    # ==========================================================
    # RETURN POPUP HELPER  [C2]
    # ==========================================================
    def fetch_bill_items(self, bill_id):
        """
        Returns rows in the exact order the return popup expects:
        (item_name, quantity_sold, unit_rate, total_amount, item_type, profit)
        Skips returns and shipping rows.
        """
        rows = self.execute_query(
            """SELECT item_name,
                      quantity_sold,
                      CASE WHEN quantity_sold > 0
                           THEN total_amount * 1.0 / quantity_sold
                           ELSE 0 END AS rate,
                      total_amount,
                      COALESCE(item_type, '') AS item_type,
                      COALESCE(profit, 0)     AS profit
               FROM sales
               WHERE bill_id = ? AND is_return = 0
                 AND item_name != 'Shipping Fee'""",
            (bill_id,), fetch_all=True
        )
        # Return raw tuples (name, qty, rate, total, type, profit) for ordered access
        return [(r["item_name"], r["quantity_sold"], r["rate"],
                 r["total_amount"], r["item_type"], r["profit"])
                for r in (rows or [])]

    def fetch_bills_list(self, search="", status="all", date_from=None,
                         date_to=None, limit=500):
        """
        Bills listing for the new Bills page.

        status: 'all' | 'paid' | 'pending' | 'returns'
        Returns one row per bill_id with computed totals + status.
        """
        conditions = []
        params = []

        if search:
            conditions.append("(bill_id LIKE ? OR customer_name LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])

        if date_from:
            conditions.append("date_time >= ?")
            params.append(f"{date_from} 00:00:00")
        if date_to:
            conditions.append("date_time <= ?")
            params.append(f"{date_to} 23:59:59")

        # status filter applied AFTER aggregation
        having_clauses = []
        if status == "paid":
            having_clauses.append("MAX(is_return) = 0 AND SUM(total_amount) <= MAX(bill_paid)")
        elif status == "pending":
            having_clauses.append("MAX(is_return) = 0 AND SUM(total_amount) > MAX(bill_paid) AND SUM(total_amount) > 0")
        elif status == "returns":
            having_clauses.append("MAX(is_return) = 1")
        # "all" → no HAVING filter

        where = "WHERE " + " AND ".join(conditions) if conditions else ""
        having = "HAVING " + " AND ".join(having_clauses) if having_clauses else ""

        sql = f"""
            SELECT bill_id,
                   MIN(date_time)        AS date_time,
                   MAX(customer_name)    AS customer_name,
                   MAX(customer_id)      AS customer_id,
                   SUM(total_amount)     AS total,
                   MAX(bill_paid)        AS paid,
                   MAX(is_return)        AS is_return,
                   COUNT(*)              AS item_count
            FROM sales
            {where}
            GROUP BY bill_id
            {having}
            ORDER BY MIN(date_time) DESC
            LIMIT ?
        """
        params.append(limit)

        return self.execute_query(sql, tuple(params), fetch_all=True) or []

    # ==========================================================
    # INVENTORY / SUPPLIERS
    # ==========================================================
    def check_and_add_supplier(self, name, phone):
        if not name:
            return
        row = self.execute_query(
            "SELECT id FROM suppliers WHERE LOWER(name)=LOWER(?)",
            (name,), fetch_one=True
        )
        if row:
            if phone:
                self.execute_query(
                    "UPDATE suppliers SET phone=? WHERE id=?",
                    (phone, row["id"])
                )
        else:
            self.execute_query(
                "INSERT INTO suppliers (name, phone, balance) VALUES (?,?,0)",
                (name, phone)
            )

    def fetch_supplier_details(self):
        return self.execute_query(
            "SELECT id, name, phone, balance FROM suppliers ORDER BY id DESC",
            fetch_all=True
        ) or []

    def fetch_suppliers_list(self):
        rows = self.execute_query(
            "SELECT name FROM suppliers ORDER BY name ASC", fetch_all=True
        )
        return [r["name"] for r in rows] if rows else []

    def fetch_items_by_supplier(self, supplier_name):
        return self.execute_query(
            "SELECT * FROM inventory WHERE supplier_name=?",
            (supplier_name,), fetch_all=True
        ) or []

    def fetch_all_items(self):
        return self.execute_query(
            "SELECT * FROM inventory ORDER BY id ASC", fetch_all=True
        ) or []

    def add_item(self, name, cat, itype, gauge, size, cp, sp, qty, feet,
                 weight, w_per_ft, alert, s_name, s_phone):
        self.check_and_add_supplier(s_name, s_phone)
        return self.execute_query(
            """INSERT INTO inventory
               (name, category, item_type, gauge, size, cost_price, selling_price,
                stock_qty, stock_feet, stock_weight, weight_per_foot,
                low_stock_alert, supplier_name, supplier_phone)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (name, cat, itype, gauge, size, cp, sp, qty, feet, weight,
             w_per_ft, alert, s_name, s_phone)
        )

    def update_item_details(self, item_id, name, cat, itype, gauge, size,
                            cp, sp, alert, s_name, s_phone):
        self.check_and_add_supplier(s_name, s_phone)
        return self.execute_query(
            """UPDATE inventory SET name=?, category=?, item_type=?, gauge=?, size=?,
               cost_price=?, selling_price=?, low_stock_alert=?,
               supplier_name=?, supplier_phone=? WHERE id=?""",
            (name, cat, itype, gauge, size, cp, sp, alert, s_name, s_phone, item_id)
        )

    def delete_item(self, item_id):
        return self.execute_query("DELETE FROM inventory WHERE id=?", (item_id,))

    # Used by formulas_page (Hardware Smart Update) [C3]
    def search_hardware_items(self, name_query):
        """Returns a list of hardware items whose name matches."""
        return self.execute_query(
            "SELECT id, name, cost_price, selling_price FROM inventory "
            "WHERE item_type='Hardware' AND name LIKE ? ORDER BY name",
            (f"%{name_query}%",), fetch_all=True
        ) or []

    def update_item_smart_cp(self, item_id, new_cp):
        """
        Update CP for a specific item, preserving its existing profit margin
        to compute the new SP automatically.
        """
        row = self.execute_query(
            "SELECT cost_price, selling_price FROM inventory WHERE id=?",
            (item_id,), fetch_one=True
        )
        if not row:
            return False, "Item not found"
        old_cp = row["cost_price"] or 0
        old_sp = row["selling_price"] or 0
        if old_cp <= 0:
            new_sp = round(new_cp * 1.20, 2)
        else:
            margin = (old_sp - old_cp) / old_cp
            new_sp = round(new_cp * (1 + margin), 2)
        try:
            self.execute_query(
                "UPDATE inventory SET cost_price=?, selling_price=? WHERE id=?",
                (round(new_cp, 2), new_sp, item_id)
            )
            return True, new_sp
        except DatabaseError as e:
            return False, str(e)

    # ==========================================================
    # SUPPLIER LEDGER
    # ==========================================================
    def adjust_supplier_balance(self, sup_id, amount, trans_type, description):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT balance FROM suppliers WHERE id=?", (sup_id,)
            ).fetchone()
            if not row:
                return False, "Supplier not found"
            current = row["balance"] or 0
            if trans_type == "bill":
                new_bal = current + amount
                debit, credit = 0, amount
            else:
                new_bal = current - amount
                debit, credit = amount, 0
                # Cash going out to a supplier
                conn.execute(
                    "INSERT INTO cash_ledger "
                    "(date_time, description, cash_in, cash_out, ref_bill_id) "
                    "VALUES (?,?,?,?,?)",
                    (now, f"Supplier payment: {description}", 0, amount, "")
                )
            conn.execute("UPDATE suppliers SET balance=? WHERE id=?", (new_bal, sup_id))
            conn.execute(
                "INSERT INTO supplier_ledger "
                "(supplier_id, date_time, description, debit, credit, balance) "
                "VALUES (?,?,?,?,?,?)",
                (sup_id, now, description, debit, credit, new_bal)
            )
            conn.commit()
            return True, f"New Balance: {int(new_bal)}"

    def fetch_supplier_ledger(self, sup_id):
        return self.execute_query(
            "SELECT * FROM supplier_ledger WHERE supplier_id=? ORDER BY id DESC",
            (sup_id,), fetch_all=True
        ) or []

    def clear_supplier_balance(self, sup_id):
        self.execute_query("UPDATE suppliers SET balance=0 WHERE id=?", (sup_id,))
        self.execute_query(
            "DELETE FROM supplier_ledger WHERE supplier_id=?", (sup_id,)
        )
        return True, "Balance & History Cleared"

    # ==========================================================
    # CUSTOMERS  [M3]
    # ==========================================================
    def fetch_customers(self):
        return self.execute_query(
            "SELECT id, name, phone, address, current_balance FROM customers "
            "ORDER BY name ASC", fetch_all=True
        ) or []

    def get_or_create_customer(self, name, phone, address=""):
        """
        Look up by (name, normalized_phone). Falls back to name alone
        only when the requested phone is empty.
        """
        if not name:
            return None, 0.0
        norm = self._normalize_phone(phone)

        if norm:
            row = self.execute_query(
                "SELECT id, current_balance FROM customers "
                "WHERE LOWER(name)=LOWER(?) AND phone_normalized=?",
                (name, norm), fetch_one=True
            )
        else:
            row = self.execute_query(
                "SELECT id, current_balance FROM customers "
                "WHERE LOWER(name)=LOWER(?) ORDER BY id LIMIT 1",
                (name,), fetch_one=True
            )

        if row:
            return row["id"], row["current_balance"] or 0.0

        # Create new
        self.execute_query(
            "INSERT INTO customers (name, phone, phone_normalized, address, current_balance) "
            "VALUES (?,?,?,?,0)",
            (name, phone, norm, address)
        )
        row = self.execute_query(
            "SELECT id FROM customers WHERE LOWER(name)=LOWER(?) "
            "ORDER BY id DESC LIMIT 1", (name,), fetch_one=True
        )
        return (row["id"] if row else None), 0.0

    def process_customer_payment(self, customer_id, amount, description="Cash Payment"):
        """
        Record a payment received from a customer.

        FIFO ALLOCATION: applies the amount to the customer's outstanding
        bills in chronological order (oldest first) — this is the
        international accounting standard. Each bill's `bill_paid` is
        incremented until the payment is exhausted.

        After bill allocation:
          - any remainder is treated as advance (negative balance)
          - customer.current_balance is updated explicitly
          - one consolidated customer_ledger credit row is written
          - one cash_ledger cash_in row is written
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if amount <= 0:
            return False, "Amount must be greater than 0"

        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT current_balance FROM customers WHERE id=?", (customer_id,)
            ).fetchone()
            if not row:
                return False, "Customer not found"

            current = (row["current_balance"] or 0)

            # Find pending bills for this customer, oldest first
            pending_bills = conn.execute("""
                SELECT bill_id,
                       MIN(date_time)    AS dt,
                       SUM(total_amount) AS total,
                       MAX(bill_paid)    AS paid
                FROM sales
                WHERE customer_id = ? AND is_return = 0
                GROUP BY bill_id
                HAVING SUM(total_amount) > MAX(bill_paid)
                   AND SUM(total_amount) > 0
                ORDER BY MIN(date_time) ASC
            """, (customer_id,)).fetchall()

            remaining = float(amount)
            allocated_to = []  # list of (bill_id, amount_applied)

            for b in pending_bills:
                if remaining <= 0.001:
                    break
                bill_pending = float(b["total"] or 0) - float(b["paid"] or 0)
                if bill_pending <= 0:
                    continue
                apply = min(remaining, bill_pending)
                conn.execute(
                    "UPDATE sales SET bill_paid = bill_paid + ? WHERE bill_id=?",
                    (apply, b["bill_id"])
                )
                allocated_to.append((b["bill_id"], apply))
                remaining -= apply

            # Whatever is left (overpayment / no pending bills) just becomes
            # a customer credit — they have an advance with us now.
            new_bal = current - amount

            conn.execute(
                "UPDATE customers SET current_balance=? WHERE id=?",
                (new_bal, customer_id)
            )

            # Description: include bill allocations for traceability
            if allocated_to:
                breakdown = ", ".join(
                    f"{bid}:{int(amt)}" for bid, amt in allocated_to
                )
                full_desc = f"{description} (allocated: {breakdown})"
                if remaining > 0.001:
                    full_desc += f" + advance:{int(remaining)}"
            elif remaining > 0.001:
                full_desc = f"{description} (advance payment)"
            else:
                full_desc = description

            conn.execute(
                "INSERT INTO customer_ledger "
                "(customer_id, date_time, description, debit, credit, balance) "
                "VALUES (?,?,?,0,?,?)",
                (customer_id, now, full_desc, amount, new_bal)
            )
            conn.execute(
                "INSERT INTO cash_ledger "
                "(date_time, description, cash_in, cash_out, ref_bill_id) "
                "VALUES (?,?,?,?,?)",
                (now, f"Payment from customer #{customer_id}", amount, 0, "")
            )
            conn.commit()

            msg = f"Payment received"
            if allocated_to:
                msg += f" — cleared {len(allocated_to)} bill(s)"
            return True, msg

    # ==========================================================
    # RIDERS & PENDING
    # ==========================================================
    def fetch_all_riders(self):
        return self.execute_query(
            "SELECT id, name FROM delivery_boys ORDER BY name", fetch_all=True
        ) or []

    def pay_delivery_boy(self, rider_id):
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT SUM(amount) AS tot FROM shipping_ledger "
                "WHERE delivery_boy_id=? AND status='Pending'", (rider_id,)
            ).fetchone()
            total = (row["tot"] if row else 0) or 0
            if total > 0:
                conn.execute(
                    "UPDATE shipping_ledger SET status='Paid' "
                    "WHERE delivery_boy_id=? AND status='Pending'", (rider_id,)
                )
                conn.execute(
                    "INSERT INTO cash_ledger "
                    "(date_time, description, cash_in, cash_out, ref_bill_id) "
                    "VALUES (?,?,?,?,?)",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     f"Rider payout #{rider_id}", 0, total, "")
                )
                conn.commit()
                return True, total
            return False, "No pending amount"

    def add_payment_to_bill(self, bill_id, amount):
        """Used in Pending Bills Page."""
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT customer_id FROM sales WHERE bill_id=? LIMIT 1", (bill_id,)
            ).fetchone()
            if not row:
                return False, "Bill Not Found"
            cust_id = row["customer_id"]
            conn.execute(
                "UPDATE sales SET bill_paid = bill_paid + ? WHERE bill_id=?",
                (amount, bill_id)
            )
            if cust_id:
                bal_row = conn.execute(
                    "SELECT current_balance FROM customers WHERE id=?", (cust_id,)
                ).fetchone()
                cur_bal = (bal_row["current_balance"] if bal_row else 0) or 0
                new_bal = cur_bal - amount
                conn.execute(
                    "UPDATE customers SET current_balance=? WHERE id=?",
                    (new_bal, cust_id)
                )
                conn.execute(
                    "INSERT INTO customer_ledger "
                    "(customer_id, date_time, description, debit, credit, balance) "
                    "VALUES (?,?,?,0,?,?)",
                    (cust_id, now, f"Paid for Bill: {bill_id}", amount, new_bal)
                )
            conn.execute(
                "INSERT INTO cash_ledger "
                "(date_time, description, cash_in, cash_out, ref_bill_id) "
                "VALUES (?,?,?,?,?)",
                (now, f"Bill payment {bill_id}", amount, 0, bill_id)
            )
            conn.commit()
            return True, "Payment Added"

    # ==========================================================
    # v2.3 — USER MANAGEMENT (admin + cashier)
    # ==========================================================
    def create_user(self, username: str, password: str, role: str = "Cashier"):
        """Admin-only: create a new user (cashier or admin)."""
        if not username or not password:
            return False, "Username and password are required"
        if len(password) < 4:
            return False, "Password must be at least 4 characters"
        if role not in ("Admin", "Cashier"):
            return False, "Role must be Admin or Cashier"
        # Uniqueness check
        existing = self.execute_query(
            "SELECT id FROM users WHERE LOWER(username)=LOWER(?)",
            (username,), fetch_one=True,
        )
        if existing:
            return False, f"User '{username}' already exists"
        try:
            self.execute_query(
                "INSERT INTO users (username, password, role, is_active) "
                "VALUES (?,?,?,1)",
                (username, self._hash_password(password), role),
            )
            return True, "User created"
        except DatabaseError as e:
            return False, str(e)

    def authenticate(self, username: str, password: str):
        """
        Return the user dict if credentials match an *active* user, else None.
        Used by the new multi-user login screen.
        """
        if not username or not password:
            return None
        row = self.execute_query(
            "SELECT id, username, password, role, is_active "
            "FROM users WHERE LOWER(username)=LOWER(?)",
            (username,), fetch_one=True,
        )
        if not row or not row["is_active"]:
            return None
        if not self._verify_password(password, row["password"]):
            return None
        # Transparent migration for legacy SHA-256
        if not row["password"].startswith("$2"):
            try:
                self.execute_query(
                    "UPDATE users SET password=? WHERE id=?",
                    (self._hash_password(password), row["id"])
                )
            except DatabaseError:
                pass
        return {"id": row["id"], "username": row["username"], "role": row["role"]}

    def list_users(self, include_inactive=False):
        """List all users (admin-only)."""
        if include_inactive:
            return self.execute_query(
                "SELECT id, username, role, is_active FROM users "
                "ORDER BY role, username",
                fetch_all=True,
            ) or []
        return self.execute_query(
            "SELECT id, username, role, is_active FROM users "
            "WHERE is_active=1 ORDER BY role, username",
            fetch_all=True,
        ) or []

    def set_user_active(self, user_id: int, active: bool):
        """Soft-disable / re-enable a user. Cannot disable the last active admin."""
        if not active:
            # Make sure at least one active admin remains
            row = self.execute_query(
                "SELECT COUNT(*) AS n FROM users "
                "WHERE role='Admin' AND is_active=1 AND id != ?",
                (user_id,), fetch_one=True,
            )
            if not row or (row["n"] or 0) < 1:
                return False, "Cannot disable the only active admin"
        try:
            self.execute_query(
                "UPDATE users SET is_active=? WHERE id=?",
                (1 if active else 0, user_id),
            )
            return True, "Updated"
        except DatabaseError as e:
            return False, str(e)

    def reset_user_password(self, user_id: int, new_password: str):
        """Admin sets a new password for a user."""
        if not new_password or len(new_password) < 4:
            return False, "Password must be at least 4 characters"
        try:
            self.execute_query(
                "UPDATE users SET password=? WHERE id=?",
                (self._hash_password(new_password), user_id),
            )
            return True, "Password reset"
        except DatabaseError as e:
            return False, str(e)

    # ==========================================================
    # v2.3 — AUDIT LOG
    # ==========================================================
    def log_audit(self, user, action: str, entity_type: str = None,
                  entity_id=None, old_value=None, new_value=None, notes=None):
        """
        Append a row to audit_log. `user` is the dict from authenticate()
        (or None for system actions).
        """
        from datetime import datetime as _dt
        try:
            self.execute_query(
                "INSERT INTO audit_log "
                "(date_time, user_id, username, action, entity_type, entity_id, "
                " old_value, new_value, notes) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    _dt.now().strftime("%Y-%m-%d %H:%M:%S"),
                    (user or {}).get("id"),
                    (user or {}).get("username"),
                    action,
                    entity_type,
                    str(entity_id) if entity_id is not None else None,
                    str(old_value) if old_value is not None else None,
                    str(new_value) if new_value is not None else None,
                    notes,
                ),
            )
        except Exception as e:
            logging.error(f"audit_log insert failed: {e}")

    def fetch_audit_log(self, date_from=None, date_to=None,
                        user_filter=None, action_filter=None, limit=1000):
        """Return audit rows filtered by date/user/action."""
        conds = []
        params = []
        if date_from:
            conds.append("date_time >= ?")
            params.append(f"{date_from} 00:00:00")
        if date_to:
            conds.append("date_time <= ?")
            params.append(f"{date_to} 23:59:59")
        if user_filter:
            conds.append("username = ?")
            params.append(user_filter)
        if action_filter:
            conds.append("action LIKE ?")
            params.append(f"%{action_filter}%")
        where = "WHERE " + " AND ".join(conds) if conds else ""
        params.append(limit)
        return self.execute_query(
            f"SELECT * FROM audit_log {where} ORDER BY id DESC LIMIT ?",
            tuple(params), fetch_all=True,
        ) or []

    # ==========================================================
    # v2.3 — EXPENSES
    # ==========================================================
    def fetch_expense_categories(self, include_inactive=False):
        sql = "SELECT id, name, is_active FROM expense_categories"
        if not include_inactive:
            sql += " WHERE is_active=1"
        sql += " ORDER BY name"
        return self.execute_query(sql, fetch_all=True) or []

    def add_expense_category(self, name: str):
        if not name:
            return False, "Name required"
        try:
            self.execute_query(
                "INSERT OR IGNORE INTO expense_categories (name) VALUES (?)",
                (name,),
            )
            return True, "Category added"
        except DatabaseError as e:
            return False, str(e)

    def add_expense(self, category_id, amount, description="",
                    paid_by="Cash", date_time=None, user=None):
        from datetime import datetime as _dt
        if amount is None or amount <= 0:
            return False, "Amount must be > 0"
        now = date_time or _dt.now().strftime("%Y-%m-%d %H:%M:%S")
        cat_row = self.execute_query(
            "SELECT name FROM expense_categories WHERE id=?",
            (category_id,), fetch_one=True,
        )
        if not cat_row:
            return False, "Invalid category"
        try:
            with self.get_connection() as conn:
                conn.execute(
                    "INSERT INTO expenses "
                    "(date_time, category_id, category_name, amount, "
                    " description, paid_by, user_id) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (now, category_id, cat_row["name"], amount,
                     description, paid_by, (user or {}).get("id")),
                )
                if paid_by == "Cash":
                    conn.execute(
                        "INSERT INTO cash_ledger "
                        "(date_time, description, cash_in, cash_out, "
                        " ref_bill_id, user_id) "
                        "VALUES (?,?,?,?,?,?)",
                        (now, f"Expense: {cat_row['name']} — {description}",
                         0, amount, "", (user or {}).get("id"))
                    )
                conn.commit()
            self.log_audit(user, "EXPENSE_ADDED", "expense",
                            entity_id=None,
                            new_value=f"{cat_row['name']} Rs {int(amount)}",
                            notes=description)
            return True, "Expense recorded"
        except Exception as e:
            return False, str(e)

    def fetch_expenses(self, date_from=None, date_to=None, category_id=None):
        conds = []
        params = []
        if date_from:
            conds.append("date_time >= ?")
            params.append(f"{date_from} 00:00:00")
        if date_to:
            conds.append("date_time <= ?")
            params.append(f"{date_to} 23:59:59")
        if category_id:
            conds.append("category_id = ?")
            params.append(category_id)
        where = "WHERE " + " AND ".join(conds) if conds else ""
        return self.execute_query(
            f"SELECT * FROM expenses {where} ORDER BY date_time DESC",
            tuple(params), fetch_all=True,
        ) or []

    def delete_expense(self, expense_id, user=None):
        row = self.execute_query(
            "SELECT * FROM expenses WHERE id=?", (expense_id,), fetch_one=True
        )
        if not row:
            return False, "Expense not found"
        try:
            self.execute_query("DELETE FROM expenses WHERE id=?", (expense_id,))
            self.log_audit(user, "EXPENSE_DELETED", "expense",
                            entity_id=expense_id,
                            old_value=f"{row['category_name']} Rs {int(row['amount'])}")
            return True, "Deleted"
        except DatabaseError as e:
            return False, str(e)

    # ==========================================================
    # v2.3 — PROFIT & LOSS
    # ==========================================================
    def get_profit_loss(self, date_from, date_to):
        """
        Returns a dict with:
            sales_revenue, returns, net_sales,
            cost_of_goods, gross_profit,
            expenses_by_category (list), expenses_total,
            net_profit
        """
        with self.get_connection() as conn:
            # Revenue from sales (excl returns + shipping)
            row = conn.execute("""
                SELECT
                  COALESCE(SUM(CASE WHEN is_return=0 AND item_name != 'Shipping Fee'
                                THEN total_amount END), 0) AS revenue,
                  COALESCE(SUM(CASE WHEN is_return=0 AND item_name != 'Shipping Fee'
                                THEN profit END), 0)       AS gross_profit,
                  COALESCE(SUM(CASE WHEN is_return=1
                                THEN total_amount END), 0) AS returns_amt,
                  COALESCE(SUM(CASE WHEN is_return=0 AND item_name != 'Shipping Fee'
                                THEN COALESCE(discount,0) END), 0) AS discounts
                FROM sales
                WHERE date_time BETWEEN ? AND ?
            """, (f"{date_from} 00:00:00", f"{date_to} 23:59:59")).fetchone()

            revenue = row["revenue"] or 0
            gross_profit = row["gross_profit"] or 0
            returns_amt = abs(row["returns_amt"] or 0)
            discounts = row["discounts"] or 0

            cost_of_goods = revenue - gross_profit

            # Expenses by category
            exp_rows = conn.execute("""
                SELECT category_name, COALESCE(SUM(amount), 0) AS total
                FROM expenses
                WHERE date_time BETWEEN ? AND ?
                GROUP BY category_name
                ORDER BY total DESC
            """, (f"{date_from} 00:00:00", f"{date_to} 23:59:59")).fetchall()

            exp_total = sum((r["total"] or 0) for r in exp_rows)

            net_sales = revenue - returns_amt
            # Adjusted gross profit (subtract returns hit on profit)
            adjusted_gp = gross_profit  # returns already negate via process_sale
            net_profit = adjusted_gp - exp_total

            return {
                "sales_revenue": revenue,
                "returns": returns_amt,
                "net_sales": net_sales,
                "discounts": discounts,
                "cost_of_goods": cost_of_goods,
                "gross_profit": gross_profit,
                "expenses_by_category": [dict(r) for r in exp_rows],
                "expenses_total": exp_total,
                "net_profit": net_profit,
            }

    # ==========================================================
    # v2.3 — STOCK VALUATION
    # ==========================================================
    def get_stock_valuation(self):
        """Returns total stock value at cost and at retail, plus per-category breakdown."""
        rows = self.execute_query("""
            SELECT
              COALESCE(category, '(uncategorized)') AS category,
              item_type,
              CASE WHEN item_type='Iron' THEN stock_weight ELSE stock_qty END AS qty,
              COALESCE(cost_price, 0) AS cp,
              COALESCE(selling_price, 0) AS sp,
              name
            FROM inventory
        """, fetch_all=True) or []

        total_cost = 0.0
        total_retail = 0.0
        by_category = {}
        items_count = 0

        for r in rows:
            qty = float(r["qty"] or 0)
            cp = float(r["cp"] or 0)
            sp = float(r["sp"] or 0)
            cost_val = qty * cp
            retail_val = qty * sp
            total_cost += cost_val
            total_retail += retail_val
            items_count += 1

            cat = r["category"]
            if cat not in by_category:
                by_category[cat] = {
                    "category": cat,
                    "items": 0,
                    "cost_value": 0.0,
                    "retail_value": 0.0,
                }
            by_category[cat]["items"] += 1
            by_category[cat]["cost_value"] += cost_val
            by_category[cat]["retail_value"] += retail_val

        return {
            "total_cost": total_cost,
            "total_retail": total_retail,
            "potential_profit": total_retail - total_cost,
            "items_count": items_count,
            "by_category": sorted(
                by_category.values(), key=lambda x: -x["cost_value"]
            ),
        }

    # ==========================================================
    # v2.3 — CASH DAY-BOOK
    # ==========================================================
    def get_current_cash_session(self):
        """Returns the open session row, or None."""
        return self.execute_query(
            "SELECT * FROM cash_sessions WHERE closed_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            fetch_one=True,
        )

    def open_cash_session(self, opening_cash, user=None):
        from datetime import datetime as _dt
        existing = self.get_current_cash_session()
        if existing:
            return False, f"Session already open (#{existing['id']})"
        try:
            self.execute_query(
                "INSERT INTO cash_sessions (opened_at, opening_cash, opened_by) "
                "VALUES (?,?,?)",
                (_dt.now().strftime("%Y-%m-%d %H:%M:%S"),
                 float(opening_cash), (user or {}).get("id"))
            )
            self.log_audit(user, "CASH_SESSION_OPEN", "cash_session",
                            new_value=f"opening Rs {int(opening_cash)}")
            return True, "Session opened"
        except DatabaseError as e:
            return False, str(e)

    def close_cash_session(self, counted_cash, notes="", user=None):
        from datetime import datetime as _dt
        sess = self.get_current_cash_session()
        if not sess:
            return False, "No open session to close"

        # Sum cash movements since session opened
        with self.get_connection() as conn:
            row = conn.execute("""
                SELECT COALESCE(SUM(cash_in), 0)  AS ins,
                       COALESCE(SUM(cash_out), 0) AS outs
                FROM cash_ledger
                WHERE date_time >= ?
            """, (sess["opened_at"],)).fetchone()
            expected = float(sess["opening_cash"] or 0) + \
                         float(row["ins"] or 0) - float(row["outs"] or 0)
            variance = float(counted_cash) - expected
            conn.execute(
                "UPDATE cash_sessions SET closed_at=?, counted_cash=?, "
                "expected_cash=?, variance=?, closed_by=?, notes=? "
                "WHERE id=?",
                (_dt.now().strftime("%Y-%m-%d %H:%M:%S"),
                 float(counted_cash), expected, variance,
                 (user or {}).get("id"), notes, sess["id"])
            )
            conn.commit()
        self.log_audit(
            user, "CASH_SESSION_CLOSE", "cash_session", entity_id=sess["id"],
            new_value=f"counted Rs {int(counted_cash)} / expected Rs {int(expected)} / "
                       f"variance Rs {int(variance)}",
            notes=notes,
        )
        return True, {"expected": expected, "variance": variance}

    def get_cash_movements_since(self, since_dt):
        return self.execute_query(
            "SELECT * FROM cash_ledger WHERE date_time >= ? "
            "ORDER BY id DESC",
            (since_dt,), fetch_all=True,
        ) or []

    def get_today_cash_summary(self):
        """Quick summary of today's cash movements (used by Cash Day-Book)."""
        from datetime import datetime as _dt
        today = _dt.now().strftime("%Y-%m-%d")
        with self.get_connection() as conn:
            sess = conn.execute(
                "SELECT * FROM cash_sessions WHERE closed_at IS NULL "
                "ORDER BY id DESC LIMIT 1"
            ).fetchone()
            since = sess["opened_at"] if sess else f"{today} 00:00:00"
            row = conn.execute("""
                SELECT COALESCE(SUM(cash_in), 0)  AS ins,
                       COALESCE(SUM(cash_out), 0) AS outs,
                       COUNT(*)                    AS n
                FROM cash_ledger WHERE date_time >= ?
            """, (since,)).fetchone()
        opening = float(sess["opening_cash"]) if sess else 0
        ins = float(row["ins"] or 0)
        outs = float(row["outs"] or 0)
        return {
            "session_id": sess["id"] if sess else None,
            "opened_at": sess["opened_at"] if sess else None,
            "opening_cash": opening,
            "cash_in": ins,
            "cash_out": outs,
            "expected_cash": opening + ins - outs,
            "movements_count": row["n"] or 0,
        }

    # ==========================================================
    # v2.3 — SETTINGS (key/value)
    # ==========================================================
    def get_setting(self, key: str, default=None):
        row = self.execute_query(
            "SELECT value FROM settings WHERE key=?", (key,), fetch_one=True
        )
        return row["value"] if row else default

    def set_setting(self, key: str, value, user=None):
        from datetime import datetime as _dt
        old = self.get_setting(key)
        now = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
        # UPSERT
        try:
            self.execute_query(
                "INSERT INTO settings (key, value, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
                "updated_at=excluded.updated_at",
                (key, str(value) if value is not None else "", now),
            )
            self.log_audit(user, "SETTING_CHANGED", "setting", entity_id=key,
                            old_value=old, new_value=value)
            return True
        except DatabaseError:
            return False

    # ==========================================================
    # v2.3 — INVENTORY: barcode lookup + reorder suggestions
    # ==========================================================
    def find_item_by_barcode(self, barcode: str):
        if not barcode:
            return None
        return self.execute_query(
            "SELECT * FROM inventory WHERE barcode=? LIMIT 1",
            (barcode.strip(),), fetch_one=True,
        )

    def get_reorder_suggestions(self):
        """
        Items at or below the alert level + suggested order qty.
        Suggested qty uses `reorder_qty` if set, else 2x the alert level.
        """
        rows = self.execute_query("""
            SELECT id, name, item_type, category, supplier_name, supplier_phone,
                   stock_qty, stock_weight, low_stock_alert, reorder_qty,
                   cost_price
            FROM inventory
        """, fetch_all=True) or []

        suggestions = []
        for r in rows:
            current = float(r["stock_weight"] or 0) if r["item_type"] == "Iron" \
                       else float(r["stock_qty"] or 0)
            alert = float(r["low_stock_alert"] or 0)
            if current > alert:
                continue
            suggested = float(r["reorder_qty"] or 0)
            if suggested <= 0:
                suggested = max(alert * 2, 10)  # fallback
            suggestions.append({
                "id": r["id"], "name": r["name"], "item_type": r["item_type"],
                "category": r["category"], "current_stock": current,
                "alert_at": alert, "suggested_qty": suggested,
                "supplier_name": r["supplier_name"] or "",
                "supplier_phone": r["supplier_phone"] or "",
                "est_cost": suggested * float(r["cost_price"] or 0),
            })
        return suggestions

    def update_item_barcode(self, item_id, barcode, user=None):
        old = self.execute_query(
            "SELECT barcode FROM inventory WHERE id=?", (item_id,), fetch_one=True
        )
        # Uniqueness check
        if barcode:
            other = self.execute_query(
                "SELECT id FROM inventory WHERE barcode=? AND id != ?",
                (barcode, item_id), fetch_one=True,
            )
            if other:
                return False, "Barcode is already in use on another item"
        try:
            self.execute_query(
                "UPDATE inventory SET barcode=? WHERE id=?",
                (barcode or None, item_id)
            )
            self.log_audit(user, "BARCODE_CHANGED", "inventory",
                            entity_id=item_id,
                            old_value=(old["barcode"] if old else None),
                            new_value=barcode)
            return True, "Updated"
        except DatabaseError as e:
            return False, str(e)

    def update_item_reorder(self, item_id, alert, reorder_qty, user=None):
        try:
            self.execute_query(
                "UPDATE inventory SET low_stock_alert=?, reorder_qty=? WHERE id=?",
                (int(alert), float(reorder_qty), item_id)
            )
            self.log_audit(user, "REORDER_UPDATED", "inventory",
                            entity_id=item_id,
                            new_value=f"alert={alert}, reorder={reorder_qty}")
            return True, "Updated"
        except DatabaseError as e:
            return False, str(e)

    def update_item_uom(self, item_id, uom_sale, uom_purchase,
                        uom_conversion, user=None):
        try:
            self.execute_query(
                "UPDATE inventory SET uom_sale=?, uom_purchase=?, "
                "uom_conversion=? WHERE id=?",
                (uom_sale, uom_purchase, float(uom_conversion or 1), item_id)
            )
            self.log_audit(user, "UOM_UPDATED", "inventory",
                            entity_id=item_id,
                            new_value=f"sale={uom_sale}, purchase={uom_purchase}, "
                                       f"conv={uom_conversion}")
            return True, "Updated"
        except DatabaseError as e:
            return False, str(e)

    # ==========================================================
    # PENDING NON-CASH PAYMENTS & RIDER OPERATIONS (Added)
    # ==========================================================
    def get_pending_payments(self):
        return self.execute_query(
            "SELECT * FROM pending_payments WHERE status='Pending' ORDER BY date_time DESC",
            fetch_all=True
        ) or []

    def clear_pending_payment(self, payment_id, user=None):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_id = (user or {}).get("id")
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT bill_id, amount, payment_method FROM pending_payments WHERE id=?",
                (payment_id,)
            ).fetchone()
            if not row:
                return False, "Payment record not found"
            bill_id = row["bill_id"]
            amount = row["amount"]
            method = row["payment_method"]
            
            # Update sales.bill_paid
            conn.execute(
                "UPDATE sales SET bill_paid = bill_paid + ? WHERE bill_id=?",
                (amount, bill_id)
            )
            # Mark as cleared
            conn.execute(
                "UPDATE pending_payments SET status='Cleared' WHERE id=?",
                (payment_id,)
            )
            # Write to cash_ledger
            conn.execute(
                "INSERT INTO cash_ledger (date_time, description, cash_in, cash_out, ref_bill_id, user_id) "
                "VALUES (?,?,?,?,?,?)",
                (now, f"Cleared {method} payment for bill {bill_id}", amount, 0, bill_id, user_id)
            )
            conn.commit()
        return True, "Payment cleared successfully"

    def shift_pending_payment_to_ledger(self, payment_id, user=None):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT bill_id, customer_id, customer_name, amount, payment_method "
                "FROM pending_payments WHERE id=?",
                (payment_id,)
            ).fetchone()
            if not row:
                return False, "Payment record not found"
            cust_id = row["customer_id"]
            amount = row["amount"]
            bill_id = row["bill_id"]
            method = row["payment_method"]
            
            if not cust_id:
                return False, "Cannot shift to customer ledger because this is a Cash Customer (No account)."
                
            # Check customer exists
            cust_exists = conn.execute("SELECT 1 FROM customers WHERE id=?", (cust_id,)).fetchone()
            if not cust_exists:
                return False, "Customer account not found"
                
            # Shift to customer ledger (debit)
            cur_bal = self._get_customer_balance(conn, cust_id)
            new_bal = cur_bal + amount
            conn.execute(
                "UPDATE customers SET current_balance=? WHERE id=?",
                (new_bal, cust_id)
            )
            conn.execute(
                "INSERT INTO customer_ledger (customer_id, date_time, description, debit, credit, balance) "
                "VALUES (?,?,?,?,0,?)",
                (cust_id, now, f"Uncleared {method} payment shifted to ledger: {bill_id}", amount, new_bal)
            )
            # Update sales.bill_paid so the bill is marked as settled on POS/sales side
            conn.execute(
                "UPDATE sales SET bill_paid = bill_paid + ? WHERE bill_id=?",
                (amount, bill_id)
            )
            # Mark as Shifted
            conn.execute(
                "UPDATE pending_payments SET status='Shifted' WHERE id=?",
                (payment_id,)
            )
            conn.commit()
        return True, "Uncleared payment shifted to customer ledger as debt"

    def partial_clear_pending_payment(self, payment_id, cleared_amount, user=None):
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_id = (user or {}).get("id")
        with self.get_connection() as conn:
            row = conn.execute(
                "SELECT bill_id, customer_id, customer_name, amount, payment_method "
                "FROM pending_payments WHERE id=?",
                (payment_id,)
            ).fetchone()
            if not row:
                return False, "Payment record not found"
            total_amt = row["amount"]
            bill_id = row["bill_id"]
            cust_id = row["customer_id"]
            method = row["payment_method"]
            
            if cleared_amount > total_amt:
                return False, f"Cleared amount (Rs {cleared_amount}) cannot exceed pending amount (Rs {total_amt})"
                
            failed_amount = total_amt - cleared_amount
            
            # Clear portion
            if cleared_amount > 0:
                conn.execute(
                    "UPDATE sales SET bill_paid = bill_paid + ? WHERE bill_id=?",
                    (cleared_amount, bill_id)
                )
                conn.execute(
                    "INSERT INTO cash_ledger (date_time, description, cash_in, cash_out, ref_bill_id, user_id) "
                    "VALUES (?,?,?,?,?,?)",
                    (now, f"Partially cleared {method} payment for bill {bill_id}", cleared_amount, 0, bill_id, user_id)
                )
                
            # Shift failed remainder to ledger
            if failed_amount > 0:
                if not cust_id:
                    return False, f"Partially cleared. Cannot shift remainder (Rs {int(failed_amount)}) to customer ledger because this is a Cash Customer."
                cur_bal = self._get_customer_balance(conn, cust_id)
                new_bal = cur_bal + failed_amount
                conn.execute(
                    "UPDATE customers SET current_balance=? WHERE id=?",
                    (new_bal, cust_id)
                )
                conn.execute(
                    "INSERT INTO customer_ledger (customer_id, date_time, description, debit, credit, balance) "
                    "VALUES (?,?,?,?,0,?)",
                    (cust_id, now, f"Failed part of {method} payment shifted to ledger: {bill_id}", failed_amount, new_bal)
                )
                # Update sales.bill_paid with the failed amount shifted to ledger
                conn.execute(
                    "UPDATE sales SET bill_paid = bill_paid + ? WHERE bill_id=?",
                    (failed_amount, bill_id)
                )
                
            # Mark as Partially Cleared
            conn.execute(
                "UPDATE pending_payments SET status='Partially Cleared' WHERE id=?",
                (payment_id,)
            )
            conn.commit()
        return True, f"Cleared Rs {int(cleared_amount)} and shifted Rs {int(failed_amount)} to customer ledger"

    def auto_shift_expired_pending_payments(self, user=None):
        now = datetime.now()
        from datetime import timedelta
        threshold = (now - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
        
        # Get all pending payments older than 24 hours
        rows = self.execute_query(
            "SELECT id, bill_id, amount FROM pending_payments WHERE status='Pending' AND date_time <= ?",
            (threshold,), fetch_all=True
        ) or []
        
        shifted_count = 0
        for r in rows:
            ok, msg = self.shift_pending_payment_to_ledger(r["id"], user)
            if ok:
                shifted_count += 1
                logging.info(f"Auto-shifted expired pending payment #{r['id']} for bill {r['bill_id']} (Amount: Rs {r['amount']})")
        return shifted_count

    def fetch_rider_dashboard_stats(self):
        with self.get_connection() as conn:
            # Active riders
            row_riders = conn.execute("SELECT COUNT(*) AS n FROM delivery_boys WHERE status='Active'").fetchone()
            # Total deliveries
            row_del = conn.execute("SELECT COUNT(*) AS n FROM shipping_ledger").fetchone()
            # Total earned by riders
            row_earn = conn.execute("SELECT COALESCE(SUM(amount), 0) AS val FROM shipping_ledger").fetchone()
            # Total paid to riders
            row_paid = conn.execute("SELECT COALESCE(SUM(amount), 0) AS val FROM shipping_ledger WHERE status='Paid'").fetchone()
            # Total pending to riders
            row_pend = conn.execute("SELECT COALESCE(SUM(amount), 0) AS val FROM shipping_ledger WHERE status='Pending'").fetchone()
            
            # Rider breakdown statistics
            rows_breakdown = conn.execute("""
                SELECT d.id, d.name, d.phone,
                       COUNT(s.id) AS total_deliveries,
                       SUM(CASE WHEN s.status='Paid' THEN 1 ELSE 0 END) AS paid_deliveries,
                       SUM(CASE WHEN s.status='Pending' THEN 1 ELSE 0 END) AS pending_deliveries,
                       COALESCE(SUM(CASE WHEN s.status='Paid' THEN s.amount ELSE 0 END), 0) AS total_paid,
                       COALESCE(SUM(CASE WHEN s.status='Pending' THEN s.amount ELSE 0 END), 0) AS total_pending
                FROM delivery_boys d
                LEFT JOIN shipping_ledger s ON d.id = s.delivery_boy_id
                GROUP BY d.id
                ORDER BY d.name
            """).fetchall()
            
            return {
                "active_riders": row_riders["n"] or 0,
                "total_deliveries": row_del["n"] or 0,
                "total_earned": row_earn["val"] or 0.0,
                "total_paid": row_paid["val"] or 0.0,
                "total_pending": row_pend["val"] or 0.0,
                "breakdown": [dict(r) for r in rows_breakdown]
            }

    def fetch_pending_shipping_bills_with_customer(self):
        return self.execute_query("""
            SELECT s.id, s.date_time, s.bill_id, s.amount, s.status, d.name AS rider_name,
                   COALESCE((SELECT MAX(customer_name) FROM sales WHERE sales.bill_id = s.bill_id), 'Cash Customer') AS customer_name
            FROM shipping_ledger s
            JOIN delivery_boys d ON s.delivery_boy_id = d.id
            WHERE s.status='Pending'
            ORDER BY s.date_time DESC
        """, fetch_all=True) or []
