"""
Cash Day Book — the cashier's daily cash register.

Lets you:
  - Open a session with the morning's opening cash
  - See live cash-in / cash-out / expected cash
  - View today's movements (sales received, expenses paid, refunds, etc.)
  - Close the session at end of day: enter counted cash, see variance,
    optionally add notes (e.g. "Short Rs 50 — small change given").

All movements come from the `cash_ledger` table which is written by the
POS, expenses page, customer ledger payments, and rider payouts.
"""
from datetime import datetime
from tkinter import ttk, messagebox
import customtkinter as ctk

from config import format_pkr
from ui.components import (
    Theme, Card, KPICard, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton, SuccessButton, DangerButton,
    WarningButton, StyledEntry, safe_float, _ResponsiveConfig,
)


class CashDayBookPage(ctk.CTkFrame):
    def __init__(self, parent, db, current_user=None):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db
        self.current_user = current_user or {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # ---- Header ----
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Cash Day Book").pack(anchor="w")
        MutedLabel(head,
                   text="Open the till at the start of the day, close it at the end").pack(anchor="w")

        # ---- KPI cards ----
        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for c in range(4):
            kpi.grid_columnconfigure(c, weight=1, uniform="cdk")

        self.card_opening = KPICard(kpi, "Opening Cash", value="Rs 0",
                                     color=Theme.INFO, sublabel="At start of session")
        self.card_opening.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.card_in = KPICard(kpi, "Cash In", value="Rs 0",
                                color=Theme.SUCCESS, sublabel="Sales, payments")
        self.card_in.grid(row=0, column=1, sticky="ew", padx=6)

        self.card_out = KPICard(kpi, "Cash Out", value="Rs 0",
                                 color=Theme.DANGER, sublabel="Refunds, expenses")
        self.card_out.grid(row=0, column=2, sticky="ew", padx=6)

        self.card_expected = KPICard(kpi, "Expected in Drawer",
                                      value="Rs 0", color=Theme.PRIMARY,
                                      sublabel="Open + In − Out")
        self.card_expected.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        # ---- Session control bar ----
        ctrl = Card(self)
        ctrl.grid(row=2, column=0, sticky="ew", pady=(0, 10))

        self.ctrl_inner = ctk.CTkFrame(ctrl, fg_color="transparent")
        self.ctrl_inner.pack(fill="x", padx=14, pady=14)

        # ---- Movements table ----
        wrap = Card(self)
        wrap.grid(row=3, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "Cash Movements (this session)").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Time", "Description", "Cash In", "Cash Out", "Ref")
        widths = (130, 360, 130, 130, 140) if not _ResponsiveConfig.is_compact \
                  else (110, 280, 110, 110, 110)
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            anchor = "w" if c in ("Time", "Description", "Ref") else "e"
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=80)
        self.tree.tag_configure("in", foreground=Theme.SUCCESS)
        self.tree.tag_configure("out", foreground=Theme.DANGER)
        self.tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        self.refresh()

    # ---------- Lifecycle ----------
    def refresh(self):
        """Re-read session + movements and rebuild the control row."""
        # Build top control bar based on whether a session is open
        for w in self.ctrl_inner.winfo_children():
            w.destroy()

        sess = self.db.get_current_cash_session()
        summary = self.db.get_today_cash_summary()

        self.card_opening.set_value(format_pkr(summary["opening_cash"]))
        self.card_in.set_value(format_pkr(summary["cash_in"]))
        self.card_out.set_value(format_pkr(summary["cash_out"]))
        self.card_expected.set_value(format_pkr(summary["expected_cash"]))

        if sess is None:
            # No session open
            SectionLabel(self.ctrl_inner,
                          text="No cash session is open.").pack(side="left")
            self.ent_open = StyledEntry(self.ctrl_inner,
                                          placeholder_text="Opening cash (Rs)",
                                          width=200)
            self.ent_open.pack(side="left", padx=12)
            SuccessButton(self.ctrl_inner, text="🔓  Open Session",
                           command=self._open_session, width=180).pack(side="left")
            self.card_opening.set_sublabel("Not opened yet")
        else:
            opened = sess["opened_at"]
            SectionLabel(
                self.ctrl_inner,
                text=f"Session open since {opened}",
            ).pack(side="left")
            self.ent_count = StyledEntry(self.ctrl_inner,
                                           placeholder_text="Counted cash (Rs)",
                                           width=200)
            self.ent_count.pack(side="left", padx=12)
            DangerButton(self.ctrl_inner, text="🔒  Close Session",
                          command=self._close_session, width=180).pack(side="left")
            self.card_opening.set_sublabel(f"Opened {opened[11:16]}")

        # Movements
        for it in self.tree.get_children():
            self.tree.delete(it)
        since = sess["opened_at"] if sess else \
                 datetime.now().strftime("%Y-%m-%d 00:00:00")
        rows = self.db.get_cash_movements_since(since)
        for r in rows:
            tag = "in" if (r["cash_in"] or 0) > 0 else "out"
            in_str = format_pkr(r["cash_in"]) if (r["cash_in"] or 0) > 0 else ""
            out_str = format_pkr(r["cash_out"]) if (r["cash_out"] or 0) > 0 else ""
            self.tree.insert("", "end", values=(
                (r["date_time"] or "")[-8:],
                r["description"] or "",
                in_str, out_str, r["ref_bill_id"] or "",
            ), tags=(tag,))

    # ---------- Actions ----------
    def _open_session(self):
        try:
            amt = safe_float(self.ent_open.get())
        except Exception:
            return messagebox.showerror("Error", "Enter a valid amount")
        if amt < 0:
            return messagebox.showerror("Error", "Opening cash cannot be negative")
        ok, msg = self.db.open_cash_session(amt, user=self.current_user)
        if ok:
            messagebox.showinfo("Session Opened", msg)
            self.refresh()
        else:
            messagebox.showerror("Error", msg)

    def _close_session(self):
        try:
            counted = safe_float(self.ent_count.get())
        except Exception:
            return messagebox.showerror("Error", "Enter a valid amount")
        if counted < 0:
            return messagebox.showerror("Error", "Counted cash cannot be negative")

        # Ask for optional notes (any variance must be explained)
        win = ctk.CTkToplevel(self)
        win.title("Close Cash Session")
        win.geometry("460x340")
        win.configure(fg_color=Theme.BG)
        win.lift(); win.focus_force(); win.grab_set()

        card = Card(win)
        card.pack(fill="both", expand=True, padx=16, pady=16)

        summary = self.db.get_today_cash_summary()
        expected = summary["expected_cash"]
        variance = counted - expected
        var_color = Theme.SUCCESS if abs(variance) < 0.01 else (
            Theme.WARNING if abs(variance) < 100 else Theme.DANGER
        )

        ctk.CTkLabel(card, text="Close Session",
                     font=Theme.F_H2, text_color=Theme.TEXT).pack(pady=(18, 4))
        ctk.CTkLabel(card, text=f"Expected: {format_pkr(expected)}",
                     font=Theme.F_BODY, text_color=Theme.TEXT_MUTED).pack()
        ctk.CTkLabel(card, text=f"Counted: {format_pkr(counted)}",
                     font=Theme.F_BODY, text_color=Theme.TEXT_MUTED).pack(pady=(2, 8))
        ctk.CTkLabel(card,
                     text=f"Variance: {format_pkr(variance)}",
                     font=Theme.F_H3, text_color=var_color).pack(pady=(2, 12))

        ent_notes = StyledEntry(card, placeholder_text="Notes (optional)")
        ent_notes.pack(fill="x", padx=24, pady=4)
        if abs(variance) > 0.01:
            ent_notes.focus()
        ent_notes.insert(
            0, "" if abs(variance) < 0.01 else
            (f"Short by {format_pkr(abs(variance))}" if variance < 0
             else f"Over by {format_pkr(variance)}")
        )

        def confirm():
            ok, result = self.db.close_cash_session(
                counted, notes=ent_notes.get().strip(),
                user=self.current_user,
            )
            if ok:
                messagebox.showinfo("Closed",
                                      f"Session closed. Variance: {format_pkr(result['variance'])}",
                                      parent=win)
                win.destroy()
                self.refresh()
            else:
                messagebox.showerror("Error", result, parent=win)

        SuccessButton(card, text="Confirm Close",
                       command=confirm, width=220).pack(pady=14)
