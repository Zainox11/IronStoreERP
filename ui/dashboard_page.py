"""
Dashboard — KPI cards, low-stock alerts, recent transactions.
"""
import logging
from datetime import datetime
from tkinter import ttk

import customtkinter as ctk

from config import format_pkr
from ui.components import (
    Theme, Card, KPICard, HeaderLabel, MutedLabel,
    SectionLabel, SecondaryButton,
)


class DashboardPage(ctk.CTkScrollableFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db

        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # ---- Header ----
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(4, 12))

        HeaderLabel(header, text="Dashboard").pack(anchor="w")
        today = datetime.now().strftime("%A, %d %B %Y")
        MutedLabel(header, text=f"Overview · {today}").pack(anchor="w", pady=(2, 0))

        # ---- KPI Cards ----
        kpi_frame = ctk.CTkFrame(self, fg_color="transparent")
        kpi_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        for c in range(3):
            kpi_frame.grid_columnconfigure(c, weight=1, uniform="kpi")

        self.card_sale = KPICard(kpi_frame, "Today's Sale",
                                  value="Rs 0", color=Theme.PRIMARY,
                                  sublabel="Excl. shipping fee")
        self.card_sale.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.card_profit = KPICard(kpi_frame, "Today's Profit",
                                    value="Rs 0", color=Theme.SUCCESS,
                                    sublabel="After cost price")
        self.card_profit.grid(row=0, column=1, sticky="ew", padx=8)

        self.card_orders = KPICard(kpi_frame, "Total Orders",
                                    value="0", color=Theme.ACCENT,
                                    sublabel="Bills today")
        self.card_orders.grid(row=0, column=2, sticky="ew", padx=(8, 0))

        # ---- Alerts (left) ----
        alerts_card = Card(self)
        alerts_card.grid(row=2, column=0, sticky="nsew", padx=(0, 8), pady=(0, 16))
        self.grid_rowconfigure(2, weight=1)

        SectionLabel(alerts_card, "⚠  Low Stock Alerts").pack(
            anchor="w", padx=18, pady=(16, 4))
        MutedLabel(alerts_card,
                   "Items at or below their alert threshold").pack(
            anchor="w", padx=18, pady=(0, 8))

        self.alert_list = ctk.CTkScrollableFrame(
            alerts_card, height=260, fg_color="transparent",
        )
        self.alert_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # ---- Recent bills (right) ----
        recent_card = Card(self)
        recent_card.grid(row=2, column=1, sticky="nsew", padx=(8, 0), pady=(0, 16))

        SectionLabel(recent_card, "🕒  Recent Bills").pack(
            anchor="w", padx=18, pady=(16, 4))
        MutedLabel(recent_card, "Last 5 transactions").pack(
            anchor="w", padx=18, pady=(0, 8))

        cols = ("Time", "Bill ID", "Customer", "Amount")
        self.tree = ttk.Treeview(recent_card, columns=cols, show="headings", height=8)
        for col, w in zip(cols, (80, 110, 160, 110)):
            self.tree.heading(col, text=col)
            self.tree.column(col, width=w, anchor="w" if col != "Amount" else "e")
        self.tree.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # ---- Refresh button ----
        SecondaryButton(self, text="↻  Refresh",
                         command=self.load_dashboard_data, width=120).grid(
            row=3, column=0, columnspan=2, pady=(0, 16))

        self.load_dashboard_data()

    def load_dashboard_data(self):
        try:
            with self.db.get_connection() as conn:
                today = datetime.now().strftime("%Y-%m-%d")

                # Sales & profit (exclude returns + shipping fee)
                row = conn.execute("""
                    SELECT SUM(total_amount) AS sale,
                           SUM(COALESCE(profit, 0)) AS profit
                    FROM sales
                    WHERE date_time LIKE ?
                      AND is_return = 0
                      AND item_name != 'Shipping Fee'
                """, (f"{today}%",)).fetchone()
                sale = (row["sale"] if row else 0) or 0
                profit = (row["profit"] if row else 0) or 0

                # Order count (distinct bills, excluding returns)
                row = conn.execute("""
                    SELECT COUNT(DISTINCT bill_id) AS n
                    FROM sales
                    WHERE date_time LIKE ? AND is_return = 0
                """, (f"{today}%",)).fetchone()
                orders = (row["n"] if row else 0) or 0

                self.card_sale.set_value(format_pkr(sale))
                self.card_profit.set_value(format_pkr(profit))
                self.card_orders.set_value(str(orders))

                # Low-stock alerts
                for widget in self.alert_list.winfo_children():
                    widget.destroy()

                rows = conn.execute("""
                    SELECT name, item_type, stock_qty, stock_weight,
                           low_stock_alert, supplier_name, supplier_phone
                    FROM inventory
                """).fetchall()

                alert_count = 0
                for r in rows:
                    name = r["name"]
                    itype = r["item_type"]
                    qty = float(r["stock_qty"] or 0)
                    weight = float(r["stock_weight"] or 0)
                    limit = float(r["low_stock_alert"] or 0)
                    s_name = r["supplier_name"] or ""
                    s_phone = r["supplier_phone"] or ""

                    if itype == "Iron":
                        cur, unit = weight, "kg"
                    elif itype == "Pipe":
                        cur, unit = qty, "lengths"
                    else:
                        cur, unit = qty, "pcs"

                    if cur <= limit:
                        self._draw_alert_row(name, cur, unit, s_name, s_phone)
                        alert_count += 1

                if alert_count == 0:
                    ctk.CTkLabel(
                        self.alert_list,
                        text="✓  All stock levels are healthy",
                        text_color=Theme.SUCCESS,
                        font=Theme.F_BODY,
                    ).pack(pady=20)

                # Recent bills
                for it in self.tree.get_children():
                    self.tree.delete(it)
                rows = conn.execute("""
                    SELECT MAX(date_time) AS dt, bill_id,
                           MAX(customer_name) AS cust,
                           SUM(total_amount) AS amt,
                           MAX(is_return) AS ret
                    FROM sales
                    GROUP BY bill_id
                    ORDER BY MAX(date_time) DESC
                    LIMIT 5
                """).fetchall()
                for r in rows:
                    dt = r["dt"] or ""
                    time_part = dt.split(" ")[1][:5] if " " in dt else dt
                    bill = r["bill_id"]
                    if r["ret"]:
                        bill = f"[RET] {bill}"
                    self.tree.insert("", "end", values=(
                        time_part, bill, r["cust"] or "—",
                        format_pkr(r["amt"] or 0),
                    ))

        except Exception:
            logging.exception("Dashboard refresh failed")

    def _draw_alert_row(self, name, current, unit, supplier, phone):
        row = ctk.CTkFrame(
            self.alert_list,
            fg_color="#FEF2F2",
            corner_radius=6,
            border_width=1,
            border_color="#FECACA",
        )
        row.pack(fill="x", pady=3, padx=2)

        inner = ctk.CTkFrame(row, fg_color="transparent")
        inner.pack(fill="x", padx=10, pady=8)

        ctk.CTkLabel(
            inner,
            text=f"{name} — {current:g} {unit} left",
            text_color=Theme.DANGER,
            font=Theme.F_BODY_BOLD,
            anchor="w",
        ).pack(anchor="w")

        if supplier:
            ctk.CTkLabel(
                inner,
                text=f"  Supplier: {supplier}  ·  📞 {phone}",
                text_color=Theme.TEXT_MUTED,
                font=Theme.F_SMALL,
                anchor="w",
            ).pack(anchor="w")
