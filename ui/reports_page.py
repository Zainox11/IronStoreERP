"""
Reports & History — daily, weekly, monthly, yearly summaries.

Improvements:
  - Shipping-only entries no longer inflate "today's orders" [M5]
  - All currency formatted via format_pkr
  - CSV export for every period
"""
import os
import csv
from datetime import datetime, timedelta
from tkinter import ttk, messagebox, filedialog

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


class ReportsPage(ctk.CTkFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        HeaderLabel(header, text="Reports & History").pack(anchor="w")
        MutedLabel(header,
                   text="Daily, weekly, monthly, and yearly snapshots").pack(anchor="w")

        # Tabs
        self.tabs = ctk.CTkTabview(
            self, fg_color=Theme.BG_PANEL,
            segmented_button_fg_color=Theme.BG,
            segmented_button_selected_color=Theme.PRIMARY,
            segmented_button_selected_hover_color=Theme.PRIMARY_HOVER,
            text_color=Theme.TEXT,
        )
        self.tabs.grid(row=1, column=0, sticky="nsew")

        for period in ("Daily", "Weekly", "Monthly", "Yearly"):
            self.tabs.add(period)
            self._build_period_tab(period)

        # Load default
        self.load_data("Daily")

    # ----- Build tab -----
    def _build_period_tab(self, period):
        tab = self.tabs.tab(period)
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(2, weight=1)

        # Filter row
        filt = Card(tab)
        filt.grid(row=0, column=0, sticky="ew", padx=14, pady=14)

        SectionLabel(filt, f"{period} Summary").pack(
            anchor="w", padx=14, pady=(12, 4))

        bar = ctk.CTkFrame(filt, fg_color="transparent")
        bar.pack(fill="x", padx=14, pady=(0, 12))

        if period == "Daily":
            ctk.CTkLabel(bar, text="Date:", font=Theme.F_BODY,
                          text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
            if HAS_CAL:
                ent = DateEntry(bar, width=12, date_pattern="yyyy-mm-dd",
                                font=(Theme.FONT_FAMILY, Theme.F_BODY[1]))
            else:
                ent = StyledEntry(bar, placeholder_text="YYYY-MM-DD", width=140)
                ent.insert(0, datetime.now().strftime("%Y-%m-%d"))
            ent.pack(side="left", padx=4)
            setattr(self, f"ent_{period}_date", ent)

        elif period == "Monthly":
            ctk.CTkLabel(bar, text="Year:", font=Theme.F_BODY,
                          text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
            ent_y = StyledEntry(bar, width=80)
            ent_y.insert(0, str(datetime.now().year))
            ent_y.pack(side="left", padx=4)
            ctk.CTkLabel(bar, text="Month (1-12):", font=Theme.F_BODY,
                          text_color=Theme.TEXT).pack(side="left", padx=(8, 4))
            ent_m = StyledEntry(bar, width=60)
            ent_m.insert(0, str(datetime.now().month))
            ent_m.pack(side="left", padx=4)
            setattr(self, f"ent_{period}_y", ent_y)
            setattr(self, f"ent_{period}_m", ent_m)

        elif period == "Yearly":
            ctk.CTkLabel(bar, text="Year:", font=Theme.F_BODY,
                          text_color=Theme.TEXT).pack(side="left", padx=(0, 4))
            ent_y = StyledEntry(bar, width=100)
            ent_y.insert(0, str(datetime.now().year))
            ent_y.pack(side="left", padx=4)
            setattr(self, f"ent_{period}_y", ent_y)
        # Weekly: no input, defaults to last 7 days

        SecondaryButton(bar, text="↻  Refresh",
                          command=lambda p=period: self.load_data(p),
                          width=120).pack(side="left", padx=8)
        PrimaryButton(bar, text="⬇  CSV",
                       command=lambda p=period: self._export_csv(p),
                       width=100).pack(side="left", padx=(0, 4))
        PrimaryButton(bar, text="⬇  Excel",
                       command=lambda p=period: self._export_excel(p),
                       width=100).pack(side="left")

        # KPI cards row
        kpi = ctk.CTkFrame(tab, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        for c in range(4):
            kpi.grid_columnconfigure(c, weight=1, uniform="k")

        s = KPICard(kpi, "Sales", "Rs 0", Theme.PRIMARY)
        s.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        p = KPICard(kpi, "Profit", "Rs 0", Theme.SUCCESS)
        p.grid(row=0, column=1, sticky="ew", padx=6)
        r = KPICard(kpi, "Returns", "Rs 0", Theme.DANGER)
        r.grid(row=0, column=2, sticky="ew", padx=6)
        o = KPICard(kpi, "Orders", "0", Theme.ACCENT)
        o.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        setattr(self, f"{period}_kpi_sales", s)
        setattr(self, f"{period}_kpi_profit", p)
        setattr(self, f"{period}_kpi_returns", r)
        setattr(self, f"{period}_kpi_orders", o)

        # Tree
        tree_wrap = Card(tab)
        tree_wrap.grid(row=2, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Date/Time", "Bill ID", "Customer", "Item", "Qty", "Total")
        tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w, anchor in [
            ("Date/Time", 140, "w"), ("Bill ID", 110, "w"),
            ("Customer", 160, "w"), ("Item", 230, "w"),
            ("Qty", 70, "center"), ("Total", 120, "e"),
        ]:
            tree.heading(c, text=c)
            tree.column(c, width=w, anchor=anchor)
        tree.tag_configure("return", foreground=Theme.DANGER)
        tree.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=tree.yview)
        sb.grid(row=0, column=1, sticky="ns", padx=(0, 12), pady=12)
        tree.configure(yscrollcommand=sb.set)

        setattr(self, f"{period}_tree", tree)

    # ----- Load data -----
    def load_data(self, period=None):
        if period is None:
            period = "Daily"
        try:
            start_str, end_str = self._period_bounds(period)
        except Exception as e:
            return messagebox.showerror("Input", str(e))

        with self.db.get_connection() as conn:
            # Sales (excl returns & shipping for "sales" KPI)
            row = conn.execute("""
                SELECT SUM(total_amount) AS sale,
                       SUM(COALESCE(profit, 0)) AS profit
                FROM sales
                WHERE date_time BETWEEN ? AND ?
                  AND is_return = 0
                  AND item_name != 'Shipping Fee'
            """, (start_str, end_str)).fetchone()
            sales = (row["sale"] if row else 0) or 0
            profit = (row["profit"] if row else 0) or 0

            # Returns
            row = conn.execute("""
                SELECT SUM(total_amount) AS ret
                FROM sales
                WHERE date_time BETWEEN ? AND ? AND is_return = 1
            """, (start_str, end_str)).fetchone()
            returns = abs((row["ret"] if row else 0) or 0)

            # Orders: distinct bill IDs that contain at least one non-shipping,
            # non-return row [M5]
            row = conn.execute("""
                SELECT COUNT(DISTINCT bill_id) AS n FROM sales
                WHERE date_time BETWEEN ? AND ?
                  AND is_return = 0
                  AND item_name != 'Shipping Fee'
            """, (start_str, end_str)).fetchone()
            orders = (row["n"] if row else 0) or 0

            # Detail
            rows = conn.execute("""
                SELECT date_time, bill_id, customer_name, item_name,
                       quantity_sold, total_amount, is_return
                FROM sales
                WHERE date_time BETWEEN ? AND ?
                ORDER BY date_time DESC
            """, (start_str, end_str)).fetchall()

        getattr(self, f"{period}_kpi_sales").set_value(format_pkr(sales))
        getattr(self, f"{period}_kpi_profit").set_value(format_pkr(profit))
        getattr(self, f"{period}_kpi_returns").set_value(format_pkr(returns))
        getattr(self, f"{period}_kpi_orders").set_value(str(orders))

        tree = getattr(self, f"{period}_tree")
        for it in tree.get_children():
            tree.delete(it)
        for r in rows:
            qty = float(r["quantity_sold"] or 0)
            qty_str = f"{int(qty)}" if qty.is_integer() else f"{qty:.2f}"
            tag = "return" if r["is_return"] else ""
            tree.insert("", "end", values=(
                r["date_time"], r["bill_id"], r["customer_name"] or "—",
                r["item_name"], qty_str,
                format_pkr(r["total_amount"] or 0),
            ), tags=(tag,))

    def _period_bounds(self, period):
        now = datetime.now()
        if period == "Daily":
            ent = getattr(self, f"ent_{period}_date")
            if HAS_CAL:
                d = ent.get_date()
                dstr = d.strftime("%Y-%m-%d")
            else:
                dstr = ent.get().strip() or now.strftime("%Y-%m-%d")
                datetime.strptime(dstr, "%Y-%m-%d")
            return f"{dstr} 00:00:00", f"{dstr} 23:59:59"

        if period == "Weekly":
            start = (now - timedelta(days=6)).strftime("%Y-%m-%d 00:00:00")
            end = now.strftime("%Y-%m-%d 23:59:59")
            return start, end

        if period == "Monthly":
            y = int(getattr(self, f"ent_{period}_y").get())
            m = int(getattr(self, f"ent_{period}_m").get())
            start = f"{y:04d}-{m:02d}-01 00:00:00"
            # last day approximation
            if m == 12:
                end_y, end_m = y + 1, 1
            else:
                end_y, end_m = y, m + 1
            end = f"{end_y:04d}-{end_m:02d}-01 00:00:00"
            return start, end

        # Yearly
        y = int(getattr(self, f"ent_{period}_y").get())
        return f"{y:04d}-01-01 00:00:00", f"{y:04d}-12-31 23:59:59"

    def _export_csv(self, period):
        tree = getattr(self, f"{period}_tree")
        if not tree.get_children():
            return messagebox.showinfo("Nothing to export", "No data shown.")
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=f"{period.lower()}_report_{datetime.now().strftime('%Y%m%d')}.csv",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["Date/Time", "Bill ID", "Customer",
                             "Item", "Qty", "Total"])
                for iid in tree.get_children():
                    w.writerow(tree.item(iid)["values"])
            messagebox.showinfo("Exported", f"Saved to:\n{path}")
        except Exception as e:
            messagebox.showerror("Export Failed", str(e))

    def _export_excel(self, period):
        """Export as a polished .xlsx with KPIs on top and a styled table."""
        tree = getattr(self, f"{period}_tree")
        if not tree.get_children():
            return messagebox.showinfo("Nothing to export", "No data shown.")
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        except ImportError:
            return messagebox.showerror(
                "Missing dependency",
                "openpyxl is not installed. Run: pip install openpyxl"
            )
        path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel files", "*.xlsx")],
            initialfile=f"{period.lower()}_report_{datetime.now().strftime('%Y%m%d')}.xlsx",
        )
        if not path:
            return
        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = period

            # Title
            ws["A1"] = f"{period} Report"
            ws["A1"].font = Font(bold=True, size=16, color="1F4E79")
            ws["A2"] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            ws["A2"].font = Font(italic=True, size=10, color="6B7280")

            # KPI summary row
            ws["A4"] = "Sales"
            ws["B4"] = getattr(self, f"{period}_kpi_sales")._value.cget("text")
            ws["C4"] = "Profit"
            ws["D4"] = getattr(self, f"{period}_kpi_profit")._value.cget("text")
            ws["E4"] = "Returns"
            ws["F4"] = getattr(self, f"{period}_kpi_returns")._value.cget("text")
            ws["G4"] = "Orders"
            ws["H4"] = getattr(self, f"{period}_kpi_orders")._value.cget("text")
            for col in "ACEG":
                ws[f"{col}4"].font = Font(bold=True, color="6B7280")

            # Header
            headers = ["Date/Time", "Bill ID", "Customer", "Item", "Qty", "Total"]
            header_row = 6
            for col, h in enumerate(headers, start=1):
                cell = ws.cell(row=header_row, column=col, value=h)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="1F4E79", end_color="1F4E79",
                                          fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")

            thin = Side(border_style="thin", color="E5E7EB")

            # Data
            row_idx = header_row + 1
            for iid in tree.get_children():
                vals = tree.item(iid)["values"]
                tags = tree.item(iid).get("tags", [])
                for col, v in enumerate(vals, start=1):
                    cell = ws.cell(row=row_idx, column=col, value=v)
                    cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
                    if "return" in tags:
                        cell.font = Font(color="B91C1C")
                    # Zebra striping
                    if row_idx % 2 == 0:
                        cell.fill = PatternFill(start_color="F8FAFC",
                                                  end_color="F8FAFC",
                                                  fill_type="solid")
                row_idx += 1

            # Column widths
            widths = [22, 16, 24, 32, 10, 16]
            for col, w in enumerate(widths, start=1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(col)].width = w

            wb.save(path)
            messagebox.showinfo("Exported", f"Saved to:\n{path}")
        except Exception as e:
            messagebox.showerror("Export Failed", str(e))
