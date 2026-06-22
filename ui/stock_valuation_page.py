"""
Stock Valuation Report — what is the total worth of inventory on hand?

Shows total cost value (what you paid) and retail value (what you can sell
it for), broken down by category. Also exports to CSV.
"""
import csv
from datetime import datetime
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

from config import format_pkr
from ui.components import (
    Theme, Card, KPICard, HeaderLabel, MutedLabel, SectionLabel,
    PrimaryButton, SecondaryButton,
)


class StockValuationPage(ctk.CTkFrame):
    def __init__(self, parent, db):
        super().__init__(parent, fg_color=Theme.BG)
        self.db = db

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        # Header
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        HeaderLabel(head, text="Stock Valuation").pack(anchor="w")
        MutedLabel(head,
                    text="Total worth of items currently in inventory").pack(anchor="w")

        # KPI strip
        kpi = ctk.CTkFrame(self, fg_color="transparent")
        kpi.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        for c in range(4):
            kpi.grid_columnconfigure(c, weight=1, uniform="svk")

        self.card_items = KPICard(kpi, "Distinct Items", value="0",
                                    color=Theme.INFO,
                                    sublabel="Different SKUs")
        self.card_items.grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self.card_cost = KPICard(kpi, "Stock at Cost", value="Rs 0",
                                   color=Theme.WARNING,
                                   sublabel="What you paid")
        self.card_cost.grid(row=0, column=1, sticky="ew", padx=6)

        self.card_retail = KPICard(kpi, "Stock at Retail", value="Rs 0",
                                     color=Theme.PRIMARY,
                                     sublabel="If everything sold")
        self.card_retail.grid(row=0, column=2, sticky="ew", padx=6)

        self.card_profit = KPICard(kpi, "Potential Profit",
                                     value="Rs 0", color=Theme.SUCCESS,
                                     sublabel="Retail − Cost")
        self.card_profit.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        # Bar
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        SecondaryButton(bar, text="↻  Refresh",
                          command=self.refresh, width=110).pack(side="left")
        PrimaryButton(bar, text="⬇  Export CSV",
                       command=self._export, width=140).pack(side="left", padx=8)
        MutedLabel(bar,
                    text="Snapshot as of right now").pack(side="left", padx=12)

        # Category breakdown
        wrap = Card(self)
        wrap.grid(row=3, column=0, sticky="nsew")
        wrap.grid_rowconfigure(1, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        SectionLabel(wrap, "By Category").grid(
            row=0, column=0, sticky="w", padx=14, pady=14)

        tree_wrap = ctk.CTkFrame(wrap, fg_color="transparent")
        tree_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        cols = ("Category", "Items", "Cost Value", "Retail Value",
                 "Potential Profit", "Margin %")
        self.tree = ttk.Treeview(tree_wrap, columns=cols, show="headings")
        for c, w in zip(cols, (200, 90, 160, 160, 170, 110)):
            anchor = "w" if c == "Category" else ("center" if c == "Items" else "e")
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, anchor=anchor, minwidth=80)
        self.tree.grid(row=0, column=0, sticky="nsew")

        sb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)

        self.refresh()

    def refresh(self):
        try:
            val = self.db.get_stock_valuation()
        except Exception as e:
            return messagebox.showerror("Error", str(e))

        self.card_items.set_value(str(val["items_count"]))
        self.card_cost.set_value(format_pkr(val["total_cost"]))
        self.card_retail.set_value(format_pkr(val["total_retail"]))
        self.card_profit.set_value(format_pkr(val["potential_profit"]))

        for it in self.tree.get_children():
            self.tree.delete(it)
        for r in val["by_category"]:
            cost = r["cost_value"]
            retail = r["retail_value"]
            margin = ((retail - cost) / cost * 100) if cost > 0 else 0
            self.tree.insert("", "end", values=(
                r["category"], r["items"],
                format_pkr(cost), format_pkr(retail),
                format_pkr(retail - cost),
                f"{margin:.1f}%",
            ))

    def _export(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile=f"stock_valuation_{datetime.now().strftime('%Y%m%d')}.csv",
        )
        if not path:
            return
        try:
            val = self.db.get_stock_valuation()
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["Stock Valuation",
                              datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
                w.writerow([])
                w.writerow(["Total Items", val["items_count"]])
                w.writerow(["Total Cost Value", val["total_cost"]])
                w.writerow(["Total Retail Value", val["total_retail"]])
                w.writerow(["Potential Profit", val["potential_profit"]])
                w.writerow([])
                w.writerow(["Category", "Items", "Cost Value",
                             "Retail Value", "Potential Profit"])
                for r in val["by_category"]:
                    w.writerow([r["category"], r["items"], r["cost_value"],
                                  r["retail_value"], r["retail_value"] - r["cost_value"]])
            messagebox.showinfo("Exported", f"Saved to:\n{path}")
        except Exception as e:
            messagebox.showerror("Error", str(e))
