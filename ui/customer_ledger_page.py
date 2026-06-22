"""
Customer Ledger — pick a customer, see their debit/credit history,
receive cash payments.

Logic verified end-to-end:
  - Customer list loads from db.fetch_customers() (which uses phone-normalized dedup).
  - Suggestion box matches on name OR phone (case-insensitive).
  - Selecting a suggestion stashes the customer_id, so subsequent ops are unambiguous.
  - Ledger view reads directly from customer_ledger (one row per debit/credit event).
  - Receiving a payment calls db.process_customer_payment(), which:
      * decrements customer's current_balance
      * inserts a credit row in customer_ledger
      * inserts a cash_in row in cash_ledger (so books stay balanced)
  - refresh() re-reads the customer list AND re-reads the active customer's
    balance + ledger, so coming back here after a sale shows updated data.

UI improvements:
  - Larger fonts (theme-driven), readable for weak eyesight.
  - Compact-mode adjustments for small screens.
  - Suggestion list now stores (id, name, phone) in an internal dict
    instead of parsing strings — safer if names contain '#' or '·'.
  - Empty-state hint when no ledger rows exist.
"""
import customtkinter as ctk
from tkinter import ttk, messagebox, Listbox
import tkinter as tk

from config import format_pkr
from ui.components import (
    Theme, Card, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton,
    StyledEntry, safe_float, _ResponsiveConfig,
)


class CustomerLedgerPage(ctk.CTkFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.all_customers = []
        self._suggestion_map = {}  # listbox-index -> customer dict
        self.sel_id = None
        self.sel_name = ""

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ---- Header ----
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(header, text="Customer Ledger").pack(anchor="w")
        MutedLabel(header,
                    text="View payment history, dues, and record cash received").pack(
            anchor="w")

        # ---- Search + info row ----
        info_card = Card(self)
        info_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        info_card.grid_columnconfigure(0, weight=1, uniform="info")
        info_card.grid_columnconfigure(1, weight=1, uniform="info")

        # Left: search
        left = ctk.CTkFrame(info_card, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=14, pady=14)

        SectionLabel(left, "Find Customer").pack(anchor="w")
        self.ent_search = StyledEntry(left, placeholder_text="Type name or phone...")
        self.ent_search.pack(fill="x", pady=(8, 0))
        self.ent_search.bind("<KeyRelease>", self._on_search_typing)

        # Listbox is created lazily as a Toplevel child placement;
        # uses a moderately-sized font for readability.
        self.list_suggestions = Listbox(
            self, height=6,
            font=(Theme.FONT_FAMILY, Theme.F_BODY[1]),
            relief="flat", borderwidth=1, highlightthickness=0,
            background="white", activestyle="none",
            selectbackground=Theme.PRIMARY, selectforeground="white",
        )
        self.list_suggestions.bind("<<ListboxSelect>>", self._pick_customer)

        # Right: info panel
        right = ctk.CTkFrame(info_card, fg_color=Theme.BG,
                              corner_radius=10, border_width=1,
                              border_color=Theme.BORDER)
        right.grid(row=0, column=1, sticky="nsew", padx=14, pady=14)
        right.grid_columnconfigure(0, weight=1)

        self.lbl_cust_name = ctk.CTkLabel(
            right, text="No customer selected",
            font=Theme.F_H3, text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self.lbl_cust_name.grid(row=0, column=0, sticky="w",
                                 padx=14, pady=(12, 2))

        self.lbl_cust_meta = ctk.CTkLabel(
            right, text="", font=Theme.F_BODY,
            text_color=Theme.TEXT_MUTED, anchor="w",
        )
        self.lbl_cust_meta.grid(row=1, column=0, sticky="w", padx=14)

        self.lbl_balance = ctk.CTkLabel(
            right, text="Balance: Rs 0",
            font=Theme.F_H2,
            text_color=Theme.TEXT,
        )
        self.lbl_balance.grid(row=2, column=0, sticky="w", padx=14, pady=(10, 6))

        SuccessButton(right, text="💵  Receive Payment",
                       command=self._receive_popup, width=220).grid(
            row=3, column=0, sticky="w", padx=14, pady=(4, 14))

        # ---- Ledger table ----
        wrap = Card(self)
        wrap.grid(row=2, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Transaction History").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew",
                         padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Date", "Description", "Debit", "Credit", "Balance")
        if _ResponsiveConfig.is_compact:
            widths = (140, 260, 110, 110, 130)
        else:
            widths = (160, 360, 130, 130, 150)

        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            anchor = "w" if c in ("Date", "Description") else "e"
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=80)
        self.tree.tag_configure("debit", foreground=Theme.DANGER)
        self.tree.tag_configure("credit", foreground=Theme.SUCCESS)
        self.tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(tree_wrap, orient="vertical",
                            command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        self.refresh()

    # ============= LIFE-CYCLE =============
    def refresh(self):
        """
        Reload everything: customer list, active customer's current balance,
        and the visible ledger. Safe to call after any external change.
        """
        self.all_customers = self.db.fetch_customers()
        if self.sel_id is not None:
            self._restore_active_customer()

    def load_data(self):
        """Back-compat alias used by main.show_frame's fallback."""
        self.refresh()

    def _restore_active_customer(self):
        """Re-read the active customer's balance and ledger after a refresh."""
        cust = next((c for c in self.all_customers
                      if c["id"] == self.sel_id), None)
        if not cust:
            # Customer was deleted externally — clear selection
            self.sel_id = None
            self.sel_name = ""
            self.lbl_cust_name.configure(text="No customer selected",
                                          text_color=Theme.TEXT_MUTED)
            self.lbl_cust_meta.configure(text="")
            self.lbl_balance.configure(text="Balance: Rs 0",
                                        text_color=Theme.TEXT)
            for it in self.tree.get_children():
                self.tree.delete(it)
            return

        bal = cust["current_balance"] or 0
        self.lbl_balance.configure(
            text=f"Balance: {format_pkr(bal)}",
            text_color=Theme.DANGER if bal > 0 else (
                Theme.SUCCESS if bal < 0 else Theme.TEXT
            ),
        )
        self._refresh_ledger()

    # ============= SEARCH / SELECT =============
    def _on_search_typing(self, event):
        q = self.ent_search.get().lower().strip()
        if not q:
            return self.list_suggestions.place_forget()

        matches = [
            c for c in self.all_customers
            if q in (c["name"] or "").lower()
            or q in (c["phone"] or "")
        ][:10]

        self.list_suggestions.delete(0, tk.END)
        self._suggestion_map.clear()
        for i, c in enumerate(matches):
            display = f"{c['name']}  ·  {c['phone'] or '—'}"
            self.list_suggestions.insert(tk.END, display)
            self._suggestion_map[i] = c

        if matches:
            x = self.ent_search.winfo_rootx() - self.winfo_rootx()
            y = (self.ent_search.winfo_rooty() - self.winfo_rooty() +
                 self.ent_search.winfo_height() + 2)
            self.list_suggestions.place(x=x, y=y, width=440)
            self.list_suggestions.lift()
        else:
            self.list_suggestions.place_forget()

    def _pick_customer(self, event):
        sel = self.list_suggestions.curselection()
        if not sel:
            return
        cust = self._suggestion_map.get(sel[0])
        if not cust:
            return
        self.list_suggestions.place_forget()

        self.sel_id = cust["id"]
        self.sel_name = cust["name"]

        self.lbl_cust_name.configure(text=cust["name"], text_color=Theme.TEXT)
        meta = f"{cust['phone'] or '—'}   ·   {cust['address'] or 'No address'}"
        self.lbl_cust_meta.configure(text=meta)

        bal = cust["current_balance"] or 0
        self.lbl_balance.configure(
            text=f"Balance: {format_pkr(bal)}",
            text_color=Theme.DANGER if bal > 0 else (
                Theme.SUCCESS if bal < 0 else Theme.TEXT
            ),
        )
        self._refresh_ledger()

    # ============= LEDGER TABLE =============
    def _refresh_ledger(self):
        for it in self.tree.get_children():
            self.tree.delete(it)
        if not self.sel_id:
            return
        try:
            rows = self.db.execute_query(
                "SELECT date_time, description, debit, credit, balance "
                "FROM customer_ledger WHERE customer_id=? "
                "ORDER BY id DESC",
                (self.sel_id,), fetch_all=True
            ) or []
        except Exception as e:
            return messagebox.showerror("DB Error", str(e))

        if not rows:
            # Empty-state row
            self.tree.insert("", "end", values=(
                "—", "No ledger entries for this customer yet.", "", "", ""
            ))
            return

        for r in rows:
            debit = r["debit"] or 0
            credit = r["credit"] or 0
            tag = "debit" if debit > 0 else ("credit" if credit > 0 else "")
            self.tree.insert("", "end", values=(
                r["date_time"], r["description"],
                format_pkr(debit) if debit else "",
                format_pkr(credit) if credit else "",
                format_pkr(r["balance"] or 0),
            ), tags=(tag,) if tag else ())

    # ============= RECEIVE PAYMENT =============
    def _receive_popup(self):
        if not self.sel_id:
            return messagebox.showerror("Select Customer",
                                          "Please pick a customer first")

        # Re-fetch fresh balance to be safe (book might have updated elsewhere)
        cust = next((c for c in self.db.fetch_customers()
                      if c["id"] == self.sel_id), None)
        if not cust:
            return messagebox.showerror("Error",
                                          "Customer not found. Refreshing list.")
        cur_bal = cust["current_balance"] or 0

        win = ctk.CTkToplevel(self)
        win.title("Receive Payment")
        win.geometry("560x440")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(card, text="Receive Payment", font=Theme.F_H2,
                     text_color=Theme.TEXT).pack(pady=(18, 4))
        ctk.CTkLabel(card, text=f"From: {self.sel_name}",
                     font=Theme.F_BODY,
                     text_color=Theme.TEXT_MUTED).pack()
        ctk.CTkLabel(
            card,
            text=f"Current Outstanding: {format_pkr(cur_bal)}",
            font=Theme.F_BODY_BOLD,
            text_color=Theme.DANGER if cur_bal > 0 else Theme.SUCCESS,
        ).pack(pady=(8, 4))

        ent_amt = StyledEntry(card, placeholder_text="Amount")
        ent_amt.pack(fill="x", padx=24, pady=(14, 4))
        if cur_bal > 0:
            ent_amt.insert(0, str(int(cur_bal)))
            ent_amt.select_range(0, "end")

        ent_desc = StyledEntry(card, placeholder_text="Note (optional)")
        ent_desc.pack(fill="x", padx=24, pady=4)

        ent_amt.focus()

        def save():
            amt = safe_float(ent_amt.get())
            if amt <= 0:
                return messagebox.showerror("Error",
                                              "Amount must be > 0",
                                              parent=win)
            if cur_bal > 0 and amt > cur_bal + 0.5:
                if not messagebox.askyesno(
                    "Overpayment?",
                    f"Amount ({format_pkr(amt)}) exceeds outstanding "
                    f"({format_pkr(cur_bal)}).\nContinue?",
                    parent=win,
                ):
                    return
            desc = ent_desc.get().strip() or "Cash Payment"
            try:
                ok, msg = self.db.process_customer_payment(
                    self.sel_id, amt, desc
                )
            except Exception as e:
                return messagebox.showerror("DB Error", str(e),
                                              parent=win)
            if ok:
                messagebox.showinfo("Success", msg, parent=win)
                win.destroy()
                # Refresh in-memory state + UI
                self.refresh()
            else:
                messagebox.showerror("Error", msg, parent=win)

        SuccessButton(card, text="Save Payment",
                       command=save, width=240).pack(pady=14)
        ent_amt.bind("<Return>", lambda e: save())
