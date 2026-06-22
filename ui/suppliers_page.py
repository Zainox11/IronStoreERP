"""Suppliers — list, ledger, items by supplier, adjust balance."""
import customtkinter as ctk
from tkinter import ttk, messagebox

from config import format_pkr
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    WarningButton, StyledEntry, safe_float,
)


class SuppliersPage(ctk.CTkFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.sel_id = None
        self.sel_name = ""

        self.grid_columnconfigure(0, weight=1, uniform="sup")
        self.grid_columnconfigure(1, weight=2, uniform="sup")
        self.grid_rowconfigure(1, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))
        HeaderLabel(header, text="Suppliers").pack(anchor="w")
        MutedLabel(header,
                    text="Manage your purchase sources and outstanding balances").pack(anchor="w")

        self._build_left()
        self._build_right()
        self.load_suppliers()

    def _build_left(self):
        wrap = Card(self)
        wrap.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        wrap.grid_rowconfigure(2, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Supplier List").grid(
            row=0, column=0, sticky="w", padx=14, pady=(14, 4))

        bar = ctk.CTkFrame(wrap, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", padx=14)
        SecondaryButton(bar, text="↻  Refresh",
                          command=self.load_suppliers, width=110).pack(side="left")
        SuccessButton(bar, text="➕  Add",
                       command=self._add_supplier_popup, width=110).pack(side="left", padx=8)

        cols = ("ID", "Name", "Phone", "Balance")
        self.sup_tree = ttk.Treeview(wrap, columns=cols, show="headings")
        for c, w, anchor in [
            ("ID", 50, "center"), ("Name", 180, "w"),
            ("Phone", 120, "w"), ("Balance", 120, "e"),
        ]:
            self.sup_tree.heading(c, text=c)
            self.sup_tree.column(c, width=w, anchor=anchor)
        self.sup_tree.tag_configure("red", foreground=Theme.DANGER)
        self.sup_tree.grid(row=2, column=0, sticky="nsew",
                             padx=14, pady=(8, 14))
        self.sup_tree.bind("<<TreeviewSelect>>", self._on_select)

    def _build_right(self):
        wrap = Card(self)
        wrap.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        wrap.grid_rowconfigure(2, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        self.lbl_sel = ctk.CTkLabel(
            wrap, text="Select a supplier from the list",
            font=Theme.F_H3, text_color=Theme.TEXT_MUTED,
        )
        self.lbl_sel.grid(row=0, column=0, sticky="w", padx=14, pady=(14, 4))

        # Adjustment row
        adj = ctk.CTkFrame(wrap, fg_color=Theme.BG,
                            corner_radius=10, border_width=1,
                            border_color=Theme.BORDER)
        adj.grid(row=1, column=0, sticky="ew", padx=14, pady=8)

        SectionLabel(adj, "Adjust Balance").grid(
            row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(10, 4))

        self.ent_amount = StyledEntry(adj, placeholder_text="Amount")
        self.ent_amount.grid(row=1, column=0, padx=(12, 6), pady=(0, 12), sticky="ew")

        self.ent_desc = StyledEntry(adj, placeholder_text="Description")
        self.ent_desc.grid(row=1, column=1, padx=6, pady=(0, 12), sticky="ew")

        WarningButton(adj, text="↑  Bill (+)",
                       command=lambda: self._adjust("bill"), width=110).grid(
            row=1, column=2, padx=6, pady=(0, 12))

        SuccessButton(adj, text="↓  Payment (−)",
                       command=lambda: self._adjust("payment"), width=130).grid(
            row=1, column=3, padx=(6, 12), pady=(0, 12))

        adj.grid_columnconfigure(0, weight=1)
        adj.grid_columnconfigure(1, weight=2)

        # Tabbed view: Ledger / Items
        self.tabs = ctk.CTkTabview(
            wrap, fg_color=Theme.BG_PANEL,
            segmented_button_fg_color=Theme.BG,
            segmented_button_selected_color=Theme.PRIMARY,
            segmented_button_selected_hover_color=Theme.PRIMARY_HOVER,
            text_color=Theme.TEXT,
        )
        self.tabs.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 14))

        ledger_tab = self.tabs.add("Ledger")
        items_tab = self.tabs.add("Items Supplied")

        cols = ("Date", "Description", "Debit", "Credit", "Balance")
        self.led_tree = ttk.Treeview(ledger_tab, columns=cols, show="headings")
        for c, w, anchor in [
            ("Date", 140, "w"), ("Description", 220, "w"),
            ("Debit", 100, "e"), ("Credit", 100, "e"), ("Balance", 110, "e"),
        ]:
            self.led_tree.heading(c, text=c)
            self.led_tree.column(c, width=w, anchor=anchor)
        self.led_tree.pack(fill="both", expand=True, pady=4)

        DangerButton(ledger_tab, text="🗑  Clear Balance & History",
                       command=self._clear_balance, width=240).pack(pady=8)

        cols2 = ("ID", "Name", "Stock", "Cost", "Sell")
        self.items_tree = ttk.Treeview(items_tab, columns=cols2, show="headings")
        for c, w, anchor in [
            ("ID", 50, "center"), ("Name", 220, "w"),
            ("Stock", 80, "center"), ("Cost", 90, "e"), ("Sell", 90, "e"),
        ]:
            self.items_tree.heading(c, text=c)
            self.items_tree.column(c, width=w, anchor=anchor)
        self.items_tree.pack(fill="both", expand=True, pady=4)

    # ---- Data ----
    def load_suppliers(self):
        self.sel_id = None
        for it in self.sup_tree.get_children():
            self.sup_tree.delete(it)
        for it in self.led_tree.get_children():
            self.led_tree.delete(it)
        for it in self.items_tree.get_children():
            self.items_tree.delete(it)

        for r in self.db.fetch_supplier_details():
            bal = r["balance"] or 0
            self.sup_tree.insert("", "end", values=(
                r["id"], r["name"], r["phone"] or "—", format_pkr(bal),
            ), tags=("red" if bal > 0 else "",))

        self.lbl_sel.configure(text="Select a supplier from the list",
                                text_color=Theme.TEXT_MUTED)

    def _on_select(self, event):
        sel = self.sup_tree.selection()
        if not sel:
            return
        vals = self.sup_tree.item(sel)["values"]
        self.sel_id = vals[0]
        self.sel_name = vals[1]
        self.lbl_sel.configure(
            text=f"{vals[1]}   ·   {vals[2]}",
            text_color=Theme.TEXT,
        )

        # Ledger
        for it in self.led_tree.get_children():
            self.led_tree.delete(it)
        for row in self.db.fetch_supplier_ledger(self.sel_id):
            self.led_tree.insert("", "end", values=(
                row["date_time"], row["description"],
                format_pkr(row["debit"] or 0),
                format_pkr(row["credit"] or 0),
                format_pkr(row["balance"] or 0),
            ))

        # Items
        for it in self.items_tree.get_children():
            self.items_tree.delete(it)
        for row in self.db.fetch_items_by_supplier(self.sel_name):
            stock = row["stock_weight"] if row["item_type"] == "Iron" else row["stock_qty"]
            self.items_tree.insert("", "end", values=(
                row["id"], row["name"], f"{stock:g}",
                format_pkr(row["cost_price"] or 0),
                format_pkr(row["selling_price"] or 0),
            ))

    def _adjust(self, trans_type):
        if not self.sel_id:
            return messagebox.showerror("Error", "Select a supplier first")
        amount = safe_float(self.ent_amount.get())
        desc = self.ent_desc.get().strip()
        if amount <= 0 or not desc:
            return messagebox.showerror("Error", "Amount and description are required")
        try:
            ok, msg = self.db.adjust_supplier_balance(self.sel_id, amount, trans_type, desc)
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))
        if ok:
            messagebox.showinfo("Success", msg)
            self.ent_amount.delete(0, "end")
            self.ent_desc.delete(0, "end")
            self.load_suppliers()
        else:
            messagebox.showerror("Error", msg)

    def _clear_balance(self):
        if not self.sel_id:
            return
        if messagebox.askyesno("Confirm", "Clear balance and ledger history?"):
            self.db.clear_supplier_balance(self.sel_id)
            self.load_suppliers()

    def _add_supplier_popup(self):
        win = ctk.CTkToplevel(self)
        win.title("Add Supplier")
        win.geometry("400x300")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        ctk.CTkLabel(card, text="Add New Supplier",
                      font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(18, 14))

        ent_name = StyledEntry(card, placeholder_text="Supplier name *")
        ent_name.pack(fill="x", padx=22, pady=4)
        ent_phone = StyledEntry(card, placeholder_text="Phone")
        ent_phone.pack(fill="x", padx=22, pady=4)

        def save():
            name = ent_name.get().strip()
            if not name:
                return messagebox.showerror("Error", "Name required", parent=win)
            self.db.check_and_add_supplier(name, ent_phone.get().strip())
            messagebox.showinfo("Success", "Supplier added", parent=win)
            self.load_suppliers()
            win.destroy()

        SuccessButton(card, text="Save", command=save, width=220).pack(pady=20)
        ent_name.focus()
