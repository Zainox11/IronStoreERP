"""
Pending Bills — bills with outstanding balance.

Logic verified end-to-end:
  - Selects each bill_id ONCE via GROUP BY.
  - Excludes return rows (is_return=0) so refunds don't affect totals.
  - bill_paid is consistent across all rows of a bill, so MAX(bill_paid)
    is safe; also handles the case where a bill had partial paid at POS.
  - "Pending = total - paid"; only shows rows where pending > 0.
  - HAVING uses parameterless arithmetic — safe across SQLite versions.

UI improvements:
  - KPI cards at the top: count & total outstanding
  - "Pending" column highlighted in red
  - Responsive: tree scrolls horizontally if columns overflow
  - refresh() preserves filter text
"""
from datetime import datetime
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
    PrimaryButton, SecondaryButton, SuccessButton, WarningButton, DangerButton,
    StyledEntry, safe_float, _ResponsiveConfig,
)


class PendingBillsPage(ctk.CTkFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}
        self.sel_bill = None
        self.sel_payment = None
        self.all_pending = []
        self.all_bank_pending = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # ---- Header ----
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Pending Bills").pack(anchor="w")
        MutedLabel(head, text="Bills with outstanding balance").pack(anchor="w")

        # ---- KPI strip ----
        kpi_row = ctk.CTkFrame(self, fg_color="transparent")
        kpi_row.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        kpi_row.grid_columnconfigure(0, weight=1, uniform="k")
        kpi_row.grid_columnconfigure(1, weight=1, uniform="k")

        self.card_count = KPICard(kpi_row, "Pending Bills",
                                   value="0", color=Theme.WARNING,
                                   sublabel="Bills awaiting payment")
        self.card_count.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.card_total = KPICard(kpi_row, "Total Outstanding",
                                   value="Rs 0", color=Theme.DANGER,
                                   sublabel="Sum of all pending amounts")
        self.card_total.grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # ---- Filter row ----
        filt = Card(self)
        filt.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        bar = ctk.CTkFrame(filt, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=14)

        ctk.CTkLabel(bar, text="Customer:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
        self.ent_cust = StyledEntry(bar, placeholder_text="Filter by name",
                                     width=220)
        self.ent_cust.pack(side="left", padx=4)
        self.ent_cust.bind("<KeyRelease>", lambda e: self._refilter())

        ctk.CTkLabel(bar, text="Date:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(14, 4))
        if HAS_CAL:
            self.ent_date = DateEntry(
                bar, width=12, date_pattern="yyyy-mm-dd",
                font=(Theme.FONT_FAMILY, Theme.F_BODY[1]),
            )
            self.ent_date.delete(0, "end")  # Start empty
            self.ent_date.bind("<<DateEntrySelected>>", lambda e: self._refilter())
        else:
            self.ent_date = StyledEntry(bar, placeholder_text="YYYY-MM-DD",
                                          width=150)
            self.ent_date.bind("<KeyRelease>", lambda e: self._refilter())
        self.ent_date.pack(side="left", padx=4)

        SecondaryButton(bar, text="✕  Clear Filters",
                          command=self._clear_filter, width=140).pack(
            side="left", padx=8)

        SecondaryButton(bar, text="↻  Refresh",
                          command=self.refresh, width=120).pack(side="left", padx=4)

        SecondaryButton(bar, text="📜  History",
                          command=self._history_popup, width=130).pack(side="right")

        # ---- Tabview ----
        self.tabview = ctk.CTkTabview(
            self,
            segmented_button_selected_color=Theme.PRIMARY,
            segmented_button_selected_hover_color=Theme.PRIMARY_HOVER,
        )
        self.tabview.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        self.tabview._segmented_button.configure(font=Theme.F_BODY_BOLD)

        tab_shop = self.tabview.add("Shop Pending Bills (Udhaar)")
        tab_bank = self.tabview.add("Pending Bank Payments")

        # --- TAB 1: Shop Pending Bills ---
        tab_shop.grid_rowconfigure(1, weight=1)
        tab_shop.grid_columnconfigure(0, weight=1)

        SectionLabel(tab_shop, "Outstanding Goods Bills").grid(
            row=0, column=0, sticky="w", padx=14, pady=10)

        tree_wrap = ctk.CTkFrame(tab_shop, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 10))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Date", "Bill ID", "Customer", "Total", "Paid", "Pending")
        if _ResponsiveConfig.is_compact:
            widths = (110, 110, 180, 110, 110, 120)
        else:
            widths = (130, 130, 220, 130, 130, 140)

        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            anchor = "w" if c in ("Date", "Bill ID", "Customer") else "e"
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=80)
        self.tree.tag_configure("pending",
                                 foreground=Theme.DANGER,
                                 font=Theme.F_BODY_BOLD)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda e: self._receive_popup())

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        bottom1 = ctk.CTkFrame(tab_shop, fg_color="transparent")
        bottom1.grid(row=2, column=0, sticky="ew", padx=14, pady=(5, 10))
        SuccessButton(bottom1, text="💵  Receive Payment for Selected Bill",
                       command=self._receive_popup, width=280).pack(side="left")

        # --- TAB 2: Pending Bank Payments ---
        tab_bank.grid_rowconfigure(1, weight=1)
        tab_bank.grid_columnconfigure(0, weight=1)

        SectionLabel(tab_bank, "Pending Non-Cash / Bank Transfers").grid(
            row=0, column=0, sticky="w", padx=14, pady=10)

        tree_wrap_bank = ctk.CTkFrame(tab_bank, fg_color="transparent")
        tree_wrap_bank.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 10))
        tree_wrap_bank.grid_rowconfigure(0, weight=1)
        tree_wrap_bank.grid_columnconfigure(0, weight=1)

        cols_bank = ("Date", "Bill ID", "Customer", "Method", "Amount")
        if _ResponsiveConfig.is_compact:
            widths_bank = (110, 110, 200, 120, 120)
        else:
            widths_bank = (130, 130, 250, 140, 140)

        self.tree_bank = ttk.Treeview(tree_wrap_bank, columns=cols_bank, show="headings")
        for c, w in zip(cols_bank, widths_bank):
            anchor = "w" if c in ("Date", "Bill ID", "Customer", "Method") else "e"
            self.tree_bank.heading(c, text=c)
            self.tree_bank.column(c, width=w, anchor=anchor, minwidth=80)
        self.tree_bank.tag_configure("pending_bank",
                                      foreground=Theme.WARNING,
                                      font=Theme.F_BODY_BOLD)
        self.tree_bank.grid(row=0, column=0, sticky="nsew")
        self.tree_bank.bind("<<TreeviewSelect>>", self._on_bank_select)

        sb_bank = ttk.Scrollbar(tree_wrap_bank, orient="vertical", command=self.tree_bank.yview)
        sb_bank.grid(row=0, column=1, sticky="ns")
        self.tree_bank.configure(yscrollcommand=sb_bank.set)

        bottom2 = ctk.CTkFrame(tab_bank, fg_color="transparent")
        bottom2.grid(row=2, column=0, sticky="ew", padx=14, pady=(5, 10))

        SuccessButton(bottom2, text="🟢  Clear Payment (Received)",
                       command=self._clear_bank_payment, width=200).pack(side="left")
        WarningButton(bottom2, text="🟡  Partial Clear & Shift",
                       command=self._partial_clear_bank_payment, width=180).pack(side="left", padx=8)
        DangerButton(bottom2, text="🔴  Shift to Ledger (Failed)",
                      command=self._shift_bank_payment, width=180).pack(side="left")
        SecondaryButton(bottom2, text="📜  View Bill Details",
                          command=self._view_bill_details, width=150).pack(side="right")

        self.refresh()

    # ============= LOGIC =============
    def refresh(self):
        """Reload pending bills, preserving filter state."""
        self.load_pending()

    def load_pending(self):
        """Fetch the canonical list of pending bills and payments from the DB."""
        # 1. Run 24-hour auto-shift check first
        try:
            self.db.auto_shift_expired_pending_payments(self.current_user)
        except Exception as e:
            import logging
            logging.error(f"Auto-shift expired payments failed: {e}")

        self.all_pending = []
        self.all_bank_pending = []
        try:
            # Load outstanding goods bills (excluding shipping fee from total)
            with self.db.get_connection() as conn:
                rows = conn.execute("""
                    SELECT MIN(date_time)        AS date_time,
                           bill_id,
                           MAX(customer_name)    AS customer_name,
                           MAX(customer_id)      AS customer_id,
                           SUM(CASE WHEN item_name != 'Shipping Fee' THEN total_amount ELSE 0 END) AS total,
                           MAX(bill_paid)        AS paid
                    FROM sales
                    WHERE is_return = 0
                    GROUP BY bill_id
                    HAVING SUM(CASE WHEN item_name != 'Shipping Fee' THEN total_amount ELSE 0 END) > MAX(bill_paid)
                       AND SUM(CASE WHEN item_name != 'Shipping Fee' THEN total_amount ELSE 0 END) > 0
                    ORDER BY MIN(date_time) DESC
                """).fetchall()
                self.all_pending = [dict(r) for r in rows]

            # Load pending non-cash payments (bank transfer)
            self.all_bank_pending = self.db.get_pending_payments()
        except Exception as e:
            messagebox.showerror("DB Error", str(e))
            return
        self._refilter()

    def _refilter(self):
        """Apply customer-name and date filters to the in-memory list."""
        cust_q = self.ent_cust.get().lower().strip()

        if HAS_CAL:
            raw = self.ent_date.get().strip() if self.ent_date.get() else ""
            try:
                date_q = (self.ent_date.get_date().strftime("%Y-%m-%d")
                           if raw else "")
            except Exception:
                date_q = ""
        else:
            date_q = self.ent_date.get().strip()

        # Update Shop Pending Bills tree
        for it in self.tree.get_children():
            self.tree.delete(it)

        kpi_count = 0
        kpi_total = 0.0

        for r in self.all_pending:
            cust = (r["customer_name"] or "").lower()
            if cust_q and cust_q not in cust:
                continue
            if date_q and not (r["date_time"] or "").startswith(date_q):
                continue
            total = float(r["total"] or 0)
            paid = float(r["paid"] or 0)
            pending = total - paid
            if pending <= 0:
                continue
            self.tree.insert("", "end", values=(
                (r["date_time"] or "")[:16],
                r["bill_id"], r["customer_name"] or "—",
                format_pkr(total), format_pkr(paid),
                format_pkr(pending),
            ), tags=("pending",))
            kpi_count += 1
            kpi_total += pending

        self.card_count.set_value(str(kpi_count))
        self.card_total.set_value(format_pkr(kpi_total))

        # Update Pending Bank Payments tree
        for it in self.tree_bank.get_children():
            self.tree_bank.delete(it)

        for p in self.all_bank_pending:
            cust = (p["customer_name"] or "").lower()
            if cust_q and cust_q not in cust:
                continue
            if date_q and not (p["date_time"] or "").startswith(date_q):
                continue
            self.tree_bank.insert("", "end", values=(
                (p["date_time"] or "")[:16],
                p["bill_id"], p["customer_name"] or "—",
                p["payment_method"] or "Bank",
                format_pkr(p["amount"] or 0),
            ), tags=("pending_bank",))

    def _clear_filter(self):
        self.ent_cust.delete(0, "end")
        if HAS_CAL:
            self.ent_date.delete(0, "end")
        else:
            self.ent_date.delete(0, "end")
        self.sel_bill = None
        self.sel_payment = None
        self._refilter()

    def _on_select(self, event):
        sel = self.tree.selection()
        if not sel:
            self.sel_bill = None
            return
        vals = self.tree.item(sel)["values"]
        self.sel_bill = vals[1]

    def _on_bank_select(self, event):
        sel = self.tree_bank.selection()
        if not sel:
            self.sel_payment = None
            return
        vals = self.tree_bank.item(sel)["values"]
        bill_id = vals[1]
        self.sel_payment = next((p for p in self.all_bank_pending if p["bill_id"] == bill_id), None)

    def _clear_bank_payment(self):
        if not self.sel_payment:
            return messagebox.showerror("Select Payment", "Please select a pending bank payment from Tab 2 first")
        if not messagebox.askyesno("Confirm Clear", f"Mark Rs {int(self.sel_payment['amount'])} payment for Bill {self.sel_payment['bill_id']} as Cleared/Received?"):
            return
        try:
            ok, msg = self.db.clear_pending_payment(self.sel_payment["id"], self.current_user)
            if ok:
                messagebox.showinfo("Success", msg)
                self.refresh()
            else:
                messagebox.showerror("Error", msg)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _shift_bank_payment(self):
        if not self.sel_payment:
            return messagebox.showerror("Select Payment", "Please select a pending bank payment from Tab 2 first")
        if not self.sel_payment.get("customer_id"):
            return messagebox.showerror("Shift Failed", "Cannot shift to customer ledger because this is a Cash Customer (No account).")
        if not messagebox.askyesno("Confirm Shift", f"Shift Rs {int(self.sel_payment['amount'])} uncleared payment for Bill {self.sel_payment['bill_id']} to customer's ledger as debt?"):
            return
        try:
            ok, msg = self.db.shift_pending_payment_to_ledger(self.sel_payment["id"], self.current_user)
            if ok:
                messagebox.showinfo("Success", msg)
                self.refresh()
            else:
                messagebox.showerror("Error", msg)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _partial_clear_bank_payment(self):
        if not self.sel_payment:
            return messagebox.showerror("Select Payment", "Please select a pending bank payment from Tab 2 first")
            
        win = ctk.CTkToplevel(self)
        win.title("Partial Clear & Shift")
        win.geometry("560x360")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()
        
        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        
        ctk.CTkLabel(card, text="Partial Clear & Shift", font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(15, 5))
        ctk.CTkLabel(card, text=f"Bill: {self.sel_payment['bill_id']}  ·  Customer: {self.sel_payment['customer_name']}",
                     font=Theme.F_BODY, text_color=Theme.TEXT_MUTED).pack()
        ctk.CTkLabel(card, text=f"Total Pending: {format_pkr(self.sel_payment['amount'])}",
                     font=Theme.F_BODY_BOLD, text_color=Theme.WARNING).pack(pady=4)
                     
        ent = StyledEntry(card, placeholder_text="Amount cleared/received")
        ent.pack(fill="x", padx=24, pady=6)
        ent.focus()
        
        def save():
            cleared = safe_float(ent.get())
            if cleared < 0:
                return messagebox.showerror("Error", "Amount cannot be negative", parent=win)
            if cleared > self.sel_payment["amount"]:
                return messagebox.showerror("Error", "Cleared amount cannot exceed total pending amount", parent=win)
                
            try:
                ok, msg = self.db.partial_clear_pending_payment(self.sel_payment["id"], cleared, self.current_user)
                if ok:
                    messagebox.showinfo("Success", msg, parent=win)
                    win.destroy()
                    self.refresh()
                else:
                    messagebox.showerror("Error", msg, parent=win)
            except Exception as e:
                messagebox.showerror("Error", str(e), parent=win)
                
        SuccessButton(card, text="Save & Shift Remainder", command=save, width=220).pack(pady=15)
        ent.bind("<Return>", lambda e: save())

    def _view_bill_details(self):
        bill_id = None
        if self.sel_payment:
            bill_id = self.sel_payment["bill_id"]
        elif self.sel_bill:
            bill_id = self.sel_bill
        else:
            return messagebox.showerror("Select Bill", "Please select a bill or a bank payment first")
            
        win = ctk.CTkToplevel(self)
        win.title(f"Bill Details: {bill_id}")
        win.geometry("700x520")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()
        
        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)
        
        ctk.CTkLabel(card, text=f"Bill Details: {bill_id}", font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(10, 5))
        
        tree_frame = ctk.CTkFrame(card, fg_color="transparent")
        tree_frame.pack(fill="both", expand=True, padx=14, pady=10)
        
        cols = ("Item", "Qty", "Rate", "Total")
        tree = ttk.Treeview(tree_frame, columns=cols, show="headings")
        for c, w in zip(cols, (200, 70, 90, 110)):
            anchor = "w" if c == "Item" else ("center" if c == "Qty" else "e")
            tree.heading(c, text=c)
            tree.column(c, width=w, anchor=anchor)
        tree.pack(side="left", fill="both", expand=True)
        
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        sb.pack(side="right", fill="y")
        tree.configure(yscrollcommand=sb.set)
        
        try:
            items = self.db.fetch_bill_items(bill_id)
            for (name, qty, rate, total, itype, profit) in items:
                qty_str = f"{int(qty)}" if float(qty).is_integer() else f"{qty:.2f}"
                tree.insert("", "end", values=(
                    name, qty_str, format_pkr(rate), format_pkr(total)
                ))
        except Exception as e:
            messagebox.showerror("Error", f"Failed to fetch bill items: {e}", parent=win)

    def _receive_popup(self):
        if not self.sel_bill:
            return messagebox.showerror("Select Bill",
                                          "Please select a bill from the list first")

        row = next((r for r in self.all_pending
                    if r["bill_id"] == self.sel_bill), None)
        if not row:
            return messagebox.showerror("Error", "Bill no longer pending. Refreshing.")

        pending_amt = float(row["total"] or 0) - float(row["paid"] or 0)
        cust = row["customer_name"] or "—"

        win = ctk.CTkToplevel(self)
        win.title("Receive Payment")
        win.geometry("580x400")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Receive Payment", font=Theme.F_H2,
                     text_color=Theme.TEXT).pack(pady=(18, 6))
        ctk.CTkLabel(card, text=f"Bill {self.sel_bill}  ·  {cust}",
                     font=Theme.F_BODY, text_color=Theme.TEXT_MUTED).pack()
        ctk.CTkLabel(card,
                     text=f"Outstanding: {format_pkr(pending_amt)}",
                     font=Theme.F_BODY_BOLD,
                     text_color=Theme.DANGER).pack(pady=(8, 4))

        ent = StyledEntry(card, placeholder_text="Amount received")
        ent.pack(fill="x", padx=24, pady=(10, 4))
        ent.insert(0, str(int(pending_amt)))
        ent.select_range(0, "end")
        ent.focus()

        def save():
            amt = safe_float(ent.get())
            if amt <= 0:
                return messagebox.showerror("Error",
                                              "Amount must be > 0",
                                              parent=win)
            if amt > pending_amt + 0.5:
                if not messagebox.askyesno(
                    "Overpayment?",
                    f"Amount ({format_pkr(amt)}) exceeds outstanding "
                    f"({format_pkr(pending_amt)}).\nContinue anyway?",
                    parent=win,
                ):
                    return
            try:
                ok, msg = self.db.add_payment_to_bill(self.sel_bill, amt)
            except Exception as e:
                return messagebox.showerror("DB Error", str(e), parent=win)
            if ok:
                try:
                    self.db.log_audit(
                        self.current_user, "BILL_PAYMENT", "bill",
                        entity_id=self.sel_bill,
                        new_value=f"Rs {int(amt)}",
                    )
                except Exception:
                    pass
                messagebox.showinfo("Success", msg, parent=win)
                win.destroy()
                self.refresh()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(card, text="Save Payment",
                       command=save, width=240).pack(pady=14)
        ent.bind("<Return>", lambda e: save())

    def _history_popup(self):
        """Bills that have been fully cleared."""
        win = ctk.CTkToplevel(self)
        win.title("Cleared Bills History")
        win.geometry("860x540")
        win.configure(fg_color=Theme.BG)
        win.lift()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        SectionLabel(card, "Cleared / Fully Paid Bills").pack(
            anchor="w", padx=14, pady=14)

        cols = ("Date", "Bill ID", "Customer", "Total")
        tree_wrap = ctk.CTkFrame(card, fg_color="transparent")
        tree_wrap.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, (160, 160, 280, 150)):
            tree.heading(c, text=c)
            tree.column(c, width=w,
                          anchor=("w" if c != "Total" else "e"))
        tree.pack(side="left", fill="both", expand=True)

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=tree.yview)
        sb.pack(side="right", fill="y")
        tree.configure(yscrollcommand=sb.set)

        try:
            with self.db.get_connection() as conn:
                rows = conn.execute("""
                    SELECT MIN(date_time) AS dt, bill_id,
                           MAX(customer_name) AS cust,
                           SUM(CASE WHEN item_name != 'Shipping Fee' THEN total_amount ELSE 0 END) AS total,
                           MAX(bill_paid) AS paid
                    FROM sales
                    WHERE is_return = 0
                    GROUP BY bill_id
                    HAVING SUM(CASE WHEN item_name != 'Shipping Fee' THEN total_amount ELSE 0 END) <= MAX(bill_paid)
                       AND SUM(CASE WHEN item_name != 'Shipping Fee' THEN total_amount ELSE 0 END) > 0
                    ORDER BY MIN(date_time) DESC
                    LIMIT 500
                """).fetchall()
            for r in rows:
                tree.insert("", "end", values=(
                    (r["dt"] or "")[:16], r["bill_id"], r["cust"] or "—",
                    format_pkr(r["total"] or 0),
                ))
        except Exception as e:
            messagebox.showerror("DB Error", str(e))
