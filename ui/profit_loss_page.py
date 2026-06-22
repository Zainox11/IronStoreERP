"""
Profit & Loss Statement.

Standard accounting layout:
    Revenue
  − Returns
  = Net Sales
  − Cost of Goods Sold
  = Gross Profit
  − Expenses (broken down by category)
  = Net Profit

Date range selector with quick-buttons (Today / This Month / This Year).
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
    PrimaryButton, SecondaryButton, StyledEntry,
)


class ProfitLossPage(ctk.CTkScrollableFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db

        # ---- Header ----
        HeaderLabel(self, text="Profit & Loss Statement").pack(anchor="w", pady=(0, 4))
        MutedLabel(self, text="Revenue, cost of goods, expenses → net profit").pack(anchor="w", pady=(0, 14))

        # ---- Date range card ----
        rng = Card(self)
        rng.pack(fill="x", pady=(0, 14))

        inner = ctk.CTkFrame(rng, fg_color="transparent")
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
        else:
            self.ent_from = StyledEntry(inner, placeholder_text="YYYY-MM-DD", width=140)
            self.ent_from.insert(0, datetime.now().strftime("%Y-%m-01"))
        self.ent_from.pack(side="left", padx=4)

        ctk.CTkLabel(inner, text="To:", font=Theme.F_BODY,
                      text_color=Theme.TEXT).pack(side="left", padx=(10, 4))
        if HAS_CAL:
            self.ent_to = DateEntry(inner, width=12, date_pattern="yyyy-mm-dd",
                                     font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
        else:
            self.ent_to = StyledEntry(inner, placeholder_text="YYYY-MM-DD", width=140)
            self.ent_to.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.ent_to.pack(side="left", padx=4)

        PrimaryButton(inner, text="Generate",
                       command=self.refresh, width=120).pack(side="left", padx=8)

        # Quick range buttons
        quick = ctk.CTkFrame(inner, fg_color="transparent")
        quick.pack(side="right")
        SecondaryButton(quick, text="Today",
                          command=lambda: self._set_range("today"), width=80).pack(side="left", padx=2)
        SecondaryButton(quick, text="This Month",
                          command=lambda: self._set_range("month"), width=110).pack(side="left", padx=2)
        SecondaryButton(quick, text="This Year",
                          command=lambda: self._set_range("year"), width=100).pack(side="left", padx=2)

        # ---- KPI strip ----
        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.pack(fill="x", pady=(0, 14))
        for c in range(4):
            kpi.grid_columnconfigure(c, weight=1, uniform="pk")

        self.card_revenue = KPICard(kpi, "Revenue", value="Rs 0",
                                      color=Theme.PRIMARY,
                                      sublabel="Gross sales")
        self.card_revenue.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.card_cogs = KPICard(kpi, "Cost of Goods", value="Rs 0",
                                   color=Theme.WARNING,
                                   sublabel="What it cost you")
        self.card_cogs.grid(row=0, column=1, sticky="ew", padx=6)

        self.card_expenses = KPICard(kpi, "Expenses", value="Rs 0",
                                       color=Theme.DANGER,
                                       sublabel="Operating expenses")
        self.card_expenses.grid(row=0, column=2, sticky="ew", padx=6)

        self.card_net = KPICard(kpi, "Net Profit", value="Rs 0",
                                  color=Theme.SUCCESS,
                                  sublabel="What you actually made")
        self.card_net.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        # ---- Statement card ----
        stmt = Card(self)
        stmt.pack(fill="x", pady=(0, 14))

        self.statement_frame = ctk.CTkFrame(stmt, fg_color="transparent")
        self.statement_frame.pack(fill="x", padx=20, pady=20)

        # ---- Expenses-by-category breakdown ----
        breakdown = Card(self)
        breakdown.pack(fill="x", pady=(0, 14))

        SectionLabel(breakdown, "Expenses by Category").pack(
            anchor="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(breakdown, fg_color="transparent")
        tree_wrap.pack(fill="x", padx=14, pady=(0, 14))
        cols = ("Category", "Amount", "% of Expenses")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings",
                                  height=8)
        for c, w in zip(cols, (260, 160, 160)):
            anchor = "w" if c == "Category" else "e"
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor)
        self.tree.pack(fill="x")

        self.refresh()

    # ============= LIFECYCLE =============
    def refresh(self):
        d_from = self._date(self.ent_from) or datetime.now().strftime("%Y-%m-01")
        d_to = self._date(self.ent_to) or datetime.now().strftime("%Y-%m-%d")

        try:
            pnl = self.db.get_profit_loss(d_from, d_to)
        except Exception as e:
            return messagebox.showerror("Error", str(e))

        self.card_revenue.set_value(format_pkr(pnl["sales_revenue"]))
        self.card_cogs.set_value(format_pkr(pnl["cost_of_goods"]))
        self.card_expenses.set_value(format_pkr(pnl["expenses_total"]))
        net = pnl["net_profit"]
        self.card_net.set_value(format_pkr(net))
        self.card_net.set_sublabel(
            "Profitable ✓" if net > 0 else ("Break-even" if net == 0 else "At a loss ✗")
        )

        # Build P&L statement
        for w in self.statement_frame.winfo_children():
            w.destroy()

        self._row("Sales Revenue", pnl["sales_revenue"], bold=True)
        self._row("− Returns", -pnl["returns"])
        self._row("= Net Sales", pnl["sales_revenue"] - pnl["returns"], bold=True)
        self._divider()
        self._row("− Cost of Goods Sold", -pnl["cost_of_goods"])
        self._row("= Gross Profit", pnl["gross_profit"], bold=True,
                   color=Theme.PRIMARY)
        self._divider()
        self._row("− Total Expenses", -pnl["expenses_total"])
        self._divider(double=True)
        self._row("= Net Profit", pnl["net_profit"],
                   bold=True, big=True,
                   color=Theme.SUCCESS if pnl["net_profit"] >= 0 else Theme.DANGER)

        # Breakdown
        for it in self.tree.get_children():
            self.tree.delete(it)
        total_exp = pnl["expenses_total"] or 1  # avoid div by zero
        for r in pnl["expenses_by_category"]:
            pct = (r["total"] or 0) / total_exp * 100
            self.tree.insert("", "end", values=(
                r["category_name"] or "—",
                format_pkr(r["total"] or 0),
                f"{pct:.1f}%",
            ))
        if not pnl["expenses_by_category"]:
            self.tree.insert("", "end", values=(
                "(no expenses in this period)", "", ""
            ))

    def _row(self, label, value, bold=False, big=False, color=None):
        row = ctk.CTkFrame(self.statement_frame, fg_color="transparent")
        row.pack(fill="x", pady=2)
        font_label = Theme.F_H3 if big else (Theme.F_BODY_BOLD if bold else Theme.F_BODY)
        font_val = Theme.F_H2 if big else (Theme.F_BODY_BOLD if bold else Theme.F_BODY)
        ctk.CTkLabel(row, text=label, anchor="w", font=font_label,
                      text_color=color or Theme.TEXT).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(row, text=format_pkr(value), anchor="e", font=font_val,
                      text_color=color or Theme.TEXT).pack(side="right")

    def _divider(self, double=False):
        if double:
            ctk.CTkFrame(self.statement_frame, height=2,
                          fg_color=Theme.TEXT).pack(fill="x", pady=6)
        else:
            ctk.CTkFrame(self.statement_frame, height=1,
                          fg_color=Theme.BORDER).pack(fill="x", pady=4)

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

    def _set_range(self, kind):
        now = datetime.now()
        if kind == "today":
            d_from = d_to = now.strftime("%Y-%m-%d")
        elif kind == "month":
            d_from = now.strftime("%Y-%m-01")
            d_to = now.strftime("%Y-%m-%d")
        else:  # year
            d_from = now.strftime("%Y-01-01")
            d_to = now.strftime("%Y-%m-%d")

        try:
            if HAS_CAL:
                self.ent_from.set_date(datetime.strptime(d_from, "%Y-%m-%d").date())
                self.ent_to.set_date(datetime.strptime(d_to, "%Y-%m-%d").date())
            else:
                self.ent_from.delete(0, "end")
                self.ent_from.insert(0, d_from)
                self.ent_to.delete(0, "end")
                self.ent_to.insert(0, d_to)
        except Exception:
            pass
        self.refresh()
