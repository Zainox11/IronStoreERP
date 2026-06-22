"""
Integration smoke test for the DB layer.
Spins up a fresh temp DB, runs through the happy path, asserts behaviour.

Run with:  python -m pytest tests/
"""
import os
import sys
import shutil
import tempfile
import hashlib

import pytest

# Ensure project root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture()
def db():
    """Fresh temp DB for each test."""
    tmp = tempfile.mkdtemp()
    old_cwd = os.getcwd()
    os.chdir(tmp)
    os.makedirs("database", exist_ok=True)
    from database.db_manager import DatabaseManager
    d = DatabaseManager()
    yield d
    os.chdir(old_cwd)
    shutil.rmtree(tmp, ignore_errors=True)


def test_first_run_setup(db):
    assert not db.has_admin()
    ok, _ = db.create_admin("admin", "test1234")
    assert ok
    assert db.has_admin()
    assert db.check_admin_password("test1234")
    assert not db.check_admin_password("wrong")


def test_short_password_rejected(db):
    ok, msg = db.create_admin("admin", "ab")
    assert not ok
    assert "4 characters" in msg


def test_legacy_hash_migrated_to_bcrypt(db):
    db.create_admin("admin", "placeholder")  # row must exist first
    legacy = hashlib.sha256(b"legacy123").hexdigest()
    db.execute_query("UPDATE users SET password=? WHERE role='Admin'", (legacy,))
    # First check verifies AND rehashes
    assert db.check_admin_password("legacy123")
    row = db.execute_query("SELECT password FROM users WHERE role='Admin'", fetch_one=True)
    assert row["password"].startswith("$2"), "Should have been rehashed to bcrypt"


def test_customer_phone_normalization(db):
    cid1, _ = db.get_or_create_customer("Ali", "+92-300-1234567")
    cid2, _ = db.get_or_create_customer("Ali", "0300 1234567")
    cid3, _ = db.get_or_create_customer("Ali", "3001234567")
    assert cid1 == cid2 == cid3

    # Different phone -> different customer
    other, _ = db.get_or_create_customer("Ali", "0333-9999999")
    assert other != cid1


def test_oversell_is_rejected(db):
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 5, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 100, "rate": 150, "total": 15000, "profit": 5000,
        "is_return": False,
    }]
    ok, msg = db.process_sale_transaction(
        "X-1", cart, 15000, None, "Cash", 0, None, 0, None, None
    )
    assert not ok
    # Stock unchanged
    items_after = db.fetch_all_items()
    assert items_after[0]["stock_qty"] == 5


def test_cash_refund_writes_cash_ledger(db):
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    cid, _ = db.get_or_create_customer("Ali", "0300-111")

    # Sell 2 first
    cart_sale = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 2, "rate": 150, "total": 300, "profit": 100,
        "is_return": False,
    }]
    db.process_sale_transaction("S-1", cart_sale, 300, cid, "Ali", 300, None, 0, None, None)

    # Return 1 as CASH refund
    cart_ret = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 1, "rate": 150, "total": -150, "profit": -50,
        "is_return": True,
    }]
    ok, msg = db.process_sale_transaction(
        "R-1", cart_ret, -150, cid, "Ali", 0, None, 0, None, "CASH_REFUND"
    )
    assert ok, msg

    with db.get_connection() as conn:
        row = conn.execute(
            "SELECT cash_in, cash_out FROM cash_ledger WHERE ref_bill_id='R-1'"
        ).fetchone()
        assert row is not None
        assert row["cash_in"] == 0
        assert row["cash_out"] == 150


def test_fetch_bill_items_shape(db):
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 3, "rate": 150, "total": 450, "profit": 150, "is_return": False,
    }]
    db.process_sale_transaction("F-1", cart, 450, None, "Cash", 450, None, 0, None, None)

    rows = db.fetch_bill_items("F-1")
    assert len(rows) == 1
    name, qty, rate, total, itype, profit = rows[0]
    assert name == "Hammer"
    assert qty == 3
    assert rate == 150
    assert total == 450
    assert itype == "Hardware"


def test_smart_cp_keeps_margin(db):
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    ok, new_sp = db.update_item_smart_cp(items[0]["id"], 120)
    # Old margin was 50%, new SP should be 180
    assert ok
    assert abs(new_sp - 180) < 0.01


# ============================================================
# Pending bills + add_payment_to_bill flow
# ============================================================
def test_partial_payment_then_full_clearance(db):
    """A bill rung partially-paid at POS should appear in Pending,
    then disappear once add_payment_to_bill makes it whole."""
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    cid, _ = db.get_or_create_customer("Ali", "0300-111")

    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 4, "rate": 150, "total": 600, "profit": 200, "is_return": False,
    }]
    # Pay 200 upfront, leaves 400 pending
    ok, msg = db.process_sale_transaction(
        "PB-1", cart, 600, cid, "Ali", 200, None, 0, None, None
    )
    assert ok, msg

    # The customer ledger should have a debit of 400
    rows = db.execute_query(
        "SELECT debit, credit FROM customer_ledger WHERE customer_id=?",
        (cid,), fetch_all=True,
    )
    assert len(rows) == 1
    assert rows[0]["debit"] == 400 and rows[0]["credit"] == 0

    # Customer balance is 400
    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == 400

    # Bill appears in pending
    with db.get_connection() as conn:
        pending = conn.execute("""
            SELECT bill_id, SUM(total_amount) AS total, MAX(bill_paid) AS paid
            FROM sales WHERE is_return=0
            GROUP BY bill_id
            HAVING SUM(total_amount) > MAX(bill_paid)
        """).fetchall()
        assert any(r["bill_id"] == "PB-1" for r in pending)

    # Pay the remaining 400
    ok, _ = db.add_payment_to_bill("PB-1", 400)
    assert ok

    # Customer balance back to 0
    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == 0

    # Customer ledger has the credit row now
    rows = db.execute_query(
        "SELECT debit, credit FROM customer_ledger "
        "WHERE customer_id=? ORDER BY id",
        (cid,), fetch_all=True,
    )
    assert len(rows) == 2
    assert rows[1]["debit"] == 0 and rows[1]["credit"] == 400

    # Bill no longer in pending
    with db.get_connection() as conn:
        pending = conn.execute("""
            SELECT bill_id FROM sales WHERE is_return=0
            GROUP BY bill_id
            HAVING SUM(total_amount) > MAX(bill_paid)
              AND SUM(total_amount) > 0
        """).fetchall()
        assert all(r["bill_id"] != "PB-1" for r in pending)

    # Cash ledger: 200 (POS) + 400 (later) = 600 received for PB-1
    with db.get_connection() as conn:
        row = conn.execute(
            "SELECT SUM(cash_in) AS s FROM cash_ledger WHERE ref_bill_id='PB-1'"
        ).fetchone()
        assert row["s"] == 600


def test_shipping_only_bill_excluded_from_pending(db):
    """Sales rows for shipping shouldn't make a bill appear pending
    if the only line is a shipping fee that's already covered by paid."""
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    cid, _ = db.get_or_create_customer("Ali", "0300")
    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 2, "rate": 150, "total": 300, "profit": 100, "is_return": False,
    }]
    # Bill total 300 + 50 shipping = 350; paid 350
    ok, _ = db.process_sale_transaction(
        "SH-1", cart, 300, cid, "Ali", 350, None, 50, None, None
    )
    assert ok

    with db.get_connection() as conn:
        pending = conn.execute("""
            SELECT bill_id, SUM(total_amount) AS t, MAX(bill_paid) AS p
            FROM sales WHERE is_return=0
            GROUP BY bill_id
            HAVING SUM(total_amount) > MAX(bill_paid)
              AND SUM(total_amount) > 0
        """).fetchall()
        assert all(r["bill_id"] != "SH-1" for r in pending)


def test_process_customer_payment_updates_balance_and_ledger(db):
    """Direct payment via customer ledger page should adjust both
    customer_ledger and cash_ledger."""
    db.create_admin("admin", "placeholder")
    cid, _ = db.get_or_create_customer("Ali", "0300")
    # Manually set a balance owed
    db.execute_query(
        "UPDATE customers SET current_balance=? WHERE id=?", (1000, cid)
    )
    ok, msg = db.process_customer_payment(cid, 600, "Partial payment")
    assert ok

    # Customer balance should be 400
    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == 400

    # customer_ledger has the credit row
    rows = db.execute_query(
        "SELECT credit, balance FROM customer_ledger "
        "WHERE customer_id=? ORDER BY id DESC LIMIT 1",
        (cid,), fetch_one=True,
    )
    assert rows["credit"] == 600
    assert rows["balance"] == 400

    # cash_ledger has the cash_in row
    rows = db.execute_query(
        "SELECT cash_in FROM cash_ledger "
        "WHERE description LIKE '%customer%' ORDER BY id DESC LIMIT 1",
        fetch_one=True,
    )
    assert rows is not None
    assert rows["cash_in"] == 600


# ============================================================
# CRITICAL: payment from customer-ledger page must update pending bills
# This is the FIFO allocation bug the user reported.
# ============================================================
def test_customer_ledger_payment_clears_pending_bills_fifo(db):
    """Paying from the customer ledger page should mark oldest bills as paid."""
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 100, 0, 0, 0, 5, "", "")
    items = db.fetch_all_items()
    cid, _ = db.get_or_create_customer("Ali", "0300")

    # Bill 1 (older, 300 owed)
    cart1 = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 2, "rate": 150, "total": 300, "profit": 100, "is_return": False,
    }]
    db.process_sale_transaction(
        "OLD-1", cart1, 300, cid, "Ali", 0,
        "2025-01-01 10:00:00", 0, None, None
    )

    # Bill 2 (newer, 600 owed)
    cart2 = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 4, "rate": 150, "total": 600, "profit": 200, "is_return": False,
    }]
    db.process_sale_transaction(
        "NEW-1", cart2, 600, cid, "Ali", 0,
        "2025-02-01 10:00:00", 0, None, None
    )

    # Customer owes 900 total
    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == 900

    # Pay 400 via customer ledger
    ok, _ = db.process_customer_payment(cid, 400, "Partial via ledger")
    assert ok

    # Customer balance should drop to 500
    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == 500

    # OLD-1 (300) should be fully paid, NEW-1 should be 100 paid
    with db.get_connection() as conn:
        old = conn.execute(
            "SELECT MAX(bill_paid) AS paid FROM sales WHERE bill_id='OLD-1'"
        ).fetchone()
        new = conn.execute(
            "SELECT MAX(bill_paid) AS paid FROM sales WHERE bill_id='NEW-1'"
        ).fetchone()
        assert old["paid"] == 300, f"OLD-1 should be fully paid, got {old['paid']}"
        assert new["paid"] == 100, f"NEW-1 should have 100 applied, got {new['paid']}"

    # Pending list should only have NEW-1 now
    with db.get_connection() as conn:
        pending = conn.execute("""
            SELECT bill_id FROM sales WHERE is_return=0
            GROUP BY bill_id
            HAVING SUM(total_amount) > MAX(bill_paid) AND SUM(total_amount) > 0
        """).fetchall()
        bill_ids = [r["bill_id"] for r in pending]
        assert "OLD-1" not in bill_ids
        assert "NEW-1" in bill_ids


def test_customer_payment_with_no_pending_creates_advance(db):
    """Paying a customer with zero balance creates an advance (negative balance)."""
    db.create_admin("admin", "placeholder")
    cid, _ = db.get_or_create_customer("Ali", "0300")

    ok, _ = db.process_customer_payment(cid, 500, "Advance")
    assert ok

    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == -500  # advance


def test_customer_payment_clears_pending_with_overflow(db):
    """If payment exceeds pending bills total, excess becomes advance."""
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 100, 0, 0, 0, 5, "", "")
    items = db.fetch_all_items()
    cid, _ = db.get_or_create_customer("Ali", "0300")
    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 2, "rate": 150, "total": 300, "profit": 100, "is_return": False,
    }]
    db.process_sale_transaction(
        "B-1", cart, 300, cid, "Ali", 0, None, 0, None, None
    )

    # Pay 500 (300 should clear B-1, 200 becomes advance)
    ok, _ = db.process_customer_payment(cid, 500, "Overpay")
    assert ok

    custs = db.fetch_customers()
    c = next(x for x in custs if x["id"] == cid)
    assert c["current_balance"] == -200  # 200 advance

    with db.get_connection() as conn:
        row = conn.execute(
            "SELECT MAX(bill_paid) AS p FROM sales WHERE bill_id='B-1'"
        ).fetchone()
        assert row["p"] == 300  # bill fully paid


# ============================================================
# Bills listing
# ============================================================
def test_fetch_bills_list_filters(db):
    db.create_admin("admin", "placeholder")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 100, 0, 0, 0, 5, "", "")
    items = db.fetch_all_items()
    cid_a, _ = db.get_or_create_customer("Ali", "0300")
    cid_b, _ = db.get_or_create_customer("Babar", "0301")

    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 2, "rate": 150, "total": 300, "profit": 100, "is_return": False,
    }]
    # Bill 1: Ali, fully paid
    db.process_sale_transaction("PAID-1", cart, 300, cid_a, "Ali", 300, None, 0, None, None)
    # Bill 2: Babar, pending
    db.process_sale_transaction("PEND-1", cart, 300, cid_b, "Babar", 0, None, 0, None, None)

    all_bills = db.fetch_bills_list()
    bill_ids = {b["bill_id"] for b in all_bills}
    assert "PAID-1" in bill_ids
    assert "PEND-1" in bill_ids

    paid_only = db.fetch_bills_list(status="paid")
    assert {b["bill_id"] for b in paid_only} == {"PAID-1"}

    pending_only = db.fetch_bills_list(status="pending")
    assert {b["bill_id"] for b in pending_only} == {"PEND-1"}

    by_name = db.fetch_bills_list(search="Ali")
    assert {b["bill_id"] for b in by_name} == {"PAID-1"}

    by_bill_id = db.fetch_bills_list(search="PEND")
    assert {b["bill_id"] for b in by_bill_id} == {"PEND-1"}


# ============================================================
# v2.3 — multi-user
# ============================================================
def test_create_and_authenticate_cashier(db):
    db.create_admin("admin", "adminpass")
    ok, _ = db.create_user("ali", "cash1234", "Cashier")
    assert ok
    user = db.authenticate("ali", "cash1234")
    assert user is not None
    assert user["role"] == "Cashier"
    assert user["username"] == "ali"
    # Wrong password
    assert db.authenticate("ali", "wrong") is None
    # Wrong username
    assert db.authenticate("nobody", "x") is None


def test_cannot_disable_last_admin(db):
    db.create_admin("admin", "adminpass")
    # Find the admin row
    users = db.list_users()
    admin_id = next(u["id"] for u in users if u["role"] == "Admin")
    ok, msg = db.set_user_active(admin_id, False)
    assert not ok
    assert "admin" in msg.lower()


def test_inactive_user_cannot_login(db):
    db.create_admin("admin", "adminpass")
    db.create_user("ali", "cash1234", "Cashier")
    ali = next(u for u in db.list_users() if u["username"] == "ali")
    ok, _ = db.set_user_active(ali["id"], False)
    assert ok
    # Login should fail
    assert db.authenticate("ali", "cash1234") is None


def test_duplicate_username_rejected(db):
    db.create_admin("admin", "adminpass")
    ok, _ = db.create_user("ali", "cash1234", "Cashier")
    assert ok
    ok, msg = db.create_user("Ali", "other", "Cashier")  # case-insensitive
    assert not ok
    assert "already" in msg.lower()


# ============================================================
# v2.3 — audit log
# ============================================================
def test_audit_log_records_action(db):
    db.create_admin("admin", "adminpass")
    user = db.authenticate("admin", "adminpass")
    db.log_audit(user, "TEST_ACTION", "thing", entity_id=42,
                 old_value="A", new_value="B", notes="hello")
    rows = db.fetch_audit_log()
    assert len(rows) >= 1
    last = rows[0]
    assert last["action"] == "TEST_ACTION"
    assert last["username"] == "admin"
    assert last["entity_id"] == "42"
    assert last["old_value"] == "A"
    assert last["new_value"] == "B"


# ============================================================
# v2.3 — expenses + P&L
# ============================================================
def test_add_expense_and_pnl(db):
    db.create_admin("admin", "adminpass")
    user = db.authenticate("admin", "adminpass")
    cats = db.fetch_expense_categories()
    assert len(cats) >= 5  # seeded
    rent_cat = next(c for c in cats if c["name"] == "Rent")

    ok, _ = db.add_expense(rent_cat["id"], 5000, "Monthly rent",
                            paid_by="Cash", user=user)
    assert ok

    # Make a sale: revenue 600, cost 400, profit 200
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 100, 0, 0, 0, 5, "", "")
    items = db.fetch_all_items()
    cid, _ = db.get_or_create_customer("Ali", "0300")
    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 4, "rate": 150, "total": 600, "profit": 200, "is_return": False,
    }]
    db.process_sale_transaction(
        "S-1", cart, 600, cid, "Ali", 600, None, 0, None, None, cashier=user
    )

    from datetime import datetime as _dt
    today = _dt.now().strftime("%Y-%m-%d")
    pnl = db.get_profit_loss(today, today)
    assert pnl["sales_revenue"] == 600
    assert pnl["gross_profit"] == 200
    assert pnl["expenses_total"] == 5000
    assert pnl["net_profit"] == 200 - 5000  # -4800
    # Cash ledger should reflect the expense (paid_by=Cash)
    with db.get_connection() as conn:
        row = conn.execute(
            "SELECT cash_out FROM cash_ledger WHERE description LIKE 'Expense:%'"
        ).fetchone()
        assert row["cash_out"] == 5000


def test_delete_expense_creates_audit_entry(db):
    db.create_admin("admin", "adminpass")
    user = db.authenticate("admin", "adminpass")
    cats = db.fetch_expense_categories()
    cat = cats[0]
    db.add_expense(cat["id"], 100, "test", user=user)
    exp_id = db.fetch_expenses()[0]["id"]
    ok, _ = db.delete_expense(exp_id, user=user)
    assert ok
    actions = [r["action"] for r in db.fetch_audit_log()]
    assert "EXPENSE_DELETED" in actions


# ============================================================
# v2.3 — stock valuation
# ============================================================
def test_stock_valuation(db):
    db.create_admin("admin", "adminpass")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    db.add_item("Pipe18", "Pipes", "Pipe", "18", "20", 200, 300, 5, 0, 0, 0, 2, "", "")
    val = db.get_stock_valuation()
    # Hammer: 10 * 100 = 1000 cost / 10 * 150 = 1500 retail
    # Pipe18: 5 * 200 = 1000 cost / 5 * 300 = 1500 retail
    assert val["total_cost"] == 2000
    assert val["total_retail"] == 3000
    assert val["potential_profit"] == 1000
    assert val["items_count"] == 2
    cats = {c["category"] for c in val["by_category"]}
    assert "Tools" in cats and "Pipes" in cats


# ============================================================
# v2.3 — cash session
# ============================================================
def test_cash_session_open_close_with_variance(db):
    db.create_admin("admin", "adminpass")
    user = db.authenticate("admin", "adminpass")

    ok, _ = db.open_cash_session(5000, user=user)
    assert ok

    # Can't open twice
    ok, msg = db.open_cash_session(1000, user=user)
    assert not ok

    # Ring a cash sale of 600
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    cart = [{
        "id": items[0]["id"], "name": "Hammer", "type": "Hardware",
        "qty": 4, "rate": 150, "total": 600, "profit": 200, "is_return": False,
    }]
    db.process_sale_transaction("CS-1", cart, 600, None, "Cash", 600,
                                 None, 0, None, None, cashier=user)

    summary = db.get_today_cash_summary()
    assert summary["opening_cash"] == 5000
    assert summary["cash_in"] >= 600
    assert summary["expected_cash"] == 5000 + 600

    # Close with a Rs 50 variance (counted less than expected)
    ok, result = db.close_cash_session(5550, "Short by 50", user=user)
    assert ok
    assert result["expected"] == 5600
    assert result["variance"] == -50


# ============================================================
# v2.3 — barcode + reorder
# ============================================================
def test_barcode_lookup_and_uniqueness(db):
    db.create_admin("admin", "adminpass")
    user = db.authenticate("admin", "adminpass")
    db.add_item("Hammer", "Tools", "Hardware", "", "", 100, 150, 10, 0, 0, 0, 2, "", "")
    db.add_item("Screwdriver", "Tools", "Hardware", "", "", 50, 80, 20, 0, 0, 0, 2, "", "")
    items = db.fetch_all_items()
    h_id = items[0]["id"]
    s_id = items[1]["id"]

    ok, _ = db.update_item_barcode(h_id, "BAR-001", user=user)
    assert ok
    found = db.find_item_by_barcode("BAR-001")
    assert found is not None
    assert found["id"] == h_id

    # Duplicate barcode rejected
    ok, msg = db.update_item_barcode(s_id, "BAR-001", user=user)
    assert not ok
    assert "already" in msg.lower()


def test_reorder_suggestions(db):
    db.create_admin("admin", "adminpass")
    # Stock 1, alert 5 → should suggest
    db.add_item("LowItem", "Tools", "Hardware", "", "", 100, 150, 1, 0, 0, 0, 5, "Vendor", "0300")
    # Stock 50, alert 5 → should NOT suggest
    db.add_item("HighItem", "Tools", "Hardware", "", "", 100, 150, 50, 0, 0, 0, 5, "Vendor", "0300")

    items = db.fetch_all_items()
    low_id = next(i["id"] for i in items if i["name"] == "LowItem")
    db.update_item_reorder(low_id, 5, 20)

    sugs = db.get_reorder_suggestions()
    names = {s["name"] for s in sugs}
    assert "LowItem" in names
    assert "HighItem" not in names
    low = next(s for s in sugs if s["name"] == "LowItem")
    assert low["suggested_qty"] == 20  # explicit reorder_qty wins


# ============================================================
# v2.3 — settings
# ============================================================
def test_settings_upsert(db):
    db.create_admin("admin", "adminpass")
    db.set_setting("printer_name", "MyPrinter")
    assert db.get_setting("printer_name") == "MyPrinter"
    # Overwrite
    db.set_setting("printer_name", "OtherPrinter")
    assert db.get_setting("printer_name") == "OtherPrinter"
    assert db.get_setting("missing_key", default="fallback") == "fallback"
