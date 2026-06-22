"""
Expenses — record and track every Rs you spend running the shop.

Categories are seeded (Rent, Electricity, Salary, Fuel, etc.) but the
admin can add more.

When an expense is paid by Cash, it automatically writes a row to
cash_ledger so the Cash Day Book stays accurate.
"""
from datetime import datetime, timedelta
from tkinter import ttk, messagebox
import customtkinter as ctk

try:
    from tkcalendar import DateEntry
    HAS_CAL = True
except ImportError:
    HAS_CAL = False

from config import format_pkr
from ui.components import (
    Theme, Card, KPICard, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    StyledEntry, safe_float, _ResponsiveConfig,
)


class ExpensesPage(ctk.CTkFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # ---- Header ----
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Expenses").pack(anchor="w")
        MutedLabel(head, text="Daily expense tracking — rent, salary, electricity, etc.").pack(anchor="w")

        # ---- KPI cards ----
        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for c in range(3):
            kpi.grid_columnconfigure(c, weight=1, uniform="exk")

        self.card_today = KPICard(kpi, "Today's Expenses", value="Rs 0",
                                    color=Theme.DANGER, sublabel="Spent today")
        self.card_today.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.card_month = KPICard(kpi, "This Month", value="Rs 0",
                                    color=Theme.WARNING, sublabel="Month-to-date")
        self.card_month.grid(row=0, column=1, sticky="ew", padx=6)
        self.card_filtered = KPICard(kpi, "Filtered Total", value="Rs 0",
                                      color=Theme.PRIMARY,
                                      sublabel="Sum of rows below")
        self.card_filtered.grid(row=0, column=2, sticky="ew", padx=(6, 0))

        # ---- Filter + Add bar ----
        bar = Card(self)
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        inner = ctk.CTkFrame(bar, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=14)

        ctk.CTkLabel(inner, text="From:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
        if HAS_CAL:
            self.ent_from = DateEntry(inner, width=12, date_pattern="yyyy-mm-dd",
                                       font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            try:
                self.ent_from.set_date(datetime.now().replace(day=1).date())
            except Exception:
                pass
            self.ent_from.bind("<<DateEntrySelected>>", lambda e: self.refresh())
        else:
            self.ent_from = StyledEntry(inner, placeholder_text="YYYY-MM-DD", width=140)
            self.ent_from.insert(0, datetime.now().strftime("%Y-%m-01"))
        self.ent_from.pack(side="left", padx=4)

        ctk.CTkLabel(inner, text="To:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(10, 4))
        if HAS_CAL:
            self.ent_to = DateEntry(inner, width=12, date_pattern="yyyy-mm-dd",
                                     font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            self.ent_to.bind("<<DateEntrySelected>>", lambda e: self.refresh())
        else:
            self.ent_to = StyledEntry(inner, placeholder_text="YYYY-MM-DD", width=140)
            self.ent_to.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.ent_to.pack(side="left", padx=4)

        ctk.CTkLabel(inner, text="Category:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(14, 4))

        self.cat_var = ctk.StringVar(value="All Categories")
        self.cat_menu = ctk.CTkOptionMenu(
            inner, variable=self.cat_var, values=["All Categories"],
            command=lambda v: self.refresh(),
            fg_color=Theme.PRIMARY, button_color=Theme.PRIMARY,
            button_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_BODY,
        )
        self.cat_menu.pack(side="left", padx=4)

        SecondaryButton(inner, text="↻  Refresh",
                          command=self.refresh, width=110).pack(side="left", padx=8)

        SuccessButton(inner, text="➕  Add Expense",
                       command=self._add_popup, width=160).pack(side="right")
        SecondaryButton(inner, text="📁  Manage Categories",
                          command=self._categories_popup, width=180).pack(side="right", padx=8)

        # ---- Table ----
        wrap = Card(self)
        wrap.grid(row=3, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Expense Entries").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Date", "Category", "Description", "Paid By", "Amount", "User")
        widths = (130, 140, 280, 90, 110, 100) if not _ResponsiveConfig.is_compact \
                  else (110, 110, 220, 80, 100, 90)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            anchor = "w" if c in ("Date", "Category", "Description") else (
                "center" if c in ("Paid By", "User") else "e")
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=70)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<Delete>", lambda e: self._delete_selected())

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        # Bottom actions
        bot = ctk.CTkFrame(self, fg_color="transparent")
        bot.grid(row=4, column=0, sticky="ew", pady=10)
        DangerButton(bot, text="🗑  Delete Selected",
                       command=self._delete_selected, width=180).pack(side="right")
        MutedLabel(bot, text="Hint: Delete key also removes the selected row").pack(side="left")

        self._categories = []
        self.refresh()

    # ============= LIFECYCLE =============
    def refresh(self):
        # Reload categories
        self._categories = self.db.fetch_expense_categories()
        self.cat_menu.configure(
            values=["All Categories"] + [c["name"] for c in self._categories]
        )
        if self.cat_var.get() != "All Categories" and \
           self.cat_var.get() not in [c["name"] for c in self._categories]:
            self.cat_var.set("All Categories")

        d_from = self._date(self.ent_from)
        d_to = self._date(self.ent_to)

        cat_id = None
        if self.cat_var.get() != "All Categories":
            match = next((c for c in self._categories
                           if c["name"] == self.cat_var.get()), None)
            if match:
                cat_id = match["id"]

        rows = self.db.fetch_expenses(date_from=d_from, date_to=d_to,
                                       category_id=cat_id)
        for it in self.tree.get_children():
            self.tree.delete(it)
        total = 0.0
        for r in rows:
            amt = float(r["amount"] or 0)
            total += amt
            self.tree.insert("", "end", iid=str(r["id"]), values=(
                (r["date_time"] or "")[:16],
                r["category_name"] or "—",
                r["description"] or "",
                r["paid_by"] or "—",
                format_pkr(amt),
                r["user_id"] or "—",
            ))
        self.card_filtered.set_value(format_pkr(total))

        # Today / month
        today = datetime.now().strftime("%Y-%m-%d")
        month_start = datetime.now().strftime("%Y-%m-01")
        try:
            today_rows = self.db.fetch_expenses(date_from=today, date_to=today)
            month_rows = self.db.fetch_expenses(date_from=month_start, date_to=today)
            self.card_today.set_value(format_pkr(
                sum(float(r["amount"] or 0) for r in today_rows)
            ))
            self.card_month.set_value(format_pkr(
                sum(float(r["amount"] or 0) for r in month_rows)
            ))
        except Exception:
            pass

    def _date(self, widget):
        if HAS_CAL:
            try:
                raw = widget.get().strip()
                if not raw:
                    return None
                return widget.get_date().strftime("%Y-%m-%d")
            except Exception:
                return None
        txt = widget.get().strip()
        return txt if txt else None

    # ============= ADD POPUP =============
    def _add_popup(self):
        if not self._categories:
            self._categories = self.db.fetch_expense_categories()
        if not self._categories:
            return messagebox.showerror("No Categories",
                                          "Please add at least one expense category first.")

        win = ctk.CTkToplevel(self)
        win.title("Add Expense")
        win.geometry("480x440")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Add Expense", font=Theme.F_H2,
                      text_color=Theme.TEXT).pack(pady=(18, 12))

        ctk.CTkLabel(card, text="Category", font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24)
        cat_var = ctk.StringVar(value=self._categories[0]["name"])
        ctk.CTkOptionMenu(
            card, variable=cat_var,
            values=[c["name"] for c in self._categories],
            fg_color=Theme.PRIMARY, button_color=Theme.PRIMARY,
            button_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_BODY,
        ).pack(fill="x", padx=24, pady=(2, 8))

        ctk.CTkLabel(card, text="Amount", font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24)
        ent_amt = StyledEntry(card, placeholder_text="Amount in Rs")
        ent_amt.pack(fill="x", padx=24, pady=(2, 8))

        ctk.CTkLabel(card, text="Description (optional)",
                      font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24)
        ent_desc = StyledEntry(card, placeholder_text="e.g. KE March bill")
        ent_desc.pack(fill="x", padx=24, pady=(2, 8))

        ctk.CTkLabel(card, text="Paid By", font=Theme.F_BODY_BOLD,
                      text_color=Theme.TEXT, anchor="w").pack(fill="x", padx=24)
        pay_var = ctk.StringVar(value="Cash")
        ctk.CTkOptionMenu(
            card, variable=pay_var,
            values=["Cash", "Bank Transfer", "Cheque", "Other"],
            fg_color=Theme.PRIMARY, button_color=Theme.PRIMARY,
            button_hover_color=Theme.PRIMARY_HOVER,
            font=Theme.F_BODY,
        ).pack(fill="x", padx=24, pady=(2, 12))

        def save():
            amt = safe_float(ent_amt.get())
            if amt <= 0:
                return messagebox.showerror("Error", "Amount must be > 0",
                                              parent=win)
            cat = next((c for c in self._categories
                         if c["name"] == cat_var.get()), None)
            if not cat:
                return messagebox.showerror("Error", "Invalid category",
                                              parent=win)
            ok, msg = self.db.add_expense(
                cat["id"], amt, ent_desc.get().strip(),
                paid_by=pay_var.get(), user=self.current_user,
            )
            if ok:
                messagebox.showinfo("Success", msg, parent=win)
                win.destroy()
                self.refresh()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(card, text="Save Expense",
                       command=save, width=220).pack(pady=12)
        ent_amt.focus()

    # ============= DELETE =============
    def _delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        if not messagebox.askyesno("Confirm",
                                     "Delete the selected expense?"):
            return
        for iid in sel:
            try:
                exp_id = int(iid)
                self.db.delete_expense(exp_id, user=self.current_user)
            except Exception:
                pass
        self.refresh()

    # ============= CATEGORIES =============
    def _categories_popup(self):
        win = ctk.CTkToplevel(self)
        win.title("Expense Categories")
        win.geometry("420x460")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        SectionLabel(card, "Expense Categories").pack(
            anchor="w", padx=14, pady=14)

        listbox_frame = ctk.CTkFrame(card, fg_color="transparent")
        listbox_frame.pack(fill="both", expand=True, padx=14)

        lb = ctk.CTkScrollableFrame(listbox_frame, fg_color="transparent",
                                      height=240)
        lb.pack(fill="both", expand=True)

        for c in self._categories:
            row = ctk.CTkFrame(lb, fg_color=Theme.BG, corner_radius=6,
                                border_width=1, border_color=Theme.BORDER)
            row.pack(fill="x", pady=3)
            ctk.CTkLabel(row, text="  " + c["name"], anchor="w",
                          font=Theme.F_BODY, text_color=Theme.TEXT).pack(
                side="left", fill="x", expand=True, padx=8, pady=6)

        # Add new
        add_frame = ctk.CTkFrame(card, fg_color="transparent")
        add_frame.pack(fill="x", padx=14, pady=12)
        ent = StyledEntry(add_frame, placeholder_text="New category name")
        ent.pack(side="left", fill="x", expand=True)

        def add():
            name = ent.get().strip()
            if not name:
                return
            ok, msg = self.db.add_expense_category(name)
            if ok:
                ent.delete(0, "end")
                self._categories = self.db.fetch_expense_categories()
                win.destroy()
                self._categories_popup()  # rebuild
                self.refresh()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(add_frame, text="Add",
                       command=add, width=100).pack(side="left", padx=(8, 0))
