"""
Bill Manager: Generates thermal-receipt PDFs and (optionally) sends to printer.

Fixed in v2:
  - SyntaxError (bare except with no try) [C1]
  - Missing ThermalPrinter import [C1]
  - Printer was instantiated but print_receipt() never called [C1]
  - Removed unused win32api import
  - Page overflow on long carts: use auto_page_break + accurate sizing [M8]
"""

import os
import sys
import logging
from datetime import datetime
from fpdf import FPDF

# Thermal printing is Windows-only. Import lazily / safely so the
# module still works on Linux/Mac dev machines.
try:
    from logic.direct_print import ThermalPrinter
    _PRINTING_AVAILABLE = True
except ImportError:
    ThermalPrinter = None
    _PRINTING_AVAILABLE = False


class BillManager:
    """Creates a 80mm thermal-receipt PDF and (optionally) sends it to the printer."""

    BILLS_FOLDER = "bills"
    DEFAULT_PRINTER = "Star TSP100 Cutter (TSP143)"

    def __init__(self, printer_name=None, footer_text=None):
        os.makedirs(self.BILLS_FOLDER, exist_ok=True)
        self.printer_name = printer_name or self.DEFAULT_PRINTER
        self.footer_text = footer_text or "Thank you for your business!"

    # ----- Path helpers -----

    def get_date_folder(self):
        """Returns the bills/YYYY-MM-DD folder for today, creating it if needed."""
        today = datetime.now().strftime("%Y-%m-%d")
        folder = os.path.join(self.BILLS_FOLDER, today)
        os.makedirs(folder, exist_ok=True)
        return folder

    # ----- Main entry -----

    def generate_and_print_bill(self, bill_id, cart_items, total_amount,
                                customer_name, paid_amount=0, prev_balance=0,
                                shipping_fee=0, rider_name=None, print_copy=True):
        """
        Generate a PDF receipt and optionally send to the thermal printer.
        Returns (ok, message).
        """
        folder = self.get_date_folder()
        filename = os.path.join(folder, f"{bill_id}.pdf")

        try:
            self._build_pdf(filename, bill_id, cart_items, total_amount,
                            customer_name, paid_amount, prev_balance,
                            shipping_fee, rider_name)
        except Exception as e:
            logging.exception("PDF generation failed")
            return False, f"PDF Error: {e}"

        # Printing is best-effort: never block the sale if the printer
        # is offline. The PDF is already saved either way.
        if print_copy and _PRINTING_AVAILABLE:
            try:
                printer = ThermalPrinter(self.printer_name)
                printer.print_receipt(
                    bill_id, cart_items, total_amount,
                    paid=paid_amount, prev_bal=prev_balance,
                    customer_name=customer_name
                )
            except Exception as e:
                logging.error(f"Print failed (PDF still saved): {e}")

        return True, "Bill Saved"

    # ----- PDF builder -----

    def _build_pdf(self, filename, bill_id, cart_items, total_amount,
                   customer_name, paid_amount, prev_balance,
                   shipping_fee, rider_name):
        """
        Builds the receipt. Uses generous height + auto_page_break so long
        carts no longer overflow into the footer.
        """
        # Roughly estimate height: header ~50mm, each item ~6mm, totals ~50mm
        # plus a 20mm safety margin. fpdf will only use what's needed.
        est_height = max(180, 60 + (len(cart_items) * 7) + 60)

        pdf = FPDF(unit='mm', format=(80, est_height))
        pdf.set_auto_page_break(auto=True, margin=4)
        pdf.set_margins(3, 5, 3)
        pdf.add_page()

        # ---------- HEADER ----------
        pdf.set_font("Arial", 'B', 14)
        pdf.cell(0, 6, "ZAIN ZAHID TRADERS", ln=True, align='C')

        pdf.set_font("Arial", '', 8)
        pdf.cell(0, 4, "Iron, Pipe & Hardware Store", ln=True, align='C')
        pdf.cell(0, 4, "GT Road, Gujrat", ln=True, align='C')
        pdf.cell(0, 4, "0333-8403210", ln=True, align='C')

        pdf.line(2, pdf.get_y() + 2, 78, pdf.get_y() + 2)
        pdf.ln(3)

        # ---------- INFO ----------
        pdf.set_font("Arial", 'B', 9)
        pdf.cell(0, 4, f"Bill #: {bill_id}", ln=True)

        pdf.set_font("Arial", '', 8)
        pdf.cell(0, 4, f"Date: {datetime.now().strftime('%d-%m-%Y %I:%M %p')}", ln=True)

        cust = customer_name if customer_name else "Cash Customer"
        pdf.cell(0, 4, f"Customer: {cust}", ln=True)

        if rider_name:
            pdf.cell(0, 4, f"Rider: {rider_name} (COD)", ln=True)

        pdf.ln(2)

        # ---------- ITEMS TABLE ----------
        pdf.set_font("Arial", 'B', 8)
        w_name, w_qty, w_rate, w_total = 30, 12, 14, 18

        pdf.cell(w_name, 6, "Item", border=1)
        pdf.cell(w_qty, 6, "Qty", border=1, align='C')
        pdf.cell(w_rate, 6, "Rate", border=1, align='C')
        pdf.cell(w_total, 6, "Total", border=1, align='R')
        pdf.ln()

        pdf.set_font("Arial", '', 8)
        for item in cart_items:
            name = item.get('name', '') or ''
            if len(name) > 15:
                name = name[:15] + ".."

            qty_val = float(item.get('qty', 0))
            qty_str = f"{int(qty_val)}" if qty_val.is_integer() else f"{qty_val:.2f}"
            rate_str = f"{float(item.get('rate', 0)):.0f}"
            total_str = f"{int(item.get('total', 0)):,}"

            pdf.cell(w_name, 6, name, border=1)
            pdf.cell(w_qty, 6, qty_str, border=1, align='C')
            pdf.cell(w_rate, 6, rate_str, border=1, align='C')
            pdf.cell(w_total, 6, total_str, border=1, align='R')
            pdf.ln()

        # ---------- TOTALS ----------
        pdf.ln(2)

        def total_row(label, value, underline=True, bold=False):
            pdf.set_font("Arial", 'B' if bold else '', 9)
            pdf.cell(45, 5, label, align='R')
            pdf.cell(29, 5, value, align='R')
            pdf.ln()
            if underline:
                y = pdf.get_y()
                pdf.line(47, y, 78, y)

        grand_total = total_amount + shipping_fee
        net_payable = grand_total + prev_balance
        closing = net_payable - paid_amount

        total_row("Sub Total:", f"{int(total_amount):,}")
        if shipping_fee > 0:
            total_row("Shipping:", f"{int(shipping_fee):,}")
        total_row("Grand Total:", f"{int(grand_total):,}", bold=True)
        if prev_balance != 0:
            total_row("Old Balance:", f"{int(prev_balance):,}")
        pdf.ln(1)
        total_row("Net Payable:", f"{int(net_payable):,}", bold=True)
        total_row("Paid:", f"{int(paid_amount):,}", underline=False)

        pdf.ln(2)
        pdf.set_font("Arial", 'B', 12)
        pdf.cell(45, 6, "Balance:", align='R')
        pdf.cell(29, 6, f"{int(closing):,}", align='R')
        y = pdf.get_y()
        pdf.line(47, y, 78, y)

        # ---------- FOOTER ----------
        pdf.ln(8)
        pdf.set_font("Arial", '', 7)
        pdf.cell(0, 4, self.footer_text, align='C', ln=True)
        pdf.cell(0, 4, "Software by Zain Zahid", align='C', ln=True)

        pdf.output(filename)
