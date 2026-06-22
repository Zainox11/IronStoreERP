"""
Rate Updates page — bulk + smart rate adjustments.

Improvements:
  - Hardware smart update now uses item_id (dropdown of matches) instead of
    a free-text LIKE %name% query that could silently update the wrong row [M4].
"""
import customtkinter as ctk
from tkinter import messagebox, ttk

from config import format_pkr
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, WarningButton,
    StyledEntry, safe_float,
)


class FormulasPage(ctk.CTkScrollableFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.hw_matches = []  # current dropdown options

        # Header
        HeaderLabel(self, text="Rate Updates").pack(anchor="w")
        MutedLabel(self,
                   text="Bulk rate changes & cost-price smart updates").pack(anchor="w")

        # Two-column container
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.pack(fill="x", pady=14)
        wrap.grid_columnconfigure(0, weight=1, uniform="f")
        wrap.grid_columnconfigure(1, weight=1, uniform="f")

        self._build_pipe_section(wrap, 0)
        self._build_iron_section(wrap, 1)

        self._build_hardware_smart(self)

    # ---------- Pipe bulk rate update ----------
    def _build_pipe_section(self, parent, col):
        card = Card(parent)
        card.grid(row=0, column=col, sticky="nsew", padx=(0, 8))
        SectionLabel(card, "Pipe Bulk Rate Update").pack(
            anchor="w", padx=14, pady=(14, 4))
        MutedLabel(card,
                    "Updates all pipes of the chosen gauge.").pack(
            anchor="w", padx=14, pady=(0, 8))

        self.pipe_gauge = StyledEntry(card, placeholder_text="Gauge (e.g. 18)")
        self.pipe_gauge.pack(fill="x", padx=14, pady=4)

        self.pipe_rate = StyledEntry(card, placeholder_text="New rate per foot (cost)")
        self.pipe_rate.pack(fill="x", padx=14, pady=4)

        self.pipe_margin = StyledEntry(card, placeholder_text="Profit margin %")
        self.pipe_margin.pack(fill="x", padx=14, pady=4)

        PrimaryButton(card, text="Apply Pipe Rate Update",
                      command=self._update_pipe_rate, width=240).pack(
            padx=14, pady=(10, 14))

    def _update_pipe_rate(self):
        gauge = self.pipe_gauge.get().strip()
        rate = safe_float(self.pipe_rate.get())
        margin = safe_float(self.pipe_margin.get())
        if not gauge or rate <= 0:
            return messagebox.showerror("Error", "Gauge and rate are required")
        try:
            rows = self.db.execute_query(
                "SELECT id, size FROM inventory "
                "WHERE item_type IN ('Pipe','Round Pipe','Prime Pipe') AND gauge=?",
                (gauge,), fetch_all=True
            ) or []
            count = 0
            for r in rows:
                # Assume standard 20-foot pipe if size empty
                length = safe_float(r["size"]) or 20
                cp = rate * length
                sp = cp * (1 + margin / 100)
                self.db.execute_query(
                    "UPDATE inventory SET cost_price=?, selling_price=? WHERE id=?",
                    (round(cp, 2), round(sp, 2), r["id"])
                )
                count += 1
            messagebox.showinfo("Done", f"Updated {count} pipe(s) for gauge {gauge}")
        except Exception as e:
            messagebox.showerror("DB Error", str(e))

    # ---------- Iron bulk rate update ----------
    def _build_iron_section(self, parent, col):
        card = Card(parent)
        card.grid(row=0, column=col, sticky="nsew", padx=(8, 0))
        SectionLabel(card, "Iron Bulk Rate Update").pack(
            anchor="w", padx=14, pady=(14, 4))
        MutedLabel(card,
                    "Updates all Iron items at once.").pack(
            anchor="w", padx=14, pady=(0, 8))

        self.iron_cp = StyledEntry(card, placeholder_text="New cost per kg")
        self.iron_cp.pack(fill="x", padx=14, pady=4)

        self.iron_sp = StyledEntry(card, placeholder_text="New sale per kg")
        self.iron_sp.pack(fill="x", padx=14, pady=4)

        WarningButton(card, text="Apply Iron Rate Update",
                       command=self._update_iron_rate, width=240).pack(
            padx=14, pady=(10, 14))

    def _update_iron_rate(self):
        cp = safe_float(self.iron_cp.get())
        sp = safe_float(self.iron_sp.get())
        if cp <= 0 or sp <= 0:
            return messagebox.showerror("Error", "Both rates must be > 0")
        if not messagebox.askyesno("Confirm",
                                    "Update cost/sale for ALL Iron items?"):
            return
        try:
            self.db.execute_query(
                "UPDATE inventory SET cost_price=?, selling_price=? WHERE item_type='Iron'",
                (cp, sp)
            )
            messagebox.showinfo("Done", "Iron rates updated")
        except Exception as e:
            messagebox.showerror("DB Error", str(e))

    # ---------- Hardware smart update (item_id based) [M4] ----------
    def _build_hardware_smart(self, parent):
        card = Card(parent)
        card.pack(fill="x", pady=(0, 14))
        SectionLabel(card, "Hardware — Smart Cost Update").pack(
            anchor="w", padx=14, pady=(14, 4))
        MutedLabel(
            card,
            text="Updates cost price for a specific item; selling price scales "
                 "to keep the existing margin.",
        ).pack(anchor="w", padx=14, pady=(0, 8))

        row1 = ctk.CTkFrame(card, fg_color="transparent")
        row1.pack(fill="x", padx=14)

        self.hw_search = StyledEntry(row1, placeholder_text="Search hardware item name...")
        self.hw_search.pack(side="left", fill="x", expand=True)
        self.hw_search.bind("<KeyRelease>", self._refresh_hw_options)

        SecondaryButton(row1, text="🔍  Find",
                          command=self._refresh_hw_options, width=110).pack(
            side="left", padx=(8, 0))

        self.hw_option_var = ctk.StringVar(value="No matches yet — type a name above")
        self.hw_dropdown = ctk.CTkOptionMenu(
            card, variable=self.hw_option_var, values=[" "],
            width=520,
            fg_color=Theme.PRIMARY, button_color=Theme.PRIMARY,
            button_hover_color=Theme.PRIMARY_HOVER,
        )
        self.hw_dropdown.pack(padx=14, pady=(10, 4), anchor="w")

        self.hw_new_cp = StyledEntry(card, placeholder_text="New cost price")
        self.hw_new_cp.pack(fill="x", padx=14, pady=4)

        PrimaryButton(card, text="Apply Smart Update",
                      command=self._apply_hw_smart, width=240).pack(
            padx=14, pady=(10, 14), anchor="w")

    def _refresh_hw_options(self, event=None):
        query = self.hw_search.get().strip()
        if not query:
            self.hw_matches = []
            self.hw_option_var.set("Type a name to search")
            self.hw_dropdown.configure(values=[" "])
            return
        try:
            self.hw_matches = self.db.search_hardware_items(query)
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        if not self.hw_matches:
            self.hw_option_var.set(f"No hardware items match '{query}'")
            self.hw_dropdown.configure(values=[" "])
            return

        labels = [
            f"#{r['id']}  ·  {r['name']}  ·  "
            f"CP {format_pkr(r['cost_price'] or 0)}  ·  "
            f"SP {format_pkr(r['selling_price'] or 0)}"
            for r in self.hw_matches
        ]
        self.hw_dropdown.configure(values=labels)
        self.hw_option_var.set(labels[0])

    def _apply_hw_smart(self):
        label = self.hw_option_var.get()
        if not self.hw_matches or not label.startswith("#"):
            return messagebox.showerror("Error", "Pick a matching item from the dropdown first")

        # parse "#<id>  ·  ..."
        try:
            item_id = int(label.split(" ", 1)[0].lstrip("#"))
        except ValueError:
            return messagebox.showerror("Error", "Could not read selected item")

        new_cp = safe_float(self.hw_new_cp.get())
        if new_cp <= 0:
            return messagebox.showerror("Error", "New cost must be > 0")

        ok, result = self.db.update_item_smart_cp(item_id, new_cp)
        if ok:
            messagebox.showinfo(
                "Updated",
                f"Cost updated.\nSelling price auto-adjusted to keep margin "
                f"→ Rs {result:.2f}"
            )
            self.hw_new_cp.delete(0, "end")
            self._refresh_hw_options()
        else:
            messagebox.showerror("Error", str(result))
