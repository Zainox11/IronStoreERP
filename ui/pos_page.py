"""
Point-of-Sale page — fast item lookup, cart, checkout.

Improvements:
  - Single fmt_pkr helper for currency
  - Customer matching now uses normalized phone (M3)
  - Bill IDs include a short random suffix (no same-second collision)
  - Tab/Enter navigation tuned for cashier speed
"""
import random
import string
from datetime import datetime
from tkinter import ttk, messagebox, Listbox
import tkinter as tk

import customtkinter as ctk

from config import format_pkr
from logic.bill_manager import BillManager
from logic.sales_manager import SalesManager
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton, GhostButton,
    StyledEntry, safe_float,
)


def make_bill_id(is_return=False):
    """Avoid collisions: HHMMSS + 2-char random suffix [Polish]."""
    prefix = "RET" if is_return else "INV"
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=2))
    return f"{prefix}-{datetime.now().strftime('%H%M%S')}{suffix}"


class POSPage(ctk.CTkFrame):
    def __init__(self, parent, db, user_role="Admin", current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.user_role = user_role
        self.current_user = current_user or {"id": None, "username": "?", "role": user_role}
        self.logic = SalesManager()

        # State
        self.cart = []
        self.customer_prev_bal = 0.0
        self.cust_id = None
        self.riders_map = {}
        self.all_customers = []
        self.all_items = []
        self.is_return_mode = False
        self.sel_id = None
        self.sel_stock = 0
        self.sel_name = ""
        self.sel_type = ""
        self.sel_sp = 0.0
        self.sel_cp = 0.0

        # Layout: left = inventory, right = cart
        self.grid_columnconfigure(0, weight=1, uniform="pos")
        self.grid_columnconfigure(1, weight=1, uniform="pos")
        self.grid_rowconfigure(0, weight=1)

        self._build_left()
        self._build_right()

        self.load_inventory()
        self.load_all_customers()
        self.load_riders()
        self.recalc_totals()

    def set_user(self, current_user):
        """Called when the app switches modes. Keeps POS in sync so the
        discount-limit check and audit log writes use the right identity."""
        if current_user is None:
            return
        self.current_user = current_user
        self.user_role = current_user.get("role", "Cashier")

    def refresh(self):
        """
        Called by main.show_frame() when navigating to POS.
        Reload inventory and customers in case they changed elsewhere.
        Auto-focus the search box for a fast cashier workflow.
        """
        self.load_inventory()
        self.load_all_customers()
        self.load_riders()
        # Defer focus so the widget is mapped before we grab it
        try:
            self.after(50, lambda: self.ent_search.focus_set())
        except Exception:
            pass

    # ===================== LEFT =====================
    def _build_left(self):
        card = Card(self)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(3, weight=1)

        # Mode toggle
        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=14, pady=14)
        bar.grid_columnconfigure(0, weight=1)

        self.btn_mode = SuccessButton(
            bar, text="🟢  SALE MODE",
            command=self.toggle_mode, width=180,
        )
        self.btn_mode.grid(row=0, column=0, sticky="w")

        MutedLabel(bar, text="Double-click an item to add").grid(
            row=0, column=1, sticky="e", padx=8)

        # Search bar
        search_row = ctk.CTkFrame(card, fg_color="transparent")
        search_row.grid(row=1, column=0, sticky="ew", padx=14)
        search_row.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(search_row, text="🔍",
                     font=(Theme.FONT_FAMILY, 14)).grid(row=0, column=0, padx=(0, 6))

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self.filter_inventory)
        self.ent_search = StyledEntry(
            search_row, placeholder_text="Search by name, type, gauge, size...",
            textvariable=self.search_var,
        )
        self.ent_search.grid(row=0, column=1, sticky="ew")

        # Inventory tree
        tree_frame = ctk.CTkFrame(card, fg_color="transparent")
        tree_frame.grid(row=3, column=0, sticky="nsew", padx=14, pady=14)
        tree_frame.grid_rowconfigure(0, weight=1)
        tree_frame.grid_columnconfigure(0, weight=1)

        cols = ("ID", "Name", "Type", "Stock", "Price")
        self.tree_items = ttk.Treeview(
            tree_frame, columns=cols, show="headings", selectmode="browse",
        )
        for c, w, anchor in [
            ("ID", 50, "center"), ("Name", 220, "w"), ("Type", 90, "w"),
            ("Stock", 80, "center"), ("Price", 90, "e"),
        ]:
            self.tree_items.heading(c, text=c)
            self.tree_items.column(c, width=w, anchor=anchor)

        self.tree_items.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(tree_frame, orient="vertical",
                            command=self.tree_items.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree_items.configure(yscrollcommand=sb.set)

        self.tree_items.bind("<<TreeviewSelect>>", self.on_item_select)
        self.tree_items.bind("<Double-1>", lambda e: self.add_to_cart())

        # Add to cart inputs
        input_card = ctk.CTkFrame(card, fg_color=Theme.BG,
                                   corner_radius=10, border_width=1,
                                   border_color=Theme.BORDER)
        input_card.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 14))

        self.lbl_selected = ctk.CTkLabel(
            input_card, text="Select an item from the list above",
            font=Theme.F_BODY, text_color=Theme.TEXT_MUTED,
        )
        self.lbl_selected.pack(pady=(10, 6))

        row = ctk.CTkFrame(input_card, fg_color="transparent")
        row.pack(pady=4)

        ctk.CTkLabel(row, text="Qty", font=Theme.F_SMALL_BOLD,
                     text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
        self.entry_qty = StyledEntry(row, width=90)
        self.entry_qty.pack(side="left", padx=6)
        self.entry_qty.bind("<Return>", lambda e: self.add_to_cart())

        ctk.CTkLabel(row, text="Rate", font=Theme.F_SMALL_BOLD,
                     text_color=Theme.TEXT).pack(side="left", padx=(12, 4))
        self.entry_rate = StyledEntry(row, width=110)
        self.entry_rate.pack(side="left", padx=6)
        self.entry_rate.bind("<Return>", lambda e: self.add_to_cart())

        PrimaryButton(input_card, text="➕  Add to Cart",
                       command=self.add_to_cart, width=200).pack(pady=12)

    # ===================== RIGHT =====================
    def _build_right(self):
        card = Card(self)
        card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(2, weight=1)

        # Customer info
        cust = ctk.CTkFrame(card, fg_color=Theme.BG,
                             corner_radius=10, border_width=1,
                             border_color=Theme.BORDER)
        cust.grid(row=0, column=0, sticky="ew", padx=14, pady=14)
        cust.grid_columnconfigure(0, weight=1)
        cust.grid_columnconfigure(1, weight=1)

        SectionLabel(cust, text="Customer").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=(10, 4))

        self.ent_cust_name = StyledEntry(cust, placeholder_text="Customer name *")
        self.ent_cust_name.grid(row=1, column=0, sticky="ew", padx=(12, 6), pady=4)
        self.ent_cust_name.bind("<KeyRelease>", self.update_suggestions)
        self.ent_cust_name.bind("<FocusOut>", self.hide_suggestions_delayed)

        self.ent_cust_phone = StyledEntry(cust, placeholder_text="Phone (optional)")
        self.ent_cust_phone.grid(row=1, column=1, sticky="ew", padx=(6, 12), pady=4)
        self.ent_cust_phone.bind("<KeyRelease>", self._match_by_phone)

        self.list_suggestions = Listbox(
            self, height=5, width=50,
            font=(Theme.FONT_FAMILY, Theme.F_BODY[1]),
            relief="flat", borderwidth=1, highlightthickness=0,
            background="white", activestyle="none",
            selectbackground=Theme.PRIMARY, selectforeground="white",
        )
        self.list_suggestions.bind("<<ListboxSelect>>", self.fill_selected_customer)

        # Payment mode + rider
        pay_row = ctk.CTkFrame(cust, fg_color="transparent")
        pay_row.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=(8, 12))

        self.combo_pay_mode = ctk.CTkComboBox(
            pay_row, values=["Counter Sale", "Delivery / COD"],
            width=160, state="readonly", command=self.on_mode_change,
            font=Theme.F_BODY, dropdown_font=Theme.F_BODY,
        )
        self.combo_pay_mode.pack(side="left")
        self.combo_pay_mode.set("Counter Sale")

        self.combo_rider = ctk.CTkComboBox(
            pay_row, values=[], width=160, state="disabled",
            font=Theme.F_BODY, dropdown_font=Theme.F_BODY,
        )
        self.combo_rider.pack(side="left", padx=12)
        self.combo_rider.set("Select Rider")

        # Cart toolbar
        cart_head = ctk.CTkFrame(card, fg_color="transparent")
        cart_head.grid(row=1, column=0, sticky="ew", padx=14)
        SectionLabel(cart_head, text="Cart").pack(side="left")
        self.lbl_cart_count = MutedLabel(cart_head, text="0 items")
        self.lbl_cart_count.pack(side="right")

        # Cart
        cart_frame = ctk.CTkFrame(card, fg_color="transparent")
        cart_frame.grid(row=2, column=0, sticky="nsew", padx=14, pady=(4, 8))
        cart_frame.grid_rowconfigure(0, weight=1)
        cart_frame.grid_columnconfigure(0, weight=1)

        cols = ("Item", "Qty", "Rate", "Total")
        self.tree_cart = ttk.Treeview(cart_frame, columns=cols, show="headings", height=8)
        for c, w, anchor in [
            ("Item", 200, "w"), ("Qty", 70, "center"),
            ("Rate", 80, "e"), ("Total", 100, "e"),
        ]:
            self.tree_cart.heading(c, text=c)
            self.tree_cart.column(c, width=w, anchor=anchor)
        self.tree_cart.grid(row=0, column=0, sticky="nsew")
        self.tree_cart.bind("<Double-1>", self.remove_from_cart)
        MutedLabel(card, text="Double-click a row to remove it").grid(
            row=3, column=0, sticky="w", padx=14)

        # Totals card
        totals = ctk.CTkFrame(card, fg_color=Theme.BG,
                               corner_radius=10, border_width=1,
                               border_color=Theme.BORDER)
        totals.grid(row=4, column=0, sticky="ew", padx=14, pady=14)
        totals.grid_columnconfigure(1, weight=1)

        self._add_total_row(totals, 0, "Sub Total", "lbl_bill")
        self._add_total_row(totals, 1, "Old Balance", "lbl_old_bal",
                             color=Theme.WARNING)

        # Discount entry (NEW in v2.3)
        ctk.CTkLabel(totals, text="Discount", font=Theme.F_BODY,
                     text_color=Theme.TEXT).grid(
            row=2, column=0, sticky="w", padx=14, pady=4)
        disc_frame = ctk.CTkFrame(totals, fg_color="transparent")
        disc_frame.grid(row=2, column=1, sticky="e", padx=14, pady=4)
        self.ent_discount = StyledEntry(disc_frame, width=90)
        self.ent_discount.pack(side="left")
        self.ent_discount.bind("<KeyRelease>", self.recalc_totals)
        self.disc_type_var = ctk.StringVar(value="Rs")
        ctk.CTkSegmentedButton(
            disc_frame, values=["Rs", "%"], variable=self.disc_type_var,
            width=70, command=lambda v: self.recalc_totals(),
            selected_color=Theme.PRIMARY,
            selected_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_SMALL,
        ).pack(side="left", padx=(4, 0))

        # Shipping entry
        ctk.CTkLabel(totals, text="Shipping",
                     font=Theme.F_BODY, text_color=Theme.TEXT).grid(
            row=3, column=0, sticky="w", padx=14, pady=4)
        self.ent_shipping = StyledEntry(totals, width=130)
        self.ent_shipping.grid(row=3, column=1, sticky="e", padx=14, pady=4)
        self.ent_shipping.bind("<KeyRelease>", self.recalc_totals)

        # Divider
        ctk.CTkFrame(totals, fg_color=Theme.BORDER, height=1).grid(
            row=4, column=0, columnspan=2, sticky="ew", padx=14, pady=8)

        self._add_total_row(totals, 5, "Grand Total", "lbl_grand",
                             color=Theme.PRIMARY, big=True, bold=True)

        # Paid entry
        ctk.CTkLabel(totals, text="Paid", font=Theme.F_BODY_BOLD,
                     text_color=Theme.TEXT).grid(
            row=6, column=0, sticky="w", padx=14, pady=4)
        self.ent_paid = StyledEntry(totals, width=130)
        self.ent_paid.grid(row=6, column=1, sticky="e", padx=14, pady=4)
        self.ent_paid.bind("<KeyRelease>", self.recalc_totals)

        # Paid Via entry (Bank Transfer / Cash)
        ctk.CTkLabel(totals, text="Paid Via", font=Theme.F_BODY,
                     text_color=Theme.TEXT).grid(
            row=7, column=0, sticky="w", padx=14, pady=4)
        self.combo_paid_via = ctk.CTkComboBox(
            totals, values=["Cash", "Bank Transfer"], width=130, state="readonly",
            font=Theme.F_BODY, dropdown_font=Theme.F_BODY
        )
        self.combo_paid_via.grid(row=7, column=1, sticky="e", padx=14, pady=4)
        self.combo_paid_via.set("Cash")

        # Balance
        ctk.CTkLabel(totals, text="Balance", font=Theme.F_BODY_BOLD,
                     text_color=Theme.TEXT).grid(
            row=8, column=0, sticky="w", padx=14, pady=(8, 12))
        self.lbl_balance = ctk.CTkLabel(
            totals, text="Rs 0",
            font=Theme.F_H2,
            text_color=Theme.SUCCESS,
        )
        self.lbl_balance.grid(row=8, column=1, sticky="e", padx=14, pady=(8, 12))

        # Action buttons
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 14))

        DangerButton(actions, text="🗑  Clear",
                      command=self.clear_all, width=110).pack(side="left")
        SuccessButton(actions, text="🖨  Checkout & Print",
                       command=lambda: self.process_checkout(True),
                       width=200).pack(side="right")
        SecondaryButton(actions, text="💾  Save Only",
                         command=lambda: self.process_checkout(False),
                         width=120).pack(side="right", padx=8)

    def _add_total_row(self, parent, row, label, attr, color=None, big=False, bold=False):
        ctk.CTkLabel(parent, text=label, font=Theme.F_BODY,
                     text_color=Theme.TEXT).grid(
            row=row, column=0, sticky="w", padx=14, pady=4)
        # Choose font: H3-bold for "grand total" rows, body-bold for normal
        if big and bold:
            font = Theme.F_H3
        elif bold:
            font = Theme.F_BODY_BOLD
        else:
            font = Theme.F_BODY
        lbl = ctk.CTkLabel(
            parent, text="Rs 0",
            font=font,
            text_color=color or Theme.TEXT,
        )
        lbl.grid(row=row, column=1, sticky="e", padx=14, pady=4)
        setattr(self, attr, lbl)

    # ===================== LOGIC =====================
    def load_inventory(self):
        for it in self.tree_items.get_children():
            self.tree_items.delete(it)
        self.all_items = self.db.fetch_all_items()
        self.filter_inventory()

    def filter_inventory(self, *args):
        self.sel_id = None
        self.lbl_selected.configure(text="Select an item from the list above",
                                     text_color=Theme.TEXT_MUTED)
        q = self.search_var.get().lower().strip()
        for it in self.tree_items.get_children():
            self.tree_items.delete(it)

        # Barcode shortcut: if the query exactly matches a barcode,
        # auto-select that item and clear the search box for the next scan.
        if q:
            for item in self.all_items:
                bc = (item["barcode"] or "").strip().lower() if "barcode" in item.keys() else ""
                if bc and bc == q:
                    stock = item["stock_weight"] if item["item_type"] == "Iron" else item["stock_qty"]
                    iid = self.tree_items.insert("", "end", values=(
                        item["id"], item["name"], item["item_type"],
                        f"{stock:g}", f"{item['selling_price']:g}",
                    ))
                    self.tree_items.selection_set(iid)
                    self.tree_items.see(iid)
                    self.on_item_select(None)
                    # Move focus to qty entry so next Enter adds it
                    self.search_var.set("")
                    try:
                        self.entry_qty.focus_set()
                    except Exception:
                        pass
                    return

        for item in self.all_items:
            full = f"{item['name']} {item['item_type']} {item['gauge'] or ''} " \
                   f"{item['size'] or ''} {item['category'] or ''}".lower()
            bc = ""
            try:
                bc = (item["barcode"] or "").lower()
            except (KeyError, IndexError):
                pass
            if q in full or (bc and q in bc):
                stock = item["stock_weight"] if item["item_type"] == "Iron" else item["stock_qty"]
                self.tree_items.insert("", "end", values=(
                    item["id"], item["name"], item["item_type"],
                    f"{stock:g}", f"{item['selling_price']:g}",
                ))

    def on_item_select(self, event):
        sel = self.tree_items.selection()
        if not sel:
            return
        item_id = self.tree_items.item(sel)["values"][0]
        full = next((i for i in self.all_items if i["id"] == item_id), None)
        if not full:
            return
        self.sel_id = item_id
        self.sel_name = full["name"]
        self.sel_type = full["item_type"]
        self.sel_sp = float(full["selling_price"] or 0)
        self.sel_cp = float(full["cost_price"] or 0)
        self.sel_stock = full["stock_weight"] if self.sel_type == "Iron" else full["stock_qty"]
        self.lbl_selected.configure(
            text=f"{self.sel_name}   ·   In stock: {self.sel_stock:g}",
            text_color=Theme.TEXT,
        )
        self.entry_rate.delete(0, "end")
        self.entry_rate.insert(0, f"{self.sel_sp:g}")
        self.entry_qty.delete(0, "end")
        self.entry_qty.focus()

    def add_to_cart(self):
        if not self.sel_id:
            return messagebox.showerror("Error", "Please select an item first")
        qty = safe_float(self.entry_qty.get())
        rate = safe_float(self.entry_rate.get())
        if qty <= 0:
            return messagebox.showerror("Error", "Quantity must be greater than 0")
        if not self.is_return_mode and qty > self.sel_stock:
            return messagebox.showerror(
                "Stock Low",
                f"Available: {self.sel_stock}\nRequested: {qty}",
            )
        item_data = self.logic.calculate_line_item(
            self.sel_id, self.sel_name, self.sel_type, qty, rate,
            self.sel_cp, self.is_return_mode,
        )
        self.cart.append(item_data)
        self.update_cart_ui()
        if not self.is_return_mode:
            self.sel_stock -= qty
            self.lbl_selected.configure(
                text=f"{self.sel_name}   ·   In stock: {self.sel_stock:g}"
            )
        self.entry_qty.delete(0, "end")
        self.entry_qty.focus()

    def update_cart_ui(self):
        for it in self.tree_cart.get_children():
            self.tree_cart.delete(it)
        for item in self.cart:
            qty = item["qty"]
            qty_str = f"{int(qty)}" if float(qty).is_integer() else f"{qty:.2f}"
            self.tree_cart.insert("", "end", values=(
                item["name"], qty_str,
                f"{item['rate']:.0f}",
                f"{item['total']:.0f}",
            ))
        self.lbl_cart_count.configure(text=f"{len(self.cart)} items")
        self.recalc_totals()

    def remove_from_cart(self, event):
        sel = self.tree_cart.selection()
        if sel:
            idx = self.tree_cart.index(sel[0])
            removed = self.cart[idx]
            if not self.is_return_mode and removed["id"] == self.sel_id:
                self.sel_stock += abs(removed["qty"])
                self.lbl_selected.configure(
                    text=f"{self.sel_name}   ·   In stock: {self.sel_stock:g}"
                )
            self.cart.pop(idx)
            self.update_cart_ui()

    def _get_discount_amount(self, subtotal):
        """Return the discount in Rs based on the entry + selected mode."""
        try:
            raw = safe_float(self.ent_discount.get())
        except Exception:
            return 0.0
        if raw <= 0:
            return 0.0
        if self.disc_type_var.get() == "%":
            # Percentage of subtotal
            pct = min(raw, 100)
            return subtotal * (pct / 100.0)
        return min(raw, subtotal)  # cap at subtotal

    def recalc_totals(self, *args):
        ship = safe_float(self.ent_shipping.get())
        paid = safe_float(self.ent_paid.get())
        totals = self.logic.calculate_cart_totals(
            self.cart, shipping=ship,
            prev_balance=self.customer_prev_bal, paid=paid,
        )
        # Apply discount: subtract from bill_total, then recompute grand/closing
        subtotal = totals["bill_total"]
        discount = self._get_discount_amount(subtotal)
        new_bill_total = subtotal - discount
        new_grand = new_bill_total + ship
        new_net_payable = new_grand + self.customer_prev_bal
        new_closing = new_net_payable - paid

        totals["discount"] = discount
        totals["bill_total"] = new_bill_total
        totals["grand_total"] = new_grand
        totals["net_payable"] = new_net_payable
        totals["closing_balance"] = new_closing

        # Display subtotal (before discount) for clarity
        self.lbl_bill.configure(text=format_pkr(subtotal - discount))
        self.lbl_old_bal.configure(text=format_pkr(self.customer_prev_bal))
        self.lbl_grand.configure(text=format_pkr(new_grand))
        bal = new_closing
        self.lbl_balance.configure(
            text=format_pkr(bal),
            text_color=Theme.DANGER if bal > 0 else Theme.SUCCESS,
        )
        return totals

    def process_checkout(self, print_copy):
        if not self.cart:
            return messagebox.showerror("Empty Cart", "Add at least one item")
        cname = self.ent_cust_name.get().strip()
        if not cname:
            return messagebox.showerror("Customer Required", "Please enter customer name")

        totals = self.recalc_totals()
        ship = safe_float(self.ent_shipping.get())
        paid = safe_float(self.ent_paid.get())
        discount = totals.get("discount", 0)

        # Check cashier discount limit
        if discount > 0 and self.user_role != "Admin":
            try:
                max_pct = float(self.db.get_setting("max_cashier_discount", "10"))
            except (TypeError, ValueError):
                max_pct = 10
            if max_pct > 0:
                # Calculate the gross subtotal (cart total before discount)
                gross_subtotal = sum(item["total"] for item in self.cart)
                if gross_subtotal > 0:
                    disc_pct = (discount / gross_subtotal) * 100
                    if disc_pct > max_pct + 0.01:
                        return messagebox.showerror(
                            "Discount Too High",
                            f"Discount of {disc_pct:.1f}% exceeds the cashier "
                            f"limit of {max_pct:.0f}%.\n"
                            f"An admin must approve this discount."
                        )

        # Distribute the bill discount proportionally across cart items
        # so each sales row records its share. This keeps profit math clean.
        if discount > 0 and not self.is_return_mode:
            gross_subtotal = sum(item["total"] for item in self.cart if item["total"] > 0)
            if gross_subtotal > 0:
                for item in self.cart:
                    if item["total"] > 0:
                        share = (item["total"] / gross_subtotal) * discount
                        item["discount"] = share
                        # Reduce both total and profit by the share
                        item["total"] = item["total"] - share
                        item["profit"] = (item.get("profit", 0) or 0) - share

        mode = self.combo_pay_mode.get()
        rider_id = self.riders_map.get(self.combo_rider.get()) if mode == "Delivery / COD" else None
        rider_name = self.combo_rider.get() if mode == "Delivery / COD" else None
        if mode == "Delivery / COD" and not rider_id:
            return messagebox.showerror("Rider", "Please select a delivery rider")

        if not self.cust_id:
            self.cust_id, self.customer_prev_bal = self.db.get_or_create_customer(
                cname, self.ent_cust_phone.get().strip()
            )

        bid = make_bill_id(is_return=self.is_return_mode)

        return_act = None
        if self.is_return_mode:
            return_act = "CASH_REFUND" if messagebox.askyesno(
                "Refund Type", "YES = Cash refund (paise wapis)\nNO = Credit to account"
            ) else "LEDGER_CREDIT"

        ok, msg = self.db.process_sale_transaction(
            bid, self.cart, totals["bill_total"], self.cust_id, cname,
            paid, None, ship, rider_id, return_act,
            cashier=self.current_user,
            payment_method=self.combo_paid_via.get()
        )
        if not ok:
            return messagebox.showerror("Save Failed", msg)

        # Audit: every sale/return is logged
        try:
            self.db.log_audit(
                self.current_user,
                "RETURN_PROCESSED" if self.is_return_mode else "SALE_COMPLETED",
                "bill", entity_id=bid,
                new_value=f"Rs {int(totals['bill_total'])}",
                notes=f"Customer: {cname}" + (f", discount Rs {int(discount)}" if discount > 0 else ""),
            )
        except Exception:
            pass

        try:
            bm = BillManager(
                printer_name=self.db.get_setting("printer_name"),
                footer_text=self.db.get_setting("receipt_footer"),
            )
            bm.generate_and_print_bill(
                bill_id=bid, cart_items=self.cart,
                total_amount=totals["bill_total"],
                customer_name=cname, paid_amount=paid,
                prev_balance=self.customer_prev_bal,
                shipping_fee=ship, rider_name=rider_name,
                print_copy=print_copy,
            )
        except Exception as e:
            messagebox.showwarning("Print Issue",
                                    f"Bill saved, but printing failed: {e}")

        messagebox.showinfo("Success", f"Bill {bid} saved")
        self.clear_all(False)
        self.load_inventory()

    # ===================== HELPERS =====================
    def clear_all(self, reset_mode=True):
        self.cart = []
        self.cust_id = None
        self.customer_prev_bal = 0.0
        self.ent_cust_name.delete(0, "end")
        self.ent_cust_phone.delete(0, "end")
        self.ent_shipping.delete(0, "end")
        self.ent_paid.delete(0, "end")
        self.ent_discount.delete(0, "end")
        self.disc_type_var.set("Rs")
        self.combo_pay_mode.set("Counter Sale")
        self.combo_rider.set("Select Rider")
        self.combo_rider.configure(state="disabled")
        self.combo_paid_via.set("Cash")
        self.update_cart_ui()
        if reset_mode and self.is_return_mode:
            self.toggle_mode()

    def toggle_mode(self):
        self.is_return_mode = not self.is_return_mode
        if self.is_return_mode:
            self.btn_mode.configure(text="🔴  RETURN MODE",
                                     fg_color=Theme.DANGER,
                                     hover_color=Theme.DANGER_HOVER)
        else:
            self.btn_mode.configure(text="🟢  SALE MODE",
                                     fg_color=Theme.SUCCESS,
                                     hover_color=Theme.SUCCESS_HOVER)
        self.clear_all(False)

    def on_mode_change(self, value):
        if value == "Delivery / COD":
            self.combo_rider.configure(state="readonly")
            self.ent_paid.delete(0, "end")
            self.ent_paid.insert(0, "0")
        else:
            self.combo_rider.configure(state="disabled")

    def load_all_customers(self):
        self.all_customers = self.db.fetch_customers()

    def load_riders(self):
        riders = self.db.fetch_all_riders()
        self.riders_map = {r["name"]: r["id"] for r in riders}
        self.combo_rider.configure(
            values=list(self.riders_map.keys())
        )

    def update_suggestions(self, event):
        typed = self.ent_cust_name.get().lower()
        if not typed:
            return self.list_suggestions.place_forget()
        matched = [
            f"{c['name']}  ·  {c['phone'] or '—'}"
            for c in self.all_customers
            if typed in (c["name"] or "").lower()
            or typed in (c["phone"] or "")
        ][:8]
        self.list_suggestions.delete(0, tk.END)
        for m in matched:
            self.list_suggestions.insert(tk.END, m)
        if matched:
            x = self.ent_cust_name.winfo_rootx() - self.winfo_rootx()
            y = self.ent_cust_name.winfo_rooty() - self.winfo_rooty() + \
                self.ent_cust_name.winfo_height()
            self.list_suggestions.place(x=x, y=y, width=300)
            self.list_suggestions.lift()
        else:
            self.list_suggestions.place_forget()

    def hide_suggestions_delayed(self, event):
        self.after(220, self.list_suggestions.place_forget)

    def fill_selected_customer(self, event):
        if not self.list_suggestions.curselection():
            return
        data = self.list_suggestions.get(self.list_suggestions.curselection()[0])
        n, _, p = data.partition("  ·  ")
        self.ent_cust_name.delete(0, tk.END)
        self.ent_cust_name.insert(0, n.strip())
        self.ent_cust_phone.delete(0, tk.END)
        if p and p.strip() != "—":
            self.ent_cust_phone.insert(0, p.strip())
        self.list_suggestions.place_forget()
        self.cust_id, self.customer_prev_bal = self.db.get_or_create_customer(
            n.strip(), p.strip() if p.strip() != "—" else ""
        )
        self.recalc_totals()

    def _match_by_phone(self, event):
        """Stub: phone field is informational — actual matching is in get_or_create."""
        pass
