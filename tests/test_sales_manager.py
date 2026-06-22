"""
Unit tests for SalesManager (pure-function math layer).
Run with:  python -m pytest tests/
"""
import os
import sys

# Ensure project root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from logic.sales_manager import SalesManager


sm = SalesManager()


# ---------- validate_item ----------
def test_validate_item_ok():
    ok, data = sm.validate_item("3", "100")
    assert ok
    assert data == (3.0, 100.0)


def test_validate_item_empty():
    ok, _ = sm.validate_item("", "100")
    assert not ok


def test_validate_item_zero_qty():
    ok, _ = sm.validate_item("0", "100")
    assert not ok


def test_validate_item_negative_rate():
    ok, _ = sm.validate_item("3", "-1")
    assert not ok


def test_validate_item_bad_format():
    ok, _ = sm.validate_item("abc", "100")
    assert not ok


# ---------- calculate_line_item ----------
def test_line_item_sale():
    line = sm.calculate_line_item(1, "Hammer", "Hardware", 3, 100, 80, False)
    assert line["total"] == 300
    assert line["profit"] == 60
    assert line["qty"] == 3
    assert not line["is_return"]


def test_line_item_return_inverts_signs():
    line = sm.calculate_line_item(1, "Hammer", "Hardware", 3, 100, 80, True)
    assert line["total"] == -300
    assert line["qty"] == -3
    assert line["profit"] == -60
    assert line["is_return"]


def test_line_item_zero_profit_when_rate_equals_cp():
    line = sm.calculate_line_item(1, "Hammer", "Hardware", 5, 100, 100, False)
    assert line["profit"] == 0


# ---------- calculate_cart_totals ----------
def _line(total):
    return {
        "id": 1, "name": "x", "type": "Hardware",
        "qty": 1, "rate": total, "total": total,
        "cp": 0, "profit": 0, "is_return": False,
    }


def test_cart_totals_empty():
    t = sm.calculate_cart_totals([])
    assert t["bill_total"] == 0
    assert t["grand_total"] == 0
    assert t["closing_balance"] == 0


def test_cart_totals_simple():
    cart = [_line(100), _line(50)]
    t = sm.calculate_cart_totals(cart, shipping=20, prev_balance=30, paid=100)
    assert t["bill_total"] == 150
    assert t["grand_total"] == 170          # 150 + 20 shipping
    assert t["net_payable"] == 200          # 170 + 30 old balance
    assert t["closing_balance"] == 100      # 200 - 100 paid


def test_cart_totals_with_return_line():
    cart = [_line(100), _line(-30)]
    t = sm.calculate_cart_totals(cart)
    assert t["bill_total"] == 70


def test_cart_totals_safe_with_bad_inputs():
    cart = [_line(100)]
    t = sm.calculate_cart_totals(cart, shipping="abc", paid=None)
    assert t["bill_total"] == 100
    # Bad shipping & paid coerced to 0
    assert t["grand_total"] == 100
    assert t["closing_balance"] == 100
