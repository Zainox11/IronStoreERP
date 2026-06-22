"""Customers list with search and add."""
import customtkinter as ctk
from tkinter import ttk, messagebox

from config import format_pkr
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel,
    PrimaryButton, SecondaryButton, SuccessButton, StyledEntry,
)


class CustomersPage(ctk.CTkFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.all_customers = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header + toolbar
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        head.grid_columnconfigure(1, weight=1)

        HeaderLabel(head, text="Customers").grid(row=0, column=0, sticky="w")

        toolbar = ctk.CTkFrame(head, fg_color="transparent")
        toolbar.grid(row=0, column=1, sticky="e")

        ctk.CTkLabel(toolbar, text="🔍",
                      font=(Theme.FONT_FAMILY, 14)).pack(side="left", padx=(0, 4))
        self.ent_search = StyledEntry(toolbar, width=240,
                                        placeholder_text="Name or phone...")
        self.ent_search.pack(side="left")
        self.ent_search.bind("<KeyRelease>", self._filter_customers)

        SecondaryButton(toolbar, text="↻  Refresh",
                          command=self.load_customers, width=110).pack(side="left", padx=8)
        SuccessButton(toolbar, text="➕  Add Customer",
                       command=self._add_popup, width=160).pack(side="left")

        # Table
        wrap = Card(self)
        wrap.grid(row=1, column=0, sticky="nsew")
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        cols = ("ID", "Name", "Phone", "Address", "Balance")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings")
        for c, w, anchor in [
            ("ID", 50, "center"),
            ("Name", 260, "w"),
            ("Phone", 140, "w"),
            ("Address", 280, "w"),
            ("Balance", 140, "e"),
        ]:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor)
        self.tree.tag_configure("red", foreground=Theme.DANGER)
        self.tree.tag_configure("green", foreground=Theme.SUCCESS)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=14, pady=14)

        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns", padx=(0, 14), pady=14)
        self.tree.configure(yscrollcommand=sb.set)

        self.load_customers()

    def load_customers(self):
        for it in self.tree.get_children():
            self.tree.delete(it)
        try:
            self.all_customers = self.db.fetch_customers()
        except Exception as e:
            messagebox.showerror("Database Error", str(e))
            self.all_customers = []
            return
        self._render(self.all_customers)

    def _filter_customers(self, event=None):
        q = self.ent_search.get().lower()
        if not q:
            self._render(self.all_customers)
            return
        filtered = [c for c in self.all_customers
                    if q in (c["name"] or "").lower()
                    or q in (c["phone"] or "")]
        self._render(filtered)

    def _render(self, rows):
        for it in self.tree.get_children():
            self.tree.delete(it)
        for c in rows:
            bal = c["current_balance"] or 0
            tag = "red" if bal > 0 else "green"
            self.tree.insert("", "end", values=(
                c["id"], c["name"], c["phone"] or "—",
                c["address"] or "—",
                format_pkr(bal),
            ), tags=(tag,))

    def _add_popup(self):
        win = ctk.CTkToplevel(self)
        win.title("Add Customer")
        win.geometry("420x360")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Add New Customer",
                      font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(18, 14))

        ent_name = StyledEntry(card, placeholder_text="Customer name *")
        ent_name.pack(fill="x", padx=22, pady=4)
        ent_phone = StyledEntry(card, placeholder_text="Phone number")
        ent_phone.pack(fill="x", padx=22, pady=4)
        ent_addr = StyledEntry(card, placeholder_text="Address (optional)")
        ent_addr.pack(fill="x", padx=22, pady=4)

        def save():
            name = ent_name.get().strip()
            if not name:
                messagebox.showerror("Error", "Name is required", parent=win)
                return
            try:
                self.db.get_or_create_customer(
                    name, ent_phone.get().strip(), ent_addr.get().strip()
                )
                messagebox.showinfo("Success", "Customer added", parent=win)
                self.load_customers()
                win.destroy()
            except Exception as e:
                messagebox.showerror("Error", str(e), parent=win)

        SuccessButton(card, text="Save Customer",
                       command=save, width=220).pack(pady=18)
        ent_name.focus()
