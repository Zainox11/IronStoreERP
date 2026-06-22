"""
Return Popup — search original bill, pick items, process refund.

Improvements:
  - Uses db.fetch_bill_items() (now exists) [C2]
  - Lets user choose Cash Refund vs Ledger Credit [H5]
  - Cash refunds write to cash_ledger so closing cash actually matches.
"""
import random
import string
from datetime import datetime
from tkinter import ttk, messagebox

import customtkinter as ctk

from config import format_pkr
from logic.bill_manager import BillManager
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    WarningButton, StyledEntry, safe_float,
)


def _bill_id():
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=2))
    return f"RET-{datetime.now().strftime('%H%M%S')}{suffix}"


class ReturnPopup(ctk.CTkToplevel):
    def __init__(self, parent, db, on_return_success=None):
        super().__init__(parent)
        self.db = db
        self.on_return_success = on_return_success or (lambda: None)

        self.title("Process Return")
        self.geometry("980x620")
        self.configure(fg_color=Theme.BG)
        self.lift(); self.focus_force(); self.grab_set()

        self.selected_bill_id = None
        self.selected_bill_customer = None
        self.current_bill_items = []

        self.grid_columnconfigure(0, weight=1, uniform="r")
        self.grid_columnconfigure(1, weight=2, uniform="r")
        self.grid_rowconfigure(1, weight=1)

        # Header
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=14, pady=(14, 8))
        HeaderLabel(head, text="Process Return").pack(anchor="w")
        MutedLabel(head,
                    text="Find the original bill, choose items, then process refund").pack(anchor="w")

        self._build_left()
        self._build_right()

    def _build_left(self):
        wrap = Card(self)
        wrap.grid(row=1, column=0, sticky="nsew", padx=(14, 7), pady=(0, 14))
        wrap.grid_rowconfigure(2, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Search Bills").grid(
            row=0, column=0, sticky="w", padx=14, pady=(14, 4))

        bar = ctk.CTkFrame(wrap, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=14)
        self.ent_search = StyledEntry(bar, placeholder_text="Bill ID or customer name...")
        self.ent_search.pack(side="left", fill="x", expand=True)
        self.ent_search.bind("<Return>", self.search_bills)
        SecondaryButton(bar, text="🔍  Search",
                          command=self.search_bills, width=110).pack(side="left", padx=(8, 0))

        cols = ("Bill ID", "Date", "Customer", "Amount")
        self.bill_tree = ttk.Treeview(wrap, columns=cols, show="headings")
        for c, w, anchor in [
            ("Bill ID", 110, "w"), ("Date", 100, "w"),
            ("Customer", 130, "w"), ("Amount", 90, "e"),
        ]:
            self.bill_tree.heading(c, text=c)
            self.bill_tree.column(c, width=w, anchor=anchor)
        self.bill_tree.grid(row=2, column=0, sticky="nsew",
                              padx=14, pady=14)
        self.bill_tree.bind("<<TreeviewSelect>>", self.on_bill_select)

    def _build_right(self):
        wrap = Card(self)
        wrap.grid(row=1, column=1, sticky="nsew", padx=(7, 14), pady=(0, 14))
        wrap.grid_rowconfigure(2, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        self.lbl_sel = ctk.CTkLabel(
            wrap, text="No bill selected",
            font=Theme.F_H3, text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self.lbl_sel.grid(row=0, column=0, sticky="ew", padx=14, pady=14)

        MutedLabel(wrap,
                    text="Hold Ctrl to select multiple items in the table below").grid(
            row=1, column=0, sticky="w", padx=14)

        cols = ("Item", "Qty", "Rate", "Total")
        self.item_tree = ttk.Treeview(wrap, columns=cols, show="headings",
                                       selectmode="extended")
        for c, w, anchor in [
            ("Item", 240, "w"), ("Qty", 70, "center"),
            ("Rate", 100, "e"), ("Total", 110, "e"),
        ]:
            self.item_tree.heading(c, text=c)
            self.item_tree.column(c, width=w, anchor=anchor)
        self.item_tree.grid(row=2, column=0, sticky="nsew",
                              padx=14, pady=(4, 14))

        DangerButton(wrap, text="↩  Process Return",
                       command=self.process_return, width=240).grid(
            row=3, column=0, padx=14, pady=(0, 14))

    def search_bills(self, event=None):
        q = self.ent_search.get().strip()
        for it in self.bill_tree.get_children():
            self.bill_tree.delete(it)
        if not q:
            return
        try:
            with self.db.get_connection() as conn:
                rows = conn.execute("""
                    SELECT bill_id, MIN(date_time) AS dt,
                           MAX(customer_name) AS cust,
                           SUM(total_amount) AS total
                    FROM sales
                    WHERE is_return = 0
                      AND (bill_id LIKE ? OR customer_name LIKE ?)
                    GROUP BY bill_id
                    ORDER BY dt DESC LIMIT 200
                """, (f"%{q}%", f"%{q}%")).fetchall()
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        for r in rows:
            self.bill_tree.insert("", "end", values=(
                r["bill_id"], (r["dt"] or "")[:10],
                r["cust"] or "—", format_pkr(r["total"] or 0),
            ))

    def on_bill_select(self, event):
        sel = self.bill_tree.selection()
        if not sel:
            return
        vals = self.bill_tree.item(sel[0])["values"]
        self.selected_bill_id = vals[0]
        self.selected_bill_customer = vals[2]
        self.lbl_sel.configure(
            text=f"Bill {vals[0]}   ·   {vals[2]}",
            text_color=Theme.TEXT,
        )

        for it in self.item_tree.get_children():
            self.item_tree.delete(it)

        try:
            items = self.db.fetch_bill_items(self.selected_bill_id)
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        self.current_bill_items = items
        for it in items:
            # (name, qty, rate, total, type, profit)
            qty = float(it[1])
            qty_str = f"{int(qty)}" if qty.is_integer() else f"{qty:.2f}"
            self.item_tree.insert("", "end", values=(
                it[0], qty_str,
                format_pkr(it[2]), format_pkr(it[3]),
            ))

    def process_return(self):
        if not self.selected_bill_id:
            return messagebox.showwarning("Select Bill", "Please select a bill first")
        selected_rows = self.item_tree.selection()
        if not selected_rows:
            return messagebox.showwarning("Select Items", "Pick at least one item to return")

        return_cart = []
        total_refund = 0

        for sel in selected_rows:
            idx = self.item_tree.index(sel)
            if idx >= len(self.current_bill_items):
                continue
            orig = self.current_bill_items[idx]
            # orig = (name, qty, rate, total, item_type, profit)
            name, orig_qty, rate, _total, itype, profit = orig

            qty_str = ctk.CTkInputDialog(
                text=f"Return qty for '{name}'\n(Max: {orig_qty})",
                title="Return Qty",
            ).get_input()
            try:
                ret_qty = float(qty_str)
            except (ValueError, TypeError):
                return
            if ret_qty <= 0 or ret_qty > float(orig_qty):
                return messagebox.showerror("Error", "Invalid quantity")

            refund_amt = ret_qty * float(rate)
            unit_prof = (float(profit) / float(orig_qty)) if float(orig_qty) > 0 else 0

            item_id = self._get_item_id_by_name(name)
            return_cart.append({
                "id": item_id,
                "name": f"[RET] {name}",
                "type": itype,
                "qty": ret_qty,
                "total": -refund_amt,
                "profit": -(unit_prof * ret_qty),
                "is_return": True,
            })
            total_refund += refund_amt

        if not return_cart:
            return

        # Ask refund type (H5)
        is_cash = messagebox.askyesno(
            "Refund Type",
            f"Refund Rs {int(total_refund):,}\n\n"
            "YES = Cash refund (paid back now)\n"
            "NO = Credit to customer's account",
        )
        return_action = "CASH_REFUND" if is_cash else "LEDGER_CREDIT"

        new_bill = _bill_id()
        cust_id, prev_bal = self.db.get_or_create_customer(
            self.selected_bill_customer, ""
        )

        ok, msg = self.db.process_sale_transaction(
            new_bill, return_cart, -total_refund,
            cust_id, self.selected_bill_customer, 0,
            None, 0, None, return_action,
        )

        if not ok:
            return messagebox.showerror("Error", msg)

        # Print refund slip
        try:
            bm = BillManager(
                printer_name=self.db.get_setting("printer_name"),
                footer_text=self.db.get_setting("receipt_footer"),
            )
            bm.generate_and_print_bill(
                bill_id=new_bill, cart_items=return_cart,
                total_amount=-total_refund,
                customer_name=self.selected_bill_customer,
                paid_amount=0, prev_balance=prev_bal,
            )
        except Exception:
            pass

        messagebox.showinfo("Success", "Return processed")
        self.on_return_success()
        self.destroy()

    def _get_item_id_by_name(self, name):
        try:
            row = self.db.execute_query(
                "SELECT id FROM inventory WHERE name=? LIMIT 1",
                (name,), fetch_one=True
            )
            return row["id"] if row else None
        except Exception:
            return None
